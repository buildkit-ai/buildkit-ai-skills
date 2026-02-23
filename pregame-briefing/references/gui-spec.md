# GUI Specification: pregame-briefing

## Design Direction
- **Style:** Card-based briefing layout optimized for quick scanning and easy sharing. Each game gets a self-contained card with matchup header, news sidebar, and prediction gauge. Clean and inviting for casual fans, with enough data density for newsletter writers. Shareable by design -- every card is screenshot-ready.
- **Inspiration:** The Athletic game preview cards, Apple News story cards on Dribbble, ESPN game day preview layouts on Behance
- **Mood:** Informative, approachable, game-day energy, shareable

## Layout
- **Primary view:** Vertical card stack (70% center) with date/sport selector bar (top) and sharing toolbar (sticky bottom). Each game card contains: team matchup header with logos, news headlines sidebar, prediction probability gauge, and start time/venue. Cards are self-contained and individually shareable.
- **Mobile:** Full-width cards in a vertical scroll. Team logos and matchup header stack vertically. News headlines collapse to 3 items with "See more" expand. Prediction gauge simplifies to a horizontal bar. Share button floats at bottom-right of each card.
- **Header:** Sport selector pills (NBA, Soccer) on left, date picker (center), and refresh/share-all button on right. Minimal chrome to maximize card real estate. Background uses team primary color gradient when a single game is selected.

## Color Palette
- Background: #0F172A (Slate Dark)
- Surface: #1E293B (Slate Panel)
- Card background: #1E293B with subtle gradient border using team colors
- Primary accent: #3B82F6 (Bright Blue) -- interactive elements, links, share buttons
- Success: #22C55E (Prediction Green) -- high probability, favorable predictions
- Warning: #F59E0B (Amber) -- moderate probability, close matchups
- Danger: #EF4444 (Red) -- low probability, breaking news indicators
- Text primary: #F8FAFC (Slate White)
- Text secondary: #94A3B8 (Slate Grey)

## Component Structure
- **GameBriefingCard** -- Self-contained card for one game. Contains: MatchupHeader (team logos, names, start time, venue), NewsSidebar (scrollable headline list), PredictionGauge (probability visualization), and ShareBar (copy, tweet, newsletter export). Card has a subtle team-color gradient left border.
- **MatchupHeader** -- Top section of each card. Team logos (48px) flanking a "vs" or "@" divider. Team names in bold. Below: start time, venue, and game status badge (Scheduled/Live/Final). Background uses subtle team color tints.
- **NewsSidebar** -- Right column within the card (40% width on desktop, full-width on mobile). Lists 3-5 headlines as compact rows: source icon, headline text (truncated to 2 lines), and timestamp. Each row links to the full article. Source attribution in muted text.
- **PredictionGauge** -- Circular or semicircular probability gauge (120px diameter). Fill color transitions from red (0%) through amber (50%) to green (100%). Center shows percentage in large bold text. Below: market question text, volume, and "Powered by Manifold" attribution link.
- **ShareBar** -- Sticky bottom strip on each card. Buttons: Copy as Text (clipboard icon), Copy as Markdown (code icon), Tweet (bird icon), Share (generic share icon). Each generates the appropriate format from the card's data.
- **DateSelector** -- Horizontal date strip showing today + 3 future days as selectable pills. Today is highlighted. Selecting a date refreshes all cards for that date's games.
- **SportPills** -- Horizontal toggle pills for sport selection. Active sport has filled background. Inactive sports are outlined. Switching triggers a smooth card transition animation.

## Typography
- Headings: Inter Bold, 18-24px, letter-spacing -0.01em, #F8FAFC
- Body: Inter Regular, 14-16px, line-height 1.5, #94A3B8 for secondary, #F8FAFC for primary
- Stats/numbers: JetBrains Mono Bold, 24-32px for probability percentage, 14px for volume/metadata, tabular-nums enabled
- News headlines: Inter Medium, 14px, line-height 1.4, max 2 lines with ellipsis truncation

## Key Interactions
- **Card share:** Tapping the share button on any card generates a formatted version of that card's data (text, markdown, or image) and copies it to the clipboard. A brief "Copied!" toast confirms the action.
- **News headline tap:** Tapping a news headline opens the full article in a new tab/browser. Long-pressing reveals a tooltip with the full headline text and source.
- **Prediction gauge hover:** Hovering the gauge reveals a tooltip with: full market question, YES/NO pool sizes, total volume, market creation date, and a "View on Manifold" link.
- **Sport switching:** Toggling between NBA and Soccer triggers a 200ms card fade-out/fade-in transition as the new sport's games load.
- **Date selection:** Selecting a future date loads the schedule for that day. Cards slide in from the right with a 250ms ease-out animation. If no games are scheduled, a friendly empty state appears.
- **Card expansion (mobile):** On mobile, tapping a card expands it to show all 5 news headlines (instead of 3) and the full prediction details. Tapping again or scrolling past collapses it.
- **Pull-to-refresh:** Pulling down on the card stack triggers a refresh, re-fetching schedule, news, and prediction data. A subtle loading skeleton replaces cards during refresh.

## Reference Screenshots
- [The Athletic Game Preview on Dribbble](https://dribbble.com/search/sports-game-preview-card) -- Clean card-based game preview layout with team logos, matchup info, and story highlights
- [Apple News Story Cards on Behance](https://www.behance.net/search/projects?search=news+card+dark+ui) -- Shareable card design with headline lists, source attribution, and clean typography
- [ESPN Game Day Layout on Mobbin](https://mobbin.com/search/sports-game-preview) -- Matchup header with team colors, prediction meters, and news sidebar integration
