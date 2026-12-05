"""正常行の集計と、合計金額の整合性検証。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from rules import CATEGORY_ORDER
from validator import IntegrityError


@dataclass
class Aggregation:
    monthly: pd.DataFrame            # 年月, 売上金額, 取引件数
    monthly_category: pd.DataFrame   # 年月, 商品カテゴリ, 売上金額, 販売数量, 取引件数
    category: pd.DataFrame           # 商品カテゴリ, 売上金額, 販売数量, 取引件数, 構成比(%)
    total: int


def _month_range(months: pd.Series) -> list:
    """最初の月から最後の月までを、売上の無い月も含めて並べる（推移が途切れて見えないように）。"""
    if months.empty:
        return []
    periods = pd.period_range(months.min().replace("/", "-"), months.max().replace("/", "-"), freq="M")
    return [p.strftime("%Y/%m") for p in periods]


def aggregate(valid: pd.DataFrame) -> Aggregation:
    df = pd.DataFrame({
        "年月": valid["売上日"].str[:7],
        "商品カテゴリ": valid["商品カテゴリ"],
        "数量": valid["数量"].astype("int64"),
        "売上金額": valid["売上金額"].astype("int64"),
    })
    months = _month_range(df["年月"])

    monthly = (
        df.groupby("年月").agg(売上金額=("売上金額", "sum"), 取引件数=("売上金額", "size"))
        .reindex(months, fill_value=0).rename_axis("年月").reset_index()
    )

    categories = [c for c in CATEGORY_ORDER if c in set(df["商品カテゴリ"])]
    grid = pd.MultiIndex.from_product([months, categories], names=["年月", "商品カテゴリ"])
    monthly_category = (
        df.groupby(["年月", "商品カテゴリ"])
        .agg(売上金額=("売上金額", "sum"), 販売数量=("数量", "sum"), 取引件数=("売上金額", "size"))
        .reindex(grid, fill_value=0).reset_index()
    )

    category = (
        df.groupby("商品カテゴリ")
        .agg(売上金額=("売上金額", "sum"), 販売数量=("数量", "sum"), 取引件数=("売上金額", "size"))
        .reindex(categories).reset_index()
    )
    total = int(df["売上金額"].sum())
    category["構成比(%)"] = (category["売上金額"] / total * 100).round(1) if total else 0.0

    return Aggregation(monthly, monthly_category, category, total)


def verify_totals(agg: Aggregation, cleaned_csv: Path) -> int:
    """集計表の合計と、書き出した整形済みCSVを読み直した合計が一致するか確認する。"""
    saved = pd.read_csv(cleaned_csv, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    file_total = int(saved["売上金額"].astype("int64").sum()) if len(saved) else 0
    sums = {
        "総売上金額": agg.total,
        "月別集計の合計": int(agg.monthly["売上金額"].sum()),
        "月別×カテゴリ別集計の合計": int(agg.monthly_category["売上金額"].sum()),
        "カテゴリ別集計の合計": int(agg.category["売上金額"].sum()),
        "整形済みCSVの合計": file_total,
    }
    if len(set(sums.values())) != 1:
        detail = "、".join(f"{k} {v:,}円" for k, v in sums.items())
        raise IntegrityError(f"集計金額が一致しません（{detail}）")
    return file_total
