"""品質チェック・重複除外・取引ID競合の検出、行数の整合性検証。"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from rules import INT_COLUMNS, RANGES, REQUIRED_COLUMNS


# 異常理由の文言 → サマリーで数える区分
REASON_GROUPS = [
    ("必須項目の欠損", "必須項目の欠損"),
    ("日付", "不正な日付"),
    ("数値に変換できません", "不正な数値"),
    ("小数", "不正な数値"),
    ("許容範囲外", "許容範囲外の数量・金額"),
    ("計算不一致", "売上金額の計算不一致"),
    ("未定義のカテゴリ", "未定義のカテゴリ"),
    ("取引IDの競合", "取引IDの競合"),
    ("列数が不一致", "列数の不一致"),
]


def reason_group(reason: str) -> str:
    for keyword, group in REASON_GROUPS:
        if keyword in reason:
            return group
    return "その他"


class IntegrityError(Exception):
    """件数・金額の整合性が取れないときのエラー（プログラムの不具合を疑う状態）。"""


@dataclass
class ValidationResult:
    valid: pd.DataFrame        # 正常行
    invalid: pd.DataFrame      # 異常行（_reasons 列に理由のリスト）
    duplicates: pd.DataFrame   # 重複として除外した行（_dup_of 列に残した行の元行番号）


def _is_missing(row: pd.Series, col: str) -> bool:
    # 変換エラーがある列は「欠損」ではなく変換エラーとして扱う
    if col in row["_errors"]:
        return False
    value = row[col]
    return value is None or value == ""


def check_row(row: pd.Series) -> list:
    """1行分の品質チェック。異常理由のリストを返す（空なら正常）。"""
    reasons = []
    missing = [c for c in REQUIRED_COLUMNS if _is_missing(row, c)]
    if missing:
        reasons.append(f"必須項目の欠損（{'、'.join(missing)}）")
    for col in REQUIRED_COLUMNS:
        if col in row["_errors"]:
            reasons.append(f"{col}：{row['_errors'][col]}")
    for col in INT_COLUMNS:
        value = row[col]
        low, high = RANGES[col]
        if isinstance(value, int) and not (low <= value <= high):
            reasons.append(f"{col}が許容範囲外（{value:,}、許容 {low:,}〜{high:,}）")
    q, p, a = row["数量"], row["単価"], row["売上金額"]
    if all(isinstance(v, int) for v in (q, p, a)) and q * p != a:
        reasons.append(f"売上金額の計算不一致（数量×単価＝{q * p:,}、売上金額＝{a:,}）")
    return reasons


def validate(cleaned: pd.DataFrame) -> ValidationResult:
    df = cleaned.copy()
    df["_reasons"] = df.apply(check_row, axis=1)

    # 正規化後に全項目が一致する行は、最初の1行だけ残す
    first_seen: dict = {}
    dup_of = []
    for key, line_no in zip(df["_key"], df["元行番号"]):
        if key in first_seen:
            dup_of.append(first_seen[key])
        else:
            first_seen[key] = line_no
            dup_of.append(None)
    df["_dup_of"] = dup_of
    duplicates = df[df["_dup_of"].notna()].copy()
    rest = df[df["_dup_of"].isna()].copy()

    # 同じ取引IDで内容が異なる行は、どちらが正しいか判断できないためすべて隔離する
    ids = rest["取引ID"]
    counts = ids[ids != ""].value_counts()
    conflict_ids = set(counts[counts > 1].index)
    for idx in rest.index[rest["取引ID"].isin(conflict_ids)]:
        same = rest.loc[rest["取引ID"] == rest.at[idx, "取引ID"], "元行番号"].tolist()
        others = "、".join(str(n) for n in same)
        rest.at[idx, "_reasons"] = [*rest.at[idx, "_reasons"], f"取引IDの競合（同じIDで内容が異なる行：元行番号 {others}）"]

    has_reason = rest["_reasons"].map(bool)
    return ValidationResult(valid=rest[~has_reason].copy(), invalid=rest[has_reason].copy(), duplicates=duplicates)


def verify_row_counts(input_rows: int, valid: int, duplicates: int, invalid: int) -> None:
    """入力行数 = 正常 + 重複除外 + 異常 を確認する。"""
    if input_rows != valid + duplicates + invalid:
        raise IntegrityError(
            f"行数が一致しません（入力 {input_rows} 行 ≠ 正常 {valid} + 重複除外 {duplicates} + 異常 {invalid}）"
        )
