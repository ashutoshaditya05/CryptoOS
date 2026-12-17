import argparse
import json
from decimal import Decimal
from pathlib import Path

from pydantic import ValidationError

from app.backtest.engine import ExecutionSettings, replay
from app.market.book_tape import load_tape
from app.strategies.orderbook_imbalance import StrategySettings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay XAUTUSD order-book imbalance research.")
    parser.add_argument("--input", required=True, type=Path, help="Recorded XAUTUSD JSONL capture")
    parser.add_argument("--output", type=Path, help="Write the JSON report to this path")
    parser.add_argument("--settings", type=Path, help="JSON with strategy and execution overrides")
    args = parser.parse_args(argv)
    try:
        overrides = json.loads(args.settings.read_text(encoding="utf-8")) if args.settings else {}
        if not isinstance(overrides, dict) or set(overrides) - {"strategy", "execution"}:
            raise ValueError("Settings must have only strategy and execution objects.")
        strategy = StrategySettings.model_validate(overrides.get("strategy", {}))
        execution = ExecutionSettings.model_validate(overrides.get("execution", {}))
        report = replay(load_tape(args.input), strategy, execution)
    except (OSError, ValueError, ValidationError) as exc:
        parser.error(str(exc))
    payload = json.dumps(
        report,
        indent=2,
        default=lambda value: str(value) if isinstance(value, Decimal) else value,
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
