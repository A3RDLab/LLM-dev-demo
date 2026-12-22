"""python -m unittest -b tests.test_mcp"""
import json
import unittest

from function_call_and_agent_demo.mcp_client_agent_demo import self_check, stdio_session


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
