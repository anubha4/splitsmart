"""Currency conversion using the free Frankfurter exchange-rate API (no API key).

Docs: https://frankfurter.dev/docs/
Rates are cached in memory for an hour, so we do not call the API for every request.
"""
import time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import httpx

RATE_URL = "https://api.frankfurter.dev/v2/rate/{base}/{quote}"
REQUEST_TIMEOUT_SECONDS = 5.0
CACHE_TTL_SECONDS = 3600

# {"USD/INR": (time_saved, rate)}
_cache: dict[str, tuple[float, Decimal]] = {}


class CurrencyError(Exception):
    """Base class for currency problems."""


class UnsupportedCurrency(CurrencyError):
    """The API does not know this currency code."""


class RateServiceUnavailable(CurrencyError):
    """The external API is down, too slow, or returned something unexpected."""


def get_rate(base: str, quote: str = "INR") -> Decimal:
    """How many `quote` units one `base` unit is worth."""
    base, quote = base.upper(), quote.upper()
    if base == quote:
        return Decimal(1)

    key = f"{base}/{quote}"
    cached = _cache.get(key)
    if cached and time.monotonic() - cached[0] < CACHE_TTL_SECONDS:
        return cached[1]

    try:
        response = httpx.get(
            RATE_URL.format(base=base, quote=quote), timeout=REQUEST_TIMEOUT_SECONDS
        )
    except httpx.HTTPError as error:  # timeout, connection refused, DNS failure...
        raise RateServiceUnavailable("Exchange rate service is not reachable") from error

    if response.status_code in (400, 404, 422):
        raise UnsupportedCurrency(f"Unsupported currency: {base}")
    if response.status_code != 200:
        raise RateServiceUnavailable(f"Exchange rate service returned {response.status_code}")

    try:
        rate = Decimal(str(response.json()["rate"]))
    except (ValueError, KeyError, TypeError, InvalidOperation) as error:
        raise RateServiceUnavailable("Unexpected response from exchange rate service") from error

    _cache[key] = (time.monotonic(), rate)
    return rate


def convert_to_paise(amount: Decimal, base: str, quote: str = "INR") -> tuple[Decimal, int]:
    """Convert `amount` of `base` currency to INR paise. Returns (rate, paise)."""
    rate = get_rate(base, quote)
    paise = (amount * rate * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return rate, int(paise)
