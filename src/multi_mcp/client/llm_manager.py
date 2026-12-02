"""
The ONLY place where LLM models are created.

    get_llm("FAST")                        a model for normal calls (RAG answers).
                                           If it fails, the next model answers.
    get_structured_llm("VISION", Schema)   same, but returns a Schema object (bill reading).
    get_models("AGENT")                    a plain list of models. The agent code tries them
                                           one by one (see client/mcp_client.py).
    text_of(response)                      the plain text of a model reply.

A profile is a list of models. The FIRST one is the primary, the others are fallbacks.
A model is written "provider:model-name".

Models get old quickly. To change one WITHOUT touching code, add a line to .env, e.g.
    AGENT_MODELS=groq:llama-3.3-70b-versatile,google:gemini-2.5-flash

Keys (in .env):  GROQ_API_KEY   GOOGLE_API_KEY
A model whose key is missing is skipped, so the app still works with only one key.
"""

import os
import sys

from dotenv import load_dotenv

load_dotenv()

PROFILES = {
    "FAST": [
        "groq:llama-3.3-70b-versatile",
        "google:gemini-3.8-flash",
    ],

    "AGENT": [
        "groq:openai/gpt-oss-120b",
        "google:gemini-3.8-flash",
        "google:gemini-3.5-flash-lite",
    ],

    "VISION": [
        "google:gemini-3.8-flash",
        "google:gemini-3.1-pro",
    ],
    }

TIMEOUT = 60      # seconds to wait for one model
TIMEOUTS = {"VISION": 180}   # reading a bill image into JSON is slow. Google treats this timeout as the
                             # request deadline, so a short one gives "504 DEADLINE_EXCEEDED"
RETRIES = 1       # the library's own retries: keep this small, or a 429 makes us wait a long time
                  # before the fallback model gets its turn


def log(*args):
    """Print to stderr. stdout is the MCP channel of the servers and must stay clean."""
    print(*args, file=sys.stderr, flush=True)


def _build(spec, timeout=TIMEOUT):
    """Create one model. Returns None when its API key is missing."""
    provider, name = spec.split(":", 1)

    if provider == "groq":
        if not os.getenv("GROQ_API_KEY"):
            return None
        from langchain_groq import ChatGroq
        return ChatGroq(model=name, timeout=timeout, max_retries=RETRIES)

    if provider == "google":
        if not (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")):
            return None
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=name, timeout=timeout, max_retries=RETRIES)

    raise ValueError(f"unknown provider '{provider}' in '{spec}' (use groq: or google:)")


def get_models(profile):
    """All usable models of a profile, primary first."""
    profile = profile.upper()
    from_env = os.getenv(f"{profile}_MODELS")
    specs = from_env.split(",") if from_env else PROFILES[profile]

    models = []
    for spec in specs:
        spec = spec.strip()
        try:
            model = _build(spec, TIMEOUTS.get(profile, TIMEOUT))
        except Exception as e:
            log(f"[llm] skipping {spec}: {e}")
            continue
        if model is None:
            log(f"[llm] skipping {spec}: API key missing")
        else:
            models.append(model)

    if not models:
        raise RuntimeError(
            f"No model is available for {profile}. "
            "Add GROQ_API_KEY and/or GOOGLE_API_KEY to the .env file."
        )
    return models


def _with_fallbacks(models):
    """One model object that moves to the next model when a call fails (429, 503, timeout ...)."""
    if len(models) == 1:
        return models[0]
    return models[0].with_fallbacks(models[1:])


def get_llm(profile):
    return _with_fallbacks(get_models(profile))


def get_structured_llm(profile, schema, **options):
    # with_structured_output must be applied to EACH model first, then the fallbacks are added
    models = [m.with_structured_output(schema, **options) for m in get_models(profile)]
    return _with_fallbacks(models)


def text_of(response):
    """Plain text of a model reply. Gemini can return a list of content blocks."""
    content = getattr(response, "content", response)
    if isinstance(content, str):
        return content

    parts = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict):
            parts.append(block.get("text", ""))
    return "".join(parts)
