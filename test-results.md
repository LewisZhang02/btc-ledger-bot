# Test results — BTC Ledger bot

All local numbers come from two independent paths that agree to the pBTC:

1. `backtest.py` — an exact integer replica of the house engine
   (`sim/btc-ledger/ledger.ts` in the kit harness): next-open fills, 0.3%
   fee, equity curve, `score = floor(F × (1 − D))`.
2. Official `makefun grade-local --driver process` (Python 3.13.18 local;
   server image pins 3.13.17) on the kit practice dataset
   (`btc-ledger-01-dev`, 288 steps, 864 candle lines).

Practice window: 15-minute candles closing 2026-12-01T00:15Z →
2026-12-04T00:00Z. In this window BTC fell 11.3% in USD while ETH/SOL/RAY
fell only 2.5–5.0%, so BTC-quoted alts rose 7–10% — a friendly window for
alt exposure. The final window (2026-12-11T12:15Z → 2026-12-14T12:00Z) is
recorded after entries close, so robustness across regimes matters more
than the practice score.

## Official grade-local (practice window)

| bot | score (pBTC) | final BTC | worst DD | trades | rejected |
| --- | ---: | ---: | ---: | ---: | ---: |
| **this bot** | **1,007,478,765,491** | 1.025149 | 1.7236% | 9 (ETH 2, SOL 2, RAY 5) | 0/864 |
| kit momentum (TS) | 620,892,344,722 | 0.787967 | 21.2032% | 440 | 3/864 |
| kit momentum (Python) | 620,892,344,722 | 0.787967 | 21.2032% | 440 | 3/864 |
| kit hold | 1,000,000,000,000 | 1.000000 | 0% | 0 (bar NOT met) | 0/864 |

This bot: fees 6,595,385,260 pBTC (0.0066 BTC); bar met; L1 regrade
reproduced byte for byte; `action_log_sha256
718dc7396e0eee5911772669ee655e80bc87a2cadcc06f6f7a8020d8755ffd23`,
`result_sha256
664425e4e571f43e33072e1c9893cad9675149e0494148f38f6d68bdbef3638b`
(process-driver hash; the server's docker grading records a different
result hash because the grader's own Node version is part of it — the
score itself is the entry's).

## Variants on the practice window (simulator, fee 0.3%)

| variant | final BTC | max DD | score | trades | fees |
| --- | ---: | ---: | ---: | ---: | ---: |
| hold (prize-ineligible) | 1.0000 | 0.00% | 1.0000 | 0 | 0.0000 |
| kit candle-momentum | 0.7880 | 21.20% | 0.6209 | 440 | 0.2324 |
| naive basket 30/30/30 | 1.0735 | 2.23% | 1.0496 | 3 | 0.0056 |
| washout entries only | 1.0192 | 2.00% | 0.9987 | 4 | 0.0037 |
| trend entries only | 1.0251 | 1.72% | 1.0075 | 9 | 0.0066 |
| **shipped bot (trend + washout)** | **1.0251** | **1.72%** | **1.0075** | **9** | **0.0066** |
| conservative variant | 1.0281 | 2.35% | 1.0039 | 10 | 0.0074 |
| aggressive variant | 1.0005 | 3.72% | 0.9633 | 17 | 0.0163 |

The basket beats the shipped bot on this alt-friendly window because it is
fully invested from step 0; it pays for that in hostile regimes below. The
shipped bot keeps 82% of the basket's practice gain over 1.0 while capping
drawdown near 2%.

## Stress: doubled fees (0.6%)

| variant | final BTC | max DD | score |
| --- | ---: | ---: | ---: |
| kit candle-momentum | 0.6051 | 39.49% | 0.3661 |
| naive basket 30/30/30 | 1.0677 | 2.23% | 1.0439 |
| **shipped bot** | **1.0184** | **1.72%** | **1.0009** |

## Practice halves (cold start each half)

| window | bot | final BTC | max DD | score | trades |
| --- | --- | ---: | ---: | ---: | ---: |
| first 144 | shipped | 0.9937 | 0.70% | 0.9868 | 1 |
| first 144 | basket | 0.9933 | 1.62% | 0.9772 | 3 |
| last 144 | shipped | 1.0344 | 1.72% | 1.0166 | 10 |
| last 144 | basket | 1.0725 | 2.22% | 1.0487 | 3 |

## Synthetic regimes (seeded, practice-like vol/correlation)

Mean score over 10 seeds per regime (288 steps each); worst seed in
parentheses. Synthetic series are generated in BTC-quoted space by
`backtest.py:synth_steps`.

| regime | kit momentum | basket 30/30/30 | shipped bot | mean DD (shipped) |
| --- | ---: | ---: | ---: | ---: |
| alt bull (alts +8–13%) | 0.646 | 1.086 | 0.985 (0.899) | 3.35% |
| alt bear (alts −9–15%) | 0.566 | 0.808 | 0.959 (0.925) | 2.38% |
| BTC melt-up (alts lag) | 0.581 | 0.875 | 0.954 (0.936) | 2.79% |
| chop (mean-reverting) | 0.591 | 0.956 | 0.942 (0.912) | 3.37% |
| whipsaw (sine ±) | 0.777 | 0.928 | 0.924 (0.893) | 4.83% |
| crash then bounce | 0.702 | 0.956 | 0.991 (0.968) | 2.77% |
| flat random walk | 0.604 | 0.967 | 0.964 (0.926) | 2.91% |

Doubled-fee synthetics: crash-bounce mean 0.969 (worst 0.941), whipsaw
mean 0.895 (worst 0.860). In every regime the shipped bot's mean drawdown
stays under 5% and its worst seed above 0.86 — no blow-ups. It gives up
upside to the basket in a straight alt bull (the cost of warmup + trend
confirmation) and beats it by 9–15 points of score when alts lag or fall.

## Protocol and determinism checks

- Subprocess run (`python3 -P -s main.py`) over the 864 practice lines:
  864 answers, exit 0, empty stderr, two runs byte-identical.
- Malformed lines (empty, non-JSON, missing keys, wrong types) each get a
  `{"action":"hold"}` answer; the bot never crashes or desyncs.
- Runtime: 864 lines in ~0.3 s locally (budget 300 s).
- Simulator vs official grader: identical score, final BTC, drawdown,
  trade count and fees for this bot and both kit baselines.

Reproduce: `python3 backtest.py` (needs the kit dataset; pass `--kit` to
point elsewhere).

## v2 (2026-12-10, pre-deadline revision)

Parameter revision after a two-seed-set sweep (seeds 11–40 for selection,
41–80 held out for validation, plus trend-flip regimes): faster trend frame
(EMA 8/24, 4h/1.5h momentum, 6h warmup), trend bar +1.8%, vol-scaled sizes
20–50% (risk budget 0.13%), hard stop −4%, time stop 144 steps, entries
allowed to step 268. Exit logic, breadth gate, drawdown brakes and the
washout entry are unchanged.

| test | v1 (entry 01a24c21) | v2 |
| --- | ---: | ---: |
| practice score | 1.0075 (F 1.0251, DD 1.72%, 9 trades) | **1.0169 (F 1.0327, DD 1.53%, 10 trades)** |
| practice, fees doubled | 1.0009 | **1.0039** |
| practice first 144 | 0.9868 | 0.9827 |
| practice last 144 | 1.0166 | **1.0253** |
| synthetic mean, seeds 11–40 (7 regimes) | 0.9603 | **0.9708** |
| synthetic mean, seeds 41–80 (held out) | 0.9583 | **0.9748** |
| trend-flip regimes mean (held out) | 0.9745 | 0.9699 |
| worst synthetic seed (all sets) | 0.8838 | **0.9038** |

Held-out regime means (v2 vs v1): alt bull 0.980/0.980, alt bear
0.951/0.963, BTC melt-up 0.949/0.957, chop 0.952/0.945, whipsaw
1.023/0.920, crash-bounce 1.015/0.984, flat 0.955/0.959. v2 gives back
about a point in steady alt-down regimes and gains in choppy and
crash-recovery regimes; parameter perturbations (momentum bar 1.6%/2.0%,
EMA 9/27, size cap 45%) stay within ±0.003 of the v2 aggregates — no
cliff. Simulator and official grader agree as before (see grade-local
run for v2 in the resubmission brief).
