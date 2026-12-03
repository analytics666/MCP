import asyncio
import os

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model

load_dotenv()

PROFILES = {
    "VISION": "google_genai:gemini-3.8-flash,google_genai:gemini-3.5-flash-lite",
    "FAST": "groq:llama-3.1-8b-instant,google_genai:gemini-3.5-flash-lite,google_genai:gemini-3.8-flash",
}
TIMEOUTS = {"VISION": 180, "FAST": 60}
KEYS = {"google_genai": "GOOGLE_API_KEY", "groq": "GROQ_API_KEY"}


def get_models(profile):
    models = []
    for entry in (os.getenv(f"{profile}_MODELS") or PROFILES[profile]).split(","):
        entry = entry.strip()
        if not entry:
            continue
        provider, separator, name = entry.partition(":")
        if not separator:
            provider, name = ("google_genai" if entry.startswith("gemini") else "groq"), entry
        if provider not in KEYS or not name:
            raise ValueError(f"Invalid model configuration for {profile}.")
        if os.getenv(KEYS[provider]):
            models.append(init_chat_model(
                model=name, model_provider=provider, temperature=0.2,
                timeout=TIMEOUTS[profile], max_retries=0,
            ))
    if not models:
        raise ValueError(f"No API key is configured for {profile}.")
    return models


def get_llm(profile):
    first, *fallbacks = get_models(profile)
    return first.with_fallbacks(fallbacks) if fallbacks else first


def error_status(error):
    if isinstance(error, TimeoutError) or type(error).__name__ in {
        "APITimeoutError", "TimeoutException", "ReadTimeout", "ConnectTimeout",
    }:
        return 504
    for value in (getattr(error, "status_code", None), getattr(error, "code", None),
                  getattr(error, "status", None)):
        value = value() if callable(value) else value
        if isinstance(value, int):
            return value
        name = getattr(value, "name", value)
        if isinstance(name, str):
            status = {
                "DEADLINE_EXCEEDED": 504, "UNAVAILABLE": 503,
                "RESOURCE_EXHAUSTED": 429, "NOT_FOUND": 404,
            }.get(name.upper())
            if status:
                return status
    cause = error.__cause__
    if cause is not None:
        return error_status(cause)
    return None


class Vision:
    def with_structured_output(self, schema):
        return VisionRequest([model.with_structured_output(schema) for model in get_models("VISION")])


class VisionRequest:
    def __init__(self, models):
        self.models = models

    async def ainvoke(self, messages):
        for index, model in enumerate(self.models):
            try:
                async with asyncio.timeout(TIMEOUTS["VISION"]):
                    return await model.ainvoke(messages)
            except Exception as error:
                if error_status(error) != 404 or index == len(self.models) - 1:
                    raise


def vision():
    return Vision()


def fast():
    return get_llm("FAST")


def text_of(message):
    if isinstance(message.content, str):
        return message.content
    return "\n".join(
        block if isinstance(block, str) else block.get("text", "")
        for block in message.content
    )
