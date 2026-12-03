# -*- coding: utf-8 -*-
"""B 反条件分布补充统计：读 results/b_rebound/episodes.csv，算"谁能摸到上限"。

用法: python scripts/b_rebound_extra.py
"""
import sys

sys.stdout.reconfigure(encoding="utf-8")
import pandas as pd

ep = pd.read_csv(r"D:\VSproject\THS_API\results\b_rebound\episodes.csv")
ep["时间档"] = pd.cut(ep["时间比"], [0, 0.5, 1.0, 2.0, 99],
                     labels=["<0.5", "0.5-1", "1-2", ">2"])

print("总样本", len(ep), " r 中位", round(ep["回撤比例"].median(), 3))
print("\n[1] 真B反(后再破低点) vs V型反转")
for k, g in ep.groupby("后续破L0"):
    print(f"  后续破L0={k}: n={len(g):2d}  r中位={g['回撤比例'].median():.3f}  "
          f"p25={g['回撤比例'].quantile(.25):.3f}  p75={g['回撤比例'].quantile(.75):.3f}  "
          f"过MA55={g['反弹高点过55'].mean():.0%}")

print("\n[2] 时间比档（Tr/Td）")
for k, g in ep.groupby("时间档", observed=True):
    print(f"  {k:6s}: n={len(g):2d}  r中位={g['回撤比例'].median():.3f}  "
          f"过MA55={g['反弹高点过55'].mean():.0%}  再破低={g['后续破L0'].mean():.0%}")

print("\n[3] 量能档 x 时间比")
piv = ep.pivot_table(index="时间档",
                     columns=pd.cut(ep["量能比"], [0, 1.0, 1.3, 99],
                                    labels=["缩量", "1.0-1.3", ">1.3"]),
                     values="回撤比例", aggfunc=["median", "count"], observed=True)
print(piv.to_string())

print("\n[4] 越过 0.618 之后还能走多远")
hi = ep[ep["回撤比例"] >= 0.618]
print(f"  r>=0.618: n={len(hi)}  其中再到前高(r>=0.95)={int((hi['回撤比例'] >= 0.95).sum())} "
      f"({(hi['回撤比例'] >= 0.95).mean():.0%})  之后再破低点={hi['后续破L0'].mean():.0%}")
lo = ep[ep["回撤比例"] < 0.5]
print(f"  r<0.5  : n={len(lo)}  之后再破低点={lo['后续破L0'].mean():.0%}  "
      f"过MA55={lo['反弹高点过55'].mean():.0%}")

print("\n[5] 反弹高点最贴近的阻力（按是否破箱底分组）")
for k, g in ep.groupby("破箱底"):
    print(f"  破箱底={k}: " + ", ".join(f"{a}:{b}" for a, b in
          g["最近阻力"].value_counts().head(4).items()))

print("\n[6] 最近 8 段的样子")
print(ep[["起点", "低点", "高点", "跌幅", "下跌根数", "反弹根数", "时间比",
          "回撤比例", "量能比", "反弹高点过55", "后续破L0", "最近阻力"]].tail(8).to_string(index=False))
