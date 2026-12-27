#!/usr/bin/env python3
"""Hourly SOL/USDC paper-trading bot (agent-fun/bars-replay/v1).

Strategy: RSI mean-reversion sleeve + always-on core floor + activity floor.
- Core floor: 2.5% of equity in every symbol (17.5% total) from the first
  tradable bar, so the bot always participates and always has fills.
- Mean-reversion sleeve: buy symbols whose 14-bar RSI (simple-average form,
  cold-started from the window's own bars) drops below 30, up to 5 at once,
  16% of equity each; exit when RSI rises above 60 or price falls 6% below
  the entry-decision close (stop), then a 12-bar re-entry cooldown.
- Activity floor: if fewer than 8 fills by scored bar 24 (or fewer than 10
  by bar 48), top every symbol up to 10% of equity. This guards the
  minimum-trades rule in a strong uptrend where RSI never gets oversold.
Orders are target-weight rebalances with a 2%-of-equity no-trade band,
decided on each bar's close and filled by the harness at the next open.
Deterministic, standard library only; vendor/makefun_bars.py speaks the wire.

Candidate E2, picked in a head-to-head duel against the GPT candidate
ABC-72: E2 is the submitted strategy, ABC-72 was not used.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

RSI_PERIOD = 14
RSI_BUY = 30.0
RSI_SELL = 60.0
STOP = 0.06
COOLDOWN = 12
MAX_MR = 5
MR_WEIGHT = 0.16
FLOOR_WEIGHT = 0.025
ACTIVITY_WEIGHT = 0.10
BAND = 0.02
MAX_WEIGHT = 0.24
MAX_SLIPPAGE_BPS = 1000

history = {}      # symbol -> [close, ...] in USDC
mr_held = {}      # symbol -> entry-decision close
cooldown_until = {}  # symbol -> scored bar index
fills = 0


def rsi(xs, period=RSI_PERIOD):
    if len(xs) < period + 1:
        period = len(xs) - 1
    if period <= 0:
        return 50.0
    gains = 0.0
    losses = 0.0
    for a, b in zip(xs[-period - 1:-1], xs[-period:]):
        d = b - a
        if d > 0:
            gains += d
        else:
            losses -= d
    if losses == 0:
        return 100.0
    rs = (gains / period) / (losses / period)
    return 100.0 - 100.0 / (1.0 + rs)


def target_weights(symbols, bar):
    """Desired weight per symbol for this bar."""
    for sym in list(mr_held):
        xs = history.get(sym, [])
        if xs and (rsi(xs) > RSI_SELL or xs[-1] < mr_held[sym] * (1.0 - STOP)):
            del mr_held[sym]
            cooldown_until[sym] = bar + COOLDOWN
    candidates = []
    for sym in symbols:
        xs = history.get(sym, [])
        if sym in mr_held or cooldown_until.get(sym, -1) > bar or not xs:
            continue
        value = rsi(xs)
        if value < RSI_BUY:
            candidates.append((value, sym))
    for _, sym in sorted(candidates):
        if len(mr_held) >= MAX_MR:
            break
        mr_held[sym] = history[sym][-1]

    weights = {sym: FLOOR_WEIGHT for sym in symbols}
    for sym in mr_held:
        weights[sym] = MR_WEIGHT
    if (bar >= 24 and fills < 8) or (bar >= 48 and fills < 10):
        for sym in symbols:
            weights[sym] = max(weights[sym], ACTIVITY_WEIGHT)
    return weights


def on_batch(state, batch):
    global fills
    for fill in batch.get("fills", []):
        if fill.get("status") == "filled" and not str(fill.get("client_id", "")).startswith("_"):
            fills += 1
    for bar in batch["bars"]:
        sym = bar["symbol"]
        scale = state.symbols[sym]["price_scale"]
        history.setdefault(sym, []).append(int(bar["c"]) / 10 ** scale)
    if state.warming_up:
        return []

    symbols = [s["symbol"] for s in state.hello["symbols"]]
    bar_index = state.seq - state.warmup_bars
    weights = target_weights(symbols, bar_index)

    equity = state.equity
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    band = int(BAND * equity)
    values = {}
    for sym in symbols:
        held = state.positions.get(sym)
        values[sym] = state.value(sym, held.qty) if held else 0

    orders = []
    for sym in symbols:
        held = state.positions.get(sym)
        if not held or held.qty <= 0 or values[sym] <= 0:
            continue
        desired = int(min(MAX_WEIGHT, weights.get(sym, 0.0)) * equity)
        excess = values[sym] - desired
        if excess > max(min_notional, band):
            qty = held.qty * excess // values[sym]
            if qty > 0:
                orders.append({"side": "sell", "symbol": sym, "qty": qty,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})

    cash_left = state.cash
    for sym in symbols:
        desired = int(min(MAX_WEIGHT, weights.get(sym, 0.0)) * equity)
        deficit = desired - values[sym]
        notional = min(deficit, cash_left, state.weight_room(sym))
        if deficit > band and notional >= max(min_notional, int(0.008 * equity)):
            orders.append({"side": "buy", "symbol": sym,
                           "notional_quote_units": notional,
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
            cash_left -= notional

    return orders[: state.hello["caps"]["max_orders_per_bar"]]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
