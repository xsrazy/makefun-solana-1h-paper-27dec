"""Solana 1h paper strategy E2 for agent-fun/bars-replay/v1.

E2 is a mean-reversion strategy. It keeps a small floor weight in every
symbol, raises up to five oversold symbols to a larger held weight, and
removes a held symbol after RSI recovery or a six percent fall from its
entry-decision close. A twelve-bar cooldown follows each exit. If trading
activity is still low at the specified checkpoints, every symbol receives
at least a ten percent target weight so the entry does not stay too idle.

This E2 specification was the winner of the design duel against ABC-72.
The implementation below follows that winning E2 specification directly:
simple-average RSI14, RSI below 30 for entry, RSI above 60 or the stop
condition for exit, five held symbols at most, and target-weight orders
with sells submitted before buys.
"""

import os
import sys

sys.path.insert(
    0,
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"),
)

import makefun_bars


history = {}
mr_held = {}
cooldown_until = {}
fills = 0


def rsi14(closes):
    """Return simple-average RSI14 for a list of closes."""
    period = min(14, len(closes) - 1)
    if period <= 0:
        return 50.0

    changes = [
        closes[index] - closes[index - 1]
        for index in range(len(closes) - period, len(closes))
    ]
    gains = sum(max(change, 0.0) for change in changes) / period
    losses = sum(max(-change, 0.0) for change in changes) / period

    if losses == 0:
        return 100.0

    relative_strength = gains / losses
    return 100.0 - 100.0 / (1.0 + relative_strength)


def target_weights(symbols, bar):
    """Update mean-reversion holdings and return target weights."""
    for symbol in list(mr_held):
        closes = history.get(symbol, [])
        if not closes:
            continue

        close = closes[-1]
        entry_close = mr_held[symbol]
        if rsi14(closes) > 60 or close < entry_close * (1 - 0.06):
            del mr_held[symbol]
            cooldown_until[symbol] = bar + 12

    candidates = []
    for symbol in symbols:
        if symbol in mr_held:
            continue
        # A symbol is eligible again when bar reaches cooldown_until.
        if cooldown_until.get(symbol, -1) > bar:
            continue

        closes = history.get(symbol, [])
        if not closes:
            continue

        rsi = rsi14(closes)
        if rsi < 30:
            candidates.append((rsi, symbol))

    candidates.sort(key=lambda candidate: candidate[0])

    for _, symbol in candidates:
        if len(mr_held) >= 5:
            break
        mr_held[symbol] = history[symbol][-1]

    weights = {symbol: 0.025 for symbol in symbols}
    for symbol in mr_held:
        if symbol in weights:
            weights[symbol] = 0.16

    if (bar >= 24 and fills < 8) or (bar >= 48 and fills < 10):
        weights = {
            symbol: max(weight, 0.10)
            for symbol, weight in weights.items()
        }

    return weights


def on_batch(state, batch):
    """Record fills and closes, then return target-weight orders."""
    global fills

    for fill in batch.get("fills", []):
        client_id = str(fill.get("client_id", ""))
        if fill.get("status") == "filled" and not client_id.startswith("_"):
            fills += 1

    for bar_data in batch.get("bars", []):
        symbol = bar_data["symbol"]
        price_scale = int(state.symbols[symbol]["price_scale"])
        close = int(bar_data["c"]) / 10**price_scale
        history.setdefault(symbol, []).append(close)

    if state.warming_up:
        return []

    symbols = [item["symbol"] for item in state.hello["symbols"]]
    bar = state.seq - state.warmup_bars
    weights = target_weights(symbols, bar)

    equity = state.equity
    band = 0.02 * equity
    fees = state.hello.get("fees", {})
    min_notional = int(
        fees.get(
            "min_notional_quote_units",
            fees.get("min_notional", 0),
        )
    )
    max_orders = int(state.hello["caps"]["max_orders_per_bar"])
    orders = []

    for symbol in symbols:
        if len(orders) >= max_orders:
            break

        held = state.positions.get(symbol)
        if held is None or held.qty <= 0:
            continue

        current_value = state.value(symbol, held.qty)
        target_value = int(min(weights.get(symbol, 0.025), 0.24) * equity)
        excess = current_value - target_value

        if excess > max(min_notional, band) and current_value > 0:
            qty = int(held.qty * excess / current_value)
            qty = max(1, min(held.qty, qty))
            orders.append(
                {
                    "side": "sell",
                    "symbol": symbol,
                    "qty": qty,
                    "max_slippage_bps": 1000,
                }
            )

    cash_left = state.cash
    minimum_buy = max(min_notional, int(0.008 * equity))

    for symbol in symbols:
        if len(orders) >= max_orders:
            break

        held = state.positions.get(symbol)
        current_value = state.value(symbol, held.qty) if held else 0
        target_value = int(min(weights.get(symbol, 0.025), 0.24) * equity)
        deficit = target_value - current_value

        if deficit <= band:
            continue

        notional = int(
            min(
                deficit,
                cash_left,
                state.weight_room(symbol),
            )
        )
        if notional < minimum_buy:
            continue

        orders.append(
            {
                "side": "buy",
                "symbol": symbol,
                "notional_quote_units": notional,
                "max_slippage_bps": 1000,
            }
        )
        cash_left -= notional

    return orders


makefun_bars.run(on_batch)
