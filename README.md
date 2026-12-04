[![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/arshamax16/btc-ledger-dip-guard/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/arshamax16/btc-ledger-dip-guard/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

# Dip-Guard Ledger Bot

A trading bot for make.fun's **BTC Ledger: Trade 14 Assets, Keep the Most
BTC** bounty ($50 in USDC). It starts with 1 BTC of paper money and trades
ETH, SOL and RAY against BTC on 15-minute candles, scored on final BTC x
(1 - worst drawdown).

**Strategy:** dip-buy mean reversion with a hard risk guard — buy 50% of
holdings on a 0.8% dip under the fast EMA while the slow trend is intact;
sell at +1.5% take-profit, -1.5% stop-loss, or on a trend break; liquidate
everything and pause buys after a 3% portfolio drawdown. See
[STRATEGY.md](STRATEGY.md) for the full reasoning, measurements and honest
verdict.

**Practice-window result (local grade):** score **1.0336** (final 1.0379
BTC, worst drawdown 0.42%, 13 trades) — a steady low-drawdown grinder,
below the #3 paid-place cutoff of 1.1324.

## Run

```sh
python3 -P -s main.py   # reads candle lines on stdin, answers one decision per line
```

Python 3.13, standard library only. No network, no randomness, no files
besides stdin.

## Files

- `main.py` — the bot (entrypoint).
- `STRATEGY.md` — how it decides, with measured results.
- `LICENSE` — MIT.
