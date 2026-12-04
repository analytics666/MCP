"""Unit tests: small pieces on their own (no network, no real AI)."""

import asyncio
import base64
import os
import time

import pytest
from PIL import Image

from conftest import FakeVision, customer_image, customer_months, MONTHS


# ====================================================================== workdir
class TestWorkdir:
    def test_ids_are_unique_and_folders_are_separate(self, work_root):
        from multi_mcp.workdir import job_dir, new_job_id
        a, b = new_job_id(), new_job_id()
        assert a != b
        assert job_dir(a) != job_dir(b)
        assert job_dir(a).parent == work_root

    @pytest.mark.parametrize("bad", ["../x", "..", "a/b", "", "ABC", "x" * 32, "../" + "a" * 29, None])
    def test_bad_ids_are_refused(self, work_root, bad):
        from multi_mcp.workdir import job_dir, remove_job
        with pytest.raises(ValueError):
            job_dir(bad)
        with pytest.raises(ValueError):
            remove_job(bad)

    def test_remove_job(self, work_root):
        from multi_mcp.workdir import job_dir, new_job_id, remove_job
        job = new_job_id()
        (job_dir(job) / "x.txt").write_text("hi")
        remove_job(job)
        assert not (work_root / job).exists()
        remove_job(job)                          # removing twice must not fail

    def test_old_folders_are_removed_new_ones_stay(self, work_root):
        from multi_mcp.workdir import job_dir, new_job_id, remove_old_jobs
        old, new = new_job_id(), new_job_id()
        job_dir(old), job_dir(new)
        three_hours_ago = time.time() - 3 * 3600
        os.utime(work_root / old, (three_hours_ago, three_hours_ago))
        remove_old_jobs()
        assert not (work_root / old).exists()
        assert (work_root / new).exists()

    def test_cleanup_without_work_root(self, work_root):
        from multi_mcp.workdir import remove_old_jobs
        remove_old_jobs()                        # folder does not exist yet -> no error


# ====================================================================== bill reader
class TestBillReader:
    @pytest.fixture
    def reader(self, monkeypatch):
        from services import bill_info_extractor as bie
        monkeypatch.setattr(bie, "RETRY_WAIT", 0)

        def use(vision):
            monkeypatch.setattr(bie, "vision", lambda: vision)
            return bie
        return use

    def run(self, bie, path):
        return asyncio.run(bie.information_extractor(str(path)))

    def test_reads_a_bill(self, reader, tmp_path):
        bie = reader(FakeVision())
        info, capacity, months = self.run(bie, customer_image(1, tmp_path))
        assert info["name"] == "Bhavna Shah"
        assert months == list(customer_months(1).values())
        assert capacity == round(sum(months) / 365 / 4, 2) == info["required_capacity"]

    def test_504_then_success(self, reader, tmp_path):
        vision = FakeVision(fail_first=2)
        self.run(reader(vision), customer_image(0, tmp_path))
        assert vision.calls == 3

    def test_always_504_gives_a_short_clear_error(self, reader, tmp_path):
        vision = FakeVision(fail_first=99)
        with pytest.raises(RuntimeError, match="did not answer after 3 tries"):
            self.run(reader(vision), customer_image(0, tmp_path))
        assert vision.calls == 3

    def test_missing_month_counts_as_zero(self, reader, tmp_path):
        class Vision(FakeVision):
            async def ainvoke(self, messages):
                result = await super().ainvoke(messages)
                result.monthly_consumption["March"] = None
                return result
        _, _, months = self.run(reader(Vision()), customer_image(0, tmp_path))
        assert months[2] == 0 and len(months) == 12

    def test_wrong_month_count_is_retried(self, reader, tmp_path):
        class Vision(FakeVision):
            async def ainvoke(self, messages):
                result = await super().ainvoke(messages)
                if self.calls == 1:
                    del result.monthly_consumption["December"]
                return result
        vision = Vision()
        _, _, months = self.run(reader(vision), customer_image(0, tmp_path))
        assert vision.calls == 2 and len(months) == 12

    def test_no_consumption_at_all_is_an_error_not_zero_capacity(self, reader, tmp_path):
        class Vision(FakeVision):
            async def ainvoke(self, messages):
                result = await super().ainvoke(messages)
                result.monthly_consumption = {m: None for m in MONTHS}
                return result
        with pytest.raises(RuntimeError, match="no consumption values"):
            self.run(reader(Vision()), customer_image(0, tmp_path))

    def test_big_picture_is_shrunk_small_one_is_not(self, tmp_path):
        from io import BytesIO
        from services.bill_info_extractor import _image_as_base64
        big = tmp_path / "big.jpg"
        Image.new("RGB", (5000, 4000), "white").save(big)
        shrunk = Image.open(BytesIO(base64.b64decode(_image_as_base64(str(big)))))
        assert max(shrunk.size) == 2000
        small = customer_image(0, tmp_path)
        assert base64.b64decode(_image_as_base64(str(small))) == small.read_bytes()

    def test_png_with_transparency(self, tmp_path):
        from services.bill_info_extractor import _image_as_base64
        path = tmp_path / "x.png"
        Image.new("RGBA", (3000, 100), (1, 2, 3, 4)).save(path)
        assert _image_as_base64(str(path))

    def test_corrupt_picture_is_reported_by_the_tool(self, work_root, quotation_tools, tmp_path):
        bad = tmp_path / "bill.jpg"
        bad.write_bytes(b"this is not a picture")
        result = asyncio.run(quotation_tools.analyze_bill(str(bad)))
        assert result["status"] == "error" and result["error"]

    def test_missing_file_is_reported_by_the_tool(self, quotation_tools, tmp_path):
        result = asyncio.run(quotation_tools.analyze_bill(str(tmp_path / "nope.jpg")))
        assert result["status"] == "error" and "not found" in result["error"]


# ====================================================================== solar calculator
class TestSolarCalculator:
    form = dict(proposal_capacity=3.1, roof_type="RCC", inverter="String Inverter", solar_panels="X",
                cost=100000.0, subsidy_amount=0.0, type_of_system="On-Grid", solar_pv_module="Y",
                quantity=5, sgt_inverter="3", dc_cable="4", sms_remark="3")

    def calc(self, **bill):
        from services.solar_calculator import solar_calculation
        info = dict(name="a b", consumer_no="1", address="x", category="Residential", phase="1")
        info.update(bill)
        return asyncio.run(solar_calculation(info, 3.5, dict(self.form)))

    def test_numbers(self):
        q = self.calc()
        assert q["gst_cost"] == 8900.0 and q["total_project_cost"] == 108900.0
        assert q["subsidy_amount"] == "None" and q["name"] == "A B" and q["category"] == "RESIDENTIAL"

    def test_missing_phase_is_a_dash_not_None(self):
        assert self.calc(phase=None)["phase"] == "-"


# ====================================================================== PPTX placeholders
def test_placeholder_none_becomes_empty_text():
    from pptx import Presentation
    from pptx.util import Inches
    from services.pptx_generation import replace_in_text_frame
    prs = Presentation()
    box = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_textbox(0, 0, Inches(1), Inches(1))
    box.text_frame.text = "A {{x}} B {{y}}"
    replace_in_text_frame(box.text_frame, {"x": None, "y": 5})
    assert box.text_frame.text == "A  B 5"


# ====================================================================== tool arguments
def test_job_id_from_outside_cannot_escape(quotation_tools):
    for tool, args in ((quotation_tools.create_quotation, {"quotation_information": {}}),
                       (quotation_tools.generate_solar_analysis,
                        {"city": "Pune", "required_capacity": 3.0, "monthly_consumption": [1] * 12})):
        result = asyncio.run(tool(job_id="../../etc", **args))
        assert result["status"] == "error" and "Invalid job id" in result["error"]


# ====================================================================== LLM helper
def test_text_of():
    from multi_mcp.client.llm_manager import text_of
    from types import SimpleNamespace as R
    assert text_of(R(content="hello")) == "hello"
    assert text_of(R(content=[{"type": "text", "text": "a"}, "b", {"type": "image", "x": 1}])) == "ab"


def test_llm_manager_fallback_system_is_unchanged():
    """vision() and fast() must still exist and still build 'primary + fallbacks' with fallbacks."""
    import inspect
    from multi_mcp.client import llm_manager
    for name in ("vision", "fast"):
        source = inspect.getsource(getattr(llm_manager, name))
        assert source.count("init_chat_model(") == 3 and "with_fallbacks" in source


# ====================================================================== agent (chat)
class TestChatAgent:
    @pytest.fixture
    def client(self, monkeypatch):
        from multi_mcp.client import mcp_client

        async def no_tools():
            return []
        monkeypatch.setattr(mcp_client, "_load_agent_tools", no_tools)
        monkeypatch.setattr(mcp_client, "fast", lambda: object())
        return mcp_client

    def test_answer_is_text(self, client, monkeypatch):
        from types import SimpleNamespace as R

        class Agent:
            async def ainvoke(self, data):
                return {"messages": [R(content=[{"type": "text", "text": "Hi there"}])]}
        monkeypatch.setattr(client, "create_agent", lambda *a, **k: Agent())
        assert asyncio.run(client.main("hello")) == "Hi there"

    def test_failure_returns_text_never_None(self, client, monkeypatch):
        class Agent:
            async def ainvoke(self, data):
                raise Exception("every model failed")
        monkeypatch.setattr(client, "create_agent", lambda *a, **k: Agent())
        reply = asyncio.run(client.main("hello"))
        assert isinstance(reply, str) and "every model failed" in reply
