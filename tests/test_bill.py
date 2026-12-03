import asyncio
import base64
import calendar
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from services import bill_info_extractor as bill


def output(count):
    return bill.StructuredOutput(
        name="Sample", address="Sample Road", city="Pune", consumer_no="123",
        sanctioned_load_kw=2, category="Residential",
        monthly_consumption={month: 200 for month in list(calendar.month_name)[1:count + 1]},
    )


@pytest.mark.parametrize(
    "responses,expected_calls,success",
    [
        ([12], 1, True),
        ([504, 12], 2, True),
        ([504, 504, 504], 3, False),
        ([11, 12], 2, True),
        ([11, 11, 11], 3, False),
        ([401], 1, False),
    ],
)
def test_bill_retry(tmp_path, monkeypatch, responses, expected_calls, success):
    class Model:
        calls = 0

        async def ainvoke(self, messages):
            value = responses[self.calls]
            self.calls += 1
            if value >= 400:
                error = RuntimeError("fake provider error")
                error.status_code = value
                raise error
            return output(value)

    model = Model()
    monkeypatch.setattr(bill, "vision", lambda: SimpleNamespace(with_structured_output=lambda _: model))
    monkeypatch.setattr(bill, "RETRY_WAIT", 0)
    filename = tmp_path / "bill.png"
    Image.new("RGB", (20, 20)).save(filename)

    if success:
        _, capacity, consumption = asyncio.run(bill.information_extractor(str(filename)))
        assert capacity > 0
        assert consumption == [200] * 12
    else:
        with pytest.raises((bill.BillReadError, RuntimeError)):
            asyncio.run(bill.information_extractor(str(filename)))
    assert model.calls == expected_calls


@pytest.mark.parametrize("size", [(3000, 100), (50, 50)])
def test_png_is_encoded_as_jpeg(tmp_path, size):
    filename = tmp_path / "bill.png"
    Image.new("RGB", size).save(filename)
    with Image.open(BytesIO(base64.b64decode(bill._image_as_base64(str(filename))))) as image:
        assert image.format == "JPEG"
        assert max(image.size) <= 2000


def test_corrupt_image(tmp_path):
    filename = tmp_path / "bill.jpg"
    filename.write_bytes(b"bad image")
    with pytest.raises(bill.BillReadError):
        asyncio.run(bill.information_extractor(str(filename)))
