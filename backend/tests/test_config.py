# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from app.core.config import Settings


def test_live_follows_the_toggle_only() -> None:
    # ADR-029 : plus de fichier de confirmation, l'interrupteur seul decide
    assert Settings(live_trading=False, _env_file=None).mode == "paper"
    assert Settings(live_trading=True, _env_file=None).mode == "live"
