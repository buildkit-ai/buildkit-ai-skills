# odds-arbitrage-scanner

**Find free money across prediction markets.**

A cross-platform arbitrage scanner that compares prices across Kalshi,
Polymarket, and Manifold Markets to identify pricing discrepancies where
implied probabilities sum to less than 100% -- meaning you can buy both
sides for less than the guaranteed payout.

## The Problem

Prediction markets are fragmented. Kalshi, Polymarket, and Manifold each
price the same events independently. When platforms disagree on probability,
the combined cost of YES on one platform and NO on another can drop below
$1.00. That gap is free money -- but it vanishes fast. Manually comparing
prices across three platforms is too slow to capture these windows.

## The Solution

`odds-arbitrage-scanner` continuously scans all three platforms, fuzzy-matches
overlapping markets, and instantly identifies when the implied probability
total drops below 100%. It calculates your exact edge, ROI, and uses Manifold's
well-calibrated crowd wisdom as a sanity check on which side is mispriced.

### What You Get

- **Cross-platform scanning**: Kalshi, Polymarket, and Manifold in one view
- **Fuzzy market matching**: Automatically pairs equivalent events across
  platforms despite different titles
- **Arb detection**: Finds YES+NO pairs where total cost < $1.00
- **Edge & ROI calculation**: Exact profit margin and return on investment
- **Calibration signal**: Manifold consensus as a benchmark for mispricing
- **Schedule context**: Shipp.ai game schedules for sports event timing

## Who This Is For

- **Arb traders** who want automated cross-platform opportunity detection
- **Quant analysts** studying prediction market efficiency and pricing gaps
- **Market makers** looking for mispriced events to provide liquidity
- **Researchers** analyzing cross-market calibration and price discovery

## Setup

### 1. Shipp.ai API Key (Required)

The Shipp API key provides sports schedule context for correlating prediction
market events with real-world games.

```bash
export SHIPP_API_KEY="your-api-key-here"
```

Get one at [platform.shipp.ai](https://platform.shipp.ai).

### 2. Prediction Market APIs (Free, No Keys Required)

All three prediction market APIs are public and require no authentication:

- **Kalshi**: [trading-api.kalshi.com](https://trading-api.kalshi.com) (CFTC-regulated)
- **Polymarket**: [clob.polymarket.com](https://clob.polymarket.com) (Polygon-based)
- **Manifold**: [api.manifold.markets](https://api.manifold.markets) (play-money calibration)

### 3. Install Dependencies

```bash
pip install requests
```

## Usage

### Scan All Platforms

```python
from scripts.arb_scanner import ArbScanner

scanner = ArbScanner()

# Scan all platforms for sports markets
results = scanner.scan_all(sport="nba")
print(f"Kalshi: {len(results['kalshi'])} markets")
print(f"Polymarket: {len(results['polymarket'])} markets")
print(f"Manifold: {len(results['manifold'])} markets")
```

### Find Arb Opportunities

```python
# Find arbs with at least 1% edge
opportunities = scanner.find_arbs(min_edge=0.01, sport="nba")

for opp in opportunities:
    print(f"Event: {opp.event}")
    print(f"  Buy YES on {opp.platform_a} @ {opp.yes_price_a:.1%}")
    print(f"  Buy NO  on {opp.platform_b} @ {opp.no_price_b:.1%}")
    print(f"  Edge: {opp.edge:.1%} | ROI: {opp.roi:.1%}")
```

### Calibration Signal

```python
# Use Manifold as a calibration benchmark
calibration = scanner.get_calibration_signal(sport="nfl")

for entry in calibration:
    print(f"{entry['event']}")
    print(f"  Manifold: {entry['manifold_prob']:.1%}")
    if entry['kalshi_delta']:
        print(f"  Kalshi delta: {entry['kalshi_delta']:+.1%}")
    if entry['polymarket_delta']:
        print(f"  Polymarket delta: {entry['polymarket_delta']:+.1%}")
```

### CLI Usage

```bash
# Scan platforms
python -m scripts.arb_scanner scan --sport nba

# Find arbs with 2% minimum edge
python -m scripts.arb_scanner arbs --min-edge 0.02 --sport nba

# Calibration report
python -m scripts.arb_scanner calibration --sport nfl

# Full report as JSON
python -m scripts.arb_scanner report --format json --min-edge 0.01
```

## Output Format

### Arb Opportunity (JSON)

```json
{
  "event": "Will the Lakers win the NBA Championship?",
  "platform_a": "kalshi",
  "platform_b": "polymarket",
  "market_a_title": "Lakers NBA Championship (Kalshi)",
  "market_b_title": "Will the Lakers win the NBA Championship? (Polymarket)",
  "yes_price_a": 0.35,
  "no_price_b": 0.55,
  "implied_total": 0.90,
  "edge": 0.10,
  "roi": 0.1111,
  "volume_a": 50000,
  "volume_b": 80000,
  "calibration_prob": 0.42,
  "calibration_source": "manifold",
  "detected_at": "2026-02-23T14:30:00+00:00"
}
```

### Report Table

```
================================================================================
  ARBITRAGE OPPORTUNITIES REPORT
  Scanned: 2026-02-23 14:30:00 UTC
  Min edge: 1.0%
  Sport: nba
================================================================================

  Found 1 opportunity(ies):

  --- Opportunity #1 ---
  Event:    Will the Lakers win the NBA Championship?
  Buy YES:  kalshi @ 35.00%
  Buy NO:   polymarket @ 55.00%
  Total:    90.00%
  Edge:     10.00%
  ROI:      11.11%
  Volume:   kalshi=50000  polymarket=80000
  Manifold: 42.00% (calibration)

================================================================================
```

## Architecture

```
arb_scanner.py          Main orchestrator + arb detection + CLI
    |
    +---> kalshi_api.py      Kalshi prediction market client
    |
    +---> polymarket_api.py  Polymarket CLOB client
    |
    +---> manifold_api.py    Manifold Markets client (calibration)
    |
    +---> shipp_wrapper.py   Sports schedule context
```

## How Arb Math Works

For a binary event (YES/NO) traded on two platforms:

```
Platform A: YES price = 0.35 (35 cents)
Platform B: NO  price = 0.55 (55 cents)

Total cost = 0.35 + 0.55 = 0.90 (90 cents)
Guaranteed payout = 1.00 (one side always wins)
Profit = 1.00 - 0.90 = 0.10 (10 cents)
ROI = 0.10 / 0.90 = 11.1%
```

You buy YES on Platform A and NO on Platform B. No matter the outcome,
one of your positions pays out $1.00. You spent $0.90 total. Risk-free
$0.10 profit.

## Rate Limits

| Platform    | Rate Limit     | Cache TTL | Auth Required |
|-------------|----------------|-----------|---------------|
| Kalshi      | 10 req/sec     | 60s       | No            |
| Polymarket  | Unspecified    | 60s       | No            |
| Manifold    | Unspecified    | 120s      | No            |
| Shipp.ai    | Plan-dependent | N/A       | Yes           |

## License

MIT

---

<sub>Powered by [Shipp.ai](https://shipp.ai) real-time data</sub>
