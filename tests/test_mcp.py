from multi_mcp.client import mcp_client


def test_quotation_schema_over_stdio():
    async def inspect_tools():
        async with mcp_client._client().session("quotation") as session:
            result = await session.list_tools()
            schemas = {tool.name: tool.inputSchema for tool in result.tools}
            assert set(schemas) == {
                "analyze_bill", "continue_quotation", "generate_solar_analysis", "create_quotation"
            }
            for schema in schemas.values():
                assert "request_id" in schema["required"]
            result = await session.call_tool("analyze_bill", {
                "image_path": "does-not-exist.jpg", "request_id": "a" * 32,
            })
            assert result.structuredContent["status"] == "error"

    assert mcp_client.run_async(inspect_tools(), timeout=45) is None


def test_session_retired_only_on_connection_loss(monkeypatch):
    from types import SimpleNamespace

    from mcp.shared.exceptions import McpError
    from mcp.types import CONNECTION_CLOSED, ErrorData

    class Task:
        cancelled = False

        def cancel(self):
            self.cancelled = True

    task = Task()
    session = SimpleNamespace()
    monkeypatch.setattr(mcp_client, "_sessions", {"quotation": session})
    monkeypatch.setattr(mcp_client, "_tasks", {"quotation": task})
    mcp_client._retire_closed_session("quotation", session, TimeoutError())
    assert not task.cancelled
    assert mcp_client._sessions["quotation"] is session

    error = McpError(ErrorData(code=CONNECTION_CLOSED, message="Connection closed"))
    mcp_client._retire_closed_session("quotation", SimpleNamespace(), error)
    assert not task.cancelled
    mcp_client._retire_closed_session("quotation", session, error)
    assert task.cancelled
    assert "quotation" not in mcp_client._sessions
