# pregame-briefing

**Your pregame prep, done in one command.**

A pregame package generator that pulls matchup data, key news stories, and crowd
prediction probabilities into a single shareable briefing. Built for casual fans,
newsletter writers, and anyone who wants game-day context without the research.

## The Problem

Before every game you want to know: Who's playing? What are people saying? Who's
favored? Getting that info means checking the schedule, scanning headlines across
five news sites, and hunting down prediction markets. By tipoff you've spent 20
minutes assembling what should take 20 seconds.

## The Solution

`pregame-briefing` pulls it all together in one command. It fetches the schedule
from Shipp.ai, grabs the top headlines from Google News RSS, and looks up crowd
win probabilities from Manifold Markets -- then formats everything for sharing.

### What You Get

- **Matchup data**: Home/away teams, start time, venue -- straight from the
  schedule API
- **Key stories**: The 5 most relevant news headlines for each game, sourced
  from Google News with attribution
- **Crowd prediction**: Win probability from Manifold Markets prediction markets,
  with volume and liquidity data
- **Shareable formats**: Plain text for Slack/Discord, JSON for APIs, markdown
  for newsletters

## Who This Is For

- **Casual fans** who want quick game-day context without the research
- **Newsletter writers** who need structured pregame content for their audience
- **Podcast hosts** who want a game preview script ready before recording
- **Fantasy managers** who want matchup context alongside their lineups

## Setup

### 1. API Key for Game Schedules (Required)

You need an API key for game schedule data:

```bash
export SHIPP_API_KEY="your-api-key-here"
```

Get one at [platform.shipp.ai](https://platform.shipp.ai).

### 2. No Other Keys Required

Google News RSS and the Manifold Markets API are both free and require no
authentication. The briefing generator works with just the Shipp API key.

### 3. Install Dependencies

```bash
pip install requests
```

## Usage

### All Games on a Date

```python
from scripts.briefing import PregameBriefing, BriefingFormatter

briefer = PregameBriefing()
formatter = BriefingFormatter()

# Generate briefings for all NBA games today
briefing = briefer.generate("nba")

# Plain text (for Slack, Discord, terminal)
print(formatter.to_text(briefing))

# Newsletter-ready markdown
print(formatter.to_markdown(briefing))

# Structured JSON (for APIs, databases)
print(formatter.to_json(briefing))
```

### Single Game

```python
briefing = briefer.generate_game(
    sport="nba",
    home_team="Los Angeles Lakers",
    away_team="Golden State Warriors",
)
print(formatter.to_text(briefing))
```

### CLI Usage

```bash
# All NBA games today
python scripts/briefing.py generate --sport nba --format text

# Specific date
python scripts/briefing.py generate --sport nba --date 2026-02-18 --format markdown

# Single game
python scripts/briefing.py game --sport nba --home "Los Angeles Lakers" --away "Golden State Warriors"

# JSON output for piping
python scripts/briefing.py generate --sport soccer --format json | jq .
```

## Output Examples

### Plain Text

```
=== NBA PREGAME BRIEFING -- February 18, 2026 ===

--- Golden State Warriors @ Los Angeles Lakers -- 7:30 PM ET ---
  Venue: Crypto.com Arena

  KEY STORIES:
  1. Lakers dominate Warriors in thrilling matchup (ESPN)
  2. Warriors injury update: Curry questionable (NBA.com)
  3. Preview: Lakers at Warriors tonight (CBS Sports)

  CROWD PREDICTION:
  Will the Lakers beat the Warriors tonight?
  Probability: 62.0%
  Market volume: $1,200
  Source: Manifold Markets
```

### Markdown

```markdown
# NBA Pregame Briefing -- February 18, 2026

**2 games on the slate**

## Golden State Warriors @ Los Angeles Lakers | 7:30 PM ET

*Crypto.com Arena*

### Key Stories

- [Lakers dominate Warriors in thrilling matchup](https://...) -- *ESPN*
- [Warriors injury update: Curry questionable](https://...) -- *NBA.com*

### Crowd Prediction

**[Will the Lakers beat the Warriors tonight?](https://manifold.markets/...)**

`[>>>>>>>>>>>>--------]` **62.0%**

Market volume: $1,200 | Source: Manifold Markets
```

## Architecture

```
briefing.py          Main orchestrator + CLI + formatters
    |
    +---> shipp_wrapper.py     Game schedule data
    |
    +---> google_news.py       News headlines via RSS
    |
    +---> manifold_api.py      Crowd prediction probabilities
    |
    +---> ~/.pregame_briefing/ Local caches (news, manifold)
```

## Data Sources

| Source           | Type          | Auth Required | Cache TTL |
|------------------|---------------|---------------|-----------|
| Shipp.ai         | REST API      | Yes (API key) | None      |
| Google News      | RSS Feed      | No            | 5 minutes |
| Manifold Markets | REST API      | No            | 2 minutes |

## License

MIT

---

<sub>Powered by [Shipp.ai](https://shipp.ai) real-time data</sub>
