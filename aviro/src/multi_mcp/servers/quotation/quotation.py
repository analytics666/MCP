from fastmcp import FastMCP

from tools import (
    analyze_bill,
    generate_solar_analysis,
    create_quotation,
    continue_quotation
)

mcp = FastMCP("Solar Quotation Server")

mcp.tool(analyze_bill)
mcp.tool(continue_quotation)
mcp.tool(generate_solar_analysis)
mcp.tool(create_quotation)

if __name__ == "__main__":
    mcp.run(transport="stdio")