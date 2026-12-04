"""Test set-up: import paths, stand-ins for packages that are not needed in tests, shared helpers."""

import base64
import sys
import types
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT / "src", ROOT / "src/multi_mcp/servers/quotation", ROOT / "ui", ROOT / "tests"):
    sys.path.insert(0, str(folder))

import fake_streamlit  # noqa: E402

# The tests never use real Streamlit, real AI models or real MCP servers.
sys.modules["streamlit"] = fake_streamlit.st


def _stub(name, **attributes):
    module = types.ModuleType(name)
    module.__dict__.update(attributes)
    sys.modules[name] = module


class _FakeMCPClient:
    def __init__(self, servers): pass


_stub("langchain")
_stub("langchain.chat_models", init_chat_model=lambda **k: None)
_stub("langchain.agents", create_agent=lambda *a, **k: None)
_stub("langchain_mcp_adapters")
_stub("langchain_mcp_adapters.client", MultiServerMCPClient=_FakeMCPClient)
_stub("langchain_mcp_adapters.tools", load_mcp_tools=None)


# ------------------------------------------------------------------ shared test data
CUSTOMERS = [
    {"name": "AMIT PATIL", "consumer_no": "170250255581"},
    {"name": "BHAVNA SHAH", "consumer_no": "170250255582"},
    {"name": "CHETAN RAO", "consumer_no": "170250255583"},
]
MONTHS = ["January", "February", "March", "April", "May", "June",
          "July", "August", "September", "October", "November", "December"]


def customer_image(index, folder):
    """A bill 'picture'. Its first pixel tells the fake AI which customer it is."""
    path = Path(folder) / "bill.jpg"
    Image.new("RGB", (60, 60), (10 + 40 * index, 0, 0)).save(path, format="JPEG", quality=100)
    return path


def customer_months(index):
    return {m: 100 + 50 * index + 7 * i for i, m in enumerate(MONTHS)}


class FakeVision:
    """Stands in for vision(): 'reads' the customer from the picture it is given."""

    def __init__(self, fail_first=0):
        self.fail_first = fail_first
        self.calls = 0

    def with_structured_output(self, schema):
        self.schema = schema
        return self

    async def ainvoke(self, messages):
        self.calls += 1
        if self.calls <= self.fail_first:
            raise Exception("504 DEADLINE_EXCEEDED. Deadline expired before operation could complete.")
        data_url = messages[0]["content"][1]["image_url"]
        image = Image.open(BytesIO(base64.b64decode(data_url.split(",", 1)[1])))
        index = round((image.convert("RGB").getpixel((0, 0))[0] - 10) / 40)
        return self.schema(
            name=CUSTOMERS[index]["name"].title(),
            consumer_no=CUSTOMERS[index]["consumer_no"],
            address=f"Flat {index}, Test Road, Pune 411001",
            city="Pune",
            sanctioned_load_kw=3.0,
            category="Residential",
            phase=None,                                   # a bill may not show the phase
            monthly_consumption=customer_months(index),
        )


def fake_pvwatts_outputs(capacity):
    """What PVWatts would answer: different numbers for different capacities."""
    capacity = float(capacity)
    return {
        "ac_monthly": [round(capacity * (80 + 3 * i), 2) for i in range(12)],
        "solrad_monthly": [round(4 + 0.1 * i + capacity / 10, 2) for i in range(12)],
        "poa_monthly": [150.0] * 12, "dc_monthly": [140.0] * 12,
        "ac_annual": 1000.0, "solrad_annual": 5.0, "capacity_factor": 17.0,
    }


class FakeResponse:
    status_code = 200

    def __init__(self, params):
        self.params = params

    def json(self):
        return {"outputs": fake_pvwatts_outputs(self.params["system_capacity"])}


def make_template(path):
    """A small PowerPoint template: placeholders on slide 1, empty slide 7 for the charts."""
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    for number in range(7):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        if number == 0:
            box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(2))
            box.text_frame.text = "Customer {{name}} / {{consumer_no}} / {{phase}} Phase / {{date}}"
    prs.save(path)
    return path


@pytest.fixture
def work_root(tmp_path, monkeypatch):
    """Work folders go to a temporary folder, not to the real temp directory."""
    from multi_mcp import workdir
    monkeypatch.setattr(workdir, "WORK_ROOT", tmp_path / "jobs")
    return workdir.WORK_ROOT


@pytest.fixture
def quotation_tools(work_root, tmp_path, monkeypatch):
    """The real quotation tools, with fake AI, fake PVWatts and a test template."""
    import tools
    from services import PvWATT_api_req, bill_info_extractor, pptx_generation

    vision = FakeVision()
    monkeypatch.setattr(bill_info_extractor, "vision", lambda: vision)
    monkeypatch.setattr(bill_info_extractor, "RETRY_WAIT", 0)
    monkeypatch.setattr(PvWATT_api_req, "PvWATT_API_KEY", "test-key")

    def fake_get(url, params=None, timeout=None):
        import random, time
        time.sleep(random.uniform(0.01, 0.05))    # a real request takes time -> requests overlap
        return FakeResponse(params)

    monkeypatch.setattr(PvWATT_api_req.requests, "get", fake_get)
    monkeypatch.setattr(pptx_generation, "TEMPLATE_PATH", make_template(tmp_path / "template.pptx"))
    tools.vision = vision
    return tools


@pytest.fixture
def ui():
    fake_streamlit.st.reset()
    return fake_streamlit.st
