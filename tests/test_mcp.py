"""python -m unittest -b tests.test_mcp"""
import io
import json
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from unittest.mock import patch

import httpx
from mcp.client.streamable_http import streamablehttp_client

from function_call_and_agent_demo import mcp_client_agent_demo as client
from function_call_and_agent_demo.langgraph_demo.langgraph_agent_scaffold import replay
from function_call_and_agent_demo.mcp_client_agent_demo import self_check, stdio_session
from function_call_and_agent_demo.mcp_server_demo import make_server


class MCPTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_queries_match_remote(self):
        await self_check("SZ-001")

    async def test_case_scope_and_verification(self):
        async with stdio_session("SZ-004") as session:
            # SZ-004 未核验，SZ-001 已核验但不属于当前坐席会话。
            for case_id in ("SZ-004", "SZ-001"):
                for name in ("lookup_access", "lookup_outage", "lookup_order"):
                    reply = await session.call_tool(name, {"case_id": case_id})
                    self.assertFalse(reply.isError)
                    result = json.loads(reply.content[0].text)
                    self.assertEqual(set(result), {"code", "message"})
                    self.assertEqual(result["code"], 403)

    async def test_http_client_checks_case_before_model(self):
        # 内存中的 Streamable HTTP 服务，模拟模型始终尝试读取 SZ-001。
        app = make_server("SZ-001").streamable_http_app()

        def local_transport(url):
            def factory(**kwargs):
                return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), **kwargs)
            return streamablehttp_client(url, httpx_client_factory=factory)

        args = Namespace(case="SZ-002", mcp_url="http://127.0.0.1:8000/mcp",
                         api_key=True, model="mock", base_url="", query="请核对接入和在途单。")
        async with app.router.lifespan_context(app):
            with patch.object(client, "streamablehttp_client", local_transport), \
                    patch.object(client, "ChatOpenAI", return_value=replay("SZ-001")) as model:
                with redirect_stdout(io.StringIO()) as output:
                    await client.online(args)
                model.assert_not_called()
                self.assertIn('"code": 403', output.getvalue())
                self.assertNotIn("H001", output.getvalue())
                self.assertNotIn("WO-501", output.getvalue())

                args.case = "SZ-001"
                with redirect_stdout(io.StringIO()) as output:
                    await client.online(args)
                model.assert_called_once()
                self.assertIn("WO-501", output.getvalue())
