"""
Cross-platform prediction market arbitrage scanner.

Compares prices across Kalshi, Polymarket, and Manifold Markets to find
pricing discrepancies where implied probabilities sum to less than 100%,
indicating a risk-free (or positive-EV) arbitrage opportunity.

Manifold (play-money) is used as a calibration signal for crowd-wisdom
consensus rather than as a direct arb leg.
"""

import argparse
import json
import logging
import re
import sys
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import List, Optional

from scripts.kalshi_api import KalshiAPI
from scripts.polymarket_api import PolymarketAPI
from scripts.manifold_api import ManifoldAPI
from scripts.shipp_wrapper import ShippClient

logger = logging.getLogger(__name__)

# Minimum similarity ratio for fuzzy market matching
MATCH_THRESHOLD = 0.55


@dataclass
class ArbOpportunity:
    """Represents a detected arbitrage opportunity across platforms."""

    event: str
    platform_a: str
    platform_b: str
    market_a_title: str
    market_b_title: str
    yes_price_a: float
    no_price_b: float
    implied_total: float
    edge: float
    roi: float
    volume_a: float = 0
    volume_b: float = 0
    calibration_prob: Optional[float] = None
    calibration_source: str = "manifold"
    detected_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def compute_roi(self) -> float:
        """
        Compute the return on investment for the arb.

        For a two-leg arb (buy YES on platform A, buy NO on platform B):
        Total cost = yes_price_a + no_price_b
        Guaranteed return = 1.00 (one side always wins)
        ROI = (1.00 - total_cost) / total_cost

        Returns:
            ROI as a decimal (e.g., 0.05 for 5%).
        """
        total_cost = self.yes_price_a + self.no_price_b
        if total_cost <= 0:
            return 0.0
        return round((1.0 - total_cost) / total_cost, 6)

    def to_dict(self) -> dict:
        """Convert to a plain dict for JSON serialization."""
        return asdict(self)

    def summary(self) -> str:
        """Human-readable summary of the arb opportunity."""
        lines = [
            f"ARB: {self.event}",
            f"  Buy YES on {self.platform_a} @ {self.yes_price_a:.2%}",
            f"  Buy NO  on {self.platform_b} @ {self.no_price_b:.2%}",
            f"  Implied total: {self.implied_total:.2%} | Edge: {self.edge:.2%} | ROI: {self.roi:.2%}",
        ]
        if self.calibration_prob is not None:
            lines.append(f"  Calibration ({self.calibration_source}): {self.calibration_prob:.2%}")
        else:
            lines.append("  Calibration: N/A")
        return "\n".join(lines)


def _normalize_text(text: str) -> str:
    """Normalize text for fuzzy matching: lowercase, strip punctuation."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text


def _similarity(a: str, b: str) -> float:
    """Compute similarity ratio between two strings."""
    return SequenceMatcher(None, _normalize_text(a), _normalize_text(b)).ratio()


class ArbScanner:
    """
    Cross-platform prediction market arbitrage scanner.

    Scans Kalshi, Polymarket, and Manifold for overlapping markets,
    computes implied probability totals, and identifies arb opportunities
    where the combined cost of YES + NO across platforms is less than $1.00.
    """

    def __init__(self, shipp_api_key: Optional[str] = None):
        """
        Initialize the scanner with API clients.

        Args:
            shipp_api_key: Optional Shipp API key. Falls back to env var.
        """
        self.kalshi = KalshiAPI()
        self.polymarket = PolymarketAPI()
        self.manifold = ManifoldAPI()
        self.shipp = ShippClient(api_key=shipp_api_key)

    def scan_all(self, sport: Optional[str] = None) -> dict:
        """
        Scan all platforms for prediction markets.

        Args:
            sport: Optional sport filter (e.g., 'nba', 'nfl').

        Returns:
            Dict with 'kalshi', 'polymarket', 'manifold' keys,
            each containing a list of normalized market dicts.
        """
        results = {
            "kalshi": [],
            "polymarket": [],
            "manifold": [],
            "scanned_at": datetime.now(timezone.utc).isoformat(),
        }

        # Scan Kalshi
        try:
            query = sport if sport else "sports"
            kalshi_markets = self.kalshi.search_markets(query)
            for market in kalshi_markets:
                ticker = market.get("ticker", "")
                if ticker:
                    prob_data = self.kalshi.get_market_probability(ticker)
                    results["kalshi"].append(prob_data)
            logger.info("Kalshi: found %d markets", len(results["kalshi"]))
        except Exception as e:
            logger.error("Kalshi scan failed: %s", e)

        # Scan Polymarket
        try:
            tag = sport if sport else "sports"
            poly_markets = self.polymarket.get_markets(tag=tag)
            for market in poly_markets:
                prob_data = PolymarketAPI.extract_probability(market)
                results["polymarket"].append(prob_data)
            logger.info("Polymarket: found %d markets", len(results["polymarket"]))
        except Exception as e:
            logger.error("Polymarket scan failed: %s", e)

        # Scan Manifold
        try:
            if sport:
                manifold_markets = self.manifold.get_markets(term=sport, limit=50)
            else:
                manifold_markets = self.manifold.search_sports_markets()
            for market in manifold_markets:
                prob_data = ManifoldAPI.extract_probability(market)
                results["manifold"].append(prob_data)
            logger.info("Manifold: found %d markets", len(results["manifold"]))
        except Exception as e:
            logger.error("Manifold scan failed: %s", e)

        return results

    def match_markets(self, markets_a: list, markets_b: list,
                      threshold: float = MATCH_THRESHOLD) -> list:
        """
        Fuzzy-match markets across two platforms by event name.

        Uses SequenceMatcher to find markets that likely refer to the
        same underlying event.

        Args:
            markets_a: List of normalized market dicts from platform A.
            markets_b: List of normalized market dicts from platform B.
            threshold: Minimum similarity ratio to consider a match.

        Returns:
            List of (market_a, market_b, similarity) tuples.
        """
        matches = []
        used_b = set()

        for market_a in markets_a:
            title_a = market_a.get("title", "")
            if not title_a:
                continue

            best_match = None
            best_score = 0.0

            for idx, market_b in enumerate(markets_b):
                if idx in used_b:
                    continue
                title_b = market_b.get("title", "")
                if not title_b:
                    continue

                score = _similarity(title_a, title_b)
                if score > best_score:
                    best_score = score
                    best_match = (idx, market_b)

            if best_match and best_score >= threshold:
                used_b.add(best_match[0])
                matches.append((market_a, best_match[1], best_score))

        return matches

    @staticmethod
    def compute_arb(market_a_yes: float, market_b_no: float) -> dict:
        """
        Calculate arbitrage metrics for a YES/NO pair across platforms.

        An arb exists when: yes_price_a + no_price_b < 1.0
        meaning you can buy both sides for less than the guaranteed $1 payout.

        Args:
            market_a_yes: YES probability/price on platform A (0.0-1.0).
            market_b_no: NO probability/price on platform B (0.0-1.0).

        Returns:
            Dict with 'implied_total', 'edge', 'roi', 'is_arb'.
        """
        implied_total = market_a_yes + market_b_no
        edge = 1.0 - implied_total
        total_cost = implied_total
        roi = (1.0 - total_cost) / total_cost if total_cost > 0 else 0.0

        return {
            "implied_total": round(implied_total, 4),
            "edge": round(edge, 4),
            "roi": round(roi, 6),
            "is_arb": edge > 0,
        }

    def find_arbs(self, min_edge: float = 0.01, sport: Optional[str] = None) -> List[ArbOpportunity]:
        """
        Find cross-platform arbitrage opportunities.

        Scans all platforms, matches overlapping markets, and identifies
        cases where the implied probability sum is less than (1.0 - min_edge).

        Args:
            min_edge: Minimum edge (profit margin) to report (default 1%).
            sport: Optional sport filter.

        Returns:
            List of ArbOpportunity instances sorted by edge (descending).
        """
        scan_results = self.scan_all(sport=sport)
        opportunities = []

        # Check all platform pairs
        platform_pairs = [
            ("kalshi", "polymarket"),
            ("polymarket", "kalshi"),
            ("kalshi", "manifold"),
            ("polymarket", "manifold"),
        ]

        for platform_a_name, platform_b_name in platform_pairs:
            markets_a = scan_results.get(platform_a_name, [])
            markets_b = scan_results.get(platform_b_name, [])

            if not markets_a or not markets_b:
                continue

            matches = self.match_markets(markets_a, markets_b)

            for market_a, market_b, similarity in matches:
                # Check YES on A + NO on B
                arb_data = self.compute_arb(
                    market_a.get("yes_prob", 0.0),
                    market_b.get("no_prob", 0.0),
                )

                if arb_data["is_arb"] and arb_data["edge"] >= min_edge:
                    # Get calibration from Manifold if not already a Manifold leg
                    calibration = None
                    if platform_a_name != "manifold" and platform_b_name != "manifold":
                        calibration = self._get_calibration_for_market(
                            market_a.get("title", ""), scan_results.get("manifold", [])
                        )

                    opp = ArbOpportunity(
                        event=market_a.get("title", "Unknown"),
                        platform_a=platform_a_name,
                        platform_b=platform_b_name,
                        market_a_title=market_a.get("title", ""),
                        market_b_title=market_b.get("title", ""),
                        yes_price_a=market_a.get("yes_prob", 0.0),
                        no_price_b=market_b.get("no_prob", 0.0),
                        implied_total=arb_data["implied_total"],
                        edge=arb_data["edge"],
                        roi=arb_data["roi"],
                        volume_a=market_a.get("volume", 0),
                        volume_b=market_b.get("volume", 0),
                        calibration_prob=calibration,
                    )
                    opportunities.append(opp)

                # Also check NO on A + YES on B (reverse direction)
                arb_data_rev = self.compute_arb(
                    market_b.get("yes_prob", 0.0),
                    market_a.get("no_prob", 0.0),
                )

                if arb_data_rev["is_arb"] and arb_data_rev["edge"] >= min_edge:
                    calibration = None
                    if platform_a_name != "manifold" and platform_b_name != "manifold":
                        calibration = self._get_calibration_for_market(
                            market_b.get("title", ""), scan_results.get("manifold", [])
                        )

                    opp = ArbOpportunity(
                        event=market_b.get("title", "Unknown"),
                        platform_a=platform_b_name,
                        platform_b=platform_a_name,
                        market_a_title=market_b.get("title", ""),
                        market_b_title=market_a.get("title", ""),
                        yes_price_a=market_b.get("yes_prob", 0.0),
                        no_price_b=market_a.get("no_prob", 0.0),
                        implied_total=arb_data_rev["implied_total"],
                        edge=arb_data_rev["edge"],
                        roi=arb_data_rev["roi"],
                        volume_a=market_b.get("volume", 0),
                        volume_b=market_a.get("volume", 0),
                        calibration_prob=calibration,
                    )
                    opportunities.append(opp)

        # Sort by edge descending
        opportunities.sort(key=lambda x: x.edge, reverse=True)
        return opportunities

    def _get_calibration_for_market(self, title: str, manifold_markets: list) -> Optional[float]:
        """
        Find Manifold calibration probability for a given market title.

        Args:
            title: The market title to match against.
            manifold_markets: List of Manifold market dicts.

        Returns:
            Manifold probability if a match is found, else None.
        """
        if not manifold_markets or not title:
            return None

        best_match = None
        best_score = 0.0

        for market in manifold_markets:
            m_title = market.get("title", "")
            score = _similarity(title, m_title)
            if score > best_score:
                best_score = score
                best_match = market

        if best_match and best_score >= MATCH_THRESHOLD:
            return best_match.get("yes_prob", None)

        return None

    def get_calibration_signal(self, sport: Optional[str] = None) -> list:
        """
        Get Manifold consensus probabilities for sports events.

        Manifold (play-money) tends to have well-calibrated crowd-wisdom
        probabilities. We use it as a benchmark to identify when real-money
        markets (Kalshi, Polymarket) might be mispriced.

        Args:
            sport: Optional sport filter.

        Returns:
            List of dicts with Manifold probability + comparison to
            Kalshi/Polymarket where available.
        """
        scan_results = self.scan_all(sport=sport)
        manifold_markets = scan_results.get("manifold", [])
        kalshi_markets = scan_results.get("kalshi", [])
        poly_markets = scan_results.get("polymarket", [])

        calibration_data = []

        for m_market in manifold_markets:
            entry = {
                "event": m_market.get("title", ""),
                "manifold_prob": m_market.get("yes_prob", 0.0),
                "kalshi_prob": None,
                "polymarket_prob": None,
                "kalshi_delta": None,
                "polymarket_delta": None,
            }

            # Find matching Kalshi market
            for k_market in kalshi_markets:
                if _similarity(m_market.get("title", ""), k_market.get("title", "")) >= MATCH_THRESHOLD:
                    entry["kalshi_prob"] = k_market.get("yes_prob", 0.0)
                    entry["kalshi_delta"] = round(
                        k_market.get("yes_prob", 0.0) - m_market.get("yes_prob", 0.0), 4
                    )
                    break

            # Find matching Polymarket market
            for p_market in poly_markets:
                if _similarity(m_market.get("title", ""), p_market.get("title", "")) >= MATCH_THRESHOLD:
                    entry["polymarket_prob"] = p_market.get("yes_prob", 0.0)
                    entry["polymarket_delta"] = round(
                        p_market.get("yes_prob", 0.0) - m_market.get("yes_prob", 0.0), 4
                    )
                    break

            calibration_data.append(entry)

        return calibration_data

    def report(self, min_edge: float = 0.01, sport: Optional[str] = None,
               output_format: str = "table") -> str:
        """
        Generate a formatted arb opportunities report.

        Args:
            min_edge: Minimum edge to include.
            sport: Optional sport filter.
            output_format: 'table' or 'json'.

        Returns:
            Formatted report string.
        """
        opportunities = self.find_arbs(min_edge=min_edge, sport=sport)

        if output_format == "json":
            return json.dumps(
                [opp.to_dict() for opp in opportunities],
                indent=2,
                default=str,
            )

        # Table format
        lines = []
        lines.append("=" * 80)
        lines.append(f"  ARBITRAGE OPPORTUNITIES REPORT")
        lines.append(f"  Scanned: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
        lines.append(f"  Min edge: {min_edge:.1%}")
        if sport:
            lines.append(f"  Sport: {sport}")
        lines.append("=" * 80)

        if not opportunities:
            lines.append("")
            lines.append("  No arbitrage opportunities found.")
            lines.append("  Markets are efficiently priced at this time.")
            lines.append("")
        else:
            lines.append(f"\n  Found {len(opportunities)} opportunity(ies):\n")

            for i, opp in enumerate(opportunities, 1):
                lines.append(f"  --- Opportunity #{i} ---")
                lines.append(f"  Event:    {opp.event}")
                lines.append(f"  Buy YES:  {opp.platform_a} @ {opp.yes_price_a:.2%}")
                lines.append(f"  Buy NO:   {opp.platform_b} @ {opp.no_price_b:.2%}")
                lines.append(f"  Total:    {opp.implied_total:.2%}")
                lines.append(f"  Edge:     {opp.edge:.2%}")
                lines.append(f"  ROI:      {opp.roi:.2%}")
                if opp.volume_a or opp.volume_b:
                    lines.append(f"  Volume:   {opp.platform_a}={opp.volume_a}  {opp.platform_b}={opp.volume_b}")
                if opp.calibration_prob is not None:
                    lines.append(f"  Manifold: {opp.calibration_prob:.2%} (calibration)")
                lines.append("")

        lines.append("=" * 80)
        return "\n".join(lines)


def main():
    """CLI entry point for the arbitrage scanner."""
    parser = argparse.ArgumentParser(
        description="Cross-platform prediction market arbitrage scanner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m scripts.arb_scanner scan
  python -m scripts.arb_scanner arbs --min-edge 0.02 --sport nba
  python -m scripts.arb_scanner calibration --sport nfl
  python -m scripts.arb_scanner report --format json
        """,
    )

    parser.add_argument(
        "action",
        choices=["scan", "arbs", "calibration", "report"],
        help="Action to perform",
    )
    parser.add_argument(
        "--min-edge",
        type=float,
        default=0.01,
        help="Minimum edge (profit margin) to report (default: 0.01 = 1%%)",
    )
    parser.add_argument(
        "--sport",
        type=str,
        default=None,
        help="Filter by sport (e.g., nba, nfl, soccer)",
    )
    parser.add_argument(
        "--format",
        type=str,
        choices=["table", "json"],
        default="table",
        dest="output_format",
        help="Output format (default: table)",
    )

    args = parser.parse_args()

    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    scanner = ArbScanner()

    if args.action == "scan":
        results = scanner.scan_all(sport=args.sport)
        if args.output_format == "json":
            print(json.dumps(results, indent=2, default=str))
        else:
            for platform, markets in results.items():
                if platform == "scanned_at":
                    continue
                print(f"\n{platform.upper()}: {len(markets)} markets")
                for m in markets[:5]:
                    title = m.get("title", "N/A")
                    yes_p = m.get("yes_prob", 0)
                    print(f"  {title}: YES={yes_p:.1%}")
                if len(markets) > 5:
                    print(f"  ... and {len(markets) - 5} more")

    elif args.action == "arbs":
        opportunities = scanner.find_arbs(min_edge=args.min_edge, sport=args.sport)
        if args.output_format == "json":
            print(json.dumps(
                [opp.to_dict() for opp in opportunities],
                indent=2,
                default=str,
            ))
        else:
            if not opportunities:
                print("No arb opportunities found.")
            else:
                for opp in opportunities:
                    print(opp.summary())
                    print()

    elif args.action == "calibration":
        calibration = scanner.get_calibration_signal(sport=args.sport)
        if args.output_format == "json":
            print(json.dumps(calibration, indent=2, default=str))
        else:
            print("\nCalibration Signal (Manifold vs Real-Money Markets)")
            print("-" * 70)
            for entry in calibration:
                event = entry["event"][:50]
                manifold = entry["manifold_prob"]
                kalshi = entry.get("kalshi_prob")
                poly = entry.get("polymarket_prob")
                print(f"  {event}")
                print(f"    Manifold: {manifold:.1%}", end="")
                if kalshi is not None:
                    print(f"  | Kalshi: {kalshi:.1%} (delta: {entry['kalshi_delta']:+.1%})", end="")
                if poly is not None:
                    print(f"  | Poly: {poly:.1%} (delta: {entry['polymarket_delta']:+.1%})", end="")
                print()

    elif args.action == "report":
        output = scanner.report(
            min_edge=args.min_edge,
            sport=args.sport,
            output_format=args.output_format,
        )
        print(output)


if __name__ == "__main__":
    main()
