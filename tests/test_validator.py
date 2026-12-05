import pytest

from cleaner import clean_rows
from loader import load_csv
from validator import IntegrityError, validate, verify_row_counts


def run_validate(write_csv, rows):
    return validate(clean_rows(load_csv(write_csv(rows)).rows))


def test_正規化後の重複を1行だけ残す(write_csv):
    result = run_validate(write_csv, [
        "T0001,2026/06/03,00101,有機緑茶,飲料,10,150,1500",
        "T0001,2026/06/03,00101,有機緑茶,飲料,10,150,1500",     # 完全重複
        "T0001,2026-06-03,00101,有機緑茶 ,ドリンク,10,150,\"1,500\"",  # 正規化後に重複
    ])
    assert len(result.valid) == 1
    assert result.valid.iloc[0]["元行番号"] == 2
    assert sorted(result.duplicates["元行番号"]) == [3, 4]
    assert set(result.duplicates["_dup_of"]) == {2}


def test_取引IDの競合は両方を隔離する(write_csv):
    result = run_validate(write_csv, [
        "T0013,2026/08/16,00215,はちみつ,食品,1,1280,1280",
        "T0013,2026/08/16,00215,はちみつ,食品,3,1280,3840",
        "T0014,2026/08/16,00215,はちみつ,食品,1,1280,1280",
    ])
    assert result.valid["取引ID"].tolist() == ["T0014"]
    assert len(result.invalid) == 2
    assert all("取引IDの競合" in r[-1] for r in result.invalid["_reasons"])


@pytest.mark.parametrize("row, reason", [
    ("T1,,00101,緑茶,飲料,1,150,150", "必須項目の欠損（売上日）"),
    (",2026/06/03,00101,緑茶,飲料,1,150,150", "必須項目の欠損（取引ID）"),
    ("T1,2026/06/03,00101,緑茶,飲料,,150,150", "必須項目の欠損（数量）"),
    ("T1,2026/02/30,00101,緑茶,飲料,1,150,150", "存在しない日付"),
    ("T1,2026/06/03,00101,緑茶,飲料,1,150,未定", "数値に変換できません"),
    ("T1,2026/06/03,00101,緑茶,飲料,-3,150,-450", "数量が許容範囲外"),
    ("T1,2026/06/03,00101,緑茶,飲料,0,150,0", "数量が許容範囲外"),
    ("T1,2026/06/03,00101,緑茶,飲料,1000,150,150000", "数量が許容範囲外"),
    ("T1,2026/06/03,00101,緑茶,飲料,3,890,2760", "計算不一致"),
    ("T1,2026/06/03,00101,緑茶,雑貨品,1,150,150", "未定義のカテゴリ"),
])
def test_異常行を理由付きで隔離する(write_csv, row, reason):
    result = run_validate(write_csv, [row])
    assert result.valid.empty
    reasons = " / ".join(result.invalid.iloc[0]["_reasons"])
    assert reason in reasons


def test_正常行は隔離しない(write_csv):
    result = run_validate(write_csv, ["T1,2026/06/03,00101,緑茶,飲料,3,890,2670"])
    assert len(result.valid) == 1 and result.invalid.empty


def test_行数の整合性チェック():
    verify_row_counts(10, 7, 1, 2)
    with pytest.raises(IntegrityError):
        verify_row_counts(10, 7, 1, 1)
