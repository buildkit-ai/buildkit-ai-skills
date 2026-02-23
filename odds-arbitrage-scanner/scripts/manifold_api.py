"""
Manifold Markets API client for fetching prediction market data.

Manifold is a play-money prediction market with high liquidity and
crowd-wisdom calibration. We use it as a calibration signal: if Manifold
consensus significantly disagrees with Kalshi/Polymarket, the real-money
markets may be mispriced.

Public data does not require authentication.
The probability field is already 0-1.
"""

import time
import logging
from typing import Optional

import requests

logger = logging.getLogger(__name__)

MANIFOLD_BASE_URL = "https://api.manifold.markets/v0"
CACHE_TTL = 120  # Manifold updates slower; 2-minute cache

# Sports-related search terms for finding relevant markets
SPORTS_SEARCH_TERMS = [
    "NBA", "NFL", "MLB", "NHL", "soccer", "football",
    "Super Bowl", "World Series", "Stanley Cup", "World Cup",
    "championship", "playoff", "finals", "win", "defeat",
]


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


class ManifoldAPI:
    """Client for the Manifold Markets public API."""

    def __init__(self):
        self.base_url = MANIFOLD_BASE_URL
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "odds-arbitrage-scanner/1.0",
        })
        self.cache = ResponseCache(ttl=CACHE_TTL)

    def _request(self, method: str, endpoint: str, params: Optional[dict] = None,
                 use_cache: bool = True):
        """
        Make a cached API request.

        Args:
            method: HTTP method.
            endpoint: API endpoint path.
            params: Query parameters.
            use_cache: Whether to use response cache.

        Returns:
            Parsed JSON response (dict or list).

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
            logger.error("Manifold API HTTP error on %s: %s", endpoint, e)
            raise
        except requests.exceptions.RequestException as e:
            logger.error("Manifold API request failed on %s: %s", endpoint, e)
            raise RuntimeError(f"Manifold API request failed: {e}") from e

    def get_markets(self, term: Optional[str] = None, sort: str = "liquidity",
                    limit: int = 50) -> list:
        """
        Search for markets with optional text filter.

        Args:
            term: Search term to filter markets.
            sort: Sort order ('liquidity', 'newest', 'close-date', etc.).
            limit: Maximum number of results (default 50).

        Returns:
            List of market dicts.
        """
        params = {"sort": sort, "limit": limit}
        if term:
            params["term"] = term
        data = self._request("GET", "/search-markets", params=params)
        if isinstance(data, list):
            return data
        return data.get("markets", data.get("data", []))

    def get_market(self, slug_or_id: str) -> dict:
        """
        Get detailed market data by slug or ID.

        Args:
            slug_or_id: Market slug or unique ID.

        Returns:
            Market dict with probability, pool, volume, etc.
        """
        data = self._request("GET", f"/market/{slug_or_id}")
        return data

    def get_market_by_slug(self, slug: str) -> dict:
        """
        Get market data by its URL slug.

        Args:
            slug: Market slug (the URL-friendly name).

        Returns:
            Market dict.
        """
        data = self._request("GET", f"/slug/{slug}")
        return data

    def search_sports_markets(self) -> list:
        """
        Search for sports-related prediction markets.

        Queries multiple sports terms and deduplicates results.

        Returns:
            List of unique sports-related market dicts.
        """
        seen_ids = set()
        results = []

        for term in SPORTS_SEARCH_TERMS:
            try:
                markets = self.get_markets(term=term, limit=20)
                for market in markets:
                    market_id = market.get("id", "")
                    if market_id and market_id not in seen_ids:
                        seen_ids.add(market_id)
                        results.append(market)
            except Exception as e:
                logger.warning("Manifold search failed for term '%s': %s", term, e)
                continue

        return results

    @staticmethod
    def extract_probability(market: dict) -> dict:
        """
        Extract implied probability from a Manifold market.

        Manifold's probability field is already 0-1.

        Args:
            market: Market dict from the API.

        Returns:
            Dict with 'yes_prob', 'no_prob', 'volume', 'id', 'title', 'url'.
        """
        prob = market.get("probability", 0.0)
        volume = market.get("volume", market.get("totalLiquidity", 0))
        pool = market.get("pool", {})

        return {
            "platform": "manifold",
            "id": market.get("id", ""),
            "slug": market.get("slug", ""),
            "title": market.get("question", market.get("title", "")),
            "yes_prob": round(float(prob), 4),
            "no_prob": round(1.0 - float(prob), 4),
            "volume": volume,
            "pool": pool,
            "url": market.get("url", ""),
        }
