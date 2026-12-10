# BTC Ledger bot: trend-filtered alt basket with drawdown brakes.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON candle line per 15-minute step
# and asset on stdin (ETH, SOL, RAY quoted in BTC, prices are integer strings
# in pBTC per whole unit), answered by exactly one JSON decision line on
# stdout: {"action":"hold"} or {"action":"buy"|"sell","pct":N}, N a whole
# number 20..100 of total holdings. Orders fill at the asset's next open with
# a 0.3% fee; at the end open positions are sold at the latest close with the
# same fee. Score = final BTC x (1 - worst drawdown). An entry with no filled
# trade takes no prize, so the bot guarantees at least one small trade.
#
# Strategy (see STRATEGY.md): wealth is measured in BTC, so BTC is the default
# position. Each alt is held only while its own BTC-denominated trend is up
# (price above its slow EMA, fast EMA above slow, 4h momentum clearly
# positive, not blow-off extended, sane volatility), or after a washout whose
# recovery is already under way. Position size per asset scales inversely
# with its volatility so each position carries similar risk. Winners are
# pyramided once; losers are cut by a wide trailing stop, a hard stop, a
# trend break, or a time stop. A portfolio drawdown brake stops new entries
# when the equity curve is already deep in drawdown, and late in the window
# the bot stops entering and flattens everything. The bot mirrors the ledger
# exactly (integer pBTC accounting, pending-order fills at the next candle's
# open) so its sizing never asks for BTC it does not have. Deterministic:
# no clock, no randomness, no network.

import json
import math
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12          # pBTC per BTC; also quantity units per whole asset
FEE_NUM = 9970           # keep 9970/10000 after the 0.3% fee
FEE_DEN = 10_000
START_BTC = PBTC         # 1 BTC in pBTC

HOLD = {"action": "hold"}

# Indicator windows (15-minute steps).
EMA_FAST = 8             # 2h
EMA_SLOW = 24            # 6h
MOM_LONG = 16            # 4h momentum
MOM_SHORT = 6            # 1.5h momentum
VOL_WIN = 24
HIGH_WIN = 48            # 12h high for washout depth

DEFAULT_PARAMS = {
    "min_hist": 16,
    "trend_min_mom": 0.018,      # 4h momentum at least +1.8%
    "trend_min_short": -0.002,
    "max_extension": 0.040,      # close at most 4% above the slow EMA
    "max_vol": 0.0065,
    "wash_min_drop": 0.030,
    "wash_min_short": 0.004,
    "washout_enabled": True,
    "trend_enabled": True,
    "risk_budget": 0.0013,       # size%% = 100 * risk_budget / vol, clamped
    "size_min": 20,
    "size_max": 50,
    "washout_size_mult": 0.7,
    "pyramid_gain": 0.015,       # add 20% when up 1.5% with trend intact
    "pyramid_pct": 20,
    "hard_stop": 0.040,
    "trail_min": 0.030,
    "trail_max": 0.045,
    "trail_vol_mult": 6.5,
    "time_stop_steps": 144,
    "time_stop_min_gain": 0.003,
    "lock_gain": 0.035,
    "cooldown_steps": 10,
    "max_entries": 16,
    "dd_brake": 0.015,           # beyond 1.5% DD sizes shrink; beyond dd_hard only probes
    "dd_cut": 0.050,             # beyond 5% DD, exit the weakest position
    "dd_hard": 0.030,
    "max_adds": 2,
    "breadth_min": 3,            # assets above slow EMA needed for trend entries
    "last_entry_step": 268,
    "flatten_step": 284,
    "force_trade_step": 232,
    "ema_fast": 8,
    "ema_slow": 24,
    "mom_long_win": 16,
    "mom_short_win": 6,
    "entry_confirm": 2,          # consecutive qualifying closes before entry
    "exit_confirm": 2,           # consecutive trend-break closes before exit
    "cooldown_loss_steps": 16,
    "trail_arm_gain": 0.010,     # trailing stop arms only after +1%
}


def ema_last(values, span):
    """Last value of the EMA seeded with the first SMA, or None."""
    if len(values) < span:
        return None
    k = 2.0 / (span + 1)
    e = sum(values[:span]) / span
    for v in values[span:]:
        e = v * k + e * (1.0 - k)
    return e


class AssetState:
    __slots__ = ("closes", "latest", "qty", "cooldown_until", "entry",
                 "entry_streak", "break_streak")

    def __init__(self):
        self.closes = []        # float BTC price per unit, one per candle seen
        self.latest = 0         # latest close, integer pBTC
        self.qty = 0            # position, integer 1e-12 units
        self.cooldown_until = -1
        self.entry = None       # dict: price, step, peak_close, trail, adds
        self.entry_streak = 0
        self.break_streak = 0


class Bot:
    def __init__(self, params=None):
        self.P = dict(DEFAULT_PARAMS)
        if params:
            self.P.update(params)
        self.assets = {}
        self.btc = START_BTC
        self.pending = []       # dicts: asset, side, amount, t, trail
        self.t0 = None
        self.step = 0
        self.peak_equity = START_BTC
        self.last_equity = START_BTC
        self.fills = 0
        self.entries = 0
        self.log = []           # (step, asset, action, detail); diagnostics only

    # -- ledger mirror -----------------------------------------------------
    def equity(self):
        e = self.btc
        for a in self.assets.values():
            if a.qty > 0 and a.latest > 0:
                e += (a.qty * a.latest) // PBTC
        return e

    def available_btc(self):
        waiting = sum(p["amount"] for p in self.pending if p["side"] == "buy")
        return self.btc - waiting

    def position_pct(self, st):
        eq = self.last_equity
        if eq <= 0 or st.qty <= 0 or st.latest <= 0:
            return 0.0
        return 100.0 * ((st.qty * st.latest) // PBTC) / eq

    def process_fills(self, asset, t, open_int):
        """Apply this asset's pending orders: fill at this open when this is
        the very next step after the decision, else the order was rejected
        (the asset had no candle at the fill step)."""
        st = self.assets[asset]
        rest = []
        for p in self.pending:
            if p["asset"] != asset:
                rest.append(p)
                continue
            if t != p["t"] + STEP_MS:
                continue  # rejected: drop
            if p["side"] == "buy":
                spend = p["amount"]
                qty = ((spend * FEE_NUM // FEE_DEN) * PBTC) // open_int
                if qty > 0 and spend <= self.btc:
                    self.btc -= spend
                    st.qty += qty
                    self.fills += 1
                    price = open_int / PBTC
                    self.log.append((self.step, asset, "buy_fill", price))
                    if st.entry is None:
                        st.entry = {"price": price, "step": self.step,
                                    "peak_close": price, "trail": p["trail"],
                                    "adds": 0}
                    else:
                        st.entry["adds"] += 1
                        st.entry["peak_close"] = max(st.entry["peak_close"], price)
            else:
                qty = min(p["amount"], st.qty)
                if qty > 0:
                    gross = (qty * open_int) // PBTC
                    self.btc += (gross * FEE_NUM) // FEE_DEN
                    st.qty -= qty
                    self.fills += 1
                    if st.qty == 0:
                        was = st.entry
                        st.entry = None
                        st.break_streak = 0
                        lost = was is not None and (open_int / PBTC) < was["price"]
                        st.cooldown_until = self.step + (
                            self.P["cooldown_loss_steps"] if lost
                            else self.P["cooldown_steps"])
                        self.log.append((self.step, asset, "sell_fill",
                                         open_int / PBTC))
        self.pending = rest

    # -- indicators --------------------------------------------------------
    def indicators(self, st):
        c = st.closes
        n = len(c)
        if n < max(self.P["min_hist"], self.P["mom_long_win"] + 1,
                   self.P["ema_slow"]):
            return None
        ef = ema_last(c, self.P["ema_fast"])
        es = ema_last(c, self.P["ema_slow"])
        if ef is None or es is None:
            return None
        rets = [math.log(c[i] / c[i - 1]) for i in range(n - VOL_WIN, n)]
        mean = sum(rets) / len(rets)
        vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
        high = max(c[-HIGH_WIN:]) if n >= HIGH_WIN else max(c)
        return {
            "close": c[-1],
            "ema_fast": ef,
            "ema_slow": es,
            "mom_long": c[-1] / c[-1 - self.P["mom_long_win"]] - 1.0,
            "mom_short": c[-1] / c[-1 - self.P["mom_short_win"]] - 1.0,
            "vol": vol,
            "drop_from_high": c[-1] / high - 1.0,
        }

    def target_size(self, vol):
        size = int(round(100.0 * self.P["risk_budget"] / max(vol, 0.0015)))
        return max(self.P["size_min"], min(self.P["size_max"], size))

    def market_state(self):
        """(breadth, mean_mom_long): assets above their slow EMA, and the
        average long momentum across assets with indicators."""
        breadth, moms = 0, []
        for ast in self.assets.values():
            ai = self.indicators(ast)
            if ai is None:
                continue
            moms.append(ai["mom_long"])
            if ai["close"] > ai["ema_slow"]:
                breadth += 1
        return breadth, (sum(moms) / len(moms) if moms else 0.0)

    def entry_signal(self, asset, ind):
        """(kind, size_pct) when this asset may be bought, else None."""
        if ind is None:
            return None
        if self.step <= self.assets[asset].cooldown_until:
            return None
        close, ef, es, vol = ind["close"], ind["ema_fast"], ind["ema_slow"], ind["vol"]
        if vol > self.P["max_vol"] or vol <= 0:
            return None
        breadth, market_mom = self.market_state()
        dd = self.portfolio_dd()
        mom_req = self.P["trend_min_mom"] * (1.8 if dd > self.P["dd_hard"] else 1.0)
        broad = breadth >= self.P["breadth_min"] or \
            ind["mom_long"] >= 2.0 * self.P["trend_min_mom"]
        if (self.P["trend_enabled"] and broad and close > es and ef > es
                and ind["mom_long"] >= mom_req
                and ind["mom_short"] >= self.P["trend_min_short"]
                and close / es - 1.0 <= self.P["max_extension"]):
            size = self.target_size(vol)
            if dd > self.P["dd_hard"]:
                size = 20
            elif dd > self.P["dd_brake"]:
                size = max(20, int(round(size * 0.6)))
            return ("trend", size)
        if (self.P["washout_enabled"] and market_mom > -0.010
                and ind["drop_from_high"] <= -self.P["wash_min_drop"]
                and ind["mom_short"] >= self.P["wash_min_short"]
                and close > ef):
            size = int(round(self.target_size(vol) * self.P["washout_size_mult"]))
            return ("washout", max(self.P["size_min"], size))
        return None

    def portfolio_dd(self):
        if self.peak_equity <= 0:
            return 0.0
        return 1.0 - self.last_equity / self.peak_equity

    def exit_signal(self, asset, st, ind):
        """Exit reason string when the position should close, else None."""
        en = st.entry
        if en is None:
            return "flatten" if self.step >= self.P["flatten_step"] else None
        if self.step >= self.P["flatten_step"]:
            return "flatten"
        if ind is None:
            return None
        close = ind["close"]
        en["peak_close"] = max(en["peak_close"], close)
        gain = close / en["price"] - 1.0
        held = self.step - en["step"]
        if close <= en["price"] * (1.0 - self.P["hard_stop"]):
            return "hard_stop"
        armed = en["peak_close"] / en["price"] - 1.0 >= self.P["trail_arm_gain"]
        if armed and close <= en["peak_close"] * (1.0 - en["trail"]):
            return "trail"
        if gain >= self.P["lock_gain"] and close < ind["ema_fast"] and ind["mom_short"] < 0:
            return "lock"
        if held >= 6 and close < ind["ema_slow"] and ind["mom_short"] < 0:
            st.break_streak += 1
            if st.break_streak >= self.P["exit_confirm"]:
                return "trend_break"
        else:
            st.break_streak = 0
        if held >= self.P["time_stop_steps"] and gain < self.P["time_stop_min_gain"]:
            return "time_stop"
        # Drawdown brake: beyond the cut level, drop the weakest position.
        if self.portfolio_dd() > self.P["dd_cut"]:
            weakest, weakest_mom = None, None
            for name, ast in self.assets.items():
                if ast.qty > 0:
                    ai = self.indicators(ast)
                    mom = ai["mom_long"] if ai else -1.0
                    if weakest_mom is None or mom < weakest_mom:
                        weakest, weakest_mom = name, mom
            if weakest == asset:
                return "dd_cut"
        return None

    def queue_buy(self, asset, t, size, vol, eq):
        spend = (eq * size) // 100
        if spend <= 0 or spend > self.available_btc():
            return None
        trail = min(self.P["trail_max"],
                    max(self.P["trail_min"], self.P["trail_vol_mult"] * vol))
        self.pending.append({"asset": asset, "side": "buy",
                             "amount": spend, "t": t, "trail": trail})
        self.entries += 1
        return {"action": "buy", "pct": size}

    def queue_sell_all(self, asset, st, t, close_int, eq):
        qty = (eq * PBTC) // close_int
        if qty >= st.qty:
            qty = st.qty
        if qty <= 0:
            return None
        self.pending.append({"asset": asset, "side": "sell",
                             "amount": qty, "t": t, "trail": 0.0})
        return {"action": "sell", "pct": 100}

    # -- main decision -----------------------------------------------------
    def decide_line(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t = c.get("asset"), c.get("t")
        o_s, c_s = c.get("open"), c.get("close")
        if not isinstance(asset, str) or type(t) is not int:
            return HOLD
        if not (isinstance(o_s, str) and o_s.isascii() and o_s.isdigit()
                and isinstance(c_s, str) and c_s.isascii() and c_s.isdigit()):
            return HOLD
        if len(o_s) > 20 or len(c_s) > 20:
            return HOLD
        open_int, close_int = int(o_s), int(c_s)
        if open_int <= 0 or close_int <= 0:
            return HOLD

        if self.t0 is None:
            self.t0 = t
        self.step = (t - self.t0) // STEP_MS

        st = self.assets.get(asset)
        if st is None:
            st = self.assets[asset] = AssetState()

        # Fills land at this candle's open, before this decision.
        self.process_fills(asset, t, open_int)
        st.latest = close_int
        st.closes.append(close_int / PBTC)
        if len(st.closes) > 400:
            st.closes = st.closes[-400:]

        eq = self.equity()
        self.last_equity = eq
        if eq > self.peak_equity:
            self.peak_equity = eq

        ind = self.indicators(st)
        pending_here = any(p["asset"] == asset for p in self.pending)
        if pending_here:
            return HOLD

        # Held asset: exit, pyramid, or hold.
        if st.qty > 0:
            reason = self.exit_signal(asset, st, ind)
            if reason:
                self.log.append((self.step, asset, "exit", reason))
                sold = self.queue_sell_all(asset, st, t, close_int, eq)
                return sold if sold else HOLD
            en = st.entry
            if (en is not None and ind is not None and en["adds"] < self.P["max_adds"]
                    and self.step <= self.P["last_entry_step"]
                    and self.portfolio_dd() <= self.P["dd_hard"]
                    and ind["close"] / en["price"] - 1.0 >= self.P["pyramid_gain"]
                    and ind["close"] > ind["ema_slow"]
                    and ind["mom_short"] >= 0):
                bought = self.queue_buy(asset, t, self.P["pyramid_pct"],
                                        ind["vol"], eq)
                return bought if bought else HOLD
            return HOLD

        # Flat in this asset: maybe enter.
        if self.entries >= self.P["max_entries"]:
            return HOLD
        if self.step > self.P["last_entry_step"]:
            return HOLD
        sig = self.entry_signal(asset, ind)
        if sig is None:
            st.entry_streak = 0
        else:
            st.entry_streak += 1
            if st.entry_streak >= self.P["entry_confirm"]:
                kind, size = sig
                st.entry_streak = 0
                self.log.append((self.step, asset, "entry", kind))
                bought = self.queue_buy(asset, t, size, ind["vol"], eq)
                return bought if bought else HOLD

        # Guarantee the one filled trade the prize bar requires: late in the
        # window, take a minimum-size probe in the strongest asset.
        if self.fills == 0 and self.step >= self.P["force_trade_step"] and ind is not None:
            best_name, best_mom = None, None
            for name, ast in self.assets.items():
                ai = self.indicators(ast)
                if ai is not None and (best_mom is None or ai["mom_long"] > best_mom):
                    best_name, best_mom = name, ai["mom_long"]
            if best_name == asset:
                bought = self.queue_buy(asset, t, 20, ind["vol"], eq)
                return bought if bought else HOLD
        return HOLD


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide_line(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
