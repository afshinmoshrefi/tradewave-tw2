"""ops/stripe_founder_portal.py: founder portal is cancel + card update only, never plan switch."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("stripe_founder_portal", ROOT / "ops" / "stripe_founder_portal.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def test_params_allow_cancel_and_card_update_but_never_plan_switch():
    p = mod.founder_portal_params("https://tradewave.ai/account")
    f = p["features"]
    assert f["subscription_update"] == {"enabled": False}
    assert f["subscription_cancel"]["enabled"] is True
    assert f["payment_method_update"]["enabled"] is True
    assert f["invoice_history"]["enabled"] is True
    assert p["metadata"]["tw2_purpose"] == "founder_cancel_only"
    assert p["default_return_url"] == "https://tradewave.ai/account"
    assert "—" not in p["business_profile"]["headline"]


def test_live_create_requires_live_flag(monkeypatch, capsys):
    monkeypatch.setattr(mod, "_key", lambda: "sk_live_x")
    monkeypatch.setattr(mod, "founder_price_candidates", lambda: [])
    assert mod.main(["--create"]) == 2
    assert "add --live" in capsys.readouterr().out


def test_create_is_idempotent(monkeypatch, capsys):
    monkeypatch.setattr(mod, "_key", lambda: "sk_test_x")
    monkeypatch.setattr(mod, "founder_price_candidates", lambda: [])
    monkeypatch.setattr(mod, "find_existing", lambda: {"id": "bpc_existing"})
    created = []
    monkeypatch.setattr(mod.stripe.billing_portal.Configuration, "create", lambda **k: created.append(k))
    assert mod.main(["--create"]) == 0
    assert not created and "bpc_existing" in capsys.readouterr().out


class _Listing:
    def __init__(self, items):
        self._items = items

    def auto_paging_iter(self):
        return iter(self._items)


def _obj(d):
    return mod.stripe.StripeObject.construct_from(d, "sk_test_x")


def test_real_stripe_objects_are_read_without_dict_methods(monkeypatch):
    # stripe>=15 StripeObject has no .get; the dev run crashed on it.
    prices = [
        _obj({"id": "price_f", "unit_amount": 18900, "active": True, "recurring": {"interval": "year"},
              "metadata": {}, "product": {"id": "prod_1", "name": "Founder", "metadata": {}}}),
        _obj({"id": "price_m", "unit_amount": 2900, "active": True, "recurring": {"interval": "month"},
              "metadata": {}, "product": {"id": "prod_2", "name": "Nav", "metadata": {"tw2_founder": "true"}}}),
        _obj({"id": "price_x", "unit_amount": 16800, "active": True, "recurring": None,
              "metadata": {}, "product": "prod_3"}),
    ]
    monkeypatch.setattr(mod.stripe.Price, "list", lambda **k: _Listing(prices))
    got = mod.founder_price_candidates()
    assert [(g[0], g[4]) for g in got] == [("price_f", "amount $189"), ("price_m", "metadata")]

    cfgs = [_obj({"id": "bpc_other", "active": True, "metadata": {}}),
            _obj({"id": "bpc_f", "active": True, "metadata": {"tw2_purpose": "founder_cancel_only"}})]
    monkeypatch.setattr(mod.stripe.billing_portal.Configuration, "list", lambda **k: _Listing(cfgs))
    assert mod.find_existing()["id"] == "bpc_f"
