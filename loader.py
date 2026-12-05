"""入力ファイルの確認、文字コード判定、CSV読み込み。"""
from __future__ import annotations

import csv
import io
import os
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from cleaner import limited_normalize
from rules import REQUIRED_COLUMNS

UTF8_BOM = b"\xef\xbb\xbf"


class InputError(Exception):
    """入力ファイルに起因するエラー。message は原因、hint は対処方法。"""

    def __init__(self, message: str, hint: str) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint


@dataclass
class LoadResult:
    rows: pd.DataFrame            # 必須8列＋元行番号。値はすべて元の文字列のまま
    encoding: str                 # 判定した文字コード（表示用）
    malformed: list = field(default_factory=list)   # 列数が合わない行 [(行番号, [セル...])]
    extra_columns: list = field(default_factory=list)
    blank_lines: int = 0


def check_file(path: Path) -> None:
    """存在・種類・読み込み権限・空ファイルを確認する。"""
    if not path.exists():
        raise InputError(
            f"入力ファイルが見つかりません: {path}",
            "ファイル名とフォルダの場所を確認し、--input で正しいパスを指定してください。",
        )
    if not path.is_file():
        raise InputError(
            f"指定されたパスはファイルではありません: {path}",
            "CSVファイルそのものを指定してください（フォルダは指定できません）。",
        )
    if not os.access(path, os.R_OK):
        raise InputError(
            f"入力ファイルを読み込む権限がありません: {path}",
            "ファイルの読み取り権限を確認するか、読み取り可能な場所にコピーしてから指定してください。",
        )
    if path.stat().st_size == 0:
        raise InputError(
            f"入力ファイルが空です（0バイト）: {path}",
            "CSVの出力元で、データが正しく書き出されているか確認してください。",
        )


def _has_mixed_encoding(raw: bytes) -> bool:
    """UTF-8 で読める日本語行と読めない日本語行が混在していれば True。"""
    utf8_lines = other_lines = 0
    for line in raw.splitlines():
        if line.isascii():
            continue
        try:
            line.decode("utf-8")
            utf8_lines += 1
        except UnicodeDecodeError:
            other_lines += 1
    return utf8_lines > 0 and other_lines > 0


def decode_bytes(raw: bytes) -> tuple:
    """BOM → UTF-8 → CP932 の順に厳密にデコードを試し、(本文, 文字コード名) を返す。

    推定型の判定ライブラリは短いファイルで誤判定することがあるため、
    「エラーなく最後まで読めるか」で決定的に判定する。
    """
    # UTF-16 などは CP932 として「読めてしまう」ことがあるため、NULバイトの有無で先に除外する
    if b"\x00" in raw:
        raise InputError(
            "対応していない文字コードです（UTF-16 などのデータに含まれる NUL 文字があります）。",
            "UTF-8 または Shift_JIS（CP932）で保存し直してください。"
            "Excel の場合は「CSV UTF-8（コンマ区切り）」で保存できます。",
        )
    if raw.startswith(UTF8_BOM):
        try:
            return raw[len(UTF8_BOM):].decode("utf-8"), "UTF-8（BOM付き）"
        except UnicodeDecodeError as e:
            raise InputError(
                f"UTF-8（BOM付き）のファイルですが、{e.start}バイト目付近に UTF-8 として読めないデータがあります。"
                "1つのファイルに複数の文字コードが混在している可能性があります。",
                "出力元のシステムで文字コードを UTF-8 に統一して書き出し直してください。",
            ) from e
    try:
        return raw.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        pass
    if _has_mixed_encoding(raw):
        raise InputError(
            "UTF-8 の行と、それ以外の文字コードの行が混在しています。",
            "複数のCSVをつなげて作ったファイルの場合は、元のファイルごとに処理するか、"
            "文字コードを統一してから結合してください。",
        )
    try:
        return raw.decode("cp932"), "CP932（Shift_JIS）"
    except UnicodeDecodeError as e:
        raise InputError(
            f"文字コードを判定できませんでした（UTF-8・CP932 のどちらとしても {e.start}バイト目付近が読めません）。",
            "UTF-8 または Shift_JIS（CP932）で保存し直してから再実行してください。"
            "Excel の場合は「CSV UTF-8（コンマ区切り）」で保存できます。",
        ) from e


def load_csv(path: Path) -> LoadResult:
    check_file(path)
    try:
        raw = path.read_bytes()
    except PermissionError as e:
        raise InputError(
            f"入力ファイルを読み込む権限がありません: {path}",
            "ファイルの読み取り権限を確認してください。",
        ) from e
    text, encoding = decode_bytes(raw)

    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader)
    except StopIteration:
        raise InputError("ヘッダー行がありません。", "1行目に列名が入ったCSVを指定してください。")
    except csv.Error as e:
        raise InputError(f"CSVの形式を解釈できません: {e}", "区切り文字がカンマのCSVか確認してください。") from e

    # ヘッダー名は空白・全角半角の違いを吸収して照合する
    names = [limited_normalize(h).strip() for h in header]
    missing = [c for c in REQUIRED_COLUMNS if c not in names]
    if missing:
        raise InputError(
            f"必須カラムが不足しています: {'、'.join(missing)}（読み込んだ列: {'、'.join(names)}）",
            "1行目の列名が「" + "、".join(REQUIRED_COLUMNS) + "」になっているか確認してください。",
        )
    if len(set(names)) != len(names):
        dup = sorted({n for n in names if names.count(n) > 1})
        raise InputError(f"同じ名前の列が複数あります: {'、'.join(dup)}", "列名が重複しないように修正してください。")
    index = {name: i for i, name in enumerate(names)}
    extra = [n for n in names if n not in REQUIRED_COLUMNS]

    records, malformed, blank = [], [], 0
    line_start = reader.line_num + 1
    try:
        for cells in reader:
            line_no = line_start
            line_start = reader.line_num + 1
            if not cells or all(c.strip() == "" for c in cells):
                blank += 1
                continue
            if len(cells) != len(names):
                malformed.append((line_no, cells))
                continue
            rec = {c: cells[index[c]] for c in REQUIRED_COLUMNS}
            rec["元行番号"] = line_no
            records.append(rec)
    except csv.Error as e:
        raise InputError(
            f"{reader.line_num}行目付近のCSV形式を解釈できません: {e}",
            "引用符（\"）の閉じ忘れがないか確認してください。",
        ) from e

    if not records and not malformed:
        raise InputError("データ行がありません（ヘッダー行のみ）。", "売上データが含まれるCSVを指定してください。")

    df = pd.DataFrame(records, columns=[*REQUIRED_COLUMNS, "元行番号"], dtype=object)
    return LoadResult(df, encoding, malformed, extra, blank)
