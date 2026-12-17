# XAUTUSD order-book imbalance candidate

This is a research hypothesis for Delta Exchange India's XAUTUSD perpetual. It is not a validated profitable strategy.

## Entry

- Reconstruct the book from `ob_updates` snapshots and incremental updates. Reject a broken depth sequence or checksum and start a new segment after reconnecting.
- Sum contract size at the five best bid and ask levels. Imbalance is `(bid size − ask size) / (bid size + ask size)`.
- Require imbalance at least **+0.35** for a long or at most **−0.35** for a short for **1.5 seconds**, with a spread no wider than **5 bps**.
- Over the most recent **3 seconds**, require at least **5 net aggressive contracts** in the signal direction and at least **60%** of aggressive volume on that side. Delta's trade `r` field identifies the buyer's role: `t` means an aggressive buy and `m` means an aggressive sell.
- Emit one signal per uninterrupted imbalance episode, with a **30-second** cooldown. A fresh verified book is required; quotes more than **5 seconds** old are rejected.

These fixed defaults are a starting hypothesis, not parameters optimized on the pilot. Flow confirmation aims to avoid trading a large passive quote without matching aggressive activity. The signal uses only messages received by its decision timestamp.

## Execution and risk model

- Start with **$1,000 USD-equivalent equity**. Planned loss at the stop, including entry and exit taker fees, is capped at **2%** of current equity by default. Configuration permits **2–5%**.
- Limit entry notional to **3× current equity** and use at most **10% of visible entry-side depth**. This can result in planned risk below 2%.
- Use Delta's observed **0.001 XAUT per contract**, **$0.01 tick**, and **1 bp taker fee per side** as defaults. Recheck product metadata before using the results for a new period.
- Model a **250 ms** delay for both entry and exit. Sweep visible asks for longs and bids for shorts; require full depth for the modeled size.
- Place a trigger **10 bps** from average entry price. The target is rounded to a tradable tick and gives at least **2×** the planned net stop loss after modeled fees. Exit on stop, target, or after **60 seconds**.
- A broken book or missing executable exit censors the open position. It is not counted as a profitable close. Realized loss can exceed the planned 2–5% if prices gap or fills slip.

The replay reports USD-equivalent P&L. It does not model INR conversion, funding, liquidation, queue position, or market impact. It uses visible depth and fixed latency, so its simulated fills are not guaranteed live fills. No live or paper order placement exists yet.

## Initial test

The 2026-12-17 pilot was 178.859 seconds of public XAUTUSD data: 1 verified snapshot, 538 book updates, 287 trades, and 88 mark-price messages. The fixed candidate generated one short signal and one 60-second time exit, with modeled net P&L of **−$0.47**. The trade's planned stop loss was **$3.60** after the notional cap. This is a feed and replay smoke test only; it provides no reliable estimate of expected return.

References: [Delta API/WebSocket specification](https://docs.delta.exchange/), [Delta XAUT contract guide](https://prod-landing-page.delta.exchange/futures-guide-tether-gold-token), [order-flow imbalance research](https://arxiv.org/abs/1011.6402).
