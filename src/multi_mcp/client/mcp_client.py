"""
The one MCP client of the project.

  run_async(coro)                  run async code from Streamlit
  main(query)                      chat agent (RAG + prices)  -> answer text
  call_tool(server, tool, args)    call ONE MCP tool with exact arguments -> the dict it returned
  resume_quotation(...)            after the form: continue_quotation ->
                                   generate_solar_analysis -> create_quotation

The MCP servers are started once and kept running, so a tool call is fast.
If you change server code, restart Streamlit.

Failures are logged by exception type to avoid exposing provider credentials.
"""

import asyncio
import os
import sys
import threading
from pathlib import Path

from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from mcp.shared.exceptions import McpError
from mcp.types import CONNECTION_CLOSED

from multi_mcp.client.llm_manager import get_models, text_of
load_dotenv()

SERVERS = Path(__file__).resolve().parents[1] / "servers"

# servers whose tools the chat agent may use.
# (the quotation tools are driven by the form, so the agent does not get them)
AGENT_SERVERS = ["rag", "price"]

SYSTEM_PROMPT = (
    "You are Aviro, an assistant for a solar company. "
    "For company or knowledge-base questions call the `search` tool and "
    "answer only from its result. "
    "For solar or EV charger prices call solar_pricing_tool or ev_pricing_tool "
    "and answer only from their result. "
    "If a tool fails or finds nothing, say so. Never answer from memory."
)


def _server(script):
    return {
        "command": sys.executable,
        "args": [str(SERVERS / script)],
        "transport": "stdio",
        "env": dict(os.environ),   # MCP does not pass API keys to the servers otherwise
    }


def _client():
    return MultiServerMCPClient({
        "rag": _server("rag_server/rag_server.py"),
        "quotation": _server("quotation/quotation.py"),
        "price": _server("price/price_server.py"),
    })

# One background event loop for all MCP work. Streamlit re-runs the script on every
# click, so the servers must not belong to a loop that is created and closed each time.
_loop = asyncio.new_event_loop()
threading.Thread(target=_loop.run_forever, daemon=True).start()

_sessions = {}      # server name -> open session
_tasks = {}         # server name -> the task that keeps that session open
_locks = {}


def run_async(coro, timeout=900):
    future = asyncio.run_coroutine_threadsafe(coro, _loop)
    try:
        return future.result(timeout)
    except TimeoutError:
        future.cancel()
        return {"status": "error", "error": "The request timed out. Please try again."}


# ---------------------------------------------------------------- MCP sessions
# Why a separate task per server: a session must be opened AND closed by the same task
# (the MCP library uses a TaskGroup inside). So one small task owns each session and
# simply waits. Everybody else only uses the session.

async def _keep_open(name, started):
    session = None
    try:
        async with _client().session(name) as session:
            _sessions[name] = session
            if not started.done():
                started.set_result(session)
            await asyncio.Event().wait()        # wait here until this task is cancelled
    except Exception as e:
        if not started.done():
            started.set_exception(e)            # tell get_session why the server did not start
        else:
            print("[MCP]", type(e).__name__, file=sys.stderr)
    finally:
        if session is not None and _sessions.get(name) is session:
            del _sessions[name]


async def get_session(name):
    """Start the server the first time it is needed, then reuse it."""
    lock = _locks.setdefault(name, asyncio.Lock())
    async with lock:
        session = _sessions.get(name)
        if session is None:
            started = asyncio.get_running_loop().create_future()
            _tasks[name] = asyncio.create_task(_keep_open(name, started))
            try:
                session = await asyncio.wait_for(started, 180)
            except (Exception, asyncio.CancelledError):
                _tasks[name].cancel()
                await asyncio.gather(_tasks[name], return_exceptions=True)
                raise

        return session


def _retire_closed_session(name, session, error):
    closed = isinstance(error, (BrokenResourceError, ClosedResourceError, EndOfStream))
    closed = closed or isinstance(error, McpError) and error.error.code == CONNECTION_CLOSED
    if closed and session is not None and _sessions.get(name) is session:
        del _sessions[name]
        _tasks.pop(name).cancel()


async def call_tool(server, tool_name, args):
    """Call one MCP tool and return the dict it returned (never raises)."""
    session = None
    try:
        session = await get_session(server)
        result = await asyncio.wait_for(session.call_tool(tool_name, args), 570 if tool_name == "analyze_bill" else 180)
    except Exception as e:
        _retire_closed_session(server, session, e)
        print("[MCP]", type(e).__name__, file=sys.stderr)
        return {"status": "error", "error": "The service did not respond. Please try again."}

    if result.structuredContent is not None:
        return result.structuredContent

    # e.g. the arguments did not pass validation
    return {"status": "error", "error": "The service could not process the request."}


# ---------------------------------------------------------------- chat agent

async def _load_agent_tools():
    """Tools of every agent server. A server that cannot start is skipped (its error is printed)."""
    tools = []
    for name in AGENT_SERVERS:
        session = None
        try:
            session = await get_session(name)
            tools += await load_mcp_tools(session)
        except Exception as e:
            _retire_closed_session(name, session, e)
            print(f"[agent] server '{name}' could not start: {type(e).__name__}", file=sys.stderr)
    return tools


async def main(query):
    """Chat with the agent. Always returns the answer as plain text.

    Models are tried one by one (primary first). Any model error - 429 quota, 503 overloaded,
    timeout, bad reply - moves on to the next model.
    """
    try:
        return await asyncio.wait_for(_chat(query), 180)
    except Exception as error:
        print("[chat]", type(error).__name__, file=sys.stderr)
        return "The chat service is unavailable. Please try again."


async def _chat(query):
    tools = await _load_agent_tools()
    if not tools:
        return "The chat service is unavailable. Please try again."
    for model in get_models("FAST"):
        try:
            agent = create_agent(model, tools=tools, system_prompt=SYSTEM_PROMPT)
            answer = await agent.ainvoke({"messages": [{"role": "user", "content": query}]})
            return text_of(answer["messages"][-1])
        except Exception as error:
            print("[chat model]", type(error).__name__, file=sys.stderr)
    return "The chat service is unavailable. Please try again."


# ---------------------------------------------------------------- quotation

async def resume_quotation(bill_info, required_capacity, monthly_consumption, form, request_id):
    """The 3 steps after the form. Returns the last dict (or the first error)."""
    q = "quotation"

    a = await call_tool(q, "continue_quotation", {
        "bill_info": bill_info,
        "request_id": request_id,
        "required_capacity": required_capacity,
        "user_input_fields": form,
    })
    if a.get("status") != "ready_for_solar_analysis":
        return a

    b = await call_tool(q, "generate_solar_analysis", {
        "city": a["city"],
        "request_id": a["request_id"],
        "required_capacity": a["required_capacity"],
        "monthly_consumption": monthly_consumption,
    })
    if b.get("status") != "solar_analysis_completed":
        return b

    return await call_tool(q, "create_quotation", {
        "quotation_information": a["quotation_information"],
        "request_id": b["request_id"],
    })
