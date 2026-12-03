# -*- coding: utf-8 -*-
"""开源日报「买点分」桥接层（隔离模块）。

本包与 THS_API 原有的结构/箱体规则完全隔离：
  · 不复用、不修改 backtest_structure_sh / low_screen / box_screen 的任何规则逻辑
  · 只借用它们读缓存 K 线的能力，以及复用 `开源日报/程序/buy_score.py` 的原始打分实现
  · 目录独立（kaiyuan/），输出独立（results/kaiyuan/）

原则：**不重写规则**。买点分直接调用原仓库的 buy_score(x, day)，
我们只负责把本地缓存的数据拼成它要的 x，并如实标注近似的地方（换手率）。
"""
