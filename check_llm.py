"""
Checks the models of llm_manager.py with a tiny real call.
Run from the project folder:

    python check_llm.py

vision() and fast() each try their models one by one. If the first model is broken you will not
see it in the app (the next model answers), so this check calls EVERY model on its own.
A model that prints FAILED shows its real error (429 quota, 503 overloaded, wrong model name ...).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from multi_mcp.client import llm_manager
from multi_mcp.client.llm_manager import text_of


def check(name, model):
    try:
        print(f"   OK      {name}: {text_of(model.invoke('Reply with the single word OK')).strip()[:20]}")
    except Exception as e:
        print(f"   FAILED  {name}: {type(e).__name__}: {str(e)[:150]}")


for profile in ("fast", "vision"):
    print(f"\n[{profile}]")
    try:
        chain = getattr(llm_manager, profile)()      # primary model with its fallbacks
    except Exception as e:
        print("   FAILED to create:", e)
        continue

    models = [chain.runnable] + list(chain.fallbacks)
    for model in models:
        check(getattr(model, "model_name", None) or getattr(model, "model", "?"), model)

    print("   whole chain:", end=" ")
    check(profile, chain)
