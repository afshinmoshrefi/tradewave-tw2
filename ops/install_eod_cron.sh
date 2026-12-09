#!/usr/bin/env bash
# Install the appserver EOD data-refresh cron on whatever APP box this runs
# on. Idempotent (re-run converges, never duplicates). Box-agnostic: it
# reads /etc/tradewave/secrets.env on the box it runs on, so the same
# script is correct for prod-app and stage-app.
#
#   sudo bash /home/flask/ops/install_eod_cron.sh
#
# What it installs (TW1's canonical job, per the deployment runbook):
#   Dev uses the immutable /home/flask/.tw2-app-current release pointer. Staging
#   and production use the canonical /home/flask checkout, matching their
#   effective systemd WorkingDirectory and the deployment contract.
#   data_updater/update_client2.py pulls EOD deltas from config.update_server
#   (TW2_UPDATE_SERVER in secrets.env) into /home/flask/data/csv/. Runs as
#   flask (the data dir is flask-owned) with secrets sourced. The production
#   keyprovider starts its EODHD load at 20:03 New York time and currently
#   takes about 92 minutes. Appservers therefore poll at 03:05-05:05 UTC
#   Tuesday-Saturday; update_client2 exits immediately after a successful
#   same-market-date completion marker. After authoritative success (including
#   marker no-ops), update_client2 runs the bounded, idempotent ML score warmer.
#   Logs to update_client.log.
#   Weekly (Saturday 08:15 UTC, after the Friday-session pull): full_price_sync.py
#   replaces every local CSV with the central server's whole, re-adjusted file
#   (splits/dividends/lost old years) under the SAME update.lock, waiting up to
#   2 hours for a running nightly pull. Logs to full_price_sync.log.
#
# TW1 ran this from /etc/crontab as root; TW2 runs it on the flask crontab
# with secrets sourced so it picks up the per-env TW2_UPDATE_SERVER.
set -euo pipefail

[ -r /etc/tradewave/secrets.env ] || { echo "FAIL: /etc/tradewave/secrets.env not readable"; exit 1; }
tw2_env=$(grep -m1 '^TW2_ENV=' /etc/tradewave/secrets.env 2>/dev/null | cut -d= -f2-)
case "$tw2_env" in
  dev)
    RELEASE_ROOT='/home/flask/.tw2-app-current'
    FULL_SYNC_ARGS=''
    ;;
  staging|prod)
    RELEASE_ROOT='/home/flask'
    FULL_SYNC_ARGS=''
    # Staging keeps a data SUBSET on a small disk: refresh only files it already has.
    if [ "$tw2_env" = staging ]; then
      FULL_SYNC_ARGS=' --existing-only'
    fi
    ;;
  *)
    echo "FAIL: TW2_ENV must be dev, staging, or prod"; exit 1
    ;;
esac
# Hourly: warm the gateway's shared cross-market scan cache for Tara's "what's best
# today?" (data_updater/warm_scan_cache.py). A warm key is a cheap cache HIT; a new
# New York date or a new nightly data load makes new keys that this run builds.
WARM_LINE="*/10 * * * * set -a; . /etc/tradewave/secrets.env; set +a; cd $RELEASE_ROOT/data_updater && flock -n /var/lib/tradewave/eod/scan_warm.lock /home/flask/venv/bin/python warm_scan_cache.py >> /var/log/tradewave/scan_warm.log 2>&1"
FULL_LINE="15 8 * * 6 set -a; . /etc/tradewave/secrets.env; set +a; cd $RELEASE_ROOT/data_updater && flock -w 7200 /var/lib/tradewave/eod/update.lock /home/flask/venv/bin/python full_price_sync.py$FULL_SYNC_ARGS >> /var/log/tradewave/full_price_sync.log 2>&1"
LINE="5 3-5 * * 2-6 set -a; . /etc/tradewave/secrets.env; set +a; cd $RELEASE_ROOT/data_updater && flock -n /var/lib/tradewave/eod/update.lock /home/flask/venv/bin/python update_client2.py >> /var/log/tradewave/update_client.log 2>&1"

# Sanity: every piece the cron needs must exist on THIS box.
[ -x /home/flask/venv/bin/python ]                 || { echo "FAIL: /home/flask/venv/bin/python missing"; exit 1; }
[ -d "$RELEASE_ROOT/data_updater" ]                 || { echo "FAIL: $RELEASE_ROOT/data_updater missing"; exit 1; }
[ -f "$RELEASE_ROOT/data_updater/update_client2.py" ] || { echo "FAIL: release update_client2.py missing"; exit 1; }
[ -f "$RELEASE_ROOT/data_updater/full_price_sync.py" ] || { echo "FAIL: release full_price_sync.py missing"; exit 1; }
[ -f "$RELEASE_ROOT/data_updater/warm_scan_cache.py" ] || { echo "FAIL: release warm_scan_cache.py missing"; exit 1; }
[ -f "$RELEASE_ROOT/data_updater/prefetch_ml_scores.py" ] || { echo "FAIL: release prefetch_ml_scores.py missing"; exit 1; }
us=$(grep -E '^TW2_UPDATE_SERVER=' /etc/tradewave/secrets.env | cut -d= -f2- || true)
[ -n "$us" ] || { echo "FAIL: TW2_UPDATE_SERVER is empty/unset in secrets.env"; exit 1; }
echo "TW2_UPDATE_SERVER is configured (value intentionally redacted)"

install -d -o flask -g flask -m 0750 /var/log/tradewave /var/lib/tradewave/eod
touch /var/log/tradewave/update_client.log /var/log/tradewave/scan_warm.log /var/log/tradewave/full_price_sync.log
chown flask:flask /var/log/tradewave/update_client.log /var/log/tradewave/scan_warm.log /var/log/tradewave/full_price_sync.log

# Remove the legacy system-crontab copy. In production it was missing the
# mandatory username field, so cron interpreted `set` as a user and never ran.
if grep -q 'update_client2.py' /etc/crontab; then
  cp -a /etc/crontab "/etc/crontab.pre-tw2-eod.$(date -u +%Y%m%d%H%M%S)"
  awk '!/update_client2[.]py/' /etc/crontab > /etc/crontab.tw2-eod.tmp
  install -m 0644 /etc/crontab.tw2-eod.tmp /etc/crontab
  rm -f /etc/crontab.tw2-eod.tmp
fi

cur=$(sudo -u flask crontab -l 2>/dev/null || true)
cleaned=$(printf '%s\n' "$cur" | grep -v -e 'update_client2.py' -e 'warm_scan_cache.py' -e 'full_price_sync.py' || true)
{ printf '%s\n' "$cleaned"; printf '%s\n' "$LINE"; printf '%s\n' "$FULL_LINE"; printf '%s\n' "$WARM_LINE"; } | grep -vE '^$' | sudo -u flask crontab -

if grep -qF "$LINE" <<<"$(sudo -u flask crontab -l)" && grep -qF "$WARM_LINE" <<<"$(sudo -u flask crontab -l)" && grep -qF "$FULL_LINE" <<<"$(sudo -u flask crontab -l)"; then
  echo "OK: appserver EOD refresh cron installed (03:05-05:05 UTC Tue-Sat, marker-gated)."
  echo "OK: weekly full price sync installed (Saturday 08:15 UTC, same update.lock)."
  echo "OK: Tara scan-cache warm installed (every 10 minutes)."
  echo "flask crontab now:"
  sudo -u flask crontab -l | grep -vE '^#|^$' | sort
else
  echo "FAIL: EOD line not present after install"; exit 1
fi
