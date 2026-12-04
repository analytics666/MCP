"""Integration tests: real tool code, real files, real PowerPoint, real UI script (fake Streamlit)."""

import asyncio
import hashlib
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pydantic import validate_call

from conftest import CUSTOMERS, customer_image, customer_months, fake_pvwatts_outputs

APP = str(Path(__file__).resolve().parents[1] / "ui" / "app.py")

FORM = dict(proposal_capacity=3.1, roof_type="RCC", inverter="String Inverter", solar_panels="TopCon DDR Module",
            cost=150000.0, subsidy_amount=0.0, type_of_system="On-Grid", solar_pv_module="Topcon",
            quantity=5, sgt_inverter="3", dc_cable="4", sms_remark="3")


@pytest.fixture
def mcp(quotation_tools, monkeypatch):
    """call_tool() without a real MCP server: calls the real tool function, with the same
    argument validation FastMCP does (so a wrong signature fails here too)."""
    from multi_mcp.client import mcp_client

    async def direct_call(server, name, args):
        assert server == "quotation"
        return await validate_call(getattr(quotation_tools, name))(**args)

    monkeypatch.setattr(mcp_client, "call_tool", direct_call)
    return mcp_client


def slide_text(prs):
    return " ".join(shape.text_frame.text for slide in prs.slides for shape in slide.shapes if shape.has_text_frame)


def chart_hashes(prs):
    slide = prs.slides[6]
    return [s.image.sha1 for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]


def sha1_of_charts(folder):
    names = ["Solar_Radiation_(kWh - m2- day).jpg", "Solar_AC_Energy_in_kWh.jpg", "M-O-M Generation Analysis.jpg"]
    return [hashlib.sha1((Path(folder) / n).read_bytes()).hexdigest() for n in names]


async def make_quotation(index, mcp, tools):
    """The whole flow of one salesman, exactly like the UI does it."""
    from multi_mcp.workdir import job_dir, new_job_id
    job_id = new_job_id()
    picture = customer_image(index, job_dir(job_id))
    bill = await mcp.call_tool("quotation", "analyze_bill", {"image_path": str(picture)})
    assert bill["status"] == "input_required", bill
    await asyncio.sleep(0)
    final = await mcp.resume_quotation(bill["bill_info"], bill["required_capacity"],
                                       bill["monthly_consumption"], dict(FORM), job_id)
    return job_id, bill, final


# ====================================================================== one quotation
def test_full_quotation_flow(mcp, quotation_tools, work_root):
    job_id, bill, final = asyncio.run(make_quotation(0, mcp, quotation_tools))
    assert final["status"] == "quotation_created", final

    prs = Presentation(final["path"])
    text = slide_text(prs)
    assert "AMIT PATIL" in text and CUSTOMERS[0]["consumer_no"] in text
    assert "- Phase" in text                    # phase missing on the bill -> a dash, not "None"
    assert "None" not in text
    assert len(chart_hashes(prs)) == 3
    assert Path(final["path"]).parent == work_root / job_id


# ====================================================================== several users at once
def test_three_users_at_the_same_time_never_mix_up_files(mcp, quotation_tools, work_root, tmp_path):
    from services.chart_generator import chart_generators

    async def everybody():
        # 3 users, 3 rounds, all running together
        return await asyncio.gather(*[make_quotation(i % 3, mcp, quotation_tools) for i in range(9)])

    results = asyncio.run(everybody())

    all_paths = [final["path"] for _, _, final in results]
    assert len(set(all_paths)) == 9, "every request must get its own PPTX file"

    for index, (job_id, bill, final) in zip([i % 3 for i in range(9)], results):
        assert final["status"] == "quotation_created", final
        prs = Presentation(final["path"])
        text = slide_text(prs)

        # only this customer's data
        assert CUSTOMERS[index]["name"] in text and CUSTOMERS[index]["consumer_no"] in text
        for other in range(3):
            if other != index:
                assert CUSTOMERS[other]["name"] not in text and CUSTOMERS[other]["consumer_no"] not in text

        # only this customer's charts: draw them again, alone, from the same data -> identical pictures
        data = fake_pvwatts_outputs(bill["required_capacity"])
        data["monthly_consumption"] = list(customer_months(index).values())
        expected_dir = tmp_path / f"expected_{job_id}"
        asyncio.run(chart_generators(data, expected_dir))
        assert chart_hashes(prs) == sha1_of_charts(expected_dir)

    # the 3 customers got 3 different sets of charts
    assert len({tuple(chart_hashes(Presentation(final["path"]))) for _, _, final in results}) == 3


# ====================================================================== the UI
class Upload:
    def __init__(self, name, data):
        self.name, self.data = name, data
        self.size = len(data)

    def getbuffer(self):
        return self.data


def upload(name, data=b"x", text=""):
    return SimpleNamespace(text=text, files=[Upload(name, data)])


@pytest.fixture
def app(ui, mcp, monkeypatch):
    ui.session_state.user = "tester"                     # logged in
    return ui


def jobs(work_root):
    return list(work_root.iterdir()) if work_root.exists() else []


def test_ui_bill_to_download(app, work_root, tmp_path):
    ui = app
    bill = customer_image(1, tmp_path).read_bytes()

    # 1. salesman uploads the bill
    ui.script["chat"] = upload("my bill.JPG", bill)
    ui.run(APP)
    pending = ui.session_state.pending
    assert pending["status"] == "input_required" and pending["bill_info"]["name"] == "Bhavna Shah"
    assert any("Bill analysed" in text for text in ui.shown)
    folder = work_root / pending["job_id"]
    assert not list(folder.glob("bill.*")), "the bill picture is deleted after it was read"

    # 2. opens the form and presses Continue
    ui.script["button:📝 Fill quotation details"] = True
    ui.script["button:Continue"] = True
    ui.run(APP)

    # 3. the PPTX is in the chat, the work folder is gone
    assert ui.session_state.pending is None
    assert len(ui.downloads) == 1
    pptx = ui.downloads[0][1]
    assert "BHAVNA SHAH" in slide_text(Presentation(BytesIO(pptx)))
    assert jobs(work_root) == []


def test_ui_two_users_upload_a_file_with_the_same_name(app, work_root, tmp_path):
    """Before the fix both were saved as temp/bill.jpg and the second overwrote the first."""
    ui = app
    ui.script["chat"] = upload("bill.jpg", customer_image(0, tmp_path).read_bytes())
    ui.run(APP)
    first = dict(ui.session_state.pending)

    ui.reset(); ui.session_state.user = "other"
    ui.script["chat"] = upload("bill.jpg", customer_image(2, tmp_path).read_bytes())
    ui.run(APP)
    second = ui.session_state.pending

    assert first["job_id"] != second["job_id"]
    assert first["bill_info"]["name"] == "Amit Patil" and second["bill_info"]["name"] == "Chetan Rao"


@pytest.mark.parametrize("name, data, message", [
    ("bill.pdf", b"x", "JPG or PNG"),
    ("../../evil.exe", b"x", "JPG or PNG"),
    ("big.jpg", b"x" * (10 * 1024 * 1024 + 1), "too big"),
])
def test_ui_refuses_bad_uploads(app, work_root, name, data, message):
    app.script["chat"] = upload(name, data)
    app.run(APP)
    assert any(message in text for text in app.shown)
    assert app.session_state.pending is None and jobs(work_root) == []


def test_ui_unreadable_bill_shows_error_and_cleans_up(app, work_root):
    app.script["chat"] = upload("bill.jpg", b"this is not a picture")
    app.run(APP)
    assert any("Could not read the bill" in text for text in app.shown)
    assert app.session_state.pending is None and jobs(work_root) == []


def test_ui_chat_question_gets_a_text_answer(app, monkeypatch):
    from multi_mcp.client import mcp_client

    async def fake_main(question):
        return f"answer to: {question}"
    monkeypatch.setattr(mcp_client, "main", fake_main)
    app.script["chat"] = SimpleNamespace(text="price of 3 kW?", files=[])
    app.run(APP)
    assert any("answer to: price of 3 kW?" in text for text in app.shown)


def test_ui_form_error_is_shown_not_raised(app, work_root, tmp_path, monkeypatch):
    from services import pptx_generation
    app.script["chat"] = upload("bill.jpg", customer_image(0, tmp_path).read_bytes())
    app.run(APP)
    monkeypatch.setattr(pptx_generation, "TEMPLATE_PATH", tmp_path / "missing.pptx")   # template not added yet
    app.script["button:📝 Fill quotation details"] = True
    app.script["button:Continue"] = True
    app.run(APP)
    assert any("Quotation could not be created" in text and "template not found" in text for text in app.shown)
    assert app.session_state.pending is not None          # the user can try again


# ====================================================================== login
class TestLogin:
    @pytest.fixture(autouse=True)
    def users(self, monkeypatch):
        monkeypatch.setenv("LOGIN_USERS", "admin:Pass#1,rahul:Second1")

    def test_nothing_is_shown_before_login(self, ui):
        ui.script["chat"] = upload("bill.jpg", b"x")
        ui.run(APP)
        assert "Login" in ui.shown
        assert "chat" in ui.script, "the app must stop before it reads any input"
        assert ui.session_state.pending is None

    def test_wrong_then_right_password(self, ui):
        ui.script.update({"text:User ID": "admin", "text:Password": "nope", "button:Login": True})
        ui.run(APP)
        assert ui.session_state.user is None and "Wrong User ID or Password." in ui.shown

        ui.script["text:Password"] = "Pass#1"
        ui.run(APP)
        assert ui.session_state.user == "admin"

    def test_five_wrong_passwords_lock_the_login(self, ui):
        ui.script.update({"text:User ID": "admin", "text:Password": "bad", "button:Login": True})
        for _ in range(5):
            ui.run(APP)
        ui.script["text:Password"] = "Pass#1"                 # even the right one is refused now
        ui.run(APP)
        assert ui.session_state.user is None and any("Too many wrong attempts" in t for t in ui.shown)

    def test_logout_clears_the_chat(self, ui):
        ui.session_state.update(user="admin", messages=[{"role": "user", "content": "secret"}])
        ui.script["button:Logout"] = True
        ui.run(APP)
        assert ui.session_state.user is None and not ui.session_state.messages

    def test_no_users_configured(self, ui, monkeypatch):
        monkeypatch.setenv("LOGIN_USERS", "")
        ui.run(APP)
        assert any("No users are set up" in t for t in ui.shown) and ui.session_state.user is None
