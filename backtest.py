"""Walk-forward historical check for the current 1-minute multi-timeframe rule.
Each decision uses only candles available at that point; outcome is next candle close.
This is a research metric, not a payout-adjusted profit simulation.
"""
from main import ASSETS, aggregate_candles, api_get, ema, find_po_symbol, get_symbols, rsi, candle_timestamp


def _vote(prefix):
    if len(prefix) < 120:
        return None
    closes = [float(c["close"]) for c in prefix]
    e9, e21, e50 = ema(closes, 9), ema(closes, 21), ema(closes, 50)
    five = aggregate_candles(prefix, 5)
    fifteen = aggregate_candles(prefix, 15)
    c5 = [x["close"] for x in five]
    c15 = [x["close"] for x in fifteen]
    if len(c5) < 22 or len(c15) < 10:
        return None
    e5a, e5b = ema(c5, 9), ema(c5, 21)
    e15a, e15b = ema(c15, 5), ema(c15, 9)
    strength = rsi(closes)
    if any(x is None for x in (e9, e21, e50, e5a, e5b, e15a, e15b, strength)):
        return None
    up = closes[-1] > closes[-2] > closes[-3]
    down = closes[-1] < closes[-2] < closes[-3]
    trend_buy = e9 > e21 > e50 and e5a > e5b and e15a > e15b
    trend_sell = e9 < e21 < e50 and e5a < e5b and e15a < e15b
    momentum_buy = up and closes[-1] > e21
    momentum_sell = down and closes[-1] < e21
    oscillator_buy = 52 <= strength <= 68
    oscillator_sell = 32 <= strength <= 48
    buy = sum((trend_buy, momentum_buy, oscillator_buy))
    sell = sum((trend_sell, momentum_sell, oscillator_sell))
    if buy >= 2 and buy > sell:
        return "BUY"
    if sell >= 2 and sell > buy:
        return "SELL"
    return None


def run_backtest():
    symbols = get_symbols()
    rows = []
    for wanted, label in ASSETS.items():
        try:
            symbol = find_po_symbol(symbols, wanted)
            payload = api_get("/v1/candles", {"symbol": symbol, "tf": "1m", "limit": 240})
            raw = payload.get("candles", []) if isinstance(payload, dict) else []
            candles = [c for c in raw if isinstance(c, dict) and c.get("complete") is True
                       and all(c.get(k) is not None for k in ("time", "open", "high", "low", "close"))]
            candles.sort(key=lambda c: candle_timestamp(c["time"]))
            candles = candles[-220:]
            wins = losses = ties = signals = 0
            # Walk forward: prefix excludes the outcome candle.
            for i in range(120, len(candles) - 1):
                signal = _vote(candles[:i])
                if not signal:
                    continue
                entry = float(candles[i]["open"])
                exit_price = float(candles[i]["close"])
                signals += 1
                if exit_price == entry:
                    ties += 1
                elif (signal == "BUY" and exit_price > entry) or (signal == "SELL" and exit_price < entry):
                    wins += 1
                else:
                    losses += 1
            decided = wins + losses
            rate = round(100 * wins / decided, 1) if decided else None
            rows.append({"asset": label, "signals": signals, "wins": wins, "losses": losses,
                         "ties": ties, "win_rate": rate, "note": "1m növbəti şamın açılışından bağlanışına"})
        except Exception as exc:
            rows.append({"asset": label, "error": f"{type(exc).__name__}: {exc}"})
    valid = [r for r in rows if "win_rate" in r and r["win_rate"] is not None]
    total_wins = sum(r["wins"] for r in valid)
    total_losses = sum(r["losses"] for r in valid)
    total = total_wins + total_losses
    return {"rows": rows, "total_signals": sum(r.get("signals", 0) for r in rows),
            "wins": total_wins, "losses": total_losses,
            "win_rate": round(100 * total_wins / total, 1) if total else None,
            "method": "Walk-forward; hər siqnal yalnız əvvəlki tamamlanmış şamlarla hesablanır; nəticə növbəti 1m şamın open→close hərəkətidir. Payout, spread və icra gecikməsi daxil deyil."}
