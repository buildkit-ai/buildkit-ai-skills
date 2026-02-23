"""
Google News RSS client for fetching sports news headlines.

Provides team-specific and matchup-specific news search via Google News
RSS feeds. No API key required -- uses the public RSS endpoint.
"""

import json
import logging
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus

import requests

logger = logging.getLogger(__name__)

GOOGLE_NEWS_RSS_URL = "https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
DEFAULT_TIMEOUT = 15
CACHE_TTL_SECONDS = 300  # 5 minutes
CACHE_DIR = Path.home() / ".pregame_briefing" / "news_cache"


class ResponseCache:
    """Simple file-based cache for news responses."""

    def __init__(self, cache_dir: Optional[str] = None, ttl: int = CACHE_TTL_SECONDS):
        self.cache_dir = Path(cache_dir) if cache_dir else CACHE_DIR
        self.ttl = ttl
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _cache_key(self, query: str) -> str:
        """Generate a filesystem-safe cache key from a query string."""
        # Simple hash-like key from the query
        safe = query.lower().replace(" ", "_").replace('"', "")
        # Truncate to avoid overly long filenames
        return safe[:80]

    def _cache_path(self, key: str) -> Path:
        """Get the file path for a cache key."""
        return self.cache_dir / f"{key}.json"

    def get(self, query: str) -> Optional[list]:
        """
        Retrieve cached news results if still fresh.

        Returns:
            List of news dicts, or None if cache miss.
        """
        key = self._cache_key(query)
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
                    logger.debug("News cache hit for '%s' (age: %.0fs)", query, age)
                    return cached.get("data")
                else:
                    logger.debug("News cache expired for '%s' (age: %.0fs)", query, age)

        except (json.JSONDecodeError, IOError, ValueError) as e:
            logger.warning("News cache read error for '%s': %s", query, e)

        return None

    def set(self, query: str, data: list):
        """Store news results in the cache."""
        key = self._cache_key(query)
        path = self._cache_path(key)

        try:
            with open(path, "w") as f:
                json.dump({
                    "cached_at": datetime.now(timezone.utc).isoformat(),
                    "query": query,
                    "data": data,
                }, f)
        except IOError as e:
            logger.warning("News cache write error for '%s': %s", query, e)


class GoogleNewsClient:
    """
    Client for Google News RSS feeds.

    Fetches and parses sports news headlines from Google News public
    RSS endpoint. No API key required.
    """

    def __init__(self, cache_dir: Optional[str] = None, cache_ttl: int = CACHE_TTL_SECONDS):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "pregame-briefing/1.0",
            "Accept": "application/rss+xml, application/xml, text/xml",
        })
        self.cache = ResponseCache(cache_dir=cache_dir, ttl=cache_ttl)

    def search(self, query: str, max_results: int = 10) -> list:
        """
        Search Google News RSS for a query.

        Args:
            query: Search query string.
            max_results: Maximum number of results to return.

        Returns:
            List of dicts with keys: title, link, published, source.
        """
        # Check cache first
        cached = self.cache.get(query)
        if cached is not None:
            return cached[:max_results]

        encoded_query = quote_plus(query)
        url = GOOGLE_NEWS_RSS_URL.format(query=encoded_query)

        logger.info("Fetching Google News RSS for: %s", query)

        try:
            response = self.session.get(url, timeout=DEFAULT_TIMEOUT)
            response.raise_for_status()
        except requests.exceptions.RequestException as e:
            logger.error("Failed to fetch Google News RSS for '%s': %s", query, e)
            return []

        articles = self._parse_rss(response.text)

        # Cache the full result set
        self.cache.set(query, articles)

        return articles[:max_results]

    def _parse_rss(self, xml_text: str) -> list:
        """
        Parse Google News RSS XML into a list of article dicts.

        Args:
            xml_text: Raw XML string from Google News RSS.

        Returns:
            List of dicts with keys: title, link, published, source.
        """
        articles = []

        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as e:
            logger.error("Failed to parse RSS XML: %s", e)
            return []

        # Google News RSS uses standard RSS 2.0 structure
        channel = root.find("channel")
        if channel is None:
            logger.warning("No <channel> element found in RSS feed")
            return []

        for item in channel.findall("item"):
            title_el = item.find("title")
            link_el = item.find("link")
            pub_date_el = item.find("pubDate")
            source_el = item.find("source")

            title = title_el.text.strip() if title_el is not None and title_el.text else ""
            link = link_el.text.strip() if link_el is not None and link_el.text else ""
            published = pub_date_el.text.strip() if pub_date_el is not None and pub_date_el.text else ""
            source = source_el.text.strip() if source_el is not None and source_el.text else ""

            if not title:
                continue

            articles.append({
                "title": title,
                "link": link,
                "published": published,
                "source": source,
            })

        return articles

    def get_team_news(self, team_name: str, max_results: int = 5) -> list:
        """
        Get recent news for a specific team.

        Args:
            team_name: Team name (e.g. "Los Angeles Lakers").
            max_results: Maximum number of results.

        Returns:
            List of news article dicts.
        """
        query = f"{team_name} sports news"
        return self.search(query, max_results=max_results)

    def get_matchup_news(self, team_a: str, team_b: str, max_results: int = 5) -> list:
        """
        Get recent news for a specific matchup between two teams.

        Args:
            team_a: First team name.
            team_b: Second team name.
            max_results: Maximum number of results.

        Returns:
            List of news article dicts.
        """
        query = f"{team_a} vs {team_b}"
        return self.search(query, max_results=max_results)
