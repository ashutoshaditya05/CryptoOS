# TradeOS

[![License: MIT](https://img.shields.io/badge/License-MIT-D4AF37?style=for-the-badge&labelColor=1B1B1B)](LICENSE)

![TradeOS wordmark next to an illustrated candlestick chart](docs/assets/tradeos-cover.jpg)

TradeOS is a local XAUTUSD strategy project for Delta Exchange India. XAUTUSD is a tokenized gold perpetual, not spot XAU/USD. The intended path is to test a defined strategy on historical data, run it in paper mode, and consider live trading only after agreed evaluation criteria are met.

**Current state:** the first order-book imbalance candidate and offline replay are available. There is no paper trader or order-placement path yet.

## Setup

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```powershell
uv sync --locked
uv run alembic upgrade head
```

The migration creates the candle index in `data/tradeos.sqlite3`. Candle payloads are stored as Parquet files under `data/candles/`. The ignored `data/` directory holds local captures and reports. The current API only queries XAUTUSD candles.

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

## Replay the first strategy

```powershell
uv run python -m app.backtest --input data/xautusd-session.jsonl --output data/xautusd-report.json
```

The candidate requires a persistent five-level book imbalance, matching aggressive trade flow, and a tight spread. It can trade long or short. The replay starts with **$1,000**, limits planned risk to **2% per trade** by default (configurable to 5%), caps notional at **3× equity**, and sets a fee-adjusted target of at least **2:1** against the planned stop. Entries and exits use delayed, depth-walking fills. See [the strategy specification](docs/strategy/xautusd-orderbook-imbalance.md) for exact rules and limitations.

Use `--settings path/to/settings.json` to override the `strategy` and `execution` settings in the JSON report. The replay does not submit orders.

The first three-minute XAUTUSD pilot verified feed parsing and replay: one signal, one time exit, and **−$0.47** modeled net P&L. That sample cannot establish an edge or select a best strategy. Gather independent sessions across different market conditions before evaluating profitability.

## Strategy workflow

1. Record independent XAUTUSD sessions and replay the fixed rules, with a separate evaluation period.
2. Review costs, unresolved trades, drawdowns, and performance across market conditions.
3. Automate the same rules in paper mode and compare its signals and fills with replay assumptions.
4. Define pass criteria and review paper results. Promote to live trading only if the criteria are met and live mode is explicitly enabled; otherwise continue in paper mode.

No results or pass criteria have been set yet, so live trading is not enabled.

## Check the code

```powershell
uv run pytest -q
uv run ruff check .
```

References: [Delta's XAUT contract guide](https://prod-landing-page.delta.exchange/futures-guide-tether-gold-token), [Delta API documentation](https://docs.delta.exchange/).
