# BTC Ledger — trend-filtered alt basket bot

[![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/LewisZhang02/btc-ledger-bot/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/LewisZhang02/btc-ledger-bot/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Entry for the make.fun bounty **BTC Ledger: Trade 14 Assets, Keep the Most
BTC** (u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) on
[make.fun](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).
Paper trading only — nothing trades for real.

`main.py` (Python 3.13, standard library only) speaks the
`agent-fun/btc-ledger/v1` line protocol: one BTC-quoted 15-minute candle per
line on stdin (ETH, SOL, RAY), one JSON decision per line on stdout
(`hold`, or `buy`/`sell` with a whole percent 20–100 of total holdings).
Orders fill at the next candle's open with a 0.3% fee; the score is
final BTC × (1 − worst drawdown).

## Strategy in brief

BTC is the default position. Each alt is held only while its own
BTC-denominated trend is confirmed up (EMA 12/48 frame, 8h momentum ≥ +1.5%,
all 3 assets above their slow EMAs, no blow-off extension), or after a
washout whose recovery is already under way. Sizes scale inversely with
volatility (20–40%) and shrink as portfolio drawdown deepens; winners are
pyramided, losers cut by hard/trailing stops, trend breaks, or a time stop.
No entries after step 252 of 288; everything is flattened by step 284. See
`STRATEGY.md` for the full rules and `test-results.md` for the numbers.

## Local results (practice window 2026-12-01 → 2026-12-04)

Reproduce with `python3 backtest.py` (exact integer replica of the house
engine; see `test-results.md` for variants, doubled fees, and synthetic
regimes).

| bot | final BTC | max drawdown | score | trades |
| --- | ---: | ---: | ---: | ---: |
| hold (prize-ineligible) | 1.0000 | 0.00% | 1.0000 | 0 |
| kit candle-momentum | 0.7880 | 21.20% | 0.6209 | 440 |
| naive basket 30/30/30 | 1.0735 | 2.23% | 1.0496 | 3 |
| this bot | 1.0251 | 1.72% | 1.0075 | 9 | |

MIT licensed.
