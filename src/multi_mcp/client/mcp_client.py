"""
The one MCP client of the project.

  run_async(coro)                  run async code from Streamlit
  main(query)                      chat agent (RAG + prices)  -> answer text
  call_tool(server, tool, args)    call ONE MCP tool with exact arguments -> the dict it returned
  resume_quotation(...)            after the form: continue_quotation ->
                                   generate_solar_analysis -> create_quotation

The MCP servers are started once and kept running, so a tool call is fast.
If you change server code, restart Streamlit.

If something fails, the full error is printed in the terminal where Streamlit runs.
"""

import asyncio
import os
import sys
import threading
import traceback
from pathlib import Path

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_groq import ChatGroq

from multi_mcp.client.llm_manager import fast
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


client = MultiServerMCPClient({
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
_lock = asyncio.Lock()


def run_async(coro, timeout=900):
    return asyncio.run_coroutine_threadsafe(coro, _loop).result(timeout)


def _error_text(e):
    """An ExceptionGroup ("unhandled errors in a TaskGroup") hides the real error -> dig it out."""
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    return f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------- MCP sessions
# Why a separate task per server: a session must be opened AND closed by the same task
# (the MCP library uses a TaskGroup inside). So one small task owns each session and
# simply waits. Everybody else only uses the session.

async def _keep_open(name, started):
    session = None
    try:
        async with client.session(name) as session:
            _sessions[name] = session
            started.set_result(session)
            await asyncio.Event().wait()        # wait here until this task is cancelled
    except Exception as e:
        if not started.done():
            started.set_exception(e)            # tell get_session why the server did not start
        else:
            traceback.print_exc()               # the server died later: show why
    finally:
        if _sessions.get(name) is session:
            del _sessions[name]


async def get_session(name):
    """Start the server the first time it is needed, then reuse it."""
    async with _lock:
        session = _sessions.get(name)

        if session is not None:
            try:
                await asyncio.wait_for(session.send_ping(), 10)
            except Exception:
                _tasks[name].cancel()           # the server is dead -> stop it, start a new one
                session = None

        if session is None:
            started = asyncio.get_running_loop().create_future()
            _tasks[name] = asyncio.create_task(_keep_open(name, started))
            try:
                session = await asyncio.wait_for(started, 180)
            except Exception:
                _tasks[name].cancel()
                raise

        return session


async def call_tool(server, tool_name, args):
    """Call one MCP tool and return the dict it returned (never raises)."""
    try:
        session = await get_session(server)
        result = await asyncio.wait_for(session.call_tool(tool_name, args), 300)
    except Exception as e:
        traceback.print_exc()
        return {"status": "error", "error": _error_text(e)}

    if result.structuredContent is not None:
        return result.structuredContent

    # e.g. the arguments did not pass validation
    text = result.content[0].text if result.content else "no output"
    return {"status": "error", "error": text[:400]}


# ---------------------------------------------------------------- chat agent

async def _load_agent_tools():
    """Tools of every agent server. A server that cannot start is skipped (its error is printed)."""
    tools = []
    for name in AGENT_SERVERS:
        try:
            tools += await load_mcp_tools(await get_session(name))
        except Exception as e:
            print(f"[agent] server '{name}' could not start: {_error_text(e)}", file=sys.stderr)
            traceback.print_exc()
    return tools


async def main(query):
    """Chat with the agent. Always returns the answer as plain text.

    Models are tried one by one (primary first). Any model error - 429 quota, 503 overloaded,
    timeout, bad reply - moves on to the next model.
    """
    try:
        tools = await _load_agent_tools()
    except Exception as e:
        traceback.print_exc()
        return f"Sorry, something went wrong: {_error_text(e)}"


    try:
        agent = create_agent(fast(), tools=tools, system_prompt=SYSTEM_PROMPT)
        out = await asyncio.wait_for(
            agent.ainvoke({"messages": [{"role": "user", "content": query}]}), 180
        )

        response = out["messages"][-1].content

        if isinstance(response, list):
            response = "\n".join(
                block["text"]
                for block in response
                if block.get("type") == "text")
            
        return (response)
    
    except Exception as e:
        
        print(f"failed: {_error_text(e)}  -> trying the next one",
                file=sys.stderr)
        traceback.print_exc()

    # return f"Sorry, every model failed. Last error: {_error_text(last_error)}"





# ---------------------------------------------------------------- quotation

async def resume_quotation(bill_info, required_capacity, monthly_consumption, form):
    """The 3 steps after the form. Returns the last dict (or the first error)."""
    q = "quotation"

    a = await call_tool(q, "continue_quotation", {
        "bill_info": bill_info,
        "required_capacity": required_capacity,
        "user_input_fields": form,
    })
    if a.get("status") != "ready_for_solar_analysis":
        return a

    b = await call_tool(q, "generate_solar_analysis", {
        "city": a["city"],
        "required_capacity": a["required_capacity"],
        "monthly_consumption": monthly_consumption,
    })
    if b.get("status") != "solar_analysis_completed":
        return b

    return await call_tool(q, "create_quotation", {
        "quotation_information": a["quotation_information"],
    })
