# TradeOS

[![License: MIT](https://img.shields.io/badge/License-MIT-D4AF37?style=for-the-badge&labelColor=1B1B1B)](LICENSE)

![TradeOS wordmark next to an illustrated candlestick chart](docs/assets/tradeos-cover.jpg)

TradeOS is a local XAUTUSD strategy project for Delta Exchange India. XAUTUSD is a tokenized gold perpetual, not spot XAU/USD. The intended path is to automate a defined strategy, backtest it on historical data, run it in paper mode, and consider live trading only after agreed evaluation criteria are met.

**Current state:** this cleanup leaves the public market-data foundation. There is no active strategy, backtest engine, paper trader, or order-placement path yet. The old BTC strategy and its assumptions were removed; they should not be used for XAUTUSD.

## Setup

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```powershell
uv sync --locked
uv run alembic upgrade head
```

The migration creates the candle index in `data/tradeos.sqlite3`. Candle payloads are stored as Parquet files under `data/candles/`. Old BTC recordings and archived reports in ignored `data/` remain untouched. The current API only queries XAUTUSD candles.

## Backfill XAUTUSD candles

Pass aligned UTC bounds for closed candles. The command checks that Delta lists `XAUTUSD` as `perpetual_futures` before importing.

```powershell
uv run python -m app.backfill --timeframe 5m --start 2026-12-16T00:00:00Z --end 2026-12-16T01:00:00Z
```

The backfill pages long windows, validates bars, and reports missing intervals. It uses Delta's public API and does not need a key.

## Inspect stored data

```powershell
uv run uvicorn app.main:app --reload
```

- `GET /health` checks local storage.
- `GET /markets` returns the configured XAUTUSD market.
- `GET /candles?start=2026-12-16T00:00:00Z&end=2026-12-16T01:00:00Z&timeframe=5m` returns stored candles.

## Record public market events

```powershell
uv run python -m app.market.book_capture --output data/xautusd-session.jsonl --seconds 600
```

The recorder subscribes to XAUTUSD depth, trades, and mark price. It validates depth sequence and checksum and writes the raw feed to a new JSONL file.

## Strategy workflow

1. Specify the XAUTUSD entry, exit, sizing, fees, funding, and risk rules before testing.
2. Backtest on historical sessions with realistic execution and separate development and evaluation periods.
3. Automate the same rules in paper mode and compare signals and fills with the backtest assumptions.
4. Define pass criteria and review paper results. Promote to live trading only if the criteria are met and live mode is explicitly enabled; otherwise continue in paper mode.

No results or pass criteria have been set yet, so live trading is not enabled.

## Check the code

```powershell
uv run pytest -q
uv run ruff check .
```

References: [Delta's XAUT contract guide](https://prod-landing-page.delta.exchange/futures-guide-tether-gold-token), [Delta API documentation](https://docs.delta.exchange/).
