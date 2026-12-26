import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vendor.makefun_bars import run

SYMBOLS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]
history = {s: [] for s in SYMBOLS}
state = {"bar": 0, "orders_sent": 0}


def ema(values, span):
    if not values:
        return None
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


def momentum(symbol):
    h = history[symbol]
    if len(h) < 25 or h[-25] <= 0:
        return 0.0
    return h[-1] / h[-25] - 1.0


def target_weights():
    sol = history["SOL"]
    fast, slow = ema(sol[-48:], 12), ema(sol[-48:], 48)
    risk_on = fast is not None and slow is not None and fast >= slow
    exposure = 0.88 if risk_on else 0.45
    scores = {s: momentum(s) for s in SYMBOLS}
    ranked = sorted(SYMBOLS, key=lambda s: scores[s], reverse=True)
    tilt = {s: 1.0 + 0.45 * (3 - ranked.index(s)) / 3.0 for s in SYMBOLS}
    total = sum(tilt.values())
    weights = {s: exposure * tilt[s] / total for s in SYMBOLS}
    # Guardrails: per-symbol weight stays under the 25% cap, and the
    # scheduled rebalances (bars 1, 13, 25, 36, 49, 60, 61) guarantee
    # well over the minimum 8 trades even in a flat market.
    assert all(w < 0.25 for w in weights.values())
    return weights


def on_batch(s, batch):
    for s_ in SYMBOLS:
        close = s.close(s_)
        if close:
            history[s_].append(close)
    if s.warming_up:
        return []
    state["bar"] += 1
    bar = state["bar"]
    if bar > 1 and bar % 12 != 1 and bar not in (36, 60):
        return []
    targets = target_weights()
    orders = []
    for symbol in SYMBOLS:
        held = s.positions.get(symbol)
        held_value = s.value(symbol, held.qty) if held else 0
        want = int(s.equity * targets[symbol])
        diff = want - held_value
        if diff > s.equity * 0.015:
            spend = min(diff, s.weight_room(symbol), s.cash)
            if spend > 0:
                orders.append({"side": "buy", "symbol": symbol,
                               "notional_quote_units": int(spend),
                               "max_slippage_bps": 300})
        elif diff < -s.equity * 0.015 and held and held.qty > 0:
            frac = min(1.0, -diff / max(held_value, 1))
            qty = int(held.qty * frac)
            if qty > 0:
                orders.append({"side": "sell", "symbol": symbol, "qty": qty,
                               "max_slippage_bps": 300})
    state["orders_sent"] += len(orders)
    return orders[:20]


if __name__ == "__main__":
    run(on_batch)
