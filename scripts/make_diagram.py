"""README 用の機能構成図（docs/screenshots/architecture.png）を作るスクリプト。

実行: python3 scripts/make_diagram.py
配色・文字サイズは reporter.py のデザイントークン（DESIGN.md）をそのまま使う。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, Rectangle  # noqa: E402

from reporter import ACCENT, ERROR, HEAD_BG, INK, INK_SUB, RULE, SIZE_BODY, SIZE_NOTE, setup_font  # noqa: E402

W, H = 10.6, 9.15          # 図の大きさ（インチ）
STEP_X, STEP_W = 2.55, 3.9
OUT_X, OUT_W = 7.05, 3.15
RULE_X, RULE_W = 0.4, 1.7
BOX_H, GAP = 0.98, 0.42

# 処理の段階: (見出し, ファイル, 内容, 右側に出るもの[(文言, 色)])。停止を表す行だけエラー色にする
STEPS = [
    ("1. 読み込み", "loader.py", "ファイルの確認・文字コード判定\n必須カラムの確認",
     [("読めない場合は停止（終了コード1）", ERROR), ("原因と対処方法を画面に表示", ERROR)]),
    ("2. 整形", "cleaner.py", "全角半角・空白・日付・金額・\nカテゴリの表記をそろえる",
     [("修正前後の値の記録 → processing_log.csv", INK)]),
    ("3. 品質チェック", "validator.py", "欠損・日付・数値・範囲・計算の確認\n重複の除外・取引IDの競合・行数の照合",
     [("異常行と理由 → invalid_rows.csv", INK), ("正常行 → cleaned_sales.csv", INK),
      ("行数が合わなければ停止（終了コード2）", ERROR)]),
    ("4. 集計", "aggregator.py", "月別・月×カテゴリ別・カテゴリ別\n集計金額と整形済みCSVの照合",
     [("集計CSV 3種（月別・月×カテゴリ別・カテゴリ別）", INK),
      ("金額が合わなければ停止（終了コード2）", ERROR)]),
    ("5. 出力", "reporter.py", "CSV・ログ・サマリー・グラフを\n実行ごとの新しいフォルダに保存",
     [("processing_summary.txt", INK), ("charts/ グラフ・比較表の画像 4種", INK)]),
]


def y_of(top: float) -> float:
    """図の上端からの距離（インチ）を、matplotlib の座標（下端基準）に変換する。"""
    return H - top


def box(fig, x, top, w, h, bg="white", edge=RULE):
    fig.patches.append(Rectangle((x, y_of(top + h)), w, h, transform=fig.dpi_scale_trans,
                                 facecolor=bg, edgecolor=edge, linewidth=0.8))


def text(fig, x, top, s, size=SIZE_BODY, color=INK, bold=False, ha="left", va="top", ls=1.5):
    fig.text(x, y_of(top), s, transform=fig.dpi_scale_trans, fontsize=size, color=color,
             fontweight="bold" if bold else "normal", ha=ha, va=va, linespacing=ls)


def arrow(fig, x1, top1, x2, top2, color=INK_SUB):
    fig.patches.append(FancyArrowPatch((x1, y_of(top1)), (x2, y_of(top2)), transform=fig.dpi_scale_trans,
                                       arrowstyle="-|>", mutation_scale=12, color=color, linewidth=1.2))


def main() -> None:
    setup_font()
    fig = plt.figure(figsize=(W, H))

    text(fig, 0.4, 0.35, "機能構成図", size=14, bold=True)
    text(fig, 0.4, 0.72, "main.py が 1〜5 を順に呼び出し、結果に応じて終了コード（0：成功／1：入力エラー／"
         "2：整合性エラー／3：予期しないエラー）を返す", size=SIZE_NOTE, color=INK_SUB)

    # 入力
    top = 1.25
    box(fig, STEP_X, top, STEP_W, 0.52, bg=HEAD_BG)
    text(fig, STEP_X + STEP_W / 2, top + 0.26, "入力CSV（UTF-8／UTF-8 BOM付き／CP932）",
         ha="center", va="center", bold=True)
    text(fig, OUT_X, top + 0.08, "出力されるもの", bold=True)
    text(fig, OUT_X, top + 0.33, "保存先：output/実行日時_ファイル名/", size=SIZE_NOTE, color=INK_SUB)
    prev_bottom = top + 0.52

    step_tops = []
    for title, module, body, results in STEPS:
        top = prev_bottom + GAP
        step_tops.append(top)
        arrow(fig, STEP_X + STEP_W / 2, prev_bottom, STEP_X + STEP_W / 2, top, color=ACCENT)
        box(fig, STEP_X, top, STEP_W, BOX_H)
        text(fig, STEP_X + 0.16, top + 0.14, title, bold=True)
        text(fig, STEP_X + STEP_W - 0.16, top + 0.15, module, size=SIZE_NOTE, color=INK_SUB, ha="right")
        text(fig, STEP_X + 0.16, top + 0.44, body, size=SIZE_NOTE, color=INK, ls=1.45)
        # 右側：この段階で出るもの
        arrow(fig, STEP_X + STEP_W, top + BOX_H / 2, OUT_X - 0.08, top + BOX_H / 2)
        line_h = 0.25
        first = top + BOX_H / 2 - line_h * (len(results) - 1) / 2
        for i, (line, color) in enumerate(results):
            text(fig, OUT_X, first + i * line_h, line, size=SIZE_NOTE, color=color, va="center")
        prev_bottom = top + BOX_H

    # 変換ルール（整形と品質チェックが参照する）
    rtop = step_tops[1]
    rh = step_tops[2] + BOX_H - rtop
    box(fig, RULE_X, rtop, RULE_W, rh, bg=HEAD_BG)
    text(fig, RULE_X + 0.16, rtop + 0.14, "変換ルール", bold=True)
    text(fig, RULE_X + 0.16, rtop + 0.42, "rules.py", size=SIZE_NOTE, color=INK_SUB)
    text(fig, RULE_X + 0.16, rtop + 0.78, "カテゴリ変換表\n数量・金額の\n許容範囲\n必須カラム",
         size=SIZE_NOTE, ls=1.45)
    text(fig, RULE_X + 0.16, rtop + rh - 0.14, "業務に合わせて\nここを調整", size=SIZE_NOTE,
         color=INK_SUB, va="bottom", ls=1.45)
    for t in step_tops[1:3]:
        arrow(fig, RULE_X + RULE_W, t + BOX_H / 2, STEP_X - 0.06, t + BOX_H / 2)

    out = ROOT / "docs" / "screenshots" / "architecture.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"作成しました: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
