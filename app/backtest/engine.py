from bisect import bisect_left
from collections import Counter
from dataclasses import asdict, dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.market.book_tape import Tape
from app.market.orderbook import Level, Quote
from app.strategies.orderbook_imbalance import Side, StrategySettings, find_signals

BPS = Decimal(10_000)


class ExecutionSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    initial_equity_usd: Annotated[Decimal, Field(gt=0)] = Decimal("1000")
    risk_fraction: Annotated[Decimal, Field(ge=Decimal("0.02"), le=Decimal("0.05"))] = (
        Decimal("0.02")
    )
    reward_to_risk: Annotated[Decimal, Field(ge=2)] = Decimal("2")
    stop_bps: Annotated[Decimal, Field(gt=0)] = Decimal("10")
    max_notional_multiple: Annotated[Decimal, Field(gt=0, le=10)] = Decimal("3")
    max_depth_share: Annotated[Decimal, Field(gt=0, le=1)] = Decimal("0.10")
    contract_value_xaut: Annotated[Decimal, Field(gt=0)] = Decimal("0.001")
    tick_size_usd: Annotated[Decimal, Field(gt=0)] = Decimal("0.01")
    taker_fee_bps: Annotated[Decimal, Field(ge=0)] = Decimal("1")
    latency_ms: Annotated[int, Field(ge=1)] = 250
    max_hold_seconds: Annotated[int, Field(ge=1, le=3600)] = 60

    @property
    def fee_rate(self) -> Decimal:
        return self.taker_fee_bps / BPS


@dataclass(frozen=True, slots=True)
class Fill:
    contracts: int
    price: Decimal


@dataclass(frozen=True, slots=True)
class Plan:
    entry: Fill
    stop: Decimal
    target: Decimal
    planned_risk_usd: Decimal


@dataclass(frozen=True, slots=True)
class Trade:
    side: Side
    signal_us: int
    entry_us: int
    exit_us: int
    entry_price: Decimal
    exit_price: Decimal
    contracts: int
    stop: Decimal
    target: Decimal
    planned_risk_usd: Decimal
    pnl_usd: Decimal
    reason: str


def sweep(levels: tuple[Level, ...], contracts: int) -> Fill | None:
    if contracts <= 0:
        return None
    remaining = contracts
    total = Decimal(0)
    for price, available in levels:
        count = min(remaining, available)
        total += count * price
        remaining -= count
        if remaining == 0:
            return Fill(contracts, total / contracts)
    return None


def prepare_entry(
    quote: Quote, side: Side, equity: Decimal, settings: ExecutionSettings
) -> Plan | None:
    levels = quote.asks if side == "long" else quote.bids
    reference = levels[0][0]
    stop_fraction = settings.stop_bps / BPS
    fee = settings.fee_rate
    budget = equity * settings.risk_fraction
    approximate_unit_risk = reference * settings.contract_value_xaut * (stop_fraction + 2 * fee)
    cap_risk = int(budget // approximate_unit_risk)
    cap_notional = int(
        equity * settings.max_notional_multiple
        // (reference * settings.contract_value_xaut)
    )
    cap_depth = int(sum(size for _, size in levels) * settings.max_depth_share)
    contracts = min(cap_risk, cap_notional, cap_depth)
    if contracts <= 0:
        return None

    for _ in range(3):
        entry = sweep(levels, contracts)
        if entry is None:
            return None
        price = entry.price
        notional = price * contracts * settings.contract_value_xaut
        notional_cap = equity * settings.max_notional_multiple
        if notional > notional_cap:
            contracts = min(contracts - 1, int(contracts * notional_cap / notional))
            if contracts <= 0:
                return None
            continue
        stop = price * (1 - stop_fraction if side == "long" else 1 + stop_fraction)
        unit_risk = (
            price * (1 + fee) - stop * (1 - fee)
            if side == "long"
            else stop * (1 + fee) - price * (1 - fee)
        ) * settings.contract_value_xaut
        planned_risk = unit_risk * contracts
        if planned_risk <= budget:
            raw_target = (
                (
                    price * (1 + fee)
                    + settings.reward_to_risk * unit_risk / settings.contract_value_xaut
                )
                / (1 - fee)
                if side == "long"
                else (
                    price * (1 - fee)
                    - settings.reward_to_risk * unit_risk / settings.contract_value_xaut
                )
                / (1 + fee)
            )
            if raw_target <= 0:
                return None
            rounding = ROUND_CEILING if side == "long" else ROUND_FLOOR
            target = (
                (raw_target / settings.tick_size_usd).to_integral_value(rounding=rounding)
                * settings.tick_size_usd
            )
            if target <= 0:
                return None
            return Plan(entry, stop, target, planned_risk)
        contracts = min(contracts - 1, int(contracts * budget / planned_risk))
        if contracts <= 0:
            return None
    return None


def _exit_trigger(quote: Quote, side: Side, plan: Plan, expired: bool) -> str | None:
    executable = quote.bid if side == "long" else quote.ask
    if side == "long":
        if executable <= plan.stop:
            return "stop"
        if executable >= plan.target:
            return "target"
    else:
        if executable >= plan.stop:
            return "stop"
        if executable <= plan.target:
            return "target"
    return "time" if expired else None


def _pnl(side: Side, entry: Fill, exit_fill: Fill, settings: ExecutionSettings) -> Decimal:
    direction = 1 if side == "long" else -1
    fees = settings.fee_rate * (entry.price + exit_fill.price)
    return (
        Decimal(direction) * (exit_fill.price - entry.price) - fees
    ) * entry.contracts * settings.contract_value_xaut


def replay(
    tape: Tape, strategy: StrategySettings, execution: ExecutionSettings
) -> dict:
    frames = tape.frames
    times = [frame.time_us for frame in frames]
    signals = find_signals(frames, strategy)
    equity = peak = execution.initial_equity_usd
    max_drawdown = Decimal(0)
    trades: list[Trade] = []
    skipped: Counter[str] = Counter()
    unresolved: dict | None = None
    free_index = -1
    delay_us = execution.latency_ms * 1_000
    quote_age_us = strategy.max_quote_age_ms * 1_000
    hold_us = execution.max_hold_seconds * 1_000_000

    for signal in signals:
        if signal.index <= free_index:
            skipped["position_open"] += 1
            continue
        source = frames[signal.index]
        due = source.time_us + delay_us
        entry_index = bisect_left(times, due, lo=signal.index + 1)
        if entry_index == len(frames) or frames[entry_index].time_us - due > quote_age_us:
            skipped["entry_unobserved"] += 1
            continue
        opened = frames[entry_index]
        quote = opened.quote
        if opened.segment != source.segment or not opened.has_quote(quote_age_us) or quote is None:
            skipped["entry_book_gap"] += 1
            continue
        if quote.spread_bps > strategy.max_spread_bps:
            skipped["entry_wide_spread"] += 1
            continue
        plan = prepare_entry(quote, signal.side, equity, execution)
        if plan is None:
            skipped["entry_size_or_depth"] += 1
            continue

        trigger = None
        exit_due = 0
        for index in range(entry_index + 1, len(frames)):
            frame = frames[index]
            if frame.segment != opened.segment or not frame.has_quote(quote_age_us):
                unresolved = {"reason": "book_gap", "entry_us": opened.time_us}
                break
            current = frame.quote
            assert current is not None
            if trigger is None:
                trigger = _exit_trigger(
                    current, signal.side, plan, frame.time_us >= opened.time_us + hold_us
                )
                if trigger is not None:
                    exit_due = frame.time_us + delay_us
            if trigger is None or frame.time_us < exit_due:
                continue
            if frame.time_us - exit_due > quote_age_us:
                unresolved = {"reason": "exit_unobserved", "entry_us": opened.time_us}
                break
            exit_levels = current.bids if signal.side == "long" else current.asks
            exit_fill = sweep(exit_levels, plan.entry.contracts)
            if exit_fill is None:
                unresolved = {"reason": "insufficient_exit_depth", "entry_us": opened.time_us}
                break
            pnl = _pnl(signal.side, plan.entry, exit_fill, execution)
            equity += pnl
            peak = max(peak, equity)
            max_drawdown = max(max_drawdown, (peak - equity) / peak)
            trades.append(
                Trade(
                    signal.side,
                    source.time_us,
                    opened.time_us,
                    frame.time_us,
                    plan.entry.price,
                    exit_fill.price,
                    plan.entry.contracts,
                    plan.stop,
                    plan.target,
                    plan.planned_risk_usd,
                    pnl,
                    trigger,
                )
            )
            free_index = index
            break
        else:
            unresolved = {"reason": "capture_end", "entry_us": opened.time_us}
        if unresolved is not None:
            break

    wins = [trade.pnl_usd for trade in trades if trade.pnl_usd > 0]
    losses = [-trade.pnl_usd for trade in trades if trade.pnl_usd < 0]
    return {
        "symbol": "XAUTUSD",
        "tape_sha256": tape.sha256,
        "duration_seconds": (times[-1] - times[0]) / 1_000_000 if times else 0,
        "quality": tape.quality,
        "strategy": strategy.model_dump(mode="json"),
        "execution": execution.model_dump(mode="json"),
        "signals": len(signals),
        "closed_trades": len(trades),
        "ending_equity_usd": str(equity),
        "realized_pnl_usd": str(equity - execution.initial_equity_usd),
        "win_rate": str(Decimal(len(wins)) / len(trades)) if trades else None,
        "profit_factor": str(sum(wins) / sum(losses)) if losses else None,
        "closed_drawdown": str(max_drawdown),
        "exits": dict(Counter(trade.reason for trade in trades)),
        "skipped": dict(skipped),
        "unresolved_position": unresolved,
        "trades": [asdict(trade) for trade in trades],
        "limitations": [
            "USD-equivalent P&L; Delta India's INR conversion is not modeled.",
            "Funding, liquidation, queue position, and market impact are not modeled.",
            "Visible depth and fixed latency do not guarantee executable fills.",
        ],
    }
