# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from app.satellite.filters import FilterInputs, FilterThresholds, run_filters

GOOD = FilterInputs(
    liquidity_usd=800_000.0,
    volume_24h_usd=300_000.0,
    age_hours=100.0,
    contract_verified=True,
    mint_unlimited=False,
    top10_holders_pct=0.35,
    cex_listed_or_announced=True,
    cex_listing_days_ago=5.0,
)


def test_all_green() -> None:
    r = run_filters(GOOD)
    assert r.passed and len(r.checks) == 6
    assert [c.name for c in r.checks] == [
        "liquidity",
        "contract",
        "holders",
        "age",
        "volume",
        "cex_listing",
    ]


def test_each_filter_rejects() -> None:
    cases = {
        "liquidity": GOOD.model_copy(update={"liquidity_usd": 400_000.0}),
        "contract": GOOD.model_copy(update={"mint_unlimited": True}),
        "holders": GOOD.model_copy(update={"top10_holders_pct": 0.51}),
        "age": GOOD.model_copy(update={"age_hours": 71.0}),
        "volume": GOOD.model_copy(update={"volume_24h_usd": 100_000.0}),
        "cex_listing": GOOD.model_copy(update={"cex_listed_or_announced": False}),
    }
    for name, inputs in cases.items():
        r = run_filters(inputs)
        assert not r.passed and r.failed_names() == [name], name


def test_missing_data_rejects() -> None:
    r = run_filters(FilterInputs())
    assert not r.passed and len(r.failed_names()) == 6
    d = r.to_dict()
    assert d["checks"][0]["value"] is None and d["checks"][0]["threshold"] == 500_000.0


def test_cex_listing_window() -> None:
    old = GOOD.model_copy(update={"cex_listing_days_ago": 45.0})
    assert run_filters(old).failed_names() == ["cex_listing"]
    assert run_filters(old, FilterThresholds(cex_window_days=60)).passed


def test_unverified_contract_value_none_when_unknown() -> None:
    r = run_filters(GOOD.model_copy(update={"contract_verified": None}))
    c = next(c for c in r.checks if c.name == "contract")
    assert c.value is None and not c.passed
