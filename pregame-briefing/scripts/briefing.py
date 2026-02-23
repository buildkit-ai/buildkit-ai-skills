"""
Pregame Briefing -- Main orchestrator.

Generates one-command pregame briefing packages combining Shipp schedule data,
Google News headlines, and Manifold Markets crowd predictions. Formatted for
sharing in newsletters, podcasts, and social media.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Optional

from .shipp_wrapper import ShippClient
from .google_news import GoogleNewsClient
from .manifold_api import ManifoldClient

logger = logging.getLogger(__name__)


class PregameBriefing:
    """
    Main pregame briefing orchestrator.

    Combines schedule data, news context, and crowd predictions into
    a shareable pregame package for each game on a given date.
    """

    def __init__(
        self,
        shipp_api_key: Optional[str] = None,
        news_cache_dir: Optional[str] = None,
        manifold_cache_dir: Optional[str] = None,
    ):
        """
        Initialize the pregame briefing generator.

        Args:
            shipp_api_key: Shipp API key. Falls back to SHIPP_API_KEY env var.
            news_cache_dir: Optional cache directory for Google News responses.
            manifold_cache_dir: Optional cache directory for Manifold responses.
        """
        self.shipp = ShippClient(api_key=shipp_api_key)
        self.news = GoogleNewsClient(cache_dir=news_cache_dir)
        self.manifold = ManifoldClient(cache_dir=manifold_cache_dir)

    def generate(self, sport: str, date: Optional[str] = None) -> dict:
        """
        Generate a full pregame briefing for all games on a date.

        Args:
            sport: Sport identifier ('nba', 'soccer').
            date: Date in YYYY-MM-DD format. Defaults to today.

        Returns:
            dict with briefing data for all games on the date.
        """
        if date is None:
            date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        logger.info("Generating %s briefing for %s", sport, date)

        # Get schedule
        games = self.shipp.get_games_for_date(sport, date)

        if not games:
            return {
                "sport": sport,
                "date": date,
                "games": [],
                "total_games": 0,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "message": f"No {sport.upper()} games scheduled for {date}.",
            }

        # Build briefing for each game
        briefings = []
        for game in games:
            home_team = game.get("home_team", "Unknown")
            away_team = game.get("away_team", "Unknown")

            matchup = self._get_matchup_info(sport, game)
            news = self._get_news_context(home_team, away_team)
            prediction = self._get_crowd_prediction(home_team, away_team)

            briefing = self._format_briefing(matchup, news, prediction)
            briefings.append(briefing)

        return {
            "sport": sport,
            "date": date,
            "games": briefings,
            "total_games": len(briefings),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    def generate_game(self, sport: str, home_team: str, away_team: str) -> dict:
        """
        Generate a pregame briefing for a single game.

        Args:
            sport: Sport identifier ('nba', 'soccer').
            home_team: Home team name.
            away_team: Away team name.

        Returns:
            dict with single-game briefing data.
        """
        logger.info("Generating briefing for %s @ %s", away_team, home_team)

        matchup = {
            "sport": sport,
            "home_team": home_team,
            "away_team": away_team,
            "start_time": None,
            "venue": None,
            "game_id": None,
            "status": "scheduled",
        }
        news = self._get_news_context(home_team, away_team)
        prediction = self._get_crowd_prediction(home_team, away_team)

        briefing = self._format_briefing(matchup, news, prediction)

        return {
            "sport": sport,
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "games": [briefing],
            "total_games": 1,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    def _get_matchup_info(self, sport: str, game: dict) -> dict:
        """
        Extract matchup information from a schedule game entry.

        Args:
            sport: Sport identifier.
            game: Game dict from the Shipp schedule API.

        Returns:
            Matchup info dict.
        """
        return {
            "sport": sport,
            "home_team": game.get("home_team", "Unknown"),
            "away_team": game.get("away_team", "Unknown"),
            "start_time": game.get("start_time"),
            "venue": game.get("venue"),
            "game_id": game.get("game_id"),
            "status": game.get("status", "scheduled"),
        }

    def _get_news_context(self, team_a: str, team_b: str) -> list:
        """
        Get the top news headlines relevant to the matchup.

        Fetches matchup-specific news and falls back to individual team
        news if matchup search returns few results.

        Args:
            team_a: First team name (typically home).
            team_b: Second team name (typically away).

        Returns:
            List of up to 5 news article dicts.
        """
        # Try matchup-specific news first
        articles = self.news.get_matchup_news(team_a, team_b, max_results=5)

        # If fewer than 3 results, supplement with individual team news
        if len(articles) < 3:
            team_a_news = self.news.get_team_news(team_a, max_results=3)
            team_b_news = self.news.get_team_news(team_b, max_results=3)

            # Merge and deduplicate by title
            seen_titles = {a["title"].lower() for a in articles}
            for article in team_a_news + team_b_news:
                if article["title"].lower() not in seen_titles:
                    articles.append(article)
                    seen_titles.add(article["title"].lower())

        return articles[:5]

    def _get_crowd_prediction(self, team_a: str, team_b: str) -> Optional[dict]:
        """
        Get crowd prediction probability from Manifold Markets.

        Args:
            team_a: First team name (typically home).
            team_b: Second team name (typically away).

        Returns:
            Prediction dict with probability and market info, or None.
        """
        market = self.manifold.find_game_market(team_a, team_b)

        if market is None:
            return None

        probability = market.get("probability")
        if probability is None:
            return None

        return {
            "question": market.get("question", ""),
            "probability": probability,
            "probability_pct": round(probability * 100, 1),
            "volume": market.get("volume"),
            "pool": market.get("pool"),
            "url": market.get("url", ""),
            "source": "Manifold Markets",
        }

    def _format_briefing(self, matchup: dict, news: list, prediction: Optional[dict]) -> dict:
        """
        Combine matchup info, news, and predictions into a single briefing.

        Args:
            matchup: Matchup information dict.
            news: List of news article dicts.
            prediction: Crowd prediction dict or None.

        Returns:
            Complete briefing dict for a single game.
        """
        home = matchup.get("home_team", "Unknown")
        away = matchup.get("away_team", "Unknown")

        briefing = {
            "matchup": {
                "home_team": home,
                "away_team": away,
                "label": f"{away} @ {home}",
                "start_time": matchup.get("start_time"),
                "venue": matchup.get("venue"),
                "game_id": matchup.get("game_id"),
                "status": matchup.get("status"),
                "sport": matchup.get("sport"),
            },
            "news": [
                {
                    "title": article.get("title", ""),
                    "source": article.get("source", ""),
                    "link": article.get("link", ""),
                    "published": article.get("published", ""),
                }
                for article in news
            ],
            "prediction": prediction,
            "news_count": len(news),
            "has_prediction": prediction is not None,
        }

        return briefing


class BriefingFormatter:
    """Formatting helpers for converting briefing data into shareable formats."""

    @staticmethod
    def to_text(briefing: dict) -> str:
        """
        Format a full briefing as shareable plain text.

        Args:
            briefing: Full briefing dict from PregameBriefing.generate().

        Returns:
            Formatted plain text string.
        """
        lines = []
        sport = briefing.get("sport", "").upper()
        date = briefing.get("date", "")
        games = briefing.get("games", [])

        # Try to parse and format the date nicely
        try:
            dt = datetime.strptime(date, "%Y-%m-%d")
            date_str = dt.strftime("%B %d, %Y")
        except (ValueError, TypeError):
            date_str = date

        lines.append(f"=== {sport} PREGAME BRIEFING -- {date_str} ===")
        lines.append("")

        if not games:
            lines.append(briefing.get("message", "No games scheduled."))
            return "\n".join(lines)

        for game in games:
            matchup = game.get("matchup", {})
            label = matchup.get("label", "TBD")
            start_time = matchup.get("start_time")

            # Format time
            time_str = ""
            if start_time:
                try:
                    dt = datetime.fromisoformat(start_time.replace("Z", "+00:00"))
                    time_str = f" -- {dt.strftime('%I:%M %p ET')}"
                except (ValueError, AttributeError):
                    time_str = f" -- {start_time}"

            lines.append(f"--- {label}{time_str} ---")

            venue = matchup.get("venue")
            if venue:
                lines.append(f"  Venue: {venue}")

            lines.append("")

            # News section
            news = game.get("news", [])
            if news:
                lines.append("  KEY STORIES:")
                for i, article in enumerate(news, 1):
                    title = article.get("title", "")
                    source = article.get("source", "")
                    source_str = f" ({source})" if source else ""
                    lines.append(f"  {i}. {title}{source_str}")
                lines.append("")

            # Prediction section
            prediction = game.get("prediction")
            if prediction:
                question = prediction.get("question", "")
                prob_pct = prediction.get("probability_pct", 0)
                volume = prediction.get("volume")

                lines.append("  CROWD PREDICTION:")
                lines.append(f"  {question}")
                lines.append(f"  Probability: {prob_pct}%")
                if volume:
                    lines.append(f"  Market volume: ${volume:,.0f}")
                lines.append(f"  Source: {prediction.get('source', 'Manifold Markets')}")
                lines.append("")
            else:
                lines.append("  CROWD PREDICTION: No market found")
                lines.append("")

        lines.append(f"Generated: {briefing.get('generated_at', '')}")
        return "\n".join(lines)

    @staticmethod
    def to_json(briefing: dict) -> str:
        """
        Format a full briefing as structured JSON.

        Args:
            briefing: Full briefing dict from PregameBriefing.generate().

        Returns:
            Formatted JSON string.
        """
        return json.dumps(briefing, indent=2, default=str)

    @staticmethod
    def to_markdown(briefing: dict) -> str:
        """
        Format a full briefing as newsletter-ready markdown.

        Args:
            briefing: Full briefing dict from PregameBriefing.generate().

        Returns:
            Markdown-formatted string.
        """
        lines = []
        sport = briefing.get("sport", "").upper()
        date = briefing.get("date", "")
        games = briefing.get("games", [])

        # Try to parse and format the date nicely
        try:
            dt = datetime.strptime(date, "%Y-%m-%d")
            date_str = dt.strftime("%B %d, %Y")
        except (ValueError, TypeError):
            date_str = date

        lines.append(f"# {sport} Pregame Briefing -- {date_str}")
        lines.append("")

        if not games:
            lines.append(f"*{briefing.get('message', 'No games scheduled.')}*")
            return "\n".join(lines)

        lines.append(f"**{len(games)} game{'s' if len(games) != 1 else ''} on the slate**")
        lines.append("")

        for game in games:
            matchup = game.get("matchup", {})
            label = matchup.get("label", "TBD")
            start_time = matchup.get("start_time")

            # Format time
            time_str = ""
            if start_time:
                try:
                    dt = datetime.fromisoformat(start_time.replace("Z", "+00:00"))
                    time_str = f" | {dt.strftime('%I:%M %p ET')}"
                except (ValueError, AttributeError):
                    time_str = f" | {start_time}"

            lines.append(f"## {label}{time_str}")
            lines.append("")

            venue = matchup.get("venue")
            if venue:
                lines.append(f"*{venue}*")
                lines.append("")

            # News section
            news = game.get("news", [])
            if news:
                lines.append("### Key Stories")
                lines.append("")
                for article in news:
                    title = article.get("title", "")
                    source = article.get("source", "")
                    link = article.get("link", "")
                    source_str = f" -- *{source}*" if source else ""
                    if link:
                        lines.append(f"- [{title}]({link}){source_str}")
                    else:
                        lines.append(f"- {title}{source_str}")
                lines.append("")

            # Prediction section
            prediction = game.get("prediction")
            if prediction:
                question = prediction.get("question", "")
                prob_pct = prediction.get("probability_pct", 0)
                volume = prediction.get("volume")
                url = prediction.get("url", "")

                lines.append("### Crowd Prediction")
                lines.append("")
                if url:
                    lines.append(f"**[{question}]({url})**")
                else:
                    lines.append(f"**{question}**")
                lines.append("")

                # Visual probability bar
                filled = int(prob_pct / 5)
                empty = 20 - filled
                bar = ">" * filled + "-" * empty
                lines.append(f"`[{bar}]` **{prob_pct}%**")
                lines.append("")

                if volume:
                    lines.append(f"Market volume: ${volume:,.0f} | Source: {prediction.get('source', 'Manifold Markets')}")
                else:
                    lines.append(f"Source: {prediction.get('source', 'Manifold Markets')}")
                lines.append("")
            else:
                lines.append("### Crowd Prediction")
                lines.append("")
                lines.append("*No prediction market found for this matchup.*")
                lines.append("")

            lines.append("---")
            lines.append("")

        lines.append(f"*Generated: {briefing.get('generated_at', '')}*")
        lines.append("")
        lines.append("*Powered by [Shipp.ai](https://shipp.ai) real-time data*")
        return "\n".join(lines)


def main():
    """CLI entry point for the pregame briefing generator."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Pregame Briefing -- One-command pregame packages"
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Generate command (all games for a date)
    gen_parser = subparsers.add_parser(
        "generate", help="Generate briefings for all games on a date"
    )
    gen_parser.add_argument(
        "--sport",
        choices=["nba", "soccer"],
        default="nba",
        help="Sport to generate briefings for (default: nba)",
    )
    gen_parser.add_argument(
        "--date",
        default=None,
        help="Date in YYYY-MM-DD format (default: today)",
    )
    gen_parser.add_argument(
        "--format",
        choices=["text", "json", "markdown"],
        default="text",
        help="Output format (default: text)",
    )

    # Game command (single game)
    game_parser = subparsers.add_parser(
        "game", help="Generate briefing for a single game"
    )
    game_parser.add_argument(
        "--sport",
        choices=["nba", "soccer"],
        default="nba",
        help="Sport (default: nba)",
    )
    game_parser.add_argument(
        "--home",
        required=True,
        help="Home team name",
    )
    game_parser.add_argument(
        "--away",
        required=True,
        help="Away team name",
    )
    game_parser.add_argument(
        "--format",
        choices=["text", "json", "markdown"],
        default="text",
        help="Output format (default: text)",
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.command is None:
        parser.print_help()
        return

    briefer = PregameBriefing()
    formatter = BriefingFormatter()

    if args.command == "generate":
        briefing = briefer.generate(args.sport, date=args.date)
    elif args.command == "game":
        briefing = briefer.generate_game(args.sport, args.home, args.away)
    else:
        parser.print_help()
        return

    # Format output
    if args.format == "json":
        print(formatter.to_json(briefing))
    elif args.format == "markdown":
        print(formatter.to_markdown(briefing))
    else:
        print(formatter.to_text(briefing))


if __name__ == "__main__":
    main()
