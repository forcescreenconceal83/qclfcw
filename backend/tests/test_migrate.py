# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from sqlalchemy import create_engine, inspect, text

from app.core.migrate import add_missing_columns


def test_add_missing_columns() -> None:
    eng = create_engine("sqlite+pysqlite:///:memory:")
    with eng.begin() as c:
        c.execute(
            text("CREATE TABLE risk_state (id INTEGER PRIMARY KEY, kill_switch_active BOOLEAN)")
        )
    added = add_missing_columns(eng)
    assert "risk_state.day_start_equity" in added
    cols = {c["name"] for c in inspect(eng).get_columns("risk_state")}
    assert {"activated_at", "reason", "day_start_date"} <= cols
    assert add_missing_columns(eng) == []
