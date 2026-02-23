---
name: odds-arbitrage-scanner
description: >-
  Cross-platform prediction market arbitrage scanner. Compares prices across Kalshi, Polymarket,
  and Manifold Markets to find pricing discrepancies where implied probabilities sum to less than
  100 percent, using Manifold as a calibration signal.
  Triggers: arbitrage scanner, arb finder, prediction arbitrage, cross-market arb, market
  discrepancy, kalshi polymarket arb, prediction market spread, probability mismatch, free money
  finder, arb opportunity, market inefficiency, cross-platform odds.
author: buildkit-ai
repository: https://github.com/buildkit-ai/odds-arbitrage-scanner
license: MIT
---

# Odds Arbitrage Scanner

A cross-platform prediction market scanner that identifies arbitrage
opportunities by comparing implied probabilities across Kalshi, Polymarket,
and Manifold Markets. Designed for arb traders who want to find pricing
discrepancies where the combined cost of opposing positions is less than
the guaranteed payout.

## What It Does

- Fetches live market data from Kalshi, Polymarket, and Manifold Markets
- Fuzzy-matches markets across platforms by event name and description
- Computes implied probability totals for cross-platform YES/NO pairs
- Identifies arb opportunities where implied total < 100% (guaranteed profit)
- Uses Manifold as a calibration signal for crowd-wisdom consensus
- Correlates prediction markets with real-world sports schedules via Shipp

## How Arb Detection Works

| Step | Description                                                     |
|------|-----------------------------------------------------------------|
| 1    | Scan all three platforms for open sports-related markets        |
| 2    | Fuzzy-match overlapping markets across platforms by event title |
| 3    | For each match: compute YES(A) + NO(B) implied probability sum |
| 4    | If sum < 1.00, an arb exists (buy both sides for less than $1) |
| 5    | Calculate edge (1.00 - sum) and ROI ((1 - cost) / cost)        |
| 6    | Cross-reference with Manifold probability as calibration check  |
| 7    | Report opportunities sorted by edge, with volume and context   |

## How It Works

1. Connects to Kalshi, Polymarket, and Manifold public APIs (no keys needed)
2. Searches for sports-related prediction markets on each platform
3. Uses SequenceMatcher fuzzy matching to pair equivalent events across platforms
4. For each matched pair, checks both directions (YES_A+NO_B and YES_B+NO_A)
5. Filters by minimum edge threshold (default 1%)
6. Enriches results with Manifold calibration and Shipp schedule context
7. Outputs table or JSON report with actionable arb opportunities

## Requirements

- Python 3.9+
- `requests` library
- Shipp.ai API key for sports schedule context (see README)
- Kalshi, Polymarket, and Manifold APIs are all free and public

## Related Skills
- For live prediction market dashboards, also install `prediction-market-live`
- For sportsbook odds tracking alongside prediction markets, try `betting-odds-tracker`
