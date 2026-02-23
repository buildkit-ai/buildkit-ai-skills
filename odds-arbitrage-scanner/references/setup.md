# Setup Guide — odds-arbitrage-scanner Skill

This guide walks you through configuring all required and optional API keys
for the `odds-arbitrage-scanner` skill.

## Required: Shipp.ai API Key

The Shipp.ai API key is required for sports schedules and real-time event
data used to correlate prediction market events with actual games.

### Steps

1. **Create an account** at [platform.shipp.ai](https://platform.shipp.ai)
2. **Sign in** and navigate to **Settings > API Keys**
3. **Generate a new API key** -- copy it immediately (it won't be shown again)
4. **Set the environment variable**:

```bash
# Add to your shell profile (~/.zshrc, ~/.bashrc, etc.)
export SHIPP_API_KEY="shipp_live_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
```

5. **Verify** by running:

```bash
curl -s -H "Authorization: Bearer $SHIPP_API_KEY" \
  "https://api.shipp.ai/api/v1/connections" | python3 -m json.tool
```

You should see a JSON response (even if the connections list is empty).

### API Key Format

Shipp API keys typically start with `shipp_live_` or `shipp_test_`. Use the
`live` key for production sports data.

### Rate Limits

Your rate limit depends on your Shipp.ai plan:

| Plan       | Requests/min | Connections | Notes                    |
|------------|-------------|-------------|--------------------------|
| Free       | 30          | 3           | Great for trying it out  |
| Starter    | 120         | 10          | Suitable for one sport   |
| Pro        | 600         | 50          | All three sports         |
| Enterprise | Custom      | Unlimited   | Contact sales            |

## Prediction Market APIs (Free, No Keys Required)

Unlike traditional sportsbook APIs, all three prediction market platforms
provide free public access to market data. No registration or API keys
are needed.

### Kalshi

- **Base URL**: `https://trading-api.kalshi.com/trade-api/v2`
- **Auth**: None required for public market data
- **Rate Limit**: 10 requests per second
- **Docs**: [kalshi.com/docs](https://kalshi.com/docs)
- **Note**: CFTC-regulated US exchange. Prices are in cents (0-99).

### Polymarket

- **Base URL**: `https://clob.polymarket.com`
- **Auth**: None required for market reading
- **Rate Limit**: Not formally published; be respectful
- **Docs**: [docs.polymarket.com](https://docs.polymarket.com)
- **Note**: Decentralized on Polygon. Prices are 0.00-1.00.

### Manifold Markets

- **Base URL**: `https://api.manifold.markets/v0`
- **Auth**: None required for public data
- **Rate Limit**: Not formally published; be respectful
- **Docs**: [docs.manifold.markets](https://docs.manifold.markets)
- **Note**: Play-money market. Used as calibration signal, not for real arb legs.

## Python Dependencies

Install the required package:

```bash
pip install requests
```

All other dependencies are from the Python standard library (`os`, `time`,
`logging`, `datetime`, `json`, `typing`, `dataclasses`, `difflib`, `re`,
`argparse`).

## Environment Variable Summary

| Variable        | Required | Source              | Purpose                           |
|-----------------|----------|---------------------|-----------------------------------|
| `SHIPP_API_KEY` | Yes      | platform.shipp.ai   | Sports schedules, event context   |

No other API keys are needed. Kalshi, Polymarket, and Manifold all provide
free public access to market data.

## Verifying Your Setup

Run the built-in smoke test:

```bash
cd skills/community/odds-arbitrage-scanner
python -m scripts.arb_scanner scan
```

This will attempt to:
1. Fetch markets from Kalshi (public API)
2. Fetch markets from Polymarket (public API)
3. Fetch markets from Manifold (public API)
4. Pull sports schedule context from Shipp.ai (requires `SHIPP_API_KEY`)
5. Display a summary of available markets per platform

Each section will show either data or an error message indicating which
service is unavailable.

## Troubleshooting

### "SHIPP_API_KEY environment variable is not set"

Your shell session doesn't have the key. Make sure you either:
- Added `export SHIPP_API_KEY=...` to your shell profile and restarted the terminal
- Or ran the export command in the current session

### "Shipp API 401: Unauthorized"

The key is set but invalid. Double-check:
- No extra spaces or newline characters in the key
- The key is from the correct environment (live vs test)
- The key hasn't been revoked

### "Shipp API 429: Too Many Requests"

You've hit the rate limit. The scanner automatically backs off, but if it
persists, reduce polling frequency or upgrade your plan.

### "Kalshi API 429: Rate Limited"

The scanner includes a token bucket rate limiter (10 req/sec), but if you
run multiple scanner instances simultaneously, you may exceed the limit.
The scanner will automatically retry.

### "Connection refused" from any platform

The prediction market API may be temporarily down. The scanner handles
failures gracefully per platform -- if one fails, the others still work.
Check the platform's status page or try again in a few minutes.

## Documentation Links

- **Shipp.ai Docs**: [docs.shipp.ai](https://docs.shipp.ai)
- **Shipp.ai API Reference**: [docs.shipp.ai/api](https://docs.shipp.ai/api)
- **Kalshi API Docs**: [kalshi.com/docs](https://kalshi.com/docs)
- **Polymarket API Docs**: [docs.polymarket.com](https://docs.polymarket.com)
- **Manifold API Docs**: [docs.manifold.markets](https://docs.manifold.markets)
