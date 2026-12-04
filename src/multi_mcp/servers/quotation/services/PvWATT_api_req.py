import asyncio
import os

import requests
from dotenv import load_dotenv

load_dotenv()

PvWATT_API_KEY = os.getenv("PvWATT_API_KEY")
# url = "https://developer.nlr.gov/api/pvwatts/v8.json"

async def request_info(city, required_capacity):
    
    if not PvWATT_API_KEY:
        raise RuntimeError("PvWATT_API_KEY is missing - add it to the .env file")

    url = "https://developer.nlr.gov/api/pvwatts/v8.json"
    
    params = {
        "format":"json",
        "api_key": PvWATT_API_KEY,
        "system_capacity": required_capacity,
        "module_type": 0,
        "losses": 14,
        "array_type": 1,
        "tilt": 16,
        "azimuth": 180,
        "lat": 16.85,
        "lon": 74.58,
        "timeframe": "monthly",
        "city":city,
        "dc_ac_ratio":1.2
    }

    # requests is blocking: run it in a thread, so the quotation server keeps answering other users
    response = await asyncio.to_thread(requests.get, url, params=params, timeout=30)

    if response.status_code != 200:
        # do not raise_for_status(): its message contains the URL including the api_key
        raise RuntimeError(f"PVWatts request failed ({response.status_code}): {response.text[:200]}")

    return response
