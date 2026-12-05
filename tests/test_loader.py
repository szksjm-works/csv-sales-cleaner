import os

import pytest

from loader import InputError, load_csv

ROW = "T0001,2026/06/03,00101,有機緑茶 500ml,飲料,10,150,1500"


@pytest.mark.parametrize("encoding, label", [
    ("utf-8", "UTF-8"),
    ("utf-8-sig", "UTF-8（BOM付き）"),
    ("cp932", "CP932（Shift_JIS）"),
])
def test_文字コード別に読み込める(write_csv, encoding, label):
    path = write_csv([ROW, "T0002,2026/06/04,00230,ｷｯﾁﾝﾍﾟｰﾊﾟｰ,日用品,1,380,380"], encoding=encoding)
    result = load_csv(path)
    assert result.encoding == label
    assert result.rows.loc[0, "商品名"] == "有機緑茶 500ml"
    assert result.rows.loc[1, "商品名"] == "ｷｯﾁﾝﾍﾟｰﾊﾟｰ"   # 読み込み時点では元の値のまま
    # BOM がヘッダー名に混入していないこと
    assert list(result.rows.columns)[0] == "取引ID"


def test_元の行番号を保持する(write_csv):
    path = write_csv([ROW, "", "T0002,2026/06/04,00101,有機緑茶 500ml,飲料,1,150,150"])
    result = load_csv(path)
    assert result.rows["元行番号"].tolist() == [2, 4]
    assert result.blank_lines == 1


def test_先頭ゼロを読み込みで失わない(write_csv):
    result = load_csv(write_csv(["00012,2026/06/03,00101,有機緑茶,飲料,1,150,150"]))
    assert result.rows.loc[0, "取引ID"] == "00012"
    assert result.rows.loc[0, "商品コード"] == "00101"


def test_必須カラム不足を検出する(write_csv):
    path = write_csv([], header="取引ID,売上日,商品名,数量,単価,売上金額")
    with pytest.raises(InputError) as e:
        load_csv(path)
    assert "商品コード" in e.value.message and "商品カテゴリ" in e.value.message
    assert e.value.hint


def test_ヘッダーの空白や全角は吸収する(write_csv):
    header = " 取引ＩＤ ,売上日,商品コード,商品名,商品カテゴリ,数量,単価,売上金額"
    result = load_csv(write_csv([ROW], header=header))
    assert result.rows.loc[0, "取引ID"] == "T0001"


def test_ファイルが存在しない(tmp_path):
    with pytest.raises(InputError) as e:
        load_csv(tmp_path / "nothing.csv")
    assert "見つかりません" in e.value.message


def test_フォルダを指定した場合(tmp_path):
    with pytest.raises(InputError) as e:
        load_csv(tmp_path)
    assert "ファイルではありません" in e.value.message


def test_空ファイル(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_bytes(b"")
    with pytest.raises(InputError) as e:
        load_csv(path)
    assert "空" in e.value.message


@pytest.mark.skipif(os.geteuid() == 0, reason="root では権限エラーを再現できない")
def test_読み込み権限がない(write_csv):
    path = write_csv([ROW])
    path.chmod(0o000)
    try:
        with pytest.raises(InputError) as e:
            load_csv(path)
        assert "権限" in e.value.message
    finally:
        path.chmod(0o644)


def test_文字コードの混在を検出して停止する(tmp_path):
    path = tmp_path / "mixed.csv"
    header = "取引ID,売上日,商品コード,商品名,商品カテゴリ,数量,単価,売上金額\r\n"
    path.write_bytes(
        header.encode("utf-8")
        + "T0001,2026/06/03,00101,有機緑茶,飲料,1,150,150\r\n".encode("utf-8")
        + "T0002,2026/06/04,00101,有機緑茶,飲料,1,150,150\r\n".encode("cp932")
    )
    with pytest.raises(InputError) as e:
        load_csv(path)
    assert "混在" in e.value.message


def test_判定できない文字コード(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_bytes("取引ID,売上日\r\n".encode("utf-16"))
    with pytest.raises(InputError) as e:
        load_csv(path)
    assert "文字コード" in e.value.message


def test_列数が合わない行を分ける(write_csv):
    result = load_csv(write_csv([ROW, "T0002,2026/06/04,00101,有機緑茶,飲料,1,150"]))
    assert len(result.rows) == 1
    assert result.malformed[0][0] == 3
