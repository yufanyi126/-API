# -*- coding: utf-8 -*-
"""六只个股的结构体系回测 + 与上证指数对照。

复用 backtest_structure_sh 的规则与统计（同一套阈值、同一套去重/置换检验），
对每只票跑一遍，然后按命题汇总成矩阵：同一命题在 6 只票上是同向还是分裂。

用法:
  python scripts/backtest_structure_stocks.py
"""
from __future__ import annotations

import os
import sys
from math import comb

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import adaptive_amp, add_verdict, load, as_markdown, as_markdown_era, run

CODES = [("002475", "立讯精密"), ("601689", "拓普集团"), ("688981", "中芯国际"),
         ("002241", "歌尔股份"), ("601888", "中国中免"), ("002594", "比亚迪")]

# 命题 → 用哪个期限最能代表它的原意
KEY = [
    ("[A]单平台突破", "d20"),
    ("[A]回踩不破再上", "d5"),
    ("[A]五段式见顶(峰值起算)", "d5"),
    ("[B]上升结构跌破前高/降级", "d20"),
    ("[C]零轴金叉", "d60"),
    ("[C]零轴死叉", "d20"),
    ("[E]顶背离", "d60"),
    ("[F]断头铡刀", "d20"),
    ("[G]上穿55线", "d10"),
    ("[H]破位+近期顶背离", "d60"),
    ("[T]刚进入中偏弱", "d20"),
]


def strip_suffix(res: pd.DataFrame) -> pd.DataFrame:
    res = res.copy()
    res["事件"] = res["事件"].str.replace(r"\(daily\)|\(weekly\)", "", regex=True)
    return res


def sign_p(pos: int, n: int):
    """符号检验（双侧）：n 个标的里 pos 个同向，纯偶然的概率。"""
    if n == 0:
        return None
    k = max(pos, n - pos)
    tail = sum(comb(n, i) for i in range(k, n + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def pick(res: pd.DataFrame, label: str, horizon: str):
    m = res[(res["事件"] == label) & (res["周期"] == horizon)]
    return None if m.empty else m.iloc[0]


def parse_codes(argv):
    """支持 --from-csv=path（列 code,name）或位置参数 `代码:名称`。"""
    csv = next((a.split("=", 1)[1] for a in argv if a.startswith("--from-csv=")), None)
    if csv:
        d = pd.read_csv(csv, dtype={"code": str})
        return [(str(r.code).zfill(6), str(r.name)) for r in d.itertuples()]
    """命令行可传 `代码:名称`，不传则用默认 6 只。"""
    items = [a for a in argv if not a.startswith("--")]
    if not items:
        return CODES
    out = []
    for a in items:
        if ":" in a:
            c, n = a.split(":", 1)
        else:
            c, n = a, a
        out.append((c.strip(), n.strip()))
    return out


def main():
    argv = sys.argv[1:]
    out_arg = next((a.split("=", 1)[1] for a in argv if a.startswith("--out=")), None)
    out_root = out_arg or os.path.join("results", "backtest_stocks")
    os.makedirs(out_root, exist_ok=True)
    codes = parse_codes(argv)
    runs = []

    for code, name in codes:
        path = os.path.join("cache", "stocks", f"{code}_1d.csv")
        if not os.path.exists(path):
            print(f"[skip] {code} {name}: 无数据")
            continue
        df = load(path)
        if len(df) < 300:
            print(f"[skip] {code} {name}: 仅 {len(df)} 根，样本不足")
            continue
        sub = os.path.join(out_root, "_raw", code)
        os.makedirs(sub, exist_ok=True)
        res, era, s, bx = run(df, "daily", sub, amp=adaptive_amp(df))
        res = add_verdict(strip_suffix(res))
        res["标的"] = f"{name}({code})"
        res.to_csv(os.path.join(out_root, f"{code}_events.csv"), index=False, encoding="utf-8-sig")
        runs.append((code, name, df, res, era, s, bx))
        print(f"{name}({code}) {df['date'].min().date()}~{df['date'].max().date()} "
              f"{len(df)} 根  三段式{len(s['three'])} 五段式{len(s['five'])} 平台{len(bx)}")

    # 指数作参照
    idx_path = os.path.join("cache", "index", "000001_SH_1d.csv")
    idx_row = None
    if os.path.exists(idx_path):
        idf = load(idx_path)
        ires, iera, istr, ibx = run(idf, "daily", os.path.join(out_root, "_raw", "index"), amp=adaptive_amp(idf))
        ires = add_verdict(strip_suffix(ires))
        idx_row = ("000001", "上证指数", idf, ires, iera, istr, ibx)

    # ---- 组装矩阵：命题 × 标的 的超额 ----
    cols = [f"{n}" for _, n, *_ in runs]
    if idx_row:
        cols.append("上证指数")
    rows = []
    for label, h in KEY:
        cells = {}
        for _c, name, _df, res, _e, _s, _b in runs:
            r = pick(res, label, h)
            cells[name] = None if (r is None or not r.get("n")) else float(r["超额"])
        if idx_row:
            r = pick(idx_row[3], label, h)
            cells["上证指数"] = None if (r is None or not r.get("n")) else float(r["超额"])
        listed = [v for k, v in cells.items() if k != "上证指数" and v is not None]
        agree = sum(1 for v in listed if v > 0)
        sp = sign_p(agree, len(listed))
        rows.append(dict(命题=f"{label}（{h}）", **cells,
                         同向=f"{agree}/{len(listed)}",
                         符号p=(round(sp, 4) if sp is not None else None),
                         中位=np.median(listed) if listed else None))
    mat = pd.DataFrame(rows)

    # ---- 写报告 ----
    md = ["# 六只个股的「结构体系」回测（与上证指数对照）\n",
          "同一套规则、同一套阈值、同一套去重与置换检验，只换标的。"
          "单元格 = **超出基准的胜率**（正 = 该命题在这只票上成立）。"
          "n<15 或样本不足记 `-`。\n",
          "\n## 样本\n",
          "| 标的 | 区间 | 根数 | 三段式 | 五段式 | 平台突破 |",
          "|---|---|---|---|---|---|"]
    for _c, name, df, _r, _e, s, bx in runs:
        md.append(f"| {name} | {df['date'].min().date()} ~ {df['date'].max().date()} | {len(df)} | "
                  f"{len(s['three'])} | {len(s['five'])} | {len(bx)} |")
    if idx_row:
        _c, name, df, _r, _e, s, bx = idx_row
        md.append(f"| {name} | {df['date'].min().date()} ~ {df['date'].max().date()} | {len(df)} | "
                  f"{len(s['three'])} | {len(s['five'])} | {len(bx)} |")

    md.append("\n## 关键命题 × 标的矩阵（超额胜率）\n")
    head = "| 命题 | " + " | ".join(cols) + " | 同向 | 符号p | 中位 |"
    md.append(head)
    md.append("|" + "---|---" * (len(cols) + 2))
    for _, r in mat.iterrows():
        cells = []
        for c in cols:
            v = r.get(c)
            cells.append("-" if (v is None or pd.isna(v)) else f"{v:+.1%}")
        med = "-" if r["中位"] is None or pd.isna(r["中位"]) else f"{r['中位']:+.1%}"
        md.append(f"| {r['命题']} | " + " | ".join(cells) + f" | {r['同向']} | {r['符号p']} | {med} |")

    brief = "--brief" in argv
    if not brief:
        md.append("\n## 每只票的完整事件表\n")
        for code, name, df, res, era, s, bx in runs:
            md.append(f"\n### {name}（{code}）\n")
            md.append(as_markdown(res))
            md.append("\n")
    if idx_row and not brief:
        md.append("\n### 上证指数（对照）\n")
        md.append(as_markdown(idx_row[3]))
        md.append("\n")

    path = os.path.join(out_root, "个股结构回测.md")
    open(path, "w", encoding="utf-8").write("\n".join(md))
    print(f"\n报告: {path}")
    print(mat.to_string())


if __name__ == "__main__":
    main()
