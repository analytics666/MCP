import sys

from pydantic import BaseModel, ConfigDict, Field

from services.bill_info_extractor import BillReadError, information_extractor
from services.solar_calculator import solar_calculation
from services.PvWATT_api_req import request_info
from services.chart_generator import chart_generators
from services.pptx_generation import pptx_generator
from pathlib import Path

from multi_mcp.quotation_files import upload_path, work_dir


def log(*args):
    """stdio MCP servers use stdout for the protocol -> log to stderr only."""
    print(*args, file=sys.stderr, flush=True)


class QuotationInputs(BaseModel):
    """Values the salesman enters in the Streamlit quotation form.

    Field names match the keys read by solar_calculation().
    """

    # the form may send numbers for text fields (e.g. sgt_inverter=3) -> accept them
    model_config = ConfigDict(coerce_numbers_to_str=True)

    proposal_capacity: float = Field(gt=0, description="Proposed system capacity in kW")
    roof_type: str
    inverter: str
    solar_panels: str
    cost: float = Field(ge=0, description="Base project cost before GST")
    subsidy_amount: float = Field(default=0, ge=0)
    type_of_system: str
    solar_pv_module: str
    quantity: int = Field(ge=1, description="Number of solar modules")
    sgt_inverter: str
    dc_cable: str
    sms_remark: str = ""


async def analyze_bill(image_path: str, request_id: str) -> dict:
    """
    Extract information from an electricity bill image.

    Input:
    - image_path: absolute path of the uploaded bill image.

    Returns status "input_required" together with bill_info, required_capacity
    and monthly_consumption, or status "error".
    """
    try:
        path = Path(image_path)
        if path != upload_path(request_id, path.suffix) or not path.is_file():
            return {"status": "error", "error": "Bill image is missing."}

        bill_info, required_capacity, monthly_consumption = await information_extractor(
            str(path)
        )

        return {
            "status": "input_required",
            "request_id": request_id,
            "bill_info": bill_info,
            "required_capacity": float(required_capacity),
            "monthly_consumption": [
                None if v is None else int(v) for v in monthly_consumption
            ],
        }

    except BillReadError as error:
        return {"status": "error", "error": str(error)}
    except Exception as e:
        log("ANALYZE BILL ERROR:", type(e).__name__)
        return {"status": "error", "error": "Quotation processing failed. Please try again."}


async def continue_quotation(
    request_id: str,
    bill_info: dict,
    required_capacity: float,          # was `int` -> rejected values like 3.45
    user_input_fields: QuotationInputs,  # was a bare dict -> now typed + validated
) -> dict:
    """
    Continue the solar quotation after the user completed the quotation form.

    Use only after `analyze_bill` succeeded and the user supplied the form values.
    Do not modify or invent user-provided values.

    Returns status, city, required_capacity, quotation_information.
    """
    try:
        quotation_information = await solar_calculation(
            bill_info,
            required_capacity,
            user_input_fields.model_dump(),  # solar_calculation() expects a dict
        )

        return {
            "status": "ready_for_solar_analysis",
            "request_id": request_id,
            "city": bill_info["city"],
            "required_capacity": required_capacity,
            "quotation_information": quotation_information,
        }

    except Exception as e:
        log("CONTINUE QUOTATION ERROR:", type(e).__name__)
        return {"status": "error", "error": "Quotation processing failed. Please try again."}


async def generate_solar_analysis(
    request_id: str,
    city: str,
    required_capacity: float,
    monthly_consumption: list[float],
) -> dict:
    """
    Generate solar generation analysis using PVWatts and create the charts.

    Inputs: city, required_capacity, monthly_consumption (12 values).
    """
    try:
        if required_capacity <= 0 or len(monthly_consumption) != 12:
            return {"status": "error", "error": "Solar analysis needs a positive capacity and 12 months of consumption."}
        PvWatt_response = await request_info(city, required_capacity)
        data = PvWatt_response.json()["outputs"]
        data["monthly_consumption"] = monthly_consumption

        folder = work_dir(request_id)
        folder.mkdir(parents=True, exist_ok=True)
        await chart_generators(data, folder)

        return {"status": "solar_analysis_completed", "solar_data": data, "request_id": request_id}

    except Exception as e:
        log("SOLAR ANALYSIS ERROR:", type(e).__name__)
        return {"status": "error", "error": "Quotation processing failed. Please try again."}


async def create_quotation(quotation_information: dict, request_id: str) -> dict:
    """
    Generate the final solar quotation PPTX from the predefined template.

    Use only after bill analysis and solar analysis succeeded.
    Do not modify or invent quotation information.
    """
    try:
        folder = work_dir(request_id)
        path = pptx_generator(quotation_information, folder, folder / f"quotation_{request_id}.pptx")
        return {"status": "quotation_created", "path": str(path)}

    except FileNotFoundError:
        return {"status": "error", "error": "The quotation template is missing."}
    except Exception as e:
        log("QUOTATION ERROR:", type(e).__name__)
        return {"status": "error", "error": "Quotation processing failed. Please try again."}
