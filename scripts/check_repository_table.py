"""
リポジトリから問題を作る手引きの「キー, 問い, 選べる値」の表を作り,
ML-Quest の問いと合っているかを確かめるスクリプト

手引き (docs/REPOSITORY.md) の表は手で写さず, ML-Quest の
question_table() の結果から作る. 表は手引きの中の 2 つの印の行
(TABLE_START と TABLE_END) の間に置く. 引数が無ければ, 作った表と
手引きの表を比べ, 違えば 1 で終わる (ML-Quest の問いが変わったのに
手引きを作り直し忘れたら, ここで見つかる). --write を渡すと, 印の間を
作った表に置き換える.

表に出す選べる値は, 次の決まりで縮める (表を読める幅に収めるため)
- 名前は選択肢の文の括弧の前だけにする (問いの画面の名前と同じ).
  括弧の中の説明は画面で読めるので, 表には載せない
- 同じ値の選択肢が 2 つ以上あれば (役割ごとに名前の違う loss など),
  値を 1 つにまとめ, 違う名前を「 / 」でつなぐ
- 名前が値と同じ (大文字と小文字の違いだけを含む) なら, 値だけを出す
- はいかいいえの問いの値は, YAML に書く形の true と false にする
- 選べる値が今の答えで決まる選ぶ問い (最終の答えを決める段の名前など)
  は, 値を並べず, 書き方の列でそのことを伝える

印が無いときと, ML-Quest を読めないときは 2 で終わる. 知らない問いの
種類があるときも 2 で終わる (書き方の列に出す文を決めていないため).
ML-Studio のバックエンドの環境で動かす (cd backend && uv run python
../scripts/check_repository_table.py)
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

# 表を置く手引き
GUIDE = ROOT / "docs" / "REPOSITORY.md"

# 表の始まりと終わりの印 (この間をスクリプトが作る)
TABLE_START = (
    "<!-- 表の始まり. scripts/check_repository_table.py --write が作るので"
    "手で直さない -->"
)
TABLE_END = "<!-- 表の終わり -->"

# 問いの種類 (ML-Quest の kind) ごとの, 書き方の列に出す文
KIND_TEXTS = {
    "text": "文",
    "number": "数",
    "numbers": "数の並び",
    "choice": "選べる値の 1 つ",
    "choices": "選べる値の並び (当てはまるものが無ければ自分の言葉)",
    "boolean": "true か false",
    "column": "列の名前",
    "columns": "列の名前の並び",
    "list": "文の並び",
    "levers": "要因と打ち手の並び (見本を参照)",
    "decision": "type に選べる値の 1 つと, 型ごとの欄",
    "baseline": "type に選べる値の 1 つと, periods か column",
    "links": "part, output, column の組の並び (見本を参照)",
    "uses": "part, gives, how の組の並び (gives は選べる値の 1 つ. how は"
            "使い方の文で, 省ける)",
    "source": "データの場所 (リポジトリの中を指す相対パスか絶対パス)",
}

# 選べる値が今の答えで決まる選ぶ問い (最終の答えを決める段など. 表に
# 値を並べられない) の, 書き方の列に出す文
OPEN_CHOICE_TEXT = "今の答えで決まる値の 1 つ"

# 必須かの列の文
REQUIRED_TEXT = "必須"
OPTIONAL_TEXT = "任意"

# 同じ値の違う名前をつなぐ文字
LABEL_JOINT = " / "


def short_label(label: str) -> str:
    """
    選択肢の文から, 括弧の前の名前を取り出す関数

    Parameters
    ----------
    label: str
        選択肢の文 (例: 「予測する (正解が 1 つに決まるものを当てる。…)」)

    Returns
    ----------
    name: str
        括弧の前の名前 (括弧が無ければ文の全体)
    """
    # 半角と全角のどちらの括弧でも, 最初の括弧の前まで
    cut = len(label)
    for mark in (" (", "（", "("):
        index = label.find(mark)
        if 0 < index < cut:
            cut = index
    name = label[:cut].strip()

    return name


def value_text(value: Any) -> str:
    """
    選べる値を, YAML に書く形の文字にする関数

    Parameters
    ----------
    value: Any
        選択肢の値

    Returns
    ----------
    text: str
        真偽値は true か false, 他は文字にした値
    """
    # 真偽値は YAML の書き方にそろえる
    if isinstance(value, bool):
        text = "true" if value else "false"
    else:
        text = str(value)

    return text


def choices_text(choices: Sequence[dict]) -> str:
    """
    選べる値の並びを, 表の 1 つの欄の文にする関数

    Parameters
    ----------
    choices: Sequence[dict]
        value と label の並び

    Returns
    ----------
    text: str
        「`値` (名前)」を「, 」でつないだ文. 選べる値が無ければ空
    """
    # 値ごとに, 出てきた順で名前を集める (同じ値はまとめる)
    names: dict[str, list[str]] = {}
    for item in choices:
        key = value_text(item["value"])
        name = short_label(str(item["label"]))
        found = names.setdefault(key, [])
        if name and name not in found:
            found.append(name)
    # 違う名前があるときは, 値と同じ名前を外す (「`loss` (loss)」の重なり)
    for key, found in names.items():
        other = [name for name in found if name.lower() != key.lower()]
        if other:
            found[:] = other
    parts = [
        f"`{key}`" if all(name.lower() == key.lower() for name in found)
        else f"`{key}` ({LABEL_JOINT.join(found)})"
        for key, found in names.items()
    ]
    text = ", ".join(parts)

    return text


def cell(text: str) -> str:
    """
    表の欄に入れる文の, 表を崩す文字を置き換える関数

    Parameters
    ----------
    text: str
        欄の文

    Returns
    ----------
    safe: str
        縦棒を逃がし, 改行を空白にした文
    """
    # 縦棒は表の区切りになるので逃がす
    safe = text.replace("|", "\\|").replace("\n", " ")

    return safe


def render(rows: Sequence[dict]) -> str:
    """
    question_table() の行から, 節ごとの表の Markdown を作る関数

    行は節の番号の順に並べ, 同じ節の中は元の順のままにする

    Parameters
    ----------
    rows: Sequence[dict]
        ML-Quest の question_table() の行

    Returns
    ----------
    text: str
        節ごとの見出しと表 (末尾は改行)

    Raises
    ----------
    ValueError
        書き方の文を決めていない問いの種類がある場合
    """
    # 知らない種類は止める (書き方の列を空にしないため)
    unknown = sorted({row["kind"] for row in rows} - set(KIND_TEXTS))
    if unknown:
        raise ValueError(
            "書き方の文を決めていない問いの種類があります: "
            + ", ".join(unknown)
        )

    # 節ごとに行を集める (元の順を保つ)
    sections: dict[int, list[dict]] = {}
    titles: dict[int, str] = {}
    for row in rows:
        sections.setdefault(row["section"], []).append(row)
        titles.setdefault(row["section"], row["section_title"])

    # 節ごとの見出しと表
    lines: list[str] = []
    for number in sorted(sections):
        if lines:
            lines.append("")
        lines += [
            f"### {number} の節: {titles[number]}",
            "",
            "| キー | 問い | 書き方 | 必須 | 選べる値 |",
            "| --- | --- | --- | --- | --- |",
        ]
        for row in sections[number]:
            required = REQUIRED_TEXT if row["required"] else OPTIONAL_TEXT
            kind = KIND_TEXTS[row["kind"]]
            if row["kind"] == "choice" and not row["choices"]:
                kind = OPEN_CHOICE_TEXT
            lines.append(
                f"| `{row['key']}` | {cell(row['title'])} | "
                f"{cell(kind)} | {required} | "
                f"{cell(choices_text(row['choices']))} |"
            )
    text = "\n".join(lines) + "\n"

    return text


def split_guide(text: str) -> tuple[str, str, str]:
    """
    手引きの文を, 表の前, 表, 表の後に分ける関数

    Parameters
    ----------
    text: str
        手引きの全体

    Returns
    ----------
    head: str
        始まりの印の行まで (印の行と改行を含む)
    table: str
        2 つの印の間
    tail: str
        終わりの印の行から後

    Raises
    ----------
    ValueError
        印がそれぞれ 1 つずつ, 始まり, 終わりの順に無い場合
    """
    # 印は行の全体で 1 つずつ
    lines = text.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.strip() == TABLE_START]
    ends = [i for i, line in enumerate(lines) if line.strip() == TABLE_END]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        raise ValueError(
            "表の始まりと終わりの印が, 1 つずつ, この順にありません"
        )
    head = "".join(lines[: starts[0] + 1])
    table = "".join(lines[starts[0] + 1 : ends[0]])
    tail = "".join(lines[ends[0] :])

    return head, table, tail


def built_table(rows: Sequence[dict]) -> str:
    """
    印の間に置く文 (前後に空の行を置いた表) を作る関数

    Parameters
    ----------
    rows: Sequence[dict]
        ML-Quest の question_table() の行

    Returns
    ----------
    table: str
        印の間に置く文
    """
    # Markdown の表として読まれるよう, 印との間に空の行を置く
    table = "\n" + render(rows) + "\n"

    return table


def quest_rows() -> list[dict]:
    """
    ML-Quest の手引きの表の行を読む関数

    Returns
    ----------
    rows: list[dict]
        question_table() の行
    """
    # ML-Studio のバックエンドの環境の ML-Quest
    from ml_quest import question_table

    rows: list[dict] = question_table()

    return rows


def main(argv: list[str] | None = None) -> int:
    """
    手引きの表を作るか, ML-Quest の問いと合っているかを確かめる関数

    Parameters
    ----------
    argv: list[str] | None
        引数 (None ならコマンドラインの引数)

    Returns
    ----------
    code: int
        終わりのコード. 合っていれば (--write では書けたら) 0. 違えば 1.
        印が無いか, ML-Quest を読めないか, 知らない問いの種類があれば 2
    """
    parser = argparse.ArgumentParser(
        description="手引きの「キー, 問い, 選べる値」の表を作るか確かめる"
    )
    parser.add_argument(
        "--write", action="store_true",
        help="手引きの表を ML-Quest の問いから作り直す",
    )
    args = parser.parse_args(argv)

    # 手引きと ML-Quest の表
    try:
        head, table, tail = split_guide(GUIDE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"{GUIDE.relative_to(ROOT)} を読めません ({error})",
              file=sys.stderr)
        return 2
    try:
        built = built_table(quest_rows())
    except ImportError as error:
        print(
            f"ML-Quest を読めません ({error}). ML-Studio のバックエンドの"
            "環境で, submodule を取ってから動かしてください (cd backend && "
            "uv run python ../scripts/check_repository_table.py)",
            file=sys.stderr,
        )
        return 2
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2

    # 書くか比べる
    if args.write:
        GUIDE.write_text(head + built + tail, encoding="utf-8")
        print(f"{GUIDE.relative_to(ROOT)} の表を作り直しました")
        return 0
    if table != built:
        print(
            f"{GUIDE.relative_to(ROOT)} の表が ML-Quest の問いと違います. "
            "cd backend && uv run python ../scripts/check_repository_table.py"
            " --write で作り直してください",
            file=sys.stderr,
        )
        return 1
    print(f"{GUIDE.relative_to(ROOT)} の表は ML-Quest の問いと合っています")

    return 0


if __name__ == "__main__":
    sys.exit(main())
