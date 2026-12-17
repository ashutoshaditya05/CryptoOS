from collections import deque
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.market.book_tape import Frame
from app.market.orderbook import QUOTE_DEPTH

type Side = Literal["long", "short"]


class StrategySettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    levels: Annotated[int, Field(ge=1, le=QUOTE_DEPTH)] = 5
    imbalance_threshold: Annotated[Decimal, Field(gt=0, lt=1)] = Decimal("0.35")
    persistence_ms: Annotated[int, Field(ge=100)] = 1_500
    flow_window_ms: Annotated[int, Field(ge=100)] = 3_000
    min_net_taker_contracts: Annotated[int, Field(ge=1)] = 5
    min_aggressive_share: Annotated[Decimal, Field(gt=Decimal("0.5"), le=1)] = Decimal("0.60")
    max_quote_age_ms: Annotated[int, Field(ge=100)] = 5_000
    max_spread_bps: Annotated[Decimal, Field(gt=0)] = Decimal("5")
    cooldown_seconds: Annotated[int, Field(ge=0)] = 30


@dataclass(frozen=True, slots=True)
class Signal:
    index: int
    side: Side
    imbalance: Decimal
    net_taker_contracts: int
    aggressive_share: Decimal
    spread_bps: Decimal


def find_signals(frames: list[Frame], settings: StrategySettings) -> list[Signal]:
    signals: list[Signal] = []
    recent: deque[tuple[int, int]] = deque()
    net = total = 0
    segment = None
    side: Side | None = None
    above_since = cooldown_until = 0
    emitted = False
    quote_age_us = settings.max_quote_age_ms * 1_000
    persistence_us = settings.persistence_ms * 1_000
    flow_window_us = settings.flow_window_ms * 1_000

    for index, frame in enumerate(frames):
        if frame.segment != segment:
            segment = frame.segment
            recent.clear()
            net = total = 0
            side = None
            emitted = False
        cutoff = frame.time_us - flow_window_us
        while recent and recent[0][0] < cutoff:
            _, signed = recent.popleft()
            net -= signed
            total -= abs(signed)
        if frame.signed_contracts:
            recent.append((frame.time_us, frame.signed_contracts))
            net += frame.signed_contracts
            total += abs(frame.signed_contracts)

        quote = frame.quote
        if not frame.has_quote(quote_age_us) or quote is None:
            side = None
            emitted = False
            continue
        imbalance = quote.imbalance(settings.levels)
        spread = quote.spread_bps
        if imbalance is None or spread > settings.max_spread_bps:
            side = None
            emitted = False
            continue
        current: Side | None = None
        if imbalance >= settings.imbalance_threshold:
            current = "long"
        elif imbalance <= -settings.imbalance_threshold:
            current = "short"
        if current is None:
            side = None
            emitted = False
            continue
        if current != side:
            side = current
            above_since = frame.time_us
            emitted = False
        if emitted or frame.time_us < cooldown_until:
            continue
        if frame.time_us - above_since < persistence_us or total == 0:
            continue
        aligned_net = net if current == "long" else -net
        aggressive_share = Decimal(total + aligned_net) / (2 * total)
        if (
            aligned_net < settings.min_net_taker_contracts
            or aggressive_share < settings.min_aggressive_share
        ):
            continue
        signals.append(Signal(index, current, imbalance, net, aggressive_share, spread))
        emitted = True
        cooldown_until = frame.time_us + settings.cooldown_seconds * 1_000_000

    return signals
