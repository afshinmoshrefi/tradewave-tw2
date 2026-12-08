"""Product events for Tara and Ask a Question (Tara deep dive 2026-12-04, change 5).

Goal: see the path "asked Tara -> saw a verdict -> opened proof -> hit the limit ->
subscribed". Two sinks, both fail-open (an event must never break a request):

  1. A JSON line in /var/log/tradewave/tara_events.log (always; works on every box).
  2. The GA4 Measurement Protocol, only when TW2_GA_MEASUREMENT_ID and
     GA4_MP_API_SECRET are set (prod). `user_id` joins these events with the web
     tier's sign_up / begin_checkout / purchase events.

Never send question text, emails or names. Params are short codes and numbers.
"""
import hashlib
import json
import logging
import os
import threading
import time

import requests

log = logging.getLogger(__name__)

EVENT_LOG = os.environ.get('TW_EVENT_LOG', '/var/log/tradewave/tara_events.log')
MP_COLLECT_URL = 'https://www.google-analytics.com/mp/collect'

EVENTS = frozenset({
    'belief_card_tap',          # a belief starter card was used
    'tara_question',            # any Tara chat turn (path, seconds)
    'tara_cannot_answer',       # Tara gave a boundary answer (reason code)
    'tara_study_handoff',       # Tara opened Ask a Question
    'tara_year_normal',         # "is this year normal?" answered
    'tara_month_rank',          # "which month is best/worst?" ranking answered
    'tara_timing_check',        # Tara answered a now-or-wait Timing Check
    'study_question',           # Ask a Question read a typed question (ok/unsupported)
    'study_run',                # /Study computed an answer
    'study_blocked_plan',       # /Study refused for plan reasons
    'free_check_used',          # a free weekly belief check was spent
    'free_checks_exhausted',    # the weekly free checks ran out
    'proof_open', 'cite_copy', 'pdf_save', 'upgrade_click_from_tara',
})
_ALLOWED_TYPES = (str, int, float, bool)
_lock = threading.Lock()


def _clean(params):
    out = {}
    for key, value in (params or {}).items():
        if isinstance(value, _ALLOWED_TYPES) and value is not None:
            out[str(key)[:40]] = value[:100] if isinstance(value, str) else value
    return out


def _client_id(user_id):
    """A stable GA4 client id for a server-side user (no cookie on the appserver)."""
    digest = hashlib.sha256(('tw-appserver:' + str(user_id)).encode()).hexdigest()
    return '%d.%d' % (int(digest[:8], 16), int(digest[8:16], 16))


def _send_ga4(name, user_id, params):
    try:
        import config
        measurement_id = getattr(config, 'ga_measurement_id', '') or ''
        api_secret = getattr(config, 'GA4_MP_API_SECRET', '') or ''
        if not measurement_id or not api_secret or not user_id:
            return
        requests.post(MP_COLLECT_URL,
                      params={'measurement_id': measurement_id, 'api_secret': api_secret},
                      json={'client_id': _client_id(user_id), 'user_id': str(user_id),
                            'events': [{'name': name, 'params': params}]},
                      timeout=4)
    except Exception as exc:  # fail open
        log.warning('tw_events GA4 send failed for %s: %s', name, exc)


def emit(name, user_id=None, **params):
    """Record one product event. Never raises."""
    try:
        if name not in EVENTS:
            log.warning('tw_events: unknown event %s', name)
            return
        clean = _clean(params)
        line = json.dumps({'ts': round(time.time(), 3), 'event': name,
                           'user_id': str(user_id) if user_id else None, **clean})
        with _lock, open(EVENT_LOG, 'a') as handle:
            handle.write(line + '\n')
        threading.Thread(target=_send_ga4, args=(name, user_id, clean), daemon=True).start()
    except Exception as exc:  # fail open
        log.warning('tw_events.emit(%s) failed: %s', name, exc)
