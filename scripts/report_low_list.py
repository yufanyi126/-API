# -*- coding: utf-8 -*-
"""把低位的筛选结果整理成名单（控制台 + Markdown）。

用法: python scripts/report_low_list.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

SRC = os.path.join("results", "low_screen", "screen.csv")
OUT = os.path.join("results", "low_screen", "合格低位名单.md")


def fmt(d: pd.DataFrame, title: str, cols: list) -> list:
    lines = [f"### {title}（{len(d)} 只）\n"]
    head = "| " + " | ".join(cols) + " |"
    lines.append(head)
    lines.append("|" + "---|" * len(cols))
    for _, r in d.iterrows():
        cells = []
        for c in cols:
            v = r.get(c)
            if c == "3年百分位":
                cells.append("-" if pd.isna(v) else f"{v:.3f}")
            elif c in ("距233", "距55", "RS60"):
                cells.append("-" if pd.isna(v) else f"{v*100:+.1f}%")
            elif c == "量能比":
                cells.append("-" if pd.isna(v) else f"{v:.2f}x")
            else:
                cells.append(str(v))
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    return lines


def main():
    d = pd.read_csv(SRC, dtype={"代码": str})
    cols = ["代码", "名称", "收盘", "3年百分位", "距233", "距55", "量能比", "RS60", "六状态"]
    ok = d[d["判定"] == "✅合格低位"].sort_values("3年百分位")
    watch = d[d["判定"] == "○低位观察"].sort_values("3年百分位")
    shallow = d[d["判定"] == "⚠️低位但偏深"].sort_values("3年百分位")
    newlow = d[d["判定"] == "⚠️还在创新低"].sort_values("3年百分位")
    bad = d[d["判定"] == "❌深跌无底"].sort_values("3年百分位")
    short = d[d["判定"] == "❌历史不足"]

    print(f"全部 {len(d)} 只")
    print(d["判定"].value_counts().to_string())
    print("\n=== ✅合格低位")
    print(ok[cols].to_string(index=False) if len(ok) else "（无）")
    print("\n=== ⚠️低位但偏深")
    print(shallow[cols].to_string(index=False) if len(shallow) else "（无）")

    md = ["# 沪深300「合格低位」名单", "",
          f"口径：①3年百分位≤20% ②距MA233>-20% ③近20日未创新低 且 量能比<1.3、RS60在-5%~+10%",
          f"生成时间：{pd.Timestamp.now():%Y-%m-%d %H:%M}", "",
          f"全样本 {len(d)} 只：合格 {len(ok)} / 偏深 {len(shallow)} / 创新低 {len(newlow)} / "
          f"深跌无底 {len(bad)} / 历史不足 {len(short)}", ""]
    md += fmt(ok, "✅ 合格低位（严格：含缩量+RS）", cols)
    md += fmt(watch, "○ 低位观察（位置/深度合格，但量能或RS越界）", cols)
    md += fmt(shallow, "⚠️ 低位但偏深", cols)
    md += fmt(newlow, "⚠️ 还在创新低", cols)
    open(OUT, "w", encoding="utf-8").write("\n".join(md))
    print(f"\n报告：{OUT}")


if __name__ == "__main__":
    main()
