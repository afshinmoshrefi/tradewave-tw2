# TradeWave Ecosystem - Single Source of Truth (TW1 + TW2)

> **READ THIS FIRST, before planning or doing ANY TradeWave task.** This is the
> canonical, code-verified map of the whole ecosystem. It exists so agents and
> sessions stop guessing, duplicating, and mis-modeling the system. If a memory
> file disagrees with this doc, this doc wins (it was built by reading the actual
> code + the live `.151`/`.176` boxes on 2026-05-22).
>
> **KEEP IT CURRENT (hard rule):** any change that alters architecture, a data
> flow, a deploy step, an invariant, or a path MUST update this doc in the SAME
> commit. Operational deploy detail lives in `ops/OPERATIONS.md`; cutover detail
> in `ops/PROD_CUTOVER.md`; this doc is the high-level map that points into them.
>
> Citations are `file:line` or box name. "OPEN" / "DRIFT" flags mark verified
> gaps and stale references found during the audit - see §13.

---

## Shared Work and Bug Memory

[Shared Work Management](WORK_MANAGEMENT.md) defines provider-neutral ownership,
authorization, evidence and handoffs for bugs and features. [Bug Memory](bugs/README.md)
owns outstanding/resolved defect status; [Task Register](tasks/README.md) owns other
substantive work. This ecosystem document remains the architecture/implementation
map. Private agent memories point to these shared records; they are not required
to resume work. The owner wants interchangeable agents with no provider preference.

## 1. The mental model (internalize this)

- **Calculation authority (owner requirement, reaffirmed September 9, 2026):**
  every mathematical result TradeWave already provides must be consumed unchanged
  for the identical study. Never duplicate or correct it in SMN, a renderer,
  model, helper or verifier. Preserve selected years/election phase, dates,
  direction, instrument and engine conventions. A suspected error requires a
  documented TradeWave bug and agreement with Afshin before an engine correction.
  Genuinely new calculations are allowed only after establishing TradeWave does
  not already provide them. Compare client values to retained engine responses;
  a second implementation or a matching test is not authority. The installed
  `tradewave-calculation-authority` skill enforces this agent workflow, not a
  runtime guarantee. See section 7.1 for the owner-approved normalized projection overlay and the retracted methodology change.
- **The appserver is the data engine.** It is the ONLY component with the market
  data (CSV/parquet) and the seasonal-pattern computation. **Everything else -
  the React wave-viewer, the web tier, every content generator (home page,
  scorecard, tickers, daily pick), the SMN pipeline - is a CLIENT** that queries
  the appserver over HTTP and must authenticate first. "Why does X log into the
  appserver?" -> because X needs opportunity/chart data and the appserver gates it.
- **Content is generated, then served static.** Marketing/content pages (home,
  scorecard, `/patterns/` tickers, insights, SMN articles) are pre-generated to
  static HTML by Python generators and served by nginx off disk. The Flask web
  tier only handles auth, the `/app/` React shell, account/billing, admin.
- **TW1's WordPress is bypassed for content.** TW1 still has WordPress (for
  membership/UMP), but nginx serves the content URLs from a static `_static/`
  tree, overriding WP. There is no "WordPress page rendering" for that content.
- **TW2 = WordPress-removal rebuild of TW1.** Same appserver/data lineage and the
  same React app; the WP/UMP/PHP auth+membership producer is replaced by WorkOS +
  Stripe + Postgres + Flask, keeping the React consumer and the appserver
  `/login` handshake protocol unchanged.

---

### Buy & Hold Across Time (TW-TASK-0025)

Phase-one engine endpoint `/buy_hold_across_time` accepts the existing appserver JWT,
a resource ID in US stocks (0..4), indices (5) or ETFs (11) (indices/ETFs added 2026-12-04
for investors; index responses say "price only, dividends not included"), up to three exact group-member symbols and up to three
calendar-year horizons from 1,2,4,6,10,15,20. It checks current market entitlement,
rejects date-locked tiers, and bounds earliest purchase by the existing history cap.
The React Analysis menu opens a dedicated responsive historical comparison view;
seasonal Years and existing Buy & Hold behavior remain separate.
The historical view supports mouse-drag zoom and an overview with resize/pan handles,
keyboard arrows and Reset view. Visible points determine the displayed Y bounds.
Range changes filter presentation only: no API refetch or recomputation of engine values.

`holding_returns.long_return_pct` owns the unchanged rounded close-to-close formula
previously inline in ChartData4; ChartData4 and `buy_hold_across_time.completed_holds`
share it. The new engine iterator is necessary because ChartData4 is an annual
seasonal sample with day-count alignment, not an every-purchase-date calendar-year
series. No calculation is copied into React. Each point buys at an observed trading
close, adds calendar years (February 29 -> February 28 when needed), and exits on the
first observed session on/after that anniversary. An unobserved exit produces no point.
Unlike the existing seasonal December-31 convention, this new fixed-year contract never
shortens a holding period. Every series ends independently at its latest completed hold.
The engine returns total gain rounded to two decimals and hypothetical $1,000 ending
value derived from that same rounded gain; no annualization, ML or forecasts.

Price basis is the existing stored adjusted close returned by `get_symbol_csv`.
EODHD documents its adjusted_close as split AND dividend adjusted:
https://eodhd.com/financial-apis/api-for-historical-data-and-volumes .
`get_symbol_csv.adjust` and `data_updater/EOD_downloader3.adjust` store this as close
and retain adj_factor. However, `update_client2` appends incoming rows without
retroactively rescaling prior history. The delta update-server contract filters after last_date, so it cannot communicate
historical revisions. get_symbol_csv refreshes missing/stale files in full, but a current
last date is not proof of adjustment consistency. TW-BUG-0036 owns the reproduced Dev
IBM defect and audit scope. This view discloses the limitation and does not promise an
explicit cash-dividend ledger or dividend-reinvestment-account simulation. Never add
cash dividends on top of the adjusted series without resolving double counting.

### Study: conditional seasonal question (TW-TASK-0038)

A Study answers "when SYMBOL was down (or up) in window A, what did it do in window B?".
Appserver route `GET /Study` (`appserver/appserver/study.py`, registered after
Buy & Hold in `appserver.py`) takes `resourceID, symbol, condition=down|up,
when_start=MM-DD, when_days, then_start=MM-DD, then_days` (inclusive calendar days),
`years` 2..100, `pe=cons|pe0..pe3` and optional `since=YYYY` (first WHEN year; the
lookback then covers every year from it). Access (free belief checks, owner decision
2026-12-04, see "Study access modes" below) is wider than Buy & Hold's. Gotcha: ChartData4's `pe#-N` counts the
unfinished current year when it is a cycle year, so the route asks for N+1 and keeps the
last N finished pairs. The response returns `first_year`/`last_year` so the UI can say
"15 midterm years since 1966".

Calculation authority: Study never computes a return or a statistic. It calls the real
`getChartData4` in-process (`inspect.unwrap` + `test_request_context`, the
portfolio-scenarios pattern) with the caller's token, `exact_window=1` and
`comparison_direction=long`:
1. WHEN window with `years` (or `pe#-years`) gives each year's engine return.
2. THEN window with a numeric span covering every completed WHEN year.
3. Years pair by entry year plus `year_offset` (1 when THEN starts in the next calendar
   year, for example Dec -> Jan or Q4 -> Q1). Down means a WHEN return below 0, up means
   above 0; a flat year is neither.
4. Group statistics (matching, other, all pairs) come from ChartData4's own stats block
   through the new opt-in query `entry_years=YYYY,...`. It keeps only the listed completed
   rows, adds no current-year placeholder, and extends the Redis key
   (`_entry_years_...`). Without the parameter, ChartData4 is unchanged.

Conventions inherited from the engine: in group stats a THEN return >= 0 counts as up;
the PE filter tests the WHEN entry year; years still in progress are never in stats and
appear as `live` (when/then state done|running|waiting). The `small_sample` flag means
fewer than 8 matching years. The response carries no prices.

Two symbols: `/Study` also takes optional `then_symbol` and `then_resourceID` (default:
the WHEN symbol and market). THEN engine calls and group statistics use them, and the access
mode is decided from both markets.

Bar chart "Show current year bar" (owner 2026-12-17, Settings > Bar Chart, localStorage
`showCurrentYearBar`, default on): when off, `barChartRows.js:visibleBarRows` drops the
trailing `completed === false` row(s) (in-progress year or the 0,0,0 placeholder) and, since
2026-12-18, any trailing row whose year >= the analytics year (a finished current-year window
too) from what `BarChart` draws only. ChartData4 is NOT re-requested with `report_completed_years` on
purpose: the newest row drives `lineChartYear`, the "Current" price chart and the
active-trade projection, and stats are already completed-years-only. The desktop Cumulative Return heading
has an "i" (`cumulativeReturnInfo.js`) that describes `Common.cumulativeReturn` and the
SPX Jan-1 full-year comparison.

Trend chart zoom (owner 2026-12-07, for article/blog images): a "Zoom" select above the
trend chart (Full, +/- 2 weeks, 1/2/3 months; `web-react/src/components/trendZoom.js`,
localStorage `tw_trend_zoom_days`). View only: x-axis min/max = window indexes +/- margin
(Chart.js 3 then fits the y axis to the visible days); the edge drags read the live
pixels-per-day from the chart, and a zoomed ratio is never saved to the `sc_ratio_txt` cookie.
`Common.trend_chart_left_gap_days` is now an exported `let` (live binding) = max(14, zoom
margin), changed only by `setTrendChartLeftGap`; every trend-start setter and the request gate
read the same value, so a wider zoom loads that many days before the window.

Explain This Pattern (owner 2026-12-07; panel Fable + Astra + Carbon): Analysis menu item
in the Wave Viewer opens `ExplainPatternDialog`, a private ~300-word beginner article built by
`patternArticle.buildPatternArticle` from the SAME ChartData4 rows/stats the screen shows (no
LLM, no new math; template-only so no number can be invented). Rules: counts not bare percents
("Rose in 10 of 11 Years"), losing years named, trend Against/Neutral in the headline plus a
warning box, past tense, advice-word lint (`adviceWordsIn`), "Avg Profit" = WINNING-years
average vs "Avg Profit - All"/"Median Profit" = all years, S&P Buy & Hold shown as a different
kind of result. Refuses (null) when engine counts and rows disagree. Embeds the bar and trend
chart (with zoom) at 2x; Copy Text. Note: the viewer's "N years" includes this year's window
once finished (N+1 bars in December); the article repeats the engine count.

Timing Check (owner 2026-12-08; panel pick of Fable + Astra + Carbon): Analysis menu item
"Timing Check..." opens `TimingCheckDialog` for the loaded symbol: "I plan to Sell/Buy within
4/8/13/26 weeks". Appserver `GET /TimingCheck` (`timing_check.py`; params resourceID, symbol,
action buy|sell, weeks 4|8|13|26, years 10|15|20) runs ONE in-process exact-window ChartData4
call per candidate week (today -> today+7k; weekly, every 2 weeks for 26), max 13 calls. It only
counts years where waiting helped (sell: engine return > 0; buy: < 0), overall and per older/newer
half, picks the worst year, and flips the sign for buy ("effect" > 0 = good for the user); median
and average are the engine's. "Steady" week = >= 8 years, helped in >= 2 of 3, both halves > half,
engine median helps. Verdict consistent | none ("timing has not mattered") | few_years; never names
a single best week. Access = `belief_access.acquire` (plan / any_market grant / ONE free belief check
per Timing Check, refunded on failure; source 'timing_check'). UI: optional $ amount (dollar effect =
amount x engine %), CSV download. Rate limit 10/minute.
Timing Check in Tara (2026-12-08): `chatbot._timing_check_reply` is a deterministic route (words,
not the model, pick it: `_TIMING_RE` = now-or-wait wording, "timing check", "should I wait to
sell"; "best time to buy X" stays a seasonal-window question). It calls
`app.extensions['tw_timing_check']` with the verified chat token/claims (same access + free check
as the screen), replies with `timing_check.format_timing_check`, and the envelope carries
`open_timing: {body}`; Chatbot.js -> App `OpenTimingCheck` -> `timingRequest` -> SeasonalBarChart
opens `TimingCheckDialog initialBody=` (shows that result, no second request, no second free
check). "What about KO?" after a Timing Check reruns it (same action/weeks/years) via
`_followup_route` (first line `<b>Selling|Buying X: `). Event `tara_timing_check`. Help guide
`TimingCheckGuidePopup` (Help panel + Tara link `open-timingcheck-popup`, listed in
tara_reply_parts.KNOWN_POPUPS and TaraFormatA.KNOWN_POPUP_IDS). Learn page
`site/content/learn/timing-check-sell-now-or-wait.md`; Analysis menu section in
`using-the-wave-viewer.md`.
Desktop "+" save icon (2026-12-08): the icon box (icon_size_plus, passed as `--tw-plus-size`) is
taller than the 2.7vh (narrow: 20px) inputs and shares their bottom line, so it sat 3-6px high;
`html:not(.tw-phone) .barchart-controls--heading-layout .tw-toolbar-save > svg` translates it
down by half the difference. Titles-off and phone layouts are unchanged.

Publish downloads (owner 2026-12-07): every Wave Viewer download icon (bar chart toolbar,
trend chart, stats, price chart, AI snapshot) sets `exportImage`, and `DesktopLayout` now opens
`PublishExportDialog` instead of saving one JPEG. Choices: the screen as viewed, bar chart,
trend chart (keeps its zoom), Pattern Stats, price chart; background white (light theme) or black
(dark theme, switched for the export only, never saved). Separate PNGs named
`SYM-MM-DD-to-MM-DD-Nd-<part>-<bg>.png`. Charts are redrawn once at 3x (`publishExport.
chartCanvasAtScale`: Chart.js devicePixelRatio set, copied and restored in one synchronous
step); the screen (2x) and Pattern Stats (3x) go through html2canvas. Each picture gets a title
naming the security, lookback and window plus "Source: TradeWave.ai". Display only.

Two conditions (owner 2026-12-07, "crude up in September and November, Exxon in December?";
at most 2): `/Study` takes an optional AND side `and_symbol` (required for it), `and_resourceID`
(default WHEN market), `and_condition`, `and_start` (MM-DD), `and_days`, `and_min_move`. A year
matches only when both conditions held (same `condition_met` rule each). The AND window used
for a THEN year is the last one that ends before THEN starts (`study.and_offset`, built on
`plan_windows`); the PE filter still uses the first WHEN window's year. One more engine call on
the AND window; its market joins the access-mode decision. Pairs gain `and_year`,
`and_return`, `and_met`; `live` gains `and_state`/`and_return`/`and_condition_met`;
`request.and` and the two-condition `conventions` appear only with a second condition, so
one-condition answers keep their exact shape. Reader JSON adds `and_symbol|and_name|
and_kind|and_condition|and_when|and_min_move` (an unnamed AND side = the WHEN security; with
two conditions an unnamed THEN = the window after `and_when`); 3+ conditions -> unsupported
"A Study can use at most 2 conditions" plus a two-condition suggestion. Saved/shared studies
carry the `and_*` keys only when set (old keys and same-study keys unchanged). Wording:
`whenClause` (React) = `study_text.when_clause` ("CL September and CL November were both up");
the chart adds a middle bar; the shared page adds a column.

Size limits (owner-approved 2026-12-04, replaces "any loss first, size limit later"):
optional `min_move` = a percent magnitude, `^\d{1,3}(\.\d{1,2})?$`, 0 < x <= 100 (strict,
400 before any engine call or free-check spend; absent/empty = the old sign test exactly).
`study.condition_met()`: down matches when the engine's WHEN return <= -min_move, up when
>= +min_move (AT the boundary counts; copy says "more than 5%", `conventions` states
"-5% or lower"). Selection only, no new math (calculation authority). "Others" = every
other completed year, including small moves and moves the other way. `live.condition_met`
uses the same rule. `request.min_move` (int when whole) and the extra `conventions`
sentence appear only when set, so un-sized answers keep their exact shape.
Reader: `min_move` number|null in the JSON (0 < x <= 50, `study_question.clean_min_move`,
number or numeric string, max 2 decimals); key present only when set (like `focus`); a
vague size ("a big drop") is unsupported with a 5% suggestion; follow-ups ("more than
10%?") change only min_move; null = "any loss". Not inherited in code from PREVIOUS_STUDY
(the reader copies it), so "any drop at all" can clear it. `study_sentence`: "When CL was
down more than 5% in November, what did XOM do in December?" (re-reads to the same study).
Saved (`study_saved.clean_saved_study`, up to 100) and shared studies carry `min_move` only
when set; old records have no key; `study_share.same_key` appends it only when set so old
dedupe keys are unchanged. `study_text` adds `condition_text` ("down more than 5%") for the
shared page header/card only when sized. React: `query.minMove` / `query.conditionText`
(`condWord()` falls back to `condition` for older sessionStorage entries), `min_move`
param in `studyQueryParams`, a "Any loss at all" chip, CSV column `Size limit %`, and the
small-sample note names the size. Chat routing: `_HANDOFF_CONDITION` also knows plunged /
tanked / crashed / sank / slumped / jumped / surged / soared; `chatbot._PLAIN_QUESTION_RE`
allows `%` so a "Test this:" card can carry a size.

Study access modes (owner decision 2026-12-04; ONLY `/Study` - Wave Viewer, scanner and
every other endpoint keep their gates). `study.py` picks one mode per request, after every
input validates, from the WHEN and THEN markets; no query parameter can choose it:
- `plan`: every market is in `level_access_hierarchy[level]` and not date-locked, or admin.
  The engine runs with the caller's own token (unchanged behavior).
- `any_market`: level in `config.STUDY_ANY_MARKET_LEVELS = ('2','4','5')` (Navigator,
  Analyst). Any market, unlimited.
- `free_check`: any other non-admin level (Explorer '1'). Any market,
  `config.FREE_BELIEF_CHECKS_PER_WEEK` (3; owner may set 5) per ISO week. Redis db0
  (`redis_client`, passed as `register_study(redis_db=...)`) key
  `tw:study_free_checks:<user claim>:<ISO year>-W<ISO week, 2 digits>` from `market_today()`:
  INCR, EXPIRE 8 days on the first use, over the limit -> DECR + 403
  `{error, free_checks_left: 0, free_checks_per_week, upgrade: true}`. Any failed study
  (StudyError or exception) DECRs, so errors never cost a check. Redis down -> 503
  "try again" (fails closed, never unlimited). User `'0'`/missing -> 403 "Sign in".
  `preview=1` (saved-study card refresh on dialog open) never spends: it is refused 403 in
  this mode, and the card's Run button spends. Sharing (`POST /StudyShare`) re-runs `/Study`,
  so it spends a check too.
- Shared with "Is this year normal?" (2026-12-04): `register_study` publishes these rules as
  `app.extensions['tw_study_access']` (`study.StudyAccess`: `mode(claims, markets)`,
  `spend(user, level, source)`, `refund(key)`, `engine_token(token, claims, mode)`,
  `market_ok`, `note`, `per_week`). Same counter key, so a free user's 3 checks a week are
  shared between Ask a Question and year-normal answers. Events carry `source='year_normal'`.
- For `any_market`/`free_check` ChartData4 runs with an engine GRANT token minted per engine
  call inside `engine()`: the caller's claims + `user_level '6'`, `is_admin False`,
  `study_grant True`, exp now+60 s, same SECRET_KEY/HS256/aud/iss. Never returned or logged.
  INVARIANT: `check_for_token` (appserver.py and chatbot.py) and `/Study` itself refuse any
  token carrying `study_grant` (401); the in-process call bypasses the decorator via
  `inspect.unwrap`. Because the grant is level '6', a free check also gets Strategist's
  uncapped years.
- Response `access: {mode, free_checks_left (None unless free_check), free_checks_per_week}`.
  StudyDialog shows "Free belief checks left this week: L of N." and, on `upgrade: true`, a
  "See plans" link to `/pricing`. Events (`tw_events.emit`): `study_run` (mode, level,
  pair_count), `free_check_used` (left), `free_checks_exhausted`, `study_blocked_plan`
  (reason: free_checks_exhausted | quota_unavailable | signin_required).
- `/StudyQuestion` ticker lookup (`_study_lookup` / `_study_find_name`) was never
  plan-filtered, so a free user's question already resolves SPX / CL / XOM.

Typed questions: `POST /StudyQuestion?token=` (`appserver/appserver/study_question.py`,
10/minute) takes `{text, symbol, resourceID, previous}`. One Tara model call (release
policy in `tara_runtime_policy.py`, provider fallback) turns the words into JSON; the code
validates it strictly (windows, years, pe, tickers) and never takes a number from the
model. Follow-ups send the previous study so "what about election years?" changes only
that part. Unsupported asks (vague sizes with no number, advice, baskets) return `{ok:false, message,
suggestion}` where the suggestion is a validated study.
Path questions (2026-12-04): drawdown / MAE / worst dip asks get `study.focus = 'mae'`,
MFE / best gain asks get `'mfe'` (key present only when set). `StudyDialog.studyPathLine`
then adds one verdict line listing each MATCHING year's engine `then_mae`/`then_mfe` from
`/Study` pairs and names the deepest one. No new statistic: ChartData4 stats have no MAE
summary, so no average MAE is computed (calculation authority).

Security resolution (`resolve_symbols` + `_study_lookup` / `_study_find_name` in
`appserver.py`), meant to work the way a person reads the question:
- Tickers or names. Names search TradeWave's own symbol lists (`_symbols_for_market`):
  exact name, then name start, then whole word, shorter name wins.
- An unnamed WHEN is the open chart. An unnamed THEN is the same security as WHEN.
- The open chart wins for its own ticker. Words set a kind (crude = future, Colgate =
  US stock), which picks the market group (`KIND_MARKETS`).
- The five US stock markets (0-4) count as one ("US stocks").
- A bare ticker that is two different securities asks which one (`choices`): CL is Crude
  Oil (Futures) or Colgate (US stocks); SPX is the S&P 500 or Spirax (London). Listings
  of one company (Apple Inc. and the Apple CDR) do not ask: names that start with the same
  word count as one company.
- The answer returns `<side>_options` so the user can override a market.

React: Analysis menu > "Ask a Question..." opens `StudyDialog.js`: a question box, three
ready questions (these run without the AI), then the answer: a sticky question header
(Print or PDF, Download CSV, Start over), each symbol's market (a select when there is a
choice), verdict, "What this means" line, comparison table, and year-by-year bars split
into matching and other years. Quick follow-up chips run without the AI. A cycle filter
defaults to all history (`years=100`); the reader adds `since`. Fetch is in
`studyService.js` (`fetchStudy`, `askStudyQuestion`). Open in Wave Viewer is a same-tab
`/app/?o=` deep link to the THEN symbol.

Session list, print, CSV (client only, no storage on the server): every answered study is
kept in browser `sessionStorage` key `tw_study_session_v1` (max 20, same study moves to the
end). With 2+ studies a compare table shows them; a row re-shows its kept answer with no
new request. Print renders a print-only portal (`.tw-study-print`, body class
`tw-study-printing`); "Save as PDF" in the browser's print window is the PDF. CSV is one
row per year per study, percentages only, formula-like text cells prefixed with `'`.

Tara belief value (2026-12-04, Tara deep dive; brief + research + Fable session 1 report in
`/home/flask/scratchpad/tara_deep_dive_20261204/`):
- Belief door: after the strict `is_study_question` handoff, `/chatbot/chat` runs the looser
  `study_question.is_belief_question` ("does Exxon follow oil?", "as January goes...") and, on a
  match, asks the Study reader (`parse_study_question`, one cheap model call). Only `ok:true`
  hands off (`open_study`, trace `belief_handoff`); anything else falls through to normal Tara.
- "Is this year normal?": `year_normal.py` registers `app.extensions['tw_year_normal']`
  (`year_normal(token, claims, market, symbol)`; one in-process exact-window ChartData4 call,
  Jan 1 to market today). Access = the Study modes via `tw_study_access`, decided from the
  VERIFIED chat claims (`g.chatbot_jwt`) + the one market, never a client value: `plan` runs on
  the caller token; `any_market` (Navigator/Analyst, e.g. Analyst SPX) gets the 60 s grant with
  no counter; `free_check` (Explorer) spends ONE weekly free check before the engine call
  (refunded on any failure, incl. no data), then the grant. Chat adds
  "Free belief checks left this week: N of M." when a check was spent; exhausted -> the Ask a
  Question upgrade text; Redis down -> "try again" (no grant); user '0' -> "Sign in". A
  year-normal follow-up ("what about Apple?") spends a check too. Chat matches `_YEAR_NORMAL_RE` and answers deterministically (trace
  `year_normal`): this year's return and worst dip so far, then COUNTS of earlier years with a
  deeper dip / lower return. Counting only; no average or percentile. Loaded symbol, else SPX.
- "Which month is best / is September really the worst?": `month_rank.py` registers
  `app.extensions['tw_month_rank']` (12 sequential in-process exact-window ChartData4 calls, one per
  calendar month, entry = last COMPLETED occurrence's day 1, default 20 years, "since YYYY"/"all
  history" widen it, ~3.6 s for SPX). Reads the engine's `Num Winners/Losers`, `Avg Profit - All` and
  worst completed year; only SORTS (years up share, tie-break engine average). Chat matches
  `_MONTH_RANK_RE` (not "how did SPX do in September?"), symbol = named > loaded > SPX, trace
  `month_rank`, event `tara_month_rank`; "what about gold?" after the answer reruns it.
  Access = the SAME free-check rule as year-normal, shared in `belief_access.py`
  (`acquire()` -> plan / any_market / free_check): ONE ranking (12 engine calls) spends ONE
  free check, refunded on any failure; a fresh grant token per engine call (60 s life).
  `tw_month_rank(token, claims, rid, symbol, years)` returns `{'ranked', 'access'}`.
- Deterministic evidence line (`tara_gateway._announce_line`): record + average only. No Sharpe
  and no "Requested chart setup:" prefix (2026-12-04).
- Prompt rules in `build_system_prompt`: BELIEF CHECKS (never say a two-window conditional
  cannot be tested; end with "Test this: When ... ?") and DATA ANSWER SHAPE (count+years first,
  no Sharpe/TWR/Trend/buy-and-hold noise unless asked).
- `tara_gateway._card_year_word`: a PE-cycle card says "N midterm years", never "the last N years".
- Cards (`taraGuidedQuestions.js`, owner 2026-12-04): NO Guided button. Before the first question
  the only card is "What can I ask?" (`taraIntroQuestions`, also after Clear / chart reset). After
  that, server suggestions (Study SYMBOL first via `withStudyCard`) or retry cards render as chips
  right under the latest answer (`.tara-inline-ideas`); an answer with no suggestions shows none.
  `taraStarterQuestions`/`BELIEF_CARDS` are kept for tests only (not rendered).
- Follow-ups (`chatbot._followup_route`, before the strict handoff): "what about X?" after a
  year-normal answer reruns `tw_year_normal` for X (ticker/name via
  `app.extensions['tw_study_lookup']`); after a handoff it re-reads the `Question: When ...?`
  line every handoff reply now carries, asks the Study reader with that as PREVIOUS_STUDY and
  opens Ask a Question with `study_sentence()`. /v1/analyze accepts pe0-pe3 for a PINNED
  window (entry_date/period); Tara's analyze_symbol tool enum includes them.
- Events (`tw_events.emit`, fail-open): JSON lines in `/var/log/tradewave/tara_events.log`
  (override `TW_EVENT_LOG`) plus GA4 Measurement Protocol when `TW2_GA_MEASUREMENT_ID` and
  `GA4_MP_API_SECRET` are set on THAT box (appserver box on prod: check). Names in
  `tw_events.EVENTS`; never question text. `tara_cannot_answer` (reason) is the backlog feed.

Tara handoff: Tara never answers a what-if Study in chat. `/chatbot/chat` runs
`study_question.is_study_question` (cue when/if/after + condition word + named period +
what/how ... do/did, or a drawdown/MAE/MFE/worst-dip/best-gain word) before the model; on a match it returns a fixed reply and
`open_study: {text}` (protocol trace `study_handoff`). `Chatbot.js` calls
`OpenStudyQuestion(text)` (App state `studyRequest {text,id}`), `SeasonalBarChart` opens
the dialog with `initialQuestion`, and the dialog asks it at once. The first Study screen
shows "Not sure what to ask? Ask Tara". Phones: portrait
hides the toolbar Analysis menu (`displayElement[7..11]` in `SeasonalBarChart.js`), so the
More row (the white down arrow next to the chart icon, not a hamburger) wraps and ends with
an "Ask a Question" button; on phones the dialog keeps Save / Download PDF / Start over in
the header (Print and CSV stay in the session list) and the compare table becomes cards.
Gotcha: `TableBox.css` gives every `th` `height: 4vh`; reset it when a `th` must grow.
Phone tests must tap visible controls (`page.touchscreen.tap`), never set a hidden
`<select>` by script: that hid this missing entry once. Owner rule: Tara
reads lists and opens screens; screens compute and save.

Saved studies (`appserver/appserver/study_saved.py`, owner-approved storage): Redis db2
key `user_studies_{userid}` (userid = JWT `user`), a JSON list of `{id: "st_<12 hex>",
created, question, study: {when/then symbol, resourceID, label, condition, when, then,
years, since, pe}, alert: false}`. No numbers are stored; a saved study always runs
`/Study` fresh. `id` is random and permanent (alerts and share links will point to it).
Max 50 per user; the same question is saved once. Routes (30/minute, signed-in users
only): `GET /StudySaved`, `POST /StudySaved {question, study}`, `DELETE
/StudySaved/<id>`; writes use a Redis WATCH transaction so two tabs cannot lose a save.
UI: Save/Saved in the question header; the first screen lists saved studies newest first,
runs the newest 6 fresh to show current numbers and this year's state ("Condition met
this year" in orange); Run shows the fresh answer, Delete asks once more.
Shared studies (`appserver/appserver/study_share.py`, live on dev 2026-12-02; owner
decisions: public without login, `noindex`, kept until the owner deletes it):
`POST /StudyShare {study}` runs `/Study` in-process with the user's own token (plan rules
apply; every number is the engine's), builds every sentence on the server with
`study_text.py` (a line-for-line port of the dialog formatters, pinned by
`tests/test_study_text.py`; browser text is never published), and stores Redis db2
`study_share_{id}` = `{id, created, user, study, text, response}` plus the owner list
`user_study_shares_{user}`. `id` = 12 hex and is the public address `/s/{id}/`. It then
calls web `/internal/render_study_share` (X-Service-Key, synchronous, shares
`_RENDER_SEM`), which writes `/var/www/tradewave/s/{id}/index.html` + `card.png`
(1200x630 og:image, matplotlib) via `web/study_share_renderer.py`; nginx's catch-all
serves it, no nginx change. Same study the same day = same link. Limits: 20 new shares
a day (admins exempt), 500 kept. `DELETE /StudyShare/<id>` removes the page first
(`/internal/delete_study_share`) and keeps the record if that fails. `GET /StudyShare`
lists the owner's links. UI: Share in the question header opens a panel (card, Copy
link, X intent, StockTwits `widgets/share?body=` (unofficial URL), Reddit submit, Email,
"Share on this device" where `navigator.share` exists, Stop sharing with a confirm).
Gotcha (fixed e0243b62): an in-process call to a Flask view inside
`test_request_context` must end with `app.process_response(app.make_response(rv))`, or
its `after_this_request` hooks never run; ChartData4's single-flight lock then stayed
for its 115 s TTL and the next identical study waited 10 s per engine call.
Doors (2026-12-02): an analysis expert advised moving Ask a Question next to Tara because
they overlap. Tara's input row is now [message box][What-if][up-arrow Send] (Guided removed 2026-12-04).
What-if (`.tara-what-if-button`, purple since efc7bc7c, always visible) calls `OpenStudyQuestion('')`
(empty text = open the dialog with no question). The former Guided button (`.tara-ideas-button`,
localStorage `taraIdeasOpen`) was removed as clutter (owner 2026-12-04). The greeting
is one line (owner: Tara said too much). Earlier tries (a loose line under the box; a what-if
card inside the list) were dropped on owner feedback. The dialog title
shows a "with Tara" tag when Tara exists. The Analysis menu entry stays for now (owner:
"keep it in analysis for a day or two until this whole thing works well"); phones keep the
More-row button until Tara is on mobile.
Tara answer format A (efc7bc7c, owner-picked 2026-12-03, reviewed by Fable + Astra): the
loaded-pattern overview (`build_pattern_overview_parts`, tara_answer_planner.py), plain
Sharpe-ranked screens (`build_screen_command`, tara_research.py) and the Buy & Hold workflow
(tara_gateway.py) send `reply_parts` = {format:'A', lead, facts | rows+rows_shown, how, what_if,
buttons[kind ask|cycle|study|popup, max 3], disclaimer}; `reply` is the HTML rendering of the same
parts (`tara_reply_parts.parts_to_html`). `_finalize_chat_response` sends parts only while the final
reply still equals their rendering (any post-processing drops them), and swaps in the full required
disclaimer for advice-shaped questions. Client `TaraFormatA.js` renders parts as JSX (no innerHTML):
white lead, blue facts, gray how, purple what-if + pills, small disclaimer. Rules: numbers are engine
stats or engine row values only (engine Avg Profit/Avg Loss shown only when the engine sample equals the
completed years; ChartData4 counts the live row, so during an open window the facts line shows best and
latest year instead); no median/MFE/MAE/TWR; what-if is past tense. Model-written answers are unchanged
(HTML only); overview questions that mention AI keep the older detailed answer
(`build_pattern_overview_detail_reply`), which is also the fallback.
Planned: remind/alerts via `alert`; MCP `run_study`; Tara read access to saved studies;
a "My shared links" list in the dialog (the GET route exists).

## 2. TW1 (the system being replaced)

**Box:** TW1 dev = `192.168.1.151` (Ubuntu 20.04, Python 3.8). TW1 **prod** web =
`10.0.0.40` (Kamatera VLAN), owns `tradewave.ai` until cutover. `.151` is
read-only inspectable: `ssh -o StrictHostKeyChecking=accept-new -o BatchMode=yes root@192.168.1.151`.
TW1 **prod is 2-tier**: the web box (`10.0.0.40`) holds WordPress/MySQL (the user
list); a SEPARATE prod appserver holds the data engine + its Redis (the per-user
saved data). `.151` dev co-locates everything, so don't model prod off it. Note:
`.151`'s UMP level catalog + WP `siteurl` are STALE - trust `tier_compat.py` and
TW1 staging/prod for real levels, not dev.

### 2.1 Serving model (WordPress bypassed)
nginx port 80, root `/var/www/html/wordpress`, uses `try_files` to serve static
HTML from `_static/` BEFORE falling back to WordPress/PHP:

| URL | Served from |
|---|---|
| `/` | `_static/home.html` (regenerated frequently) -> WP fallback |
| `/scorecard` | `_static/scorecard.html` -> WP fallback |
| `/patterns/<TICKER>` | `_static/patterns/<TICKER>.html` (regex location) -> 404 |
| `/webinars` | `_static/webinars/index.html` -> WP fallback |
| everything else | WordPress (`index.php`) |

So content pages are TW1's own static HTML (no WP chrome). SMN articles likewise
publish as static HTML (`publish_to='html_folder'` -> `/var/www/html/smn/articles/`).
(Source: `.151` `nginx -T`; `reference_tw1_dev_vm_151.md`.)

### 2.2 Services & ports (.151)
gunicorn-on-unix-socket Flask services, all run as user `flask`:
`appserver.service` (data API), `keyprovider.service` (:7777, shared WP<->Flask
secret), `stockscore.service` (:7771), `data_updater.service` (:7778 updateserver),
`logcollector.service` (:7676). Plus mysql (WP), php7.4-fpm, redis, nginx.
`blog_queue` (:5001, SMN paywall API) is referenced but not always running.
Per-minute crons rotate the keyprovider key (`keystore/generate_key.py`) and
persist logs. (Source: `.151` `systemctl`, `ss -tlnp`, `/etc/crontab`.)

### 2.3 Content generators + the DAILY-PICK / SCORECARD pipeline (DEFINITIVE)
Generators live in `/home/flask/blog/` on TW1 (TW2 moved them to `site/` + `smn/`):

- **Home page** (`blog/generate_home_page.py`) -> `_static/home.html`. Reads
  `home_opportunities.csv` + ML scorer + appserver (OppList4/ChartHistorical2) +
  stockscore. Calls `generate_scorecard()` at the end.
- **Scorecard** (`blog/generate_scorecard.py`, cron `*/10` weekdays) ->
  `_static/scorecard.html`. Reads `featured_history.json` + live prices.
- **Tickers** (`blog/generate_top10_AI.py` / `top10_jobs_today_to_queue_cron.py`)
  - "AI" here = Sharpe-ranked OppList4, NOT an LLM.
- **SMN October 5 operational update:** production subscription runtime remains
  `08f8714`, with weekday research at 05:30 America/New_York and email after
  07:00 only upon verified publication. The October 5 reader edition is held;
  the working production dashboard does not imply successful publication.
  Source-date/retry, reviewer-evidence, complete-lineup and runtime-asset fixes
  are installed in production, but recovery held at43/46 jobs on additional
  citation-format and SI chart-method prose defects. Citation correction is live
  on Dev at `afd6f2e`; production candidate `2cc3167` needs new exact release
  approval and a one-time49 cumulative cap (ordinary40 unchanged). Today's
  snapshots are already confirmed. Receipt-bound SI copyedit plus fresh review,
  article visuals and full publication remain pending. Observer units
  and saved alert settings are absent in production. Exact evidence and operator
  handoff: [TW-BUG-0027](bugs/TW-BUG-0027.md). The following July pipeline
  description is historical and does not supersede this subscription runtime.
- **SMN articles** (cron: `select_news_articles.py` 02:00 -> `daily_article_queue.py`
  03:00 -> always-running `article_processor.py`). THIS pipeline DOES use LLMs:
  Grok (`grok-3-mini`) for news extraction + research synthesis (Tavily search
  restricted to `WHITELISTED_SOURCE_DOMAINS`, `smn/article_prompt.py`), OpenAI
  `gpt-5.1` for article writing AND SEO titles (`smn/article_title.py` calls
  `send_openai_prompt` - the earlier "Claude for titles" note was stale, corrected
  2026-07-02), hero images via Replicate (SDXL standard / SD 3.5 Large premium
  router, `smn/article_hero_image.py`). Volume knob:
  `smn/daily_article_queue.py:ARTICLES_PER_DAY` (repo/dev = 2; per-box value may
  differ - read it off the box, don't recall). Publishes PUBLIC static HTML (NO
  gating anywhere, verified 2026-07-02) to `/var/www/smn/articles/` + `posts.json`
  index + sitemap.xml / sitemap-news.xml / rss.xml / `llms.txt` / IndexNow; every
  article embeds the MailerLite signup form (groups SMN-DAILY / SMN-WEEKLY) and the
  required `transition_to_tradewave` bridge paragraph (rule: no TradeWave mention in
  body before that bridge). Emails: `smn/send_smn_emails.py` - Mon-Fri 07:00 UTC
  daily blast + Sun 09:00 UTC weekly recap. SMN monetization strategy + external
  research (2026-07-02, owner decision pending): `docs/marketing/SMN_STRATEGY.md`.
- **Info / legal pages** (`site/generate_text_pages.py`, authored - run MANUALLY,
  no cron) -> `/var/www/tradewave/{terms,privacy,disclaimer,contact,learn,affiliate}.html`.
  Static, zero backend; nginx serves clean URLs via the catch-all `try_files $uri $uri/ $uri.html`
  (so `/affiliate` serves `affiliate.html`). `affiliate.html` = the invite-only
  affiliate-program explainer (recruiting copy + a mailto apply CTA; program terms
  - commission %, audience discount, payout cadence - are constants at the top of the
  generator). NOTE: `ops/deploy.sh` does NOT emit these pages; after a deploy you must
  run the generator on the box (`sudo -u flask /home/flask/venv/bin/python3
  /home/flask/site/generate_text_pages.py`) for changes to appear.
- **Affiliate program (manual, in-house - NO Rewardful/Tolt yet).** For the
  first ~10 hand-picked partners we run the program on Stripe's own primitives
  instead of paying for a SaaS. Backed by `web/affiliate_service.py` +
  `web/models.py` (`Affiliate`, `AffiliatePayout`) + migration `af1c0de2b3a4` +
  the Flask-Admin **Affiliates** category (`AffiliateAdmin`,
  `AffiliatePayoutAdmin`, `AffiliatePayoutComputeView` in `web/app.py`).
  Model = **1 Stripe coupon + 1 promotion code per affiliate (1:1:1)** so every
  discounted sale traces to exactly one partner by coupon id. Admin "Add
  affiliate" creates the Stripe coupon (`percent_off`, repeating 12mo = "X% off
  first year") + promo code automatically - no Stripe dashboard. Commission is
  computed **downstream** from Stripe (`compute_month`) by the PROGRAM V2 engine
  (see the "Affiliate program v2" bullet below - it SUPERSEDES the old
  `amount_paid - tax` x `commission_pct` / `commission_model` math, which is
  gone; those two columns are legacy display-only). "Compute / What I owe"
  previews live and commits into the `affiliate_payouts` ledger, **idempotent** on
  `(affiliate_id, period_start, currency)`; operator marks rows paid + adds the
  PayPal/Wise txn id. Optional monthly cron: `web/affiliate_report.py`. Clean
  upgrade path: the codes + Stripe history map straight into Rewardful/Tolt
  later (coupon attribution). `code` is IMMUTABLE once the coupon exists; the
  discount changes by re-pointing the same code at a NEW coupon
  (`reissue_coupon`). On dev, `STRIPE_SECRET_KEY` is a TEST key, so provisioning
  creates disposable test coupons. BUILT OUT SINCE (verified in code 2026-07-07):
  durable per-subscription attribution (`AffiliateReferral`, written from webhook
  metadata `tw2_affiliate_id`; compute attributes referral-first, coupon fallback);
  co-branded public `/join/<code>` landing (`page_display_name/logo/photo/note/
  signoff` on `Affiliate`); magic-link e-signature flow (`web/affiliate_agreement.py`,
  `/affiliate/sign/<token>`, immutable snapshot + audit fields, affiliates are
  created PAUSED and flip active only on signing); monthly/annual interval-split
  coupons; monthly ledger sweep (`web/affiliate_report.py`, cron 2nd 03:30; it no
  longer emails statements, see fix-0039 below). Affiliates are NOT users yet (no `users` linkage; magic links only). The
  affiliate-facing login dashboard + optional SMN expert module:
  `docs/AFFILIATE_DASHBOARD_SPEC.md` - BUILT + tested on dev 2026-07-07 (32/32
  integration checks, `tests/test_affiliate_portal_dev.py`). Pieces: blueprint
  `web/affiliate_portal/` at `/account/affiliate` (auto-links by email on first
  visit -> `affiliates.user_id`, migration e7a1b2c9d4f5; access = linkage, NO new
  role); narrated partner tour = `web/affiliate_portal/static/partner-tour.{mp4,jpg,vtt}`
  (blueprint `static_folder`, served by Flask at `/account/affiliate/static/`, public; the
  `.gitignore` `*.mp4` rule has one exception for it; Home card `id="tour"`, prominent for a
  partner with no paying customer, folded for the rest; linked from the Help panel header and
  the welcome email as `/account/affiliate#tour`); live current-month estimate via `affiliate_service.compute_for_affiliate`
  (cached ~1h, labeled estimate); self-serve join-page fields + headshot upload
  (PIL -> 512px webp into `/assets/affiliate-logos/`, operator notified);
  SMN expert module (operator invites via Flask-Admin "SMN Experts" ->
  `affiliate_smn_profiles` f8c2d3e0a5b6; affiliate click-accepts
  `docs/SMN_CONTRIBUTOR_TERMS.md` -> active; takes in `expert_takes`
  a9d3e4f1b6c7 via `web/expert_takes_service.py`, review queue "Expert Takes"
  admin, approve==publish); SMN box PULLS `/internal/expert_takes` +
  `/internal/expert_profiles` (X-Service-Key) via `smn/expert_sync.py`
  (injects/removes TW-EXPERT-DESK sections in article HTML, heals wiped
  sections after article regeneration, builds `/experts/<slug>.html` hubs;
  web-tier base from `TW2_WEB_INTERNAL_URL`, default loopback :5500).
  PARTNER HELP ASSISTANT (TW-TASK-0039 A, 2026-11-24, migration a9c1e5f7b3d2):
  a chat panel on every portal page (`templates/aff_help_widget.html`, included
  by `aff_base.html` only when the session has a linked non-terminated
  affiliate; endpoints `/account/affiliate/help/{messages,ask,ask-team}` in
  `web/affiliate_portal/help_routes.py`). Logic is `web/affiliate_help.py`: one
  Anthropic Messages call per question (official `anthropic` SDK,
  `config.anthropic_token`, model `config.AFFILIATE_HELP_MODEL` default
  `claude-sonnet-5-5`, JSON-schema output) grounded ONLY in the partner guide,
  the agreement body, that partner's Exhibit A, the knowledge base
  (`affiliate_help_kb`: general entries + that partner's own) and that
  partner's numbers (counts/totals from the dashboard functions; never a
  customer identity, never another partner). Unknown -> escalation row
  (`affiliate_help_escalations`) + email to `config.AFFILIATE_SUPPORT_EMAIL`
  with a signed link to `/admin/affiliate_help/answer` (super_admin still
  required; the token only selects the question). The answer goes to the
  partner's chat (`affiliate_help_messages`) + email and becomes a
  partner-specific KB entry; the model proposes a generalised version the
  admin approves in one click on `/admin/affiliate_help_kb/` (also edit /
  make general / retire). Optional reply-by-email:
  `POST /webhooks/resend/affiliate-help` (Svix signature, token in the
  reply-to address, quoted text stripped); 404 unless
  `TW2_AFFILIATE_HELP_INBOUND_SECRET` and `TW2_AFFILIATE_HELP_INBOUND_ADDRESS`
  are both set. Limits: 10 questions / 10 min, 60 / day, 5 escalations / day
  per partner; chat rows purged after 365 days (all env-tunable).
  GAP FIXES (2026-11-16, migration a7f3c2e9b1d4): (1) DISCOVERABILITY -
  `affiliate_service.find_or_link_affiliate` runs on `/account` too (the card
  showed only after linking, and linking only happened inside the portal), and
  the dashboard URL is in the signing, signed-copy and statement emails.
  (2) TAX FORMS - `affiliates.tax_form_type` (w9|w8ben|w8bene) +
  `tax_form_received_at`; AffiliatePayoutAdmin refuses `paid` without one
  (agreement s.6.2). (3) CLAWBACK - `_compute` pass 2 nets every Refund and
  money-withdrawing Dispute CREATED in the month (mapped to its invoice via
  InvoicePayment, charge.invoice fallback) as a negative line at the original
  rate; credit-note netting on the invoice was REMOVED (refunding credit notes
  create Refund objects, so they are counted once, dated when money left). A
  month can go negative; `upsert_month._apply_carry` folds earlier negative
  pending rows into the next computed month and voids them with
  `external_ref='carried:YYYY-MM'`. Listing refunds/disputes failing aborts
  the compute (fail closed). (4) FUNNEL - `affiliate_clicks` (per day; /join
  and /pricing count server-side, the static home page beacons
  `POST /api/aff/click` only when the URL code differs from the tw_ref cookie)
  and `users.referred_by_affiliate_id/referred_at` stamped in auth_callback for
  brand-new signups carrying tw_ref; dashboard shows visits, signups, in-trial,
  paying (counts only). (5) "Customers" = distinct paying customers on payment
  lines. (6) ledger totals grouped by currency. (7) crons via
  `ops/install_affiliate_crons.sh [web|smn|both]` (called by deploy.sh).
  (8) SCORECARD Layer 1 - `web/expert_scorecard.py` daily 02:15 UTC scores
  closed declared calls from appserver `getStockPriceByDate` closes (snapped
  forward), storing `expert_takes.score_result` (win|loss|void) etc.; takes
  retracted after entry still count; voided after 10 days without prices.
  Feeds carry `score` per take and `scorecard` per profile. (9) live estimate
  cached in local Redis db5 (`tw2:aff_est:<id>:<YYYY-MM>`) across workers.
  OPEN: SMN-side rendering of `score`/`scorecard` lives in the untracked
  `smn/` tree (expert_sync templates) and must be updated on the box.
  PARTNER GUIDE + AI ACCESS (2026-11-16): `docs/AFFILIATE_PARTNER_GUIDE.md` is
  the single source; the portal serves it personalized (code, links, rates, tax
  status inserted) at `/account/affiliate/guide` (Guide tab, "Copy for my AI")
  and `/guide.md` (text/markdown, no-store). MCP tool `my_affiliate_program` ->
  gateway `GET /v1/affiliate/me` (`apiserver/affiliate_view.py` + read-only SQL
  in `apiserver/db.py`): caller's OWN row only (affiliates.user_id, else the
  portal's exact email match on an unlinked row), service/demo/`cb:` principals
  403, non-affiliates 404 `not_affiliate`; returns links, terms, anonymized
  funnel, ledger totals per currency, tax-form status, promo copy + rules.
  No customer identities; payout email exposed only as a boolean.
- **Partner lifecycle + communication (TW-TASK-0039 package B, built
  2026-11-24, branch `claude/affiliate-comms-0039b`; NOT yet on
  dev/staging/prod).** Migration `c5e8f1a2b3d6_affiliate_lifecycle_comms`
  (down_revision `b4d7e1f2a3c5`; needs a merge revision with the parallel 0039
  migrations) adds `affiliate_applications`, `affiliate_messages`,
  `affiliate_notifications`, `affiliate_email_prefs`. Service
  `web/affiliate_comms.py` (no Flask); public blueprint
  `web/affiliate_comms_views.py` = `/partners/apply` (honeypot field
  `company_url` + 3 per salted-IP-hash per day), `/partners/email-preferences/<token>`
  (GET never mutates), POST `/partners/unsubscribe/<token>/<pref>` (CSRF
  exempt, RFC 8058 one-click); admin `web/affiliate_comms_admin.py` =
  `/admin/affiliate_applications/` and `/admin/affiliate_messages/`; portal
  `web/affiliate_portal/messages.py` = `/messages` inbox + `/settings/email`.
  nginx needs `location /partners/` -> web tier. INVARIANT: ONE row in
  `affiliate_notifications` is the inbox item, the email send log AND the
  idempotency claim - UNIQUE (affiliate_id, event_key), committed as
  `pending` before the send, so an event is emailed at most once per partner
  (failed retried up to 3 attempts; events older than 7 days,
  `TW2_AFFILIATE_COMMS_MAX_EVENT_AGE_DAYS`, are never emailed, so the first
  run has no backlog). Daily job `python web/affiliate_comms.py [--dry-run]`,
  cron via `ops/install_affiliate_comms_cron.sh` (14:10 UTC); only the welcome
  email is sent inline (at signing). Preferences = JSON list of disabled pref
  ids; required notices (payout sent, discount change, 7-day warning, renewals
  lapsed, program notice) ignore preferences and carry no unsubscribe link.
  ONE statement email: the daily job is the only sender, and only for a month that
  has closed (`period_end < today`); `affiliate_report.py --email` is ignored (logs a
  warning) and `ops/install_affiliate_comms_cron.sh` strips the flag from the cron line.
- **Partner program review fixes + owner tools (TW-TASK-0039 fix-0039, 2026-11-24,
  migration `e2f3a4b5c6d7` on `d1e2f3a4b5c6`).**
  - **One owner address.** `affiliate_service.owner_email()` = `AFFILIATE_OWNER_EMAIL`, else
    `AFFILIATE_SUPPORT_EMAIL`, else `SUPPORT_EMAIL_TO`. Every owner notice uses it (applications,
    help escalations, tax-form alerts, monthly operations summary, 48-hour digest) and carries a
    deep link built by `affiliate_service.admin_url()`. `TW2_AFFILIATE_OPS_EMAIL` is gone.
    `AFFILIATE_SUPPORT_EMAIL` stays the address PARTNERS write to.
  - **Background jobs** (`web/affiliate_jobs.py`, table `affiliate_jobs`, cron every 2 minutes
    + the daily job). Group message sends and "suggest a general knowledge-base answer" model
    calls are queued by the request and run by the cron: queued -> running -> done | failed,
    5 attempts, a row stuck `running` for 15 minutes is queued again, handlers are idempotent.
    Chosen over a thread because a web restart loses nothing. Job kinds are storage ids.
    `python web/affiliate_jobs.py --list` shows the newest jobs.
  - **Web capacity.** `ops/systemd/tradewave-web.service` runs gunicorn `gthread`, 2 workers x
    8 threads. The help-assistant model call has a hard timeout
    (`TW2_AFFILIATE_HELP_MODEL_TIMEOUT`, 25s, clamped 5..45) and `max_retries=0`.
  - **Bulk payouts: export vs mark-paid.** An export stamps `affiliate_payouts.exported_at` +
    `exported_amount`. A second export of the same row is refused unless the owner ticks
    "Include rows I already exported". On import a row whose ledger amount no longer equals
    the exported amount is REFUSED, unless the owner ticks "I paid the exported amounts": then
    it is marked paid with `paid_amount` = the exported amount (the difference is settled by
    hand). `apply_paid_batch` re-reads each row under a lock (`populate_existing` +
    `with_for_update`) and re-runs `_block_reason`. The "Payout sent" email and the year-end
    report use `paid_amount`. `unclaimed` is not a paid status. CSV cells starting with
    `= + - @ tab CR` are prefixed with `'`.
  - **Delivery.** A missing Resend key is a retryable `failed/email_not_configured` (no
    attempt used), not a permanent skip; the daily job retries failed one-shot notices
    (`retry_failed`). The welcome email key is the constant `welcome`.
  - **Application form.** Cloudflare Turnstile on `/partners/apply` when BOTH
    `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET_KEY` are set (same keys as the contact form;
    skipped otherwise); global cap `TW2_AFFILIATE_APPLY_MAX_PER_HOUR` (30); a name that
    contains a link is refused and never used in a greeting.
  - **Reply-by-email.** Auto-replies (Auto-Submitted, X-Autoreply, Precedence bulk/list,
    List-Id, mailer-daemon, "Out of office" subjects) and bodies under 10 characters are
    ignored, never sent to the partner as the answer.
  - **Retention.** The help purge also clears the chat copy on old escalations
    (`affiliate_help_escalations.context`); the daily job forces it.
  - **Tax forms.** `affiliate_tax_forms.affiliate_id` is `ON DELETE CASCADE`; an admin
    hard-delete of a partner first removes the encrypted files (`affiliate_ops.purge_tax_forms`).
    Accept / reject send a REQUIRED notice (email + Messages inbox) through
    `affiliate_comms.notify_tax_form`; the help assistant sees `partner_numbers.tax_form`
    {status, form, reason}.
  - **Owner tools** (`web/affiliate_owner.py` service, `web/affiliate_owner_admin.py` views):
    admin home `/admin/affiliate_home/` (first item of the Affiliates menu, live counts);
    one shared sub-nav `web/affiliate_nav.py` on every partner-program admin page (Jinja
    global `affiliate_subnav`; Flask-Admin list pages via `templates/admin/affiliate_list.html`);
    owner digest once per UTC day only when an application, question or tax form has waited
    more than 48 hours (audit action `affiliate_owner_digest_sent`); signing reminders 3 and 10
    days after approval + "Resend signing link"; auto-approve rules (table
    `affiliate_program_settings`, key `auto_approve`: off | all | rules by country list and
    minimum audience; never for an existing partner or repeat applicant; the partner is still
    created PAUSED and must sign); fraud signals on Bulk payouts and the Payout ledger
    (self-referral by email / domain / network, signup-to-click ratio, shared network; they
    never block a payout; `users.referred_ip_hash` is stamped for NEW signups only);
    year-end tax report `/admin/affiliate_tax_report/` + CSV (paid per partner per currency,
    country, form type, "1099-NEC likely" = W-9 and >= $600 USD).
  - **Attribution window.** `TW2_AFFILIATE_ATTRIBUTION_WINDOW_DAYS` (60) ->
    `affiliate_service.attribution_window_days()` drives the `tw_ref` / `tw_ref_sub` cookie
    max-age and is exposed to templates (`affiliate_attribution_days()`, portal context
    `aff_attribution_days`). `sub_from_cookie` decodes a percent-encoded value
    (`ANNE%3Ayoutube`); the static page JS now writes the cookie raw.
  - **Migrations cannot be replayed from an empty database:** the baseline `c0d92cd5de83` is
    stamp-only. To prove a new revision locally, build the previous-head schema
    (`Base.metadata.create_all` from the previous commit's models, after
    `CREATE SEQUENCE support_tickets_number_seq`), `alembic stamp <previous head>`, then
    upgrade / downgrade / upgrade. Run alembic from `web/` (`-c alembic.ini`) with
    `TW2_ALEMBIC_DSN_OVERRIDE` and `POSTGRES_DSN` set.
- **Affiliate program v2 (TW-TASK-0038, backend built 2026-11-24, branch
  `claude/affiliate-v2-20261124`; NOT yet on dev/staging/prod).** Rules of
  record + the dollar acceptance table: `docs/tasks/TW-TASK-0038.md`. Tests:
  `tests/test_affiliate_v2.py` (every acceptance row) + `tests/test_affiliate.py`.
  Migration `b4d7e1f2a3c5` (single head).
  - **Rules.** (1) REGULAR first year = POOL rule: partner earns
    `(pool_pct - discount)%` of the LIST price (invoice pre-discount subtotal,
    tax excluded), discount 0..25, TradeWave always keeps 50% of list ($100 at
    20% off -> pays $80, partner $30). (2) PROMO first year (a campaign won the
    price) = `promo_commission_pct` (50%) of what was paid pre-tax. (3) RENEWAL
    = `renewal_pct` (25%) of what was paid, commission years 2..`renewal_years`
    (5 default / 10 / NULL = lifetime), only while the partner is ACTIVE (>= 1
    NEW paying customer in the trailing `activity_rule_months` = 12 PLUS a
    30-day grace, `ACTIVITY_GRACE_DAYS`, before the renewal payment - 13 months
    in effect, owner decision 2026-11-24, so a partner whose only customer
    renews 12 months later is still paid; otherwise the line is recorded
    `lapsed` at $0, forfeited). Past the window: $0, no line. Tax never earns.
  - **Terms are versioned + prospective.** `affiliate_terms` rows are immutable
    (seeded `v2-5y` default, `v2-10y`, `v2-lifetime`; `create_terms` only adds).
    `affiliates.terms_id` applies to FUTURE referrals only. Every
    `affiliate_referrals` row SNAPSHOTS the checkout: `terms_id`, `offer_type`
    (regular|promo), `campaign_id`, `tier`, `billing_interval` (month|year),
    `list_price_cents`, `discount_pct`. **Payouts read the referral, never the
    partner's current row** - a changed discount/terms never re-prices a past
    customer.
  - **Commission clock.** Year 1 starts at `year_anchor_at` = the SERVICE period
    start (`line.period.start`) of the first paid invoice with `amount_paid > 0`
    (`first_paid_at`). Trial $0 invoices and failed payments never start it. A
    payment is placed in a year by its service period, not `invoice.created`
    (monthly: months 1-12 first year, 13-60 renewal, 61+ $0 on 5-year terms).
    Stamped by the webhook (`invoice.payment_succeeded` ->
    `record_first_payment`); the engine derives + persists it from Stripe if the
    webhook missed it.
  - **A Stripe lookup failure never becomes a ledger line.** `_first_paid_invoice`
    and `_invoice_for_reversal` raise `StripeLookupError` (never "none found").
    The engine SKIPS that invoice / reversal for the run: no line, nothing
    persisted, a warning in the log, an entry in the `skipped=` list of
    `compute_month` / `_compute` (shown on the admin compute page). The next
    run prices it. A clock the engine had to GUESS from the invoice in hand
    (Stripe answered, no earlier paid invoice) prices the line but is never
    written to the referral, and an activity check that could not be resolved
    never books `lapsed`.
  - **Ledger.** `affiliate_commission_lines` = one INSERT-ONCE row per
    (affiliate, Stripe source: invoice id, or refund/dispute id), UNIQUE
    `(affiliate_id, source_id)`. Kinds first_year|promo|renewal|lapsed|refund|
    dispute; states pending|paid|held|lapsed|void (`estimated` exists only in
    un-persisted compute output). Amount/basis/rate are never updated after the
    insert - only `state`, `payable_month`, `payout_id` move. `upsert_month`
    inserts the month's new lines, releases held ones, then rebuilds each
    PENDING `affiliate_payouts` row as the SUM of lines whose `payable_month` is
    that month (`period_month` = month earned). Paid/void/locked payout rows stay
    frozen; a line found after its month froze rolls into the next open month.
    Negative months still carry forward (`_apply_carry`).
  - **Paid date, not created date.** The month's invoices are selected by
    `status_transitions.paid_at`; Stripe can only list by `created`, so the
    listing reaches back `AFFILIATE_PAID_LOOKBACK_DAYS` (120) and filters. A
    late-paid invoice is booked once, in the month it was paid.
  - **Refunds / disputes** reverse at the ORIGINAL line's rate and formula,
    pro-rated by the share of the payment reversed and capped at the original
    commission ($40 refund of the $80 sale = -$15). The reversal pass also
    follows STATUS CHANGES: it re-reads disputes and refunds created up to
    `AFFILIATE_REVERSAL_LOOKBACK_DAYS` (180, env
    `TW2_AFFILIATE_REVERSAL_LOOKBACK_DAYS`) before the month. A dispute that is
    later `won`, or a `pending` refund that later is `failed` / `canceled`,
    gets an offsetting POSITIVE line of the same kind (`refund` / `dispute` -
    the kind CHECK is unchanged) with `source_id` `<id>:won` / `<id>:failed`
    and `detail.outcome`; `stripe_reversal_id` keeps the real Stripe id. An
    inquiry (`warning_*`) that later escalates is clawed back in the month it
    is first seen as a real dispute. All insert-once on `(affiliate_id,
    source_id)`. A give-back is only booked against a clawback that is in the
    ledger.
  - **Paused / terminated.** ALL partners are computed. Paused -> lines `held`
    (reason `paused`), payable in the first `upsert_month` after they are active
    again OR are terminated without cause. Termination WITHOUT cause forfeits
    nothing (agreement 5.3 / 11.3): new lines are payable, and the payout
    minimum does not block that partner's final balance
    (`affiliate_service.final_balance_due`, `affiliate_admin.payout_block_reason`).
    Forfeiture ONLY via `affiliate_service.terminate_for_cause` (records the
    cause; in the same transaction `forfeit_unpaid` voids pending payout rows,
    `external_ref` `FORFEIT_REF`, and every held / payable line, including lines
    already on an unpaid payout row). A line held for any other reason is
    released only by the operator: Change terms page -> "Release held lines"
    (`release_held_lines`, audited).
  - **Self-serve discount.** `set_partner_discount` (0..`max_discount_pct`, one
    change per 24h via `affiliates.discount_changed_at`, history in
    `affiliate_discount_changes`): mints a new coupon and re-points the SAME
    code; NO pause, NO re-sign; 0% removes the coupon and deactivates the typed
    code. Existing subscribers keep their coupon and their stamped terms. (The
    older admin "Change terms" view still pauses + re-signs - Phase 2 replaces it.)
    The partner dashboard sets ONE discount for monthly and annual plans; a
    separate monthly discount can only be set by an admin.
  - **Coupon must equal the stamp.** `_partner_spec` applies a partner coupon
    only when its Stripe `percent_off` (`coupon_percent_off`, cached per
    process) equals the discount being stamped on the referral. An out-of-step
    monthly coupon falls back to the flat coupon when that one matches, else NO
    coupon and a 0% stamp (customer pays list, partner earns the full pool).
  - **Campaigns** (`promo_campaigns`, company-wide, not partner-specific): tiers,
    billing intervals, claim window, new-customers-only, offer `price`
    (`intro_prices` per `<tier>:<interval>`) or `percent`. One Stripe coupon per
    (tier, interval) with `applies_to` the plan's product + `redeem_by` the
    window end; annual = `once`, monthly = repeating `intro_months` (12).
    `create_campaign` / `update_campaign` take `catalog=_campaign_catalog()`.
  - **Checkout (`stripe_create_checkout` -> `resolve_checkout_offer`).** The
    PARTNER is resolved separately from the OFFER: a customer returning within
    12 months of their last subscription ending stays with the previous partner
    and keeps the year count (`find_returning_referral`, anchor carried,
    `source='return'`); else URL/form code, then `tw_ref` cookie, then
    `users.referred_by_affiliate_id` (`source='signup'`). **Attribution
    precedence: a partner code in the URL at checkout beats the first-touch
    `tw_ref` cookie** (and both beat the signup stamp). Active partners only;
    self-referral never attributed. `_is_new_customer` counts only web/EOD-line
    subscriptions that are live (active / trialing / past_due) or ever had a
    paid invoice above $0 (ended less than 12 months ago): an abandoned
    checkout (`incomplete*`), a trial canceled before the first charge and a
    Developer API subscription do not make someone an existing customer. The OFFER is the lower FIRST-PERIOD price of
    the live campaign (new customers only: `_is_new_customer`) and the partner
    discount; a tie goes to the partner. Exactly ONE discount is pre-applied
    (never stacked; engine guard `extra_discount` falls back to the promo rule
    if an extra coupon lands on a regular sale). Subscription metadata stamped:
    `tw2_affiliate_id`, `tw2_affiliate_code`, `tw2_affiliate_source`,
    `tw2_terms_id`, `tw2_offer_type`, `tw2_campaign_id`, `tw2_campaign_code`,
    `tw2_list_price_cents`, `tw2_discount_pct`, (`tw2_year_anchor_at`,
    `tw2_prior_referral_id` for a return), `period`.
  - **Webhook.** `customer.subscription.created` ->
    `record_referral_from_subscription`: the metadata snapshot, OR - when the
    customer TYPED a partner code into Stripe's promo box (no metadata) - the
    partner mapped from the subscription's discount coupon (current coupons or
    `affiliate_discount_changes`), `source='promo_code'`, so renewals survive
    the coupon falling off. `customer.subscription.deleted` -> `ended_at`. All
    three writers run in a SAVEPOINT and never raise.
  - **Founders** ($189 legacy price): `FOUNDER_PRICE_IDS` (env
    `TW2_FOUNDER_PRICE_IDS`, comma-separated, default empty) OR price/product
    metadata `tw2_founder=true`. Checkout returns 409 `founder_plan_locked`
    (never the portal update-confirm flow; the check fails closed);
    `/account/manage-subscription` gives a founder a cancel-only portal session
    (`TW2_FOUNDER_BILLING_PORTAL_CONFIGURATION_ID` if set, else the
    `subscription_cancel` flow). The dunning final-notice email
    (`_fire_dunning_final_notice`) uses the same guard: a founder gets the
    cancel-only configuration, or the plain `/account` link when it is not set
    or the founder check fails - never a default (plan-switch) portal session.
    **Setting `TW2_FOUNDER_BILLING_PORTAL_CONFIGURATION_ID` is a deploy
    blocker** whenever `TW2_FOUNDER_PRICE_IDS` is set: the app logs a
    `DEPLOY BLOCKER` error at startup (`warn_founder_portal_config`). The web/EOD Billing Portal configuration is
    dashboard-managed (only the API portal is seeded in code), so the founder
    portal configuration with plan switching OFF must be created in the Stripe
    dashboard - see TW-TASK-0038.
  - **Display.** `/join/<code>` context gains `offers`; `GET /api/offers`
    (`?code=`/`?via=`/`tw_ref`) returns the effective offer per plan in cents
    (`display_offers`), same price choice as checkout.
  - **Legacy rows / deploy step.** The migration moves every partner to
    `v2-5y`, clamps discounts to 25, PAUSES active partners and clears their
    signature (archived to `audit_log` action `affiliate_v2_resign_required`)
    so they re-sign agreement v2. A migration cannot call Stripe: run
    `affiliate_service.reconcile_v2_stripe(session)` once afterwards
    (deactivates paused codes, re-issues coupons that were above 25% - the
    annual coupon AND the monthly override coupon, which is dropped when
    monthly now equals annual).
  - **Partner documents (v2).** `docs/AFFILIATE_AGREEMENT.md` is agreement
    version 2; `web/affiliate_agreement.py:AGREEMENT_VERSION = "2026-11-24"`
    must move with it. `exhibit(affiliate, session=None)` builds Exhibit A from
    `terms_for` (pool, max discount, promo rate, renewal rate, renewal term
    "Commission Years 2-N" or "Lifetime", activity rule incl.
    `ACTIVITY_GRACE_DAYS`, $50 payout minimum, payout method) plus the partner's
    CURRENT discount per interval and a worked $100 example; `ex["rows"]` is
    the one ordered list `build_snapshot` freezes. `record_signature` always
    stamps the current version (a migrated row still labelled `2026-06-11` must
    not record v2 text under the v1 label). Old signed snapshots are stored
    text and are never re-rendered. `docs/AFFILIATE_PARTNER_GUIDE.md` carries
    the acceptance-table examples, the activity timeline, the statement states
    and the FAQ; the portal renderer still splits it at the first `---` and
    swaps the `ANNE` placeholders. OPEN: `web/templates/affiliate_sign.html`
    still prints the v1 Exhibit A rows (it must loop `ex.rows`), and the
    portal's `_partner_details_md` still prints v1 rate lines.
- **Affiliate operations + growth tools (TW-TASK-0039 package C, built 2026-11-24, NOT yet
  on any box).** Logic: `web/affiliate_ops.py`; tables: `web/affiliate_ops_models.py`
  (shares `models.Base`); migration `c0a1b2d3e4f5_affiliate_ops_growth` (parent `b4d7e1f2a3c5`;
  packages A and B branch from the same parent, so a merge revision follows). Partner routes:
  `web/affiliate_portal/ops_routes.py` (page data reaches the templates through the `aff_ops`
  template global, so `routes.py` is untouched). Admin: `web/affiliate_ops_admin.py` ->
  `/admin/affiliate_bulk_payouts/`, `/admin/affiliate_tax_forms/`, `/admin/affiliate_creatives/`.
  - **Tax forms.** Partner uploads a W-9 / W-8BEN / W-8BEN-E PDF on Payouts (`POST
    /account/affiliate/tax-form`). Checks: `.pdf` name, PDF content type, `%PDF-` magic bytes and
    `%%EOF` trailer, 5 MB (`TW2_TAX_FORM_MAX_BYTES`), 5 uploads a day. Stored Fernet-encrypted
    as `<uuid>.bin` (mode 0600) in `config.TAX_FORM_DIR` (`TW2_TAX_FORM_DIR`, default
    `/var/lib/tradewave/affiliate-tax-forms`); upload is REFUSED when `TW2_TAX_FORM_KEY` is
    empty or malformed, or when the folder sits inside `web_root_dir`. The key may be a
    comma-separated list (first encrypts, all decrypt) for rotation. Row
    `affiliate_tax_forms.status`: received -> accepted | rejected (reason shown to the partner),
    `replaced` when superseded. Accept writes `affiliates.tax_form_type` +
    `tax_form_received_at`, which is the ONLY thing the payout gate reads
    (`affiliate_admin.payout_block_reason`). Files of rejected / replaced forms are deleted.
    Download is admin-only and writes `audit_log` action `affiliate_tax_form_downloaded` BEFORE
    the bytes are sent. INVARIANT: losing the key makes stored forms unreadable - back it up
    with secrets.env; `TAX_FORM_DIR` must be in the box backup and never under nginx.
  - **Self-serve payout details.** The partner sets PayPal / Wise, the payout email and the
    account holder name on the Payouts page (`POST /account/affiliate/payouts/details` ->
    `affiliate_service.set_payout_details`; columns `payout_method`, `payout_email`,
    `payout_account_name`, migration `f3a4b5c6d7e8`). Every save writes `audit_log` action
    `affiliate_payout_details_changed` and sends the required notice `payout_details_changed`
    to the ACCOUNT email, addresses masked (`affiliate_comms.notify_payout_details_changed`).
    Changing a method / payout email that was already on file also stamps
    `affiliates.payout_details_changed_at`; for 24 hours after it
    `affiliate_admin.payout_block_reason` refuses mark-paid and the bulk export skips the row
    ("Payout details changed, 24h hold"). Admin edits in Flask-Admin start no hold; clearing
    `payout_details_changed_at` there releases one. The Wise export file uses
    `payout_account_name` when set, else `name`.
  - **Sub-links.** `?code=ANNE&sub=youtube` and `/join/ANNE?sub=youtube`; slug
    `^[a-z0-9][a-z0-9_-]{0,39}$`. Cookie `tw_ref_sub` = `<CODE>:<sub>` set beside `tw_ref`
    (server on `/join` and `/pricing`, home-page JS otherwise). Stored on
    `affiliate_sublink_clicks` (registered links only, so a visitor cannot create rows),
    `users.referred_sub` and `affiliate_referrals.sub_link` (via subscription metadata
    `tw2_affiliate_sub`, stamped AFTER the partner is resolved and only when the tag belongs
    to that partner). REPORTING ONLY: attribution and the commission engine never read it.
    Links page: clicks / signups / paid / earned per sub-link, plus per promotion (clicks and
    signups from sub-links the partner tied to the campaign; paid and earned from
    `affiliate_referrals.campaign_id`).
  - **Bulk payouts.** One export file per (method, currency) of PAYABLE pending ledger rows
    (same gate as mark-paid, plus payout method + email). PayPal Payouts Web file: no header,
    `email,amount,currency,reference,note,PAYPAL`. Wise batch file: header
    `affiliate_ops.WISE_COLUMNS`. Reference = `TWP` + zero-padded `affiliate_payouts.id`.
    Bulk mark-paid (paste or CSV, preview then confirm) re-runs the gate per row under a row
    lock, sets status / paid_at / external_ref and calls `sync_paid_lines`. Nothing here
    contacts PayPal or Wise or moves money.
  - **Creative library.** `affiliate_creatives` (banner | logo | email | social; evergreen or
    tied to a `promo_campaigns` row and then shown only while it is live). Images are verified
    with Pillow and stored under `<web_root>/assets/affiliate-creatives/` (public, so partners
    can embed them; `TW2_AFFILIATE_CREATIVE_DIR` overrides). Copy placeholders: `{link}`
    `{join_link}` `{code}` `{discount}` `{name}`.
  - **Monthly operations summary.** `web/affiliate_ops_summary.py --email`, cron `30 6 3 * *`
    (installed by `ops/install_affiliate_crons.sh web`), one day after the ledger sweep. Reads
    the ledger only (no Stripe call, no compute, never marks paid); plain rules, no LLM. One
    email per month to the owner address (`AFFILIATE_OWNER_EMAIL`, see fix-0039), made idempotent
    by `audit_log` action `affiliate_ops_summary_sent`. Thresholds:
    `TW2_AFFILIATE_OPS_LARGE_REFUND_CENTS` (20000), `TW2_AFFILIATE_OPS_ACTIVITY_WARN_DAYS` (30).
- **Standalone promo coupons (Coupons tab)** - plain marketing discount codes
  with NO affiliate / commission / payout. `web/promo_service.py` + `web/models.py`
  (`PromoCoupon`) + migration `b2c0fee1d3a5` + the top-level Flask-Admin **Coupons**
  view (`PromoCouponAdmin`). One Stripe coupon + one promotion code per row,
  created on save. Supports percent-off, fixed-amount-off (needs currency),
  free/100% (`percent_off=100`), and limits (`max_redemptions` + `expires_at` on
  the promotion code). code/discount/limits are IMMUTABLE once created; editing
  only touches name/notes/status, and archiving flips the Stripe promotion code's
  `active` flag. Distinct from affiliate coupons (which add commission tracking on
  top of the same primitives). Pure Stripe writes - no webhook/billing changes.
  **GOTCHA (hit 2026-07-09, W1.1 founding-offer campaign):** a standalone promo
  code (e.g. a marketing coupon like `FOUNDING20`) is NEVER surfaced via the
  `?code=`/`?via=` URL param or the `tw_ref` cookie - those two carriers are the
  AFFILIATE rail only (`_resolve_affiliate_promo`, resolves against the
  `Affiliate` table). Passing a non-affiliate code through `?code=` does not
  error; it just resolves to nothing and is silently ignored (checkout falls
  through to `allow_promotion_codes=True` regardless - see below). A standalone
  promo code is entered by the USER, by hand, into Stripe's own promotion-code
  field at Checkout - which only appears when `allow_promotion_codes=True` is
  set (i.e. whenever no affiliate discount pre-applied for that visitor). So any
  copy/email/link advertising a standalone promo code must send the visitor to
  a bare pricing/checkout URL (no `?code=` param) and instruct them to type the
  code in at checkout - never construct a link implying the code auto-applies.
- **Affiliate referral link + cookie**: `/?code=ANNE` (or `?via=`) on the home page
  (`site/templates/index-dark-blue.html`) (1) stamps the code onto this page's
  checkout forms and (2) stores a first-party `tw_ref` cookie (60-day, first-touch,
  SameSite=Lax) so attribution survives navigation + the WorkOS signup round-trip.
  `web/app.py:stripe_create_checkout` resolves the PARTNER from the URL param, the
  form field, the `tw_ref` cookie, then the signup stamp
  (`affiliate_service.resolve_checkout_offer`, active partners only) and PRE-APPLIES
  exactly one discount via `discounts=[...]` - the partner's code or a cheaper live
  campaign coupon (falls back to manual entry if Stripe rejects it). The
  `affiliate_referrals` row is the attribution source of truth; the coupon is the
  fallback. (`_resolve_affiliate_promo` remains in app.py but checkout no longer
  calls it.) Disclosed in the Privacy Policy (`PRIVACY_COOKIE_NOTE` in
  `site/generate_text_pages.py`); first-party only, no third-party/ad trackers.
  Logged-out signup->subscribe: `/api/stripe/create-checkout` accepts **GET as well
  as POST** and the pricing CTAs submit as **GET**, so tier/period/code ride in the
  query string. A logged-out visitor who clicks Subscribe is bounced to WorkOS
  sign-up by `require_login` (which preserves `state=full_path`, incl. the query),
  and `auth_callback` replays that URL (GET) after sign-up -> they land on Stripe
  Checkout with the discount applied, instead of the old 405 (POST-only route + GET
  redirect after auth). Creating a Checkout Session is non-destructive, so GET is safe.
  **Card-collection gotcha:** paid-tier Checkout Sessions set
  `subscription_data.trial_period_days=7` with Stripe's DEFAULT payment-method
  collection, so a CARD IS REQUIRED up front for the paid 7-day trial. This is a
  SECOND, distinct "7 days free" from the no-card reverse trial minted at signup
  (§11.1). Homepage/pricing copy saying "no card" is true ONLY of the signup path;
  do not describe the paid checkout trial as card-free.

**THE DAILY AI PICK = SCORECARD (settles prior confusion, verified on .151):**
- The "daily AI pick" shown on the home page and tracked in the scorecard is
  selected by the **ML scorer, NOT an LLM**.
- Pipeline: `daily_pattern_picks.get_daily_picks()` POSTs to the ML scorer
  (`ml_scorer/daily_opp_selection.py` `/select`), which filters S&P-500 candidates
  (sharpe>1, avg_profit>=5, win_prob>=0.75), scores them through an ML ensemble,
  and ranks by `win_prob`. `select_featured_from_ml_scorer()` then walks the ranked
  list top-down, **skips any symbol featured in the last 14 days**, and takes the
  **FIRST one OppList4 confirms** - no LLM consulted. The pick is appended to
  `featured_history.json`.
- **`featured_history.json` IS the daily-pick record AND the scorecard's data
  source.** Each entry = symbol + featured_date + pattern + ML metrics
  (sharpe, win_prob, ml_score, pred_return...) + price tracking (start/end/peak,
  win/loss). `generate_scorecard.py` reads it and renders the track record;
  `generate_home_page.py` appends to it; `send_daily_ai_pick.py` emails from it.
- **Daily-pick X publishing** (`site/m_daily_ai_pick_social.py`) reads that same
  structured ledger record, never the standalone top-10 HTML page. It posts one
  factual, bounded message directly through X's user-context API. Dry-run is the
  default; writes require both `TW2_ENV=prod` and `TW2_X_POSTING_ENABLED=1`.
  A per-featured-date success lock is written only after X returns a post ID.
- **Public scorecard email signup** posts directly from the browser to the
  MailerLite form endpoint for `TradeWave Daily AI Pick - Scorecard` (form
  `193536028893512718`). The form is configured for double opt-in and the
  `DAILY_AI_PICK` group. The page reads MailerLite's JSON response and only shows
  success when `success` is true; it does not use the application lifecycle
  outbox described in section 2.6.
- So: the user's belief ("the daily AI pick is what gets stored in the scorecard")
  is **correct**. The "AI" = the ML scorer.
- TW2's standalone `site/generate_daily_ai_pick.py` -> `daily-ai-pick.html` is a
  separate top-10 artifact. It is not the canonical homepage pick and is not a
  source for scorecard social publishing.
(Source: `.151` `blog/*.py`, `ml_scorer/daily_opp_selection.py`, `featured_history.json`.)

### 2.4 TW1 auth (the "headcheese" pattern - the contract TW2 replaces)
1. WP `headcheese()` (Divi-child `functions.php`) runs on the React page load.
2. Fetches keyprovider (`:7777`) -> `{key1, key2}`. `key1` = LTK (login token);
   `key2` = UMP API gate key.
3. Injects `window.current_user_id`, `window.current_user_level` (UMP level IDs),
   `window.ltk` (=key1).
4. React calls appserver `/login/<wp_userid>/<user_level>/<country>/<zip>/<skey>`
   with `skey==key1`.
5. Appserver verifies skey == keyprovider's current key1 -> mints session token.

(Source: `reference_tw1_auth_flow.md`, verified against `.151`.)

---

## 3. TW2 topology (3 environments, all Cloudflare tunnels)

**Promotion flow: dev -> staging -> verify -> prod.** Staging is the prod GATE
(affirmed 2026-05-22); never deploy dev->prod direct, never skip/drop staging.

| Role | Public IP | VLAN | Tunnel hostname | SSH |
|---|---|---|---|---|
| TW2 dev (all tiers, one box) | 192.168.1.176 | - | `tw2-dev.trxstat.com` | local |
| SMN dev (separate VM) | 192.168.1.180 | - | `smn-dev.trxstat.com` | `root@192.168.1.180` |
| stage-web | 185.53.209.8 | 10.0.0.94 | `tw2-stage.trxstat.com`, `smn-stage` | `root@185.53.209.8 -p 4369` |
| stage-app | 199.244.48.157 | 10.0.0.92 | `tw2-stage-app.trxstat.com` | `root@199.244.48.157 -p 4369` |
| prod-web | 194.113.195.141 | 10.0.0.98 | `tw2-prod.trxstat.com` (-> `tradewave.ai` at cutover) | `root@194.113.195.141 -p 4369` |
| prod-app | 138.128.240.115 | 10.0.0.96 | `tw2-prod-app.trxstat.com` | `root@138.128.240.115 -p 4369` |
| TW1 prod web | (ref) | 10.0.0.40 | owns `tradewave.ai` until cutover | - |

**SMN Dev topology correction (2026-09-09):** the active SMN development site
belongs to the separate VirtualBox guest `SMN`, `192.168.1.180`, with application
source `/home/flask/blog` and static root `/var/www/smn`. Its primary Cloudflare
tunnel is `smn-dev` (`d6a0e630-1657-4d77-8595-acf7a969e7f5`). TW2 `.176` retains
an old SMN vhost and June content, which do not prove that the current SMN site
is available. Do not reroute the hostname to that stale content as a repair.
SMN content work is separate from the TW2 backend/frontend release pointers.

The September 9 outage was Cloudflare HTTP 530/error 1033: its dedicated tunnel
lost all connections at 04:31:06 UTC (00:31 Eastern), and the VM did not answer
SSH or LAN neighbor discovery. The owner confirmed the server was down. This
predates the Wave Viewer repair. An offline VM cannot run nginx or cloudflared;
local TW2 application health therefore cannot certify SMN availability. The
underlying reason the VM stopped requires its host/guest shutdown evidence.

An emergency, static-only fallback was prepared on TW2 from the exact approved
September 8 publication artifact (SMN source `651fbb75e4fd04699ab46f6b2e2bbcc900ec760c`):
97 public files under `/var/www/smn-dev-recovery/20260909`, served through the
`current` symlink by `ops/nginx/smn-dev-failover.conf`. The initial recovery redirected the site root
to the six-article edition; it does not restore the full SMN archive, generation,
queues or other application services. Activation state and original DNS/nginx
backups are under `/var/lib/tradewave/release-state/smn-dev-outage-20260909` on
TW2. See `ops/OPERATIONS.md` for restoration and the exact live-state receipt.

**All hosts are Cloudflare TUNNEL CNAMEs, never A records** (origin IPs never in
DNS). Do NOT convert prod to an A record. cloudflared on each box dials out;
public 80/443 is closed (cloudflared-only ingress). (Source: `OPERATIONS.md`,
`/etc/cloudflared/config.yml`, `bootstrap_stage_*_tunnel.sh`, `project_tw2_cloudflare_tunnels.md`.)

**Web box runs:** gunicorn `app:app` (:5500) behind nginx; `tradewave-web`,
`tradewave-blog-queue`, `tradewave-article-processor`; redis; cloudflared; all
content/email crons; serves `/var/www/tradewave/` + `/var/www/smn/`.
**App box runs:** gunicorn `appserver:app` (:80 on staging/prod via
CAP_NET_BIND_SERVICE; **:5000 on dev**); Postgres (web connects over VLAN);
redis; cloudflared; `/home/flask/data/` (US subset on staging, full on prod);
DB backups. (Source: installed `tradewave-*.service`, `migrate_app_port_to_80.sh`.)

> **Build tooling (env-driven since 2026-05-22):** the `ops/staging/*.sh` build
> scripts read per-env coordinates from `target.env` (staging) / `prod_target.env`
> (prod) via `ops/staging/run.sh {staging|prod} <script>` - no hardcoded hosts/IPs.
> One quirk remains BY DESIGN: `bootstrap_stage_app_services.sh` writes the SMN
> daemons on the app box, but `migrate_smn_to_web.sh` then relocates them to web -
> so the rebuild ORDER matters (see ops/OPERATIONS.md). Live staging = `tw2-stage.trxstat.com`.

---

## 4. config.py and secrets (the "where settings live" map)

`config.py` is **env-agnostic** - every per-env value comes from
`/etc/tradewave/secrets.env` via `os.environ.get()`. Never hardcode per-env values.

- `TW2_PUBLIC_HOST` -> `tw2_public_url` = `https://<host>/`; `domain_root` is an
  ALIAS of `tw2_public_url` (config.py:117-127). `TW2_DOMAIN_ROOT` is **retired**.
- `TW2_ENV` (explicit) or hostname inference -> `tw2_env` (`dev|staging|prod`),
  config.py:137-145. NOTE: `seo_enabled = (tw2_env=='prod')` (config.py:377) is a
  **DEAD flag** - read nowhere (verified 2026-07-04). The real per-env SEO gate is
  the `ENABLE_SEO = os.environ.get('TW2_ENV','').strip().lower()=='prod'` pattern,
  copied verbatim into every SEO-bearing generator: `site/generate_home_page.py:187`
  (home), `site/generate_scorecard.py`, `site/generate_about_page.py`,
  `site/generate_daily_ai_pick.py` (2026-07-04 fix - see §13.E, now DONE on dev).
  `robots.txt`/`sitemap.xml`/`llms.txt` are generated by `site/generate_seo_files.py`
  (last step in `ops/regen_site.sh`), not hand-maintained.
- Key dicts: `available_resources`/`_path`/`exchange_mapping` (15 active markets,
  keys `'0'..'13','16'`); `level_access_hierarchy` (backend market filter -
  **level '1' free Explorer = DJ30 only since 2026-06-10; new signups get a
  7-day full-access REVERSE TRIAL first - see §11.1**); `num_*_allowed_by_level`
  ('1' watchlist entries = 0, aligned to TIER_FEATURES); `upgrade_message_by_level`
  (per-level nudge, '1' = post-trial upgrade message); `TIER_FEATURES`
  (explorer/analyst/strategist matrix + pricing);
  `ROLE_BYPASSES_TIER={super_admin,staff_admin,service_account}`.
- secrets.env vars (NAMES only): WorkOS (`WORKOS_CLIENT_ID/API_KEY/COOKIE_PASSWORD/AUTHKIT_DOMAIN`,
  `TW2_AUTH_CALLBACK_URL`), Stripe (`STRIPE_PUBLISHABLE_KEY/SECRET_KEY/WEBHOOK_SECRET`),
  `POSTGRES_DSN`, inter-service (`SERVICE_API_KEY`, `APPSERVER_JWT_SECRET`,
  `API_KEY_HMAC_SECRET` [defaults to APPSERVER_JWT_SECRET]), env identity
  (`TW2_PUBLIC_HOST`, `TW2_ENV`, optional static-home gate
  `TW2_HOME_100_YEAR_PATTERN_ENABLED`), cross-tier
  (`TW2_APPSERVER_URL/IP`, `TW2_WEBSERVER_IP`),
  and external APIs (`EOD_TOKEN`, `ANTHROPIC_TOKEN`, `OPENAI_KEY`, `GROK_API_KEY`,
  `PERPLEXITY_API_KEY`, `REPLICATE_API_TOKEN`, `TAVILY_API_KEY`, `MAILERLITE_*`,
  `PUBLER_*`, `FACEBOOK_*`, direct X publishing (`X_API_KEY`, `X_API_KEY_SECRET`,
  `X_ACCESS_TOKEN`, `X_ACCESS_TOKEN_SECRET`, `TW2_X_POSTING_ENABLED`),
  `INDEXNOW_KEY`, `TW2_GA_MEASUREMENT_ID`, `GA4_MP_API_SECRET`
  (server-side Measurement Protocol - see §9), `SENTRY_DSN`,
  contact form (`TURNSTILE_SITE_KEY/SECRET_KEY`, `RESEND_API_KEY`,
  `SUPPORT_EMAIL_TO/FROM`, `SUPPORT_IP_HASH_SALT` - see §5A),
  service URLs `TW2_ML_SCORER_URL/STOCKSCORE_URL/REALTIME_SERVICE_URL/EDGAR_SERVICE_URL/
  UPDATE_SERVER/KEYSTORE_URL/MASTER_APPSERVER/BLOG_QUEUE_SERVER/NEWS_WEBSITE_URL`).
  `TW2_ML_SCORER_MODE` selects `auto`, `v2`, or `v3`; `auto` detects the scorer
  contract from `/health` (`feature_count=59` for V2, `62` for V3).
- MailerLite application lifecycle configuration is explicit and fail-closed:
  `MAILERLITE_OUTBOUND_ENABLED`, `MAILERLITE_TRIAL_STARTED_GROUP_ID`,
  `MAILERLITE_TRIAL_ENDED_EXPLORER_GROUP_ID`, and
  `MAILERLITE_WINBACK_GROUP_ID`. `MAILERLITE_OUTBOUND_ENABLED` is effective only
  when it is truthy AND `TW2_ENV=prod`; lifecycle group IDs have no committed
  defaults. Dev and staging can therefore hold a shared account token without
  mutating production subscribers. Level-group IDs remain stable account-level
  identifiers in `config.MAILERLITE_LEVEL_GROUPS`.
- systemd loads it via `EnvironmentFile=`; a `<unit>.service.d/override.conf`
  `Environment=` wins for that service only. Cron does not inherit the override,
  so `TW2_ENV` must also be explicit in `/etc/tradewave/secrets.env`.
> **GOTCHA:** the `TW2_*_URL` service URLs must use the **VLAN `10.0.0.x`** addresses
> from inside the Kamatera network, not the public `104.238.214.253` (the central
> box allowlists by source IP -> public IP gets 403). `make_staging_secrets.sh`
> copies dev's public URLs, so these need hand-correction per env.
(Source: `config.py`, `make_staging_secrets.sh`, `web/app.py:157`.)

---

## 5. TW2 web tier (`web/app.py`, gunicorn `app:app` :5500)

Handles auth, the `/app/` shell, account/billing, admin. Marketing pages are NOT
Flask-rendered (static from `/var/www/tradewave/`).


- **Webinar notification signup:** `site/generate_webinar_page.py --force`
  refreshes the published Google Apps Script schedule hourly and writes
  `/webinars/`, its JSON feed, and `/webinar/` compatibility redirect.
  `webinar_schedule.py` accepts legacy `Webinar Link` first, then the source's
  `zoom url` header; meeting URLs stay out of public JSON. The anonymous
  `POST /api/webinar/register` uses the dated session ID and server schedule,
  reconciles general plus dated MailerLite notification groups, and sets
  `webinar_date`, `webinar_time`, and `webinar_url` subscriber fields.
  `MAILERLITE_WEBINAR_REGISTRATION_ENABLED` is a separate production-only,
  default-off opt-in for this registration path; the internal reconciliation
  scope is `webinar_registration`. All existing application, lifecycle and
  generic subscription calls keep their default scope and existing
  `MAILERLITE_OUTBOUND_ENABLED` guard. Never enable that global switch merely
  to repair webinar registration. Current defect and environment
  verification belong to [TW-BUG-0028](bugs/TW-BUG-0028.md).
  `ops/webinar_artifact.py` can prepare a complete immutable production-baseline
  candidate with only the four hash-pinned repair files overlaid. Its verifier
  reconstructs every payload file from Git; transport preserves archive bytes.
  This candidate tooling has no live activation action and does not waive
  canonical release or snapshot gates. See
  [candidate preparation](WEBINAR_SCOPED_CANDIDATE.md).

- **100-Year Pattern public evidence page:**
  `site/generate_100_year_pattern.py` publishes the framework-free source at
  `site/100-year-pattern/100-year-pattern.html` to
  `/var/www/tradewave/100-year-pattern.html` and copies its CSV/book assets from
  `site/static/100-year-pattern/` to
  `/var/www/tradewave/_static/100-year-pattern/`. The physical `.html` filename
  is not the public address: nginx serves the canonical route
  `/100-year-pattern` and permanently redirects both `/100-year-pattern.html`
  and `/100-year-pattern/` to it. Homepage links, canonical/OG metadata, and
  generated calendar URLs all use the clean route. The homepage countdown is a
  separate, server-rendered block in `site/templates/index-dark-blue.html`,
  gated per environment by `TW2_HOME_100_YEAR_PATTERN_ENABLED`. The gate is off
  unless explicitly enabled, so stage and production do not inherit a dev test.
  Once the occurrence starts, the same homepage slot becomes a live cycle card
  built by `site/hundred_year_home.py` during the 07:00 weekday home bake (no
  separate cron). It calls `ChartData4` for the canonical
  `featured_patterns.hundred_year_view_spec()` and passes the engine's values
  through: completed-cycle stats (winners, mean, median, only loss) and the
  active current-year row's return so far. The live score is held until 5
  trading sessions have closed after the resolved entry, and hidden when the
  engine's `last_trade_date` is more than 6 days old. Any engine failure or
  echoed-study mismatch renders the card without numbers - never a locally
  computed return. The card also links the book's free preview PDF and
  100yearpattern.com.
  While the occurrence is active, `site/hundred_year_stocks.py` runs in the
  same `run_site_refresh.sh home` step (fail-soft) and writes
  `/home/flask/site/data/home_100yp_stocks.json`: S&P 500 long patterns that
  start today from the engine's 15-year/13-win `OppList4` table, in 7-30 and
  31-90 day tabs. Each row keeps its engine `ChartData4` records (last 15
  years, and every midterm year the stock has via `pe2-30`, which the engine
  limits to available years). It needs at least 12 of 15 winning years, 5 or
  more midterm years, and more midterm wins than losses. Rows are ranked by
  the engine ML score (`MLScoreBatch` with the 15/13 study context) and 5 are
  kept per tab. When today's file exists the card shows it and the separate
  Top Patterns table is hidden; otherwise Top Patterns stays.
  The evidence-page countdown card also offers a no-signup calendar chooser.
  Google and Outlook open a prefilled event; Apple and other calendars receive
  an environment-aware `.ics` file rendered by the same generator. The public
  CTA retains the September 27 calendar anchor, while the 2026 event is dated
  Monday, September 28 because the published rule resolves a Sunday endpoint to
  the first trading day after it.

- **Routes** (also: `/account/affiliate/*` partner dashboard blueprint +
  `/internal/expert_takes|expert_profiles` service-key pull feeds, 2026-07-07):
  `/healthz`, `/signup`, `/login`, `/auth/callback`, `/logout` (POST,
  CSRF-exempt, same-origin redirect to `/`), `/api/me`, `/api/contact` (POST,
  CSRF-exempt, anonymous, Turnstile-gated - see §5A), `/app` + `/app/`
  (`app_index`), `/account`, `/pricing`, `/api/stripe/create-checkout`,
  `/stripe/success|cancel`, `/account/manage-subscription`, `/webhooks/stripe`,
  `/webhooks/workos`, `/internal/render_report` + `/internal/delete_report`
  (X-Service-Key), `/admin/*` (super_admin).
- **There is NO logged-out / demo mode of the wave viewer:** `/app/` for an
  unauthenticated visitor redirects straight to WorkOS sign-up
  (`screen_hint="sign-up"`, return-to preserved incl. `?o=` pattern params).
  Marketing copy must not promise a no-login "live demo" at `/app/`.
- **Auth = WorkOS AuthKit sealed session.** `/auth/callback` exchanges code ->
  seals session into the `tw2_session` cookie (httponly, secure, SameSite=Lax,
  7-day); `lazy_create_user()` upserts the Postgres `users` row (matches by
  `workos_user_id` then email; auto-grants `super_admin` to the owner email).
  `REDIRECT_URI` = `TW2_AUTH_CALLBACK_URL` (read ONCE at process start, app.py:157).
- **LTK** (`generate_ltk()`, web/app.py): HS256 JWT signed with
  `APPSERVER_JWT_SECRET`, `aud="tw2-appserver"`, `iss="tw2-web"`, 8h, carrying
  `user_id, tier, legacy_level, roles, is_admin`. Injected as `window.ltk`; the
  React app exchanges it at the appserver `/login`. The `tier`/`legacy_level`
  claims come from `effective_tier(user)`: an explorer inside their 7-day
  REVERSE TRIAL (`users.reverse_trial_ends_at` in the future) mints Strategist
  claims; `users.tier` itself is never mutated, so trial expiry is implicit at
  the next mint (no cron). Billing/admin paths keep reading `user.tier` raw.
- **`app_index()`** serves `web-react/build/index.html` with injected globals:
  `window.current_user_id`, `current_user_level` (legacy numeric via tier_compat,
  from the EFFECTIVE tier), `ltk`, `tw2_user_email/tier/is_admin/user_roles`
  (`tw2_user_tier` = effective tier), `tw2_env`, and `tw2_trial_ends_at` (ISO
  end of an ACTIVE reverse trial, '' otherwise). `/api/me` likewise returns
  `effective_tier` + `trial_ends_at` (additive) and derives
  `wp_user_levels`/`legacy_wp_level` from the effective tier.
- **MailerLite lifecycle outbox:** signup and web-subscription Stripe paths write
  `mailerlite_lifecycle_events` in the SAME Postgres transaction as the user or
  billing mutation. `web/mailerlite_lifecycle.py` runs from the web-box flask
  crontab once per minute, derives the desired journey from the current User row,
  reconciles and verifies mutually exclusive `trial_started`,
  `trial_ended_explorer`, and `winback_explorer` trigger groups, and retries
  failures. No MailerLite HTTP call runs on the signup or Stripe request path.
  `reconcile` and `clear_paid` are permanent storage IDs. Paid checkout clears
  all lifecycle triggers; a local opt-out is removed from managed lifecycle
  groups and is never reactivated.
- **Admin:** Flask-Admin gated on `super_admin` role; `UserAdmin` validates
  `roles` against `models.ROLES`. **Roles single source of truth = `models.py:ROLES`**
  = `{super_admin, user, newsroom_author, service_account}`.
- **SMN dashboard handoff:** `web/app.py:/smn-dashboard/login` checks the same
  WorkOS session and `super_admin` role. Logged-out visitors carry a relative
  route in WorkOS state, because `/auth/callback` rejects absolute redirects.
  The exact `/smn-dashboard/login` nginx location proxies to `tw2_web` with
  the existing proxy headers; the static catch-all cannot serve this route.
  `TW2_SMN_DASHBOARD_SSO_KEY` names the private Ed25519 PEM on the TW2 web box;
  `TW2_SMN_DASHBOARD_URL` names the HTTPS dashboard root. The route issues a
  60-second ticket (`iss=tw2-web`, `aud=smn-dashboard`, `env=config.tw2_env`)
  to that root's `/auth`. SMN `dashboard_auth.py` holds the matching public key,
  validates the environment/admin claim and rejects replay. This is independent
  of the portfolio publish-state branch; deployment/configuration status belongs
  to [TW-TASK-0008](tasks/TW-TASK-0008.md) and [TW-TASK-0009](tasks/TW-TASK-0009.md).
- **SMN reader membership (TW-TASK-0018):** `web/smn_membership.py` owns
  subject-bound verified enrollment and exclusive UTC grant expiry;
  `web/smn_reader_authorization.py` exposes separate `/smn-reader/*` and
  `/smn-admin/*` service APIs. Opaque authorities stay server-side, are stored
  as hashes centrally, expire within eight hours and the WorkOS session end,
  and revalidate verified WorkOS identity/active session on every use. Reader
  and administrator service keys/kinds are distinct; current `super_admin`
  and a bound CSRF proof are required for administrator settings writes.
  Reader signup uses the stable WorkOS subject without email merging or
  TradeWave reverse-trial, tier, subscription or marketing mutations.
  Migration `fa8c2d601b93` adds SMN-only memberships, offers, grants, settings
  and authority tables, and expands Checkout claims to `smn`. Its initial
  offer is free: verified signup grants open-ended access without Stripe or
  an invisible trial. Immutable future offers affect new enrollment;
  existing free grants remain intact. `web/smn_billing.py` uses an isolated
  StripeClient at API `2026-08-26.dahlia`, existing durable Checkout claims and
  event receipts, dedicated SMN customer/subscription binding, and paid
  invoice service-period grants. Unknown Checkout outcomes reuse exact
  parameters/idempotency; late events cannot cancel a newer subscription or
  extend an unpaid renewal. Refund/dispute events require administrator
  review and do not silently revoke unrelated access. Billing defaults off;
  Dev refuses live keys. Runtime and real sandbox verification are recorded
  in the task, not inferred from these source contracts. Application rollback
  preserves membership/payment tables; the migration refuses destructive
  downgrade. Reader WorkOS application/issuer pinning is explicit; Dev may
  deliberately reuse the existing SMN client with separately validated
  PKCE/state/cookies while a dedicated production reader client is retained
  as a launch requirement.
- **Direct SMN AuthKit login (TW-TASK-0017; verified on Dev October 2):**
  SMN may select `SMN_DASHBOARD_LOGIN_PROVIDER=workos`. Its `/login` starts a
  browser-bound, ten-minute OAuth state plus S256 PKCE flow; `/auth/callback`
  exchanges the code with WorkOS over HTTPS. SMN then sends only the access token
  server-to-server to TradeWave `POST /smn-dashboard/authorize`. The latter
  verifies RS256, issuer, expiry and the dedicated SMN `client_id`, resolves the
  signed subject through `current_user_from_db`, and requires the existing local
  `super_admin` role. WorkOS roles or matching email never grant administrator
  access. A signed, environment-bound ticket binds both WorkOS user and session
  IDs to the existing TradeWave administrator ID. SMN reuses its eight-hour local
  session; provider access/refresh tokens are not stored in browser cookies.
  Logout clears SMN's cookie and redirects through WorkOS session logout. As with
  the existing bridge, admin changes are reflected at the next login, not through
  continuous central authorization. Existing bridge, API keys and service key remain.
  Configure a separate SMN application in the SAME WorkOS environment as the
  corresponding TradeWave users. Hosted branding is environment-wide. Register
  `https://smn-dev.trxstat.com/smn-dashboard/auth/callback` for Dev. SMN private
  environment needs `SMN_WORKOS_CLIENT_ID`,
  `SMN_WORKOS_CALLBACK_URL`, and `SMN_WORKOS_AUTHORIZATION_URL` (the HTTPS TW route).
  TradeWave needs `TW2_SMN_WORKOS_CLIENT_ID` and `TW2_SMN_WORKOS_ISSUER` (the actual
  environment issuer, which can name the default app rather than SMN), plus its
  existing Ed25519 signing key. Require the explicit application claim; do not
  weaken verification to accept a token from another application. Add an exact
  nginx `/smn-dashboard/authorize` location using the same `tw2_web` proxy and
  headers as `/smn-dashboard/login`. The token exchange uses documented public-client S256 PKCE with no shared API key. Register the matching `/smn-dashboard/signed-out` sign-out URI. WorkOS Staging serves both TradeWave Dev and Staging; production has its own environment. Nothing is activated merely by adding code.
- **`report_renderer.py`:** renders a static date-range report (HTML + 3 PNGs) to
  `/var/www/tradewave/r/<slug>/`; invoked by the appserver via
  `/internal/render_report` (semaphore-limited to 4 concurrent).
(Source: `web/app.py`, `web/models.py`, `web/mailerlite_lifecycle.py`,
`web/email_utils.py`, `web/report_renderer.py`, `web/tier_compat.py`.)

---

## 5A. Tier-1 contact form (`/api/contact` + `support_tickets`)

Replaces the legacy mailto-only flow (`site/generate_text_pages.py:build_contact()`).
Static page at `/var/www/tradewave/contact.html` POSTs JSON to `/api/contact`
on the same origin (nginx already proxies `/api/` to the web tier).

- **Page:** `/contact.html` (static, generated by `site/generate_text_pages.py`).
  Renders the form + a Cloudflare Turnstile widget. **The Turnstile site key is
  baked into the HTML at gen time from `config.TURNSTILE_SITE_KEY`** - so the
  generator MUST be re-run on each box whenever `secrets.env` changes (the same
  rule that already applies to every other static-bake page).
- **Endpoint:** `POST /api/contact` (`web/app.py:api_contact`). Anonymous,
  `@csrf.exempt`. JSON body `{name, email, topic, message, company, turnstile_token}`.
  Abuse gates, in order: (1) honeypot field `company` - non-empty silently 200s;
  (2) server-side Turnstile verify against `TURNSTILE_SECRET_KEY`; (3) per-IP_hash
  soft rate limit (5/hr -> marks ticket `status=spam`, skips email).
- **Schema:** `support_tickets` (migration `7a5c3b9d12ef`).
  `id (uuid)`, `ticket_number (BigInt from `support_tickets_number_seq`)`,
  `public_id (text, STORED generated: 'TW-' || YYYY || '-' || lpad(num,5))`,
  `user_id (nullable fk users)`, `email`, `name`, `topic`, `body`,
  `status`, `enrichment (jsonb snapshot: tier/stripe/last_login)`,
  `user_agent`, `ip_hash (sha256(ip + SUPPORT_IP_HASH_SALT) - NEVER raw IP)`,
  `created_at`, `updated_at`, `resolved_at`.
  CHECK constraints mirror `web/models.py:SUPPORT_TICKET_TOPICS` and
  `SUPPORT_TICKET_STATUSES` - these values are **STORAGE IDs** (never rename).
- **Emails (best-effort, via Resend - `web/email_utils.py:resend_send_email`):**
  (a) notification to `SUPPORT_EMAIL_TO` with `Reply-To: <customer>` so hitting
  Reply in the operator's inbox goes straight to the customer. Subject prefix
  `[TW-YYYY-NNNNN]`. Includes the enrichment block.
  (b) confirmation to the visitor with their `public_id`. Kills the
  "did it send?" anxiety the legacy mailto couldn't solve.
  Resend failures log + return success to the visitor (DB row is canonical).
- **Per-env config (secrets.env):** `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY`,
  `RESEND_API_KEY`, `SUPPORT_EMAIL_TO` (default `help@tradewave.ai`),
  `SUPPORT_EMAIL_FROM` (default `TradeWave Contact <notifications@trxstat.com>` -
  using trxstat.com for now; swap to tradewave.ai post-cutover with a DKIM
  record), `SUPPORT_IP_HASH_SALT` (per-env; rotating it loses rate-limit
  history by design - no PII drift).
- **Admin:** Flask-Admin "Support Tickets" view (`SupportTicketAdmin`,
  super_admin only). Tier-1 view is read-mostly: only `status` and `resolved_at`
  are editable. The email thread is the source of truth for replies; the DB is
  an audit log. **If/when we promote DB -> source of truth (Tier 2, AI triage),
  this view gains a reply form + Resend inbound webhook for threading.**

(Source: `web/app.py:api_contact`, `web/contact_form.py`, `web/email_utils.py:resend_send_email`,
`web/models.py:SupportTicket`, `migrations/versions/7a5c3b9d12ef_support_tickets_for_contact_form.py`,
`site/generate_text_pages.py:build_contact`.)

---

## 6. TW2 appserver (`appserver/appserver/appserver.py`, gunicorn `appserver:app`)

The data engine. 73 routes; dev :5000 / staging+prod :80. Redis db0 cache, db2
persistent (reports/portfolios/watchlists), db3 news. Reads CSV under
`/home/flask/data/csv/`. Two auth paths:

1. **`/login/<wp_userid>/<level>/<country>/<zip>/<skey>`** - the LTK handshake.
   `skey` must be a valid LTK (HS256, `aud=tw2-appserver`, `iss=tw2-web`,
   `APPSERVER_JWT_SECRET`). Identity cross-checked (URL `wp_userid` vs LTK
   `user_id` -> 403 on mismatch). Gating sourced from LTK claims. Mints a 24h
   session token (`?token=`) for all data endpoints. (Old WP/UMP/keyprovider
   branch is dead code; `useUMP`/central-server removed 2026-05-21.)
2. **`POST /login/api`** (`login_api`) - the SERVICE login. Reads the key only
   from the `X-Service-Key` header and hashes it
   with `API_KEY_HMAC_SECRET`, looks up `users.api_key_hash`; **no match -> 403
   "invalid api_key"**. Used by server-side scripts (e.g. `home_opportunities.py`
   via `SERVICE_API_KEY`). Hash secret is `API_KEY_HMAC_SECRET`, falling back to
   `APPSERVER_JWT_SECRET` when unset (web and app must agree on it). The row is
   created/refreshed by `web/db_admin.py ensure-service-account` (run per env on the
   app box; see §13.A); until then this 403s, which is why `home_opportunities` 403'd
   on staging.
- **Data endpoints** (all require `?token=`, `@check_for_token` enforces aud/iss):
  `OppList4`, `OppBySymbol`, `ChartData4`, `YearsMetaData2`, `ChartHistorical2`,
  `StockMetaData`, `getStockPriceByDate`, `consolidated_seasonal_chart2`,
  `StockScoreBatch`, `MLScoreBatch`/`MLScorePending`, etc. Short Redis TTLs (~51s);
  historical price-by-date cached 11.5 days.
- **Opp-table years/partial resolution chain (React `OppTable.js`, hardened 2026-07-03):**
  `YearsMetaData2` returns the valid `[years, partial]` dataset pairs (cons + PE); the opp
  table can only fetch `OppList4` for a pair that exists. The resolution chain: metadata
  effect fetches pairs -> main effect validates YEARS against the active metadata (dead
  years value = snap to nearest valid, tier-cap aware) -> resolves partial `-1`/invalid to
  the highest valid option -> fetch gate opens. INVARIANTS (each guards a real stuck-state
  bug): (a) NEVER call `YearsMetaData2` with the `-1` sentinel id - the server returns the
  empty-metadata sentinel and, raced against the real market's response with no ordering
  guard, it clobbered the metadata and spuriously auto-off'd PE mode (client now guards
  id=-1 + orders responses via `metaReqRef`); (b) the auto-step-down must step to the next
  LOWER VALID partial option, never a blind `-1` decrement (an invalid pair ping-pongs
  against the invalid-value reset while the OppList URL dedupe blocks refetching);
  (c) `initialMessage='Loading ...'` is set when an OppList4 fetch launches - it gates the
  step-down so a stale "no patterns" message can't trigger it mid-fetch. KNOWN mismatch
  (unfixed root, symptom neutralized by the years snap): the opp-years cookie slot is keyed
  on the WAVE-VIEWER's `PEselected`, not the opp table's own `showPEOpps` toggle, so a
  PE-slot years value can be restored into cons mode (`App.js getOppYearsForGroup` callers).
- **Opp-table filter parsing (`web-react/src/components/opportunityFilters.js`):** the filter
  box is parsed CLIENT-side only; `analyzeOpportunityFilter` classifies each `;`-separated
  segment as valid / incomplete / invalid, and `TableBox.js` renders an invalid one as
  `Invalid filter: <message>`. Order matters: documented command patterns are tested first,
  then the day range `\d+-\d+`, then command prefixes, and ONLY THEN the catch-all
  `TICKER_SEARCH_PATTERN` (`/^[a-z][a-z0-9.-]{0,4}$/i`). Anything reaching that last check and
  failing it is reported as `Unknown filter "<segment>"`. INVARIANT: because that fallback is
  strict, ALL text normalization must happen up front in `normalizeOpportunityFilterText`,
  which runs inside `splitFilterSegments` before any pattern is tested. Filter text is usually
  PASTED (the filtering help popup documents `10-90` verbatim), so it carries characters that
  render identically to the ASCII form: soft hyphen U+00AD, zero-width spaces U+200B-U+200D /
  U+2060 / U+FEFF, hyphen look-alikes (U+2043, U+FE63, U+FF0D, U+058A, U+2E3A ...), and
  full-width digits/operators U+FF01-U+FF5E. Before 2026-08-28 normalization folded only
  U+2010-U+2015 and U+2212, so a pasted `10-90` could fail while looking perfectly correct on
  screen AND in the error message - the invisible character is echoed back invisibly. Fixed by
  widening the normalizer (drop zero-width, fold every dash look-alike, fold full-width forms);
  regression tests live in `opportunityFilters.test.js`. DIAGNOSTIC NOTE: this class of report
  presents as "works on dev, fails on production" even though dev and prod serve the SAME
  bundle - always compare the deployed bundles by checksum before assuming a code difference.
- **Opp-table day range is the ONLY filter that hits the server (invariant, fixed 2026-09-02):**
  every other filter segment (`SR>`, `AP>`, `WIN>`, a ticker) is applied client-side to the rows
  already loaded, but a day range re-ranks on the appserver, so `OppTable.js` puts it in the
  `OppList4` URL. It crosses TWO boundaries, and both were wrong for a `0-30` filter:
  (a) DISPLAY vs ENGINE. The table labels an inclusive calendar-day count (entry day is day 1)
  while `OppList4` stores the engine's zero-based `daysOut`, so `toOpportunityEngineDayRange`
  converts at that one boundary. It used to reject any start below 1 by returning the
  `EMPTY_DAY_RANGE` sentinel, which made `0-30` resolve to the SAME URL as no filter at all.
  (b) CLEAR vs REFETCH. The filter handlers clear the rows on a range change so a new expression
  is never shown over stale rows - but the fetch is deduped on the resolved URL
  (`lastOppUrlRef`). Unchanged URL + cleared rows = the table sits on `Loading ...` forever with
  nothing in flight. INVARIANTS: normalize a 0 start to 1 in `getOpportunityDayRange`, where the
  query range is DERIVED, so every consumer agrees (the engine converter, the ML checkpoint
  context in `ml_checkpoint_context._sanitized_table_context`, which rejects a zero start
  outright, and the change detection); decide "clear the rows" on the ENGINE range, never the
  displayed one, because only a real query change refetches them; and keep the bounded
  stranded-table escape in the fetch effect (empty table + `Loading ...` + nothing in flight ->
  refetch ONCE per query) so this whole class self-heals. A response can legitimately leave the
  table empty under that message (a watchlist filter matching none of the returned rows), which
  is why the escape is one attempt per query and not a retry loop.
- **`OppList4` 500'd on every CACHED empty result (fixed 2026-09-02):** a 0-length opportunity
  frame loses its column names through the Redis round-trip, and the restore re-added only
  `opp3columns` - which omits the four COMPUTED columns (`avg_profit`, `median_profit`,
  `avg_profit2`, `sharpe_ratio2`) the response then selects, raising `KeyError`. The tell is
  distinctive: the FIRST request computes and answers 200 with an empty `OppList`, and every
  later one 500s off the cache, so any day range matching no pattern intermittently showed
  "Data temporarily unavailable". `appserver.py` now restores `opp3columns + opp3_computed_columns`.
  `OppBySymbol` was never affected - it returns early on `opp.empty`.
- **Clearing the opp table is only safe when the QUERY changes (invariant, 2026-09-02):**
  `App.js selectboxChanged` calls `SetOpportunities([])` on every years / partial-years pick so
  a new setting is never shown over old rows, but a pick can resolve to the SAME `OppList4` URL
  (re-picking the value already selected; a years pick that `resolveOpportunityRecurrence` maps
  back to the same pair). Cleared rows + a deduped URL = the table strands on `Loading ...` with
  nothing in flight. The stranded-table escape in the fetch effect is the general cure, and its
  BUDGET is the subtle part: one attempt per populated-then-cleared cycle, refunded only when a
  response actually puts rows back (`oppStrandedRecoveryRef`). Bounding it per-URL-forever is not
  enough - a second no-op clear on the same URL strands permanently - and leaving it unbounded
  turns a legitimately empty response into a fetch loop.
- **An EMPTY opp table used to spin the viewer at ~350 renders/sec (fixed 2026-09-02):** this is
  what "the controls are locked" actually was. `selectOpportunityMLScoreSource` skips its union
  cache when either side is empty, so with no visible rows it returned a NEW array every render.
  That array is a dependency of the ML-score effect, whose empty branch wrote a bare `{}` and a
  `new Set()` - both fresh identities - which re-rendered, which produced a new array, for ever.
  Nothing in the UI looked wrong: the table just said it had no patterns. But React flushes a
  pending update at the start of every DISCRETE event, so each click and keypress first snapped
  every controlled `<select>` back to its old value and swallowed the checkbox toggle - the PE
  checkbox, the years and partial-years dropdowns and the date controls all went dead together,
  and only clearing the filter (which refills the table) released them. Fixed at both ends: the
  selector returns the snapshot's own array when there is nothing to union, and the effect's empty
  branch keeps the previous identity. INVARIANT: any value derived during render that feeds an
  effect's dependency array must be identity-stable, and an effect that "resets" state must never
  write a fresh object or Set unconditionally. DIAGNOSTIC: measure renders per second before
  believing a control is inert - a render loop mimics a dead UI exactly, and synthetic events
  (`page.select`, `el.click()`) mimic it too, so drive real keystrokes and count renders.
- **The auto-step-down must not overrule the user (2026-09-02):** it exists to rescue a saved or
  derived recurrence that yields nothing. Two guards keep it in its lane. (a) An EXPLICIT pick is
  refused for as long as that value is still selected (`userPickedPYearsRef` holds the value, not
  a one-shot boolean - the effect re-runs on every rebuild of `partialSeasonalYearsOptionsList`,
  so a one-shot flag is always spent before the fetch it was protecting returns, and the user's
  choice flips down a step on its own). (b) It fires only when the SERVER returned no patterns
  (`props.opportunities.length > 0` -> return); rows in hand with nothing visible means a
  client-side filter hid them, which is not a reason to change recurrence.
- **Tara load generations are NOT request identity (fixed 2026-08-31):** every viewer fetch
  registers an abort callback under `taraLoadGeneration`, and a terminating Tara transaction
  cancels that generation so a late response cannot repaint a chart it no longer owns. The
  generation is bumped ONLY by a Tara action, so a request the USER starts after the
  transaction reaches a terminal state reuses the same generation. Cancelling generation-wide
  therefore aborted the user's own next chart load: after Tara's 100-Year Pattern view
  (`market 5 / SPX / pe2`), the FIRST manual change (a Months & Qtrs month, a date, a years
  value) was aborted before its request left the browser, and because an aborted fetch hits
  `if (err?.name === 'AbortError') return` WITHOUT reporting a terminal state, the viewer stayed
  pinned at `{primary:'loading', trend:'loading'}` forever - the bar chart and every stat reading
  the same payload never returned. The SECOND change always worked, because the teardown fires
  once. INVARIANT: a cancel must be scoped to the transaction's `request_key`, not just its
  generation (`taraLoadAborters.js`). This does not weaken stale-response protection: while a
  transaction is loading, `taraActionAllowsViewerRequest` admits a request only when its key
  already equals the transaction's key, so a scoped cancel covers exactly the same loads; and a
  late response is independently dropped by the `reqId` staleness guard and by
  `advanceTaraActionFromViewerReport`, which ignores any report whose key or generation differs.
  DIAGNOSTIC NOTE: the appserver is not involved - `ChartData4` and `consolidated_seasonal_chart2`
  both return full payloads for the superseded view. Reproduce in a real browser with the
  Puppeteer harness (`docs/UI_CAPTURE_PIPELINE.md`) and read the live state out of the React
  fiber tree; the tell is a viewer request that reports `loading` but never appears on the wire.
- **Start-date / trend-start pairing (fixed 2026-08-28):** the initial rolling trend window starts at
  `startDate - trend_chart_left_gap_days` (14, `Common.js`), and
  `resolveTrendChartDateRequest` (`trendChartRequestState.js`) REFUSES to build the URL unless
  the stored `trendChartStartDate` still equals that derived value - a deliberate guard against
  pairing a stale trend start with a new symbol/date mid-transition. INVARIANT: every control
  that moves the opportunity start MUST move the trend start in the same update. Two controls
  did not, and both stranded the viewer: `SeasonalBarChart.handleDateNudge` (the start-date
  arrows) never set it at all, and `SeasonalChart`'s left-edge drag set it only when the new
  start fell outside the loaded seasonal data. The failure is DELAYED and therefore confusing -
  nothing breaks at the moment of the nudge, because the already-rendered chart stays up; the
  next action that clears `consolidatedSeasonalData` and needs a refetch (a years change, a PE
  cycle change) is gated off, so the trend chart never returns AND every stat reading the same
  data goes blank. Server-side is NOT involved: `/consolidated_seasonal_chart2` returns 365
  points for both `pe2-12` and `pe2-6` on the same cross-year window. Both controls now derive
  the pair through `startDateNudge.js` (`resolveStartDateNudge` / `trendChartStartDateFor`); the
  drag still skips blanking the seasonal data when the window stays inside the loaded range, and
  because it updates on mouse-up it costs one trend fetch per drag, not one per pixel.
- **Trend Chart date-label replacement (fixed 2026-09-15):** `SeasonalChart` derives
  explicit category labels from the dates in the current `chartData` engine tuples. Its
  desktop and mobile callers do not supply a separate `chartLabels` prop. With Chart.js
  3.6.0/react-chartjs-2 3.3.0, leaving labels undefined lets a mounted chart retain dates
  from previous rolling windows. Buy & Hold -> Jan-Dec off -> left-edge forward drag
  reproduced 365 current points on 687 retained labels, with blank plot space and a
  misplaced opportunity highlight. The highlight uses current-response indices, so its
  axis must use the same date order. Jan-Dec can appear to repair the defect because it
  clears the data and remounts the Line. Keep engine values, dates, leap-day convention,
  14-day lead-in and inclusive opportunity duration unchanged; only replace the labels.
  `node tools/ui_capture/check_trend_chart_labels.js` exercises successive real engine
  responses on one mounted chart at desktop and both mobile orientations, checking
  exact labels, parsed positions, highlight alignment, numerical fidelity and reload.
  **Stable rolling viewport:** a start-date adjustment inside the currently displayed
  rolling curve retains its first/last dates. `SeasonalBarChart` records the accepted
  response's study key, mode and array identity; `resolveTrendChartDateRequest` reuses
  its first date only while the same array is displayed for the same market, symbol,
  years and PE mode and the new start remains within its bounds. It still requests the
  new opportunity start and preserves both date-pair and latest-response guards.
  Moving outside the bounds, clearing/replacing data, changing study or switching
  Jan-Dec starts a fresh window with the existing mode rules. The maximum-history
  projection request uses the same viewport policy. This prevents the label repair
  from exposing the old on-every-drag recentering as a jump back to a 14-day lead-in.
- **Trend interaction audit, September 15, 2026, frontend `fce41885`:**
  historical observations and current defect status live in [Bug Memory](bugs/README.md).
  Renderer boundaries use a single year shift and default-zero indices; typed-date
  handlers include calendar validation and empty-array fallback risks.
  **Right-edge duration (fixed 2026-09-15, main `99bce08d`):** the right resize edge
  changes duration only by the whole day positions it moved (`trendRightResize.js`,
  `rightResizeDays`), never from overlay width, which spans `days - 1` positions and
  is cut off where the end runs past the chart. A leftward drag from a clipped edge
  measures from the visible boundary; a rightward drag never shortens. The overlay
  carries `noselect`: a drag that starts a text selection turns the next drag into a
  native drag-and-drop with no mouseup, so the resize silently never completes. See
  [duration](bugs/TW-BUG-0002.md), [final date](bugs/TW-BUG-0003.md),
  [PE year mapping](bugs/TW-BUG-0004.md), [leap day](bugs/TW-BUG-0005.md),
  [input](bugs/TW-BUG-0006.md), and [failed requests](bugs/TW-BUG-0007.md)
  for exact reproductions, source-version references, evidence and acceptance checks.
  Preserve engine values; missing leap-day data cannot be manufactured downstream.
  Existing [label](bugs/TW-BUG-0008.md) and [stable-window](bugs/TW-BUG-0009.md)
  fixes retain their own verification histories. The audit changed no application code.
- **Wave-viewer years selector overflow clamp (`SeasonalBarChart.js` ~283-297, fixed
  2026-07-09):** the years `<select>` is CONTROLLED; if `seasonalYears` exceeds every
  option (e.g. cons 95yr then switch regime to PE+2 whose list is 3..24), the browser
  silently displays the FIRST option ("3") while state stays "95" and the chart renders
  the appserver-clamped full set - selector and chart disagree. INVARIANT: on metadata
  resolve, snap the value DOWN to the max SELECTABLE (unlocked, tier-cap-aware) option on
  TRUE OVERFLOW ONLY - never touch an in-range value (the pre-2026 snap-to-max clobbered
  user selections on every symbol switch under PE; the comment block at the clamp explains
  both sides). Same step-down-clamp family as the OppTable dead-years snap above.
- **Gating / tier ENFORCEMENT (server-side; the appserver is THE boundary - React/
  dropdown gating is UX only and curl-bypassable). All clamps re-derive from config and
  bypass admin/service tokens. (Made real in the 2026-06-30 enforcement audit; before that
  most of this was defined-but-unenforced.):**
  - MARKETS - `level_access_hierarchy[level]`: Explorer '1'=`['0']` (DJ30); Navigator '2'=
    `['0','1','2']`; Analyst '4'/'5'=`['0','1','2','3','4','11']` (US stocks+ETFs); Strategist
    '6'/'7'=all 15; reverse-trial Explorers carry level-'6' claims. CLAMPED on OppList4,
    getChartData4, OppBySymbol, GetListSymbols + dr_report_publish -> out-of-scope market = 403.
    EXCEPTION: Ask a Question (`/Study`) lets `STUDY_ANY_MARKET_LEVELS` ('2','4','5') study any
    market and gives other levels `FREE_BELIEF_CHECKS_PER_WEEK` free checks a week on any
    market (owner 2026-12-04); "Is this year normal?" in Tara uses the same rules and counter;
    see "Study access modes" in the Study section.
  - AI/ML = LADDER A: `ml_score_access_levels=['4','5','6','7']` x `ml_score_resource_ids=
    ['0','1','2','3','4','11']` -> AI scoring STARTS at ANALYST. Explorer + Navigator get NO
    score (deterministic patterns only); reverse-trial (level 6) + Analyst+ get it. (Supersedes
    the old "ML columns open to all logged-in tiers" claim - NOT current.) The React opp table
    shows non-AI tiers one locked "AI Score" teaser column.
    **KNOWN GAP (2026-07-07 mobile-parity audit, unfixed):** on phone-portrait ONLY, this
    gate is bypassed by a DEVICE check, not entitlement - `OppTable.js`'s ML-score fetch
    effect OR's `isMobilePortrait` into its skip condition (`OppTable.js:717,729`) alongside
    the real `!mlEnabled` check, so the fetch never runs for ANY tier on that one layout.
    `TableBox.js`'s phone-portrait column allowlist (`MOBILE_COLS`, :93-97) independently
    excludes `ml_score` too, so even the locked teaser column above is ALSO absent there -
    silently, with no lock icon/hint. Rotating to landscape restores it (fresh mount, see
    §7.2). Full audit (27 findings): memory `project_mobile_parity_audit_2026_07`.
  - DATE-LOCK: a market in `level_access_hierarchy_free_registered[level]` is start-date-locked
    to today (getChartData4 forces date=today); `_premium[level]` markets are date-unlocked. After
    the market clamp the only date-locked combo is Explorer's DJ30 ("any start date" = the paid lever).
  - YEARS cap: `num_years_allowed_by_level` (Explorer 10 / Navigator 15; Analyst/Strategist
    uncapped) clamps the lookback - year1 (OppList4/OppBySymbol) + yrs (getChartData4) - so the
    opp table and the wave-viewer can never disagree. React grays over-cap years -> upgrade dialog.
  - QUOTAS (enforced): `num_portfolios_allowed_by_level` (add_user_portfolio_name);
    `num_opp_reports_allowed_by_level` lifetime + `num_daily_opp_reports_allowed_by_level`
    (dr_report_publish); `num_watchlists/_items_allowed_by_level`. `num_opps_per_portfolio` is
    intentionally NOT enforced (the lifetime tracked-opps cap governs).
  - RESULT caps: OppList4 returns anon 3 / free-or-date-locked 5 / premium up to 5000.
  - The CONSUMER MCP path MIRRORS the WEB sub (not the API ladder) - see §7A.
  - Post-trial upgrade nudge is per-level: `config.upgrade_message_by_level['1']` rides the
    `/login` JWT `upgrade_message` claim (other levels fall back to the global, currently '').
  (Full session detail + the probes that proved each clamp: memory `project_tier_enforcement_audit`.)
- **Rate limiting is IDENTITY-KEYED (2026-06-12, "this world" redesign):**
  `tw_rate_limit_key()` keys data-endpoint limits on the `?token=` JWT's user id
  (`user:<id>`), EXEMPTS `is_service_account` tokens via a limiter request_filter
  (gateway + generators must never starve), and falls back to the PRE-ProxyFix
  socket peer for anonymous traffic (X-Forwarded-For is caller-controlled on the
  VLAN - never a limiter key). WHY: in TW2's topology every browser arrives via
  the tunnel/nginx proxy as 1-2 shared IPs - the old `get_remote_address` keying
  bucketed the whole userbase together (chronic prod 429s, the "intermittent
  no-data, refresh fixes it" bug; gateway scans rendered throttles as a FALSE
  neutral). Caps in `config.py` `rate_limit_*` (~538) were also un-inverted
  (hourly > per-minute now). 429s log key CLASS + endpoint. `/login` stays
  IP-keyed (anonymous path) and is sized for the whole base sharing one bucket.
  The React app pairs this with `web-react/src/components/twFetch.js` (retry +
  backoff + single-flight 401 re-login + visible retrying states).
- **Opportunity Table quote resilience (2026-08-21):** `OppList4` extracts only the
  symbols present in its regular and active rows, then calls the real-time service's
  bounded `/prices/bulk?symbols=...` route in chunks of 100. It must never call the
  multi-megabyte `/prices/all` route: that response can truncate while still starting
  with HTTP 200, which formerly left Redis empty and blanked the whole Price column.
  Validated quotes are cached per symbol in Redis for seven days, with a 55-minute
  fresh window. Refresh writes are per-symbol and occur only after validation, so a
  partial or failed refresh cannot erase last-known-good quotes. Matching refreshes
  use a short Redis lock to avoid request stampedes. `OppList4` returns older cached
  quotes with `source=realtime_stale` and their provider timestamp; the Price tooltip
  labels them as the last available real-time quote. Supported US/ETF/COMM rows retain the
  explicitly labeled completed-close fallback for small isolated quote gaps.
  The bare-symbol bulk feed carries no exchange identity. A futures ticker with an
  existing US-equity history (for example LE: Live Cattle versus Lands' End) is
  rejected on the futures board even if the quote looks plausible. Its bounded EOD
  fallback reads `csv/COMM`, never `csv/US`, and retains the closing date/source.
(Source: `appserver/appserver/appserver.py`, `web-react/src/components/TableBox.js`,
`web-react/src/components/realtimePrices.js`, `web/app.py:616`, `config.py`.)

---

### 6.A Analytics year datasets (the "Analytics year" selector, 2026-12-07)

One appserver serves several **analytics releases**, one per analytics year. Each release is a
complete dataset tree: opportunity tables, opp_by_symbol, opp_meta, symbol lists and prices.

| Year | release_id | Tree | Prices | PE folders | Risk-free |
|---|---|---|---|---|---|
| 2026 (operational) | `tw2026-live` | `/home/flask/data/<market>/`, `/home/flask/data/<name>_symbols.csv` | live `/home/flask/data/csv/` (downloaded + refreshed daily) | `_PE2` | `config.free_return` 4.0 |
| 2027 | `tw2027-<manifest original_sha256[:12]>` | `/home/flask/data/2027/` (same layout) | **frozen** `/home/flask/data/2027/csv/` (cutoff 2026-12-03), read-only | `_PE3` | manifest `free_rate` 4.32 |

**Registry (single source):** declarations in `config.ANALYTICS_DATASETS` +
`config.ANALYTICS_OPERATIONAL_YEAR`; `appserver/appserver/analytics_datasets.py` builds them
lazily (first use; reads only `manifest.json` + the release `config.py`, never loads data). A
release with a `manifest` takes its release id, PE phase, rate and price cutoff from the release's
own files, and is registered only when the manifest exists on that box (staging/prod without
`data/2027/` simply do not offer 2027). A malformed non-operational release is logged and skipped;
a broken operational release fails fast. Adding 2025 = one dict entry. Market exposure is still
`config.available_resources` (15 markets) - a release only changes the directory.

**Request contract (dataset routes):** `OppList4, OppBySymbol, YearsMetaData2, ChartData4,
ChartHistorical2, StockMetaData, GetListSymbols, ResolveSymbol, consolidated_seasonal_chart2,
dr_report_publish` (appserver `_ANALYTICS_EMPTY_PAYLOADS`) accept optional `?analytics_year=YYYY`.
- Explicit + registered -> that release. Explicit + unknown -> **400**
  `{<route's empty keys>, error:'analytics_year_unavailable', requested, available_years}`.
- Omitted -> the America/New_York calendar year's release if installed, else the operational
  release (fallback, with a notice; the fallback keeps the legacy clock-year table year/PE phase).
  Before 2027-01-01 the omitted path is the pre-registry behavior. Clock = `_market_today()`.
- Every dataset response carries headers `X-TW-Analytics-Year`, `X-TW-Release-Id`
  (+ `X-TW-Analytics-Notice` on fallback), exposed to CORS. Explicit requests also get
  `analytics_year` + `release_id` spliced into the JSON body; omitted callers see no body change.
- `GET /AnalyticsYears` (token) -> `available_years, default_year, default_release_id,
  current_year, operational_year, notice, releases[{year, release_id, price_source,
  price_cutoff, pe_phase, risk_free, last_entry_date}]` (`last_entry_date` null = no limit).
- The resolution is bound once per request in `request.environ` by a `before_request` hook, so
  non-dataset routes, nested in-process calls (Study/YearNormal/MonthRank/BuyHold/Scenarios call
  `getChartData4` directly) and worker threads get the omitted-year default. `ResolveSymbol`
  passes the resolution into its probe threads explicitly.
- Per route: market folder = release (`get_resource_folder_from_token`); OppList4 table year =
  release year (`resolve_opportunity_table_date(year=, require_year=)`; Feb 29 in a non-leap
  release = 400 `invalid_table_date`; an explicit year rejects a service `target_date` outside it);
  PE suffix = release phase (OppList4, OppBySymbol); ChartData4 future-date clamp, consolidated
  chart years and the tier date-lock use the release year (`_analytics_lock_today()` = NY today's
  month/day in that year, Feb 29 -> Feb 28); symbol membership = the release's own symbol files.
- Frozen prices: `_load_dataset_prices()` reads `<release csv>/<EXCHANGE>/<SYM>.csv` read-only,
  refuses paths outside the release and never calls `get_symbol_csv` (which downloads/writes into
  `config.csv_folder`). Live releases still use `get_symbol_csv`.
- Left on live/default data on purpose: StockLastPrice, getStockPriceByDate, realtime quotes and
  the OppList4 `prices` map, MLScoreBatch/MLScorePending, stockscore/trend scores, VIX, chatbot
  (Tara), Study/YearNormal/MonthRank/BuyHold/portfolio scenarios, dr_report_list prices,
  watchlist detect, risk_profile/AutoTrade/Tradier, login symbol lists, blog titles.
- Reports + share links: a report saved under an explicit year stores `analytics_year` (int) in
  its `user_reports_*` record; `web/report_renderer.py` passes it to ChartData4/consolidated and
  signs the share link with it (`shared_pattern_link.py` appends `|ay=YYYY`; links without a year
  keep the original six-field message and open only in the omitted-year default release).

**Frozen release entry-date limit (owner rule 2026-12-07):** a frozen release's opportunity on
date D is valid only if its most recent historical sample (D one year earlier) had already
happened at the price cutoff. One limit per frozen release, every mode (consecutive AND PE; owner:
"december 20, 2026 opportunity is available but dec 20, 2027 opportunity cannot be available"):
`AnalyticsDataset.last_entry_date()` = price_cutoff + 1 year (2027: cutoff 2026-12-03 ->
**2027-12-03**; the cutoff day has a real close - analytics engine review 2026-12-07; the N_N
December folders end 2027-12-02 only because a Dec 3 entry has a zero return, so no win).
Frozen-release Sharpe2 / avg_profit2 (2026-12-07, engine run-2027-dec03/analytics.py:485-523):
the per-year excursion is the max HIGH (long) / min LOW (short) over calendar offsets
+5..+daysOut from the NOMINAL entry date on a Feb-29-free filled calendar (a calendar day uses the
next trading day's bar; past the last row, the last row), extreme initialised from the +5 bar (no
entry-close floor), divided by the entry close (`ENGINE_EXCURSION_MIN_OFFSET`, all 18 markets).
The displayed per-year MFE/MAE keeps the day+1 window; stats add `Avg Profit2`. Live release unchanged. Live releases have no limit
(2026-12-20 stays available). Why it is needed: the 2027 `Monthly_Opp_December_N_(N-1)` folders
(e.g. dj30 10_9, 10_8) and the `_PE3` folders hold 2027-12-04..12-31 rows built without the
missing 2026 sample; the viewer used to fall back to them. Server (authoritative, appserver
`_analytics_date_past_limit` / `_filter_rows_past_limit` / `_date_not_available_response`):
OppList4 table date past the limit -> **400** `{OppList:[], OppActiveList:[],
error:'date_not_available_in_release', requested_date, last_valid_date, message}` before any cache
read, and rows past the limit are dropped before caching and again after a cache hit;
OppBySymbol drops post-limit rows (both modes, also on cache hits); YearsMetaData2 -> 200 with
empty lists + `error` + `last_valid_date`; ChartData4 (consecutive and pe0-pe3, after the tier
date-lock, before the cache key) -> 400 `{ChartData4:[], stats:{}, error, requested_date,
last_valid_date, message}`; consolidated_seasonal_chart2 (by `opp_start_date`) and
dr_report_publish -> 400 with the same error. A date-locked user whose locked "today" maps past
the limit gets the error, never another date. Omitted-year callers that resolve to a frozen
release (after 2027-01-01) get the same limit. Viewer (`analyticsYear.js`): the limit comes from
`/AnalyticsYears` (`lastEntryDateForYear`, module `setActiveAnalyticsLastEntryDate`); App.js
wraps `SetStartDate`/`SetTrendChartStartDate` so every write (arrows, drag, date input, row
click, `?o=` link, Tara, year switch) clamps to the limit (trend start to limit - 14 days, so
the pair stays matched); an effect lands the table and chart on the limit when the release list
arrives or the year switches and shows a one-line info note; the day list and month list hide
invalid days/months (`filterDaysOfMonthList`, `filterMonthsOptionsList` - month ids in
`monthsOptionsList` are offset by one, use `range`); the day + button and `resolveStartDateNudge`
stop at the limit; OppTable shows the server's limit message if a 400 still arrives.

**Cache keys:** every dataset redis key now ends `__r<release_id>` (fallback:
`__r<release_id>@<clock year>`): `opp4_*`, `oppa4_*`, `opp_by_sym_*`, `years_meta_data_*`,
`years_meta_data_PE_*`, `chartdata_v5_*`, `history_v2_*`, `stock_meta_data_*`, `list_symbols_*`,
`resolve_symbol_*`, `seasonal_chart_*` (also the file-cache name). Two users on different
releases never share a value.

**React:** `web-react/src/components/analyticsYear.js` (URL state `?analytics_year=YYYY` only when
chosen; default = NY year if installed else server default; no cookie/localStorage, so tabs are
independent). `twFetch.js` appends the active year to the dataset routes above and rejects a
response for another year as an `AbortError` (stale drop). App.js fetches `/AnalyticsYears`,
keeps the year on every history write (`historyReplace/historyPush`), handles popstate, and on a
switch shifts startDate + trendChartStartDate together by the year delta, clears the old year's
data and remounts OppTable/SeasonalBarChart/StockLineChart via `key={analyticsDataKey}`. The
"Analytics year" select sits in the OppTable control row before Month (all layouts, hidden when
only one year is installed). The viewer's "today" (`getAnalyticsTodayDate`) is today's calendar
day inside the selected year. Raw-`fetch` portfolio/AutoTrade/calendar call sites
(PopulatePortfolio, PortfolioTradeReport, AutoTrade, AddGC) do not send the year.

**Known gaps (2026-12-07):** the frozen 2027 release has no prices after 2026-12-03, so once the
omitted default rolls to 2027 (2027-01-01 ET) every omitted caller (gateway/MCP, scorecard,
daily pick, home page) gets the frozen release - no realized 2027 prices for current-year
overlays or grading until that is decided. The 2026 release points at the live tree, which the
daily pipeline keeps rewriting. KO 2027-07-15/22d/5y reproduces Sharpe 0.79 and avg 2.85 but
Sharpe2 is 1.53 vs the table's 1.51 (chart excursion highs 6.04 vs table avg_profit2 6.01: an
excursion-window definition difference, xfail-tracked in `tests/test_analytics_year.py`).

## 7. TW2 React app (`web-react/`, served at `/app/`)

### Portfolio holdings and historical scenarios (September 27, 2026)

`PortfolioScenarios.js` extends the existing Portfolio Manager with reviewed
holdings import, scenario setup and saved report history. Imported records in
`user_reports_<user>` carry `record_type=holding`; quantities may be fractional.
They have no purchase cost or dated study, so the manager hides study actions and
cost/gain figures instead of treating the latest closing quote as a purchase.
Existing saved study rows remain usable as scenario holdings without changing
their study dates. Color selection supports several groups independently of the
manager's totals filter; the snapshot freezes selected row identities and shares.
Scenario Studio scopes heading line heights to avoid the app's inherited compact
typography. Phone layouts contain table scrolling, wrap actions and report copy,
and use touch-sized controls. Scenario response copy normalizes em dashes for
legacy snapshots, web/print and CSV while retaining original stored numeric facts;
new AI commentary also follows this house punctuation rule. See TW-BUG-0020.

Scenario Studio paints its own self-contained palette. Every color in
`web-react/src/components/styles/PortfolioScenarios.css` is a literal, and the
component does not read `themeColors(UITheme)` from `Common.js`, so the studio
stays a light report surface while the viewer around it may be dark and so the
print rules keep working. That independence is deliberate, but it also lets the
file drift off brand: it shipped in a green and gold palette and was recolored to
the TradeWave scheme on October 2, 2026 (c9a8656). The brand values this file must
use are `#140f21` for the `TW / RESEARCH` top bar, `#1e1833` for the heading and
report hero bands, `#EAF0F8` on those dark bands, `#7C5CFF` / `#6d4df2` / `#a98bff`
purple for accents, active tabs, focus rings and primary buttons, and neutral slate
greys (`#1b1733` through `#9ea3b6`, borders `#e3e6f0`) for the light body. Gain and
loss keep their semantic green and red. Any rule added to this file must reuse those
values; do not reintroduce a per-component palette.

The authenticated routes are registered by `appserver/appserver/portfolio_scenarios.py`:
`POST /portfolio_holdings/preview`, `POST /portfolio_holdings/<portfolio_id>`,
`GET/POST /portfolio_scenarios/<portfolio_id>`, and
`GET/PATCH/DELETE /portfolio_scenarios/<portfolio_id>/<report_id>`. Redis db2
stores private per-user snapshots and their index. Only title/notes are mutable;
editing quantities/settings creates a new report referring to its parent.
Permanent deletion requires `confirm_forever=true`; worker completion must never
recreate deleted snapshots. Hosted access is authenticated; downloaded copies
cannot be revoked. There is no public report-sharing route.

Scenarios consume authoritative completed `ChartData4` returns with exact-window,
direction and historical-sample identity checks. The new engine-owned calculation
replays fixed current notionals across the intersection of completed years for
each horizon; existing source returns are retained verbatim. It does not average
holding win probabilities or scores. Source audit found no existing common-year
fixed-share portfolio replay to reuse. The report discloses its cohort, excluded
years and closing-quote dates. Quote dates must agree across holdings and be no
more than seven calendar days old; the study start remains the requested market
date, with any baseline-date gap disclosed. Horizons use the existing inclusive
calendar-day convention, including December 31 for End of Year.

Initial valuation supports USD share groups 0-4 and 11 (USD-listed ETF assumption).
Other currencies, futures, forex and index units are explicitly unsupported.
Short positions show modeled notional value, not brokerage equity; no collateral,
borrowing costs, rebalancing or currency conversion is modeled. Missing prices or
mismatched engine identity fail explicitly. No common history yields unavailable
statistics. Bounded asynchronous jobs allow one active report per user and two
globally, up to 500 holdings and 200 saved reports per user.

AI commentary uses the existing Tara primary/fallback integration over supplied
report statistics. Exact-window AI scores remain unavailable rather than invented.
The interactive report includes all horizons in its print/save-as-PDF layout and
offers CSV. Calculation tests use retained source rows; the dev HTTP smoke compares
saved returns directly with the live engine and removes only its disposable records.
See `docs/tasks/TW-TASK-0011.md` for acceptance and deployment evidence.

**Frontend/runtime separation (2026-09-09):** the deployed web unit sets
`TW2_REACT_BUILD_DIR=/home/flask/web-react/build`, the same stable symlink nginx
uses for `/app/` assets. `web/react_build.py` preserves the configured symlink
between requests; it must not resolve and freeze its target at import time.
An unconfigured local checkout retains its own `web-react/build` default.
The web unit runs `python -m web.react_build` before starting Gunicorn, and
`/healthz` checks both the database and that same frontend. Missing/unreadable
index, malformed manifest, missing main or lazy chunk, empty asset, or a shell
that names a different bundle fails readiness. Authenticated shell failures
return a generic 503 without exposing filesystem paths.

The September 9 dev outage was latent release drift: the September 7 API/MCP
activation moved `.tw2-app-current` to a backend-only worktree while the running
web workers retained their old directory. The September 9 11:40 UTC reboot made
web follow the new checkout, which had no build. The previous database-only
health probe still returned success. Backend-only activation must preserve the
frontend artifact, validate the next-start web environment, and account for every
service following the shared pointer. Store active frontend artifacts under
`/home/flask/web-react/releases/`, outside disposable task worktrees. Operational
checks and restart verification are in `ops/OPERATIONS.md` and
`docs/RELEASE_PROCESS.md`.


- CRA + react-scripts 5, React 17, `PUBLIC_URL=/app/`. **Build ONLY with
  `npm run build`** (the npm script supplies PUBLIC_URL=/app/; a raw
  `react-scripts build` used to emit root-relative /static/ asset paths and
  blank the app - .env.production now pins PUBLIC_URL as a backstop,
  2026-06-12). Built ONCE on dev, same
  bundle to all envs (env-agnostic). `build/` is gitignored.
- Consumes injected `window.*` globals; `window.current_user_id`+`window.ltk` ->
  combined login token; calls the appserver via the same-origin `/appserver/`
  proxy (`appserverURL()` returns `/appserver`, never a hardcoded host).
- Login: `GET /appserver/login/<id>/<level>/<dev>/<os>/<token>` -> session JWT
  (stored in React state, sent as `?token=` on all data calls). JWT carries quotas,
  `roles`, `is_admin`, `resource_disp`, `upgrade_message`.
- **Runtime per-env gating:** `consoleGuard.js` (imported first) suppresses
  `console.log/debug/info` unless `window.tw2_env` is dev/staging (keeps the
  appserver JWT out of the prod console). Role-gating: article icons gated on
  `userRoles.includes('newsroom_author') || isAdmin` (ReportsDashboard.js).
- Features: PE-cycle overlays/filters (`mode=pe`), years selectors, securities
  groups + published lists + watchlists, the `?o=BASE64` shareable pattern param,
  the "Tara" chatbot, wave-viewer charts (bar/cumulative/price).
- The Wave Viewer toolbar titles are on by default on desktop. Mobile and
  tablet controls, including the phone portrait second row, always use compact
  height without titles. Settings > General toggles desktop titles with the
  user-scoped `tw_show_toolbar_titles` localStorage setting.
  On desktop, `SeasonalBarChart.js` observes the chart toolbar's actual width and
  progressively shortens visible headings while keeping their full hover and
  accessible names. Desktop controls never wrap. Narrow title mode sizes closed
  select displays to their visible labels, omits redundant day/year suffixes under
  their headings, and scales control text with the toolbar container. Native
  dropdown options keep full labels, including nonnumeric options such as All.
  When titles are visible, chart and Opportunity-table control headings own their
  explanatory tooltips; when titles are off, the controls own them. The global
  tooltip switch suppresses both. The colored long/short indicator is headed
  Bias, and it and the Help icon align with desktop inputs in title mode.
  Opportunity headings share the desktop title setting, while mobile and
  tablet remain title-free. Absolutely positioned
  native selects avoid
  imposing their longest option's intrinsic width on the compact display; visible
  carets preserve discoverability. Title-off and phone paths retain their layout.
  See `docs/tasks/TW-TASK-0012.md` for measured dev widths and verification limits.
- **AI-score eligibility is a TWO-part server contract (invariant, fixed 2026-08-16):**
  `OppList4` returns BOTH `ml_enabled` (market AND tier - may this user see AI scores
  here) and `ml_market_eligible` (market ONLY - `resourceID in
  config.ml_score_resource_ids`, i.e. US stocks + ETFs `'0','1','2','3','4','11'`).
  The viewer needs the market half on its own to tell "this market is not scored" apart
  from "your plan does not include AI scores"; it cannot derive it from the ANDed
  `ml_enabled`. REGRESSION 2026-08-06 (`37b53ab1`): the client began reading
  `opps['ml_market_eligible'] || false` while the appserver never emitted the key, so
  `mlMarketEligible` was permanently false - `selectOpportunityVisibleColumns` dropped
  all four AI columns on EVERY market and `AIScorePanel` rendered "AI Scores are not
  available for this market" for US stocks and ETFs. Reading a key the server never
  sends fails closed and SILENTLY; `tests/test_opplist_response_contract.py` now
  asserts every `opps['<key>']` read in `OppTable.js` exists in the `OppList4` payload.
- In the Opportunity Table, an unavailable AI reading uses the displayed horizon's
  reason. Adjacent visible AI columns share that text. The table highlights a
  VIX-blocked reading in amber in both themes and shows the daily close at which scoring resumes.
  It uses the scorer's reported cutoff when available and the legacy model's 35 cutoff otherwise. An available reading uses
  an individual cell for each numeric metric. The AI Scores panel explains the
  same reason in full. See `docs/tasks/TW-TASK-0037.md`.
- **VIX pause uses the live VIX (2026-11-24):** the scorer's VIX gate used the daily close in
  its price files, so a scorer with old files kept pausing on an old close (Nov 24: 35.89 from
  Nov 20 while the live VIX was about 27), and the appserver cached that pause until midnight.
  Now: (1) ml_scorer `live_vix.py` (branch `claude/live-vix-gate-20261124`, not yet deployed)
  gates current dates on the live quote (`ML_SCORER_LIVE_VIX_URL` = realtime service
  `/prices/VIX`, EODHD fallback) and reports `vix_value`, `vix_source`, `vix_time`;
  (2) `appserver/vix_gate.py` keeps such a live decision as is, and for a scorer without it
  (legacy v2) re-checks the pause against the live quote: under the limit it becomes
  "AI scores are temporarily unavailable" (retryable); (3) `ml_checkpoint_context` caches a
  pause for `PAUSE_CACHE_SECONDS` (300 s) at most and treats an older cached pause as a miss;
  the rolling-deploy `ml4_` copy follows the same TTL. The UI and Tara show the live value and
  quote time ("The VIX is at 36.2 (live, 10:42 AM ET)...").
- **Chart canvas resolution invariant (2026-08-04):** never force a fractional
  Chart.js `devicePixelRatio`. The seasonal bar chart and its canvas-rendered
  tooltip must use the browser's native device-pixel ratio. A forced `0.5`
  backing bitmap was stretched to twice its rendered size and became visibly
  blurry, especially with Windows or browser scaling above 100%.
(Source: `web-react/src/*`, `web/app.py:679`, `project_tw2_react_build_env.md`.)

**Release notes window (owner 2026-12-11, main 5bca0ac2).** `WhatsNewDialog.js` shows
"What's New in TradeWave 2.0" from `whatsNew.js` (`WHATS_NEW_RELEASE`: id + grouped items).
App.js opens it once per release id after sign-in; a first visit (Getting Started video not yet
seen) gets the video instead and the release counts as seen, so the two never stack. Setting =
`lsGet/lsSet('tw_whats_new')` (account-scoped localStorage) `{show, seen}`; the window's checkbox
sets `show`. Reopen: the Help and Guides panel top button and the phone help "What's New" button
dispatch `tw-open-whats-new`. Next release notes: change the id and the groups.

### 7.1 Price chart + seasonal projections (`StockLineChart` -> `LineChart`)
The price chart is a two-layer component: `StockLineChart.js` fetches
`/appserver/ChartHistorical2/<res>/<sym>/<d0>/<d1>` (adjusted OHLCV, ISO dates)
with SMA-seed padding, weekly aggregation, and localStorage-persisted user
price levels; `LineChart.js` renders via react-chartjs-2 with candlestick /
OHLC / line switch, MA + Bollinger overlays, earnings markers, trade box +
diagonal, and the seasonal-projection overlay.

**Repaint invariant + all-controls test (2026-12-18).** `LineChart` memoizes data/options
(since 6d94e88a), and its plugins (earnings, candlestick/OHLC, price levels, watermark)
read refs. A prop that only moves a ref does not repaint, so one `useEffect` calls
`chart.draw()` on every plugin-only input (`showEarnings`, `tradeDetailData`,
`priceChartType`, `UITheme`, `priceLevels`, `selectedLevelId`, `drawingMode`); add any
new plugin-only input there. Any price-chart change runs
`tools/release_browser/price_chart_controls.py` (presses E, every Zoom and Proj choice,
D/W, Proj N-Y, Line/OHLC/Candle, Show Volume; checks canvas pixels change and change back)
before dev is done, and staging runs it as a gate (docs/RELEASE_PROCESS.md).
Earnings markers need `earnings_filings` from `get_earnings_dates()` ->
`TW2_EDGAR_SERVICE_URL`, which must be the EDGAR box's PRIVATE address
`http://10.0.0.30:7670/` on staging/prod (its nginx allows only 10.0.0.x; the public
address returns 403 and the E pill silently vanishes). `ops/check_earnings_source.py`
is the gate.

**Seasonal projection lines (LineChart.js:516+).** Up to TWO dashed lines
forward-projected from the last close, using consolidated-seasonal cycles
already fetched for the same symbol:
- Primary (amber `#e8a838`, pill "Proj", tooltip "Toggle Seasonal Projection"):
  uses the user-selected `sy` cycle in `consolidatedSeasonalData`. Deliberately
  unadorned - the year window lives in the seasonal-years selector, not the
  toggle label.
  Since 2026-12-17 the pill is `ProjectionButton.js` ("Proj 1M" / "Proj Off"). It sets ONLY
  the projection length (owner: history zoom and projection length are independent). The
  history zoom is `PriceRangeButton.js` (magnifier + "6M" dropdown, desktop current chart only,
  the old 3M/6M/1Y/2Y title-bar buttons as one menu) on the same `chartRange` state as
  Settings > Price Chart > Chart Range ('3m'|'6m'|'1y'|'2y'). A short projection on a long
  range is a small piece at the right edge by design. (A brief ccb4db45 version that zoomed
  the x axis to the projection was rejected by the owner.)
  The menu is like the trend zoom: Off, 1 week, 2 weeks, 1 month, 2 months, 3 months,
  Year end. Phones get the same control as a 24px tap pill (`phone` prop,
  `.phone-price-proj`, 44px menu rows). It is the ONLY control for the gold line and the length (the Settings
  checkbox + dropdown were removed; the title-bar 3M/6M/1Y/2Y buttons became PriceRangeButton;
  Chart Range stays in Settings; the purple line keeps its Settings checkbox).
  State: `showProjection` (Off = false) + `projectionPeriod`, localStorage IDs
  `'7'|'14'|'30'|'60'|'90'|'ye'` cleaned by `projectionPeriod.js:cleanProjectionPeriod`
  (old saved 14/30/60/90 stay; unknown -> '90'). A number is CALENDAR days from the
  last price date; `'ye'` = Dec 31 of the New York year. `projectionFutureDates`
  emits every weekday up to that end (weekly chart: every 5th weekday); before
  2026-12-17 the number was a count of weekday points. Tara's `projection_period`
  is the resolved calendar-day count.
- Secondary (indigo `#7c5cff`, pill "Proj {N}-Y"): uses a full-history cycle in
  `maxYearsConsolidatedSeasonalData`, where
  `N = min(StockMetaData y2 - y1, maxYearsCap() || Infinity)` - i.e. the
  ticker's raw history capped by the tier's years entitlement (Explorer 10 /
  Navigator 15 / Analyst+ uncapped, per `Common.js:maxYearsCap`).

**Both cycles come from `/consolidated_seasonal_chart2`** and are fetched
NOT in the chart itself but in `SeasonalBarChart.js` (:522 primary, :~580
secondary), which owns the trend-chart data pipeline and lifts both cycles +
`maxAvailableYears` to `App.js` state via setters. The chart consumes that curve
and superimposes the relevant normalized section on the actual price chart.
This is the owner-approved projection design, clarified below.
Cycle math: walks by index (not MM-DD) with cumulative `cycleDrift` carried
across each wrap, so trending stocks project continuously across the 365-day
boundary. Same period selector (14/30/60/90d) and daily/weekly timeframe drive
both lines.

**Owner clarification, September 12, 2026 — preserve the production overlay.**
Afshin explicitly stated: "the production is correct and the way I want it -
its a superimposition of section of trend chart on the actual price chart which
needs normalizing". This is the authoritative product meaning. The projection
is a normalized section of the selected TradeWave trend chart, anchored to the
actual price chart. It is NOT a new arithmetic-mean/median return study. Do not
reinterpret that normalization as an implementation defect or replace it with
an actual-historical-return projection because a different statistic seems
more natural to an agent.

The agent previously misinterpreted the intended product, labeled the index-to-
price scaling a units defect, and deployed an actual-return replacement only
to Dev at `ac0bb43354a13a050b4c54cb7fb67a974202d2b7`. That methodology change is
retracted and its implementation reverted. The earlier "projection units"
diagnosis/proposal is superseded by this clarification, not a pending roadmap
item. Production was never modified. Historical source receipts remain an audit
trail of the investigation, not authority to revive its rejected proposal.

Production references inspected read-only: TradeWave
`site/lib/svg_wave_chart.py::compute_projection`, the `LineChart.js` overlay,
and original SMN `blog/article_images.py::_build_projection` use the normalized
trend section. Original SMN fetches that curve through `create_report.py` from
`consolidated_seasonal_chart2`. The old SMN helper's inspected SHA was
`c328c3476513042ab6b3f5239ae6559f1b047059962f31b6333800b8e796f621`.
This finding does not establish that primary returns, win rates or other
seasonal calculations are incorrect. Do not publish such a claim.

For the six September 10 SMN comparison articles (HRL, TRV, IBM, KDP, KMB,
JNJ), preserve original pattern dates, duration, selected annual/PE lookback,
direction and TradeWave statistics. Consume the existing TradeWave-produced
projection unchanged; do not recompute it inside SMN. Label it accurately as a
normalized seasonal trend overlay, with its dated anchor and displayed horizon.
Do not call it a median path or replace the weekday-step/date conventions as
part of an editorial update. The normalized trend curve and primary seasonal
window are distinct views; differences in their shapes or endpoints alone do
not establish an engine bug.

Archived actual-return experiments, drafts and reviews under
`smn-review-20260910/engine-editorial/projection-incident-20260912/` and
`revisions/*/projection-correction` must not enter the approved edition. Restore
the original TradeWave exports, correct the reader-facing method descriptions,
renew affected reviews and finish Dev-only publication. No production,
scheduler, distribution or paid-API fallback is authorized by this continuation.


**SMN editorial refinement, September 17, 2026.** The six current production
subjects (MO, COO, LEN, OMC, JNJ, DJI) are recreated on SMN Dev with Michael's
plain-language editorial rules, concrete takeaways, clearer comparison/risk
captions and useful study invitations. Existing native charts and normalized
TradeWave projection remain intact, alongside business-context visuals. Exact
production-selected studies are retained; comparison responses cannot replace
their cohorts. Subscription writer/reviewer uses Astra xhigh via ChatGPT login;
no paid API fallback or scheduler is enabled. All source IDs contributing to a
context chart reserve its displayed text against their individual word budgets.
`blog/chartkit.py` keeps mobile axis labels within the image with fewer ticks.
No TradeWave mathematics changed. SMN main/live source is
`1d366e70a3e6e01b58212a5a841814e013a21ac2`; the existing .176 recovery vhost serves
`/editions/2026-09-17/`. Primary .180 restoration and production promotion are
separate. See [TW-TASK-0004](tasks/TW-TASK-0004.md) for exact validation, private
audit access and rollback pointers; its dated receipts own environment status.



**SMN cross-agent coordination (September22):** SMN root AGENTS.md and CLAUDE.md both route to docs/AGENT_COORDINATION.md; the daily runbook also links it. Canonical claims, peer discussions and handoffs remain in this repository under the existing work-management protocol. TW-TASK-0006 indexes current assignments and efficiency review; TW-TASK-0005 retains edition history. Model/effort disagreements require independent recorded responses and usage/quality evidence, never silent reversal or fabricated consensus. Pending experiments leave publication running on verified settings. Git records are checked at start/resume, checkpoints and before integration; no automatic peer wakeup is installed. Documentation source: SMN 277ba7ddb45d2148186d52d4d5f3761b8ca9c3e3; live application unchanged.

**SMN resilient publication (September22):** Valid 64-hex SHA256 is compared case-insensitively; changed bytes and malformed hashes fail. Package reviews preflight before directory creation. Only empty unrecorded real package directories are reused; nonempty/staged artifacts remain immutable. The owner authorizes bounded autonomous operational recovery, using successful model receipts and preserving failed evidence. Canonical completion receipts take priority over historical holds. No bypass of TradeWave authority, actual review, Dev guards or source custody. TW-TASK-0005 owns September22 recovery evidence.

**Dev tunnel ordering invariant (September24 outage):** On .176, `/etc/cloudflared/config.yml` serves the SMN and other Dev hostnames. Every named ingress route, including ssh-dev, must precede the final `service: http_status:404` catch-all. Appending a route after it prevents cloudflared startup and produces public530 even when both SMN origins are healthy. Validate a candidate with `cloudflared tunnel --config <candidate> ingress validate` before installation/restart; preserve existing routes. TW-TASK-0005 records the repaired incident and browser proof.

**SMN membership, previews and daily briefing (October 3, TW-TASK-0018).** SMN Dev/main delivered `2b00e6cbc8ae1ce363fb601cf91a9b0ea1ef6d5b` runs from `/opt/smn-worktrees/smn-promotion-links-20261003`, matching the daily pointer. Final active_verified receipt proves effective queue/processor candidate launch despite legacy drop-in precedence, four stable services/zero restarts and unchanged controller settings. All 705 catalog articles use private full bodies/assets and preserved canonical URLs, exact source-opening archive previews, fail-closed reader access and public hero allowlists. Genuine reader/admin WorkOS flows and central SMN authority are active; central application remains `3cc399a0e451fcb45fedf1ee46ab9a3f3170c921`. Free offer active; $10/$60/30-day paid offer draft/test only. Actual Stripe test API/signed endpoint ledger proof passed; Hosted Stripe Sandbox 4242 USD1 payment, actual signed Checkout/subscription/invoice webhooks, invoice-bound paid grant, duplicate-event idempotency and period-end cancellation preserving paid access are proven. Synthetic QA identity only; genuine reader HTTP paid Checkout was not exercised. Precise cleanup preserved all 14 users, both offers, settings and existing membership/grant hashes; Free1 and paid draft2 unchanged. Current ADP preview/copy and exact social/Substack exports approved through real admin UI, HTTPS links/no private body/idempotency live-proven; dispatch disabled. Four genuine afshin-pro/Eleven v4 assets used 1,093 credits; all corrected timed jobs imported. Approved public Oct. 2 daily video/VTT share exact job/hash, decode 1080x1920/44.120816s, no-store and AI narration disclosure. Three archival article pilots remain private/unqualified/pending media approval. QA used exact ASR text, measured timing and sampled frames, not full human listening/lip-sync/likeness review. Oct. 3 public text covers 16 CNBC/NYT RSS headlines only, with four preferred sources unavailable. Source-bound automatic reviewed article-script/media and daily-media/avatar chains, complete avatar compositor and credential-bound tariff ceilings deployed. 93 integrated plus 51 duration-focused Windows/Linux checks passed; ADP attempt 1 rejected before TTS; reviewed retry 2 actual 184-credit/14.106s narration raises settled ledger 1277/5000, current 14.106s clip exact-source/admin approval proven; 14 artifacts/11 source files verified. Prior 655 layout release 16 Windows/Linux tests no skips; final 2b00e6cb only two scoped CSS declarations, actual Dev browser contrast/spacing+approved artifacts verified, no new automated count. Avatar/unattended API generation blocked on new ElevenLabs key/browser permissions and personal reference; no avatar generated. Live posting deferred, staging/production unchanged. [TW-TASK-0018](tasks/TW-TASK-0018.md) owns 65 live product checks at behavioral core 4c3, 52 focused tests, final launch/UI verification and remaining phase acceptance; full scope remains incomplete.

**SMN private editor assets (October 3, TW-BUG-0025).** The dashboard owner-only render path embeds exact retained private raster bytes with canonical/revision/SHA/cache-version validation and legacy draft-v0 provenance, preserving saved HTML and existing authorization/CSP sandbox/no-store. SMN main fix `6f9812d6ad74d9c6d65329c0c3ed91cd95c22bba` is active only for `pub_dashboard` at `/opt/smn-worktrees/smn-editor-assets-20261003/blog`; other services and daily pointer retain 2b00e6c. The original MSFT version 4 draft now decodes all five inventory-matching images without changing draft/revisions/catalog/private source/assets; anonymous owner preview 401/raw chart 404. Exact tests/browser/custody evidence and status are owned by [TW-BUG-0025](bugs/TW-BUG-0025.md).

**SMN selectable script controller and generation dashboard, September26, 2026 (TW-TASK-0009).** SMN main/live Dev `77bf3468809f22a690f4d4543779b6b39f00bd7c` has named Claude and ChatGPT subscription profiles. `smn_daily_control.py` stores the next-edition selection in `/var/lib/tradewave/smn-daily/settings.json`, pins incomplete editions to their saved roles, locks overlapping runs and records `last-run.json`. On primary Dev .180, `/usr/local/bin/smn-daily profile chatgpt|claude` selects the provider; `smn-daily run` follows `/opt/smn-daily/current` into the flask-owned versioned source. ChatGPT uses Astra high / Sol medium / Luna low; Claude retains Opus medium / Sonnet low / Haiku low. Fresh primary-source discovery is the only web-enabled model stage; code validates/captures pages and binds them to research citations. Writing, review and visual checks receive prepared evidence. A single budget counts all stages/retries. The `pub_dashboard.service` drop-in `20-generation.conf` runs from `/opt/smn-daily/current/blog` and sets `SMN_DAILY_STATE_ROOT=/var/lib/tradewave/smn-daily`. Its Generation panel saves only the two subscription profiles; Claude API and OpenAI API are visibly unavailable until adapters exist. Read-only cost views summarize saved CLI receipt tokens and list-price API-equivalent estimates by article, stage and model, with missing usage and separate/unknown overhead explicit; they do not establish subscription cash cost. Narrow cost tables scroll horizontally. Reviewed article previews require final review binding and visual proof and serve only the article and approved assets under sandbox CSP. Source/publication gates, engine authority and Dev-only targets remain unchanged. Claude is selected; its September26 private comparison produced five reviewed previews and held AAPL on an engine sample mismatch without publication. **Server ChatGPT reauthentication and scheduler cutover remain pending**, and the older Windows heartbeat has not been changed. Live deployment evidence and exact run costs belong to TW-TASK-0009.
**Current SMN daily target, September24, 2026.** Primary Dev `.180` serves `/var/www/smn` and Claude's publishing dashboard (TW-TASK-0008). The `.176` nginx vhost proxies the root to `.180`, while retaining its older `/editions/` files before fallback to primary. Daily automation now uses `subscription_primary_publish.py` from local `smn-primary-dev-publish-20260924`, saved ChatGPT Astra xhigh and existing immutable edition roots. Publisher main `2d1d9e5454026a292ff2d31a0503eaf1e0029880` merges into the native catalog, retains dashboard pins, fingerprints installed renderer helpers, locks the catalog and verifies/rolls back without replacing dashboard application code. September24 is live_verified with686 retained articles. Public JSON must be0644; a0600 dashboard-written catalog caused403-to-home redirects and broken native search. Publisher repairs public output permissions; dashboard-writer followup is recorded in TW-TASK-0008. Legacy Cloudflare email-link transformations are reversed only for exact archived HTML verification. Home/search remain noindex. This supersedes the recovery-only target descriptions below; production remains unchanged. See TW-TASK-0005 for completion, preserved rollback attempts and receipts.

**SMN fresh subscription edition, September 21, 2026.** Six same-day production selections are now published to the existing .176 Dev review site through saved ChatGPT subscription Astra xhigh, with fresh primary-source context and unchanged TradeWave mathematics. Normal SMN presentation is restored. Main/live source c2beec6778c89592a8e12d3ac4266d8aea9e0ac0. Root now serves cumulative production wire home with 30 retained articles after the September22 edition and full archive search; see TW-BUG-0011. The existing daily 07:00 America/New_York heartbeat uses the clean local smn-resilience-integrated-20260922 checkout and immutable smn-review-20260921/production-style edition roots. Windows awake/Codex availability required; no paid API fallback or production writes. [TW-TASK-0005](tasks/TW-TASK-0005.md) records the live proof, schedule and private replay evidence.

**SMN engine completion flags, September 21, 2026.** SMN `engine_seasonal.decode_rows` consumes the engine's explicit boolean `completed` marker. A started unfinished window can contain a nonzero price pair; it must not enter completed historical evidence. Older responses without the flag retain their established zero-price future-placeholder convention. Completed flat windows are preserved. No engine mathematics changed. SMN main/live `be2a8103d723c78707c3ee83a03ee61fdc43802b`; [TW-BUG-0010](bugs/TW-BUG-0010.md) owns verification and recovery.

**SMN daily Dev worker, September 19, 2026.** The local Codex heartbeat now coordinates the subscription pipeline at 07:00 America/New_York. Saved ChatGPT authentication runs Astra xhigh; no API fallback. Six exact same-date production subjects and unchanged TradeWave engine responses feed fresh source-backed commissions. Immutable state/receipts, failure holds, editorial and actual visual checks precede Dev-only publication. Windows must remain awake with Codex available. Dev remains the .176 recovery vhost; production and primary .180 are unchanged. Source main/live `ee9e7f4af913519c8649d4e68608fa7cf9bd91da`. Existing approved September17 articles were replayed for deployment verification; the first naturally scheduled fresh edition is still to be observed. [TW-TASK-0005](tasks/TW-TASK-0005.md) owns run history, evidence and recovery.

**Toggles + hiding.**  `showProjection` and `showMaxProjection` persist via
`Common.js:lsGet/lsSet` (localStorage keys `showProjection` /
`showMaxProjection`); both default TRUE. The secondary pill and the secondary
line are HIDDEN when `parseInt(seasonalYears) === maxAvailableYears` (both
lines would be identical) or when the max-years cycle hasn't loaded. Chicken-
and-egg quirk: the secondary FETCH is skipped while `showMaxProjection` is
false (`SeasonalBarChart.js` max-fetch effect returns early), and the "Proj
N-Y" pill requires a non-empty `maxYearsConsolidatedSeasonalData` - so from a
cold start with the toggle saved OFF, the pill never renders and the ONLY
first-enable path is the DesktopLayout settings checkbox (once on, data loads
and the pill appears; toggling off does not clear the data, so the pill then
persists for the session). Pills are
desktop-only (`!rdd.isMobile`); the DesktopLayout settings panel exposes
matching checkboxes with the same "N-Y" suffix. Cookies were deliberately
rejected for these toggles - the codebase standardizes on `lsGet/lsSet` for
all chart-view preferences.

**PE cycle mode hides the projection BY DESIGN (data side-effect, not an explicit
gate).** Selecting a PE phase in the Mode selectbox other than the current year's
phase bumps `startDate` to the NEXT calendar year matching that phase - a future
year - via `bumpStartDateYearToPE` (`SeasonalBarChart.js:1029`, anchored to
`getTodayDate()`; e.g. PE+3 in 2026 -> 2027), clears `consolidatedSeasonalData`,
and refetches PE-filtered (`pe3-10` style years param). The returned slice no
longer overlaps today, so the `< 5`-points guard (`SeasonalBarChart.js:~599`)
keeps `consolidatedSeasonalData` empty -> the "Proj" pill is not rendered
(`StockLineChart.js:~847` requires a non-empty cycle) and the projection dataset
is not built (`LineChart.js:~682`, `projCount` stays 0). The current year's OWN
phase (PE+2 in 2026) does NOT bump the date, so the projection still draws there.
Rationale: a forward projection must anchor at the last close on the current
price chart; a future-year window has no current price to anchor to. Tara's KB +
prompt document this (see 7C).

**FIXED 2026-07-05: projections used to vanish once the loaded pattern's trade
BEGAN.** Diagnosis (browser-repro'd via `?o=` deep link): (1) `ChartData4`
(appserver.py:2097-2114, :2162) marks the trade active as soon as
`entry_date < last close in the CSV` and then computes a REAL in-progress pct for
the current-year bar (`d1 = last close`); the `'0,0,0'` placeholder row
(appserver.py:2231) exists ONLY while the trade hasn't started in data terms.
(2) `StockLineChart.js` sets `showCurrentLineChart=true` ONLY when the LAST bar
has `pct === '0,0,0'` and its year is the viewed year - otherwise the price chart
mounts the TRADE view (which for an active trade ends at the same last close, so
it LOOKED like the current chart minus the projections). (3) Every projection
element required `showCurrentLineChart`, and the "Current" button only resets
`lineChartYear`, so once one close landed after the entry date the projections
were unreachable for the pattern's whole life (weekends/holidays/EOD-lag made it
look like "works for a few days" after entry). THE FIX (option A):
`StockLineChart.js` computes `projectionCapable = showCurrentLineChart ||
(tradeActive && lastSeasonalBar.year === lineChartYear)`, gates both Proj pills
on it, and passes it to `LineChart`, whose `buildSeasonalProjection` entry gate
now keys on it (weekly point-spacing stays keyed on `showCurrentLineChart`
because weekly aggregation only applies to the current chart). Historical year
views and COMPLETED trades stay projection-free by design (their last point is
in the past - no anchor). D/W, E, and chart-range buttons remain
current-chart-only. Verified per-scenario in a real browser: fresh entry
unchanged, 20-days-in active trade now shows both pills + both dashed lines on
the trade view, completed trade shows none. Tara's KB WHY-paragraph +
`chatbot.py` missing-projection rule now cover the past-year-view and
completed-trade cases.

(Source: `web-react/src/components/{App.js, SeasonalBarChart.js, DesktopLayout.js,
StockLineChart.js, LineChart.js}`, `Common.js:maxYearsCap|lsGet|lsSet`,
appserver.py:2594 `getHistory2` / :2839 `consolidated_seasonal_chart2` / :2644
`StockMetaData`.)

### 7.2 Mobile layout routing (`MobileLayoutP`/`MobileLayoutL` vs `DesktopLayout`)
Device+orientation picks one of three layout components at `App.js:2907-2938` (`rdd` =
react-device-detect): `!rdd.isMobile` -> `DesktopLayout`; `rdd.isTablet && browserH<browserW`
(tablet-landscape) -> **also `DesktopLayout`** (the literal desktop tree - it branches on
device exactly once, `DesktopLayout.js:177`, a container-height swap only, nothing else -
so tablet-landscape collaterally hits every child component's own `!rdd.isMobile` gates
too, e.g. all of StockLineChart's chart-chrome gates below); `!rdd.isTablet &&
browserH<browserW` (phone-landscape) -> `MobileLayoutL`; `browserH>browserW` (phone-portrait
+ tablet-portrait) -> `MobileLayoutP`. Rotating the device unmounts/remounts a different
component at the same tree position (not a resize of one component), so device-scoped
`useEffect`s re-run fresh on rotation.

**Phone rotation audit, September 15, 2026, frontend `fce41885`:** the caught
`MobileLayoutL` reset-effect/Swiper `this.params.speed` failure and lifecycle
hypothesis are tracked in [TW-BUG-0001](bugs/TW-BUG-0001.md). That record owns
current status, rotation/retry acceptance checks and Chromium-versus-Safari limits.
Truthiness of the parent-held Swiper object does not establish instance liveness.
Fixed 2026-09-15 (main `99bce08d`): swiper/react `destroy(true, false)` deletes the
instance's params, and App still hands that destroyed object to the next layout until
its own Swiper registers. INVARIANT: a layout calls into `props.swiper` only through
`liveSwiper` (`swiperInstance.js`); `MobileLayoutL`'s first-page effect depends on
`props.swiper` so it applies once the new Swiper registers. `DesktopLayout` uses its own
`swiperRef`.

**Phone layout contract (2026-12-05, branch `fix/phone-layout`; not yet on dev).** Phone-only
CSS hangs off classes on `<html>`: `tw-phone`, `tw-phone-portrait`, `tw-phone-landscape`.
`App.js` sets them in a layout effect from `rdd.isMobile && !rdd.isTablet` and the SAME
`browserH`/`browserW` state the layouts use, so a stylesheet can never disagree with the
layout React picked. INVARIANTS: (1) never gate phone CSS on a CSS orientation or width
query alone (it flips while the on-screen keyboard is open, and a narrow desktop window
would match); (2) the classes are never set on desktop or tablets, so every rule under
them is desktop-safe by construction; (3) on phones every typed field and `<select>` is
16px (`styles/PhoneTouch.css`; iOS Safari zooms the page on focus below 16px) - a new
phone input must not undercut it; (4) phone toolbars and table strips are left-anchored and
may wrap (`styles/OppTable.css`, `styles/SeasonalBarChart.css` phone blocks); they take the
height their controls need and the chart / table takes the rest via flex, so never give a
phone strip a fixed percentage height again (that is what pushed controls off the LEFT
edge). `SelectBox` marks main-screen selects `tw-phone-select` (content-sized, compact
arrow); dialog selects keep their box. Phone behaviours: the start date is a native date
picker (`TextBox name="date"`, value stays YYYY-MM-DD, applied 700 ms after the last change
or on blur); a tap on a bar shows that year's bar value with a "Price Chart" button instead
of jumping (`.phone-bar-readout`); Tippy tooltips are press-and-hold
(`tippy.setDefaultProps({ touch: ['hold', 500] })`, safe because no Tippy in `src` is
click-triggered or controlled); the footer back handler is on the arrow button only
(`.opp-footer-back`); the floating Getting Started video button renders for portrait tablets
only. Guards: `phoneLayout.test.js`.

**Phone landscape = phone portrait with the table as page 1 (2026-12-05, branch
`fix/phone-landscape`; not yet on dev).** In `MobileLayoutP`, `OppTable` is docked below
the chart carousel. A sideways phone has no room for that, so in `MobileLayoutL` the table
is the FIRST carousel page (`opp_table`) and the portrait pages follow in the portrait
order. Contract in `bottomSlides.js`: `LANDSCAPE_SLIDES` = `['opp_table', ...MOBILE_SLIDES]`
(derived, so the two cannot drift), and `LANDSCAPE_LEGACY_SLIDES` = the pre-reorder raw
index order (0 table, 1 bar, 2 price, 3 stats, 4 cumulative, 5 trend). INVARIANT: shared
chart components still call `chartTo(n)` with those numbers on a landscape phone
(`SeasonalBarChart` 0/2/5, `OppTable`/`ReportsDashboard` 1, `StockLineChart` 1,
`SeasonalChart`/`GenericLineChart` 0); `MobileLayoutL.chartTo`
resolves every destination through `resolveLandscapeSlideIndex`, never a raw index. One
34px bar (`.l-title-bar`, a CSS size container: it drops the page name, then the company,
then the summary as ITS width shrinks) carries the company, the pattern summary, `PhonePageIndicator`,
the watchlist button and the Tara launcher - portrait spreads those over a title bar and a
strip under the chart, which a 320-430px-tall screen cannot afford. Landscape keeps the bar
chart's own controls in its top bar (no title-bar triangle / controls host); the desktop
"Analysis" and "Months & Qtrs" menus are hidden there (`displayElement[11]`). Every "?"
opens `PhoneChartHelp` with `landscape` wording (`PHONE_HELP_LANDSCAPE` overrides, plus an
`opp_table` entry). Page rules: nothing loaded -> the table; a row tap
(`OppTable` `onOpportunityRowTap`, fired even for the row already loaded) or a new pattern
arriving while the table is on screen -> the bar chart; a pattern change on any chart page
stays on that page (the old effect threw every change back to the bar chart). The site
header (`#main-header`) hides itself only at <=768px, so wider phones on their side kept
it and the page scrolled by its height; `html.tw-phone-landscape` now hides it
(`styles/PhoneTouch.css`). **Rotation keeps the page:** GOTCHA - on a real phone a rotation is a full page
RELOAD, not only a layout swap: `App.js` `refreshPage` reloads on `orientationchange`
(legacy, kept; the pattern comes back from the `?o=` URL a moment after the first
render). That reload, not the Swiper remount, is why a rotation always landed on page 1.
`phonePageMemory.js` (owned by `App.js`, wrapped around `setSwiper`) records the
`data-phone-slide` name of the page on screen, hands it across the reload in
sessionStorage (`tw_phone_page_rotation`, one-shot, ignored after 60s) and, when the
other layout's Swiper registers, slides it to the page with the same name; `setSwiper`
returns true when it did, and `MobileLayoutL` then skips its own first-page default. It
also keeps the user on the same PAGE when the AI Scores page comes or goes (the market
arrives after the first render and renumbers the later pages), and it alone does: a layout
must NOT re-seat its carousel on that change (MobileLayoutL did, with a stale page, and
AI Scores came back as the bar chart after a rotation). INVARIANT: every phone
carousel slide carries `data-phone-slide`; a carousel with no named slides (desktop /
landscape tablet) is ignored and the remembered page is kept. Test rotation with CDP
`Emulation.setDeviceMetricsOverride` or Puppeteer `setViewport`: both fire
`orientationchange`, so both reload.
**Tara in landscape:** the same `<Chatbot compact>` in a right-hand side panel
(`.tara-phone-sheet.tara-phone-sheet--side`, launcher `.tara-phone-launcher` in the bar),
with `sidePanel` so her confirmations do not say "above"/"under", `chatbotScreenContext`
names the page through the landscape list (the table page is sent as `unknown`), and
"Show the table" also slides to the table page. While she is open the bar and the carousel
take the width left of her panel (`.app-container-l--tara`, `--l-tara-w`), so the chart is
whole: `MobileLayoutL` then calls `swiper.update()`, dispatches a window `resize` (Chart.js
and the trend overlay follow) and bumps `phoneFitKey`, which every self-fitting line
(`useFitLevel`: the trend stats strip) carries in its key. INVARIANT: a phone line fitted
with `useFitLevel` must include `props.phoneFitKey` in its key, or it will not re-measure
when its room changes without the screen changing. **Sideways wording on the server:** the
client sends `screen_context.phone_layout` (`portrait` | `landscape`, closed list in
`normalize_screen_context`); `tara_phone_surface` adds `PHONE_LANDSCAPE_RULES` to the prompt
and rewords upright-only phrases in every finished reply (`landscape_words`: "the chart
above" -> "the chart", the table hints, the down triangle). **Guides on phones:** the app
never auto-opens a guide window in a `compact` Chatbot (it covered the answer); the server
rewrites "I just opened the X guide" to "X guide: [open guide]" and the link opens it on a
tap (`PHONE_GUIDE_RULES`). **Tara across the rotation reload:** `taraRotationHandoff.js`
writes the open flag and the conversation (messages, API history, cards; newest 40, 150 KB
cap) to sessionStorage key `tw_tara_rotation` in `refreshPage`, and `App.js` reads it once
at start-up: same signed-in user only, ignored after 60s, removed on read and on logout.
The phone Chatbot takes it on its first mount and, for 20s, does not treat the pattern
coming back from the URL as "the user picked another chart" (that would wipe it).
`tools/ui_capture` `phoneSlide` / `phoneHelp` / `tara` work on a
`"... landscape"` device. Guards: `MobileLayoutL.test.js`, `phonePageMemory.test.js`,
`bottomSlides.test.js`.
`InfoPopupHelpMobileP.js`/`InfoPopupHelpMobileL.js` (per-slide mobile coach-mark
overlays) are DEAD CODE - `MobileLayoutP` imports one but never renders it, and
`MobileLayoutL` no longer imports the other; no other reference anywhere in `src`. **Tara on phones (2026-12-04, branch `feat/tara-mobile`):** `<Chatbot/>` mounts in
`DesktopLayout.js` AND in `MobileLayoutP.js` (phone + tablet portrait). Tablet-landscape
routes to DesktopLayout. Phone LANDSCAPE (`MobileLayoutL`) has Tara as a side panel (see
above); a home-page `?ask=` opens it there too. Portrait design: a gold
chat button in the opp-table footer, beside the back arrow (the same slot as the desktop
Tara icon; `.tara-phone-launcher`, OppTable.js). It sets App state `taraSheetOpen`
(separate from `showChatbot`, so a phone never opens Tara on load or overwrites the
desktop panel choice). The sheet (`.tara-phone-sheet`) covers ONLY the opp-table area;
the chart carousel stays visible above it. OppTable stays mounted under the sheet (an
unmount would re-run its first-row auto-load and move the chart). Chatbot stays mounted
after the first open (chat history survives closing). `Chatbot compact` = phone px fonts
(input 16px: smaller makes iOS zoom), short placeholder, sends
`screen_context.device='phone'` (allowlisted in `normalize_screen_context`).
While the sheet is open, the LessonBox bulb, the Getting Started video button and the
trial days pill are hidden. The full KB platform-tagging audit
(`docs/TARA_MOBILE_PLAN.md` step 4) is NOT done; the phone surface below is the guard.

**Tara and the user's portfolios (2026-12-05, TW-TASK-0041, branch `feat/tara-portfolios`).**
Owner-approved "option A": Tara READS the saved lists and offers an ADD card; she never
deletes, moves, renames or creates. No model call is made for these turns and the stored
records are never put in a prompt; the plain-text answer does stay in the chat history the
app sends with later turns (the user's own data), so a later model turn can read what Tara
printed. An account id of `0` (not signed in) or level `0` (not registered) has no
portfolio access at all (`portfolio_access.has_access`).
- *Where.* `appserver/appserver/portfolio_access.py` is the shared read layer (pure
  functions over the app's existing redis db2 keys `user_portfolios_<userid>` and
  `user_reports_<userid>`; identity = symbol + date + days_hold + the app's `years`
  string, "10" or "pe2-10"; holdings records are skipped). It is written for reuse by the
  MCP/API portfolio tools (MCP-01). `tara_portfolios.py` holds the Tara logic;
  `chatbot.py` wires it (`_portfolio_turn`, route `POST /chatbot/portfolio_add`,
  `_PORTFOLIO_REDIS` = localhost db2, the same store as `appserver.redis_client2`).
  NO new storage key or record field: Tara only reads those two keys.
- *Route.* In `chat()`, right after the `row_load` block and before any model call,
  `tara_portfolios.classify` takes ONLY an explicit request: overview ("what lists do I
  have?"), contents ("what's in my Swing list?"), when ("which of my saved patterns
  start this week?", also today/tomorrow/next week/this month/next N days, ending, active),
  contains ("is AAPL Dec 1 in any of my lists?", "is this saved?"), add ("save this",
  "add this to my Swing list", "add the second one to Swing"), manage (delete/move/
  rename/create -> a pointer to the Portfolio Manager, nothing changed). Precision over
  recall: advice-shaped and how-to questions, watchlists/holdings/notes/reminders, a
  message that merely mentions a portfolio, and read questions over 14 words return None
  and go to the normal chat path. Three rules from the 2026-12-05 review, each with
  must-fall-through tests: (1) a WHEN question is read before "is this saved?", and
  this/that followed by week/month/year is a time, never the loaded pattern; (2) a read
  verb counts only when bound to the list phrase ("show my lists", "what's in my X
  list") or to the saving ("what have I saved"), "my list of <noun>" is not a list, and
  "I saved ..." is a topic only when a pattern noun or ticker is what was saved (so
  "I have saved up $5k, what looks good?" goes to the model); (3) a list name is only the
  words directly between my/the and list/portfolio, with no function word in it. A list name counts only when it is one of the user's
  own; an unknown name ("my Momentum list") is answered with the real names. The KB
  section "Tara and the User's Saved Lists (Portfolios)" tells the model path what to say
  (never state list contents, never say something was saved).
- *Reads.* Rendered in code from the stored records, sorted open/upcoming first; 10 rows
  on desktop, 5 on a phone. "Starts this week" matches the SAVED start date (a saved
  pattern is a dated window, like the Portfolio Manager shows it), Monday to Sunday of
  the New York date. Each rendered line is registered with
  `tara_gateway._remember_setup_rows`, so the phone lays it out as a tappable row and a
  tap loads it through the existing `row_load` path. Reads show every stored symbol
  (up to 32 characters, `_` allowed: NIFTY indices are 17, some crypto pairs 28); a
  symbol outside the 15-character ViewSpec form is shown as text, is not a tap target and
  is `null` in `listed_rows`.
- *"This" and "the second one".* "This/it" = the pattern on the chart (the cleaned
  `wave_viewer`: market, symbol, start date, days, years, cycle; all required). "The
  second one / #2 / the last one / SYMBOL" = a row of the last list Tara showed: every
  answer that shows engine rows now returns `listed_rows` (exact setups in display order,
  from the registered lines or, for a format-A screen, the `screen:N` setups
  `tara_research._screen_parts` registers); `Chatbot.js` keeps the latest and sends it
  back as `listed_rows` with `current_portfolio` (the list the + icon would use). A new
  list replaces the remembered one, an Add card keeps it, any other answer clears it
  (`nextTaraListedRows`).
  Both are hints from the browser: each row is re-validated (`_clean_row_load`) and the
  pattern is verified by the engine and shown on the card before anything can be saved.
  A symbol that is neither loaded nor listed gets "load it first", never a guess.
- *Which list.* Named list -> that list. None named -> the CURRENT list, like the + icon
  and the Remind me bell; an `&` auto-trading or unknown current list falls back to id 0
  ("main"). Tara does not add to `&` lists.
- *Before a card is made* (`tara_portfolios.gate` + `engine_values`): plan market
  (`_plan_scope`), date lock (`_date_lock_rejects_view`), duplicate (in the target list;
  or in ANY list when none was named, the bell's rule; a named second list gets a card
  with "Also saved in X."), the plan's saved-pattern cap
  (`config.num_opp_reports_allowed_by_level`, counted like `get_num_reports`), then a
  loopback `ChartData4` as the signed-in user. The engine's `request` echo must equal the
  asked pattern (a plan clamp of date or lookback means no card), and the record's
  `direction` and `sharpe_ratio` are the engine's `Trade Dir` / `Sharpe Ratio`, never the
  browser's or the model's.
- *The card.* The chat answer carries `portfolio_confirm` = `{token, title, lines,
  expires_at}`. `token` is an HS256 JWT under a purpose-derived key
  (HMAC-SHA256(SECRET_KEY, "tara-portfolio-add:v1")), audience `tara-portfolio-add`,
  issuer `tw2-tara`, 15 minutes, with `sub` (user), `turn`, `jti`, the exact `spec`,
  `pid` (list id), `dir`, `sr`. `TaraPortfolioConfirm.js` draws the card from that field
  only, as text; a suggestion-free answer sits under it.
- *The tap.* Add posts `{token: <session>, confirm}` to `/chatbot/portfolio_add`
  (`check_for_token`, the blueprint's 30/minute limit). The body carries no pattern
  fields. The server verifies the confirm (signature, audience, expiry, `sub` == the
  verified session user), re-reads the lists (the list id must still exist; its CURRENT
  name is used), runs the same gate again, claims the `jti` once
  (`_claim_action_result`, the existing `tara:action-result:*` keys; released on a failed
  save), and saves with a loopback `POST /dr_report_publish/...` as that user: the same
  request the + icon sends, so the record, slug, report render, quotas and activity log
  are the app's own. It then reads the record back before it says "Added". The answer is
  plain text; `saved:true` only for a new record. Each tap writes one
  `tara_portfolio_add` line to the action audit log (the card's `turn` id, no token).
  "Nothing was saved" is said ONLY when known: refused before the route was called, the
  request never left (`NOT_SENT`), or the route/limiter refused before its write (the
  three limit answers, any 4xx); only then is the one-time id released for a retry. After
  no answer, a 5xx or an unreadable 200 the lists are read again: record there -> "Added";
  a NEW copy in another list (the route files under id 0 when the list was renamed
  mid-save) -> "Saved ..., but in <list>" (`saved_elsewhere`); otherwise "I could not
  confirm the save" (`unconfirmed`) and the id stays spent. Cancel posts
  `{confirm, cancel:true}` and spends the id, so a cancelled card cannot be used later.
- *Not done / limits.* No delete, move, rename, create. A list whose name contains `/`
  cannot be saved to from chat (the publish route takes the name as a path segment).
  With a trim year (`cut_off_year`) on the chart the saved Sharpe is the engine's value
  for the untrimmed pattern. Compare/pick answers that register no rows have no "second
  one". Tests: `tests/test_tara_portfolios.py`, `taraPortfolioConfirm.test.js`,
  `Chatbot.portfolio.test.js`.

**Tara phone surface (2026-12-05, branch `feat/tara-phone`).** Owner rule: the phone answer
is phone specific and Tara controls the Wave Viewer there as on desktop. Desktop requests
and answers are unchanged (desktop sends no `surface`, no phone fields).
- *Flag.* The phone sheet posts `surface:"phone"` plus `screen_context.device='phone'`;
  `tara_phone_surface.surface_of` accepts either, `chat()` stores it on `g.tara_surface`.
  Everything phone-specific on the server lives in `appserver/appserver/tara_phone_surface.py`.
- *Screen snapshot.* On a phone `props.swiper` is the phone carousel, so
  `chatbotScreenContext.js` sends `phone_page` (a `MOBILE_SLIDES` name; server allowlist
  `tara_answer_planner.PHONE_PAGES`, a test pins the two lists equal), maps it to
  `active_bottom_slide` where a desktop panel exists (else `unknown`), sends
  `opportunity_table_visible:false` (the sheet covers the table) and
  `ai_scores_available` from the layout's `hasAIScores`. Before this the phone index was
  read as a desktop panel (Pattern Stats reported as the price chart).
  Desktop (2026-12-05, `fix/tara-phone-best`): it now sends `ai_scores_available:true`
  when its carousel has the AI Scores panel (same `hasAIScores` that renders the slide;
  the key is omitted otherwise, so other markets send the snapshot they always did), and
  names the live index through the four-panel contract. Before that no client sent the
  flag, so "show AI Scores" always answered "not available in this view", and on scored
  markets AI Scores was reported as price_chart and the Price Chart as trend_chart.
- *Prompt.* `PHONE_RULES` (per-turn, uncached; the cached prefix stays byte-identical) gives
  the real layout: pages in swipe order, the down triangle in the top bar for
  date/ticker/days/years/cycle/Ask a Question, the table under the sheet, phone words only,
  what is desktop-only (Analysis menu, hover tooltips, range buttons, daily/weekly,
  earnings markers, projection lines, draw level), at most 3 short lines, no tables, and
  the page showing now. `PHONE_FINAL_CHECK` repeats the core as the LAST prompt line
  (a live probe showed the model otherwise keeps the KB's desktop words).
  INVARIANT (P0 2026-12-05): the phone rules change WORDING only. They say "ANSWER
  FIRST" and that a phone is never a reason to call update_view or move the page. The
  first version said "YOU STILL DRIVE" and listed the pages, and the model answered
  "what's best today?" by trying to load the pick and show Pattern Stats.
- *Engine replies.* `_finalize_chat_response` runs `phone_surface_reply` for phone turns:
  click -> tap, left panel -> the table below the chart, and one "The Analysis menu is on
  the desktop app." note. Format-A parts are reworded and RENDERED AGAIN so parts and HTML
  still match (the format-A contract). It never touches a number. `show_tooltips` is
  stripped from phone actions (hover does not exist); a tooltip-only turn gets
  `phone_tooltip_reply`. "What am I looking at?" has a phone branch
  (`_phone_screen_overview`): the one page on screen + swipe + table hint.
- *Chart pages.* The four shared panels keep the signed `bottom_slide` action; the phone
  maps them in `bottomSlides.js` `TARA_PANEL_TO_MOBILE_SLIDE` (trend_chart ->
  seasonal_chart, wave_stats -> trade_detail, ai_scores, price_chart) through the hook
  `taraPhonePanel.js`, which retries when the carousel or the AI page appears, moves once
  per turn, and never replays a finished request. The two phone-only pages (bar chart,
  Cumulative Return) have no panel name: a bare "show the bar chart" returns the unsigned
  response key `phone_page` (like `open_study`; it changes no analysis input) and
  `Chatbot.js` calls `chartTo(page)`. A page move never opens a help popup.
- *The tool loop ends with the answer (both surfaces, `tara_gateway.run_chat_with_tools`).*
  When the rounds run out with no text, one closing request (tools off) is made if no
  action is queued OR a read tool returned data and no queued action loads a symbol. A
  queued panel/knob/market move therefore never stands in for an answer;
  `_describe_view_actions` ("Showing Pattern Stats.") is only the floor for a pure view
  command. A symbol load keeps its evidence-card announcement. A panel-only action left
  behind by a refused symbol load is dropped when the user asked for no view change
  (`_drop_orphan_panel_actions`), so the user's chart is not turned to a panel under an
  answer about another symbol. update_view refusals now name the cause: a `direction`
  that restates the grounding card is dropped (direction is determined, never set), any
  other `direction` or unknown field is refused by name instead of "ungrounded".
  `is_direction_flip_request` ignores a duration/lookback change with no direction word
  ("change it to 45 days" used to get the long-versus-short what-if).
- *Phone lists: short rows, one tap to load, cards that fit (2026-12-05, `feat/tara-phone-polish`).*
  `tara_gateway._register_rendered_list` keeps each engine row's exact setup for the
  request (`flask.g.tara_setup_rows["rows"]`, keyed by the rendered line; read-tool cards
  go to `["cards"]`; built by `setup_row_data` from the same card fields as
  `_scan_row_line`). For a PHONE turn `_finalize_chat_response` calls
  `tara_phone_surface.phone_list_reply`: a line that is EXACTLY an engine row becomes a
  two-line `.tara-row` (symbol, direction, date range; record, average, Sharpe; market as
  a caption) with the setup in `data-*` attributes and a `data-prompt`; the model's
  "Want me to pull one up?" is replaced by "Tap a row to load it on the chart above.";
  `phone_no_action_cleanup` removes "tap the chart / once it loads" in a turn with no
  action. Desktop rows are unchanged. Suggestions become `Load #1` (carries `row`),
  `Compare top N`, and the other side, with `suggestions_exact:true` so the app does not
  put "Study <loaded symbol>" in front; a pick/compare answer gets `Load SYM` cards.
  THE TAP IS NEVER A CLIENT-SIDE LOAD: `Chatbot.js` sends the row back as `row_load`
  (validated shape in `taraListRows.js`) with the prompt as the message. `chat()`
  validates it (`_clean_row_load`), checks plan market + date lock, and
  `_exact_setup_study` runs `build_window_study_command` with the security PINNED
  (symbol and market) and the prompt from `tara_research.exact_setup_prompt`; the load is
  accepted only when the study's own spec is the tapped setup, then goes out as the
  normal signed `set_view`. Works on desktop too (same route). A table-based scan names
  no lookback, so the row's completed-year count is used. Format-A screen rows carry an
  optional `prompt` (`screen_load_prompt`) and are tappable in `TaraFormatA.js` on both
  surfaces. Not done: compare rows from the research route stay long text and get no
  `Load SYM` card (that route registers no cards).
- *Answer HTML.* Tara's reply HTML is rendered through `taraHtmlSanitizer.js`
  (`sanitizeBotHtml`, 2026-12-05), an allowlist that REBUILDS every tag: b/br/i/a/span/div/
  small keep class, title, role, lang, dir, data-*, aria-* (links also href/target/rel);
  table/thead/tbody/tr/th/td keep only a plain class and numeric colspan/rowspan; every
  other tag is dropped and any stray `<` is escaped. A new tag or attribute the server
  wants to send (it sent `<table>` for month rankings and the client stripped it into one
  run-on string) must be added there, with a case in `taraHtmlSanitizer.test.js`.
- *Date lock = the engine's rule (2026-12-05, `fix/tara-p2`).* Tara's
  `tara_gateway._date_lock_rejects_view` calls `opportunity_table_target.locked_chart_start_date`,
  the same function ChartData4 uses, so a date-locked (Explorer) plan may load every date
  today's opportunity table shows (Sat/Sun/Mon on a weekend, the holiday window). It used to
  compare with today only and told free users to upgrade for weekend rows. A phone list
  row the plan cannot load (market or date lock) is shown but is not a button.
  Chat history and the action audit use `taraPlainText.botHtmlToPlainText` (block ends
  become line breaks, cell and row-part ends a space); stripping tags alone glued list
  numbers together ("Sharpe 4.312. FTS-PK"). List rows answer Enter and Space.
- *Carousel follows the chat.* After an accepted action the phone swipes to the bar chart
  only when the action redraws it (symbol, date, days, years, cycle, MFE/MAE;
  `taraActionsRedrawBarChart`), also after a cycle button. A market, list or tooltip
  action leaves the page alone; its confirmation says the table is under the chat and
  carries a "Show the table" button that closes the sheet. Phone confirmations say "is on
  the chart above" (`taraActionConfirmation`). Suggestion cards are one sideways-scrolling
  row on the phone.
- Tablet portrait also uses this layout and surface, but its down triangle is in the bar
  chart bar, not the title bar.

**Phone-portrait opportunity columns live in ONE place (2026-08-16):**
`opportunityAIScores.js:MOBILE_OPPORTUNITY_COLUMNS` - `symbol, date, daysOut, lOrS,
avg_profit, sharpe_ratio, price` (Ticker / Date / Days / DIR / AvgP / SR / Price). It is
MEMBERSHIP only; render order still follows `columnOrder`, which keeps Price last. The
`37b53ab1` refactor moved column selection out of `TableBox.js` into
`opportunityAIScores.js` and retyped this set down to 3 columns (`symbol, daysOut,
sharpe_ratio`) while leaving the correct 7-item `MOBILE_COLS` behind as dead code in
`TableBox.js` - phones showed only Ticker/Days/SR from 2026-08-06 until 2026-08-16.
Per-column phone widths live beside it in `MOBILE_COLUMN_MIN_WIDTH`; the 7 core columns
total 336px and fit a ~390px viewport, and opting AI columns in via Settings
deliberately exceeds that so the table scrolls horizontally rather than dropping core
columns.

**Phone portrait ALWAYS uses short dates (MM-DD).** `resolveOpportunityShortDates()` ORs
the persisted `tw_short_dates` preference with phone-portrait; `OppTable` resolves it
once and passes the result to `TableBox`, so the date cells and the controls-row year
label (`OppTable.js`, shown once beside the month/day pickers) can never disagree. The
preference itself is never mutated. Rationale: the full `YYYY-MM-DD` does not fit beside
six other columns, and the "Short Dates" checkbox lives ONLY in `DesktopLayout`'s
settings panel - which never mounts on a phone (§7.2 routing), so a phone user cannot
reach the toggle at all. `isPhonePortrait(rdd, height, width)` in
`opportunityAIScores.js` is the single definition of phone-portrait for the table;
`TableBox` and `OppTable` both call it rather than re-deriving the orientation test,
which is exactly how the mobile column set and the column selector drifted apart in
`37b53ab1`.

Full mobile feature-parity audit (Opp/TableBox/chart/TradeDetail/InfoPopup/onboarding/
conversion/portfolio/trading-dialog components, 27 ranked defects incl. the AI-column gap
above): memory `project_mobile_parity_audit_2026_07`.

**Getting Started video onboarding is the active first-run experience (2026-08-25).**
The complete seven-day lesson implementation remains in the repository, but
`onboarding.js:LEGACY_SEVEN_DAY_LESSONS_ENABLED` keeps its auto-enrollment, LessonBox,
toolbar bulb, callouts, and Tara-tip suppression dormant. Every signed-in customer sees
the Getting Started video automatically once per browser and account under the versioned,
user-scoped localStorage key `tw_getting_started_video_seen_v2`. Version 2 reset the
first-run view for the corrected, redesigned onboarding panel on 2026-08-25. Closing by
any route records the view and unmounts the iframe, which also stops playback. The
`MdOndemandVideo` screen-and-play icon appears in the desktop toolbar, mobile button, and panel
header. Each icon reopens the video without changing the saved state. `App.js` owns the modal
state; subscription welcome hands off
through `tw-getting-started-video-open`. The player uses the privacy-enhanced
`youtube-nocookie.com` embed without autoplay, and nginx allows that origin only in
`frame-src`. The embed requests captions off, but the external player can still honor a
viewer's saved caption preference; only a TradeWave-hosted video can guarantee captions
stay off. Increment the key version only when every customer should automatically see a
replacement onboarding video.

### 7.3 "Remind me" bell (one-click Google Calendar reminders; stateful pill)
Shipped 2026-07-04 as "Notify me" (auto-created a dedicated "Notifications" portfolio);
reworked + renamed 2026-07-08 (owner decisions: stateful BUTTON not a toggle switch -
an OFF would need Google-side deletion we can't do honestly; save to the CURRENT
portfolio like the Plus icon, dedicated portfolio dropped; pill must be TRUTHFUL -
"Reminder set" only when Google events were actually created, not merely saved).

- **UI**: `SeasonalBarChart.js` toolbar (state/handler ~1650-1870, render next to the
  Plus icon). Desktop pill (`.tw-notify-btn`, brand purple; `--set` = tinted-outline
  "✓ Reminder set" variant - white text on purple tint, green ✓; owner feedback
  2026-07-08: status must read at a glance, not whisper - `App.css`), icon-only
  under 1120px right-panel width; mobile = outline white bell (unset) vs filled
  GREEN bell (set). CSS classes and the
  `tw_notifybell_seen` localStorage pulse key keep the legacy `notify` prefix (stable
  IDs). Shared Google machinery (GIS loader, event-dict builder, insert, token flow):
  `googleCalendarEvents.js` - one OAuth client for all envs; also used by the AddGC
  dialog so content can't drift.
- **State**: appserver `GET /dr_report_exists/<symbol>/<date>/<days_hold>/<years>`
  (token-authed) - is this exact pattern saved in ANY portfolio (pattern-scoped ON
  PURPOSE; the publish dedup `check_for_duplicates` is portfolio-scoped, so a
  re-publish from another portfolio would duplicate the record AND burn lifetime
  quota) + `gc_events` (were Google events created) + found portfolio name + slug +
  publishDate (lets the client rebuild event dicts without re-publishing). React
  re-checks on pattern-identity change and on `numReportsCreated` (mutated by every
  save/delete path, so it doubles as the portfolio-changed signal) + `addGCVisible`.
- **gc_events stamp**: `POST /dr_report_mark_gc_events/<same identity>` sets
  `gc_events_created` (ISO UTC) on ALL identity-matching `user_reports_{userid}`
  records. Fired fire-and-forget after a successful insert by BOTH clients (bell +
  AddGC dialog). Absent key = never created (all pre-2026-07-08 records). Never
  cleared - Google-side deletions are invisible to us. This is the ONE schema
  addition to the user_reports record.
- **Click flow**: saved+gc_events -> "Reminder Set" details dialog (JSX card
  layout inside InfoPopup's info-box, which renders contentText bare so it takes
  elements; Re-create button + an "Edit reminder settings" LINK that opens the
  SAME AddGC dialog as the Portfolio Manager path, pre-filled, dims = manager's
  formula; a `forceGC` flag on googleCalendarDict makes all 3 layouts route to
  AddGC even when an '&' autotrade portfolio is the current selection);
  saved w/o gc_events (Plus-icon save or abandoned popup) -> straight to
  the Google token flow against the existing record, NO re-save; unsaved -> publish
  to `props.selectedPortfolio` (`'&'` autotrade portfolios and empty fall back to
  'main') then token flow. Popup-blocker: GIS preloaded on mount; at most one API
  call before `requestAccessToken` (fits the ~5s transient-activation window);
  dialog Retry/Re-create buttons are fresh gestures. Async guards: request-counter
  ref on the exists check; pattern-identity `key` guards the post-OAuth state flip
  (popups are slow, user may have switched patterns).
- Button copy referenced by name in `onboardingLessons.js` (Days 6-7) and
  `docs/ONBOARDING_LESSONS_LOCKED.md` - renamed to "Remind me" everywhere 2026-07-08.

### 7.4 UI Screenshot Capture Pipeline (dev-only; built + verified 2026-07-09)

Automated pixel-real screenshots of the wave-viewer (any theme/display/state, incl.
the opp table) with zero human interaction - built to unblock fully automated blog/
page publishing. **Full operating manual = `docs/UI_CAPTURE_PIPELINE.md` (read that,
not this, before touching it).** The pieces and where they live:

- **Auth**: `web/app.py` route `/internal/capture/app` renders the SAME
  `_render_app_shell(u)` as `/app/` (app_index was refactored into that shared
  helper) for the `capture-bot@tradewave.local` user (tier strategist, no real
  WorkOS identity, cannot log in normally). Double-gated: hard 404 unless
  `config.tw2_env == 'dev'`, plus gunicorn binds 127.0.0.1:5500 with no nginx
  location - unreachable off-box even on dev.
- **Desktop Pattern Stats view (TW-TASK-0040, 2026-12-03; formerly "Wave Stats")**: the user-facing
  view name is Pattern Stats everywhere (dots, empty state, lessons, Tara replies/KB); the
  internal id stays `wave_stats` (stable action contract - never rename it). `TradeDetail.js` renders ONE row:
  `PatternTable` "Pattern Stats" + "Pattern Details" (rows built in `patternStatsRows.js`)
  + the Cumulative Return chart. The phone page (`TradeDetailMobile.js`, 2026-12-05) shows the
  SAME two tables as two scrollable lists (`PhoneStatsList.js`); its rows and the TWR
  entitlement come from `phonePatternStats.js`, which calls the desktop row builders, so
  a name or number cannot differ between phone and desktop. Phone help terms
  (`phoneHelpContent.js`) must equal those row labels (enforced by `PhoneChartHelp.test.js`).
  Phone carousel: `PhonePageIndicator.js` (dots + "2/6 Trend Chart") sits in its own strip
  under the carousel and takes its height from the table, never a chart; with no symbol
  loaded `MobileLayoutP` covers the pages with one prompt. INVARIANT: the `StockLastPrice` fetch lives in
  `useStockLastPrice.js` and `TradeDetail` must keep calling it - App `lastPrice` feeds
  Tara's screen context and the trend tooltips. GOTCHA: `tools/ui_capture/capture.js`
  clicks `.bottom-panel-tabs`, which is not on main, so tradeDetail captures fail
  there; `tools/ui_capture/capture_tw40.js` (untracked) switches the swiper instead.
- **Readiness**: `web-react/src/components/captureReady.js` + 5 flags across 4
  components (OppTable `oppTable` / SeasonalBarChart `seasonal` + `trendChart` /
  StockLineChart `price` / TradeDetail `tradeDetail`) set `window.__twCapture.ready.*`
  only when non-empty data has rendered; cleared at fetch start. Pure
  instrumentation, ships harmlessly in the bundle. NOTE: `seasonal` and
  `trendChart` are BOTH in `SeasonalBarChart.js` but gate two DIFFERENT fetches -
  `seasonal` = the upper bar chart (`ChartData4`), `trendChart` = the lower
  trend-line chart (`consolidated_seasonal_chart2`, feeds `SeasonalChart.js`
  swiper slide 0). `seasonal` going true does NOT imply `trendChart` is ready;
  `trendChart` was added 2026-07-09 after a cold-load blank trend-chart pane
  passed every other gate (`capture.js` now waits on it too whenever
  `spec.display === "seasonal"`).
- **Harness**: `tools/ui_capture/` (capture.js + capture.sh + specs/). Declarative
  spec v1 (theme / display / market+symbol / pattern -> `?o=` / scale 2|4 /
  chart+table settings / crops) -> PNGs + meta.json provenance. Key mechanics:
  main-document interception (real `http://127.0.0.1/app/` origin, HTML fetched
  from the internal route), storage pre-seeding (localStorage keys are
  USER-SCOPED `<uuid>:<key>` except raw `UITheme`; overlay-suppression set incl.
  LessonBox + the two infinite CSS pulse keys), byte-stable frame gate for
  Chart.js animations, fail-fast sanity checks.
- **Gotchas promoted from the build** (details in the manual's failure table):
  any querystring except `?set=on` forces the lower display to slide 2 at boot;
  `?ask=` opens the Tara panel (never use in captures); `npm run build` can leave
  `build/` files unreadable by nginx (www-data) -> `/app/` asset 403s - fix perms
  755/644 after builds.
- **Honest-data rule**: dev captures are fine for opp-table/wave patterns (CSVs
  current) but NEVER source scorecard/ledger stats from dev (stale
  featured_history.json; prod is the claim source - GTM claim-rail rule).
- Acceptance gallery (visible proof): `http://tw2-dev.trxstat.com/capture-gallery/`
  (files in `/var/www/tradewave/capture-gallery/`). Planned skins, NOT built:
  HTTP wrapper, MCP `capture_tradewave_ui` tool.
- **Crop regions (added 2026-07-09)**: `waveViewer` (`.seasonal-barchart-parent`),
  `viewerPlusDisplay` (`#right-content`), `appNoBanner` (`#root`), plus `display`/
  `oppTable`/`full` (existing). `#main-header` is a SIBLING of `#root` in the raw
  HTML shell (`web-react/public/index.html`), not an ancestor - server-string-
  substituted by `web/app.py`, outside the React tree entirely - so "exclude the
  banner" is just `#root`'s own box, no offset math. `oppTable` crop is now sized
  to actual row `boundingClientRect`s (optional `oppTable.cropRows: N` spec field
  caps it) instead of the fixed-height `.opp_table_div` pane, fixing a real
  proportionality bug (1 row used to produce a 1954px-tall mostly-empty PNG).
- **KNOWN BUG (any future Puppeteer/screenshot work on this box must know this)**:
  `page.screenshot({clip})` is UNRELIABLE over a region containing a Chart.js
  `<canvas>` on this box - it can silently write a blank PNG even when
  `getImageData()` read directly against that same canvas, at the same instant,
  proves real painted pixels exist. Verified via controlled A/B, reproducible, not
  a timing issue (stability + a canvas-paint gate both already passed first). Root
  cause looks like a GPU-compositor-vs-canvas-backing-store desync in headless
  Chrome specific to the `clip` capture path at 2x/4x `deviceScaleFactor` - a
  plain unclipped `page.screenshot()` never exhibits it. Workaround (not a Chrome
  fix, a capture-strategy change): take one unclipped full-page screenshot, then
  crop it INSIDE the page via an offscreen `<canvas>` (`drawImage` + `toDataURL`)
  - `captureCroppedRegion()` in `capture.js`. Any other tool on this box doing
  clipped canvas screenshots (e.g. `/root/tw-uitools/shot.js`) should use the same
  software-crop workaround rather than trusting `page.screenshot({clip})` directly.

---

## 7A. TW2 v2 - Public API gateway + MCP (LIVE ON PROD since 2026-07-04)

The v2 public product (roadmap §9) sells the **derived** patterns (seasonal
opportunities, ML scores, the tracked daily pick) over a clean REST API + an MCP
server for AI agents - **never raw market data**. It launched on prod 2026-07-04;
paid standalone API price display remains separately gated as described below.

**Components (all NEW + additive; the appserver code is UNCHANGED):**
- **Gateway** `apiserver/` (note: dir is `apiserver`, one letter off the `appserver`
  data engine). gunicorn `apiserver.app:app`, dev `127.0.0.1:8088`, systemd
  `tradewave-apiserver`, isolated venv `/home/flask/venv-api`. The public, paid front
  door: authenticates customer API keys, enforces tier/scope/rate-limit, **strips raw
  prices**, exposes ~14 curated `/v1` endpoints, and calls the existing appserver as a
  service account (`/login/api`).
- **MCP server** `mcpserver/` (named to not shadow the `mcp` SDK). FastMCP,
  streamable-http mounted at the ROOT (the BARE host is the canonical published
  connector URL; `/mcp` is kept as an alias), dev `127.0.0.1:9090`, systemd
  `tradewave-mcpserver`. 20 tools (8 flagship + 12 primitives), thin HTTP wrapper
  over the gateway. Auth, two modes: ChatGPT, Claude.ai, and Claude Desktop can
  connect through OAuth - paste the URL and sign in with the TradeWave account
  (WorkOS AuthKit AS, RFC 9728 discovery; see `docs/MCP_OAUTH_INTEGRATION.md`). Cursor
  and other BYOK clients use per-connection `Authorization: Bearer <key>`; an optional
  local `mcp-remote` bridge can do the same. NO baked key for remote.
- **Console** `web/api_portal/` blueprint, mounted in `web/app.py` at `/account/api`
  (keys/usage/billing/MCP-connect). Reuses WorkOS session + Stripe + the `apiserver`
  package. Customer self-serve only.
- **Portal + docs**: static, brand-matched, nginx-served. Sources `site/api_marketing/`
  + `site/api_docs/` (generators read `site/lib/portal_urls.py`).
  LAUNCH GATE (2026-07-17): `portal_urls.MCP_LIVE` (env `TW2_MCP_LIVE`, secrets.env
  fallback - same flag + truthy parse as the home page and account card, so every
  surface flips together per env). While OFF, `site/api_docs/generate_api_docs.py`
  (mcp-reference) and `site/api_learn/generate_learn_api.py` (the connect-an-AI-agent
  article) render a "Preview" callout instead of promising a live consumer connect;
  content/URLs otherwise unchanged. Flipping the env flag + regenerating needs no code
  edit. Docs-accuracy invariant: examples in the docs are captured from live gateway
  responses, never hand-invented (the 2026-07-16 audit found invented examples were the
  #1 drift class); `api/MCP_TOOLS.md` is the MCP tool SSOT - sync `build_mcp_reference()`
  to it + `mcpserver/server.py` whenever tools change.

**Contract:** `api/openapi.yaml` (15 endpoints) + `api/MCP_TOOLS.md` (20 tools - 8
flagship + 12 primitives).

**Strategy Lab additions (TW-TASK-0014, live on dev 2026-09-29; staging/prod not yet):**
- `analyze` answers ETFs/indices/crypto (markets without the per-symbol grid) from the
  market scan instead of rejecting them; unpinned requests default to `timing=next` (best
  setup not yet passed, full-list search when the top slice has passed, else
  `next_occurrence`); every card carries `benchmark` (window vs Jan 1 - Jan 1 buy-and-hold
  over the same completed years, app Stats Table compounding).
- `GET /v1/compare` (`apiserver/compare.py`) mirrors the app's Symbol Comparison on one
  shared window and the shared completed years; `POST /v1/basket-scenarios`
  (`apiserver/scenarios.py`) mirrors the app's Portfolio Scenarios math in percentages for a
  hypothetical weighted basket. INVARIANT (2026-06-08 educational-only policy): the basket
  accepts only symbol/weight_pct/market/direction - never holdings, shares, dollars, cost
  basis or P&L; tests guard it. Features that read real holdings need attorney sign-off.
- `_chart_data(..., completed_years=N)` sends ChartData4 `report_completed_years` (exactly N
  completed years, as the app's reports do) and verifies the echo.
- Charts: `twcharts/chartkit.py` is the server-side chart system (ported from SMN
  `blog/chartkit.py`, bundled Roboto, no price projection). MCP defaults to `chart_style=publication`;
  `wave_viewer` is an explicit alternative using the app's DarkTheme colors and filled excursion
  geometry. These are static PNGs, not interactive viewer screenshots. `analyze_symbol` returns
  identical bytes in native MCP image blocks and `_meta["tradewave/charts"]` for the widget.
  Top-level `chart_style` and `charts[]` report kind/style/status (`ready` or `unavailable`)/alt
  independently per chart. The weekly digest's optional lead-chart path accepts the same style;
  ranked scans remain list-first. v5 widgets (v4/v3/v2 aliases retained) never redraw a failed or
  missing image as SVG: show an unavailable state and the exact viewer link. Host support and
  cached templates still require real-client verification; transport success alone is not that proof.
  Rendering is serialized off the async event loop because matplotlib is process-global.
  MCP consumes completed engine rows including genuine zero years, does not recompute wins/median,
  preserves normalized index values without rebasing, and retains the existing short-to-price
  sign convention for viewer-compatible bars. `venv-api` needs matplotlib (`requirements-api.txt`).
  SMN retains its separate copy; this task does not change SMN runtime or mathematics.
- Gotchas: the MCP release gate's load step hits `/v1/scan`; with the 120 s scan-cache TTL
  and 12 s waiter timeout, a cold cache while the appserver is busy returns designed
  `scan_busy` 503s (seen 2026-09-29), so re-run once before treating it as a regression.
  `/home/flask/venv-api` lacks PyYAML, so `tests/test_consistency.py` runs only in the web
  venv suite.

**Future enhancements:** `api/MCP_INTEGRATION_ROADMAP.md` owns the maintained MCP/API
backlog. Its September 7, 2026 list puts user-requested Portfolio Manager read/write
access first (MCP-01). This is planned functionality: the current public API and MCP
do not expose portfolio operations. The roadmap separates saved research-pattern
management from brokerage holdings or personalized portfolio recommendations.

**Data shapes (verified vs the appserver):** opportunities = OppList4/OppBySymbol;
`win_rate` = the share of strictly profitable completed trade observations,
enriched per-symbol + cached gateway-side (redis db4, 6h TTL, direction in the key);
`min_win_rate` filters on it (NOT `ml.win_prob`). `/scan` verifies the bounded 50-row
candidate pool before applying return/Sharpe filters, final ranking and the return limit.
Detection ordering can change after completed evidence loads, including for default Sharpe.
ML is charged only for scores in returned cards; discarded scored candidates are refunded.
Its price-safe scan core is shared for 120 seconds
with a Redis distributed single-flight lock. Auth, tier projection, rate limiting, ML quota,
and ML scoring still run on every request. ML = MLScoreBatch
+ MLScorePending (two-phase), metered by API tier and limited to markets 0-4,11.
`/seasonal-chart` =
consolidated_seasonal_chart2 (365-day high/low-normalized, year-averaged 0-100 curve -
a price-SAFE shape, no price field). Daily pick/track-record = `site/data/featured_history.json`.

**MCP/API evidence consistency (2026-09-07):** `apiserver/seasonal_evidence.py` owns the
completed cohort and receipt-derived statistics used by cards, scan filters and primitive
chart/stat responses. The gateway requests `comparison_direction` for the requested trade
side and `exact_window=1`; it verifies the engine's effective request before publishing
evidence. Engine aggregates previously auto-selected short for AAPL September while the card
was labelled long, and the card overwrote only win rate. All summary returns now come from
the same completed trade returns as receipts and bars; cached detection aggregates are used
only when receipts are explicitly unavailable. Sharpe uses the engine's configured risk-free
rate. A legacy Sharpe is retained only when its direction matches. Non-finite numbers are
missing data, never JSON NaN or ranking inputs.

ChartData4 marks each row `completed`; active nonzero bars and future placeholders remain
available to the authenticated viewer but are excluded from gateway evidence/statistics.
Flat completed years remain observations; ChartData4 counts zero as a long win and a short loss.
Consecutive N retains N prior entry
years plus a completed current year; PE-N selects N completed matching occurrences. The
actual `years_tested` survives every card projection and is what MCP text reports. Lookbacks
before listing cannot snap to the first quote and fabricate history, EXCEPT a start at most 4
calendar days before the first quote, which snaps forward like any holiday start (2026-12-04:
SPX data starts Tue 1928-01-03, so a Jan 1 window dropped 1928; SPX all history = 98 full years). Engine excursions
include entry zero, including one-interval holds; averages and compounded returns retain
fractional percentage points. ChartData4 keeps per-year close/high/low returns at full precision
for every statistic (mean, sample stdev, both Sharpe ratios) and rounds only the displayed `pct`
strings and final stats (2026-12-07: per-year rounding showed KO 2027-07-15/22d/5y Sharpe 0.80 vs
the table's 0.79). Chart Sharpe uses the analytics release's own rate (section 6.A: 2026 live =
`free_return` 4.0, 2027 = its manifest `free_rate` 4.32); a caller that omits `analytics_year`
keeps the entry-year rule (the rate of the release registered for the chart's entry year). The
temporary `config.free_return_by_entry_year` is gone. The stat `Risk Free Rate` echoes the rate
used, and the gateway's evidence Sharpe follows it. Cache versions
are `chartdata_v5`, `gw:opp-evidence:v4` and `tw:api:scan-core:v6` (all bumped 2026-12-07) so older semantics cannot return after deployment.

**Scan-core lifetime (2026-12-05, Tara "what's best today?" speed).** A cold cross-market
`/v1/scan` reads every market's OppList4 and checks the top 50 rows with ChartData4 (4 at a
time): about 12 s of a 17 s Tara turn. The core only changes when the nightly EOD sync lands,
so `apiserver/scan_cache.py:data_generation()` hashes the sync marker
(`/var/lib/tradewave/eod/update_status.json`: `generation_fingerprint` + `completed_at`,
path = `TW2_EOD_UPDATE_STATUS_FILE`) into the cache key (`data_gen`) and `publish_ttl()` keeps
the core `TW2_SCAN_CACHE_DATA_TTL_SECONDS` (default 93600 = 26 h, cap 36 h). Fail-safe: no
readable marker, or a marker younger than 180 s (the engine's own ~51 s caches may still hold
old rows), keeps the short `TW2_SCAN_CACHE_TTL_SECONDS` (120). The gateway must run on the box
that holds the marker (true today: appserver + gateway share one box); a split box just falls
back to 120 s. `data_updater/warm_scan_cache.py` runs every 10 minutes (installed by
`ops/install_eod_cron.sh`, log `/var/log/tradewave/scan_warm.log`) and calls `/v1/scan` as the
chatbot key for each multi-market plan list in `config.level_access_hierarchy` (Navigator 3,
Analyst 6, Strategist 15 markets) x direction {any, long}, the exact keys Tara's
`_apply_plan_to_scan` produces. Explorer (1 market) never hits `/v1/scan`; Tara answers it from
the OppList4 table path.

The Wave Viewer's Wave Info rows consume named ChartData4 fields: Percent Profitable,
Sharpe Ratio, `Sharpe Ratio2` (labelled TradeWave Ratio when both the `show_sr2`
token claim and UI visibility flag allow it), and the direction-matched Trend score.
The trend row combines alignment, score and change arrow without recalculating engine statistics.

**Expanded MCP/API audit (2026-09-07):** daily-pick track records now consume the
canonical `site/lib/pick_stats.py` directly. The former gateway copy trusted stale
`win` flags and mixed target-hit outcomes with later close/current returns. The API's
`return_pct` is now `result_return`; `held_to_close_return_pct` and `current_return_pct`
preserve separate transparency. `judged_count` is the win-rate denominator;
`pending_count` never enters it. The live dev feed reproduction found 21 mismatched rows
among 37 picks before this correction. MCP morning briefings preserve the featured date,
staleness note and incomplete-scan context rather than dropping them during composition.

Batch scoring validates symbol/date/duration/direction before reserving ML quota. Market
is a batch-level parameter (also exposed by the MCP tool); a conflicting item market is
rejected. Date-qualified ML keys remain authoritative, and legacy aliases cannot fill a
missing score when multiple dates share the same symbol/duration/direction. Numeric
filters reject malformed, non-finite or out-of-range input instead of silently defaulting.
Scan windows, period presets, current PE position and staleness checks all use the US
market date. February includes leap day; reverse March avoids invalid February 29
anniversary arithmetic. A one-day hold cannot receive a full-year trend summary.

**General MCP/API audit (2026-09-07):** primitive discovery now refreshes win rate,
average/median return, Sharpe and actual history count together before statistical
filters and ranking. Election-cycle rows carry `pe{phase}-N` through evidence fetches;
the former path selected PE patterns but enriched them with consecutive years.
The bulk endpoint still caps evidence work at 50 duration-matching candidates. Rows
past that cap have null historical fields and `evidence_status=not_evaluated`; failed
fetches are `unavailable`, and a valid empty cohort is `no_data`. The full evidence
cache uses `gw:opp-evidence:v4` with a US market-day key. Unpinned analysis ranks with
completed history count; its fallback enriches the requested symbol after filtering.

Malformed ChartData4 payloads/rows and malformed MCP gateway JSON are failures, never
successful zero-year research. The documented `Not Enough Data` response remains a
valid gap. ML values are normalized to finite numbers, with score 0-100 and probability
0-1; invalid/unavailable scores remain refundable. Gateway ML refunds are limited to
that request's successful reservations and original date bucket, preventing midnight
and counter-outage recovery from decrementing other requests' usage. Browser preflight
supports `X-API-Key`; rate headers are exposed and retained on authenticated error
responses. Every CORS variant varies by Origin. MCP daily-limit errors name the daily
reset rather than encouraging retries seconds later.

**API/MCP recovery and access hardening (2026-09-07):** expired internal engine JWTs
receive one refresh-and-retry after HTTP 401, including POST bodies, without retaining
credential-bearing request/response objects in errors. API requests carry a shared
90-second upstream budget across HTTP connection-queue wait, retries and sequential/parallel
market work; workers inherit only the deadline, never Flask customer state. A new upstream call cannot start
after that budget expires. MCP bounds gateway calls, including semaphore queue wait, to
110 seconds. These are upstream I/O budgets, not a hard deadline for database or CPU work.

**QA input/transport contracts (2026-09-09):** `/v1/scan` defaults to Sharpe only
when `rank_by` is omitted; an unknown or empty value returns `400 invalid_request`
before discovery. The MCP ranking schema enumerates the same five choices.
`mcpserver/http_transport.py` retains `/` and `/mcp` aliases and lets the SDK perform
authentication, origin/host checks, and dispatch before normalizing its malformed-input
errors. Unknown methods use -32601, malformed JSON -32700, and invalid envelopes
-32600, preserving a valid request ID or using null when it cannot be established.
Known-method parameter errors remain -32602; valid notifications return no RPC reply.
Successful tool responses, OAuth routes, and authentication failures pass through.

The developer nginx vhost alone includes `developer_security_headers.conf`, derived
by its installer from the shared policy plus the configured HTTPS API origin in
`connect-src`. A second CSP header would intersect policies and still block the
playground. Both portal scripts resolve their source from the invoked worktree;
the assembler accepts `TW2_DEVELOPER_DOCROOT` for a pre-publication preview.

Redis connection failures and PostgreSQL connection/pool failures return a generic
retryable 503 with Retry-After, and authenticated failures retain rate-limit headers.
MCP gateway failures use the protocol's `isError=true` flag, with a schema-compatible
structured result. Empty incomplete scans cannot claim no patterns were found; partial
warnings appear in model-readable text as well as structured content. Briefings retain
evidence failures, and pick explanations name the latest publication date/staleness.
Comparisons accept 2-10 symbols before fan-out; tool descriptions defer ML access to
the connected plan rather than promising ML to every consumer tier.

Without OAuth, remote calls use only their own incoming bearer credential. A missing or
malformed bearer can never inherit TRADEWAVE_API_KEY; that fallback is restricted to
stdio/direct calls without an HTTP request. Tests cover concurrent principal isolation.
The hosted production OAuth connection is a separate path; reproducing this BYOK-only
configuration flaw does not establish a production OAuth exposure.

**API contract hardening (2026-09-07):** the owner prioritized API correctness before
the reported generated-link failure; do not treat these as evidence that the ordinary
website UI produces the same errors. A live request for `from=2027-09-01` returned
2026 patterns while echoing 2027. Discovery now rejects entry dates outside the current
New York year, except the engine's explicitly supported tomorrow override. That override
passes `target_date` and retains the target year's PE phase. Pinned analysis remains the
exact-window path for other years; this does not add historical detector snapshots.

Catalog/discovery response envelopes and row identities are validated before use or
cache publication. Missing detector files (`OppList=-1:...`) and legitimate empty lists
remain data gaps; malformed payloads become upstream failures. Failed catalog resolution
cannot become a false unknown-symbol result or subscription upgrade error. Unhandled
upstream request failures receive a credential-safe 503 envelope. Daily-pick source
rows reject non-numeric/non-finite returns and invalid ML score ranges before computing
the canonical track record; they are never silently skipped to publish a partial record.

Unavailable scan evidence has no published detector statistics and cannot satisfy
minimum return/Sharpe/win-rate/history filters. `evidence_failures` counts failed candidates
even when filters remove them; an empty incomplete scan says data is unavailable.
Only exact-model-supported 10-90 calendar-day windows reserve ML allowance. Unsupported
rows retain their original positions in `/score`, with null values and an explicit
duration note, so a leading unsupported row cannot deprive a later valid row of the
remaining allowance or manufacture a quota-exhaustion upgrade prompt.
The engine also limits new current-condition scoring to entry dates from New York
today through five calendar days ahead. The API checks that same date range before
reservation; past/far-future rows cannot starve valid rows. `/score` names the permanent
after-entry restriction or five-day eligibility window instead of calling it a
temporary model outage. Historical seasonal analysis remains available without ML.

Pinned `analyze_symbol` calls (entry date or period/reverse) bypass detection and accept
analysis lookbacks 1-99; they never substitute a detected hold with the same entry date.
Unpinned best-setup discovery still uses detection bands. Invalid window values return 400.
Chart/stats requests (`routes._clean_chart_args`: get_seasonal_pattern, compare same-window,
pinned analyze) accept `years=max` (or `all`) = `ALL_HISTORY_YEARS` (150), and 1-150 numbers
(2026-12-04). MCP `get_seasonal_pattern` / `compare_opportunities` take `years` int or 'max'.
The server-generated Wave Viewer URL adds `direction=long|short` to the established `o`
payload and `view=evidence`. React validates the whole link, waits only for auth/catalog,
and applies it even when the opportunity table is empty. URL synchronization waits for
application of the incoming state. Direction applies to that exact linked pattern and
is restored on history navigation; a different pattern returns to automatic direction.
The exact-link acknowledgement accepts the unchanged date (including January 1 and future
display years); ordinary viewer requests retain their established date normalization.
Custom analysis values remain visible in day/year dropdowns even below the usual menu
minimum. A linked lookback longer than the symbol's available history is retained when
within the web tier cap, with only available observations returned. Parser validation
also preserves legacy viewer links with more than 99 years; 99 is the public API limit.

**Auth + data (app box):** customer keys in Postgres `api_keys` (HMAC-SHA256 via
`API_KEY_HMAC_SECRET`); usage in `api_usage_daily` + redis db4. Schema
`apiserver/schema.sql` (additive). Tiers/entitlements `apiserver/tiers.py`
(free/dev/pro/business; ML is 5/day, 100/day, unlimited, unlimited respectively;
unified accounts inherit the API tier from the web tier via `WEB_TIER_TO_API`; the
active `users.api_tier` column holds a separate API-only subscription). Stripe
products `product_line=api` (test on dev).

**URLs (env-driven):** `site/lib/portal_urls.py` reads `TW2_PUBLIC_HOST` /
`TW2_API_PUBLIC_HOST` / `TW2_MCP_PUBLIC_HOST` (dev: `api-dev`/`mcp-dev`.trxstat.com; prod
sets them to `api`/`mcp`.tradewave.ai). nginx vhost `sites-enabled/api-dev` (api-dev:
`/api/` portal, `/docs/`, `/v1/` -> gateway; mcp-dev -> :9090) + cloudflared ingress on
the `tw2` tunnel. GOTCHAS: tunnel->nginx is IPv6 so vhosts need `listen [::]:80`; CF
caches dev HTML so the dev portal vhost sets `Cache-Control no-store`.

**Architecture decisions:** the gateway is a SEPARATE process from the appserver
(blast-radius + security - the appserver stays internal/loopback; only the curated
gateway is public). ONE appserver serves both UI + API (Option A); the gateway's
rate-limits bound API load, so a 2nd appserver instance (Option B) is DEFERRED until
traffic competes (a no-code flip via `TW2_APPSERVER_URL`). On staging/prod, place the
gateway+MCP on the app box (gateway->appserver localhost); the public `api-`/`mcp-`
hostnames reach it via the web-box nginx over the VLAN or the app box's tunnel (finalize
at deploy). The gateway holds no authoritative local state (state = Postgres + gateway
redis db4 + the appserver, all over the network), so splitting it onto its OWN box later is
a config flip, not a rewrite:
the unit files now read the bind/host from env (`TW2_APISERVER_BIND`, `TW2_MCP_HOST/PORT`;
defaults = loopback, so co-located behavior is unchanged), and everything else
(`TW2_APPSERVER_URL`, `TW2_GATEWAY_REDIS_URL`, Tara's `TW2_GATEWAY_URL`) is per-env. Step-by-step:
`ops/SPLIT_GATEWAY_TO_OWN_BOX.md`.

**LAUNCHED ON PROD 2026-07-04** (dark-ship retired): prod-app runs venv-api +
`tradewave-apiserver` (:8088) + `tradewave-mcpserver` (:9090, streamable-http, OAuth
via prod AuthKit `https://committed-orbit-04.authkit.app` - the value MUST carry the
https:// scheme or the JWKS client crash-loops) behind nginx :8080 (per-env
`server_name` swap of ops/nginx/tradewave-developer-portal.conf; the REPO conf says
`listen 80` but installed copies use :8080 - the appserver owns :80 on app boxes) and
cloudflared ingress for api./mcp./developers.tradewave.ai. deploy.sh deploys+verifies
the full stack on every env (verify_deploy prod PORTAL=1). Paid API pricing display is
GATED OFF via `TW2_API_PRICING_LIVE` (unset = "Coming Soon"; owner sets prices later).
GOTCHA: `cloudflared tunnel route dns` on either prod box lands in the trxstat.com
zone (certs do not cover tradewave.ai) - the 3 public DNS records are dashboard-only.
API-only subscription webhooks write `users.api_tier` and the separate
`api_stripe_subscription_id` / `api_stripe_subscription_status` identity fields.
Web and API checkout metadata carry `product_line`, and terminal webhook events prefer
the matching stored identity before price-based classification. The remaining
commercial gate is the owner-controlled public price visibility flip.

**API subscriber journey, integrated and regression-tested in the current branch:**

1. The public demo allowlist from
   `tiers.INTERNAL_TIERS['demo']['demo_symbols']` is enforced before ranking and
   enrichment in both `/v1/scan` and `/v1/opportunities`. This prevents both
   full-universe disclosure and full-market compute for the demo principal.
2. `api_tier_from_user()` resolves the highest ranked explicit or web-bundled API
   entitlement. An explicit lower tier cannot demote a stronger bundled entitlement,
   and unranked internal names never grant access.
3. The API portal uses one shared entitlement context for Keys and Billing. It
   distinguishes explicit, bundled, included-below, downgrade, upgrade, and subscribe
   states; rechecks upgrade eligibility server-side; supports a guarded Founder promo;
   and links the console from `/account` only while the feature is enabled.
4. API checkout and lifecycle events preserve the web subscription identity. API
   subscription creation, replacement, cancellation, and stale deletion operate on
   the API-specific fields and cannot silently overwrite or downgrade the web plan.
5. Daily-pick proof data has one canonical owner on the web tier. Co-located
   environments may read the file directly; split environments use the private,
   service-key-authenticated `/internal/featured-history` feed. Missing, malformed,
   or unreachable proof data returns an explicit 503 instead of a successful
   `card:null` response.

**Remaining API onboarding risk:** all public demo callers currently resolve to the
same `user_id='demo'`, so they share the same minute, day, and ML quotas. This is not
an authorization escape, but it can make the public demo unreliable under concurrent
use. Before the public pricing flip, either serve a cached/precomputed demo or isolate
abuse limits per visitor/IP and add an integration test for concurrent demo use.

These changes are code-complete in this integration branch and are not yet deployed
to staging or production.
(Source: `apiserver/`, `mcpserver/`, `web/api_portal/`, `site/lib/portal_urls.py`,
`api/openapi.yaml`; implementation is integrated in the release branch and pending
the complete dev integrity gate.)

---

## 7B. API + MCP services (the productized v2 surface, build-state map)

> §7A is the design/decision narrative; this section is the **operational shape**
> of the same product as built out on dev `.176` (branch `feature/api-mcp`). The
> historical build record is `api/BUILD_STATE.md`; the frozen
> contract is `api/PATTERNCARD_SPEC.md` + `api/openapi.yaml` + `api/MCP_TOOLS.md`.
> **It is DERIVED-DATA-ONLY**: no raw OHLCV, last price, price-by-date, or price levels in
> any public response - all movement is percentages, the seasonal curve is a 0-100
> normalized index, never a price (the keystone invariant; see `api/PATTERNCARD_SPEC.md`).

The product is four NEW, additive pieces; the appserver data engine stays the canonical
internal data service. Its public contract is unchanged, but its runtime now has bounded
concurrency and cache/file safety for the API/MCP workload. All four bind loopback on every env - nginx + the `tw2`
cloudflared tunnel front them.

- **Gateway** - `apiserver/` (one letter off the `appserver` data engine, on purpose).
  gunicorn `apiserver.app:app` on `127.0.0.1:8088`, 4 gthread workers x 12 threads
  (the gateway is appserver-I/O-bound; sync workers capped it at 4 in-flight requests), systemd
  `tradewave-apiserver` (`Type=notify`), isolated venv `/home/flask/venv-api` (NOT
  the appserver `venv`; `requirements-api.txt`). The public paid front door: validates
  customer API keys, enforces tier/scope/rate-limit, **strips raw prices**, exposes the
  curated `/v1` derived-data endpoints (markets, daily-pick, scan, analyze, score, ...), and
  calls the appserver as a service account. Composes the `PatternCard` server-side
  (`apiserver/cards.py`) so weak agents render consistently.
- **MCP server** - `mcpserver/` (named to not shadow the `mcp` SDK). Run as
  `python -m mcpserver.server --transport streamable-http --host 127.0.0.1 --port 9090`
  (the unit reads `TW2_MCP_TRANSPORT`/`TW2_MCP_HOST`/`TW2_MCP_PORT`), systemd
  `tradewave-mcpserver` (`Type=simple`, NOT gunicorn). Mounted at the ROOT so the BARE
  public URL is the canonical connector address (`/mcp` aliased). Thin HTTP wrapper over
  the gateway: it reads `API_BASE_URL=http://127.0.0.1:8088/v1`, plus
  `TW2_MCP_PUBLIC_HOST` (the SDK's DNS-rebinding allowlist). Auth: **OAuth** for ChatGPT,
  Claude.ai, and Claude Desktop (sign in with the TradeWave account; WorkOS AuthKit, see
  `docs/MCP_OAUTH_INTEGRATION.md`) and **BYOK** for Cursor and other key-based clients.
  Each BYOK connection sends its own `Authorization: Bearer <key>`;
  `TRADEWAVE_API_KEY` MUST be UNSET on the remote transport.
- **Customer console** - `web/api_portal/` blueprint mounted in `web/app.py` at
  `/account/api` (GATED behind the WorkOS session): create/revoke keys, see usage, manage
  the API subscription, and the MCP-connect helper. Reuses WorkOS + Stripe + the
  `apiserver` package. `web/api_portal/create_api_products.py` seeds separate monthly
  and annual Stripe prices plus the Founder promotion under `product_line=api`. It also
  self-verifies/heals the Founder coupon: retrieve with `expand=["applies_to"]`
  (current API versions OMIT `applies_to` from the default representation - without
  expand a restriction check silently reads "unrestricted"), drifted + 0 redemptions =
  delete + recreate, redeemed = loud warning + hands off; promo reuse requires ACTIVE +
  pointing at our coupon. Stripe SDK 15.x: `PromotionCode.create` nests the coupon under
  `promotion={"type":"coupon","coupon":id}` (top-level `coupon=` is gone).
- **Public developer portal** - `developers.*`, a no-login STATIC docroot at
  `/var/www/developers/` served by nginx (marketing landing + reference docs + learn +
  interactive playground + MCP cookbook). It is assembled from the repo by the generators
  (`site/api_marketing/`, `site/api_docs/`, `site/api_learn/`, `site/api_playground/`,
  all reading `site/lib/portal_urls.py`) - see `ops/assemble_developer_portal.sh`.

**Auth + data (app box):** customer keys in Postgres `api_keys` (HMAC-SHA256); daily usage
counters in `api_usage_daily` + redis **db4** (the gateway's own logical DB, distinct from
the appserver's user-data DBs); per-account API entitlement in `users.api_tier` (NULL =
inherit from the web tier via `WEB_TIER_TO_API`; set = an API-only sub). Schema is additive
  (`apiserver/schema.sql` / the `api/` migration). Tiers/entitlements in `apiserver/tiers.py`
  (free/dev/pro/business; ML is tier-metered and only markets 0-4,11 are ML-eligible).

**API billing + quota model (current contract, code-verified 2026-07-17):**
- QUOTA DOCTRINE (owner, 2026-07-05, restored 2026-07-17): TradeWave sells detected
  seasonal patterns, not price data; the dataset refreshes once per trading day, so the
  per-day cap = "one per-symbol card for everything in your scope, daily, plus headroom"
  (US+ETF ~3.7k symbols; all markets ~18.7k). Data-feed-scale quotas are WRONG for this
  product and were explicitly rejected. HISTORY: the 2026-07-16 "Integrate verified API
  console" commit (93f0a16d) silently reverted the quotas to feed scale
  (5k/50k/250k) and re-added annual billing; quotas re-restored 2026-07-17. When
  "integrating" snapshots, diff `tiers.py` quota/billing lines against this block first.
- The enforced request caps are Free 10/min and 100/day, Dev 60/min and 1,000/day,
  Pro 120/min and 5,000/day, and Business 300/min and 20,000/day (Dev = a few-hundred-
  symbol working set daily; Pro = a full US+ETF sweep with headroom; Business = a full
  all-markets sweep with headroom; above that is Enterprise/custom).
- **Quota is enforced PER CUSTOMER, not per key** (`auth.check_rate_limit` buckets on
  `user_id`), so `max_keys` never multiplies entitlement.
- Consumer MCP mirrors the web product, ASSISTANT-scaled (a human chatting, never a
  feed): 400/day Explorer, 1,000/day Navigator, 1,000/day Analyst, 2,000/day Strategist.
- Billing is MONTHLY ONLY (owner decision 2026-07-05, REAFFIRMED 2026-07-17 after the
  93f0a16d revert briefly re-added annual). No `price_annual` anywhere; the seeder
  creates monthly prices only and SELF-HEALS a stale annual seed (re-points
  default_price to monthly first, then archives annual prices - verified live on dev
  Stripe TEST 2026-07-17, where it archived 3 stale annual prices the revert had
  created); checkout 400s any non-monthly interval; the price cache skips non-monthly
  prices so a stale one can never resolve. Live prod Stripe was never touched and
  remains monthly-only.
- The quota contract is pinned by `tests/test_consistency.py::
  test_api_price_and_quota_contract_matches_current_spec` + `docs/PRICING_QUOTA_SPEC.md`
  - change all three together.

**Pricing/acquisition gate (2026-07-04):** `apiserver/tiers.py:API_PRICING_LIVE` (env
`TW2_API_PRICING_LIVE`, truthy strings `1`/`true`/`yes`) controls paid-offer display and
server-side creation of new API subscriptions. It remains separate from tiers/quotas
(which are always live/enforced) and does not block existing subscribers from managing or
cancelling through the Billing Portal. While unset (owner has
not finalized paid-tier $), the marketing generator (`site/api_marketing/generate.py`),
the docs generator (`site/api_docs/generate_api_docs.py`), and the console billing page
(`web/api_portal/routes_billing.py` + `templates/api_billing.html`) all import it and
suppress paid-tier dollar amounts: marketing pricing cards show "Coming Soon" + a
talk-to-sales CTA (Free card + the Founder's-plan strip - which quotes a derived Pro
discount - are hidden with it; the monthly/annual toggle appears only after the flag
is enabled), docs show "See pricing page",
and the console billing page hides upgrade cards/checkout for tiers the user is NOT
already on (their own current plan - even if paid, e.g. a bundled Analyst->Dev - still
renders normally, since that is real state, not marketing). The checkout POST independently
returns 403 while the gate is off, including for handcrafted requests. Regenerate after
flipping: `ops/assemble_developer_portal.sh` (or the individual
generators). The flag resolution FALLS BACK to `/etc/tradewave/secrets.env` when the env var
is unset (`tiers._pricing_live_flag`, env wins; added 2026-07-05) - necessary because the
generators run from operator/deploy shells that do NOT load the box env (`deploy.sh` sshes
in as root), and before the fallback a post-flip deploy regen silently reverted the
published pages to "Coming Soon". Note `portal_urls`'s own secrets.env fallback does NOT
cover this: `generate.py` imports `apiserver.tiers` BEFORE `portal_urls`, so the flag was
evaluated before portal_urls seeded os.environ. Status: DEV flipped ON 2026-07-05 (sandbox
checkout testing); staging/prod remain OFF until the owner finalizes paid-tier $.

**MVP scalability baseline (2026-07-15, code complete, not deployed):** the appserver's
tracked unit defaults to 4 gthread workers x 4 threads for the 4 CPU / 16 GB dev box and
the owner-approved low-traffic 2 CPU / 4 GB production box. Production keeps four worker
processes for isolation and bounded concurrency, with modest CPU oversubscription while
traffic is low. Threads absorb bounded external-HTTP waits. Capacity scales when observed
load reaches the documented operational triggers. Appserver outbound HTTP uses reusable
bounded pools; expensive cache misses use Redis single-flight locks; CSV and JSON publishers use atomic
rename so readers never observe partial files. The API gateway uses a 12-connection
Postgres pool per worker, a 30-second positive-only bounded API-key cache (revocation may
take at most that TTL), atomic Redis ML-quota consumption, and exposes the appserver 429
storm-breaker state on `/healthz`. The scan path shares a price-safe 120-second core in
gateway Redis with a distributed single-flight lock. Default Sharpe scans enrich only the
requested result depth, so `limit=5` makes five ChartData calls instead of enriching the
old 50-row head. Seasonal curves are also cached in gateway Redis for six hours. Cache keys
contain normalized scan inputs only; authentication, entitlements, rate limiting, ML quota,
and ML scoring remain per request. Degraded receipt or market results are not stored in the
normal cache, and partial market failures are explicit in `market_failures`. Set
`TW2_GATEWAY_REDIS_URL` when API/MCP move off the appserver box so every API node shares the
same cache and coordination locks. MCP tool functions are async at the gateway I/O boundary,
share one bounded 32-connection `httpx` pool, and preserve the existing WorkOS OAuth and
BYOK validation paths. There is no appserver or API framework rewrite.

The split-topology daily-pick source is explicit: the web tier owns
`site/data/featured_history.json` and serves it only through the service-key-protected
`/internal/featured-history` route; the gateway reads its local configured file first and
falls back to `TW2_FEATURED_HISTORY_URL`. Missing or malformed data is a structured 503,
never a successful `card:null`. Gunicorn and nginx access formats log paths without query
strings so legacy `?token=` credentials are not retained in access logs. The read-only
release gate is `ops/verify_mvp_release.py`; it requires API BYOK and WorkOS OAuth MCP
handshakes, a non-null daily pick, bounded concurrent API load, and verifies the gateway
storm breaker never fires.

Reusable dev release authentication is managed by `ops/dev_mcp_release_auth.py`
and `ops/provision_dev_release_key.py` (owner-authorized September 15 setup).
The former uses a real WorkOS user authorization-code/PKCE flow with renewable
tokens; the latter isolates API load checks in a dedicated dev test identity under
normal Business limits. Credentials are root-only on dev in
`/var/lib/tradewave/release-auth/dev`, outside Git. Neither helper operates on
production or bypasses authentication, entitlement or rate-limit enforcement.
See `ops/OPERATIONS.md` for setup and the subsequent one-command release gate.

**URLs + edge (env-driven):** `site/lib/portal_urls.py` reads `TW2_PUBLIC_HOST`,
`TW2_API_PUBLIC_HOST`, `TW2_MCP_PUBLIC_HOST`, `TW2_DEVELOPERS_PUBLIC_HOST`. Per env the
public hostnames are: dev `api-dev` / `mcp-dev` / `developers-dev`.trxstat.com; staging
`*-stage.trxstat.com`; prod `api.tradewave.ai` / `mcp.tradewave.ai` /
`developers.tradewave.ai`. Each is a `tw2`-tunnel ingress entry (`-> http://localhost:80`)
plus an nginx server block: `api.*` proxies `/v1/` to the gateway `:8088`; `mcp.*` proxies
to the MCP server `:9090` (SSE-tuned: buffering off, long read timeout); `developers.*`
serves the static docroot. Deploy tooling: `ops/bootstrap_api_services.sh` (venv-api +
the two systemd units + nginx + cloudflared ingress) and `ops/assemble_developer_portal.sh`
(run the generators + rsync into `/var/www/developers/`). Operator deploy/restart steps:
`ops/OPERATIONS.md` "API/MCP deploy + restart"; go-live: `ops/PROD_CUTOVER.md` "API/MCP go-live".

(Source: `apiserver/`, `mcpserver/`, `web/api_portal/`, `site/`, `ops/bootstrap_api_services.sh`,
`ops/assemble_developer_portal.sh`, `api/BUILD_STATE.md`, `api/PATTERNCARD_SPEC.md`; dev .176.)

### 7C. Tara (in-product chatbot) -> gateway CLIENT (data flow; Phase 1 built 2026-06-02)

**Published security list commands (TW-TASK-0019, October 4):** `tara_security_lists.py`
resolves midcap/optionable universe requests against the authenticated published catalog.
The signed `set_view` schema carries only `market` + `published_list` for this action.
App refreshes the catalog and user preferences, checks market access, enables the list
without dropping existing preferences, and reuses the manual published-list selection
cascade. Success requires the exact selected list name and parent market in App state;
it does not claim every member has a detected pattern. How/where questions explain
the top-left market dropdown, with published lists at the bottom, without actuating. The four dev lists are owner-requested static October 1/2 snapshots:
1,120 US $2-10B midcaps, 400 S&P MidCap constituents, 3,751 optionable stocks/ADRs,
2,187 optionable ETFs/funds. Existing admin list APIs/storage remain authoritative.
Published enabled lists appear by default in the market dropdown for users receiving
that authenticated catalog (TW-BUG-0032). `hidden_published` in securities preferences
stores explicit per-user opt-outs; legacy empty `enabled_published` is not a visibility
gate. Settings can hide/re-show lists or reset all to visible. Tara selection removes
its requested list from `hidden_published`. Disabled lists remain absent from the
normal dropdown even for admins; admin management remains separate. Existing catalog
access levels and parent-market entitlements still apply.
The first intentional pointer/keyboard opening of the securities dropdown offers the
customization tip (TW-TASK-0023). Both action buttons acknowledge through the authenticated
`/acknowledge_securities_tip` route. Redis DB2 `user_securities_tip_seen_{userid}` stores
this per-account flag independently of resettable securities preferences; reads include
`securities_tip_seen`. Preferences must finish loading before automatic guidance can fire.
Customize Lists opens desktop inline Securities Groups settings or the mobile dialog;
the settings help button replays the tip without clearing the saved acknowledgment.

Focused regression: `test_tara_security_lists.py`, `test_tara_action_contract.py`,
`taraActionContract.test.js`, `Chatbot.guidance.test.js`.


The wave-viewer assistant "Tara" (`appserver/appserver/chatbot.py`) is a CLIENT of the v1
gateway: it calls the flagship tools (scan / analyze / symbol-patterns / daily-pick) through
provider function tools and narrates the gateway's own composed PatternCards, so its numbers
match the API/MCP/daily-pick (one source of truth, derived-data only, same disclaimer).
NOT a product merge - Tara stays the login-gated UI helper; the public API/MCP is unchanged.
Data flow: React `Chatbot.js` -> appserver `/chatbot/chat` (JWT-gated) -> `tara_gateway.py`
provider-specific tool loop -> gateway `:8088/v1` (loopback) -> appserver engine. Auth/metering
(option A):

**Consumer-MCP product explanations (2026-08-04):** Tara answers common questions about
connecting TradeWave to ChatGPT or Claude through a deterministic product-knowledge route before
the model call. She distinguishes an unconnected general AI, screen-aware Tara inside Wave Viewer,
and an outside assistant using TradeWave MCP. The outside assistant can call the derived research
tools and return exact Wave Viewer links but cannot control the already-open viewer. Same-input
derived numbers come from the same gateway; account OAuth follows the consumer web plan and needs
no user-created API key; raw prices and holdings remain out of scope. Broader wording selects only
the dedicated MCP section from `chatbot_knowledge.txt`, so unrelated turns do not pay its token cost.

Tara holds an internal **`chatbot` tier** key (`tiers.INTERNAL_TIERS`, `service:True`, kept OUT
of the sold `API_TIERS`) and passes the web user id as **`X-TW-On-Behalf-Of`**; the gateway
(`auth.py:_apply_on_behalf`) honors that header ONLY for `service:True` keys and swaps ONLY the
metering principal to **`cb:<user_id>`** (regex-validated), so ML/rate/usage meter per web user
on the chatbot's OWN quota, namespaced apart from that human's API ML bucket. Provisioned by
`apiserver/provision_chatbot_key.py` (secrets `TARA_GATEWAY_KEY` + `TW2_GATEWAY_URL`, per-env -
gateway is `:8088` dev, `:80` staging/prod). Falls back to the old no-tools chat when the
gateway is unconfigured. Full spec + the proposed Phase 2 (chat drives the wave-viewer setters):
`docs/TARA_GATEWAY_INTEGRATION.md`.

**Investor discovery, proactive guidance, and chart-completion truth (2026-08-18).** Tara now
turns broad questions such as “I have $2,000—what should I buy?” and “How do I figure out what to
invest in?” into an educational research funnel: clarify horizon and investable universe, screen
mathematical seasonal candidates, compare recurrence/sample size/upside/downside and path risk,
then deep-dive a user-chosen setup. She teaches Buy & Hold as the long-horizon baseline with short
numbered guidance: enter a ticker in the Wave Viewer, use **Analysis -> Buy & Hold** to read yearly
gains/losses, the typical calendar path, and compounded growth, then keep that full-year study loaded
and use **Analysis -> Compare Symbols...** for a common-history comparison. Only after those main
steps does she teach **Analysis -> Exclude Current Range** and **View Exclusion Report** as an
advanced weak-period study. She avoids personalized buy or allocation recommendations. Proactive
starter and follow-up questions show users what Tara can do.
The suggested-question cards sit in a compact tray below the conversation. Its header chevron
slides only those cards closed or open, never the conversation or message input, and the choice is
stored with the existing user-scoped localStorage helpers so each user keeps their own preference.
Every viewer change is a signed, allowlisted action; success requires matching observed UI state and
non-empty primary and trend chart sources. Question events and browser action receipts share
`turn_id`/`action_id` values so failures and displayed responses are auditable. The full behavioral,
safety, action, audit, and evaluation contract is in `docs/TARA_INVESTOR_DISCOVERY_DESIGN.md`.

**Screening answers must match the on-screen opportunity table - Tara screens from OppList4, NOT
/scan (fix 2026-06-21).** The wave-viewer opp table (`OppList4`) and the gateway `/scan` are
DIFFERENT data paths that pick DIFFERENT setups per symbol (verified live: scan top = FAST/TXN/CDNS...;
the real NASDAQ table = AAPL/AMZN/CHTR... with AAPL #1 but ABSENT from /scan at any years/window -
/scan is structurally near-term-only). So a "which <group> stocks" answer built from /scan never
matches the table. Fix: `Chatbot.js` sends `opp_table_market` (+`_market_name`) and `opp_table_years`;
`tara_gateway.run_chat_with_tools` INTERCEPTS the model's `find_best_opportunities` call and answers
from OppList4 - if the table is already on the asked market, from the passed rows (`_rows_to_scan_cards`
+ `_filter_table_rows`); else it fetches that market's OppList4 LOOPBACK (`_opplist4_rows`, via
`config.appserver_url`, as the logged-in user - their LTK carries the level+geo claims OppList4 needs)
AND queues a `set_view {market}` so the table follows the names. Win-rate/winning-years/years/pe_cycle
filters (rows can't satisfy) or a loopback failure fall back to the gateway scan. NOTE: cross-market
loopback uses `opp_table_years` (default 12); a market whose valid lookback differs returns empty ->
/scan fallback.

**Stat-truth: a loaded setup's win rate must match its OWN per-year record (2026-06-21, extended 2026-09-07).** Two
compounding bugs let Tara claim "won 10 of 10 years" for an AAPL September window that really lost 6
of 10: (a) the gateway card's `stats.historical_win_rate` was sourced from the appserver's aggregate
Percent Profitable, which DISAGREED with the per-year rows (returned 0.6 = the loss fraction for a
4/10 setup). The gateway now normalizes the entire completed cohort and all receipt-derived
statistics, not just win rate; see the MCP/API evidence contract above. (b) Tara's deterministic announce-guard
(`tara_gateway._ensure_load_named`) reused a STALE same-symbol card and read the buggy win_rate - now
it matches the card to the loaded setup by `entry_date`, takes the win count from the card HEADLINE
(authoritative), and REPLACES any reply whose win rate contradicts the loaded setup (a prompt rule -
"stats are per-setup, never carried over" - backs it up). GROUND-TRUTH EVAL: `appserver/appserver/
tara_truth_eval.py` runs Tara (single + multi-turn) and asserts every stated win-rate/avg/rank equals
the real per-year data (the gateway card / OppList4 table) - deterministic, with a self-test proving
it flags the original fabrication. This catches the class the old LLM-rubric, single-turn eval missed.

**Missing-projection why-question: a KB fact alone does NOT steer behavior (fix 2026-07-04).**
Tara answered "why is there no projection line" (asked with a PE+3 slice loaded) with the generic
enable-it-in-Settings steps - the real reason is the PE mode (see 7.1: a non-current PE phase moves
the view to a future year, so the projection is hidden by design). Fix in TWO layers, and the second
was required: (a) the FACT in `chatbot_knowledge.txt` ("Seasonal Projection" section WHY-paragraph +
PE Cycle key-concepts bullet); (b) a routing RULE in `chatbot.py build_system_prompt` (MISSING-
PROJECTION WHY-QUESTION: answer the reason, fire NO set_view, never change the user's PE mode
uninvited, offer the flip and act only on "yes"). LESSON (same class as the Phase-2 TOOL_INSTRUCTION
finding): with the KB fact alone, Tara still obeyed the earlier YOU-DRIVE prompt rules and silently
switched the user to consecutive mode without explaining - behavior routing MUST live in the
system-prompt rules; `chatbot_knowledge.txt` is for facts. Also added to the FORMAT rule: never emit
the em-dash character (house style). NOTE: `chatbot_knowledge.txt` is loaded once at appserver
startup (`_load_knowledge`) - restart `tradewave-appserver` after editing it. Verified live on dev
(PE+3 context chat + "yes" follow-up fires `set_view pe_cycle:cons`) and `tara_truth_eval.py` 8/8.

**Purple full-history projection line: chatbot coverage (2026-07-05).** `chatbot_knowledge.txt`
"Seasonal Projection" section now covers BOTH lines: a DEFINITION - PURPLE LINE routing paragraph
("what is the purple dashed line / Proj N-Y" -> full-history consecutive-years projection, compare
vs the golden line for slice-vs-long-run agreement), reworked how-it-works/enable-steps (enable-steps
lead with the Settings checkbox because of the 7.1 chicken-and-egg pill quirk), tier-cap note, and
both-lines-hidden-in-PE-future wording; the Settings-window list, PE key-concepts bullet, and guides
list were updated to match, and guide trigger #6 in `chatbot.py build_system_prompt` gained the
purple/Proj N-Y/full-history terms. Verified live on dev via `/chatbot/chat` probes (definition +
enable question; correct answers, projection guide auto-opened). GAP: the in-app `ProjectionPopup.js`
guide itself does NOT yet mention the purple line (stale guide; fixing it needs a React rebuild via
`npm run build`).

**Verified screen-aware answers and short-bar truth (2026-07-31).** A broad question such as
"what am I looking at?" can no longer be answered reliably from generic layout prose: Tara must
know which lower slide is active and which projection lines are actually rendered. `Chatbot.js`
now sends an allowlisted `screen_context`, built by `chatbotScreenContext.js`, containing only UI
metadata (active lower slide, current/active/historical price-chart mode, visible gold/purple
projection flags, their lookbacks, opportunity-row count, and closed-vocabulary direction summaries
for the selected/full-history normalized curves across the loaded window). It never sends the curves
or raw price series. `StockLineChart` keys its rendered-state report to symbol, inclusive window,
lookback and PE cycle; `chatbotScreenContext.js` ignores a stale report after any of those change and
uses its derived first-render fallback until the matching chart reports back.
`tara_answer_planner.py` sanitizes that snapshot and creates a verified fact ledger from the loaded
pattern. High-confidence screen-overview and bar-color questions bypass the LLM entirely: the reply
always covers the top Gain-Loss chart, the active lower slide (including visible projections on the
Price Chart), and the left table when visible. Explicit analysis of the already-loaded pattern is
also deterministic as of 2026-07-31 (details below); other open-ended questions use the selected
model provider with compact verified facts appended last to its system prompt. The release-owned
policy is identical in every environment. Since TW-TASK-0033 (owner decision 2026-11-17) the
primary is Anthropic `claude-haiku-5-5` and OpenAI `gpt-5.6-luna` is the classified runtime
fallback only (`tara_runtime_policy.ACTIVE_POLICY = "haiku55"`; Luna-primary and Sonnet 5.5-primary
are the other reviewed rows of `POLICIES`).

The direction contract is essential: `ChartData4[].pct[0]` and the bars are the UNDERLYING price
move, not direction-adjusted trade P&L. Green/up means the security rose; red/down means it fell.
For a long setup, positive/green years are profitable. For a short setup, negative/red years are
profitable and the short return is the inverse of the underlying move; positive/green years are
losing short trades. Tara's client payload therefore names these fields
`underlying_return_pct`/`upside_excursion_pct`/`downside_excursion_pct`, and both the prompt builder
and deterministic planner convert them by direction before labeling PROFIT/LOSS, MFE, MAE, win
rate, or averages. Records exclude the current-year placeholder and always state `n`. The planner
also excludes a non-zero active partial observation until its inclusive window has finished; while
that row is present it omits engine Sharpe/TWR and derives cumulative return from completed rows so
aggregates cannot silently mix cohorts. A genuinely completed current-year observation is included.
The planner also owns the inclusive display date (`start + (days - 1)`, invariant 0A), so a 6-day Jul 31 window
ends Aug 5. For an arbitrary window (`rowIndexClicked === -1`), the client derives direction from
the non-zero per-year underlying returns instead of trusting `ChartData4`'s unreliable arbitrary-
window direction field. Regression coverage: `tests/test_tara_answer_planner.py` and
`web-react/src/components/chatbotScreenContext.test.js`. The verified context now states both
the selected-history and full-history lookback labels explicitly whenever the Price Chart is
active, so a model cannot describe two visible projections without naming which sample feeds each.

As of 2026-08-01, a loaded-chart request such as "max and min for each year," "highs and lows
year by year," or "best and worst move each year" is a deterministic per-year excursion request.
Tara clarifies the plain-language terms as best move (MFE) and worst move (MAE), then reports the
direction-adjusted intrawindow values and final return for every completed observation, newest
first, with the sample size and median path values. The alias requires explicit per-year scope so
unrelated maximum/minimum questions do not get misrouted. It never substitutes the highest and
lowest end-of-window returns across the sample for MFE/MAE.

The shorter visual commands "show me max and min" and "show me MFE and MAE" mean something
different: they deterministically emit a validated `set_view` action with `show_mfe:true` and
`show_mae:true`, and React turns on those overlays for the already-loaded chart. Singular show/hide
commands can control either overlay independently. The frontend suppresses its concept-guide
auto-open fallback when one of these actions is present, so the guide cannot cover the chart the
user just asked to change. Definitions still open the guide; explicit requests to list per-year
values still use the deterministic value response above.

**Loaded full-history command and chart alignment (2026-08-01).** "Load max years," "use all
available years," and "show the full history" are resolved from the loaded symbol's verified
`full_history_years` screen value (for example, ROST = 40), never from `99`. The latter is only the
tool/API validation ceiling, not a full-history sentinel; using it generated decades of zero rows
before a younger symbol's listing, diluted aggregate statistics, left React state at a value absent
from the selector, and made the browser display the first option (5) while Tara claimed 40. Both
provider loops now override the read to the same loaded symbol/date/duration/direction at the exact
real lookback and enforce the matching `set_view` action. React independently clamps consecutive-
history actions to the symbol's known maximum as defense in depth.

A Tara `set_view` action that loads another symbol in the currently selected market preserves the
opportunity rows. `OppTable` deduplicates identical query URLs, so clearing a same-market list cannot
cause a replacement fetch and previously stranded the table at `Loading ...`. Only an actual market
change clears the rows; that change produces a distinct `OppList4` URL and a real refetch.

Direct lower-panel navigation is also provider-independent as of 2026-08-02. Requests such as
"show me the Trend Chart," "show me the stats," and "open the Price Chart" deterministically emit
an allowlisted `bottom_slide` ViewSpec and React moves the desktop lower Swiper to index 0, 1, or 2.
Explanatory questions still use Tara's concept/guide path. This replaces the former prompt-only
"swipe to slide N" limitation, which could acknowledge a request without changing the screen.

**Guidance-tooltip control (2026-08-04):** Tara deterministically maps dislike/removal wording to
`show_tooltips:false` and confusion about controls/buttons/icons to `show_tooltips:true`. The field
is boolean-validated in the same ViewSpec on the backend and frontend, then applied through
`SetTooltipSW`, the state used by the visible Tooltips switch in the upper-left toolbar beside the
settings gear. Tara names that location after changing the setting. Asking only what or where the
switch is produces an explanation without changing the preference.

When a user names a different ticker without naming another lookback (for example, ADI is loaded at
16 years and the user asks "how does ITW do?"), the target read and load inherit the current
consecutive 16-year setting instead of the tools' 10-year default. The backend enforces this for both
providers and caps the final action to the target card's available completed record when it is
smaller. An explicit N-year or max-history request still overrides inheritance. The canonical
`/v1/analyze/<symbol>` route also resolves the matching market-specific detection pair for custom
lookbacks (`16/14` for the S&P symbol grid), rather than combining `years=16` with the legacy
10-year default floor of `9`, which returned an empty setup list despite valid 16-year patterns.

Ordinal opportunity commands are provider-independent as of 2026-08-01. `TableBox` publishes the
exact rows visible after active-list selection, text filtering, and user sorting back to `App`, and
`Chatbot.js` sends that ordered snapshot (not merely the raw OppList4 order). The appserver parses
direct commands such as "load the top one," "open row 2," and "load the 3rd one on the list" before
either model runs, selects the 1-based row deterministically, validates its ViewSpec, and returns a
`load_opportunity` action. React applies that setup as the equivalent of a row click, retains the
opportunity table's string lookback and PE phase, and highlights the requested visible row. This
prevents prompt segmentation, conversation resets, model counting, or provider choice from making
Tara ask which market when the table already supplies the answer.

TradeWave gateway/viewer windows are inclusive CALENDAR days and count the entry date as day 1. At
the one appserver boundary, the gateway converts public `days_out` to the legacy analytics offset
`daysOut = days_out - 1`; opportunity and stored-pick offsets are converted back to inclusive labels.
The shared API scan-core cache uses its `v2` namespace for this normalized contract, preventing a
warm pre-normalization entry from briefly resurfacing the old offset after deployment.
Thus a displayed Aug 3-Aug 19 pattern is 17 days but every `ChartData4` and ML calculation receives
16, exactly like the React viewer. Finally, `BarChart` now emits one MFE and one MAE array slot for
every year label. An all-zero placeholder uses `null` overlays instead of omitting its entries, so a
pre-history/current-year row can no longer shift real excursion bars onto decades-old labels.

The public 100-Year Pattern is one exact exhibit, not a general indices-market entitlement.
`appserver/appserver/featured_patterns.py` owns its canonical identity: market `5`, SPX, the
latest/current PE+2 September 27 occurrence, 295 inclusive display days (`daysOut=294`), the
completed cohort encoded as the string `pe2-N`, and no cutoff year. `getChartData4` bypasses only
the normal market, date-lock, and years-cap checks when every field matches; every near miss follows
the caller's normal subscription rules. An active partial occurrence remains visible but is excluded
from completed aggregates until its inclusive window ends. Tara resolves book/signature-pattern
requests deterministically before either model provider, loads that same canonical ViewSpec, and
states the completed `n`, entry-year range, historical record, and current-row status.

Signed report links are the second exact-view exception (TW-BUG-0039, owner rule 2026-12-03: the
reader only needs an account, a free account is fine). `web/report_renderer.py` appends
`&s=<sig>` to a Date Range Report's `/app/?o=` link; `shared_pattern_link.py` (repo root, used by
both tiers) signs the five link fields with an HMAC key derived from `APPSERVER_JWT_SECRET`. The
viewer carries the signature only while the view still equals the link and sends `share`,
`share_date`, `share_days` on ChartData4; `getChartData4` then bypasses the market, date-lock and
years-cap checks for that exact view and its current-year Buy & Hold baseline. Any other request
in the market still returns 403 `market_not_in_plan`, which the viewer shows as "Unlock This
Market". Invariant: locked dropdown entries carry their REAL market id (a placeholder id made every
deep-link fetch fail as "symbol not found"). Reports rendered before 2026-12-03 have no signature
until they are re-rendered.

Tara can also compare any explicitly named security with the 100-Year Pattern's dates and PE+2
position. This does not widen the public SPX entitlement. Tara resolves the ticker through the local
`ResolveSymbol` contract, uses descriptive words such as `index` or `crude oil` to disambiguate
cross-market duplicates, and defaults an otherwise unqualified duplicate ticker to the representative
US-stock market when exactly one such match exists. It derives the security's completed PE+2 count
from `StockMetaData` and calls
`ChartData4` with September 27 through July 18 and `comparison_direction=long`. The reply and signed
view action are built only from the effective request and statistics echoed by that response.

**Named periods (TW-TASK-0043, live on dev 2026-12-11, main a8d7f435).** A named period is a
rule-defined window that lands on different dates each year (Santa Claus Rally, First Five Days,
January Barometer, Best Six Months, Worst Six Months / "sell in May", September, Thanksgiving Trade).
- Engine: `appserver/appserver/named_periods.py` (`PERIODS` dict; anchors fixed / nth_weekday /
  last_weekday / nth_trading_day / last_trading_day / holiday, plus offset). Trading days come from
  the symbol's own CSV dates; future seasons use a projected NYSE calendar.
- Route: `/NamedPeriod/<resourceID>/<period_id>/<symbol>/<yrs>[?lead_in=up|down]`. It is separate
  from `ChartData4`, which is unchanged. One row per season; each row carries its own entry/exit
  trade dates and its base close. All Almanac periods use `entry_price='prior_close'`, so the
  return is measured from the close before the window, as Hirsch measures it.
- `lead_in` condition: the lead-in month is the calendar month that holds the base date (for Santa,
  December, measured from November's last close to the close before the window). Up means above 0,
  down means below 0, and a flat season matches neither. Stats and the trend average use only the
  matched seasons. The response echoes `condition` and `request.lead_in`.
- Viewer: `?np=<id>&m=&sym=&years=[&lead_in=]` opens named-period mode: a banner, bars by season, a
  bar click opens that season's own dates, and the trend is lined up at day 0 (the prior close).
- Tara: `tara_named_periods.py`. Invariant: a message that names a period (`match_named_period`)
  skips the quick routes in `chatbot.chat` (follow-up, Study handoff, timing, month rank, belief).
  Otherwise "santa claus rally after a down december" opened Ask a Question. The signed `set_view`
  spec carries `named_period` and `lead_in`.
- 100-Year Pattern timing: while a cycle runs (Sep 27 to Jul 18), Tara says so. After it ends, Tara
  says it only happens in midterm years and names the next start (Sep 27, 2030). The same wording
  applies to "100 year pattern on <security>".
- Phones: a bar tap opens that season's price chart. Press and hold (500 ms) shows the readout
  (main 99166554).
- Moving vs calendar periods (owner 2026-12-11, main eb5464a9). Moving periods (Santa Claus
  Rally, Thanksgiving Trade, First Five Days) follow the trading calendar and use named mode.
  Calendar periods (`calendar` field in `PERIODS`: January Barometer, Best Six Months, Worst
  Six Months / Sell in May, September) are ordinary date ranges: `enterNamedPeriod` in App.js
  loads them as start date + days (Presets year rule, no banner, `?o=` link), and Tara answers
  them through `build_window_study_command(period=...)` with ChartData4 numbers and a normal
  `set_view`. Only a lead-in condition keeps a calendar period in named mode. The viewer table
  `CALENDAR_NAMED_PERIODS` (namedPeriod.js) must match the engine; a pytest pins it.
- Presets menu: a "Seasonal periods" heading lists all 7 periods (`NAMED_PERIOD_PRESETS`),
  run on the loaded market and symbol. The banner closes with an X icon.
- Named trend scale: `trend_paths` rescales each season to 0 (its low) .. 100 (its high) over
  its own window, the same 0..100 scale as `get_consolidated_seasonal_chart2`, so it never goes
  below 0. The chart hides y values like SeasonalChart.

Best-time-to-buy and named-symbol historical-weakness questions use the exact `OppBySymbol` data
behind the desktop Best Waves selector. `OppBySymbol` now echoes the effective market, symbol,
lookback, minimum profitable years, and mode after entitlement clamping. Tara uses the exact Wave
Viewer lookback and cycle mode when querying those rows. She searches Long rows from one week ago
through year-end and selects the highest-Sharpe qualifying row for buy-timing research, and uses the strongest Short row for a
weak-period question, then preflights the selected row with `ChartData4`. A mismatched effective
request produces no action or success claim, and an empty selector is reported as no qualifying
Best Wave at that setting.

**Engine-answered research requests (TW-TASK-0030, 2026-11-17).** `appserver/appserver/tara_research.py`
(`build_research_command`, called from `chatbot.chat()` after the suitability boundary and before
every other shortcut or model route) answers five request classes directly from engine output,
through loopback calls made with the user's own token so plan entitlements apply unchanged. Its
rule is: answer only what was unambiguously asked, otherwise return `None` so the normal path runs.
- **Index screens and ranked screens** ("S&P 500 stocks entering bearish patterns this week",
  "highest win rate over the next 10 days", top-N, hold-length, win-rate/Sharpe/average filters).
  `OppList4` is keyed to ONE entry date, so a window is screened by calling it once per weekday in
  the window (a Monday table already carries Saturday and Sunday patterns; a weekend-dated pattern
  is presented on its first session). "This week" means the days still ahead (the coming week when
  asked on a weekend). The detector is read at the market's band FLOOR from
  `apiserver/market_bands.json` (S&P 500 at 10 years = at least 8 winning years); a win-rate
  ranking reads CONSECUTIVE bands from "won every year" downward (never skipping one) until the
  pool fills or the read budget ends, and then states the lowest record it covers. A hold length is passed as OppList4's `day_range`
  (engine days = display days - 1; `0-0` means NO filter in the engine, so a 1-day hold is not
  screened). Only the short-listed rows are verified with `ChartData4` (`comparison_direction`
  pinned), and the printed record, average and Sharpe are that response's values. Defaults: 10-year
  lookback, 10 rows, 31-day entry window, current calendar year only. Bounds per message: 6 bands,
  40 engine reads, 3 concurrent loopbacks per process (`_ENGINE_SLOTS`). Not screened (returns
  `None`): an unparsed month/quarter/year/season/weekday, negated or two-sided direction wording,
  "lowest/worst" rankings, vaguely bearish wording ("worst", "losers", "avoid") with no explicit side, election-cycle screens, sector words, explicit tickers.
- **Dated symbol studies** ("analyze Apple from now to year end over the last 20 years"): one
  `ChartData4` call with no direction override, so the reply matches what the Wave Viewer shows
  after the signed `set_view`. MFE/MAE labels follow the engine's `Trade Dir`.
- **Same-window comparisons** (2 to 4 symbols, sector words map to the SPDR sector ETFs when the
  text says ETF): every symbol is fetched with `comparison_direction=long` and
  `report_completed_years=N`, where N is the lookback all symbols share, so the ENGINE computes
  each record on the same completed years. If the completed-year cohorts differ, nothing is stated.
- **Date of a pattern's low or high** (the 100-Year Pattern or the loaded pattern, only when one
  clause asks WHEN an extreme happened): `ChartData4` accepts the opt-in query parameter
  `excursion_dates=1`, which adds `entry_trade_date`, `exit_trade_date`, `high_date`, `low_date`,
  `high_day` and `low_day` to every yearly row - the dates of the same extremes the MFE/MAE
  percentages are measured from, and their calendar day number with the window's start date as
  day 1. The parameter has its own redis key suffix; requests without it return byte-identical
  legacy output. The chatbot orders and prints these values; it derives no frequency statistic.
**The engine's echoed `request` is the only proof of what a ChartData4 response describes.** A
date-locked plan (`level_access_hierarchy_free_registered`) is silently given TODAY's window, a
capped plan fewer years, and `OppList4` truncates a free-tier table to
`max_opportunities_loggedin_free` rows BEFORE any direction filter. So every screen row and study
is rejected when the echoed `entry_date`/`days_out`/`years` differ from the ask (the engine's own
Jan 1 -> Jan 2 entry rule is the one accepted shift), and a plan-limited or truncated result is
described as plan-limited, never as "none found". Plan limits are read from the token claims plus
config for wording only; the engine enforces them.
**Security names.** Upper-case tokens are tickers unless they are ordinary English words that
happen to be listed (IT, ALL, NOW, SO: accepted only as `$NOW` or "NOW stock"); currency pairs
(EUR/USD, eurusd) are one instrument. The engine's US name list has about 1,100 ONE-WORD names
that are plain English ("happen", "people", "post", "capital"), so single words resolve only
through the curated `_KNOWN_COMPANIES` map; multi-word names need an exact match with the engine
list (`GetListSymbols`, cached one hour per process). A 4-digit year in a study request returns
`None` (it is one year, not a seasonal study). An unreachable or failing engine returns `None`.
Root cause this replaced: `_ensure_load_named` (tara_gateway.py) rewrites any model reply whose
numbers differ from the ONE loaded setup's headline, which collapsed multi-symbol and
multi-statistic answers to a single announce line. The gateway `/v1/scan` still fetches OppList4
only at a window's first date; it is unchanged here.

**Production failure classes (TW-TASK-0031, 2026-11-17).** A triage of 186 real production turns
found eleven failure classes. The invariants that came out of fixing them:
- **"Show ..." is a chart command only when its object can be a ticker.** `tara_gateway`
  `_plausible_ticker_token` treats capitals inside mixed-case text as an explicit ticker and
  rejects ordinary English words and UI nouns typed in lower or sentence case
  (`_COMMON_ENGLISH_WORDS`). `_question_symbol` uses the same rule, so "show me 100 year pattern"
  is no longer the ticker ME. The view-action guard still replaces a reply that CLAIMS or
  PROMISES an unqueued chart change, and stays strict for load / pull up / switch / set, but
  `_soft_view_request_answered` keeps a clean prose answer to a show/open/see turn (one corrective
  round first) instead of "I couldn't send the complete chart action".
- **Read-tool recoveries never change a number silently.** `_execute_tara_tool` (a) reads a bare
  ISO metal code (XAU, XAG, XPT, XPD) as its listed USD spot pair unless the named market really
  lists the bare code, (b) answers a symbol with NO detected pattern (ROKU) with the engine's plain
  30-day window from today, labelled "not a detected pattern", (c) falls back from the per-symbol
  pattern list to the symbol's current setup in markets outside the five-market symbol grid, and
  (d) reruns a below-band "N of Y winning years" scan at the market's band floor
  (`apiserver/market_bands.json`). Each recovery queues a turn note; `_apply_turn_notes` prepends
  it when the model's prose left it out. `_get` now keeps the gateway's error code and message.
- **AI scores in scans.** `find_best_opportunities` accepts `rank_by` (ai_win_prob, ais,
  pred_return), `min_ai_win_prob` and `min_pred_return`. `_scan_with_ai_scores` asks the gateway
  for `rank_by=ml`, then only sorts and filters the engine's own values; plan, market (US stocks
  and ETFs) and horizon (10-90 days, entry within five days) gates stay in the gateway. When no row
  carries a score the rows stay in historical Sharpe order and the reply must say AI scores were
  not available. A historical average is never presented as PredR. Result-level notices and each
  row's `ai` block survive `_bounded_json` trimming (`_RESULT_NOTICE_KEYS`).
- **Plan gate before any gateway call.** Tara reaches the gateway as the internal `chatbot`
  principal, which is scoped to every market and to AI scoring, so the user's plan is applied in
  `tara_gateway` first (`_plan_scope`, from the same config the engine uses:
  `level_access_hierarchy`, `ml_score_access_mode/levels/userids`). The plan is read ONLY from
  the claims `check_for_token` verified (`g.chatbot_jwt`); `_plan_scope` never decodes a token,
  because the body can carry a forged or borrowed one beside the verified query-string token. No
  verified claims means no market and no AI. Loopback engine calls use `g.chatbot_token`. A scan of a
  market outside the plan returns a plan boundary and names no symbol; an unscoped scan is clamped
  to the plan's markets (and Explorer's row cap); AI ranking is attempted only for a plan with AI
  access on a scored market (0-4 and 11), otherwise the ordinary historical screen runs with a
  stated reason; the investor-funnel stock screen moves to the broadest stock index in the plan
  (Explorer: Dow 30) and an out-of-plan ETF screen stops at the boundary.
- **AI scan scope is stated in the reply.** The gateway fetches by AI Win% only and scores a
  bounded number of rows, so a PredR/AIS ranking or an AI filter carries a deterministic note:
  "among the N setups this scan returned", how many carried a score, and that unscored rows were
  not checked. An empty filter is never reported as "none qualify" while rows were unscored.
- **Required disclaimer.** `chatbot._finalize_chat_response` is the single exit of every answer and
  calls `ensure_required_disclaimer`, so a reply to any advice-shaped question
  (`is_advice_shaped_question`) ends with the exact sentence in `DISCLAIMER_TEXT` whichever path
  produced it. The advice, exit-timing and suitability replies also carry it themselves, after
  the evidence and a "not a forecast or recommendation" line.
- **Date-locked plans.** Where `level_access_hierarchy_free_registered` locks a market's start
  date, Tara's symbol study is re-read from today's date (same hold length) and `update_view`
  refuses any other start date, so the reply and the chart always describe the same window.
- **System prompt notes.** The system prompt is a list of segmented blocks; per-turn notes are
  appended as a trailing block with `_with_system_note`, never by string concatenation. Stops, position size, allocation, "recommend me" and
  "what would you do" are advice however they are worded (`_TRADE_INSTRUCTION_PATTERN`); the
  interrogative exemption covers reading and timing questions only.
- **Advice boundary.** `tara_answer_planner._is_trade_advice_request` matches a personal
  buy/sell/hold/enter decision only; a modal after an interrogative ("how should I read", "when
  should I exit", "what should I look at") is an ordinary question. The advice reply is evidence
  first and one "Your call" sentence last. Exit-timing questions get the window's exit date and
  "no price targets"; "recent" counts as a recency question only when it is about the record.
- **Next checks are runnable.** `_runnable_next_check` only suggests an ask that a deterministic
  route performs (a year question, "show the full history", a lower-panel switch, a Best Waves
  lookup). TradeWave has earnings DATES (Price Chart markers and an estimated next date) but no
  with/without-earnings cohort study; `build_earnings_split_reply` says exactly that.
- **Sector words.** TradeWave has no sector tags. `build_sector_screen_command` answers "tech
  stocks" from the NASDAQ 100 engine screen and says it is a tech-heavy index, not a technology
  list; other sectors get the S&P 500 screen with a plain "not sector-filtered" line and the
  sector's SPDR ETF. It calls `tara_research.build_screen_command`; it does not edit it.
- **Best Waves fallback.** `build_best_waves_command` tries the loaded view's lookback, then 10
  consecutive years, then 5 (labelled as a small sample), and names the setting it used.
- **Screens.** The investor-funnel screen reads each row's completed-year win record from
  `ChartData4` and ends with one short line instead of a fixed 70-word disclaimer.
- **How-to answers.** Watchlist creation steps and the Median Gain definition (median of ALL
  completed years' returns, per `appserver.py` `statistics.median(pctArray)`) are deterministic;
  KB routes were added for "watch list", chart-changed questions, billing/cancel and median.

**Segmented prompt loading + verified loaded-pattern analysis (2026-07-31).** The previous prompt
path appended the entire roughly 89,000-character `chatbot_knowledge.txt` plus up to 30 opportunity rows,
every yearly row, and every `ChartData4.stats` field to every model call. Worse, Anthropic caching
wrapped that whole changing string in one cache block, so changing the loaded symbol or active screen
invalidated the huge prefix. The replacement has three ordered layers:

1. `chatbot.py`'s stable behavior/tool contract is the first system block, with the cache breakpoint
   at its end. `AI_tools_appserver.send_claude_messages` now accepts ordered system blocks and applies
   `cache_ttl` to that explicit breakpoint (`5m` default; `1h` supported). Topic and live-context
   changes therefore preserve the stable-prefix cache, including across tool-loop rounds. Provider
   responses log only the input/cache-create/cache-read/output token counts for operational QA.
2. `tara_prompt_context.py` parses the KB once by `##` heading and selects at most three complete,
   relevant sections (16,000-character ceiling) for the current question. It includes yearly rows
   only for specific-year/bar/outlier/MFE/MAE questions and opportunity rows only for table/list/rank/
   screen questions (maximum 12). The React payload sends a derived-stat allowlist only, and the
   server repeats that allowlist at the trust boundary; raw price levels, moving averages, volume,
   and nested filing history do not enter Tara context. The old `last_price`/`last_price_date` fields
   were removed as well.
3. Live loaded-pattern identity, selected derived stats, exact rank when available, allowlisted screen
   state, and the positively stated calendar-day/short-return fact ledger remain the final dynamic
   block, where they have maximum recency.

**Whole knowledge base in the cached prefix, repairing guards and the one-line model policy
(2026-11-17, TW-TASK-0033).** Layer 2 above no longer gates knowledge. The TW-TASK-0032 eval showed
that 46% of non-helpful answers had the fact in the KB but not in the three routed sections, so
`chatbot.build_system_prompt` now puts the WHOLE `chatbot_knowledge.txt` at the end of the stable
first block (`_KNOWLEDGE_BLOCK`, after `_ANSWER_QUALITY_RULES`). That block is byte-identical for
every user, screen, plan and question, so both providers read it from their prompt cache (about
42.6K Luna tokens, `cached_tokens` equal to the full prefix from the second call per cache shard).
`select_topic_knowledge` and its routes remain in `tara_prompt_context.py` as a tested library but
are not called by the prompt builder. The live block now always carries the loaded pattern's yearly
rows (with MAE values even when the overlay is hidden), `TODAY` (the market date), and a verified
`USER PLAN` block from `tara_gateway.plan_context_lines()`, which reads the same verified claims and
config tables as the tool-level plan gate (`_plan_scope`); it informs wording only, enforcement is
unchanged.

Guards keep their contract and change their remedy. `tara_gateway.repair_view_contract` removes only
the sentence that claims or promises a view change the turn cannot prove (or an action Tara does not
have, such as creating a calendar event) and keeps the rest; a reply that is nothing but such a claim
still fails closed. A present-tense description of the loaded screen is allowed when no action is
queued. `_ensure_load_named` still states the loaded setup's own record first when the reply quoted
another one, but keeps sentences that explicitly belong to another symbol, lookback, duration or
entry date instead of collapsing the reply to one announce line. `repair_investor_contract` removes
a directive or forecast sentence and guarantees the suitability boundary sentence; the required
disclaimer floor in `_finalize_chat_response` is unchanged. Both provider loops share one tail,
`_finish_tool_reply`.

Deterministic routes are narrower: `tara_answer_planner.question_exceeds_canned_scope` sends compound,
troubleshooting, count/limit and options questions to the model (advice-shaped and AI-value turns keep
their deterministic replies); the direction-flip detector ignores turns that merely contain a direction
word; the investor funnel is skipped for definitions and how-to questions; a comparison with no dates
runs on the loaded window or the next 30 calendar days and says so (`tara_research._DEFAULT_COMPARE_DAYS`).
`tara_gateway._apply_user_stated_request` fills ENGINE ARGUMENTS the user stated and the model omitted
(lookback, "next N days", US listing for a bare ticker, the viewer's lookback on a re-read of the
loaded symbol); it computes no statistic.

**Engine replies with a validated model lead, lists rendered in code (2026-11-17, TW-TASK-0035).** A
deterministic route runs first, owns every number, plan gate and chart action, and its reply is sent
to the user WORD FOR WORD. When `tara_gateway.DRAFT_REWRITE_ENABLED` is True (it is **False by
default** and stays off until the phase B design is re-reviewed), `chatbot.chat` calls `finish_draft`
and the model may add ONE thing: a short lead above the engine reply that answers the question
directly (`tara_gateway.engine_reply_with_lead`; one call, the same tools and cached prefix,
`tool_choice` none, the engine reply shown in the last user turn). `tara_draft_lead.validate_lead`
checks the lead clause by clause against the engine reply: every number with its sign and percent
mark, every date, direction word, statistic name, superlative, sector word and "full / only" claim
must stand together in one clause of the engine reply on a line that names the same symbol; a count
must equal the number of engine rows; a symbol must be in the engine reply; nothing may come from the
user's message, the transcript, the knowledge base or the model's knowledge; advice, forecasts,
inferences, action claims and any mention of the draft are refused. A lead that fails, a provider
failure or a refusal sends the engine reply alone; a missing credential is still raised. The engine's
chart actions are never touched. Never given a lead (`draft_is_rewritable`, call sites that keep
`finish`): the suitability boundary, the investor funnel, replies that are only a plan /
AI-entitlement / date-lock notice, table row loads and one-action view commands. The engine replies
inside both provider loops (investor screens, weak-symbol study, live-data boundary, exclusion-report
notice) use the same path (`_intent_prelude`). The first design (commit 8ff5a607) let the model
rewrite the whole reply behind a guard that only checked that each number existed somewhere; an
independent review showed it accepting symbol swaps, sign flips and dropped rows, and none of it
remains. Tests: `tests/conftest.py` runs every Tara test with the lead path ON and a hostile model
(`HOSTILE_LEAD`), so the route tests prove the engine reply reaches the user unchanged;
`@pytest.mark.tara_rewrite_off` pins the shipped default (no provider call on an engine route) and
`@pytest.mark.tara_draft_rewrite` lets a test drive the lead itself. The review probes are regression
tests in `tests/test_tara_engine_drafts.py` with `tests/fixtures/tara_review_probes_20261117.json`.

Lists are rendered in code on the model path. A scan result carries `rendered_list` with a token
(`[[TW_LIST_1]]`, `[[TW_LIST_1:K]]`, `[[TW_LIST_1 rows=2,5]]`); each row prints the engine's own
`stats.sharpe_ratio` (never the headline's one-decimal copy) and short rows say "avg short-side
return". The gateway expands tokens (`_expand_rendered_lists`) and replaces model-typed versions of engine rows
with the engine rows in engine order (`_enforce_rendered_rows`); opportunity-table screens read each
shown row's win record from ChartData4 (`_attach_win_records`). A scan no longer queues a market-only
`set_view` unless the user asked for the table or a group change (`_append_market_switch(...,
user_text)`), which supersedes the "queues a `set_view {market}`" sentence in the 2026-06-21 note
above.

Reply endings (TW-TASK-0035 polish): the exact disclaimer is always the last sentence
(`disclaimer_last` in `_finalize_chat_response`; the no-change note is inserted before a closing
disclaimer), the note "I haven't changed the chart." is added only when a removed sentence claimed or
promised a change (a removed description of the screen gets none), and a sentence that only pointed
back at a removed one ("That's ...") is removed with it.

Loop dead ends: one request for a missing chart action, then an answer in words is accepted and the
finish step states that nothing was changed; when the rounds run out one closing request is sent with
`tool_choice: {"type": "none"}` (tools unchanged, so the cached prefix is reused); a reply that
collapses to a one-line remnant after claim removal is corrected once. `AI_tools_appserver` raises
`AnthropicRefusal` for `stop_reason: "refusal"` or an empty answer on text-only calls, so the report
turn and the no-tools path retry on the fallback provider (Haiku 5.5 has no server-side fallback).
Live context additions: `ai_live_context_lines` (server scorer values, only when
`ai_scores_entitled()` and the screen reports AI scores available), `_current_year_bar_state`
(upcoming / entry day / active day k of n / completed), `plan_ladder_lines` (markets per plan and the
market count, from config), labelled stat keys (`Sharpe Ratio2` is TWR). Research templates: a
January 1 start is studied from January 2 with the END date kept (`tara_research._january_first`,
matching the engine's own rule in `ChartData4`), a lookback whose current-year window is already
complete is read one year shorter so n equals the lookback asked for (`_study_for_lookback`), a
comparison loads the stronger record, an ambiguous bare coin code resolves to the listed
`<CODE>-USD` pair (`_crypto_pair_alias`), a sector screen on a plan without that index uses the
widest stock index the plan includes. Injected lines follow the reply's language
(`reply_language`, `_no_change_note`, the neutral `_announce_line`). The daily pick's live track
record summary now reaches the model (`_briefify` keeps `live_track_record`).

Model policy: `tara_runtime_policy.ACTIVE_POLICY` names one row of `POLICIES` (`luna`, `haiku55`,
`sonnet55`). Changing that one line switches the primary; `chatbot.chat`, the report-explanation turn
and `portfolio_scenarios` dispatch on the provider, the other provider becomes the fallback, and
`AI_tools_appserver.send_claude_messages` sends the Claude 5 request shape (adaptive thinking,
`output_config.effort`, no sampling parameters, no caching beta header) for `claude-*-5*` ids only.
`tests/test_tara_runtime_policy.py` and `tests/test_tara_openai_canary.py` pin the active policy
and must change in the same commit. **Active policy: `haiku55`** (Haiku 5.5 primary, Luna fallback;
owner decision 2026-11-17; `POLICY_VERSION` `tara-model-policy-v3`). Switching back to Luna or up to
Sonnet 5.5 is the same one line.

Claude-primary specifics: the stable prefix (about 70.9K Claude tokens) is cached with the 1-hour
TTL (`chatbot.CACHE_TTL`, `cache_control` on the first system block only); a fallback Claude keeps
5 minutes. Measured on Haiku 5.5: a cold question costs about $0.015 (one 1-hour cache write) and a
warm one about $0.002; the 1-hour write costs $0.005 more than a 5-minute write and saves a $0.009
rewrite every time traffic pauses for 5 to 60 minutes, which is the normal case at current volume.
A Claude refusal (`stop_reason: refusal`) or an empty first answer raises `ProviderNoAnswer` and the
turn is retried on the fallback provider through the same plan gate and disclaimer floor. A missing
`ANTHROPIC_TOKEN` raises `AnthropicConfigurationError` and is never masked by a fallback, like a
missing `OPENAI_KEY`. Every reply passes `normalize_reply_markup` (Markdown to the `<b>`/`<i>`/`<br>`
subset) in `_finalize_chat_response`. Activation: `ops/activate_tara_release.sh` reads the expected
`provider=... model=...` from the release's own policy for its live gate and still aborts on any
fallback; `ops/smoke_tara_model_bound.py` expects the policy's primary provider;
`ops/verify_tara_release.py --check-credentials` requires `OPENAI_KEY`, `ANTHROPIC_TOKEN` and
`TARA_GATEWAY_KEY` for every policy.

Measured with the real tool-enabled prompt and representative loaded/screen questions, model-bound
system content fell from roughly 117K-121K characters to 31K-34K characters (about 72%-74% smaller;
character count, not a token estimate). Live dev provider usage then confirmed the cache boundary:
the first identical knowledge request created 8,854 stable-prefix cache tokens; the next read all
8,854 with zero cache creation. A later KB-suffix edit still reused those same 8,854 cached tokens.
An explicit request such as "analyze this pattern," "how strong is this," "what stands out?," or
"what do you think of this opportunity?" does not call the model when the referenced pattern is
already loaded. `tara_answer_planner.py` now uses an intent-focused evidence read rather than one
generic metric dump. As of 2026-08-01, broad analysis is a compact decision brief: exact inclusive
calendar window; cohort type, year span and `n`; direction-adjusted hit rate, gross mean and median;
Sharpe explicitly labeled as cross-year ending-return consistency; average winner/loss payoff;
median MFE, median MAE, worst MAE and worst ending result; one material current/robustness issue;
one targeted next check; and a gross-cost/non-forecast scope line. MAE is described as the adverse
move from entry, not peak-to-trough maximum drawdown, and Tara never converts MFE/MAE into a target
or stop. Missing excursion fields stay missing rather than becoming a false `0%` path claim.

For an eligible US-stock/ETF user, that deterministic brief now adds a server-derived,
current-condition ML section. The browser cannot supply or override this evidence: `chatbot.py`
removes any incoming `wave_viewer.ai_analysis`, then calls the scorer callback registered in
`current_app.extensions['tara_ai_analysis_context']`. The callback reuses the web product's
`_ml_check_access`, `ml_score_resource_ids`, daily Redis keys, and ML scorer. A 10-90-calendar-day
pattern receives a like-for-like AI Win Probability, PredR, and PMFE in Tara's prose. AIS is
the model-provided predicted-return percentile (AI Return Rank), not a probability
or an overall confidence score. It remains available in the opportunity table and
its dedicated explainer. Tara compares AI Win
Probability with the historical win rate only because both describe the exact same window. These
names remain distinct: the former is a current-condition model estimate and the latter is the
observed share of profitable completed years.

TradeWave supports both scorer contracts. V2 provides exact-window scores through 90 calendar
days using its 59-feature models and metadata-free `/score` response. V3 provides the 62-feature
contract, complete scorer provenance, and recalculated duration comparisons. Feature construction
remains entirely inside the scorer. In `auto` mode TradeWave detects the contract from `/health`;
operators can pin either version with `TW2_ML_SCORER_MODE=v2|v3`.
Metadata discovery uses a shared Redis single-flight lock scoped to scorer URL and mode.
Validated identity retains its 60-second cache lifetime; unavailable/invalid health
responses receive a separate five-second retry cooldown. A 30-second recent-outage
marker allows one recovery probe while peers immediately retain unavailable status.
Healthy cold callers wait at most 3.5 seconds, then return unavailable rather than inventing scores or reading
unverified stale scores. The ten-second lock expires if its owner fails. This prevents
a scorer outage from causing a metadata timeout per scan (TW-BUG-0024); API quota,
entitlements, rate limits, and complete scan-core caching remain unchanged.

Checkpoint profile validation compares the qualifying historical combination set as well
as model inputs. Owner clarification on September 22: an exact break-even is a long win
and a short loss. Preserve the original unrounded sign; rounded display zero is not proof
of an exact break-even. TW-BUG-0013 records a stored-versus-recalculated LRCX discrepancy;
the earlier interpretation that long-side `>= 0` was wrong is retracted. Keep the integrity
guard while tracing the stored observation and data lineage.

For a window longer than 90 calendar days, Tara requests bounded 30-, 60-, and 90-calendar-day
readings from the same entry date and direction and presents them as an `AI-calibrated outlook`.
The copy leads with the available probabilities and predicted returns, identifies which horizon has
the highest probability and predicted return, and pairs them with the complete-window historical
analysis without negative limitation-led language. The legacy scorer still accepts the
analytics-engine offset, so `tara_ai_analysis.py` converts those
inclusive calendar labels to `daysOut=29/59/89`; it never adds a day to an end date. Independent
tiers are requested in parallel and cached under the same daily keys as the opportunity table.
Current-condition scores are suppressed more than five calendar days before entry so inputs are
not presented stale, and a new entry-time score is not calculated after entry because post-entry
data would contaminate the pre-entry comparison. Missing/provider-failed results remain unavailable,
never numeric zero. The historical brief remains available if enrichment fails.
The AI panel explains that estimates combine historical patterns with current market
data. Future-entry and after-entry notices explain why current inputs cannot represent
a distant future or past entry; the future notice states the five-calendar-day window.
When all checkpoints are unavailable, desktop and compact panels show only the reason
instead of empty tables. Partially available/loading checkpoints stay visible. Buy & Hold uses the same after-entry
explanation. This is presentation only; see TW-BUG-0012 for implementation status.

AI-horizon why-questions are also deterministic. `tara_answer_planner.py` recognizes variants such
as "why does AI only do the first 90 days?" and explains that the models are trained and calibrated
for 10-90-calendar-day seasonal horizons, then shows how the 30/60/90 current-condition outlook and
the complete-window historical record fit together. This route runs before provider selection and
does not wait for a scorer call.

Exact-window/scoring-horizon questions take this route before metric definitions,
including spelled-out short durations such as "my exact nine-day window." A 1-9 day
historical pattern keeps its selected length while its separate AI checkpoint uses
the 10-day model minimum. Direct requests for a displayed AI percentage trigger the
same server enrichment as pattern analysis and name each returned horizon. Missing
chatbot context must not be described as proof that the website has no score. Zero
is a valid score; an unavailable value remains absent. Methodology questions run
before the investor screening funnel, with or without a selected pattern, and explain
the engine's completed sample and directional win-rate definition without proposing
a shortlist. The initial "Explain this selected AAPL pattern" QA wording is also a
full analysis intent, so its AI context is retrieved before the explanation.

When a chart pattern is loaded, terse commands such as `analyze`, `analyze this`, and `analyze it`
are deterministic analysis intents. They must take the same enriched brief path as `analyze this
pattern`; they do not fall through to an LLM provider or return its older generic summary.

Tara also owns two deterministic product-education intents. Seasonality-value prompts (`convince me
I should use seasonality`, `why should I use seasonality`, comparisons with normal indicators) use
the loaded pattern as a concrete demonstration: exact inclusive calendar window, observed record
with `n`, flexible 10/12/15/20/25/maximum-history testing, historical base rate versus the separate
AI Win Probability concept, and visible guide links. Strategy-building prompts (`help me come up
with a winning strategy`, `turn this into a testable strategy`) produce a positive research process:
fixed rules, robustness across history/date/hold/PE cohorts, payoff and MFE/MAE failure evidence,
current-condition context, and unchanged forward tracking. Both routes bypass the model and live ML
scorer so the answer is immediate, stable, HTML-card formatted, and cannot regress into a defensive
essay. They do not claim Sharpe demonstrates statistical significance or above-chance results.

Recent comparisons use the latest five completed observations versus the earlier non-overlapping
sample, and are phrased descriptively ("weaker in this sample"), never as proof of regime decay.
The React context also labels a loaded window `scanner` versus `user_defined`; scanner-selected
analysis discloses that its in-sample statistics are selection-sensitive because the opportunity
engine searched many candidates. Gross results disclose unmodeled execution costs/taxes and, for
shorts, borrow costs/dividends owed. Focused follow-ups such as "has it weakened recently?," "what's
the catch?," "is one year carrying it?," "why is it short?," a specific historical year, and "why
does it rank here?" return only the requested evidence slice. Break-even rate, cumulative compounding,
dispersion and streak detail are no longer forced into every broad answer.

The same planner labels PE-cycle samples as cycle observations rather than consecutive years, uses
the direction-specific live Trend score, and translates Trend Alignment into the concrete comparison:
roughly the last one to two weeks of price movement versus the loaded seasonal direction (upward for
a long, downward for a short). `Aligned` means recent movement confirms that direction; `Against`
means it has not been moving strongly in that direction; `Neutral` means no clear confirmation.
This is current-momentum context, not a historical pattern score or forecast. `ChartData4` and
`StockScoreBatch` carry an explicit score-availability bit; a provider/configuration failure is
rendered as unavailable rather than the legacy numeric `0` fallback. During rolling deploys, a
legacy all-zero current/prior score set without the bit is also treated as unavailable. The planner
also explains when TWR materially exceeds Sharpe. TWR applies the Sharpe-style
return-to-dispersion calculation to each completed observation's direction-adjusted MFE rather than
its ending return; it does not use final close-to-close gains/losses. When a losing finish first had
meaningful favorable MFE, Tara surfaces the year, MFE, final result, and giveback so an endpoint-only
record cannot hide exit sensitivity. It also flags an
estimated earnings date inside the current occurrence, and states whether the selected-history and
full-history normalized seasonal curves support or oppose the loaded direction. React derives only
those closed-vocabulary curve-direction labels (`supports` / `against` / `flat` / `unknown`); the
0-100 curves and raw prices never enter Tara's payload. A loaded "should I trade it?" request is also
handled deterministically: Tara says she can evaluate but not decide the trade, gives the strongest
historical support and counter-signal, and includes the disclaimer. All analysis is explicitly
historical, makes no forward claim, and is not a trade recommendation. Questions about a different
symbol stay on the policy/tool path, but an explicitly named ticker is authoritative over the loaded
chart and pronouns. A bare cross-symbol request inherits the current consecutive lookback; the tool
layer caps it to the target symbol's `StockMetaData` history, forces the read and view action to the
same effective lookback, and anchors the recurring setup to the current occurrence year.
`/v1/analyze/<symbol>` passes the matching market-specific `year1` and `year2` detection grid pair,
so a non-default lookback cannot silently resolve through the legacy 10-year band. Investor-grade
outperformance remains a declared gap:
Tara must not claim that a long window beats buy-and-hold until the same-security and market
benchmarks are passed with verified matching cohort, exposure and return semantics.

Trend score level and Trend-arrow movement are separate facts. For a Long pattern, alignment uses
the current Trend Long score; for a Short pattern, it uses the current Trend Short score. The arrow
compares that score with its previous available reading: green up means higher, red down means
lower, and white/gray horizontal means unchanged. Therefore an Aligned score such as Trend Long 69
can correctly have a red down arrow. Tara handles arrow questions deterministically and must never
translate a red arrow into `Against` or bearish meaning when the current score remains Aligned.

As of 2026-08-01, broad loaded-pattern analysis also separates three contexts that must never be
blended: the aggregate cohort, an individually selected historical Price Chart year, and the dated
current/next occurrence. Tara labels a historical chart year as one path, names that year's PE
phase, and states that the aggregate statistics are not statistics for that one year. Occurrence
timing is derived from the literal inclusive CALENDAR window: upcoming replies give the exact start,
days until start, and inclusive end; active replies give the calendar day within the window, end,
and days to end while excluding the partial live row; completed replies state whether the finalized
entry-year row is present in the completed `n`. Occurrence status never shifts a weekend entry to
Monday. Reminder delivery may move separately, but the analytical window does not.

Direct lower-carousel commands are deterministic UI actions: Trend Chart, Pattern Stats (formerly
Wave Stats; both names and “show me the stats” route there), AI Scores, and Price Chart map to the semantic
`bottom_slide=trend_chart|wave_stats|ai_scores|price_chart` contract. `DesktopLayout` owns the
physical Swiper indices and acknowledges the exact semantic slide before the signed action can
complete. These commands do not reload the symbol or clear the opportunity table. Concept questions
such as “what does the Trend Chart show?” remain explanations and do not move the viewer.

PE context is anchored to the occurrence's ENTRY year, including a cross-year window that remains
active in January. With consecutive years loaded, Tara identifies that occurrence phase and suggests
the exact same symbol/direction/date/duration in the matching PE cohort. With a PE cohort already
loaded, she suggests the exact same window in consecutive years for broader context. A non-current
phase explicitly names both the occurrence phase and the current year's phase; a loaded-cohort versus
occurrence-phase mismatch is flagged rather than rationalized. Every compact PE label includes its
plain-English phase (for example, `PE+2 (midterm)`), and a loaded PE sample converts observations to
its calendar footprint: 10 contiguous PE+2 observations represent a 40-calendar-year cycle lookback,
not 10 consecutive years. The suggested comparison is an explicit user-invoked link. React dispatches
that link through the same cycle transition used by the Wave Viewer selector, so switching to the
matching PE phase or back to consecutive years preserves each view's saved date and lookback. Tara
never says the alternate cohort is stronger or weaker until it has been loaded. Any comparison must
preserve the exact inclusive window and state `n` for both cohorts. Regression coverage includes
current matching PE, non-current PE, mismatched PE, upcoming, active, completed, cross-year active,
historical-price-chart, PE-span, and cycle-action cases in `tests/test_tara_answer_planner.py` and
`web-react/src/components/viewerCycleState.test.js`.

The same evidence brief is rendered as semantic HTML rather than one `<br>`-joined paragraph.
`tara_answer_planner.py` wraps each labeled line in a `tara-analysis-section`; `Chatbot.css` gives
those sections spacing, a subtle theme-aware surface and border, a separate accent-colored heading,
tabular numerals, and a quieter scope/disclosure treatment. This keeps the detailed analysis
scannable inside the narrow desktop chat column without removing the evidence the user requested.
Other short Tara answers retain their compact normal message rendering.

**GPT-5.6 Luna release policy (2026-08-04).** Deterministic planner answers still run first and never
enter a provider route. Every remaining model-bound turn starts on the tracked primary provider and
model (OpenAI `gpt-5.6-luna` when this was written; since TW-TASK-0033 the primary is `claude-haiku-5-5` and Luna is the fallback, see the 2026-11-17 paragraph above). `tara_model_router.py` contains no authenticated-user bucket,
percentage canary, or environment default. `TARA_OPENAI_CANARY_PERCENT` is retired and absent during
normal operation. Missing `OPENAI_KEY` or an invalid tracked primary policy fails deployment
preflight and does not silently select another model. `openai_tools_appserver.py` uses the stateless
Responses API (`store:false`) with `gpt-5.6-luna`, low reasoning effort, low text verbosity, a bounded
2,048-token output ceiling, and an explicit cache breakpoint at the end of the same stable prompt
prefix used by Anthropic. Four stable cache-key shards share that prefix without concentrating all
requests on one routing key.

`tara_gateway.run_chat_with_openai_tools` carries Responses function calls and outputs forward
explicitly but executes them through the same `_execute_tara_tool` path as Haiku. Thus gateway reads,
OppList4/table interception, result trimming, ViewSpec validation, UI actions, and the final truth
guards do not vary by model. A classified OpenAI request, API, connection, or adapter failure discards
unreturned local UI actions and retries the full turn on Haiku; configuration failures do not fall
back. Tara exposes only the usual generic error if both runtime providers fail.
Question-log rows record `deterministic`, `openai`, `anthropic`, or `anthropic_fallback`, while provider
usage and turn-completion logs contain the actual provider, exact model, token/cache counts, and safe
failure category but no prompt text or provider response body. `/chatbot/runtime-fingerprint` and
`ops/verify_tara_release.py` expose only the release SHA, tracked model policy, prompt and planner
hashes, frontend bundle hash when supplied, and non-secret configuration hash.

**Gateway restart/service-login invariant (2026-08-01).** The gateway keeps both
`SERVICE_API_KEY` and its downstream appserver JWT in process memory. A manual appserver-only restart
once loaded the current secrets file on the appserver while the long-running gateway retained an
older key; `/healthz` remained 200, but every Tara read failed at `/login/api` and the model replied
"temporarily busy." The tracked `tradewave-apiserver.service` now has
`PartOf=tradewave-appserver.service` plus ordering after it, so an explicit appserver restart also
restarts the gateway. Its `ExecStartPost` runs a fresh, credential-safe `_get_token()` canary; a key,
HMAC, database-row, or endpoint mismatch now fails service activation instead of presenting a false
healthy state. The existing deployment path already restarts APP then API/MCP; this closes the manual
restart gap.

**Research-question knowledge (2026-11-16, TW-TASK-0028):** Five small `Research Requests:`
sections in `chatbot_knowledge.txt` cover Michael's 20 screening, date/cycle, evidence,
event and action prompts. Specific routes precede general definitions within the existing
three-section/16,000-character budget. Failed-year queries explicitly request annual receipts.
Three early deterministic capability replies for earnings exclusion, detrending and calendar
writes run before report/model/investor/view shortcuts to prevent answering a different request.
These are grounded workflows, not new tools: they preserve universe/ranking/hold/sample,
distinguish MAE from peak-to-trough drawdown, and require matched AI/history horizons.
Moving-event studies, personal-watchlist retrieval, earnings exclusion, detrending and
calendar writes are not enabled by KB text. Tara must name the current boundary and offer
only a supported alternative. Existing published-list commands remain separate.

Regression coverage: `tests/test_tara_prompt_context.py`, `tests/test_ai_tools_prompt_cache.py`, and
`tests/test_tara_answer_planner.py`, plus `tests/test_tara_openai_canary.py` for routing, request,
cache-breakpoint, and shared-tool-loop behavior.

(Source: `appserver/appserver/{chatbot,tara_prompt_context,tara_answer_planner,tara_gateway,AI_tools_appserver,openai_tools_appserver,tara_model_router}.py`,
`web-react/src/components/{Chatbot,chatbotScreenContext,BarChartPopup,GettingStartedPopup}.js`,
`apiserver/{auth,tiers,provision_chatbot_key}.py`, `config.py`, `docs/TARA_GATEWAY_INTEGRATION.md`; dev .176.)

---

## 8. Deploy / ops / cron

**Staging/production deploy = `bash ops/deploy.sh {staging|prod}`** from dev after
full release qualification. Per env: pre-flight (`TW2_PUBLIC_HOST` set on both
boxes, else abort) -> per tier `git pull --ff-only` + `pip install -r
requirements.txt` (mandatory - a missing dep crash-loops workers into a 502) +
web-box `ops/migrate.sh` + idempotent lifecycle cron install + affected service
restarts + `is-active` -> exact React symlink-swap -> nginx reload. Full detail
+ restart-matrix: `ops/OPERATIONS.md`.

**Git/dev invariant:** agents promote commits, never arbitrary dirty files. Every Codex
or Claude task uses a dedicated current-main branch/worktree and pushes its intended
commit. Ordinary completion uses the fast dev loop: focused affected-surface tests, one
required build, a short final activation lock, a live smoke of the changed behavior, and
a non-forced main update. Full regression, release manifest, staging inventory, broad
account-tier gates, snapshots, and rollback rehearsal begin only when staging is requested.
Claude and Codex may develop concurrently; only the brief dev activation and environment
promotions are serialized. `/home/flask` is operational, not a scratchpad. Canonical
procedure: `.claude/skills/tw-git-release-workflow/SKILL.md`.

**Dev React activation invariant:** the Flask app resolves its React index from the
repository root selected by `/home/flask/.tw2-app-current`. A fast-dev activation must
therefore point `.tw2-app-current` at the complete candidate root and restart
`tradewave-web`; changing only `/home/flask/web-react/build` can leave the running app
serving an index that references missing or stale bundles. Keep the convenience build
symlink aligned with the candidate, but never treat it as the runtime switch by itself.

**Learn section generator (TW-TASK-0027, 2026-11-11):** `site/generate_learn.py`
resolves content, templates and `config` from its own checkout (dev follows
`.tw2-app-current`; staging/prod follow `/home/flask`), writes `/var/www/tradewave/learn/`
(override `TW_LEARN_OUTPUT_DIR` for tests), and groups articles by frontmatter
`category` into the CATEGORIES list. Optional frontmatter `video` renders a
youtube-nocookie embed plus VideoObject JSON-LD; `faq` renders a visible FAQ plus
FAQPage JSON-LD. Only articles whose `author` names Sacchitello carry Michael's
creator byline; all others are credited to TradeWave Research. A static Learn change
activates by running `generate_learn.py` then `generate_seo_files.py`; no restart.

**Coordination/release-state invariant:** `/var/lib/tradewave/release-state/` is
initialized by `ops/init_release_state.sh` as `flask:flask` mode `0750`.
Routine dev uses only the atomic `dev-activation.lock`, acquired after testing/building
and held through the brief ref check, activation, changed-behavior smoke, main update, and
parity proof. A full named manifest is created only for staging/production qualification
and then records ownership, immutable artifacts, broad gates, target drift, approvals,
snapshots, and rollback.

**Tara immutable app release invariant (2026-08-04):** a scoped Tara-only backend promotion uses
a clean detached worktree under `/home/flask/.tw2-releases/<sha>` and atomically points
`/home/flask/.tw2-app-current` at it. Systemd drop-ins make both `tradewave-appserver` and its coupled
`tradewave-apiserver` load that exact source tree. `ops/activate_tara_release.sh` snapshots the prior
source/config/unit state, runs fail-closed credential and fingerprint checks, performs deterministic
and model-bound live gates, and writes tested rollback and roll-forward scripts. The dirty developer
checkout is never reset, stashed, switched, or used as the artifact. For a backend-only Tara diff,
the active React artifact, homepage, 100-Year Pattern page, and nginx configuration remain untouched.

The APP deploy pre-flight enforces the supported low-traffic environment baseline
of 2 CPUs / 4 GB for both staging and production. Production approval for that
baseline was recorded by the owner on 2026-08-03. Capacity scales above the
baseline in response to observed traffic. Host, identity, clean-tree, disk,
service, route, and post-deploy health gates remain enforced in every environment.

**React deploy = SYMLINK SWAP** (NOT a dir copy, NOT git pull): `build` is a
symlink to `releases/build-<commit>`; deploy rsyncs to a new release dir then
`ln -sfn`; `build-previous` = instant rollback (`ln -sfn "$(readlink build-previous)" build`).
(`ops/deploy.sh`, `project_tw2_react_deploy.md`.)

**Environment favicon = a root static artifact, not an environment-specific React
bundle.** `ops/regen_site.sh` publishes `/var/www/tradewave/favicon.png` from the
explicit `TW2_ENV` mapping (dev white, staging black, production brand colour), and
`ops/assemble_developer_portal.sh` applies the same mapping to the developer portal.
Every surface already links the root-relative `/favicon.png`.

**TW1->TW2 sync = temp-key pattern:** dev pushes its TW1-authorized key to the
target web box, the target rsyncs FROM TW1 prod (`10.0.0.40`) over the VLAN, key
is shredded on exit. Used by `migrate_smn_content_from_tw1.sh` (`/var/www/smn/`),
`migrate_scorecard_from_tw1.sh` (`featured_history.json`), `ops/sync_content_from_tw1.sh`.
**The only genuine file-sync from TW1 is `featured_history.json`** (TW1
`/home/flask/blog/` -> TW2 `/home/flask/site/data/`); the home/scorecard/ticker/
daily-pick content is GENERATED by TW2 (needs the appserver, hence the api_key
prereq). See `project_tw2_content_sync.md`.

**Crons** (web box flask crontab): SMN pipeline (select 02:00 / queue 03:00 /
always-on processor), security pages, `home_opportunities.py` (00:04),
`generate_home_page.py` (07:00), `generate_scorecard.py` (every 10m, 09-16),
`m_daily_ai_pick_social.py --send` (07:10 weekdays, after the homepage writer),
`m_daily_pick_close_social.py --send` (03:00-06:59 UTC Tue-Sat, only after
the appserver EOD completion marker, no post when nothing closes),
`update_news_quotes.py` (every min), SMN emails, daily-AI-pick email,
`web/mailerlite_lifecycle.py --limit 15` (every minute), `expire_trials.py`
(04:15), appserver EOD `update_client2.py` (03:05-05:05 UTC Tue-Sat after the
keyprovider's 20:03 ET EODHD load), ticker regen (02:00 + hourly 09-16).
**Price files must be re-copied whole every week (TW-BUG-0041, 2026-12-09):** `update_client2.py`
only APPENDS new days, but the central price server (keyprovider, intranet 10.0.0.30) re-adjusts each
symbol's whole history (splits, dividends) and keeps old years an app server may have lost. An
append-only copy drifts: unapplied splits (fake crashes) and short history (the centrally built opp
table promises years the chart cannot show). `data_updater/full_price_sync.py` replaces every resource
CSV with the server's whole file on Saturday 08:15 UTC under the same `update.lock`
(`ops/install_eod_cron.sh`), and clears the 11.5-day `spbd_*` price cache for changed symbols.
The MailerLite worker takes a Postgres advisory lock, reclaims ten-minute stale
claims, and is a no-write operation unless production explicitly enables it.
The X worker is also inert outside production and until its independent outbound
flag is enabled. Routine deploy installs both workers' canonical cron entries.

**ETF catalog and update-source alignment (verified 2026-09-09):** the nightly
updater reads resource `11` from `/home/flask/data/ETF_symbols.csv`; the central
production data server (`104.238.214.253`, SSH 4369) uses the same path to select
its ETF downloads and serves `/home/flask/data/csv/ETF/<symbol>.csv`. Catalog row
counts and modification dates do not prove parity. Dev and the production app
had an identical 432-symbol catalog, while the central data server and dev scorer
had a different 432-symbol catalog. Only 271 symbols overlapped, accounting for
all 161 `source_missing` results and the 62.7% ETF coverage failure.

Afshin selected the production data server's catalog as dev's authority. Dev's
catalog now has SHA-256
`68a92368113f4cc1f9186fe93805d9fe06e8e65168153926e7e5595b8f596c56`.
The replaced file, 193 MB ETF price backup, and verification are retained at
`/var/tmp/etf-catalog-alignment-20260909/`. The normal updater refreshed 153 ETF
files: all 432 were available at the source and 424 reached September 8 (98.1%,
passing the unchanged ETF policy); eight retain older source terminal dates.
The production app's divergent catalog was inspected only and remains unchanged.

For an authorized catalog replacement, back up the catalog and affected prices,
coordinate with the EOD update lock and brief dev activation lock, swap the exact
validated catalog atomically, and invalidate only Redis DB 0 `list_symbols_11`
and `group_symbols_11`. Verify the authenticated live `GetListSymbols/11` response
against the installed file. A scoped ETF refresh must write diagnostics outside
the authoritative nightly marker; the full US/ETF update must still validate the
current completed session before `/home/flask/ml_scorer/sync_dev_data.sh` on
`192.168.1.215` can accept it. Never relabel an older session or weaken coverage
to make the scorer refresh.

The US/ETF completion marker and the scorer's 26-source context check are
separate gates. Scorer `metadata.py:context_data_manifest()` defines
`/health.data_as_of` as the oldest terminal date across all 26 required context
files, not the date of every price CSV. `context_data_complete` means the
required sources are present; it does not establish their freshness.
An accepted US/ETF session does not prove that every required
index or futures series is current. During the September 10 UTC retry, the
central production `INDX/ADVN.csv` and `INDX/DECN.csv` both ended August 28; direct,
read-only EODHD requests also returned no subsequent rows. The dev bridge must
retain its context-date check when the upstream source is incomplete. A later
retry should inspect both the canonical marker and every required context date,
then confirm the loaded scorer's `/health` date after any accepted restart.

App box:
DB backup 03:30 + weekly restore drill. (`make_bulletproof.sh`, `OPERATIONS.md §16`.)

**Box rebuild from scratch:** 17 ordered idempotent steps in `ops/staging/`
(bootstrap OS -> code+venv -> secrets -> schema -> data lift -> services ->
:80 -> tunnel -> cross-tier render -> SMN -> scorecard -> hardening -> lockdown ->
bulletproof). See `OPERATIONS.md`.

**Deploy gotchas** (see `OPERATIONS.md` "Deploy gotchas"):
- `/app/` 502 but service "active" = gunicorn workers crash-looping on a missing
  venv dep; check `/var/log/tradewave/web.error.log`; `pip install`. (Static home
  still serves -> "home OK, app 502" = dead workers.) This was the `flask_wtf`
  cause of "staging broken."
- `git pull` aborts on `config.py` = box drift (a prior surgical
  `git checkout origin/main -- config.py`); `git checkout HEAD -- config.py && git pull`
  after reading the diff. (Clean-but-old tree is NOT drift.)
- Run all box git/build/file ops as `sudo -u flask` (root-owned `.git/index`
  breaks the next pull; `chown -R flask:flask /home/flask` to recover). Same failure
  family: root-owned working-tree files (seen 2026-07-02 on
  `site/templates/index-dark-blue.html`) make non-root editors fail EACCES on the
  temp-file rename - the same chown recovers, or edit as root preserving ownership.
- Renaming an env URL touches 6 places: Cloudflare DNS, cloudflared ingress
  (RESTART cloudflared), nginx `server_name` (reload), secrets `TW2_PUBLIC_HOST`
  + `TW2_AUTH_CALLBACK_URL` (restart web), WorkOS redirect URI, and the browser
  cache (test incognito). Verify with `curl -sS -i https://<host>/login | grep -i location`.

---

## 9. Auth, billing, cutover

- **WorkOS:** dev + staging share a "Staging" env (test keys; AuthKit domain
  `rapid-fish-71-staging.authkit.app`, client `client_01KQNXQ43D9ASZC4E4JTB4Y2JV`);
  prod has its own "Production" env. Sealed-session cookie; redirect URIs
  registered per WorkOS env + driven by `TW2_AUTH_CALLBACK_URL`.
- **Stripe:** TW2 SHARES TW1's LIVE Stripe account. The `/webhooks/stripe` handler
  MUST return **200** for foreign/unmatched-customer events (records a
  `processing_error` row, replayable in `/admin`); a 5xx causes Stripe retry-storm
  + auto-disable. Prices are pulled live from active Stripe prices filtered by
  product metadata (`product_line=eod`, `tier`, `period`) - NOT hardcoded;
  in-process cache, restart `tradewave-web` after a price change. 7-day trial in
  checkout; Stripe Billing Portal for cancel/manage. A
  `customer.subscription.deleted` event is allowed to downgrade the web tier
  only when its subscription ID matches `users.stripe_subscription_id`, or when
  the event has a recognizable web/EOD price and no conflicting current
  subscription. A delayed delete for an older subscription is ACKed 200 without
  mutation and audited as `stale_subscription_deleted_ignored`; an event that
  cannot safely be classified is audited as
  `unclassified_subscription_deleted_ignored`. This prevents an out-of-order
  delete from downgrading a current payer or enrolling that payer in winback.
- **Legacy billing (handled by design, NOT a blocker):** TW1's UMP created one
  Stripe price per subscriber (~14+ no-metadata legacy prices, e.g. strategist
  $189/yr). TW2's active+metadata price cache can't map them - but it does not need
  to: the webhook PRESERVES tier on an unmappable price (`new_tier=None` -> tier
  unchanged, app.py:1409-1427), so founding members are never downgraded; they are
  seeded at cutover (PROD_CUTOVER pre-seed). **FREEZE: never archive a price with an
  active subscription.** An explicit `{legacy_price_id: tier}` map is optional
  belt-and-suspenders, not a blocker. (Keep a regression test so the preserve-on-
  unmappable behavior can't regress into a downgrade.) NOTE (2026-05-25): preserve is
  no longer SILENT - an unmappable price on a LIVE sub now logs `log.error` + an
  `unmappable_price` audit row (still ACKs 200), so a plan change between two legacy
  prices can't leave a stuck-high tier unnoticed. Caught by a 5-agent billing audit.
- **Tiers:** explorer/navigator/analyst/strategist. `tier_compat` maps explorer->'1',
  navigator->'2', analyst->'4'/'5', strategist->'6'/'7'. Current consumer prices are
  Explorer $0; Navigator $19/mo or $168/yr; Analyst $47/mo or $399/yr; Strategist
  $129/mo or $1,188/yr. Stripe metadata is price-authoritative. Ladder A is the
  decided entitlement: AI starts at Analyst; Explorer and Navigator have no permanent
  AI scoring. Navigator (added 2026-06-25) unlocks Dow+NASDAQ+S&P (ids 0,1,2) and
  custom start dates at legacy level '2'. `users.tier` CHECK + the legacy_wp_level sync
  trigger were widened for it in migration a1f4d2c9e7b3. The reconciled cross-surface
  matrix is `docs/PRICING_QUOTA_SPEC.md`; business decisions are in
  `docs/marketing/PRICING_STRATEGY.md`.
- **MailerLite level segmentation + durable lifecycle automation (rebuilt
  2026-07-13):** LEVEL groups describe current access only and remain exactly
  one of `explorer`, `navigator_monthly/yearly`, `analyst_monthly/yearly`, or
  `strategist_monthly/yearly` (`config.MAILERLITE_LEVEL_GROUPS`). LIFECYCLE
  groups are separate, mutually exclusive automation triggers:
  `trial_started`, `trial_ended_explorer`, and `winback_explorer`
  (`config.MAILERLITE_LIFECYCLE_GROUPS`). The shared Explorer LEVEL group must
  never trigger a lifecycle automation because it contains first-time free
  users, post-trial users, and former payers.

  Critical signup and web-billing paths use the durable
  `mailerlite_lifecycle_events` outbox (migration `c7a9e2f4d6b8`). A new signup
  atomically queues an immediate reconcile plus a reconcile scheduled for
  `reverse_trial_ends_at`. Paid checkout/subscription events atomically queue a
  clear or reconcile so a purchase removes trial/winback triggers. A valid
  current-subscription deletion changes the user to Explorer and queues the
  winback reconcile. Dedupe keys make callback refreshes and Stripe retries
  harmless. MailerLite HTTP is outside the request transaction.

  The once-per-minute `web/mailerlite_lifecycle.py` worker derives the desired
  state from the CURRENT User row, not the historical event payload; this makes
  delayed events converge safely. It removes old lifecycle groups before adding
  the one desired group, verifies final membership, never reactivates an
  inactive/unsubscribed subscriber, retries failures with bounded backoff, and
  recovers stale claims. Access-level reconciliation follows the lifecycle
  transition. `reconcile` and `clear_paid` are permanent storage IDs.

  Production writes require both `TW2_ENV=prod` and
  `MAILERLITE_OUTBOUND_ENABLED=1`, plus all three lifecycle group IDs. Until
  then the outbox remains durable but the worker consumes nothing. Safe launch
  order is deploy with writes disabled, run
  `ops/audit_stripe_subscription_identity.py` dry-run then `--apply`, run
  `ops/backfill_active_reverse_trial_lifecycle.py` dry-run then `--apply`,
  finish/test/activate all three MailerLite automations, preview the outbox, and
  only then enable writes. The backfill schedules only the post-trial reconcile
  for trials already active at deployment; it never drops an existing user into
  the middle of the day-0 sequence and never touches expired Explorers. Full
  commands and emergency stop: `ops/OPERATIONS.md` §3a.

  Only managed LEVEL and LIFECYCLE groups are touched; SMN/newsletter/webinar
  groups are outside this reconciler. A direct SaaS-created subscriber carries
  `status:"active"` to avoid MailerLite double opt-in; the public SMN form keeps
  its own confirmation behavior. The older one-time level audit remains
  `ops/migrate/reconcile_mailerlite.py` (dry-run default, `--apply`).
- **Free-report acquisition and attribution (2026-08-27):** the hero's visible
  `#hero-report` card is a separate no-account path alongside the platform trial.
  It opens the existing 1-required/2-optional ticker modal; report math, opt-in,
  quotas, account-adaptive email CTA and other homepage sections are unchanged.
  `web/lead_attribution.py` normalizes `homepage_hero_report`, pricing, sticky,
  direct and external-channel source IDs. Only four bounded UTM labels and a
  server-parsed numeric GA client ID enter `email_leads.detail.attribution`.
  `_update_lead` merges detail under a row lock so delivery updates never erase
  attribution. No new database schema is required.

  Funnel definitions (do not treat these stages as interchangeable):
  - Browser `free_report_view`: hero card at least 50% visible, once per load.
    `free_report_open`: actual modal open, with its placement source. Existing
    `free_report_success` means POST accepted, NOT confirmed or sent.
  - Server `free_report_submitted`: accepted lead committed. `free_report_confirmed`:
    first valid opt-in committed under a row lock. `free_report_sent`: report
    accepted by the email provider, NOT proven inbox delivery or open. All three
    are best-effort GA mirrors of durable `email_leads` status/timestamps; event
    payloads contain source and ticker count, not email or ticker symbols.
  - Email CTA URLs retain `utm_source=lead_report` and use `utm_content` for the
    originating report source in signup/open-app/upgrade modes. `/signup` emits
    `report_cta_landed` for the signup email CTA only; scanners can trigger this,
    and open-app/upgrade landings are not new click events in this patch.
  - Homepage signup links carry bounded `tw_cta` IDs. `/signup` stores the CTA and
    UTM context in the signed session; successful auth consumes it. New accounts
    get a durable `signup_attributed` audit entry and enriched GA `sign_up`.
    Only WorkOS-verified email can link confirmed, unowned leads to that exact
    account, in a separate transaction. The earliest pre-account lead supplies
    `report_source`/`report_assisted`; this is association, not causal attribution.
    If signup precedes report confirmation, linkage waits for a later verified
    login. No historical backfill runs automatically.
  - Existing first-AI-score timestamp and subscriber/Stripe records remain the
    authority for activation and paid conversion. GA `purchase` below records
    checkout completion, which may be a zero-dollar trial; it is not paid-invoice
    revenue. No new billing, trial-start, email-open or stock-prefill flow is
    claimed here. The signup default remains `/account`.

  Analytics failures never block reports, authentication, or billing. DEV/staging
  intentionally keep production GA credentials absent. Production prerequisites,
  CSP deployment and content-only regeneration: `ops/OPERATIONS.md`, "Homepage
  Content and Report-Funnel Changes". Focused coverage:
  `tests/test_lead_attribution.py`, `tests/home_report_tracking.test.cjs`.
- **GA4 server-side tracking (Measurement Protocol; collection requires production configuration):** `web/ga4_mp.py` fires `begin_checkout`/`purchase`/
  `sign_up` server-side so they don't depend on the browser tab staying open or
  gtag.js loading. `parse_ga_client_id(request)` reads the `_ga` cookie
  (`GA1.<ver>.<p1>.<p2>` -> client_id `"<p1>.<p2>"`, else `None`);
  `send_event(client_id, name, params, user_id)` POSTs to
  `google-analytics.com/mp/collect?measurement_id=<config.ga_measurement_id>&
  api_secret=<config.GA4_MP_API_SECRET>` - **fails open** (catches every
  exception, no retry, returns bool) and no-ops silently whenever measurement id /
  api secret / client_id is missing (the normal dev+staging state, since both are
  prod-only secrets.env values). Three fire points, each ALSO wrapped in its own
  local try/except beyond `send_event`'s internal fail-open, because each call
  site sits inside code whose own broad exception handler would otherwise
  misinterpret an analytics bug as a real failure:
    - `begin_checkout` - in `stripe_create_checkout()` (`/api/stripe/create-
      checkout`) right after `stripe.checkout.Session.create` succeeds. Also
      stamps `ga_client_id` + `tier` onto the Checkout **Session's own top-level
      `metadata`** (a separate object from `subscription_data.metadata`, which
      already carries `tw2_user_id`/`tw2_tier_target`/affiliate fields) so the
      webhook can read them back.
    - `purchase` - inside `/webhooks/stripe`'s `checkout.session.completed`
      branch (NOT `/stripe/success`). That branch already runs in this webhook
      but drives NO tier write (only `customer.subscription.*` events do), so
      this is purely additive; the handler's existing event_id dedup (before
      this code runs) makes it safe. `transaction_id` = the checkout session id
      (GA4's own purchase-dedup key); `value` = `amount_total/100.0` (this is
      legitimately `0.0` on the standard 7-day-trial checkout - nothing is
      charged yet at session-completion time, not a bug).
    - `sign_up` - in the WorkOS `auth_callback`, gated on a new transient
      (non-mapped, non-persisted) `User` attribute `_tw_new_signup` that
      `lazy_create_user()` sets to `True` ONLY on the brand-new-INSERT success
      path - deliberately NOT on the two-tab-signup IntegrityError re-query path
      (the sibling worker that won the race already got the flag), so a signup
      race can't double-fire `sign_up`. Plain Python attribute assignment
      survives `commit()`/`refresh()` since SQLAlchemy's expire-on-commit only
      expires mapped columns.
  Tests: `tests/test_ga4_mp.py` (cookie parsing + send_event, hermetic, no
  network) + 3 assertions added to `tests/test_lazy_create_user.py` for the
  `_tw_new_signup` marker. **Operator TODO before this does anything live:**
  set `GA4_MP_API_SECRET` in prod's `/etc/tradewave/secrets.env` (value lives at
  `/etc/tradewave/ga4-mp-secret` on the dev box already - do not read/copy it
  through chat) and deploy.
- **Dunning (Stripe Smart Retries final-notice email, built for GTM playbook CARD W1.3 and verified in the integration branch; not yet deployed):** Stripe Dashboard-side Smart Retries
  (FOUNDER-toggled, account-level - no API/CLI surface exists for it) owns every
  mid-sequence "your payment failed" email; the app owns exactly ONE, a final
  pre-cancel "your access pauses" nudge. `_fire_dunning_final_notice()` in
  `web/app.py` (near `_existing_eod_subscription`) is called from the
  `invoice.payment_failed` branch of `webhook_stripe()`, gated on
  `collection_method == "charge_automatically"` AND a real `subscription` present
  AND `next_payment_attempt is None` (see §11 invariant 19 for why the bare-null
  check alone is wrong). Best-effort/post-commit, same fail-open pattern as GA4
  above (own try/except at the call site; the helper itself never raises past
  that). Sends via `email_utils.resend_send_email`; the CTA link is a live Stripe
  billing-portal session, degrading to a plain `/account` link if that call
  fails. Tier/access is intentionally UNCHANGED by dunning - `invoice.payment_failed`
  never touches `new_tier` in the webhook's tier-mapping block, so access stays
  live through Stripe's whole retry sequence; only the copy warns it is ending.
  Tests: `tests/test_dunning.py` (8 tests, full webhook-request-path coverage via
  the existing `mock_stripe` fixture - no live Stripe test-clock needed).
  **Operator TODO before this recovers anything:** enable Smart Retries in the
  Stripe Dashboard (Billing -> Revenue recovery / Retries) + the cancel-after-
  N-failures final action - the app code is inert without it (a `past_due` sub
  would otherwise hang forever with no configured end state).
- **Trial-activation Postgres signal (`ai_score_viewed`, built for GTM playbook CARD W1.4 and verified in the integration branch; not yet deployed):** `users.first_ai_score_viewed_at`
  (migration `b3f6a8c1d9e2`, nullable TIMESTAMPTZ) is the persistence anchor for
  the day-2/day-7 trial-activation emails (Week-2 cards) - **they read this
  column, never GA4**, per strategy §2's binding persistence rule. Written by
  `POST /api/activation/ai-score-viewed` (`web/app.py`, right after
  `onboarding_usage_summary`), called once per browser session by
  `web-react/src/components/TableBox.js` (a `useEffect` gated on
  `hasAI && hasMLData` - i.e. an Analyst+ user has REAL ml_score data on screen,
  not just the locked teaser column) via a module-level fired-flag (courtesy
  dedupe only; the server's own idempotent `IS NULL` guard + `with_for_update()`
  is the actual source of truth for first-touch). One handler does, in order:
  (1) append an `onboarding_events` row (`event_type='ai_score_viewed'` - reuses
  the existing table, no new one), (2) idempotent first-touch UPDATE of the new
  column, (3) fire the GA4 `ai_score_viewed` event (fail-open, same pattern as
  above, fired AFTER the Postgres commit). Tests: `tests/test_activation_signal.py`
  (6 tests).
- **Cutover (TW1 -> tradewave.ai), per `ops/PROD_CUTOVER.md`:** Phase 1 (days
  ahead): lower TTL to 60s, add `tradewave.ai` to prod tunnel ingress, WorkOS prod
  redirect URI, Stripe prod webhook, pre-seed `users` from a TW1 DB dump. Phase 2
  (minutes): final user delta sync, flip the `tradewave.ai` DNS to the prod tunnel,
  purge CF cache, re-point `TW2_PUBLIC_HOST`/`TW2_AUTH_CALLBACK_URL` + nginx
  server_name + restart web, regenerate static/SMN content (`ops/cutover_repoint.sh`
  does the box-side). App box + React bundle: no change. Rollback = restore the DNS
  record (TW1 kept running as the rollback target for a soak period).
- **Post-cutover roadmap:** cutover -> 2-4wk stabilization (HARD RULE: no prod
  deploys touching billing/auth/data paths) -> TW1 decommission -> v2 (affiliate,
  then API, then MCP [thin wrapper over the API], then paid-SMN).
(Source: `web/app.py`, `config.py`, `ops/PROD_CUTOVER.md`, and the stripe/billing/
roadmap memories.)

---

## 10. TW1 <-> TW2 mapping

| Concept | TW1 (`.151`/`10.0.0.40`) | TW2 |
|---|---|---|
| Generators | `/home/flask/blog/` | `/home/flask/site/` + `/home/flask/smn/` |
| Daily-pick/scorecard data | `blog/featured_history.json` | `site/data/featured_history.json` |
| Home opp data | `blog/home_opportunities.csv` | `site/data/home_opportunities.csv` |
| Static web root | `/var/www/html/wordpress/_static/` (WP bypassed) | `/var/www/tradewave/` |
| SMN root | `/var/www/html/smn/` | `/var/www/smn/` |
| React source / build | `wp-content/.../seasonals/{src,build}`, `PUBLIC_URL=/wp-content/...` | `/home/flask/web-react/{src,build}`, `PUBLIC_URL=/app/` |
| Auth producer | WP + UMP + keyprovider (headcheese) | WorkOS + Stripe + Postgres + `web/app.py` (mints LTK) |
| Auth consumer + handshake | React + appserver `/login` | SAME React + SAME appserver `/login` |
| Tiers | UMP levels 1/4-5/6-7 | explorer/navigator/analyst/strategist (tier_compat -> levels 1/2/4-5/6-7) |
| Data | `/home/flask/data/csv/` | `/home/flask/data/csv/` (same) |
| User identity (= redis key) | WP integer user id (`wp_users.ID`) | Postgres uuid (`users.id`) - CHANGES at migration; users + saved redis data (`user_portfolios_*` / `user_reports_*` / `user_watchlists_*`) moved by an email-joined key-remap. Tooling: `ops/migrate/` (export users via the UMP api-gate + db2; import to Postgres; remap+load redis). |

---

## 11. Invariants / landmines (do NOT break)

0. **Scorecard WIN DEFINITION (owner, 2026-07-04 - explicit, supersedes the
   2026-06-16 held-to-close headline):** a daily pick WINS when it reaches the
   AI's predicted gain (`peak_return >= pred_return`) inside its window - open
   or closed, permanently (no flip-back on a faded close) - or when it closes
   profitable. Open picks that have not hit are PENDING (excluded from the
   denominator). "The entire point of the AI score is the highest probability
   of gain - if that gain is reached, it's a win." Single source =
   `site/lib/pick_stats.py` (is_win/is_judged/hit_target; scorecard + homepage
   both consume it). Held-to-close stays as the LABELED SECONDARY stat and
   every row keeps its realized close return visible - do NOT remove that
   transparency, and do NOT make held-to-close the headline again.
   RETURN STATS follow the same exit rule (owner, 2026-07-05): a target-hit
   pick REALIZES exactly its pre-published predicted gain (limit order fills
   on the touch - never the peak); a miss realizes the window close; open
   not-yet-hit picks have no result (`pick_stats.result_return`). Medians
   (headline + month groups + homepage) must never mix a hit winner's faded
   close into the return stats (the June-2026 WDC short: +6.8 target hit,
   -27.3 close - the bug that prompted this rule).

1. **Reverse-trial freemium gate (decided by owner 2026-06-10, supersedes the
   2026-05-18 open-paywall launch decision):** new free signups get the FULL
   Strategist experience for 7 days (`users.reverse_trial_ends_at`, set in
   `lazy_create_user`; existing explorers via `ops/grant_reverse_trial.py`),
   then fall back to a genuinely limited Explorer -
   `level_access_hierarchy['1']` = DJ30 only (`['0']`). NO tier mutation: the
   elevation happens at token-mint time (`web/app.py effective_tier`), so
   expiry is implicit and needs NO cron (`expire_trials.py` is the separate
   admin-granted-trial sweep and never touches reverse trials). A MailerLite
   outbox row may be scheduled for the same cutoff, but it changes email-group
   membership only and never grants, expires, or mutates product access. The paired
   React default-security fallback (App.js falls back to the first accessible
   security) is what makes a DJ30-only list safe - do not remove it.
2. **Resource keys are permanent:** keys `'0'..'16'` are stable IDs (Korea 14/15
   removed leaving a hole; crypto stays 16). Never renumber - persisted data keys off them.
3. **Stripe webhook ACK 200** for foreign/unmatched customers (shared account).
   Never revert to 5xx.
4. **FREEZE legacy Stripe price cleanup** - never archive a price with an active sub.
5. **No em-dashes** in TradeWave/SMN content (use ` - `). Date-range LABELS use
   en-dash via `tw_dateformat.py`; prose uses words; slugs stay ASCII.
6. **A substantive application-change request includes fast clean integration and verified
   dev activation unless the owner explicitly says local-only or do-not-deploy.** Focused
   tests, the affected build, a short lock, and a changed-behavior smoke finish dev.
   Full regression and release-manifest gates start only on a plain staging-deploy request,
   which authorizes the sole manager to execute the complete gated staging workflow.
   Never touch production or TW1 directly - author
   production commands and the operator runs them. Read-only inspection of `.151` is allowed.
7. **All TW2 hosts are Cloudflare tunnels** - never convert prod to an A record.
8. **config.py is env-agnostic** - per-env values only via secrets.env. Never use
   `git checkout origin/main -- file` as a deploy mechanism (causes box drift).
   `TW2_DOMAIN_ROOT` is retired.
9. **gunicorn does not auto-reload** - restart after Python edits; deploy must
   `pip install -r requirements.txt`.
10. **Roles single source of truth = `models.py:ROLES`.**
11. **React = one bundle, symlink-swap deploy** - never rebuild per env, never
    dir-swap (breaks `build-previous` rollback), own `flask:flask`.
12. **Deploy dev -> staging -> prod** (staging is the gate). Never dev->prod direct.
13. **`years` stays a string; no casual field renames (`resourceID`/`daysOut`);
    fail-fast (no broad `except`/silent fallback).**
14. **No secrets in chat** - box-to-box only; classification-only diagnostics.
15. **Central-service `TW2_*_URL` must use VLAN `10.0.0.x`** from inside Kamatera
    (public IP gets 403'd by source-IP allowlist).
16. **Gateway `service:True` delegation is INTERNAL-only** - the `X-TW-On-Behalf-Of`
    metering-principal swap (`auth.py`) is honored ONLY for `service:True` tiers, which
    live ONLY in `tiers.INTERNAL_TIERS` (never `API_TIERS`; a module assert enforces it).
    A sold tier with `service:True` would let a paying key impersonate any user's metering.
    Delegation swaps the metering id ONLY (`cb:<uid>`), never entitlements (no scope escalation).
17. **Stripe deletion must match current web state:** never downgrade a user from
    `customer.subscription.deleted` when the deleted subscription ID conflicts
    with `users.stripe_subscription_id`. Missing/unrecognized price plus no
    matching current subscription is unclassified and must also be ignored.
    Both cases ACK 200 and write their dedicated audit action.
    Terminal deletes resolve a matching stored web/API subscription identity
    before consulting Stripe pricing, then accept an explicit `product_line`
    from the event. If a different current identity is stored and an ambiguous
    delete cannot be classified because Stripe pricing is unavailable, preserve
    access and ACK 200 through the unclassified-delete audit path. A stale or
    archived price must never turn a safely ignorable delete into a retry storm.
18. **MailerLite lifecycle triggers are not access groups:** the shared Explorer
    LEVEL group must never trigger onboarding or winback. Only the three
    environment-configured LIFECYCLE groups may trigger those automations.
    Every app-originated MailerLite mutation requires the explicit prod-only
    outbound gate; `reconcile` and `clear_paid` are permanent outbox storage IDs.
19. **GA4 server-side tracking (`web/ga4_mp.py`) must never affect checkout/webhook/
    signup, even if GA is fully down** - `send_event()` fails open internally, but every
    call site is ALSO locally wrapped in its own try/except (see §9), because each site
    sits inside a route/handler whose own broad exception handler would otherwise turn
    an analytics bug into a false checkout failure (`stripe_create_checkout`) or a
    wasted Stripe-retry that the webhook's event_id dedup would then silently swallow
    (`/webhooks/stripe`). Never remove either layer of wrapping when touching this code.
20. **`@require_login` (`web/app.py`) always REDIRECTS (302 to WorkOS hosted signup) an
    unauthenticated caller - it never itself returns 401.** It was written for page
    routes. Every existing JSON API route that uses it (`onboarding_event`,
    `api_activation_ai_score_viewed`) ALSO does a manual `if get_current_user() is None:
    return 401` inside the view body as a defensive habit, but that check is dead code -
    the decorator already redirected before the view ever runs. Don't rely on 401 from
    a `@require_login` JSON route in a test or a client; assert the redirect instead
    (`test_activation_signal.py::test_anonymous_is_redirected_not_written` is the
    reference case). A same-origin JSON fetch from React handles the redirect body
    harmlessly (the client only cares about `ok`), so this has never been worth fixing,
    but it recurs every time a new `@require_login` JSON endpoint is added - stop
    re-deriving it.
21. **Stripe `invoice.payment_failed`'s `next_payment_attempt` field being `null` does
    NOT by itself mean "Smart Retries are exhausted."** It is ALSO always `null` on
    `collection_method=send_invoice` invoices (no retry schedule ever exists there) and
    on the very first failure of a subscription whose retries are disabled account-wide.
    Any "final failure" / "retries exhausted" gate keyed off this field MUST additionally
    require `collection_method == "charge_automatically"` AND a real `subscription` on
    the invoice (see `web/app.py::webhook_stripe`'s dunning gate, `_fire_dunning_final_notice`
    call site, for the reference implementation) - caught in reasoner-review 2026-07-09,
    do not re-introduce the bare-null check.
22. **Wave viewer bar-chart refetch must never be silently skipped** (2026-12-03, TW-TASK-0038):
    (a) the trend-window drag (`SeasonalChart.js` left-resize mouse-up) commits start date, days,
    trend start and PE in ONE `unstable_batchedUpdates` render. React 17 does not batch a native
    mouse-up, so separate setters fired a throwaway ChartData4 request that the next render
    cancelled; if that next render was gated off, the bars stayed blank. (b) The primary fetch
    in `SeasonalBarChart.js` skips a request while a Tara load gate is closed
    (`taraActionAllowsViewerRequest`); it records the skip (`taraBlockedRef`) and retries once
    when `taraActionState` opens the gate. Do not add `taraActionState` to the fetch deps
    instead - that refetches (and blanks) after every Tara action. Diagnose a blank chart from
    `/var/log/nginx/tradewave.access.log`: a ChartData4 `499` (client cancelled) with no
    follow-up request for the new view is this failure class.
23. **Tara never saves by herself, and a portfolio save is always the app's own route**
    (2026-12-05, TW-TASK-0041). (a) The only writer of a saved pattern for Tara is
    `POST /chatbot/portfolio_add`, reached only by the user's click on the Add button of a
    card built from the structured `portfolio_confirm` field. Never add a path that saves
    from a chat turn, from a model tool call, or from reply markup, and never render an
    Add card from reply HTML (`taraHtmlSanitizer.js` drops buttons; keep it that way).
    (b) The user id for portfolio reads and saves is the verified token's `user` claim,
    never a body field or anything the model wrote. (c) The confirm token must keep its
    own key and audience; do not sign it with the bare session secret or accept a session
    token as a confirm. (d) The save stays a loopback `/dr_report_publish` call as the
    user: do not write `user_reports_*` from Tara code, or the record, quotas and report
    render drift from the + icon. (e) Tara does not delete, move, rename or create lists
    until the owner approves it.

24. **Analytics releases never mix** (2026-12-07, section 6.A): every dataset redis key carries
    the release tag (`_analytics_key`); a frozen release never calls `get_symbol_csv` or writes;
    a frozen release never serves an opportunity entry date after its `last_entry_date`
    (price_cutoff + 1 year, every mode, derived from the release, never hardcoded) -
    the server rejects/filters it and the viewer never offers it;
    changing `analytics_year` never widens access (scope guard, date-lock, years cap, admin/service
    bypass and target_date rules run identically for every year - tested); PE folder phase comes
    from the release, never `datetime.now() % 4`; worker threads take the resolution as an
    argument. Do not hardcode a year's rate/phase in code - add it to `config.ANALYTICS_DATASETS`
    or the release manifest.

---

## 12. Where the deep detail lives

- `docs/RELEASE_PROCESS.md` - mandatory cross-agent fast-dev and qualified-release
  policy: focused dev completion by default, then full artifact, approval, runtime,
  browser/contract, handoff, and rollback gates when staging/production is requested.
- `ops/release-risks/` - dated, reverified release hazards and out-of-band environment
  evidence. These records seed a release manifest but never replace current read-only checks.
- `ops/OPERATIONS.md` - the operational runbook (deploy, restart matrix, box
  rebuild, gotchas, URL-rename procedure). Single source of truth for deploy.
- `ops/PROD_CUTOVER.md` - the cutover plan + `ops/cutover_repoint.sh`.
- `config.py` - all config + the data dicts.
- `api/SEASONAL_VARIABLES.md` - **canonical reference for the seasonal analysis knobs**: pattern
  DETECTION vs symbol ANALYSIS, the `years`/`min_winning_years` per-market WIN-RATE BAND (why
  "20-9" is impossible; floors are market-specific - S&P ~85%, Wilshire ~90%, FOREX ~70% at 20y),
  the two grids (scan = 15 markets, per-symbol = ids 0/1/2/7/9 only), min_days/max_days, pe_cycle,
  the three win rates, MFE/MAE, the Trend Chart. Enforced in `apiserver/market_bands.py` (manifest
  `apiserver/market_bands.json`, regenerated by `ops/generate_market_bands.py` on each data rebuild).
- `web/app.py` / `appserver/appserver/appserver.py` - the two Flask tiers.
- `docs/UI_CAPTURE_PIPELINE.md` - **canonical manual for the automated UI screenshot
  pipeline** (dev-only): spec schema, the full state-seeding map (scoped-key gotcha),
  overlay suppression, failure modes, runbook. Summary in §7.4.
- Memory store (`/root/.claude/projects/-home-flask/memory/`) - per-topic notes;
  this doc supersedes their collective content. See §13 for cleanup.

---

## 13. Gaps / open items (RE-VERIFIED against code 2026-05-22)

Several items first flagged here were inherited fears from older memories; a code
re-verification reclassified them. Only treat the REAL list as work.

**REAL (code/config-verified):**
- **A. Service-account api_key not backfilled** -> `site/home_opportunities.py`
  (uses `SERVICE_API_KEY` -> `/login/api`) gets `invalid api_key` (no
  `users.api_key_hash` row matches). RESOLVED 2026-05-22: added an idempotent
  `web/db_admin.py ensure-service-account` subcommand that upserts the
  `service-account-internal@tradewave.ai` user (roles `["service_account"]`, tier
  `strategist`, `legacy_wp_level=6`, `email_verified`, no `workos_user_id`) with
  `api_key_hash = HMAC-SHA256(SERVICE_API_KEY, API_KEY_HMAC_SECRET or APPSERVER_JWT_SECRET)`
  computed from the box's own secrets. Validated end-to-end on dev (login_api -> 200).
  RUN per env ON THE APP BOX (where the appserver + its Postgres live, so the secret
  matches): `sudo -u flask /home/flask/venv/bin/python /home/flask/web/db_admin.py
  ensure-service-account`. Pending: run on stage-app, then prod-app at build.
  NOTE: `site/generate_daily_ai_pick.py` is a SEPARATE issue - it uses the legacy
  keyprovider login (not `login_api`), and has NO LLM and does not touch
  `featured_history` (it's a standalone appserver-driven page, distinct from the
  ML-scorer scorecard featured pick).
- **B. Build-script hostname drift** - RESOLVED 2026-05-22. All 27 `ops/staging/*.sh`
  build scripts are env-driven: coordinates come from `target.env` (staging) /
  `prod_target.env` (prod) via the unified runner `ops/staging/run.sh {staging|prod}
  <script>` (payloads get the env file prepended; orchestrators source it; quoted
  config heredocs use a placeholder + sed). Verified: bash -n + shellcheck + a
  zero-bare-coordinate grep across all scripts, plus per-env value simulations. The
  old `run_prod.sh` sed-rewrite is gone (thin forwarder to `run.sh prod`).
- **C. `expire_trials` cron** - RESOLVED 2026-05-22. `make_bulletproof.sh` now
  installs the web-box daily cron (`15 4 * * *`, the schedule `web/expire_trials.py`
  documents) so admin-granted trials auto-revert to explorer. Apply to a live box by
  re-running `ops/staging/run.sh {staging|prod} make_bulletproof.sh` (idempotent).
- **D. Central-server leftover** - RESOLVED 2026-05-23. `TW2_CENTRAL_SERVER_URL` was a
  stray env var for the never-implemented "central data server" feature
  (`central_server_url`/`central_data_consumer`/`central_config_consumer`; consumers
  removed from config.py + appserver 2026-05-21). Removed from `make_staging_secrets.sh`
  + dev secrets + the deploy doc. **The other data-tier services are REAL and stay:**
  `ml_scorer` (FUNDAMENTAL - the daily-pick/scorecard engine; writes 4 opportunity-table
  columns ml_score/win_prob/pred_return/pred_mfe), `stockscore`, `edgar`, `realtime`,
  `update`, `logcollector`. They default to '' in config.py (= feature off, guarded) and
  are reached at their configured URLs. Do NOT confuse these with the removed feature.

- **E. PROD IS NOINDEXED - the cutover SEO flip never happened.** Found by the
  2026-07-04 AEO/LLM-visibility audit (live-prod-verified). **CODE FIX BUILT ON
  DEV 2026-07-04 (branch `feat/free-seasonal-report-funnel`, uncommitted at time
  of writing) - prod itself is NOT yet redeployed/regenerated, so prod is STILL
  noindexed until the next `TW2_ENV=prod` deploy + regen runs.** What changed:
  (1) NEW `site/generate_seo_files.py` writes `robots.txt` (`Allow: /` on prod /
  `Disallow: /` elsewhere, same `ENABLE_SEO` env test as `generate_home_page.py:187`,
  lists all 3 sitemaps), `sitemap.xml` (**rebuilt FROM DISK every run** - scans
  the web root's top-level pages + `insights/*.html` + `learn/*.html` +
  `markets/*.html` fresh each time, so a stale host or a deleted page can never
  survive a run; explicitly excludes `_static/markets` (retired SMN-era path),
  `404.html`, `home-ui-preview/`, `r/`, `patterns/`), and `llms.txt` (compact
  agent-facing map; Developers-portal line is best-effort via `portal_urls`,
  omitted rather than hardcoded if that host isn't configured). It is now the
  ONLY writer of `sitemap.xml` - `generate_insights.py:update_sitemap()` and
  `generate_learn.py:update_sitemap()` (the old append-only functions that grew
  stale-host/duplicate entries every run) are now no-ops, kept only so their call
  sites didn't need touching. Wired as the LAST step in `ops/regen_site.sh` (must
  run after every other generator so the sitemap reflects that run's output).
  (2) `scorecard.html` (`site/templates/scorecard.html` + `site/generate_scorecard.py`),
  `site/generate_about_page.py`, `site/generate_daily_ai_pick.py` now gate
  `noindex, nofollow` vs `index, follow` on the same per-generator `ENABLE_SEO`
  flag instead of hardcoding `noindex` forever; scorecard also gained a meta
  description (it had none), canonical link, and minimal OG tags (title/description/
  type/url) - previously it had ZERO metadata despite being the single most
  citable asset (the public forward track record). Verified on dev both ways
  (`TW2_ENV=dev` -> noindex/Disallow, `TW2_ENV=prod` -> index,follow/Allow, then
  reverted dev to its correct noindex state). REMAINING (not done here): (a) an
  actual prod deploy + `ops/regen_site.sh` run with `TW2_ENV=prod` (author the
  command, operator runs it - never touch prod directly); (b) Cloudflare AI Crawl
  Control / Bot Fight Mode bot-UA policy (verify before the 2026-09-15 Cloudflare
  default-category change); (c) GSC + Bing Webmaster Tools verify/submit
  (`INDEXNOW_KEY` already in secrets.env); (d) the content-restructure items
  (Q&A headings, TWA definition missing from static HTML, markets stats-as-divs).
  Full fix plan + owner priorities + LLM-citation research: memory
  `project_aeo_llm_visibility.md`.

**NON-ISSUES (re-verified - code already handles; were inherited fears):**
- **Legacy Stripe "PIN-map"** - NOT a blocker. The webhook PRESERVES tier on an
  unmappable (legacy, no-metadata) price (`new_tier=None` -> tier unchanged,
  app.py:1409-1427); it never downgrades founding members. They are seeded at
  cutover (PROD_CUTOVER pre-seed); FREEZE-price-cleanup still applies. Residual:
  keep a regression test so a future change can't turn this into a downgrade.
- **`generate_home_page.py` URLs** - NOT hardcoded: `CANONICAL_ROOT = config.domain_root`
  (env-driven; only a cosmetic `tw2.trxstat.com` fallback if TW2_PUBLIC_HOST is
  unset) and `APPSERVER_URL = config.appserver_url` (env-driven). The stale claim
  was from a 2026-05-14 inventory / TW1's copy.
- **Daily-AI-pick LLM** - resolved: no LLM anywhere in the pick (see A above).

**VERIFY / STATUS (not code bugs):**
- Stripe Checkout prices: confirm the 4 EOD prices carry correct launch pricing +
  `product_line=eod` metadata (live Stripe dashboard check).
- TW2 prod: the May 2026 `tw2-prod.trxstat.com` placeholder status is historical.
  The current production hostname and deployment target is `tradewave.ai`; do
  not use the placeholder for launch verification. Remaining verification
  overlaps gaps C/D + the prod-app service-account.

**F. 2026-07-07 stability audit (appserver + React) - FIXED on dev (uncommitted) + the REMAINING backlog.**
A 4-agent review of the appserver (+ support modules) and the React wave-viewer; ~35
verified defects fixed on dev, pytest baseline unchanged (313 pass / same 4 pre-existing
fails), `npm run build` clean. What was hardened (details in git diff of that day):
- appserver.py: the `i=-1` not-found fallback (6 endpoints silently wrote to `list[-1]` -
  wrong-record corruption incl. wrong social-media posts) now returns not_found;
  `dr_report_remove` unknown-id/legacy-record 500; `getStockPriceByDate` missing the
  Not-Traded string guard (the ONE `get_symbol_csv` caller without it); daily-report
  quota counter now atomic INCR (double-click TOCTOU let users past the cap); the
  flask-limiter now has `swallow_errors=True` + `in_memory_fallback_enabled=True`
  (a redis db0 blip used to 500 EVERY rate-limited route at the limiter stage);
  `getChartData4` date-snap loops bounded + set-membership (unbounded `while d not in
  list` could spin a worker forever); `eval` -> `ast.literal_eval` on opp_meta;
  `detect_symbols_group` redis-cached (used to re-read every market CSV per call).
- Support modules: tradier_api.py `let1`/`leg1` NameError typo on order-position matching;
  timeouts on ALL Tradier calls (none had any - a Tradier hang froze gunicorn workers);
  sparse-option-chain guards + `get_creditspreads_data` graceful-degrade (returns the
  `[-1,-1]` sentinel shape the client handles); get_symbol_csv.py EODHD timeout +
  `e.response.text` crash-in-except fix + FileLock-timeout fallback to the stale CSV;
  Tara LLM read timeout 300s -> 100s (gunicorn kills workers at 120s - the 300s timeout
  made the apology fallback unreachable); tara_gateway empty-final-text guard.
- React: StockLineChart price-level persist-before-load effect (P0: switching symbols
  corrupted/erased saved price lines in localStorage); generation-counter ordering guards
  on OppList4 / ChartHistorical2 / NameFromTicker / manual-ticker-resolve / watchlist-items
  (slow older responses clobbered newer state); `loggedinUser === 0` vs `'0'` dead anon
  branches (App.js x2, InfoPopup x2); TradeInstrument order-path fixes (Place-Order crash
  on empty creditSpreadList, res.ok checks + visible error dialogs on order/cancel failure,
  socket null-guard, tracked refresh timers); day_range blur-handler crash (3 files);
  TableBox `table_data` dep + shallow clone; resize-handler batching; assorted timer cleanups.
- KNOWN REMAINING (deliberately deferred, in priority order): (1) db2 persistent JSON
  lists (reports/portfolios/watchlists) are non-atomic read-modify-write with NO per-user
  lock - two tabs can lose updates (the quota counter was the sharpest case and is fixed;
  the general fix = short per-user redis lock); (2) perf backlog: LineChart.js rebuilds all
  Chart.js datasets/plugins every render + unthrottled price-level drag, App.js ~150-key
  chartProps bag defeats child memoization, TradeInstrument `process_streaming_line`
  closes over stale state (deps gap); (3) NaN can leak into ChartData4/consolidated stats
  JSON on short/flat histories (strict JSON.parse rejects it); (4) `set()`+`expire()`
  non-atomic pairs remain in ~20 cache writes (orphan-key risk only). Dead-file inventory:
  `appserver_apis.py` fully dead; `highest_volume_stocks.py` + `appserver_async.py` +
  `appserver_autotrade_funcs.py` + `reconcile_trade_data.py` have NO systemd/cron entry
  point (autotrade reconciliation is manual-only today); `tara_truth_eval.py` = manual CLI.
  SAME-DAY FIX (web tier, found live): `reverse_trial_ends_at_iso()` used
  `effective_tier != raw tier` as its "trial active" test - but the ROLE BYPASS
  (super_admin etc.) also elevates the effective tier, so a bypass-role explorer row with
  `reverse_trial_ends_at=NULL` 500'd `/app/` + `/api/me` (None.isoformat) once the web
  tier restarted with the bypass logic loaded. Now keys on
  `reverse_trial.in_reverse_trial()` + explorer tier. RULE: any "is the trial active"
  check must use the shared predicate, never tier-elevation inference.
  GOTCHA for editors: `tradier_api.py` is CRLF - scripted whole-file writes must preserve
  `\r\n` or the diff explodes. GOTCHA (bit us same day): a useEffect deps array that
  references a const/useState declared LATER in the component is a temporal-dead-zone
  ReferenceError at render - the build compiles fine, the app blanks at runtime (the
  DesktopLayout error boundary catches it panel-wide). When adding a dep, verify the
  declaration sits above the effect, then headless-verify the viewer (playwright +
  box-minted LTK + route-fulfilled /app/ index).

**G. 2026-07-24 Wave Viewer regression handoff - SOURCE COMPLETE; DEV
BUILD/RETEST REQUIRED.** The source state used by the Windows regression work is
captured on branch `codex/wave-viewer-regression-loop-20260724` with its durable
workflow in `docs/testing/WAVE_VIEWER_LOOP.md`.

- The opportunity filter is a two-source state machine: its one valid day-range
  segment selects a server-side OppList4 membership set, while other predicates
  filter in the browser. AI predicates use scores anchored to the baseline
  opportunity set. They may remove rows from the active server range but must
  never add rows outside it, and token order must not change membership.
- Incomplete or invalid tokens retain the last valid rows with explicit
  guidance. Unknown bare words are invalid while ticker-shaped bare searches
  remain supported. Filtering is derived synchronously from the current input,
  so a previous result cannot remain visible during a delayed effect window.
- Sorting is presentation-only. A Win% or PredR header click must never rewrite
  the filter, server range, recurrence, or source membership. Stale async
  responses cannot override a later filter clear or recurrence reset, and a
  source-changing transition must show matching rows or an honest bounded
  Loading state.
- The Wave Viewer and Opportunity Table own independent recurrence state. Viewer
  cycle or viewer-years changes, including deep links and reloads, must never
  overwrite the table's saved years/partial pair.

---

## Publication and futures quote repair (2026-09-10)

`site/home_opportunities.py` consumes the engine's OppList4 receipt directly:
columns 7/8 are `avg_profit2` (TWA) and `sharpe_ratio2` (TWR). The former
placeholder formulas were invalid and are removed. CSV `days` and viewer links
are inclusive calendar counts (`daysOut + 1`); endpoint filters still take raw
offsets. Homepage window ends use `start + days - 1`. The featured ledger keeps
its existing raw `daysOut` storage contract; only display/link adapters add one.

`ops/install_site_refresh_cron.sh` owns the homepage, scorecard, and static
daily-pick jobs. Dev follows `/home/flask/.tw2-app-current`; staging/production
WEB boxes follow `/home/flask`. `ops/run_site_refresh.sh` sources the environment
and serializes these jobs on `/var/lib/tradewave/site/refresh.lock`. The homepage
job refreshes the CSV before rendering at 07:00 UTC weekdays. Application source
and templates follow the executing release; durable pick/CSV data stays under
`/home/flask/site/data`. Content previews can supply `--opportunities-csv` and
`--output-dir`; `--content-only` preserves the ledger and writes SVGs only to the
selected output directory. The homepage distinguishes record refresh date from
latest pick selection date.

New featured picks require complete scorer metadata through the latest completed
US session, using the existing EOD calendar policy. Model/data identity must stay
unchanged before and after `/select`; accepted provenance is saved with the pick.
An old pick may remain in the dated historical ledger, but stale scorer inputs
cannot create a new daily entry. On September 10 UTC, 24/26 dev context sources
reach September 9; vendor ADVN.INDX and DECN.INDX still end August 28. Both remain
in EODHD's active catalog and are absent from its delisted catalog. No confirmed
discontinuation or interchangeable replacement has been established. NSHU/NSHD
also end August 28 and have different historical values. Do not substitute,
forward-fill, relabel, or weaken the model freshness gate.

The futures board can use up to 128 resource-specific local COMM closes when the
central quote service supplies no usable namespaced prices. The equity fallback
limit remains 12, the cache remains bounded, and every fallback carries its actual
date and `source=eod_close`. This provides the correct Live Cattle LE quote while
continuing to reject the colliding Lands' End equity price; it does not add an
intraday futures subscription. Focused checks cover full-board gaps, cache bounds,
direct engine receipt mapping, inclusive dates, and stale/changing scorer identity.

## 14. Memory cleanup (from the audit)

The old store `/home/afshin/.claude/projects/-home-afshin/memory/` is a near-duplicate
of the active `/root/.claude/projects/-home-flask/memory/` plus some unique
historical files. This doc supersedes the collective memory content.
- **Superseded (safe to archive):** both `MEMORY.md` bullet indexes (replaced by
  this doc as the canonical map), `project_tw2_two_envs_decision.md` (reversed by
  staging-kept), `project_tw2_environments.md` (outdated topology),
  `project_tw2_milestone1_state.md` + `project_tw2_dev_vm_176.md` (stale snapshots),
  the `*_2026_05_06` build/hardening logs (historical), and the old store's verbatim duplicates.
- **Keep (active rules/context):** the `feedback_*` files, the invariant memories
  (open-paywall, resource-keys, stripe-shared, legacy-billing, cloudflare-tunnels,
  deploy-gotchas, react-deploy, staging-kept, content-sync, domain-split, roles,
  gunicorn-reload), `reference_tw_level_gating`, `reference_tw1_*`, `user_profile`.
- **Going forward:** memories should be short pointers/deltas; this doc carries the
  full picture.

### SMN median-label rendering (September23, TW-BUG-0015)

SMN `chartkit.record_bars` measures the 11-point median label in display pixels. It reserves a right gutter clear of the final bar and verifies the rendered bounds; excessive width falls back to a dashed-line key below the subtitle. This is presentation geometry only. Existing TradeWave medians and study values pass through unchanged. For retained static-asset repairs, preserve original article receipts/provenance, overlay only hash-bound chart assets on an immutable copy of the current Dev web tree, and record renderer source plus old/new hashes in `chart-repair-provenance.json`. Use the existing guarded installer activation, rollback and finalization; do not regenerate approved articles or reset their immutable daily receipts. See the bug record for exact tested/live evidence.

Tara published-list follow-ups such as "how about midcaps" and "how about micaps" select the list; genuine how-to requests explain direct selection from the top-left market dropdown, with admin-published lists at the bottom and personal watchlists treated separately.

### Watchlist CSV US-symbol validation (October 15, 2026)

CSV detection retains its existing best-match resource selection and constituent
CSV caches. When that selected resource maps to US and some symbols are unmatched,
it checks exact Code membership in EODHD's full active US exchange catalog, cached
separately for one hour. This admits US ADRs without inserting them into index
constituents or changing market/chart calculations. Catalog retrieval is one
bounded request; failure returns an explicit error and prevents partial import.
Non-US imports and all-constituent matches retain their previous path. Selection
ambiguity (for example a BP-only file selecting London) is not automatically
reinterpreted as a US listing. See TW-BUG-0033 for tests and live evidence.

Manual watchlist names require normalized exact provider Code and Exchange in
`get_name_from_ticker.get_security_name_from_ticker`; non-provider markets retain
exact local CSV lookup. NameFromTicker and direct insertion share the normalized
`security_name_exact_v2_{exchange}_{symbol}` cache namespace, bypassing old persistent
fuzzy-match entries without mutating them. Manual insertion validates against the
stored watchlist resource's exchange before duplicate checks or writes; the caller
preserves its list and displays server rejection when no items array is returned.
Resource groups keep their existing exchange mapping. This does not rewrite existing
customer lists or change the separate CSV detection policy. TW-BUG-0035 owns candidate
and environment verification evidence.
