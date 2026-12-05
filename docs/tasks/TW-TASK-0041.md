# TW-TASK-0041: Tara reads the user's portfolios and adds a pattern through a confirm card

- Status: fixed on branch, awaiting dev activation
- Confidence: unit and route tests pass; engine contract probed read-only on dev; no live save and no browser check yet
- Priority: P2 - new Tara capability (owner priority; same loop as MCP-01)
- First observed / last updated: 2026-12-05
- Executor/session/claim time: Claude Code (subagent of the orchestrating session), 2026-12-05
- Authorization: Afshin, 2026-12-05, "option A": read portfolios and saved patterns; add an exact
  pattern only after a confirm tap; no delete, move, rename or portfolio creation; plan limits
  apply. Build on a branch, push the branch only. Dev activation is the orchestrator's.

## Goal, Scope and Acceptance

1. READ. "What lists do I have?", "what's in my Swing list?", "which of my saved patterns start
   this week?", "is AAPL Dec 1 in any of my lists?", "is this saved?" are answered from the stored
   records, on desktop and on the phone sheet.
2. ADD. "Save this", "add this to my Swing list", "add the second one to my Swing list" return a
   card with the exact pattern (symbol, direction, dates, days, lookback, cycle, market, list) and
   Add / Cancel. Nothing is saved until Add is pressed. The server validates ownership, plan
   market, date lock, the saved-pattern cap and duplicates, and saves through the app's own
   `/dr_report_publish` route as the signed-in user.
3. NOT in this version: delete, move, rename, create. Those requests get a pointer to the
   Portfolio Manager.
4. A plan limit is stated plainly and nothing is saved.

## Design decisions (with reasons)

- **A deterministic route, no model tool.** Portfolio requests are classified and answered in
  code before any model call (`tara_portfolios.classify`). Reason: this codebase moved number and
  list answers to engine routes (TW-TASK-0033/0035) because model-typed rows drifted; the tool
  loop's view-intent guards would also fight "show me my Swing list"; and it keeps the stored
  records and free-text list names out of the prompt (the printed answer does stay in the
  chat history like any other answer, so a later model turn can read it). Cost: a loosely worded question falls to
  the normal chat path, where the KB tells Tara which plain questions work. A thin
  model-side routing tool can be added later on the same functions if recall proves too low.
- **Reads go straight to the existing redis db2 keys** through `portfolio_access.py` (pure
  functions, client injected), not through `/dr_report_list` (one call per list, two price
  lookups per record, an activity-log line each). The same module is the intended base for the
  MCP/API portfolio tools.
- **The save is a loopback `POST /dr_report_publish` as the user**, not a new writer. Zero change
  to the publish route; record, slug, report render, lifetime and daily quotas, and activity log
  are identical to a click on the + icon.
- **Direction and Sharpe come from the engine** (loopback `ChartData4`, the Wave Viewer's own
  request) when the card is made. The engine's echoed request must equal the asked pattern, so a
  plan clamp (locked date, capped lookback) produces no card instead of a different pattern.
- **Confirm token** = HS256 JWT, key HMAC-SHA256(SECRET_KEY, "tara-portfolio-add:v1"), audience
  `tara-portfolio-add`, 15 minutes, bound to user + turn + exact spec + list id, one-time `jti`.
  The card is drawn only from the structured `portfolio_confirm` response field.
- **"The second one"** is resolved from `listed_rows`: the server returns the exact setups of the
  rows an answer shows, the app sends them back with the next message, the server validates them
  again. No server-side conversation state.
- **Which list when none is named:** the current list (the + icon's), `&` and unknown fall back
  to id 0, like the Remind me bell.
- **Duplicates:** already in the target list, or in any list when none was named, means no card.
  A different list named on purpose gets a card that says "Also saved in X."
- **"Starts this week" matches the saved start date** (a saved pattern is a dated window, as the
  Portfolio Manager shows it), not the month-day anniversary of an older record.

Persistent formats: **none added.** No new redis key, no new record field. The one-time claim
reuses the existing expiring `tara:action-result:<sha256>` keys (db0). The action audit log gains
an event name, `tara_portfolio_add`.

## Acceptance and Regression Checks

- `tests/test_tara_portfolios.py` (142 tests after the review round): classifier positives and negatives, exact read
  replies, user isolation, escaping, every refusal before a card, token binding (user, expiry,
  key separation, forged and session tokens), the tap (exact publish arguments, replay, concurrent
  taps, re-checked limits, renamed and removed lists, route refusals), and the chat route plus
  `/chatbot/portfolio_add` end to end on both surfaces.
- `web-react`: `taraPortfolioConfirm.test.js`, `Chatbot.portfolio.test.js` (26 tests): card from
  the structured field only, Add posts only session + confirm, Cancel posts nothing, reply markup
  cannot draw a card or start a save, listed rows round trip, phone card.
- Read-only probe of the running dev engine (2026-12-05, `tara_portfolios.engine_chart` +
  `engine_values` against `127.0.0.1:5000` with a synthetic signed-in user; nothing written):
  Strategist AAPL 30 days / 10 years returned the exact echo with `Trade Dir` and `Sharpe Ratio`
  (also for `pe2-10`); an Explorer token got 403 `market_not_in_plan` for NASDAQ 100, an echo with
  today's date for a future Dow 30 start (date lock) and an echo of 10 years for a 25-year ask
  (lookback cap), each of which the code turns into "no card"; an unknown symbol returned no
  stats. Gotcha: a synthetic appserver token must carry `ipv4`, `country_code` and `zip`, or
  `get_geo_from_token` raises and the route answers an HTML 500.
- Not run: a live `/dr_report_publish` call (it writes a record, renders a report and posts to
  the blog queue) and any browser check. `publish` is exercised against a mock of `requests`;
  its path and the route's answers are verified by reading the appserver source and the React
  + icon call.

## Implementation and Handoff

- Branch `feat/tara-portfolios`, worktree `/home/flask/.tw2-worktrees/tara-portfolios`. SHA: see
  `git log -1 -- docs/tasks/TW-TASK-0041.md` and the completion report.
- New: `appserver/appserver/portfolio_access.py`, `appserver/appserver/tara_portfolios.py`,
  `tests/test_tara_portfolios.py`, `web-react/src/components/taraPortfolioConfirm.js` (+ test),
  `TaraPortfolioConfirm.js`, `Chatbot.portfolio.test.js`.
- Changed: `chatbot.py` (route in `chat()`, `/chatbot/portfolio_add`, `listed_rows`,
  `portfolio_confirm`), `tara_research.py` (format-A screen rows register their exact setups),
  `tara_prompt_context.py` and `chatbot_knowledge.txt` (what Tara may say), `Chatbot.js`,
  `styles/Chatbot.css`, `docs/TRADEWAVE_ECOSYSTEM.md` (section 7C and invariant 23).
- Needs on activation: appserver restart (Python + knowledge file) and one React build. No
  migration, no config, no dependency.
- Rollback: previous backend and frontend pointers. No stored data changes shape, so a rollback
  leaves nothing behind; patterns saved through the card are ordinary saved patterns.
- Risks: a classifier false positive answers with the user's list instead of the model's answer
  (truthful, never a save); a false negative goes to the model, which is told not to guess list
  contents. A list name with `/` cannot be saved to from chat.

## Environment Verification

Dev: pending (not deployed by this task). Staging: not checked. Production: not checked.

Manual checks owed on dev, desktop and phone: the four read questions; "save this" then Add and
the row appearing in the Portfolio Manager with the same slug format as a + save; Cancel; a second
Add of the same pattern; an Explorer account at its 5-pattern cap; a market outside the plan; a
date-locked start date; "add the second one to my Swing list" after a screen and after a list.

## History

- 2026-12-05, Claude Code: designed, built and unit-tested on the branch; pushed for the
  orchestrator to activate on dev (a8476a0e).
- 2026-12-05, Claude Code: independent review of a8476a0e found no security P0/P1. Fixed on the
  same branch, each with tests: "this week/this month" read as "this pattern" (P1); chat
  hijacks from a bare "list"/"what"/"saved"; a clause read as a list name; the false "model
  never sees the lists" comment; a false "nothing was saved" after a timeout, 5xx or read-back
  error (now "could not confirm", one-time id kept); the rename race (says where the record
  landed); no portfolio access for user `0` or level `0`; long stored symbols shown in reads;
  Cancel spends the card on the server; the `turn` claim is format-checked and written to the
  audit line; the remembered list is cleared by an unrelated answer.
  Not changed, noted only: the app's own `/dr_report_publish` read-modify-write race on a double
  submit (pre-existing; Tara's one-time id keeps one card from racing itself), and
  `tara_gateway._loopback_json` logging the `requests` exception text, which can carry the
  request URL with its token query (pre-existing; the new portfolio calls log the exception
  class only).
