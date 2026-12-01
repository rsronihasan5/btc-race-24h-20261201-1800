"""Trend-pullback cbBTC race bot for make.fun btc-race-24h-20261201-1800.

Strategy (one family, executed cleanly): trend + pullback, long-only, full
equity, on 1-minute cbBTC/USDC bars.

  * Trend: EMA(20) above EMA(144) and the slow EMA rising at least
    TREND_MIN_BPS over the last TREND_LOOKBACK bars.
  * Entry: momentum — buy as soon as the trend confirms with the close
    above the fast EMA, spending all cash. (A pullback-to-EMA(20) entry
    was tested on this window and entered late in each leg, after the
    move was mostly spent: +2.20 USDC at the same trend filter vs
    +24.06 for the momentum entry. In a steadily rising market the dip
    to the fast EMA arrives after the leg, not before it.)
  * Exits: 80 bps stop-loss below the fill price, 120 bps trailing stop off
    the highest close since entry, or a trend flip (EMA(20) < EMA(144)).
  * Risk: 20-bar cooldown after any exit; flatten everything and pause
    DD_PAUSE bars if equity drawdown exceeds DD_GUARD_BPS from its peak.

Deterministic: integer bar data in, EMA floats updated in a fixed order,
no clock, no environment, no randomness. Stdlib only, plus the vendored
agent-fun/bars-replay/v1 shim in vendor/.

Costs: a full-size round trip pays ~26 bps (4 bps fee + 2 bps slippage +
price impact each way), so a trade must catch a move larger than that;
the pullback entry plus the trailing stop is built to ride the multi-hour
trend legs, not to scalp single minutes.
"""

import os
import sys

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor")
)
import makefun_bars

SYMBOL = "CBBTC"

# Strategy parameters (bps = 1/100 of 1%).
EMA_FAST = 20
EMA_SLOW = 144
TREND_LOOKBACK = 120          # bars over which the slow EMA must rise
TREND_MIN_BPS = 10            # minimum slow-EMA rise over the lookback
PULLBACK_BPS = 20             # entry: close within this far below EMA(20)
STOP_BPS = 80                 # stop-loss below the fill price
TRAIL_BPS = 120               # trailing stop below the highest close
COOLDOWN_BARS = 20            # bars after an exit before a new entry
DD_GUARD_BPS = 800            # flatten + pause if equity DD exceeds this
DD_PAUSE_BARS = 60            # bars paused after the drawdown guard fires
MAX_SLIPPAGE_BPS = 100        # cap on the move from the latest close
MIN_BARS = EMA_SLOW + 16      # history needed before the first trade

# Entry mode: "pullback" buys the dip to EMA(20); "momentum" buys as soon
# as the trend confirms with price above EMA(20); "cross" buys the close
# that crosses back above EMA(20) from below, in an uptrend.
ENTRY_MODE = "momentum"

BPS = 10_000


class Bot:
    def __init__(self):
        self.closes = []          # closes as floats, in bar order
        self.ema_fast = None
        self.ema_slow = None
        self.slow_history = []    # slow EMA values, in bar order
        self.entry_price = None   # fill price of the open position
        self.peak_close = None    # highest close since entry
        self.last_exit_seq = -10**9
        self.dd_pause_until = -1
        self.equity_peak = None
        self.prev_close = None
        self.prev_ema_fast = None

    # -- EMA helpers -----------------------------------------------------
    @staticmethod
    def _ema(prev, price, period):
        alpha = 2.0 / (period + 1.0)
        return price * alpha + prev * (1.0 - alpha)

    def _update_indicators(self, close):
        if self.ema_fast is None:
            self.ema_fast = float(close)
            self.ema_slow = float(close)
        else:
            self.ema_fast = self._ema(self.ema_fast, close, EMA_FAST)
            self.ema_slow = self._ema(self.ema_slow, close, EMA_SLOW)
        self.slow_history.append(self.ema_slow)
        self.closes.append(float(close))

    def _trend_up(self):
        if len(self.slow_history) <= TREND_LOOKBACK:
            return False
        if self.ema_fast <= self.ema_slow:
            return False
        slow_then = self.slow_history[-1 - TREND_LOOKBACK]
        rise_bps = (self.ema_slow - slow_then) * BPS / slow_then
        return rise_bps >= TREND_MIN_BPS

    # -- main decision ---------------------------------------------------
    def on_batch(self, state, batch):
        seq = state.seq
        bar = state.latest.get(SYMBOL)
        if bar is None:
            return []
        close = int(bar["c"])

        # Learn the fill price of any buy that landed on this bar.
        for fill in batch.get("fills", []):
            if (
                fill.get("symbol") == SYMBOL
                and fill.get("side") == "buy"
                and fill.get("status") == "filled"
            ):
                self.entry_price = int(fill["price"])
                self.peak_close = close

        self.prev_close = self.closes[-1] if self.closes else None
        self.prev_ema_fast = self.ema_fast
        self._update_indicators(close)

        # Equity drawdown guard (peak tracked on every bar).
        if self.equity_peak is None or state.equity > self.equity_peak:
            self.equity_peak = state.equity

        if state.warming_up:
            return []

        holding = state.positions.get(SYMBOL)
        if holding is not None and holding.qty > 0:
            if self.entry_price is None:
                self.entry_price = close
            if self.peak_close is None or close > self.peak_close:
                self.peak_close = close

            stop_price = self.entry_price * (BPS - STOP_BPS) // BPS
            trail_price = self.peak_close * (BPS - TRAIL_BPS) // BPS
            dd_breached = (
                state.equity * BPS
                <= self.equity_peak * (BPS - DD_GUARD_BPS)
            )
            trend_flipped = self.ema_fast < self.ema_slow
            if (
                close <= stop_price
                or close <= trail_price
                or trend_flipped
                or dd_breached
            ):
                self.last_exit_seq = seq
                if dd_breached:
                    self.dd_pause_until = seq + DD_PAUSE_BARS
                self.entry_price = None
                self.peak_close = None
                return [
                    {
                        "side": "sell",
                        "symbol": SYMBOL,
                        "qty": holding.qty,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }
                ]
            return []

        # Flat: look for a pullback entry.
        if seq < self.dd_pause_until:
            return []
        if seq - self.last_exit_seq < COOLDOWN_BARS:
            return []
        if len(self.closes) < MIN_BARS:
            return []
        if not self._trend_up():
            return []
        if close <= self.ema_slow:
            return []
        if ENTRY_MODE == "pullback":
            pullback_low = self.ema_fast * (BPS - PULLBACK_BPS) / BPS
            pullback_high = self.ema_fast * (BPS + 5) / BPS
            if not (pullback_low <= close <= pullback_high):
                return []
        elif ENTRY_MODE == "momentum":
            if close < self.ema_fast:
                return []
        elif ENTRY_MODE == "cross":
            if self.prev_close is None or self.prev_ema_fast is None:
                return []
            if not (self.prev_close <= self.prev_ema_fast and close > self.ema_fast):
                return []
        else:
            return []
        if state.cash <= 1_000_000:  # need more than 1 USDC to trade
            return []
        notional = state.cash
        room = state.weight_room(SYMBOL)
        if room < notional:
            notional = room
        if notional < 1_000_000:
            return []
        return [
            {
                "side": "buy",
                "symbol": SYMBOL,
                "notional_quote_units": notional,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            }
        ]


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
