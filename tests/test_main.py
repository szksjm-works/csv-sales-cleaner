"""main.py を実際のコマンドとして実行し、出力ファイルと終了コードを確認する。"""
import hashlib
import subprocess
import sys

import pandas as pd
import pytest

from conftest import ROOT

SAMPLES = ["sample_utf8.csv", "sample_utf8_bom.csv", "sample_cp932.csv"]


def run(*args):
    return subprocess.run([sys.executable, str(ROOT / "main.py"), *args],
                          capture_output=True, text=True, cwd=ROOT)


def only_run_dir(parent):
    dirs = [p for p in parent.iterdir() if p.is_dir()]
    assert len(dirs) == 1
    return dirs[0]


def read(path):
    return pd.read_csv(path, dtype=str, encoding="utf-8-sig", keep_default_na=False)


@pytest.mark.parametrize("name", SAMPLES)
def test_サンプルを処理し元ファイルを変更しない(tmp_path, name):
    src = ROOT / "data" / name
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    mtime = src.stat().st_mtime_ns
    proc = run("--input", str(src), "--output-dir", str(tmp_path))
    assert proc.returncode == 0, proc.stderr
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before
    assert src.stat().st_mtime_ns == mtime

    out = only_run_dir(tmp_path)
    for f in ["cleaned_sales.csv", "invalid_rows.csv", "processing_log.csv", "processing_summary.txt",
              "monthly_summary.csv", "monthly_category_summary.csv", "category_summary.csv",
              "charts/monthly_sales.png", "charts/category_sales.png", "charts/before_after.png"]:
        assert (out / f).is_file(), f


def test_メインサンプルの行数と金額の整合性(tmp_path):
    proc = run("--input", str(ROOT / "data" / "sample_utf8.csv"), "--output-dir", str(tmp_path))
    assert proc.returncode == 0, proc.stderr
    out = only_run_dir(tmp_path)
    cleaned, invalid = read(out / "cleaned_sales.csv"), read(out / "invalid_rows.csv")
    log = read(out / "processing_log.csv")
    duplicates = (log["区分"] == "重複除外").sum()
    # 入力41行 = 正常 + 重複除外 + 異常
    assert (len(cleaned), duplicates, len(invalid)) == (25, 2, 14)
    assert len(cleaned) + duplicates + len(invalid) == 41
    # 元行番号の重複・漏れがない
    lines = sorted(cleaned["元行番号"].astype(int).tolist() + invalid["元行番号"].astype(int).tolist()
                   + log.loc[log["区分"] == "重複除外", "元行番号"].astype(int).tolist())
    assert lines == list(range(2, 43))
    # 集計金額 = 整形済みCSVの合計
    total = cleaned["売上金額"].astype(int).sum()
    assert read(out / "monthly_summary.csv")["売上金額"].astype(int).sum() == total
    assert read(out / "category_summary.csv")["売上金額"].astype(int).sum() == total
    assert read(out / "monthly_category_summary.csv")["売上金額"].astype(int).sum() == total
    # 先頭ゼロが出力でも保たれている
    assert cleaned["商品コード"].str.startswith("00").all()
    summary = (out / "processing_summary.txt").read_text(encoding="utf-8")
    assert "処理結果          : 成功" in summary and "修正された行数: 16 行" in summary


def test_CP932の機種依存文字を変えない(tmp_path):
    run("--input", str(ROOT / "data" / "sample_cp932.csv"), "--output-dir", str(tmp_path))
    cleaned = read(only_run_dir(tmp_path) / "cleaned_sales.csv")
    names = cleaned["商品名"].tolist()
    assert "収納ケース Ⅱ型" in names and "仕切りトレー ①" in names
    assert "キッチンペーパー 4ロール" in names


def test_入力ファイルが無いと終了コード1(tmp_path):
    proc = run("--input", str(tmp_path / "nothing.csv"), "--output-dir", str(tmp_path / "out"))
    assert proc.returncode == 1
    assert "見つかりません" in proc.stderr and "対処方法" in proc.stderr
    assert not (tmp_path / "out").exists()   # 入力エラー時は出力フォルダを作らない


def test_必須カラム不足は終了コード1(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("取引ID,売上日\nT1,2026/06/03\n", encoding="utf-8")
    proc = run("--input", str(path), "--output-dir", str(tmp_path / "out"))
    assert proc.returncode == 1
    assert "必須カラムが不足" in proc.stderr


def test_過去の結果を上書きしない(tmp_path):
    src = str(ROOT / "data" / "sample_utf8_bom.csv")
    assert run("--input", src, "--output-dir", str(tmp_path)).returncode == 0
    assert run("--input", src, "--output-dir", str(tmp_path)).returncode == 0
    assert len([p for p in tmp_path.iterdir() if p.is_dir()]) == 2


def test_出力先フォルダを自動で作る(tmp_path):
    out = tmp_path / "a" / "b"
    assert run("--input", str(ROOT / "data" / "sample_utf8_bom.csv"), "--output-dir", str(out)).returncode == 0
    assert only_run_dir(out).is_dir()


def test_数式として実行されうる値を無害化する(tmp_path):
    path = tmp_path / "inj.csv"
    path.write_text("取引ID,売上日,商品コード,商品名,商品カテゴリ,数量,単価,売上金額\n"
                    "T1,2026/06/03,00101,=HYPERLINK(\"x\"),=1+1,1,150,150\n"
                    "T2,2026/06/03,00101,緑茶,飲料,-3,150,-450\n", encoding="utf-8")
    assert run("--input", str(path), "--output-dir", str(tmp_path / "out")).returncode == 0
    invalid = read(only_run_dir(tmp_path / "out") / "invalid_rows.csv")
    assert invalid.loc[0, "商品名"].startswith("'=")
    assert invalid.loc[0, "商品カテゴリ"] == "'=1+1"
    assert invalid.loc[1, "数量"] == "-3"   # 負の数値はそのまま
