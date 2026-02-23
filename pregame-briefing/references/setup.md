# Setup Guide -- pregame-briefing Skill

This guide walks you through configuring all required and optional API keys
for the `pregame-briefing` skill.

## Required: Shipp.ai API Key

The Shipp.ai API key is required for fetching game schedules, start times,
venues, and matchup data used as the foundation of every pregame briefing.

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

## No Key Required: Google News RSS

Google News RSS feeds are publicly available and require no API key or
authentication. The pregame briefing skill uses these feeds to fetch
relevant news headlines for each matchup.

- **Base URL**: `https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en`
- **Rate limit**: Be courteous (the skill caches results with a 5-minute TTL)
- **Data**: Headlines, links, publication dates, source attribution

No registration or setup is needed for Google News.

## No Key Required: Manifold Markets API

The Manifold Markets API is free and requires no API key for read operations.
The pregame briefing skill uses it to fetch crowd prediction probabilities
for upcoming games.

- **Base URL**: `https://api.manifold.markets/v0`
- **Rate limit**: Reasonable use (the skill caches results with a 2-minute TTL)
- **Data**: Win probabilities (0-1), market volume, liquidity pools
- **Docs**: [docs.manifold.markets](https://docs.manifold.markets/api)

No registration or setup is needed for Manifold Markets read access.

## Python Dependencies

Install the required package:

```bash
pip install requests
```

All other dependencies are from the Python standard library (`os`, `time`,
`logging`, `datetime`, `json`, `typing`, `xml.etree.ElementTree`,
`urllib.parse`, `pathlib`).

## Environment Variable Summary

| Variable        | Required | Source             | Purpose                              |
|-----------------|----------|--------------------|--------------------------------------|
| `SHIPP_API_KEY` | Yes      | platform.shipp.ai  | Game schedules, matchup data         |

## Verifying Your Setup

Run the built-in smoke test:

```bash
cd skills/community/pregame-briefing
python3 scripts/briefing.py generate --sport nba --format text
```

This will attempt to:
1. Fetch today's NBA schedule (requires `SHIPP_API_KEY`)
2. Search Google News RSS for matchup headlines (no key needed)
3. Search Manifold Markets for crowd predictions (no key needed)
4. Display a formatted pregame briefing for each game

Each section will show either data or a graceful fallback message.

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

You've hit the rate limit. The skill automatically retries with backoff,
but if it persists, reduce polling frequency or upgrade your plan.

### Google News returns empty results

Google News RSS results depend on the search query matching recent articles.
For less popular teams or matchups, results may be sparse. The skill
automatically supplements with individual team news when matchup-specific
results are thin.

### Manifold Markets returns no prediction

Not every game has a corresponding prediction market on Manifold. The skill
searches multiple query variations but may not find a match for every game.
The briefing will show "No market found" when this happens.

### Cache-related issues

News and Manifold data are cached in `~/.pregame_briefing/`. To clear the
cache and force fresh data:

```bash
rm -rf ~/.pregame_briefing/
```

## Documentation Links

- **Shipp.ai Docs**: [docs.shipp.ai](https://docs.shipp.ai)
- **Shipp.ai API Reference**: [docs.shipp.ai/api](https://docs.shipp.ai/api)
- **Manifold Markets API**: [docs.manifold.markets/api](https://docs.manifold.markets/api)
- **Google News RSS**: No official documentation; uses standard RSS 2.0 format
