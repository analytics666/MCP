from fastmcp import FastMCP

from tools import search

mcp = FastMCP("RAG mcp")

mcp.tool(search)

if __name__ == "__main__":
    mcp.run(transport="stdio")
