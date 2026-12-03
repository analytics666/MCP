"""
Checks every model of every profile with a tiny real call, then the automatic fallback.
Run from the project folder:

    python check_llm.py

A model that prints FAILED shows its real error (429 quota, 503 overloaded, wrong model name ...).
The app still works as long as at least one model per profile says OK.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from multi_mcp.client.llm_manager import PROFILES, get_llm, get_models, text_of

for profile in PROFILES:
    print(f"\n[{profile}]")
    try:
        models = get_models(profile)
    except Exception as e:
        print("  ", e)
        continue

    for model in models:
        name = getattr(model, "model_name", None) or getattr(model, "model", "?")
        try:
            reply = text_of(model.invoke("Reply with the single word OK"))
            print(f"   OK      {name}: {reply.strip()[:20]}")
        except Exception as e:
            print(f"   FAILED  {name}: {type(e).__name__}: {str(e)[:150]}")

print("\n[automatic fallback - FAST profile]")
try:
    print("  ", text_of(get_llm("FAST").invoke("Reply with the single word OK")).strip()[:20])
except Exception as e:
    print("   FAILED:", e)
