"""
Polymarket API client for fetching prediction market data.

Polymarket is a decentralized prediction market built on Polygon.
Public market data endpoints do not require authentication.
Prices are already expressed as probabilities (0.00-1.00).
"""

import time
import logging
from typing import Optional

import requests

logger = logging.getLogger(__name__)

POLYMARKET_BASE_URL = "https://clob.polymarket.com"
CACHE_TTL = 60  # seconds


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


class PolymarketAPI:
    """Client for the Polymarket CLOB (Central Limit Order Book) API."""

    def __init__(self):
        self.base_url = POLYMARKET_BASE_URL
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "odds-arbitrage-scanner/1.0",
        })
        self.cache = ResponseCache(ttl=CACHE_TTL)

    def _request(self, method: str, endpoint: str, params: Optional[dict] = None,
                 use_cache: bool = True) -> dict:
        """
        Make a cached API request.

        Args:
            method: HTTP method.
            endpoint: API endpoint path.
            params: Query parameters.
            use_cache: Whether to use response cache.

        Returns:
            Parsed JSON response.

        Raises:
            requests.exceptions.HTTPError: On 4xx/5xx responses.
            RuntimeError: On persistent failures.
        """
        cache_key = f"{method}:{endpoint}:{params}"
        if use_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached

        url = f"{self.base_url}{endpoint}"
        try:
            response = self.session.request(method, url, params=params, timeout=15)
            response.raise_for_status()
            data = response.json()

            if use_cache:
                self.cache.set(cache_key, data)

            return data

        except requests.exceptions.HTTPError as e:
            logger.error("Polymarket API HTTP error on %s: %s", endpoint, e)
            raise
        except requests.exceptions.RequestException as e:
            logger.error("Polymarket API request failed on %s: %s", endpoint, e)
            raise RuntimeError(f"Polymarket API request failed: {e}") from e

    def get_markets(self, tag: str = "sports", active: bool = True) -> list:
        """
        Get markets, optionally filtered by tag.

        Args:
            tag: Tag to filter markets (e.g., 'sports').
            active: Only return active markets (default True).

        Returns:
            List of market dicts.
        """
        params = {}
        if tag:
            params["tag"] = tag
        if active:
            params["active"] = "true"
        data = self._request("GET", "/markets", params=params)
        if isinstance(data, list):
            return data
        return data.get("markets", data.get("data", []))

    def get_market(self, condition_id: str) -> dict:
        """
        Get detailed data for a single market by condition ID.

        Args:
            condition_id: The market's condition ID.

        Returns:
            Market dict with prices, volume, outcomes, etc.
        """
        data = self._request("GET", f"/markets/{condition_id}")
        return data

    def get_prices(self, token_id: str) -> dict:
        """
        Get current prices for a token.

        Args:
            token_id: The token ID to query prices for.

        Returns:
            Dict with price information.
        """
        data = self._request("GET", "/prices", params={"token_id": token_id})
        return data

    def search_markets(self, query: str) -> list:
        """
        Search markets by text query.

        Args:
            query: Search string to match against market titles/descriptions.

        Returns:
            List of matching market dicts.
        """
        params = {"query": query, "active": "true"}
        data = self._request("GET", "/markets", params=params)
        if isinstance(data, list):
            return data
        return data.get("markets", data.get("data", []))

    @staticmethod
    def extract_probability(market: dict) -> dict:
        """
        Extract implied probabilities from a Polymarket market.

        Polymarket prices are already 0.00-1.00 (probability format).

        Args:
            market: Market dict from the API.

        Returns:
            Dict with 'yes_prob', 'no_prob', 'volume', 'condition_id', 'title'.
        """
        # Polymarket outcomes are typically stored in tokens or outcomes list
        outcomes = market.get("outcomes", [])
        tokens = market.get("tokens", [])

        yes_prob = 0.0
        no_prob = 0.0

        if tokens and len(tokens) >= 2:
            yes_prob = float(tokens[0].get("price", 0.0))
            no_prob = float(tokens[1].get("price", 0.0))
        elif outcomes and len(outcomes) >= 2:
            yes_prob = float(outcomes[0].get("price", 0.0))
            no_prob = float(outcomes[1].get("price", 0.0))
        else:
            # Fallback: use top-level price fields
            yes_prob = float(market.get("yes_price", market.get("outcomePrices", [0.0, 0.0])[0]))
            no_price_candidates = market.get("outcomePrices", [0.0, 0.0])
            no_prob = float(no_price_candidates[1]) if len(no_price_candidates) > 1 else 1.0 - yes_prob

        volume = market.get("volume", market.get("volumeNum", 0))

        return {
            "platform": "polymarket",
            "condition_id": market.get("condition_id", market.get("conditionId", "")),
            "title": market.get("question", market.get("title", "")),
            "yes_prob": round(yes_prob, 4),
            "no_prob": round(no_prob, 4),
            "volume": volume,
        }
