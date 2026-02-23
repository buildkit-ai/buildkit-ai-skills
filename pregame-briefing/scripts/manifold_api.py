"""
Manifold Markets API client for crowd prediction probabilities.

Fetches prediction market data from Manifold Markets to provide
crowd-sourced win probabilities for upcoming games. No API key required.
"""

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import requests

logger = logging.getLogger(__name__)

MANIFOLD_BASE_URL = "https://api.manifold.markets/v0"
DEFAULT_TIMEOUT = 15
CACHE_TTL_SECONDS = 120  # 2 minutes
CACHE_DIR = Path.home() / ".pregame_briefing" / "manifold_cache"


class ResponseCache:
    """Simple file-based cache for Manifold API responses."""

    def __init__(self, cache_dir: Optional[str] = None, ttl: int = CACHE_TTL_SECONDS):
        self.cache_dir = Path(cache_dir) if cache_dir else CACHE_DIR
        self.ttl = ttl
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _cache_key(self, identifier: str) -> str:
        """Generate a filesystem-safe cache key."""
        safe = identifier.lower().replace(" ", "_").replace("/", "_").replace('"', "")
        return safe[:80]

    def _cache_path(self, key: str) -> Path:
        """Get the file path for a cache key."""
        return self.cache_dir / f"{key}.json"

    def get(self, identifier: str) -> Optional[dict]:
        """
        Retrieve cached response if still fresh.

        Returns:
            Cached dict, or None if cache miss.
        """
        key = self._cache_key(identifier)
        path = self._cache_path(key)

        if not path.exists():
            return None

        try:
            with open(path, "r") as f:
                cached = json.load(f)

            cached_at = cached.get("cached_at", "")
            if cached_at:
                cached_time = datetime.fromisoformat(cached_at)
                age = (datetime.now(timezone.utc) - cached_time).total_seconds()
                if age < self.ttl:
                    logger.debug("Manifold cache hit for '%s' (age: %.0fs)", identifier, age)
                    return cached.get("data")
                else:
                    logger.debug("Manifold cache expired for '%s' (age: %.0fs)", identifier, age)

        except (json.JSONDecodeError, IOError, ValueError) as e:
            logger.warning("Manifold cache read error for '%s': %s", identifier, e)

        return None

    def set(self, identifier: str, data):
        """Store a response in the cache."""
        key = self._cache_key(identifier)
        path = self._cache_path(key)

        try:
            with open(path, "w") as f:
                json.dump({
                    "cached_at": datetime.now(timezone.utc).isoformat(),
                    "identifier": identifier,
                    "data": data,
                }, f)
        except IOError as e:
            logger.warning("Manifold cache write error for '%s': %s", identifier, e)


class ManifoldClient:
    """
    Client for the Manifold Markets API.

    Fetches prediction market data including probabilities, trading volume,
    and liquidity pools. No API key required for read operations.
    """

    def __init__(self, cache_dir: Optional[str] = None, cache_ttl: int = CACHE_TTL_SECONDS):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "pregame-briefing/1.0",
            "Accept": "application/json",
        })
        self.cache = ResponseCache(cache_dir=cache_dir, ttl=cache_ttl)

    def search_markets(self, term: str, limit: int = 20) -> list:
        """
        Search for prediction markets by term.

        Args:
            term: Search query string.
            limit: Maximum number of markets to return.

        Returns:
            List of market dicts.
        """
        # Check cache
        cache_key = f"search_{term}_{limit}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached

        url = f"{MANIFOLD_BASE_URL}/search-markets"
        params = {
            "term": term,
            "limit": limit,
        }

        logger.info("Searching Manifold markets for: %s", term)

        try:
            response = self.session.get(url, params=params, timeout=DEFAULT_TIMEOUT)
            response.raise_for_status()
            markets = response.json()
        except requests.exceptions.RequestException as e:
            logger.error("Failed to search Manifold markets for '%s': %s", term, e)
            return []

        # Normalize the results
        if not isinstance(markets, list):
            markets = []

        self.cache.set(cache_key, markets)
        return markets

    def get_market(self, id_or_slug: str) -> Optional[dict]:
        """
        Get a specific market by ID or slug.

        Args:
            id_or_slug: Market ID or slug.

        Returns:
            Market dict with probability, pool, volume, etc. or None.
        """
        cache_key = f"market_{id_or_slug}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached

        url = f"{MANIFOLD_BASE_URL}/market/{id_or_slug}"

        logger.info("Fetching Manifold market: %s", id_or_slug)

        try:
            response = self.session.get(url, timeout=DEFAULT_TIMEOUT)
            response.raise_for_status()
            market = response.json()
        except requests.exceptions.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                logger.warning("Manifold market not found: %s", id_or_slug)
                return None
            logger.error("Failed to fetch Manifold market '%s': %s", id_or_slug, e)
            return None
        except requests.exceptions.RequestException as e:
            logger.error("Failed to fetch Manifold market '%s': %s", id_or_slug, e)
            return None

        self.cache.set(cache_key, market)
        return market

    def get_market_by_slug(self, slug: str) -> Optional[dict]:
        """
        Get a specific market by its slug.

        Args:
            slug: Market slug (URL-friendly identifier).

        Returns:
            Market dict or None if not found.
        """
        cache_key = f"slug_{slug}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached

        url = f"{MANIFOLD_BASE_URL}/slug/{slug}"

        logger.info("Fetching Manifold market by slug: %s", slug)

        try:
            response = self.session.get(url, timeout=DEFAULT_TIMEOUT)
            response.raise_for_status()
            market = response.json()
        except requests.exceptions.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                logger.warning("Manifold market not found for slug: %s", slug)
                return None
            logger.error("Failed to fetch Manifold market by slug '%s': %s", slug, e)
            return None
        except requests.exceptions.RequestException as e:
            logger.error("Failed to fetch Manifold market by slug '%s': %s", slug, e)
            return None

        self.cache.set(cache_key, market)
        return market

    def find_game_market(self, team_a: str, team_b: str) -> Optional[dict]:
        """
        Search for a prediction market for a specific game matchup.

        Tries multiple search strategies to find the most relevant market:
        1. Search for "team_a vs team_b"
        2. Search for "team_b vs team_a"
        3. Search for both team names together

        Args:
            team_a: First team name.
            team_b: Second team name.

        Returns:
            Best matching market dict with probability, or None if not found.
        """
        search_terms = [
            f"{team_a} vs {team_b}",
            f"{team_b} vs {team_a}",
            f"{team_a} {team_b}",
        ]

        for term in search_terms:
            markets = self.search_markets(term, limit=10)

            for market in markets:
                # Filter for binary markets with a probability
                if market.get("outcomeType") != "BINARY":
                    continue

                question = market.get("question", "").lower()
                team_a_lower = team_a.lower()
                team_b_lower = team_b.lower()

                # Check if both team names appear in the question
                if team_a_lower in question and team_b_lower in question:
                    return {
                        "id": market.get("id"),
                        "slug": market.get("slug"),
                        "question": market.get("question"),
                        "probability": market.get("probability"),
                        "pool": market.get("pool"),
                        "volume": market.get("volume"),
                        "totalLiquidity": market.get("totalLiquidity"),
                        "url": market.get("url", f"https://manifold.markets/{market.get('creatorUsername', '')}/{market.get('slug', '')}"),
                        "createdTime": market.get("createdTime"),
                        "closeTime": market.get("closeTime"),
                    }

                # Also try partial matching (last word of team name)
                team_a_parts = team_a_lower.split()
                team_b_parts = team_b_lower.split()
                if team_a_parts and team_b_parts:
                    a_nick = team_a_parts[-1]
                    b_nick = team_b_parts[-1]
                    if a_nick in question and b_nick in question:
                        return {
                            "id": market.get("id"),
                            "slug": market.get("slug"),
                            "question": market.get("question"),
                            "probability": market.get("probability"),
                            "pool": market.get("pool"),
                            "volume": market.get("volume"),
                            "totalLiquidity": market.get("totalLiquidity"),
                            "url": market.get("url", f"https://manifold.markets/{market.get('creatorUsername', '')}/{market.get('slug', '')}"),
                            "createdTime": market.get("createdTime"),
                            "closeTime": market.get("closeTime"),
                        }

        logger.info("No Manifold market found for %s vs %s", team_a, team_b)
        return None
