from fastmcp import FastMCP
from tools import solar_pricing_tool, ev_pricing_tool

mcp = FastMCP("Pricing mcp")

mcp.tool(solar_pricing_tool)
mcp.tool(ev_pricing_tool)

if __name__ == "__main__":
    mcp.run(transport="stdio")