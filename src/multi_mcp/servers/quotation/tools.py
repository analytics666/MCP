import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

# this server is started as a plain script, so add  .../src  to import multi_mcp
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from multi_mcp.workdir import job_dir   # noqa: E402
from services.bill_info_extractor import information_extractor
from services.solar_calculator import solar_calculation
from services.PvWATT_api_req import request_info
from services.chart_generator import chart_generators
from services.pptx_generation import pptx_generator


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


async def analyze_bill(image_path: str) -> dict:
    """
    Extract information from an electricity bill image.

    Input:
    - image_path: absolute path of the uploaded bill image.

    Returns status "input_required" together with bill_info, required_capacity
    and monthly_consumption, or status "error".
    """
    try:
        path = Path(image_path)
        if not path.is_file():
            return {"status": "error", "error": f"Bill image not found: {image_path}"}

        bill_info, required_capacity, monthly_consumption = await information_extractor(
            str(path)
        )

        return {
            "status": "input_required",
            "bill_info": bill_info,
            "required_capacity": float(required_capacity),
            "monthly_consumption": [
                None if v is None else int(v) for v in monthly_consumption
            ],
        }

    except Exception as e:
        log("ANALYZE BILL ERROR:", repr(e))
        return {"status": "error", "error": repr(e)}


async def continue_quotation(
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
            "city": bill_info["city"],
            "required_capacity": required_capacity,
            "quotation_information": quotation_information,
        }

    except Exception as e:
        log("CONTINUE QUOTATION ERROR:", repr(e))
        return {"status": "error", "error": repr(e)}


async def generate_solar_analysis(
    city: str,
    required_capacity: float,
    monthly_consumption: list[float],
    job_id: str,
) -> dict:
    """
    Generate solar generation analysis using PVWatts and create the charts.

    Inputs: city, required_capacity, monthly_consumption (12 values),
    job_id (the id of this quotation request, the charts are saved in its own folder).
    """
    try:
        PvWatt_response = await request_info(city, required_capacity)
        data = PvWatt_response.json()["outputs"]
        data["monthly_consumption"] = monthly_consumption

        await chart_generators(data, job_dir(job_id))

        return {"status": "solar_analysis_completed", "solar_data": data}

    except Exception as e:
        log("SOLAR ANALYSIS ERROR:", repr(e))
        return {"status": "error", "error": repr(e)}


async def create_quotation(quotation_information: dict, job_id: str) -> dict:
    """
    Generate the final solar quotation PPTX from the predefined template.
    job_id is the id of this quotation request (its charts are read from, and the PPTX is saved in, its own folder).

    Use only after bill analysis and solar analysis succeeded.
    Do not modify or invent quotation information.
    """
    try:
        path = pptx_generator(quotation_information, job_dir(job_id))  # normal function, not async
        return {"status": "quotation_created", "path": str(path)}

    except Exception as e:
        log("QUOTATION ERROR:", repr(e))
        return {"status": "error", "error": repr(e)}
