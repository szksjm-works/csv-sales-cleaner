"""CSV・ログ・サマリー・グラフの出力。図の配色や文字サイズは DESIGN.md に従う。"""
from __future__ import annotations

import re
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # 画面を持たない環境でも画像を書き出せるようにする
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

import pandas as pd  # noqa: E402

from rules import REQUIRED_COLUMNS  # noqa: E402
from validator import reason_group  # noqa: E402

# ---- デザイントークン（DESIGN.md 3〜4章） ----
INK = "#222222"
INK_SUB = "#5C5C5C"
RULE = "#C8C8C8"
HEAD_BG = "#F0F0F0"
ACCENT = "#1F4E79"
CHANGED_BG = "#E3ECF5"
ERROR = "#B3261E"
SIZE_TITLE, SIZE_BODY, SIZE_NOTE = 14, 10.5, 9
FONT_CANDIDATES = ["Hiragino Sans", "Hiragino Kaku Gothic ProN", "Noto Sans CJK JP", "Noto Sans JP",
                   "IPAexGothic", "Yu Gothic", "Meiryo"]
CSV_ENCODING = "utf-8-sig"   # Excel で文字化けせずに開ける

_NUMERIC = re.compile(r"[-+]?\d+(\.\d+)?")


# ---------------------------------------------------------------- CSV出力
def excel_safe(value):
    """Excel で開いたときに数式として実行されないよう、危険な先頭文字に ' を付ける（CSVインジェクション対策）。"""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") and not _NUMERIC.fullmatch(value):
        return "'" + value
    return value


def write_csv(df: pd.DataFrame, path: Path) -> None:
    safe = df.copy()
    for col in safe.columns:
        if safe[col].dtype == object:
            safe[col] = safe[col].map(excel_safe)
    safe.to_csv(path, index=False, encoding=CSV_ENCODING)


def cleaned_frame(valid: pd.DataFrame) -> pd.DataFrame:
    out = valid[[*REQUIRED_COLUMNS, "元行番号"]].copy()
    for col in ("数量", "単価", "売上金額"):
        out[col] = out[col].astype("int64")
    return out.sort_values("元行番号").reset_index(drop=True)


def invalid_frame(invalid: pd.DataFrame, raw: pd.DataFrame, malformed: list) -> pd.DataFrame:
    """異常行を、理由と「元のままの値」で出力する（修正後の値ではなく、元データを直す手がかりにするため）。"""
    raw_by_line = raw.set_index("元行番号")
    rows = []
    for _, r in invalid.iterrows():
        original = raw_by_line.loc[r["元行番号"], REQUIRED_COLUMNS].tolist()
        rows.append([r["元行番号"], " / ".join(r["_reasons"]), *original, ""])
    for line_no, cells in malformed:
        rows.append([line_no, f"列数が不一致（{len(cells)}列、期待 {len(REQUIRED_COLUMNS)}列）",
                     *[""] * len(REQUIRED_COLUMNS), ",".join(cells)])
    cols = ["元行番号", "異常理由", *REQUIRED_COLUMNS, "元データ（列数不一致の行）"]
    return pd.DataFrame(rows, columns=cols).sort_values("元行番号").reset_index(drop=True)


def log_frame(valid: pd.DataFrame, duplicates: pd.DataFrame, invalid_out: pd.DataFrame) -> pd.DataFrame:
    """修正・重複除外・隔離を1件1行で記録する。"""
    rows = []
    for _, r in valid.iterrows():
        for col, before, after, note in r["_changes"]:
            rows.append([r["元行番号"], "修正", col, before, after, note])
    for _, r in duplicates.iterrows():
        rows.append([r["元行番号"], "重複除外", "", "", "", f"元行番号 {int(r['_dup_of'])} と正規化後に全項目が一致"])
    for _, r in invalid_out.iterrows():
        rows.append([r["元行番号"], "異常（隔離）", "", "", "", r["異常理由"]])
    cols = ["元行番号", "区分", "項目", "修正前", "修正後", "内容"]
    return pd.DataFrame(rows, columns=cols).sort_values(["元行番号", "区分"], kind="stable").reset_index(drop=True)


# ---------------------------------------------------------------- サマリー
def write_summary(path: Path, s: dict) -> None:
    lines = [
        "売上CSV クリーニング・集計 処理サマリー",
        "=" * 40,
        f"処理結果          : {s['status']}",
        f"処理日時          : {s['started_at']}",
        f"入力ファイル      : {s['input']}",
        f"判定した文字コード: {s.get('encoding', '-')}",
        f"処理時間          : {s.get('elapsed', '-')}",
    ]
    if s.get("error"):
        lines += ["", "[エラー]", f"  原因    : {s['error']}", f"  対処方法: {s.get('hint', '-')}"]
    if "input_rows" in s:
        lines += [
            "",
            "[行数の内訳]",
            f"  入力行数（空行を除く）: {s['input_rows']:>6,} 行",
            f"  正常出力行数          : {s['valid_rows']:>6,} 行",
            f"  重複除外行数          : {s['duplicate_rows']:>6,} 行",
            f"  異常行数（隔離）      : {s['invalid_rows']:>6,} 行",
            f"  整合性チェック        : {s['row_check']}",
            f"  （空行 {s['blank_lines']} 行は読み飛ばし）",
            "",
            "[修正内容]（正常出力行が対象）",
            f"  修正された行数: {s['changed_rows']:,} 行",
            f"  修正箇所数    : {s['changed_cells']:,} 箇所",
        ]
        for col, n in s["changes_by_column"].items():
            lines.append(f"    {col}: {n:,} 箇所")
        if s.get("invalid_reasons"):
            lines += ["", "[異常行の理由別件数]（1行に複数の種類の理由がある場合はそれぞれ数える）"]
            for reason, n in s["invalid_reasons"].items():
                lines.append(f"  {reason}: {n} 行")
    if "total" in s:
        lines += [
            "",
            "[集計]",
            f"  総売上金額: {s['total']:,} 円",
            f"  金額の整合性チェック: {s['amount_check']}",
        ]
    if s.get("extra_columns"):
        lines += ["", f"[注意] 必須以外の列は出力から除外しました: {'、'.join(s['extra_columns'])}"]
    if s.get("warnings"):
        lines += ["", "[警告]"] + [f"  {w}" for w in s["warnings"]]
    if s.get("outputs"):
        lines += ["", "[出力ファイル]"] + [f"  {o}" for o in s["outputs"]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- グラフ共通
def setup_font() -> str | None:
    """日本語フォントを探して設定する。見つからなければ None（文字化けの恐れ）。"""
    installed = {f.name for f in font_manager.fontManager.ttflist}
    for name in FONT_CANDIDATES:
        if name in installed:
            plt.rcParams["font.family"] = name
            break
    else:
        return None
    plt.rcParams.update({
        "font.size": SIZE_BODY,
        "text.color": INK,
        "axes.edgecolor": RULE,
        "axes.labelcolor": INK_SUB,
        "axes.titlesize": SIZE_TITLE,
        "xtick.color": INK_SUB,
        "ytick.color": INK_SUB,
        "axes.unicode_minus": False,
        "savefig.dpi": 150,
    })
    return plt.rcParams["font.family"][0]


def _yen(x, _pos=None) -> str:
    return f"{int(x):,}"


def _frame(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0)


def _title_and_note(fig, title: str, note: str) -> None:
    fig.text(0.04, 0.96, title, fontsize=SIZE_TITLE, fontweight="bold", ha="left", va="top")
    fig.text(0.04, 0.03, note, fontsize=SIZE_NOTE, color=INK_SUB, ha="left", va="bottom")


def chart_monthly(monthly: pd.DataFrame, note: str, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.5))
    fig.subplots_adjust(left=0.12, right=0.95, top=0.86, bottom=0.18)
    x = list(range(len(monthly)))
    bars = ax.bar(x, monthly["売上金額"], color=ACCENT, width=0.56)
    ax.bar_label(bars, labels=[f"{v:,}" for v in monthly["売上金額"]], padding=4,
                 fontsize=SIZE_NOTE, color=INK)
    ax.set_xticks(x)
    ax.set_xticklabels(monthly["年月"])
    ax.set_ylim(0, max(monthly["売上金額"].max() * 1.15, 1))
    ax.yaxis.set_major_formatter(FuncFormatter(_yen))
    ax.set_ylabel("売上金額（円）")
    ax.grid(axis="y", color=RULE, linewidth=0.6)
    ax.set_axisbelow(True)
    _frame(ax)
    _title_and_note(fig, "月別売上推移", note)
    fig.savefig(path)
    plt.close(fig)


def chart_category(category: pd.DataFrame, note: str, path: Path) -> None:
    data = category.sort_values("売上金額", ascending=True)  # 金額の大きい順に上から並べる
    fig, ax = plt.subplots(figsize=(8, 4.5))
    fig.subplots_adjust(left=0.12, right=0.93, top=0.86, bottom=0.18)
    bars = ax.barh(data["商品カテゴリ"], data["売上金額"], color=ACCENT, height=0.56)
    for bar, v, share in zip(bars, data["売上金額"], data["構成比(%)"]):
        ax.text(bar.get_width(), bar.get_y() + bar.get_height() / 2, f"  {v:,}（{share:.1f}%）",
                va="center", ha="left", fontsize=SIZE_NOTE, color=INK)
    ax.set_xlim(0, max(data["売上金額"].max() * 1.3, 1))
    ax.xaxis.set_major_formatter(FuncFormatter(_yen))
    ax.set_xlabel("売上金額（円）")
    ax.grid(axis="x", color=RULE, linewidth=0.6)
    ax.set_axisbelow(True)
    _frame(ax)
    _title_and_note(fig, "商品カテゴリ別売上金額", note)
    fig.savefig(path)
    plt.close(fig)


# ---------------------------------------------------------------- 表の画像
ROW_H = 0.34       # 行の高さ（インチ）。全表で共通
PAD = 0.08


def _draw_table(fig, top: float, left: float, headers: list, rows: list, widths: list,
                right_cols: set = frozenset(), marks: set = frozenset(), bold_rows: set = frozenset(),
                text_color: dict = None) -> float:
    """図の上端からの位置 top（インチ）に表を描き、表の下端の位置を返す。

    marks: 修正セル {(行, 列)} → 淡い背景＋太字。色だけに頼らないため太字を併用する。
    """
    height = fig.get_figheight()
    tr = fig.dpi_scale_trans
    text_color = text_color or {}

    def cell(r: int, c: int, text: str, bg: str = None, bold: bool = False, color: str = INK) -> None:
        x = left + sum(widths[:c])
        y = height - top - (r + 1) * ROW_H
        if bg:
            fig.patches.append(Rectangle((x, y), widths[c], ROW_H, transform=tr, facecolor=bg, edgecolor="none"))
        tx, ha = (x + widths[c] - PAD, "right") if c in right_cols else (x + PAD, "left")
        fig.text(tx, y + ROW_H / 2, text, transform=tr, ha=ha, va="center",
                 fontsize=SIZE_NOTE + 0.5, fontweight="bold" if bold else "normal", color=color)

    for c, h in enumerate(headers):
        cell(0, c, h, bg=HEAD_BG, bold=True)
    for r, row in enumerate(rows, start=1):
        for c, v in enumerate(row):
            marked = (r - 1, c) in marks
            cell(r, c, "" if v is None else str(v), bg=CHANGED_BG if marked else None,
                 bold=marked or (r - 1) in bold_rows, color=text_color.get(c, INK))
    # 罫線（横線のみ。見出しの下だけ濃くする）
    total_w = sum(widths)
    for r in range(len(rows) + 2):
        y = height - top - r * ROW_H
        fig.lines.append(plt.Line2D([left, left + total_w], [y, y], transform=tr,
                                    color=INK_SUB if r == 1 else RULE, linewidth=0.8 if r == 1 else 0.6))
    return top + (len(rows) + 1) * ROW_H


def _heading(fig, top: float, left: float, text: str, sub: str = "") -> float:
    y = fig.get_figheight() - top
    fig.text(left, y, text, transform=fig.dpi_scale_trans, fontsize=SIZE_BODY + 1, fontweight="bold",
             va="top", ha="left")
    if sub:
        fig.text(left, y - 0.26, sub, transform=fig.dpi_scale_trans, fontsize=SIZE_NOTE, color=INK_SUB,
                 va="top", ha="left")
        return top + 0.56
    return top + 0.34


def chart_before_after(raw: pd.DataFrame, valid: pd.DataFrame, invalid_out: pd.DataFrame,
                       duplicates: pd.DataFrame, path: Path, max_rows: int = 6) -> None:
    """処理前後の比較画像。修正の多い正常行と、隔離した行の例を並べる。"""
    cols = ["取引ID", "売上日", "商品名", "商品カテゴリ", "数量", "単価", "売上金額"]
    headers = ["元行", *cols]
    widths = [0.55, 0.75, 1.75, 2.35, 1.1, 0.6, 0.85, 1.05]
    right = {0, 5, 6, 7}

    changed = valid[valid["_changes"].map(len) > 0].copy()
    changed["_n"] = changed["_changes"].map(len)
    sample = changed.sort_values(["_n", "元行番号"], ascending=[False, True]).head(max_rows)
    sample = sample.sort_values("元行番号")
    raw_by_line = raw.set_index("元行番号")

    before_rows, after_rows, marks = [], [], set()
    for i, (_, r) in enumerate(sample.iterrows()):
        line = r["元行番号"]
        before_rows.append([line, *[raw_by_line.at[line, c] for c in cols]])
        after = [line]
        changed_cols = {c[0] for c in r["_changes"]}
        for j, c in enumerate(cols, start=1):
            v = r[c]
            after.append(f"{v:,}" if isinstance(v, int) else v)
            if c in changed_cols:
                marks.add((i, j))
        after_rows.append(after)

    picked, seen = [], set()
    for _, r in invalid_out.iterrows():
        group = reason_group(r["異常理由"].split(" / ")[0])
        if group not in seen:
            seen.add(group)
            picked.append(r)
    inv_rows = [[r["元行番号"], r["取引ID"], r["異常理由"]] for r in picked[:max_rows + 1]]
    inv_widths = [0.55, 0.75, sum(widths) - 1.3]

    # 高さ計算: 余白0.4 + 見出し0.56×3 + 表 + 表間0.3×2 + 下余白0.4
    fig_h = 0.4 + 0.56 * 3 + (len(before_rows) * 2 + len(inv_rows) + 3) * ROW_H + 0.3 * 2 + 0.4
    fig = plt.figure(figsize=(sum(widths) + 0.8, fig_h))
    left, top = 0.4, 0.4
    top = _heading(fig, top, left, "処理前（入力CSVの値）", "網掛け・太字のセルが修正の対象になった値（表記ゆれ・全角数字・通貨記号など）")
    top = _draw_table(fig, top, left, headers, before_rows, widths, right_cols=right, marks=marks) + 0.3
    top = _heading(fig, top, left, "処理後（cleaned_sales.csv）", "網掛け・太字のセルがツールで修正した値")
    top = _draw_table(fig, top, left, headers, after_rows, widths, right_cols=right, marks=marks) + 0.3
    top = _heading(fig, top, left, "隔離した行（invalid_rows.csv）",
                   f"自動で補完せず、理由を付けて別ファイルに分けた行（全{len(invalid_out)}行から理由の種類ごとに1行ずつ）")
    _draw_table(fig, top, left, ["元行", "取引ID", "異常理由"], inv_rows, inv_widths,
                right_cols={0}, text_color={2: ERROR})
    fig.savefig(path)
    plt.close(fig)


def chart_summary_table(agg, counts: dict, input_name: str, path: Path) -> None:
    """集計結果と行数の内訳を1枚の表画像にする。"""
    cat_rows = [[r["商品カテゴリ"], f"{r['売上金額']:,}", f"{r['販売数量']:,}", f"{r['取引件数']:,}",
                 f"{r['構成比(%)']:.1f}"] for _, r in agg.category.iterrows()]
    cat_rows.append(["合計", f"{agg.total:,}", f"{int(agg.category['販売数量'].sum()):,}",
                     f"{int(agg.category['取引件数'].sum()):,}", "100.0"])
    count_rows = [
        ["入力行数", f"{counts['input']:,}", "空行を除いたデータ行"],
        ["正常（集計対象）", f"{counts['valid']:,}", "cleaned_sales.csv に出力"],
        ["重複として除外", f"{counts['dup']:,}", "正規化後に全項目が一致した2行目以降"],
        ["異常として隔離", f"{counts['invalid']:,}", "invalid_rows.csv に理由付きで出力"],
    ]
    w1 = [1.6, 1.6, 1.4, 1.4, 1.2]
    w2 = [1.6, 1.0, sum(w1) - 2.6]
    fig_h = 0.4 + 0.56 + (len(cat_rows) + 1) * ROW_H + 0.3 + 0.56 + (len(count_rows) + 1) * ROW_H + 0.4
    fig = plt.figure(figsize=(sum(w1) + 0.8, fig_h))
    left, top = 0.4, 0.4
    top = _heading(fig, top, left, "商品カテゴリ別集計", f"入力：{input_name}　正常行のみを集計")
    top = _draw_table(fig, top, left, ["商品カテゴリ", "売上金額（円）", "販売数量（個）", "取引件数（件）", "構成比（%）"],
                      cat_rows, w1, right_cols={1, 2, 3, 4}, bold_rows={len(cat_rows) - 1}) + 0.3
    top = _heading(fig, top, left, "行数の内訳", f"入力行数 ＝ 正常 ＋ 重複除外 ＋ 異常 の検証結果：{counts['check']}")
    _draw_table(fig, top, left, ["区分", "行数", "説明"], count_rows, w2, right_cols={1})
    fig.savefig(path)
    plt.close(fig)


def write_charts(out_dir: Path, agg, raw, valid, invalid_out, duplicates, counts: dict, input_name: str) -> list:
    """グラフを書き出し、警告メッセージのリストを返す。"""
    warns = []
    font = setup_font()
    if font is None:
        warns.append("日本語フォントが見つからないため、グラフの日本語が正しく表示されない可能性があります。")
    charts = out_dir / "charts"
    charts.mkdir(exist_ok=True)
    note = (f"集計対象：正常行 {counts['valid']} 件（重複 {counts['dup']} 件・異常 {counts['invalid']} 件は除外）"
            f"　入力：{input_name}")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # フォントに無い記号の警告で出力が埋もれないように
        if counts["valid"] > 0:
            chart_monthly(agg.monthly, note, charts / "monthly_sales.png")
            chart_category(agg.category, note, charts / "category_sales.png")
            chart_summary_table(agg, counts, input_name, charts / "summary_table.png")
        else:
            warns.append("正常行が0件のため、集計グラフは作成していません。")
        chart_before_after(raw, valid, invalid_out, duplicates, charts / "before_after.png")
    return warns
