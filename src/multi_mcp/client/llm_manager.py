
from langchain.chat_models import init_chat_model
from dotenv import load_dotenv

load_dotenv()

# --------------------------------
# VISION MODEL – Electricity Bills
# --------------------------------

def vision():

    primary_llm = init_chat_model(
        model="qwen/qwen3.8-27b",
        model_provider="groq",
        temperature=0.2,
        max_retries=2,
    )

    fallback_llm = init_chat_model(
        model="gemini-3.8-flash",
        model_provider="google_genai",
        temperature=0.2,
        max_retries=2,
    )

    secondary_llm = init_chat_model(
        model="gemini-3.5-flash-lite",
        model_provider="google_genai",
        temperature=0.2,
        max_retries=2,
    )

    return primary_llm.with_fallbacks([
        fallback_llm,
        secondary_llm
    ])


# --------------------------------
# FAST MODEL – General Tasks
# --------------------------------

def fast():

    primary_llm = init_chat_model(
        model="llama-3.1-8b-instant",
        model_provider="groq",
        temperature=0.2,
        max_retries=2,
    )

    fallback_llm = init_chat_model(
        model="gemini-3.5-flash-lite",
        model_provider="google_genai",
        temperature=0.2,
        max_retries=2,
    )

    secondary_llm = init_chat_model(
        model="gemini-3.8-flash",
        model_provider="google_genai",
        temperature=0.2,
        max_retries=2,
    )

    return primary_llm.with_fallbacks([
        fallback_llm,
        secondary_llm
    ])
