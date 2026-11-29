#!/usr/bin/env python3
"""Create (or find) the founder-only Stripe Billing Portal configuration.

Founders keep their legacy price and may only cancel (TW-TASK-0038 rule 10).
Without a dedicated portal configuration the web app deep-links founders into
Stripe's cancel flow, which also means they cannot update a failed card. This
script creates a configuration that allows: update payment method, view
invoices, update billing email/address, cancel. It never allows switching plan,
interval or price.

It also lists the prices that look like founder prices, so TW2_FOUNDER_PRICE_IDS
can be filled in (founders are recognised by those ids or by price/product
metadata tw2_founder=true).

Default is read-only. --create writes one configuration (idempotent: an existing
configuration tagged metadata tw2_purpose=founder_cancel_only is reused).
A live key additionally needs --live.

  sudo -u flask bash -lc 'set -a; . /etc/tradewave/secrets.env; set +a; \
    /home/flask/venv/bin/python <release>/ops/stripe_founder_portal.py'
  ... --create            (test key: dev / staging)
  ... --create --live     (production, run by the operator)

Then set in secrets.env:
  TW2_FOUNDER_BILLING_PORTAL_CONFIGURATION_ID=<printed bpc_ id>
and restart the web unit.
"""
from __future__ import annotations

import argparse
import os
import sys

import stripe

PURPOSE = "founder_cancel_only"
FOUNDER_AMOUNT_CENTS = 18900  # $189 legacy founder price


def _key() -> str:
    key = os.environ.get("STRIPE_SECRET_KEY") or os.environ.get("TW2_STRIPE_SECRET_KEY") or ""
    if not key:
        try:
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
            import config  # type: ignore
            key = getattr(config, "STRIPE_SECRET_KEY", "") or ""
        except Exception:
            key = ""
    return key


def _mode(key: str) -> str:
    return "live" if "_live_" in key else "test"


def founder_portal_params(return_url: str) -> dict:
    """The exact configuration TradeWave wants for founders."""
    return {
        "business_profile": {"headline": "TradeWave founder plan - your price is locked in."},
        "default_return_url": return_url,
        "features": {
            "payment_method_update": {"enabled": True},
            "invoice_history": {"enabled": True},
            "customer_update": {"enabled": True, "allowed_updates": ["email", "address"]},
            "subscription_cancel": {"enabled": True, "mode": "at_period_end"},
            "subscription_update": {"enabled": False},
        },
        "metadata": {"tw2_purpose": PURPOSE},
    }


def _d(obj) -> dict:
    """Plain dict for a Stripe object (stripe>=15 StripeObject has no .get)."""
    if obj is None:
        return {}
    if isinstance(obj, dict) and not hasattr(obj, "to_dict"):
        return obj
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    return {"id": obj} if isinstance(obj, str) else dict(obj)


def find_existing():
    for raw in stripe.billing_portal.Configuration.list(limit=100).auto_paging_iter():
        cfg = _d(raw)
        if (_d(cfg.get("metadata"))).get("tw2_purpose") == PURPOSE and cfg.get("active"):
            return cfg
    return None


def founder_price_candidates():
    out = []
    for raw in stripe.Price.list(limit=100, expand=["data.product"]).auto_paging_iter():
        price = _d(raw)
        product = _d(price.get("product"))
        meta = _d(price.get("metadata"))
        pmeta = _d(product.get("metadata"))
        flagged = meta.get("tw2_founder") == "true" or pmeta.get("tw2_founder") == "true"
        if flagged or price.get("unit_amount") == FOUNDER_AMOUNT_CENTS:
            out.append((price["id"], price.get("unit_amount"), _d(price.get("recurring")).get("interval"),
                        price.get("active"), "metadata" if flagged else "amount $189",
                        product.get("name") or ""))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--create", action="store_true", help="create the configuration if missing")
    ap.add_argument("--live", action="store_true", help="required with a live Stripe key")
    ap.add_argument("--return-url", default=os.environ.get("TW2_PUBLIC_BASE_URL", "https://tradewave.ai").rstrip("/") + "/account")
    args = ap.parse_args(argv)

    key = _key()
    if not key:
        print("ERROR: no Stripe secret key in the environment (load secrets.env first).")
        return 2
    stripe.api_key = key
    mode = _mode(key)
    print(f"Stripe mode: {mode}")
    if mode == "live" and args.create and not args.live:
        print("ERROR: live key: add --live to confirm writing to live Stripe.")
        return 2

    print("\nFounder price candidates (set TW2_FOUNDER_PRICE_IDS to the right ones):")
    cands = founder_price_candidates()
    for pid, amount, interval, active, why, name in cands:
        print(f"  {pid}  {amount} {interval}  active={active}  ({why})  {name or ''}")
    if not cands:
        print("  none found")
    configured = [p.strip() for p in os.environ.get("TW2_FOUNDER_PRICE_IDS", "").split(",") if p.strip()]
    print(f"TW2_FOUNDER_PRICE_IDS currently: {', '.join(configured) or '(empty)'}")

    existing = find_existing()
    if existing:
        print(f"\nFounder portal configuration exists: {existing['id']}")
    elif args.create:
        cfg = _d(stripe.billing_portal.Configuration.create(**founder_portal_params(args.return_url)))
        print(f"\nCreated founder portal configuration: {cfg['id']}")
        existing = cfg
    else:
        print("\nNo founder portal configuration yet (run again with --create).")
        return 0
    current = os.environ.get("TW2_FOUNDER_BILLING_PORTAL_CONFIGURATION_ID", "")
    print(f"TW2_FOUNDER_BILLING_PORTAL_CONFIGURATION_ID currently: {current or '(empty)'}")
    if current != existing["id"]:
        print(f"Set in secrets.env: TW2_FOUNDER_BILLING_PORTAL_CONFIGURATION_ID={existing['id']}  then restart the web unit.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
