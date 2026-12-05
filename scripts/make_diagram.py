"""README 用の機能構成図（docs/screenshots/architecture.png）を作るスクリプト。

実行: python3 scripts/make_diagram.py
配色は reporter.py のデザイントークン（DESIGN.md）を使う。
README では幅 約820px に縮小表示されるため、文字はグラフより一段大きくし、横幅を詰めている。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, Rectangle  # noqa: E402

from reporter import ACCENT, ERROR, HEAD_BG, INK, INK_SUB, RULE, setup_font  # noqa: E402

SIZE_TITLE, SIZE_BODY, SIZE_NOTE = 17, 13, 11.5   # 縮小表示後に 約12px 以上になる大きさ
W = 9.5
LEFT = 0.4
STEP_X, STEP_W = LEFT, 4.5
OUT_X = STEP_X + STEP_W + 0.75
BOX_H, GAP = 1.2, 0.42
LINE = 0.27

# 処理の段階: (見出し, ファイル, 内容, 右側に出るもの[(文言, 色)])。停止を表す行だけエラー色にする
STEPS = [
    ("1. 読み込み", "loader.py", "ファイルの確認・文字コード判定\n必須カラムの確認",
     [("読めない場合は停止（終了コード1）", ERROR), ("原因と対処方法を画面に表示", ERROR)]),
    ("2. 整形", "cleaner.py", "全角半角・空白・日付・金額・\nカテゴリの表記をそろえる",
     [("修正前後の値の記録", INK), ("→ processing_log.csv", INK)]),
    ("3. 品質チェック", "validator.py", "欠損・日付・数値・範囲・計算の確認\n重複の除外・取引ID競合・行数の照合",
     [("異常行と理由 → invalid_rows.csv", INK), ("正常行 → cleaned_sales.csv", INK),
      ("行数が合わなければ停止（終了コード2）", ERROR)]),
    ("4. 集計", "aggregator.py", "月別・月×カテゴリ別・カテゴリ別\n集計金額と整形済みCSVの照合",
     [("集計CSV 3種", INK), ("（月別・月×カテゴリ別・カテゴリ別）", INK),
      ("金額が合わなければ停止（終了コード2）", ERROR)]),
    ("5. 出力", "reporter.py", "CSV・ログ・サマリー・グラフを\n実行ごとの新しいフォルダに保存",
     [("processing_summary.txt", INK), ("charts/ グラフ・比較表の画像 4種", INK)]),
]

TOP_INPUT = 1.55
RULES_H = 1.2
H = TOP_INPUT + 0.6 + len(STEPS) * (GAP + BOX_H) + 0.45 + RULES_H + 0.4


def y_of(top: float) -> float:
    """図の上端からの距離（インチ）を、matplotlib の座標（下端基準）に変換する。"""
    return H - top


def box(fig, x, top, w, h, bg="white"):
    fig.patches.append(Rectangle((x, y_of(top + h)), w, h, transform=fig.dpi_scale_trans,
                                 facecolor=bg, edgecolor=RULE, linewidth=1.0))


def text(fig, x, top, s, size=SIZE_BODY, color=INK, bold=False, ha="left", va="top"):
    fig.text(x, y_of(top), s, transform=fig.dpi_scale_trans, fontsize=size, color=color,
             fontweight="bold" if bold else "normal", ha=ha, va=va, linespacing=1.5)


def arrow(fig, x1, top1, x2, top2, color=INK_SUB):
    fig.patches.append(FancyArrowPatch((x1, y_of(top1)), (x2, y_of(top2)), transform=fig.dpi_scale_trans,
                                       arrowstyle="-|>", mutation_scale=14, color=color, linewidth=1.4))


def main() -> None:
    setup_font()
    fig = plt.figure(figsize=(W, H))

    text(fig, LEFT, 0.35, "機能構成図", size=SIZE_TITLE, bold=True)
    text(fig, LEFT, 0.8, "main.py が 1〜5 を順に呼び出し、結果に応じて終了コードを返す\n"
         "（0：成功／1：入力エラー／2：整合性エラー／3：予期しないエラー）", size=SIZE_NOTE, color=INK_SUB)

    box(fig, STEP_X, TOP_INPUT, STEP_W, 0.6, bg=HEAD_BG)
    text(fig, STEP_X + STEP_W / 2, TOP_INPUT + 0.3, "入力CSV（UTF-8／BOM付き／CP932）",
         ha="center", va="center", bold=True)
    text(fig, OUT_X, TOP_INPUT + 0.02, "出力されるもの", bold=True)
    text(fig, OUT_X, TOP_INPUT + 0.36, "保存先：output/実行日時_ファイル名/", size=SIZE_NOTE, color=INK_SUB)
    prev_bottom = TOP_INPUT + 0.6

    for title, module, body, results in STEPS:
        top = prev_bottom + GAP
        arrow(fig, STEP_X + STEP_W / 2, prev_bottom, STEP_X + STEP_W / 2, top, color=ACCENT)
        box(fig, STEP_X, top, STEP_W, BOX_H)
        text(fig, STEP_X + 0.18, top + 0.15, title, bold=True)
        text(fig, STEP_X + STEP_W - 0.18, top + 0.17, module, size=SIZE_NOTE, color=INK_SUB, ha="right")
        text(fig, STEP_X + 0.18, top + 0.5, body, size=SIZE_NOTE)
        # 右側：この段階で出るもの
        arrow(fig, STEP_X + STEP_W + 0.04, top + BOX_H / 2, OUT_X - 0.12, top + BOX_H / 2)
        first = top + BOX_H / 2 - LINE * (len(results) - 1) / 2
        for i, (line, color) in enumerate(results):
            text(fig, OUT_X, first + i * LINE, line, size=SIZE_NOTE, color=color, va="center")
        prev_bottom = top + BOX_H

    # 変換ルール（2. 整形 と 3. 品質チェック が参照する）
    rtop = prev_bottom + 0.45
    box(fig, LEFT, rtop, W - LEFT * 2, RULES_H, bg=HEAD_BG)
    text(fig, LEFT + 0.18, rtop + 0.15, "変換ルール", bold=True)
    text(fig, W - LEFT - 0.18, rtop + 0.17, "rules.py", size=SIZE_NOTE, color=INK_SUB, ha="right")
    text(fig, LEFT + 0.18, rtop + 0.5,
         "カテゴリの変換表・数量と金額の許容範囲・必須カラムを定義。2. 整形 と 3. 品質チェック が参照する。\n"
         "発注者の業務に合わせて調整するのは、原則としてこのファイルだけ。", size=SIZE_NOTE)

    out = ROOT / "docs" / "screenshots" / "architecture.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"作成しました: {out.relative_to(ROOT)}（{W}×{H:.2f} インチ）")


if __name__ == "__main__":
    main()
