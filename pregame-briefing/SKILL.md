---
name: pregame-briefing
description: >-
  Generates one-command pregame briefing packages combining matchup data, key news stories,
  and crowd prediction probabilities from Manifold Markets. Formatted for sharing in
  newsletters, podcasts, and social media.
  Triggers: pregame briefing, game preview, matchup preview, pregame report, game day briefing,
  pregame summary, game analysis, matchup analysis, pregame package, game preview report,
  scouting report, pregame intel.
author: buildkit-ai
repository: https://github.com/buildkit-ai/pregame-briefing
license: MIT
---

# Pregame Briefing

A one-command pregame package generator that combines real-time schedule data,
key news stories from Google News, and crowd prediction probabilities from
Manifold Markets into a shareable briefing for any upcoming game.

## What It Does

- Pulls today's game schedule from Shipp.ai (teams, start times, venues)
- Fetches the most relevant news headlines for each matchup via Google News RSS
- Retrieves crowd win probabilities from Manifold Markets prediction markets
- Combines everything into a single briefing, formatted for sharing
- Supports multiple output formats: plain text, JSON, and newsletter-ready markdown

## Briefing Contents

| Section           | Source           | Data                                          |
|-------------------|------------------|-----------------------------------------------|
| Matchup Info      | Shipp.ai         | Home/away teams, start time, venue, game ID   |
| Key Stories       | Google News RSS  | Top 5 headlines relevant to the matchup       |
| Crowd Prediction  | Manifold Markets | Win probability, market volume, liquidity      |
| Metadata          | Generated        | Sport, date, timestamp, game count            |

## How It Works

1. Fetches the game schedule for the requested sport and date from Shipp.ai
2. For each game, searches Google News RSS for matchup-specific headlines
3. Searches Manifold Markets for prediction markets matching the matchup
4. Combines schedule data, news context, and crowd predictions into a briefing
5. Formats the output as plain text, JSON, or newsletter-ready markdown
6. Caches news (5 min TTL) and prediction data (2 min TTL) to minimize API calls

## Requirements

- Python 3.9+
- `requests` library
- A data API key for game schedule data (see README)
- Google News RSS and Manifold Markets are free, no keys required

## Related Skills
- For breaking sports news monitoring, also install `sports-news-pulse`
- For live game dashboards with real-time scores, try `game-day-dashboard`
- For injury context to complement pregame reports, install `injury-report-monitor`
