"""Whole-project checks: every file compiles, every import of our own code resolves, price server works."""

import ast
import asyncio
import importlib.util
import py_compile
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PY_FILES = [p for p in ROOT.rglob("*.py") if "__pycache__" not in p.parts]


@pytest.mark.parametrize("path", PY_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_file_compiles(path, tmp_path):
    py_compile.compile(str(path), cfile=str(tmp_path / "x.pyc"), doraise=True)


def _names_defined_in(file):
    names = set()
    for node in ast.parse(file.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        elif isinstance(node, ast.ImportFrom):
            names |= {a.asname or a.name for a in node.names}
    return names


def test_imports_of_project_code_exist():
    """'from multi_mcp.x import name': the name must really exist there (this once crashed the RAG server)."""
    problems = []
    for path in PY_FILES:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "multi_mcp"):
                continue
            target = ROOT / "src" / Path(*node.module.split("."))
            if target.is_dir():                                   # a package: name = a module in it, or defined in __init__
                init = target / "__init__.py"
                defined = _names_defined_in(init) if init.is_file() else set()
                modules = {f.stem for f in target.glob("*.py")} | {d.name for d in target.iterdir() if d.is_dir()}
                missing = [a.name for a in node.names if a.name not in defined | modules]
            elif target.with_suffix(".py").is_file():             # a module: name must be defined in it
                defined = _names_defined_in(target.with_suffix(".py"))
                missing = [a.name for a in node.names if a.name not in defined]
            else:
                missing = [node.module]
            problems += [f"{path.name}: cannot import {name} from {node.module}" for name in missing]
    assert not problems, problems


def test_the_import_check_itself_catches_the_old_rag_bug(tmp_path):
    """The old rag.py asked for get_llm, which llm_manager no longer has -> must be found."""
    assert "get_llm" not in _names_defined_in(ROOT / "src/multi_mcp/client/llm_manager.py")
    assert {"fast", "vision", "text_of"} <= _names_defined_in(ROOT / "src/multi_mcp/client/llm_manager.py")


# ---------------------------------------------------------------- price server
@pytest.fixture(scope="module")
def prices():
    folder = ROOT / "src/multi_mcp/servers/price"
    sys.path.insert(0, str(folder))
    sys.modules.pop("tools", None)               # the quotation server has a tools.py too
    spec = importlib.util.spec_from_file_location("price_tools", folder / "tools.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.path.remove(str(folder))
    return module


def test_solar_price_found(prices):
    result = asyncio.run(prices.solar_pricing_tool("3.1"))
    assert result["status"] == "ok" and result["rows"][0]["Installed Capacity (kWp)"] == 3.1


def test_solar_price_with_unit_text(prices):
    assert asyncio.run(prices.solar_pricing_tool("3.1 kW"))["status"] == "ok"


def test_solar_price_not_found_and_bad_input(prices):
    assert asyncio.run(prices.solar_pricing_tool("99"))["status"] == "not_found"
    assert asyncio.run(prices.solar_pricing_tool("abc"))["status"] == "error"


def test_ev_price(prices):
    assert asyncio.run(prices.ev_pricing_tool("7.4"))["status"] == "ok"
    assert asyncio.run(prices.ev_pricing_tool("7.4 kW"))["status"] == "ok"
    assert asyncio.run(prices.ev_pricing_tool("500"))["status"] == "not_found"
