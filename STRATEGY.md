# STRATEGY.md — Dip-Guard Ledger Bot

## What the bot does

A dip-buying mean-reversion bot with a hard risk guard, trading ETH, SOL
and RAY against BTC on 15-minute candles.

**Entry (per asset, independent).** Buy 50% of total holdings when the
asset's close is at least **0.8% below its 8-candle EMA** (a dip) while the
close is still within 1% below its 24-candle EMA (the slow trend is
intact). No chase: if the slow trend is broken, no buy. No averaging
down: at most one open position per asset; after a sell, 2 steps of
cooldown before the next buy of that asset. No new buys in the last 6
steps of the window (a late fill cannot pay its fee back).

**Exit (per asset).** Sell 100% of the position on the first of:
- **take-profit:** close >= entry x 1.015;
- **stop-loss:** close <= entry x 0.985;
- **trend break:** close < 24-candle EMA x 0.99.

**Portfolio drawdown guard.** The bot tracks its own equity peak exactly
(it mirrors the engine's fills: next candle's open, 0.3% fee). If equity
falls 3% below the peak it liquidates every position and pauses all buys
for 8 steps; the guard re-arms only after equity recovers halfway to the
peak. In the practice window the guard never fired (worst drawdown
0.42%) — it is insurance for a downtrend final window, not a source of
returns.

**Sizing.** Buys are 50% of total holdings. When two assets signal in
one step, the second buy shrinks to the BTC left after the first pending
buy (never below the 20% minimum), so the bot never issues an order the
engine must reject for insufficient BTC.

## Why this shape

The practice window (1–4 Dec 2026) is choppy for ~55 hours, then rallies
~11% in the last 14 hours. Measured on that window:

- 15-minute returns have a small negative lag-1 autocorrelation
  (ETH −0.12, SOL −0.16): single-candle mean reversion is real but small
  — smaller than the 0.6% round-trip fee, so one-candle contrarian
  trading alone loses.
- The 6-hour momentum autocorrelation is strong (ETH +0.53, SOL +0.47),
  but slow-trend entries whipsaw in the chop and their score collapses
  under small parameter changes (e.g. exit tolerance 2.0% -> 1.6%
  halves the score).
- The dip-buy + quick take-profit shape is the one that survived
  robustness checks: positive in both halves of the practice window,
  worst slice 1.006 across +/-20% parameter changes and drop-one-asset
  tests, worst drawdown 0.42% everywhere.

## Measured results (local simulator, validated to the pBTC against
`grade-local` on both baselines)

| | score | final BTC | worst DD | trades |
|---|---|---|---|---|
| This bot, practice window | **1.0336** | 1.0379 | 0.42% | 13 |
| Buy-and-hold ETH | 1.0689 | 1.0886 | 1.81% | 1 |
| Buy-and-hold RAY | 1.0404 | 1.0921 | 4.73% | 1 |
| Buy-and-hold equal basket | 1.0544 | 1.0809 | 2.45% | 3 |
| Practice paid-place cutoff (#3) | 1.1324 | 1.1603 | 2.40% | 5 |

Honest verdict: this bot does **not** reach the paid places on the
practice window. The gap to #3 is ~0.10 of score. Closing it would
require catching RAY's mid-window swings with near-perfect timing, and
every entry rule that catches those swings in-sample also buys the
bleed between them out-of-sample — no tested rule survives the
robustness checks. This entry is a steady, low-drawdown grinder: it
makes a small profit in both halves of the window and never loses much
in any tested slice. If the final window is choppier than the practice
window it can score above its practice number; if it is one smooth
rally, buy-and-hold would beat it. Submitted as a free entry with eyes
open, not as a favourite.

## Implementation notes

- `main.py`, Python 3.13 stdlib only. Reads one JSON candle per line
  from stdin, writes one JSON decision per line to stdout, exits at EOF.
- Prices are compared as integers where the engine's arithmetic matters
  (balances, quantities, fees); indicators (EMAs, percentages) use
  floats and are deterministic.
- The bot tracks its own BTC balance, quantities and pending orders
  exactly as the engine does, including the rule that a pending buy's
  BTC still counts in total holdings until it fills.
- No randomness, no wall clock, no network, no files read besides stdin.
