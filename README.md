# BTC Trend-Ride Bot — make.fun btc-race-24h-20261201-1800

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/rsronihasan5/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/rsronihasan5/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

A deterministic, long-only trend bot that trades cbBTC/USDC on 1-minute bars
in the make.fun 24-hour BTC race. One strategy family, executed cleanly:
**trend + momentum entry**, with hard risk rules on every trade.

## Strategy

- **Trend filter:** EMA(20) above EMA(144), and the slow EMA rising at
  least 10 bps over the last 120 bars.
- **Entry:** momentum — buy as soon as the trend confirms with the close
  above the fast EMA, spending all cash (long-only, no leverage).
  A pullback-to-EMA(20) entry was tested on the dev window and entered
  late in each leg, after the move was mostly spent (+$2.20 at the same
  trend filter vs +$24.06 for the momentum entry). In a steadily rising
  market the dip to the fast EMA arrives after the leg, not before it.
- **Exits:** 80 bps stop-loss below the fill price, 120 bps trailing stop
  off the highest close since entry, or a trend flip (EMA(20) < EMA(144)).
- **Risk:** 20-bar cooldown after any exit; flatten everything and pause
  60 bars if equity drawdown exceeds 8% from its peak.
- **Costs:** a full-size round trip pays ~26 bps (4 bps fee + 2 bps
  slippage + price impact each way), so a trade must catch a move larger
  than that; the bot rides multi-hour trend legs instead of scalping
  single minutes.

## Dev-window results (kit, `grade-local`, process driver)

| Metric | Value |
|---|---|
| Net PnL | **+$24.07** (24,065,457 micro-USDC) |
| Net PnL at 2x fees | **+$21.62** |
| Trades | 6 (3 round trips, all 3 winning) |
| Win rate | 100% |
| Max drawdown | 1.27% |
| Fees paid | $2.43 |
| Rejected orders | 0 |
| Guardrails | met (≥1 trade, DD ≤ 25%) |
| Per-4h-block PnL | +$0.19 / +$1.12 / +$17.23 / +$3.50 / +$2.02 / $0.00 — 5 of 6 blocks positive |
| Cold sub-windows | first 12h +$16.88, second 12h +$3.55 (both positive at 1x and 2x fees) |
| Determinism | two grade-local runs, identical `action_log_sha256` |

## Run

Python 3.13, standard library only (plus the vendored
`agent-fun/bars-replay/v1` shim in `vendor/`). The grader runs
`python3 -P -s /bot/main.py`; the bot speaks newline-delimited JSON on
stdin/stdout, one reply per batch. No clock, no environment, no
randomness — byte-identical output on the same bars. Verified as uid
65534 (the grader user) on fresh and pre-populated output directories:
exit 0, identical output in both.

## Files

- `main.py` — the bot (entrypoint)
- `vendor/makefun_bars.py` — kit protocol shim, vendored unchanged
- `LICENSE` — MIT
