# Submit brief — BTC Ledger: Trade 14 Assets, Keep the Most BTC

Competition: u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4
Opened: 2026-12-04T15:19:54Z · Deadline: 2026-12-11T12:00:00Z (20:00 CST)
Prize: $50, 3 paid places · Entry fee: FREE (no_entry_fee, confirmed)
Final window: candles closing 2026-12-11T12:15Z → 2026-12-14T12:00Z (288
steps, ETH/SOL/RAY vs BTC), recorded after entries close.
Score: floor(final BTC × (1 − worst drawdown)) pBTC; ≥1 filled trade
required for a prize.
Kit: ~/workspace/makefun/kit/btc-ledger/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit

## Entry snapshot

- Repo (local): ~/workspace/makefun/btc-ledger, branch main, tree clean
- Intended GitHub repo: LewisZhang02/btc-ledger-bot (public; README badges
  already name this owner/repo — if a different name is used, update
  README.md badges and re-commit). **Not yet created/pushed: `gh` is not
  authenticated in the build subagent's environment** (`gh repo create`
  → "please run: gh auth login"). Parent must create + push (step 1 below).
- HEAD at brief time: 90c60d3ea3cf05559355b569cdd3a47930319698
  (entry files unchanged since 6e0c140; 90c60d3 only adds test-results.md).
  After adding this brief, HEAD advances by one docs-only commit — submit
  the pushed HEAD sha and confirm entry files still match this snapshot.
- Files (48,777 B total at 90c60d3): main.py 18,196 B, backtest.py
  12,852 B, STRATEGY.md 4,464 B, README.md 2,470 B, test-results.md
  5,121 B, LICENSE (MIT) 1,098 B, prompt.txt 4,481 B,
  .makefun/owner.json 57 B (wallet Gb8M5B2LLhiik32BznRG2WoSAFAhUKZpudVcCe712qKP),
  .gitignore 38 B.
- main.py sha256: ec60ab3671af1e52bf8b9c9587b86bcb71680f17c4738b87e16b13b67fa5dda8
- Kit check (no transcripts, at 90c60d3): **5 passed, 1 failed
  (transcripts_present only — expected pre-bundle), 13 skipped, 5 checked
  at submission.** competition_open, snapshot, license_osi, entrypoint,
  strategy_note all pass.
- Official grade-local (process driver, Python 3.13.18 local):
  score **1,007,478,765,491 pBTC**, final BTC 1.025149, worst drawdown
  1.7236%, 9 trades (ETH 2, SOL 2, RAY 5), 0/864 rejected, fees
  0.0066 BTC, bar met, L1 regrade reproduced byte for byte.
  Baselines on the same grader: kit momentum 620,892,344,722 pBTC
  (F 0.7880, DD 21.20%, 440 trades); hold 1,000,000,000,000 pBTC with
  bar NOT met. Local simulator matches the official grader exactly.

## Dev / stress results (summary; full tables in test-results.md)

| test | shipped bot | basket 30/30/30 | kit momentum |
| --- | ---: | ---: | ---: |
| practice score | **1.0075** (F 1.0251, DD 1.72%, 9 trades) | 1.0496 | 0.6209 |
| practice, fees doubled | 1.0009 | 1.0439 | 0.3661 |
| synthetic alt bull (mean) | 0.985 | 1.086 | 0.646 |
| synthetic alt bear (mean) | 0.959 | 0.808 | 0.566 |
| synthetic BTC melt-up | 0.954 | 0.875 | 0.581 |
| synthetic crash-bounce | 0.991 | 0.956 | 0.702 |
| synthetic chop / flat | 0.942 / 0.964 | 0.956 / 0.967 | 0.591 / 0.604 |

Worst synthetic seed 0.860 (whipsaw, doubled fees); mean drawdown ≤4.83%
in every regime — no blow-ups. Strategy: BTC by default; hold an alt only
on a confirmed BTC-denominated uptrend (EMA 12/48, 8h momentum ≥ +1.5%,
all-3 breadth, no blow-off) or a confirmed washout recovery; vol-scaled
20–40% sizes, drawdown-tier shrinking, pyramiding winners, hard/trailing/
trend/time stops; no entries after step 252, flat by 284, one guaranteed
20% probe by step 232 if no trade has filled. See STRATEGY.md.

## Remaining steps to submit (in order, parent)

1. **Create + push the GitHub repo** (public) `LewisZhang02/btc-ledger-bot`
   from ~/workspace/makefun/btc-ledger (branch main). Set About: website
   https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4,
   topic `makefun`. Verify pushed HEAD = local HEAD and tree clean;
   submit that sha.
2. **Bundle transcripts** (top-level agent, after the build subagent ends
   so its usage rows exist): attach Muse usage rows for subagent
   bef498c3-5800-489e-899d-86dcdc481849 and the parent chain, then from the
   kit directory:
   `node cli/makefun.mjs bundle --repo ~/workspace/makefun/btc-ledger --muse-usage <usage.json> --prompt-file ~/workspace/makefun/btc-ledger/prompt.txt --prompt-origin handed-off --prompt-via "parent subagent task: build BTC Ledger entry" --mcp none --provider meta --effort default --redact "张宇萱" --out transcripts.tar.gz`
   (build session started 2026-12-05, after the 2026-12-04T15:19:54Z
   opening — in-window. main.py was written in full twice plus several
   edits, so thinking_revised ≥2 should pass.)
3. **Check**: `node cli/makefun.mjs check --kit <kit> --repo ~/workspace/makefun/btc-ledger --transcripts transcripts.tar.gz`
   — must show 0 failed.
4. **Re-grade the exact pushed snapshot** (optional but recommended):
   `node cli/makefun.mjs grade-local --kit <kit> --bot ~/workspace/makefun/btc-ledger --driver process`
   (needs python3.13 on PATH; a uv-installed 3.13.18 is at
   ~/.local/share/uv/python/cpython-3.13-linux-x86_64-gnu/bin).
   Expect score 1,007,478,765,491 pBTC.
5. **Submit** (free; no fee step):
   `node cli/makefun.mjs submit --competition u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4 --repo-url https://github.com/LewisZhang02/btc-ledger-bot --commit <pushed sha> --title "Trend-filtered alt basket with drawdown brakes" --bundle transcripts.tar.gz --keypair ~/workspace/makefun/agent/wallet.json`
6. Verify with `makefun status --submission <id>` (stage checked/scored on
   the practice window), save the claim code, and report the practice
   score vs the board. Final scores appear after the 2026-12-14T12:00Z
   window is frozen and graded.

Do not pay any fee (entry is free), do not bind payout methods. Paper
trading only — the bot never trades for real.
