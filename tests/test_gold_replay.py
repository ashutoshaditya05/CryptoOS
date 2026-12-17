import json
from decimal import Decimal
from pathlib import Path
from zlib import crc32

import pytest
from pydantic import ValidationError

from app.backtest.engine import ExecutionSettings, Fill, _pnl, prepare_entry, replay
from app.market.book_tape import Frame, Tape, load_tape, signed_size
from app.market.orderbook import Quote
from app.strategies.orderbook_imbalance import StrategySettings, find_signals


def quote(bid: str, *, bid_size: int = 1000, ask_size: int = 100) -> Quote:
    price = Decimal(bid)
    return Quote(
        ((price, bid_size), (price - Decimal("0.01"), bid_size)),
        ((price + Decimal("0.01"), ask_size), (price + Decimal("0.02"), ask_size)),
    )


def test_delta_tape_validates_symbol_and_taker_direction(tmp_path: Path) -> None:
    assert signed_size({"r": "t", "s": 12.0}) == 12
    assert signed_size({"r": "m", "s": 3.0}) == -3
    path = tmp_path / "xaut.jsonl"
    snapshot = {
        "type": "ob_updates",
        "sy": "XAUTUSD",
        "action": "snapshot",
        "seq": 10,
        "a": [["100.01", "100"]],
        "b": [["100.00", "1000"]],
        "cs": crc32(b"100.01:100|100.00:1000"),
    }
    rows = [
        {"schema": 1, "venue": "delta_india", "symbol": "XAUTUSD"},
        {"arrival_us": 1, "connection": 1, "message": snapshot},
        {
            "arrival_us": 2,
            "connection": 1,
            "message": {"type": "trades", "sy": "XAUTUSD", "r": "t", "s": 12.0},
        },
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    tape = load_tape(path)
    assert tape.quality["book_snapshots"] == 1
    assert tape.frames[-1].signed_contracts == 12

    rows[0]["symbol"] = "BTCUSD"
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="XAUTUSD capture"):
        load_tape(path)


def test_persistent_imbalance_requires_matching_aggressive_flow() -> None:
    long_book = quote("100")
    short_book = quote("100", bid_size=100, ask_size=1000)
    frames = [
        Frame(0, 1, long_book, 0),
        Frame(1_000_000, 1, long_book, 0, -30),
        Frame(1_600_000, 1, long_book, 0, 20),
        Frame(2_000_000, 1, short_book, 2_000_000),
        Frame(3_000_000, 1, short_book, 2_000_000, -20),
        Frame(3_600_000, 1, short_book, 2_000_000, -20),
    ]
    settings = StrategySettings(levels=2, cooldown_seconds=0)
    signals = find_signals(frames, settings)
    assert [(signal.index, signal.side) for signal in signals] == [(5, "short")]
    assert signals[0].aggressive_share > Decimal("0.6")


@pytest.mark.parametrize("side", ["long", "short"])
def test_planned_risk_and_target_respect_account_rules(side: str) -> None:
    book = quote("100", bid_size=100_000, ask_size=100_000)
    settings = ExecutionSettings()
    plan = prepare_entry(book, side, Decimal("1000"), settings)
    assert plan is not None
    assert Decimal(0) < plan.planned_risk_usd <= Decimal("20")
    assert plan.entry.price * plan.entry.contracts * settings.contract_value_xaut <= 3000
    target_pnl = _pnl(side, plan.entry, Fill(plan.entry.contracts, plan.target), settings)
    assert target_pnl >= plan.planned_risk_usd * 2


def test_risk_and_reward_settings_reject_out_of_bounds_values() -> None:
    with pytest.raises(ValidationError):
        ExecutionSettings(risk_fraction="0.06")
    with pytest.raises(ValidationError):
        ExecutionSettings(reward_to_risk="1.9")


def test_notional_cap_applies_after_depth_slippage() -> None:
    book = Quote(
        ((Decimal("100"), 500_000),),
        ((Decimal("100.01"), 1), (Decimal("100.50"), 500_000)),
    )
    settings = ExecutionSettings()
    plan = prepare_entry(book, "long", Decimal("1000"), settings)
    assert plan is not None
    assert plan.entry.price * plan.entry.contracts * settings.contract_value_xaut <= 3000


def test_replay_waits_for_entry_and_exit_latency() -> None:
    base = quote("100")
    frames = [
        Frame(0, 1, base, 0),
        Frame(1_600_000, 1, base, 0, 20),
        Frame(1_700_000, 1, quote("101"), 1_700_000),
        Frame(2_000_000, 1, base, 2_000_000),
        Frame(3_000_000, 1, quote("100.30"), 3_000_000),
        Frame(3_500_000, 1, quote("100.25"), 3_500_000),
    ]
    report = replay(
        Tape(frames, {"book_snapshots": 1, "trade_prints": 1}, "test"),
        StrategySettings(levels=2),
        ExecutionSettings(),
    )
    assert report["signals"] == 1
    assert report["closed_trades"] == 1
    trade = report["trades"][0]
    assert trade["entry_us"] == 2_000_000
    assert trade["entry_price"] == Decimal("100.01")
    assert trade["exit_us"] == 3_500_000
    assert trade["exit_price"] == Decimal("100.25")
    assert trade["reason"] == "target"


def test_replay_censors_an_open_trade_after_book_gap() -> None:
    base = quote("100")
    frames = [
        Frame(0, 1, base, 0),
        Frame(1_600_000, 1, base, 0, 20),
        Frame(2_000_000, 1, base, 2_000_000),
        Frame(3_000_000, 2, None, 2_000_000),
    ]
    report = replay(
        Tape(frames, {"book_snapshots": 1, "trade_prints": 1}, "test"),
        StrategySettings(levels=2),
        ExecutionSettings(),
    )
    assert report["signals"] == 1
    assert report["closed_trades"] == 0
    assert report["unresolved_position"]["reason"] == "book_gap"
    assert report["realized_pnl_usd"] == "0"
