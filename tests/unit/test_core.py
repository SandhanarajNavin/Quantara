from datetime import UTC, datetime

import pytest

from quantara.core import clock, paths
from quantara.settings import Settings


def test_paths_point_at_project_root() -> None:
    assert (paths.PROJECT_ROOT / "pyproject.toml").exists()
    assert paths.DATA_DIR.parent == paths.PROJECT_ROOT


def test_to_ist_converts_utc() -> None:
    utc = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)
    assert clock.to_ist(utc).hour == 15
    assert clock.to_ist(utc).minute == 30


def test_to_ist_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError):
        clock.to_ist(datetime(2026, 1, 5, 10, 0))


def test_market_close_boundary() -> None:
    before = datetime(2026, 1, 5, 15, 29, tzinfo=clock.IST)
    after = datetime(2026, 1, 5, 15, 30, tzinfo=clock.IST)
    assert not clock.market_is_closed_for_day(before)
    assert clock.market_is_closed_for_day(after)


def test_settings_defaults_are_paper_only() -> None:
    s = Settings()
    assert s.exchange == "NSE"
    assert s.paper_initial_capital_inr > 0
    assert not hasattr(s, "live_trading")
