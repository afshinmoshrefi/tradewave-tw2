
#     ip_address = flask.request.remote_addr
#     redis_client2 is being used as a no sql database
#     redis_client  is being used as a expirable cache

#     changing name of mailerlite groups to have tt_ in the beginning stands for top 10 - keep seperate than other groups
#     a user can have only 1 of 4 tt groups 

#     to use logging a variables do as follows: 
#      logging.debug("d0,d1= %s,%s", d0,d1)

#################################################################################################
# function create_title_slug must be copied from webserver file: /home/flask/blog/blog_tools.py
# last updated on 8/7/2023
#################################################################################################

# on 12/10/2023 - added SR2 to appserver chartData4 - SR2 is only available to me now - it has to be turned on in settings - shows SR2 in
#                 oppTable and on seasonalchartstat on the bottom of Trend chart sharpe-ratio section 


# on 12/10/2023 - added an optional parameter to chartData4 for cut_off_years - this is to remove the outlier of 1931 on PE3 - SPX
#                 currently its only available to myself to do the cut off - its done by going to settings on the top left gear icon in desktop wave viewer

# 12/13/2023 chartdata4 was using the entry date's high and low - its now fixed the high and low dates are checked 1 day after entry date line 1142

# 1/2/2024 adding trading / autotrading functions with tradier api to this appserver - could be moved to a new service later

# 1/19/2024  tradier has most of everything I needed for tracking orders and positions except that it loses the order connection to
#            positions.  
#            there are 2 API calls in tradier under Account for orders  
#            1) get_order : returns all orders for the current market session
#            2) get_an_order : gets detailed information for all previous orders
#            to find the correction position, I have to get the order_id stored in redis and look for a filled order
#            the filled order has to then be cross referenced with positions to find the current position that belongs to this opp
# 5/1/2024   adding active list for days and years that have active opportunities list

# 5/8/2024   modified flask limiter due to error and then warning - this maybe due to installing the latest flask-limiter here
#            the chatGPT reference is this: https://chat.openai.com/share/0e66126d-de77-4609-b306-fac4afa7a378
#            this was first created on keyprovider but it has to work on the other servers too before continuing
# 6/18/2024  3 functions are added for autotrading - also a standalone async service runs to service trade exits autotrade_async.py
#            add_new_trades_to_live_trade_list
#            publish_symbols
#            check_is_trade_duplicate - still not done yet

###############################################################
# RISK PROFILE HAS TO BE FIXED
###############################################################


from flask import Flask, jsonify, request, session, make_response, Blueprint, g, after_this_request, has_request_context
from flask_cors import CORS
from flask_limiter import Limiter, HEADERS
from flask_limiter.util import get_remote_address
from werkzeug.middleware.proxy_fix import ProxyFix
import ast
import os
import pandas as pd
import bisect
import datetime
from datetime import timedelta
import base64
import hashlib
import hmac
import math
from dateutil.relativedelta import relativedelta
import glob
import json
from functools import wraps
import jwt
from pooled_http import http as requests
from us_exchange_catalog import USCatalogUnavailable, load_us_symbol_codes, supplement_us_symbols
from service_auth import has_service_account_role
import logging
import redis
import statistics
import calendar
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from slugify import slugify
import socket
import mailerlite as MailerLite
import re
from pathlib import Path
from urllib.parse import quote as _urlquote
from zoneinfo import ZoneInfo
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
import config
import config_autotrade
import analytics_datasets
from featured_patterns import is_hundred_year_chart_request
import named_periods
from shared_pattern_link import shared_chart_request_allowed
from pprint import pprint
from tradier_api import get_quotes, get_creditspreads_for_opportunity,get_accounting_info,desired_selections_bullish_bearish,get_positions
from tradier_api import get_orders,cancel_order,get_brokerage_clock,get_position_from_filled_order,get_one_order # 1/2/2024
from tradier_api import place_multileg_option_trade,update_multileg_option_order

# TW2: optional Sentry init - no-op when SENTRY_DSN is empty/placeholder
try:
    import sentry_sdk
    if hasattr(config, 'SENTRY_DSN') and config.SENTRY_DSN and 'PLACEHOLDER' not in config.SENTRY_DSN:
        from sentry_sdk.integrations.flask import FlaskIntegration
        sentry_sdk.init(dsn=config.SENTRY_DSN, integrations=[FlaskIntegration()], traces_sample_rate=0.1)
except ImportError:
    pass

from chatbot import chatbot_bp  # Import the chatbot Blueprint
from tara_ai_analysis import (
    build_analysis_score_plan,
    finalize_analysis_checkpoint_bundle,
    finalize_analysis_score_context,
)
from ml_checkpoint_context import (
    CheckpointContextError,
    CheckpointProviderError,
    CheckpointScoringService,
    assemble_duration_comparison_bundle,
    assemble_minimum_horizon_bundle,
    build_checkpoint_plan,
    build_usage_context,
    checkpoint_pending_opportunity,
    legacy_lock_key,
    legacy_response_metadata,
    legacy_score_keys,
    model_days_out_for_source,
    normalize_legacy_score_result,
    normalize_scorer_metadata,
    read_cached_legacy_score,
    pause_cache_ttl,
    record_usage_context,
    should_record_table_usage,
    valid_legacy_scorer_metadata,
    valid_scorer_metadata,
    write_cached_legacy_score,
)
from opportunity_table_target import (
    locked_chart_start_date,
    opportunity_window_dates,
    OpportunityTableTargetError,
    resolve_opportunity_table_date,
)


# from appserver_apis import get_remote_OppList4, get_remote_chart_data4, get_remote_YearsMetaData2, get_remote_History2, get_remote_StockMetaData, get_remote_ListSymbols, get_remote_StockLastPrice, get_remote_StockPriceByDate, get_remote_consolidated_seasonal_chart2, get_remote_security_price


from risk_profile import get_option_prices_for_group_options
from create_active_opps import create_active_list

from seasonal_chart_funcs import get_file_cache_path, load_from_file_cache, save_to_file_cache

from get_symbol_csv import get_symbol_csv, num_years_in_df,days_ago_was_last_row
import vix_gate  # VIX pause facts for score responses (2026-11-24)
from get_name_from_ticker import get_security_name_from_ticker  # use get_security_name_from_ticker(exchange,ticker)

# call a function in the blog folder
# sys.path.append('/home/flask/blog')
# from article_prompt import create_article_prompt
# from blog_tools import get_company_name

# import tradier_api

# from autotrade import new_route_bp  # Import the new_route Blueprint

# dataframes are stored in redis as dictionaries.  When a dataframe with length=0 is stored, the column names are
# lost.  when retrieving a 0 length dictionary, there are no column names.  following variable is used to
# hold opp3 column names for the 0 length opp stored in redis.
opp3columns = ['LorS', 'date', 'daysOut', 'sym', 'stddev', 'sharpe_ratio', '1%', '2%',
               '3%', '4%', '5%', '6%', '7%', '8%', '9%', '10%', '15%', '20%', '25%', '35%', '50%']

# These four are COMPUTED onto the opportunity frame, so they are not in opp3columns
# above - but OppList4 selects them on the way out. A 0-length frame restored from
# redis carries no column names at all, and restoring only opp3columns left those
# four missing: selecting them raised KeyError -> 500. That hit every cached
# empty result (e.g. a day-range filter that matches no pattern): the first request
# computed and answered 200, every later one 500'd off the cache.
opp3_computed_columns = ['avg_profit', 'median_profit', 'avg_profit2', 'sharpe_ratio2']

# used for trading - it's the custom keys for custom exits
custom_exit_fields =['exitStockGain','exitOptionGain', 'daysAfter' ,'daysAfterGain', 'daysBefore','waveEndAction','earlyExcerciseAction']

logging.basicConfig(filename='/var/log/tradewave/appserver.log',level=logging.INFO, format='%(asctime)s:%(levelname)s:%(message)s',force=True)

# db0 is used for caching
redis_client   = redis.Redis(host='localhost', port=6379, db=0)
# db1 is used for autotrading
redis_client1  = redis.Redis(host='localhost', port=6379, db=1)
# db 2 is used for user_report information 
# this is seperated because db2 is used as a persistent database - while db0 is used as a cache db
redis_client2  = redis.Redis(host='localhost', port=6379, db=2)  
# db3 is used to access the news article db on the webserver
redis_client3  = redis.Redis(host=config.webserver_ip,port=6379,db=3)


def _singleflight_cache_values(keys, wait_seconds=10):
    """Return cached values while ensuring one request owns a cold computation.

    The owner holds a Redis lock until Flask finishes the response. Waiters poll for
    the published cache values and only duplicate work after the bounded wait expires.
    The lock has a TTL so a killed worker cannot leave a permanent fence.
    """
    values = [redis_client.get(key) for key in keys]
    if all(value is not None for value in values):
        return values
    digest = hashlib.sha256("\0".join(keys).encode()).hexdigest()
    lock = redis_client.lock(
        "singleflight:" + digest,
        timeout=115,
        blocking_timeout=wait_seconds,
    )
    if lock.acquire(blocking=True):
        @after_this_request
        def _release_singleflight(response):
            try:
                lock.release()
            except redis.exceptions.LockError:
                logging.warning("single-flight lock expired before response: %s", digest[:12])
            return response
        return [redis_client.get(key) for key in keys]

    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        values = [redis_client.get(key) for key in keys]
        if all(value is not None for value in values):
            return values
        time.sleep(0.05)
    logging.warning("single-flight wait expired; computing duplicate for %s", digest[:12])
    return values


ddir = config.ddir

# keystoreURL = 'http://localhost:7777'
keystoreURL = config.keystoreURL

# use of variable application is requirement of aws
application = app = Flask(__name__)

# app.debug = True

# places the client ip in the right place when using cloudflare
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_host=1)
# CORS: lock to an allowlist when APPSERVER_CORS_ORIGINS (comma-separated) is set in secrets.env;
# otherwise keep the permissive default (unchanged behavior) so no live call breaks. Auth is a
# per-request JWT (not cookies), so the wildcard is not credential-readable, but operators SHOULD
# set the allowlist per env (the React origin(s)) to close the hole. '*' = explicit permissive.
_cors_origins = os.environ.get('APPSERVER_CORS_ORIGINS', '').strip()
if _cors_origins and _cors_origins != '*':
    CORS(app, origins=[o.strip() for o in _cors_origins.split(',') if o.strip()])
else:
    CORS(app)  # added for cross scripting support


# ---------------------------------------------------------------------------
# Identity-first rate limiting (2026-06). Behind the Cloudflare tunnel and the
# web-box nginx /appserver/ proxy, get_remote_address() collapses ALL human and
# service traffic onto 1-2 shared addresses (tunnel ingress 127.0.0.1 + the web
# box VLAN IP), so IP-keyed limits treated the whole user base as one client -
# the source of the chronic prod 429s. Key on WHO is asking instead:
#   user:<id> - request carries a valid signed session token (per-user bucket)
#   svc:<id>  - service-account token (exempted via request_filter below)
#   ip:<addr> - anonymous / invalid token (the old behavior, the honest fallback)
# ---------------------------------------------------------------------------
def _request_token_claims():
    """Decode the request's ?token= JWT ONCE per request and cache the claims on
    flask.g - the limiter key function runs on every limited request, so this
    must stay cheap (one HMAC verify, no DB). Same decode contract as
    check_for_token (aud/iss pinned). Returns the claims dict, or None when the
    token is missing/invalid/expired (those requests rate-limit as anonymous)."""
    if '_tw_token_claims' in g:
        return g._tw_token_claims
    claims = None
    token = request.args.get('token')
    if not token and request.is_json:
        body = request.get_json(silent=True)
        if isinstance(body, dict):
            token = body.get('token')
    if token:
        try:
            claims = jwt.decode(
                token, app.config['SECRET_KEY'],
                algorithms=['HS256'],
                audience='tw2-appserver',
                issuer='tw2-web',
            )
        except jwt.InvalidTokenError:
            claims = None
    g._tw_token_claims = claims
    return claims


def tw_rate_limit_key():
    """flask-limiter key_func - replaces get_remote_address (see block comment
    above). Never returns token material, only the key class + a user id / IP."""
    claims = _request_token_claims()
    if claims is not None:
        uid = str(claims.get('user', '') or '')
        if claims.get('is_service_account'):
            return f'svc:{uid}'
        # user id '0' is the not-logged-in pseudo-user, NOT an identity - keep it
        # IP-keyed so all anonymous viewers don't share a single 'user:0' bucket.
        if uid and uid != '0':
            return f'user:{uid}'
    # Key on the PRE-ProxyFix socket peer: ProxyFix(x_for=1) rewrites remote_addr
    # from X-Forwarded-For, which a VLAN/direct caller controls - trusting it here
    # would allow a chosen-key limiter bypass. The raw peer cannot be forged.
    _orig = request.environ.get('werkzeug.proxy_fix.orig', {}).get('REMOTE_ADDR')
    return f'ip:{_orig or get_remote_address()}'


limiter = Limiter(
    key_func=tw_rate_limit_key,
    storage_uri="redis://localhost:6379/0",  # Use Redis as storage backend
    headers_enabled=True,
    swallow_errors=True,               # a redis blip degrades limiting - it must never 500 every limited route
    in_memory_fallback_enabled=True,   # per-worker in-memory caps take over while redis is unreachable
    )
limiter.init_app(app)

# Tara uses JSON-body tokens. Apply a per-identity blueprint cap now that the
# limiter key can resolve those tokens, covering both model turns and terminal
# chart acknowledgements without collapsing users onto the proxy IP.
limiter.limit("30 per minute")(chatbot_bp)
app.register_blueprint(chatbot_bp, url_prefix="/chatbot")


@limiter.request_filter
def _service_account_rate_limit_exempt():
    """EXEMPT service-account tokens from the data rate limits entirely.
    Chosen over per-route exempt_when because the limits are stacked 4-deep on
    ~10 routes (40+ decorator edits, easy to miss one) and over a dedicated
    very-high 'svc' bucket because the generators (scorecard / ticker pages /
    blog) regenerate the whole static site = thousands of calls in minutes -
    ANY finite cap eventually false-positives and silently ships stale content.
    Safe: the is_service_account claim only exists in tokens THIS server mints
    after a DB-verified API-key login (/login/api), HS256-signed - unforgeable
    without the shared secret. The /login endpoints carry no ?token=, so this
    filter never weakens the login / api-key brute-force limits."""
    claims = _request_token_claims()
    return bool(claims and claims.get('is_service_account'))


# error handler for rate-limit : this handler adds the trigger header to show which rate-limit triggered the 429


@app.errorhandler(429)
def ratelimit_handler(e):
    response = e.get_response()
    c = str(response.data)
    # getting 429 trigger info like "1/minute" out of html response.data - couldn't figure out a better way
    x0 = c.find('<p>')
    x1 = c.find('</p>')
    trigger = c[x0+3:x1]
    response.headers["trigger"] = trigger
    # this line allows all custom headers to be exposed
    response.headers['Access-Control-Expose-Headers'] = '*'

    # 429s must never be silent again (prod starved users for weeks unnoticed).
    # Log the key CLASS + key (user id or IP - NEVER token material), endpoint
    # and the limit string that tripped.
    limit_key = tw_rate_limit_key()
    logging.warning("429 rate-limit hit: class=%s key=%s endpoint=%s limit=%s",
                    limit_key.split(':', 1)[0], limit_key, request.endpoint, trigger)

    return response


# this switch is to allow for content for non logged-in users
noLoginContent = config.noLoginContent

#############################################################
# static secret key only used by flask session
app.config['SECRET_KEY'] = config.APPSERVER_JWT_SECRET  # TW2: shared with web tier for LTK signing
# Session-cookie hardening. HttpOnly (no JS access) + SameSite=Lax (the browser default, so no
# behavior change) are always safe; Secure is HTTPS-only, so gate it to staging/prod (on dev http
# it would stop the cookie being sent). Auth itself is per-request JWT, not the session cookie.
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.environ.get('TW2_ENV', '').strip().lower() in ('staging', 'prod')
#############################################################
available_resources = config.available_resources
available_resources_path = config.available_resources_path

#--------------------------------------------------------------------------------------------------------------------------------------------------------------------    
def check_for_token(func):  # check if there is a valid token
    @wraps(func)
    def wrapped(*args, **kwargs):
        token = request.args.get('token')
        # puts spaces between lines after each call in debug output of flask 5000
        # print('')
        if not token:
            return jsonify({'message': 'Missing token'}), 403
        try:
            # TW2: verify aud='tw2-appserver' + iss='tw2-web' from F2's web-tier mint.
            # Tokens minted before that change won't carry these claims; users must
            # hard-reload /app/ to mint a fresh LTK.
            data = jwt.decode(
                token, app.config['SECRET_KEY'],
                algorithms=['HS256'],
                audience='tw2-appserver',
                issuer='tw2-web',
            )
        except jwt.ExpiredSignatureError:
            return jsonify({'message': 'session expired'}), 401
        except jwt.InvalidAudienceError:
            logging.warning("check_for_token: invalid/missing audience ip=%s ua=%s",
                            get_remote_address(), request.headers.get('User-Agent', '-'))
            return jsonify({'message': 'invalid token'}), 401
        except jwt.InvalidIssuerError:
            logging.warning("check_for_token: invalid/missing issuer ip=%s ua=%s",
                            get_remote_address(), request.headers.get('User-Agent', '-'))
            return jsonify({'message': 'invalid token'}), 401
        except jwt.DecodeError:
            return jsonify({'message': 'invalid token'}), 401
        except jwt.InvalidTokenError:
            return jsonify({'message': 'invalid token'}), 401
        if data.get('study_grant'):
            # A /Study engine grant (study.py) exists only inside an in-process ChartData4
            # call, which bypasses this decorator. It is never a credential for a request.
            return jsonify({'message': 'invalid token'}), 401
        return func(*args, **kwargs)
    return wrapped
# # --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# # ticker_symbol_alias changes the name of a ticker - initially built for changing GSPC to SPX 10/8/2022
# alias_symbols = {'GSPC':'SPX','SPX':'GSPC'}
# def ticker_symbol_alias(symbol):
#     if symbol in alias_symbols.keys():
#         return alias_symbols[symbol]
#     return symbol

# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# get all levels is used when admin without level logs in or useUMP = False

def get_all_levels():
    all_level_list = []
    for k in config.level_access_hierarchy.keys():
        all_level_list.extend(config.level_access_hierarchy[k])
    all_level_list = list(set(all_level_list))


    return config.admin_levels,[],config.admin_levels  # all_levels_old,free_levels,premium_levels
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# userid is wp userid a number like 2 or 3 or 124  -
# - get tokens key1 = login token  key2 = UMP access token
# - query UMP for levels array for the user
# - set directory access based on user levels

def is_leap_in_date_range(d1,d2):
    dr=set(pd.date_range(d1,d2,freq='d'))
    dr=list(set([date_obj.strftime('%Y-%m-%d') for date_obj in dr]))
    y1 = d1[:4]
    y2 = d2[:4]
    if y1+'-02-29' in dr or y2+'-02-29' in dr:
        return True
    
    return False
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
def get_user_levels(key2, wp_userid):
    # TW2: WordPress UMP is gone and login() now gates access from the signed LTK,
    # so this helper is no longer called. Kept as a safe no-op that returns all
    # levels; the WordPress-plugin code below is unreachable (left for git history).
    return get_all_levels(),[],get_all_levels()

    url = f'{config.wordpress_url}wp-content/plugins/indeed-membership-pro/apigate.php?ihch={key2}&action=get_user_levels&uid={wp_userid}'
    response = requests.get(url, timeout=10)
    # print('response=',response)
    r = response.json()
    # print('r=',r)



    #################################################################################
    #               this is a not logged in user
    #################################################################################
    if noLoginContent == True and wp_userid == '0':
        # none logged in have access to djia but userid=0 will limit it to today only
        return config.non_loggedin_levels,config.non_loggedin_levels,[]

    if len(r['response']) == 0:  # this is an admin : give them everything
        return get_all_levels()

    # otherwise, return all the levels this subscriber has
    level_list = list(r['response'].keys())




    # print('level_list=',level_list)
    # level_list.append(level_access_hierarchy[])
    
    all_level_list = []
    levels_free_list = [] # 4/12/2022
    levels_prem_list = [] # 4/12/2022
    
    for l in level_list:
        all_level_list.extend(config.level_access_hierarchy[l])

        levels_free_list.extend(config.level_access_hierarchy_free_registered[l]) # 4/12/2022
        levels_prem_list.extend(config.level_access_hierarchy_premium[l]) # 4/12/2022


    all_level_list   = list(set(all_level_list))
    levels_free_list = list(set(levels_free_list)) # 4/12/2022
    levels_prem_list = list(set(levels_prem_list)) # 4/12/2022


    return all_level_list,levels_free_list,levels_prem_list
# ------------------------------------------------------------------------------
# selected resource folder passed from react app on the token payload


def get_resource_folder_from_token(token, resourceID):

    data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')

    resourceName = available_resources.get(str(resourceID), '')  # by id, not resource_disp index (crypto id=16 sits at index 14)

    # print('......resourceName=',resourceName,data)

    if not resourceName:
        return '/'
    # Analytics year (2026-12): the market folder comes from the request's resolved release
    # (analytics_datasets.py). Market exposure stays config.available_resources; only the
    # release directory differs. Outside a dataset route this is the omitted-year default.
    return _analytics_dataset().resource_folder(resourceID, available_resources_path)
# -------------------------------------------------------------------------------
# SERVER-SIDE tier enforcement helpers (audit 2026-06-30 G1/G2/G3/G4).
# The appserver is the only component with the data; the React dropdown +
# userAccessToSelectedSecurity are UX only and are trivially bypassed by a curl
# carrying the user's own valid session token. THESE helpers are the real boundary.
# Market scope + the date-lock are re-derived from config (the single source of
# truth) so a stale token can never widen access. Admins/service accounts bypass.
# -------------------------------------------------------------------------------
def _market_scope_guard(token, resourceID, empty_payload):
    """Reject (403) any resourceID not in the user's level_access_hierarchy. Returns a
    Flask (json, status) tuple to ABORT, or None to proceed. `empty_payload` is merged
    into the error body so the front-end renders gracefully (same keys it expects)."""
    try:
        data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'],
                          audience='tw2-appserver', issuer='tw2-web')
    except Exception:
        return jsonify({**empty_payload, 'error': 'invalid token'}), 401
    if data.get('is_admin'):
        return None
    userlevel = str(data.get('user_level', '1'))
    if str(resourceID) not in config.level_access_hierarchy.get(userlevel, ['0']):
        return jsonify({**empty_payload, 'error': 'market_not_in_plan'}), 403
    return None


def _market_today():
    """US market 'today', derived from America/New_York so the value never depends on the
    host timezone (the stage/prod boxes run Etc/UTC). This MUST agree with the date the
    opportunity list publishes: the tier date-lock below rewrites entry_date to this value,
    and the client discards any response whose echoed entry_date differs from the one it
    requested. Using datetime.date.today() here made every date-locked (free-tier) user see
    blank charts between 00:00 UTC and the opp-table rollover - i.e. every evening after
    roughly 20:00 ET, when the UTC date has advanced but the market date has not."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo('America/New_York')).date()
    except Exception:
        return datetime.date.today()


# -------------------------------------------------------------------------------
# ANALYTICS YEAR (2026-12): which dataset release backs a request.
# Registry + resolution rules: analytics_datasets.py (declarations in config.ANALYTICS_DATASETS).
# Dataset-dependent routes accept an optional ?analytics_year=YYYY. The before_request hook
# resolves it ONCE per request and stores the Resolution in request.environ (per request
# context, so an in-process nested request - e.g. Study calling ChartData4 - never inherits it).
# Omitted -> the current America/New_York year's release if installed, else the operational
# release. An unknown explicit year -> 400 analytics_year_unavailable with the route's usual
# empty-payload keys. Every dataset response carries X-TW-Analytics-Year / X-TW-Release-Id;
# an explicit request also gets analytics_year + release_id in the JSON body, so the client
# can drop stale responses. Gateway/MCP/scheduled callers omit the param and see no body change.
# -------------------------------------------------------------------------------
_ANALYTICS_ENV_KEY = 'tw.analytics_resolution'
_ANALYTICS_EMPTY_PAYLOADS = {
    'OppList4': {'OppList': [], 'OppActiveList': []},
    'OppBySymbol': {'OppBySymbol': []},
    'getYearsMetaData2': {'YearsMetaData': [], 'YearsMetaDataPE': []},
    'getChartData4': {'ChartData4': [], 'stats': {}},
    'getNamedPeriod': {'NamedPeriod': [], 'stats': {}},
    'getHistory2': {'ChartHistorical2': []},
    'getStockMetaData': {'StockMetaData': 'Not Found'},
    'getListSymbols': {'AllowedSymbols': {}},
    'resolveSymbol': {'matches': []},
    'get_consolidated_seasonal_chart2': {'cons_seas_chart': []},
    'dr_report_publish': {'publish_dr_report': 'analytics_year_unavailable'},
}


def _analytics_registry():
    return analytics_datasets.get_registry(config)


def _resolve_analytics(requested):
    return _analytics_registry().resolve(requested, _market_today())


def _analytics():
    """The Resolution for this request (bound by the hook on dataset routes); anywhere else -
    non-dataset routes, nested in-process requests, background threads - the omitted-year
    default, i.e. exactly what a caller that never sends analytics_year gets."""
    if has_request_context():
        bound = request.environ.get(_ANALYTICS_ENV_KEY)
        if bound is not None:
            return bound
    return _resolve_analytics(None)


def _analytics_dataset():
    return _analytics().dataset


def _analytics_key(key, resolution=None):
    """Append the release tag to a dataset-dependent redis key. Two users on different
    releases can never share a cached value. Pass `resolution` from worker threads (they
    have no request context)."""
    return f'{key}__r{(resolution or _analytics()).cache_tag}'


def _analytics_symbols_path(resource_id, resolution=None):
    return (resolution or _analytics()).dataset.symbols_path(resource_id, available_resources_path)


def _analytics_lock_today():
    """'Today' for the tier date-lock inside the resolved release: NY today's month/day in the
    release year (Feb 29 -> Feb 28 when that year has none). For the current-year release it
    is exactly _market_today(), so the lock grants the same one window per day in every year."""
    today = _market_today()
    year = _analytics().logic_year
    if year == today.year:
        return today
    day = min(today.day, calendar.monthrange(year, today.month)[1])
    mapped = datetime.date(year, today.month, day)
    # A frozen release ends at its last valid entry date; the lock's "today" stops there too,
    # so a date-locked user sees and opens the same last valid window as the viewer shows.
    limit = _analytics_last_entry_date()
    return min(mapped, limit) if limit is not None else mapped


DATE_NOT_AVAILABLE_IN_RELEASE = 'date_not_available_in_release'


def _analytics_last_entry_date(resolution=None):
    """Last valid opportunity entry date of the resolved release (datetime.date), or None
    when the release has no limit (live releases). Frozen releases: price_cutoff + 1 year,
    every mode (owner rule 2026-12-07; analytics_datasets.last_entry_date)."""
    return (resolution or _analytics()).last_entry_date


def _analytics_date_past_limit(value, resolution=None):
    """True when `value` ('YYYY-MM-DD' or date) is after the release's last valid entry
    date. Unparseable values return False so the route's own validation answers them."""
    limit = _analytics_last_entry_date(resolution)
    if limit is None:
        return False
    try:
        if not isinstance(value, datetime.date):
            value = datetime.date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return False
    return value > limit


def _filter_rows_past_limit(df, resolution=None, column='date'):
    """Drop opportunity rows whose entry date is after the release limit. The frozen 2027
    tree still holds Dec 3..31 rows in the N_(N-1) lookback folders (built without the
    missing 2026 sample); they must never reach a client."""
    limit = _analytics_last_entry_date(resolution)
    if limit is None or df is None or df.empty or column not in df.columns:
        return df
    return df[df[column].astype(str).str[:10] <= limit.isoformat()]


def _date_not_available_response(empty_payload, requested_date, resolution=None):
    """HTTP 400 for an entry date past the frozen release's limit. Never cached."""
    resolution = resolution or _analytics()
    limit = resolution.last_entry_date
    body = dict(empty_payload)
    body.update({
        'error': DATE_NOT_AVAILABLE_IN_RELEASE,
        'requested_date': str(requested_date)[:10],
        'last_valid_date': limit.isoformat() if limit else None,
        'message': _date_not_available_message(resolution.year, limit),
    })
    return jsonify(body), 400


def _date_not_available_message(year, limit):
    return (f'The {year} analytics year has opportunities through '
            f'{limit.isoformat() if limit else ""}. Later dates need price history '
            f'that had not happened when the {year} data was built.')


# Frozen-release Sharpe2 / avg_profit2 excursion window (owner spec 2026-12-07, matching the
# analytics engine run-2027-dec03/analytics.py:485-523): the extreme is the max HIGH (long) or
# min LOW (short) over calendar offsets +5..+daysOut inclusive, counted from the NOMINAL entry
# date on the engine's filled calendar (Feb 29 removed; a calendar day uses the next trading
# day's bar, a day past the last row uses the last row). The extreme starts from the +5 bar -
# no entry-close floor - and the return denominator is the entry close. Same +5 for all 18
# markets of the 2027 release.
ENGINE_EXCURSION_MIN_OFFSET = 5


def _add_days_without_feb29(iso_date, days):
    """`iso_date` plus `days` calendar days on a calendar that has no Feb 29."""
    current = datetime.date.fromisoformat(str(iso_date)[:10])
    one = datetime.timedelta(days=1)
    for _ in range(int(days)):
        current += one
        if current.month == 2 and current.day == 29:
            current += one
    return current.isoformat()


def _engine_excursion_rows(dates_list, nominal_entry, days_out):
    """Positional (first, last) rows of the engine's excursion window. The calendar days
    +5..+days_out map to the trading days from the first one on/after +5 through the first one
    on/after +days_out (the mapping is monotone, so the union is that contiguous range)."""
    last = len(dates_list) - 1
    start = _add_days_without_feb29(nominal_entry, ENGINE_EXCURSION_MIN_OFFSET)
    end = _add_days_without_feb29(nominal_entry, days_out)
    first_row = min(bisect.bisect_left(dates_list, start), last)
    last_row = min(bisect.bisect_left(dates_list, end), last)
    return first_row, last_row


def _load_dataset_prices(symbol, exchange):
    """Price frame for the resolved release. LIVE releases use get_symbol_csv (which may
    download/refresh into config.csv_folder, as before). A FROZEN release reads its own
    snapshot read-only and NEVER calls the downloader or writes; a missing file is an empty
    frame (the callers already treat that as no data)."""
    dataset = _analytics_dataset()
    if not dataset.frozen:
        return get_symbol_csv(symbol, exchange)
    path = dataset.price_csv_path(exchange, symbol)
    real = os.path.realpath(path)
    if not real.startswith(os.path.realpath(dataset.csv_folder) + os.sep) or not os.path.isfile(real):
        return pd.DataFrame()
    return pd.read_csv(real, index_col=0)


@app.before_request
def _bind_analytics_year():
    if request.endpoint not in _ANALYTICS_EMPTY_PAYLOADS:
        return None
    try:
        resolution = _resolve_analytics(request.args.get('analytics_year'))
    except analytics_datasets.AnalyticsYearUnavailable as exc:
        body = dict(_ANALYTICS_EMPTY_PAYLOADS[request.endpoint])
        body.update({'error': 'analytics_year_unavailable', 'requested': exc.requested,
                     'available_years': exc.available_years})
        return jsonify(body), 400
    request.environ[_ANALYTICS_ENV_KEY] = resolution
    return None


@app.after_request
def _echo_analytics_year(response):
    resolution = request.environ.get(_ANALYTICS_ENV_KEY)
    if resolution is None:
        return response
    response.headers['X-TW-Analytics-Year'] = str(resolution.year)
    response.headers['X-TW-Release-Id'] = resolution.release_id
    if resolution.notice:
        response.headers['X-TW-Analytics-Notice'] = resolution.notice
    exposed = response.headers.get('Access-Control-Expose-Headers', '')
    extra = 'X-TW-Analytics-Year, X-TW-Release-Id, X-TW-Analytics-Notice'
    response.headers['Access-Control-Expose-Headers'] = f'{exposed}, {extra}' if exposed else extra
    if (resolution.explicit and response.mimetype == 'application/json'
            and not response.direct_passthrough):
        body = response.get_data()
        stripped = body.lstrip()
        if stripped.startswith(b'{'):
            inner = stripped[1:].lstrip()
            echo = json.dumps({'analytics_year': resolution.year,
                               'release_id': resolution.release_id})[1:-1].encode()
            response.set_data(b'{' + echo + (b'' if inner.startswith(b'}') else b',') + inner)
    return response


def _is_date_locked(userlevel, resourceID, is_admin=False):
    """True if this market is a date-LOCKED (free-registered) teaser for this tier - the
    user may view today's window but 'any start date' is the paid upgrade. Mirrors the
    React level-1 lock (App.js: level-'1'-only users cannot change the start date)."""
    if is_admin:
        return False
    return str(resourceID) in config.level_access_hierarchy_free_registered.get(str(userlevel), [])


def _years_cap(userlevel, is_admin=False):
    """Max historical lookback years for a tier (config.num_years_allowed_by_level), or None
    for no cap. Admins/service bypass. Re-derived from config (the SSOT) so a stale token can't
    widen the window. The OPP TABLE (year1) and the CHART (yrs) both clamp to this same value,
    which is what keeps them consistent (a capped opp can only ever load a capped chart)."""
    if is_admin:
        return None
    return config.num_years_allowed_by_level.get(str(userlevel))


def _clamp_year_int(value, cap):
    """Clamp a plain integer-year string (OppList4/OppBySymbol year1/year2) to cap; pass
    through unchanged on a non-numeric value or no cap."""
    if cap is None:
        return value
    try:
        return str(min(int(value), cap))
    except (ValueError, TypeError):
        return value


def _clamp_yrs(yrs, cap):
    """Clamp the getChartData4 `yrs` param to cap. Handles "22" (consecutive) and "pe2-10"
    (N most-recent PE years); leaves legacy "pe2" (all PE years) untouched - no count to cap."""
    if cap is None:
        return yrs
    s = str(yrs)
    try:
        if '-' in s:
            pfx, n = s.split('-', 1)
            return "%s-%d" % (pfx, min(int(n), cap))
        if s.isdigit():
            return str(min(int(s), cap))
    except (ValueError, TypeError):
        pass
    return yrs
# -------------------------------------------------------------------------------
# log activity by sending a request to logcollector flask service
# -------------------------------------------------------------------------------


def get_geo_from_token(token):
    data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')

    # parameters for isoformat removes microseconds
    atime = datetime.datetime.now().isoformat(' ', 'seconds')
    wp_userid = data['user']
    ipv4 = data['ipv4']
    country_code = data['country_code']
    zip = data['zip']

    return atime, wp_userid, ipv4, country_code, zip

# -------------------------------------------------------------------------------
# log activity by sending a request to logcollector flask service
# -------------------------------------------------------------------------------
def update_activity_log(activityTime, resourceID, wp_userid, ipv4, country_code, zip, activity):

    # print('log collection',config.logcollector_url)

    if config.logcollector_url == '': # logcollector is turned off for this server
        return

    serverName = os.uname()[1]  # this is the local server's hostname,
    # TW2: percent-encode user-controlled segments to prevent path traversal /
    # SSRF via odd characters. activityTime, resourceID & serverName are server-side.
    safe_userid = _urlquote(str(wp_userid), safe='')
    safe_ipv4 = _urlquote(str(ipv4), safe='')
    safe_country = _urlquote(str(country_code), safe='')
    safe_zip = _urlquote(str(zip), safe='')
    safe_activity = _urlquote(str(activity), safe='')
    activity_request = f'{config.logcollector_url}activity/{serverName}/{activityTime}/{resourceID}/{safe_userid}/{safe_ipv4}/{safe_country}/{safe_zip}/{safe_activity}'
    try:
        requests.get(activity_request, timeout=5)
    except Exception:
        logging.exception("update_activity_log: logcollector unreachable")

    

#---------------------------------------
# get number of reports user has created
#---------------------------------------
def get_num_reports(wp_userid):
    
    redis_key_user_reports = f'user_reports_{wp_userid}' 
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)
    num_reports_created = 0
    if redis_user_reports_list is not None:
        redis_user_reports_list = json.loads(redis_user_reports_list)
        num_reports_created = len(redis_user_reports_list)

    # print(redis_user_reports_list)
    return num_reports_created
        

#--------------------------------------------------------------------------------------------------------------------------

# Rate-limit note (2026-06): /login is the ANONYMOUS path - no ?token= session
# token exists yet, so tw_rate_limit_key falls back to IP, which is correct here.
# CAVEAT for the prod proxy topology: cloudflared tunnel ingress + the web-box
# nginx /appserver/ proxy present 1-2 shared remote addresses, so these login
# limits are effectively GLOBAL across all users, not per-client. We deliberately
# do NOT key on X-Forwarded-For / CF-Connecting-IP instead: the appserver is also
# reachable directly over the VLAN, where those headers are caller-controlled
# (spoofing one = a chosen-key limiter bypass). Mitigation: rate_limit_login in
# config.py is sized for the WHOLE user base sharing one bucket, and /login/api
# keeps its own tight 10/minute api-key brute-force guard.
@app.route('/login/session', methods=['POST'])
@app.route('/login/<string:wp_userid>/<string:user_level>/<string:country_code>/<string:zip>/<string:skey>', methods=['GET'])
@limiter.limit(config.rate_limit_login[0])
@limiter.limit(config.rate_limit_login[1])
@limiter.limit(config.rate_limit_login[2])
@limiter.limit(config.rate_limit_login[3])
def login(wp_userid=None, user_level=None, country_code=None, zip=None, skey=None): # I had ip for no reason - changed it to user_level 3/7/2023
    # Browser sessions use POST so the signed login credential cannot be copied
    # into reverse-proxy/access-log request paths. Keep the legacy GET route for
    # old clients during the rollout, but the React client no longer calls it.
    if request.method == 'POST':
        payload = request.get_json(silent=True) or {}
        wp_userid = str(payload.get('wp_userid') or '')
        user_level = str(payload.get('user_level') or '')
        country_code = str(payload.get('country_code') or '')
        zip = str(payload.get('zip') or '')
        skey = str(payload.get('skey') or '')
        if not wp_userid or not skey:
            return jsonify({'message': 'authentication required'}), 401
    # with open("log.txt", "a+") as f: f.write("text")
    # print('login started')
    
    # find the two highest levels in order to decide to turn on the TradeWave_Ratio
    # use level_access_hierarchy in config
    two_highest_levels = list(map(str, sorted(map(int, config.level_access_hierarchy.keys()), reverse=True)[:2]))

    its_afshin = False
    tw2_ltk_claims = None

    # TW2: the skey MUST be a valid LTK JWT issued by the web tier. ALL gating
    # (admin status, user_level, identity) is sourced from the signed LTK claims -
    # URL parameters are decorative and cannot grant access.
    if not skey:
        return jsonify({'message': 'authentication required'}), 401
    try:
        # verify aud + iss; the web tier mints the LTK with these claims.
        tw2_ltk_claims = jwt.decode(
            skey, app.config['SECRET_KEY'],
            algorithms=['HS256'],
            audience='tw2-appserver',
            issuer='tw2-web',
        )
    except jwt.ExpiredSignatureError:
        return jsonify({'message': 'session expired'}), 401
    except (jwt.InvalidAudienceError, jwt.InvalidIssuerError) as e:
        logging.warning("login: LTK aud/iss check failed: %s ip=%s ua=%s",
                        e, get_remote_address(), request.headers.get('User-Agent', '-'))
        return jsonify({'message': 'invalid token'}), 401
    except Exception as e:
        logging.warning("login: invalid LTK: %s ip=%s ua=%s",
                        e, get_remote_address(), request.headers.get('User-Agent', '-'))
        return jsonify({'message': 'invalid token'}), 401

    # Cross-check URL wp_userid against LTK user_id - prevents identity spoofing
    if str(tw2_ltk_claims.get('user_id')) != str(wp_userid):
        logging.warning("login: identity mismatch URL=%s LTK=%s ip=%s ua=%s",
                        wp_userid, tw2_ltk_claims.get('user_id'),
                        get_remote_address(), request.headers.get('User-Agent', '-'))
        return jsonify({'message': 'identity mismatch'}), 403

    # Source ALL gating from the LTK. URL user_level parameter is decorative.
    user_level = str(tw2_ltk_claims.get('legacy_level') or '1')
    its_afshin = bool(tw2_ltk_claims.get('is_admin', False))

    ipv4 = get_remote_address()  # gets the address from headers returned by cloudflare
    
    # logging.debug('inside login ipv4='+ipv4)

    # TW2: gate by tier from the signed LTK. super_admin / service_account /
    # Afshin email get all levels (admin path); everyone else gets the access list
    # defined in config.level_access_hierarchy for their numeric user_level.
    if its_afshin:
        user_access_list,_,_ = get_all_levels()
    else:
        user_access_list = config.level_access_hierarchy.get(user_level, ['0'])
    logging.debug(user_access_list)



    session.new = True # This regenerates the session ID to prevent session fixation 10/3/2024

    session['logged-in'] = True  # problem line

    # *************************************
    # get available resources for user ***
    # *************************************
    disp_list = []
    disp_list_path = []
    for k in available_resources.keys():
        if k in user_access_list:
            disp_list.append(available_resources[k])
            disp_list_path.append(available_resources_path[k])
   
    
    
    # print('user_level=',user_level,type(user_level))
    # print('disp_list=',disp_list)
    # print('disp_list_path=',disp_list_path)

    # print( type(config.num_opp_reports_allowed_by_level[user_level] ),type(get_num_reports(wp_userid)))

    user_level = user_level.replace(',','')

    # print('uuuuuuuuuuuuuuuuuuuu',user_level,type(user_level))
    
    show_sr2 = 0 # by default don't show sr2 or TWR or TradeWave_Ratio - its called all of those
    if user_level in two_highest_levels and wp_userid != '0': # two highest levels of membership get to see these proprietry values
        show_sr2 = 1


    if country_code == 'undefined':
        country_code = '!' 
    if zip == 'undefined':
        zip = '!'

    num_allowed_reports = config.num_opp_reports_allowed_by_level.get(user_level, 0)
    if its_afshin: num_allowed_reports = 2000


    # add session variables to the token
    # TW2: aud + iss claims so check_for_token can verify them on every request.
    token = jwt.encode({
        'user': wp_userid,
        'user_level':user_level,
        'lid': user_access_list,
        'ipv4': ipv4,
        'country_code': country_code,
        'zip': zip,
        # 'resources':disp_list_path,
        'resource_disp': disp_list,
        'num_portfolios_allowed':config.num_portfolios_allowed_by_level.get(user_level, 0),
        'num_watchlists_allowed':config.num_watchlists_allowed_by_level.get(user_level, 0),
        'num_watchlist_items_allowed':config.num_watchlist_items_allowed_by_level.get(user_level, 0),
        'num_reports_allowed'   :num_allowed_reports, # its set above so that afshin can get more
        'num_reports_created':get_num_reports(wp_userid),
        'exp': datetime.datetime.utcnow() + datetime.timedelta(hours=config.session_expiration_hours),
        # Per-level nudge (post-reverse-trial Explorer '1' gets the upgrade
        # message); other levels fall back to the global upgrade_message.
        'upgrade_message' : getattr(config, 'upgrade_message_by_level', {}).get(user_level, config.upgrade_message),
        'promotion_message' : config.promotion_message,
        'promotion_coupon_code' : config.promotion_coupon_code,
        'promotion_back_color' : config.promotion_back_color,
        'show_sr2': show_sr2,
        'is_admin': its_afshin,  # TW2: from LTK claim, not legacy admin_userids list
        'aud': 'tw2-appserver',
        'iss': 'tw2-web',
    },
        app.config['SECRET_KEY'])

    atime = datetime.datetime.now().isoformat()
    ipv4 = get_remote_address()
    update_activity_log(atime, disp_list, wp_userid, ipv4, country_code, zip, 'login')

    # print('login done returning token',token)

    response = make_response(jsonify({
        'token': token,
        'ip':ipv4
    }))
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    return response
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# TW2: header-authenticated login for service accounts (scorecard, ticker pages,
# blog generation, and the public API gateway).  The credential is deliberately
# excluded from the URL so reverse proxies, access logs, tracing middleware, and
# exception messages cannot capture it as a request target.
# Looks up the HMAC-SHA256 hash of the submitted service key in TW2 Postgres
# `users.api_key_hash`; on match, mints a JWT scoped to that user's
# legacy_wp_level (typically '6' for service accounts = full access (Strategist)).
# The plaintext column is gone (alembic 5a3c1e2f4d6b); the hash is the only
# server-side secret material for service-account auth.
@app.route('/login/api', methods=['POST'])
@limiter.limit("10/minute")
@limiter.limit(config.rate_limit_login[2])
@limiter.limit(config.rate_limit_login[3])
def login_api():
    import psycopg2, psycopg2.extras

    api_key = request.headers.get('X-Service-Key', '')

    # TW2: brute-force guard. Reject empty / too-short keys before any DB hit so a
    # WHERE api_key_hash = <hash of ''> query can never match a real row.
    if not api_key or len(api_key) < 16:
        logging.warning("login_api: short/empty service key rejected ip=%s ua=%s",
                        get_remote_address(), request.headers.get('User-Agent', '-'))
        return jsonify({'message': 'invalid api_key'}), 401

    # Hash the submitted plaintext with the shared HMAC secret. Fail loud if
    # the secret is unset: returning 503 here is better than silently 403'ing
    # every legitimate caller because we hashed with an empty key.
    hmac_secret = getattr(config, 'API_KEY_HMAC_SECRET', '') or ''
    if not hmac_secret:
        logging.error("login_api: API_KEY_HMAC_SECRET not configured; refusing")
        return jsonify({'message': 'service misconfigured'}), 503
    submitted_hash = hmac.new(
        hmac_secret.encode('utf-8'),
        api_key.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()

    try:
        conn = psycopg2.connect(config.POSTGRES_DSN)
    except Exception:
        logging.exception("login_api: db unreachable ip=%s ua=%s",
                          get_remote_address(), request.headers.get('User-Agent', '-'))
        return jsonify({'message': 'service unavailable'}), 503
    try:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(
            "SELECT id, email, roles, tier, legacy_wp_level FROM users WHERE api_key_hash = %s",
            (submitted_hash,),
        )
        row = cur.fetchone()
        cur.close()
    finally:
        conn.close()

    if row is None:
        logging.warning("login_api: service key not found ip=%s ua=%s",
                        get_remote_address(), request.headers.get('User-Agent', '-'))
        return jsonify({'message': 'invalid api_key'}), 403
    if not has_service_account_role(row.get('roles')):
        logging.warning("login_api: matching key lacks service_account role ip=%s ua=%s",
                        get_remote_address(), request.headers.get('User-Agent', '-'))
        return jsonify({'message': 'invalid api_key'}), 403

    wp_userid    = str(row['id'])
    user_level   = (row['legacy_wp_level'] or '6').replace(',', '')
    country_code = request.args.get('country', 'IN')
    zip_arg      = request.args.get('zip', 'svc')

    # Mirror the level-list + display-name building from the regular login() route
    user_access_list, _, _ = get_all_levels()
    disp_list = [available_resources[k] for k in available_resources if k in user_access_list]

    token = jwt.encode({
        'user': wp_userid,
        'user_level': user_level,
        'lid': user_access_list,
        'ipv4': request.remote_addr or '127.0.0.1',
        'country_code': country_code,
        'zip': zip_arg,
        'resource_disp': disp_list,
        'num_portfolios_allowed': config.num_portfolios_allowed_by_level.get(user_level, 100),
        'num_watchlists_allowed': config.num_watchlists_allowed_by_level.get(user_level, 100),
        'num_watchlist_items_allowed': config.num_watchlist_items_allowed_by_level.get(user_level, 500),
        'num_reports_allowed': config.num_opp_reports_allowed_by_level.get(user_level, 2000),
        'num_reports_created': 0,
        'exp': datetime.datetime.utcnow() + datetime.timedelta(
            hours=getattr(config, 'SERVICE_JWT_TTL_HOURS', 24)),
        'upgrade_message': '',
        'promotion_message': '',
        'promotion_coupon_code': '',
        'promotion_back_color': '',
        'show_sr2': 1,
        'is_admin': True,
        'is_service_account': True,
        'tw2_user_id': str(row['id']),
        'tw2_email': row['email'],
        'tw2_tier': row['tier'],
        'aud': 'tw2-appserver',
        'iss': 'tw2-web',
    }, app.config['SECRET_KEY'])
    response = jsonify({
        'token': token,
        'ip': request.remote_addr,
        'user_id': str(row['id']),
        'tier': row['tier'],
    })
    response.headers['Cache-Control'] = 'no-store'
    return response


# Internal completion signal for jobs that must not consume the appserver's
# local CSVs until its post-keyprovider EOD pull has finished.
@app.route('/internal/eod-status', methods=['GET'])
@check_for_token
def internal_eod_status():
    claims = _request_token_claims()
    if not claims or not claims.get('is_service_account'):
        return jsonify({'message': 'service account required'}), 403

    status_path = os.environ.get(
        'TW2_EOD_UPDATE_STATUS_FILE',
        '/var/lib/tradewave/eod/update_status.json',
    )
    try:
        with open(status_path, encoding='utf-8') as handle:
            status = json.load(handle)
        if not isinstance(status, dict):
            raise ValueError('invalid status shape')
    except (OSError, ValueError):
        response = jsonify({
            'ok': False,
            'message': 'EOD appserver sync has not completed',
        })
        response.status_code = 503
        response.headers['Cache-Control'] = 'no-store'
        return response

    response = jsonify(status)
    response.headers['Cache-Control'] = 'no-store'
    return response


# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# 4/12/2022  - return resource obj from config back to react app
@app.route('/getResourcesObj', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_login[0])
@limiter.limit(config.rate_limit_login[1])
@limiter.limit(config.rate_limit_login[2])
@limiter.limit(config.rate_limit_login[3])
def getResourcesObj():
    # print('getResourcesObj=',config.available_resources)

    return jsonify({
        'resources': config.available_resources,
        'free':config.level_access_hierarchy_free_registered,
        'nonloggedin-resources':config.non_loggedin_levels,
        'prem':config.level_access_hierarchy_premium
    })

#--------------------------------------------------------------------------------------------------------------------------------------------------------------------
# Analytics year selector (2026-12): the releases installed on THIS box and the omitted-year
# default, so the client can offer the "Analytics year" control and explain a fallback.
@app.route('/AnalyticsYears', methods=['GET'])
@check_for_token
def analytics_years():
    registry = _analytics_registry()
    resolution = _resolve_analytics(None)  # the omitted-year default, whatever the tab chose
    return jsonify({
        'available_years': list(registry.available_years),
        'default_year': resolution.year,
        'default_release_id': resolution.release_id,
        'current_year': resolution.current_year,
        'operational_year': registry.operational_year,
        'notice': resolution.notice,
        'releases': [registry.datasets[y].public() for y in registry.available_years],
    })

#--------------------------------------------------------------------------------------------------------------------------------------------------------------------

@app.route('/', methods=['GET'])
@app.route('/<string:token>', methods=['GET'])
def root(token=''):
    logged_in = False
    if 'logged-in' in session:
        logged_in = session['logged-in']

    # if token != '':
        # 	data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
        # 	try:
        # 		data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
        # 	except jwt.ExpiredSignatureError:
        # 		return jsonify({'message': 'expired token'})
        # 	except jwt.DecodeError:
        # 		return jsonify({'message': 'decode error'})
        # 	except jwt.InvalidIssuerError:
        # 		return jsonify({'message': 'Invalid Issuer Error'})
        # 	except jwt.InvalidTokenError:
        # 		return jsonify({'message': 'invalid token error'})

    # version 5 has login with jwt token
    return jsonify({
        'message': 'ver 5.0',
        'logged-in': logged_in,
        'token': token,
        'ip': get_remote_address()
    })




def _drop_disabled_market_symbols(df, resource_id):
    """Exclude retired/disabled symbols on both cache hits and cache misses."""
    disabled = config.drop_symbols_by_market.get(str(resource_id), [])
    if df.empty or 'sym' not in df.columns or not disabled:
        return df
    return df[~df['sym'].isin(disabled)]


# --------start opplist4------------------------------------------------------------------------------------------------------------------------------------------------------------
# version 4 returns a list of lists instead of dictionary.  saves around 40% in size
# add active list to opplist4 based on module create_acitve_opps.py
# mode: selects opportunity dataset ('consecutive' default, 'pe' = presidential election cycle
@app.route('/OppList4/<string:resourceID>/<string:month>/<string:day>/<string:year1>/<string:year2>/<string:day_range>/<string:oppListExpanded>/<string:apply_filter>', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_opp[0])
@limiter.limit(config.rate_limit_opp[1])
@limiter.limit(config.rate_limit_opp[2])
@limiter.limit(config.rate_limit_opp[3])
def OppList4(resourceID, month, day, year1, year2,day_range,oppListExpanded, apply_filter='0',symbol=''):

    token = request.args.get("token")
    mode = request.args.get("mode", "consecutive")
    requested_target_date = request.args.get("target_date")
    if mode != "pe":
        mode = "consecutive"

    # Defense-in-depth: reject obviously-invalid resourceIDs (e.g., '-1' from a
    # React first-load race before /getResourcesObj has populated). Return an
    # empty OppList with 400 so the front-end renders gracefully instead of 500.
    if resourceID == '-1' or resourceID not in available_resources:
        return jsonify({'OppList': [], 'error': 'invalid_resource_id'}), 400

    # Tier enforcement (audit G1): reject markets outside the user's plan.
    _scope_err = _market_scope_guard(token, resourceID, {'OppList': [], 'OppActiveList': []})
    if _scope_err is not None:
        return _scope_err

    print('resourceID, month, day, year1, year2,day_range=',resourceID, month, day, year1, year2,day_range,mode)

    # Resolve authorization before honoring the additive target-date override.
    # Normal browser calls omit target_date and keep the existing current-year
    # behavior.  The EOD service account may explicitly fetch New York today or
    # tomorrow, including Jan 1 while the current date is Dec 31.
    data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    # print('data=',data)
    userid = data['user']            # userid 0 is not logged-in
    userlevel = data['user_level']   # userlevel = '1' is free Ripple
    analytics = _analytics()
    try:
        table_date = resolve_opportunity_table_date(
            month=month,
            day=day,
            requested_target_date=requested_target_date,
            is_service_account=data.get('is_service_account') is True,
            year=analytics.logic_year,
            require_year=analytics.year if analytics.explicit else None,
        )
    except OpportunityTableTargetError as exc:
        return jsonify({
            'OppList': [],
            'OppActiveList': [],
            'error': exc.code,
            'message': str(exc),
        }), exc.status_code

    if _analytics_date_past_limit(table_date, analytics):
        # Same body as _date_not_available_response, spelled out so the OppList4 response
        # contract test sees every key OppTable.js reads.
        _limit = analytics.last_entry_date
        return jsonify({
            'OppList': [], 'OppActiveList': [],
            'error': DATE_NOT_AVAILABLE_IN_RELEASE,
            'requested_date': table_date.isoformat(),
            'last_valid_date': _limit.isoformat(),
            'message': _date_not_available_message(analytics.year, _limit),
        }), 400

    today_date = table_date.isoformat()
    current_year = table_date.year
    # PE folder phase comes from the release. The one exception keeps the EOD warmer's
    # omitted-year Dec 31 -> Jan 1 target_date call exactly as before (phase of the target year).
    if requested_target_date and not analytics.explicit:
        pe_phase = current_year % 4
    else:
        pe_phase = analytics.pe_phase

    folder_suffix = f"_PE{pe_phase}" if mode == "pe" else ""
    redis_suffix  = f"_PE{pe_phase}" if mode == "pe" else "_CON"
    if requested_target_date:
        # The historical cache key did not contain a year.  Isolate service
        # override rows so Dec 31 -> Jan 1 cannot collide with the prior Jan 1.
        redis_suffix += f"_TARGET{current_year}"

    resourceFolder = get_resource_folder_from_token(token, resourceID)

    # Years cap (2026-06-30): clamp the opp-table lookback to the tier max so it can never
    # exceed what the chart will show (same cap in getChartData4). year2 stays <= year1.
    _yc = _years_cap(userlevel, data.get('is_admin'))
    if _yc is not None:
        year1 = _clamp_year_int(year1, _yc)
        year2 = _clamp_year_int(year2, int(year1) if str(year1).isdigit() else _yc)

    day_range_n1=0 # used for filtering now 12/2/2023
    day_range_n2=0

    if day_range != '-': # days_range added as input to opplist4 to first use the day range to filter before selecting the highest sharpe_ratios
        # print('day_range=',day_range)
        s= day_range.split('-')
        day_range_n1=int(s[0])
        day_range_n2=int(s[1])  


    
    

    # print('opplist4 day_range=',day_range)


    month_num = table_date.month
    # create the exact selected opp date
    filter_date = table_date.isoformat()
    next_trading_day = filter_date # used for weekends and holidays

    # should be updated based on user levels
    maxOppReturned = config.max_opportunities_returned

    # print('\n\n',oppListExpanded,'\n\n')

    

    # print('resourceFolder = ',resourceFolder)

   

    # print('userid=',userid)

    # fname = opportunities_dir+'Monthly_Opp_'+month+'_'+year1+'_'+year2+'.h5'
    # this is the oppPath for the month we want, however there is case if monday is 1st of the month,
    # we need the previous month days that are the weekend also, so we need oppPath_prev_month also 1/16/2023

    oppPath = resourceFolder+'opportunities/' +  'Monthly_Opp_'+month+'_'+year1+'_'+year2 + folder_suffix
    prev_month_num = month_num-1
    if prev_month_num == 0:prev_month_num = 12
    prev_month_name = calendar.month_name[prev_month_num]
    oppPath_prev = resourceFolder+'opportunities/' +  'Monthly_Opp_'+prev_month_name+'_'+year1+'_'+year2 + folder_suffix
    
    next_month_num = month_num+1
    if next_month_num == 13:next_month_num = 1
    next_month_name = calendar.month_name[next_month_num]
    oppPath_next = resourceFolder+'opportunities/' +  'Monthly_Opp_'+next_month_name+'_'+year1+'_'+year2 + folder_suffix


    # print('****************',oppPath_prev,oppPath_next)

    # only format = 4 is used now - 1,2,3 are deprecated
    format = 1 # format 1 is the old version all month in 1 h5 file
               # format 2 is the newer version every day of the month a different key in h5 file
               # format 3 is opp is a folder with each day of the month as a csv file
               # format 4 is opp is a folder with each day of th emonth as a compressed csv file
    fname=oppPath+'.h5'
    fname_folder=oppPath+'/'
    if os.path.isdir(fname_folder):
        format=3 # or 4
   
 
    elif os.path.isfile(fname) == True: format=2 # format is 1 or 2
    else: return jsonify({'OppList': '-1:'+fname, 'OppActiveList': []}) # -1 is missing opp file
    ###############################################
    # redis interface
    ###############################################
    u = '0'
    if userid != '0':
        u = '1'

    # redis_key_opp = 'opp4_' + resourceID+'_'+month+'_'+day+'_'+year1+'_'+year2+'_' + oppListExpanded + '_' + u  # username 0 is non-loggedin 1 is loggedin - opportunities opp
    redis_key_opp  = _analytics_key('opp4_'  + resourceID+'_'+month+'_'+day+'_'+year1+'_'+year2+'_' +day_range+'_'+oppListExpanded + '_' + u + redis_suffix) # username 0 is non-loggedin 1 is loggedin - opportunities opp
    redis_key_oppa = _analytics_key('oppa4_' + resourceID+'_'+month+'_'+day+'_'+year1+'_'+year2+'_' +day_range+'_'+oppListExpanded + '_' + u + redis_suffix) # username 0 is non-loggedin 1 is loggedin - opportunities opp
    

    opp_redis, oppa_redis = _singleflight_cache_values(
        [redis_key_opp, redis_key_oppa]
    )


    #######################
    # this is debug code
    #######################
    # if opp_redis is not None and oppa_redis is not None:
    #     opp_=json.loads(opp_redis)
    #     print('11111111111111111111','content from local redis cache: opp_redis=',type(opp_),opp_)






    #---------------------------------------------------------------------------------------------------
    # this section processing opp day consolidation for weekends and holidays
    #---------------------------------------------------------------------------------------------------
    # check if filter date is weekend, monday or a known holiday
    # weekends and mondays consolidate sat sun and mon
    # known holidays consolidate with the next weekday that is not a weekend
    # 0 is monday 5,6 are weekend days
    # Shared with the free-tier chart date-lock so the two can never disagree (TW-BUG-0038).
    datesListDates = opportunity_window_dates(table_date)

   

    # print(datesListDates[-1][5:7])
    # print(datesListDates[1 ][5:7])
        
    #---------------------------------------------------------------------------------------------------

    # print('opp and oppa',opp_redis is None,oppa_redis is None)
# 
    if opp_redis is None or oppa_redis is None:

        if format == 3: # its always format 3 - format 1 and 2 are deprecated

            # print('datesListDates=',datesListDates)

            opp  = pd.DataFrame()
            oppa = pd.DataFrame() # holds the active wave list if exists in this folder 5/2/2024

            # check if there are active opp list for this date in this folder 2/5/2024
            active_file = f'{fname_folder}a{filter_date}.csv.gz'
            # print('active_file=',active_file)

            # if os.path.isfile(active_file) == True:
            #     oppa = pd.read_csv(active_file, compression='gzip')

            # sat sun mon have 3 possibilities of month change 4/27/2023
            # 1- sat sun mon are all the same month
            # 2- sat is last day of the month - sun is 1st - mon is 2nd
            # 3- sun is last day of the month - mon is 1st
            typ = 0 # this is when mid week and datesListDate length = 1 
            if len(datesListDates) == 3:
                m1=int(datesListDates[0][5:7])
                m2=int(datesListDates[1][5:7])
                m3=int(datesListDates[2][5:7])
                if   m1 == m2 and m2 == m3:typ = 1
                elif m2 != m1 and m2 == m3:typ = 2
                elif m1 == m2 and m2 != m3:typ = 3
                else                      :typ = -1

            # all the conditions are necessary to support change of month inside the weekend sat sun mon
            # type 2 example is sep30 oct1 oct2 in 2023
            # type 3 example is apr29 apr30 may1 in 2023
            for i in range(len(datesListDates)):
      
                d = datesListDates[i]
                if typ == 0 : p = fname_folder + d+'.csv.gz'
                if typ == 1 : p = fname_folder + d+'.csv.gz'
                if typ == 2 :
                    if i == 0:
                        if month_num == m1:
                            p = fname_folder + d+'.csv.gz'
                        else:
                            p = oppPath_prev+'/' + d +'.csv.gz' 
                    else:
                        if month_num == m1:
                            p = oppPath_next+'/' + d +'.csv.gz'
                        else:
                            p = fname_folder + d+'.csv.gz'
                if typ == 3 : 
                    if i == 0 or i == 1: 
                        if month_num == m1:
                            p = fname_folder + d+'.csv.gz'
                        else:
                            p = oppPath_prev +'/' + d+'.csv.gz'
                    else:
                        p = oppPath_next +'/' + d+'.csv.gz'

                
                if os.path.isfile(p) == False:
                    p = fname_folder + d+'.csv.gz'
                    if os.path.isfile(p) == False:
                        # SKIP this day rather than abandoning the whole request. A strict
                        # min-profitable-years combo writes a file only on days that have a
                        # qualifying pattern, so these folders are legitimately sparse -
                        # sp500 September 30_29 holds 16 days, August only 2. Returning here
                        # threw away the days that DO have data: 2026-09-14 carries a real
                        # TRV row, yet the whole table came back empty (owner report
                        # 2026-09-14). If no day in the window has a file, the empty result
                        # after this loop is still returned, unchanged.
                        continue
                    else:      
                        if opp.shape == (0,0): 
                            opp = pd.read_csv(p)
                        else: opp = pd.concat([opp,pd.read_csv(p)])
                else:         
                    if opp.shape == (0,0): 
                        opp = pd.read_csv(p)
                    else:                  
                        opp = pd.concat([opp,pd.read_csv(p)])
                
                
                # print('ooooooooooooooooooooooooopp=',opp,'\n\n')


                # change all the dates on the opp list to next_trading_day to support weekend and holidays
                # opp['date']=next_trading_day # keep the dates as is 9/11/2022

            if opp.shape == (0, 0):
                # Every day in the window was missing. Preserve the previous outcome for
                # that case, but keep the SAME keys the success response uses - the client
                # maps OppActiveList unguarded, so omitting it turned "no patterns" into a
                # thrown TypeError and the misleading "Data temporarily unavailable" retry
                # state (owner report 2026-09-14).
                return jsonify({'OppList': [], 'OppActiveList': []})

        # this is dead code from when I had format =1 or format = 2

        # else:# format is 2 or 1
        #     with pd.HDFStore(fname) as hdf:
        #         keys = hdf.keys()  # added 1/7/2022
        #     if len(keys) == 0: # this is the folder format
        #         print('folder format')
        #     elif len(keys) > 1:  # this is the new format with each day in a different key
        #         opp = pd.read_hdf(fname, key='d'+filter_date.replace('-', ''))
        #     else:  # this is the old format with the entire month as 1 flat df
        #         opp = pd.read_hdf(fname)
        #         opp = opp[opp['date'] == filter_date]

        

        # Frozen release: never let a row past the release limit into the table or the cache.
        opp = _filter_rows_past_limit(opp, analytics)

        #----------------------------------------------------------------------------------------------------
        # filter by day range here 12/2/2023
        if day_range_n2 > 0: # second number gott to be bigger
            opp = opp[ (opp['daysOut'] >= day_range_n1) & (opp['daysOut'] <= day_range_n2)]
        #----------------------------------------------------------------------------------------------------

        ###################################################################################################
        # if oppListExpanded == 0 filter by daysOut - only show  max sharpe_ratio for each ticker symbol;
        
        if oppListExpanded == '0':

            opp['daysOut'] = opp['daysOut'].astype(int)
            opp['sharpe_ratio'] = opp['sharpe_ratio'].astype(float)

            # get the min daysOut and max sharpe_ratio entries for each symbol - do it by groupby

            idx = opp.groupby(['sym'])['daysOut'].transform(min) == opp['daysOut']
            opp_min = opp[idx]  # min daysout for each symbol
            # get max sharpe_ratio opportunities
            idx = opp.groupby(['sym'])['sharpe_ratio'].transform(max) == opp['sharpe_ratio']
            opp_max = opp[idx]  # max sharpe_ratio for each ticker symbol

            # if there is more than 1 highest sharpe_ratio, then select the one with shortest daysOut
            idx = opp_max.groupby(['sym'])['daysOut'].transform(min) == opp_max['daysOut']
            opp_max = opp_max[idx]  # max sharpe_ratio for each ticker symbol


            # opp = pd.concat([opp_min, opp_max], ignore_index=True).sort_values('sym').reset_index(drop=True)
            opp = pd.concat([opp_max], ignore_index=True).sort_values('sym').reset_index(drop=True) # 6/5/2022 - dropping opp_min

            opp = opp.drop_duplicates()

            opp['daysOut'] = opp['daysOut'].astype(str)
            opp['sharpe_ratio'] = opp['sharpe_ratio'].astype(str)
          

        # sort the opplist by ticker and daysOut
        opp['daysOuti'] = opp['daysOut'].apply(pd.to_numeric)  # dayouti is for sorting only
        opp = opp.sort_values(['sym', 'daysOuti'], ascending=[True, True])
        # just needed it for sorting - dropping after
        opp = opp.drop(labels='daysOuti', axis=1)

        ###### new sort - above sort can be removed ########
        opp['srn'] = opp['sharpe_ratio'].apply(pd.to_numeric)
        opp = opp.sort_values('srn', ascending=False)
        opp = opp.drop(labels='srn', axis=1)

        
        ###################################################################################################
        odic = opp.to_dict(orient='records')
        redis_client.set(redis_key_opp, json.dumps(odic))
        redis_client.expire(redis_key_opp, config.opp_expire_time)
        
        ######################################################################################################
        # get active opp list from create_active_opps.py - it generates it just in time and saves it in redis
        ######################################################################################################
        opp_mode = f"PE{pe_phase}" if mode == "pe" else "consecutive"
        oppa = create_active_list(
            resourceID,
            filter_date,
            int(year1),
            int(year2),
            config.active_days,
            opp_mode=opp_mode,
            resourceFolder=resourceFolder,   # NEW: see Step 5.2
        )
        
        # print(oppa)
        # save the active opplist to redis 5/2/2024
        oadic = oppa.to_dict(orient='records')
        redis_client.set(redis_key_oppa, json.dumps(oadic))
        redis_client.expire(redis_key_oppa, config.opp_expire_time)



    else:
        opp  = pd.DataFrame(json.loads(opp_redis))
        oppa = pd.DataFrame(json.loads(oppa_redis))

    # Apply the disabled-symbol policy after loading from either files or Redis.
    # Keeping this outside the cache-miss branch prevents retired symbols from
    # lingering in cached regular or active opportunity lists.
    opp = _drop_disabled_market_symbols(opp, resourceID)
    oppa = _drop_disabled_market_symbols(oppa, resourceID)
    # Also on cache hits: a value cached before the release limit existed must not leak.
    opp = _filter_rows_past_limit(opp, analytics)
    oppa = _filter_rows_past_limit(oppa, analytics)

    # ------------------------------------------------------------------------
    # now we have opp llist - if symbol != '' then filter by symbol 12/4/2023
    # ------------------------------------------------------------------------
    # print(opp.columns)
    if symbol != '': # this is a symbol passed to the function
        opp = opp[opp['sym']==symbol]
    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, resourceID, wp_userid, ipv4,country_code, zip, redis_key_opp)

    # ---------------------------------------------------------------------------------------
    # convert opp filter columns to numeric - problem occured after opportunities ver6 11/12/2021
    # get all filter columns
    filter_columns = [x for x in opp.columns if '%' in x]
    # convert filter columns to numeric - stopped working otherwise since ver 6
    opp[filter_columns] = opp[filter_columns].apply(pd.to_numeric)
    # ---------------------------------------------------------------------------------------

#########################################################################
# none logged-in users
#########################################################################
    if userid == '0':  # not logged-in
        # opp = opp[opp['date'] == today_date]
        maxOppReturned = config.max_opportunities_not_loggedin

#########################################################################
# logged-in users - free ripple
#########################################################################
    if userlevel == '1':  # free logged in : Ripple
        maxOppReturned = config.max_opportunities_loggedin_free

#########################################################################
# logged-in paid users on a market they only have FREE (date-locked) access to
# - same per-query cap as Ripple, regardless of tier (Strategist viewing
# futures/forex sees only the top 5 patterns, not 5000).
#########################################################################
    user_free_resources = config.level_access_hierarchy_free_registered.get(userlevel, [])
    if str(resourceID) in user_free_resources:
        maxOppReturned = config.max_opportunities_loggedin_free
#
#-------------------------------------------------------------------------
    if opp.shape[0] > maxOppReturned: # this is how I fixed the top 10 to match the blog reports 2/23/2023
        # print(opp)
        opp = opp[:maxOppReturned]

    filters = {'0%': opp.shape[0]}  # get all possible filters
    for c in opp.columns:
        if '%' in c:
            filters[c] = opp[c].sum()

    available_filters = []  # only filters that return less than maxOppReturned
    # save key and value of the largest filter that is > maxOppReturned 
    # and the next filter is smaller.  we want the smallest number that is > maxOppReturned
    sm_k='0%'
    sm_v=10000
    
    for k, v in filters.items():
        if v > 0 and v<sm_v and v >= maxOppReturned:
            sm_v=v # this is the smallest Key,value > maxOppReturned
            sm_k=k
    # add filters that are smaller or equal to sm_v
    for k, v in filters.items():
        if v>0 and v <= sm_v:
            available_filters.append(k)

    # if the opportunity number in config is too little, just don't put any filter
    if len(available_filters) == 0:
        available_filters.append('0%')



    if apply_filter+'%' in available_filters:
        applied_filter = apply_filter
    else:
        applied_filter = available_filters[0][:-1]

    

    # apply filter
    if applied_filter != '0':
        oppf = opp[opp[applied_filter+'%'] == 1]

        
        if oppf.shape[0] == 0:
            applied_filter = '0'
        else:
            opp = oppf
    
    # ------------------------------------------------------------------------------------------------
    if opp.shape[0] == 0:  # dictionary length 0 loses column names when converted to dataframe. redis storage
        for c in opp3columns + opp3_computed_columns:
            opp[c] = ''
    # ------------------------------------------------------------------------------------------------

    opp['LorS'] = opp['LorS'] .str.replace('l', 'Long').str.replace('s', 'Short')
    opp  = opp.rename(columns={'sym': 'symbol', 'LorS': 'lOrS'})
    opp  = opp[['date', 'symbol', 'daysOut', 'lOrS', 'sharpe_ratio','avg_profit','median_profit','avg_profit2','sharpe_ratio2']] # after adding sharpe_ratio2 12/1/2023
    if opp.shape[0] > maxOppReturned: # crop the list to be at most maxOppReturned
        opp = opp[:maxOppReturned]
    l  = opp.values.tolist()  # this is the  change to opplist4

    if oppa.empty: # when there are no active opportunities for this date oppa is empty
        la=[]
    else:          # this is for active opportunities 2/5/2024
        oppa['LorS'] = oppa['LorS'] .str.replace('l', 'Long').str.replace('s', 'Short')
        oppa  = oppa.rename(columns={'sym': 'symbol', 'LorS': 'lOrS'})
        oppa = oppa[['date', 'symbol', 'daysOut', 'lOrS', 'sharpe_ratio','avg_profit','median_profit','avg_profit2','sharpe_ratio2']] # after adding sharpe_ratio2 5/2/2024
        la = oppa.values.tolist() 

    # print('OOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOOppList Length=',len(l))
    # dfx = pd.DataFrame(l)
    # columns=['date','sym','days','dir','SR','AvgP','medianP','AvgP2','SR2']
    # dfx.to_csv('dfx.csv')
    # print(dfx)

    # Fetch only the quotes this response can display.  The former /prices/all
    # dependency made one oversized response a single point of failure for the
    # entire Price column.
    requested_price_symbols = _opportunity_price_symbols(l, la)
    all_prices = get_realtime_prices_cached(requested_price_symbols)
    opp_prices = _opportunity_prices_for_rows(resourceID, l, la, all_prices)

    # Check if this user+market qualifies for ML score columns.
    # ml_market_eligible is the MARKET half on its own (US stocks + ETFs); the React
    # wave-viewer needs it separately from ml_enabled to tell "this market is not
    # scored" apart from "your plan does not include AI scores". Without it the client
    # fails closed on every market - see the AI Score panel's market message.
    ml_market_eligible = resourceID in config.ml_score_resource_ids
    ml_enabled = False
    if ml_market_eligible:
        if config.ml_score_access_mode == 'list' and str(userid) in config.ml_score_userids:
            ml_enabled = True
        elif config.ml_score_access_mode == 'level' and str(userlevel) in config.ml_score_access_levels:
            ml_enabled = True

    return jsonify({'OppList': l,'OppActiveList':la ,'AvailableFilters': available_filters, 'applied_filter': applied_filter, 'prices': opp_prices, 'ml_enabled': ml_enabled, 'ml_market_eligible': ml_market_eligible})
# --------end opplist4------------------------------------------------------------------------------------------------------------------------------------------------------------


# --------start OppBySymbol-------------------------------------------------------------------------------------------------------------------------------------------------------
# Returns best opportunities for a single symbol across the year from the opp_by_symbol folder structure.
# One entry per start date (highest sharpe_ratio; tie-break: shortest daysOut), sorted by sharpe_ratio desc.
# Folder: <resourceFolder>opp_by_symbol/<year1>_<year2>[_PE<phase>]/<symbol>.csv.gz
# Parameters mirror OppList4: year1/year2 are lookback/min-profitable-years, day_range filters by hold duration, mode=consecutive|pe
# top_pct (optional query param, default=10): return only the top N% by sharpe_ratio
@app.route('/OppBySymbol/<string:resourceID>/<string:symbol>/<string:year1>/<string:year2>/<string:day_range>/<int:top_pct>', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_opp[0])
@limiter.limit(config.rate_limit_opp[1])
@limiter.limit(config.rate_limit_opp[2])
@limiter.limit(config.rate_limit_opp[3])
def OppBySymbol(resourceID, symbol, year1, year2, day_range, top_pct):

    token   = request.args.get("token")
    mode    = request.args.get("mode", "consecutive")
    if mode != "pe":
        mode = "consecutive"

    # Tier enforcement (audit G1): reject markets outside the user's plan.
    _scope_err = _market_scope_guard(token, resourceID, {'OppBySymbol': []})
    if _scope_err is not None:
        return _scope_err

    pe_phase     = _analytics().pe_phase  # PE folder phase comes from the release

    folder_suffix = f"_PE{pe_phase}" if mode == "pe" else ""
    redis_suffix  = f"_PE{pe_phase}" if mode == "pe" else "_CON"

    resourceFolder = get_resource_folder_from_token(token, resourceID)
    data      = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    wp_userid = data['user']

    # Years cap (2026-06-30): clamp lookback to the tier max (same cap as OppList4/getChartData4).
    _yc = _years_cap(str(data.get('user_level', '1')), data.get('is_admin'))
    if _yc is not None:
        year1 = _clamp_year_int(year1, _yc)
        year2 = _clamp_year_int(year2, int(year1) if str(year1).isdigit() else _yc)
    _effective_request = {
        'market': str(resourceID),
        'symbol': str(symbol).upper(),
        'years': int(year1) if str(year1).isdigit() else None,
        'minimum_profitable_years': int(year2) if str(year2).isdigit() else None,
        'mode': mode,
    }

    day_range_n1 = 0
    day_range_n2 = 0
    if day_range != '-':
        s = day_range.split('-')
        day_range_n1 = int(s[0])
        day_range_n2 = int(s[1])

    # top_pct is not part of the cache key - the full deduped+sorted list is cached,
    # and the top_pct slice is applied at serve time
    redis_key = _analytics_key(f'opp_by_sym_{resourceID}_{symbol}_{year1}_{year2}_{day_range}{redis_suffix}')
    opp_redis = redis_client.get(redis_key)

    if opp_redis is None:

        opp_by_symbol_dir = f'{resourceFolder}opp_by_symbol'
        opp_path = f'{opp_by_symbol_dir}/{symbol}/{year1}_{year2}{folder_suffix}.csv.gz'

        if not os.path.isdir(opp_by_symbol_dir) or not os.path.isfile(opp_path):
            return jsonify({
                'OppBySymbol': [],
                'status': 'feature_not_available',
                'request': _effective_request,
            })

        opp = pd.read_csv(opp_path, compression='gzip')
        # Frozen release: rows past the release limit are not opportunities (every mode).
        opp = _filter_rows_past_limit(opp)

        # filter by hold duration (daysOut) when day_range is specified
        if day_range_n2 > 0:
            opp = opp[(opp['daysOut'] >= day_range_n1) & (opp['daysOut'] <= day_range_n2)]

        opp['sharpe_ratio'] = opp['sharpe_ratio'].astype(float)
        opp['daysOut']      = opp['daysOut'].astype(int)

        # one entry per start date: best sharpe_ratio; tie-break on shortest daysOut
        idx = opp.groupby('date')['sharpe_ratio'].transform(max) == opp['sharpe_ratio']
        opp = opp[idx]
        idx = opp.groupby('date')['daysOut'].transform(min) == opp['daysOut']
        opp = opp[idx]
        opp = opp.drop_duplicates(subset=['date'])

        # sort by sharpe_ratio descending - best opportunities on top
        opp = opp.sort_values('sharpe_ratio', ascending=False).reset_index(drop=True)

        odic = opp.to_dict(orient='records')
        redis_client.set(redis_key, json.dumps(odic))
        redis_client.expire(redis_key, config.opp_by_symbol_expire_time)

    else:
        opp = pd.DataFrame(json.loads(opp_redis))
        opp = _filter_rows_past_limit(opp)  # a value cached before the limit existed

    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, resourceID, wp_userid, ipv4, country_code, zip, redis_key)

    if opp.empty:
        return jsonify({
            'OppBySymbol': [],
            'status': 'ok',
            'request': _effective_request,
        })

    # apply top_pct slice after cache read - keeps cache generic across different top_pct values
    import math
    top_n = max(1, math.ceil(len(opp) * top_pct / 100))
    opp = opp.head(top_n)

    opp['LorS'] = opp['LorS'].str.replace('l', 'Long').str.replace('s', 'Short')
    opp = opp.rename(columns={'sym': 'symbol', 'LorS': 'lOrS'})
    opp = opp[['date', 'symbol', 'daysOut', 'lOrS', 'sharpe_ratio', 'avg_profit', 'median_profit', 'avg_profit2', 'sharpe_ratio2']]

    l = opp.values.tolist()

    return jsonify({
        'OppBySymbol': l,
        'status': 'ok',
        'request': _effective_request,
    })
# --------end OppBySymbol---------------------------------------------------------------------------------------------------------------------------------------------------------


def inc_date_day(d, i):
    return (datetime.datetime.strptime(d, '%Y-%m-%d') + timedelta(days=i)).strftime('%Y-%m-%d')
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------


def inc_date_year(d, i):
    return ((datetime.datetime.strptime(d, '%Y-%m-%d') + relativedelta(years=i)).strftime('%Y-%m-%d'))
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------

# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# 5/16/2022 - stock score is from 0 to 100 - lscore 100 would be bullish while sscore of 100 would be bearish
# stockscore is obtained from service running on keyprovider
# when currentFlag = 0 then use date for score,
# when currentFlag = 1 then use today for score 
def stockscore_with_availability(resourceID, symbol, date):
    """Return trend scores plus whether they came from a usable provider response.

    Zero is a valid score, so it must not also silently mean that the stock-score
    service was unconfigured, unavailable, or returned malformed data.  Existing
    callers keep the four-number ``stockscore`` wrapper below; ChartData4 and the
    batch endpoint carry the explicit availability bit to newer clients.
    """

    redis_key_stockscore = 'stockscore_' + resourceID + '_' + symbol
    stockscore_redis = redis_client.get(redis_key_stockscore)

    if stockscore_redis is not None:
        try:
            cached = json.loads(stockscore_redis)
            return (
                cached['lscore'],
                cached['sscore'],
                cached['lscore1'],
                cached['sscore1'],
                cached.get('available', True) is not False,
            )
        except (TypeError, ValueError, KeyError):
            # Treat an old/corrupt cache entry as a miss and try the provider.
            pass

    unavailable = (0, 0, 0, 0, False)
    if config.stockscore_url == '':  # no stock score for this server
        return unavailable

    url = f'{config.stockscore_url}stockscore/{resourceID}/{symbol}'
    try:
        response = requests.get(url, timeout=10)
        if response.status_code != 200:
            return unavailable
        payload = response.json()
        scores = {
            'lscore': payload['lscore'],
            'sscore': payload['sscore'],
            'lscore1': payload['lscore1'],
            'sscore1': payload['sscore1'],
            'available': True,
        }
    except (requests.RequestException, TypeError, ValueError, KeyError):
        return unavailable

    redis_client.set(redis_key_stockscore, json.dumps(scores))
    redis_client.expire(redis_key_stockscore, config.stockscore_expire_time)
    return (
        scores['lscore'], scores['sscore'], scores['lscore1'], scores['sscore1'], True
    )


def stockscore(resourceID, symbol, date):
    """Backward-compatible four-score result for legacy callers."""

    return stockscore_with_availability(resourceID, symbol, date)[:4]

# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# Batch stockscore endpoint - returns stockscores for multiple symbols in one call
# Uses daily Redis caching so first user of day pays cost, subsequent users get cache hits
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
@app.route('/StockScoreBatch/<string:resourceID>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_stockscore[0])
@limiter.limit(config.rate_limit_stockscore[1])
@limiter.limit(config.rate_limit_stockscore[2])
@limiter.limit(config.rate_limit_stockscore[3])
def StockScoreBatch(resourceID):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "bad_json"}), 400
    symbols = data.get('symbols', [])

    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    results = {}
    uncached_symbols = []

    # First pass: check Redis cache for all symbols
    for symbol in symbols:
        redis_key = f'stockscore_daily_{resourceID}_{symbol}_{today_str}'
        cached = redis_client.get(redis_key)
        if cached is not None:
            results[symbol] = json.loads(cached)
        else:
            uncached_symbols.append(symbol)

    # Second pass: fetch uncached symbols in parallel
    def fetch_one(symbol):
        lscore, sscore, lscore1, sscore1, available = stockscore_with_availability(
            resourceID, symbol, today_str
        )
        scores = {
            'lscore': lscore,
            'sscore': sscore,
            'lscore1': lscore1,
            'sscore1': sscore1,
            'available': available,
        }
        redis_key = f'stockscore_daily_{resourceID}_{symbol}_{today_str}'
        redis_client.set(redis_key, json.dumps(scores))
        redis_client.expire(redis_key, config.stockscore_daily_expire_time)
        return symbol, scores

    if uncached_symbols:
        with ThreadPoolExecutor(max_workers=20) as executor:
            futures = {executor.submit(fetch_one, sym): sym for sym in uncached_symbols}
            for future in as_completed(futures):
                try:
                    symbol, scores = future.result()
                    results[symbol] = scores
                except Exception as e:
                    sym = futures[future]
                    results[sym] = {
                        'lscore': 0,
                        'sscore': 0,
                        'lscore1': 0,
                        'sscore1': 0,
                        'available': False,
                    }

    return jsonify({'stockscores': results})

# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# ML Score endpoints - async trickle-in scoring for opportunity table
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------

# OppList4 can return 5,000 rows and a ranged view is scored alongside its
# stable baseline. Keep the authenticated request finite without rejecting a
# legitimate 500-row collapsed market or the largest two-set union.
ML_SCORE_MAX_REQUEST_ROWS = 2 * int(config.max_opportunities_returned)
ML_SCORE_MAX_DAYS_BEFORE_ENTRY = 5
_ML_MARKET_TZ = ZoneInfo('America/New_York')
_ML_SYMBOL_RE = re.compile(r'^[A-Z0-9.$^-]{1,15}$')


def _ml_valid_request_items(value, field):
    """Return a bounded object list or a stable request error code."""

    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        return None, f'{field}_must_be_object_list'
    if len(value) > ML_SCORE_MAX_REQUEST_ROWS:
        return None, f'{field}_too_large'
    return value, None


def _ml_normalize_opportunity(value):
    """Normalize one US stock/ETF row and identify unsupported durations."""

    if not isinstance(value, dict):
        return None, 'invalid_opportunity', 'Opportunity must be an object.'
    symbol = str(value.get('symbol') or '').strip().upper()
    if not _ML_SYMBOL_RE.fullmatch(symbol):
        return None, 'invalid_symbol', 'Ticker symbol is invalid.'
    date_text = str(value.get('date') or '').strip()
    try:
        parsed_date = datetime.datetime.strptime(date_text, '%Y-%m-%d')
    except (TypeError, ValueError):
        return None, 'invalid_date', 'Entry date must use YYYY-MM-DD.'
    if parsed_date.strftime('%Y-%m-%d') != date_text:
        return None, 'invalid_date', 'Entry date must use YYYY-MM-DD.'
    raw_days_out = value.get('daysOut')
    if isinstance(raw_days_out, bool):
        return None, 'invalid_duration', 'Pattern duration is invalid.'
    try:
        numeric_days_out = float(str(raw_days_out).strip())
    except (TypeError, ValueError):
        return None, 'invalid_duration', 'Pattern duration is invalid.'
    if not math.isfinite(numeric_days_out) or not numeric_days_out.is_integer():
        return None, 'invalid_duration', 'Pattern duration is invalid.'
    days_out = int(numeric_days_out)
    direction_text = str(value.get('direction') or '').strip().lower()
    if direction_text in {'l', 'long'}:
        direction = 'l'
    elif direction_text in {'s', 'short'}:
        direction = 's'
    else:
        return None, 'invalid_direction', 'Direction must be long or short.'
    normalized = {
        **value,
        'symbol': symbol,
        'date': date_text,
        'daysOut': days_out,
        'direction': direction,
    }
    if not 0 <= days_out <= 366:
        return (
            normalized,
            'unsupported_duration',
            'AI scores support patterns from 1 through 367 calendar days.',
        )
    return normalized, None, None


def _ml_entry_date_state(value, *, today=None):
    """Enforce the current-condition scoring window for each requested row."""

    try:
        entry = datetime.datetime.strptime(str(value or ''), '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return (
            'invalid_score_context',
            'The pattern entry date is invalid.',
        )
    market_today = today or datetime.datetime.now(_ML_MARKET_TZ).date()
    days_to_entry = (entry - market_today).days
    if days_to_entry < 0:
        return (
            'after_entry',
            'A new current-condition score is not calculated after entry.',
        )
    if days_to_entry > ML_SCORE_MAX_DAYS_BEFORE_ENTRY:
        return (
            'too_far_ahead',
            'AI scores become available within five calendar days of entry.',
        )
    return None


def _ml_unavailable_legacy_score(code, message):
    return {
        'status': 'unavailable',
        'ml_score': None,
        'win_prob': None,
        'pred_return': None,
        'pred_mfe': None,
        'error': {
            'code': str(code),
            'message': str(message)[:240],
            'retryable': False,
        },
    }

def _ml_ttl_seconds():
    """Seconds until midnight of the next trading day (Mon-Fri).
    Fri/Sat/Sun scores expire at midnight Monday."""
    now = datetime.datetime.now()
    dow = now.weekday()  # 0=Mon ... 6=Sun
    if dow == 4:      # Friday -> expire midnight Monday (3 days)
        days_ahead = 3
    elif dow == 5:    # Saturday -> expire midnight Monday (2 days)
        days_ahead = 2
    elif dow == 6:    # Sunday -> expire midnight Monday (1 day)
        days_ahead = 1
    else:             # Mon-Thu -> expire midnight tonight
        days_ahead = 1
    midnight = (now + timedelta(days=days_ahead)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(int((midnight - now).total_seconds()), 60)


def _ml_check_access(token):
    """Check if user has ML score access. Returns (userid, userlevel) or (None, None) if denied."""
    try:
        data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
        userid = str(data.get('user', '0'))
        userlevel = str(data.get('user_level', '1'))
    except Exception:
        return None, None

    if config.ml_score_access_mode == 'list':
        if userid not in config.ml_score_userids:
            return None, None
    elif config.ml_score_access_mode == 'level':
        if userlevel not in config.ml_score_access_levels:
            return None, None

    return userid, userlevel


def _ml_redis_key(sym, opp_date, days_out, direction):
    """Redis key for a cached ML score. Includes today's date so scores expire naturally."""
    today = datetime.datetime.now().strftime('%Y-%m-%d')
    return f'ml4_{today}_{sym}_{opp_date}_{days_out}_{direction}'


def _ml_tier(days_out):
    """Return the ML scorer tier for a given daysOut, or None if out of range."""
    if 9 <= days_out <= 30:
        return '10_30'
    elif 31 <= days_out <= 60:
        return '31_60'
    elif 61 <= days_out <= 89:
        return '61_90'
    return None


def _ml_add_legacy_score(scores, sym, opp_date, days_out, direction, payload):
    """Publish a date-qualified key plus the unchanged legacy alias."""

    for key in legacy_score_keys(sym, opp_date, days_out, direction):
        scores[key] = payload


def _ml_scoring_days_out(opportunity):
    """Return the scorer/cache offset without changing the source row identity."""

    return model_days_out_for_source(opportunity['daysOut'])


def _ml_add_source_legacy_score(scores, opportunity, payload):
    """Publish a score under the source keys with an honest short-horizon label."""

    source_days_out = int(opportunity['daysOut'])
    if 0 <= source_days_out < 9:
        payload = assemble_minimum_horizon_bundle(opportunity, payload)
    _ml_add_legacy_score(
        scores,
        opportunity['symbol'],
        opportunity['date'],
        source_days_out,
        opportunity['direction'],
        payload,
    )


def _ml_wait_for_cached_legacy(items, metadata, scores, *, wait_seconds=2.0):
    """Briefly join another worker's exact-score single flight."""

    unresolved = list(items)
    deadline = time.monotonic() + max(float(wait_seconds), 0.0)
    while unresolved:
        remaining = []
        for item in unresolved:
            scoring_days_out = _ml_scoring_days_out(item)
            cached = read_cached_legacy_score(
                redis_client,
                item['symbol'],
                item['date'],
                scoring_days_out,
                item['direction'],
                expected_metadata=metadata,
            )
            if cached is None:
                remaining.append(item)
            else:
                _ml_add_source_legacy_score(scores, item, cached)
        unresolved = remaining
        if not unresolved or time.monotonic() >= deadline:
            break
        time.sleep(0.1)
    return unresolved


def _ml_wait_for_cached_legacy_groups(
    groups, metadata, scores, *, wait_seconds=2.0
):
    """Join one single flight per canonical identity and fan out to sources."""

    unresolved = list(groups)
    deadline = time.monotonic() + max(float(wait_seconds), 0.0)
    while unresolved:
        remaining = []
        for identity, source_items in unresolved:
            cached = read_cached_legacy_score(
                redis_client,
                identity[0],
                identity[1],
                identity[2],
                identity[3],
                expected_metadata=metadata,
            )
            if cached is None:
                remaining.append((identity, source_items))
            else:
                for item in source_items:
                    _ml_add_source_legacy_score(scores, item, cached)
        unresolved = remaining
        if not unresolved or time.monotonic() >= deadline:
            break
        time.sleep(0.1)
    return unresolved


def _ml_checkpoint_service():
    return CheckpointScoringService(
        redis_client=redis_client,
        scorer_url=config.ml_scorer_url,
        http_client=requests,
        ttl_seconds=_ml_ttl_seconds(),
        request_timeout=35,
        scorer_mode=config.ml_scorer_mode,
    )


def _ml_legacy_scorer_metadata(service):
    """Read either scorer contract while keeping older test doubles compatible."""

    method = getattr(service, 'legacy_scorer_metadata', None)
    return method() if callable(method) else service.scorer_metadata()


def _ml_scorer_is_v2(metadata):
    normalized = normalize_scorer_metadata(metadata)
    return (
        valid_legacy_scorer_metadata(normalized)
        and normalized.get('scorer_mode') == 'v2'
    )


V2_LONG_CHECKPOINT_DAYS_OUT = (29, 59, 89)


def _ml_v2_long_cached_scores(opp, metadata):
    """Read the bounded 30/60/90 V2 scores for a source over 90 days."""

    return {
        days_out: read_cached_legacy_score(
            redis_client,
            opp['symbol'],
            opp['date'],
            days_out,
            opp['direction'],
            expected_metadata=metadata,
        )
        for days_out in V2_LONG_CHECKPOINT_DAYS_OUT
    }


def _ml_v2_long_bundle(opp, checkpoint_scores, metadata):
    """Build the long-pattern UI bundle from exact V2 checkpoint readings."""

    if any(checkpoint_scores.get(days_out) is None for days_out in V2_LONG_CHECKPOINT_DAYS_OUT):
        return None
    horizons = []
    for days_out in V2_LONG_CHECKPOINT_DAYS_OUT:
        score = normalize_legacy_score_result(checkpoint_scores[days_out])
        horizons.append({
            **score,
            'calendar_days': days_out + 1,
            'daysOut': days_out,
            'basis': 'recalculated_pattern',
            'pattern_recalculated': True,
            'is_current': False,
        })
    display = horizons[-1]
    available = [item for item in horizons if item.get('status') == 'available']
    terminal = [
        item for item in horizons
        if item.get('status') in {'available', 'below_threshold', 'unavailable'}
    ]
    status = (
        'available'
        if len(available) == len(horizons)
        else 'partial'
        if available
        else 'unavailable'
        if len(terminal) == len(horizons)
        else 'loading'
    )
    return {
        'status': status,
        'basis': 'duration_comparison',
        'pattern_recalculated': True,
        'full_pattern_calendar_days': int(opp['daysOut']) + 1,
        'display_horizon_days': 90,
        'display_status': str(display.get('status') or 'unavailable'),
        'ml_score': display.get('ml_score'),
        'win_prob': display.get('win_prob'),
        'pred_return': display.get('pred_return'),
        'pred_mfe': display.get('pred_mfe'),
        # Carry the display horizon's historical record + scorer stamp, not just its
        # score numbers - omitting them printed "Historical Record: Not provided" on the
        # exact-horizon card while the data existed (defect TW-R14-03).
        'selected_recurrence': display.get('selected_recurrence'),
        'horizons': horizons,
        'source': {
            'symbol': opp['symbol'],
            'date': opp['date'],
            'daysOut': int(opp['daysOut']),
            'calendar_days': int(opp['daysOut']) + 1,
            'direction': opp['direction'],
        },
        'scorer': normalize_scorer_metadata(metadata),
        'mixed_scorer_identity': False,
    }


def _ml_checkpoint_plan_from_opp(
    resource_id,
    opp,
    request_data=None,
    *,
    selection_origin=None,
):
    table_context = {}
    if isinstance(request_data, dict) and isinstance(
        request_data.get('table_context'), dict
    ):
        table_context = request_data['table_context']
    return build_checkpoint_plan(
        resource_id,
        opp,
        fallback_years=table_context.get('years'),
        fallback_partial=table_context.get('partial'),
        fallback_mode=table_context.get('mode', 'consecutive'),
        selection_origin=selection_origin,
    )


def _ml_unavailable_checkpoint_bundle(
    opp,
    message,
    *,
    code='invalid_checkpoint_context',
):
    try:
        full_days = int(opp.get('daysOut', 0)) + 1
    except (TypeError, ValueError):
        full_days = None
    comparison_days = [days for days in (30, 60, 90) if full_days and days < full_days]
    horizons = [
        {
            'status': 'unavailable',
            'calendar_days': days,
            'daysOut': days - 1,
            'basis': 'recalculated_pattern',
            'pattern_recalculated': False,
            'is_current': False,
            'error': {
                'code': str(code),
                'message': str(message)[:240],
                'retryable': False,
            },
        }
        for days in comparison_days
    ]
    if full_days and full_days <= 90:
        horizons.append({
            'status': 'unavailable',
            'calendar_days': full_days,
            'daysOut': full_days - 1,
            'basis': 'full_pattern',
            'pattern_recalculated': False,
            'is_current': True,
            'error': {
                'code': str(code),
                'message': str(message)[:240],
                'retryable': False,
            },
        })
    display_days = full_days if full_days and full_days <= 90 else 90
    return {
        'status': 'unavailable',
        'basis': 'duration_comparison',
        'pattern_recalculated': False,
        'full_pattern_calendar_days': full_days,
        'display_horizon_days': display_days,
        'display_status': 'unavailable',
        'ml_score': None,
        'win_prob': None,
        'pred_return': None,
        'pred_mfe': None,
        'horizons': sorted(horizons, key=lambda item: item['calendar_days']),
    }


def _ml_invalid_checkpoint_bundle(opp, message):
    return _ml_unavailable_checkpoint_bundle(opp, message)


def _ml_record_table_usage(resource_id, request_data):
    try:
        detail = build_usage_context(resource_id, request_data)
        if detail is not None:
            record_usage_context(redis_client, detail)
    except Exception:
        # Usage telemetry must never block a user's score response. The exact
        # scoring path remains fail-closed independently of this best-effort write.
        logging.exception('ML checkpoint usage tracking failed')


def _tara_ai_analysis_context(wave_viewer, token, fallback_market=None):
    """Return current-condition ML context for Tara's loaded-pattern analysis.

    The web AI table and Tara share the same entitlement check, Redis keys, provider,
    and daily cache. A 1-9-day source uses the 10-day model minimum without changing
    its historical length. Above 30 displayed calendar days, shorter comparisons are added
    only when they fit inside the source window. Above 90 days the returned readings
    are explicitly bounded at 30/60/90 and never labeled as a full-pattern score.
    """

    userid, _userlevel = _ml_check_access(token)
    if userid is None:
        return None
    market = str((wave_viewer or {}).get('market') or fallback_market or '').strip()
    if market not in config.ml_score_resource_ids:
        return None

    plan = build_analysis_score_plan(wave_viewer)
    if not plan:
        return None
    if plan.get('status') != 'ready':
        return finalize_analysis_score_context(plan)

    opportunities = list(plan.get('opportunities') or ())
    try:
        legacy_metadata = _ml_legacy_scorer_metadata(_ml_checkpoint_service())
    except Exception:
        legacy_metadata = None
        logging.exception('Tara AI scorer metadata lookup failed')
    checkpoint_plan = None
    checkpoint_bundle = None
    if (
        plan.get('mode') in {'duration_comparison', 'checkpoints'}
        and valid_scorer_metadata(legacy_metadata)
    ):
        source_opp = {
            'symbol': str((wave_viewer or {}).get('symbol') or '').strip().upper(),
            'date': str((wave_viewer or {}).get('start_date') or ''),
            'daysOut': int(plan['full_pattern_calendar_days']) - 1,
            'direction': opportunities[0]['direction'] if opportunities else '',
            'years': (wave_viewer or {}).get('years'),
            'partial': (wave_viewer or {}).get(
                'partial',
                (wave_viewer or {}).get('partial_years'),
            ),
            'mode': (
                (wave_viewer or {}).get('mode')
                or (wave_viewer or {}).get('pe_cycle')
                or 'consecutive'
            ),
            'selection_origin': (wave_viewer or {}).get(
                'selection_origin', 'scanner'
            ),
        }
        try:
            checkpoint_plan = _ml_checkpoint_plan_from_opp(
                market,
                source_opp,
                selection_origin=source_opp['selection_origin'],
            )
        except CheckpointContextError:
            logging.exception('Tara checkpoint context is invalid')
            return finalize_analysis_score_context(plan)
        service = _ml_checkpoint_service()
        checkpoint_bundle = service.cached_bundle(checkpoint_plan)
        if checkpoint_bundle is None:
            checkpoint_bundle = service.score_bundle(checkpoint_plan)
        if not isinstance(checkpoint_bundle, dict):
            return finalize_analysis_score_context(plan)
        if int(plan['full_pattern_calendar_days']) > 90:
            duration_bundle = assemble_duration_comparison_bundle(
                checkpoint_plan, checkpoint_bundle
            )
            return finalize_analysis_checkpoint_bundle(plan, duration_bundle)

    score_map = {}
    misses = []
    for opp in opportunities:
        cached = (
            read_cached_legacy_score(
                redis_client,
                opp['symbol'],
                opp['date'],
                int(opp['daysOut']),
                opp['direction'],
                expected_metadata=legacy_metadata,
            )
            if legacy_metadata is not None
            else None
        )
        if cached is None:
            misses.append(opp)
            continue
        score_map[opp['score_key']] = cached

    if misses:
        by_tier = {}
        for opp in misses:
            tier = _ml_tier(int(opp['daysOut']))
            if tier is not None:
                by_tier.setdefault(tier, []).append(opp)

        def score_tier(tier_and_opps):
            tier, tier_opps = tier_and_opps
            if legacy_metadata is None:
                return {}
            cleaned = {}
            owned = []
            waiting = []
            acquired_locks = []
            try:
                for opp in tier_opps:
                    lock = redis_client.lock(
                        legacy_lock_key(
                            opp['symbol'],
                            opp['date'],
                            int(opp['daysOut']),
                            opp['direction'],
                        ),
                        timeout=60,
                        blocking_timeout=0,
                    )
                    if lock.acquire(blocking=False):
                        # Register immediately so a cache-read exception cannot
                        # strand the distributed lock until its TTL expires.
                        acquired_locks.append((opp, lock))
                        cached = read_cached_legacy_score(
                            redis_client,
                            opp['symbol'],
                            opp['date'],
                            int(opp['daysOut']),
                            opp['direction'],
                            expected_metadata=legacy_metadata,
                        )
                        if cached is not None:
                            cleaned[opp['score_key']] = cached
                        else:
                            owned.append((opp, lock))
                    else:
                        waiting.append(opp)

                if waiting:
                    waited_scores = {}
                    _ml_wait_for_cached_legacy(
                        waiting, legacy_metadata, waited_scores
                    )
                    for opp in waiting:
                        cached = waited_scores.get(opp['score_key'])
                        if cached is not None:
                            cleaned[opp['score_key']] = cached

                if not owned:
                    return cleaned

                provider_opps = [
                    {
                        'symbol': opp['symbol'],
                        'date': opp['date'],
                        'daysOut': int(opp['daysOut']),
                        'direction': opp['direction'],
                    }
                    for opp, _lock in owned
                ]
                response = requests.post(
                    f'{config.ml_scorer_url}/score',
                    json={'opportunities': provider_opps, 'tier': tier},
                    timeout=12,
                )
                if response.status_code != 200:
                    logging.warning(
                        'Tara AI analysis scorer returned HTTP %s for tier %s',
                        response.status_code,
                        tier,
                    )
                    return cleaned
                payload = response.json()
                provider_metadata = legacy_response_metadata(
                    payload, legacy_metadata
                )
                if provider_metadata is None:
                    logging.warning(
                        'Tara AI analysis scorer contract changed for tier %s', tier
                    )
                    return cleaned
                results = payload.get('results', []) if isinstance(payload, dict) else []
                if not isinstance(results, list):
                    results = []
                requested = {
                    (
                        opp['symbol'], opp['date'], int(opp['daysOut']), opp['direction']
                    ): opp
                    for opp, _lock in owned
                }
                ttl = _ml_ttl_seconds()
                for result in results:
                    if not isinstance(result, dict):
                        continue
                    normalized_result, result_code, _message = (
                        _ml_normalize_opportunity(result)
                    )
                    if normalized_result is None or result_code is not None:
                        continue
                    identity = (
                        normalized_result['symbol'],
                        normalized_result['date'],
                        normalized_result['daysOut'],
                        normalized_result['direction'],
                    )
                    matching = requested.get(identity)
                    if matching is None:
                        continue
                    try:
                        score = normalize_legacy_score_result(result)
                    except CheckpointProviderError:
                        logging.warning(
                            'Tara AI analysis rejected malformed scorer result for tier %s',
                            tier,
                        )
                        continue
                    error = score.get('error') if isinstance(score, dict) else None
                    if not (
                        score.get('status') == 'unavailable'
                        and isinstance(error, dict)
                        and error.get('retryable') is True
                    ):
                        write_cached_legacy_score(
                            redis_client,
                            matching['symbol'],
                            matching['date'],
                            int(matching['daysOut']),
                            matching['direction'],
                            score,
                            metadata=provider_metadata,
                            ttl_seconds=ttl,
                        )
                    cleaned[matching['score_key']] = score
                return cleaned
            except Exception as exc:
                logging.warning('Tara AI analysis scorer unavailable for tier %s: %s', tier, exc)
                return cleaned
            finally:
                for _opp, lock in acquired_locks:
                    try:
                        lock.release()
                    except Exception:
                        logging.warning('Tara AI analysis single-flight lock expired')

        # Keep independent exact-window tier requests parallel. Duration-comparison
        # requests have already been resolved by the bounded context endpoint above.
        with ThreadPoolExecutor(max_workers=min(3, len(by_tier))) as executor:
            futures = [executor.submit(score_tier, item) for item in by_tier.items()]
            for future in as_completed(futures):
                score_map.update(future.result())

    if checkpoint_plan is not None and checkpoint_bundle is not None:
        current = None
        if opportunities:
            current = score_map.get(opportunities[0].get('score_key'))
        duration_bundle = assemble_duration_comparison_bundle(
            checkpoint_plan,
            checkpoint_bundle,
            current_score=current,
        )
        return finalize_analysis_checkpoint_bundle(plan, duration_bundle)
    return finalize_analysis_score_context(plan, score_map)


# The chatbot blueprint is imported before the scorer functions are defined. Register a
# runtime callback through Flask's extension registry to avoid a circular module import.
app.extensions['tara_ai_analysis_context'] = _tara_ai_analysis_context


@app.route('/MLScoreBatch/<string:resourceID>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_mlscore[0])
@limiter.limit(config.rate_limit_mlscore[1])
@limiter.limit(config.rate_limit_mlscore[2])
@limiter.limit(config.rate_limit_mlscore[3])
def MLScoreBatch(resourceID):
    """Receive opportunity tuples, return cached scores + pending list.
    A 1-9-day source retains its original key while using the 10-day model
    minimum. The current exact score remains primary from 10 through 90 calendar
    days. Patterns over 30 days add supported shorter-duration comparisons;
    longer patterns use bounded 30/60/90 checkpoints.
    """
    token = request.args.get('token')
    userid, userlevel = _ml_check_access(token)
    if userid is None:
        return jsonify({'scores': {}, 'pending': []})

    if resourceID not in config.ml_score_resource_ids:
        return jsonify({'scores': {}, 'pending': []})

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "bad_json"}), 400
    opps, items_error = _ml_valid_request_items(
        data.get('opportunities', []), 'opportunities'
    )
    if items_error:
        return jsonify({
            'error': items_error,
            'max_rows': ML_SCORE_MAX_REQUEST_ROWS,
        }), 400
    if not opps:
        return jsonify({'scores': {}, 'pending': []})
    if should_record_table_usage(data):
        _ml_record_table_usage(resourceID, data)

    scores = {}
    pending = []
    checkpoint_service = None
    legacy_metadata = None
    legacy_metadata_loaded = False
    validation_errors = []

    for index, raw_opp in enumerate(opps):
        opp, validation_code, validation_message = _ml_normalize_opportunity(
            raw_opp
        )
        if opp is None:
            validation_errors.append({
                'index': index,
                'code': validation_code,
                'message': validation_message,
            })
            continue
        sym = opp['symbol']
        opp_date = opp['date']
        days_out = opp['daysOut']
        direction = opp['direction']
        if validation_code is not None:
            if days_out >= 30:
                scores[f'{sym}|{opp_date}|{days_out}|{direction}'] = (
                    _ml_unavailable_checkpoint_bundle(
                        opp,
                        validation_message,
                        code=validation_code,
                    )
                )
            else:
                _ml_add_source_legacy_score(
                    scores,
                    opp,
                    _ml_unavailable_legacy_score(
                        validation_code, validation_message
                    ),
                )
            continue
        ui_key = f'{sym}|{days_out}|{direction}'
        date_state = _ml_entry_date_state(opp_date)
        if date_state is not None:
            code, message = date_state
            if days_out >= 30:
                scores[f'{sym}|{opp_date}|{days_out}|{direction}'] = (
                    _ml_unavailable_checkpoint_bundle(
                        opp, message, code=code
                    )
                )
            else:
                _ml_add_source_legacy_score(
                    scores,
                    opp,
                    _ml_unavailable_legacy_score(code, message),
                )
            continue
        if not legacy_metadata_loaded:
            legacy_metadata_loaded = True
            if checkpoint_service is None:
                checkpoint_service = _ml_checkpoint_service()
            try:
                legacy_metadata = _ml_legacy_scorer_metadata(checkpoint_service)
            except Exception:
                legacy_metadata = None
                logging.exception('ML scorer metadata lookup failed')
        v2_mode = _ml_scorer_is_v2(legacy_metadata)
        if v2_mode and days_out > 89:
            bundle = _ml_v2_long_bundle(
                opp,
                _ml_v2_long_cached_scores(opp, legacy_metadata),
                legacy_metadata,
            )
            if bundle is not None:
                _ml_add_source_legacy_score(scores, opp, bundle)
            else:
                pending.append(dict(opp))
            continue
        if days_out >= 30 and not v2_mode:
            ui_key = f'{sym}|{opp_date}|{days_out}|{direction}'
            try:
                checkpoint_plan = _ml_checkpoint_plan_from_opp(
                    resourceID, opp, data
                )
            except CheckpointContextError as exc:
                scores[ui_key] = _ml_invalid_checkpoint_bundle(opp, exc)
                continue
            ui_key = checkpoint_plan['ui_key']
            if checkpoint_service is None:
                checkpoint_service = _ml_checkpoint_service()
            checkpoint_bundle = checkpoint_service.cached_bundle(checkpoint_plan)
            current_score = None
            if days_out <= 89:
                current_score = (
                    read_cached_legacy_score(
                        redis_client,
                        sym,
                        opp_date,
                        days_out,
                        direction,
                        expected_metadata=legacy_metadata,
                    )
                    if legacy_metadata is not None
                    else None
                )
                if current_score is not None:
                    _ml_add_legacy_score(
                        scores, sym, opp_date, days_out, direction, current_score
                    )

            resolved = checkpoint_bundle is not None and (
                days_out >= 90 or current_score is not None
            )
            if resolved:
                scores[ui_key] = assemble_duration_comparison_bundle(
                    checkpoint_plan,
                    checkpoint_bundle,
                    current_score=current_score,
                )
            else:
                # Preserve the current score while shorter comparisons load.
                # The date-qualified bundle wins for the new UI; the unchanged
                # legacy alias above remains available to older clients.
                scores[ui_key] = assemble_duration_comparison_bundle(
                    checkpoint_plan,
                    checkpoint_bundle,
                    current_score=current_score,
                    loading=True,
                )
                pending.append(
                    checkpoint_pending_opportunity(opp, checkpoint_plan)
                )
            continue
        scoring_days_out = _ml_scoring_days_out(opp)
        if _ml_tier(scoring_days_out) is None:
            continue

        cached_score = (
            read_cached_legacy_score(
                redis_client,
                sym,
                opp_date,
                scoring_days_out,
                direction,
                expected_metadata=legacy_metadata,
            )
            if legacy_metadata is not None
            else None
        )
        if cached_score is not None:
            _ml_add_source_legacy_score(scores, opp, cached_score)
        else:
            pending.append({'symbol': sym, 'date': opp_date, 'daysOut': days_out, 'direction': direction})

    return jsonify({
        'scores': vix_gate.annotate_scores(scores),
        'pending': pending,
        'validation_errors': validation_errors,
    })


@app.route('/MLScorePending/<string:resourceID>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_mlscore[0])
@limiter.limit(config.rate_limit_mlscore[1])
@limiter.limit(config.rate_limit_mlscore[2])
@limiter.limit(config.rate_limit_mlscore[3])
def MLScorePending(resourceID):
    """Poll endpoint: check Redis for pending keys, score a chunk of misses via keyprovider.
    POST body: { "pending": [ {symbol, date, daysOut, direction}, ... ] }
    Response:  { "scores": { "AAPL|19|l": {...}, ... }, "still_pending": [ ... ] }
    """
    token = request.args.get('token')
    userid, userlevel = _ml_check_access(token)
    if userid is None:
        return jsonify({'scores': {}, 'still_pending': []})

    if resourceID not in config.ml_score_resource_ids:
        return jsonify({'scores': {}, 'still_pending': []})

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "bad_json"}), 400
    pending, items_error = _ml_valid_request_items(data.get('pending', []), 'pending')
    if items_error:
        return jsonify({
            'error': items_error,
            'max_rows': ML_SCORE_MAX_REQUEST_ROWS,
        }), 400
    if not pending:
        return jsonify({'scores': {}, 'still_pending': []})

    LEGACY_CHUNK_SIZE = 5
    CHECKPOINT_ROW_CHUNK_SIZE = 5  # one provider batch, at most 15 horizon items
    scores = {}
    legacy_to_score = []
    checkpoint_to_score = []
    checkpoint_service = None
    legacy_metadata = None
    legacy_metadata_loaded = False
    validation_errors = []
    v2_long_records = []

    # First pass: consume scores another worker or the EOD warmer published.
    for index, raw_opp in enumerate(pending):
        opp, validation_code, validation_message = _ml_normalize_opportunity(
            raw_opp
        )
        if opp is None:
            validation_errors.append({
                'index': index,
                'code': validation_code,
                'message': validation_message,
            })
            continue
        sym = opp['symbol']
        opp_date = opp['date']
        days_out = opp['daysOut']
        direction = opp['direction']
        if validation_code is not None:
            if days_out >= 30:
                scores[f'{sym}|{opp_date}|{days_out}|{direction}'] = (
                    _ml_unavailable_checkpoint_bundle(
                        opp,
                        validation_message,
                        code=validation_code,
                    )
                )
            else:
                _ml_add_source_legacy_score(
                    scores,
                    opp,
                    _ml_unavailable_legacy_score(
                        validation_code, validation_message
                    ),
                )
            continue
        ui_key = f'{sym}|{days_out}|{direction}'
        date_state = _ml_entry_date_state(opp_date)
        if date_state is not None:
            code, message = date_state
            if days_out >= 30:
                scores[f'{sym}|{opp_date}|{days_out}|{direction}'] = (
                    _ml_unavailable_checkpoint_bundle(
                        opp, message, code=code
                    )
                )
            else:
                _ml_add_source_legacy_score(
                    scores,
                    opp,
                    _ml_unavailable_legacy_score(code, message),
                )
            continue
        if not legacy_metadata_loaded:
            legacy_metadata_loaded = True
            if checkpoint_service is None:
                checkpoint_service = _ml_checkpoint_service()
            try:
                legacy_metadata = _ml_legacy_scorer_metadata(checkpoint_service)
            except Exception:
                legacy_metadata = None
                logging.exception('ML scorer metadata lookup failed')
        v2_mode = _ml_scorer_is_v2(legacy_metadata)
        if v2_mode and days_out > 89:
            cached_checkpoints = _ml_v2_long_cached_scores(
                opp, legacy_metadata
            )
            bundle = _ml_v2_long_bundle(
                opp, cached_checkpoints, legacy_metadata
            )
            if bundle is not None:
                _ml_add_source_legacy_score(scores, opp, bundle)
            else:
                source = dict(opp)
                v2_long_records.append(source)
                for checkpoint_days_out, cached in cached_checkpoints.items():
                    if cached is None:
                        legacy_to_score.append({
                            'symbol': opp['symbol'],
                            'date': opp['date'],
                            'daysOut': checkpoint_days_out,
                            'direction': opp['direction'],
                            '_v2_long_source': source,
                        })
            continue
        if days_out >= 30 and not v2_mode:
            ui_key = f'{sym}|{opp_date}|{days_out}|{direction}'
            try:
                checkpoint_plan = _ml_checkpoint_plan_from_opp(
                    resourceID, opp, data
                )
            except CheckpointContextError as exc:
                scores[ui_key] = _ml_invalid_checkpoint_bundle(opp, exc)
                continue
            ui_key = checkpoint_plan['ui_key']
            if checkpoint_service is None:
                checkpoint_service = _ml_checkpoint_service()
            checkpoint_bundle = checkpoint_service.cached_bundle(checkpoint_plan)
            current_score = None
            if days_out <= 89:
                current_score = (
                    read_cached_legacy_score(
                        redis_client,
                        sym,
                        opp_date,
                        days_out,
                        direction,
                        expected_metadata=legacy_metadata,
                    )
                    if legacy_metadata is not None
                    else None
                )
                if current_score is not None:
                    _ml_add_legacy_score(
                        scores, sym, opp_date, days_out, direction, current_score
                    )
            if checkpoint_bundle is not None and (
                days_out >= 90 or current_score is not None
            ):
                scores[ui_key] = assemble_duration_comparison_bundle(
                    checkpoint_plan,
                    checkpoint_bundle,
                    current_score=current_score,
                )
            else:
                checkpoint_to_score.append(
                    (dict(opp), checkpoint_plan, checkpoint_bundle, current_score)
                )
            continue
        scoring_days_out = _ml_scoring_days_out(opp)
        if _ml_tier(scoring_days_out) is None:
            continue
        cached_score = (
            read_cached_legacy_score(
                redis_client,
                sym,
                opp_date,
                scoring_days_out,
                direction,
                expected_metadata=legacy_metadata,
            )
            if legacy_metadata is not None
            else None
        )
        if cached_score is not None:
            _ml_add_source_legacy_score(scores, opp, cached_score)
        else:
            legacy_to_score.append(opp)

    checkpoint_chunk = checkpoint_to_score[:CHECKPOINT_ROW_CHUNK_SIZE]
    comparison_records = []
    remainder = [
        item[0] for item in checkpoint_to_score[CHECKPOINT_ROW_CHUNK_SIZE:]
    ]
    if checkpoint_chunk:
        plans = [item[1] for item in checkpoint_chunk]
        bundles = checkpoint_service.score_bundles(
            plans,
            max_request_items=CHECKPOINT_ROW_CHUNK_SIZE * 3,
        )
        for original, checkpoint_plan, cached_bundle, current_score in checkpoint_chunk:
            bundle = bundles.get(checkpoint_plan['ui_key']) or cached_bundle
            comparison_records.append(
                (original, checkpoint_plan, bundle, current_score)
            )
            if int(original['daysOut']) <= 89 and current_score is None:
                legacy_to_score.append(original)

    # Chunk by canonical scorer/cache identity, not by source row. Every 1-9-day
    # source for the same symbol/date/direction shares raw scoring offset 9 and
    # must resolve in the same poll after that one score is published.
    legacy_groups = {}
    for item in legacy_to_score:
        identity = (
            item['symbol'],
            item['date'],
            _ml_scoring_days_out(item),
            item['direction'],
        )
        legacy_groups.setdefault(identity, []).append(item)
    selected_legacy_groups = list(legacy_groups.items())[:LEGACY_CHUNK_SIZE]
    remainder.extend(
        item
        for _identity, members in list(legacy_groups.items())[LEGACY_CHUNK_SIZE:]
        for item in members
    )
    if selected_legacy_groups:
        by_tier = {}
        for identity, members in selected_legacy_groups:
            tier = _ml_tier(identity[2])
            by_tier.setdefault(tier, []).append((identity, members))

        ttl = _ml_ttl_seconds()
        for tier, tier_groups in by_tier.items():
            if legacy_metadata is None:
                remainder = [
                    item
                    for _identity, members in tier_groups
                    for item in members
                ] + remainder
                continue

            unresolved = {
                identity: list(members) for identity, members in tier_groups
            }
            owned_groups = []
            waiting_groups = []
            held_locks = []
            try:
                for identity, members in tier_groups:
                    lock = redis_client.lock(
                        legacy_lock_key(
                            identity[0],
                            identity[1],
                            identity[2],
                            identity[3],
                        ),
                        timeout=60,
                        blocking_timeout=0,
                    )
                    if lock.acquire(blocking=False):
                        # Track immediately so any exception during the cache
                        # recheck still releases the acquired distributed lock.
                        held_locks.append((identity, lock))
                        # A warmer or another request may have published between
                        # the first cache read and acquisition of this lock.
                        cached = read_cached_legacy_score(
                            redis_client,
                            identity[0],
                            identity[1],
                            identity[2],
                            identity[3],
                            expected_metadata=legacy_metadata,
                        )
                        if cached is not None:
                            for item in members:
                                _ml_add_source_legacy_score(scores, item, cached)
                            unresolved.pop(identity, None)
                        else:
                            owned_groups.append((identity, members))
                    else:
                        waiting_groups.append((identity, members))

                if owned_groups:
                    scorer_opps = [
                        {
                            'symbol': identity[0],
                            'date': identity[1],
                            'daysOut': identity[2],
                            'direction': identity[3],
                        }
                        for identity, _members in owned_groups
                    ]
                    resp = requests.post(
                        f'{config.ml_scorer_url}/score',
                        json={'opportunities': scorer_opps, 'tier': tier},
                        timeout=30,
                    )
                    if resp.status_code == 200:
                        payload = resp.json()
                        provider_metadata = legacy_response_metadata(
                            payload, legacy_metadata
                        )
                        if provider_metadata is None:
                            logging.error(
                                'MLScorePending scorer contract changed during tier %s',
                                tier,
                            )
                        else:
                            results = (
                                payload.get('results', [])
                                if isinstance(payload, dict) else []
                            )
                            if not isinstance(results, list):
                                results = []
                            requested = dict(owned_groups)
                            for result in results:
                                if not isinstance(result, dict):
                                    continue
                                normalized_result, result_code, _message = (
                                    _ml_normalize_opportunity(result)
                                )
                                if normalized_result is None or result_code is not None:
                                    continue
                                identity = (
                                    normalized_result['symbol'],
                                    normalized_result['date'],
                                    normalized_result['daysOut'],
                                    normalized_result['direction'],
                                )
                                matching_items = requested.get(identity)
                                if matching_items is None:
                                    logging.warning(
                                        'MLScorePending ignored mismatched scorer identity for tier %s',
                                        tier,
                                    )
                                    continue
                                try:
                                    score_data = normalize_legacy_score_result(result)
                                except CheckpointProviderError:
                                    logging.warning(
                                        'MLScorePending rejected malformed scorer result for tier %s',
                                        tier,
                                    )
                                    continue
                                error = score_data.get('error')
                                retryable = (
                                    score_data.get('status') == 'unavailable'
                                    and isinstance(error, dict)
                                    and error.get('retryable') is True
                                )
                                if retryable:
                                    continue
                                try:
                                    write_cached_legacy_score(
                                        redis_client,
                                        identity[0],
                                        identity[1],
                                        identity[2],
                                        identity[3],
                                        score_data,
                                        metadata=provider_metadata,
                                        ttl_seconds=ttl,
                                    )
                                except Exception as exc:
                                    logging.error(
                                        'MLScorePending cache write failed for %s: %s',
                                        identity,
                                        exc,
                                    )
                                    continue
                                try:
                                    # Temporary rolling-deploy compatibility.
                                    redis_client.set(
                                        _ml_redis_key(*identity),
                                        json.dumps(score_data),
                                        ex=max(pause_cache_ttl(score_data, ttl), 60),
                                    )
                                except Exception:
                                    logging.warning(
                                        'MLScorePending legacy compatibility cache write failed'
                                    )
                                for matching in matching_items:
                                    _ml_add_source_legacy_score(
                                        scores, matching, score_data
                                    )
                                unresolved.pop(identity, None)
                    else:
                        logging.error(
                            'MLScorePending scorer returned HTTP %s for tier %s',
                            resp.status_code,
                            tier,
                        )

                if waiting_groups:
                    still_waiting = _ml_wait_for_cached_legacy_groups(
                        waiting_groups, legacy_metadata, scores
                    )
                    still_waiting_ids = {
                        identity for identity, _members in still_waiting
                    }
                    for identity, _members in waiting_groups:
                        if identity not in still_waiting_ids:
                            unresolved.pop(identity, None)
            except Exception as e:
                logging.error(f'MLScorePending scorer error (tier {tier}): {e}')
            finally:
                for _identity, lock in held_locks:
                    try:
                        lock.release()
                    except Exception:
                        logging.warning('MLScorePending single-flight lock expired')
            remainder = [
                item for members in unresolved.values() for item in members
            ] + remainder

    # A 31-90-day comparison is complete only when both its unchanged current
    # score and every shorter checkpoint are terminal.  Publish the combined
    # date-qualified bundle while retaining the legacy alias for older clients.
    resolved_comparisons = set()
    for original, checkpoint_plan, checkpoint_bundle, current_score in comparison_records:
        if checkpoint_bundle is None:
            checkpoint_bundle = checkpoint_service.cached_bundle(checkpoint_plan)
        if int(original['daysOut']) <= 89 and current_score is None:
            current_score = (
                read_cached_legacy_score(
                    redis_client,
                    original['symbol'],
                    original['date'],
                    original['daysOut'],
                    original['direction'],
                    expected_metadata=legacy_metadata,
                )
                if legacy_metadata is not None
                else None
            )
        identity = (
            original['symbol'], original['date'],
            int(original['daysOut']), original['direction'],
        )
        complete = checkpoint_bundle is not None and (
            int(original['daysOut']) >= 90 or current_score is not None
        )
        if complete:
            if current_score is not None:
                _ml_add_legacy_score(
                    scores,
                    original['symbol'],
                    original['date'],
                    original['daysOut'],
                    original['direction'],
                    current_score,
                )
            scores[checkpoint_plan['ui_key']] = assemble_duration_comparison_bundle(
                checkpoint_plan,
                checkpoint_bundle,
                current_score=current_score,
            )
            resolved_comparisons.add(identity)
        else:
            # Do not let a temporary flat current score hide that its shorter
            # comparison is still pending. The legacy alias remains intact.
            scores.pop(checkpoint_plan['ui_key'], None)
            remainder.append(original)

    # V2 has no context endpoint, but its three exact model tiers can still
    # provide the bounded 30/60/90 comparison promised for longer patterns.
    for original in v2_long_records:
        bundle = _ml_v2_long_bundle(
            original,
            _ml_v2_long_cached_scores(original, legacy_metadata),
            legacy_metadata,
        )
        identity = (
            original['symbol'], original['date'],
            int(original['daysOut']), original['direction'],
        )
        if bundle is not None:
            _ml_add_source_legacy_score(scores, original, bundle)
            resolved_comparisons.add(identity)
        else:
            remainder.append(original)

    def _pending_identity(item):
        try:
            return (
                str(item.get('symbol') or '').upper(),
                str(item.get('date') or ''),
                int(item.get('daysOut')),
                str(item.get('direction') or '').lower()[:1],
            )
        except (AttributeError, TypeError, ValueError):
            return None

    deduped_remainder = []
    seen_remainder = set()
    for item in remainder:
        if isinstance(item, dict) and isinstance(
            item.get('_v2_long_source'), dict
        ):
            item = dict(item['_v2_long_source'])
        identity = _pending_identity(item)
        if identity in resolved_comparisons or identity in seen_remainder:
            continue
        if identity is not None:
            seen_remainder.add(identity)
        deduped_remainder.append(item)

    return jsonify({
        'scores': vix_gate.annotate_scores(scores),
        'still_pending': deduped_remainder,
        'validation_errors': validation_errors,
    })


# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# send a year to custom filter with sy code, : odd, even, pe0 ... 3 , bear, bull
# returns true or false 11/2/2022
def custom_year_filter ( yy, sv_code,chart_start_date,opp_start_date): # year is int sv_code is string

        # this is to fix the december start of one of the PEs - only applicable when opp start less than 2 weeks from 
        # the beginning of the year forcing trend chart start date to be in december of the previous year 3/11/2025
        if chart_start_date!='' and opp_start_date!='' and int(chart_start_date[:4]) < int (opp_start_date[:4]):
            yy+=1

        #-11/1/2022--------custom years------------------------------------------------------------------
        filter_year   = True
        if   sv_code == 'odd' and yy % 2 == 0: filter_year = False # when y is even skip it
        elif sv_code == 'even'and yy % 2 != 0: filter_year = False # when y is odd skip it
        elif sv_code == 'pe0' and yy % 4 != 0: filter_year = False # presidential election years is divisible by 4
        elif sv_code == 'pe1' and yy % 4 != 1: filter_year = False # presidential election years +1 remainder is 1
        elif sv_code == 'pe2' and yy % 4 != 2: filter_year = False # presidential election years +2 divisible by 2
        elif sv_code == 'pe3' and yy % 4 != 3: filter_year = False # presidential election years +3 remainder is 3
        elif sv_code == 'bear': pass
        elif sv_code == 'bull': pass
        #-11/1/2022--------------------------------------------------------------------------------------
        return filter_year # return True when yy is in sv_code filter - return True when yy = 1980 and sv_code='even' 
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
def get_earnings_dates(symbol):
    """Fetch earnings data from EDGAR service (HTTP) with Redis caching.
    Returns dict with 'earnings_dates', 'next_earnings_est', 'days_to_earnings' or empty dict."""
    if not config.edgar_service_url:
        return {}

    # Check Redis cache first (cache for 24 hours)
    redis_key = f'earnings_{symbol}'
    cached = redis_client.get(redis_key)
    if cached is not None:
        return json.loads(cached)

    # Fetch from EDGAR service
    try:
        url = f'{config.edgar_service_url}earnings/{symbol}'
        resp = requests.get(url, timeout=5)
        if resp.status_code != 200:
            return {}
        data = resp.json()
    except Exception as e:
        logging.warning(f'EDGAR service error for {symbol}: {e}')
        return {}

    filings = data.get('filings', [])
    projected = data.get('projected_next')

    # All filings (newest first) for historical price chart overlay
    # earnings_filings includes form type: 8-K/E (announcement), 10-Q (quarterly), 10-K (annual)
    earnings_filings = [{'date': f['date'], 'form': f['form']} for f in filings]

    result = {'earnings_filings': earnings_filings}

    if projected and projected.get('date'):
        result['next_earnings_est'] = projected['date']
        try:
            proj_date = datetime.datetime.strptime(projected['date'], '%Y-%m-%d').date()
            days_to = (proj_date - datetime.date.today()).days
            result['days_to_earnings'] = days_to
        except ValueError:
            pass

    # Cache in Redis for 24 hours
    redis_client.set(redis_key, json.dumps(result))
    redis_client.expire(redis_key, 86400)

    return result

def _finite_number(value, *, positive=False):
    """Return a finite float or None; upstream sometimes emits "NA"/NaN."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or (positive and number <= 0):
        return None
    return number


def _sanitize_realtime_prices(prices):
    sanitized = {}
    for sym, pair in (prices or {}).items():
        if isinstance(pair, dict):
            raw_price, raw_change = pair.get('price'), pair.get('change_p')
        elif isinstance(pair, (list, tuple)) and len(pair) >= 2:
            raw_price, raw_change = pair[0], pair[1]
        else:
            continue
        price = _finite_number(raw_price, positive=True)
        if price is None:
            continue
        sanitized[str(sym).upper()] = [price, _finite_number(raw_change)]
    return sanitized


_commodity_symbols = None
_equity_close_cache = {}
_local_eod_quote_cache = {}
_LOCAL_EOD_QUOTE_RESOURCES = frozenset({'0', '1', '2', '3', '4', '7', '11'})
_LOCAL_EOD_QUOTE_CACHE_MAX = 128
_LOCAL_EOD_FALLBACK_MAX_SYMBOLS = 12
_LOCAL_FUTURES_EOD_FALLBACK_MAX_SYMBOLS = 128
_REALTIME_PRICE_FRESH_SECONDS = 3300
_REALTIME_PRICE_STALE_SECONDS = 7 * 86400
_REALTIME_PRICE_BULK_CHUNK_SIZE = 100
_REALTIME_PRICE_CACHE_PREFIX = 'realtime_price:v2:'
_REALTIME_PRICE_REFRESH_LOCK_SECONDS = 15
_REALTIME_PRICE_SYMBOL_RE = re.compile(r'^[A-Z0-9.^=$_-]{1,32}$')


def _load_commodity_symbols():
    global _commodity_symbols
    if _commodity_symbols is None:
        try:
            frame = pd.read_csv(config.available_resources_path['7'])
            _commodity_symbols = {
                str(symbol).strip().upper()
                for symbol in frame['symbols'].dropna().tolist()
            }
        except Exception:
            _commodity_symbols = set()
    return _commodity_symbols


def _latest_equity_close(symbol):
    symbol = str(symbol).strip().upper()
    if symbol not in _equity_close_cache:
        try:
            frame = pd.read_csv(
                f'/home/flask/data/csv/US/{symbol}.csv',
                usecols=['close'],
            )
            closes = pd.to_numeric(frame['close'], errors='coerce').dropna()
            _equity_close_cache[symbol] = float(closes.iloc[-1]) if not closes.empty else None
        except Exception:
            _equity_close_cache[symbol] = None
    return _equity_close_cache[symbol]


def validate_realtime_quote_for_resource(resource_id, symbol, pair):
    """Reject malformed quotes and obvious bare-ticker namespace collisions.

    The real-time service keys quotes only by ticker. Symbols such as ES exist
    in both the equity and futures universes; compare only those collisions with
    the equity EOD close so a futures quote cannot appear in an equity table.
    """
    normalized = _sanitize_realtime_prices({symbol: pair}).get(str(symbol).upper())
    if not normalized:
        return None
    if str(resource_id) == '7' and _latest_equity_close(symbol) is not None:
        # The bulk feed provides no exchange identity. LE is both Live Cattle
        # and Lands' End, and the feed returns the equity quote. A matching
        # ticker or plausible price cannot establish the futures namespace.
        # Use the resource-specific, labeled EOD fallback (or leave it absent).
        return None
    if str(resource_id) in {'0', '1', '2', '3', '4'}:
        sym = str(symbol).strip().upper()
        if sym in _load_commodity_symbols():
            reference = _latest_equity_close(sym)
            if reference and not (0.5 * reference <= normalized[0] <= 2.0 * reference):
                return None
    return normalized


def _latest_local_eod_quote(resource_id, symbol, *, today=None):
    """Return a clearly labeled completed-close fallback without downloading.

    This fills isolated equity gaps and the futures board, whose central feed
    does not provide namespaced intraday quotes. It never aliases tickers and
    never invokes ``get_symbol_csv`` in the Opportunity Table request path.
    """

    resource_id = str(resource_id)
    normalized_symbol = str(symbol or '').strip().upper()
    if (
        resource_id not in _LOCAL_EOD_QUOTE_RESOURCES
        or not _ML_SYMBOL_RE.fullmatch(normalized_symbol)
    ):
        return None
    exchange = config.exchange_mapping.get(resource_id)
    if exchange not in {'US', 'ETF', 'COMM'}:
        return None
    exchange_root = os.path.realpath(os.path.join(config.csv_folder, exchange))
    price_path = os.path.realpath(
        os.path.join(exchange_root, f'{normalized_symbol}.csv')
    )
    if os.path.dirname(price_path) != exchange_root or not os.path.isfile(price_path):
        return None
    try:
        current_date = today or datetime.date.today()
        if isinstance(current_date, datetime.datetime):
            current_date = current_date.date()
        if not isinstance(current_date, datetime.date):
            return None
        file_stat = os.stat(price_path)
        cache_identity = (file_stat.st_mtime_ns, file_stat.st_size)
        cached = _local_eod_quote_cache.get(price_path)
        if cached and cached[0] == cache_identity:
            cached_date = datetime.datetime.strptime(
                cached[1]['date'], '%Y-%m-%d'
            ).date()
            cached_age_days = (current_date - cached_date).days
            if 0 <= cached_age_days <= int(config.max_days_missing):
                return dict(cached[1])
            return None

        frame = pd.read_csv(price_path, usecols=['date', 'close']).tail(2)
        if frame.shape[0] != 2:
            return None
        dates = frame['date'].astype(str).tolist()
        try:
            parsed_date = datetime.datetime.strptime(dates[-1], '%Y-%m-%d').date()
        except (TypeError, ValueError):
            return None
        if parsed_date.isoformat() != dates[-1]:
            return None
        age_days = (current_date - parsed_date).days
        if age_days < 0 or age_days > int(config.max_days_missing):
            return None
        closes = pd.to_numeric(frame['close'], errors='coerce').tolist()
        previous_close, latest_close = (
            _finite_number(value, positive=True) for value in closes
        )
        if previous_close is None or latest_close is None:
            return None
        quote = {
            'price': latest_close,
            'change_p': 100.0 * (latest_close / previous_close - 1.0),
            'date': dates[-1],
            'source': 'eod_close',
        }
        if len(_local_eod_quote_cache) >= _LOCAL_EOD_QUOTE_CACHE_MAX:
            _local_eod_quote_cache.pop(next(iter(_local_eod_quote_cache)))
        _local_eod_quote_cache[price_path] = (cache_identity, quote)
        return dict(quote)
    except (OSError, ValueError, KeyError, pd.errors.ParserError):
        return None


def _opportunity_prices_for_rows(resource_id, regular_rows, active_rows, all_prices):
    """Merge central quotes and a bounded, explicitly labeled local fallback."""

    prices = {}
    rows = list(regular_rows or []) + list(active_rows or [])
    for row in rows:
        if len(row) <= 1:
            continue
        symbol = str(row[1]).strip().upper()
        if not symbol or symbol in prices or symbol not in all_prices:
            continue
        realtime = validate_realtime_quote_for_resource(
            resource_id, symbol, all_prices[symbol]
        )
        if realtime:
            prices[symbol] = {
                'price': realtime[0],
                'change_p': realtime[1],
            }
            if isinstance(all_prices[symbol], dict):
                source = all_prices[symbol].get('source')
                if source in {'realtime', 'realtime_stale'}:
                    prices[symbol]['source'] = source
                quote_timestamp = _finite_number(all_prices[symbol].get('timestamp'))
                if quote_timestamp is not None:
                    prices[symbol]['timestamp'] = quote_timestamp

    # A healthy central response can still omit one newly renamed ticker.
    # Fill only small, isolated gaps from an already-provisioned local EOD
    # file, and label the source so the browser never calls it realtime.
    displayed_symbols = {
        str(row[1]).strip().upper()
        for row in rows
        if len(row) > 1 and row[1]
    }
    missing_symbols = sorted(displayed_symbols.difference(prices))
    # The central service has no live commodity subscription. Permit the
    # bounded futures universe to use its own COMM closes, including collisions
    # such as LE, while retaining the small-gap limit for equity outages.
    fallback_limit = (_LOCAL_FUTURES_EOD_FALLBACK_MAX_SYMBOLS
                      if str(resource_id) == "7" else _LOCAL_EOD_FALLBACK_MAX_SYMBOLS)
    if len(missing_symbols) > fallback_limit:
        return prices
    for missing_symbol in missing_symbols:
        fallback = _latest_local_eod_quote(resource_id, missing_symbol)
        if fallback:
            prices[missing_symbol] = fallback
    return prices


def _opportunity_price_symbols(regular_rows, active_rows):
    """Return the unique, safe symbols that can appear in an opportunity response."""

    symbols = set()
    for row in list(regular_rows or []) + list(active_rows or []):
        if len(row) <= 1:
            continue
        symbol = str(row[1] or '').strip().upper()
        if _REALTIME_PRICE_SYMBOL_RE.fullmatch(symbol):
            symbols.add(symbol)
    return sorted(symbols)


def _realtime_price_cache_key(symbol):
    return f'{_REALTIME_PRICE_CACHE_PREFIX}{symbol}'


def _read_realtime_price_cache(symbols, now_ts=None):
    """Read fresh and last-known-good quotes without allowing cache errors to break OppList4."""

    if not symbols:
        return {}, {}
    now_ts = float(now_ts if now_ts is not None else time.time())
    try:
        cached_values = redis_client.mget([
            _realtime_price_cache_key(symbol) for symbol in symbols
        ])
    except Exception as exc:
        logging.warning('Realtime price cache read error: %s', exc)
        return {}, {}

    fresh = {}
    stale = {}
    for symbol, cached in zip(symbols, cached_values):
        if not cached:
            continue
        try:
            record = json.loads(cached)
            fetched_at = float(record.get('fetched_at'))
            normalized = _sanitize_realtime_prices({symbol: record}).get(symbol)
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if not normalized:
            continue
        quote = {
            'price': normalized[0],
            'change_p': normalized[1],
            'timestamp': _finite_number(record.get('timestamp')),
        }
        age = max(0.0, now_ts - fetched_at)
        if age <= _REALTIME_PRICE_FRESH_SECONDS:
            quote['source'] = 'realtime'
            fresh[symbol] = quote
        elif age <= _REALTIME_PRICE_STALE_SECONDS:
            quote['source'] = 'realtime_stale'
            stale[symbol] = quote

    # One-release compatibility bridge: older deployments stored one compact
    # aggregate cache. Use it only as last-known-good data while v2 warms up.
    missing = [symbol for symbol in symbols if symbol not in fresh and symbol not in stale]
    if missing:
        try:
            legacy = _sanitize_realtime_prices(json.loads(
                redis_client.get('realtime_prices') or '{}'
            ))
            for symbol in missing:
                if symbol in legacy:
                    stale[symbol] = {
                        'price': legacy[symbol][0],
                        'change_p': legacy[symbol][1],
                        'timestamp': None,
                        'source': 'realtime_stale',
                    }
        except Exception as exc:
            logging.warning('Legacy realtime price cache read error: %s', exc)
    return fresh, stale


def _write_realtime_price_cache(prices, fetched_at=None):
    """Persist validated quotes individually so partial refreshes cannot erase good data."""

    if not prices:
        return
    fetched_at = float(fetched_at if fetched_at is not None else time.time())
    try:
        pipeline = redis_client.pipeline()
        for symbol, pair in prices.items():
            normalized = _sanitize_realtime_prices({symbol: pair}).get(symbol)
            if not normalized:
                continue
            record = {
                'price': normalized[0],
                'change_p': normalized[1],
                'timestamp': _finite_number(pair.get('timestamp')) if isinstance(pair, dict) else None,
                'fetched_at': fetched_at,
            }
            pipeline.set(
                _realtime_price_cache_key(symbol),
                json.dumps(record),
                ex=_REALTIME_PRICE_STALE_SECONDS,
            )
        pipeline.execute()
    except Exception as exc:
        logging.warning('Realtime price cache write error: %s', exc)


def _fetch_realtime_prices_bulk(symbols):
    """Fetch small validated quote batches; a failed batch does not discard other batches."""

    fetched = {}
    url = f'{config.realtime_service_url}prices/bulk'
    for offset in range(0, len(symbols), _REALTIME_PRICE_BULK_CHUNK_SIZE):
        chunk = symbols[offset:offset + _REALTIME_PRICE_BULK_CHUNK_SIZE]
        last_error = None
        for attempt in range(2):
            try:
                response = requests.get(
                    url,
                    params={'symbols': ','.join(chunk)},
                    timeout=(3, 10),
                )
                if response.status_code != 200:
                    raise RuntimeError(f'HTTP {response.status_code}')
                payload = response.json()
                raw_prices = payload.get('prices', {}) if isinstance(payload, dict) else {}
                normalized = _sanitize_realtime_prices(raw_prices)
                for symbol, pair in normalized.items():
                    if symbol not in chunk:
                        continue
                    raw_pair = raw_prices.get(symbol, {})
                    fetched[symbol] = {
                        'price': pair[0],
                        'change_p': pair[1],
                        'timestamp': _finite_number(raw_pair.get('timestamp')) if isinstance(raw_pair, dict) else None,
                    }
                missing_count = len(set(chunk).difference(normalized))
                if missing_count:
                    logging.warning(
                        'Realtime price bulk response omitted %s of %s requested symbols',
                        missing_count,
                        len(chunk),
                    )
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                if attempt == 0:
                    time.sleep(0.15)
        if last_error is not None:
            logging.warning(
                'Realtime price bulk request failed for %s symbols: %s',
                len(chunk),
                last_error,
            )
            # A transport/JSON failure is service-wide in practice. Stop here
            # so an outage cannot multiply into one timeout per remaining chunk.
            break
    return fetched


def get_realtime_prices_cached(symbols):
    """Return requested quotes with fresh-cache, bulk-fetch, and stale-cache resilience."""

    symbols = sorted({
        str(symbol).strip().upper()
        for symbol in (symbols or [])
        if _REALTIME_PRICE_SYMBOL_RE.fullmatch(str(symbol).strip().upper())
    })
    if not symbols:
        return {}

    fresh, stale = _read_realtime_price_cache(symbols)
    missing = [symbol for symbol in symbols if symbol not in fresh]
    if not missing or not getattr(config, 'realtime_service_url', ''):
        result = dict(stale)
        result.update(fresh)
        return result

    lock_digest = hashlib.sha256(','.join(missing).encode('utf-8')).hexdigest()[:20]
    lock_key = f'realtime_prices:v2:refresh:{lock_digest}'
    lock_acquired = True
    try:
        lock_acquired = bool(redis_client.set(
            lock_key, '1', nx=True, ex=_REALTIME_PRICE_REFRESH_LOCK_SECONDS
        ))
    except Exception as exc:
        logging.warning('Realtime price refresh lock error: %s', exc)

    fetched = {}
    try:
        if lock_acquired:
            fetched = _fetch_realtime_prices_bulk(missing)
            _write_realtime_price_cache(fetched)
        else:
            # A matching request is already refreshing. Give it one brief chance
            # to populate the cache, then continue with last-known-good values.
            time.sleep(0.15)
            concurrent_fresh, concurrent_stale = _read_realtime_price_cache(missing)
            fetched.update(concurrent_stale)
            fetched.update(concurrent_fresh)
    finally:
        if lock_acquired:
            try:
                redis_client.delete(lock_key)
            except Exception:
                pass

    result = dict(stale)
    result.update(fresh)
    if lock_acquired:
        result.update({
            symbol: dict(quote, source='realtime')
            for symbol, quote in fetched.items()
        })
    else:
        result.update(fetched)
    return result

#--------------------------------------------------------------------------------------------------------------------------------------------------------------------
# This API returns the securiy name based on the resourceID and symbol
#--------------------------------------------------------------------------------------------------------------------------------------------------------------------
def _exact_security_name(exchange, symbol):
    exchange = exchange.strip().upper()
    symbol = symbol.strip().upper()
    # Legacy keys may contain names obtained from unrelated fuzzy search hits.
    redis_key_name = f'security_name_exact_v2_{exchange}_{symbol}'
    name_redis = redis_client.get(redis_key_name)
    if name_redis is not None:
        return json.loads(name_redis)

    name = get_security_name_from_ticker(exchange, symbol)
    if name:
        redis_client.set(redis_key_name, json.dumps(name))
    return name


@app.route('/NameFromTicker/<string:resourceID>/<string:symbol>', methods=['GET'])
@check_for_token
def NameFromTicker(resourceID, symbol):
    exchange = config.exchange_mapping.get(resourceID)
    name = _exact_security_name(exchange, symbol) if exchange else None
    return jsonify({'name': name if name else ''})

# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
#  chartData4 selects the direction of the date range by counting the losing years vs winning years.  if losing years are greater than winning years, it selects short
#  for the direction of the date range otehrwise if its equal or greater winning years than losing years it assigns long to the date range in stats returned except:
#######################
#  special condition:
#######################
#  the only time the date range selects long no matter number of winning and losing years is when its calculating buy and hold stats for the security
#  buy and hold is determined when the days out is 367 days for leap years and 366 days for other years - buy and hold date range is typically
#  01/01 to 01/01 of the next year  
#  12/10/2023 - added cut_off_year to trim the oldest years when needed - this fixes the issue with PE3 on SPX where 1931 is a huge down and then there is no more
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
@app.route('/ChartData4/<string:resourceID>/<string:date>/<string:symbol>/<string:daysOut>/<string:yrs>',                    methods=['GET'])
@app.route('/ChartData4/<string:resourceID>/<string:date>/<string:symbol>/<string:daysOut>/<string:yrs>/<int:cut_off_year>', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_chartData4[0])
@limiter.limit(config.rate_limit_chartData4[1])
@limiter.limit(config.rate_limit_chartData4[2])
@limiter.limit(config.rate_limit_chartData4[3])
def getChartData4(resourceID, date, symbol, daysOut, yrs, cut_off_year=0):

    print('symbol, yrs =', symbol, yrs)

    # Validate date format (must be YYYY-MM-DD)
    try:
        datetime.datetime.strptime(date, '%Y-%m-%d')
    except (ValueError, TypeError):
        return jsonify({'ChartData4': [], 'stats': {}, 'error': 'invalid date format'}), 400

    request_today = _market_today()
    todayDate = request_today.strftime('%Y-%m-%d')
    today_year = request_today.year
    public_hundred_year_pattern = is_hundred_year_chart_request(
        resourceID,
        date,
        symbol,
        daysOut,
        yrs,
        cut_off_year,
        today=request_today,
    )

    # Tier enforcement (audit G1/G2/G4) - must run BEFORE the redis cache key + the
    # exchange_mapping lookup below. Re-derive scope from config (not the token) so a
    # stale token can't widen access; admins/service account bypass.
    _ctoken = request.args.get("token")
    try:
        _claims = jwt.decode(_ctoken, app.config['SECRET_KEY'], algorithms=['HS256'],
                             audience='tw2-appserver', issuer='tw2-web')
    except Exception:
        return jsonify({'ChartData4': [], 'stats': {}, 'error': 'invalid token'}), 401
    if resourceID not in config.exchange_mapping:   # was a KeyError/500 at exchange_mapping[]
        return jsonify({'ChartData4': [], 'stats': {}, 'error': 'invalid_resource_id'}), 400
    if not _claims.get('is_admin'):
        _ulevel = str(_claims.get('user_level', '1'))
        # Signed share link from a published Date Range Report: any signed-in reader may
        # open that ONE exact view (and its Buy & Hold baseline), on any plan. The
        # signature covers market, symbol, date, days and years (shared_pattern_link.py),
        # so every other view in the market still follows the plan gates below.
        _share_analytics = _analytics()
        shared_report_pattern = shared_chart_request_allowed(
            config.APPSERVER_JWT_SECRET, request.args, resourceID, symbol, date,
            daysOut, yrs, cut_off_year, today_year=today_year,
            analytics_year=_share_analytics.year,
            accept_unversioned=(
                _share_analytics.release_id == _resolve_analytics(None).release_id
            ),
        )
        public_exact_view = public_hundred_year_pattern or shared_report_pattern
        if (
            str(resourceID) not in config.level_access_hierarchy.get(_ulevel, ['0'])
            and not public_exact_view
        ):
            return jsonify({'ChartData4': [], 'stats': {}, 'error': 'market_not_in_plan'}), 403
        # The public exceptions are exact, server-validated views only (the SPX
        # 100-Year signature view, or a signed report link). Their defining date and
        # years must not be rewritten by a lower tier's general date/year clamps.
        # Every near miss follows the normal path.
        if not public_exact_view:
            # Date-lock: free-registered markets are start-date-locked to today for this tier
            # ('any start date' is the paid upgrade); mirrors the React level-1 lock.
            # It still allows every date today's opportunity table shows (Sat/Sun/Mon on a
            # weekend, the holiday window), or a weekend row click draws nothing (TW-BUG-0038).
            if _is_date_locked(_ulevel, resourceID):
                date = locked_chart_start_date(date, _analytics_lock_today())
            # Years cap: clamp the chart lookback to the tier max (same cap as the opp table),
            # before the redis cache key below is built from `yrs`.
            yrs = _clamp_yrs(yrs, _years_cap(_ulevel, False))

    start_date_year = int(date[:4])

    # Handle case where start date is dragged to future year. "This year" is the analytics
    # release year (the clock year for the current-year release, so unchanged there).
    analytics_year = _analytics().logic_year
    exact_window = request.args.get('exact_window') == '1'
    if start_date_year > analytics_year and not exact_window:
        date = f'{analytics_year}-{date[5:]}'

    currentYear = datetime.datetime.strptime(date, '%Y-%m-%d').year

    # January 1st edge case - force to January 2nd
    if date.endswith('-01-01') and not exact_window:
        year = date[:4]
        date = f'{year}-01-02'

    # Frozen release limit (owner rule 2026-12-07): an entry date after the release's last
    # valid date has an unhappened most-recent sample. Runs after the tier date-lock, so a
    # locked user whose "today" maps past the limit gets this error, never another date.
    # Applies to consecutive and PE (pe0-pe3) requests alike. Before the cache key: never cached.
    if _analytics_date_past_limit(date):
        return _date_not_available_response({'ChartData4': [], 'stats': {}}, date)

    # Echo the canonical inputs actually used for this computation. The client
    # must not treat a silently tier/date-normalized response as proof that the
    # originally requested Tara setup loaded.
    _effective_pe = 'cons'
    _effective_years = None
    _yrs_text = str(yrs)
    if _yrs_text.isdigit():
        _effective_years = int(_yrs_text)
    elif '-' in _yrs_text:
        _pe_text, _year_text = _yrs_text.split('-', 1)
        if _pe_text in ('pe0', 'pe1', 'pe2', 'pe3') and _year_text.isdigit():
            _effective_pe = _pe_text
            _effective_years = int(_year_text)
    # Comparison reports keep one strategy direction across every symbol so
    # the report never compares (for example) a long MSFT hold with an
    # automatically flipped short NVDA pattern. Normal Wave Viewer calls omit
    # this query parameter and retain the legacy automatic direction exactly.
    _comparison_direction = str(request.args.get('comparison_direction', '')).lower()
    if _comparison_direction not in ('long', 'short'):
        _comparison_direction = ''

    # Analysis reports compare completed historical windows only. This optional
    # mode trims the already-calculated ChartData4 rows before the existing
    # statistics block runs; normal Wave Viewer requests omit it and are
    # unchanged. Clamp it to the entitlement-adjusted years value above.
    try:
        _report_completed_years = int(request.args.get('report_completed_years', 0))
    except (TypeError, ValueError):
        _report_completed_years = 0
    if _report_completed_years < 1 or _effective_years is None:
        _report_completed_years = 0
    else:
        _report_completed_years = min(_report_completed_years, _effective_years)

    # Study mode (TW-TASK-0038): keep only the completed rows whose entry year is
    # listed, then run the unchanged statistics block on them. Normal Wave Viewer
    # calls omit the parameter and keep the legacy behavior and cache key.
    _entry_years = None
    _entry_years_text = str(request.args.get('entry_years', '') or '').strip()
    if _entry_years_text:
        _entry_years_parts = _entry_years_text.split(',')
        if (len(_entry_years_parts) > 200
                or not all(part.isdigit() and len(part) == 4 for part in _entry_years_parts)):
            return jsonify({'ChartData4': [], 'stats': {}, 'error': 'invalid entry_years'}), 400
        _entry_years = sorted(set(int(part) for part in _entry_years_parts))

    _effective_request = {
        'market': str(resourceID),
        'symbol': str(symbol).upper(),
        'entry_date': date,
        'days_out': int(daysOut) + 1,
        'years': _effective_years,
        'pe_cycle': _effective_pe,
        'cut_off_year': int(cut_off_year or 0),
    }
    if _comparison_direction:
        _effective_request['comparison_direction'] = _comparison_direction
    if _report_completed_years:
        _effective_request['report_completed_years'] = _report_completed_years
    if _entry_years is not None:
        _effective_request['entry_years'] = _entry_years

    # ----------------------------------------------
    # Redis cache key
    # ----------------------------------------------
    redis_key_chartdata = f'chartdata_v5_{resourceID}_{symbol}_{date}_{daysOut}_{yrs}_{cut_off_year}'
    if _comparison_direction:
        redis_key_chartdata += f'_comparison_{_comparison_direction}'
    if _report_completed_years:
        redis_key_chartdata += f'_report_completed_{_report_completed_years}'
    if _entry_years is not None:
        redis_key_chartdata += '_entry_years_' + '.'.join(str(year) for year in _entry_years)
    # Opt-in report mode (TW-TASK-0030): also return the DATE of each year's high and
    # low - the same extremes the MFE/MAE percentages below are measured from. Normal
    # Wave Viewer calls omit the parameter and keep the legacy row shape and cache key.
    _excursion_dates = request.args.get('excursion_dates') == '1'
    if _excursion_dates:
        redis_key_chartdata += '_excursion_dates'
    redis_key_chartdata = _analytics_key(redis_key_chartdata)

    # Activity logging
    token = request.args.get("token")
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, resourceID, wp_userid, ipv4, country_code, zip, redis_key_chartdata)

    # Check cache before stockscore to avoid unnecessary HTTP request on cache hits
    chartdata_redis = _singleflight_cache_values([redis_key_chartdata])[0]
    if chartdata_redis is not None:
        chartData = json.loads(chartdata_redis)
        if isinstance(chartData, dict):
            chartData = dict(chartData)
            chartData['request'] = _effective_request
        return jsonify(chartData)

    lscore, sscore, lscore1, sscore1, trend_score_available = stockscore_with_availability(
        resourceID, symbol, date
    )

    # ----------------------------------------------
    # Load symbol data
    # ----------------------------------------------
    exchange = config.exchange_mapping[resourceID]

    # Release prices: live (download/refresh as before) or the frozen snapshot, read-only.
    result = _load_dataset_prices(symbol, exchange)

    if isinstance(result, str) and 'Not Traded' in result:
        return jsonify({'ChartData4': [], 'stats': {}, 'request': _effective_request})
    else:
        df = result

    num_years_in_data = num_years_in_df(df)
    if num_years_in_data < config.min_required_years:
        return jsonify({
            'ChartData4': 'Not Enough Data',
            'stats': {},
            'request': _effective_request,
        })

    # ----------------------------------------------
    # Parse yrs parameter
    # Format options:
    #   "22"      -> 22 consecutive years
    #   "pe2:10"  -> 10 most recent pe2 years
    #   "pe2"     -> all pe2 years (legacy support)
    # ----------------------------------------------
    pe_filter = None
    max_filtered_years = None
    custom_years = False

    if yrs.isdigit():
        # Simple consecutive years
        years = int(yrs)
    elif '-' in yrs:
        # New format: pe#:## (e.g., pe2:10)
        custom_years = True
        parts = yrs.split('-')
        pe_filter = parts[0]                  # "pe0", "pe1", "pe2", or "pe3"
        max_filtered_years = int(parts[1])    # number of pe years desired
        
        # Set years to span entire dataset so we can find enough pe matches
        y1 = int(df.iloc[0]['date'][:4])
        y2 = int(df.iloc[-1]['date'][:4])
        years = y2 - y1
    else:
        # Legacy format: just "pe2" with no limit
        custom_years = True
        pe_filter = yrs
        max_filtered_years = None  # No limit - return all matching years
        
        y1 = int(df.iloc[0]['date'][:4])
        y2 = int(df.iloc[-1]['date'][:4])
        years = y2 - y1

    # ----------------------------------------------
    # Determine trade status (active/past)
    # ----------------------------------------------
    daysout = int(daysOut)
    dates_list = list(df['date'])
    dates_set = set(dates_list)  # O(1) membership for the per-year date-snap loops below
    first_date_in_csv = dates_list[0]
    last_date_in_csv = df.iloc[-1]['date']

    trade_active = False
    trade_past = False
    active_trade_begin_last_year = False

    if date <= df.iloc[-1]['date']:
        d_end = inc_date_day(date, daysout)
        if last_date_in_csv >= d_end:
            trade_past = True
        else:
            trade_active = True
    else:
        # Check if last year's trade began but didn't end yet
        last_year = int(date[:4]) - 1
        last_year_start_date = str(last_year) + date[4:]
        last_year_end_date = inc_date_day(last_year_start_date, daysout)
        if last_year_end_date > last_date_in_csv:
            trade_active = True
            active_trade_begin_last_year = True

    endNum = 0  # Don't add this year's data by default
    if trade_past or (trade_active and active_trade_begin_last_year == False):
        endNum = -1  # Include current year in the loop

    # ----------------------------------------------
    # Main loop - collect trade data for each year
    # Collect ALL matching years first, then trim to most recent N
    # ----------------------------------------------
    chartData = []
    pctArray = []
    pctArray_low = []
    pctArray_high = []
    completed_flags = []

    for y in range(years, endNum, -1):
        d_start_0 = inc_date_year(date, -y)
        # A requested lookback can exceed a symbol's history. Snapping a date
        # from before listing to its first quote invents duplicate observations.
        # Exception (2026-12-04): a start at most 4 calendar days before the first
        # quote snaps forward like any weekend/holiday start does in later years
        # (SPX data begins Tue 1928-01-03; a Jan 1 window used to drop 1928). Years
        # are a year apart, so at most one year can snap to the first quote.
        if d_start_0 > last_date_in_csv or (
                d_start_0 < first_date_in_csv
                and (datetime.date.fromisoformat(str(first_date_in_csv)[:10])
                     - datetime.date.fromisoformat(d_start_0[:10])).days > 4):
            continue
        year_int = int(d_start_0[:4])
        # Frozen release (2026-12-07): the analytics engine built that release's tables with
        # the prior year's still-open window counted as a sample at the price cutoff (KO
        # 2027-07-15 301d: table avg 11.16 / median 12.06 = 2022..2026 with 2026 at the
        # 2026-12-03 close). The snapshot never updates, so the chart counts it the same way
        # and marks the row `truncated_at_cutoff`. Live releases keep excluding it.
        truncated_at_cutoff = bool(
            active_trade_begin_last_year and y == 1 and _analytics_dataset().frozen
        )
        incomplete_observation = bool(
            (trade_active and y == 0)
            or (active_trade_begin_last_year and y == 1 and not truncated_at_cutoff)
        )

        # Apply cut_off_year filter
        if cut_off_year != 0 and year_int < cut_off_year:
            continue

        # Apply custom PE filter (but don't limit count yet - we'll trim after)
        if custom_years:
            if not custom_year_filter(year_int, pe_filter, '', ''):
                continue

        # Calculate last trading day of the year (handle weekends)
        last_trading_date = d_start_0[:4] + '-12-31'
        day_of_week = datetime.datetime.strptime(last_trading_date, '%Y-%m-%d').weekday()
        if day_of_week == 5:
            last_trading_date = inc_date_day(last_trading_date, -1)
        elif day_of_week == 6:
            last_trading_date = inc_date_day(last_trading_date, -2)

        # Find actual start date (d0) in the data
        d0 = d_start_0
        while d0 not in dates_set:
            d0 = inc_date_day(d0, 1)
            if d0 > last_date_in_csv:  # backstop: never spin past the end of the data
                d0 = last_date_in_csv
                break

        # Calculate end date
        d_start_1 = inc_date_day(d_start_0, daysout)

        # Handle leap year alignment
        ytest = int(d_start_1[:4])
        if calendar.isleap(ytest):
            ldate = d_start_1[:4] + '-02-29'
            if ldate >= d_start_0 and ldate <= d_start_1:
                d_start_1 = inc_date_day(d_start_1, 1)

        # Find actual end date (d1) in the data
        if (trade_active and y == 0) or (active_trade_begin_last_year and y == 1):
            d1 = df.iloc[-1]['date']
        else:
            if d_start_1[5:] == '12-31':
                d1 = last_trading_date
                while d1 not in dates_set:
                    d1 = inc_date_day(d1, -1)
                    if d1 < first_date_in_csv:  # backstop: never spin past the start of the data
                        d1 = first_date_in_csv
                        break
            else:
                d1 = d_start_1
                while d1 not in dates_set:
                    d1 = inc_date_day(d1, 1)
                    if d1 > last_date_in_csv:  # backstop: never spin past the end of the data
                        d1 = last_date_in_csv
                        break

        # Get price data
        df0 = df[df['date'] == d0]
        df1 = df[df['date'] == d1]

        c0 = df0['close'].iloc[0]
        c1 = df1['close'].iloc[0]

        i0 = df0.index.tolist()[0]
        i1 = df1.index.tolist()[0]

        # Calculate MFE/MAE (high/low during trade)
        high_date = d0
        low_date = d0
        if i1 <= i0:
            high = c0
            low = c0
        else:
            trade_slice = df[i0 + 1:i1 + 1]
            high = max(c0, trade_slice['high'].max())
            low = min(c0, trade_slice['low'].min())
            if _excursion_dates:
                # Date of the SAME extreme used above; the entry day when no later
                # session exceeded the entry close. First occurrence on a tie.
                try:
                    if high > c0:
                        high_date = str(trade_slice.loc[trade_slice['high'].idxmax(), 'date'])
                    if low < c0:
                        low_date = str(trade_slice.loc[trade_slice['low'].idxmin(), 'date'])
                except (KeyError, TypeError, ValueError):
                    high_date = None
                    low_date = None

        # Calculate percentages. The displayed per-year values stay at two decimals;
        # the statistics arrays keep full precision so mean, sample stdev and both
        # Sharpe ratios match the opportunity table (rounding each year first moved
        # KO 2027-07-15/22d/5y from 0.79 to 0.80).
        ph = round(100 * (high - c0) / c0, 2)
        pl = round(100 * (low - c0) / c0, 2)
        p = long_return_pct(c0, c1)
        p_full = 100 * (c1 - c0) / c0
        p_low = 100 * (low - c0) / c0
        p_high = 100 * (high - c0) / c0
        # Frozen release: Sharpe2 / avg_profit2 use the engine's excursion window (see
        # ENGINE_EXCURSION_MIN_OFFSET). The displayed per-year MFE/MAE (ph/pl) is unchanged.
        if _analytics_dataset().frozen and daysout >= ENGINE_EXCURSION_MIN_OFFSET:
            _ex_first, _ex_last = _engine_excursion_rows(dates_list, d_start_0, daysout)
            _ex_window = df.iloc[_ex_first:_ex_last + 1]
            p_high = 100 * (_ex_window['high'].max() - c0) / c0
            p_low = 100 * (_ex_window['low'].min() - c0) / c0

        pctArray.append(p_full)
        pctArray_low.append(p_low)
        pctArray_high.append(p_high)

        yearDict = {
            'year': currentYear - y,
            'pct': str(p) + ',' + str(ph) + ',' + str(pl),
            'price': str(c0) + ',' + str(c1),
            'completed': not incomplete_observation,
        }
        if truncated_at_cutoff:
            yearDict['truncated_at_cutoff'] = _analytics_dataset().price_cutoff
        if _excursion_dates:
            yearDict['entry_trade_date'] = d0
            yearDict['exit_trade_date'] = d1
            yearDict['high_date'] = high_date
            yearDict['low_date'] = low_date
            # Calendar day number of each extreme inside this year's window, counting the
            # window's own start date (d_start_0) as day 1 - the same convention as the
            # inclusive display day count. Computed here so no client derives it.
            _window_start = datetime.datetime.strptime(d_start_0, '%Y-%m-%d')
            for _field, _value in (('high_day', high_date), ('low_day', low_date)):
                try:
                    yearDict[_field] = (
                        datetime.datetime.strptime(_value, '%Y-%m-%d') - _window_start
                    ).days + 1
                except (TypeError, ValueError):
                    yearDict[_field] = None
        chartData.append(yearDict)
        completed_flags.append(not incomplete_observation)

    # ----------------------------------------------
    # IMPORTANT: Trim to most recent N years for custom PE filters
    # The loop processes oldest to newest, so chartData is in chronological order
    # We want the LAST (most recent) max_filtered_years entries
    # ----------------------------------------------
    if _entry_years is not None:
        _entry_year_set = set(_entry_years)
        completed_indices = [
            index for index, is_completed in enumerate(completed_flags)
            if is_completed and chartData[index]['year'] in _entry_year_set
        ]
        chartData = [chartData[index] for index in completed_indices]
        pctArray = [pctArray[index] for index in completed_indices]
        pctArray_low = [pctArray_low[index] for index in completed_indices]
        pctArray_high = [pctArray_high[index] for index in completed_indices]
        completed_flags = [True] * len(completed_indices)
    elif _report_completed_years:
        completed_indices = [
            index for index, is_completed in enumerate(completed_flags) if is_completed
        ][-_report_completed_years:]
        chartData = [chartData[index] for index in completed_indices]
        pctArray = [pctArray[index] for index in completed_indices]
        pctArray_low = [pctArray_low[index] for index in completed_indices]
        pctArray_high = [pctArray_high[index] for index in completed_indices]
        completed_flags = [True] * len(completed_indices)
    else:
        if custom_years and max_filtered_years is not None:
            completed_indices = [
                index for index, is_completed in enumerate(completed_flags) if is_completed
            ]
            keep_indices = set(completed_indices[-max_filtered_years:])
            keep_indices.update(
                index for index, is_completed in enumerate(completed_flags) if not is_completed
            )
            ordered_keep = sorted(keep_indices)
            chartData = [chartData[index] for index in ordered_keep]
            pctArray = [pctArray[index] for index in ordered_keep]
            pctArray_low = [pctArray_low[index] for index in ordered_keep]
            pctArray_high = [pctArray_high[index] for index in ordered_keep]
            completed_flags = [completed_flags[index] for index in ordered_keep]

        # Keep the active partial bar visible while excluding it from every
        # completed-history statistic and comparison.
        pctArray = [
            value for index, value in enumerate(pctArray) if completed_flags[index]
        ]
        pctArray_low = [
            value for index, value in enumerate(pctArray_low) if completed_flags[index]
        ]
        pctArray_high = [
            value for index, value in enumerate(pctArray_high) if completed_flags[index]
        ]
    # ----------------------------------------------
    # Add current year placeholder if applicable
    # ----------------------------------------------
    current_year_filter_valid = True
    if custom_years:
        current_year_filter_valid = custom_year_filter(currentYear, pe_filter, '', '')

    if (
        not _report_completed_years
        and _entry_years is None
        and current_year_filter_valid
        and len(chartData) > 0
        and currentYear > chartData[-1]['year']
    ):
        yearDict = {'year': currentYear, 'pct': '0,0,0', 'price': '0,0', 'completed': False}
        chartData.append(yearDict)

    # ----------------------------------------------
    # Calculate statistics
    # ----------------------------------------------
    if len(pctArray) == 0:
        return jsonify({
            'ChartData4': chartData,
            'stats': {},
            'request': _effective_request,
        })

    pos = sum(x >= 0 for x in pctArray)
    neg = sum(x < 0 for x in pctArray)
    longOrShort = 'long' if pos >= neg else 'short'

    # Buy & hold is always long (start date == end date, one year apart)
    if len(d_start_0) > 5 and len(d_start_1) > 5:
        if d_start_0[5:] == d_start_1[5:]:
            longOrShort = 'long'

    # Report-only override. This is deliberately applied after the Buy & Hold
    # convention and is unreachable from existing Wave Viewer requests.
    if _comparison_direction:
        longOrShort = _comparison_direction

    if longOrShort == 'short':
        # Swap pos/neg counts
        pos, neg = neg, pos
        
        pctArray_winners = [-1 * x for x in pctArray if x < 0]
        pctArray_losers = [x for x in pctArray if x >= 0]
        pctArray = [-1 * x for x in pctArray]

        avgProfit = statistics.mean(pctArray)
        avgProfitW = 0 if len(pctArray_winners) == 0 else round(statistics.mean(pctArray_winners), 2)
        avgLossL = 0 if len(pctArray_losers) == 0 else -1 * round(statistics.mean(pctArray_losers), 2)

        pctArray_low = [-1 * x for x in pctArray_low]
        avgProfit2 = statistics.mean(pctArray_low)
        profit_stdev2 = statistics.stdev(pctArray_low) if len(pctArray_low) > 1 else 0
    else:
        pctArray_winners = [x for x in pctArray if x >= 0]
        pctArray_losers = [x for x in pctArray if x < 0]
        
        avgProfit = statistics.mean(pctArray)
        avgProfitW = 0 if len(pctArray_winners) == 0 else statistics.mean(pctArray_winners)
        avgLossL = 0 if len(pctArray_losers) == 0 else statistics.mean(pctArray_losers)

        avgProfit2 = statistics.mean(pctArray_high)
        profit_stdev2 = statistics.stdev(pctArray_high) if len(pctArray_high) > 1 else 0

    # Cumulative return
    pos = len(pctArray_winners)
    neg = len(pctArray_losers)
    tmp = 1
    for i in range(len(pctArray)):
        tmp *= (1 + pctArray[i] / 100)
    cumulativeReturn = (tmp - 1) * 100

    # Annualized return
    annualizedReturn = round(((tmp ** (1 / len(pctArray))) - 1) * 100, 2) if tmp >= 0 else None

    # Median and standard deviation
    medianProfit = statistics.median(pctArray)
    profit_stdev = statistics.stdev(pctArray) if len(pctArray) > 1 else 0

    # Sharpe ratios. The rate is the analytics release's own rate (analytics_datasets.py:
    # 2026 live = config.free_return, 2027 = its manifest free_rate) so the chart matches
    # the opportunity table that release was built with. A caller that omits analytics_year
    # (gateway, MCP, generators) keeps the entry-year rule it had: the rate of the release
    # registered for the chart's entry year, else the resolved release's rate.
    _rate_analytics = _analytics()
    _rate_release = None if _rate_analytics.explicit else _analytics_registry().get(currentYear)
    risk_free_rate = (_rate_release or _rate_analytics.dataset).risk_free
    if profit_stdev > 0:
        sharpe_ratio = (avgProfit - risk_free_rate * (daysout / 365)) / profit_stdev
    else:
        sharpe_ratio = 0

    if profit_stdev2 > 0:
        sharpe_ratio2 = (avgProfit2 - risk_free_rate * (daysout / 365)) / profit_stdev2
    else:
        sharpe_ratio2 = 0

    formatted_cumulative_return = str(round(cumulativeReturn, 2)) + '%'

    # Additional market data
    high_52w = (df['high'] * df['adj_factor']).tail(252).max()
    low_52w = (df['low'] * df['adj_factor']).tail(252).min()
    avg_volume_20d = df['volume'].tail(20).mean()
    return_1m = (df['close'] * df['adj_factor']).iloc[-1] / (df['close'] * df['adj_factor']).iloc[-21] - 1
    sma_50 = (df['close'] * df['adj_factor']).tail(50).mean()
    sma_200 = (df['close'] * df['adj_factor']).tail(200).mean()

    detailDict = {
        'Trade Dir': longOrShort,
        'Num Winners': str(pos),
        'Num Losers': str(neg),
        'Percent Profitable': str(round(100 * pos / len(pctArray), 2)) + '%',
        'Avg Profit - All': str(round(avgProfit, 2)) + '%',
        'Avg Profit': str(round(avgProfitW, 2)) + '%',
        'Avg Loss': str(round(avgLossL, 2)) + '%',
        'Median Profit': str(round(medianProfit, 2)) + '%',
        'Annualized Return': str(annualizedReturn) + '%' if annualizedReturn is not None else None,
        'Cumulative Return': formatted_cumulative_return,
        'Std Dev': str(round(profit_stdev, 2)) + '%',
        'Sharpe Ratio': str(round(sharpe_ratio, 2)),
        'Sharpe Ratio2': str(round(sharpe_ratio2, 2)),
        'Avg Profit2': str(round(avgProfit2, 2)) + '%',
        'Trend Long': lscore,
        'Trend Short': sscore,
        'Trend Long1': lscore1,
        'Trend Short1': sscore1,
        'last_trade_date': df['date'].iloc[-1],
        'Risk Free Rate': risk_free_rate,
        '52W High': high_52w,
        '52W Low': low_52w,
        'Avg Volume 20d': avg_volume_20d,
        '1M Return': str(round(return_1m * 100, 2)) + '%',
        'SMA 50': sma_50,
        'SMA 200': sma_200,
        'Trend Score Available': trend_score_available,
    }

    # Add earnings data if available (from EDGAR per-ticker JSON files)
    earnings = get_earnings_dates(symbol)
    if earnings:
        detailDict.update(earnings)

    combineDict = {
        'ChartData4': chartData,
        'stats': detailDict,
        'request': _effective_request,
    }

    redis_client.set(redis_key_chartdata, json.dumps(combineDict))
    redis_client.expire(redis_key_chartdata, config.chart_data_expire_time)

    return jsonify(combineDict)

# --------------------------------------------------------------------------------------------------------------------------------------------------------------------


# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
#  Named periods (TW-TASK-0043): a rule-based window per year (named_periods.py), e.g. the Santa
#  Claus Rally = the last 5 trading days of December + the first 2 of January. Each year's
#  (entry, exit) trading days come from the symbol's own CSV dates (projected US exchange
#  calendar after the last CSV date). Same token, tier market clamp, date-lock, years cap,
#  analytics_year release, frozen-release limit and dataset loading as getChartData4; the
#  per-year values and the stats block are ChartData4's formulas (named_periods.window_metrics /
#  period_stats). Sharpe's time factor is the mean calendar length of the completed windows.
#  getChartData4 itself is unchanged.
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
@app.route('/NamedPeriod/<string:resourceID>/<string:period_id>/<string:symbol>/<string:yrs>', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_chartData4[0])
@limiter.limit(config.rate_limit_chartData4[1])
@limiter.limit(config.rate_limit_chartData4[2])
@limiter.limit(config.rate_limit_chartData4[3])
def getNamedPeriod(resourceID, period_id, symbol, yrs):
    empty = {'NamedPeriod': [], 'stats': {}}
    spec = named_periods.get_period(period_id)
    if spec is None:
        return jsonify({**empty, 'error': 'unknown_period'}), 404
    if not _REALTIME_PRICE_SYMBOL_RE.fullmatch(str(symbol).strip().upper()):
        return jsonify({**empty, 'error': 'invalid_symbol'}), 400

    request_today = _market_today()

    # Tier enforcement - same order and sources as getChartData4 (config, not the token's scope).
    # No public exact-view exceptions here: the 100-Year view and signed report links are
    # ChartData4-only.
    _ctoken = request.args.get("token")
    try:
        _claims = jwt.decode(_ctoken, app.config['SECRET_KEY'], algorithms=['HS256'],
                             audience='tw2-appserver', issuer='tw2-web')
    except Exception:
        return jsonify({**empty, 'error': 'invalid token'}), 401
    if resourceID not in config.exchange_mapping:
        return jsonify({**empty, 'error': 'invalid_resource_id'}), 400

    # The gates that depend on an entry date use the period's current-or-next entry. They run
    # before any price IO, so the projected exchange calendar decides it here.
    _gate_calendar = named_periods.projected_trading_days(
        request_today - datetime.timedelta(days=800), request_today + datetime.timedelta(days=800))
    _gate_occurrence = named_periods.occurrence_status(spec, request_today, _gate_calendar)
    if _gate_occurrence is None:
        return jsonify({**empty, 'error': 'unknown_period'}), 404
    gate_entry = _gate_occurrence['entry']

    if not _claims.get('is_admin'):
        _ulevel = str(_claims.get('user_level', '1'))
        if str(resourceID) not in config.level_access_hierarchy.get(_ulevel, ['0']):
            return jsonify({**empty, 'error': 'market_not_in_plan'}), 403
        # Date-lock: ChartData4 rewrites a locked user's start date to today's window. A named
        # period's dates are fixed by its rule, so a rewrite cannot apply: the request is
        # allowed only when the lock would keep the period's own entry date unchanged.
        if _is_date_locked(_ulevel, resourceID):
            if locked_chart_start_date(gate_entry, _analytics_lock_today()) != gate_entry:
                return jsonify({**empty, 'error': 'date_locked'}), 403
        # Years cap (same as ChartData4). Stricter for the legacy no-count PE form ("pe2" =
        # every PE year), which _clamp_yrs leaves uncapped: it becomes "pe2-<cap>".
        _cap = _years_cap(_ulevel, False)
        yrs = _clamp_yrs(yrs, _cap)
        if _cap is not None and str(yrs) in ('pe0', 'pe1', 'pe2', 'pe3'):
            yrs = f'{yrs}-{_cap}'

    try:
        years_mode, years_count, pe_filter = named_periods.parse_years(yrs)
    except ValueError:
        return jsonify({**empty, 'error': 'invalid years'}), 400

    # Frozen release limit: an entry after the release's last valid date has no sample yet.
    if _analytics_date_past_limit(gate_entry):
        return _date_not_available_response(empty, gate_entry)

    _comparison_direction = str(request.args.get('comparison_direction', '')).lower()
    if _comparison_direction not in ('long', 'short'):
        _comparison_direction = ''

    # Optional lead-in condition (phase 4): keep only the seasons whose lead-in (the last
    # close of the month before the base date's month -> the base close) rose ('up') or
    # fell ('down'). Absent = every season, exactly as before.
    _lead_in = str(request.args.get('lead_in', '') or '').strip().lower()
    if _lead_in and _lead_in not in named_periods.LEAD_IN_CHOICES:
        return jsonify({**empty, 'error': 'invalid lead_in'}), 400
    # Optional condition month (1-12). Absent or equal to the period's own lead-in month =
    # the default lead-in. Another month = that whole calendar month before the period.
    _lead_month_raw = str(request.args.get('lead_month', '') or '').strip()
    _lead_month = None
    if _lead_month_raw:
        if not _lead_month_raw.isdigit() or not 1 <= int(_lead_month_raw) <= 12:
            return jsonify({**empty, 'error': 'invalid lead_month'}), 400
        if not _lead_in:
            return jsonify({**empty, 'error': 'lead_month needs lead_in'}), 400
        _lead_month = int(_lead_month_raw)
        if _lead_month == named_periods.lead_in_month(spec):
            _lead_month = None

    _resolution = _analytics()
    _effective_request = {
        'market': str(resourceID),
        'symbol': str(symbol).upper(),
        'period_id': spec['id'],
        'years': years_count,
        'pe_cycle': pe_filter or 'cons',
        'entry_price': spec['entry_price'],
        'analytics_year': _resolution.year,
        'release_id': _resolution.release_id,
    }
    if _comparison_direction:
        _effective_request['comparison_direction'] = _comparison_direction
    if _lead_in:
        _effective_request['lead_in'] = _lead_in
    if _lead_month:
        _effective_request['lead_month'] = _lead_month

    # v3: rows carry the lead-in fields (phase 4).
    redis_key = (f'namedperiod_v3_{resourceID}_{symbol}_{spec["id"]}_{yrs}_'
                 f'{request_today.isoformat()}')
    if _comparison_direction:
        redis_key += f'_comparison_{_comparison_direction}'
    if _lead_in:
        redis_key += f'_leadin_{_lead_in}'
    if _lead_month:
        redis_key += f'_leadmonth_{_lead_month}'
    redis_key = _analytics_key(redis_key)

    token = request.args.get("token")
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, resourceID, wp_userid, ipv4, country_code, zip, redis_key)

    cached = _singleflight_cache_values([redis_key])[0]
    if cached is not None:
        payload = json.loads(cached)
        if isinstance(payload, dict):
            payload = dict(payload)
            payload['request'] = _effective_request
        return jsonify(payload)

    lscore, sscore, lscore1, sscore1, trend_score_available = stockscore_with_availability(
        resourceID, symbol, gate_entry
    )

    exchange = config.exchange_mapping[resourceID]
    result = _load_dataset_prices(symbol, exchange)
    if isinstance(result, str) and 'Not Traded' in result:
        return jsonify({**empty, 'request': _effective_request})
    df = result
    if not isinstance(df, pd.DataFrame) or df.empty or 'date' not in df.columns:
        return jsonify({**empty, 'request': _effective_request})
    if num_years_in_df(df) < config.min_required_years:
        return jsonify({'NamedPeriod': 'Not Enough Data', 'stats': {}, 'request': _effective_request})

    dates_list = [str(value)[:10] for value in df['date']]
    closes = df['close'].tolist()
    highs = df['high'].tolist()
    lows = df['low'].tolist()
    first_date_in_csv = dates_list[0]
    last_date_in_csv = dates_list[-1]
    row_of = {value: index for index, value in enumerate(dates_list)}
    _through = max(datetime.date.fromisoformat(last_date_in_csv), request_today)
    trading_calendar = named_periods.extend_calendar(
        dates_list, _through + datetime.timedelta(days=800))
    occurrence = named_periods.occurrence_status(spec, request_today, trading_calendar)

    def _trading_days(entry, exit_):
        return (bisect.bisect_right(trading_calendar, exit_)
                - bisect.bisect_left(trading_calendar, entry))

    prior_close = spec['entry_price'] == 'prior_close'

    # Per-year windows, oldest first.
    records = []
    for entry_year in range(int(first_date_in_csv[:4]) - 1, int(last_date_in_csv[:4]) + 1):
        window = named_periods.resolve_window(spec, entry_year, trading_calendar)
        if window is None:
            continue
        entry, period_exit = window
        if entry < first_date_in_csv or entry > last_date_in_csv:
            continue
        if years_mode == 'pe' and not custom_year_filter(entry_year, pe_filter, '', ''):
            continue
        completed = period_exit <= last_date_in_csv
        d1 = period_exit if completed else last_date_in_csv
        i0, i1 = row_of[entry], row_of[d1]
        # Base row: the entry close (ChartData4), or the prior trading day's close (Hirsch).
        # Skip the year when the CSV has no prior trading day.
        ib = i0 if not prior_close else i0 - 1
        if ib < 0:
            continue
        metrics = named_periods.window_metrics(dates_list, closes, highs, lows, ib, i1)
        # Lead-in: the last close of the month before the base date's month -> the base
        # close (same close-to-close math as the season's own return).
        lead = named_periods.lead_in_window(dates_list, ib, _lead_month)
        lead_full = None
        if lead is not None:
            lead_full = 100 * (closes[lead[1]] - closes[lead[0]]) / closes[lead[0]]
        row = {
            'year': entry_year,
            'pct': str(metrics['p']) + ',' + str(metrics['ph']) + ',' + str(metrics['pl']),
            'price': str(metrics['c0']) + ',' + str(metrics['c1']),
            'completed': completed,
            'entry_trade_date': entry,
            'exit_trade_date': d1,
            'period_exit_date': period_exit,
            'trading_days': _trading_days(entry, period_exit),
            'high_date': metrics['high_date'],
            'low_date': metrics['low_date'],
            'base_date': dates_list[ib],
            'base_price': metrics['c0'],
            'lead_in_return': (long_return_pct(closes[lead[0]], closes[lead[1]])
                               if lead is not None else None),
            'lead_in_start': dates_list[lead[0]] if lead is not None else None,
            'lead_in_end': dates_list[lead[1]] if lead is not None else None,
        }
        records.append({'row': row, 'metrics': metrics, 'completed': completed,
                        'lead_in_full': lead_full,
                        'path': named_periods.trend_paths(closes, ib, i1),
                        'window': (dates_list[ib], period_exit)})

    # Keep the most recent N completed windows (all PE years for the legacy no-count form);
    # an in-progress window stays visible and is excluded from every statistic.
    completed_records = [record for record in records if record['completed']]
    if years_count is not None:
        completed_records = completed_records[-years_count:] if years_count else []
    keep = {id(record) for record in completed_records}
    records = [record for record in records if id(record) in keep or not record['completed']]
    condition = None
    if _lead_in:
        # Filter after the years selection: "N of the last M seasons". A flat lead-in
        # (exactly 0) matches neither 'up' nor 'down'. An in-progress season stays only when
        # its lead-in already matched; it is never counted.
        of_total = len(completed_records)
        records = [record for record in records
                   if named_periods.lead_in_matches(record['lead_in_full'], _lead_in)]
        completed_records = [record for record in records if record['completed']]
        _cond_month = _lead_month or named_periods.lead_in_month(spec)
        condition = {
            'lead_in': _lead_in,
            'month': _cond_month,
            'whole_month': bool(_lead_month),
            'month_name': named_periods.MONTH_NAMES[_cond_month - 1] if _cond_month else None,
            'matched': len(completed_records),
            'of_total': of_total,
        }
    chartData = [record['row'] for record in records]

    # Upcoming-season placeholder, as ChartData4 adds for the current year.
    if (
        occurrence is not None
        and occurrence['entry'] > last_date_in_csv
        and (years_mode != 'pe' or custom_year_filter(occurrence['year'], pe_filter, '', ''))
        and len(chartData) > 0
        and occurrence['year'] > chartData[-1]['year']
    ):
        chartData.append({
            'year': occurrence['year'], 'pct': '0,0,0', 'price': '0,0', 'completed': False,
            'entry_trade_date': occurrence['entry'], 'exit_trade_date': None,
            'period_exit_date': occurrence['exit'],
            'trading_days': _trading_days(occurrence['entry'], occurrence['exit']),
            'high_date': None, 'low_date': None, 'base_date': None, 'base_price': None,
        })

    completed_paths = [record['path'] for record in completed_records]
    average = named_periods.average_path(completed_paths)
    # 'prior_close': every path starts with day 0 at the prior close, then one value per
    # window trading day. 'entry_close': day 1 is the entry close. Values are 0..100, the
    # normal trend chart's scale (named_periods.trend_paths).
    trend = {
        'base': spec['entry_price'],
        'days': len(average),
        'average': [round(value, 4) for value in average],
        'years': {str(record['row']['year']): [round(value, 4) for value in record['path']]
                  for record in records},
    }
    period_info = {
        'id': spec['id'], 'name': spec['name'], 'source': spec['source'],
        'definition': spec['definition'], 'default_market': spec['market'],
        'default_symbol': spec['symbol'], 'entry_price': spec['entry_price'],
        'lead_in_month': named_periods.lead_in_month(spec),
        **(occurrence or {}),
    }

    detailDict = {}
    if completed_records:
        # Risk-free rate resolved exactly as ChartData4 does; the "chart year" is the
        # current-or-next occurrence's entry year.
        _rate_year = occurrence['year'] if occurrence else request_today.year
        _rate_release = None if _resolution.explicit else _analytics_registry().get(_rate_year)
        risk_free_rate = (_rate_release or _resolution.dataset).risk_free
        time_factor = named_periods.mean_calendar_days(
            [record['window'] for record in completed_records]) / 365
        detailDict = named_periods.period_stats(
            [record['metrics']['p_full'] for record in completed_records],
            [record['metrics']['p_low'] for record in completed_records],
            [record['metrics']['p_high'] for record in completed_records],
            risk_free_rate, time_factor, direction_override=_comparison_direction,
        )
        high_52w = (df['high'] * df['adj_factor']).tail(252).max()
        low_52w = (df['low'] * df['adj_factor']).tail(252).min()
        avg_volume_20d = df['volume'].tail(20).mean()
        return_1m = (df['close'] * df['adj_factor']).iloc[-1] / (df['close'] * df['adj_factor']).iloc[-21] - 1
        sma_50 = (df['close'] * df['adj_factor']).tail(50).mean()
        sma_200 = (df['close'] * df['adj_factor']).tail(200).mean()
        detailDict.update({
            'Trend Long': lscore,
            'Trend Short': sscore,
            'Trend Long1': lscore1,
            'Trend Short1': sscore1,
            'last_trade_date': df['date'].iloc[-1],
            'Risk Free Rate': risk_free_rate,
            '52W High': high_52w,
            '52W Low': low_52w,
            'Avg Volume 20d': avg_volume_20d,
            '1M Return': str(round(return_1m * 100, 2)) + '%',
            'SMA 50': sma_50,
            'SMA 200': sma_200,
            'Trend Score Available': trend_score_available,
        })
        earnings = get_earnings_dates(symbol)
        if earnings:
            detailDict.update(earnings)

    payload = {
        'NamedPeriod': chartData,
        'stats': detailDict,
        'trend': trend,
        'period': period_info,
        'request': _effective_request,
    }
    if condition is not None:
        payload['condition'] = condition
    redis_client.set(redis_key, json.dumps(payload))
    redis_client.expire(redis_key, config.chart_data_expire_time)
    return jsonify(payload)

# --------------------------------------------------------------------------------------------------------------------------------------------------------------------


# @app.route('/YearsMetaData/<string:resourceID>/<string:month>', methods=['GET'])
# @check_for_token
# @limiter.limit(config.rate_limit_YearsMetaData[0])
# @limiter.limit(config.rate_limit_YearsMetaData[1])
# @limiter.limit(config.rate_limit_YearsMetaData[2])
# @limiter.limit(config.rate_limit_YearsMetaData[3])
# def getYearsMetaData(resourceID, month):


#     redis_key_yearsMetaData = 'years_meta_data_'+resourceID+'_'+resourceID+'_'+month
#     redis_ylst = redis_client.get(redis_key_yearsMetaData)



#     if redis_ylst is None:
#         token = request.args.get("token")
#         resourceFolder = get_resource_folder_from_token(token, resourceID)

#         lst_dict = []
#         p = resourceFolder+'opportunities/Monthly_Opp_'+month+'*.*'
#         lst = glob.glob(p)

#         # get years and partial years from
#         ylst = [[x[3], x[4][:-3]] for x in (l.split('_') for l in lst)]

#         redis_client.set(redis_key_yearsMetaData, json.dumps(ylst))
#         redis_client.expire(redis_key_yearsMetaData,config.years_metadata_expire_time)
#     else:
#         ylst = json.loads(redis_ylst)

#     # --------------------------------------------------------------------
#     # send info for activity logging
#     # --------------------------------------------------------------------
#     token = request.args.get("token")
#     atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
#     ipv4 = get_remote_address()
#     update_activity_log(atime, resourceID, wp_userid, ipv4,country_code, zip, redis_key_yearsMetaData)

#     # print("jsonify({'YearsMetaData': ylst})=",jsonify({'YearsMetaData': ylst}))

#     return jsonify({'YearsMetaData': ylst})
    
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# version 2 take a specific date instead of a specific month
# it will open opp_meta.csv which hold the years metadata for that day
@app.route('/YearsMetaData2/<string:resourceID>/<string:year>/<string:month>/<string:day>', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_YearsMetaData[0])
@limiter.limit(config.rate_limit_YearsMetaData[1])
@limiter.limit(config.rate_limit_YearsMetaData[2])
@limiter.limit(config.rate_limit_YearsMetaData[3])
def getYearsMetaData2(resourceID, year, month, day):

    # The React app fires this with resourceID='-1' (the uninitialized
    # sentinel) before the real market settles after a switch. '-1' would
    # negative-index into the resource list (→ last market = CC) and read
    # the wrong market's opp_meta — on dev that silently returned garbage;
    # on a partial-data env it 500s. Reject the sentinel like OppList4 does.
    if resourceID == '-1' or resourceID == -1:
        return jsonify({'YearsMetaData': [], 'YearsMetaDataPE': [], 'error': 'invalid_resource_id'})

    date = year + '-' + month + '-' + day
    date = datetime.datetime.strptime(date, '%Y-%m-%d').strftime('%Y-%m-%d')
    if _analytics_date_past_limit(date):
        # Nothing is offered for a date the frozen release cannot honestly cover. 200 with
        # the usual empty lists (the viewer treats it as "no lookbacks") plus the limit.
        limit = _analytics_last_entry_date()
        return jsonify({'YearsMetaData': [], 'YearsMetaDataPE': [],
                        'error': DATE_NOT_AVAILABLE_IN_RELEASE,
                        'last_valid_date': limit.isoformat()})

    redis_key_yearsMetaData   = _analytics_key('years_meta_data_' + resourceID + '_' + date)
    redis_key_yearsMetaDataPE = _analytics_key('years_meta_data_PE_' + resourceID + '_' + date)

    redis_ylst   = redis_client.get(redis_key_yearsMetaData)
    redis_ylstPE = redis_client.get(redis_key_yearsMetaDataPE)

    token = request.args.get("token")
    resourceFolder = get_resource_folder_from_token(token, resourceID)
    metaFile   = resourceFolder + 'opportunities/meta/opp_meta.csv'
    metaFilePE = resourceFolder + 'opportunities/meta/opp_meta_PE.csv'

    # -----------------------
    # Base metadata (required)
    # -----------------------
    if redis_ylst is None:
        # A missing per-market opp_meta.csv means this market's precomputed
        # opportunity data isn't provisioned in THIS environment (e.g. the
        # US-only staging subset has no CC/ETF/etc. opp data). That must not
        # 500 the whole wave-viewer — return empty metadata (the React side
        # already renders this as "no data for current selection"). Logged at
        # WARNING so a genuine prod data-pipeline failure still surfaces
        # loudly in logs/Sentry rather than being silently swallowed.
        if not os.path.exists(metaFile):
            logging.warning("YearsMetaData2: opp_meta missing, returning empty: %s (resourceID=%s date=%s)", metaFile, resourceID, date)
            sylst = []
        else:
            df = pd.read_csv(metaFile)
            df = df[df['date'] == date]
            if df.empty:
                logging.warning("YearsMetaData2: no opp_meta row for date, returning empty: %s date=%s", metaFile, date)
                sylst = []
            else:
                ylst = ast.literal_eval(df['meta_col'].iloc[0])
                sylst = []
                for b in ylst:
                    sylst.append([str(b[0]), str(b[1])])

        redis_client.set(redis_key_yearsMetaData, json.dumps(sylst))
        redis_client.expire(redis_key_yearsMetaData, config.years_metadata_expire_time)
    else:
        sylst = json.loads(redis_ylst)

    # -----------------------
    # PE metadata (optional)
    # -----------------------
    if redis_ylstPE is None:
        sylstPE = []  # default if file missing / row missing / parse issues

        if os.path.exists(metaFilePE):
            try:
                dfE = pd.read_csv(metaFilePE)
                dfE = dfE[dfE['date'] == date]
                if not dfE.empty:
                    ylstPE = ast.literal_eval(dfE['meta_col'].iloc[0])

                    sylstPE = []
                    for b in ylstPE:
                        sylstPE.append([str(b[0]), str(b[1])])
            except Exception:
                # Optional file should never break endpoint
                sylstPE = []

        redis_client.set(redis_key_yearsMetaDataPE, json.dumps(sylstPE))
        redis_client.expire(redis_key_yearsMetaDataPE, config.years_metadata_expire_time)
    else:
        sylstPE = json.loads(redis_ylstPE)

    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, resourceID, wp_userid, ipv4, country_code, zip, redis_key_yearsMetaData)

    return jsonify({
        'YearsMetaData': sylst,
        'YearsMetaDataPE': sylstPE
    })
# def getYearsMetaData2(resourceID, year, month, day):

#     date = year+'-'+month+'-'+day
    
#     # print('date is =',date)

#     # adds extra digits when needed
#     date = datetime.datetime.strptime(date, '%Y-%m-%d').strftime('%Y-%m-%d')

#     redis_key_yearsMetaData = 'years_meta_data_'+resourceID+'_'+date
#     redis_ylst = redis_client.get(redis_key_yearsMetaData)

#     if redis_ylst is None:
#         token = request.args.get("token")
#         resourceFolder = get_resource_folder_from_token(token, resourceID)
#         metaFile   = resourceFolder+'opportunities/meta/opp_meta.csv'
#         metaFilePE = resourceFolder+'opportunities/meta/opp_meta_PE.csv'

#         df  = pd.read_csv(metaFile)
#         df = df[df['date'] == date]

#         # dfE = pd.read_csv(metaFilePE)
#         # dfE = dfE[dfE['date'] == date]

#         # print('df second',df)
#         ylst = eval(df['meta_col'].iloc[0])

#         # convert ylst to strings instead of integers.  react app was made with strings

#         sylst = []
#         for b in ylst:
#             sylst.append([str(b[0]), str(b[1])])

#         redis_client.set(redis_key_yearsMetaData, json.dumps(sylst))
#         redis_client.expire(redis_key_yearsMetaData,
#                             config.years_metadata_expire_time)

#     else:
#         sylst = json.loads(redis_ylst)

#     # --------------------------------------------------------------------
#     # send info for activity logging
#     # --------------------------------------------------------------------
#     token = request.args.get("token")
#     atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
#     ipv4 = get_remote_address()
#     update_activity_log(atime, resourceID, wp_userid, ipv4,country_code, zip, redis_key_yearsMetaData)

#     # print("jsonify({'YearsMetaData': sylst})=",jsonify({'YearsMetaData': sylst}))

#     return jsonify({'YearsMetaData': sylst})
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------

# @app.route('/ChartHistorical/<string:resourceID>/<string:symbol>/<string:d0>/<string:d1>', methods=['GET'])
# @check_for_token
# @limiter.limit(config.rate_limit_ChartHistorical[0])
# @limiter.limit(config.rate_limit_ChartHistorical[1])
# @limiter.limit(config.rate_limit_ChartHistorical[2])
# @limiter.limit(config.rate_limit_ChartHistorical[3])
# def getHistory(resourceID, symbol, d0, d1):

#     redis_key_history = 'history_'+resourceID+'_'+symbol+'_'+d0+'_'+d1

#     token = request.args.get("token")
#     resourceFolder = get_resource_folder_from_token(token, resourceID)

#     fn_csv = ddir+'csv/'+symbol+".csv"
#     df = pd.read_csv(fn_csv)[['date', 'close', 'volume']]
#     dates_list = list(df['date'])
#     while d0 not in dates_list:
#         d0 = inc_date_day(d0, 1)

#     if d1 < df['date'].iloc[-1]:
#         while d1 not in dates_list:
#             d1 = inc_date_day(d1, 1)
#     else:
#         d1 = df['date'].iloc[-1]

#     i0 = dates_list.index(d0)
#     i1 = dates_list.index(d1)+1
#     history_json = df[i0:i1].to_dict('records')

#     # --------------------------------------------------------------------
#     # send info for activity logging
#     # --------------------------------------------------------------------
#     token = request.args.get("token")
#     atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
#     ipv4 = get_remote_address()
#     update_activity_log(atime, resourceID, wp_userid, ipv4, country_code, zip, redis_key_history)

#     return jsonify({'ChartHistorical': history_json})

# --------------------------------------------------------------------------------------------------------------------------------------------------------------------

@app.route('/ChartHistorical2/<string:resourceID>/<string:symbol>/<string:d0>/<string:d1>', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_ChartHistorical[0])
@limiter.limit(config.rate_limit_ChartHistorical[1])
@limiter.limit(config.rate_limit_ChartHistorical[2])
@limiter.limit(config.rate_limit_ChartHistorical[3])
# return as a list of lists - much smaller in size
def getHistory2(resourceID, symbol, d0, d1):

    # print(resourceID, symbol, d0, d1)

    redis_key_history = _analytics_key('history_v2_'+resourceID+'_'+symbol+'_'+d0+'_'+d1)
    redis_history = redis_client.get(redis_key_history)

    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    token = request.args.get("token")
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, resourceID, wp_userid, ipv4,country_code, zip, redis_key_history)

    if redis_history is not None:
        return jsonify({'ChartHistorical2': json.loads(redis_history)})

    token = request.args.get("token")
    resourceFolder = get_resource_folder_from_token(token, resourceID)

    # fn_csv = resourceFolder+'csv/'+symbol+".csv"
    exchange = config.exchange_mapping[resourceID] # should return US for nasdaq or sp500

    # analytics release prices (live, or the frozen snapshot read-only)
    result = _load_dataset_prices(symbol,exchange)
    if isinstance(result, str) and 'Not Traded' in result:
        return jsonify({'ChartHistorical2': []}) # error typically about the symbol is not traded
    else:
        df = result

    if df.empty:
        return jsonify({'ChartHistorical2': []})

    df = df[['date', 'open', 'high', 'low', 'close', 'volume']]

    # print(type(df['date'].iloc[10]),type(d0))

    df2 = df[(df['date'] >= d0) & (df['date'] <= d1)]

    history_json = df2.values.tolist()
    redis_client.set(redis_key_history, json.dumps(history_json))
    redis_client.expire(redis_key_history, config.history_expire_time)

    return jsonify({'ChartHistorical2': history_json})
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------

# return years range from the stock csv for seasonal bar chart pull down
@app.route('/StockMetaData/<string:resourceID>/<string:symbol>', methods=['GET'])
@check_for_token
def getStockMetaData(resourceID, symbol):

    redis_key_stockMetaData = _analytics_key('stock_meta_data_'+resourceID+'_'+symbol)
    # redis_key_max_num_days  = 'maxdays_'+resourceID  # 11/29/2021 adding this one a bad way because don't want a new api

    redis_stock_datelist = redis_client.get(redis_key_stockMetaData)

    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    token = request.args.get("token")
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, resourceID, wp_userid, ipv4,country_code, zip, redis_key_stockMetaData)

    if redis_stock_datelist is not None:
        return jsonify({'StockMetaData': json.loads(redis_stock_datelist)})

    token = request.args.get("token")
    resourceFolder = get_resource_folder_from_token(token, resourceID)

    exchange = config.exchange_mapping[resourceID] # should return US for nasdaq or sp500
    result = _load_dataset_prices(symbol,exchange)  # analytics release prices (frozen = read-only)
    
    if isinstance(result, str) and 'Not Traded' in result:
        return jsonify({'StockMetaData': result}) # error typically about the symbol is not traded
    elif 'Not Found' in result or (isinstance(result, pd.DataFrame) and result.empty):
        return jsonify({'StockMetaData': 'Not Found'})  # no data or insufficient data in the pd
    else:
        df = result

    df2 = df.iloc[[0, -1]]  # dataframe with 1st and last row of df

    redis_client.set(redis_key_stockMetaData, json.dumps(list(df2['date'])))
    redis_client.expire(redis_key_stockMetaData,   config.stock_metadata_expire_time)

    return jsonify({'StockMetaData': list(df2['date'])})

# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# Shared symbol-set builder: {sym: name} for a market's EXCHANGE-wide symbol union (the CSVs are
# unioned per exchange, so every market of an exchange returns the same set). Pure data - NO scope
# guard and NO activity log. Used by getListSymbols (which adds the guard + miss-only log) and by
# resolveSymbol (which must probe markets the caller is NOT entitled to). Same Redis key/TTL.
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
def _list_symbols_key(resourceID, resolution=None):
    return _analytics_key('list_symbols_' + str(resourceID), resolution)


def _symbols_for_market(resourceID, resolution=None):
    # Membership is per analytics release: the release's own <name>_symbols.csv files (and
    # its own optional csv/symbols/symbols_<EXCHANGE>.csv override). Worker threads must pass
    # the caller's `resolution` (no request context there).
    resolution = resolution or _analytics()
    resourceID = str(resourceID)
    redis_key_list_symbols = _list_symbols_key(resourceID, resolution)
    redis_symbols = redis_client.get(redis_key_list_symbols)
    if redis_symbols is not None:
        return json.loads(redis_symbols)

    exchange = config.exchange_mapping[resourceID]  # e.g. 'US' for nasdaq/sp500
    dataset = resolution.dataset

    # Optional per-exchange override file; otherwise union every market CSV of this exchange.
    all_symbols_file_path = dataset.csv_folder + 'symbols/symbols_' + exchange + '.csv'
    if os.path.exists(all_symbols_file_path):
        df = pd.read_csv(all_symbols_file_path, dtype=str)
    else:
        df = pd.DataFrame(columns=['symbols', 'name'])
        for k in config.exchange_mapping:
            if config.exchange_mapping[k] == exchange and k in available_resources_path:
                df = pd.concat([df, pd.read_csv(_analytics_symbols_path(k, resolution), dtype=str)])
        df = df.drop_duplicates('symbols')
        df = df[['symbols', 'name']]
        df.columns = ['symbol', 'name']

    symbol_to_name_dict = {}
    for i, r in df.iterrows():
        symbol_to_name_dict[r['symbol']] = r['name']
    symbol_to_name_dict = {str(k): v for k, v in symbol_to_name_dict.items()}

    redis_client.set(redis_key_list_symbols, json.dumps(symbol_to_name_dict))
    redis_client.expire(redis_key_list_symbols, config.stock_metadata_expire_time)
    return symbol_to_name_dict


# returns a list of allowed symbols used for validating seasonal viewer symbol field - loads after login once
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
@app.route('/GetListSymbols/<string:resourceID>', methods=['GET'])
@check_for_token
def getListSymbols(resourceID):  # for now not using resourceID, maybe later

    # Tier enforcement (audit G1): clamp BEFORE the cache return (which otherwise served
    # any market's symbol universe with no entitlement check).
    _scope_err = _market_scope_guard(request.args.get("token"), resourceID, {'AllowedSymbols': {}})
    if _scope_err is not None:
        return _scope_err

    redis_key_list_symbols = _list_symbols_key(resourceID)
    # Activity log only on a cache MISS (unchanged behavior); _symbols_for_market (re)caches on miss.
    if redis_client.get(redis_key_list_symbols) is None:
        token = request.args.get("token")
        atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
        ipv4 = get_remote_address()
        update_activity_log(atime, resourceID, wp_userid, ipv4, country_code, zip, redis_key_list_symbols)

    return jsonify({'AllowedSymbols': _symbols_for_market(resourceID)})

# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
# ResolveSymbol: given a bare ticker, return every MARKET (one representative per exchange) whose
# symbol universe contains it, so the wave-viewer can auto-switch the market (or upsell / let the
# user disambiguate) instead of a dead-end "not found" when the user is in the wrong securities group.
#   - No _market_scope_guard: symbol existence/name is NOT gated content (only ChartData4 data is),
#     so a free user typing SPX still gets the Indices match and the front end upsells.
#   - One representative resourceID per exchange; each rep's set is the full exchange union, so AAPL
#     -> a single US match (not a 5-way collision) and only cross-exchange dupes (e.g. CL = stock +
#     future) collide -> picker. US sub-priority 2->0->1 mirrors apiserver/routes.py.
#   - Reads local CSVs only (via _symbols_for_market); never get_security_name_from_ticker (EODHD).
# --------------------------------------------------------------------------------------------------------------------------------------------------------------------
_RESOLVE_MARKETS = ['2', '5', '7', '8', '10', '11', '12', '13', '16']

@app.route('/ResolveSymbol/<string:symbol>', methods=['GET'])
@check_for_token
def resolveSymbol(symbol):
    sym = str(symbol).strip().upper()
    if not sym:
        return jsonify({'symbol': sym, 'matches': []})

    analytics = _analytics()  # captured: _probe runs in worker threads without a request context
    redis_key = _analytics_key('resolve_symbol_' + sym, analytics)
    cached = redis_client.get(redis_key)
    if cached is not None:
        return jsonify(json.loads(cached))

    def _probe(rid):
        try:
            d = _symbols_for_market(rid, analytics)
        except Exception as e:
            logging.warning(f'resolveSymbol: market {rid} lookup failed: {e}')
            return None
        up = {str(k).upper(): v for k, v in d.items()}  # CSV tickers are upper-case; be safe
        if sym in up:
            return {'resourceID': rid, 'label': config.available_resources.get(rid, rid), 'name': up[sym]}
        return None

    matches = []
    with ThreadPoolExecutor(max_workers=min(9, len(_RESOLVE_MARKETS))) as executor:
        for r in executor.map(_probe, _RESOLVE_MARKETS):
            if r is not None:
                matches.append(r)

    payload = {'symbol': sym, 'matches': matches}
    redis_client.set(redis_key, json.dumps(payload))
    redis_client.expire(redis_key, config.opp_by_symbol_expire_time)
    return jsonify(payload)

#--------------------------------------------------------------------------------------------------------------------
# return last date and price for the symbol
@app.route('/StockLastPrice/<string:resourceID>/<string:symbol>', methods=['GET'])
@check_for_token
def getStockLastPrice(resourceID, symbol):

    redis_key_stockLastPrice = 'stock_last_price_'+resourceID+'_'+symbol
    redis_stock_last_price   = redis_client.get(redis_key_stockLastPrice)


    if redis_stock_last_price is not None:
        return jsonify({'StockLastPrice': json.loads(redis_stock_last_price)})


    exchange = config.exchange_mapping[resourceID] # should return US for nasdaq or sp500

    fn_csv = config.csv_folder+exchange+'/'+symbol+'.csv'
    # df = pd.read_csv(fn_csv)[['date', 'close', 'volume']]
    result = get_symbol_csv(symbol,exchange)  # new way to getting the csv 7/21/2025





    if isinstance(result, str) and 'Not Traded' in result:
            return jsonify({'StockLastPrice': [0,0]}) # return [0,0] list if this symbol is not traded.  error is captured in stockmetadata
    elif isinstance(result, pd.DataFrame) and result.empty:
        return jsonify({'StockMetaData': 'Not Found'})  # no data or insufficient data in the pd
    else:
        df = result


    df = df[['date', 'close']]
    
    lastDate = df['date'].iloc[-1]
    lastPrice = str(df['close'].iloc[-1])


    redis_client.set(redis_key_stockLastPrice, json.dumps([lastDate,lastPrice]))
    redis_client.expire(redis_key_stockLastPrice, config.stocklastprice_expire_time) 


    return jsonify({'StockLastPrice': [lastDate,lastPrice]})
#--------------------------------------------------------------------------------------------------------------------
# return last date and price for the symbol
@app.route('/getStockPriceByDate/<string:resourceID>/<string:symbol>/<string:date>', methods=['GET'])
@check_for_token
def getStockPriceByDate(resourceID, symbol,date):

    redis_key_stockPriceByDate = 'stock_price_by_date_'+resourceID+'_'+symbol+'_'+date
    redis_result   = redis_client.get(redis_key_stockPriceByDate)
    if redis_result is not None:
        # print('redis')
        return jsonify(json.loads(redis_result))


    # print('csv')

    exchange = config.exchange_mapping[resourceID] # should return US for nasdaq or sp500

    fn_csv = config.csv_folder+exchange+'/'+symbol+'.csv'
    # df = pd.read_csv(fn_csv)[['date', 'close', 'volume']]
    df = get_symbol_csv(symbol,exchange)  # new way to getting the csv 7/21/2025

    # get_symbol_csv returns a 'Not Traded: ...' string for stale symbols - same guard
    # as get_security_price, otherwise df['date'] below raises and 500s the endpoint
    if not isinstance(df, pd.DataFrame) or df.empty:
        return jsonify({'date': date, 'price': 0})

    dates_list = list(df['date'])
    last_date = df['date'].iloc[-1]
    
    price = 0  # initial state of price

    # check if date is larger than the last_date
    d0 = date
    if date <= last_date:
        while d0 not in dates_list:
            d0 = inc_date_day(d0,1)

        trow = df[df['date']==d0]
        price = trow['close'].iloc[0]

    redis_client.set(redis_key_stockPriceByDate, json.dumps({'date':d0,'price': price}), ex=config.stocklastprice_expire_time)
    return jsonify({'date':d0,'price': price})
#---------------------------------------------------------------------------------------------------------------------------------
# get the consolidated seasonal chart version 2 added chart start date - this is now called the trend_chart
# sy is seasonal years: need to support custom seasonal_years: odd, even, pe0, pe1, pe2, pe3, bull, bear
# Format options:
#   "22"      -> 22 consecutive years
#   "pe2:10"  -> 10 most recent pe2 years
#   "pe2"     -> all pe2 years (legacy support)
@app.route('/consolidated_seasonal_chart2/<string:resourceID>/<string:symbol>/<string:sy>/<string:chart_start_date>/<string:opp_start_date>', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def get_consolidated_seasonal_chart2(resourceID, symbol, sy, chart_start_date, opp_start_date):

    print('trend resourceID, symbol, sy, chart_start_date, opp_start_date =', resourceID, symbol, sy, chart_start_date, opp_start_date)

    # Validate date formats (must be YYYY-MM-DD)
    try:
        datetime.datetime.strptime(chart_start_date, '%Y-%m-%d')
        datetime.datetime.strptime(opp_start_date, '%Y-%m-%d')
    except (ValueError, TypeError):
        return jsonify({'cons_seas_chart': [], 'error': 'invalid chart date'}), 400

    if _analytics_date_past_limit(opp_start_date):
        return _date_not_available_response({'cons_seas_chart': []}, opp_start_date)

    request_meta = {
        'market': str(resourceID),
        'symbol': str(symbol).upper(),
        'sy': str(sy),
        'chart_start_date': chart_start_date,
        'opp_start_date': opp_start_date,
    }

    # Construct a unique cache key
    redis_key_seasonal_chart = _analytics_key(
        f'seasonal_chart_{resourceID}_{symbol}_{sy}_{chart_start_date}_{opp_start_date}'
    )
    logging.debug(f"Generated cache key: {redis_key_seasonal_chart}")

    # Log activity
    token = request.args.get("token")
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, resourceID, wp_userid, ipv4, country_code, zip, redis_key_seasonal_chart)

    # Try Redis cache first
    sc_redis = redis_client.get(redis_key_seasonal_chart)
    if sc_redis is None:
        # Try file cache
        cons_seas_chart = load_from_file_cache(redis_key_seasonal_chart)

        if cons_seas_chart:
            logging.debug(f"Retrieved cons_seas_chart from file cache for key {redis_key_seasonal_chart}")
            try:
                redis_client.set(redis_key_seasonal_chart, json.dumps(cons_seas_chart))
                redis_client.expire(redis_key_seasonal_chart, config.seasonal_chart_expire_time)
                logging.debug(f"Cached cons_seas_chart to Redis for key {redis_key_seasonal_chart}")
            except Exception as e:
                logging.error(f"Redis set failed for key {redis_key_seasonal_chart}: {e}")
            return jsonify({'cons_seas_chart': cons_seas_chart, 'request': request_meta})

        # If not found in any cache, process the seasonal chart
        exchange = config.exchange_mapping[resourceID]
        result = _load_dataset_prices(symbol, exchange)  # analytics release prices

        if isinstance(result, str) and 'Not Traded' in result:
            return jsonify({'cons_seas_chart': [], 'request': request_meta})
        else:
            df = result

        num_years_in_data = num_years_in_df(df)
        if num_years_in_data < config.min_required_years:
            return jsonify({'cons_seas_chart': [], 'request': request_meta})

        df = df[['date', 'close']]

        # ----------------------------------------------
        # Parse sy parameter
        # Format options:
        #   "22"      -> 22 consecutive years
        #   "pe2:10"  -> 10 most recent pe2 years
        #   "pe2"     -> all pe2 years (legacy support)
        # ----------------------------------------------
        pe_filter = None
        max_filtered_years = None
        custom_years = False

        if sy.isdigit():
            # Simple consecutive years
            seasonal_years = int(sy)
        elif '-' in sy:
            # New format: pe#:## (e.g., pe2:10)
            custom_years = True
            parts = sy.split('-')
            pe_filter = parts[0]                  # "pe0", "pe1", "pe2", or "pe3"
            max_filtered_years = int(parts[1])    # number of pe years desired
            
            # Set seasonal_years to span entire dataset so we can find enough pe matches
            first_year = int(df['date'].iloc[0][:4])
            last_year = int(df['date'].iloc[-1][:4])
            seasonal_years = last_year - first_year
        else:
            # Legacy format: just "pe2" with no limit
            custom_years = True
            pe_filter = sy
            max_filtered_years = None  # No limit - return all matching years
            
            first_year = int(df['date'].iloc[0][:4])
            last_year = int(df['date'].iloc[-1][:4])
            seasonal_years = last_year - first_year

        # ----------------------------------------------
        # Original data processing logic - fill missing dates
        # ----------------------------------------------
        d1 = set(pd.date_range(df['date'].iloc[0], df['date'].iloc[-1], freq='d'))
        s1 = set([date_obj.strftime('%Y-%m-%d') for date_obj in d1])
        all_dates = list(s1)
        all_dates.sort()
        s2 = set(df['date'])
        l = list(s1 - s2)
        l.sort()  # l is the missing days from df
        mdate = ''
        date_dict = {}

        for d in l:
            mdate = d
            for j in range(1, 1000):
                ndate = inc_date_day(mdate, j)
                if ndate not in l:
                    date_dict[mdate] = ndate
                    break

        sub_dates_list = list(set(date_dict.values()))
        dfx = df.loc[df['date'].isin(sub_dates_list)]
        dfx = dfx.sort_values('date')
        dfi = dfx.set_index('date')
        missing_dates = []
        missing_close = []

        for k in date_dict.keys():
            missing_dates.append(k)
            missing_close.append(dfi.loc[date_dict[k]]['close'])

        dfm = pd.DataFrame()
        dfm['date'] = missing_dates
        dfm['close'] = missing_close
        df2 = pd.concat([df, dfm]).sort_values('date').reset_index(drop=True)

        #################################################################
        # df2 has all the missing days including weekend, holidays or anything missing.
        #################################################################

        df2['year'] = df2['date'].str[0:4]
        years = list(set(df2['year']))
        years.sort()
        current_year = _analytics().logic_year  # the analytics release year (clock year for the current release)

        # Adjust seasonal_years if it exceeds available data
        first_available_year = int(df['date'].iloc[0][:4])
        y1 = current_year - seasonal_years

        if y1 < first_available_year:
            y1 = first_available_year
            seasonal_years = current_year - y1

        y2 = y1 + seasonal_years - 1

        curYear = str(current_year)

        d1 = chart_start_date
        d2 = inc_date_day(d1, 364)

        if is_leap_in_date_range(d1, d2):
            d2 = inc_date_day(d2, 1)

        #################################################################
        # Create list of date ranges for each year slice
        # Process from most recent to oldest so we can limit pe years correctly
        #################################################################
        year_date_slice = []
        filtered_year_count = 0

        for i in range(1, seasonal_years + 1):
            y1 = int(curYear) - i
            
            # Apply custom PE filter if enabled
            if custom_years:
                if not custom_year_filter(y1, pe_filter, chart_start_date, opp_start_date):
                    continue
                
                # Check if we've collected enough pe years
                if max_filtered_years is not None and filtered_year_count >= max_filtered_years:
                    break
                
                filtered_year_count += 1

            dd1 = str(y1) + d1[4:]
            dd2 = inc_date_day(dd1, 364)

            if is_leap_in_date_range(dd1, dd2):
                dd2 = inc_date_day(dd2, 1)

            year_date_slice.append([dd1, dd2])

        # ----------------------------------------------
        # Build allr dictionary with filtered year slices
        # ----------------------------------------------
        allr = {}
        df2['group'] = 0

        for dd in year_date_slice:
            k = dd[0] + ':' + dd[1]
            l = df2.index[(df2['date'] >= dd[0]) & (df2['date'] <= dd[1])].tolist()
            allr[k] = l

        # Assign group number to dates of each date range. A window with no prices (a frozen
        # release whose newest window starts after its price cutoff, e.g. a 2027 trend starting
        # 2026-12-21) is skipped, exactly like a partial window below (shape != 365).
        for k in allr.keys():
            if not allr[k]:
                continue
            maxi = max(allr[k])
            mini = min(allr[k])
            df2.loc[mini:maxi, 'group'] = int(k[:4])

        df2 = df2[df2['group'] != 0]

        # Group by the date slices
        list_df_by_year = list(df2.groupby('group'))

        # Create dfc as the current year list of dates for the group slice
        dr = set(pd.date_range(d1, d2, freq='d'))
        s1 = list(set([date_obj.strftime('%Y-%m-%d') for date_obj in dr]))

        # Remove Feb 29 for ANY year
        s1 = [d for d in s1 if d[5:] != '02-29']
        s1.sort()
        dfc = pd.DataFrame(s1, columns=['date'])

        for g in list_df_by_year:
            dfy = g[1].copy()

            # Remove Feb 29 for ANY year so dfy always aligns with dfc
            dfy = dfy[dfy['date'].str[5:] != '02-29']

            if dfy.shape[0] == 365:
                minC = dfy['close'].min()
                maxC = dfy['close'].max()
                dfc['p' + str(g[0])] = list(100 * (dfy['close'] - minC) / (maxC - minC))

        if not any(c.startswith('p') for c in dfc.columns):
            # No complete year window: an empty chart (the client reports it), never NaN means.
            return jsonify({'cons_seas_chart': [], 'request': request_meta})

        dfc['mean'] = dfc.mean(axis=1, numeric_only=True)
        dfc = dfc.round(2)

        dfc = dfc.sort_values('date')
        dfc = dfc.reset_index(drop=True)
        dfc = dfc[['date', 'mean']].sort_values('date')
        cons_seas_chart = dfc.values.tolist()

        # Store the result in Redis and file cache
        try:
            redis_client.set(redis_key_seasonal_chart, json.dumps(cons_seas_chart))
            redis_client.expire(redis_key_seasonal_chart, config.seasonal_chart_expire_time)
            logging.debug(f"Cached cons_seas_chart to Redis for key {redis_key_seasonal_chart}")
        except Exception as e:
            logging.error(f"Redis set failed for key {redis_key_seasonal_chart}: {e}")

        save_to_file_cache(redis_key_seasonal_chart, cons_seas_chart)
        logging.debug(f"Cached cons_seas_chart to file cache for key {redis_key_seasonal_chart}")

    else:
        cons_seas_chart = json.loads(sc_redis)
        logging.debug(f"Retrieved cons_seas_chart from Redis for key {redis_key_seasonal_chart}")

    return jsonify({'cons_seas_chart': cons_seas_chart, 'request': request_meta})
#---------------------------------------------------------------------------------------------------
# this is a supporting function for dr_report_publish to check for duplicates - return boolean
#---------------------------------------------------------------------------------------------------
def check_for_duplicates(redis_user_reports_list,newdict):
    
    duplicate = False
    dr_id = -1
    for d in redis_user_reports_list:

        if d['portfolioID'] != newdict['portfolioID']: continue

        if d['symbol'] == newdict['symbol'] and d['date']==newdict['date'] and d['days_hold'] == newdict['days_hold'] and d['years'] == newdict['years'] and d['portfolioID'] == newdict['portfolioID'] :
            duplicate = True
            dr_id = d["dr_id"]
            break
    
    # print(duplicate)
    return duplicate,dr_id
#------------------------------------------------------------------------------------------------
# generate blog title and slug
# created this for the appserver to assign blog right away - this is not accessible by appserver otherwise
# this function is duplicated in create_report.py on the blog wordpress server 3/12/2023
#------------------------------------------------------------------------------------------------

#------------------------------------------------------------------------------------------------
# this post title is after rebranding
#------------------------------------------------------------------------------------------------
def create_title_slug(company, symbol, date1, date2, years, category):
    if category == config.category_report:
        post_title = f"{years}-Year TradeWave Report {company} {symbol} {date1} to {date2}"
        post_slug = slugify(post_title)
        return post_title, post_slug

    if category == config.category_date_range_report:
        if isinstance(years, str) and years.startswith("pe") and len(years) > 2:
            pe_part = years[2:]  # "2" or "2-11"

            if "-" in pe_part:
                pe_offset, num_years = pe_part.split("-", 1)  # "2", "11"
                post_title = f"Pres Election +{pe_offset} ({num_years}-Year) TradeWave Report {company} {symbol} {date1} to {date2}"
                slug_title = f"Pres Election {pe_offset}-{num_years} Years TradeWave Report {company} {symbol} {date1} to {date2}"
            else:
                post_title = f"Pres Election +{pe_part} TradeWave Report {company} {symbol} {date1} to {date2}"
                slug_title = f"Pres Election {pe_part} Years TradeWave Report {company} {symbol} {date1} to {date2}"

            post_slug = slugify(slug_title)
            return post_title, post_slug

        post_title = f"{years}-Year Custom TradeWave Report {company} {symbol} {date1} to {date2}"
        post_slug = slugify(post_title)
        return post_title, post_slug

    print("error with categories - check category assignment")
    exit()

#------------------------------------------------------------------------------------------------    
def generate_blog_title_slug(financial_group_id,symbol,date1,days_hold,years,category):

     # --------- get company name ---------------------------
    symbols_csv = config.available_resources_path[str(financial_group_id)]
    dfs = pd.read_csv(symbols_csv)[['symbols','name']]
    df=dfs[dfs['symbols'] == symbol]

    days_hold_corrected = str(int(days_hold)-1) # fixes the issue with days = today+hold_days

    company = ''
    if df.shape[0] == 1: company = df['name'].iloc[0]
    #------------------------------------------------------
    
    date2    = inc_date_day(date1,int(days_hold_corrected))

    post_title,post_slug =  create_title_slug(company, symbol, date1, date2, years,category)


    return post_title,post_slug
#---------------------------------------------------------------------------------------------------
# find the portfolio id number from portfolio name passed
#---------------------------------------------------------------------------------------------------
def get_id_from_portfolio_name(userid,portfolio_name):

    redis_key_user_portfolio_names = f'user_portfolios_{userid}' # this is a json version of a list of dictionaries
    redis_user_portfolio_names_list = redis_client2.get(redis_key_user_portfolio_names)

    if redis_user_portfolio_names_list is not None: 
        user_portfolios = json.loads(redis_user_portfolio_names_list)
    else: 
        return 0

    # print('\n\n user protfolieo=',user_portfolios,'\n')

    id=0
    lst = [d['id'] for d in user_portfolios if d['name'] == portfolio_name]
    if len(lst) > 0: 
        id=lst[0]
    

    return id

#---------------------------------------------------------------------------------------------------
# publishes a report for the current user
# this is really add an opportunity to the portoflio
# BUG FIX: when user manually types a ticker that doesn't belong to the selected US stock group,
# the saved resourceID was wrong. This helper resolves to the correct (most specific) US group.
_us_stock_groups = [
    ('0', '/home/flask/data/dj30_symbols.csv'),
    ('1', '/home/flask/data/nasdaq100_symbols.csv'),
    ('2', '/home/flask/data/sp500_symbols.csv'),
    ('3', '/home/flask/data/rus1000_symbols.csv'),
    ('4', '/home/flask/data/wilshire5000_symbols.csv'),
]
_us_stock_sets = {}  # lazy cache: resource_id -> set of symbols

def _load_us_stock_set(resource_id, csv_path):
    if resource_id not in _us_stock_sets:
        try:
            import csv as _csv
            with open(csv_path, newline='', encoding='utf-8-sig') as f:
                reader = _csv.DictReader(f)
                _us_stock_sets[resource_id] = {row['symbols'].strip().upper() for row in reader}
        except Exception:
            _us_stock_sets[resource_id] = set()
    return _us_stock_sets[resource_id]

def resolve_resource_id(symbol, resource_id):
    """If resource_id is a US stock group and symbol doesn't belong, find the correct group."""
    us_ids = {rid for rid, _ in _us_stock_groups}
    if resource_id not in us_ids:
        return resource_id  # non-US group - don't touch it
    sym = symbol.strip().upper()
    # Preserve the user's selected group when the ticker belongs to it. Many
    # symbols intentionally overlap DOW/NASDAQ/S&P/Russell/Wilshire.
    selected_path = dict(_us_stock_groups).get(resource_id)
    if selected_path and sym in _load_us_stock_set(resource_id, selected_path):
        return resource_id
    for rid, path in _us_stock_groups:
        if sym in _load_us_stock_set(rid, path):
            return rid  # return most specific group that contains the ticker
    return resource_id  # not found in any group - keep original
#---------------------------------------------------------------------------------------------------
# fire-and-forget POST to the web tier to (re)render the static HTML report + PNGs for a
# saved pattern. Shared by both the new-report path and the idempotent-refresh path in
# dr_report_publish so the two don't drift.
#---------------------------------------------------------------------------------------------------
def _dr_report_render_async(report_dict, tok, t, s):
    import threading
    def _render_background(report_dict, tok, t, s):
        try:
            web_host = config.webserver_ip or 'localhost'
            url = f'http://{web_host}:5500/internal/render_report'
            resp = requests.post(
                url,
                headers={'X-Service-Key': config.SERVICE_API_KEY},
                json={'report_dict': report_dict, 'token': tok, 'title': t, 'slug': s},
                timeout=5,
            )
            if resp.status_code != 200:
                with open('add_to_blog_queue.log', 'a') as f:
                    f.write(f'RENDER-HTTP-{resp.status_code}-{resp.text[:200]}-slug={s}\n')
        except Exception as e:
            with open('add_to_blog_queue.log', 'a') as f:
                f.write(f'RENDER-EXC-{e}-slug={s}\n')
    threading.Thread(
        target=_render_background,
        args=(report_dict, tok, t, s),
        daemon=True,
    ).start()
#---------------------------------------------------------------------------------------------------
@app.route('/dr_report_publish/<string:resourceID>/<string:symbol>/<string:date>/<string:days_hold>/<string:years>/<string:dir>/<string:sharpe_ratio>/<string:selected_portfolio>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def dr_report_publish(resourceID,symbol,date,days_hold,years,dir,sharpe_ratio,selected_portfolio):

    ############## need slug ############


    token = request.args.get("token")
    zero_last_year  = False
    category        = config.category_date_range_report
    base_year       = date[0:4]
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']
    user_level      = data['user_level'].replace(',','') # apparently there are , somehow

    # --------------------------------------------------------------------
    # send info for activity logging - moved up front (was after the daily-limit
    # block) so the refresh/duplicate short-circuit below can log too.
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()

    # Tier enforcement (audit G5/G7). A date-range report is a paid deliverable: reject
    # markets outside the user's plan; for a date-locked (free-registered) market force the
    # report date to today (no custom-date exploration - the paid lever). Admins/service
    # bypass. (LIFETIME cap check moved below the refresh/duplicate short-circuit - see there.)
    if not data.get('is_admin'):
        if str(resourceID) not in config.level_access_hierarchy.get(user_level, ['0']):
            return jsonify({'publish_dr_report': 'market_not_in_plan'}), 403
        if _is_date_locked(user_level, resourceID):
            # Same rule as the chart lock: today's table window, New York date (TW-BUG-0038),
            # inside the request's analytics release year.
            date      = locked_chart_start_date(date, _analytics_lock_today())
            base_year = date[0:4]

    # Frozen release limit (after the date-lock so a locked user gets the clear error).
    if _analytics_date_past_limit(date):
        return _date_not_available_response(
            {'publish_dr_report': DATE_NOT_AVAILABLE_IN_RELEASE}, date)

    #--------------------------------------------------------------------------------------------------------
    # Idempotent refresh: if this exact pattern (portfolio+symbol+date+days_hold+years) is
    # already saved for this user, this isn't a NEW report - it's the React Refresh button
    # re-firing the same publish call to re-render a report whose static files may have
    # expired (see report_expiry.py). Re-render and return success WITHOUT touching the
    # lifetime/daily quota counters or adding a second Redis record.
    #--------------------------------------------------------------------------------------------------------
    pid = get_id_from_portfolio_name(userid,selected_portfolio)

    redis_key_user_reports  = f'user_reports_{userid}'
    redis_user_reports_raw  = redis_client2.get(redis_key_user_reports)
    key_exists              = redis_user_reports_raw is not None
    existing_reports_list   = json.loads(redis_user_reports_raw) if key_exists else []

    refresh_check_dict = {'portfolioID': pid, 'symbol': symbol, 'date': date, 'days_hold': days_hold, 'years': years}
    is_refresh, refresh_dr_id = check_for_duplicates(existing_reports_list, refresh_check_dict)

    if is_refresh:
        existing_record = next(d for d in existing_reports_list if d['dr_id'] == refresh_dr_id)
        slug = existing_record['slug']
        refresh_title,_ = generate_blog_title_slug(existing_record['resourceID'],symbol,date,days_hold,years,category)

        update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'DR report refresh dr_id={refresh_dr_id} slug={slug}')

        _dr_report_render_async(existing_record, token, refresh_title, slug)

        report_url = f"{config.tw2_public_url.rstrip('/')}/r/{slug}/"
        return jsonify({'publish_dr_report':'success', 'report_url': report_url, 'refreshed': True})

    # Not a refresh - enforce the LIFETIME report total (the per-day cap below is separate).
    # Admins/service bypass.
    if not data.get('is_admin'):
        lifetime_allowed = config.num_opp_reports_allowed_by_level.get(user_level, 0)
        if get_num_reports(userid) >= lifetime_allowed:
            return jsonify({'publish_dr_report': 'total_limit_reached', 'limit': lifetime_allowed})

    #--------------------------------------------------------------------------------------------------------
    # check for daily limits for the user_level - important for free users specially
    #--------------------------------------------------------------------------------------------------------
    redis_key_daily_reports_generated = f'num_today_{userid}'

    dt = datetime.datetime.now()
    secs_to_midnight = ((24 - dt.hour - 1) * 60 * 60) + ((60 - dt.minute - 1) * 60) + (60 - dt.second)


    daily_allowed = config.num_daily_opp_reports_allowed_by_level.get(user_level, 0)
    # G19: guard the first-report-of-day branch so a daily=0 tier cannot slip one through.
    if daily_allowed <= 0 and not data.get('is_admin'):
        update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, 'DR report publish fail daily=0 ')
        return jsonify({'publish_dr_report':'daily_limit_reached','limit':daily_allowed})
    # Atomic INCR closes the read-then-set TOCTOU where two concurrent publishes
    # (double-click / two tabs) both read the same count and both slipped past the
    # cap. INCR-first means a rejected attempt still consumes a count, but that can
    # only happen at/over the cap, where every attempt is rejected anyway.
    num = redis_client2.incr(redis_key_daily_reports_generated)
    if num == 1 or redis_client2.ttl(redis_key_daily_reports_generated) < 0:
        redis_client2.expire(redis_key_daily_reports_generated, secs_to_midnight)
    if num > daily_allowed:
        update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'DR report publish fail num={num} ')
        return jsonify({'publish_dr_report':'daily_limit_reached','limit':daily_allowed})


    # generate title and slug for this post -
    title,slug=generate_blog_title_slug(resourceID,symbol,date,days_hold,years,config.category_date_range_report)


    #--------------------------------------------------------------------------------------------------------
    # add to queue for blog creation to the webserver which is running a flask service called bloq_queue.py
    #--------------------------------------------------------------------------------------------------------

    hostname = socket.gethostname()

    # url = f'{config.blog_queue_server}report/{resourceID}/{symbol}/{date}/{days_hold}/{years}/{base_year}/{zero_last_year}/{category}/{userid}/{user_level}/{title}/{slug}'
    # 12/21/2023 - some forex pairs have / in the title.  custom reports failed with 404 - found out from top10 generation that I place - and - for title and slug - it fixed it
    url = f'{config.blog_queue_server}report/{resourceID}/{symbol}/{date}/{days_hold}/{years}/{base_year}/{zero_last_year}/{category}/{userid}/{user_level}/-/-'

    
    
    if hostname != 'afshin-VirtualBox': # can't send to queue when on dev server
        try:
            response = requests.get(url, timeout=5)
            with open('add_to_blog_queue.log', 'a') as f: f.write(f'{response.status_code}-{response.reason}-url={url}\n')
        except Exception as e:
            # TW2: blog_queue_server is a TW1 component (WordPress side); failures must
            # not block the portfolio-add path that runs after this block.
            with open('add_to_blog_queue.log', 'a') as f: f.write(f'EXC-{e}-url={url}\n')

    # logcollection
    activity_txt = f'rID={resourceID} symbol={symbol} date={date} days_hold={days_hold} years={years} base_year={base_year} title={title}'
    update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'DR report publish num={num}  {activity_txt}')

    # portfolio id was already resolved above (pid) for the refresh/duplicate check

    num_shares = config.initial_shares

    if selected_portfolio[0] == '&':  # if its an autotrading portfolio, initial number of shares should be 1
        num_shares = 1

    resourceID = resolve_resource_id(symbol, resourceID)  # fix wrong group when ticker was manually typed

    date_range_report_dict = {

        'publishDate' : datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%S'), # date published is only set when its first created
        'resourceID'  : resourceID,
        'portfolioID' : pid,
        'symbol'      : symbol,
        'date'        : date,
        'days_hold'   : days_hold,
        'years'       : years,
        'slug'        : slug,      # this same slug should be generated by the blog wordpress processor in create_report.py 3/12/2023
        'direction'   : dir,
        'sharpe_ratio': sharpe_ratio,
        'num_shares'  : num_shares,
        'note'        : '',
        'sm_post'     : 'np',         # valuses are 'np':not posted    'del': posted and deleted  'pos':posted
        'status'      : '0'  # using this to allow user to checkbox to mark a opportunity in a portfolio for attention or followup  - initially its 0 or 1 but later 2, 3, 4, ...
    }
    # Analytics year (2026-12): a report saved under an explicitly chosen analytics year keeps
    # that year (int) so the rendered report, its charts and its signed Wave Viewer link use the
    # same release. Absent = the omitted-year default (every record saved before the selector).
    if _analytics().explicit:
        date_range_report_dict['analytics_year'] = _analytics().year

    
    #------------------------------------------------------------------
    # storing reports published user
    # existing_reports_list/key_exists were already fetched above for the refresh check;
    # is_refresh was False to get here, so this is definitely a new record.
    if key_exists:
        if len(existing_reports_list)>0:
            max_item = max(existing_reports_list, key=lambda x: x['dr_id'])
            dr_id = max_item['dr_id']+1
        else:
            dr_id=1
    else:
        dr_id = 0                  # this is the initial id number - it will keep incrementing

    date_range_report_dict['dr_id']=dr_id # add the id key to the dictionary with the new dr_id

    existing_reports_list.append(date_range_report_dict) # add the properties of the new report to the list

    redis_client2.set(redis_key_user_reports,json.dumps(existing_reports_list)) # set the list to the new list on redis

    # ── Render the static HTML report on the WEB tier ──
    # The output lives at /var/www/tradewave/r/{slug}/ on the web box; on a
    # split web/app deployment the appserver can't write there, so it POSTs
    # to the web tier's /internal/render_report and the web tier renders
    # locally. On dev (single box) webserver_ip=localhost so this is just a
    # loopback HTTP call. Background thread keeps the user response instant.
    _dr_report_render_async(date_range_report_dict, token, title, slug)

    # Return the URL even though render hasn't completed - the file will exist
    # by the time the user navigates to it.
    report_url = f"{config.tw2_public_url.rstrip('/')}/r/{slug}/"

    # print(existing_reports_list)
    return jsonify({'publish_dr_report':'success', 'report_url': report_url})
#---------------------------------------------------------------------------------------------------
# Powers the wave viewer's stateful "Remind me" pill: is this exact pattern (symbol+date+
# days_hold+years) saved in ANY of the user's portfolios? Pattern-scoped on purpose - unlike
# the publish dedup (check_for_duplicates), which is portfolio-scoped. Returns the found
# portfolio's NAME (for the pill tooltip / already-set dialog) plus the record's slug and
# publishDate so the client can rebuild the Google Calendar event dicts without re-publishing.
#---------------------------------------------------------------------------------------------------
@app.route('/dr_report_exists/<string:symbol>/<string:date>/<string:days_hold>/<string:years>', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def dr_report_exists(symbol, date, days_hold, years):

    token  = request.args.get("token")
    data   = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid = data['user']

    raw     = redis_client2.get(f'user_reports_{userid}')
    reports = json.loads(raw) if raw is not None else []

    # str() on days_hold/years matches check_for_duplicates' string semantics while
    # tolerating any historical records that stored them as ints.
    matches = [d for d in reports if d['symbol'] == symbol and d['date'] == date
               and str(d['days_hold']) == days_hold and str(d['years']) == years]
    if not matches:
        return jsonify({'dr_report_exists': False})

    # Prefer a copy whose Google events were actually created (multi-portfolio copies
    # of the same pattern are otherwise interchangeable). gc_events_created is stamped
    # by /dr_report_mark_gc_events below; absent = saved but no events (e.g. the Plus
    # icon path, or a bell click whose Google popup was abandoned).
    match = next((d for d in matches if d.get('gc_events_created')), matches[0])

    # portfolioID -> name; id 0 = the default 'main' (may predate the names key)
    portfolio_name = 'main'
    raw_names = redis_client2.get(f'user_portfolios_{userid}')
    if raw_names is not None:
        portfolio_name = next((p['name'] for p in json.loads(raw_names) if p['id'] == match['portfolioID']), 'main')

    return jsonify({'dr_report_exists': True, 'gc_events': bool(match.get('gc_events_created')),
                    'portfolio_name': portfolio_name, 'dr_id': match.get('dr_id', -1),
                    'slug': match.get('slug', ''), 'publishDate': match.get('publishDate', None)})
#---------------------------------------------------------------------------------------------------
# Stamps gc_events_created (ISO UTC) on every saved record matching the pattern identity
# (all portfolio copies - they are the same pattern). Called by the React clients right
# after a successful Google Calendar insert (the Remind me bell and the AddGC dialog);
# dr_report_exists reads it so the pill only claims "Reminder set" when events were
# actually created. Absent key = never created (includes all pre-2026-07-08 records).
# The stamp is never cleared: we cannot see deletions made inside Google Calendar, so
# clearing would only ever fabricate certainty we don't have.
#---------------------------------------------------------------------------------------------------
@app.route('/dr_report_mark_gc_events/<string:symbol>/<string:date>/<string:days_hold>/<string:years>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def dr_report_mark_gc_events(symbol, date, days_hold, years):

    token  = request.args.get("token")
    data   = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid = data['user']

    redis_key = f'user_reports_{userid}'
    raw       = redis_client2.get(redis_key)
    reports   = json.loads(raw) if raw is not None else []

    stamped = 0
    now_iso = datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%S')
    for d in reports:
        if d['symbol'] == symbol and d['date'] == date and str(d['days_hold']) == days_hold and str(d['years']) == years:
            d['gc_events_created'] = now_iso
            stamped += 1

    if stamped:
        redis_client2.set(redis_key, json.dumps(reports))

    return jsonify({'dr_report_mark_gc_events': stamped})
#---------------------------------------------------------------------------------------------------
# start writing an AI article for the newsroom by placing it on the writing queue
#---------------------------------------------------------------------------------------------------
@app.route('/write_article_queue/<string:resourceID>/<string:symbol>/<string:date>/<string:days>/<string:years>/<string:direction>/<string:userid>/<string:publish_date>', methods=['POST'])
@check_for_token
def write_article_queue(resourceID, symbol, date, days, years, direction, userid, publish_date):

    token = request.args.get("token")
    data  = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid = data['user']



    url = f'{config.blog_queue_server}write_news_article/{resourceID}/{symbol}/{date}/{days}/{years}/{direction}/{userid}/{publish_date}'

    try:
        response = requests.get(url, timeout=10)

    except Exception:
        logging.exception("write_article_queue: blog_queue unreachable")
        return jsonify({
            "status": "failed",
            "reason": "blog_queue unreachable"
        }), 503

    # Must be valid JSON
    try:
        pdata = response.json()
    except Exception:
        return jsonify({
            "status": "failed",
            "reason": f"Invalid response from blog_queue: HTTP {response.status_code}"
        }), 502

    # Check message field
    if pdata.get("message") != "queued" and pdata.get("message") != "updated_existing":
        return jsonify({
            "status": "failed",
            "reason": pdata.get("reason", "blog_queue returned failure")
        }), 500

    # Success
    return jsonify({"status": "queued"})
#------------------------------------------------------------------------------------------------------------------   
# send all of opportunities in this folder without an article to the queue for AI article writing and publishing
#------------------------------------------------------------------------------------------------------------------   
#------------------------------------------------------------------------------------------------------------------   
# send all opportunities in this portfolio without an article AND not in the queue
# to the AI article queue for a given publish_date
#------------------------------------------------------------------------------------------------------------------   
@app.route('/article_folder_workflow/<int:portfolio_id>/<string:publish_date>', methods=['POST'])
@check_for_token
def article_folder_workflow(portfolio_id, publish_date):
    """
    Batch operation:
      For the given portfolio_id, look at all saved opportunities.
      For each one:
        - if it ALREADY has an article -> skip
        - if it is ALREADY queued       -> skip
        - else                          -> queue it for article generation on publish_date.
    """


    token = request.args.get("token")
    data   = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid = data['user']

    # ------------------------------------------------------------------
    # 1) Get the list of reports for this portfolio, with article flags
    #    IMPORTANT: call the *function* dr_report_list, not via HTTP.
    # ------------------------------------------------------------------
    # articleToggle = 1 => dr_report_list populates:
    #   o['article_exists'], o['article_queued'], o['article_publish_date'], etc.
    resp = dr_report_list(portfolio_id, articleToggle=1)


    # dr_report_list is a Flask view, so resp is a Response object.
    # If it isn't 200, blow up so we SEE it.
    if resp.status_code != 200:
        raise RuntimeError(f"dr_report_list failed: HTTP {resp.status_code}, body={resp.get_data(as_text=True)[:300]}")

    payload = resp.get_json()
    if payload is None:
        raise RuntimeError("dr_report_list returned no JSON")

    reports_list = payload.get("reports_list")
    if reports_list is None:
        raise RuntimeError("dr_report_list JSON missing 'reports_list'")

    # ------------------------------------------------------------------
    # 2) Walk the opportunities, queue the ones that are white
    # ------------------------------------------------------------------
    queued_count       = 0
    skipped_has_article = 0
    skipped_is_queued   = 0

    for o in reports_list:
        # defensive sanity checks – if these are missing, you WANT a crash
        rID   = o['resourceID']
        sym   = o['symbol']
        sdate = o['date']
        days  = o['days_hold']
        years = o['years']

        # If article already exists: skip (blue)
        if o.get('article_exists'):
            skipped_has_article += 1
            continue

        # If already queued: skip (orange)
        if o.get('article_queued'):
            skipped_is_queued += 1
            continue

        # White row: no article, not queued => queue it
        queue_url = (
            f"{config.blog_queue_server}"
            f"write_news_article/{rID}/{sym}/{sdate}/{days}/{years}/{userid}/{publish_date}"
        )

        print(f"[article_folder_workflow] QUEUE -> {queue_url}")

        # Let errors from requests bubble if things are really broken
        resp2 = requests.get(queue_url, timeout=10)

        # Log full response for debugging
        text_preview = resp2.text[:300]
        print(f"[article_folder_workflow] RESP {resp2.status_code}: {text_preview}")

        # Hard fail on non-200
        if resp2.status_code != 200:
            raise RuntimeError(
                f"blog_queue write_news_article failed "
                f"for {sym} {sdate} {days} {years}: HTTP {resp2.status_code} body={text_preview}"
            )

        pdata = resp2.json()
        # You said you were fine with always returning "queued" from blog_queue.
        # If you still have 'queued_new' or 'updated_existing', normalize them there.
        msg = pdata.get("message")
        if msg not in ("queued", "queued_new", "updated_existing"):
            raise RuntimeError(
                f"blog_queue returned unexpected message '{msg}' "
                f"for {sym} {sdate} {days} {years}: {pdata}"
            )

        queued_count += 1

    # ------------------------------------------------------------------
    # 3) Happy path – explicit counts so you can see in React / console
    # ------------------------------------------------------------------
    return jsonify({
        "status": "queued",
        "queued": queued_count,
        "skipped_existing": skipped_has_article,
        "skipped_queued": skipped_is_queued,
        "total": len(reports_list),
    })
#-----------------------------------------------------------------------------------------------------------
# create an Article prompt for the passed opportunity
# to create an article, it has to post an action to blog_queue.py service on web server 
# this is called from portfolio manager - icons to initiate publishing an article is only available to AM
#-----------------------------------------------------------------------------------------------------------
@app.route('/article_prompt/<string:resourceID>/<string:symbol>/<string:date>/<string:days_hold>/<string:years>/<string:userid>/<string:mode>/<string:note>', methods=['GET'])
@check_for_token
def article_prompt(resourceID, symbol, date, days_hold, years, userid, mode, note):
    """
    MODE SEMANTICS:
      - mode = "0": Synchronous article prompt generation (used by UI to preview prompt).
      - mode = "1": DEPRECATED.
                    Originally: Perplexity/Tavily research + prompt returned synchronously.
                    Now: still routed through blog_queue like mode 0, but should be phased out.
      - mode = "2": FULL ASYNC ARTICLE GENERATION.
                    Does NOT expect article_html back synchronously.
                    Instead, it delegates to start_article_workflow, which enqueues a
                    background job via blog_queue/article_processor.
    """

    # SEC-H3 - IDOR fix - derive userid from JWT, not URL. Mirrors the
    # article_publish/article_delete pattern. Admins may keep the URL value
    # so they can run prompt/load on another user's article-in-progress.
    token = request.args.get("token")
    data_jwt = jwt.decode(
        token, app.config['SECRET_KEY'],
        algorithms=['HS256'],
        audience='tw2-appserver',
        issuer='tw2-web',
    )
    jwt_userid = str(data_jwt['user'])
    if data_jwt.get('is_admin', False):
        userid = str(userid)
    else:
        if str(userid) != jwt_userid:
            logging.warning(
                "article_prompt: URL userid override user=%s url_userid=%s ip=%s ua=%s",
                jwt_userid, userid,
                request.headers.get("X-Forwarded-For", request.remote_addr),
                request.headers.get("User-Agent", "-"),
            )
        userid = jwt_userid

    # -------------------------
    # MODE 2 → async workflow
    # -------------------------
    if mode == "2":
        # Use the seasonal pattern start date as publish_date for now.
        # This calls the *internal* start_article_workflow function, which in turn
        # talks to blog_queue and pushes the job onto news_article_queue.
        return start_article_workflow(resourceID, symbol, date, days_hold, years, userid, date)

    # -------------------------
    # MODES 0, 1, and "hero" → existing synchronous blog_queue behavior
    # -------------------------
    # TW2: encode user-controlled `note` to prevent SSRF/path injection.
    safe_note = _urlquote(str(note), safe='')
    url = f'{config.blog_queue_server}article_prompt/{resourceID}/{symbol}/{date}/{days_hold}/{years}/{userid}/{mode}/{safe_note}'
    print('\n\n\n url=', url, '\n\n\n\n')

    try:
        response = requests.get(url, timeout=30)
    except Exception:
        logging.exception("article_prompt: blog_queue unreachable")
        return jsonify({"message": "failed", "reason": "upstream unreachable"}), 502
    try:
        pdata = response.json()
    except Exception:
        logging.exception("article_prompt: invalid JSON from blog_queue")
        return jsonify({"message": "failed", "reason": "upstream returned invalid response"}), 502

    # HERO MODE: just return status message
    if mode == "hero":
        return jsonify({
            "message": pdata.get("message", "failed"),
            "reason": pdata.get("reason", "")
        })

    # If blog_queue failed, bubble it up
    if pdata.get("message") == "failed":
        return jsonify({
            "message": "failed",
            "reason": pdata.get("reason", "article_prompt failed in blog_queue")
        }), 500

    # --------------- MODES 0 & 1: article_prompt ---------------
    # Mode 1 is deprecated but still allowed to behave like mode 0 here.
    prompt = pdata.get("prompt")
    if not prompt:
        return jsonify({
            "message": "failed",
            "reason": "Expected article_prompt from blog_queue but none returned"
        }), 500

    return jsonify({
        "message": "success",
        "article_prompt": prompt
    })
    



#-----------------------------------------------------------------------------------------------------------
# publishes an Article for the passed opportunity
# to create an article, it has to post an action to blog_queue.py service on web server 
# this is called from portfolio manager - icons to initiate publishing an article is only available to AM
# has to be posted because of size of the html article 
#-----------------------------------------------------------------------------------------------------------
@app.route('/article_publish/<string:resourceID>/<string:symbol>/<string:date>/<string:days_hold>/<string:years>/<string:direction>/<string:userid>', methods=['POST'])
@check_for_token
def article_publish(resourceID, symbol, date, days_hold, years, direction, userid):
    # TW2: IDOR fix - derive userid from JWT, not URL. Admins may publish for
    # another user; that path is gated on is_admin.
    token = request.args.get("token")
    data_jwt = jwt.decode(
        token, app.config['SECRET_KEY'],
        algorithms=['HS256'],
        audience='tw2-appserver',
        issuer='tw2-web',
    )
    jwt_userid = str(data_jwt['user'])
    if data_jwt.get('is_admin', False):
        # admins may publish for another user - keep the URL value as-is
        userid = str(userid)
    else:
        userid = jwt_userid

    article_html = request.get_data(as_text=True)

    # print('article_html=',article_html,'\n\n\n\n\n')

    url = f"{config.blog_queue_server}article_publish_bq"
    payload = {
        "resource_id": resourceID,
        "symbol": symbol,
        "date": date,
        "days": days_hold,
        "years": years,
        "direction":direction,
        "userid": userid,
        "article_html": article_html,
    }

    headers = {"Content-Type": "application/json; charset=utf-8"}
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=60)
    except Exception:
        logging.exception("article_publish: blog_queue unreachable")
        return jsonify({"publish_article": "upstream unreachable"}), 502

    try:
        data = resp.json()
    except Exception:
        logging.exception("article_publish: blog_queue returned non-JSON")
        return jsonify({"publish_article": "invalid upstream response"}), 502

    return jsonify({
        "post_id":     data.get("post_id"),
        "status_code": data.get("status_code"),
        "slug":        data.get("slug"),
        "publish_article": data.get("reason"),
    })
#---------------------------------------------------------------------------------------------------
@app.route('/article_delete/<string:resourceID>/<string:symbol>/<string:date>/<string:days>/<string:years>/<string:userid>', methods=['POST'])
@check_for_token
def article_delete(resourceID, symbol, date, days, years, userid):
    """
    Proxy delete request to blog_queue.

    All real logic (queue removal + HTML article delete) is handled
    in blog_queue.delete_article_bq.
    """

    token = request.args.get("token")
    data  = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid = data['user']   # override any URL userid with JWT userid

    payload = {
        "resource_id": resourceID,
        "symbol": symbol,
        "date": date,
        "days": days,
        "years": years,
        "userid": userid,
    }

    url = f"{config.blog_queue_server}delete_article_bq"

    try:
        resp = requests.post(url, json=payload, timeout=20)
    except Exception:
        # blog_queue unreachable
        logging.exception("article_delete: blog_queue unreachable")
        return jsonify({
            "status": "failed",
            "reason": "blog_queue unreachable"
        }), 503

    # Pass through blog_queue's response as-is (but with a sane error if it's not JSON)
    try:
        pdata = resp.json()
    except Exception:
        return jsonify({
            "status": "failed",
            "reason": f"Invalid response from blog_queue: HTTP {resp.status_code}"
        }), 502

    # No extra smart logic here: blog_queue owns semantics ("deleted_from_queue", "deleted_article", etc.)
    return jsonify(pdata), resp.status_code
#---------------------------------------------------------------------------------------------------
@app.route('/article_load/<string:resourceID>/<string:symbol>/<string:date>/<string:days>/<string:years>/<string:userid>', methods=['GET'])
@check_for_token
def article_load(resourceID, symbol, date, days, years, userid):

    # SEC-H3 - IDOR fix - derive userid from JWT, not URL. Mirrors the
    # article_publish/article_delete pattern. Admins may keep the URL
    # value so they can load another user's article-in-progress.
    token = request.args.get("token")
    data_jwt = jwt.decode(
        token, app.config['SECRET_KEY'],
        algorithms=['HS256'],
        audience='tw2-appserver',
        issuer='tw2-web',
    )
    jwt_userid = str(data_jwt['user'])
    if data_jwt.get('is_admin', False):
        userid = str(userid)
    else:
        if str(userid) != jwt_userid:
            logging.warning(
                "article_load: URL userid override user=%s url_userid=%s ip=%s ua=%s",
                jwt_userid, userid,
                request.headers.get("X-Forwarded-For", request.remote_addr),
                request.headers.get("User-Agent", "-"),
            )
        userid = jwt_userid

    # Build correct URL to blog_queue (webserver)
    # NOTE: your route on webserver is /article_load_bq/<params...>
    url = (
        f"{config.blog_queue_server}"
        f"article_load_bq/{resourceID}/{symbol}/{date}/{days}/{years}/{userid}"
    )

    print(f"\n\n[APPSERVER] article_load -> calling: {url}\n")

    # Call webserver
    try:
        response = requests.get(url, timeout=30)
    except Exception:
        logging.exception("article_load: blog_queue unreachable")
        return jsonify({
            "found": False,
            "reason": "blog_queue unreachable",
        }), 502

    # Decode webserver response
    try:
        pdata = response.json()
    except Exception:
        logging.exception("article_load: invalid JSON from blog_queue")
        return jsonify({
            "found": False,
            "reason": "invalid JSON returned by blog_queue",
        }), 500

    # Forward status from webserver
    # If the content-service returned 404, propagate it
    status_code = response.status_code

    # Add trace to log
    # print(f"[APPSERVER] article_load result ({status_code}): {pdata}")

    # Return same structure to UI
    return jsonify(pdata), status_code
#---------------------------------------------------------------------------------------------------
@app.route('/get_news_home_url/', methods=['GET'])
@check_for_token
def get_news_home_url():
    """
    UI → appserver → blog_queue (webserver)
    Returns: { "news_home": "<full URL to the news home>" }
    """

    try:
        # Call blog queue
        url = f"{config.blog_queue_server}get_news_home_url/"
        resp = requests.get(url, timeout=10)

        if not resp.ok:
            return jsonify({
                "ok": False,
                "error": f"blog_queue returned {resp.status_code}"
            }), 500

        data = resp.json()

        print('data=',data)

        return jsonify({
            "ok": True,
            "news_home_url": data.get("news_home_url")
        })

    except Exception:
        logging.exception("get_news_home_url: failure")
        return jsonify({
            "ok": False,
            "error": "internal error"
        }), 500



#---------------------------------------------------------------------------------------------------
# get security price by day - save it in redis - used by dr_report_list
# seconds_expire is the number of seconds between now and 6:30PM tomorrow
#---------------------------------------------------------------------------------------------------
def get_security_price(resourceID,symbol,date): # need today_date to calculate expiration for tomorrow at 6PM

    redis_key_security_price_by_date = 'spbd_'+resourceID+'_'+symbol+'_'+date
    price = redis_client.get(redis_key_security_price_by_date)
    return_date = date # this is returned as the date of the price

    if price is None:
    
        token = request.args.get("token")
        resourceFolder = get_resource_folder_from_token(token, resourceID)

        exchange = config.exchange_mapping[resourceID] # should return US for nasdaq or sp500
        fn_csv = config.csv_folder+exchange+'/'+symbol+'.csv'

        # df = pd.read_csv(fn_csv) # load the csv data
        df = get_symbol_csv(symbol,exchange)  # new way to getting the csv 7/21/2025

        # handle case where get_symbol_csv returns a string error instead of DataFrame
        if not isinstance(df, pd.DataFrame) or df.shape[0] == 0:
            return 0, date

        d0 = date
        dates_list = list(df['date'])

        last_date_in_csv  = df['date' ].iloc[-1]
        last_price_in_csv = df['close'].iloc[-1]

        if date > last_date_in_csv:
            return_date = last_date_in_csv
            price       = last_price_in_csv
            seconds_expire = config.spdd_active_expire_time # this is expire seconds when the end date is active - 
        else:
            seconds_expire = config.spbd_static_expire_time # this is expire seconds when the row is found and has a price vs active 
            while d0 not in dates_list:
                d0 = inc_date_day(d0, 1)

            df = df[df['date']==d0]
            if df.shape[0] > 1: return 0,'multiple'  # returned mutliple rows - should not happen
            price = df['close'].iloc[0]

        redis_client.set(redis_key_security_price_by_date, json.dumps(price))
        redis_client.expire(redis_key_security_price_by_date, seconds_expire) 

    return float(price),return_date  # return date is the date that the price was pickedup at in the csv
#---------------------------------------------------------------------------------------------------
# Add this helper function at the top of your file or in a utilities module
# returns both queue status and publish date
def check_article_queue_publish_date(resource_id, symbol, date, days, years):
    """
    Check if an article matching the given parameters exists in the Redis queue.
    Returns True if found, False otherwise.
    """
    try:
        # Get all items from the queue (LRANGE 0 -1 gets all items)
        queue_items = redis_client3.lrange(config.NEWS_QUEUE_NAME, 0, -1)
        
        if not queue_items:
            return False, None
        
        # Search through queue items for a match
        for item in queue_items:
            try:
                entry = json.loads(item)

                # Match on key fields: resource_id, symbol, date, days, years
                if (entry.get('resource_id') == str(resource_id) and
                    entry.get('symbol', '').upper() == symbol.upper() and
                    entry.get('date') == date and
                    entry.get('days') == str(days) and
                    entry.get('years') == str(years)):
                    article_publish_date = entry.get('article_publish_date')

                    # print('ppppppppppppppppp',article_publish_date)
                    return True, article_publish_date
                    
            except json.JSONDecodeError:
                continue  # Skip malformed entries
                
        return False, None
        
    except Exception as e:
        print(f"Error checking article queue: {e}")
        return False, None
#---------------------------------------------------------------------------------------------------
# returns a list of reports this user has published
# using redis as a database - redis_client2
# its now portfolio enteries but old names are still in effect
# article toggle is for news articles and only toggled on by authorized people 
# when toggle is on, then this route will check if news articles exists for each saved pattern and return it
#---------------------------------------------------------------------------------------------------    
def fetch_article_status(resource_id, symbol, date, days, years):
    """Get a saved pattern's article status from the blog-queue box over HTTP
    (config.blog_queue_server). That box's Redis db3 is local-only, so we ask its
    /article_status endpoint rather than connecting to its Redis directly. Never
    raises: on any failure returns an all-empty status so dr_report_list degrades
    to 'no article info' instead of 500ing the whole report list."""
    blank = {'article_exists': False, 'article_queued': False, 'article_publish_date': None,
             'has_article': False, 'article_title': None, 'article_url': None,
             'article_dek': None, 'article_published': None, 'article_tone': None,
             'article_website_id': None}
    base = (getattr(config, 'blog_queue_server', '') or '').rstrip('/')
    if not base:
        return blank
    import urllib.parse as _ul
    url = (f"{base}/article_status/{_ul.quote(str(resource_id))}/{_ul.quote(str(symbol))}/"
           f"{_ul.quote(str(date))}/{_ul.quote(str(days))}/{_ul.quote(str(years))}")
    try:
        r = requests.get(url, timeout=2.5)
        if r.status_code == 200:
            d = r.json()
            return {k: d.get(k, blank[k]) for k in blank}
    except Exception as e:
        print(f"fetch_article_status: {e}")
    return blank


@app.route('/dr_report_list/<int:portfolio_id>/<int:articleToggle>', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def dr_report_list(portfolio_id,articleToggle): # get the list of reports from redis and returns a list of dictionaries
    
    token           = request.args.get("token")
    today_date      = datetime.datetime.now().strftime("%Y-%m-%d")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key_user_reports = f'user_reports_{userid}' # this is a json version of a list of dictionaries
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)


    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'dr_report_list redis_key={redis_key_user_reports}')
    

    if redis_user_reports_list is not None: 
        redis_user_reports_list = json.loads(redis_user_reports_list)
        # print(redis_user_reports_list)
    else:
        redis_user_reports_list=[]

    # first filter the opp list by the portfolio id passed:
    reports_list_by_portfolio = [d for d in redis_user_reports_list if d.get("portfolioID") == portfolio_id]

    # print(reports_list_by_portfolio)
    
    # 

    for o in reports_list_by_portfolio:
        rID   = o['resourceID']
        sym   = o['symbol']
        sdate = o['date']
        days  = o['days_hold']
        if o.get('record_type') == 'holding':
            # Imported holdings have no purchase price or seasonal exit. Quote the
            # current closing price for the legacy portfolio value columns only.
            # The UI marks their return and original study fields unavailable.
            quote_response = getStockLastPrice(rID, sym)
            quote = (quote_response.get_json() or {}).get('StockLastPrice') or [0, 0]
            o['price1'] = float(quote[1]) if len(quote) == 2 and quote[1] else 0
            o['current_price_date'] = quote[0] if len(quote) == 2 else None
            o['gain_loss'] = 0
            o['article_exists'] = False
            o['article_queued'] = False
            o['article_publish_date'] = None
            continue
        # Check if Redis article exists
        if articleToggle == 1:
            # article status now comes from the blog-queue box over HTTP (its db3 is
            # local-only); fetch_article_status never raises, so the list never 500s.
            art = fetch_article_status(rID, sym, sdate, days, o.get('lookback_years') or o.get('years'))
            o['article_exists']       = art['article_exists']
            o['article_queued']       = art['article_queued']
            o['article_publish_date'] = art['article_publish_date']
        else:
            o['article_exists'] = False
            o['article_queued'] = False
            o['article_publish_date'] = None

        edate = inc_date_day(sdate, int(days))   

        # for some reason - have to check again after Jan 8 again 12/30/2024
        edate = inc_date_day(edate, -1)       

        # print('*************************************************',rID,sym,sdate,edate)

        price1,rdate1=get_security_price(rID,sym,sdate)
        price2,rdate2=get_security_price(rID,sym,edate)

        # if symbol is not traded, get_seucirty_price returns 0

        if price1 == 0 or price2 == 0:
            o['price1'] = 0
            o['gain_loss'] = 0
        else:
            gain_loss = 100 * (price2-price1)/price1
            o['price1'] = price1
            o['gain_loss'] = gain_loss

        # -----------------  ARTICLE METADATA (from fetch_article_status above) -----------------
        if articleToggle == 1:
            o["has_article"]        = art.get("has_article", False)
            o["article_title"]      = art.get("article_title")
            o["article_url"]        = art.get("article_url")
            o["article_dek"]        = art.get("article_dek")
            o["article_published"]  = art.get("article_published")
            o["article_tone"]       = art.get("article_tone")
            o["article_website_id"] = art.get("article_website_id")


    return jsonify({'reports_list':reports_list_by_portfolio})
#---------------------------------------------------------------------------------------------------
# using dr_id as the primary key to update the num_shares of the opportunity in the list 
@app.route('/update_number_of_shares/<string:num_shares>/<int:portfolioID>/<string:dr_id>', methods=['POST'])
@check_for_token
def update_number_of_shares(num_shares,portfolioID,dr_id): # use slug as an identifier for which saved report to update

    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key_user_reports = f'user_reports_{userid}' # this is a json version of a list of dictionaries
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)

    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'Update_num_shares portfolioID={portfolioID} dr_id={dr_id} num={num_shares}')
    

    if redis_user_reports_list is None:
        return jsonify({'update_number_of_shares':'none'})

    # load the list
    redis_user_reports_list = json.loads(redis_user_reports_list)
    # get the list index with the slug=slug
    # use the list index to update num_shares and then load it back to redis db=2
    idx = [i for i, d in enumerate(redis_user_reports_list) if redis_user_reports_list[i]["dr_id"] == int(dr_id) and redis_user_reports_list[i]["portfolioID"] == portfolioID]
    if len(idx) != 1:  # unknown/stale dr_id - never fall through to list[-1]
        return jsonify({'update_number_of_shares':'not_found'})
    i = idx[0]
    # now we have the index of the opportunity to update
    redis_user_reports_list[i]['num_shares']=num_shares
    # set the opp list to the new listed after updating the num_shares
    redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list)) # set the list to the new list on redis

    return jsonify({'update_number_of_shares':'success'})
#---------------------------------------------------------------------------------------------------
# update status of the opportunity - default is 0 - no status - 1 would be stat1 - could also be other numbers
# this implements colored marking for user to mark an opportunity for reminder or any reason
# using dr_id as the primary key to update the status of the opportunity in the list 
#---------------------------------------------------------------------------------------------------
@app.route('/update_status/<string:status>/<int:portfolioID>/<string:dr_id>', methods=['POST'])
@check_for_token
def update_status(status,portfolioID,dr_id): # use slug as an identifier for which saved report to update
    
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key_user_reports = f'user_reports_{userid}' # this is a json version of a list of dictionaries
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)

    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'Update_status portfolioID={portfolioID} dr_id={dr_id} status={status}')


    if redis_user_reports_list is None:
        return jsonify({'update_status':'none'})

    # load the list
    redis_user_reports_list = json.loads(redis_user_reports_list)

    # for item in redis_user_reports_list:
    #     print(type(item['dr_id']) )


    # get the list index with the slug=slug
    # use the list index to update status and then load it back to redis db=2
    idx = [i for i, d in enumerate(redis_user_reports_list) if redis_user_reports_list[i]["dr_id"] == int(dr_id) and redis_user_reports_list[i]["portfolioID"] == portfolioID]

    if len(idx) != 1:  # unknown/stale dr_id - never fall through to list[-1]
        return jsonify({'update_status':'not_found'})
    i = idx[0]

    # now we have the index of the opportunity to update
    redis_user_reports_list[i]['status']=status
    # set the opp list to the new listed after updating the num_shares
    redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list)) # set the list to the new list on redis

    return jsonify({'update_status':'success'})

#---------------------------------------------------------------------------------------------------
# derive a report's slug from its stored fields, for legacy user_reports_* records that predate
# the 'slug' key (or auto-populated autotrading records that never got one). Used only for
# reference-counting a slug before physically deleting it (dr_report_remove) - never for
# rendering. Mirrors the same generate_blog_title_slug/create_title_slug path dr_report_publish
# used to build the slug in the first place, so a legacy record still counts as an owner.
#---------------------------------------------------------------------------------------------------
def _record_slug(record):
    if record.get('record_type') == 'holding':
        return None
    slug = record.get('slug')
    if slug:
        return slug
    try:
        _title, derived_slug = generate_blog_title_slug(
            record['resourceID'], record['symbol'], record['date'],
            record['days_hold'], record['years'], config.category_date_range_report,
        )
        return derived_slug
    except Exception:
        logging.exception("_record_slug: could not derive slug for legacy record dr_id=%s", record.get('dr_id'))
        return None

#---------------------------------------------------------------------------------------------------
# removes a report from the user's list of reports in redisk
# when dr_id = -1 remove all
# need to also put a delete on the queue on the webserver to remove the report
#---------------------------------------------------------------------------------------------------
@app.route('/dr_report_remove/<string:dr_id>', methods=['POST'])
@check_for_token
def dr_report_remove(dr_id): # get the list of reports from redis and returns a list of dictionaries

    token = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    num_removed     = 0

    redis_key_user_reports = f'user_reports_{userid}' # this is a json version of a list of dictionaries
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)

    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'dr_report_remove dr_id={dr_id}')
  

    if redis_user_reports_list is not None: 
        redis_user_reports_list = json.loads(redis_user_reports_list)
        if dr_id == '-1': # remove all
            num_removed = len(redis_user_reports_list)
            redis_user_reports_list=[]
        else:

            rec_to_del = [d for d in redis_user_reports_list if d['dr_id'] == int(dr_id)]
            if not rec_to_del:  # unknown/stale dr_id (double-click delete) - nothing to remove
                return jsonify({'num_removed': 0})
            slug = _record_slug(rec_to_del[0])  # legacy records may predate the 'slug' key
            # if there is a social media post for this record delete it here
            if rec_to_del[0].get("sm_post") == "pos":
                try:
                    opp_del_social_media(slug)
                except Exception as e:
                    logging.exception("opp_del_social_media failed slug=%s", slug)
            # Vestigial TW1 blog_queue ping — must not block the user delete.
            hostname = socket.gethostname()
            if hostname != 'afshin-VirtualBox' and config.blog_queue_server and slug:
                try:
                    requests.get(f'{config.blog_queue_server}delreport/{userid}/{slug}', timeout=5)
                except Exception as e:
                    with open('add_to_blog_queue.log', 'a') as f:
                        f.write(f'DELREPORT-QUEUE-EXC-{e}-slug={slug}\n')
            # remove it from the user reports list
            redis_user_reports_list = [d for d in redis_user_reports_list if d['dr_id'] != int(dr_id)]
            num_removed = 1

            # Reference-counted deletion (bug fix): the slug is GLOBAL - deterministic from
            # resourceID+symbol+date+days_hold+years, not scoped to a user - so two different
            # users (or the same user in two different portfolios) can end up owning the
            # identical slug. The old code called /internal/delete_report unconditionally here,
            # so user A removing a pattern silently deleted user B's still-saved report. Only
            # physically delete the rendered files once NO record anywhere still references
            # this slug: count this user's own post-removal list, then SCAN (not KEYS - same
            # idiom as ops/migrate/tw1_export.py's export_redis) every other user_reports_*
            # key in redis db2.
            if slug:
                other_owners = sum(1 for d in redis_user_reports_list if _record_slug(d) == slug)
                for key in redis_client2.scan_iter(match='user_reports_*', count=500):
                    key_str = key.decode() if isinstance(key, bytes) else key
                    if key_str == redis_key_user_reports:
                        continue  # this user's post-removal list is already counted above
                    try:
                        other_user_list = json.loads(redis_client2.get(key) or b'[]')
                    except Exception:
                        logging.exception("dr_report_remove: could not parse %s during ref-count scan", key_str)
                        continue
                    other_owners += sum(1 for d in other_user_list if _record_slug(d) == slug)

                if other_owners > 0:
                    logging.info("dr_report_remove: kept slug=%s (%d other owner(s) remain)", slug, other_owners)
                else:
                    logging.info("dr_report_remove: deleted slug=%s (no owners remain)", slug)
                    # Remove the static HTML on the web tier (where /var/www/tradewave/r/ lives).
                    try:
                        web_host = config.webserver_ip or 'localhost'
                        requests.post(
                            f'http://{web_host}:5500/internal/delete_report',
                            headers={'X-Service-Key': config.SERVICE_API_KEY},
                            json={'slug': slug},
                            timeout=5,
                        )
                    except Exception as e:
                        with open('add_to_blog_queue.log', 'a') as f:
                            f.write(f'DELREPORT-WEB-EXC-{e}-slug={slug}\n')

    else:
        redis_user_reports_list=[]


    redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list)) # set the list to the new list on redis
    
    return jsonify({'num_removed':num_removed})
#---------------------------------------------------------------------------------------------------    
@app.route('/get_user_portfolio_names', methods=['GET'])
@check_for_token
def get_user_portfolio_names():

    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']
    ipv4            = get_remote_address()

    redis_key_user_portfolio_names = f'user_portfolios_{userid}' # this is a json version of a list of dictionaries
    redis_user_portfolio_names_list = redis_client2.get(redis_key_user_portfolio_names)

    user_portfolios = [{'id':0, 'name':'main'}] # default portfolio

    if redis_user_portfolio_names_list is not None:
        user_portfolios = json.loads(redis_user_portfolio_names_list)
    else:
        redis_client2.set(redis_key_user_portfolio_names,json.dumps(user_portfolios)) # save the default 0:'main' portfolio name

    logging.warning("get_user_portfolio_names userid=%s ip=%s num_portfolios=%s", userid, ipv4, len(user_portfolios))

    return jsonify({'portfolio_names_list':user_portfolios})
#---------------------------------------------------------------------------------------------------
@app.route('/add_user_portfolio_name/<string:portfolio_name>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def add_user_portfolio_name(portfolio_name): # use slug as an identifier for which saved report to update

    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key_user_portfolio_names = f'user_portfolios_{userid}' # this is a json version of a list of dictionaries
    redis_user_portfolio_names_list = redis_client2.get(redis_key_user_portfolio_names)

    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'add_user_portfolio_name name={portfolio_name}')
  

    if redis_user_portfolio_names_list is not None: 
        user_portfolios = json.loads(redis_user_portfolio_names_list)
    else:
        user_portfolios = [{'id':0, 'name':'main'}] # this should not happend because this entry was added in get_protfolios ...

    if any(d["name"] == portfolio_name for d in user_portfolios): # its a duplicate
        return jsonify({'portfolio_names_list':'duplicate'})

    # G6: enforce the per-tier portfolio cap (the default 'main' counts as 1). Admins bypass.
    user_level     = str(data.get('user_level', '1'))
    max_portfolios = config.num_portfolios_allowed_by_level.get(user_level, 0)
    if not data.get('is_admin') and len(user_portfolios) >= max_portfolios:
        return jsonify({'portfolio_names_list':'limit_reached','limit':max_portfolios})

    new_id = max(user_portfolios, key=lambda x: x["id"])["id"] + 1 # new id is 1 larger than the largest id
    port_dict = {'id':new_id,'name':portfolio_name}
    
    user_portfolios.append(port_dict)

    # print('..................user_portfolios=',user_portfolios)

    redis_client2.set(redis_key_user_portfolio_names,json.dumps(user_portfolios)) # save the default 0:'main' portfolio name

    return jsonify({'portfolio_names_list':user_portfolios,'new_portfolio':port_dict})
#---------------------------------------------------------------------------------------------------
@app.route('/edit_user_portfolio_name/<string:old_name>/<string:new_name>', methods=['POST'])
@check_for_token
def edit_user_portfolio_name(old_name,new_name): # use slug as an identifier for which saved report to update

    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key_user_portfolio_names = f'user_portfolios_{userid}' # this is a json version of a list of dictionaries
    redis_user_portfolio_names_list = redis_client2.get(redis_key_user_portfolio_names)

    # print(old_name,new_name)

    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'edit_user_portfolio_name old_name={old_name} new_name={new_name}')
  

    if redis_user_portfolio_names_list is not None: 
        user_portfolios = json.loads(redis_user_portfolio_names_list)
    else:
        user_portfolios = [{'id':0, 'name':'main'}] # this should not happend because this entry was added in get_protfolios ...


    for p in user_portfolios:
        if p['name'] != 'main' and p['name'] == old_name:
            p['name'] = new_name
            break

    redis_client2.set(redis_key_user_portfolio_names,json.dumps(user_portfolios)) # save the default 0:'main' portfolio name

    return jsonify({'portfolio_names_list':user_portfolios})
#---------------------------------------------------------------------------------------------------
@app.route('/del_user_portfolio_name/<string:portfolio_name>', methods=['POST'])
@check_for_token
def del_user_portfolio_name(portfolio_name): # use slug as an identifier for which saved report to update
    


    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']
    portfolio_id    = get_id_from_portfolio_name(userid,portfolio_name)

    redis_key_user_portfolio_names = f'user_portfolios_{userid}' # this is a json version of a list of dictionaries
    redis_user_portfolio_names_list = redis_client2.get(redis_key_user_portfolio_names)

    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'del_user_portfolio_name name={portfolio_name}')


    if redis_user_portfolio_names_list is not None: 
        user_portfolios = json.loads(redis_user_portfolio_names_list)
    else:
        user_portfolios = [{'id':0, 'name':'main'}] # this should not happend because this entry was added in get_protfolios ...

    id = -1
    for p in user_portfolios:
        if p['name'] != 'main' and p['name'] == portfolio_name:
            
            user_portfolios.remove(p) # remove this user's portfolio id = p['id]
            # print('\n\n removing portfolio id=',id,'\n\n')
            break
  
    redis_client2.set(redis_key_user_portfolio_names,json.dumps(user_portfolios)) # save the default 0:'main' portfolio name
    #------------------------------------------------------------
    # also remove all reports with this portfolioid
    #------------------------------------------------------------
    redis_key_user_reports = f'user_reports_{userid}' # this is a json version of a list of dictionaries
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)

    if redis_user_reports_list is not None: 
        redis_user_reports_list = json.loads(redis_user_reports_list)

        redis_user_reports_list = [d for d in redis_user_reports_list if d['portfolioID'] != portfolio_id]

        redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list))
    
    return jsonify({'portfolio_names_list':user_portfolios})

#---------------------------------------------------------------------------------------------------
# WATCHLIST ROUTES
# Redis key: user_watchlists_{userid} -> JSON list of dicts: [{name, resourceId, resourceName, isDefault}, ...]
# Redis key: user_watchlist_items_{userid}_{name} -> JSON list of symbol strings: ["AAPL", "MSFT", ...]
#---------------------------------------------------------------------------------------------------
WATCHLIST_NAME_MAX_LENGTH = 64


@app.route('/get_user_watchlist_names', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def get_user_watchlist_names():
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key = f'user_watchlists_{userid}'
    raw = redis_client2.get(redis_key)
    watchlists = json.loads(raw) if raw else []

    return jsonify({'watchlist_names_list': watchlists})
#---------------------------------------------------------------------------------------------------
@app.route('/get_user_watchlist_items/<string:name>', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def get_user_watchlist_items(name):
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key = f'user_watchlist_items_{userid}_{name}'
    raw = redis_client2.get(redis_key)
    items = json.loads(raw) if raw else []

    return jsonify({'watchlist_items': items})
#---------------------------------------------------------------------------------------------------
@app.route('/add_user_watchlist_name/<string:name>/<string:resourceId>/<string:resourceName>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def add_user_watchlist_name(name, resourceId, resourceName):
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']
    user_level      = str(data.get('user_level', '1'))
    name            = name.strip()

    if not name or len(name) > WATCHLIST_NAME_MAX_LENGTH:
        return jsonify({
            'watchlist_names_list': 'invalid_name',
            'message': f'Watchlist names are limited to {WATCHLIST_NAME_MAX_LENGTH} characters',
        })

    max_allowed = config.num_watchlists_allowed_by_level.get(user_level, 0)

    redis_key = f'user_watchlists_{userid}'
    raw = redis_client2.get(redis_key)
    watchlists = json.loads(raw) if raw else []

    if len(watchlists) >= max_allowed:
        return jsonify({'watchlist_names_list': 'limit_reached'})

    if any(w['name'] == name for w in watchlists):
        return jsonify({'watchlist_names_list': 'duplicate'})

    is_default = len(watchlists) == 0  # first watchlist becomes default
    new_wl = {'name': name, 'resourceId': resourceId, 'resourceName': resourceName, 'isDefault': is_default, 'addToSecurities': False}
    watchlists.append(new_wl)
    redis_client2.set(redis_key, json.dumps(watchlists))

    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4, country_code, zip, f'add_watchlist name={name}')

    return jsonify({'watchlist_names_list': watchlists, 'new_watchlist': new_wl})
#---------------------------------------------------------------------------------------------------
@app.route('/edit_user_watchlist_name/<string:old_name>/<string:new_name>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def edit_user_watchlist_name(old_name, new_name):
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']
    new_name        = new_name.strip()

    if not new_name or len(new_name) > WATCHLIST_NAME_MAX_LENGTH:
        return jsonify({
            'watchlist_names_list': 'invalid_name',
            'message': f'Watchlist names are limited to {WATCHLIST_NAME_MAX_LENGTH} characters',
        })

    redis_key = f'user_watchlists_{userid}'
    raw = redis_client2.get(redis_key)
    watchlists = json.loads(raw) if raw else []

    if any(w['name'] == new_name and w['name'] != old_name for w in watchlists):
        return jsonify({'watchlist_names_list': 'duplicate'})

    for w in watchlists:
        if w['name'] == old_name:
            w['name'] = new_name
            break

    redis_client2.set(redis_key, json.dumps(watchlists))

    # rename the items key too
    old_items_key = f'user_watchlist_items_{userid}_{old_name}'
    new_items_key = f'user_watchlist_items_{userid}_{new_name}'
    raw_items = redis_client2.get(old_items_key)
    if raw_items:
        redis_client2.set(new_items_key, raw_items)
        redis_client2.delete(old_items_key)

    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4, country_code, zip, f'edit_watchlist old={old_name} new={new_name}')

    return jsonify({'watchlist_names_list': watchlists})
#---------------------------------------------------------------------------------------------------
@app.route('/del_user_watchlist_name/<string:name>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def del_user_watchlist_name(name):
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key = f'user_watchlists_{userid}'
    raw = redis_client2.get(redis_key)
    watchlists = json.loads(raw) if raw else []

    watchlists = [w for w in watchlists if w['name'] != name]

    # delete items for that watchlist
    items_key = f'user_watchlist_items_{userid}_{name}'
    redis_client2.delete(items_key)

    redis_client2.set(redis_key, json.dumps(watchlists))

    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4, country_code, zip, f'del_watchlist name={name}')

    return jsonify({'watchlist_names_list': watchlists})
#---------------------------------------------------------------------------------------------------
@app.route('/set_default_watchlist/<string:name>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def set_default_watchlist(name):
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key = f'user_watchlists_{userid}'
    raw = redis_client2.get(redis_key)
    watchlists = json.loads(raw) if raw else []

    for w in watchlists:
        w['isDefault'] = (w['name'] == name)

    redis_client2.set(redis_key, json.dumps(watchlists))

    return jsonify({'watchlist_names_list': watchlists})
#---------------------------------------------------------------------------------------------------
@app.route('/set_watchlist_add_to_securities/<string:name>/<string:value>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def set_watchlist_add_to_securities(name, value):
    token      = request.args.get("token")
    data       = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid     = data['user']
    redis_key  = f'user_watchlists_{userid}'
    raw        = redis_client2.get(redis_key)
    watchlists = json.loads(raw) if raw else []

    for w in watchlists:
        if w['name'] == name:
            w['addToSecurities'] = (value == 'true')

    redis_client2.set(redis_key, json.dumps(watchlists))
    return jsonify({'watchlist_names_list': watchlists})
#---------------------------------------------------------------------------------------------------
@app.route('/add_user_watchlist_item/<string:watchlist_name>/<string:symbol>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def add_user_watchlist_item(watchlist_name, symbol):
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']
    user_level      = str(data.get('user_level', '1'))

    max_items = config.num_watchlist_items_allowed_by_level.get(user_level, 0)

    items_key = f'user_watchlist_items_{userid}_{watchlist_name}'
    raw = redis_client2.get(items_key)
    items = json.loads(raw) if raw else []

    symbol = symbol.strip().upper()
    raw_watchlists = redis_client2.get(f'user_watchlists_{userid}')
    watchlists = json.loads(raw_watchlists) if raw_watchlists else []
    watchlist = next((w for w in watchlists if w['name'] == watchlist_name), None)
    exchange = config.exchange_mapping.get(str(watchlist.get('resourceId'))) if watchlist else None
    if not exchange:
        return jsonify({'watchlist_items': 'invalid_watchlist', 'message': 'Select a valid watchlist'})
    if not symbol or not _exact_security_name(exchange, symbol):
        return jsonify({'watchlist_items': 'invalid_symbol', 'message': f'{symbol} not found in this market'})

    if symbol in items:
        return jsonify({'watchlist_items': 'duplicate'})

    if len(items) >= max_items:
        return jsonify({'watchlist_items': 'limit_reached'})

    items.append(symbol)
    redis_client2.set(items_key, json.dumps(items))

    return jsonify({'watchlist_items': items})
#---------------------------------------------------------------------------------------------------
@app.route('/del_user_watchlist_item/<string:watchlist_name>/<string:symbol>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def del_user_watchlist_item(watchlist_name, symbol):
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    items_key = f'user_watchlist_items_{userid}_{watchlist_name}'
    raw = redis_client2.get(items_key)
    items = json.loads(raw) if raw else []

    symbol = symbol.upper()
    items = [s for s in items if s != symbol]
    redis_client2.set(items_key, json.dumps(items))

    return jsonify({'watchlist_items': items})
#---------------------------------------------------------------------------------------------------
@app.route('/detect_symbols_group/<string:encoded_symbols>', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def detect_symbols_group(encoded_symbols):
    import base64
    try:
        decoded = base64.b64decode(encoded_symbols).decode('utf-8')
        symbols = [s.strip().upper() for s in decoded.split(',') if s.strip()]
    except Exception:
        return jsonify({'error': 'invalid_encoding'})

    if len(symbols) == 0:
        return jsonify({'error': 'no_symbols'})

    # The CSV importer in the UI accepts at most 500 unique symbols.
    symbols = list(dict.fromkeys(symbols))
    if len(symbols) > 500:
        return jsonify({'error': 'too_many_symbols'})

    # load symbol sets for each resource group (redis-cached: this used to re-read
    # every market CSV on every call)
    group_matches = []
    for rid, csv_path in config.available_resources_path.items():
        try:
            cache_key = f'group_symbols_{rid}'
            cached = redis_client.get(cache_key)
            if cached is not None:
                csv_symbols = set(json.loads(cached))
            else:
                df = pd.read_csv(csv_path)
                csv_symbols = set(df['symbols'].dropna().astype(str).str.upper())
                redis_client.set(cache_key, json.dumps(sorted(csv_symbols)), ex=config.stock_metadata_expire_time)
            matched = [s for s in symbols if s in csv_symbols]
            if len(matched) > 0:
                group_matches.append({
                    'resource_id': rid,
                    'resource_name': config.available_resources.get(rid, ''),
                    'match_count': len(matched),
                    'matched_symbols': matched
                })
        except Exception:
            continue

    if len(group_matches) == 0:
        return jsonify({'error': 'no_matches'})

    # sort by match count descending - best match first
    group_matches.sort(key=lambda g: g['match_count'], reverse=True)

    best = group_matches[0]
    valid_symbols = best['matched_symbols']
    try:
        valid_symbols = supplement_us_symbols(
            symbols,
            valid_symbols,
            config.exchange_mapping.get(str(best['resource_id']), ''),
            lambda: load_us_symbol_codes(requests, config.EOD_token, redis_client),
        )
    except USCatalogUnavailable:
        # Fail closed so the client cannot import a partial watchlist silently.
        return jsonify({'error': 'symbol_catalog_unavailable'})
    invalid_symbols = [s for s in symbols if s not in valid_symbols]

    return jsonify({
        'detected_group': {'resource_id': best['resource_id'], 'resource_name': best['resource_name']},
        'valid_symbols': valid_symbols,
        'invalid_symbols': invalid_symbols,
        'all_groups': [{'resource_id': g['resource_id'], 'resource_name': g['resource_name'], 'match_count': g['match_count']} for g in group_matches]
    })
#---------------------------------------------------------------------------------------------------
@app.route('/bulk_add_watchlist_items/<string:watchlist_name>/<string:encoded_symbols>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def bulk_add_watchlist_items(watchlist_name, encoded_symbols):
    import base64
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']
    user_level      = str(data.get('user_level', '1'))

    max_items = config.num_watchlist_items_allowed_by_level.get(user_level, 0)

    try:
        decoded = base64.b64decode(encoded_symbols).decode('utf-8')
        symbols = [s.strip().upper() for s in decoded.split(',') if s.strip()]
    except Exception:
        return jsonify({'error': 'invalid_encoding'})

    items_key = f'user_watchlist_items_{userid}_{watchlist_name}'
    raw = redis_client2.get(items_key)
    items = json.loads(raw) if raw else []

    added = 0
    skipped_dup = 0
    skipped_limit = 0

    for sym in symbols:
        if sym in items:
            skipped_dup += 1
            continue
        if len(items) >= max_items:
            skipped_limit += len(symbols) - symbols.index(sym) - skipped_dup
            break
        items.append(sym)
        added += 1

    redis_client2.set(items_key, json.dumps(items))

    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4, country_code, zip, f'bulk_add_watchlist name={watchlist_name} added={added}')

    return jsonify({
        'watchlist_items': items,
        'watchlist_name': watchlist_name,
        'added_count': added,
        'skipped_duplicate': skipped_dup,
        'skipped_limit': skipped_limit
    })

#---------------------------------------------------------------------------------------------------
# PUBLISHED SECURITIES LISTS (admin-managed, available to users by level)
# Redis key: tw_published_lists -> JSON list of dicts
#---------------------------------------------------------------------------------------------------
@app.route('/get_published_lists', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def get_published_lists():
    token = request.args.get("token")
    data = jwt.decode(
        token, app.config['SECRET_KEY'],
        algorithms=['HS256'],
        audience='tw2-appserver',
        issuer='tw2-web',
    )
    userid = data['user']
    user_level = str(data.get('user_level', '1'))

    raw = redis_client2.get('tw_published_lists')
    all_lists = json.loads(raw) if raw else []

    is_admin = bool(data.get('is_admin', False)) or userid in config.admin_userids

    # filter by access level - admins see all
    if is_admin:
        visible = all_lists
    else:
        visible = [pl for pl in all_lists if user_level in pl.get('access_levels', []) and pl.get('enabled', True)]

    return jsonify({'published_lists': visible, 'is_admin': is_admin})

#---------------------------------------------------------------------------------------------------
@app.route('/create_published_list', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def create_published_list():
    token = request.args.get("token")
    data = jwt.decode(
        token, app.config['SECRET_KEY'],
        algorithms=['HS256'],
        audience='tw2-appserver',
        issuer='tw2-web',
    )
    userid = data['user']

    # TW2: data['user'] is a UUID; admin_userids is the legacy WP integer list.
    # Trust the LTK is_admin claim first; keep the legacy list as a fallback.
    if not (data.get('is_admin', False) or userid in config.admin_userids):
        return jsonify({'error': 'not_authorized'}), 403

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "bad_json"}), 400
    name = body.get('name', '').strip()
    resource_id = str(body.get('resource_id', ''))
    symbols = body.get('symbols', [])
    access_levels = body.get('access_levels', list(config.level_access_hierarchy.keys()))

    if not name or not resource_id:
        return jsonify({'error': 'missing_fields'})

    raw = redis_client2.get('tw_published_lists')
    all_lists = json.loads(raw) if raw else []

    if any(pl['name'] == name for pl in all_lists):
        return jsonify({'error': 'duplicate_name'})

    new_list = {
        'name': name,
        'resource_id': resource_id,
        'resource_name': config.available_resources.get(resource_id, ''),
        'symbols': [s.strip().upper() for s in symbols if s.strip()],
        'access_levels': access_levels,
        'enabled': True,
        'created_by': userid,
        'order': len(all_lists)
    }

    all_lists.append(new_list)
    redis_client2.set('tw_published_lists', json.dumps(all_lists))

    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4, country_code, zip, f'create_published_list name={name}')

    return jsonify({'published_lists': all_lists})

#---------------------------------------------------------------------------------------------------
@app.route('/update_published_list', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def update_published_list():
    token = request.args.get("token")
    data = jwt.decode(
        token, app.config['SECRET_KEY'],
        algorithms=['HS256'],
        audience='tw2-appserver',
        issuer='tw2-web',
    )
    userid = data['user']

    if not (data.get('is_admin', False) or userid in config.admin_userids):
        return jsonify({'error': 'not_authorized'}), 403

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "bad_json"}), 400
    name = body.get('name', '')
    updates = body.get('updates', {})

    raw = redis_client2.get('tw_published_lists')
    all_lists = json.loads(raw) if raw else []

    found = False
    for pl in all_lists:
        if pl['name'] == name:
            if 'symbols' in updates:
                pl['symbols'] = [s.strip().upper() for s in updates['symbols'] if s.strip()]
            if 'access_levels' in updates:
                pl['access_levels'] = updates['access_levels']
            if 'enabled' in updates:
                pl['enabled'] = updates['enabled']
            if 'new_name' in updates:
                pl['name'] = updates['new_name'].strip()
            found = True
            break

    if not found:
        return jsonify({'error': 'not_found'})

    redis_client2.set('tw_published_lists', json.dumps(all_lists))
    return jsonify({'published_lists': all_lists})

#---------------------------------------------------------------------------------------------------
@app.route('/delete_published_list/<string:name>', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def delete_published_list(name):
    token = request.args.get("token")
    data = jwt.decode(
        token, app.config['SECRET_KEY'],
        algorithms=['HS256'],
        audience='tw2-appserver',
        issuer='tw2-web',
    )
    userid = data['user']

    if not (data.get('is_admin', False) or userid in config.admin_userids):
        return jsonify({'error': 'not_authorized'}), 403

    raw = redis_client2.get('tw_published_lists')
    all_lists = json.loads(raw) if raw else []
    all_lists = [pl for pl in all_lists if pl['name'] != name]
    redis_client2.set('tw_published_lists', json.dumps(all_lists))

    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4, country_code, zip, f'delete_published_list name={name}')

    return jsonify({'published_lists': all_lists})

#---------------------------------------------------------------------------------------------------
# USER SECURITIES GROUP PREFERENCES
# Redis key: user_securities_prefs_{userid} -> JSON dict
#---------------------------------------------------------------------------------------------------
@app.route('/get_securities_prefs', methods=['GET'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def get_securities_prefs():
    token = request.args.get("token")
    data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid = data['user']

    redis_key = f'user_securities_prefs_{userid}'
    raw = redis_client2.get(redis_key)
    prefs = json.loads(raw) if raw else {'hidden_groups': [], 'enabled_published': []}
    prefs.setdefault('hidden_published', [])
    prefs['securities_tip_seen'] = bool(redis_client2.get(f'user_securities_tip_seen_{userid}'))

    return jsonify({'securities_prefs': prefs})

#---------------------------------------------------------------------------------------------------
@app.route('/acknowledge_securities_tip', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def acknowledge_securities_tip():
    data = jwt.decode(request.args.get('token'), app.config['SECRET_KEY'],
                      algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    redis_client2.set(f'user_securities_tip_seen_{data["user"]}', '1')
    return jsonify({'securities_tip_seen': True})

#---------------------------------------------------------------------------------------------------
@app.route('/set_securities_prefs', methods=['POST'])
@check_for_token
@limiter.limit(config.rate_limit_general[0])
@limiter.limit(config.rate_limit_general[1])
@limiter.limit(config.rate_limit_general[2])
@limiter.limit(config.rate_limit_general[3])
def set_securities_prefs():
    token = request.args.get("token")
    data = jwt.decode(
        token, app.config['SECRET_KEY'],
        algorithms=['HS256'],
        audience='tw2-appserver',
        issuer='tw2-web',
    )
    userid = data['user']

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "bad_json"}), 400
    prefs = {
        'hidden_groups': body.get('hidden_groups', []),
        'enabled_published': body.get('enabled_published', []),
        'hidden_published': body.get('hidden_published', [])
    }

    redis_key = f'user_securities_prefs_{userid}'
    redis_client2.set(redis_key, json.dumps(prefs))

    return jsonify({'securities_prefs': prefs})

#---------------------------------------------------------------------------------------------------
# using dr_id as the primary key for this user to update the num_shares of the opportunity in the list
@app.route('/get_note/<int:dr_id>', methods=['GET'])
@check_for_token
def get_note(dr_id): # use dr_id as an identifier for which saved report to update


    # print(dr_id)

    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key_user_reports = f'user_reports_{userid}' # this is a json version of a list of dictionaries
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)

    # print(redis_user_reports_list)

    if redis_user_reports_list is None:
        return jsonify({'note':'missing opp'})

    # load the list
    redis_user_reports_list = json.loads(redis_user_reports_list)

    # get the list index with the slug=dr_id
    # use the list index to update num_shares and then load it back to redis db=2
    idx = [i for i, d in enumerate(redis_user_reports_list) if redis_user_reports_list[i]["dr_id"] == dr_id]
    if len(idx) != 1:  # unknown/stale dr_id - never fall through to list[-1]
        return jsonify({'note':'missing opp'})
    i = idx[0]
    # now we have the index of the opportunity
    if 'note' in redis_user_reports_list[i]:
        note=redis_user_reports_list[i]['note']
    else:
        note = ''
    
    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'get_note dr_id={dr_id} note={note}')


    # redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list)) # set the list to the new list on redis

    return jsonify({'note':note})
#---------------------------------------------------------------------------------------------------
# using slug as the primary key to update the num_shares of the opportunity in the list 
@app.route('/save_note/<string:note>/<int:dr_id>', methods=['POST'])
@check_for_token
def save_note(note,dr_id): # use dr_id as an identifier for which saved opp to update



    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key_user_reports = f'user_reports_{userid}' # this is a json version of a list of dictionaries
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)


    if redis_user_reports_list is None:
        return jsonify({'update_note':'missing opp'})

    # load the list
    redis_user_reports_list = json.loads(redis_user_reports_list)
    # get the list index with the dr_id=dr_id
    # use the list index to update num_shares and then load it back to redis db=2
    idx = [i for i, d in enumerate(redis_user_reports_list) if redis_user_reports_list[i]["dr_id"] == dr_id]
    if len(idx) != 1:  # unknown/stale dr_id - never fall through to list[-1]
        return jsonify({'update_note':'missing opp'})
    i = idx[0]
    # now we have the index of the opportunity to update
    if note == '-': note = '' # its passed with a - so rest api doesnt fail
    redis_user_reports_list[i]['note']=note
    # set the opp list to the new listed after updating the num_shares
    redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list)) # set the list to the new list on redis

    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    ipv4 = get_remote_address()
    update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'save_note dr_id={dr_id} note={note}')


    return jsonify({'update_note':'saved'})
#---------------------------------------------------------------------------------------------------
# send this opp to social media
#---------------------------------------------------------------------------------------------------
@app.route('/opp_to_social_media/<string:note>/<string:slug>', methods=['POST'])
@check_for_token
def opp_to_social_media(note,slug): # use slug as an identifier for which saved opp to update

    # with open('/home/flask/appserver/appserver/test.txt', 'a') as file: file.write('b3' + '\n')

    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key_user_reports = f'user_reports_{userid}' # this is a json version of a list of dictionaries
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)

    

    if redis_user_reports_list is None:
        return jsonify({'opp_to_social_media':'missing opp'})

    # load the list
    redis_user_reports_list = json.loads(redis_user_reports_list)



    # get the list index with the slug=slug
    # use the list index to update num_shares and then load it back to redis db=2
    idx = [i for i, d in enumerate(redis_user_reports_list) if redis_user_reports_list[i]["slug"] == slug]
    if len(idx) != 1:  # unknown/stale slug - never fall through to list[-1]
        return jsonify({'opp_to_social_media':'missing opp'})
    i = idx[0]
    # now we have the index of the opportunity to send to social media - its i

    resourceID   = redis_user_reports_list[i]['resourceID']
    symbol       = redis_user_reports_list[i]['symbol']
    date         = redis_user_reports_list[i]['date']
    days_hold    = redis_user_reports_list[i]['days_hold']
    years        = redis_user_reports_list[i]['years']
    slug         = redis_user_reports_list[i]['slug']
    dir          = redis_user_reports_list[i]['direction']
    sharpe_ratio = redis_user_reports_list[i]['sharpe_ratio']
    # note         = redis_user_reports_list[i]['note']
    # if note == '':note='-' # otherwise empty note makes the call fail
    #--------------------------------------------------------------------------------------------------------
    # set the field to 'pos'  means posted   
    #--------------------------------------------------------------------------------------------------------
    redis_user_reports_list[i]['sm_post']='pos'
    if note == '-': note = '' # its passed with a - so rest api doesnt fail
    redis_user_reports_list[i]['note']=note
    # set the opp list to the new listed after updating the sm_post field
    redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list)) # set the list to the new list on redis

    #--------------------------------------------------------------------------------------------------------
    # add to queue for blog creation to the webserver which is running a flask service called bloq_queue.py
    #--------------------------------------------------------------------------------------------------------

    hostname = socket.gethostname()

    if hostname != 'afshin-VirtualBox': # can't send to queue when on dev server
        if note == '':note = '-'
        url = f'{config.blog_queue_server}am_dr_sm/{resourceID}/{symbol}/{date}/{days_hold}/{years}/{userid}/{slug}/{dir}/{sharpe_ratio}/{note}'
        response=requests.get(url, timeout=10)  # comment this out if its on the dev because it doesn't have access to config.blog_queue_server
        # print('response from posting afshin dr reporrt',response.status_code,response.reason)


    return jsonify({'opp_to_social_media':'success'})
#---------------------------------------------------------------------------------------------------
# del this opp to social media
#---------------------------------------------------------------------------------------------------
@app.route('/opp_del_social_media/<string:slug>', methods=['POST'])
@check_for_token
def opp_del_social_media(slug): # use slug as an identifier for which saved opp to update

    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key_user_reports = f'user_reports_{userid}' # this is a json version of a list of dictionaries
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)


    if redis_user_reports_list is None:
        return jsonify({'opp_del_social_media':'missing opp'})

    # load the list
    redis_user_reports_list = json.loads(redis_user_reports_list)
    # get the list index with the slug=slug
    # use the list index to update num_shares and then load it back to redis db=2
    idx = [i for i, d in enumerate(redis_user_reports_list) if redis_user_reports_list[i]["slug"] == slug]
    if len(idx) != 1:  # unknown/stale slug - never fall through to list[-1]
        return jsonify({'opp_del_social_media':'missing opp'})
    i = idx[0]
    # now we have the index of the opportunity to send to social media - its i


    resourceID   = redis_user_reports_list[i]['resourceID']
    symbol       = redis_user_reports_list[i]['symbol']
    date         = redis_user_reports_list[i]['date']
    days_hold    = redis_user_reports_list[i]['days_hold']
    years        = redis_user_reports_list[i]['years']
    slug         = redis_user_reports_list[i]['slug']
    dir          = redis_user_reports_list[i]['direction']
    sharpe_ratio = redis_user_reports_list[i]['sharpe_ratio']
    # note         = redis_user_reports_list[i]['note'] # note is now passed by the rest api
    
    #--------------------------------------------------------------------------------------------------------
    # set the field to 'del'  means post is being deleted and marked as deleted   
    #--------------------------------------------------------------------------------------------------------
    redis_user_reports_list[i]['sm_post']='del'
    # set the opp list to the new listed after updating the sm_post field
    redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list)) # set the list to the new list on redis

    #--------------------------------------------------------------------------------------------------------
    # add to queue for blog creation to the webserver which is running a flask service called bloq_queue.py
    #--------------------------------------------------------------------------------------------------------

    hostname = socket.gethostname()

    if hostname != 'afshin-VirtualBox': # can't send to queue when on dev server
        url = f'{config.blog_queue_server}am_dr_sm_del/{resourceID}/{symbol}/{date}/{days_hold}/{years}/{userid}/{slug}/{dir}/{sharpe_ratio}'
        response=requests.get(url, timeout=10)
        # print('response from deleting afshin dr report',response.status_code,response.reason)


    return jsonify({'opp_to_social_media':'success'})

#-------------------------------------------------------------------------------------------------
# get key1 and key2 from keyprovider
def get_keys(): # get key1 and key2 from keystore url
    response = requests.get(config.keystoreURL, timeout=10)
    json = response.json()
    key1 = json['key1']
    key2 = json['key2']

    return key1,key2
#---------------------------------------------------------------------------------------------------
# returns first_name,last_name,email by reading ump data
#-----------------------------------------------------------------------------------------------------
def get_user_name_and_email_ump(userid):
    _,key2 = get_keys()
    url = f'{config.wordpress_url}?ihc_action=api-gate&ihch={key2}&action=user_get_details&uid={userid}'
    response = requests.get(url, timeout=10)
    d = response.json()

    first_name = d['response']['first_name']
    last_name  = d['response']['last_name']
    email      = d['response']['user_email']
    
    return(first_name,last_name,email)

#-----------------------------------------------------------------------------------------------------
# return user_level and user_leve3l_name by reading ump data
# it only returns the largest membership (largest level number) if there are multiple
#-----------------------------------------------------------------------------------------------------
def get_user_memberships_ump(userid):
    _,key2 = get_keys()
    url = f'{config.wordpress_url}?ihc_action=api-gate&ihch={key2}&action=get_user_levels&uid={userid}'
    response = requests.get(url, timeout=10)
    d = response.json()
    membership_keys = d['response'].keys()

    largest_membership = '0'
    for m in membership_keys:
        if m > largest_membership:
            largest_membership = m

    # largest membership is the level we'll use for this user
    tmp=d['response'][largest_membership]  

    user_level = largest_membership
    user_level_name =  d['response'][largest_membership]['level_slug']    

    return(user_level,user_level_name)
    
#-----------------------------------------------------------------------------------------------------


#---------------------------------------------------------------------------------------------------
# purpose is to create an easy name -> group_id  dictionary for use in other functions
# creates 2 dictionaries 1) tt_ groups - a user can subscribe to only 1 of tt_ group - defines daily email format
#                           tt groups are 12 flags showing which of 12 markets to include in the email flag for all = 
#                           000000000000
#                        2) other users can have any number of them
#                            group_names:

#                                subscriber
#                                free
#                                basic_monthly
#                                basic_yearly
#                                premium_monthly
#                                premium_yearly
#                                elite_monthly
#                                elite_yearly
#                                corporate
#-----------------------------------------------------------------------------------------------------
# add group to a user by group_name
#-----------------------------------------------------------------------------------------------------
def add_group_to_user_by_group_name(group_name,subscriber_id):
    # get group_id from group_name
    _,dict_ot = get_email_groups()
    # check if group_name is a key in returned dict_ot
    if group_name in dict_ot:
        group_id = dict_ot[group_name]
        # add group membership for the user
        assign_subscriber_to_a_group(subscriber_id,group_id)
        return f'group_name {group_name} added for subscriber_id:{subscriber_id}'
    else:
        return f"group_name {group_name} doesn't exist in dict_ot"

#-----------------------------------------------------------------------------------------------------
# get all groups from mailerlite and put it in 1 dictionary 
#-----------------------------------------------------------------------------------------------------
def get_email_groups():
    client = MailerLite.Client({'api_key': config.mailerlite_token })
    response = client.groups.list(limit=100, page=1, sort='name')

    dict_groups = {} # all the other groups

    for g in response['data']:
       
            name = g['name'] # strip tt_ - the name has to be tt_ in mailerlite to seperate from other groups
            g_id = g['id']
            dict_groups[name]=g_id


    return dict_groups
#---------------------------------------------------------------------------------------------------
# add a new subscriber to mailerlite
#---------------------------------------------------------------------------------------------------
def add_to_mailerlite(first_name,last_name,email):

    # print('xxxxx',first_name,last_name,email,group_id_user_level,group_id_initial_opt_in)

    email_subscriber_id=0

    client = MailerLite.Client({'api_key': config.mailerlite_token })
    response = client.subscribers.create(email, fields={'name': first_name, 'last_name': last_name}, ip_address='', optin_ip='')
    email_subscriber_id = response['data']['id']

    return email_subscriber_id
#---------------------------------------------------------------------------------------------------
# finds subscriber by email, and updates first and lastname
def update_subscriber(email,first_name,last_name):

    client = MailerLite.Client({'api_key': config.mailerlite_token })
    response = client.subscribers.update(email, fields={'name': first_name, 'last_name': last_name}, ip_address='', optin_ip='')
    
    return response
#-----------------------------------------------------------------------------------------------------
def delete_subscriber(subscriber_id):
    client = MailerLite.Client({'api_key': config.mailerlite_token })
    response = client.subscribers.delete(subscriber_id)
    # response = client.subscribers.forget(subscriber_id) # forget will remove all the old groups
    return response
#-----------------------------------------------------------------------------------------------------
# get the user's email groups from mailerlite
#-----------------------------------------------------------------------------------------------------
def get_subscriber(email):
    client = MailerLite.Client({'api_key': config.mailerlite_token })
    response = client.subscribers.get(email)

    # print('\n\n\nresponse from get_subscriber=',response,'\n\n')

    first_name = response['data']['fields']['name'] 
    last_name = response['data']['fields']['last_name']
    groups_response = response['data']['groups']
    
    groups = []
    for g in groups_response:
        groups.append({'name':g['name'],'id':g['id']})

    return first_name,last_name,groups    

#---------------------------------------------------------------------------------------------------
def assign_subscriber_to_a_group(subscriber_id,group_id):

    client = MailerLite.Client({'api_key': config.mailerlite_token })
    response = client.subscribers.assign_subscriber_to_group(int(subscriber_id), int(group_id))
    return response
    # print('assign to group response = ',response)
#---------------------------------------------------------------------------------------------------
def unassign_subscriber_from_a_group(subscriber_id,group_id):

    client = MailerLite.Client({'api_key': config.mailerlite_token })
    response = client.subscribers.unassign_subscriber_from_group(int(subscriber_id), int(group_id))
    return response
    # print('unassign from group response = ',response)
#---------------------------------------------------------------------------------------------------
# this is envoked everytime settings window is opened.  first_time it creates records in redis & mailerlite
# everytime it checks if ump data has changed compared to redis - if it has, data is updated in redis & mailerlite
#
# emails are changed to be opt-in or opt-out - when user is opt-in to email, they will receive daily an email
# with the top 10 opportuniteis based on sharpe-ratio - the variable is either 0 or 1 - 1 is opt-in
# opt-in group is called  (daily-email-opt-in)
# opt-out group is called (daily-email-opt-out)
# the reason we have a opt-out group is for correcting software issues.
# user must have one of the two, if they don't we reassign them to our default email group which is opt-in

# initial state email_state = 1 means it forces to remove group daily-top10-email-opt-out and assigns daily-top10-email-opt-in

@app.route('/settings_top10_email_get', methods=['GET'])
@check_for_token
def settings_top10_email_get(): 

    #------------------------------------------------------------------------------
    # this is initial email settings for users that don't have a redis record
    # checking for both incase there is a group assignment for this user already 
    opt_in_group_name = 'daily-top10-email-opt-in'
    opt_out_group_name= 'daily-top10-email-opt-out' 
    email_state_default = 1
    email_state = email_state_default # when 0 assigns opt_in group and unassigns opt out.  otherwise the other way
        
    #------------------------------------------------------------------------------
    
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key_email_settings = f'user_email_settings_{userid}' # this is a json version of a list of dictionaries
    redis_user_email_settings = redis_client2.get(redis_key_email_settings)

    if redis_user_email_settings is None:
        # this user hasn't been added to redis and likely to mailerlite yet

        # 1) get the user's ump info & mailerlite group ids
        email_group_dict=get_email_groups()
        first_name,last_name,email = get_user_name_and_email_ump(userid)
        user_level_id_ump,user_level_name_ump = get_user_memberships_ump(userid)
        # 2) first add to mailerlite to get the mailerlite subscriberid
        email_subscriber_id=add_to_mailerlite(first_name,last_name,email)
        # 3) assign the email groups for the use
        group_id_user_level = email_group_dict[user_level_name_ump]
        assign_subscriber_to_a_group  (email_subscriber_id,group_id_user_level)
        # assign email opt-in or opt-out
        if email_state == 1:
            unassign_subscriber_from_a_group(email_subscriber_id, email_group_dict[opt_out_group_name])
            assign_subscriber_to_a_group  (email_subscriber_id  , email_group_dict[opt_in_group_name])
        else:
            unassign_subscriber_from_a_group(email_subscriber_id, email_group_dict[opt_in_group_name])
            assign_subscriber_to_a_group  (email_subscriber_id  , email_group_dict[opt_out_group_name])

        # 4) then  add to redis and include the mailerlite subscriberid
       
        info = {'first_name':first_name,'last_name':last_name,'email':email,'email_subscriber_id':email_subscriber_id,'wp_userid':userid,'wp_user_level_name':user_level_name_ump,'top10_email_state':email_state}
        redis_client2.set(redis_key_email_settings,json.dumps(info))
    else: 
        current_settings = json.loads(redis_user_email_settings)
        if 'top10_email_state' in current_settings:
            email_state = current_settings['top10_email_state']

            # print('email_state=',email_state,type(email_state))
        else: # this user doesn't have the top10_email_state key in the record.  either its old or an error stopped adding it - add it here
            email_subscriber_id = current_settings['email_subscriber_id']
            current_settings['top10_email_state'] = email_state_default
            redis_client2.set(redis_key_email_settings,json.dumps(current_settings))
            # also add /update the user group to mailerlite
            email_group_dict=get_email_groups()
            email_state = email_state_default
            if email_state == 1:
                unassign_subscriber_from_a_group(email_subscriber_id, email_group_dict['daily-top10-email-opt-out'])
                assign_subscriber_to_a_group    (email_subscriber_id , email_group_dict['daily-top10-email-opt-in'])
            else:
                unassign_subscriber_from_a_group(email_subscriber_id,  email_group_dict['daily-top10-email-opt-in'])
                assign_subscriber_to_a_group    (email_subscriber_id ,email_group_dict['daily-top10-email-opt-out'])


    

    return jsonify({'email_state':email_state})

#---------------------------------------------------------------------------------------------------
# this is for email selection by user 1 is opt-in and 0 is opt-out
@app.route('/settings_top10_email_set/<int:email_selection>', methods=['POST'])
@check_for_token
def settings_email_markets_set(email_selection): # email selection is either 0 or 1

    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']


    redis_key_email_settings = f'user_email_settings_{userid}' # this is a json version of a list of dictionaries
    redis_user_email_settings = redis_client2.get(redis_key_email_settings)
   

    if redis_user_email_settings is not None:
        current_settings = json.loads(redis_user_email_settings)
        if 'top10_email_state' in current_settings:
            old_email_state = current_settings['top10_email_state']
            if email_selection != old_email_state: # need to change the selection
                email_subscriber_id = current_settings['email_subscriber_id']
                current_settings['top10_email_state'] = email_selection
                email_group_dict=get_email_groups()
                if email_selection == 1:
                    unassign_subscriber_from_a_group(email_subscriber_id, email_group_dict['daily-top10-email-opt-out'])
                    assign_subscriber_to_a_group    (email_subscriber_id , email_group_dict['daily-top10-email-opt-in'])
                else:
                    unassign_subscriber_from_a_group(email_subscriber_id,  email_group_dict['daily-top10-email-opt-in'])
                    assign_subscriber_to_a_group    (email_subscriber_id ,email_group_dict['daily-top10-email-opt-out'])

                redis_client2.set(redis_key_email_settings,json.dumps(current_settings))
   
   
    

    # --------------------------------------------------------------------
    # send info for activity logging
    # --------------------------------------------------------------------
    # atime, wp_userid, ipv4, country_code, zip = get_geo_from_token(token)
    # ipv4 = get_remote_address()
    # update_activity_log(atime, -1, wp_userid, ipv4,country_code, zip, f'settings_email_markets_set flags={flags}')
    

    return jsonify({'settings_email_top10_set':'success'})
#-----------------------------------------------------------------------------------------------------
# this is called from populate portfolio - does 2 things - gets the # or populates a portfolio
@app.route('/populate_portfolio/<string:qvars>/<string:portfolio_name>/<string:action>', methods=['POST'])
@check_for_token
def populate_portfolio(qvars,portfolio_name,action): 

    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']
    pid             = get_id_from_portfolio_name(userid,portfolio_name) # portfolio_id

    today_date = datetime.datetime.now().strftime("%Y-%m-%d")
    base_year  = int(today_date[0:4]) 

    decoded_vars = base64.b64decode(qvars)
    decoded_str  = decoded_vars.decode('utf-8')
    sp=decoded_str.split('|')


    # there were 12 variables to pass so I encoded it to 1 base64 string - can alsways add more vars in the future
    #  let qvars = window.btoa(`${id}|${monthNum}|${day}|${years}|${pyears}|${min_sr}|${avg_ret}|${min_mfe}|${day_range}`);
    id=sp[0]
    month_name=calendar.month_name[int(sp[1])]
    day=sp[2]
    years=sp[3]
    pyears=sp[4]
    min_sr=sp[5]
    avg_ret=sp[6]
    min_mfe=sp[7]
    day_range=sp[8]
    min_mfe_pct=float(sp[9])
    initial_status=sp[10]
    min_stock_price=float(sp[11])
    min_sr2  = sp[12]
    avg_ret2 = sp[13]
    keep_highest_sr = sp[14] # this is '0' or '1'
    days_look_forward_sr = int(sp[15])

    # Tier enforcement (audit G1): a portfolio may only be populated from a market in the
    # user's plan. Guarding here (before the internal OppList4/getChartData4 calls below)
    # keeps those calls on an in-scope market so they return normal payloads. Admins bypass.
    if not data.get('is_admin') and str(id) not in config.level_access_hierarchy.get(str(data.get('user_level', '1')), ['0']):
        return jsonify({'populate_portfolio': 'market_not_in_plan'}), 403


    #---------------------------------
    # this if disables the % reach filter if the min_mfe_pct is set to less than 100% - 
    # It then filtered manually at the last step of filteration, year by year - very processor intensive
    if min_mfe_pct == 1:
        filter_value = min_mfe
    else:
        filter_value = '0'
    #---------------------------------

    if day_range.strip() == '': day_range = '1-1000'
    # 1-1000 day range basically means all opportunities based on day range 12/3/2023
    ret = OppList4(id, month_name, day, years, pyears, day_range,'0',filter_value)
    # def OppList4(resourceID, month, day, year1, year2,day_range,oppListExpanded, apply_filter='0'):
    s = ret.get_data(as_text=True)
    dict = json.loads(s) # load serialized json string in as dictionary

    # print('opplist returned=',dict['OppList'])
    
    opp_list = dict['OppList']

    # print('opp_list=',len(opp_list),opp_list)

    if len(opp_list) > 0:


        filters_list = dict['AvailableFilters']

        if min_mfe+'%' not in filters_list:
            opp_list = []  # filter was too large to return anything.  OppList4 doesn't handle this 

        # filter by day range
        dsp = day_range.split('-')
        d1 = int(dsp[0])-1
        d2 = int(dsp[1])-1

        # format of opp list is [date,symbol,days,long/short,SR,average_gain,median_profit,cumulative_return,std_dev]
        filtered_opplist1 = [entry for entry in opp_list if d1 <= float(entry[2]) <= d2] # filter by day range
        filtered_opplist2 = [entry for entry in filtered_opplist1 if float(entry[5]) >= float(avg_ret)] # filter by average return
        filtered_opplist3 = [entry for entry in filtered_opplist2 if float(entry[4]) >= float(min_sr)] # filter by sharpe ratio

        # now check the latest price for each security against min_stock_price to filter low priced stocks
        filtered_opplist4 = []
        for entry in filtered_opplist3:

            symbol = entry[1]
            p = getStockLastPrice(id, symbol)
            s = p.get_data(as_text=True)
            dict = json.loads(s) # load serialized json string in as dictionary
            last_price = dict['StockLastPrice'][1]
            last_date  = dict['StockLastPrice'][0]

            if float(last_price) >= min_stock_price:
                filtered_opplist4.append(entry)

        # aded Avg_return2 and SR2 for filtering    
        filtered_opplist5 = [entry for entry in filtered_opplist4 if float(entry[7]) >= float(avg_ret2)] # filter by average return 2
        filtered_opplist5 = [entry for entry in filtered_opplist5 if float(entry[8]) >= float(min_sr2)] # filter by sharpe ratio 2
            
        # now filter by  min_mfe_pct - this is what % of the annual mfe has reached the selected % - this value < 100% also disables the % filter when opplist4 is called  
        if min_mfe_pct < 1 and int(min_mfe)>0:
            filtered_opplist6 = []
            for entry in filtered_opplist5:
                cd=getChartData4(id, entry[0], entry[1], entry[2], years)
                chart_data = cd.get_data(as_text=True)
                dict = json.loads(chart_data)
                perf_data = dict['ChartData4'] # this is a list of dictionaries
                count_years_reached = 0
                for year_perf in perf_data:
                    if year_perf['year'] != base_year:
                        if entry[3] == 'Long':
                            reached=float(year_perf['pct'].split(',')[1]) # this is the long percentage reached for the trade by year year_perf['year']

                        elif entry[3] == 'Short':
                            reached=float(year_perf['pct'].split(',')[2]) # this is the short percentage reached for the trade by year year_perf['year']
                            # print('--',abs(reached),float(min_mfe))
                        
                        if abs(reached) >= float(min_mfe): count_years_reached += 1
                    

                # print('symbol:',entry[1],' reached=',count_years_reached,'total years:',len(perf_data)-1, float(min_mfe_pct))
                # print(count_years_reached/(len(perf_data)-1) ,float(min_mfe_pct))
                if count_years_reached/(len(perf_data)-1) >= float(min_mfe_pct): # checking the % years gain reached min_mfe - compared to what min % we wanted min_mfe_pct
                    filtered_opplist6.append(entry)

        else:
            filtered_opplist6 = filtered_opplist5    
    else:
        filtered_opplist6 = []

    # print(len(opp_list),len(filtered_opplist1),len(filtered_opplist2),len(filtered_opplist3),len(filtered_opplist4))

    if action == 'count':
        return jsonify({'populate_portfolio':'success','count':len(filtered_opplist6)})
    
    #-----------------------------------------------------------------------------------------------------------------------
    # load the user's portfolio entries
    #-----------------------------------------------------------------------------------------------------------------------
    redis_key_user_reports = f'user_reports_{userid}'
    # user_dict = {}
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)
    # print('redis_user_reports_list=',redis_user_reports_list)
    if redis_user_reports_list is not None: 
        redis_user_reports_list = json.loads(redis_user_reports_list)
        # is_this_a_duplicate,d_id = check_for_duplicates(redis_user_reports_list,date_range_report_dict) # checks if this is a duplicate
        if len(redis_user_reports_list)>0:
            max_item = max(redis_user_reports_list, key=lambda x: x['dr_id'])
            dr_id = max_item['dr_id']+1
        else:
            dr_id=0
    else:
        redis_user_reports_list=[]
        dr_id = 0    

    #-----------------------------------------------------------------------------------------------------------------------
    # add the filtered_opplist5 list to the user's portfolio
    #-----------------------------------------------------------------------------------------------------------------------        
    if action == 'add':

        # d_sr = config.trading_days_search_highest_sr # just set it to a shorter variable for 
        d_sr = days_look_forward_sr # this value is coming from the UI days selection - 

        for opp in filtered_opplist6:

            found_larger_sr  = False
            found_larger_sr2 = False

            # get portfolio id from the portfolio name
            pid = get_id_from_portfolio_name(userid,portfolio_name)

            
            # find the dates before and after the opp date to check for highest SR 12/4/2023
            dates_before_list,dates_after_list=find_weekdays_around_xdate(opp[0],d_sr)

            #-----------------------------------------------------------------------------------------------------------------------
            # Find the highest sharpe ratio for this opp for the next n days set in config.trading_days_search_highest_sr
            #-----------------------------------------------------------------------------------------------------------------------     

            largest_sr   = [opp[0],opp[4]]
            largest_sr2  = [opp[0],opp[8]]
            
            for d in dates_after_list:
                note_content = ''

                symbol = opp[1]
     
                month_name = calendar.month_name[int(d[5:7])]
                day_number = str(int(d[8:10]))

                ret = OppList4(id, month_name, day_number, years, pyears, day_range,'0',filter_value,symbol) 

                s = ret.get_data(as_text=True)
                dict = json.loads(s) # load serialized json string in as dictionary 

                # now find out if the future date has a sr and sr2 that's larger than today's
                if len(dict['OppList']) > 0:
                    date_sr = dict['OppList'][0][0] 
                    sr      = dict['OppList'][0][4] # this is the original sr, sr2 is 8
                    sr2     = dict['OppList'][0][8]  # this is  sr2 


                    if float(sr) > float(largest_sr[1]):
                        largest_sr=[date_sr,sr]
                        found_larger_sr  = True
        

                    if float(sr2) > float(largest_sr2[1]):
                        largest_sr2=[date_sr,sr2]    
                        found_larger_sr2 = True
            
            if found_larger_sr == False and found_larger_sr2 == False: 
                note_content = f'For the date: {opp[0]} \nsharpe ratio = {largest_sr[1]} \nsharpe ratio2 = {largest_sr2[1]}\n are the highest found based on the next {days_look_forward_sr} days.\n'
                initial_status = '0'
            else:    
                note_content = f'Higher SR  for this opportunity on {largest_sr[0]} SR={largest_sr[1]}.\n'
                note_content+= f'Higher SR2 for this opportunity on {largest_sr2[0]} SR2={largest_sr2[1]}. \n'
                initial_status = '5'

            #-----------------------------------------------------------------------------------
            # if keep_highest_sr is true or '1' don't add the items with better future SR
            #-----------------------------------------------------------------------------------
            # if (keep_highest_sr == '1' and initial_status != '5') or keep_highest_sr == '0':
                # filtered_opplist7.append(opp)

            date_range_report_dict = {

                'publishDate' : datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%S'), # date published is only set when its first created
                'resourceID'  : id,
                'portfolioID' : pid,
                'symbol'      : opp[1],
                'date'        : opp[0],
                'days_hold'   : str(int(opp[2])+1), # it was off by 1
                'years'       : years,
                'slug'        : '',      # no slug and no report generation for the auto populated opportunitesi generally used for auto trading
                'direction'   : opp[3].lower(),
                'sharpe_ratio': str(opp[4]),
                'num_shares'  : 1,
                'note'        : note_content,
                'sm_post'     : 'np',         # valuses are 'np':not posted    'del': posted and deleted  'pos':posted
                'status'      : initial_status
            }
            date_range_report_dict['dr_id']=dr_id

            is_this_a_duplicate,d_id = check_for_duplicates(redis_user_reports_list,date_range_report_dict) # checks if this is a duplicate
            if is_this_a_duplicate: # don't allow putting the same opportunity in the same portfolio 
                continue

            dr_id += 1 # increment dr_id for the next report

            if (keep_highest_sr == '1' and initial_status != '5') or keep_highest_sr == '0': 
                redis_user_reports_list.append(date_range_report_dict)

        redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list)) # set the list to the new list on redis

        return jsonify({'populate_portfolio':'success','count':len(redis_user_reports_list)})
    #-----------------------------------------------------------------------------------------------------------------------
    # remove the filtered_opplist5 list to the user's portfolio
    #-----------------------------------------------------------------------------------------------------------------------        
    if action == 'remove':
        # print('before length of redis_user_reports_list=',len(redis_user_reports_list))
        
        for opp in filtered_opplist6:

            # get portfolio id from the portfolio name
            
            date_range_report_dict = {

                'publishDate' : datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%S'), # date published is only set when its first created
                'resourceID'  : id,
                'portfolioID' : pid,
                'symbol'      : opp[1],
                'date'        : opp[0],
                'days_hold'   : str(int(opp[2])+1), # it was off by 1
                'years'       : years,
                'slug'        : '',      # no slug and no report generation for the auto populated opportunitesi generally used for auto trading
                'direction'   : opp[3].lower(),
                'sharpe_ratio': str(opp[4]),
                'num_shares'  : 1,
                'note'        : '',
                'sm_post'     : 'np',         # valuses are 'np':not posted    'del': posted and deleted  'pos':posted
                'status'      : initial_status
            }
            # date_range_report_dict['dr_id']=dr_id

            is_this_a_duplicate,d_id = check_for_duplicates(redis_user_reports_list,date_range_report_dict) # checks if this is a duplicate

            if is_this_a_duplicate: # remove the opportunity from the list
                date_range_report_dict['dr_id'] = d_id
                # tmp = [d for d in redis_user_reports_list if d['symbol'] == date_range_report_dict['symbol'] and d['date']==date_range_report_dict['date'] and d['days_hold'] == date_range_report_dict['days_hold'] and d['years'] == date_range_report_dict['years'] and d['portfolioID'] == date_range_report_dict['portfolioID']]
                tmp = []
                for d in redis_user_reports_list:
                    if d['symbol'] == date_range_report_dict['symbol'] and d['date']==date_range_report_dict['date'] and d['days_hold'] == date_range_report_dict['days_hold'] and d['years'] == date_range_report_dict['years'] and d['portfolioID'] == date_range_report_dict['portfolioID']:
                        continue
                    tmp.append(d)
                redis_user_reports_list = tmp

        redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list)) # set the list to the new list on redis
        return jsonify({'populate_portfolio':'success','count':len(redis_user_reports_list)})
    #-----------------------------------------------------    
    if action == 'remove_blue': # remove opportunities with status set to lightblue which is 5.
        tmp = []
        for d in redis_user_reports_list:
            if d['portfolioID']==pid: 
                status = d['status']
                if status != '5': # these status levels are set in common in react - status 5 is the light blue status - erase the light blue opportunities
                    tmp.append(d)
            else:
                tmp.append(d)
        redis_user_reports_list = tmp

        redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list)) # set the list to the new list on redis

    return jsonify({'populate_portfolio':'success','count':len(redis_user_reports_list)})
#-----------------------------------------------------------------------------------------------------
# find d0 and d1 of days before and after current date - it has to be in YYYY-MM-DD format and weekdays
def find_weekdays_around_xdate(d,num_days):

    if datetime.datetime.strptime(d, '%Y-%m-%d').weekday() == 5 : xdate = inc_date_day(d,2) # shift saturday to monday
    elif datetime.datetime.strptime(d, '%Y-%m-%d').weekday() == 6 : xdate = inc_date_day(d,1) # shift sunday to monday
    else : xdate = d

    # Find the last 10 weekdays before xdate
    last_10_weekdays_before = []
    current_date = inc_date_day(xdate,-1)
    while len(last_10_weekdays_before) < num_days:
        if datetime.datetime.strptime(current_date, '%Y-%m-%d').weekday() < 5:  # Monday to Friday are weekdays
            last_10_weekdays_before.append(current_date)
        current_date = inc_date_day(current_date,-1)

    # Find the next 10 days after xdate
    next_10_days_after = []
    current_date = inc_date_day(xdate,1)
    while len(next_10_days_after) < num_days:
        if datetime.datetime.strptime(current_date, '%Y-%m-%d').weekday() < 5:  # Monday to Friday are weekdays
            next_10_days_after.append(current_date)
        current_date = inc_date_day(current_date,1)

    return last_10_weekdays_before, next_10_days_after
#----------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# process portfolio is a member of Trade Automation - it creates daily portfolios based on a scan, automated portfolios are named &YYYY-MM-DD
# It also creates monthly portfolios.  if a daily portfolio is more than 1 day old, the opportunities are copied to the Monthly portfolio - the old daily portoflio is deleted
# 12/10/2023  - process portfolio - does the following:
# 1) creates a & type portfolio with name of the current day - uses info from config on what parameters to use
# 2) creates a & type portfolio with the name of the current month, if it doesn't exist
# 3) moves daily type portfolios from previous days to the monthly portfolio - deletes the day portfolio - so there should be 1 day protfolio and 1 month portfolio for today
# option parameter is used to process either today or any date
@app.route('/process_auto_portfolio/<string:auto_portfolio_date>', methods=['POST'])
@app.route('/process_auto_portfolio', methods=['POST'])
@check_for_token
def process_auto_portfolio(auto_portfolio_date='today'):    



    today_date      = datetime.datetime.now().strftime("%Y-%m-%d")
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    # first process the daily portfolios that are more than 1 or 2 days old to move to the monthly portoflio - then the daily is deleted
    portfolios_ret  = get_user_portfolio_names()
    portfolios_data = portfolios_ret.get_data(as_text=True)
    portfolios_dict = json.loads(portfolios_data)

    process_old_daily_to_monthlys(portfolios_dict['portfolio_names_list'],userid) # this line moves the date named portfolios that are older than today to monthly portfolio

    #------------------------------------------------------------------------------------------------------------
    # start on populating the auto generated folder
    # get info about all the markets to use for portfolio generation - set in config_autotrade.py
    auto_portfolio_markets      = config_autotrade.auto_portfolio_markets
    auto_portfolio_settings     = config_autotrade.auto_portfolio_settings # settings for all markets 

    # now we'll create a daily automatic portfolio based on the date passed by  
    
    process_date = auto_portfolio_date # optional parameter passed to this API call 12/14/2023

    if process_date == 'today':
        process_date = today_date
    elif process_date == 'today+1':
        process_date = inc_date_day(today_date, 1)
        wd=datetime.datetime.strptime(process_date, '%Y-%m-%d').weekday()
        if wd == 5: process_date = inc_date_day(process_date,2)
        elif wd == 6: process_date = inc_date_day(process_date,1)
    elif process_date == 'today+2':
        process_date = inc_date_day(today_date, 2)
        wd=datetime.datetime.strptime(process_date, '%Y-%m-%d').weekday()
        if wd == 5: process_date = inc_date_day(process_date,2)
        elif wd == 6: process_date = inc_date_day(process_date,1)

    #--------------------------------------------------
    action_portfolio = '&'+process_date    
    #--------------------------------------------------
    #----------------------------------------------------------------------------------------------------------------------------------------------------
    # check if action_portfolio exists - if not create one and get the portoflioID - action portfolio is typically today's portfolio
    #----------------------------------------------------------------------------------------------------------------------------------------------------

    p_id=-1
    p_name=''
    # search to see if action portfolio exists if not create it
    found = False
    for p in portfolios_dict['portfolio_names_list']:
        p_id   = p['id']
        p_name = p['name']
        if p_name == action_portfolio:
            found = True
            break
    if not found: #need to create this portoflio
        ret  = add_user_portfolio_name(action_portfolio)
        tmp  = ret.get_data(as_text=True)
        dict = json.loads(tmp)
        
        p_id=dict['new_portfolio']['id']
        p_name=action_portfolio

    # now we have a portfolio named with &process_date
    # auto populate the portoflio
    resourceID_list = auto_portfolio_markets['resourceID_list']
    years_list      = auto_portfolio_markets['years']
    pyears_list     = auto_portfolio_markets['pyears']

    # loop through the list of markets and add them to the portfolio using populate_protfolio API call
    for i in range(len(resourceID_list)):
        
        resource_id = resourceID_list[i]
        bs  = config_autotrade.auto_portfolio_settings[resource_id]
        action_date = process_date
        month_num = int(action_date[5:7])
        day = int (action_date[8:10])
        years  =  years_list[i]
        pyears =  pyears_list[i]

        min_price = bs['min_price']

        #  let vars_combined = `${id}|${monthNum}|${day}|${years}|${pyears}|${min_sr}|${avg_ret}|${min_mfe}|${day_range}|${min_mfe_pct}|${initialStatus}|${minPrice}|${min_sr2}|${avg_ret2}|${fhs}|${selectedDays}`
        vars_combined = f"{resource_id}|{month_num}|{day}|{years}|{pyears}|{bs['min_sr']}|{bs['avg_ret']}|{bs['min_mfe']}|{bs['day_range']}|{bs['min_mfe_pct']}|{bs['initial_status']}|{min_price}|{bs['min_sr2']}|{bs['avg_ret2']}|{bs['keep_highest_sr']}|{bs['days_look_forward_sr']}"
        params = base64.b64encode(vars_combined.encode()).decode()

        populate_portfolio(params,p_name,'add')

    return jsonify({'populate_portfolio':'success'})
#-----------------------------------------------------------------------------------------------------
# this function moves the content of the 1st portfolio to 2nd portoflio and deletes first protfolio
#-----------------------------------------------------------------------------------------------------
# def move_portfolio_content(portfolio1_id,portfolio2_id):
#     # get content of the first portfolio
#     print(portfolio1_id,portfolio2_id)
#-----------------------------------------------------------------------------------------------------
# this function processes all the daily portoflios by moving them to monthly after 1 or more days
#-----------------------------------------------------------------------------------------------------
def process_old_daily_to_monthlys(portfolios,userid):

    
    today_date      = datetime.datetime.now().strftime("%Y-%m-%d")
    today_date_py   = datetime.datetime.strptime(today_date, "%Y-%m-%d")

    portfolio_names_list = [p['name'] for p in portfolios] # complete list of portfolio names for this user

    redis_key_user_reports = f'user_reports_{userid}'
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)
    if redis_user_reports_list is not None:
        redis_user_reports_list = json.loads(redis_user_reports_list)

    #----------------------------------------------------------------------------------------------------------------------------------------------------
    # check if any portfolios are more than a day old.  if they are move them to their corresponding monthly portfolio and delete the daily portfolio
    # if corresponding monthly portfolio doesn't exist, create it first
    #----------------------------------------------------------------------------------------------------------------------------------------------------

    # make a subset list of portfolio names that have the pattern of '&YYYY-MM-DD'
    date_pattern = re.compile(r'^&\d{4}-\d{2}-\d{2}$')
    only_date_portfolio_names = [p for p in portfolio_names_list if date_pattern.match(p)]

    # print('portfolio_names_list=',portfolio_names_list)

    # portfolio_ids_to_delete = [] # have save the portfolios for deleteion and delete at the end
    portfolio_names_to_delete = []
    for name in only_date_portfolio_names:

        monthly_id = -1 # portfolio id for the monthly portoflio
        daily_id = get_id_from_portfolio_name(userid,name) # get the portfolio id for the portfolio_name == name
        
        # check if the name is older than today - any portfolios older than today will be moved to a monthly portoflio
        date0 = datetime.datetime.strptime(today_date, "%Y-%m-%d")
        date1 = datetime.datetime.strptime(name[1:], "%Y-%m-%d")
        days_diff = (date1-date0).days

        if days_diff < 0:  # create monthly portfolio if needed.  move the opps to the monthly protoflio and delete the daily portoflios older than 1 day 
            # save the name of the daily portfolio for deletion
            # portfolio_ids_to_delete.append(daily_id)
            portfolio_names_to_delete.append(name)

            # get the opps from the portfolio name
            # for opp in redis_user_reports_list:
            for idx, opp in enumerate(redis_user_reports_list):
                
                if opp['portfolioID'] == daily_id:  # only checking opps from this portfolio
                    opp_date = opp['date']
                    date1 = datetime.datetime.strptime(opp_date, "%Y-%m-%d")
                    days_diff = (date1-today_date_py).days

                    if days_diff < 0: # this is moving to a monthly portfolio
                    # get the corresponding monthly portfolio name or create it if not exist
                        month_name = calendar.month_name[int(opp_date[5:7])]
                        monthly_portfolio_name = f'&{month_name[0:3]} Trades'
                        # print('monthly_portfolio_name=',monthly_portfolio_name)
                        if monthly_portfolio_name not in portfolio_names_list: # create the monthly portfolio
                            ret=add_user_portfolio_name(monthly_portfolio_name)
                            tmp  = ret.get_data(as_text=True)
                            dict = json.loads(tmp)
                            monthly_id = dict['new_portfolio']['id']
                            portfolio_names_list.append(monthly_portfolio_name) # have to add it otherwise, there are duplicate poretfolios trying to be created
                        else:
                            monthly_id = get_id_from_portfolio_name(userid,monthly_portfolio_name)
                        
                        # now move content of portfolio_id=daily_id to portoflio_id=monthly_id
                        # opp['PortfolioID'] = monthly_id
                        redis_user_reports_list[idx]['portfolioID'] = monthly_id
                        
    # update redis json for the list of opps
    x=redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list))

    # delete the portfolio where portfolio_id == daily_id
    portfolio_names_to_delete = list(set(portfolio_names_to_delete)) # get rid of duplicates
    for n in portfolio_names_to_delete:
        x=del_user_portfolio_name(n)
        x=x.get_data(as_text=True)
        x=json.loads(x)
#-----------------------------------------------------------------------------------------------------
# this will use tradier api to return a list of potential credit spreads for trading
#-----------------------------------------------------------------------------------------------------
@app.route('/get_creditspreads_data/<string:opp_symbol>/<string:opp_start_date>/<int:opp_days>/<int:num_strikes>', methods=['GET'])
@check_for_token
def get_creditspreads_data(opp_symbol,opp_start_date,opp_days,num_strikes):    

    today_date      = datetime.datetime.now().strftime("%Y-%m-%d")
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    # print('opp_symbol=',opp_symbol)

    # Graceful degrade: a Tradier outage / sparse option chain (few strikes or
    # expirations) used to 500 here; return the empty shape with the [-1,-1]
    # 'none found' sentinels the React client already handles.
    try:
        dict  = get_quotes(opp_symbol)
    
        # print('dict in get_quotes in appserver returned ',opp_symbol,dict)
    
        # print(f"get_quotes called for {opp_symbol} price is:{dict['last']}")

        creditspreads_dict = get_creditspreads_for_opportunity(dict,opp_start_date,opp_days,num_strikes)

        selected_bullish,selected_bearish = desired_selections_bullish_bearish (creditspreads_dict)
        cs_selections = {'bullish':selected_bullish,'bearish':selected_bearish}

        # also get account info for per trade risk capital for credit spreads
        total_equity,balances_dict = get_accounting_info(config_autotrade.account_id)
        capital_available = total_equity * config_autotrade.portion_balance # this is a fraction like 0.5 means only trade half of the account
        per_trade_capital = capital_available * config_autotrade.portion_risk_per_trade # if per_trade_capital==0 means trade minimum like 1 option contract per trade
        positions_dict    = get_positions(config_autotrade.account_id)

        return jsonify({'creditspreads_dict':creditspreads_dict,'stock_quote':dict,'capital_available':capital_available,'per_trade_capital':per_trade_capital,'auto_selection':cs_selections,'positions_dict':positions_dict})
    except Exception:
        logging.exception('get_creditspreads_data failed symbol=%s date=%s', opp_symbol, opp_start_date)
        return jsonify({'creditspreads_dict': {}, 'stock_quote': {}, 'capital_available': 0,
                        'per_trade_capital': 0,
                        'auto_selection': {'bullish': [-1, -1], 'bearish': [-1, -1]},
                        'positions_dict': {}})
#-----------------------------------------------------------------------------------------------------
# place new credit spread order - basically sell a bullish or bearish at the money credit spread
# when a new creditspread is sold, a new row is added to live_trades table in redis db=1
# also used to exit a position including market and conditional exits from the dialog box confirmation 
# the UI
# userid used in the saved data is passed from the UI during manual placing of a creditspread

# possible 4 types of order can be placed
# 1) new creditspread open trade: this order will place a new credit spread trade
# 2) new creditspread close trade: this order places a new close trade
# 3) update creditspread close trade: 
#    a) changes parameters of custom exit 
#    b) updates standing trade exit for the position with tradier
# 4) market exit order: could be manual or machine triggered.  
#    a) updates exit_trigger to manual_market or 
#    b) updates exit_tigger to any of the other custom exit types that triggered the exit



#-----------------------------------------------------------------------------------------------------
@app.route('/place_creditspread_order', methods=['POST'])
@check_for_token
def place_creditspread_order():   

    incoming_data = request.json 
    data = incoming_data.copy() # data is mostly formed properly for sending for order placment


    # do this later 6/17/2024 - routing works but need to add an override so that accidental duplications don't place
    # multiple of the same exact orders
    # check if the incoming_data is a duplicate - 
    # is_duplicate=check_is_trade_duplicate(data)

    

    # if is_duplicate:
    #     return jsonify({'return_status':status_code,'order_status':order_status,'order_id':order_id,'message':message})

    

    # check if order_type is:

    # 1) new_creditspread_open
    # 2) new_creditspread_close
    # 3) update_creditspread_close
    # 4) creditspread_close_market





    new_order = True
    live_trade_dict = get_live_order(data['dr_id']) # this function will retrieve an order from live_trades with this dr_id
                                                    # if it didn't exist, an empty dictionary is returned

    # SEC-H2 - if the dr_id maps to an existing live_trade row, verify that
    # row is owned by the authenticated user before allowing a re-price /
    # modification. Without this filter any authenticated user could pass
    # another user's dr_id in the JSON body and modify the co-tenant's
    # pending Tradier order in the shared autotrade account. New-order
    # path (live_trade_dict == {}) is unaffected since no other user's
    # state is referenced.
    if live_trade_dict != {}:
        token_h2 = request.args.get("token")
        jwt_data_h2 = jwt.decode(
            token_h2, app.config['SECRET_KEY'],
            algorithms=['HS256'],
            audience='tw2-appserver',
            issuer='tw2-web',
        )
        jwt_userid_h2 = str(jwt_data_h2['user'])
        owner_userid = str(live_trade_dict.get('userid'))
        if owner_userid != jwt_userid_h2:
            logging.warning(
                "place_creditspread_order: ownership check failed user=%s "
                "dr_id=%s owner=%s ip=%s ua=%s",
                jwt_userid_h2, data.get('dr_id'), owner_userid,
                request.headers.get("X-Forwarded-For", request.remote_addr),
                request.headers.get("User-Agent", "-"),
            )
            return jsonify({
                'return_status': 403,
                'order_status': 'forbidden',
                'order_id': -1,
                'message': 'order not owned by user',
            }), 403

    if live_trade_dict != {}:
        order_id  = live_trade_dict['open_order_id'] # made a change from close_order_id to open_order_id 8/30/2024
        price     = data['price']
        new_order = False


    print('live_trade_dict=',live_trade_dict)

    print('\ndata coming to place_creditspread_order =',data)
    # update_live_trades_list(incoming_data)
    # return ({})

    dr_id  = data['dr_id'] 
    del data['dr_id']      # remove to make sure data has only the needed keys for order placement
    for k in custom_exit_fields: # remove all the custom fields to place an order with tradier
        data.pop(k,None)

    # print('after place_creditspread_order:data input =',data)

    if new_order == True:
        status_code,json_response = place_multileg_option_trade(data,config_autotrade.account_id)
    else: # this is a modification of an existing order
        status_code,json_response = update_multileg_option_order(order_id,config_autotrade.account_id,price)

    print('place_creditspread_order json_response output =',json_response,status_code)

    if 'errors' in json_response:
        # print(json_response,status_code)
        order_status = 'error'
        message = json_response['errors']['error'][0]
        order_id = -1
    else:

        order_status = json_response['order']['status']
        order_id = json_response['order']['id']
        message = 'No Errors from brokerage'
        print('order_status=',order_status)

        # save the order_id in the report json for the opp
        if new_order == True:
            save_order_id(order_id,dr_id)

        # check if this is a new open position trade.  if new position, add a row to the table live_trades in redis db=1
        if '_to_open' in data['side[0]'] and order_status == 'ok' and order_id != -1: # its a new trade being opened 
            # print('checking ',data['side[0]'])
            incoming_data['order_id']   = order_id # adding the new order_id to the dictionary before saving it in live_trades
            incoming_data['account_id'] = config_autotrade.account_id
            add_new_trade_to_live_trades_list(incoming_data)

        elif '_to_close' in data['side[0]']: # main information that needs to be added is order_id_close
            incoming_data['order_id'] = order_id
            incoming_data['trigger_close']= 'manual'
            update_live_trades_list(incoming_data)

    # pprint(json_response)

    return jsonify({'return_status':status_code,'order_status':order_status,'order_id':order_id,'message':message})
#-----------------------------------------------------------------------------------------------------
# checks if the trade data is the same as an existing live trade - if identical return True
#-----------------------------------------------------------------------------------------------------
def check_is_trade_duplicate(data):
    
    # only compare the following keys and disregard the rest of the keys
    keys_to_compare = ['class','symbol','type','price','option_symbol[0]','side[0]','quantity[0]','option_symbol[1]','side[1]','quantity[1]','dr_id']

    json = redis_client1.get('live_trades') #db=1 is for autotrading 

    if json is None:
        return False
    
    # create a dataframe from live_trades key in redis db=1
    df = pd.read_json(json)
    # create a subset dictionary from incoming data
    data_c = {key: data.get(key) for key in keys_to_compare}

    for i,r in df.iterrows():
        data_r = {key: r.to_dict().get(key) for key in keys_to_compare} # same keys for comparison to see if the row is in live_trades already
        
        # print('\n data_r=',data_r,'\n data_c=',data_c)
        
        if data_r == data_c: # this is a duplicate
            return True

    return False # didn't find a duplicate in live_trades
# #-----------------------------------------------------------------------------------------------------
# # create new entry in live trade list in redis db=1
# # happens when a order is first placed 
# #-----------------------------------------------------------------------------------------------------
def add_new_trade_to_live_trades_list(tdata):
    
    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    print('adding new trade to the live list\n')
    # print('data=',data)

    q0 = int(tdata['quantity[0]'])  # make the quantity negative if its a sell_to_open
    if tdata['side[0]'] == 'sell_to_open':q0=-q0
    q1 = int(tdata['quantity[1]'])
    if tdata['side[1]'] == 'sell_to_open':q1=-q1

    if '_to_open' in tdata['side[0]'] : # selling a new creditspread
        print('tdata=',tdata)
        #----------------------------------------------------------------------------------------
        # create the dictionary of data for a new creditspread trade
        # this data is added and updated in live_trades.  
        # when trade is completed and position fully exited, it is added to trades_archive 
        #----------------------------------------------------------------------------------------
        cs_trade_data = {
            'userid': userid, # userid for all the synchronous open operations - async needs userid in config_autotrade
            'account_id': tdata['account_id'],
            'dr_id': tdata['dr_id'],
            'trade_id': '', # assigned when archived
            'trade_type': 'creditspread',
            'trigger_open': 'manual', # when this is automated, set it to auto
            'open_date': '', # assigned when open order is filled
            'trigger_close': '', # manual_market, stock_profit, option_profit, option_gain_after_days, days_before_expiration, wave_end, excercised 
            'close_date': '',
            'symbol': tdata['symbol'], #security symbol
            'security_price_open':'', # assigned on 
            'security_price_close':'',
            'option0_symbol': tdata['option_symbol[0]'],
            'option1_symbol': tdata['option_symbol[1]'],
            'option0_open_quantity': q0, # options that are sold are designated as negative quantity
            'option1_open_quantity': q1, 
            'option0_close_quantity': 0, # quantity of closed options.  trade is complete when open and close quantities match
            'option1_close_quantity': 0,
            'option0_open_price': '',
            'option1_open_price': '',
            'option0_close_price': '',
            'option1_close_price': '',
            'price_open': '',
            'price_close': '',
            'status': '', # this is status of the order.  open, filled, expired, canceled - cancel and expired deletes from live_trades
            #-- exit_ are parameters for the exit dialog on tradewave
            'exitStockGain': '',
            'exitOptionGain': '',
            'daysAfter': '',
            'daysAfterGain': '',
            'daysBefore': 0,
            'waveEndAction': '',
            'earlyExcerciseAction': '',
            #--------------------------------------------------------
            'open_order_id': tdata['order_id'],
            'close_order_id': '', # assigned as soon as there is an exit order
            # 'position_id': '', # I don't think I need it
            'close_order_type':'',  # this is for exit - values : market, limit, stop, stop_limit, trailing_stop
            'extra_info': ''
        }

        redis_live_trades = redis_client1.get('live_trades') #db=1 is for autotrading 

        if redis_live_trades is not None:
            live_trades = json.loads(redis_live_trades)
            live_trades.append(cs_trade_data)
        else:
            live_trades = [cs_trade_data] # make it a list of dictionaries

        # update_live_symbols(live_trades) # current symbols are published to be used by stream_quote in autotrade_async
        
        redis_client1.set('live_trades', json.dumps(live_trades))
#-----------------------------------------------------------------------------------------------------
# get the conditional order from live_trades by dr_id
#-----------------------------------------------------------------------------------------------------
def get_live_order(dr_id):


    redis_live_trades = redis_client1.get('live_trades') #db=1 is for autotrading 
    if redis_live_trades is not None:
        live_trades = json.loads(redis_live_trades)
        for r in live_trades:
            if r['dr_id'] == dr_id: # found it
                return r
    return {}

#-----------------------------------------------------------------------------------------------------
# this routine is called when a conditional exit order is set or updated
# adds close_order_id to the live_trades db=1
#-----------------------------------------------------------------------------------------------------
def update_live_trades_list(tdata):

    print('\n tdata from update_live_trades_list=',tdata)

    redis_live_trades = redis_client1.get('live_trades') #db=1 is for autotrading 

    if redis_live_trades is not None:
        live_trades = json.loads(redis_live_trades)

        dr_id = tdata['dr_id']
        for r in live_trades:
            if r['dr_id'] == dr_id: # found it


                # del r['exit_stock_profit']
                # del r['exit_option_profit']
                # del r['exit_after_days']
                # del r['exit_after_days_option_gain']
                # del r['exit_before_expiration_days']
                # del r['exit_wave_end']
                # del r['exit_early_excercise']

                r['close_order_id']       = tdata['order_id']
                r['trigger_close']        = tdata['trigger_close']

                r['exitStockGain']        = tdata['exitStockGain']
                r['exitOptionGain']       = tdata['exitOptionGain']
                r['daysAfter']            = tdata['daysAfter']
                r['daysAfterGain']        = tdata['daysAfterGain']
                r['daysBefore']           = tdata['daysBefore']
                r['waveEndAction']        = tdata['waveEndAction']
                r['earlyExcerciseAction'] = tdata['earlyExcerciseAction']
                break
        redis_client1.set('live_trades', json.dumps(live_trades))
#-----------------------------------------------------------------------------------------------------
# remove entry from live trades list in redis db=1
# this should only run for:
# 1) opening order for a trade is canceled before it is filled
# 2) closing order for a trade is successful. trade should be archived and removed from 
#    live_trades list.
#-----------------------------------------------------------------------------------------------------
def remove_order_from_live_trades_list(order_id):
    
    print('removing trade from the live list\n')

    redis_live_trades = redis_client1.get('live_trades') #db=1 is for autotrading 

    rows_remove = 0

    if redis_live_trades is not None:
        live_trades = json.loads(redis_live_trades)
        if any(trade['open_order_id'] == order_id for trade in live_trades):  # make sure this order exist before removing it
            before_num = len(live_trades)
            live_trades = [order for order in live_trades if order['open_order_id'] != order_id] # remove entry with 'order_id' == order_id
            after_num = len(live_trades)
            # update_live_symbols(live_trades) # current symbols are published to be used by stream_quote in autotrade_async
            if before_num - after_num > 0:
                redis_client1.set('live_trades', json.dumps(live_trades))
                return before_num - after_num # should return 1 when working correctly
            else:
                return 0
        else: 
            return -1 # order_id wasn't found in live_trades
    else:
        return -2 # shows why return was an error - there wasn't a redis_live_trades in db=1

# #------------------------------------------------------------------------------------------------------
# # update current symbols from live_trades key in redis and publish for consumption by stream_quotes
# #------------------------------------------------------------------------------------------------------
# def update_live_symbols(redis_live_trades):

#     symbols = []

#     if redis_live_trades is not None:
#         # live_trades = json.loads(redis_live_trades)

#         for t in redis_live_trades:
#             symbols.append(t['symbol'])
#             symbols.append(t['option_symbol[0]'])
#             symbols.append(t['option_symbol[1]'])

#         symbols = list(set(symbols)) # get rid of duplicate symbols
#         redis_client1.set('live_symbols',json.dumps(symbols))
#         # also write the timestamp when the live_symbols changed - used to know when to update the symbols in autotrade_async
#         redis_client1.set('live_symbols_timestamp',int(time.time()))

#     return symbols
#-----------------------------------------------------------------------------------------------------
# cancel a credit spread or other types of trade orders
#-----------------------------------------------------------------------------------------------------
@app.route('/cancel_placed_order', methods=['POST'])
@check_for_token
def cancel_placed_order():

    data = request.json  # this is for POST
    order_id = data['order_id']

    # SEC-H1 - verify the order belongs to the authenticated user before
    # cancelling. The autotrade brokerage account is shared across all
    # users, so without this check any authenticated user could pass an
    # arbitrary order_id and cancel another user's pending Tradier order.
    token = request.args.get("token")
    jwt_data = jwt.decode(
        token, app.config['SECRET_KEY'],
        algorithms=['HS256'],
        audience='tw2-appserver',
        issuer='tw2-web',
    )
    jwt_userid = str(jwt_data['user'])

    redis_live_trades = redis_client1.get('live_trades')  # db=1 is for autotrading
    matching_trade = None
    if redis_live_trades is not None:
        live_trades_check = json.loads(redis_live_trades)
        for t in live_trades_check:
            if t.get('open_order_id') == order_id and str(t.get('userid')) == jwt_userid:
                matching_trade = t
                break

    if matching_trade is None:
        logging.warning(
            "cancel_placed_order: ownership check failed user=%s order_id=%s ip=%s ua=%s",
            jwt_userid, order_id,
            request.headers.get("X-Forwarded-For", request.remote_addr),
            request.headers.get("User-Agent", "-"),
        )
        return jsonify({'response': {'error': 'forbidden'}, 'message': 'order not owned by user'}), 403

    json_response = cancel_order(order_id,config_autotrade.account_id)

    # print('jjjjjjjjjjjjjjjjjj',type(json_response),json_response)

    # also remove the trade and symbol from live_trades and live_symbols keys in dp=1
    remove_order_from_live_trades_list(order_id)

    return jsonify({'response':json_response})
#-----------------------------------------------------------------------------------------------------
# this function saves the order_id in the user_reports_##### key 
#-----------------------------------------------------------------------------------------------------
def save_order_id(order_id,dr_id):

    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    # print('save_order_id  order_id, dr_id=',order_id,dr_id)

    redis_key_user_reports  = f'user_reports_{userid}'
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)

    if redis_user_reports_list is None:
        return 'error opportunity list for this user is empty!'

    # load the list
    redis_user_reports_list = json.loads(redis_user_reports_list)
    # find index of dr_id
    idx = [i for i, d in enumerate(redis_user_reports_list) if redis_user_reports_list[i]["dr_id"] == int(dr_id)]




    i=-1
    if len(idx)==1:idx=idx[0] # there should not be more than 1 result for the idx search
    # now we have the index of the opportunity to update
    # check if there is a key named orders first - if not create it
    # print('idx=',idx)
    # print('redis_user_reports_list')
    # pprint(redis_user_reports_list)

    if 'orders' in redis_user_reports_list[idx]:
        orders = redis_user_reports_list[idx]['orders']
        orders = orders + ',' + str(order_id)
    else:
        orders = str(order_id) # order_id is the order coming from brokerage after order placement
    # update or create the key 'orders'  - this is saving all orders for this opportunity placed with brokerage
    # print('idx=',idx)
    # print(redis_user_reports_list)
    # print('orders=',orders,type(orders))
    # print('order_id=',order_id,type(order_id))
    # print('redis_user_reports_list[idx]=',redis_user_reports_list)
    redis_user_reports_list[idx]['orders']=orders
    # set the opp list to the new listed after updating the num_shares
    redis_client2.set(redis_key_user_reports,json.dumps(redis_user_reports_list)) # set the list to the new list on redis

    # for o in redis_user_reports_list:
    #     print(o)
    #     print('')

    return 'ok'
#-----------------------------------------------------------------------------------------------------
# get all the orders from the brokerage
#-----------------------------------------------------------------------------------------------------
@app.route('/get_trade_orders', methods=['GET'])
@check_for_token
def get_trade_orders():   

    json_response=get_orders(config_autotrade.account_id)
    # print(type(json_response))


    if type(json_response) == dict: # when orders are only 1 - the dictionary is returned, otherwise a list of dict - fixing it here
        json_response = [json_response] 

    # positions_dict    = get_positions(config_autotrade.account_id)

    return jsonify({'orders':json_response})

#-----------------------------------------------------------------------------------------------------
# get all the orders from the brokerage
#-----------------------------------------------------------------------------------------------------
@app.route('/get_positions_for_dr_id/<int:dr_id>', methods=['GET'])
@check_for_token
def get_positions_for_dr_id(dr_id):   


    token           = request.args.get("token")
    data            = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
    userid          = data['user']

    redis_key_user_reports  = f'user_reports_{userid}'
    redis_user_reports_list = redis_client2.get(redis_key_user_reports)

    if redis_user_reports_list is None:
        return jsonify({'error':'redis_user_reports_list has not been created yet'})

    redis_user_reports_list = json.loads(redis_user_reports_list)
    # find index of dr_id
    idx = [i for i, d in enumerate(redis_user_reports_list) if redis_user_reports_list[i]["dr_id"] == int(dr_id)]
    if len(idx) == 1:idx=idx[0]
 
    positions_lst = []
    if 'orders' in redis_user_reports_list[idx]: 

        orders_str = redis_user_reports_list[idx]['orders']
        orders_lst = orders_str.split(',')
        orders_lst.reverse()  # now last order is on top at index 0


        positions = get_positions(config_autotrade.account_id) # positions from brokerage

        # print('ppppppppppppppppppppostions=',positions)c

        for o in orders_lst: # checking each order_number if its filled check for positions
            if o == '':continue
            order_dict    = get_one_order(config_autotrade.account_id,o)
            # print('\n\n order_dict=',order_dict)
            position_dict = get_position_from_filled_order(order_dict,positions)
            if position_dict:
                # get custom_exit_fields from live_trades
                custom_exit_dict = get_custom_exit_fields(position_dict['order_id'])
                position_dict['custom_exit_fields'] = custom_exit_dict 
                positions_lst.append(position_dict)

    # print('positions_lst=',positions_lst)
        
    return jsonify({'positions':positions_lst})
#-----------------------------------------------------------------------------------------------------
# return the custom exit fields from live_trades
# custom exit fields are mixed with the data used to send order to tradier.  tradier doesn't seem
# to have an issue when extra fields are send 
#-----------------------------------------------------------------------------------------------------
def get_custom_exit_fields(order_id):

    redis_live_trades = redis_client1.get('live_trades') #db=1 is for autotrading 

    if redis_live_trades is not None:
        live_trades = json.loads(redis_live_trades)

        # custom_exit_fields = ['exit_stock_profit','exit_option_profit','exit_after_days','exit_after_days_option_gain','exit_before_expiration_days','exit_wave_end','exit_early_excercise']
        # changed custom fields names to names used in react app
        # custom_exit_fields =['exitStockGain','exitOptionGain', 'daysAfter' ,'daysAfterGain', 'daysBefore','waveEndAction','earlyExcerciseAction']


        for trade in live_trades:
            if trade['open_order_id'] == order_id:
                custom_exit_dict = {key: trade[key] for key in custom_exit_fields}
                return custom_exit_dict
        
    return {}  # didn't find the order_id    

#-----------------------------------------------------------------------------------------------------
# get quote(s) from the brokerage - 1 symbol returns dict - >1 symbols return list of dicts
#-----------------------------------------------------------------------------------------------------
@app.route('/get_quotes_brokerage/<string:symbols>', methods=['GET'])
@check_for_token
def get_quotes_brokerage(symbols):   

    json_response=get_quotes(symbols)

    # pprint(json_response[2])

    return jsonify({'quotes':json_response})
#-----------------------------------------------------------------------------------------------------
# get quote(s) from the brokerage - 1 symbol returns dict - >1 symbols return list of dicts
#-----------------------------------------------------------------------------------------------------
@app.route('/get_trading_clock', methods=['GET'])
@check_for_token
def get_trading_clock():   

    json_response=get_brokerage_clock()

    market_open_state = 'false'

    if json_response['state'] == 'open':
        market_open_state = 'true'

    return jsonify({'market_open_state':market_open_state})
#-----------------------------------------------------------------------------------------------------
# place exit order for creditspread
#-----------------------------------------------------------------------------------------------------
@app.route('/exit_creditspread_order', methods=['POST'])
@check_for_token
def exit_creditspread_order():   

    data = request.json # data is already formed properly for sending for order placment

    num_contracts    = data['num_contracts'   ] 
    stock_profit     = data['stock_profit'    ]  
    stock_loss       = data['stock_loss'      ] 
    options_profit   = data['options_profit'  ] 
    options_loss     = data['options_loss'    ] 
    after_days       = data['after_days'      ] 
    after_gain       = data['after_gain'      ] 
    expire_exit_days = data['expire_exit_days'] 
    order_type       = data['order_type'      ] 
    dr_id            = data['dr_id'           ]            

    # print('stock_loss=',stock_loss)

    #--------------------------------------------
    # if order type is market, place market order
    #--------------------------------------------


    #--------------------------------------------
    # place OCO exit as follows:
    #--------------------------------------------
    # place profit exit order with gain of options_profit
    
    # place stop-loss order with loss of options_loss

    #--------------------------------------------
    # place async exits based on other criteria
    #--------------------------------------------
    # place stock profit exit order with stock gain of stock_profit
    # when criteria is true, modify option exit to market


    # place stock loss exit order with stock loss of stock_loss
    # when criteria is true, modify option exit to market


    # place option exit order expire_exit_days before expiration
    # when true, modify option exit to market

    # if after_days is today, replace/modify option_profit profit order to a gain of after_gain



    return jsonify({'status':'ok'})
#-----------------------------------------------------------------------------------------------------
# place conditional exit order for creditspread
#-----------------------------------------------------------------------------------------------------
@app.route('/exit_creditspread_conditional', methods=['POST'])
@check_for_token
def exit_creditspread_conditional():   

    data = request.json # data is already formed properly for sending for order placment

    print('exit_creditspread_conditional = ', data)
#-----------------------------------------------------------------------------------------------------
# get conditional exit order parameters from live_trades
#-----------------------------------------------------------------------------------------------------
@app.route('/get_conditional_exit_parameters', methods=['GET'])
@check_for_token
def get_conditional_exit_parameters(order_id):   


    custom_exit_fields = get_custom_exit_fields(order_id)

    # redis_key_live_trades = 'live_trades' # user saved opportunities database - 
    # live_trades_redis = redis_client1.get(redis_key_live_trades)
    # live_trades = []
    # if redis_user_reports_list is not None:
    #     live_trades = json.loads(redis_key_live_trades)

    #     print('live_trades=',live_trades)

    #     custom_parameters = {}

    return jsonify({'status':'ok','custom_exit_fields':custom_exit_fields})

#-----------------------------------------------------------------------------------------------------
# set conditional exit order parameters in live_trades
#-----------------------------------------------------------------------------------------------------
# @app.route('/set_conditional_exit_parameters', methods=['POST'])
# @check_for_token
def set_conditional_exit_parameters(data):   

    # data = request.json # data is already formed properly for sending for order placment
    order_id = data['order_id']

    # print('set_conditional_exit_parameters = ', data)

    new_custom_exit_fields = data['custom_exit_fields']
    redis_key_live_trades = 'live_trades' # user saved opportunities database - 
    redis_live_trades = redis_client1.get(redis_key_live_trades) #db=1 is for autotrading 
    
    if redis_live_trades is not None:
        live_trades = json.loads(redis_live_trades)

        for trade in live_trades:
            if trade['open_order_id'] == order_id:
                trade.update(new_custom_exit_fields)
                return jsonify({'status':'ok','trade':trade} ) 
                break


    return jsonify({'status':'not found'} ) 

#-----------------------------------------------------------------------------------------------------
# Risk Profile calculation
#-----------------------------------------------------------------------------------------------------
@app.route('/risk_profile', methods=['POST'])
@check_for_token
def risk_profile():   

    data = request.json # data is already formed properly for sending for order placment

    int_rate = config.free_return / 100 # interest_rate
    S = 90 # underlying price
    strike_price = 100 # strike price
    time_to_expire = 22/365 # 250 days to expiration
    sigma = 0.30 # volitility 

    data['int_rate'] = int_rate

    # print('data=',data)

    data1 = {
        'current_stock_price' : S,
        'int_rate'            : int_rate,
        'strike_price0'       : strike_price,
        'time_to_expire0'     : time_to_expire,
        'sigma0'              : sigma,
        'type0'               : 'P',
        'long_or_short0'      : 'long',
        'strike_price1'       : 105,
        'time_to_expire1'     : time_to_expire,
        'sigma1'              : sigma,
        'type1'               : 'P',
        'long_or_short1'      : 'short',
        'debit_or_credit'     : 2.67         
    }
 
    num_contracts = data['num_contracts']
    del data['num_contracts']

    spread = abs(data['strike_price0']-data['strike_price1'])    
    
    stock_price_range , option_values0_current , option_values0_exp , option_values1_current , option_values1_exp = get_option_prices_for_group_options(data)

    credit = data['debit_or_credit']
    
    option_values_current = [(a - b  + credit) * 100 * num_contracts for a, b in zip(option_values0_current, option_values1_current)]
    option_values_exp     = [(a - b  + credit) * 100 * num_contracts for a, b in zip(option_values0_exp, option_values1_exp)]


    # print('riskprofile ',{'status':'ok','cs_exp':option_values_exp,'cs_current':option_values_current,'cs_labels':stock_price_range})
    # print('\n\n\n\n')

    return jsonify({'status':'ok','cs_exp':option_values_exp,'cs_current':option_values_current,'cs_labels':stock_price_range})
    # return jsonify({'status':'ok','cs_exp':option_values0_exp,'cs_current':option_values0_current,'cs_labels':stock_price_range})

#-----------------------------------------------------------------------------------------------------
from holding_returns import long_return_pct
from buy_hold_across_time import register_buy_hold_across_time
from portfolio_scenarios import register_portfolio_scenarios
from study import register_study
from study_question import register_study_question

def _scenario_symbol_in_resource(resource_id, symbol):
    if resource_id in ('0', '1', '2', '3', '4'):
        return symbol in _load_us_stock_set(resource_id, config.available_resources_path[resource_id])
    return symbol in _symbols_for_market(resource_id)

register_portfolio_scenarios(
    app, config=config, redis_db=redis_client2, check_for_token=check_for_token,
    symbols_for_market=_symbols_for_market, chart_data=getChartData4,
    last_price=getStockLastPrice, market_today=_market_today,
    symbol_in_resource=_scenario_symbol_in_resource,
)

register_buy_hold_across_time(
    app, config=config, check_for_token=check_for_token, limiter=limiter,
    load_prices=get_symbol_csv, symbol_in_resource=_scenario_symbol_in_resource,
    market_today=_market_today, years_cap=_years_cap, is_date_locked=_is_date_locked,
)

register_study(
    app, config=config, check_for_token=check_for_token, limiter=limiter,
    chart_data=getChartData4, market_today=_market_today, is_date_locked=_is_date_locked,
    redis_db=redis_client,   # db0: the weekly free belief-check counters (expiring keys)
)
import inspect


def _study_markets(preferred, current):
    """Markets to search, in order: the preferred ones (open market first), else the open
    market, then the /ResolveSymbol representatives."""
    current = str(current)
    order = list(preferred) if preferred else [current]
    if preferred and current in order:
        order.remove(current)
        order.insert(0, current)
    if not preferred:
        order += [rid for rid in _RESOLVE_MARKETS if rid not in order]
    return order


def _study_lookup(symbol, current_resource_id, preferred=None):
    """{'resourceID', 'name', 'options'} for a ticker in a typed Study question, or None.
    `options` has one entry per distinct security with that ticker (CL the future and CL
    the stock), so the user can pick or override. The five US stock markets count as one."""
    from study_question import MARKET_NAMES, US_STOCK_MARKETS
    found = None
    for rid in _study_markets(preferred, current_resource_id):
        try:
            names = {str(k).upper(): v for k, v in _symbols_for_market(rid).items()}
        except Exception:
            logging.warning('study: market %s symbol lookup failed', rid, exc_info=True)
            continue
        if symbol in names:
            found = (rid, names[symbol])
            break
    with app.test_request_context('/'):
        payload = inspect.unwrap(resolveSymbol)(symbol).get_json(silent=True) or {}
    matches = [(str(m['resourceID']), m.get('name')) for m in payload.get('matches') or []]
    if found is None:
        if preferred or not matches:
            return None
        found = matches[0]

    def group(rid):
        return 'US' if rid in US_STOCK_MARKETS else MARKET_NAMES.get(rid, rid)

    options, seen = [], set()
    for rid, name in [found] + matches:
        if group(rid) in seen:
            continue
        seen.add(group(rid))
        options.append({'resourceID': rid, 'label': MARKET_NAMES.get(rid, rid), 'name': name})
    return {'resourceID': found[0], 'name': found[1], 'options': options}


def _study_find_name(text, preferred, current_resource_id):
    """Ticker whose TradeWave security name best matches `text` ("Exxon" -> XOM), searching
    the preferred markets first. Exact name, then name start, then a whole-word match;
    ties go to the shorter name. None when nothing matches."""
    query = ' '.join(str(text).lower().split())
    if len(query) < 2:
        return None
    for rid in _study_markets(preferred, current_resource_id):
        try:
            names = _symbols_for_market(rid)
        except Exception:
            continue
        best = None
        for ticker, name in names.items():
            label = ' '.join(str(name or '').lower().split())
            if label == query:
                rank = 0
            elif label.startswith(query):
                rank = 1
            elif (' ' + query) in (' ' + label):
                rank = 2
            else:
                continue
            key = (rank, len(label))
            if best is None or key < best[0]:
                best = (key, str(ticker).upper())
        if best:
            return best[1]
    return None


register_study_question(
    app, check_for_token=check_for_token, limiter=limiter, market_today=_market_today,
    lookup=_study_lookup, find_name=_study_find_name,
)

# "Is this year normal?" for Tara (year_normal.py): one in-process ChartData4 call.
from year_normal import register_year_normal  # noqa: E402
register_year_normal(app, chart_data=getChartData4, market_today=_market_today)

# Timing Check (timing_check.py, owner 2026-12-08): "selling or buying anyway - did waiting
# a few weeks help in past years?" One in-process ChartData4 call per candidate week.
from timing_check import register_timing_check  # noqa: E402
register_timing_check(app, check_for_token=check_for_token, limiter=limiter,
                      chart_data=getChartData4, market_today=_market_today)

# 'Which month is best?' for Tara (month_rank.py): twelve in-process ChartData4 calls.
from month_rank import register_month_rank  # noqa: E402
register_month_rank(app, chart_data=getChartData4, market_today=_market_today)

# Saved studies: Redis db2 user_studies_{userid} (TW-TASK-0038).
from study_saved import register_study_saved
register_study_saved(app, check_for_token=check_for_token, limiter=limiter, redis_db=redis_client2)


def _study_share_web(path, payload, timeout):
    """POST to the web tier's study-share renderer (same service-key path as /internal/render_report)."""
    try:
        resp = requests.post(f"http://{config.webserver_ip or 'localhost'}:5500{path}",
                             headers={'X-Service-Key': config.SERVICE_API_KEY}, json=payload, timeout=timeout)
        return resp.status_code == 200
    except Exception:  # pooled_http session: any transport error means not rendered
        app.logger.exception('study share web call failed: %s', path)
        return False


from study_share import register_study_share
register_study_share(
    app, check_for_token=check_for_token, limiter=limiter, redis_db=redis_client2,
    public_url=config.tw2_public_url,
    render=lambda record: _study_share_web('/internal/render_study_share', {'record': record}, 30),
    unrender=lambda share_id: _study_share_web('/internal/delete_study_share', {'id': share_id}, 15),
)

if __name__ == '__main__':
    # get available resources by loading all the symbol csv files in the root of data
    app.run(host='0.0.0.0', debug=True)
