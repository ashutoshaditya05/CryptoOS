import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app.market.orderbook import SYMBOL, BookError, OrderBook, Quote


@dataclass(frozen=True, slots=True)
class Frame:
    time_us: int
    segment: int
    quote: Quote | None
    quote_us: int
    signed_contracts: int = 0

    def has_quote(self, max_age_us: int) -> bool:
        return self.quote is not None and 0 <= self.time_us - self.quote_us <= max_age_us


@dataclass(frozen=True, slots=True)
class Tape:
    frames: list[Frame]
    quality: dict[str, int]
    sha256: str


def signed_size(message: dict) -> int:
    try:
        size = Decimal(str(message["s"]))
    except (KeyError, InvalidOperation, TypeError) as exc:
        raise ValueError("Invalid trade size.") from exc
    role = message.get("r")
    if role not in ("m", "t") or not size.is_finite() or size <= 0 or size % 1:
        raise ValueError("Invalid trade buyer role or contract size.")
    # Delta reports the buyer's role: taker buyer means aggressive buy.
    return int(size) if role == "t" else -int(size)


def load_tape(path: Path) -> Tape:
    frames: list[Frame] = []
    quality: Counter[str] = Counter()
    digest = hashlib.sha256()
    book = OrderBook()
    quote: Quote | None = None
    connection = previous_time = segment = quote_us = 0

    with path.open("rb") as stream:
        header = stream.readline()
        if json.loads(header) != {"schema": 1, "venue": "delta_india", "symbol": SYMBOL}:
            raise ValueError(f"{path} is not a Delta India {SYMBOL} capture.")
        digest.update(header)

        for line_number, raw in enumerate(stream, start=2):
            try:
                row = json.loads(raw)
                time_us, source, message = row["arrival_us"], row["connection"], row["message"]
                if (
                    type(time_us) is not int
                    or time_us < previous_time
                    or type(source) is not int
                    or source < max(1, connection)
                    or not isinstance(message, dict)
                ):
                    raise ValueError("Invalid capture order or envelope.")
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Invalid capture line {line_number} in {path}.") from exc

            digest.update(raw)
            previous_time = time_us
            if source != connection:
                connection = source
                segment += 1
                book = OrderBook()
                quote = None
                quality["connections"] += 1

            kind = message.get("type")
            symbol = message.get("sy", message.get("symbol"))
            signed = 0
            if kind == "ob_updates" and symbol == SYMBOL:
                if message.get("action") == "snapshot" and quote is not None:
                    segment += 1
                try:
                    quote = book.apply(message)
                except BookError as exc:
                    segment += 1
                    quote = None
                    book = OrderBook()
                    quality[f"book_error: {exc}"] += 1
                else:
                    quote_us = time_us
                    quality[f"book_{message['action']}s"] += 1
            elif kind == "trades" and symbol == SYMBOL:
                try:
                    signed = signed_size(message)
                except ValueError as exc:
                    raise ValueError(f"Invalid trade on line {line_number}.") from exc
                quality["trade_prints"] += 1
            elif kind == "mark_price" and symbol == f"MARK:{SYMBOL}":
                quality["mark_prices"] += 1
                continue
            else:
                continue
            frames.append(Frame(time_us, segment, quote, quote_us, signed))

    if not quality["book_snapshots"]:
        raise ValueError("The capture has no verified XAUTUSD book snapshot.")
    return Tape(frames, dict(quality), digest.hexdigest())
