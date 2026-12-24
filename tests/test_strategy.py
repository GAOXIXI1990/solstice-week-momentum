"""Offline checks: session clock, tag counter, caps arithmetic."""

import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
os.environ.setdefault("CT_API_KEY", "test")
os.environ.setdefault("RACE_COMMIT8", "deadbeef")

import strategy  # noqa: E402


def at(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc
    )


def test_market_clock():
    assert strategy.market_open(at("2026-12-24T15:00:00Z"))  # Thu session
    assert not strategy.market_open(at("2026-12-24T18:30:00Z"))  # early close
    assert not strategy.market_open(at("2026-12-25T15:00:00Z"))  # Christmas
    assert not strategy.market_open(at("2026-12-26T15:00:00Z"))  # Saturday
    assert not strategy.market_open(at("2026-12-27T15:00:00Z"))  # Sunday
    assert strategy.market_open(at("2026-12-30T20:00:00Z"))  # last session
    assert not strategy.market_open(at("2026-12-30T21:30:00Z"))  # after close
    assert not strategy.market_open(at("2026-12-28T14:00:00Z"))  # pre-open


def test_tag_counter_persists():
    with tempfile.TemporaryDirectory() as tmp:
        strategy.STATE_FILE = Path(tmp) / "state.json"
        state = strategy.load_state()
        assert strategy.next_tag(state) == "mf1.deadbeef.1"
        assert strategy.next_tag(state) == "mf1.deadbeef.2"
        reloaded = strategy.load_state()
        assert strategy.next_tag(reloaded) == "mf1.deadbeef.3"


def test_caps():
    equity = 100_000.0
    assert strategy.MAX_EXPOSURE * equity == 35_000.0
    assert strategy.PER_SYMBOL_CAP * equity == 10_000.0
    assert strategy.MAX_ORDER_USD <= 900
    assert strategy.STOP_LOSS == -0.025


if __name__ == "__main__":
    test_market_clock()
    test_tag_counter_persists()
    test_caps()
    print("all strategy tests passed")
