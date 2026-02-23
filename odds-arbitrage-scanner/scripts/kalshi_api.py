"""
Kalshi API client for fetching prediction market data.

Kalshi is a US-regulated prediction market (CFTC-regulated exchange).
Public market data endpoints do not require authentication.
Prices are in cents (0-99), which we normalize to implied probabilities.
"""

import time
import logging
from typing import Optional

import requests

logger = logging.getLogger(__name__)

KALSHI_BASE_URL = "https://trading-api.kalshi.com/trade-api/v2"
CACHE_TTL = 60  # seconds
RATE_LIMIT_RPS = 10  # requests per second


class ResponseCache:
    """Simple in-memory cache with TTL expiration."""

    def __init__(self, ttl: int = CACHE_TTL):
        self.ttl = ttl
        self._cache: dict = {}

    def get(self, key: str):
        """Return cached value if not expired, else None."""
        entry = self._cache.get(key)
        if entry is None:
            return None
        value, timestamp = entry
        if time.time() - timestamp > self.ttl:
            del self._cache[key]
            return None
        return value

    def set(self, key: str, value):
        """Store a value with current timestamp."""
        self._cache[key] = (value, time.time())

    def clear(self):
        """Clear all cached entries."""
        self._cache.clear()


class TokenBucket:
    """Token bucket rate limiter."""

    def __init__(self, rate: float = RATE_LIMIT_RPS):
        self.rate = rate
        self.tokens = rate
        self.max_tokens = rate
        self._last_refill = time.time()

    def acquire(self):
        """Block until a token is available."""
        now = time.time()
        elapsed = now - self._last_refill
        self.tokens = min(self.max_tokens, self.tokens + elapsed * self.rate)
        self._last_refill = now

        if self.tokens < 1.0:
            wait_time = (1.0 - self.tokens) / self.rate
            time.sleep(wait_time)
            self.tokens = 0.0
            self._last_refill = time.time()
        else:
            self.tokens -= 1.0


class KalshiAPI:
    """Client for the Kalshi prediction market public API."""

    def __init__(self):
        self.base_url = KALSHI_BASE_URL
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "odds-arbitrage-scanner/1.0",
        })
        self.cache = ResponseCache(ttl=CACHE_TTL)
        self.rate_limiter = TokenBucket(rate=RATE_LIMIT_RPS)

    def _request(self, method: str, endpoint: str, params: Optional[dict] = None,
                 use_cache: bool = True) -> dict:
        """
        Make a rate-limited, cached API request.

        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path (e.g., '/events')
            params: Query parameters
            use_cache: Whether to use response cache (default True)

        Returns:
            Parsed JSON response dict.

        Raises:
            requests.exceptions.HTTPError: On 4xx/5xx responses.
            RuntimeError: On persistent failures.
        """
        cache_key = f"{method}:{endpoint}:{params}"
        if use_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached

        self.rate_limiter.acquire()

        url = f"{self.base_url}{endpoint}"
        try:
            response = self.session.request(method, url, params=params, timeout=15)
            response.raise_for_status()
            data = response.json()

            if use_cache:
                self.cache.set(cache_key, data)

            return data

        except requests.exceptions.HTTPError as e:
            logger.error("Kalshi API HTTP error on %s: %s", endpoint, e)
            raise
        except requests.exceptions.RequestException as e:
            logger.error("Kalshi API request failed on %s: %s", endpoint, e)
            raise RuntimeError(f"Kalshi API request failed: {e}") from e

    def get_events(self, category: str = "sports") -> list:
        """
        Get open events, optionally filtered by category.

        Args:
            category: Event category to filter (default 'sports').

        Returns:
            List of event dicts.
        """
        params = {"status": "open"}
        if category:
            params["category"] = category
        data = self._request("GET", "/events", params=params)
        return data.get("events", [])

    def get_event_markets(self, event_ticker: str) -> list:
        """
        Get all markets for a specific event.

        Args:
            event_ticker: The event ticker string.

        Returns:
            List of market dicts for the event.
        """
        data = self._request("GET", f"/events/{event_ticker}/markets")
        return data.get("markets", [])

    def get_market(self, ticker: str) -> dict:
        """
        Get detailed market data for a single market.

        Args:
            ticker: The market ticker string.

        Returns:
            Market dict with yes_price, no_price, volume, etc.
        """
        data = self._request("GET", f"/markets/{ticker}")
        return data.get("market", data)

    def search_markets(self, query: str) -> list:
        """
        Search markets by query string.

        Args:
            query: Search text to match against market titles.

        Returns:
            List of matching market dicts.
        """
        data = self._request("GET", "/markets", params={"query": query, "status": "open"})
        return data.get("markets", [])

    @staticmethod
    def normalize_price(cents: int) -> float:
        """
        Convert Kalshi price in cents to implied probability.

        Kalshi prices are 0-99 cents. A price of 65 means 65% implied
        probability.

        Args:
            cents: Price in cents (0-99).

        Returns:
            Implied probability as a float (0.0-1.0).
        """
        if cents is None:
            return 0.0
        return round(cents / 100.0, 4)

    def get_market_probability(self, ticker: str) -> dict:
        """
        Get a market's implied probabilities.

        Returns:
            Dict with 'yes_prob', 'no_prob', 'volume', 'ticker', 'title'.
        """
        market = self.get_market(ticker)
        yes_price = market.get("yes_price", market.get("yes_bid", 0))
        no_price = market.get("no_price", market.get("no_bid", 0))
        volume = market.get("volume", 0)

        return {
            "platform": "kalshi",
            "ticker": ticker,
            "title": market.get("title", ""),
            "yes_prob": self.normalize_price(yes_price),
            "no_prob": self.normalize_price(no_price),
            "volume": volume,
        }
