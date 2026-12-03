# -*- coding: utf-8 -*-
"""六状态机（时空的可计算内核）实证：分布 / 持续期 / 转移矩阵 / 各状态后续收益。

标的：上证指数 + 六只个股（日线）。
输出：results/six_state/ 下的 CSV 与控制台摘要。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import load, six_state

STATES = ["极强", "强", "中偏弱", "中偏强", "弱", "极弱", "极强夭折"]
ORDER = {"极强": 0, "强": 1, "中偏弱": 2, "中偏强": 3, "弱": 4, "极弱": 5, "极强夭折": 6}

TARGETS = [("000001", "上证指数", "cache/index/000001_SH_1d.csv")]
TARGETS += [(c, n, f"cache/stocks/{c}_1d.csv") for c, n in
            [("002475", "立讯精密"), ("601689", "拓普集团"), ("688981", "中芯国际"),
             ("002241", "歌尔股份"), ("601888", "中国中免"), ("002594", "比亚迪")]]


def runs(st):
    """返回 [(state, start, end, length)]"""
    out, i, n = [], 0, len(st)
    while i < n:
        j = i
        while j + 1 < n and st[j + 1] == st[i]:
            j += 1
        out.append((st[i], i, j, j - i + 1))
        i = j + 1
    return out


def main():
    out_dir = os.path.join("results", "six_state")
    os.makedirs(out_dir, exist_ok=True)

    dist_rows, dur_rows, fwd_rows = [], [], []
    trans_total = pd.DataFrame(0, index=STATES, columns=STATES, dtype=int)

    for code, name, path in TARGETS:
        if not os.path.exists(path):
            print(f"[skip] {path}")
            continue
        df = load(path)
        st = six_state(df)
        valid = st != ""
        n = int(valid.sum())

        # 分布
        vc = pd.Series(st[valid]).value_counts()
        for s in STATES:
            dist_rows.append(dict(标的=name, 状态=s, 根数=int(vc.get(s, 0)),
                                  占比=round(float(vc.get(s, 0)) / n, 4) if n else 0))

        # 持续期
        rs = runs(st)
        for s in STATES:
            ls = [r[3] for r in rs if r[0] == s]
            if not ls:
                dur_rows.append(dict(标的=name, 状态=s, 段数=0, 中位持续=None, 最长=0))
            else:
                dur_rows.append(dict(标的=name, 状态=s, 段数=len(ls),
                                     中位持续=float(np.median(ls)), 最长=int(max(ls))))

        # 转移矩阵
        tm = pd.DataFrame(0, index=STATES, columns=STATES, dtype=int)
        for a, b in zip(st[:-1], st[1:]):
            if a and b:
                tm.loc[a, b] += 1
        trans_total = trans_total.add(tm, fill_value=0)

        # 各状态后续 20 日收益
        base = df["fwd20"].dropna()
        for s in STATES:
            idx = [i for i in range(len(st)) if st[i] == s]
            # 去重：同一段状态只取第一次进入，避免重复计数
            idx = [i for i in idx if i == 0 or st[i - 1] != s]
            vals = df["fwd20"].iloc[idx].dropna().values if idx else np.array([])
            if len(vals) == 0:
                fwd_rows.append(dict(标的=name, 状态=s, n=0))
                continue
            fwd_rows.append(dict(
                标的=name, 状态=s, n=len(vals),
                胜率=round(float((vals > 0).mean()), 3),
                基准=round(float((base > 0).mean()), 3),
                超额=round(float((vals > 0).mean() - (base > 0).mean()), 3),
                均值=round(float(vals.mean()), 4),
                中位=round(float(np.median(vals)), 4),
            ))

    dist = pd.DataFrame(dist_rows)
    dur = pd.DataFrame(dur_rows)
    fwd = pd.DataFrame(fwd_rows)
    dist.to_csv(os.path.join(out_dir, "state_distribution.csv"), index=False, encoding="utf-8-sig")
    dur.to_csv(os.path.join(out_dir, "state_duration.csv"), index=False, encoding="utf-8-sig")
    fwd.to_csv(os.path.join(out_dir, "state_forward_returns.csv"), index=False, encoding="utf-8-sig")
    trans_total.to_csv(os.path.join(out_dir, "transition_matrix.csv"), encoding="utf-8-sig")

    print("=== 状态分布（%）")
    piv = dist.pivot(index="状态", columns="标的", values="占比").reindex(STATES)
    print((piv * 100).round(1).to_string())

    print("\n=== 中位持续根数")
    piv2 = dur.pivot(index="状态", columns="标的", values="中位持续").reindex(STATES)
    print(piv2.round(1).to_string())

    print("\n=== 进入该状态后 20 日收益（超额胜率，合并各标的）")
    agg = (fwd.dropna(subset=["n"]).groupby("状态")
           .apply(lambda g: pd.Series({
               "总样本": int(g["n"].sum()),
               "同向标的": int((g["超额"] > 0).sum()),
               "标的数": int(len(g)),
               "中位超额": round(float(g["超额"].median()), 3),
           }), include_groups=False).reindex(STATES))
    print(agg.to_string())

    print("\n=== 转移矩阵（合计）")
    print(trans_total.to_string())


if __name__ == "__main__":
    main()
