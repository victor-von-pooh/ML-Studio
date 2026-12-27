"""
5 つのアプリの画面の共通の部品と, 画面で使わない語の表が, ML-Studio の正の
ファイルのコピーかを確かめるスクリプト

ML-Studio の parts/ の正のファイルと, 載せた各アプリの
frontend/src/components/ の同じ名前のコピーを SHA-256 で比べ, 合う, 違う,
無いをアプリとファイルごとに出す. 違うときは差の行の数も出す.

画面で使わない語の表の正 parts/screen-words.json も, 各アプリの
backend/tests/screen_words.json と frontend/src/screenWords.json のコピーと
同じ形で比べる. ライブラリ (ML-Quest, ML-EDA, ML-Inference, ML-Found) は
ML-Studio の submodule に無いので, --libraries DIR を渡したときだけ
DIR/<ライブラリ>/tests/screen_words.json を比べる. アプリの語の表のコピーが
無いときは差に数える (5 つのアプリはコピーを置いているので, 語の表を使わなく
なったアプリに気付くため). ライブラリのコピーが無いときは「まだコピーして
いません」と出すだけで, --strict でも差に数えない (コピーを置いていない
ライブラリがあるため). コピーが正と違うときは部品と同じく差に数える.

段階の名前と段階の状態の名前の正 parts/stage-names.json も, ML-Studio の
画面 (frontend/src/stage-names.json) と backend (backend/src/ml_studio/
stage_names.json) のコピーと比べる. この 2 つは無ければ差に数える. 各アプリの
frontend/src/components/stage-names.json は, 無いときは「まだコピーして
いません」と出すだけにし, 違うときは差に数える.

想定外のエラーの固定の文の正 parts/unexpected-messages.json も, 各アプリの
backend/tests/unexpected_messages.json のコピーと比べる (各アプリのテストが
コピーと unexpected.py の文が同じかを確かめる). 無いときは「まだコピーして
いません」と出すだけにし, 違うときは差に数える.

Finder のダイアログを開く処理の正 parts/finder.py とボタンの正
parts/finder-buttons.tsx も, Finder を使う 3 つのアプリ (問題の設定, データの
分析, 推論の段階) のコピー (backend/src/<パッケージ>/finder.py と
frontend/src/components/finder-buttons.tsx) と比べる. 無いときも違うときも
差に数える (Finder を使わなくなったアプリに気付くため).

数値の配列の表示の正 parts/array-view.tsx と parts/array-view-utils.ts も, 使う 2 つの
アプリ (データの分析と推論の段階) のコピー (frontend/src/components/ の同じ名前)
と比べる. コピーが無いときは「まだコピーしていません」と出すだけにし (アプリに
順に入れるため), 違うときは差に数える.

既定は差を出すだけで 0 で終わり, --strict を付けると差があるときに 1 で
終わる. 正のファイルが無いときは 2 で終わる. submodule を取ってから
(git submodule update --init) 動かす
"""
import argparse
import difflib
import hashlib
import sys
from pathlib import Path

# ML-Studio の正のファイルの保存場所と名前, 各アプリのコピーの保存場所
# (アプリのルートから)
CANON_DIR = Path("parts")
NAMES = ("common.tsx", "common-utils.ts")
COPY_DIR = Path("frontend") / "src" / "components"

# 画面で使わない語の表の正の名前と, コピーの置き場所 (アプリとライブラリの
# ルートから)
WORDS_NAME = "screen-words.json"
APP_WORD_COPIES = (
    Path("backend") / "tests" / "screen_words.json",
    Path("frontend") / "src" / "screenWords.json",
)
LIBRARY_WORD_COPY = Path("tests") / "screen_words.json"

# 想定外のエラーの固定の文の正の名前と, 各アプリのコピー (アプリのルートから)
UNEXPECTED_NAME = "unexpected-messages.json"
APP_UNEXPECTED_COPY = Path("backend") / "tests" / "unexpected_messages.json"

# 段階の名前と段階の状態の名前の正の名前と, ML-Studio 自身のコピー (リポジトリ
# のルートから) と, 各アプリのコピー (アプリのルートから)
STAGE_NAMES_NAME = "stage-names.json"
STUDIO_STAGE_COPIES = (
    Path("frontend") / "src" / "stage-names.json",
    Path("backend") / "src" / "ml_studio" / "stage_names.json",
)
APP_STAGE_COPY = COPY_DIR / STAGE_NAMES_NAME

# Finder の処理とボタンの正の名前と, それを使うアプリごとのコピー
# (アプリのルートから)
FINDER_NAMES = ("finder.py", "finder-buttons.tsx")
FINDER_COPIES = {
    app: (
        Path("backend") / "src" / package / "finder.py",
        COPY_DIR / "finder-buttons.tsx",
    )
    for app, package in (
        ("ML-Pathfinder", "ml_pathfinder"),
        ("ML-Fathom", "ml_fathom"),
        ("ML-Provide", "ml_provide"),
    )
}

# 数値の配列の表示の正の名前と, それを使うアプリ (コピーは各アプリの COPY_DIR に置く)
ARRAY_NAMES = ("array-view.tsx", "array-view-utils.ts")
ARRAY_APPS = ("ML-Fathom", "ML-Provide")

# 語の表をコピーするライブラリ (ML-Studio の submodule に無い)
LIBRARIES = ("ML-Quest", "ML-EDA", "ML-Inference", "ML-Found")

# 載せた 5 つのアプリ (段階の並び)
APPS = (
    "ML-Pathfinder",
    "ML-Fathom",
    "ML-CreateArchitecture",
    "ML-Dashboard",
    "ML-Provide",
)


def digest(path: Path) -> str:
    """
    ファイルの SHA-256 を返す関数

    Parameters
    ----------
    path: Path
        ファイル

    Returns
    ----------
    value: str
        16 進の SHA-256
    """
    # 中身のバイト列のハッシュ
    value = hashlib.sha256(path.read_bytes()).hexdigest()

    return value


def changed_lines(canon: Path, copy: Path) -> int:
    """
    正とコピーの差の行の数を返す関数

    Parameters
    ----------
    canon: Path
        ML-Studio の正のファイル
    copy: Path
        アプリのコピー

    Returns
    ----------
    count: int
        unified diff の足した行と消した行の数
    """
    # 見出しの行 (--- と +++) を除いた差の行
    diff = difflib.unified_diff(
        canon.read_text(encoding="utf-8").splitlines(),
        copy.read_text(encoding="utf-8").splitlines(),
        lineterm="",
    )
    count = sum(
        1 for line in diff
        if line[:1] in "+-" and not line.startswith(("---", "+++"))
    )

    return count


def report(root: Path) -> list[str]:
    """
    アプリとファイルごとの比べの結果を作る関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート

    Returns
    ----------
    differences: list[str]
        正と違うかコピーの無い所の説明 (合う所は含まない)
    """
    # 正のハッシュと, アプリとファイルごとの比べ
    differences = []
    for name in NAMES:
        canon = root / CANON_DIR / name
        expected = digest(canon)
        print(f"{CANON_DIR / name}: {expected[:12]}")
        for app in APPS:
            copy = root / app / COPY_DIR / name
            place = COPY_DIR / name
            if not (root / app / "frontend").is_dir():
                line = f"{app}: submodule を取っていません"
            elif not copy.is_file():
                line = f"{app}: {place} がありません"
            elif digest(copy) != expected:
                line = (
                    f"{app}: {place} が正と違います "
                    f"({changed_lines(canon, copy)} 行)"
                )
            else:
                print(f"{app}: {place} は合っています")
                continue
            print(line)
            differences.append(line)

    return differences


def compare_word_copy(
    canon: Path, copy: Path, label: str, differences: list[str],
    required: bool
) -> None:
    """
    正のファイルの 1 つのコピーを正と比べて結果を出す関数

    Parameters
    ----------
    canon: Path
        ML-Studio の表の正
    copy: Path
        アプリかライブラリのコピー
    label: str
        結果の行の先頭に出す, コピーの場所の名前
    differences: list[str]
        差の説明を足す先
    required: bool
        コピーが無いときも差に数えるか (アプリは数え, ライブラリは数えない)

    Returns
    ----------
    None
    """
    # コピーが無い, 違う, 合うの 3 つ
    if not copy.is_file() and required:
        line = f"{label} がありません (正をコピーしてください)"
        print(line)
        differences.append(line)
    elif not copy.is_file():
        print(f"{label} はまだコピーしていません")
    elif digest(copy) != digest(canon):
        line = f"{label} が正と違います ({changed_lines(canon, copy)} 行)"
        print(line)
        differences.append(line)
    else:
        print(f"{label} は合っています")


def report_words(root: Path, libraries: Path | None) -> list[str]:
    """
    語の表のコピーの比べの結果を作る関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート
    libraries: Path | None
        ライブラリのリポジトリを並べたディレクトリ (None なら比べない)

    Returns
    ----------
    differences: list[str]
        正と違うコピー, アプリの無いコピー, 取っていない submodule と
        ライブラリの説明
    """
    # 正のハッシュと, アプリごとの 2 つのコピー
    differences: list[str] = []
    canon = root / CANON_DIR / WORDS_NAME
    print(f"{CANON_DIR / WORDS_NAME}: {digest(canon)[:12]}")
    for app in APPS:
        if not (root / app / "frontend").is_dir():
            line = f"{app}: submodule を取っていません"
            print(line)
            differences.append(line)
            continue
        for place in APP_WORD_COPIES:
            compare_word_copy(
                canon, root / app / place, f"{app}: {place}", differences,
                True
            )

    # 渡されたときだけ, ライブラリのコピー
    if libraries is None:
        return differences
    for library in LIBRARIES:
        if not (libraries / library).is_dir():
            line = f"{library}: {libraries / library} がありません"
            print(line)
            differences.append(line)
            continue
        compare_word_copy(
            canon,
            libraries / library / LIBRARY_WORD_COPY,
            f"{library}: {LIBRARY_WORD_COPY}",
            differences,
            False,
        )

    return differences


def report_stage_names(root: Path) -> list[str]:
    """
    段階の名前の表のコピーの比べの結果を作る関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート

    Returns
    ----------
    differences: list[str]
        正と違うコピーと, ML-Studio 自身の無いコピーの説明
    """
    # 正のハッシュと, ML-Studio 自身のコピー (無ければ差に数える)
    differences: list[str] = []
    canon = root / CANON_DIR / STAGE_NAMES_NAME
    print(f"{CANON_DIR / STAGE_NAMES_NAME}: {digest(canon)[:12]}")
    for place in STUDIO_STAGE_COPIES:
        compare_word_copy(
            canon, root / place, f"ML-Studio: {place}", differences, True
        )

    # 各アプリのコピー (取っていない submodule は report が数えるので飛ばす)
    for app in APPS:
        if not (root / app / "frontend").is_dir():
            continue
        compare_word_copy(
            canon, root / app / APP_STAGE_COPY, f"{app}: {APP_STAGE_COPY}",
            differences, False
        )

    return differences


def report_unexpected(root: Path) -> list[str]:
    """
    想定外のエラーの固定の文のコピーの比べの結果を作る関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート

    Returns
    ----------
    differences: list[str]
        正と違うコピーの説明 (無いコピーは数えない)
    """
    # 正のハッシュと, 各アプリのコピー (取っていない submodule は report が
    # 数えるので飛ばす. 無いコピーは, アプリに順に入れるので数えない)
    differences: list[str] = []
    canon = root / CANON_DIR / UNEXPECTED_NAME
    print(f"{CANON_DIR / UNEXPECTED_NAME}: {digest(canon)[:12]}")
    for app in APPS:
        if not (root / app / "frontend").is_dir():
            continue
        compare_word_copy(
            canon, root / app / APP_UNEXPECTED_COPY,
            f"{app}: {APP_UNEXPECTED_COPY}", differences, False
        )

    return differences


def report_finder(root: Path) -> list[str]:
    """
    Finder の処理とボタンのコピーの比べの結果を作る関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート

    Returns
    ----------
    differences: list[str]
        正と違うコピーと無いコピーの説明
    """
    # 正のハッシュと, Finder を使うアプリのコピー (取っていない submodule は
    # report が数えるので飛ばす)
    differences: list[str] = []
    for name in FINDER_NAMES:
        canon = root / CANON_DIR / name
        print(f"{CANON_DIR / name}: {digest(canon)[:12]}")
    for app, places in FINDER_COPIES.items():
        if not (root / app / "frontend").is_dir():
            continue
        for name, place in zip(FINDER_NAMES, places):
            compare_word_copy(
                root / CANON_DIR / name, root / app / place,
                f"{app}: {place}", differences, True
            )

    return differences


def report_array(root: Path) -> list[str]:
    """
    数値の配列の表示のコピーの比べの結果を作る関数

    Parameters
    ----------
    root: Path
        ML-Studio のリポジトリのルート

    Returns
    ----------
    differences: list[str]
        正と違うコピーの説明 (無いコピーは数えない)
    """
    # 正のハッシュと, 使うアプリのコピー (取っていない submodule は report が
    # 数えるので飛ばす. 無いコピーは, アプリに順に入れるので数えない)
    differences: list[str] = []
    for name in ARRAY_NAMES:
        canon = root / CANON_DIR / name
        print(f"{CANON_DIR / name}: {digest(canon)[:12]}")
    for app in ARRAY_APPS:
        if not (root / app / "frontend").is_dir():
            continue
        for name in ARRAY_NAMES:
            place = COPY_DIR / name
            compare_word_copy(
                root / CANON_DIR / name, root / app / place,
                f"{app}: {place}", differences, False
            )

    return differences


def main(argv: list[str] | None = None) -> int:
    """
    5 つのアプリのコピーを比べる関数

    Parameters
    ----------
    argv: list[str] | None
        引数 (None ならコマンドラインの引数)

    Returns
    ----------
    code: int
        正のファイルが無ければ 2, --strict のときに差があれば 1, 他は 0
    """
    # 引数 (知らない引数は argparse が 2 で止める) と正のファイルの有無
    parser = argparse.ArgumentParser(
        description=(
            "各アプリの共通の部品と語の表のコピーを ML-Studio の正と比べる"
        )
    )
    parser.add_argument(
        "--strict", action="store_true", help="差があれば 1 で終わる"
    )
    parser.add_argument(
        "--libraries",
        type=Path,
        metavar="DIR",
        help="語の表のコピーを比べるライブラリのリポジトリを並べたディレクトリ",
    )
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    missing = [
        name for name in (
            *NAMES, WORDS_NAME, STAGE_NAMES_NAME, UNEXPECTED_NAME,
            *FINDER_NAMES, *ARRAY_NAMES
        )
        if not (root / CANON_DIR / name).is_file()
    ]
    if missing:
        for name in missing:
            print(f"正のファイル {CANON_DIR / name} がありません",
                  file=sys.stderr)
        return 2

    # 差の報告と, 落とすかどうか
    differences = (
        report(root)
        + report_words(root, args.libraries)
        + report_stage_names(root)
        + report_unexpected(root)
        + report_finder(root)
        + report_array(root)
    )
    code = 1 if args.strict and differences else 0

    return code


if __name__ == "__main__":
    sys.exit(main())
