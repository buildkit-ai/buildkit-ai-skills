"""
Comprehensive tests for the Odds Arbitrage Scanner skill.

Covers: Kalshi API, Polymarket API, Manifold API, market matching,
arb detection, edge calculation, calibration signal, ROI computation,
caching, error handling, and edge cases.
"""

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock, patch, PropertyMock

import pytest
import requests

# Add the skill root to sys.path so we can import the `scripts` package directly.
_SKILL_ROOT = str(Path(__file__).resolve().parent.parent)
if _SKILL_ROOT not in sys.path:
    sys.path.insert(0, _SKILL_ROOT)

# We need to set the env var before importing modules that use ShippClient,
# because ShippClient.__init__ raises ValueError when no API key is set.
os.environ.setdefault("SHIPP_API_KEY", "test-key-for-unit-tests")

from scripts.kalshi_api import KalshiAPI, ResponseCache, TokenBucket
from scripts.polymarket_api import PolymarketAPI
from scripts.manifold_api import ManifoldAPI
from scripts.arb_scanner import (
    ArbScanner,
    ArbOpportunity,
    _normalize_text,
    _similarity,
    MATCH_THRESHOLD,
)
from scripts.shipp_wrapper import ShippClient


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# 1. ResponseCache
# ---------------------------------------------------------------------------

class TestResponseCache:
    """Tests for the ResponseCache used across API clients."""

    def test_set_and_get(self):
        cache = ResponseCache(ttl=60)
        cache.set("key1", {"data": "value"})
        assert cache.get("key1") == {"data": "value"}

    def test_expired_entry_returns_none(self):
        cache = ResponseCache(ttl=1)
        cache.set("key1", {"data": "value"})
        time.sleep(1.1)
        assert cache.get("key1") is None

    def test_missing_key_returns_none(self):
        cache = ResponseCache(ttl=60)
        assert cache.get("nonexistent") is None

    def test_clear(self):
        cache = ResponseCache(ttl=60)
        cache.set("key1", "val1")
        cache.set("key2", "val2")
        cache.clear()
        assert cache.get("key1") is None
        assert cache.get("key2") is None

    def test_overwrite(self):
        cache = ResponseCache(ttl=60)
        cache.set("key1", "old")
        cache.set("key1", "new")
        assert cache.get("key1") == "new"


# ---------------------------------------------------------------------------
# 2. TokenBucket Rate Limiter
# ---------------------------------------------------------------------------

class TestTokenBucket:
    """Tests for the TokenBucket rate limiter."""

    def test_acquire_within_limit(self):
        bucket = TokenBucket(rate=100)
        # Should not block for first few acquisitions
        start = time.time()
        for _ in range(5):
            bucket.acquire()
        elapsed = time.time() - start
        assert elapsed < 1.0

    def test_acquire_refills_over_time(self):
        bucket = TokenBucket(rate=10)
        bucket.tokens = 0.0
        bucket._last_refill = time.time() - 1.0  # Simulate 1 second passing
        bucket.acquire()  # Should refill and succeed
        # tokens should have been refilled


# ---------------------------------------------------------------------------
# 3. KalshiAPI
# ---------------------------------------------------------------------------

class TestKalshiAPI:
    """Tests for the Kalshi API client."""

    def test_normalize_price_typical(self):
        assert KalshiAPI.normalize_price(65) == 0.65
        assert KalshiAPI.normalize_price(0) == 0.0
        assert KalshiAPI.normalize_price(99) == 0.99
        assert KalshiAPI.normalize_price(50) == 0.50

    def test_normalize_price_none(self):
        assert KalshiAPI.normalize_price(None) == 0.0

    @patch("scripts.kalshi_api.requests.Session")
    def test_get_events(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data={
            "events": [
                {"event_ticker": "NBA-2026", "title": "NBA Championship"},
                {"event_ticker": "NFL-SB", "title": "Super Bowl Winner"},
            ]
        })
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = KalshiAPI()
        api.session = mock_session
        events = api.get_events(category="sports")
        assert len(events) == 2
        assert events[0]["event_ticker"] == "NBA-2026"

    @patch("scripts.kalshi_api.requests.Session")
    def test_get_market(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data={
            "market": {
                "ticker": "NBA-LAL-WIN",
                "title": "Will the Lakers win the championship?",
                "yes_price": 35,
                "no_price": 65,
                "volume": 50000,
            }
        })
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = KalshiAPI()
        api.session = mock_session
        market = api.get_market("NBA-LAL-WIN")
        assert market["ticker"] == "NBA-LAL-WIN"
        assert market["yes_price"] == 35

    @patch("scripts.kalshi_api.requests.Session")
    def test_get_market_probability(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data={
            "market": {
                "ticker": "NBA-LAL-WIN",
                "title": "Lakers championship",
                "yes_price": 35,
                "no_price": 65,
                "volume": 50000,
            }
        })
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = KalshiAPI()
        api.session = mock_session
        prob = api.get_market_probability("NBA-LAL-WIN")
        assert prob["platform"] == "kalshi"
        assert prob["yes_prob"] == 0.35
        assert prob["no_prob"] == 0.65
        assert prob["volume"] == 50000

    @patch("scripts.kalshi_api.requests.Session")
    def test_search_markets(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data={
            "markets": [
                {"ticker": "NBA-LAL", "title": "Lakers win"},
                {"ticker": "NBA-GSW", "title": "Warriors win"},
            ]
        })
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = KalshiAPI()
        api.session = mock_session
        results = api.search_markets("NBA")
        assert len(results) == 2

    @patch("scripts.kalshi_api.requests.Session")
    def test_caching(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data={"events": [{"ticker": "T1"}]})
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = KalshiAPI()
        api.session = mock_session

        # First call hits the API
        api.get_events()
        # Second call should use cache
        api.get_events()
        assert mock_session.request.call_count == 1

    @patch("scripts.kalshi_api.requests.Session")
    def test_http_error_raises(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(status_code=404, json_data={})
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = KalshiAPI()
        api.session = mock_session
        with pytest.raises(requests.exceptions.HTTPError):
            api.get_events()

    @patch("scripts.kalshi_api.requests.Session")
    def test_connection_error_raises_runtime(self, mock_session_cls):
        mock_session = MagicMock()
        mock_session.request.side_effect = requests.exceptions.ConnectionError("fail")
        mock_session_cls.return_value = mock_session

        api = KalshiAPI()
        api.session = mock_session
        with pytest.raises(RuntimeError, match="Kalshi API request failed"):
            api.get_events()


# ---------------------------------------------------------------------------
# 4. PolymarketAPI
# ---------------------------------------------------------------------------

class TestPolymarketAPI:
    """Tests for the Polymarket API client."""

    @patch("scripts.polymarket_api.requests.Session")
    def test_get_markets(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data={
            "markets": [
                {"conditionId": "0xabc", "question": "Lakers win NBA?"},
            ]
        })
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = PolymarketAPI()
        api.session = mock_session
        markets = api.get_markets(tag="sports")
        assert len(markets) == 1

    @patch("scripts.polymarket_api.requests.Session")
    def test_get_markets_list_response(self, mock_session_cls):
        """Polymarket sometimes returns a plain list instead of a dict."""
        mock_session = MagicMock()
        mock_response = _mock_response(json_data=[
            {"conditionId": "0xabc", "question": "Lakers win NBA?"},
        ])
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = PolymarketAPI()
        api.session = mock_session
        markets = api.get_markets(tag="sports")
        assert len(markets) == 1

    @patch("scripts.polymarket_api.requests.Session")
    def test_get_market_by_condition_id(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data={
            "conditionId": "0xabc",
            "question": "Lakers win NBA?",
            "tokens": [
                {"outcome": "Yes", "price": 0.40},
                {"outcome": "No", "price": 0.60},
            ],
        })
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = PolymarketAPI()
        api.session = mock_session
        market = api.get_market("0xabc")
        assert market["conditionId"] == "0xabc"

    def test_extract_probability_with_tokens(self):
        market = {
            "conditionId": "0xabc",
            "question": "Lakers win NBA?",
            "tokens": [
                {"outcome": "Yes", "price": 0.40},
                {"outcome": "No", "price": 0.60},
            ],
            "volume": 100000,
        }
        prob = PolymarketAPI.extract_probability(market)
        assert prob["platform"] == "polymarket"
        assert prob["yes_prob"] == 0.40
        assert prob["no_prob"] == 0.60
        assert prob["volume"] == 100000

    def test_extract_probability_with_outcomes(self):
        market = {
            "conditionId": "0xdef",
            "question": "Warriors win?",
            "outcomes": [
                {"price": 0.55},
                {"price": 0.45},
            ],
            "volume": 50000,
        }
        prob = PolymarketAPI.extract_probability(market)
        assert prob["yes_prob"] == 0.55
        assert prob["no_prob"] == 0.45

    def test_extract_probability_fallback(self):
        market = {
            "conditionId": "0xghi",
            "question": "Some market?",
            "outcomePrices": [0.70, 0.30],
            "volume": 25000,
        }
        prob = PolymarketAPI.extract_probability(market)
        assert prob["yes_prob"] == 0.70
        assert prob["no_prob"] == 0.30

    @patch("scripts.polymarket_api.requests.Session")
    def test_caching(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data={"markets": []})
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = PolymarketAPI()
        api.session = mock_session
        api.get_markets()
        api.get_markets()
        assert mock_session.request.call_count == 1

    @patch("scripts.polymarket_api.requests.Session")
    def test_http_error(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(status_code=500, json_data={})
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = PolymarketAPI()
        api.session = mock_session
        with pytest.raises(requests.exceptions.HTTPError):
            api.get_markets()

    @patch("scripts.polymarket_api.requests.Session")
    def test_connection_error(self, mock_session_cls):
        mock_session = MagicMock()
        mock_session.request.side_effect = requests.exceptions.ConnectionError("fail")
        mock_session_cls.return_value = mock_session

        api = PolymarketAPI()
        api.session = mock_session
        with pytest.raises(RuntimeError, match="Polymarket API request failed"):
            api.get_markets()


# ---------------------------------------------------------------------------
# 5. ManifoldAPI
# ---------------------------------------------------------------------------

class TestManifoldAPI:
    """Tests for the Manifold Markets API client."""

    @patch("scripts.manifold_api.requests.Session")
    def test_get_markets(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data=[
            {"id": "m1", "question": "NBA Champion 2026?", "probability": 0.35},
        ])
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = ManifoldAPI()
        api.session = mock_session
        markets = api.get_markets(term="NBA")
        assert len(markets) == 1
        assert markets[0]["question"] == "NBA Champion 2026?"

    @patch("scripts.manifold_api.requests.Session")
    def test_get_market_by_id(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data={
            "id": "m1",
            "question": "Lakers win?",
            "probability": 0.42,
            "volume": 8000,
        })
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = ManifoldAPI()
        api.session = mock_session
        market = api.get_market("m1")
        assert market["probability"] == 0.42

    @patch("scripts.manifold_api.requests.Session")
    def test_get_market_by_slug(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data={
            "id": "m2",
            "slug": "lakers-win-2026",
            "question": "Will the Lakers win?",
            "probability": 0.30,
        })
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = ManifoldAPI()
        api.session = mock_session
        market = api.get_market_by_slug("lakers-win-2026")
        assert market["slug"] == "lakers-win-2026"

    def test_extract_probability(self):
        market = {
            "id": "m1",
            "slug": "lakers-win",
            "question": "Will the Lakers win the championship?",
            "probability": 0.42,
            "volume": 8000,
            "pool": {"YES": 5000, "NO": 7000},
            "url": "https://manifold.markets/user/lakers-win",
        }
        prob = ManifoldAPI.extract_probability(market)
        assert prob["platform"] == "manifold"
        assert prob["yes_prob"] == 0.42
        assert prob["no_prob"] == 0.58
        assert prob["volume"] == 8000

    @patch("scripts.manifold_api.requests.Session")
    def test_search_sports_markets_deduplicates(self, mock_session_cls):
        mock_session = MagicMock()
        # Return the same market for multiple search terms
        mock_response = _mock_response(json_data=[
            {"id": "m1", "question": "NBA Champion?", "probability": 0.5},
        ])
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = ManifoldAPI()
        api.session = mock_session
        results = api.search_sports_markets()
        # Should be deduplicated to 1 despite multiple search terms matching
        assert len(results) == 1

    @patch("scripts.manifold_api.requests.Session")
    def test_caching_with_longer_ttl(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(json_data=[])
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = ManifoldAPI()
        api.session = mock_session
        api.get_markets(term="test")
        api.get_markets(term="test")
        assert mock_session.request.call_count == 1

    @patch("scripts.manifold_api.requests.Session")
    def test_http_error(self, mock_session_cls):
        mock_session = MagicMock()
        mock_response = _mock_response(status_code=404, json_data={})
        mock_session.request.return_value = mock_response
        mock_session_cls.return_value = mock_session

        api = ManifoldAPI()
        api.session = mock_session
        with pytest.raises(requests.exceptions.HTTPError):
            api.get_market("nonexistent-id")

    @patch("scripts.manifold_api.requests.Session")
    def test_connection_error(self, mock_session_cls):
        mock_session = MagicMock()
        mock_session.request.side_effect = requests.exceptions.ConnectionError("fail")
        mock_session_cls.return_value = mock_session

        api = ManifoldAPI()
        api.session = mock_session
        with pytest.raises(RuntimeError, match="Manifold API request failed"):
            api.get_markets()


# ---------------------------------------------------------------------------
# 6. ArbScanner — Market Matching
# ---------------------------------------------------------------------------

class TestMarketMatching:
    """Tests for fuzzy market matching across platforms."""

    def _make_scanner(self):
        with patch.object(ShippClient, "__init__", lambda self, **kw: None):
            scanner = ArbScanner.__new__(ArbScanner)
            scanner.kalshi = MagicMock()
            scanner.polymarket = MagicMock()
            scanner.manifold = MagicMock()
            scanner.shipp = MagicMock()
        return scanner

    def test_exact_match(self):
        scanner = self._make_scanner()
        markets_a = [{"title": "Will the Lakers win the NBA Championship?", "yes_prob": 0.35}]
        markets_b = [{"title": "Will the Lakers win the NBA Championship?", "yes_prob": 0.40}]
        matches = scanner.match_markets(markets_a, markets_b)
        assert len(matches) == 1
        assert matches[0][2] == 1.0  # Perfect similarity

    def test_fuzzy_match(self):
        scanner = self._make_scanner()
        markets_a = [{"title": "Lakers win NBA Championship 2026", "yes_prob": 0.35}]
        markets_b = [{"title": "Will the Lakers win the 2026 NBA Championship?", "yes_prob": 0.40}]
        matches = scanner.match_markets(markets_a, markets_b)
        assert len(matches) == 1
        assert matches[0][2] >= MATCH_THRESHOLD

    def test_no_match_below_threshold(self):
        scanner = self._make_scanner()
        markets_a = [{"title": "Lakers win NBA", "yes_prob": 0.35}]
        markets_b = [{"title": "Bitcoin price above 100k", "yes_prob": 0.60}]
        matches = scanner.match_markets(markets_a, markets_b)
        assert len(matches) == 0

    def test_multiple_matches(self):
        scanner = self._make_scanner()
        markets_a = [
            {"title": "Lakers win NBA", "yes_prob": 0.35},
            {"title": "Warriors win NBA", "yes_prob": 0.25},
        ]
        markets_b = [
            {"title": "Will the Warriors win NBA?", "yes_prob": 0.30},
            {"title": "Will the Lakers win NBA?", "yes_prob": 0.40},
        ]
        matches = scanner.match_markets(markets_a, markets_b)
        assert len(matches) == 2

    def test_one_to_one_matching(self):
        """Each market in B should be matched at most once."""
        scanner = self._make_scanner()
        markets_a = [
            {"title": "Lakers win", "yes_prob": 0.35},
            {"title": "Lakers win championship", "yes_prob": 0.30},
        ]
        markets_b = [
            {"title": "Will the Lakers win?", "yes_prob": 0.40},
        ]
        matches = scanner.match_markets(markets_a, markets_b)
        assert len(matches) == 1  # Only one match possible

    def test_empty_markets(self):
        scanner = self._make_scanner()
        matches = scanner.match_markets([], [{"title": "Something", "yes_prob": 0.5}])
        assert matches == []

    def test_empty_titles_skipped(self):
        scanner = self._make_scanner()
        markets_a = [{"title": "", "yes_prob": 0.5}]
        markets_b = [{"title": "Something", "yes_prob": 0.5}]
        matches = scanner.match_markets(markets_a, markets_b)
        assert matches == []


# ---------------------------------------------------------------------------
# 7. ArbScanner — Arb Detection
# ---------------------------------------------------------------------------

class TestArbDetection:
    """Tests for arb computation logic."""

    def test_arb_exists(self):
        """When YES + NO < 1.0, there is an arb."""
        result = ArbScanner.compute_arb(0.40, 0.50)
        assert result["implied_total"] == 0.90
        assert result["edge"] == 0.10
        assert result["is_arb"] is True
        assert result["roi"] > 0

    def test_no_arb(self):
        """When YES + NO >= 1.0, no arb exists."""
        result = ArbScanner.compute_arb(0.55, 0.50)
        assert result["implied_total"] == 1.05
        assert result["edge"] == -0.05
        assert result["is_arb"] is False

    def test_exact_break_even(self):
        """When YES + NO = 1.0 exactly, no arb (edge = 0)."""
        result = ArbScanner.compute_arb(0.50, 0.50)
        assert result["implied_total"] == 1.0
        assert result["edge"] == 0.0
        assert result["is_arb"] is False

    def test_large_arb(self):
        """Large pricing discrepancy."""
        result = ArbScanner.compute_arb(0.20, 0.30)
        assert result["implied_total"] == 0.50
        assert result["edge"] == 0.50
        assert result["roi"] == 1.0  # 100% ROI

    def test_zero_prices(self):
        result = ArbScanner.compute_arb(0.0, 0.0)
        assert result["implied_total"] == 0.0
        assert result["edge"] == 1.0
        assert result["roi"] == 0.0  # 0 cost -> 0 ROI (division handled)

    def test_near_zero_edge(self):
        result = ArbScanner.compute_arb(0.495, 0.500)
        assert result["implied_total"] == 0.995
        assert result["edge"] == 0.005
        assert result["is_arb"] is True


# ---------------------------------------------------------------------------
# 8. ArbScanner — Edge Calculation
# ---------------------------------------------------------------------------

class TestEdgeCalculation:
    """Tests for edge and ROI calculations."""

    def test_roi_formula(self):
        """ROI = (1 - total_cost) / total_cost."""
        result = ArbScanner.compute_arb(0.45, 0.45)
        expected_roi = (1.0 - 0.90) / 0.90
        assert abs(result["roi"] - expected_roi) < 0.0001

    def test_edge_is_complement_of_total(self):
        result = ArbScanner.compute_arb(0.30, 0.40)
        assert abs(result["edge"] - (1.0 - result["implied_total"])) < 0.0001


# ---------------------------------------------------------------------------
# 9. ArbScanner — Calibration Signal
# ---------------------------------------------------------------------------

class TestCalibrationSignal:
    """Tests for Manifold calibration signal."""

    def _make_scanner(self):
        with patch.object(ShippClient, "__init__", lambda self, **kw: None):
            scanner = ArbScanner.__new__(ArbScanner)
            scanner.kalshi = MagicMock()
            scanner.polymarket = MagicMock()
            scanner.manifold = MagicMock()
            scanner.shipp = MagicMock()
        return scanner

    def test_calibration_match_found(self):
        scanner = self._make_scanner()
        manifold_markets = [
            {"title": "Will the Lakers win?", "yes_prob": 0.42},
        ]
        result = scanner._get_calibration_for_market("Lakers win", manifold_markets)
        assert result == 0.42

    def test_calibration_no_match(self):
        scanner = self._make_scanner()
        manifold_markets = [
            {"title": "Bitcoin above 100k?", "yes_prob": 0.60},
        ]
        result = scanner._get_calibration_for_market("Lakers win", manifold_markets)
        assert result is None

    def test_calibration_empty_markets(self):
        scanner = self._make_scanner()
        result = scanner._get_calibration_for_market("Lakers win", [])
        assert result is None

    def test_calibration_empty_title(self):
        scanner = self._make_scanner()
        result = scanner._get_calibration_for_market("", [{"title": "Something", "yes_prob": 0.5}])
        assert result is None


# ---------------------------------------------------------------------------
# 10. ArbOpportunity
# ---------------------------------------------------------------------------

class TestArbOpportunity:
    """Tests for the ArbOpportunity dataclass."""

    def test_compute_roi_positive(self):
        opp = ArbOpportunity(
            event="Lakers win",
            platform_a="kalshi",
            platform_b="polymarket",
            market_a_title="Lakers win (Kalshi)",
            market_b_title="Lakers win (Poly)",
            yes_price_a=0.40,
            no_price_b=0.50,
            implied_total=0.90,
            edge=0.10,
            roi=0.0,
        )
        roi = opp.compute_roi()
        expected = (1.0 - 0.90) / 0.90
        assert abs(roi - expected) < 0.0001

    def test_compute_roi_zero_cost(self):
        opp = ArbOpportunity(
            event="Free market",
            platform_a="kalshi",
            platform_b="polymarket",
            market_a_title="Free",
            market_b_title="Free",
            yes_price_a=0.0,
            no_price_b=0.0,
            implied_total=0.0,
            edge=1.0,
            roi=0.0,
        )
        assert opp.compute_roi() == 0.0

    def test_to_dict(self):
        opp = ArbOpportunity(
            event="Test event",
            platform_a="kalshi",
            platform_b="polymarket",
            market_a_title="Test A",
            market_b_title="Test B",
            yes_price_a=0.40,
            no_price_b=0.50,
            implied_total=0.90,
            edge=0.10,
            roi=0.1111,
        )
        d = opp.to_dict()
        assert d["event"] == "Test event"
        assert d["platform_a"] == "kalshi"
        assert d["yes_price_a"] == 0.40
        assert d["edge"] == 0.10
        assert "detected_at" in d

    def test_summary_with_calibration(self):
        opp = ArbOpportunity(
            event="Lakers win",
            platform_a="kalshi",
            platform_b="polymarket",
            market_a_title="Lakers",
            market_b_title="Lakers",
            yes_price_a=0.40,
            no_price_b=0.50,
            implied_total=0.90,
            edge=0.10,
            roi=0.1111,
            calibration_prob=0.42,
        )
        summary = opp.summary()
        assert "Lakers win" in summary
        assert "kalshi" in summary
        assert "polymarket" in summary

    def test_summary_without_calibration(self):
        opp = ArbOpportunity(
            event="Some event",
            platform_a="kalshi",
            platform_b="polymarket",
            market_a_title="Some",
            market_b_title="Some",
            yes_price_a=0.40,
            no_price_b=0.50,
            implied_total=0.90,
            edge=0.10,
            roi=0.1111,
            calibration_prob=None,
        )
        summary = opp.summary()
        assert "N/A" in summary


# ---------------------------------------------------------------------------
# 11. ArbScanner — Full find_arbs Flow
# ---------------------------------------------------------------------------

class TestFindArbs:
    """Integration tests for the full arb finding flow."""

    def _make_scanner(self):
        with patch.object(ShippClient, "__init__", lambda self, **kw: None):
            scanner = ArbScanner.__new__(ArbScanner)
            scanner.kalshi = MagicMock()
            scanner.polymarket = MagicMock()
            scanner.manifold = MagicMock()
            scanner.shipp = MagicMock()
        return scanner

    @patch.object(ArbScanner, "scan_all")
    def test_finds_arb_across_platforms(self, mock_scan):
        scanner = self._make_scanner()
        mock_scan.return_value = {
            "kalshi": [
                {"title": "Lakers win NBA Championship", "yes_prob": 0.35, "no_prob": 0.65, "volume": 50000},
            ],
            "polymarket": [
                {"title": "Will the Lakers win the NBA Championship?", "yes_prob": 0.50, "no_prob": 0.40, "volume": 80000},
            ],
            "manifold": [
                {"title": "Lakers NBA Championship 2026", "yes_prob": 0.42, "volume": 5000},
            ],
        }
        opportunities = scanner.find_arbs(min_edge=0.01)
        # Should find arb: Kalshi YES (0.35) + Polymarket NO (0.40) = 0.75 < 1.0
        arb_found = any(opp.edge > 0.01 for opp in opportunities)
        assert arb_found

    @patch.object(ArbScanner, "scan_all")
    def test_no_arbs_when_efficient(self, mock_scan):
        scanner = self._make_scanner()
        mock_scan.return_value = {
            "kalshi": [
                {"title": "Lakers win", "yes_prob": 0.52, "no_prob": 0.50, "volume": 50000},
            ],
            "polymarket": [
                {"title": "Lakers win", "yes_prob": 0.51, "no_prob": 0.51, "volume": 80000},
            ],
            "manifold": [],
        }
        opportunities = scanner.find_arbs(min_edge=0.01)
        # Both sides sum to >= 1.0, so no arbs
        assert len(opportunities) == 0

    @patch.object(ArbScanner, "scan_all")
    def test_min_edge_filter(self, mock_scan):
        scanner = self._make_scanner()
        mock_scan.return_value = {
            "kalshi": [
                {"title": "Lakers win", "yes_prob": 0.45, "no_prob": 0.55, "volume": 50000},
            ],
            "polymarket": [
                {"title": "Lakers win", "yes_prob": 0.50, "no_prob": 0.49, "volume": 80000},
            ],
            "manifold": [],
        }
        # Edge would be 1.0 - (0.45 + 0.49) = 0.06
        opportunities_low = scanner.find_arbs(min_edge=0.01)
        opportunities_high = scanner.find_arbs(min_edge=0.10)
        assert len(opportunities_low) >= len(opportunities_high)


# ---------------------------------------------------------------------------
# 12. ArbScanner — Report
# ---------------------------------------------------------------------------

class TestReport:
    """Tests for the report generation."""

    def _make_scanner(self):
        with patch.object(ShippClient, "__init__", lambda self, **kw: None):
            scanner = ArbScanner.__new__(ArbScanner)
            scanner.kalshi = MagicMock()
            scanner.polymarket = MagicMock()
            scanner.manifold = MagicMock()
            scanner.shipp = MagicMock()
        return scanner

    @patch.object(ArbScanner, "find_arbs")
    def test_table_format_no_opportunities(self, mock_find):
        scanner = self._make_scanner()
        mock_find.return_value = []
        report = scanner.report(output_format="table")
        assert "No arbitrage opportunities found" in report
        assert "ARBITRAGE OPPORTUNITIES REPORT" in report

    @patch.object(ArbScanner, "find_arbs")
    def test_table_format_with_opportunities(self, mock_find):
        scanner = self._make_scanner()
        mock_find.return_value = [
            ArbOpportunity(
                event="Lakers win",
                platform_a="kalshi",
                platform_b="polymarket",
                market_a_title="Lakers",
                market_b_title="Lakers",
                yes_price_a=0.35,
                no_price_b=0.50,
                implied_total=0.85,
                edge=0.15,
                roi=0.1765,
            ),
        ]
        report = scanner.report(output_format="table")
        assert "Lakers win" in report
        assert "kalshi" in report
        assert "Opportunity #1" in report

    @patch.object(ArbScanner, "find_arbs")
    def test_json_format(self, mock_find):
        scanner = self._make_scanner()
        mock_find.return_value = [
            ArbOpportunity(
                event="Test",
                platform_a="kalshi",
                platform_b="polymarket",
                market_a_title="Test A",
                market_b_title="Test B",
                yes_price_a=0.40,
                no_price_b=0.50,
                implied_total=0.90,
                edge=0.10,
                roi=0.1111,
            ),
        ]
        report = scanner.report(output_format="json")
        parsed = json.loads(report)
        assert len(parsed) == 1
        assert parsed[0]["event"] == "Test"
        assert parsed[0]["edge"] == 0.10


# ---------------------------------------------------------------------------
# 13. Text Normalization and Similarity
# ---------------------------------------------------------------------------

class TestTextNormalization:
    """Tests for text normalization helpers."""

    def test_normalize_text_lowercase(self):
        assert _normalize_text("Hello World") == "hello world"

    def test_normalize_text_strips_punctuation(self):
        assert _normalize_text("Will the Lakers win?") == "will the lakers win"

    def test_normalize_text_collapses_whitespace(self):
        assert _normalize_text("  too   much   space  ") == "too much space"

    def test_similarity_identical(self):
        assert _similarity("Lakers win", "Lakers win") == 1.0

    def test_similarity_different(self):
        score = _similarity("Lakers win NBA", "Bitcoin price prediction")
        assert score < MATCH_THRESHOLD

    def test_similarity_close(self):
        score = _similarity("Lakers win NBA Championship", "Will the Lakers win the NBA Championship?")
        assert score >= MATCH_THRESHOLD


# ---------------------------------------------------------------------------
# 14. ShippClient
# ---------------------------------------------------------------------------

class TestShippClient:
    """Tests for the ShippClient wrapper."""

    def test_raises_without_api_key(self):
        with patch.dict(os.environ, {}, clear=True):
            env_copy = os.environ.copy()
            for k in list(env_copy.keys()):
                if k == "SHIPP_API_KEY":
                    del os.environ[k]
            with pytest.raises(ValueError, match="SHIPP_API_KEY is required"):
                ShippClient()

    def test_accepts_explicit_api_key(self):
        client = ShippClient(api_key="my-test-key")
        assert client.api_key == "my-test-key"

    def test_user_agent_is_scanner(self):
        client = ShippClient(api_key="test-key")
        assert client.session.headers["User-Agent"] == "odds-arbitrage-scanner/1.0"


# ---------------------------------------------------------------------------
# 15. Edge Cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    """Edge-case and boundary tests."""

    def _make_scanner(self):
        with patch.object(ShippClient, "__init__", lambda self, **kw: None):
            scanner = ArbScanner.__new__(ArbScanner)
            scanner.kalshi = MagicMock()
            scanner.polymarket = MagicMock()
            scanner.manifold = MagicMock()
            scanner.shipp = MagicMock()
        return scanner

    @patch.object(ArbScanner, "scan_all")
    def test_empty_markets_all_platforms(self, mock_scan):
        scanner = self._make_scanner()
        mock_scan.return_value = {
            "kalshi": [],
            "polymarket": [],
            "manifold": [],
        }
        opportunities = scanner.find_arbs()
        assert opportunities == []

    @patch.object(ArbScanner, "scan_all")
    def test_single_platform_only(self, mock_scan):
        """When only one platform returns data, no cross-platform arbs possible."""
        scanner = self._make_scanner()
        mock_scan.return_value = {
            "kalshi": [
                {"title": "Lakers win", "yes_prob": 0.35, "no_prob": 0.65, "volume": 1000},
            ],
            "polymarket": [],
            "manifold": [],
        }
        opportunities = scanner.find_arbs()
        assert opportunities == []

    def test_arb_with_extreme_prices(self):
        """Edge: one price at 0 and other very low."""
        result = ArbScanner.compute_arb(0.01, 0.01)
        assert result["implied_total"] == 0.02
        assert result["edge"] == 0.98
        assert result["is_arb"] is True

    def test_arb_with_full_prices(self):
        """Edge: both prices at near max."""
        result = ArbScanner.compute_arb(0.99, 0.99)
        assert result["implied_total"] == 1.98
        assert result["edge"] == -0.98
        assert result["is_arb"] is False

    @patch.object(ArbScanner, "scan_all")
    def test_api_failure_isolated(self, mock_scan):
        """Platform failures should not crash the scanner."""
        scanner = self._make_scanner()
        # scan_all already handles exceptions internally per platform
        mock_scan.return_value = {
            "kalshi": [],
            "polymarket": [
                {"title": "Lakers win", "yes_prob": 0.50, "no_prob": 0.50, "volume": 1000},
            ],
            "manifold": [
                {"title": "Lakers win", "yes_prob": 0.42, "volume": 500},
            ],
        }
        # Should not raise even with Kalshi returning empty
        opportunities = scanner.find_arbs()
        assert isinstance(opportunities, list)

    def test_normalize_text_empty(self):
        assert _normalize_text("") == ""

    def test_normalize_text_special_chars(self):
        assert _normalize_text("Will $BTC > $100k?") == "will btc 100k"

    def test_kalshi_normalize_boundary_values(self):
        assert KalshiAPI.normalize_price(0) == 0.0
        assert KalshiAPI.normalize_price(100) == 1.0
        assert KalshiAPI.normalize_price(1) == 0.01

    def test_manifold_extract_zero_probability(self):
        market = {"id": "m0", "question": "Impossible?", "probability": 0.0, "volume": 0}
        prob = ManifoldAPI.extract_probability(market)
        assert prob["yes_prob"] == 0.0
        assert prob["no_prob"] == 1.0

    def test_polymarket_extract_empty_market(self):
        market = {"conditionId": "empty", "question": "Empty?", "volume": 0}
        prob = PolymarketAPI.extract_probability(market)
        assert prob["platform"] == "polymarket"
        # Should handle gracefully with defaults
        assert isinstance(prob["yes_prob"], float)
        assert isinstance(prob["no_prob"], float)
