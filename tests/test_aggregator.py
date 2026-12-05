import pandas as pd
import pytest

from aggregator import aggregate, verify_totals
from cleaner import clean_rows
from loader import load_csv
from reporter import cleaned_frame, write_csv as save_csv
from validator import IntegrityError, validate

ROWS = [
    "T1,2026/06/03,00101,緑茶,飲料,10,150,1500",
    "T2,2026/06/20,00215,はちみつ,食品,2,1280,2560",
    "T3,2026/08/01,00412,充電器,家電,1,2480,2480",   # 7月は売上なし
    "T4,2026/08/15,00101,緑茶,飲料,4,150,600",
]


def build(write_csv):
    result = validate(clean_rows(load_csv(write_csv(ROWS)).rows))
    return result.valid, aggregate(result.valid)


def test_月別と売上の無い月(write_csv):
    _valid, agg = build(write_csv)
    assert agg.monthly["年月"].tolist() == ["2026/06", "2026/07", "2026/08"]
    assert agg.monthly["売上金額"].tolist() == [4060, 0, 3080]
    assert agg.total == 7140


def test_カテゴリ別の数量と件数(write_csv):
    _valid, agg = build(write_csv)
    cat = agg.category.set_index("商品カテゴリ")
    assert cat.loc["飲料", "販売数量"] == 14
    assert cat.loc["飲料", "取引件数"] == 2
    assert cat.loc["飲料", "売上金額"] == 2100
    assert cat["構成比(%)"].sum() == pytest.approx(100, abs=0.2)


def test_月別カテゴリ別の合計(write_csv):
    _valid, agg = build(write_csv)
    mc = agg.monthly_category
    assert mc["売上金額"].sum() == agg.total
    row = mc[(mc["年月"] == "2026/08") & (mc["商品カテゴリ"] == "家電")]
    assert row["売上金額"].item() == 2480


def test_集計金額と整形済みCSVの合計が一致する(write_csv, tmp_path):
    valid, agg = build(write_csv)
    path = tmp_path / "cleaned.csv"
    save_csv(cleaned_frame(valid), path)
    assert verify_totals(agg, path) == 7140


def test_金額が一致しなければエラー(write_csv, tmp_path):
    valid, agg = build(write_csv)
    path = tmp_path / "cleaned.csv"
    frame = cleaned_frame(valid)
    frame.loc[0, "売上金額"] = 9999   # 書き出したファイルが食い違う状態を作る
    save_csv(frame, path)
    with pytest.raises(IntegrityError):
        verify_totals(agg, path)


def test_正常行が0件でも集計できる():
    empty = pd.DataFrame(columns=["売上日", "商品カテゴリ", "数量", "売上金額"], dtype=object)
    agg = aggregate(empty)
    assert agg.total == 0 and agg.monthly.empty
