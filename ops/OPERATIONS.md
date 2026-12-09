# TW2 Operations - the one map

If you're lost, start here. Everything below is reproducible from committed scripts in `ops/staging/`.

## The 3 operations (don't confuse them)

All run from dev (`.176`). An env = 2 boxes (web + app).

| Operation | Command | Touches | When |
|---|---|---|---|
| **Deploy code** | `bash ops/deploy.sh {staging\|prod}` | both web+app in one command: pull, restart, ship React, reload nginx | every code update - the normal flow |
| **Compile React** | `sudo -u flask bash -lc 'cd <clean-current-main-worktree>/web-react && npm run build'` | nothing (builds the dev candidate or qualified artifact) | once when `web-react/src` changed; never for backend/docs-only work |
| **Build a box** | `ops/staging/run.sh {staging\|prod} <script>` | one script -> one box (or runs on dev + reaches out); run the ordered sequence under "Rebuild a box from scratch" | rare - new box / full rebuild from bare metal |

To sync staging+prod with the latest code: (React build if `web-react/src` changed) -> `deploy.sh staging` -> verify -> `deploy.sh prod`. `run.sh` is NOT part of a routine deploy.

## Boxes

3 infrastructures (decision 2026-05-22: keep all three until ops are smooth, then maybe drop dev or staging). **Promotion flow: dev → staging → prod.** All hostnames are Cloudflare tunnels, not A records (do not convert to A — see memory `tw2-cloudflare-tunnels`).

| Role | Public IP | VLAN | Hostname | SSH |
|---|---|---|---|---|
| dev (single box, all tiers) | 192.168.1.176 | — | tw2-dev.trxstat.com | local |
| stage-web | 185.53.209.8 | 10.0.0.94 | tw2-stage.trxstat.com | `ssh root@185.53.209.8 -p 4369` |
| stage-app | 199.244.48.157 | 10.0.0.92 | tw2-stage-app.trxstat.com | `ssh root@199.244.48.157 -p 4369` |
| prod-web | 194.113.195.141 | 10.0.0.98 | tradewave.ai | `ssh root@194.113.195.141 -p 4369` |
| prod-app | 138.128.240.115 | 10.0.0.96 | tw2-prod-app.trxstat.com | `ssh root@138.128.240.115 -p 4369` |

2 CPU / 2 GB each. TW1 prod web is `10.0.0.40` (Kamatera VLAN). Prod SSH is `root@<ip> -p 4369`, same pattern as staging (confirmed 2026-05-22).

## SMN Dev Outage and Temporary Static Recovery

September23 chart-label repair: SMN sourcec7e56157acf097b8a47bc47abcf6b3cfb8dbcea4, web `/var/www/smn-dev-recovery/chart-labels-20260923-c7e56157ac`,36 retained articles. A scoped presentation-only package repairs48 September22/23 desktop chart assets while preserving653 other existing files and original article provenance. `chart-repair-provenance.json` binds old/new hashes to the renderer source. Guarded installer activate/rollback/finalize manages the lock and pointers; state is `/var/lib/tradewave/release-state/smn-chart-labels-20260923-c7e56157ac`. TW-BUG-0015 owns verification and rollback. Daily receipts stay completed; no writing replay.


SMN Dev runs on its own VirtualBox VM `SMN` at `192.168.1.180`, not on TW2
`192.168.1.176`. Its normal hostname is `smn-dev.trxstat.com`, application root
`/home/flask/blog`, and static root `/var/www/smn`. The old SMN vhost/files left
on TW2 are not the current development site. Check the public SMN hostname
independently of TradeWave health, especially after a host restart.

September26 generation dashboard on primary Dev: SMN main/live source
`77bf3468809f22a690f4d4543779b6b39f00bd7c`; `/opt/smn-daily/current` points
to `/opt/smn-daily/releases/77bf3468809f22a690f4d4543779b6b39f00bd7c`
(previous pointer `ea90f9b0ee0e9a5bda4e18fb97eec13938fd852a`). The original
`/etc/systemd/system/pub_dashboard.service` remains; drop-in
`/etc/systemd/system/pub_dashboard.service.d/20-generation.conf` sets the working
directory to `/opt/smn-daily/current/blog`, `SMN_DAILY_STATE_ROOT` to
`/var/lib/tradewave/smn-daily`, and `PYTHONDONTWRITEBYTECODE=1`. The dashboard
remains private LAN on `http://192.168.1.180:7172/` with its existing auth mode;
no public route/SSO activation occurred. The Generation panel stores a profile
for new editions, and read-only run details come from saved usage receipts.
The API choices are disabled until adapters exist; selecting a profile does not
prove that provider's server login. Claude subscription auth is verified and
selected; server ChatGPT sign-in and daily timer cutover remain pending. The
cost display is a CLI-reported API-equivalent estimate, not a subscription
invoice. The September26 Claude comparison is a private preview with five
reviewed articles and one held AAPL; no publication receipt was created.
TW-TASK-0009 holds exact tests, costs and comparison-run state.

For Cloudflare 1033, inspect the exact DNS CNAME and that tunnel's connections,
then check SSH/LAN reachability of its owning VM. A healthy TW2 tunnel does not
imply the separate SMN tunnel is connected. Check the VirtualBox guest is running,
then nginx/cloudflared inside the guest, before changing application code.
VM startup after host boot must be configured and tested on the actual VirtualBox
host; enabling a guest service cannot start a powered-off VM. Never enable content
publishing/email schedulers as part of a static-site availability repair.



September22 current state: SMN source c2beec6778c89592a8e12d3ac4266d8aea9e0ac0, recovery web /var/www/smn-dev-recovery/20260922-c2beec6778,30 retained articles. Routine failures use the committed SUBSCRIPTION_DAILY_RUNBOOK autonomous recovery policy; original attempts remain intact and canonical completion receipts prevent duplicates. TW-TASK-0005 records live proof and prior-pointer rollback. Production and primary .180 unchanged.

September 21 verified cumulative homepage: SMN main/live 82fedc6c23585b733b26d7e770ca42a970b1c3a6. Root serves the production wire template with 24 retained articles from September 8, 10, 17 and 21. Daily publication merges by URL without deleting prior files; homepage displays 14 days/up to 50 items, with full archive search. Linux retention/idempotency/rollback tests: 13 passed. Live: 12 article layouts, 144 public hashes, older article search, desktop/mobile pixels verified. No new model calls, article rewrites, math or production changes. Record /var/lib/tradewave/release-state/smn-edition-20260921-82fedc6c23 is live_verified. Previous web 20260921-6557b93bf9 and code 6557b93bf98dc4cf7c13e59e256a3b0897a80dec retained for rollback. ACTIVE daily 07:00 America/New_York automation uses smn-home-integrated-20260921; immutable edition root remains smn-review-20260921/production-style. Evidence: docs/tasks/evidence/TW-TASK-0005-home-archive-20260921.json; local smn-review-20260921/home-archive/replay/2026-09-21.
September 9 emergency recovery: `ops/nginx/smn-dev-failover.conf` can serve only
the already approved September 8 edition from
`/var/www/smn-dev-recovery/current` on TW2. All 97 public artifact files were
hash-checked through nginx; the public edition, QQQ article, hero and seasonal
charts were checked in a browser. The initial home route temporarily redirected to that
edition. Other SMN archives/services are not part of this fallback.

The actual loaded TW2 vhost is `/etc/nginx/sites-enabled/smn-dev`, a regular file,
not a symlink to `sites-available/smn-dev`. Inspect `nginx -T` and real paths;
changing the unused available file does not activate the route.

Recovery state is `/var/lib/tradewave/release-state/smn-dev-outage-20260909` on
TW2. `dns-before.json` preserves the original record;
`smn-dev.enabled.before` preserves the active vhost; `temporary-recovery-verified.json`
records fallback activation. Credentials remain only in their existing protected
store and must never enter receipts, Git or chat. DNS record ID and tunnel IDs
are identifiers, not credentials.

The primary CNAME is `d6a0e630-1657-4d77-8595-acf7a969e7f5.cfargotunnel.com`;
the temporary fallback uses TW2's `9d56b19d-16a6-4f01-b818-d9ead4ec3e2a.cfargotunnel.com`.
Before restoration, prove `.180` serves the current homepage/edition and its
primary tunnel is connected. Under the short dev lock, restore only this DNS
record's previous content, keep proxying/TTL unchanged, verify the full public
homepage plus an edition article, then restore the saved TW2 enabled vhost and
validate/reload nginx. Record a `primary-restored.json` receipt. Preserve the
fallback artifact and backups until the primary has been verified; do not delete
or rewrite the primary VM's site, source, catalogs, queues or production.

## What runs where

**stage-app** = APIs + data. gunicorn `appserver:app` on **:80** (no nginx; CAP_NET_BIND_SERVICE). Postgres, Redis (user data). cloudflared → `tw2-stage-app.trxstat.com`. Has `/home/flask/data/` (US subset, 12 GB). DB backups live here.

**stage-web** = everything else. gunicorn `app:app` on :5500 behind nginx. cloudflared → `tw2-stage.trxstat.com` + `smn-stage.trxstat.com`. Serves `/var/www/tradewave/` + `/var/www/smn/`. Runs SMN pipeline (blog-queue + article-processor systemd) + all content/email crons. Has `csv/US` for ticker/scorecard generators.

Staging intentionally carries only US and INDX market data to control SSD cost. ETF, COMM,
FOREX, FOREX_LQ, CC, GBOND, LSE, and TO symbol lists are absent by design. Their eight updater
failures can make aggregate status `ok:false` even when US and INDX are current. Do not add
those datasets or storage, rerun an already successful catch-up, or use absent markets for
staging release contracts.

## Services (systemd, both boxes auto-restart on failure)

- stage-app: `tradewave-appserver`, postgresql, redis-server, cloudflared, chrony
- stage-web: `tradewave-web`, `tradewave-blog-queue`, `tradewave-article-processor`, nginx, redis-server, cloudflared, chrony

Health: `systemctl is-active <svc>`. Logs: `/var/log/tradewave/*.log` (rotated daily ×14).

## Deploy a code change

The mandatory cross-agent policy is `docs/RELEASE_PROCESS.md`, implemented for agents by
`.claude/skills/tradewave-deployment-manager/SKILL.md`. It separates fast dev completion
from qualified staging/production release.

For substantive application/runtime work, a normal change request includes the **fast dev
loop**: task isolation, focused affected-surface tests, one affected build when required, a short activation
lock, a live changed-behavior smoke, commit/push, and main/dev application parity. Afshin does
not manage branches, commits, worktrees, handoffs, builds, or locks. `local only` or
`do not deploy` disables dev activation. Documentation/policy-only commits need no runtime
activation when the application tree is unchanged.

The full regression, named release/manifest, dated release-risk audit, immutable artifact
qualification, target inventory, broad account-tier/browser gates, snapshots, and complete
rollback rehearsal begin when staging is requested. A base unit or `/home/flask` update
still does not prove activation when a drop-in points at `.tw2-app-current`.
`verify_deploy.sh` reporting `CLEAN` is supporting evidence only.

### Homepage Content and Report-Funnel Changes

For a homepage content-only edit, run the candidate's
`site/generate_home_page.py --content-only` with the environment loaded. This
reuses the latest logged daily pick instead of invoking the pick selector/writer.
`--output-dir <isolated-preview-dir>` emits a review page and its assets without
replacing live `home.html`. It still reads quotes/prices and refreshes the derived
featured-chart SVG; it is not an offline render. Never use the ordinary daily-pick
writer merely to publish copy. Keep the existing ledger checksum unchanged.

Before activation, retain the actual served `/var/www/tradewave/home.html`, active
source template/generator, effective nginx snippet and resolved application/build
pointers. The 2026-08-27 report-card change's exact pre-change copy is in
`/var/lib/tradewave/homepage-backups/20260827-report-funnel` on DEV; its
`rollback.sh` restores the page, web runtime pointer and nginx snippet without
touching the database or unrelated application files. The saved page is a point-in-time
snapshot, including its then-current prices/track record. For a later design-only
rollback, restore the saved source in a new task and regenerate current data using
`--content-only`; do not restore an old application pointer over subsequent releases.

Report-funnel backend changes restart only `tradewave-web`; homepage-only changes
need regeneration, not a React build. GA4 browser collection requires the canonical
`ops/nginx/snippets/security_headers.conf`: Google Tag Manager in `script-src`,
GA/Analytics collection origins in `connect-src`. Both staging bootstrap paths
carry the same policy. `ops/deploy.sh` already installs this snippet, so qualified
staging/production promotion needs no manual generated-page patch. Validate nginx
before reload. Reference: https://developers.google.com/tag-platform/security/guides/csp

Production collection additionally requires `TW2_GA_MEASUREMENT_ID` and
`GA4_MP_API_SECRET` in the web service environment, followed by a web restart and
fresh homepage generation. The 2026-08-27 read-only audit found the measurement ID
present but the MP secret absent, and the live CSP still blocked collection.
An authorized human operator must enable the secret during production promotion;
never print it or route it through chat. Keep DEV/staging off the production GA
property. Verify accepted browser/server events in GA after promotion before
claiming collection is live; the DEV tests use mocks and the test database only.
Durable stage definitions and known limits live in the ecosystem doc's
"Free-report acquisition and attribution" entry. No report email, billing event,
production configuration change, or historical backfill is part of the DEV smoke.

### Webinar listing and registration

The existing hourly web cron runs `site/generate_webinar_page.py --force` as
`flask` after loading `/etc/tradewave/secrets.env`. To refresh the listing,
run only that generator; it emits `/webinars/`, the public JSON feed and the
`/webinar/` compatibility redirect. No whole-site regeneration is needed.

The TW-BUG-0028 registration candidate accepts the Google source's `zoom url`
header while retaining `Webinar Link` precedence. Its separate web-runtime
setting `MAILERLITE_WEBINAR_REGISTRATION_ENABLED=1` opts in only public webinar
registration writes and is ignored outside production. It defaults off.
`MAILERLITE_OUTBOUND_ENABLED` remains unchanged and controls all existing
application/lifecycle writes. No MailerLite credentials or groups need replacing.
The new setting requires a restart of the affected `tradewave-web` process.

This candidate is not activated or staging-qualified. The current release,
snapshot, exact-artifact and human production-operator gates still apply.
Do not copy four files into production, enable the global switch, or promote
unrelated main changes as a shortcut. The exact tested commit, configuration
requirement, target availability and pending gates belong to
`docs/bugs/TW-BUG-0028.md`.

Complete candidate preparation is supported by `ops/webinar_artifact.py`:
`build`, `verify` and `materialize` bind a committed production baseline to the
exact four tested repair file hashes and preserve every other tracked file.
`plan` produces web-only activation/rollback review material with execution
explicitly disabled. `ops/check_webinar_artifact.py` cold-imports that complete
payload and verifies real-source/no-sending and mocked-provider route behavior.
These tools do not authorize live activation or change the existing deployment
gates. See `docs/WEBINAR_SCOPED_CANDIDATE.md` for actual commands and boundaries.

For the explicitly owner-approved `tw2-20261008-webinar-01` release only,
`ops/activate_webinar_release.py {activate|verify|finalize|rollback} --repo
<private-source-repo> --manifest <qualified-release.json>` implements the bounded
web-service operation. It checks canonical main/control hashes, the full pinned
artifact, exact clean target baseline and unchanged frontend before activation.
It enables only production webinar writes, preserves the default global switch,
and arms a 20-minute rollback watchdog. `finalize` requires a valid manifest with
all external environment gates passed before disarming the watchdog. Policy and
operator approval are recorded in `docs/RELEASE_PROCESS.md`; other releases
retain the ordinary procedure and operator boundary.

### Static Regeneration and Release Coordination

Static-site regeneration remains fail-closed for generator, authentication, and
write failures. `home_opportunities.py` has one explicit data-empty outcome: when
there are no qualifying Long patterns it exits `2` and promises to leave the
existing CSV unchanged. `regen_site.sh` treats only that exact log marker plus an
unchanged, non-empty, schema-headed CSV checksum as `PRESERVE`; every other nonzero
result remains a deployment failure. This prevents a day when the configured
7-60-day homepage slice contains only Short patterns from blocking an unrelated
application release without allowing stale-data writes or hiding a real generator
error. It does not change or reclassify the broader opportunity table.

Initialize durable coordination/release state once with
`sudo bash /home/flask/ops/init_release_state.sh`. It creates only
`/var/lib/tradewave/release-state` as `flask:flask` mode `0750` and refuses
symlink or non-directory collisions. For routine dev, test and build first. Then atomically
acquire `/var/lib/tradewave/release-state/dev-activation.lock` with `mkdir`, write
owner/task metadata, refetch `origin/main`, activate, smoke-test, update main without force,
prove application parity, and release promptly. If main moved, release, integrate, rerun only
affected checks/builds, and retry.

A plain staging-deploy request authorizes the sole release manager to execute the entire
repository, dev, and staging workflow without asking Afshin to run commands or restate this
runbook. Every manager-started staging deployment includes automatic rollback and records
`execution_mode=manager-live-write`. Production remains read-only for agents; Afshin or his
designated human operator executes production writes. If staging rollback fails, mark
`rollback_required`, stop further writes, and report the exact live state.

> **THIS SECTION IS THE SINGLE SOURCE OF TRUTH FOR DEPLOYMENT.** Any change that
> alters how a deploy works — a new systemd service, a new build artifact, a new
> env var that must be set on a box, a new cross-tier file, a new generator to
> re-run, a changed restart target — **MUST be reflected here in the same commit**.
> If you deploy something in a way that isn't written here, write it here. Do not
> let the real process drift out of this doc.

**Qualified promotion command (one per env):** `bash ops/deploy.sh staging` → verify →
`bash ops/deploy.sh prod`. Use it only after the staging/production gates in
`docs/RELEASE_PROCESS.md` have qualified and locked the exact source/artifact. The script
runs the mechanical pre-flight, pull/restart, React, and nginx steps and aborts if
`TW2_PUBLIC_HOST` is unset.

Before staging, `origin/main` must equal the exact approved release SHA and the manifest's
`main_locked_sha`. That ref must not move between staging deployment, staging approval, and
production promotion. Before either target is changed, classify every target file, effective
unit/drop-in, live process path, and frontend artifact that differs from its recorded Git or
release object. Never overwrite an unclassified difference.

The APP pre-flight enforces the supported low-traffic baseline of 2 CPUs / 4 GB
for both staging and production. Capacity scales above that baseline in response
to observed traffic.
Host, identity, clean-tree, disk, service, route, and post-deploy health gates
remain fail-closed. Capacity performance should be interpreted against the
traffic level and footprint recorded for the test.

Tara's tracked release policy is identical in dev, staging, and production.
Deterministic answers run first. Every remaining model-bound turn starts on OpenAI
`gpt-5.6-luna`; the existing `claude-haiku-4-5-20251001` is runtime fallback only
after a classified OpenAI request, API, connection, or adapter failure.
`TARA_OPENAI_CANARY_PERCENT` is retired and must be absent from normal runtime
configuration. `OPENAI_KEY`, `ANTHROPIC_TOKEN`, and `TARA_GATEWAY_KEY` must all be
present; a missing primary credential fails preflight and never selects Haiku.
Operational logs name the actual provider and exact model for every model-bound
turn. Fallback logs contain only the provider/model names and a bounded failure
category, never request bodies or customer content.

For a Tara-only backend release whose reviewed diff does not touch React, static
pages, nginx, migrations, dependencies, or other services, use the immutable
release-directory path instead of the full site-regenerating deploy:

1. Create `/home/flask/.tw2-releases/<release-sha>` as a clean detached worktree
   of the exact canonical release commit on each target.
2. Compute the approved backend fingerprint with
   `ops/verify_tara_release.py`; it includes the Git SHA, model policy, prompt
   hash/version, planner hash, and non-secret configuration hash.
3. On the app box run
   `bash <release-dir>/ops/activate_tara_release.sh <release-dir> <fingerprint>`.
   This snapshots the previous source/config/unit state, removes the retired
   canary line, atomically switches `/home/flask/.tw2-app-current`, installs
   appserver and API-gateway pointer drop-ins, restarts the coupled services, and
   runs deterministic plus genuinely model-bound live gates.
4. Verify the active frontend bundle and the homepage and 100-Year Pattern hashes
   on the web tier are unchanged. Do not rebuild React when `web-react/src` did
   not change.

Each activation prints one environment-specific rollback script and roll-forward
script under `/root/tradewave-snapshots/tara-parity-<env>-<timestamp>/`. Dev must
execute and verify both scripts before staging. A failed post-activation gate
automatically executes the rollback script.

**Promotion flow: dev → staging → prod**, one env at a time. Code is edited and
tested on dev (`.176`), then promoted. The **React bundle is built ONCE on dev**
(env-agnostic, runtime-gated by `window.tw2_env`) and the *same* bundle is copied
to stage-web then prod-web — never rebuilt per env.

Each box holds the full repo at `/home/flask`, so the rule is simple:
**`git pull` on every box of the target env, then restart only the service(s)
whose code changed** (gunicorn does NOT auto-reload). Pulling everywhere is
idempotent and avoids cross-tier "which box needs this file" puzzles.

### 0. Complete the change on dev

Agents perform this fast sequence automatically; it is not an owner checklist:

1. Fetch current `origin/main` as `flask` and use a dedicated task worktree.
2. Run focused affected-surface tests, then commit and push only the task-owned change.
3. Integrate it into a clean current-main worktree. Build only affected artifacts once.
4. Acquire the dev lock after testing/building and immediately refetch main. If main moved,
   release, integrate, and repeat only affected checks/builds.
5. Record previous pointers, activate through the actual runtime mechanism, restart only
   affected services, and live-smoke the changed behavior. UI changes require a rendered
   interaction assertion; backend/static changes require their relevant live assertion.
6. Advance `origin/main` without force. On a concurrency failure, roll dev back and retry
   from newer main.
7. Prove current main's application tree, active source, and affected provenance match,
   release the lock, and report the SHA as staging-ready.

Staging-ready means clean, pushed, live on dev, and focused-tested. The full suite, release
manifest, target audit, snapshots, and broad release gates have not run yet.

All Git/build/file operations on every box run as **`sudo -u flask`**. Root ownership in
`/home/flask` breaks later fetches and builds. Never edit or commit from the operational
`/home/flask` checkout.

### 1. Pre-flight on the target env (before restarting)
The app derives `domain_root`/`tw2_public_url` from **`TW2_PUBLIC_HOST`**; if unset/wrong, all URLs fall back to `tw2-dev`. Check BOTH boxes of the target:
```
ssh root@<box> -p 4369 "grep -E 'TW2_PUBLIC_HOST|TW2_ENV' /etc/tradewave/secrets.env; systemctl cat tradewave-web 2>/dev/null | grep TW2_PUBLIC_HOST"
```
Expect: staging → `tw2-stage.trxstat.com` (+ `TW2_ENV=staging`); prod →
`TW2_PUBLIC_HOST=tradewave.ai` + `TW2_ENV=prod`. The deploy preflight requires
`TW2_ENV` in `secrets.env` on both boxes because cron does not inherit a systemd
override. A systemd override may still replace `TW2_PUBLIC_HOST` for a service,
so keep it consistent with `secrets.env`.

MailerLite application lifecycle writes are separately fail-closed. On staging,
keep `MAILERLITE_OUTBOUND_ENABLED=0`; `config.py` also requires `TW2_ENV=prod`, so
a staging token cannot mutate the shared MailerLite account. Before production
activation, the prod web box needs these values in `/etc/tradewave/secrets.env`:

```
TW2_ENV=prod
MAILERLITE_API_KEY=<connect API credential, or use the existing MAILERLITE_TOKEN fallback>
MAILERLITE_TRIAL_STARTED_GROUP_ID=<new-signup 7-day journey trigger group>
MAILERLITE_TRIAL_ENDED_EXPLORER_GROUP_ID=<post-trial Explorer journey trigger group>
MAILERLITE_WINBACK_GROUP_ID=<former-paid Explorer trust-letter trigger group>
MAILERLITE_OUTBOUND_ENABLED=0
```

Leave the final flag at `0` until every automation is fully designed, tested,
and active. Group IDs are environment configuration and must not be hardcoded
in `config.py`.

### 2. Server code — pull on BOTH boxes, restart by what changed

Each pull is followed by `pip install -r requirements.txt` (a dependency that's in requirements.txt but not installed crash-loops the gunicorn workers into a 502 - this is what had staging broken).
```
# WEB box   (stage 185.53.209.8 / prod 194.113.195.141):
ssh root@<web> -p 4369 'sudo -u flask git -C /home/flask pull --ff-only && sudo -u flask /home/flask/venv/bin/pip install -q -r /home/flask/requirements.txt && sudo -u flask bash /home/flask/ops/migrate.sh && sudo bash /home/flask/ops/install_mailerlite_lifecycle_cron.sh && sudo bash /home/flask/ops/install_daily_ai_pick_social_cron.sh && sudo systemctl restart tradewave-web && sudo systemctl is-active tradewave-web'
# APP box   (stage 199.244.48.157 / prod 138.128.240.115):
ssh root@<app> -p 4369 'sudo -u flask git -C /home/flask pull --ff-only && sudo -u flask /home/flask/venv/bin/pip install -q -r /home/flask/requirements.txt && sudo systemctl restart tradewave-appserver && sudo systemctl is-active tradewave-appserver'
# SMN pipeline daemons run on the WEB box (Type=simple, load smn/ at startup) — bounce them too when smn/ daemon code changed (the pull above already updated the code).
# NOTE: these two units exist only on boxes provisioned for content generation (stage-web). Prod web is NOT provisioned with them pre-cutover, so deploy.sh restarts them only if `systemctl cat` finds them — a missing optional unit must not abort the deploy before the React/nginx steps.
ssh root@<web> -p 4369 'for u in tradewave-blog-queue tradewave-article-processor; do systemctl cat "$u" >/dev/null 2>&1 && sudo systemctl restart "$u" && sudo systemctl is-active "$u" || echo "skip $u (not installed)"; done'
```
Restart matrix (which service to bounce after the pull):

| Changed | Restart |
|---|---|
| `web/` (app.py, models.py) | `tradewave-web` (web box) |
| `migrations/` | run `ops/migrate.sh` before restarting `tradewave-web` (routine `deploy.sh` does this) |
| `web/mailerlite_lifecycle.py` or its cron | run `ops/install_mailerlite_lifecycle_cron.sh`; the next minute uses the new worker |
| `appserver/` | `tradewave-appserver` (app box) |
| Tara gateway credentials or `tradewave-appserver` restart | `tradewave-apiserver` follows automatically via `PartOf`; its startup login canary must pass |
| `data_updater/update_client2.py`, `data_updater/full_price_sync.py`, `data_updater/prefetch_ml_scores.py`, or `ops/install_eod_cron.sh` | switch the immutable app release pointer, run `sudo bash <release>/ops/install_eod_cron.sh`, then let the next authoritative marker-gated run execute; no daemon restart is required for the cron-only code |
| `web/report_renderer.py` | `tradewave-web` **and** `tradewave-appserver` (appserver invokes it via `dr_report_publish`) |
| `smn/` used by the pipeline services | `tradewave-blog-queue` + `tradewave-article-processor` (web box) |
| `smn/` cron-only scripts (generate_security_pages, rebuild_news_home, daily_article_queue, update_news_quotes …) | none — next cron run uses new code |
| `config.py`, `tw_dateformat.py` (shared by all) | ALL: `tradewave-web`, `tradewave-appserver`, `tradewave-blog-queue`, `tradewave-article-processor` |
| `site/generate_*`, `site/templates/` | none — re-run the generator (step 3) or wait for cron |
| `web-react/` | none — rsync the bundle (step 2b) |
| `ops/nginx/` | reload nginx (step 3) |
| `secrets.env` / systemd units (NOT in git) | edit box-side, then `systemctl daemon-reload` + restart affected svc |
| MailerLite lifecycle values in `secrets.env` | restart `tradewave-web`; each cron invocation also sources the new values |

### 2b. React bundle (build/ is gitignored - rsync to a release dir + symlink swap, NOT pull)

The web service and nginx must use the same stable frontend pointer, independent
of `.tw2-app-current`. The canonical web unit supplies
`TW2_REACT_BUILD_DIR=/home/flask/web-react/build` and runs
`ExecStartPre=/home/flask/venv/bin/python -m web.react_build`. Existing dev units
may receive those two settings in `30-frontend-build.conf`; retain their effective
backend `PYTHONPATH`/working directory. For an initial box bootstrap, install the
frontend artifact before starting the web service. Do not replace the existing
dev unit with a staging unit containing a VLAN placeholder.

Before changing a backend pointer, run the candidate preflight as `flask` with
`TW2_REACT_BUILD_DIR=/home/flask/web-react/build` and the candidate root as
`PYTHONPATH`. It validates the shell, manifest, all referenced assets and lazy
chunks. It must pass before the pointer write, while the old web workers are
still available. The startup check repeats validation on every restart.
`/healthz` now reports `frontend=ok` or returns 503 with `frontend=unavailable`;
a database-only success is insufficient. Keep a browser smoke through nginx to
cover nginx permissions, routing, authentication, and rendered chart loading.

A backend-only activation keeps the verified frontend source provenance and
needs no React rebuild. If the current frontend lives in a task worktree, copy
the exact artifact into `web-react/releases/build-<source-sha>`, compare every
file's SHA-256 including `.tradewave-source-sha`, then switch the stable pointer
under the dev lock. Do not delete the old artifact or rollback pointers. For a
web-path repair, restart `tradewave-web` and verify the authenticated viewer after
that cold process start; testing only workers that predate the pointer change
missed the September 9, 2026 outage.

`/home/flask/web-react/build` is a **symlink** to `releases/build-<commit>`; nginx serves `/app/` through it. Deploy = ship a new release dir named by the source commit hash, then repoint the symlink (keeps `build-previous` for instant rollback). Build once on dev, ship the same bundle to stage-web then prod-web:
```
# on dev:
REL=$(git -C /home/flask rev-parse --short HEAD)
rsync -az -e 'ssh -p 4369' /home/flask/web-react/build/ root@<web>:/home/flask/web-react/releases/build-$REL/
# on <web>:
cd /home/flask/web-react && chown -R flask:flask releases/build-$REL && chmod -R a+rX releases/build-$REL && ln -sfn "$(readlink build)" build-previous && ln -sfn releases/build-$REL build && chown -h flask:flask build build-previous
```
The build helper and deploy both normalize public bundle read/traverse permissions;
`rsync -a` otherwise preserves a restrictive operator umask and nginx returns 403
for the JS/CSS while the authenticated `/app/` shell remains stuck on "Loading".
`verify_deploy.sh` requests the active hashed main bundle and manifest through nginx
and blocks the release unless both return 200.
Rollback (instant, no hash): `cd /home/flask/web-react && ln -sfn "$(readlink build-previous)" build`
(One-time per box, already done on stage+prod: `mkdir -p releases && mv build releases/build-prev && ln -s releases/build-prev build`. `deploy.sh` runs ship+flip automatically. Full detail: memory `tw2-react-deploy-method`.)

### 2c. Opportunity AI duration-comparison warm cache

`data_updater/update_client2.py` invokes `data_updater/prefetch_ml_scores.py` only
after `/var/lib/tradewave/eod/update_status.json` proves the authoritative US EOD
sync is complete. A missing or incomplete marker is a successful deferred no-op;
never fabricate or hand-edit the marker to force a warm. Each of the hourly
03:05-05:05 UTC marker no-ops retries the idempotent warm if an earlier attempt
failed after the data pull.

The bounded policy re-fetches the six supported US stock/ETF default-year tables
for the marker's explicit `target_table_date` and selects every eligible default
row first. It then adds up to eight commonly viewed logical table contexts from
the prior 14 days; their old dates/row snapshots are discarded and OppList4 is
re-fetched for the same target date. Standard rows only are warmed; active rows
remain a separately deferred feature. A selected popular view keeps up to 100 rows
so a normal table is not partly warm; popular views remain capped at 180 rows in
aggregate, while a 2,500-row global safety fence bounds
the complete job (the measured six defaults total 1,739 rows). Exact-window
legacy requests batch at 25; comparison rows batch at 10, which becomes at most 30
scorer horizon items. Raw appserver source offsets `0..366` are eligible (displayed
1-367 inclusive calendar days), and past-entry rows are excluded. A source offset
`0..8` keeps its real duration while reusing the model's raw 9 (10-day) cache identity. Optional
environment overrides, all positively bounded by the script, are:

```
TW2_ML_PREFETCH_TTL_SECONDS=172800
TW2_ML_PREFETCH_POPULAR_CONTEXTS=8
TW2_ML_PREFETCH_USAGE_DAYS=14
TW2_ML_PREFETCH_ROWS_PER_CONTEXT=100
TW2_ML_PREFETCH_POPULAR_MAX_ROWS=180
TW2_ML_PREFETCH_GLOBAL_MAX_ROWS=2500
# Legacy TW2_ML_PREFETCH_MAX_ROWS, when present, is a popular-max fallback only.
TW2_ML_PREFETCH_LEGACY_BATCH_SIZE=25
TW2_ML_PREFETCH_CHECKPOINT_ROW_BATCH=10
TW2_ML_PREFETCH_APPSERVER_URL=http://127.0.0.1:5000  # dev only; omit elsewhere
```

Run or verify it on an app box without changing market data:

```
sudo -u flask bash -lc 'set -a; . /etc/tradewave/secrets.env; set +a; /home/flask/venv/bin/python /home/flask/.tw2-app-current/data_updater/prefetch_ml_scores.py'
sudo -u flask crontab -l | grep update_client2.py
redis-cli --raw GET ml6:prefetch:active
```

The standalone development scorer at `192.168.1.215` has a separate data
filesystem. Its root cron retries at 03:40, 04:40, and 05:40 UTC, after TW2's
corresponding EOD attempts, and runs `/home/flask/ml_scorer/sync_dev_data.sh`.
That development-only script is locked to `root@192.168.1.176`; it validates the
source marker with the exact source release's canonical readiness validator,
incrementally copies `US`, `ETF`, `INDX`, and `COMM` without destination deletes,
proves that the marker did not change and that all 26 shared sources match the
completed session, then restarts the scorer and checks its health date. Accepted
state is written atomically to
`/var/lib/ml_scorer/dev-data-generation.json`, making the hourly retries
idempotent. Verify this dev bridge with:

```
ssh root@192.168.1.215 'crontab -l | grep sync_dev_data.sh; cat /var/lib/ml_scorer/dev-data-generation.json 2>/dev/null || true; tail -50 /var/log/ml_scorer_data_sync.log'
```

The first TW2 retry may correctly defer warming while `.215` still has the prior
session; the next retry publishes after the scorer sync. Staging and production
must use their own authoritative data distribution and do not use this `.176` to
`.215` bridge.

TradeWave accepts ML scorer V2 (59 features) and V3 (62 features). Set
`TW2_ML_SCORER_MODE=auto` to detect the contract from `/health`, or pin `v2`/`v3`
in `/etc/tradewave/secrets.env`. A mode change takes effect after restarting the
appserver processes. V2 serves live exact-window scores through 90 calendar days;
the V3-only context warmer exits successfully without publishing when V2 is active.
Pin production to `v2` until the V3 scorer release is ready, then change the value
to `v3` and restart after confirming `/health` reports `feature_count=62` and the
complete V3 metadata below.

The last command is expected to be empty before the first authoritative warm. A
published pointer names `ml6:prefetch:generation:<sha>`; that manifest must say
`status=complete`. A failed generation remains inspectable but never replaces
`ml6:prefetch:active` or any live warmed score. Score candidates are written to
generation-scoped staging keys; only one final Redis transaction exposes every
staged score value/pointer together with the complete manifest and active pointer.
Interactive on-demand cache fills remain independent. The scorer health metadata
must report nonempty model, feature/context/profile, manifest, data-as-of, and data
generation/source identities, a 62-feature V3 schema, and
`context_data_complete=true`; missing or `unknown` identity fields fail closed.
The scorer `data_as_of` must also exactly equal the marker's completed US session
and `latest_us_date`. The complete manifest reports eligible, selected, warmed,
and truncated rows overall and for default versus popular contexts. Immediately
before Redis publication, the warmer bypasses cached health metadata and requires
live scorer `/health` to still have the initial complete fingerprint and data date;
a rolling scorer restart or identity change leaves the prior generation active.

If a target-security CSV or opportunity-definition file is corrected after its
same-day score was already served, restart the development scorer before rerunning
the warmer. Confirm that `/health` reports a new `data_generation_hash`; otherwise
existing versioned TradeWave pointers may still refer to the pre-correction score.

Rollback does not delete Redis. React rolls back with `build-previous`; backend
rolls back with the activation script printed for the previous immutable release,
then `install_eod_cron.sh` is rerun from that release so cron follows the same
source pointer. The additive `ml6` keys expire naturally and are ignored by older
code. Deleting them during an incident would remove useful evidence and is not
part of the rollback.

### 3. Post-deploy (only if relevant)
- **Environment favicon** (`site/static/favicon-{white,black,colour}.png`):
  `ops/regen_site.sh` publishes `/var/www/tradewave/favicon.png` from the explicit
  `TW2_ENV` mapping - white on dev, black on staging, and brand colour on production.
  `ops/assemble_developer_portal.sh` uses the same mapping for the developer portal.
  The React shell already links the root `/favicon.png`, so this does not require an
  environment-specific React build.
- **nginx** (CSP/headers in `ops/nginx/` changed): re-apply via `ops/staging/apply_audit_hardening.sh` (or copy the snippet into the site config), then `ssh root@<web> -p 4369 'nginx -t && systemctl reload nginx'` (a gunicorn restart does NOT pick up nginx config).
- **Home page / static site** (`site/templates/` or `site/generate_*` changed): re-run on the web box —
  ```
  ssh root@<web> -p 4369
  sudo -u flask bash -lc 'set -a; . /etc/tradewave/secrets.env; set +a; /home/flask/venv/bin/python /home/flask/site/generate_home_page.py'
  ```
  The generator reads its canonical host from `TW2_PUBLIC_HOST` through
  `config.tw2_public_url`.

- **100-Year Pattern evidence page** (`site/100-year-pattern/`,
  `site/static/100-year-pattern/`, or `site/generate_100_year_pattern.py`
  changed): publish only that static page and its downloads with:
  ```
  sudo -u flask bash -lc 'set -a; . /etc/tradewave/secrets.env; set +a; /home/flask/venv/bin/python /home/flask/site/generate_100_year_pattern.py'
  ```
  This generator has no appserver, Stripe, or market-data dependency and writes
  `/var/www/tradewave/100-year-pattern.html` plus
  `/var/www/tradewave/_static/100-year-pattern/` atomically. Routine
  `ops/regen_site.sh` also runs it. Keep the physical `.html` artifact: nginx
  exposes it publicly at the canonical clean route `/100-year-pattern` and
  redirects the legacy `.html` and trailing-slash variants there.

- **Homepage 100-Year Pattern countdown flag:** the home template renders the
  marked `TW100 HOME COUNTDOWN` regions only when
  `TW2_HOME_100_YEAR_PATTERN_ENABLED=1`. Keep the key absent or `0` on any
  environment where the block is not approved. Fast persistent rollback on dev:
  set it to `0` in `/etc/tradewave/secrets.env`, then run only
  `generate_home_page.py`; no service or nginx restart is needed. Preserve a
  timestamped copy of `home.html`, the generator, and the template before first
  enabling it for exact rollback.

### 3a. Daily AI pick X publishing

`site/m_daily_ai_pick_social.py` publishes the exact homepage/scorecard pick from
`/home/flask/site/data/featured_history.json`. It does not read
`daily-ai-pick.html`, use Publer, or use Hermes. The canonical cron runs at 07:10
Monday through Friday, ten minutes after `generate_home_page.py` writes the pick.
Routine deploy installs the cron idempotently.

Keep these values absent or disabled on dev and staging. On the production web
box, create an X app with write permission and user-context access tokens, then
set the following in `/etc/tradewave/secrets.env`:

```
X_API_KEY=<consumer key>
X_API_KEY_SECRET=<consumer secret>
X_ACCESS_TOKEN=<user access token>
X_ACCESS_TOKEN_SECRET=<user access token secret>
TW2_X_POSTING_ENABLED=0
```

Verify the exact pending copy without a network write:

```
sudo -u flask bash -lc 'set -a; . /etc/tradewave/secrets.env; set +a; cd /home/flask && /home/flask/venv/bin/python /home/flask/site/m_daily_ai_pick_social.py'
```

After review, set `TW2_X_POSTING_ENABLED=1`. No service restart is needed because
each cron process reloads `secrets.env`. To make the first production post under
operator observation, run the same command with `--send`, then verify:

```
tail -50 /var/log/tradewave/m_daily_ai_pick_social.log
ls -l /var/log/tradewave/m_daily_ai_pick_social.x.*.json
sudo -u flask crontab -l | grep m_daily_ai_pick_social.py
```

Emergency stop: set `TW2_X_POSTING_ENABLED=0`. Existing successful dates remain
locked and failed API requests remain retryable because they do not create a lock.

### 3b. MailerLite lifecycle outbox and activation

`mailerlite_lifecycle_events` is the durable application-email outbox. Signup
and Stripe paths insert a deduplicated `reconcile` or `clear_paid` event in the
same Postgres transaction as the user or billing change. They do not call
MailerLite on the request path. The web-box cron runs once per minute, claims at
most 15 due rows, derives the desired state from the current `users` row, and
reconciles exactly one of these mutually exclusive trigger groups:

- `trial_started`: a first-time Explorer whose reverse trial is still active.
- `trial_ended_explorer`: that same first-time user's trial has ended without a paid subscription.
- `winback_explorer`: a former paid subscriber whose current web subscription ended.
- no lifecycle group: any current payer, local opt-out, or explicit `clear_paid` event.

The worker verifies MailerLite membership after each mutation. Network errors,
429s, and server errors remain retryable; a ten-minute stale claim is recovered.
A Postgres advisory lock prevents overlapping cron invocations. The canonical
entry is installed idempotently by `ops/install_mailerlite_lifecycle_cron.sh`
and by both routine deploy and `make_bulletproof.sh`:

```cron
* * * * * { test -r /etc/tradewave/secrets.env && set -a && . /etc/tradewave/secrets.env && set +a && cd /home/flask && /home/flask/venv/bin/python /home/flask/web/mailerlite_lifecycle.py --limit 15; } >> /var/log/tradewave/mailerlite_lifecycle.log 2>&1
```

Safe production rollout, in order:

1. Keep `MAILERLITE_OUTBOUND_ENABLED=0`. Deploy to staging with `TW2_ENV=staging` and verify. The Alembic outbox migration and cron installation run before the web restart.
2. Before deploying prod, set `TW2_ENV=prod`, populate the MailerLite credential and all three lifecycle group IDs, and keep the outbound flag at `0`. Then deploy prod.
3. Audit stored Stripe subscription identities before lifecycle backfill. The
   first command is Stripe-backed but read-only. It pages every subscription
   for each affected Stripe customer. Resolve every `blocking` row; with
   explicit `TW2_ENV=prod` and outbound still disabled, apply the proven API
   identity moves and rerun the dry run:
   ```
   sudo -u flask bash -lc 'set -a; . /etc/tradewave/secrets.env; set +a; cd /home/flask && /home/flask/venv/bin/python /home/flask/ops/audit_stripe_subscription_identity.py'
   sudo -u flask bash -lc 'set -a; . /etc/tradewave/secrets.env; set +a; cd /home/flask && /home/flask/venv/bin/python /home/flask/ops/audit_stripe_subscription_identity.py --apply'
   ```
   The audit preserves confirmed web/EOD and unlabelled legacy web identities,
   and never clears a paid web tier. One matching EOD identity can be restored
   atomically; incomplete pagination, customer/tier/status mismatch, shared
   IDs, or multiple candidate subscriptions refuse the whole apply.
4. Schedule only the post-trial transition for users whose reverse trial was already active when this code deployed. The first command is a dry run; inspect its counts before applying:
   ```
   sudo -u flask bash -lc 'set -a; . /etc/tradewave/secrets.env; set +a; cd /home/flask && /home/flask/venv/bin/python /home/flask/ops/backfill_active_reverse_trial_lifecycle.py'
   sudo -u flask bash -lc 'set -a; . /etc/tradewave/secrets.env; set +a; cd /home/flask && /home/flask/venv/bin/python /home/flask/ops/backfill_active_reverse_trial_lifecycle.py --apply'
   ```
   This deliberately does not put an existing user midway into the day-0 trial journey and does not touch expired Explorer accounts.
5. In MailerLite, finish the designs and links, send tests, and activate all three automations. Do not enroll subscribers while an automation is inactive because a group-join trigger may not replay later.
6. Preview due work without claiming rows or contacting MailerLite:
   ```
   sudo -u flask bash -lc 'set -a; . /etc/tradewave/secrets.env; set +a; cd /home/flask && /home/flask/venv/bin/python /home/flask/web/mailerlite_lifecycle.py --dry-run --limit 15'
   ```
7. Set `MAILERLITE_OUTBOUND_ENABLED=1` on the prod web box and restart `tradewave-web`. The next cron tick drains due rows using current user state.
8. Confirm the cron and watch the first batches:
   ```
   sudo -u flask crontab -l | grep mailerlite_lifecycle.py
   tail -f /var/log/tradewave/mailerlite_lifecycle.log
   ```

Emergency stop: set `MAILERLITE_OUTBOUND_ENABLED=0` and restart
`tradewave-web`. The next cron invocation is disabled and pending rows remain
durable. One already-running batch can finish at most 15 rows; for an immediate
stop, remove the lifecycle cron line and terminate only the exact
`/home/flask/web/mailerlite_lifecycle.py` process, then confirm the log is quiet.

Stripe deletion safety is part of the same flow. A
`customer.subscription.deleted` event can downgrade the web tier only when its
subscription ID matches `users.stripe_subscription_id`, or when its price is
recognizably a web/EOD price and there is no conflicting current subscription.
A delayed deletion for an older subscription is acknowledged with HTTP 200,
does not mutate the user, and records `stale_subscription_deleted_ignored`.
An unclassified deletion is likewise ignored and records
`unclassified_subscription_deleted_ignored`. This prevents a current payer
from being downgraded or enrolled in winback by an out-of-order Stripe event.

### 4. Verify on the env's own hostname
`tw2-stage.trxstat.com` / `tradewave.ai`: login + logout (same-origin, works on first click), a report page renders, `/app/` loads with the console quiet (consoleGuard), `/api/me` returns the right tier. **Only then promote to the next env.**

### Rollback

For routine dev activation, record the previous affected backend/frontend pointers before
the write and use the documented pointer rollback on failure. For staging/production, prepare
complete rollback before every target write and record it in the release manifest. Backend
rollback requires the previous immutable release pointer or SHA, the exact activation command,
and evidence that the previous source still exists. Frontend rollback requires the previous
build pointer and hashes plus the exact symlink command. Record both backend and frontend
references even when one component is unchanged. If the active backend is an rsynced
`/home/flask` tree with no safe previous pointer or snapshot, the deployment is blocked until a
recoverable backend rollback is prepared. Do not use `git reset --hard` on a target checkout.

The release manager executes and verifies staging rollback automatically. For production,
agents author rollback commands and the operator executes them. A failed rollback remains
`rollback_required` until the manager verifies the restored state.

## Deploy gotchas (learned 2026-05-22 - read before debugging a deploy)

- **`/app/` returns 502 but `systemctl is-active tradewave-web` says `active`.** The gunicorn *master* holds port 5500 (so it looks "up"), but every *worker* is crash-looping on an import. Check `tail -30 /var/log/tradewave/web.error.log` for the traceback. **#1 cause: a dependency listed in requirements.txt but not installed in that box's venv** (this is the `flask_wtf` incident that kept staging "broken" for weeks). Fix: `sudo -u flask /home/flask/venv/bin/pip install -r /home/flask/requirements.txt && sudo systemctl restart tradewave-web`. The deploy now pip-installs every run so it can't recur. Tell-tale: the static marketing home still serves (nginx reads it off disk, no gunicorn), so **"home works but `/app/` 502s" points straight at the web workers.**

- **`git pull` aborts: "Your local changes to the following files would be overwritten by merge: config.py".** The box's `config.py` drifted - almost always a prior *surgical* `git checkout origin/main -- config.py` left it modified vs the box's HEAD. Diagnose: `sudo -u flask git -C /home/flask status --short` (`M config.py` = real drift; `??` lines are just untracked files, harmless) and `git diff config.py`. `config.py` is **env-agnostic** - every per-env value comes from `secrets.env` - so a local edit is almost always stale and already superseded by the committed version. After confirming the diff is only that superseded change: `sudo -u flask git -C /home/flask checkout HEAD -- config.py && sudo -u flask git -C /home/flask pull --ff-only`. **Never blind-discard without reading the diff** (a hand-set value not in `secrets.env` would be lost). NOTE: "behind/old code" with a CLEAN tree is NOT drift - a plain `git pull` updates it.

- **Run all git/build/file ops on a box as `sudo -u flask`.** Root-owned files in `/home/flask` (especially `.git/index`, `.git/refs`) break the next `sudo -u flask git pull`. If it happens: `chown -R flask:flask /home/flask`.

## Renaming an environment's URL (e.g. stage2 -> tw2-stage)

The hostname lives in SIX places; changing one is not enough, and most need a reload/restart. Skip any and you get a 404, a 502, or a WorkOS `redirect-uri-invalid`:

1. **Cloudflare DNS** - rename the tunnel record (same tunnel target).
2. **cloudflared ingress** (`/etc/cloudflared/config.yml`) - add the new hostname, then **`systemctl restart cloudflared`**. Editing the file alone does nothing - that is the 404 ("page not found").
3. **nginx `server_name`** - then **`nginx -t && systemctl reload nginx`**.
4. **`secrets.env`** - update BOTH `TW2_PUBLIC_HOST` and `TW2_AUTH_CALLBACK_URL`, then **`systemctl restart tradewave-web`**. The WorkOS redirect is read from `TW2_AUTH_CALLBACK_URL` ONCE at process start (`web/app.py` `REDIRECT_URI`), and it is a SEPARATE var from `TW2_PUBLIC_HOST` - updating only the public host leaves auth sending the old callback.
5. **WorkOS** - add `https://<new-host>/auth/callback` to that env's redirect URIs.
6. **Test in a fresh/incognito browser.** The browser caches the old auth redirect, so a stale tab keeps sending the old callback even after everything above is correct (this ate ~30 min on staging). Source of truth for what the app actually emits: `curl -sS -i https://<host>/login | grep -i location` - read the `redirect_uri=` in the 302.

## Rebuild a box from scratch (ordered)

Scripts in `ops/staging/`, all run from `.176`, all idempotent, all **env-driven**.
Run each via the unified runner, which supplies per-env coordinates from `target.env`
(staging) or `prod_target.env` (prod) — no hardcoded hosts/IPs:

```
ops/staging/run.sh staging <script.sh>          # build/rebuild staging
ops/staging/run.sh prod    <script.sh>          # build/rebuild prod (placeholder tw2-prod.trxstat.com)
ops/staging/run.sh prod    inventory.sh app     # tier-neutral payloads take a 3rd arg: app|web
```
(`run_prod.sh <script>` still works — it now just forwards to `run.sh prod`.) Order:

1. `inventory.sh` — see what the bare VM has
2. `bootstrap_stage_{app,web}.sh` — OS layer (packages, flask uid 1001, ufw, deploy key)
3. add deploy pubkey to GitHub (per box)
4. `bootstrap_stage_app_code.sh` — git clone + venv + pip
5. `make_staging_secrets.sh` → scp secrets.env (per-env, Fernet cookie key)
6. `seed_stage_schema.sh` — pg_dump schema (alembic baseline is stamp-only)
7. `lift_data_us_only.sh` (app) / `lift_content_stage_web.sh` + `lift_csv_us_to_web.sh` (web)
8. `bootstrap_stage_{app,web}_services.sh` — systemd + nginx
9. `migrate_app_port_to_80.sh` — gunicorn → :80 (TW1 convention)
10. `bootstrap_stage_{app,web}_tunnel.sh` — cloudflared (delete A record first)
11. `wire_cross_tier_render.sh` — web:5500 reachable from app
12. `migrate_smn_to_web.sh` + `migrate_smn_content_from_tw1.sh` + `fix_smn_urls_on_stage_web.sh`
13. `migrate_scorecard_from_tw1.sh`
14. `apply_audit_hardening.sh` — CSP + systemd hardening (ProtectSystem=**full**, never strict)
15. `wipe_cf_cert_post_tunnel.sh` — remove account-wide CF cert
16. `lockdown_public_ports.sh` — close public 80/443 (cloudflared only)
17. `make_bulletproof.sh` — backups + logrotate + journald cap + full cron set

Full annotated playbook + every gotcha: memory `project_tw2_staging_deployment.md`.

## API/MCP deploy + restart

The v2 public product (gateway + MCP + developer portal). Map: `docs/TRADEWAVE_ECOSYSTEM.md`
§7A/§7B; contract: `api/PATTERNCARD_SPEC.md` + `api/openapi.yaml`; build-state: `api/BUILD_STATE.md`.
**SIGNALS-ONLY** (no raw prices). These are NEW services additive to the appserver; they live on
the **app box** (gateway -> appserver over localhost), public via `api-`/`mcp-`/`developers-`
hostnames. The sole release manager may run these scripts against staging as part of an
explicit staging-deploy request. Production remains operator-executed; author production
commands on dev and do not auto-run them.

**Hosts per env** (drive `portal_urls.py` via `secrets.env`):

| Env | API | MCP | Developer portal |
|---|---|---|---|
| dev | api-dev.trxstat.com | mcp-dev.trxstat.com | developers-dev.trxstat.com |
| staging | api-stage.trxstat.com | mcp-stage.trxstat.com | developers-stage.trxstat.com |
| prod | api.tradewave.ai | mcp.tradewave.ai | developers.tradewave.ai |

Set `TW2_API_PUBLIC_HOST`, `TW2_MCP_PUBLIC_HOST`, `TW2_DEVELOPERS_PUBLIC_HOST` (and the existing
`TW2_PUBLIC_HOST`) in `/etc/tradewave/secrets.env` BEFORE running the scripts/generators.

**Services (systemd, app box, auto-restart on failure):**

| Unit | Command | Bind | Venv | Type |
|---|---|---|---|---|
| `tradewave-apiserver` | `gunicorn apiserver.app:app` (4 gthread workers x 12 threads) | `127.0.0.1:8088` | `/home/flask/venv-api` | notify |
| `tradewave-mcpserver` | `python -m mcpserver.server --transport streamable-http --port 9090` | `127.0.0.1:9090` | `/home/flask/venv-api` | simple |

MCP env: `API_BASE_URL=http://127.0.0.1:8088/v1`, `TW2_MCP_PUBLIC_HOST=<host>`, and
`TRADEWAVE_API_KEY` **UNSET** on the remote transport (BYOK - clients send their own
`Authorization: Bearer`). The unit defaults `TW2_MCP_TRANSPORT=streamable-http`; the server
uses one bounded async gateway pool (`TW2_MCP_GATEWAY_MAX_INFLIGHT`, default 32) and
serves the MCP endpoint at the ROOT path `/` with `/mcp` as a permanent alias (NOT SSE at
`/sse`). Logs: `/var/log/tradewave/`.

**1. Build the loopback services and nginx surface (once per box / new box):**
```
sudo bash /home/flask/ops/bootstrap_api_services.sh
```
Idempotent + echoes each step. It builds `/home/flask/venv-api`
from `requirements-api.txt`, applies the additive `apiserver/schema.sql`, and installs +
`enable --now`s the two systemd units (gateway :8088, mcp :9090). It also renders and installs
the API/MCP/developer nginx vhosts from `secrets.env` through
`ops/install_developer_portal_nginx.sh` (dev :80, staging/prod :8080). Cloudflared remains a
separate edge step. The staging/prod app-tunnel bootstrap routes the three public hosts to
`http://localhost:8080` before its final 404 catch-all; appserver stays on APP :80.

**2. Assemble the developer portal docroot:**
```
sudo bash /home/flask/ops/assemble_developer_portal.sh
```
Runs the generators (`site/api_marketing/generate.py`, `site/api_docs/generate_api_docs.py` +
`generate_api_extras.py`, `site/api_learn/generate_learn_api.py`,
`site/api_playground/generate_playground.py`) with `/home/flask/venv/bin/python`, then rsyncs into
`/var/www/developers/` (`/`, `/docs`, `/learn`, `/playground`, `/.well-known/mcp.json`). Re-run any
time copy/contract changes; re-run after an env-host change (the pages bake the hostnames). No
service restart needed (nginx serves it off disk).

**3. Restart matrix (after a code change):**

| Changed | Restart |
|---|---|
| `apiserver/` (gateway) | `systemctl restart tradewave-apiserver` |
| `mcpserver/` | `systemctl restart tradewave-mcpserver` |
| `web/api_portal/` (console) | `systemctl restart tradewave-web` (it is a `web/app.py` blueprint) |
| `site/api_*` generators/copy | re-run script 2 (no restart) |
| `secrets.env` host/key change | restart the affected unit(s) above, then re-run script 2 |

gunicorn does NOT auto-reload - always restart after a Python edit.

The tracked `tradewave-apiserver` unit is ordered after and `PartOf=tradewave-appserver`.
An appserver restart therefore refreshes the gateway's cached service JWT as one lifecycle,
and the gateway's `ExecStartPost` performs a real service login. A mismatched service key,
JWT secret, database role, or appserver endpoint fails activation instead of leaving Tara on
a superficially healthy gateway that returns internal errors.

**4. Health checks (on the app box):**
```
systemctl is-active tradewave-apiserver tradewave-mcpserver
curl -sS http://127.0.0.1:8088/v1/markets -H "Authorization: Bearer $KEY" | head    # gateway, signals-only
# MCP: streamable-http at the ROOT (alias /mcp), NOT SSE at /sse. Answer an initialize handshake:
curl -sS http://127.0.0.1:9090/ -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"smoke","version":"1"}}}' | head
curl -sS -i https://<api-host>/v1/markets | head                                    # edge -> gateway via tunnel+nginx
curl -sS    https://<developers-host>/.well-known/mcp.json | head                   # portal docroot served
```
Spot-check the gateway JSON for **no raw price fields** (the signals-only invariant). 502-but-active
= a worker crash on a missing `venv-api` dep (same failure mode as the web tier; `pip install -r
requirements-api.txt`).

**Warm-up after restart (TW-BUG-0024, 2026-11-24):** `ops/deploy.sh` runs
`ops/warm_after_restart.py` on the APP box right after the restart. After any manual or dev
restart, run it the same way (as flask, secrets sourced, from the release checkout, venv-api
python) before the gate below. It loads market data in every appserver worker through the
service account, does not touch the API scan cache or `/v1/scan`, is bounded and fail-soft,
and does not change any gate threshold.

**5. Mandatory pre-deployment gate:** use existing test credentials only. The script is
read-only and does not create users, keys, products, or subscriptions.
```
export TW2_TEST_API_KEY='tw_...'
export TW2_TEST_OAUTH_TOKEN='...'
python /home/flask/ops/verify_mvp_release.py \
  --api-base https://api-dev.trxstat.com/v1 \
  --mcp-url https://mcp-dev.trxstat.com/mcp \
  --concurrency 50 --requests 200
```
PASS requires API-key auth, a non-null daily pick, MCP BYOK, MCP WorkOS OAuth, at most 1%
request errors, p95 at or below 15 seconds for the scan workload, and no gateway
storm-breaker activation. Run away from the 02:00 UTC cron burst. Do not use
`--skip-oauth` for a release decision.

### Reusable dev release credentials (2026-09-15)

Owner-approved setup uses `ops/dev_mcp_release_auth.py` (WorkOS authorization
code + PKCE, public client, user consent) and `ops/provision_dev_release_key.py`
(dedicated dev-only test API identity). Neither helper is permitted outside
`TW2_ENV=dev`. Credentials stay on dev under
`/var/lib/tradewave/release-auth/dev` (root-owned directory 0700, files 0600),
never in Git, command arguments, handoffs, screenshots, or test output.

For normal later releases, run as root on dev from the candidate worktree:
`/home/flask/venv/bin/python ops/dev_mcp_release_auth.py run-gate`.
This refreshes and verifies the real WorkOS user token, injects the two test
credentials into the verifier's child environment, and executes the mandatory
200-request / 50-concurrency gate above. It does not skip OAuth or bypass normal
entitlements/rate limits. The dedicated API identity uses the normal Business
rate limit; space repeat load batches so the rate window can recover.

One-time setup (or owner-approved reauthentication after revoked/expired refresh
credentials): run `register`, then `authorize`; start `callback` on dev and open
the printed authorization URL in the owner's browser with SSH loopback forwarding
`-L 127.0.0.1:8766:127.0.0.1:8766` to dev. The owner completes sign-in/consent.
The callback expires after 20 minutes, accepts only matching state and PKCE, and
validates RS256 signature, issuer, audience, expiry and a real user subject before
storing tokens. Stop the temporary SSH tunnel afterward. Use `status` for
redacted status. Device-code grants are not enabled for this public DCR client.
Provision the dedicated API identity once with `ops/provision_dev_release_key.py`;
later runs retain its active key. Neither helper changes production, purchases a
subscription, or modifies a customer's account. Missing/revoked credentials block
the release until repaired; they are never grounds to weaken the release gate.

## Reliability

- **DB backups**: `ops/backup_db.sh` nightly 03:30 on stage-app → `/var/backups/tradewave/db_*.sql.gz`, 14-day prune. Restore verified weekly by `ops/restore_drill.sh`. **Restore test: `sudo -u flask /home/flask/ops/restore_drill.sh` on stage-app — must say PASS.**
- **Logs**: logrotate daily ×14 + journald capped 500 M. Disk-fill (the #1 "breaks every few days") is contained.
- **Crons**: full set on stage-web flask crontab (SMN pipeline, security pages, homepage, scorecard, quotes, daily AI pick, SMN emails daily+weekly, social). Direct X morning social runs at 07:10 weekdays after the 07:00 homepage pick writer. The close-ledger publisher polls 03:00-06:59 UTC Tue-Sat and can run only after the appserver publishes a successful EOD completion marker; zero-close market dates are locked without posting. Both X jobs are inert outside production. The durable MailerLite lifecycle worker runs every minute and is a no-write operation unless production explicitly enables it. `expire_trials` runs at 04:15. The keyprovider starts EODHD at 20:03 ET; appservers pull from keyprovider at 03:05-05:05 UTC Tue-Sat until successful. Ticker regeneration runs at 02:00 + hourly 09-16.
- **Uptime/soak**: `uptime_check.sh` (every 5 min) + `soak_monitor.sh` (every 30 min) log to `/var/log/tradewave/`. **Notification gap: these only log. Proper fix = external uptime monitor (Cloudflare Health Checks or an external pinger hitting `https://tw2-stage.trxstat.com/healthz`) — not a homegrown emailer. Set this up in the Cloudflare dashboard.**

## Security posture

5 CRITICAL + ~10 HIGH from the 2026-05-15 audit closed (see `/home/afshin/SECURITY_AUDIT_2026-05-15_*.md` + memory). Public 80/443 closed (cloudflared-only ingress). CSRF on admin. Remaining HIGH (tracked, lower likelihood): JWT-in-URL on `/login/*`, SERVICE_API_KEY dual-use, CSP `unsafe-inline`. Re-audit cadence: before prod cutover + quarterly.

## When something breaks

Homepage/public-record refresh: run `ops/install_site_refresh_cron.sh` as root on
the WEB box (or combined dev box). It preserves the previous flask crontab under
`/var/lib/tradewave/site/`, replaces only the three publication jobs, and uses the
active dev release pointer. `run_site_refresh.sh home` refreshes the CSV then the
homepage; `scorecard` updates the public record; `daily-pick` renders the separate
Sharpe-ranked static page. All three load secrets and share `site/refresh.lock`.
Logs are `homepage.log`, `scorecard.log`, and `daily_ai_pick_gen.log` under
`/var/log/tradewave`. A stale scorer defers new featured selections and preserves
their original dates. Restore data at its source; do not bypass this check.

1. `ssh <box> 'systemctl status tradewave-* --no-pager'`
2. `ssh <box> 'tail -50 /var/log/tradewave/{web,appserver}.error.log'`
3. `ssh <box> 'journalctl -u tradewave-<svc> --no-pager -n 50'`
4. `df -h /` — disk full is the usual culprit if logrotate ever lapses.
5. Use the recorded dev pointer rollback or, for a qualified release, the exact immutable backend/frontend rollback in its manifest. Do not reset a target checkout or invent rollback after failure.

## SMN direct WorkOS dashboard login (TW-TASK-0017)

Dev verified October2 with SMN5a7d02b and paired TradeWave auth contract. In the existing matching WorkOS environment create a dedicated SMN Dashboard application with exact callback /smn-dashboard/auth/callback and sign-out return /smn-dashboard/signed-out under the SMN hostname. WorkOS Staging serves Dev and staging; WorkOS Production must use its own app and users. No API secret is used: public authorization code with S256 PKCE. Set provider maximum session eight hours.

SMN pub_dashboard environment: SMN_DASHBOARD_LOGIN_PROVIDER=workos, SMN_WORKOS_CLIENT_ID, SMN_WORKOS_CALLBACK_URL, SMN_WORKOS_AUTHORIZATION_URL pointing to the matching TradeWave HTTPS /smn-dashboard/authorize. TradeWave web environment: TW2_SMN_WORKOS_CLIENT_ID and TW2_SMN_WORKOS_ISSUER, verified against that environment's actual issuer (may name its default client). Expose the exact POST authorization route through the existing web upstream. Preserve per-environment ticket signing keys and central local super_admin authority. Preserve TW2_REACT_BUILD_DIR=/home/flask/web-react/build across web restarts.

Activate only the dashboard/web services and associated nginx routes for this login concern; do not activate the daily publisher, generation or newsletter schedules. Inspect existing effective units and public paths first; source staging alone is not runtime activation. Snapshot affected pointer/unit/nginx state and supply automatic rollback before any promotion. Verify anonymous API denial, actual administrator WorkOS callback, signed-out page and subsequent fresh sign-in. Dev currently uses /etc/systemd/system/pub_dashboard.service.d/40-smn-workos.conf and matching tradewave-web drop-in; deployment receipt is /var/lib/tradewave/release-state/smn-workos-login-20261002/receipt.json on each Dev host. Production remains subject to the current release and snapshot/operator gates.
