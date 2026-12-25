"""Cost per recovery has no value until something is recovered; it must not show the raw spend."""
from app.main import metrics

NOW = "2026-12-25T06:00:00+00:00"


def conv(**kw):
    return {"msgs_sent": 2, "last_customer_at": NOW, "state": "awaiting_confirm", "outcome": None,
            "resolved_at": None, "created_at": NOW, "llm_cost_inr": 0.0, **kw}


def test_no_recovery_means_no_cost_per_recovery():
    m = metrics([conv()])
    assert m["rescued"] == 0 and m["cost_inr_total"] > 0
    assert m["cost_inr_per_rescue"] is None
    assert m["cost_inr_per_rescue_replied"] is None


def test_cost_is_spread_over_recoveries():
    done = dict(state="resolved", resolved_at=NOW, outcome={"action": "reattempt"})
    m = metrics([conv(**done), conv(**done)])
    assert m["cost_inr_per_rescue_replied"] == round(m["cost_inr_total"] / 2, 2)
