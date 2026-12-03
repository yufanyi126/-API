# -*- coding: utf-8 -*-
"""对照实验：结构规则 vs 同类非结构事件，拆出"结构"的净增量。

核心问题：平台突破比"单纯 20 日新高"强吗？跌破前高比"任意跌破 MA20"强吗？
零轴死叉比"任意死叉"强吗？

做法：同一批股票、同一个去重间距、同一套前向收益，直接比两组事件的分布，
并用 bootstrap 检验两组"方向成功率"和"均值收益"的差是否显著。

用法: python scripts/control_tests.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import (adaptive_amp, boxes, dedupe, load, pivots,
                                   sig_breakdown, sig_pullback_breakout, sig_zero_death_cross,
                                   structures)

GAP = 20
RNG = np.random.default_rng(2024)
SAMPLE = os.path.join("results", "csi300", "sample_50.csv")


# ----------------------------------------------------------------------
# 事件定义
# ----------------------------------------------------------------------
def ev_platform_break(df):
    bx = boxes(df, w=20, amp=adaptive_amp(df), min_len=10)
    return dedupe([b[0] for b in bx], GAP), bx


def ev_new_high20(df):
    """单纯 20 日新高：收盘 > 前 20 根最高价，且前一根没突破。"""
    hi = df["high"].values
    cl = df["close"].values
    n = len(df)
    out = []
    for i in range(20, n):
        h = hi[i - 20:i].max()
        if cl[i] > h and cl[i - 1] <= h:
            out.append(i)
    return dedupe(out, GAP)


def ev_pullback(df, trigger_idx, tol=0.02, max_wait=20):
    """给定突破点，找"回踩不破再上"的确认点（与 sig_pullback_breakout 同逻辑，通用版）。"""
    lo, hi = df["low"].values, df["high"].values
    cl = df["close"].values
    out = []
    for i in trigger_idx:
        h = hi[i - 20:i].max() if i >= 20 else hi[0]
        end = min(len(df) - 1, i + max_wait)
        touched = [j for j in range(i + 1, end + 1) if lo[j] <= h * (1 + tol)]
        if not touched:
            continue
        j0 = touched[0]
        if cl[j0] < h * (1 - tol):
            continue
        for k in range(j0 + 1, min(len(df), j0 + 10)):
            if cl[k] > h:
                out.append(k)
                break
    return dedupe(out, GAP)


def ev_break_prior_high(df):
    """跌破前高（结构降级）。"""
    s = structures(df, 5)
    idxs = []
    for x in s["three"]:
        after = df["close"].iloc[x["done_at"]:].values
        pos = np.where(after < x["h1"])[0]
        if len(pos):
            idxs.append(x["done_at"] + int(pos[0]))
    return dedupe(idxs, GAP)


def ev_all_death(df):
    """任意死叉（不分是否靠近 0 轴）。"""
    dif, dea = df["dif"].values, df["dea"].values
    out = []
    for i in range(1, len(df)):
        if np.isnan(dif[i]) or np.isnan(dea[i]):
            continue
        if dif[i - 1] >= dea[i - 1] and dif[i] < dea[i]:
            out.append(i)
    return dedupe(out, GAP)


# ----------------------------------------------------------------------
# 统计
# ----------------------------------------------------------------------
def collect(codes, horizons=(5, 10, 20, 60)):
    rows = []
    keys = ["平台突破", "20日新高", "平台突破·回踩不破", "新高·回踩不破",
            "跌破前高", "任意跌破MA20", "零轴死叉", "任意死叉"]
    for r in codes.itertuples():
        path = os.path.join("cache", "stocks", f"{r.code}_1d.csv")
        if not os.path.exists(path):
            continue
        df = load(path)
        pb, bx = ev_platform_break(df)
        nh = ev_new_high20(df)
        sets = {
            "平台突破": pb,
            "20日新高": nh,
            "平台突破·回踩不破": ev_pullback(df, pb),
            "新高·回踩不破": ev_pullback(df, nh),
            "跌破前高": ev_break_prior_high(df),
            "任意跌破MA20": dedupe(sig_breakdown(df), GAP),
            "零轴死叉": dedupe(sig_zero_death_cross(df), GAP),
            "任意死叉": ev_all_death(df),
        }
        for name, idxs in sets.items():
            for i in idxs:
                if i + max(horizons) >= len(df):
                    continue
                rec = {"code": r.code, "name": r.name, "event": name, "idx": i}
                for h in horizons:
                    rec[f"d{h}"] = df[f"fwd{h}"].iloc[i]
                rows.append(rec)
    return pd.DataFrame(rows)


def describe(d: pd.DataFrame, name: str, up: bool) -> dict:
    s = d[d["event"] == name]
    if s.empty:
        return None
    res = {"事件": name, "n": len(s)}
    for h in (5, 10, 20, 60):
        v = s[f"d{h}"].dropna()
        res[f"d{h}均值"] = float(v.mean())
        res[f"d{h}胜率"] = float((v > 0).mean()) if up else float((v < 0).mean())
    return res


def compare(d: pd.DataFrame, a: str, b: str, up: bool, hor: int = 20):
    """A(结构) vs B(对照)：置换检验（把两组混在一起随机重分，看观测差是否极端）。"""
    va = d[d["event"] == a][f"d{hor}"].dropna().values
    vb = d[d["event"] == b][f"d{hor}"].dropna().values
    if len(va) < 10 or len(vb) < 10:
        return None

    def rate(v):
        return ((v > 0) if up else (v < 0)).mean()

    obs_r = rate(va) - rate(vb)
    obs_m = va.mean() - vb.mean()
    pool = np.concatenate([va, vb])
    na = len(va)
    boot_r, boot_m = np.empty(2000), np.empty(2000)
    for k in range(2000):
        RNG.shuffle(pool)
        sa, sb = pool[:na], pool[na:]
        boot_r[k] = rate(sa) - rate(sb)
        boot_m[k] = sa.mean() - sb.mean()
    p_r = float((np.abs(boot_r) >= abs(obs_r)).mean())
    p_m = float((np.abs(boot_m) >= abs(obs_m)).mean())
    return {"对比": f"{a} vs {b}", "nA": len(va), "nB": len(vb),
            "胜率差": obs_r, "胜率p": p_r, "均值差": obs_m, "均值p": p_m}


def main():
    codes = pd.read_csv(SAMPLE, dtype={"code": str})
    d = collect(codes)
    out_dir = os.path.join("results", "csi300")
    os.makedirs(out_dir, exist_ok=True)
    d.to_csv(os.path.join(out_dir, "event_pool.csv"), index=False, encoding="utf-8-sig")

    bull = ["平台突破", "20日新高", "平台突破·回踩不破", "新高·回踩不破"]
    bear = ["跌破前高", "任意跌破MA20", "零轴死叉", "任意死叉"]

    rows = [describe(d, n, True) for n in bull] + [describe(d, n, False) for n in bear]
    desc = pd.DataFrame([r for r in rows if r])
    desc.to_csv(os.path.join(out_dir, "control_describe.csv"), index=False, encoding="utf-8-sig")

    print("=== 各组事件（同一去重间距 20 根）")
    print(desc.to_string(index=False, float_format=lambda x: f"{x:+.2%}" if abs(x) < 1 else f"{x:.2f}"))

    print("\n=== 结构 vs 对照（20 日，bootstrap 2000 次）")
    comps = [compare(d, "平台突破", "20日新高", True),
             compare(d, "平台突破·回踩不破", "新高·回踩不破", True),
             compare(d, "跌破前高", "任意跌破MA20", False),
             compare(d, "零轴死叉", "任意死叉", False)]
    comps = [c for c in comps if c]
    for c in comps:
        print(f"{c['对比']:<28} nA={c['nA']:<5} nB={c['nB']:<5} "
              f"胜率差={c['胜率差']:+.1%}(p={c['胜率p']:.3f})  "
              f"均值差={c['均值差']:+.2%}(p={c['均值p']:.3f})")
    pd.DataFrame(comps).to_csv(os.path.join(out_dir, "control_compare.csv"),
                               index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
