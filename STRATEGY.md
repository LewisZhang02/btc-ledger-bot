# Strategy — BTC Ledger bot

## The problem in one line

Wealth is measured in BTC and the score is `final BTC × (1 − worst
drawdown)`, so holding BTC (score 1.0, but prize-ineligible without a trade)
is the baseline to beat. An alt position only earns its place when its
BTC-denominated trend is strong enough to clear the 0.6% round-trip fees and
the drawdown it can add. Capital preservation comes first; upside is taken
only with confirmed trends, sized by volatility, and cut quickly when the
trend breaks.

## What the bot sees

One 15-minute candle per line for ETH, SOL and RAY quoted in BTC (integer
pBTC prices). The bot keeps, per asset, the close history, its exact ledger
mirror (BTC balance, quantities, pending orders), and the portfolio equity
peak for drawdown measurement. Orders fill at the next candle's open; the
bot applies each fill exactly when that candle arrives, so its sizing never
spends BTC it does not have. Everything is deterministic: no clock, no
randomness, no network.

## Indicators (per asset, from closes only)

- EMA 8 (fast) and EMA 24 (slow) — the trend frame.
- 4h momentum (16 steps) and 1.5h momentum (6 steps).
- 24-step realized volatility (stdev of log returns).
- Depth below the 48-step (12h) high, for washout detection.
- Market breadth: how many of the three assets sit above their slow EMA,
  and the average 4h momentum across assets.

## Entries

Two entry types, each requiring two consecutive qualifying closes:

1. **Trend entry** — close above the slow EMA, fast EMA above slow, 4h
   momentum at least +1.8%, 1.5h momentum not negative, close at most 4%
   above the slow EMA (no blow-off chasing), volatility at most 0.65% per
   15 minutes, and market breadth all 3 assets above their slow EMAs (or this asset's
   momentum at least twice the threshold, for exceptional single-asset
   strength). The breadth gate keeps the bot out of countertrend bounces
   while alts as a group are losing to BTC.
2. **Washout entry** — price at least 3% below its 12h high, 1.5h momentum at
   least +0.4% with price back above the fast EMA (recovery already under
   way), and the broad market not in freefall (average 4h momentum above
   −1%). Sized at 70% of the trend size.

Size is volatility-scaled: `size ≈ 1.3% / vol`, clamped to 20–50% of total
holdings, so ETH (calmest) gets the largest positions and RAY (wildest) the
smallest. Drawdown tiers shrink size as the portfolio drawdown deepens:
full size to 1.5% drawdown, 60% size to 3%, and beyond 3% only 20% probes
with a 1.8× higher momentum bar. Winners are pyramided (+20%, at most
twice) once up 1.5% with the trend intact.

## Exits

- Hard stop at −4% from the fill price.
- Trailing stop from the post-entry peak close, width
  `max(3%, 6.5 × vol)` capped at 4.5%, armed only after a +1% peak gain so
  early noise does not shake the position out.
- Trend break: two consecutive closes below the slow EMA with negative 1.5h
  momentum.
- Lock-in: up at least 3.5%, price back below the fast EMA, 1.5h momentum
  negative.
- Time stop: held 144 steps (36h) with under +0.3% to show for it.
- Drawdown cut: beyond 5% portfolio drawdown, exit the weakest position
  (lowest 4h momentum).
- After an exit, a cooldown (16 steps after a loss, 10 after a win) stops
  immediate re-entry churn. At most 16 entries per run.

## Window management

The replay is 288 steps and the bot starts cold, so the first ~6 hours are
spent mostly in BTC while indicators warm up. No new entries after step
268; all positions are sold by step 284 so the closing fee is paid on the
bot's own terms rather than at the forced final sale. If no trade has
filled by step 232 (the prize bar requires at least one filled trade), the
bot takes a single 20% probe in the strongest asset under the same exit
rules.

## Why this shape

The kit's candle-momentum baseline trades ~440 times on the practice window
and loses about 38% of its score to fees and whipsaw. A naive 30/30/30
basket wins when alts beat BTC but draws down 8–11% when they lag. This bot
is built to sit between those failure modes: invested only in confirmed
BTC-denominated uptrends (or confirmed washout recoveries), diversified
across whichever assets qualify, sized so no single position can dominate
the drawdown, and flat in BTC whenever no asset clears the bar. See
`test-results.md` for practice-window, doubled-fee, and synthetic-regime
numbers, and `backtest.py` to reproduce them.
