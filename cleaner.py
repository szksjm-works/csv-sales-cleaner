"""カラムごとの正規化・型変換。

方針:
- 文字列の列には「限定正規化」だけを使う。全角英数記号→半角、半角カナ→全角のみを行い、
  ①・Ⅱ・㈱ のように NFKC で意味が変わりうる文字はそのまま残す。
- 日付・数値の列は NFKC で正規化してから解釈する（数字・記号として読むことが目的のため）。
- 解釈できない値は推測で補完しない。エラー理由を付けて返し、異常行として隔離させる。
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from typing import Optional

import pandas as pd

from rules import CATEGORY_MAP, CURRENCY_COLUMNS, INT_COLUMNS, REQUIRED_COLUMNS, TEXT_COLUMNS

# 全角空白・全角英数記号（U+FF01〜FF5E）・半角カナ（U+FF61〜FF9F）の連続
_WIDE_OR_HALF_KANA = re.compile(r"[　！-～｡-ﾟ]+")
_SPACES = re.compile(r"\s+")

_DATE_PATTERNS = [
    re.compile(r"^(\d{4})([/\-.])(\d{1,2})\2(\d{1,2})$"),   # 2026/6/3, 2026-06-03, 2026.06.03
    re.compile(r"^(\d{4})()(\d{2})(\d{2})$"),               # 20260603
    re.compile(r"^(\d{4})年()(\d{1,2})月(\d{1,2})日$"),      # 2026年6月3日
]
_CURRENCY = re.compile(r"[¥\\円]")   # 「\」は Shift_JIS 環境での円記号


def limited_normalize(value: str) -> str:
    """全角英数記号・全角空白・半角カナだけを NFKC で変換する。"""
    return _WIDE_OR_HALF_KANA.sub(lambda m: unicodedata.normalize("NFKC", m.group()), value)


def clean_text(value: str, collapse_spaces: bool = False) -> tuple:
    """文字列の列。戻り値: (整形後, 適用した処理のリスト)"""
    notes = []
    s = limited_normalize(value)
    if s != value:
        notes.append("全角・半角の統一")
    stripped = s.strip()
    if stripped != s:
        notes.append("前後の空白除去")
    s = stripped
    if collapse_spaces:
        collapsed = _SPACES.sub(" ", s)
        if collapsed != s:
            notes.append("連続する空白を1つに")
        s = collapsed
    return s, notes


def clean_date(value: str) -> tuple:
    """日付を YYYY/MM/DD にそろえる。戻り値: (整形後, 処理, エラー理由 or None)"""
    s = unicodedata.normalize("NFKC", value).strip()
    if s == "":
        return "", [], None
    for pattern in _DATE_PATTERNS:
        m = pattern.match(s)
        if not m:
            continue
        y, mo, d = int(m.group(1)), int(m.group(3)), int(m.group(4))
        try:
            dt.date(y, mo, d)
        except ValueError:
            return s, [], f"存在しない日付（{value}）"
        result = f"{y:04d}/{mo:02d}/{d:02d}"
        return result, (["日付形式をYYYY/MM/DDに統一"] if result != value else []), None
    return s, [], f"日付の形式を解釈できません（{value}）"


def clean_int(value: str, currency: bool) -> tuple:
    """整数に変換する。戻り値: (int or None, 比較用文字列, 処理, エラー理由 or None)"""
    notes = []
    s = unicodedata.normalize("NFKC", value)
    if s != value:
        notes.append("全角・半角の統一")
    if s.strip() != s:
        notes.append("前後の空白除去")
    s = s.strip()
    if s == "":
        return None, "", [], None
    if currency:
        removed = _CURRENCY.sub("", s)
        if removed != s:
            notes.append("通貨記号の除去")
        s = removed
    if "," in s:
        notes.append("桁区切りカンマの除去")
        s = s.replace(",", "")
    s = s.strip()
    if re.fullmatch(r"-?\d+", s):
        return int(s), str(int(s)), notes, None
    if re.fullmatch(r"-?\d+\.\d+", s):
        return None, s, notes, f"小数は扱えません（{value}）"
    return None, s, notes, f"数値に変換できません（{value}）"


def clean_category(value: str) -> tuple:
    """変換表に従ってカテゴリ名をそろえる。戻り値: (整形後, 処理, エラー理由 or None)"""
    key = _SPACES.sub("", limited_normalize(value))
    if key == "":
        return "", [], None
    if key not in CATEGORY_MAP:
        return key, [], f"未定義のカテゴリ（{value}）"
    result = CATEGORY_MAP[key]
    return result, (["カテゴリ名を変換表で統一"] if result != value else []), None


def clean_rows(raw: pd.DataFrame) -> pd.DataFrame:
    """全行を整形する。

    返す DataFrame の列:
      必須8列（整形後の値。数値列は int か None）、元行番号、
      _errors: {列名: エラー理由}、_changes: [(列名, 修正前, 修正後, 処理内容)]、
      _key: 重複判定に使う整形後の値のタプル
    """
    out = []
    for rec in raw.to_dict("records"):
        row: dict = {"元行番号": rec["元行番号"]}
        errors: dict = {}
        changes: list = []
        key: list = []
        for col in REQUIRED_COLUMNS:
            before = rec[col]
            err: Optional[str] = None
            if col in TEXT_COLUMNS:
                after, notes = clean_text(before, collapse_spaces=(col == "商品名"))
                value, shown = after, after
            elif col == "売上日":
                after, notes, err = clean_date(before)
                value, shown = after, after
            elif col == "商品カテゴリ":
                after, notes, err = clean_category(before)
                value, shown = after, after
            elif col in INT_COLUMNS:
                value, shown, notes, err = clean_int(before, currency=col in CURRENCY_COLUMNS)
            else:  # pragma: no cover - 列定義の追加漏れ
                raise ValueError(col)
            row[col] = value
            key.append(shown)
            if err:
                errors[col] = err
            elif shown != before:
                changes.append((col, before, shown, "・".join(notes) or "表記の統一"))
        row["_errors"] = errors
        row["_changes"] = changes
        row["_key"] = tuple(key)
        out.append(row)
    # dtype=object: 数値列に None が混ざっても float に変換させず、int と None のまま保つ
    return pd.DataFrame(out, columns=[*REQUIRED_COLUMNS, "元行番号", "_errors", "_changes", "_key"], dtype=object)
