# Delta India tokenized gold market data

The first market is Delta Exchange India's `XAUTUSD` perpetual. Its underlying is XAUT (Tether Gold), its quote is USD, and Delta's product catalog must report `perpetual_futures` before a candle backfill starts. This differs from spot XAU/USD.

The adapter calls Delta India's public REST API and keeps Decimal OHLC values and UTC candle boundaries. Public WebSocket capture records XAUTUSD order-book, trade, and mark-price messages for strategy research.

Existing BTC recordings and archived reports under ignored `data/` remain local and are not read by the XAUTUSD endpoints. The historical Alembic migrations remain so existing databases can still be opened without discarding archived data.

The intended next stage is to define an XAUTUSD strategy, backtest it, and automate it in paper mode. Live execution requires explicit activation after review of the strategy's results.

References: [Delta XAUT contract guide](https://prod-landing-page.delta.exchange/futures-guide-tether-gold-token), [Delta API documentation](https://docs.delta.exchange/).
