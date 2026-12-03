import asyncio
import inspect
import os
from types import SimpleNamespace

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Inches

import tools
from multi_mcp import quotation_files
from services import chart_generator, pptx_generation


def test_upload_filenames(tmp_path, monkeypatch):
    monkeypatch.setattr(quotation_files, "ROOT", tmp_path)
    paths = [quotation_files.save_upload(name, bytes([i]))[1]
             for i, name in enumerate(["../../x.jpg", "bill.jpeg", "bill.jpeg"])]
    assert len(set(paths)) == 3
    assert all(path.parent == tmp_path / "temp" for path in paths)
    assert [path.read_bytes() for path in paths] == [b"\x00", b"\x01", b"\x02"]


def test_concurrent_quotations(tmp_path, monkeypatch):
    if os.getenv("AVIRO_BASELINE"):
        import sys
        for name in ("tools", *[key for key in sys.modules if key.startswith("services")]):
            sys.modules.pop(name, None)
        sys.path.insert(0, os.getenv("AVIRO_BASELINE"))
        import tools as active_tools
        from services import chart_generator as charts, pptx_generation as slides
    else:
        active_tools, charts, slides = tools, chart_generator, pptx_generation

    monkeypatch.setattr(quotation_files, "ROOT", tmp_path)
    if hasattr(charts, "CHART_DIR"):
        monkeypatch.setattr(charts, "CHART_DIR", tmp_path / "old-charts")
        monkeypatch.setattr(slides, "CHART_DIR", charts.CHART_DIR)
        monkeypatch.setattr(slides, "OUTPUT_PATH", tmp_path / "old-output.pptx")

    template = Presentation()
    for _ in range(7):
        slide = template.slides.add_slide(template.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), 0, Inches(5), Inches(1)).text = "{{name}} {{consumer_no}}"
    template_path = tmp_path / "test-template.pptx"
    template.save(template_path)
    monkeypatch.setattr(slides, "TEMPLATE_PATH", template_path)

    async def pvwatts(city, capacity):
        await asyncio.sleep(0)
        return SimpleNamespace(json=lambda: {"outputs": {
            "solrad_monthly": [capacity] * 12, "ac_monthly": [capacity * 100] * 12,
        }})

    async def run():
        ids = [f"{i:032x}" for i in range(1, 4)]
        tokens = [{"request_id": value} if "request_id" in inspect.signature(active_tools.create_quotation).parameters
                  else {} for value in ids]
        async def prepare(i, token):
            path = tmp_path / f"fake-{i}.jpg"
            if token:
                path = quotation_files.upload_path(token["request_id"], ".jpg")
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(str(i).encode())
            bill = await active_tools.analyze_bill(str(path), **token)
            assert bill["status"] == "input_required", bill
            form = active_tools.QuotationInputs(
                proposal_capacity=3.1, roof_type="RCC", inverter="String Inverter",
                solar_panels="TopCon", cost=100000, type_of_system="On-Grid",
                solar_pv_module="TopCon", quantity=5, sgt_inverter="1", dc_cable="4",
            )
            info = await active_tools.continue_quotation(
                bill_info=bill["bill_info"], required_capacity=bill["required_capacity"],
                user_input_fields=form, **token,
            )
            assert info["status"] == "ready_for_solar_analysis", info
            analysis = await active_tools.generate_solar_analysis(
                city=info["city"], required_capacity=info["required_capacity"],
                monthly_consumption=bill["monthly_consumption"], **token,
            )
            return info["quotation_information"], analysis

        prepared = await asyncio.gather(*[
            prepare(i, token) for i, token in enumerate(tokens, 1)
        ])
        analyzed = [analysis for _, analysis in prepared]
        assert all(result["status"] == "solar_analysis_completed" for result in analyzed), analyzed
        outputs = await asyncio.gather(*[
            active_tools.create_quotation(info, **token)
            for (info, _), token in zip(prepared, tokens)
        ])
        assert all(result["status"] == "quotation_created" for result in outputs), outputs
        assert len({result["path"] for result in outputs}) == 3, "Concurrent requests overwrote the same PPTX"
        embedded = []
        for i, (request_id, result) in enumerate(zip(ids, outputs), 1):
            deck = Presentation(result["path"])
            slide = deck.slides[6]
            assert [shape.text for shape in slide.shapes if shape.has_text_frame] == [f"CUSTOMER-{i} {1000+i}"]
            pics = [shape.image.blob for shape in slide.shapes if shape.shape_type == MSO_SHAPE_TYPE.PICTURE]
            assert pics == [(quotation_files.work_dir(request_id) / name).read_bytes() for name in slides.CHART_FILES]
            embedded.append(pics)
        assert all(len(set(parts)) == 3 for parts in zip(*embedded))

    async def fake_bill(path):
        await asyncio.sleep(0)
        from pathlib import Path

        i = int(Path(path).read_bytes())
        return {"name": f"CUSTOMER-{i}", "consumer_no": str(1000 + i),
                "address": f"Street {i}", "phase": "1", "category": "Residential",
                "city": "Pune"}, float(i), [i * 50] * 12

    monkeypatch.setattr(active_tools, "information_extractor", fake_bill)
    monkeypatch.setattr(active_tools, "request_info", pvwatts)
    asyncio.run(run())

def test_cleanup_and_hour_limit(tmp_path, monkeypatch):
    import time

    monkeypatch.setattr(quotation_files, "ROOT", tmp_path)
    stale_id, stale = quotation_files.save_upload("bill.png", b"old")
    new_id, fresh = quotation_files.save_upload("bill.png", b"new")
    folder = quotation_files.work_dir(stale_id)
    folder.mkdir(parents=True)
    (folder / "quotation.pptx").touch()
    old = time.time() - 3700
    for path in (stale, folder):
        os.utime(path, (old, old))
    quotation_files.purge_old_files()
    assert fresh.exists()
    assert not stale.exists()
    assert not folder.exists()
    quotation_files.cleanup(new_id)
    quotation_files.cleanup(new_id)
    assert not fresh.exists()


def test_template_replacement_values_are_literal():
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    shape = slide.shapes.add_textbox(Inches(1), 0, Inches(5), Inches(1))
    shape.text = "{{name}} {{consumer_no}} {{name}}"
    pptx_generation.replace_in_text_frame(
        shape.text_frame, {"name": "{{name}}", "consumer_no": "123"}
    )
    assert shape.text == "{{name}} 123 {{name}}"
