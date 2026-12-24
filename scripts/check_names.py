"""
画面に出す名前の写しを見つけるスクリプト

画面に出す名前は, 値を決めているリポジトリが 1 か所だけで持ち, 他は
import, GET /api/names, parts/ のコピーのどれかで受け取る (docs/DESIGN.md
の 5 の節の「名前の置き場所」). このスクリプトは, 持ち主の表と同じ文字列を
別のリポジトリが手で書いた所 (写し) を見つける.

持ち主の表は, ML-Studio のバックエンドの環境で持ち主のモジュールを import
して読む (表を組み立てる関数も呼ぶので, 実際に画面に出る値と同じになる).
段階の名前と段階の状態の名前は parts/stage-names.json から読む. ML-Studio
の画面の案内が写して使う段階の画面の名前 (SCREEN_OWNERS) は, 持ち主の画面
のファイルにある, 文字列のリテラルとタグの間の文字から読む.

走査するのは, ML-Studio が submodule で持つ 5 つのアプリの frontend/src と
backend/src, 入れ子のライブラリの src, ML-Studio 自身の frontend/src と
backend/src の .py, .ts, .tsx, .js, .jsx, .mjs の文字列のリテラル (Python の
docstring と f 文字列の一部は除く) と, 画面のコードのタグの間の文字. 値が
持ち主の表の値と完全に同じものだけを写しにする (部分一致は見ない).

除くもの
- 持ち主のファイル自身 (import したモジュールのファイル)
- テスト (test, tests, __tests__, e2e のディレクトリと, test_*.py,
  *_test.py, conftest.py, *.test.*, *.spec.*)
- parts/ のコピー (check_parts.py が正と同じかを見ている物)
- 生成物 (*.d.ts. JSON は走査しないので openapi.json と names.json も
  見ない)
- 持ち主のどれかと同じリポジトリの中の物 (見るのは別のリポジトリの写し)
- ASCII の字だけの値 (loss, MAE などの英語の名前は, キーや識別子と同じ
  綴りで偶然に一致するものが多く, 写しと見分けられないため)
- 空白を除いて 3 字未満の値 (MIN_LENGTH の理由を参照)
- 許可の一覧 (scripts/names_allow.txt) に「ファイル: 値: 理由」で書いた組

あわせて, 画面のテストが使う名前の写し (QUEST_COPY_APPS の各アプリの
frontend/src/test/names.json) が, ML-Quest の表 (QUEST_COPY_TABLES) と
同じかを見る. 見るのは指標の名前と評価の列の名前. ML-Quest で名前を
変えたのに写しを作り直し忘れたら, ここで見つかる.

見つけたら, ファイル, 行, 値, 持ち主の表の名前を出して 1 で終わる. 許可の
一覧に使われていない行があるとき, 名前の写しが ML-Quest の表と違うとき,
SCREEN_OWNERS の名前か持ち主の画面のファイルが無くなったときも 1 で
終わる. 何も無ければ 0 で終わる. 持ち主の表を読めないとき,
submodule を取っていないとき, ソース, 許可の一覧, 名前の写し, 段階の画面の
ファイルのどれかを読めないときは 2 で終わる.
ML-Studio のバックエンドの環境で動かす (cd backend && uv run python
../scripts/check_names.py)
"""

import argparse
import ast
import importlib
import json
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from check_parts import (
    APP_STAGE_COPY,
    APP_WORD_COPIES,
    APPS,
    CANON_DIR,
    COPY_DIR,
    NAMES,
    STAGE_NAMES_NAME,
    STUDIO_STAGE_COPIES,
)

# 持ち主のモジュールと, そのモジュールで読む表の名前. 表の名前を書かない
# 物は, 名前が _NAMES で終わる全ての表を読む. 書いた物は, その表に加えて
# _NAMES で終わる表も読む (後から足した表も見落とさないため). 関数は引数
# 無しで呼んだ値を読む. 同じ値を持つ表が 2 つあれば, 先に書いた方を
# 持ち主として出す
OWNERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ml_quest.names", ()),
    ("ml_quest.evaluation_names", ("EVALUATION_TITLES",)),
    ("ml_quest.verdict", ("TITLES", "UNTESTED_TITLES")),
    ("ml_eda.names", ()),
    ("ml_inference.names", ()),
    ("ml_found.experiment.run_names", ("UNKNOWN_RUN_STATUS_NAME",)),
    ("ml_found.experiment.model_spec", ("SKIP_REASONS",)),
    ("ml_found.training.notes", ("PARAM_NOTES",)),
    ("ml_modelcontrol.pretrained", ()),
    ("ml_modelcontrol.templates", ("ARG_NAMES",)),
    ("ml_dashboard.core.job_state", ("job_state_names",)),
    ("ml_provide.verdict_names", (
        "REASON_HEADS", "REASON_HEADINGS", "VERDICT_KEY_HEADS",
        "VERDICT_KEY_HEADINGS",
    )),
)

# 古いバージョンのライブラリに無いことがある持ち主のモジュール (読めない
# ときは飛ばしたことを出し, 落とさない)
OPTIONAL_OWNERS = frozenset({"ml_quest.evaluation_names"})

# ML-Studio の画面の案内が段階の画面の要素を探すのに写して使う名前のうち,
# e2e の通しでは確かめられない物. 持ち主のファイル (ML-Studio のルートからの
# パス) と名前の組で書く. 持ち主のファイルにある, 文字列のリテラルとタグの間の
# 文字から読み, 名前かファイルが無くなっていれば落とす (段階の画面で名前を
# 変えたときに, 案内の写しが古いまま残らないようにするため)
SCREEN_OWNERS: tuple[tuple[Path, tuple[str, ...]], ...] = (
    # 「学習のプロジェクトへ書き出す」が書き出している間の名前. 案内は,
    # 使う人が先に押して書き出している途中かを, この名前で見る
    (
        Path("ML-Fathom/frontend/src/features/source/ProjectExport.tsx"),
        ("書き出し中…",),
    ),
)

# 画面のテストが使う名前の写し (各アプリのバックエンドの /api/names と同じ
# 中身) を持つアプリと, 写しの置き場所 (アプリのルートから)
QUEST_COPY_APPS = ("ML-Dashboard", "ML-Provide", "ML-Fathom")
QUEST_COPY = Path("frontend") / "src" / "test" / "names.json"

# 名前の写しのキーと, 同じ中身であるべき ML-Quest の表の名前
QUEST_COPY_TABLES = {
    "metrics": "METRIC_NAMES",
    "evaluation_columns": "EVALUATION_COLUMN_NAMES",
}

# 走査する入れ子のライブラリのパッケージ. ML-Studio のバックエンドの環境が
# 入れたもの (backend/pyproject.toml の tool.uv.sources) の src を見る
LIBRARIES = (
    "ml_quest",
    "ml_eda",
    "ml_inference",
    "ml_found",
    "ml_modelcontrol",
)

# アプリと ML-Studio 自身の走査するディレクトリ (リポジトリのルートから)
SOURCE_DIRS = (Path("frontend") / "src", Path("backend") / "src")

# 走査するファイルの拡張子
PYTHON_SUFFIXES = frozenset({".py"})
SCRIPT_SUFFIXES = frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs"})

# テストと生成物のディレクトリと, 走査しないディレクトリ (static は画面の
# ビルドの出力をバックエンドに置く所で, git で管理しない)
SKIPPED_DIRS = frozenset(
    {
        "test",
        "tests",
        "__tests__",
        "e2e",
        "node_modules",
        "__pycache__",
        "dist",
        "build",
        "static",
    }
)

# テストのファイルの名前
TEST_FILE = re.compile(
    r"^(test_.*\.py|.*_test\.py|conftest\.py|.*\.(test|spec)\.[jt]sx?)$"
)

# 写しを探す値の, 空白を除いた字数の下限. 「値」「列」「表」「行動」
# 「画像」「済み」のような 1, 2 字の名前は, 画面の文でも普通の語として
# 書くので, 名前の写しと見分けられないため (下限を 2 にすると, 偶然の
# 一致が 100 件ほど増える)
MIN_LENGTH = 3

# ML-Studio のリポジトリのルート
ROOT = Path(__file__).resolve().parent.parent

# 許可の一覧の置き場所 (このスクリプトと同じディレクトリ)
ALLOW_NAME = "names_allow.txt"

# 画面のコードのタグの間の文字 (> か } の後ろから, < か { の前まで)
TAG_TEXT = re.compile(r"[>}]([^<>{}]+)[<{]")

# 正規表現のリテラルを始められる, 直前の字
REGEX_LEADS = frozenset("(,=:[!&|?{};+-*%<>~^")

# 正規表現のリテラルを始められる, 直前の語
REGEX_WORDS = frozenset({"return", "typeof", "case", "do", "else", "in"})


def leaf_strings(value: Any) -> Iterator[str]:
    """
    表の中の文字列を全て返す関数

    Parameters
    ----------
    value: Any
        表 (辞書, 並び, 文字列の入れ子). 辞書はキーでなく値を見る

    Returns
    ----------
    strings: Iterator[str]
        入れ子の奥まで見た, 値の文字列
    """
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from leaf_strings(item)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            yield from leaf_strings(item)


def is_shown(value: str) -> bool:
    """
    写しを探す値かを返す関数

    Parameters
    ----------
    value: str
        持ち主の表の値

    Returns
    ----------
    shown: bool
        ASCII でない字を含み, 空白を除いて MIN_LENGTH 字以上なら真
    """
    length = len("".join(value.split()))
    shown = not value.isascii() and length >= MIN_LENGTH

    return shown


def repository(path: Path) -> str:
    """
    ファイルが入っているリポジトリの名前を返す関数

    Parameters
    ----------
    path: Path
        ML-Studio のルートからのパス

    Returns
    ----------
    name: str
        一番奥の ML- で始まるディレクトリの名前 (submodule の中の submodule
        はその名前). 無ければ ML-Studio
    """
    names = [part for part in path.parts[:-1] if part.startswith("ML-")]
    name = names[-1] if names else "ML-Studio"

    return name


def owner_tables(
    root: Path,
) -> tuple[dict[str, list[tuple[str, str]]], set[Path], list[str]]:
    """
    持ち主の表を読み, 値から持ち主の表の名前を引く辞書を作る関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート

    Returns
    ----------
    owners: dict[str, list[tuple[str, str]]]
        値から, 持ち主の表の名前 (モジュール.表) と持ち主のリポジトリの
        名前の組の並び (同じ値を持つ表が複数あれば全て)
    files: set[Path]
        持ち主のファイル (走査から除く)
    skipped: list[str]
        読めずに飛ばした, 古いバージョンに無いことがあるモジュール
    """
    owners: dict[str, list[tuple[str, str]]] = {}
    files: set[Path] = set()
    skipped: list[str] = []
    base = root.resolve()

    def add(label: str, table: Any, path: Path) -> None:
        # 同じ表の中で同じ値が何度出ても, 持ち主は 1 つにする
        owner = (label, repository(path.resolve().relative_to(base)))
        for value in leaf_strings(table):
            if not is_shown(value):
                continue
            found = owners.setdefault(value, [])
            if owner not in found:
                found.append(owner)

    # 段階の名前と段階の状態の名前 (正は parts/stage-names.json)
    canon = root / CANON_DIR / STAGE_NAMES_NAME
    stage_words = json.loads(canon.read_text(encoding="utf-8"))
    for key, table in stage_words.items():
        add(f"{CANON_DIR / STAGE_NAMES_NAME} の {key}", table, canon)
    files.add(canon.resolve())

    # 持ち主のモジュールの表 (_NAMES で終わる表と, 書いた表)
    for module_name, extras in OWNERS:
        # 古いバージョンのライブラリに無いモジュールは飛ばす
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            if module_name not in OPTIONAL_OWNERS:
                raise
            skipped.append(module_name)
            continue
        if module.__file__ is None:
            continue
        path = Path(module.__file__).resolve()
        files.add(path)
        attrs = [
            name
            for name in vars(module)
            if name.isupper() and name.endswith("_NAMES")
        ]
        attrs += [name for name in extras if name not in attrs]
        for attr in attrs:
            table = getattr(module, attr)
            if callable(table):
                table = table()
            add(f"{module_name}.{attr}", table, path)

    return owners, files, skipped


def screen_owners(
    root: Path,
) -> tuple[dict[str, list[tuple[str, str]]], list[str]]:
    """
    段階の画面のファイルが持つ名前 (SCREEN_OWNERS) を読む関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート

    Returns
    ----------
    owners: dict[str, list[tuple[str, str]]]
        名前から, 持ち主のファイル (ルートからのパス) と持ち主の
        リポジトリの名前の組の並び. 持ち主のファイルから無くなった名前も,
        持ち主のファイルごと無くなった名前も入れる (写した所を写しとして
        数え, 許可の一覧の行を「使われていない」と出さないようにするため)
    missing: list[str]
        持ち主のファイルが無いときと, 名前が持ち主のファイルの, 文字列の
        リテラルとタグの間の文字に無いときの説明 (ファイルか名前ごとに 1 つ)

    Raises
    ----------
    OSError
        持ち主のファイルはあるが, 読めなかったとき
    """
    owners: dict[str, list[tuple[str, str]]] = {}
    missing: list[str] = []
    for place, names in SCREEN_OWNERS:
        path = root / place
        owner = (place.as_posix(), repository(place))
        for name in names:
            owners.setdefault(name, []).append(owner)
        if not path.is_file():
            missing.append(f"{place.as_posix()} がありません")
            continue
        found = {
            value
            for _, value in script_literals(path.read_text(encoding="utf-8"))
        }
        missing.extend(
            f"{place.as_posix()} に「{name}」がありません"
            for name in names
            if name not in found
        )

    return owners, missing


def python_literals(text: str) -> Iterator[tuple[int, str]]:
    """
    Python のソースの文字列のリテラルを返す関数

    Parameters
    ----------
    text: str
        ソース

    Returns
    ----------
    literals: Iterator[tuple[int, str]]
        行の番号と値. docstring, 式だけの文の文字列, f 文字列の一部は除く
    """
    tree = ast.parse(text)

    # 除く文字列 (式だけの文と f 文字列の中)
    skipped: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            skipped.add(id(node.value))
        elif isinstance(node, ast.JoinedStr):
            skipped.update(id(part) for part in node.values)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in skipped
        ):
            yield node.lineno, node.value


def script_literals(text: str) -> Iterator[tuple[int, str]]:
    """
    TypeScript と JavaScript のソースの文字列のリテラルとタグの間の文字を
    返す関数

    Parameters
    ----------
    text: str
        ソース

    Returns
    ----------
    literals: Iterator[tuple[int, str]]
        行の番号と値. 置き換えを含むテンプレートの文字列は除く. タグの間の
        文字は前後の空白を除き, 中の空白の並びを 1 つにする
    """
    # 文字列とコメントを空白に替えたコード (タグの間の文字を探すため.
    # 改行は残して行の番号を合わせる)
    code: list[str] = []
    found: list[tuple[int, str]] = []
    index = 0
    size = len(text)
    last = ""
    word = ""

    def blank(part: str) -> None:
        code.append(re.sub(r"[^\n]", " ", part))

    while index < size:
        char = text[index]
        pair = text[index : index + 2]
        if pair == "//":
            end = text.find("\n", index)
            end = size if end < 0 else end
            blank(text[index:end])
            index = end
            continue
        if pair == "/*":
            end = text.find("*/", index + 2)
            end = size if end < 0 else end + 2
            blank(text[index:end])
            index = end
            continue
        # < の直後の / は閉じタグ (</b>) で, > の直前の / は自分で閉じる
        # タグ (<a x={y} />) で, どちらも正規表現の始まりではない
        if char in "'\"`" or (
            char == "/"
            and text[index - 1 : index] != "<"
            and text[index + 1 : index + 2] != ">"
            and (last in REGEX_LEADS or last == "" or word in REGEX_WORDS)
        ):
            end, value, spans = read_quoted(text, index)
            line = text.count("\n", 0, index) + 1
            if value is not None and char != "/":
                found.append((line, value))
            for begin, close in spans:
                # 置き換えの中の文字列 (行の番号は置き換えの前の行の数を足す)
                offset = text.count("\n", 0, begin)
                for inner, value in script_literals(text[begin:close]):
                    found.append((inner + offset, value))
            blank(text[index:end])
            index = end
            last, word = "a", ""
            continue
        code.append(char)
        if not char.isspace():
            last = char
            word = word + char if char.isalnum() else ""
        index += 1

    # タグの間の文字
    joined = "".join(code)
    for match in TAG_TEXT.finditer(joined):
        value = " ".join(match.group(1).split())
        if value:
            line = joined.count("\n", 0, match.start(1)) + 1
            line += len(match.group(1)) - len(match.group(1).lstrip("\n"))
            found.append((line, value))

    yield from sorted(found, key=lambda item: item[0])


def read_quoted(
    text: str, start: int
) -> tuple[int, str | None, list[tuple[int, int]]]:
    """
    引用符か / で始まるリテラルを読む関数

    Parameters
    ----------
    text: str
        ソース
    start: int
        引用符か / の位置

    Returns
    ----------
    end: int
        リテラルの次の位置
    value: str | None
        リテラルの値 (エスケープは解かない). 置き換えを含むテンプレートの
        文字列は None
    spans: list[tuple[int, int]]
        テンプレートの文字列の置き換えの中身の始まりと終わりの位置 (中の
        文字列を読み直すため)
    """
    quote = text[start]
    index = start + 1
    size = len(text)
    spans: list[tuple[int, int]] = []
    in_class = False
    while index < size:
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if quote == "`" and text[index : index + 2] == "${":
            # 置き換えの中は, 波かっこの対応と中の文字列を見て飛ばす
            end = skip_substitution(text, index + 2)
            spans.append((index + 2, end - 1))
            index = end
            continue
        if quote == "/" and char == "[":
            in_class = True
        elif quote == "/" and char == "]":
            in_class = False
        elif char == quote and not in_class:
            value = None if spans else text[start + 1 : index]
            return index + 1, value, spans
        elif char == "\n" and quote != "`":
            # 閉じない文字列は行の終わりで切る (読み違いを次の行に
            # 持ち越さないため)
            return index, None, spans
        index += 1

    return size, None, spans


def skip_substitution(text: str, start: int) -> int:
    """
    テンプレートの文字列の置き換え (${ の後ろ) を飛ばす関数

    Parameters
    ----------
    text: str
        ソース
    start: int
        ${ の次の位置

    Returns
    ----------
    end: int
        置き換えを閉じる } の次の位置
    """
    depth = 1
    index = start
    size = len(text)
    while index < size and depth:
        char = text[index]
        if char in "'\"`":
            index, _, _ = read_quoted(text, index)
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        index += 1

    return index


def is_skipped(
    path: Path, excluded: set[Path], base: Path | None = None
) -> bool:
    """
    走査から除くファイルかを返す関数

    Parameters
    ----------
    path: Path
        ファイル
    excluded: set[Path]
        持ち主のファイルと parts/ のコピー (解決したパス)
    base: Path | None
        ディレクトリの名前を比べる起点. 渡すと, この下の部分だけを
        SKIPPED_DIRS と比べる (ML-Studio を test や build という名前の
        ディレクトリの下に取り出しても, 全てを飛ばさないため)

    Returns
    ----------
    skipped: bool
        テスト, 生成物, 持ち主のファイル, コピーなら真
    """
    parts = path.relative_to(base).parts if base is not None else path.parts
    skipped = (
        bool(SKIPPED_DIRS.intersection(parts))
        or bool(TEST_FILE.match(path.name))
        or path.name.endswith(".d.ts")
        or path.resolve() in excluded
    )

    return skipped


def copied_parts(root: Path) -> set[Path]:
    """
    parts/ のコピー (check_parts.py が見ている物) を返す関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート

    Returns
    ----------
    copies: set[Path]
        ML-Studio 自身と各アプリのコピーの解決したパス
    """
    copies = {(root / place).resolve() for place in STUDIO_STAGE_COPIES}
    for app in APPS:
        places = [COPY_DIR / name for name in NAMES]
        places += [APP_STAGE_COPY, *APP_WORD_COPIES]
        copies.update((root / app / place).resolve() for place in places)

    return copies


def source_roots(root: Path) -> list[Path]:
    """
    走査するディレクトリを返す関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート

    Returns
    ----------
    roots: list[Path]
        アプリと ML-Studio 自身の frontend/src と backend/src, ライブラリの
        パッケージのディレクトリ (有るものだけ)
    """
    roots = [root / place for place in SOURCE_DIRS]
    for app in APPS:
        roots += [root / app / place for place in SOURCE_DIRS]
    for library in LIBRARIES:
        module = importlib.import_module(library)
        if module.__file__ is not None:
            roots.append(Path(module.__file__).resolve().parent)

    return [path for path in roots if path.is_dir()]


def read_allowed(path: Path) -> set[tuple[str, str]]:
    """
    許可の一覧を読む関数

    Parameters
    ----------
    path: Path
        許可の一覧 (1 行に「ファイル: 値: 理由」. # で始まる行と空の行は
        読まない)

    Returns
    ----------
    allowed: set[tuple[str, str]]
        許す (ファイル, 値) の組. ファイルは ML-Studio のルートからの
        パス

    Raises
    ----------
    ValueError
        理由の無い行があったとき
    """
    allowed: set[tuple[str, str]] = set()
    if not path.is_file():
        return allowed
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split(": ", 2)
        if len(parts) < 3 or not parts[2].strip():
            raise ValueError(
                f"{path.name} の {number} 行目に理由がありません "
                "(「ファイル: 値: 理由」で書いてください)"
            )
        allowed.add((parts[0].strip(), parts[1]))

    return allowed


def find_copies(
    root: Path,
    owners: dict[str, list[tuple[str, str]]],
    excluded: set[Path],
    roots: list[Path],
) -> list[tuple[str, int, str, str]]:
    """
    持ち主の表と同じ値のリテラルを探す関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート (出すパスの基準)
    owners: dict[str, list[tuple[str, str]]]
        値から, 持ち主の表の名前と持ち主のリポジトリの名前の組の並び
    excluded: set[Path]
        除くファイルの解決したパス
    roots: list[Path]
        走査するディレクトリ

    Returns
    ----------
    copies: list[tuple[str, int, str, str]]
        ファイル (ルートからのパス), 行, 値, 持ち主の表の名前 (複数なら
        「か」でつなぐ). 持ち主のどれかと同じリポジトリの中の物は除く
        (このスクリプトが見るのは, 別のリポジトリが手で書いた写しのため)

    Raises
    ----------
    SyntaxError
        Python のソースを読めなかったとき
    UnicodeDecodeError
        ソースを UTF-8 で読めなかったとき
    """
    copies: list[tuple[str, int, str, str]] = []
    base = root.resolve()
    for source in roots:
        for path in sorted(source.rglob("*")):
            if not path.is_file() or is_skipped(path, excluded, source):
                continue
            reader: Callable[[str], Iterator[tuple[int, str]]]
            if path.suffix in PYTHON_SUFFIXES:
                reader = python_literals
            elif path.suffix in SCRIPT_SUFFIXES:
                reader = script_literals
            else:
                continue
            text = path.read_text(encoding="utf-8")
            place = path.resolve().relative_to(base)
            try:
                literals = list(reader(text))
            except SyntaxError as error:
                raise SyntaxError(
                    f"{place.as_posix()} を読めません ({error.msg}, "
                    f"{error.lineno} 行目)"
                ) from error
            for line, value in literals:
                if value not in owners:
                    continue
                found = owners[value]
                if repository(place) in {repo for _, repo in found}:
                    continue
                label = " か ".join(name for name, _ in found)
                copies.append((place.as_posix(), line, value, label))

    return copies


def quest_tables() -> dict[str, Any]:
    """
    名前の写しと比べる ML-Quest の表を読む関数

    Returns
    ----------
    tables: dict[str, Any]
        キーが名前の写しのキー, 値が ML-Quest の表の中身の辞書

    Raises
    ----------
    ImportError
        ML-Quest を import できないか, 表が無いとき
    ValueError
        表を JSON にできないとき
    """
    module = importlib.import_module("ml_quest")
    tables: dict[str, Any] = {}
    for key, attr in QUEST_COPY_TABLES.items():
        if not hasattr(module, attr):
            raise ImportError(f"ml_quest に {attr} がありません")
        # GET /api/names と同じく JSON を通した形にそろえる (tuple や
        # 数のキーを, 写しと同じ形で比べるため)
        table = getattr(module, attr)
        try:
            text = json.dumps(table, ensure_ascii=False)
        except TypeError as error:
            message = f"ml_quest.{attr} を JSON にできません"
            raise ValueError(message) from error
        tables[key] = json.loads(text)

    return tables


def table_differences(copy: Any, table: Any, place: str) -> list[str]:
    """
    名前の写しと ML-Quest の表の違う所を返す関数

    Parameters
    ----------
    copy: Any
        写しの中身 (JSON を読んだもの)
    table: Any
        ML-Quest の表の中身
    place: str
        比べている所の名前 (キーを「.」でつないだもの)

    Returns
    ----------
    differences: list[str]
        違う所の説明. 辞書どうしはキーごとに奥まで比べる
    """
    if isinstance(copy, dict) and isinstance(table, dict):
        differences: list[str] = []
        for key in table:
            if key not in copy:
                differences.append(f"{place}.{key} が写しにありません")
            else:
                differences += table_differences(
                    copy[key], table[key], f"{place}.{key}"
                )
        for key in copy:
            if key not in table:
                differences.append(f"{place}.{key} は ML-Quest にありません")
        return differences
    if copy == table:
        return []
    shown_copy = json.dumps(copy, ensure_ascii=False)
    shown_table = json.dumps(table, ensure_ascii=False)

    return [
        f"{place} が違います (写し: {shown_copy}, ML-Quest: {shown_table})"
    ]


def stale_copies(root: Path, tables: dict[str, Any]) -> list[str]:
    """
    名前の写しが ML-Quest の表と違う所を探す関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート
    tables: dict[str, Any]
        キーが名前の写しのキー, 値が ML-Quest の表の中身の辞書

    Returns
    ----------
    stale: list[str]
        違う所ごとの説明の一覧. 各行は, 写しのファイル (ルートからの
        パス) と違う所を「: 」でつないだ文字列

    Raises
    ----------
    OSError
        写しを読めなかったとき
    ValueError
        写しが JSON として読めなかったとき
    """
    stale: list[str] = []
    for app in QUEST_COPY_APPS:
        place = Path(app) / QUEST_COPY
        copy = json.loads((root / place).read_text(encoding="utf-8"))
        for key, table in tables.items():
            if not isinstance(copy, dict) or key not in copy:
                stale.append(f"{place.as_posix()}: {key} がありません")
                continue
            for difference in table_differences(copy[key], table, key):
                stale.append(f"{place.as_posix()}: {difference}")

    return stale


def main(argv: list[str] | None = None) -> int:
    """
    画面に出す名前の写しを探して出す関数

    Parameters
    ----------
    argv: list[str] | None
        引数 (None ならコマンドラインの引数)

    Returns
    ----------
    code: int
        終わりのコード. 手で書いた名前, 許可の一覧の使われていない行,
        ML-Quest の表と違う名前の写し, 無くなった SCREEN_OWNERS の名前か
        持ち主の画面のファイルのどれかがあれば 1. 何も無ければ 0. 持ち主の
        表, submodule, ソース, 許可の一覧, 名前の写し, 段階の画面のファイル
        のどれかを読めなければ 2
    """
    parser = argparse.ArgumentParser(
        description="持ち主の表と同じ名前を手で書いた所 (写し) を探す"
    )
    parser.parse_args(argv)
    root = ROOT

    # submodule と持ち主の表
    missing = [app for app in APPS if not (root / app / "frontend").is_dir()]
    if missing:
        for app in missing:
            print(f"{app}: submodule を取っていません", file=sys.stderr)
        return 2
    try:
        owners, files, skipped = owner_tables(root)
        roots = source_roots(root)
        tables = quest_tables()
    except (ImportError, OSError, ValueError) as error:
        print(
            f"持ち主の表を読めません ({error}). ML-Studio のバックエンドの"
            "環境で, submodule を取ってから動かしてください (cd backend && "
            "uv run python ../scripts/check_names.py)",
            file=sys.stderr,
        )
        return 2
    for module_name in skipped:
        print(f"{module_name} が無いので, その表は見ませんでした")
    try:
        screens, gone = screen_owners(root)
    except (OSError, ValueError) as error:
        print(f"段階の画面のファイルを読めません ({error})", file=sys.stderr)
        return 2
    for value, found in screens.items():
        owners.setdefault(value, []).extend(found)

    # 写しを探し, 許可の一覧の組を除く
    try:
        allowed = read_allowed(Path(__file__).resolve().parent / ALLOW_NAME)
    except (OSError, ValueError) as error:
        print(f"{ALLOW_NAME} を読めません ({error})", file=sys.stderr)
        return 2
    excluded = files | copied_parts(root)
    try:
        copies = find_copies(root, owners, excluded, roots)
    except SyntaxError as error:
        print(error.msg, file=sys.stderr)
        return 2
    except (OSError, UnicodeDecodeError) as error:
        print(f"ソースを読めません ({error})", file=sys.stderr)
        return 2
    # 名前の写しと ML-Quest の表
    try:
        stale = stale_copies(root, tables)
    except (OSError, ValueError) as error:
        print(f"名前の写しを読めません ({error})", file=sys.stderr)
        return 2
    used = {(place, value) for place, _, value, _ in copies}
    shown = [item for item in copies if (item[0], item[2]) not in allowed]
    for place, line, value, owner in shown:
        print(f"{place}:{line}: 「{value}」を手で書いています (持ち主: {owner})")
    unused = sorted(allowed - used)
    for place, value in unused:
        print(f"{ALLOW_NAME} の「{place}: {value}」は使われていません")
    if shown:
        print(
            f"手で書いた名前が {len(shown)} 件あります. 持ち主から受け取る"
            "ように直すか, 理由が言えるものだけ "
            f"scripts/{ALLOW_NAME} に書いてください"
        )
    if unused:
        print(
            f"{ALLOW_NAME} に使われていない行が {len(unused)} 件あります. "
            "消してください"
        )
    if not shown and not unused:
        print("手で書いた名前はありません")
    for message in stale:
        print(message)
    if stale:
        print(
            f"名前の写しが ML-Quest の表と {len(stale)} か所違います. "
            "アプリの ML-Quest を ML-Studio と同じバージョンにそろえ, "
            f"{QUEST_COPY.as_posix()} を GET /api/names と同じ中身に作り直して"
            "ください"
        )
    else:
        print("名前の写しは ML-Quest の表と同じです")
    for message in gone:
        print(message)
    if gone:
        print(
            "ML-Studio の画面の案内が写した名前を, 段階の画面で見つけられない"
            f"所が {len(gone)} 件あります. 案内の写しを段階の画面の今の名前に"
            "直し, SCREEN_OWNERS のファイルと名前も直してください"
        )
    code = 1 if shown or unused or stale or gone else 0

    return code


if __name__ == "__main__":
    sys.exit(main())
