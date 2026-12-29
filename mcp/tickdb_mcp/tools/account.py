"""Read-only API key subscription tools."""

from mcp.server.fastmcp import FastMCP

import tickdb_mcp.client as api


def register(mcp: FastMCP) -> None:

    @mcp.tool()
    async def get_api_key_subscriptions() -> dict:
        """Query API key subscriptions and expiration information without website login.

        Uses the authenticated account. No tool arguments are required.
        Data includes server_time, total and api_keys. Records include key_prefix,
        name, plan, status, expires_at, remaining_seconds and created_at.
        Use server_time to assess expiration. If no expiry is set, expires_at
        and remaining_seconds are null. Expired keys have zero remaining seconds.
        To inspect current WebSocket registrations use get_connection_subscriptions.
        """
        return await api.get("/v1/apikeys/subscriptions")

    @mcp.tool()
    async def get_connection_subscriptions() -> dict:
        """List current WebSocket connections and subscriptions for the authenticated API key.

        Read-only. Does not open a socket or subscribe. Each connection may have no
        subscriptions, individual symbol/type entries or whole-market universe entries.
        The subscription count includes subscribing and subscribed entries. Registration
        does not guarantee delivery. On HTTP 503 retain the last known state and retry.
        For plans and expiry use get_api_key_subscriptions.
        """
        return await api.get("/v1/connections/subscriptions")
