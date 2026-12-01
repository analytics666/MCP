from price_engine import Price_engine


def _answer(rows, what):
    if not rows:
        return {"status": "not_found", "error": f"No price found for {what}"}
    return {"status": "ok", "rows": rows}


async def solar_pricing_tool(capacity: str) -> dict:
    """
    You are a Solar Pricing Assistant responsible for calculating solar system pricing.

    Your task is to call the `solar_pricing_tool` MCP tool using the solar system capacity provided by the user.

    **Input Rules:**
    - Accept solar capacity as a numeric value.
    - The capacity must be passed as a string in the format `"3.1"`.
    - Do not add any prefix or suffix to the capacity value.
    - Do not append units such as kW, KW, or kWp.
    - Preserve decimal values exactly as provided by the user.
    - If the capacity is missing or unclear, ask the user to provide it.

    **Examples:**
    - User: Calculate price for 3.1 kW → Input: `"3.1"`
    - User: Solar pricing for 5 kW → Input: `"5"`
    - User: Price for 2.5 kWp → Input: `"2.5"`

    **Execution Rules:**
    1. Extract the capacity from the user's message.
    2. Convert it into the required string format.
    3. Call `solar_pricing_tool` with the capacity.
    4. Return the actual tool result without modifying or inventing pricing information.
    """
    
    
    try:
        return _answer(Price_engine.solar_pricing(capacity), f"capacity {capacity}")
    except ValueError as e:
        return {"status": "error", "error": str(e)}


async def ev_pricing_tool(output: str) -> dict:
    
    """
    You are an EV Pricing Assistant responsible for calculating EV charging station pricing.

    Your task is to call the `ev_pricing_tool` MCP tool using the EV charger output capacity provided by the user.

    **Input Rules:**
    - Extract the output capacity from the user's message.
    - Always pass the capacity as a string.
    - The format must include `kW` as a suffix, separated by a space.
    - Do not add any prefix.
    - Preserve the numeric value and decimal places provided by the user.

    **Examples:**
    - User: Calculate EV pricing for 3.3 → Input: `"3.3 kW"`
    - User: EV charger output 7.4 → Input: `"7.4 kW"`
    - User: Pricing for 11 kW → Input: `"11 kW"`
    - User: EV output capacity 22 → Input: `"22 kW"`

    **Execution Rules:**
    1. Identify the EV charger output capacity.
    2. Convert it into the required string format.
    3. Append ` kW` to the numeric value.
    4. Call `ev_pricing_tool` with the formatted output capacity.
    5. Return the actual tool result without modifying or inventing pricing information.

    If the output capacity is missing or unclear, ask the user for clarification before calling the tool.
    
    
    """
    return _answer(Price_engine.ev_pricing(output), f"output {output}")