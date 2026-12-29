"""US option discovery and snapshot tools."""

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

import tickdb_mcp.client as api

Underlying = Annotated[str, Field(
    min_length=1, max_length=64, pattern=r"^[^/,:\s]+$",
    description="One US option underlying from get_available_symbols, e.g. NVDA or SPY.",
)]
Side = Annotated[Literal["call", "put"] | None, Field(description="call or put. Omit for both.")]
Expiry = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
Strike = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
ExpirationDate = Annotated[Expiry | None, Field(description="Exact YYYY-MM-DD, exclusive of a date range.")]
ExpirationDateFrom = Annotated[Expiry | None, Field(description="Earliest expiry, inclusive YYYY-MM-DD.")]
ExpirationDateTo = Annotated[Expiry | None, Field(description="Latest expiry, inclusive YYYY-MM-DD.")]
StrikePrice = Annotated[Strike | None, Field(description="Exact nonnegative strike, exclusive of a strike range.")]
StrikePriceMin = Annotated[Strike | None, Field(description="Inclusive minimum strike.")]
StrikePriceMax = Annotated[Strike | None, Field(description="Inclusive maximum strike.")]
ContractList = Annotated[list[str], Field(min_length=1, max_length=50)]
_CONTRACT = re.compile(r"[A-Za-z0-9.]{1,16}[0-9]{6}[CPcp][0-9]{8}")


def contract_codes(symbols: str | list[str], *, maximum: int = 50) -> str:
    """Normalize the OpenAPI list and the comma-separated HTTP representation."""
    codes = symbols.split(",") if isinstance(symbols, str) else symbols
    if not 1 <= len(codes) <= maximum or any(not _CONTRACT.fullmatch(code.strip()) for code in codes):
        raise ValueError(f"Expected 1 to {maximum} full option contract codes, counting duplicates")
    return ",".join(code.strip() for code in codes)


def _filters(
    symbol: str, contract_type: str | None, expiration_date: str | None,
    expiration_date_from: str | None, expiration_date_to: str | None,
    strike_price: Decimal | None, strike_price_min: Decimal | None, strike_price_max: Decimal | None,
) -> dict:
    if _CONTRACT.fullmatch(symbol):
        raise ValueError("Use the underlying symbol for a directory or chain, e.g. NVDA")
    for value in (expiration_date, expiration_date_from, expiration_date_to):
        if value is not None:
            date.fromisoformat(value)
    if expiration_date and (expiration_date_from or expiration_date_to):
        raise ValueError("Use expiration_date or a date range, never both")
    if expiration_date_from and expiration_date_to and expiration_date_from > expiration_date_to:
        raise ValueError("expiration_date_from must not exceed expiration_date_to")
    if strike_price is not None and (strike_price_min is not None or strike_price_max is not None):
        raise ValueError("Use strike_price or a strike range, never both")
    if strike_price_min is not None and strike_price_max is not None and strike_price_min > strike_price_max:
        raise ValueError("strike_price_min must not exceed strike_price_max")
    return {
        "symbol": symbol, "contract_type": contract_type, "expiration_date": expiration_date,
        "expiration_date_from": expiration_date_from, "expiration_date_to": expiration_date_to,
        "strike_price": strike_price, "strike_price_min": strike_price_min,
        "strike_price_max": strike_price_max,
    }


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def get_option_contracts(
        symbol: Underlying,
        contract_type: Side = None,
        expiration_date: ExpirationDate = None,
        expiration_date_from: ExpirationDateFrom = None,
        expiration_date_to: ExpirationDateTo = None,
        strike_price: StrikePrice = None,
        strike_price_min: StrikePriceMin = None,
        strike_price_max: StrikePriceMax = None,
        expired: Annotated[bool | None, Field(description="True for expired contracts. Defaults to false (unexpired).")] = None,
        limit: Annotated[int | None, Field(ge=1, le=1000, description="Page size 1–1000, default 100.")] = None,
        offset: Annotated[int | None, Field(ge=0, le=20000, description="Contracts to skip, 0–20000. Default 0.")] = None,
    ) -> dict:
        """Find US option contracts by underlying, expiry, strike and side.

        data.products[].symbol is the full code. underlying_symbol identifies the
        underlying even when roots differ. Increase offset by data.pagination.count
        until empty or total reached. Narrow the filters before exceeding offset 20000.
        """
        filters = _filters(
            symbol, contract_type, expiration_date, expiration_date_from, expiration_date_to,
            strike_price, strike_price_min, strike_price_max,
        )
        return await api.get(
            "/v1/market/options/contracts", **filters, expired=expired, limit=limit, offset=offset,
        )

    @mcp.tool()
    async def get_option_snapshots(
        symbols: Annotated[str | ContractList, Field(
            description="1–50 full option codes as a comma-separated string or list, e.g. NVDA270104C00132000. Duplicates count.",
        )],
    ) -> dict:
        """Get US option quotes, trades, Greeks, implied volatility and open interest.

        Match data[] by details.symbol even for one contract. Check top-level
        unavailable_symbols. Duplicates return once. Empty day or last_trade does
        not mean zero. Preserve timestamp_ns strings alongside millisecond timestamps.
        """
        return await api.get("/v1/market/options/snapshot", symbols=contract_codes(symbols))

    @mcp.tool()
    async def get_option_chain(
        symbol: Underlying,
        contract_type: Side = None,
        expiration_date: ExpirationDate = None,
        expiration_date_from: ExpirationDateFrom = None,
        expiration_date_to: ExpirationDateTo = None,
        strike_price: StrikePrice = None,
        strike_price_min: StrikePriceMin = None,
        strike_price_max: StrikePriceMax = None,
        limit: Annotated[int | None, Field(ge=1, le=250, description="Page size 1–250, default 100. Keep unchanged.")] = None,
        cursor: Annotated[str | None, Field(min_length=1, description="Omit on the first page. Reuse data.next_cursor verbatim.")] = None,
    ) -> dict:
        """Compare US option snapshots for one underlying, one page at a time.

        Read data.results[].details.symbol for the full contract. Pass data.next_cursor
        as cursor with unchanged filters and limit. An empty string marks the last page.
        """
        filters = _filters(
            symbol, contract_type, expiration_date, expiration_date_from, expiration_date_to,
            strike_price, strike_price_min, strike_price_max,
        )
        return await api.get("/v1/market/options/snapshot/chain", **filters, limit=limit, cursor=cursor)
