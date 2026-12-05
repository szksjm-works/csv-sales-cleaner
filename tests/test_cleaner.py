import pytest

from cleaner import clean_category, clean_date, clean_int, clean_text, limited_normalize


@pytest.mark.parametrize("raw, expected", [
    ("2026/06/03", "2026/06/03"),
    ("2026-06-03", "2026/06/03"),
    ("2026.6.3", "2026/06/03"),
    ("2026/7/2", "2026/07/02"),
    ("20260618", "2026/06/18"),
    ("2026年6月25日", "2026/06/25"),
    ("２０２６/０７/２１", "2026/07/21"),
    (" 2026/06/03 ", "2026/06/03"),
])
def test_日付をYYYY_MM_DDにそろえる(raw, expected):
    value, _notes, error = clean_date(raw)
    assert error is None
    assert value == expected


@pytest.mark.parametrize("raw, message", [
    ("2026/02/30", "存在しない日付"),
    ("2026/13/01", "存在しない日付"),
    ("06/15/2026", "形式を解釈できません"),
    ("2026/06-03", "形式を解釈できません"),   # 区切り文字の混在
    ("令和8年6月3日", "形式を解釈できません"),
])
def test_不正な日付は推測しない(raw, message):
    _value, _notes, error = clean_date(raw)
    assert message in error


@pytest.mark.parametrize("raw, expected", [
    ("1500", 1500),
    ("2,560", 2560),
    ("¥2480", 2480),
    ("￥3,000", 3000),
    ("3,980円", 3980),
    ("３９６０", 3960),
    ("\\1280", 1280),   # Shift_JIS の円記号
    (" 420 ", 420),
])
def test_金額を数値に変換する(raw, expected):
    value, _shown, _notes, error = clean_int(raw, currency=True)
    assert error is None
    assert value == expected


@pytest.mark.parametrize("raw, message", [
    ("未定", "数値に変換できません"),
    ("1.5", "小数"),
    ("12a", "数値に変換できません"),
])
def test_変換できない数値はエラーにする(raw, message):
    value, _shown, _notes, error = clean_int(raw, currency=True)
    assert value is None
    assert message in error


def test_数量の列では円記号を取り除かない():
    _value, _shown, _notes, error = clean_int("¥5", currency=False)
    assert error is not None


def test_全角英数と半角カナを統一する():
    assert limited_normalize("ＵＳＢ充電器　２０Ｗ") == "USB充電器 20W"
    assert limited_normalize("ｷｯﾁﾝﾍﾟｰﾊﾟｰ") == "キッチンペーパー"
    assert limited_normalize("ｶﾞﾗｽ") == "ガラス"   # 濁点の結合


def test_意味が変わりうる文字は変えない():
    # NFKC だと Ⅱ→II、①→1、㈱→(株) に変わるが、限定正規化では残す
    assert limited_normalize("収納ケース Ⅱ型 ①㈱") == "収納ケース Ⅱ型 ①㈱"


def test_前後の空白と連続空白():
    value, notes = clean_text("  ハンドソープ　 詰替用 ", collapse_spaces=True)
    assert value == "ハンドソープ 詰替用"
    assert "前後の空白除去" in notes


def test_先頭ゼロと大文字小文字を保持する():
    assert clean_text("00101")[0] == "00101"
    assert clean_text("０００１２")[0] == "00012"
    assert clean_text("abc-01")[0] == "abc-01"


@pytest.mark.parametrize("raw, expected", [
    ("衣類", "衣料品"), ("ドリンク", "飲料"), ("ｱﾊﾟﾚﾙ", "衣料品"), (" 家電 製品 ", "家電"), ("食品", "食品"),
])
def test_カテゴリを変換表で統一する(raw, expected):
    value, _notes, error = clean_category(raw)
    assert error is None
    assert value == expected


def test_未定義のカテゴリは推測しない():
    value, _notes, error = clean_category("雑貨品")
    assert "未定義" in error
