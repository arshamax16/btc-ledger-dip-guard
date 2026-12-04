"""Dip-guard ledger bot for the BTC Ledger bounty (agent-fun/btc-ledger/v1).

Idea: the 15-minute candles of ETH, SOL and RAY quoted in BTC mean-revert
around a slow trend. This bot only buys a dip -- a close at least 0.8%
under its fast EMA while still above its slow EMA -- and only sells a
position for a reason: +1.5% take-profit, -1.5% stop-loss, or the close
falling 1% under the slow EMA (the trend broke). It never chases a rally,
never averages down, and never holds a position it cannot justify. A
portfolio-level drawdown guard liquidates everything and pauses buying
after a 3% fall from the equity peak, so a downtrend window costs little.

Position sizing is 50% of total holdings per buy; when two assets signal
in one step the second buy shrinks to whatever BTC is left after the
pending first buy (never under the 20% minimum). Every fill is tracked
exactly as the engine does it (fills at the next candle's open, 0.3% fee),
so the bot's own equity, peak and guard always match the replay.

Deterministic: no randomness, no time, no network, stdlib only.
"""

import json
import sys

# --- protocol constants (from RULES.txt) ---
STEP_MS = 15 * 60_000
PBTC = 10 ** 12
FEE_NUM = 9970
FEE_DEN = 10000
MIN_PCT = 20

# --- strategy constants (chosen by grid search on the practice window,
# then kept only where they survived split-half, +/-20% and drop-one-asset
# checks: dip 0.8% / TP 1.5% / SL 1.5% / trend-exit 1% / size 50%) ---
FAST_SPAN = 8
SLOW_SPAN = 24
DIP = 0.008          # buy when close is this far under the fast EMA
TREND_TOL = 0.01     # ... while still this close to (above) the slow EMA
TAKE_PROFIT = 0.015
STOP_LOSS = 0.015
TREND_EXIT = 0.01    # sell when close falls this far under the slow EMA
BUY_PCT = 50
COOLDOWN = 2         # steps to wait after selling an asset before re-buying
TAIL_CUT = 6         # no new buys in the last 6 steps of the 288-step window
GUARD = 0.03         # liquidate + pause buys after a 3% equity drawdown
PAUSE = 8            # steps of buy pause after the guard fires
WINDOW_STEPS = 288

ASSETS = ("ETH", "SOL", "RAY")
HOLD = {"action": "hold"}


class Ledger:
    """The bot's own copy of the engine's balances, updated from the fills
    it can see: a pending order fills at the next candle's open, or is
    rejected when the next line for that asset is later than one step."""

    def __init__(self):
        self.btc = PBTC
        self.qty = {a: 0 for a in ASSETS}
        self.latest_close = {}
        self.pending = {}  # asset -> (side, amount, decided_t)

    def apply_pending(self, asset, t, open_price):
        pend = self.pending.pop(asset, None)
        if pend is None:
            return
        side, amount, decided_t = pend
        if t != decided_t + STEP_MS:
            return  # no candle at the next step: the order never filled
        if side == "buy":
            qty = ((amount * FEE_NUM // FEE_DEN) * PBTC) // open_price
            if qty:
                self.btc -= amount
                self.qty[asset] += qty
        else:
            gross = (amount * open_price) // PBTC
            self.btc += (gross * FEE_NUM) // FEE_DEN
            self.qty[asset] -= amount

    def equity(self):
        total = self.btc
        for a, q in self.qty.items():
            if q > 0:
                total += (q * self.latest_close[a]) // PBTC
        return total

    def pending_buy_spend(self):
        return sum(amount for side, amount, _ in self.pending.values()
                   if side == "buy")


class AssetView:
    """Per-asset indicators and trade state."""

    def __init__(self):
        self.closes = []
        self.ema_fast = None
        self.ema_slow = None
        self.entry = None
        self.peak = None
        self.last_sell_step = -10 ** 9

    def observe(self, close):
        self.closes.append(close)
        alpha_fast = 2.0 / (FAST_SPAN + 1)
        alpha_slow = 2.0 / (SLOW_SPAN + 1)
        self.ema_fast = (close if self.ema_fast is None
                         else alpha_fast * close + (1 - alpha_fast) * self.ema_fast)
        self.ema_slow = (close if self.ema_slow is None
                         else alpha_slow * close + (1 - alpha_slow) * self.ema_slow)


def buy_size(ledger, pct):
    """Largest legal buy size (whole percent, >= MIN_PCT) that fits the BTC
    left after buys still waiting to fill; None when nothing fits."""
    equity = ledger.equity()
    room = ledger.btc - ledger.pending_buy_spend()
    spend = (equity * pct) // 100
    if spend > room:
        pct = (room * 100) // equity if equity > 0 else 0
        if pct < MIN_PCT:
            return None
        spend = (equity * pct) // 100
    return pct, spend


def decide(ledger, views, step, asset, t, open_price, close):
    """One decision for one candle line. Returns the action dict."""
    view = views[asset]
    ledger.apply_pending(asset, t, open_price)
    ledger.latest_close[asset] = close
    view.observe(close)
    equity = ledger.equity()
    holding = ledger.qty[asset] > 0
    if equity > decide.peak:
        decide.peak = equity

    # An order already waiting to fill decides this line: never issue a
    # second order for the same asset (the engine would reject it, and the
    # duplicate would overwrite the pending record this tracking relies on).
    if asset in ledger.pending:
        return HOLD

    # --- portfolio drawdown guard (state lives on the function object) ---
    if equity < decide.peak * (1 - GUARD) and not decide.in_guard:
        decide.in_guard = True
        decide.guard_step = step
        decide.pause_until = step + PAUSE
        if holding:
            ledger.pending[asset] = ("sell", ledger.qty[asset], t)
            view.last_sell_step = step
            return {"action": "sell", "pct": 100}
    if equity > decide.peak * (1 - GUARD / 2):
        decide.in_guard = False
    if not holding and step < decide.pause_until:
        return HOLD

    if holding:
        if close > view.peak:
            view.peak = close
        exit_now = False
        if decide.in_guard and step == decide.guard_step:
            exit_now = True
        elif close >= view.entry * (1 + TAKE_PROFIT):
            exit_now = True
        elif close <= view.entry * (1 - STOP_LOSS):
            exit_now = True
        elif close < view.ema_slow * (1 - TREND_EXIT):
            exit_now = True
        if exit_now:
            ledger.pending[asset] = ("sell", ledger.qty[asset], t)
            view.last_sell_step = step
            return {"action": "sell", "pct": 100}
        return HOLD

    # --- entry: a dip under the fast EMA, inside an intact slow trend ---
    if step >= WINDOW_STEPS - TAIL_CUT:
        return HOLD
    if step - view.last_sell_step < COOLDOWN:
        return HOLD
    if len(view.closes) < SLOW_SPAN + 2:
        return HOLD
    dipped = close < view.ema_fast * (1 - DIP)
    trend_ok = close > view.ema_slow * (1 - TREND_TOL)
    if dipped and trend_ok:
        sized = buy_size(ledger, BUY_PCT)
        if sized is None:
            return HOLD
        pct, spend = sized
        ledger.pending[asset] = ("buy", spend, t)
        view.entry = float(close)
        view.peak = close
        return {"action": "buy", "pct": pct}
    return HOLD


decide.peak = PBTC
decide.in_guard = False
decide.guard_step = -10 ** 9
decide.pause_until = -1


def parse(line):
    """A candle line, or None when it cannot be read: answered with hold."""
    try:
        candle = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(candle, dict):
        return None
    asset = candle.get("asset")
    t = candle.get("t")
    open_price = candle.get("open")
    close = candle.get("close")
    if asset not in ASSETS or type(t) is not int:
        return None
    if not (isinstance(open_price, str) and open_price.isascii()
            and open_price.isdigit() and isinstance(close, str)
            and close.isascii() and close.isdigit()):
        return None
    if len(open_price) > 20 or len(close) > 20:
        return None
    return asset, t, int(open_price), int(close)


def main():
    """Answer every line on stdin with one decision line on stdout, flushed
    at once, until end of input."""
    ledger = Ledger()
    views = {a: AssetView() for a in ASSETS}
    first_t = None
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        parsed = parse(line)
        if parsed is None:
            out.write(json.dumps(HOLD, separators=(",", ":")) + "\n")
            out.flush()
            continue
        asset, t, open_price, close = parsed
        if first_t is None:
            first_t = t
        step = (t - first_t) // STEP_MS
        action = decide(ledger, views, step, asset, t, open_price, close)
        out.write(json.dumps(action, separators=(",", ":")) + "\n")
        out.flush()


main()
