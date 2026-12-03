# -*- coding: utf-8 -*-
"""上证指数「A 浪下跌 → B 浪反弹」实证：反弹上限由什么决定。

做法（全部可复算，无未来函数的部分只用当时可见信息）：
  1. 日线 2000-2026，分形拐点 w=5（确认延迟 5 根）；
  2. 事件 = H0 → L0 → H1，且跌幅 D≥8%、下跌≥5 根、反弹≥3%、≥3 根；
  3. 反弹上限的度量 = 回撤比例 r = (H1-L0)/(H0-L0)，即 B 反吃掉了 A 浪的几成；
  4. 解释变量：A 浪跌幅 D、用时 Td、下跌斜率 Vd、反弹用时 Tr、时间比 Tr/Td、
     反弹量能比（反弹期均量/下跌期均量）、A 浪末段是否缩量、下跌起点距 MA55、
     反弹起点距 MA233、A 浪是否跌破前 60 日箱底；
  5. 结局：反弹见顶后 120 根内是否再破 L0（真 B 反 / V 型反转）；
  6. 阻力归因：H1 最贴近哪个「当时可见」的位——MA55、MA233、前 60 日箱底、
     前高 H0、或 A 浪的 0.382/0.5/0.618 回撤位。

输出: results/b_rebound/{episodes.csv, summary.md}
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import pivots, sig_bear_divergence, sig_bull_divergence

THS = "000001.SH"
FIB = [0.382, 0.5, 0.618]


def load_index() -> pd.DataFrame:
    from fetch_index import build
    df = build(THS, "1d", first_year=2000)
    df["date"] = (pd.to_datetime(df["date"]) + pd.Timedelta(hours=8)).dt.normalize()
    df = df.drop_duplicates("date").sort_values("date").reset_index(drop=True)
    for c in ("open", "high", "low", "close", "volume", "turnover"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    c = df["close"]
    for n in (20, 55, 233):
        df[f"ma{n}"] = c.rolling(n).mean()
    dif = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    dea = dif.ewm(span=9, adjust=False).mean()
    df["dif"], df["dea"] = dif, dea
    df["dif_std"] = dif.rolling(250, min_periods=60).std()
    return df


def episodes(df: pd.DataFrame):
    pv = pivots(df, 5)
    hi, lo, cl = df["high"].values, df["low"].values, df["close"].values
    vol = df["volume"].values
    rows = []
    for a in range(len(pv) - 2):
        (i0, k0, p0, _), (i1, k1, p1, _), (i2, k2, p2, _) = pv[a:a + 3]
        if not (k0 == "H" and k1 == "L" and k2 == "H"):
            continue
        D = 1 - p1 / p0
        Td = i1 - i0
        R = p2 / p1 - 1
        Tr = i2 - i1
        if D < 0.08 or Td < 5 or R < 0.03 or Tr < 3:
            continue
        r = (p2 - p1) / (p0 - p1)
        vd = vol[i0:i1].mean()
        vr = vol[i1:i2].mean()
        v60 = vol[max(0, i1 - 60):i1].mean()
        # A 浪末段缩量（最后 5 根 vs 前 60 根）
        shrink = vol[max(0, i1 - 5):i1].mean() / v60 if v60 else np.nan
        # A 浪是否跌破前 60 日箱底
        box_lo = lo[max(0, i0 - 60):i0].min()
        broke_box = bool(lo[i1] < box_lo)
        ma55_0 = df["ma55"].iloc[i0]
        ma233_1 = df["ma233"].iloc[i1]
        ma55_2 = df["ma55"].iloc[i2]
        # 结局：之后 120 根内是否跌破 L0
        after = cl[i2:i2 + 120]
        new_low = bool(len(after) and after.min() < p1)
        # 阻力归因：H1 与各「当时可见」价位的最短距离
        levels = {
            "MA55": df["ma55"].iloc[i2 - 1] if i2 else np.nan,
            "MA233": df["ma233"].iloc[i2 - 1] if i2 else np.nan,
            "前60日箱底": box_lo,
            "前高H0": p0,
            "0.382": p1 + 0.382 * (p0 - p1),
            "0.5": p1 + 0.5 * (p0 - p1),
            "0.618": p1 + 0.618 * (p0 - p1),
        }
        near = min(((k, abs(p2 - v) / p2) for k, v in levels.items()
                    if v == v and v > 0), key=lambda kv: kv[1])
        rows.append(dict(
            起点=str(df["date"].iloc[i0].date()), 低点=str(df["date"].iloc[i1].date()),
            高点=str(df["date"].iloc[i2].date()),
            H0=round(p0, 1), L0=round(p1, 1), H1=round(p2, 1),
            跌幅=round(D, 4), 下跌根数=Td, 反弹幅度=round(R, 4), 反弹根数=Tr,
            时间比=round(Tr / Td, 2), 回撤比例=round(r, 3),
            下跌斜率=round(-D / Td, 5), 反弹斜率=round(r / Tr, 5),
            量能比=round(vr / vd, 2) if vd else np.nan,
            末段缩量=round(shrink, 2),
            跌前距55=round(p0 / ma55_0 - 1, 3) if ma55_0 == ma55_0 else np.nan,
            低点距233=round(p1 / ma233_1 - 1, 3) if ma233_1 == ma233_1 else np.nan,
            反弹高点过55=bool(p2 > ma55_2) if ma55_2 == ma55_2 else False,
            破箱底=broke_box, 后续破L0=new_low,
            最近阻力=near[0], 阻力偏差=round(near[1], 4),
        ))
    return pd.DataFrame(rows)


def bucket_stats(ep: pd.DataFrame) -> pd.DataFrame:
    rows = []
    ep = ep.copy()
    ep["跌幅档"] = pd.cut(ep["跌幅"], [0.08, 0.12, 0.18, 0.25, 1],
                          labels=["8-12%", "12-18%", "18-25%", ">25%"])
    ep["量能档"] = pd.cut(ep["量能比"], [0, 0.8, 1.0, 1.3, 99],
                          labels=["缩量<0.8", "0.8-1.0", "1.0-1.3", ">1.3"])
    for col in ("跌幅档", "量能档", "破箱底"):
        for k, g in ep.groupby(col, observed=True):
            rows.append({"分组": f"{col}={k}", "n": len(g),
                         "回撤中位": round(g["回撤比例"].median(), 3),
                         "回撤均值": round(g["回撤比例"].mean(), 3),
                         "过55占比": round(g["反弹高点过55"].mean(), 2),
                         "再破低点": round(g["后续破L0"].mean(), 2)})
    return pd.DataFrame(rows)


def main():
    df = load_index()
    ep = episodes(df)
    os.makedirs("results/b_rebound", exist_ok=True)
    ep.to_csv("results/b_rebound/episodes.csv", index=False, encoding="utf-8-sig")
    bs = bucket_stats(ep)

    num = ["跌幅", "下跌根数", "时间比", "量能比", "末段缩量", "跌前距55"]
    rr = ep["回撤比例"].rank()
    corr = {c: round(float(rr.corr(ep[c].rank())), 2) for c in num}

    q = ep["回撤比例"].quantile([0.1, 0.25, 0.5, 0.75, 0.9]).round(3).to_dict()
    fib_hit = {f: round(float(((ep["回撤比例"] - f).abs() <= 0.05).mean()), 2) for f in FIB}
    near_cnt = ep["最近阻力"].value_counts().to_dict()

    lines = ["# 上证「A 浪下跌 → B 浪反弹」实证\n",
             f"样本 {len(ep)} 段（2000-2026，日线，分形 w=5，跌幅≥8%）。\n",
             "## 一、反弹吃回 A 浪的比例 r\n",
             f"- 分位：10% {q[0.1]} / 25% {q[0.25]} / 中位 {q[0.5]} / 75% {q[0.75]} / 90% {q[0.9]}",
             f"- 落在 0.382±0.05：{fib_hit[0.382]}；0.5±0.05：{fib_hit[0.5]}；0.618±0.05：{fib_hit[0.618]}",
             f"- r≥0.618 的占比：{(ep['回撤比例'] >= 0.618).mean():.0%}；r<0.382 的占比：{(ep['回撤比例'] < 0.382).mean():.0%}",
             "\n## 二、和 r 的关系（Spearman）\n"]
    for k, v in corr.items():
        lines.append(f"- {k}: {v}")
    lines.append("\n## 三、分组统计\n")
    lines.append("| 分组 | n | 回撤中位 | 回撤均值 | 站上MA55占比 | 后再破低点 |")
    lines.append("|---|---|---|---|---|---|")
    for r in bs.to_dict("records"):
        lines.append(f"| {r['分组']} | {r['n']} | {r['回撤中位']} | {r['回撤均值']} | "
                     f"{r['过55占比']} | {r['再破低点']} |")
    lines.append("\n## 四、B 反高点最贴近哪个阻力\n")
    for k, v in sorted(near_cnt.items(), key=lambda kv: -kv[1]):
        lines.append(f"- {k}: {v} 次（{v / len(ep):.0%}）")
    lines.append(f"\n- 反弹高点始终没过 MA55 的比例：{(~ep['反弹高点过55']).mean():.0%}")

    with open("results/b_rebound/summary.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    pd.set_option("display.width", 260)
    pd.set_option("display.unicode.east_asian_width", True)
    print(f"样本 {len(ep)} 段")
    print(ep[["起点", "低点", "高点", "跌幅", "下跌根数", "反弹根数", "时间比",
              "回撤比例", "量能比", "反弹高点过55", "后续破L0", "最近阻力", "阻力偏差"]]
          .tail(25).to_string(index=False))
    print("\n--- 分位 ---", q)
    print("--- 与 r 的 Spearman ---", corr)
    print("--- fib 命中 ---", fib_hit)
    print("--- 最近阻力 ---", near_cnt)
    print("\n--- 分组 ---")
    print(bs.to_string(index=False))
    print("\nsummary -> results/b_rebound/summary.md")


if __name__ == "__main__":
    main()
