# Delta India tokenized gold market data

The first market is Delta Exchange India's `XAUTUSD` perpetual. Its underlying is XAUT (Tether Gold), its quote is USD, and Delta's product catalog must report `perpetual_futures` before a candle backfill starts. This differs from spot XAU/USD.

The adapter calls Delta India's public REST API and keeps Decimal OHLC values and UTC candle boundaries. Public WebSocket capture records XAUTUSD order-book, trade, and mark-price messages for strategy research.

The old BTC recordings and database were cleared before XAUTUSD strategy research. The historical Alembic migrations remain for schema compatibility.

The first XAUTUSD imbalance candidate and offline replay are documented in [the strategy specification](../strategy/xautusd-orderbook-imbalance.md). Paper and live execution are not implemented. Live execution requires explicit activation after review of backtest and paper results.

References: [Delta XAUT contract guide](https://prod-landing-page.delta.exchange/futures-guide-tether-gold-token), [Delta API documentation](https://docs.delta.exchange/).
