import asyncio
import base64
import json
import mimetypes
import sys
from pathlib import Path
from typing import Dict, Literal, Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field

# this server is started as a plain script, so add  .../src  to import the shared llm_manager
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from multi_mcp.client.llm_manager import get_structured_llm   # noqa: E402

load_dotenv()

ATTEMPTS = 3      # how many times we ask the AI before giving up
RETRY_WAIT = 3    # seconds to wait before the 2nd try, 6 before the 3rd


def log(*args):
    """stdout is the MCP channel of this server, so log to stderr."""
    print(*args, file=sys.stderr, flush=True)


def save_quotation_state(quotation_id, data):
    path = Path("quotation_states")
    path.mkdir(exist_ok=True)

    file_path = path / f"{quotation_id}.json"

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

    return str(file_path)


class StructuredOutput(BaseModel):
    name: str = Field(
        description=(
            "Full name of the consumer as printed on the bill, excluding prefix titles if any "
            "(e.g., 'SAMAR SINGH CHAUHAN')."
        )
    )
    consumer_no: str = Field(
        description=(
            "Consumer number / 'ग्राहक क्रमांक' (typically a 12-digit number, e.g., '170250255589'). "
            "Clean any spaces or special characters."
        )
    )
    address: str = Field(
        description=(
            "Full consumer billing address as printed below the name, including flat/plot number, "
            "building name, locality, and PIN code."
        )
    )
    
    city: str = Field(
        description=(
            "city of customer"
        )
    )
    sanctioned_load_kw: float = Field(
        description=(
            "Sanctioned load / 'मंजूर भार' in kW (e.g., if printed as '3.00 KW', return 3.0). "
            "Convert to float."
        )
    )
    category: Literal["Residential", "Commercial"] = Field(
        description=(
        "Tariff category or rate code / 'दर संकेत' indicating the electricity connection type "
        "(e.g., 'LT I Res 1-Phase' indicates Residential, while 'Com' indicates Commercial). "
        "Use this field to determine whether the connection is Residential or Commercial."
            
        )
    )
    bill_month: Optional[str] = Field(
        default=None,
        description="Billing month and year as stated in the header (e.g., 'जुलै-2026' or 'July 2026').",
    )
    phase: Optional[Literal["1", "3"]] = Field(
        default=None,
        description=("Electricity connection phase, such as '1 Phase' or '3 Phase'."),
    )
    current_bill_amount: Optional[float] = Field(
        default=None,
        description="Net payable amount / 'देयक रक्कम रु' due before the due date (e.g., 1940.00).",
    )
    monthly_consumption: Dict[str, Optional[int]] = Field(
        description=(
        """Extract the monthly electricity consumption values from the electricity bill and return exactly 12 months in chronological order from January to December.
            Use the bill's current/latest billing month as the reference month.
            For each calendar month, if the bill contains the same month from multiple years (for example, July 2026 and July 2025), always select the most recent/latest year and discard the older year's value.
            The output must contain one value for each month: January, February, March, April, May, June, July, August, September, October, November, and December.
            If the current billing month is July 2026, use:
            - January–July 2026 values
            - August–December 2025 values
            Do not return duplicate months. Preserve the actual consumption value in units (kWh) exactly as shown on the bill. Return the months strictly in January-to-December order.
        """
        )
    )


def _image_as_base64(image_path: str) -> str:
    """Base64 of the bill. A very large photo is shrunk first: smaller upload = faster answer."""
    from io import BytesIO
    from PIL import Image

    img = Image.open(image_path)
    if max(img.size) <= 2000:
        return base64.b64encode(Path(image_path).read_bytes()).decode("utf-8")

    img.thumbnail((2000, 2000))
    buffer = BytesIO()
    img.convert("RGB").save(buffer, format="JPEG", quality=90)
    return base64.b64encode(buffer.getvalue()).decode("utf-8")


async def _read_bill(structured_llm, image_base64: str, mime_type: str) -> dict:
    """One attempt: ask the model, check the answer. Raises when the answer is not usable."""
    response = await structured_llm.ainvoke(
        [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "Extract all bill details including consumer name, "
                            "number, address, load, tariff, and monthly "
                            "consumption history from this electricity bill."
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": f"data:{mime_type};base64,{image_base64}",
                    },
                ],
            }
        ]
    )
    result = response.model_dump()

    if len(result["monthly_consumption"]) != 12:
        raise ValueError(
            f"The AI returned {len(result['monthly_consumption'])} months of consumption instead of 12."
        )
    return result


async def information_extractor(image_path: str):
    """Read the bill. Returns (bill_info dict, required_capacity, monthly_consumption list)."""

    # VISION profile: primary model first, the fallback model if it fails
    structured_llm = get_structured_llm("VISION", StructuredOutput, method="json_mode")
    mime_type = mimetypes.guess_type(image_path)[0] or "image/jpeg"
    image_base64 = _image_as_base64(image_path)

    # Google sometimes answers 504 / 503 / 429 for a moment. Waiting a little and asking again works.
    last_error = None
    for attempt in range(1, ATTEMPTS + 1):
        try:
            dict_response = await _read_bill(structured_llm, image_base64, mime_type)
            break
        except Exception as e:
            last_error = e
            log(f"[bill] attempt {attempt}/{ATTEMPTS} failed: {type(e).__name__}: {str(e)[:200]}")
            if attempt < ATTEMPTS:
                await asyncio.sleep(RETRY_WAIT * attempt)
    else:
        raise RuntimeError(
            f"The AI service did not answer after {ATTEMPTS} tries ({last_error}). "
            "Please try again in a minute."
        ) from last_error

    # a month missing on the bill comes back as None -> count it as 0
    monthly_consumption = [int(v or 0) for v in dict_response["monthly_consumption"].values()]

    annual_consumption = sum(monthly_consumption)
    required_capacity = round((annual_consumption / 365) / 4, 2)
    dict_response["required_capacity"] = required_capacity

    return dict_response, required_capacity, monthly_consumption
