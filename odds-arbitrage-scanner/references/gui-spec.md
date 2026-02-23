# GUI Specification: odds-arbitrage-scanner

## Design Direction
- **Style:** Arb-focused dark dashboard built for professional traders. Opportunity cards dominate the view with prominent edge percentages and platform comparison columns. Color intensity scales with edge size -- bigger edges glow brighter. Every pixel serves the question: "Where is the free money right now?"
- **Inspiration:** Crypto arbitrage dashboards on Dribbble, Bloomberg Terminal spread views, DeFi yield aggregator interfaces on Behance
- **Mood:** Precise, opportunistic, high-signal, profitable

## Layout
- **Primary view:** Vertical list of ArbOpportunity cards (70%) with a platform comparison sidebar (30% right). Each card shows: event title, YES/NO prices per platform, implied total bar, edge percentage badge, ROI, and volume. Sidebar shows the selected opportunity's full breakdown: price history, calibration signal, and platform detail. Top bar (48px) for sport filter, min-edge slider, and scan timestamp.
- **Mobile:** Full-width opportunity cards in a scrollable list. Platform comparison collapses into a horizontally swipeable section within each card. Sidebar becomes a bottom sheet on card tap. Edge badges remain prominent at all sizes.
- **Header:** Compact control bar with: sport filter pills (left), min-edge slider with live value label (center), scan status indicator with last-scanned timestamp and refresh button (right).

## Color Palette
- Background: #0A0A0F (Deep Black)
- Surface: #15151F (Dark Slate)
- Primary accent: #10B981 (Emerald Green) -- arb opportunities, positive edge, profitable signals
- Edge high: #10B981 (Emerald Green) -- edges above 5%, strong opportunities
- Edge medium: #F59E0B (Amber) -- edges 2-5%, moderate opportunities
- Edge low: #6B7280 (Grey) -- edges below 2%, marginal opportunities
- Danger: #EF4444 (Red) -- no arb / negative edge, overpriced markets
- Text primary: #F9FAFB (Near White)
- Text secondary: #9CA3AF (Cool Grey)

## Component Structure
- **ArbCard** -- Primary opportunity display. Contains: event title (bold), two PlatformPriceColumns side by side, ImpliedTotalBar spanning full width, EdgeBadge (prominent, color-coded), ROI value, volume indicators for both platforms. Border-left color matches edge intensity. Subtle glow effect on high-edge cards.
- **PlatformPriceColumn** -- Displays a single platform's price data within an ArbCard. Shows: platform logo/name, YES price, NO price, volume. Highlighted cell shows the price being used in the arb leg (YES or NO).
- **EdgeBadge** -- Prominent rounded badge showing edge percentage. Background color scales with edge size: emerald for >5%, amber for 2-5%, grey for <2%. Font size is larger than surrounding text. Includes a subtle pulse animation on newly detected opportunities.
- **ImpliedTotalBar** -- Horizontal progress bar showing the implied probability total. Full width = 100%. The bar fills to the implied total (e.g., 90% filled). The gap between the bar and 100% is highlighted in emerald (this is the edge). Numeric values displayed at each end.
- **CalibrationIndicator** -- Small badge showing Manifold consensus probability next to the event title. If Manifold agrees with the arb direction, badge is emerald. If it disagrees, badge is amber with a warning tooltip.
- **PlatformComparisonTable** -- In the sidebar, a three-column table (Kalshi | Polymarket | Manifold) showing YES/NO prices for the selected event. Best price per row highlighted. Delta values shown between columns.
- **ScanStatusIndicator** -- Top-right indicator showing: last scan timestamp, number of markets scanned per platform, number of arbs found. Animated spinner during active scan. Green dot when scan is fresh (<60s), amber when stale (>5min).
- **MinEdgeSlider** -- Horizontal range slider (0.1% to 10%) with a live numeric label. Adjusting the slider instantly filters the opportunity list. Default position: 1%.

## Typography
- Headings: Inter Semi-Bold, 16-20px, letter-spacing -0.01em, #F9FAFB
- Body: Inter Regular, 13-14px, line-height 1.4, #9CA3AF for secondary, #F9FAFB for primary
- Edge/ROI values: JetBrains Mono Bold, 18-24px for edge badges, 14-16px for ROI and price values, tabular-nums enabled
- Platform names: Inter Medium, 12px, uppercase, letter-spacing 0.05em, #9CA3AF

## Key Interactions
- **Card hover:** Hovering an ArbCard slightly elevates it (2px shadow increase), reveals a "View Details" action, and shows a tooltip with the full event title if truncated.
- **Card selection:** Clicking an ArbCard selects it with an emerald left-border glow and populates the sidebar with the full PlatformComparisonTable, calibration details, and price history chart.
- **Edge slider adjustment:** Dragging the MinEdgeSlider instantly filters the opportunity list with a 100ms debounce. Cards fade out/in with a 150ms opacity transition. The count badge in the header updates in real-time.
- **Scan refresh:** Clicking the refresh button in the ScanStatusIndicator triggers a full re-scan. The spinner animates, cards update with a subtle flash effect on changed values, and new opportunities slide in from the top with a 200ms slide animation.
- **Platform column highlight:** Within an ArbCard, the active arb leg cell (the YES or NO being bought) has an emerald background tint and a subtle "BUY" label overlay. The opposing leg on the other platform has the same treatment.
- **Sort toggle:** Clicking column headers (Edge, ROI, Volume) re-sorts the opportunity list with a 150ms reflow animation. Active sort column header has an emerald underline.

## Reference Screenshots
- [Crypto Arbitrage Dashboard on Dribbble](https://dribbble.com/search/arbitrage-dashboard-dark) -- Multi-exchange price comparison cards with edge indicators and profit calculations
- [Bloomberg Terminal Spread View on Behance](https://www.behance.net/search/projects?search=bloomberg+terminal+dark) -- Dense financial data grid with color-coded pricing differentials and real-time updates
- [DeFi Yield Aggregator on Mobbin](https://mobbin.com/search/defi-yield-dashboard) -- Opportunity cards with percentage badges, protocol comparison columns, and value-ranking interfaces
