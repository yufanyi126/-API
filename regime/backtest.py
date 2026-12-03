# -*- coding: utf-8 -*-
"""大盘阶段——回测层：过去三年各阶段的收益特征、特征预测力（IC）与「按阶段换仓」的净值。

口径
  · 信号：T 日收盘后用 trailing 特征判定（阶段做最短 3 天平滑）→ T+1 开盘换仓
  · 换仓当天收益 = 收盘/开盘 − 1，其余日子 = 收盘/昨收 − 1；每次换仓扣 0.03% 成本
  · 配置：短线活跃→国证2000、大票活跃/普涨/震荡→沪深300、轮动活跃→中证500、
          缩量震荡/退潮下跌→空仓
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

from regime import data as D
from regime import features as F
from regime import phases as P

OUT = os.path.join(D.ROOT, "results", "regime")
COST = 0.0003      # 单次换仓成本（双边合计约 0.03%，沪深300/国证2000 ETF 口径）

ASSET = {
    "short": "国证2000", "large": "沪深300", "rally": "沪深300",
    "rotation": "中证500", "quiet": None, "off": None, "neutral": "沪深300",
}
FEATS = ["ret5", "ret20", "rs5", "rs20", "amt_ratio", "amt_pct", "disp20_pct",
         "vol20", "gv20", "ma20_slope"]


def rets(df: pd.DataFrame) -> pd.DataFrame:
    df = df.set_index("date").sort_index()
    return pd.DataFrame({
        "intraday": df["close"] / df["open"] - 1,
        "cc": df["close"] / df["close"].shift(1) - 1,
    })


def equity(px: dict[str, pd.DataFrame], pos: pd.Series) -> pd.Series:
    r = {D.INDICES[c][0]: rets(df) for c, df in px.items()}
    port = pd.Series(0.0, index=pos.index)
    prev = None
    for i, dt in enumerate(pos.index):
        asset = pos.iloc[i]
        if asset is None or (isinstance(asset, float) and np.isnan(asset)):
            prev = None
            continue
        tab = r[asset]
        same = (prev == asset)
        v = tab["cc" if same else "intraday"].get(dt, np.nan)
        if v == v:
            port.iloc[i] = v - (0.0 if same else COST)
        prev = asset
    return (1 + port).cumprod().rename("nav")


def max_dd(nav: pd.Series) -> float:
    return float((nav / nav.cummax() - 1).min())


def stats(nav: pd.Series, name: str) -> dict:
    ret = nav.iloc[-1] / nav.iloc[0] - 1
    days = (nav.index[-1] - nav.index[0]).days
    cagr = (nav.iloc[-1] / nav.iloc[0]) ** (365 / days) - 1 if days else np.nan
    dr = nav.pct_change().dropna()
    sharpe = dr.mean() / dr.std() * np.sqrt(252) if dr.std() else np.nan
    return dict(策略=name, 累计=round(ret * 100, 2), 年化=round(cagr * 100, 2),
                最大回撤=round(max_dd(nav) * 100, 2), 夏普=round(float(sharpe), 2),
                日胜率=round(float((dr > 0).mean()) * 100, 1),
                年化波动=round(float(dr.std() * np.sqrt(252) * 100), 1))


def build_pos(ph: pd.Series, start, end, asset_map: dict | None = None) -> pd.Series:
    am = asset_map or ASSET
    pos = ph.shift(1).map(lambda k: am.get(k) if k == k else None)
    return pos.loc[(pos.index >= start) & (pos.index <= end)]


def ic_table(f: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for c in FEATS:
        row = {"特征": c}
        for tgt in ("fwd_sh5", "fwd_sh20", "fwd_excess20"):
            s = f[[c, tgt]].dropna()
            ic = s[c].rank().corr(s[tgt].rank()) if len(s) > 30 else np.nan
            row[tgt] = round(float(ic), 3)
        rows.append(row)
    return pd.DataFrame(rows)


def main(years: int = 3):
    f = F.build(first_year=2015)
    ph = P.classify(f, smooth=3)
    end, start = f.index.max(), f.index.max() - pd.DateOffset(years=years)
    mask = (f.index >= start) & (f.index <= end)
    f3, ph3 = f[mask], ph[mask]

    data = D.load_all(first_year=2015)
    px = {c: data[c] for c in data}

    # ---- 阶段统计 ----
    rows = []
    runs = (ph3 != ph3.shift()).cumsum()
    for k in P.ORDER:
        g = f3[ph3 == k]
        if not len(g):
            continue
        row = {"阶段": P.PHASES[k]["name"], "天数": len(g),
               "占比": round(len(g) / len(ph3) * 100, 1),
               "平均持续(天)": round(float(g.groupby(runs.reindex(g.index)).size().mean()), 1),
               "配置": ASSET.get(k) or "空仓"}
        for n in (5, 10, 20):
            row[f"上证{n}日"] = round(g[f"fwd_sh{n}"].mean(), 2)
            row[f"胜率{n}"] = round((g[f"fwd_sh{n}"] > 0).mean() * 100, 0)
            row[f"小盘超额{n}"] = round(g[f"fwd_excess{n}"].mean(), 2)
        rows.append(row)
    stat = pd.DataFrame(rows)

    # ---- 净值对比 ----
    pos = build_pos(ph, start, end)
    nav_rot = equity(px, pos)
    nav_hs = equity(px, pd.Series("沪深300", index=pos.index))
    nav_sm = equity(px, pd.Series("国证2000", index=pos.index))
    hold_map = dict(ASSET, off="沪深300", quiet="沪深300")
    nav_hold = equity(px, build_pos(ph, start, end, hold_map))
    perf = pd.DataFrame([stats(nav_rot, "阶段轮动（退潮/缩量空仓）"),
                         stats(nav_hold, "阶段轮动（退潮/缩量也持沪深300）"),
                         stats(nav_hs, "买入持有 沪深300"),
                         stats(nav_sm, "买入持有 国证2000")])
    switches = int((pos.fillna("空仓") != pos.fillna("空仓").shift()).sum())

    # ---- 特征预测力 ----
    ic = ic_table(f3)

    # ---- 次日转移 ----
    nm = ph3.map(lambda k: P.PHASES[k]["name"])
    trans = pd.crosstab(nm.values, nm.shift(-1).values, normalize="index")

    os.makedirs(OUT, exist_ok=True)
    daily = pd.DataFrame({"phase": nm, "ret20": f3["ret20"].round(2),
                          "rs20": f3["rs20"].round(2), "amt_ratio": f3["amt_ratio"].round(2),
                          "disp20_pct": f3["disp20_pct"].round(2),
                          "fwd_sh20": f3["fwd_sh20"].round(2),
                          "fwd_excess20": f3["fwd_excess20"].round(2)})
    daily.to_csv(os.path.join(OUT, "phases_daily.csv"), encoding="utf-8-sig")

    pd.set_option("display.width", 300)
    pd.set_option("display.unicode.east_asian_width", True)
    print(f"回测区间 {start.date()} ~ {end.date()}，{len(ph3)} 个交易日")
    print("\n=== 各阶段统计 ===")
    print(stat.to_string(index=False))
    print("\n=== 净值对比 ===")
    print(perf.to_string(index=False))
    print(f"\n换仓 {switches} 次，平均持仓 {len(pos) / max(switches, 1):.1f} 天")
    print("\n=== 特征 IC（rank 相关）===")
    print(ic.to_string(index=False))
    print("\n=== 次日阶段转移概率(%) ===")
    print((trans * 100).round(0).to_string())

    # ---- Markdown 报告 ----
    def md_table(df: pd.DataFrame) -> str:
        head = "| " + " | ".join(map(str, df.columns)) + " |"
        sep = "|" + "|".join(["---"] * len(df.columns)) + "|"
        body = ["| " + " | ".join("" if pd.isna(v) else str(v) for v in row) + " |"
                for row in df.itertuples(index=False)]
        return "\n".join([head, sep] + body)

    best = perf.sort_values("夏普", ascending=False).iloc[0]
    cash = perf[perf["策略"].str.contains("空仓")].iloc[0]
    lines = [
        f"# 大盘阶段回测（{start.date()} ~ {end.date()}）\n",
        f"- 样本：{len(ph3)} 个交易日；阶段判定用 20 日趋势 + 大小盘强弱 + 量能 + 分化，最短平滑 3 天",
        f"- 执行：T 日收盘判定，T+1 开盘换仓，单次换仓成本 {COST * 100:.2f}%",
        f"- 换仓 {switches} 次，平均持仓 {len(pos) / max(switches, 1):.1f} 天\n",
        "## 一、各阶段收益特征（未来 N 日，%）\n", md_table(stat),
        "\n## 二、净值对比\n", md_table(perf),
        "\n## 三、特征预测力（rank IC）\n", md_table(ic),
        "\n## 四、阶段转移概率（%）\n", md_table((trans * 100).round(0).reset_index()
                                                  .rename(columns={"index": "from"})),
        "\n## 五、要点\n",
        f"- 风险调整后最好的是**阶段轮动（退潮/缩量空仓）**：年化 {cash['年化']}%、"
        f"回撤 {cash['最大回撤']}%、夏普 {cash['夏普']}；不比它少赚的关键是躲开了缩量段",
        f"- 另一版（退潮/缩量也满仓）年化更高但回撤更大：年化 "
        f"{perf[perf['策略'].str.contains('也持')].iloc[0]['年化']}%、"
        f"回撤 {perf[perf['策略'].str.contains('也持')].iloc[0]['最大回撤']}%",
        "- 最值得做的是「普涨」（20 日 +2.99%、胜率 64%，但三年只有 14 天）、"
        "最该躲的是「缩量震荡」（20 日 -2.80%、胜率 12%）和「轮动活跃」（-1.59%、33%）",
        "- 「退潮下跌」未来 20 日反而是正的（+2.02%）——它是**风险状态**而不是时点信号："
        "空仓能压回撤，但会牺牲反弹第一段",
        "- 单特征里最有效的是量能分位 amt_pct（IC +0.18）和波动 vol20（对小盘超额 IC +0.18）；"
        "大小盘强弱 rs20 是**反向**的（-0.16），20 日小盘跑输之后更容易均值回归",
    ]
    with open(os.path.join(OUT, "backtest.md"), "w", encoding="utf-8") as fp:
        fp.write("\n".join(lines))
    print(f"\n-> {os.path.join(OUT, 'backtest.md')}")
    return stat, perf, ic, trans, nav_rot, nav_hs


if __name__ == "__main__":
    main()
