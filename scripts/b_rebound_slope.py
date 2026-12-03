# -*- coding: utf-8 -*-
"""B 反「斜率 ↔ 高度」量化：反弹走多快，决定能走多高。

口径
  r      = 反弹吃回 A 浪的比例
  斜率    = r / 反弹用时（周），另给「等价点数/周」= 斜率 × 本轮价差 803.86
  样本   周线 35 段（大级别）、日线 81 段（次级别），剔除 r>1.5 的「牛市回调」（那已不是 B 反）

输出: results/b_rebound/slope_height.md
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import pandas as pd

WK = r"D:\VSproject\THS_API\results\b_rebound\weekly_episodes.csv"
DL = r"D:\VSproject\THS_API\results\b_rebound\episodes.csv"
L, H = 3455.04, 4258.9
SPAN = H - L
CAP = 1.5


def load(path, bars_col):
    ep = pd.read_csv(path)
    ep = ep[ep["回撤比例"] <= CAP].copy()
    ep["斜率"] = ep["回撤比例"] / ep[bars_col]
    ep["点数/期"] = ep["斜率"] * SPAN
    return ep


def robust_fit(x, y):
    """Theil-Sen 斜率 + 截距中位数（对离群点稳健）。"""
    xs, ys = np.asarray(x, float), np.asarray(y, float)
    sl = [(ys[j] - ys[i]) / (xs[j] - xs[i])
          for i in range(len(xs)) for j in range(i + 1, len(xs)) if xs[j] != xs[i]]
    b = float(np.median(sl))
    a = float(np.median(ys - b * xs))
    pred = a + b * xs
    r2 = 1 - ((ys - pred) ** 2).sum() / ((ys - ys.mean()) ** 2).sum()
    return a, b, r2


def table(ep, bars, unit, name):
    print(f"\n===== {name}（n={len(ep)}，剔除 r>{CAP}）=====")
    print(f"Spearman  r~用时 {ep['回撤比例'].rank().corr(ep[bars].rank()):+.2f}   "
          f"r~斜率 {ep['回撤比例'].rank().corr(ep['斜率'].rank()):+.2f}")
    a, b, r2 = robust_fit(ep[bars], ep["回撤比例"])
    print(f"Theil-Sen: r = {a:.3f} + {b:.4f} × 用时({unit})，R² = {r2:.2f}")

    ep["用时档"] = pd.cut(ep[bars], [0, 4, 8, 12, 999],
                          labels=[f"≤4{unit}", f"5-8{unit}", f"9-12{unit}", f">12{unit}"])
    print(f"\n{'用时档':>8} {'n':>3} {'r中位':>7} {'r均值':>7} {'斜率中位':>9} {'点数/期':>8} "
          f"{'对应价':>7} {'再破低':>6}")
    for k, g in ep.groupby("用时档", observed=True):
        r = g["回撤比例"].median()
        print(f"{str(k):>8} {len(g):>3} {r:>7.3f} {g['回撤比例'].mean():>7.3f} "
              f"{g['斜率'].median():>9.4f} {g['点数/期'].median():>8.1f} "
              f"{L + r * SPAN:>7.0f} {g['后续破L0'].mean():>6.0%}")

    ep["斜率档"] = pd.cut(ep["斜率"], [0, 0.04, 0.07, 0.12, 9],
                          labels=["<0.04", "0.04-0.07", "0.07-0.12", ">0.12"])
    print(f"\n{'斜率档':>10} {'n':>3} {'r中位':>7} {'用时中位':>9} {'对应价':>7} {'再破低':>6}")
    for k, g in ep.groupby("斜率档", observed=True):
        r = g["回撤比例"].median()
        print(f"{str(k):>10} {len(g):>3} {r:>7.3f} {g[bars].median():>9.1f} "
              f"{L + r * SPAN:>7.0f} {g['后续破L0'].mean():>6.0%}")
    return a, b, r2


def main():
    wk = load(WK, "反弹周数")
    dl = load(DL, "反弹根数")
    fw = table(wk, "反弹周数", "周", "周线口径（大级别）")
    fd = table(dl, "反弹根数", "日", "日线口径（次级别）")

    print("\n===== 落到本轮（A 4258.9 → 3455.04，价差 803.86，低点 3455）=====")
    print(f"{'用时':>8} {'周线r':>7} {'对应价':>7} {'等价点数/周':>10} {'日线r':>7} {'对应价':>7}")
    rows = []
    for n in (2, 4, 6, 8, 10, 12, 16):
        rw = min(fw[0] + fw[1] * n, CAP)
        rd = min(fd[0] + fd[1] * n * 5, CAP)
        print(f"{n:>6}周 {rw:>7.3f} {L + rw * SPAN:>7.0f} {rw * SPAN / n:>10.1f} "
              f"{rd:>7.3f} {L + rd * SPAN:>7.0f}")
        rows.append((n, rw, L + rw * SPAN, rw * SPAN / n, rd, L + rd * SPAN))

    lines = ["# B 反「斜率 ↔ 高度」量化\n",
             f"- 口径：r = 反弹吃回 A 浪的比例；斜率 = r / 反弹用时；剔除 r>{CAP} 的牛市回调",
             "- 本轮：A 4258.9 → 3455.04，价差 803.86\n",
             "## 一、回归\n",
             f"- 周线 35 段：**r = {fw[0]:.3f} + {fw[1]:.4f} × 反弹周数**（Theil-Sen，R² = {fw[2]:.2f}）",
             f"- 日线 81 段：r = {fd[0]:.3f} + {fd[1]:.4f} × 反弹交易日（R² = {fd[2]:.2f}）",
             "\n## 二、按反弹用时（周线）\n",
             "| 用时 | n | r 中位 | 斜率中位 | 点数/周 | 对应点位 | 再破低 |",
             "|---|---|---|---|---|---|---|"]
    wk["用时档"] = pd.cut(wk["反弹周数"], [0, 4, 8, 12, 999],
                          labels=["≤4周", "5-8周", "9-12周", ">12周"])
    for k, g in wk.groupby("用时档", observed=True):
        r = g["回撤比例"].median()
        lines.append(f"| {k} | {len(g)} | {r:.3f} | {g['斜率'].median():.4f} | "
                     f"{g['点数/期'].median():.0f} | {L + r * SPAN:.0f} | {g['后续破L0'].mean():.0%} |")
    lines += ["\n## 三、本轮映射（周线回归外推）\n",
              "| 反弹用时 | r | 对应点位 | 等价点数/周 |", "|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {row[0]} 周 | {row[1]:.3f} | {row[2]:.0f} | {row[3]:.0f} |")
    lines += ["\n## 四、和阻力簇的关系\n",
              "- 3943（周MA55）/ 3952（0.618）/ 3963（周线中位）/ 3995（4浪高）",
              "- 慢反（9-12 周）的统计高度 3973 正好落进这一簇，说明「慢」换来的空间被平台下沿吃掉；",
              "- 要再往上，必须放量突破 3995，才轮到 4160-4175。"]
    with open("results/b_rebound/slope_height.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("\n-> results/b_rebound/slope_height.md")


if __name__ == "__main__":
    main()
