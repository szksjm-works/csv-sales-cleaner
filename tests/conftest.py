import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

HEADER = "取引ID,売上日,商品コード,商品名,商品カテゴリ,数量,単価,売上金額"


@pytest.fixture
def write_csv(tmp_path):
    """行のリストからCSVファイルを作る。encoding に utf-8 / utf-8-sig / cp932 を指定できる。"""

    def _write(rows, encoding="utf-8", name="input.csv", header=HEADER):
        path = tmp_path / name
        path.write_bytes(("\r\n".join([header, *rows]) + "\r\n").encode(encoding))
        return path

    return _write
