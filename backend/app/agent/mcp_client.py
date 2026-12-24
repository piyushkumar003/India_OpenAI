import json
from typing import Any, Dict, List, Optional
import httpx


class AuthenticatedMCPClient:
    """Calls the /mcp Streamable HTTP endpoint with the user's Bearer token."""

    def __init__(self, base_url: str, token: str, asgi_app: Any = None):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.asgi_app = asgi_app
        self._req_id = 0

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    async def _rpc(self, method: str, params: Optional[dict] = None) -> dict:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        payload = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
            "params": params or {},
        }
        if self.asgi_app is not None:
            transport = httpx.ASGITransport(app=self.asgi_app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver", follow_redirects=True) as client:
                resp = await client.post("/mcp", headers=headers, json=payload, timeout=15.0)
        else:
            async with httpx.AsyncClient(follow_redirects=True) as client:
                resp = await client.post(f"{self.base_url}/mcp", headers=headers, json=payload, timeout=15.0)

        resp.raise_for_status()
        data = resp.json()
        return data.get("result", {})

    async def list_tools(self) -> List[dict]:
        res = await self._rpc("tools/list")
        return res.get("tools", [])

    async def call_tool(self, name: str, arguments: Optional[dict] = None) -> dict:
        res = await self._rpc("tools/call", {"name": name, "arguments": arguments or {}})
        content = res.get("content", [])
        if content and isinstance(content, list):
            text = content[0].get("text", "{}")
            try:
                return json.loads(text)
            except Exception:
                return {"raw": text}
        return res
