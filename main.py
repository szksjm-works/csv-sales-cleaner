"""売上CSVのクリーニング・集計ツール。

使い方:
    python3 main.py                         # 標準サンプル data/sample_utf8.csv を処理
    python3 main.py --input data/custom.csv # 任意のCSVを処理
    python3 main.py --output-dir 結果フォルダ  # 出力先の親フォルダを変える

終了コード: 0=成功 / 1=入力エラー / 2=整合性検証エラー / 3=予期しないエラー
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = BASE_DIR / "data" / "sample_utf8.csv"
DEFAULT_OUTPUT = BASE_DIR / "output"

EXIT_OK, EXIT_INPUT, EXIT_INTEGRITY, EXIT_UNEXPECTED = 0, 1, 2, 3


def shown(path: Path) -> str:
    """画面やサマリーには、実行場所からの相対パスで表示する（利用者の環境のフルパスを残さない）。"""
    try:
        return str(path.resolve().relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_run_dir(parent: Path, input_path: Path, now: datetime) -> Path:
    """実行ごとに新しいフォルダを作る。同名があれば番号を付け、過去の結果を上書きしない。"""
    base = f"{now:%Y%m%d_%H%M%S}_{input_path.stem}"
    candidate, n = parent / base, 2
    while candidate.exists():
        candidate, n = parent / f"{base}_{n}", n + 1
    candidate.mkdir(parents=True)
    return candidate


def run(input_path: Path, output_parent: Path) -> int:
    # 重いライブラリは引数解析の後に読み込む（--help を速く返すため）
    from aggregator import aggregate, verify_totals
    from cleaner import clean_rows
    from loader import InputError, load_csv
    from rules import REQUIRED_COLUMNS
    from reporter import (cleaned_frame, invalid_frame, log_frame, write_charts, write_csv,
                          write_summary)
    from validator import IntegrityError, reason_group, validate, verify_row_counts

    started = datetime.now()
    t0 = time.perf_counter()
    summary: dict = {"status": "処理中", "started_at": f"{started:%Y-%m-%d %H:%M:%S}", "input": shown(input_path)}
    out_dir = None

    def finish(status: str, code: int) -> int:
        summary["status"] = status
        summary["elapsed"] = f"{time.perf_counter() - t0:.2f} 秒"
        if out_dir is not None:
            write_summary(out_dir / "processing_summary.txt", summary)
        return code

    try:
        input_hash = sha256(input_path) if input_path.is_file() else None
        loaded = load_csv(input_path)
        summary["encoding"] = loaded.encoding
        out_dir = make_run_dir(output_parent, input_path, started)

        cleaned = clean_rows(loaded.rows)
        result = validate(cleaned)
        invalid_out = invalid_frame(result.invalid, loaded.rows, loaded.malformed)

        input_rows = len(loaded.rows) + len(loaded.malformed)
        counts = {"input": input_rows, "valid": len(result.valid), "dup": len(result.duplicates),
                  "invalid": len(invalid_out)}
        summary.update(input_rows=input_rows, valid_rows=counts["valid"], duplicate_rows=counts["dup"],
                       invalid_rows=counts["invalid"], blank_lines=loaded.blank_lines,
                       extra_columns=loaded.extra_columns, row_check="未実施")
        verify_row_counts(input_rows, counts["valid"], counts["dup"], counts["invalid"])
        summary["row_check"] = counts["check"] = "一致"

        changes = [c for lst in result.valid["_changes"] for c in lst]
        summary["changed_rows"] = int((result.valid["_changes"].map(len) > 0).sum())
        summary["changed_cells"] = len(changes)
        by_col = Counter(c[0] for c in changes)
        summary["changes_by_column"] = {c: by_col[c] for c in REQUIRED_COLUMNS if by_col[c]}
        reasons = Counter()
        for text in invalid_out["異常理由"]:
            reasons.update({reason_group(r) for r in text.split(" / ")})
        summary["invalid_reasons"] = dict(reasons.most_common())

        # ---- 出力 ----
        cleaned_path = out_dir / "cleaned_sales.csv"
        write_csv(cleaned_frame(result.valid), cleaned_path)
        write_csv(invalid_out, out_dir / "invalid_rows.csv")
        write_csv(log_frame(result.valid, result.duplicates, invalid_out), out_dir / "processing_log.csv")

        agg = aggregate(result.valid)
        write_csv(agg.monthly, out_dir / "monthly_summary.csv")
        write_csv(agg.monthly_category, out_dir / "monthly_category_summary.csv")
        write_csv(agg.category, out_dir / "category_summary.csv")
        summary["total"] = agg.total
        summary["amount_check"] = "未実施"
        verify_totals(agg, cleaned_path)
        summary["amount_check"] = "一致（集計表4種と整形済みCSVの合計）"

        summary["warnings"] = write_charts(out_dir, agg, loaded.rows, result.valid, invalid_out,
                                           result.duplicates, counts, input_path.name)

        if input_hash is not None and sha256(input_path) != input_hash:
            raise IntegrityError("入力ファイルが処理中に変更されました。")

        summary["outputs"] = sorted(str(p.relative_to(out_dir)) for p in out_dir.rglob("*") if p.is_file())
        summary["outputs"].append("processing_summary.txt")
        code = finish("成功", EXIT_OK)
        print_result(summary, out_dir)
        return code

    except InputError as e:
        summary.update(error=e.message, hint=e.hint)
        print(f"エラー: {e.message}\n対処方法: {e.hint}", file=sys.stderr)
        return finish("失敗（入力エラー）", EXIT_INPUT)
    except IntegrityError as e:
        summary.update(error=str(e), hint="出力ファイルは信頼できません。入力ファイルと処理サマリーを添えて開発者に連絡してください。")
        print(f"エラー: 整合性の検証に失敗しました。{e}", file=sys.stderr)
        return finish("失敗（整合性エラー）", EXIT_INTEGRITY)
    except Exception as e:  # noqa: BLE001 - 予期しないエラーも必ずサマリーに残す
        summary.update(error=f"{type(e).__name__}: {e}", hint="入力ファイルと処理サマリーを添えて開発者に連絡してください。")
        print(f"エラー: 予期しないエラーが発生しました（{type(e).__name__}: {e}）", file=sys.stderr)
        return finish("失敗（予期しないエラー）", EXIT_UNEXPECTED)


def print_result(s: dict, out_dir: Path) -> None:
    print(f"処理が完了しました: {s['input']}")
    print(f"  文字コード   : {s['encoding']}")
    print(f"  入力行数     : {s['input_rows']:,} 行")
    print(f"  正常出力     : {s['valid_rows']:,} 行（うち修正あり {s['changed_rows']:,} 行／{s['changed_cells']:,} 箇所）")
    print(f"  重複除外     : {s['duplicate_rows']:,} 行")
    print(f"  異常（隔離） : {s['invalid_rows']:,} 行")
    print(f"  総売上金額   : {s['total']:,} 円")
    print(f"  整合性チェック: 行数 {s['row_check']} ／ 金額 {s['amount_check']}")
    for w in s.get("warnings", []):
        print(f"  [警告] {w}")
    if s["invalid_rows"]:
        print("  異常行は invalid_rows.csv に理由付きで出力しています。元データを確認してください。")
    print(f"出力先: {shown(out_dir)}")


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description="売上CSVの表記ゆれ・重複・異常値を整理し、月別・カテゴリ別に集計します。")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT,
                        help=f"処理するCSVファイル（省略時: {DEFAULT_INPUT.relative_to(BASE_DIR)}）")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT,
                        help="結果を保存する親フォルダ（省略時: output）。この中に実行ごとのフォルダを作ります")
    args = parser.parse_args(argv)
    return run(args.input, args.output_dir)


if __name__ == "__main__":
    sys.exit(main())
