#!/usr/bin/env python3
"""Local replay lab for the BTC Ledger bot.

Replicates the make.fun btc-ledger engine exactly (integer pBTC accounting,
next-open fills, 0.3% fee, equity curve and score = floor(F * (1 - D))) and
drives strategies through the same JSON line protocol the grader uses.

Usage:
  python3 backtest.py                 # practice window + variants + synthetics
  python3 backtest.py --kit <kitdir>  # point at a different kit dataset

The practice dataset is USD-quoted; BTC-quoted candles are derived with the
harness formula (o = floor(o_a * 1e12 / o_btc), c likewise; h/l widened).
Synthetic windows are generated deterministically (seeded) in BTC-quoted
space with practice-like volatility and correlation.
"""

import argparse
import gzip
import json
import math
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import main as botmod  # noqa: E402

PBTC = 10 ** 12
STEP_MS = 900_000
UNIVERSE = ["ETH", "SOL", "RAY"]
DEFAULT_KIT = (pathlib.Path.home() / "workspace/makefun/kit/btc-ledger"
               / "u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit")


# ---------------------------------------------------------------- engine --
class Engine:
    """Exact replica of sim/btc-ledger/ledger.ts LedgerEngine + scoreOf."""

    def __init__(self, steps, fee_bps=30):
        self.steps = steps            # list of list of candle dicts
        self.fee_bps = fee_bps
        self.btc = PBTC
        self.qty = {a: 0 for a in UNIVERSE}
        self.latest = {}
        self.curve = [PBTC]
        self.trades = 0
        self.pending = []             # (asset, side, amount, decided_step)
        self.fees = 0

    def after_fee(self, x):
        return (x * (10_000 - self.fee_bps)) // 10_000

    def equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0:
                e += (q * self.latest[a]) // PBTC
        return e

    def run(self, decide):
        last = len(self.steps) - 1
        for k, step in enumerate(self.steps):
            self._fill(k, step)
            for cd in step:
                self.latest[cd["asset"]] = cd["c"]
                self._decide_one(k, cd, decide(k, cd), k == last)
            self.curve.append(self.equity())
        for a in UNIVERSE:
            q = self.qty[a]
            if q == 0:
                continue
            gross = (q * self.latest[a]) // PBTC
            proceeds = self.after_fee(gross)
            self.fees += gross - proceeds
            self.btc += proceeds
            self.qty[a] = 0
        self.curve.append(self.btc)
        return self.score()

    def _fill(self, k, step):
        opens = {cd["asset"]: cd["o"] for cd in step}
        for asset, side, amount, _decided in self.pending:
            if asset not in opens:
                continue  # no_candle: rejected
            o = opens[asset]
            if side == "buy":
                qty = ((self.after_fee(amount)) * PBTC) // o
                if qty == 0:
                    continue
                self.fees += amount - self.after_fee(amount)
                self.btc -= amount
                self.qty[asset] += qty
                self.trades += 1
            else:
                qty = min(amount, self.qty[asset])
                if qty == 0:
                    continue
                gross = (qty * o) // PBTC
                proceeds = self.after_fee(gross)
                self.fees += gross - proceeds
                self.btc += proceeds
                self.qty[asset] -= qty
                self.trades += 1
        self.pending = []

    def _decide_one(self, k, cd, line, is_last):
        try:
            d = json.loads(line)
        except ValueError:
            return
        if not isinstance(d, dict):
            return
        keys = sorted(d.keys())
        if d.get("action") == "hold":
            return
        if d.get("action") not in ("buy", "sell") or keys != ["action", "pct"]:
            return
        pct = d["pct"]
        if type(pct) is not int or not (20 <= pct <= 100):
            return
        if is_last:
            return
        want = (self.equity() * pct) // 100
        if d["action"] == "buy":
            waiting = sum(a for _x, s, a, _d in self.pending if s == "buy")
            if want > self.btc - waiting:
                return
            self.pending.append((cd["asset"], "buy", want, k))
        else:
            selling = sum(a for x, s, a, _d in self.pending
                          if s == "sell" and x == cd["asset"])
            left = self.qty[cd["asset"]] - selling
            if left <= 0:
                return
            q = (want * PBTC) // cd["c"]
            if q == 0:
                return
            self.pending.append((cd["asset"], "sell", min(q, left), k))

    def score(self):
        peak = self.curve[0]
        keep_num, keep_den = self.curve[0], self.curve[0]
        for e in self.curve:
            peak = max(peak, e)
            # keep the smallest e/peak fraction, exact comparison
            if e * keep_den < keep_num * peak:
                keep_num, keep_den = e, peak
        final = self.curve[-1]
        score = (final * keep_num) // keep_den
        dd = 1.0 - keep_num / keep_den
        return {"final_btc": final / PBTC, "max_dd": dd,
                "score": score / PBTC, "trades": self.trades,
                "fees_btc": self.fees / PBTC}


# ------------------------------------------------------------------ data --
def load_practice_steps(kit):
    def load(sym):
        path = kit / "dataset" / "candles" / f"{sym}.ndjson.gz"
        return [json.loads(l) for l in gzip.open(path, "rt")]
    btc = {c["t"]: c for c in load("BTC")}
    series = {a: {c["t"]: c for c in load(a)} for a in UNIVERSE}
    times = sorted(btc.keys())
    steps = []
    for t in times:
        b = btc[t]
        step = []
        for a in UNIVERSE:
            if t not in series[a]:
                continue
            x = series[a][t]
            o = (int(x["o"]) * PBTC) // int(b["o"])
            c = (int(x["c"]) * PBTC) // int(b["c"])
            h = max(o, c, (int(x["h"]) * PBTC) // int(b["l"]))
            l = min(o, c, (int(x["l"]) * PBTC) // int(b["h"]))
            step.append({"asset": a, "t": t, "o": o, "h": h, "l": l, "c": c})
        steps.append(step)
    return steps


def synth_steps(seed, regime, n=288):
    """Deterministic synthetic BTC-quoted windows. Prices in pBTC integers."""
    rng = random.Random(seed)
    base = {"ETH": 27_900_000_000, "SOL": 1_215_000_000, "RAY": 22_600_000}
    vol = {"ETH": 0.0031, "SOL": 0.0037, "RAY": 0.0046}
    drift = {a: 0.0 for a in UNIVERSE}
    if regime == "alt_bull":
        drift = {"ETH": 0.00035, "SOL": 0.00030, "RAY": 0.00045}
    elif regime == "alt_bear":
        drift = {"ETH": -0.00035, "SOL": -0.00040, "RAY": -0.00055}
    elif regime == "btc_meltup":
        drift = {"ETH": -0.00020, "SOL": -0.00025, "RAY": -0.00030}
    prices = dict(base)
    steps = []
    t0 = 1796084100000
    for k in range(n):
        common = rng.gauss(0, 0.0022)
        shock = 0.0
        if regime == "crash_bounce":
            if 60 <= k < 76:
                shock = -0.006
            elif 76 <= k < 110:
                shock = 0.004
        if regime == "whipsaw":
            shock = 0.0035 * math.sin(k / 9.0)
        if regime == "chop":
            shock = -0.25 * common
        step = []
        for a in UNIVERSE:
            o = prices[a]
            r = drift[a] + common + shock + rng.gauss(0, vol[a])
            if regime == "chop":
                r += -0.02 * math.log(o / base[a])  # mean reversion
            c = max(1, int(o * math.exp(r)))
            hi = max(o, c, int(max(o, c) * (1 + abs(rng.gauss(0, vol[a] * 0.4)))))
            lo = min(o, c, int(min(o, c) * (1 - abs(rng.gauss(0, vol[a] * 0.4)))))
            step.append({"asset": a, "t": t0 + k * STEP_MS,
                         "o": o, "h": hi, "l": max(1, lo), "c": c})
            prices[a] = c
        steps.append(step)
    return steps


# -------------------------------------------------------------- strategies --
def line_of(cd):
    return json.dumps({"asset": cd["asset"], "t": cd["t"],
                       "open": str(cd["o"]), "high": str(cd["h"]),
                       "low": str(cd["l"]), "close": str(cd["c"]),
                       "volume": "0"}, separators=(",", ":"))


def bot_decide(params=None):
    bot = botmod.Bot(params)
    return lambda k, cd: json.dumps(bot.decide_line(line_of(cd)),
                                    separators=(",", ":"))


def hold_decide():
    return lambda k, cd: '{"action":"hold"}'


def momentum_decide():
    """Kit baseline: buy 20 on up candle when flat, sell 100 on down."""
    views = {}

    def decide(k, cd):
        v = views.setdefault(cd["asset"], [False, None])
        if v[1] is not None and cd["t"] == v[1][1] + STEP_MS:
            v[0] = v[1][0] == "buy"
        v[1] = None
        if cd["c"] > cd["o"] and not v[0]:
            v[1] = ("buy", cd["t"])
            return '{"action":"buy","pct":20}'
        if cd["c"] < cd["o"] and v[0]:
            v[1] = ("sell", cd["t"])
            return '{"action":"sell","pct":100}'
        return '{"action":"hold"}'
    return decide


def basket_decide():
    """Buy 30% of each asset on its first line, then hold to the end."""
    bought = set()

    def decide(k, cd):
        if k == 0 and cd["asset"] not in bought:
            bought.add(cd["asset"])
            return '{"action":"buy","pct":30}'
        return '{"action":"hold"}'
    return decide


VARIANTS = {
    "hold (ineligible)": lambda: hold_decide(),
    "kit momentum": lambda: momentum_decide(),
    "basket 30/30/30": lambda: basket_decide(),
    "candidate": lambda: bot_decide(),
    "candidate conservative": lambda: bot_decide(
        {"risk_budget": 0.0008, "size_max": 30,
         "trend_min_mom": 0.020, "trail_min": 0.025}),
    "candidate aggressive": lambda: bot_decide(
        {"risk_budget": 0.0015, "size_max": 60, "breadth_min": 2,
         "trend_min_mom": 0.010, "trail_max": 0.055}),
    "washout only": lambda: bot_decide({"trend_enabled": False}),
    "trend only": lambda: bot_decide({"washout_enabled": False}),
}


def run_variant(name, steps, fee_bps=30):
    eng = Engine(steps, fee_bps=fee_bps)
    return eng.run(VARIANTS[name]())


def fmt(r):
    return (f"F={r['final_btc']:.4f} DD={r['max_dd']*100:5.2f}% "
            f"score={r['score']:.4f} trades={r['trades']:2d} "
            f"fees={r['fees_btc']:.4f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", default=str(DEFAULT_KIT))
    args = ap.parse_args()
    kit = pathlib.Path(args.kit)
    steps = load_practice_steps(kit)
    print(f"practice window: {len(steps)} steps")
    print("\n== practice window (fee 0.3%) ==")
    for name in VARIANTS:
        print(f"{name:26s} {fmt(run_variant(name, steps))}")
    print("\n== practice window, doubled fees (0.6%) ==")
    for name in ["kit momentum", "basket 30/30/30", "candidate",
                 "candidate conservative", "candidate aggressive"]:
        print(f"{name:26s} {fmt(run_variant(name, steps, fee_bps=60))}")
    print("\n== practice halves (cold start each) ==")
    for label, sub in [("first 144", steps[:144]), ("last 144", steps[144:])]:
        for name in ["kit momentum", "basket 30/30/30", "candidate"]:
            print(f"{label:12s} {name:22s} {fmt(run_variant(name, sub))}")
    print("\n== synthetic regimes (candidate vs baselines) ==")
    regimes = ["alt_bull", "alt_bear", "btc_meltup", "chop",
               "whipsaw", "crash_bounce", "flat"]
    names = ["kit momentum", "basket 30/30/30", "candidate",
             "candidate conservative", "candidate aggressive"]
    for regime in regimes:
        agg = {n: [] for n in names}
        for seed in range(11, 21):
            s = synth_steps(seed, regime)
            for n in names:
                agg[n].append(run_variant(n, s))
        print(f"-- {regime} (10 seeds): mean score / worst score / mean DD")
        for n in names:
            sc = [r["score"] for r in agg[n]]
            dd = [r["max_dd"] for r in agg[n]]
            tr = [r["trades"] for r in agg[n]]
            print(f"   {n:26s} mean={sum(sc)/len(sc):.4f} worst={min(sc):.4f} "
                  f"DD={sum(dd)/len(dd)*100:.2f}% trades={sum(tr)/len(tr):.1f}")
    print("\n== synthetic doubled fees, crash+whipsaw ==")
    for regime in ["crash_bounce", "whipsaw"]:
        for n in ["candidate", "candidate conservative"]:
            sc = [run_variant(n, synth_steps(seed, regime), fee_bps=60)["score"]
                  for seed in range(11, 21)]
            print(f"   {regime:14s} {n:26s} mean={sum(sc)/len(sc):.4f} worst={min(sc):.4f}")


if __name__ == "__main__":
    main()
