import json
import re
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent / "data"

ev_pricing = pd.read_excel(DATA / "EV_Pricing.xlsx")
solar_pricing = pd.read_excel(DATA / "Solar_Pricing.xlsx")


def _rows(df):
    """DataFrame rows -> plain list of dicts (JSON safe)."""
    return json.loads(df.to_json(orient="records"))


class Price_engine:

    @staticmethod
    def ev_pricing(Output):
        output = str(Output).strip()
        if not output.lower().endswith("kw"):
            output += " kW"                     # "7.4" -> "7.4 kW"

        row = ev_pricing[ev_pricing["Output"].str.lower() == output.lower()]
        return _rows(row)

    @staticmethod
    def solar_pricing(capacity):
        # the tool gets text like "3.1"; the sheet holds numbers (3.7199999...) -> compare as numbers
        number = re.search(r"\d+(\.\d+)?", str(capacity))
        if number is None:
            raise ValueError(f"'{capacity}' is not a capacity, use a number like 3.1")

        sheet = solar_pricing["Installed Capacity (kWp)"].round(2)
        row = solar_pricing[sheet == round(float(number.group()), 2)]
        return _rows(row)
