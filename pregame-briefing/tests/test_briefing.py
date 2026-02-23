"""
Comprehensive tests for the pregame-briefing skill.

Covers: GoogleNewsClient (RSS parsing, caching), ManifoldClient (market search,
probability retrieval), PregameBriefing (orchestration, news context, prediction
integration), BriefingFormatter (text, JSON, markdown output), and edge cases.
"""

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock, patch

import pytest
import requests

# ---------------------------------------------------------------------------
# Import fixup: the parent directory name contains hyphens so we cannot use
# a normal dotted import.  We add the skill root to sys.path so that
# ``import scripts.briefing`` resolves correctly.
# ---------------------------------------------------------------------------
_SKILL_ROOT = str(Path(__file__).resolve().parent.parent)
if _SKILL_ROOT not in sys.path:
    sys.path.insert(0, _SKILL_ROOT)

# Set default env vars before importing modules that check them
os.environ.setdefault("SHIPP_API_KEY", "test-key-for-unit-tests")

from scripts.google_news import GoogleNewsClient, ResponseCache as NewsCache
from scripts.manifold_api import ManifoldClient, ResponseCache as ManifoldCache
from scripts.briefing import PregameBriefing, BriefingFormatter
from scripts.shipp_wrapper import ShippClient


# ---------------------------------------------------------------------------
# Helpers / Fixtures
# ---------------------------------------------------------------------------

SAMPLE_RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Test Feed</title>
    <item>
      <title>Lakers dominate Warriors in thrilling matchup</title>
      <link>https://example.com/article1</link>
      <pubDate>Mon, 18 Feb 2026 14:00:00 GMT</pubDate>
      <source url="https://espn.com">ESPN</source>
    </item>
    <item>
      <title>Warriors injury update: Curry questionable</title>
      <link>https://example.com/article2</link>
      <pubDate>Mon, 18 Feb 2026 12:00:00 GMT</pubDate>
      <source url="https://nba.com">NBA.com</source>
    </item>
    <item>
      <title>Preview: Lakers at Warriors tonight</title>
      <link>https://example.com/article3</link>
      <pubDate>Mon, 18 Feb 2026 10:00:00 GMT</pubDate>
      <source url="https://cbssports.com">CBS Sports</source>
    </item>
  </channel>
</rss>"""

SAMPLE_MANIFOLD_MARKETS = [
    {
        "id": "market1",
        "slug": "will-lakers-beat-warriors",
        "question": "Will the Lakers beat the Warriors tonight?",
        "outcomeType": "BINARY",
        "probability": 0.62,
        "pool": {"YES": 500, "NO": 300},
        "volume": 1200,
        "totalLiquidity": 800,
        "url": "https://manifold.markets/user/will-lakers-beat-warriors",
        "creatorUsername": "user",
        "createdTime": 1708200000000,
        "closeTime": 1708300000000,
    },
    {
        "id": "market2",
        "slug": "nba-mvp-2026",
        "question": "Who will win NBA MVP 2026?",
        "outcomeType": "MULTIPLE_CHOICE",
        "probability": None,
    },
]

SAMPLE_SCHEDULE_GAMES = [
    {
        "game_id": "nba-20260218-gsw-lal",
        "home_team": "Los Angeles Lakers",
        "away_team": "Golden State Warriors",
        "start_time": "2026-02-18T03:30:00Z",
        "venue": "Crypto.com Arena",
        "status": "scheduled",
    },
    {
        "game_id": "nba-20260218-bos-mia",
        "home_team": "Miami Heat",
        "away_team": "Boston Celtics",
        "start_time": "2026-02-18T00:30:00Z",
        "venue": "Kaseya Center",
        "status": "scheduled",
    },
]


def _mock_response(text="", status_code=200, json_data=None):
    """Create a mock requests.Response."""
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.text = text
    resp.raise_for_status = MagicMock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.exceptions.HTTPError(
            response=resp
        )
    if json_data is not None:
        resp.json.return_value = json_data
    return resp


def _make_briefing_result(num_games=1, with_news=True, with_prediction=True):
    """Build a sample briefing result dict for formatter tests."""
    games = []
    for i in range(num_games):
        game = {
            "matchup": {
                "home_team": f"Home Team {i}",
                "away_team": f"Away Team {i}",
                "label": f"Away Team {i} @ Home Team {i}",
                "start_time": "2026-02-18T03:30:00Z",
                "venue": f"Arena {i}",
                "game_id": f"game-{i}",
                "status": "scheduled",
                "sport": "nba",
            },
            "news": [],
            "prediction": None,
            "news_count": 0,
            "has_prediction": False,
        }

        if with_news:
            game["news"] = [
                {
                    "title": f"News headline {j} for game {i}",
                    "source": "ESPN",
                    "link": f"https://example.com/article-{i}-{j}",
                    "published": "Mon, 18 Feb 2026 14:00:00 GMT",
                }
                for j in range(3)
            ]
            game["news_count"] = 3

        if with_prediction:
            game["prediction"] = {
                "question": f"Will Home Team {i} beat Away Team {i}?",
                "probability": 0.65,
                "probability_pct": 65.0,
                "volume": 1500,
                "pool": {"YES": 800, "NO": 400},
                "url": f"https://manifold.markets/test/game-{i}",
                "source": "Manifold Markets",
            }
            game["has_prediction"] = True

        games.append(game)

    return {
        "sport": "nba",
        "date": "2026-02-18",
        "games": games,
        "total_games": num_games,
        "generated_at": "2026-02-18T15:00:00Z",
    }


# ---------------------------------------------------------------------------
# 1. Google News Client tests
# ---------------------------------------------------------------------------

class TestGoogleNewsClient:
    """Tests for GoogleNewsClient RSS parsing and caching."""

    def test_parse_rss_valid_xml(self, tmp_path):
        """Valid RSS XML is parsed into article dicts."""
        client = GoogleNewsClient(cache_dir=str(tmp_path))
        articles = client._parse_rss(SAMPLE_RSS_XML)
        assert len(articles) == 3
        assert articles[0]["title"] == "Lakers dominate Warriors in thrilling matchup"
        assert articles[0]["link"] == "https://example.com/article1"
        assert articles[0]["source"] == "ESPN"
        assert articles[0]["published"] == "Mon, 18 Feb 2026 14:00:00 GMT"

    def test_parse_rss_empty_xml(self, tmp_path):
        """Empty or missing channel returns empty list."""
        client = GoogleNewsClient(cache_dir=str(tmp_path))
        articles = client._parse_rss("<rss><channel></channel></rss>")
        assert articles == []

    def test_parse_rss_invalid_xml(self, tmp_path):
        """Invalid XML returns empty list without crashing."""
        client = GoogleNewsClient(cache_dir=str(tmp_path))
        articles = client._parse_rss("NOT VALID XML <><><>")
        assert articles == []

    def test_parse_rss_no_channel(self, tmp_path):
        """RSS with no channel element returns empty list."""
        client = GoogleNewsClient(cache_dir=str(tmp_path))
        articles = client._parse_rss("<rss></rss>")
        assert articles == []

    def test_parse_rss_skips_empty_title(self, tmp_path):
        """Items with empty titles are skipped."""
        xml = """<?xml version="1.0"?>
        <rss><channel>
            <item><title></title><link>http://x.com</link></item>
            <item><title>Real Article</title><link>http://y.com</link></item>
        </channel></rss>"""
        client = GoogleNewsClient(cache_dir=str(tmp_path))
        articles = client._parse_rss(xml)
        assert len(articles) == 1
        assert articles[0]["title"] == "Real Article"

    @patch("scripts.google_news.requests.Session.get")
    def test_search_fetches_and_parses(self, mock_get, tmp_path):
        """search() fetches RSS and returns parsed articles."""
        mock_get.return_value = _mock_response(text=SAMPLE_RSS_XML)
        client = GoogleNewsClient(cache_dir=str(tmp_path))
        articles = client.search("Lakers Warriors", max_results=2)
        assert len(articles) == 2
        assert articles[0]["title"] == "Lakers dominate Warriors in thrilling matchup"

    @patch("scripts.google_news.requests.Session.get")
    def test_search_uses_cache(self, mock_get, tmp_path):
        """Second call returns cached results without hitting the network."""
        mock_get.return_value = _mock_response(text=SAMPLE_RSS_XML)
        client = GoogleNewsClient(cache_dir=str(tmp_path))

        # First call populates cache
        articles1 = client.search("Lakers Warriors")
        assert mock_get.call_count == 1

        # Second call uses cache
        articles2 = client.search("Lakers Warriors")
        assert mock_get.call_count == 1  # not called again
        assert len(articles1) == len(articles2)

    @patch("scripts.google_news.requests.Session.get")
    def test_search_handles_network_error(self, mock_get, tmp_path):
        """Network errors return empty list gracefully."""
        mock_get.side_effect = requests.exceptions.ConnectionError("dns fail")
        client = GoogleNewsClient(cache_dir=str(tmp_path))
        articles = client.search("Lakers Warriors")
        assert articles == []

    @patch("scripts.google_news.requests.Session.get")
    def test_get_team_news(self, mock_get, tmp_path):
        """get_team_news formats query correctly."""
        mock_get.return_value = _mock_response(text=SAMPLE_RSS_XML)
        client = GoogleNewsClient(cache_dir=str(tmp_path))
        articles = client.get_team_news("Los Angeles Lakers", max_results=2)
        assert len(articles) == 2

    @patch("scripts.google_news.requests.Session.get")
    def test_get_matchup_news(self, mock_get, tmp_path):
        """get_matchup_news formats query correctly."""
        mock_get.return_value = _mock_response(text=SAMPLE_RSS_XML)
        client = GoogleNewsClient(cache_dir=str(tmp_path))
        articles = client.get_matchup_news("Lakers", "Warriors", max_results=3)
        assert len(articles) == 3


class TestNewsCacheUnit:
    """Tests for Google News ResponseCache."""

    def test_cache_miss(self, tmp_path):
        """Returns None on cache miss."""
        cache = NewsCache(cache_dir=str(tmp_path), ttl=300)
        assert cache.get("nonexistent query") is None

    def test_cache_set_and_get(self, tmp_path):
        """Data round-trips through set/get."""
        cache = NewsCache(cache_dir=str(tmp_path), ttl=300)
        data = [{"title": "Test", "link": "http://test.com"}]
        cache.set("test query", data)
        result = cache.get("test query")
        assert result == data

    def test_cache_expired(self, tmp_path):
        """Returns None when TTL has elapsed."""
        cache = NewsCache(cache_dir=str(tmp_path), ttl=1)
        data = [{"title": "Test"}]
        cache.set("test query", data)

        # Manually back-date the cached_at timestamp
        key = cache._cache_key("test query")
        path = cache._cache_path(key)
        with open(path, "r") as f:
            cached = json.load(f)
        old_time = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
        cached["cached_at"] = old_time
        with open(path, "w") as f:
            json.dump(cached, f)

        assert cache.get("test query") is None


# ---------------------------------------------------------------------------
# 2. Manifold Client tests
# ---------------------------------------------------------------------------

class TestManifoldClient:
    """Tests for ManifoldClient API interactions."""

    @patch("scripts.manifold_api.requests.Session.get")
    def test_search_markets(self, mock_get, tmp_path):
        """search_markets returns market list from API."""
        mock_get.return_value = _mock_response(json_data=SAMPLE_MANIFOLD_MARKETS)
        client = ManifoldClient(cache_dir=str(tmp_path))
        markets = client.search_markets("Lakers Warriors")
        assert len(markets) == 2
        assert markets[0]["id"] == "market1"

    @patch("scripts.manifold_api.requests.Session.get")
    def test_search_markets_uses_cache(self, mock_get, tmp_path):
        """Second call returns cached results."""
        mock_get.return_value = _mock_response(json_data=SAMPLE_MANIFOLD_MARKETS)
        client = ManifoldClient(cache_dir=str(tmp_path))

        client.search_markets("Lakers Warriors")
        assert mock_get.call_count == 1

        client.search_markets("Lakers Warriors")
        assert mock_get.call_count == 1

    @patch("scripts.manifold_api.requests.Session.get")
    def test_search_markets_handles_error(self, mock_get, tmp_path):
        """Network error returns empty list."""
        mock_get.side_effect = requests.exceptions.ConnectionError("fail")
        client = ManifoldClient(cache_dir=str(tmp_path))
        markets = client.search_markets("Lakers Warriors")
        assert markets == []

    @patch("scripts.manifold_api.requests.Session.get")
    def test_get_market(self, mock_get, tmp_path):
        """get_market returns a specific market."""
        mock_get.return_value = _mock_response(json_data=SAMPLE_MANIFOLD_MARKETS[0])
        client = ManifoldClient(cache_dir=str(tmp_path))
        market = client.get_market("market1")
        assert market is not None
        assert market["id"] == "market1"
        assert market["probability"] == 0.62

    @patch("scripts.manifold_api.requests.Session.get")
    def test_get_market_not_found(self, mock_get, tmp_path):
        """get_market returns None for 404."""
        resp = MagicMock()
        resp.status_code = 404
        resp.raise_for_status.side_effect = requests.exceptions.HTTPError(response=resp)
        mock_get.return_value = resp
        client = ManifoldClient(cache_dir=str(tmp_path))
        market = client.get_market("nonexistent")
        assert market is None

    @patch("scripts.manifold_api.requests.Session.get")
    def test_get_market_by_slug(self, mock_get, tmp_path):
        """get_market_by_slug fetches via slug endpoint."""
        mock_get.return_value = _mock_response(json_data=SAMPLE_MANIFOLD_MARKETS[0])
        client = ManifoldClient(cache_dir=str(tmp_path))
        market = client.get_market_by_slug("will-lakers-beat-warriors")
        assert market is not None
        assert market["slug"] == "will-lakers-beat-warriors"

    @patch("scripts.manifold_api.requests.Session.get")
    def test_get_market_by_slug_not_found(self, mock_get, tmp_path):
        """get_market_by_slug returns None for 404."""
        resp = MagicMock()
        resp.status_code = 404
        resp.raise_for_status.side_effect = requests.exceptions.HTTPError(response=resp)
        mock_get.return_value = resp
        client = ManifoldClient(cache_dir=str(tmp_path))
        market = client.get_market_by_slug("nonexistent-slug")
        assert market is None

    @patch("scripts.manifold_api.requests.Session.get")
    def test_find_game_market_exact_match(self, mock_get, tmp_path):
        """find_game_market matches when both team names are in the question."""
        mock_get.return_value = _mock_response(json_data=SAMPLE_MANIFOLD_MARKETS)
        client = ManifoldClient(cache_dir=str(tmp_path))
        market = client.find_game_market("Lakers", "Warriors")
        assert market is not None
        assert market["probability"] == 0.62
        assert "Lakers" in market["question"]
        assert "Warriors" in market["question"]

    @patch("scripts.manifold_api.requests.Session.get")
    def test_find_game_market_no_match(self, mock_get, tmp_path):
        """find_game_market returns None when no matching market found."""
        # Return markets that don't match the teams
        mock_get.return_value = _mock_response(json_data=[
            {
                "id": "m1",
                "question": "Will Team X win the championship?",
                "outcomeType": "BINARY",
                "probability": 0.5,
            }
        ])
        client = ManifoldClient(cache_dir=str(tmp_path))
        market = client.find_game_market("Celtics", "Heat")
        assert market is None

    @patch("scripts.manifold_api.requests.Session.get")
    def test_find_game_market_skips_non_binary(self, mock_get, tmp_path):
        """find_game_market ignores non-BINARY markets."""
        mock_get.return_value = _mock_response(json_data=[
            {
                "id": "m1",
                "question": "Lakers vs Warriors total points?",
                "outcomeType": "NUMERIC",
                "probability": None,
            }
        ])
        client = ManifoldClient(cache_dir=str(tmp_path))
        market = client.find_game_market("Lakers", "Warriors")
        assert market is None


class TestManifoldCacheUnit:
    """Tests for Manifold ResponseCache."""

    def test_cache_miss(self, tmp_path):
        """Returns None on cache miss."""
        cache = ManifoldCache(cache_dir=str(tmp_path), ttl=120)
        assert cache.get("nonexistent") is None

    def test_cache_set_and_get(self, tmp_path):
        """Data round-trips through set/get."""
        cache = ManifoldCache(cache_dir=str(tmp_path), ttl=120)
        data = {"id": "test", "probability": 0.7}
        cache.set("test_market", data)
        result = cache.get("test_market")
        assert result == data


# ---------------------------------------------------------------------------
# 3. PregameBriefing orchestration tests
# ---------------------------------------------------------------------------

class TestPregameBriefing:
    """Tests for PregameBriefing orchestration."""

    def _make_briefer(self, tmp_path):
        """Create a PregameBriefing with mocked dependencies."""
        briefer = PregameBriefing.__new__(PregameBriefing)
        briefer.shipp = ShippClient.__new__(ShippClient)
        briefer.shipp.api_key = "test"
        briefer.shipp.session = MagicMock()
        briefer.news = GoogleNewsClient(cache_dir=str(tmp_path / "news"))
        briefer.manifold = ManifoldClient(cache_dir=str(tmp_path / "manifold"))
        return briefer

    @patch("scripts.google_news.requests.Session.get")
    @patch.object(ShippClient, "get_games_for_date")
    def test_generate_full_briefing(self, mock_schedule, mock_news_get, tmp_path):
        """generate() produces briefings for all games on a date."""
        mock_schedule.return_value = SAMPLE_SCHEDULE_GAMES
        mock_news_get.return_value = _mock_response(text=SAMPLE_RSS_XML)

        briefer = self._make_briefer(tmp_path)
        # Mock manifold to return no markets
        briefer.manifold = MagicMock()
        briefer.manifold.find_game_market.return_value = None

        result = briefer.generate("nba", date="2026-02-18")
        assert result["sport"] == "nba"
        assert result["date"] == "2026-02-18"
        assert result["total_games"] == 2
        assert len(result["games"]) == 2

        # Verify first game structure
        game0 = result["games"][0]
        assert game0["matchup"]["home_team"] == "Los Angeles Lakers"
        assert game0["matchup"]["away_team"] == "Golden State Warriors"
        assert game0["news_count"] > 0

    @patch.object(ShippClient, "get_games_for_date")
    def test_generate_no_games(self, mock_schedule, tmp_path):
        """generate() handles no games gracefully."""
        mock_schedule.return_value = []

        briefer = self._make_briefer(tmp_path)
        result = briefer.generate("nba", date="2026-02-18")
        assert result["total_games"] == 0
        assert result["games"] == []
        assert "No" in result.get("message", "")

    @patch("scripts.google_news.requests.Session.get")
    def test_generate_game_single(self, mock_news_get, tmp_path):
        """generate_game() produces a briefing for a single game."""
        mock_news_get.return_value = _mock_response(text=SAMPLE_RSS_XML)

        briefer = self._make_briefer(tmp_path)
        briefer.manifold = MagicMock()
        briefer.manifold.find_game_market.return_value = None

        result = briefer.generate_game("nba", "Los Angeles Lakers", "Golden State Warriors")
        assert result["total_games"] == 1
        game = result["games"][0]
        assert game["matchup"]["home_team"] == "Los Angeles Lakers"
        assert game["matchup"]["away_team"] == "Golden State Warriors"

    def test_get_matchup_info(self, tmp_path):
        """_get_matchup_info extracts correct fields from game dict."""
        briefer = self._make_briefer(tmp_path)
        game = SAMPLE_SCHEDULE_GAMES[0]
        matchup = briefer._get_matchup_info("nba", game)
        assert matchup["sport"] == "nba"
        assert matchup["home_team"] == "Los Angeles Lakers"
        assert matchup["away_team"] == "Golden State Warriors"
        assert matchup["venue"] == "Crypto.com Arena"

    @patch("scripts.google_news.requests.Session.get")
    def test_get_news_context_matchup_sufficient(self, mock_get, tmp_path):
        """When matchup news has >= 3 results, no supplement needed."""
        mock_get.return_value = _mock_response(text=SAMPLE_RSS_XML)
        briefer = self._make_briefer(tmp_path)
        articles = briefer._get_news_context("Lakers", "Warriors")
        assert len(articles) <= 5
        assert len(articles) >= 1

    @patch("scripts.google_news.requests.Session.get")
    def test_get_news_context_supplements_sparse_matchup(self, mock_get, tmp_path):
        """When matchup news < 3, supplement with team news."""
        # Return only 1 article for matchup, 3 for each team
        call_count = [0]
        def side_effect(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                # Matchup search returns 1 article
                xml = """<?xml version="1.0"?><rss><channel>
                    <item><title>One matchup article</title><link>http://a.com</link>
                    <source>ESPN</source></item>
                </channel></rss>"""
            else:
                # Team searches return 3 each
                xml = SAMPLE_RSS_XML
            return _mock_response(text=xml)

        mock_get.side_effect = side_effect
        briefer = self._make_briefer(tmp_path)
        articles = briefer._get_news_context("Lakers", "Warriors")
        # Should have merged results, up to 5
        assert len(articles) <= 5
        assert len(articles) >= 1

    def test_get_crowd_prediction_found(self, tmp_path):
        """_get_crowd_prediction returns formatted prediction when market found."""
        briefer = self._make_briefer(tmp_path)
        briefer.manifold = MagicMock()
        briefer.manifold.find_game_market.return_value = {
            "id": "m1",
            "question": "Will Lakers beat Warriors?",
            "probability": 0.62,
            "volume": 1200,
            "pool": {"YES": 500, "NO": 300},
            "url": "https://manifold.markets/test",
        }

        prediction = briefer._get_crowd_prediction("Lakers", "Warriors")
        assert prediction is not None
        assert prediction["probability"] == 0.62
        assert prediction["probability_pct"] == 62.0
        assert prediction["volume"] == 1200
        assert prediction["source"] == "Manifold Markets"

    def test_get_crowd_prediction_not_found(self, tmp_path):
        """_get_crowd_prediction returns None when no market found."""
        briefer = self._make_briefer(tmp_path)
        briefer.manifold = MagicMock()
        briefer.manifold.find_game_market.return_value = None

        prediction = briefer._get_crowd_prediction("Lakers", "Warriors")
        assert prediction is None

    def test_get_crowd_prediction_no_probability(self, tmp_path):
        """_get_crowd_prediction returns None when market has no probability."""
        briefer = self._make_briefer(tmp_path)
        briefer.manifold = MagicMock()
        briefer.manifold.find_game_market.return_value = {
            "id": "m1",
            "question": "Test?",
            "probability": None,
        }

        prediction = briefer._get_crowd_prediction("Lakers", "Warriors")
        assert prediction is None

    def test_format_briefing_structure(self, tmp_path):
        """_format_briefing returns correct structure."""
        briefer = self._make_briefer(tmp_path)
        matchup = {
            "sport": "nba",
            "home_team": "Lakers",
            "away_team": "Warriors",
            "start_time": "19:30",
            "venue": "Staples Center",
            "game_id": "g1",
            "status": "scheduled",
        }
        news = [
            {"title": "Test headline", "source": "ESPN", "link": "http://test.com", "published": "Today"},
        ]
        prediction = {
            "question": "Will Lakers win?",
            "probability": 0.65,
            "probability_pct": 65.0,
            "volume": 1000,
            "pool": {},
            "url": "https://manifold.markets/test",
            "source": "Manifold Markets",
        }

        briefing = briefer._format_briefing(matchup, news, prediction)
        assert briefing["matchup"]["label"] == "Warriors @ Lakers"
        assert briefing["news_count"] == 1
        assert briefing["has_prediction"] is True
        assert briefing["prediction"]["probability_pct"] == 65.0


# ---------------------------------------------------------------------------
# 4. BriefingFormatter tests
# ---------------------------------------------------------------------------

class TestBriefingFormatter:
    """Tests for all three output formats."""

    def test_to_text_contains_matchup(self):
        """Plain text output contains game matchup labels."""
        briefing = _make_briefing_result(num_games=1)
        text = BriefingFormatter.to_text(briefing)
        assert "Away Team 0 @ Home Team 0" in text
        assert "NBA" in text.upper()
        assert "PREGAME BRIEFING" in text

    def test_to_text_contains_news(self):
        """Plain text output contains news headlines."""
        briefing = _make_briefing_result(num_games=1, with_news=True)
        text = BriefingFormatter.to_text(briefing)
        assert "KEY STORIES" in text
        assert "News headline 0 for game 0" in text
        assert "ESPN" in text

    def test_to_text_contains_prediction(self):
        """Plain text output contains prediction info."""
        briefing = _make_briefing_result(num_games=1, with_prediction=True)
        text = BriefingFormatter.to_text(briefing)
        assert "CROWD PREDICTION" in text
        assert "65.0%" in text

    def test_to_text_no_prediction(self):
        """Plain text handles missing prediction gracefully."""
        briefing = _make_briefing_result(num_games=1, with_prediction=False)
        text = BriefingFormatter.to_text(briefing)
        assert "No market found" in text

    def test_to_text_no_games(self):
        """Plain text handles empty game list."""
        briefing = {
            "sport": "nba",
            "date": "2026-02-18",
            "games": [],
            "total_games": 0,
            "message": "No NBA games scheduled for 2026-02-18.",
            "generated_at": "2026-02-18T15:00:00Z",
        }
        text = BriefingFormatter.to_text(briefing)
        assert "No NBA games scheduled" in text

    def test_to_json_valid(self):
        """JSON output is valid JSON."""
        briefing = _make_briefing_result(num_games=2)
        json_str = BriefingFormatter.to_json(briefing)
        parsed = json.loads(json_str)
        assert parsed["total_games"] == 2
        assert len(parsed["games"]) == 2

    def test_to_json_preserves_structure(self):
        """JSON output preserves all fields."""
        briefing = _make_briefing_result(num_games=1, with_prediction=True)
        json_str = BriefingFormatter.to_json(briefing)
        parsed = json.loads(json_str)
        game = parsed["games"][0]
        assert game["prediction"]["probability_pct"] == 65.0
        assert game["matchup"]["sport"] == "nba"

    def test_to_markdown_header(self):
        """Markdown output contains proper headers."""
        briefing = _make_briefing_result(num_games=1)
        md = BriefingFormatter.to_markdown(briefing)
        assert "# NBA Pregame Briefing" in md
        assert "February 18, 2026" in md

    def test_to_markdown_contains_links(self):
        """Markdown output contains hyperlinks for news articles."""
        briefing = _make_briefing_result(num_games=1, with_news=True)
        md = BriefingFormatter.to_markdown(briefing)
        assert "[News headline 0 for game 0]" in md
        assert "(https://example.com/article-0-0)" in md

    def test_to_markdown_prediction_bar(self):
        """Markdown output contains visual probability bar."""
        briefing = _make_briefing_result(num_games=1, with_prediction=True)
        md = BriefingFormatter.to_markdown(briefing)
        assert "**65.0%**" in md
        assert "Manifold Markets" in md

    def test_to_markdown_no_prediction(self):
        """Markdown handles missing prediction gracefully."""
        briefing = _make_briefing_result(num_games=1, with_prediction=False)
        md = BriefingFormatter.to_markdown(briefing)
        assert "No prediction market found" in md

    def test_to_markdown_no_games(self):
        """Markdown handles empty game list."""
        briefing = {
            "sport": "nba",
            "date": "2026-02-18",
            "games": [],
            "total_games": 0,
            "message": "No NBA games scheduled.",
            "generated_at": "2026-02-18T15:00:00Z",
        }
        md = BriefingFormatter.to_markdown(briefing)
        assert "No NBA games scheduled" in md

    def test_to_markdown_multiple_games(self):
        """Markdown correctly renders multiple games with separators."""
        briefing = _make_briefing_result(num_games=3)
        md = BriefingFormatter.to_markdown(briefing)
        assert "3 games on the slate" in md
        assert md.count("## Away Team") == 3
        assert "---" in md

    def test_to_text_multiple_games(self):
        """Plain text correctly renders multiple games."""
        briefing = _make_briefing_result(num_games=2)
        text = BriefingFormatter.to_text(briefing)
        assert "Away Team 0 @ Home Team 0" in text
        assert "Away Team 1 @ Home Team 1" in text


# ---------------------------------------------------------------------------
# 5. Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    """Edge-case and boundary tests."""

    def test_shipp_client_missing_key_raises(self):
        """ShippClient raises ValueError when no key is provided."""
        with mock.patch.dict(os.environ, {}, clear=True):
            os.environ.pop("SHIPP_API_KEY", None)
            with pytest.raises(ValueError, match="SHIPP_API_KEY is required"):
                ShippClient(api_key=None)

    def test_shipp_client_accepts_explicit_key(self):
        """ShippClient accepts explicit api_key parameter."""
        client = ShippClient(api_key="my-test-key")
        assert client.api_key == "my-test-key"

    @patch("scripts.google_news.requests.Session.get")
    def test_news_http_error(self, mock_get, tmp_path):
        """HTTP errors from Google News return empty list."""
        mock_get.return_value = _mock_response(text="", status_code=500)
        client = GoogleNewsClient(cache_dir=str(tmp_path))
        articles = client.search("test query")
        assert articles == []

    @patch("scripts.manifold_api.requests.Session.get")
    def test_manifold_network_error(self, mock_get, tmp_path):
        """Network errors from Manifold return empty list."""
        mock_get.side_effect = requests.exceptions.Timeout("timeout")
        client = ManifoldClient(cache_dir=str(tmp_path))
        markets = client.search_markets("test")
        assert markets == []

    @patch("scripts.manifold_api.requests.Session.get")
    def test_manifold_get_market_network_error(self, mock_get, tmp_path):
        """get_market returns None on network error."""
        mock_get.side_effect = requests.exceptions.ConnectionError("fail")
        client = ManifoldClient(cache_dir=str(tmp_path))
        market = client.get_market("some-id")
        assert market is None

    @patch("scripts.manifold_api.requests.Session.get")
    def test_manifold_get_market_by_slug_network_error(self, mock_get, tmp_path):
        """get_market_by_slug returns None on network error."""
        mock_get.side_effect = requests.exceptions.ConnectionError("fail")
        client = ManifoldClient(cache_dir=str(tmp_path))
        market = client.get_market_by_slug("some-slug")
        assert market is None

    def test_briefing_formatter_handles_bad_date(self):
        """Formatter handles unparseable dates without crashing."""
        briefing = {
            "sport": "nba",
            "date": "not-a-date",
            "games": [],
            "total_games": 0,
            "generated_at": "2026-02-18T15:00:00Z",
        }
        text = BriefingFormatter.to_text(briefing)
        assert "not-a-date" in text

        md = BriefingFormatter.to_markdown(briefing)
        assert "not-a-date" in md

    def test_briefing_formatter_handles_missing_start_time(self):
        """Formatter handles None start_time gracefully."""
        briefing = _make_briefing_result(num_games=1)
        briefing["games"][0]["matchup"]["start_time"] = None
        text = BriefingFormatter.to_text(briefing)
        assert "Away Team 0 @ Home Team 0" in text

    def test_briefing_formatter_handles_venue_none(self):
        """Formatter handles None venue gracefully."""
        briefing = _make_briefing_result(num_games=1)
        briefing["games"][0]["matchup"]["venue"] = None
        text = BriefingFormatter.to_text(briefing)
        assert "Venue" not in text

    @patch("scripts.manifold_api.requests.Session.get")
    def test_find_game_market_empty_search_results(self, mock_get, tmp_path):
        """find_game_market handles empty search results."""
        mock_get.return_value = _mock_response(json_data=[])
        client = ManifoldClient(cache_dir=str(tmp_path))
        market = client.find_game_market("Lakers", "Warriors")
        assert market is None

    @patch("scripts.manifold_api.requests.Session.get")
    def test_find_game_market_partial_name_match(self, mock_get, tmp_path):
        """find_game_market matches on team nickname (last word)."""
        mock_get.return_value = _mock_response(json_data=[
            {
                "id": "m1",
                "slug": "lakers-warriors",
                "question": "Will the lakers beat the warriors?",
                "outcomeType": "BINARY",
                "probability": 0.55,
                "pool": {"YES": 100, "NO": 100},
                "volume": 200,
                "totalLiquidity": 100,
                "creatorUsername": "user",
            }
        ])
        client = ManifoldClient(cache_dir=str(tmp_path))
        market = client.find_game_market("Los Angeles Lakers", "Golden State Warriors")
        assert market is not None
        assert market["probability"] == 0.55

    def test_news_cache_corrupted_file(self, tmp_path):
        """News cache handles corrupted file gracefully."""
        cache = NewsCache(cache_dir=str(tmp_path), ttl=300)
        key = cache._cache_key("test query")
        path = cache._cache_path(key)
        path.write_text("NOT VALID JSON")
        result = cache.get("test query")
        assert result is None

    def test_manifold_cache_corrupted_file(self, tmp_path):
        """Manifold cache handles corrupted file gracefully."""
        cache = ManifoldCache(cache_dir=str(tmp_path), ttl=120)
        key = cache._cache_key("test")
        path = cache._cache_path(key)
        path.write_text("GARBAGE DATA {{{")
        result = cache.get("test")
        assert result is None

    @patch("scripts.shipp_wrapper.requests.Session")
    def test_shipp_rate_limited_request_retries(self, mock_session_cls):
        """429 response triggers retry."""
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session

        client = ShippClient(api_key="test-key")
        client.session = mock_session

        resp_429 = MagicMock()
        resp_429.status_code = 429
        resp_429.headers = {"Retry-After": "0"}

        resp_200 = MagicMock()
        resp_200.status_code = 200
        resp_200.json.return_value = {"games": []}
        resp_200.raise_for_status = MagicMock()

        mock_session.request.side_effect = [resp_429, resp_200]

        with mock.patch("scripts.shipp_wrapper.time.sleep"):
            result = client._request("GET", "/sports/nba/schedule")
        assert result == {"games": []}
