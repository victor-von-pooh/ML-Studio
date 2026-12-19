"""
リポジトリの文書とファイルの決まりを確かめるスクリプト

CLAUDE.md の触れてよいリポジトリの一覧に無いリポジトリの名前, 手元の
環境の絶対パスを見つけたら, 場所を出して 1 で終わる
"""
import re
import subprocess
import sys
from pathlib import Path

# リポジトリの名前らしい語. 大文字の ML に - か _ が続く語と, パッケージ名
# の形の小文字の ml_ で始まる語 (小文字の ml- は画面のクラス名 ml-auto など
# と取り違えるので探さない. 後ろに _ が続く環境変数のような語も除く).
# 語の境は ASCII の字だけで見て, 日本語に続けて書いた名前も拾う.
# 比べるときは名前の形をそろえる
REPO_NAME = re.compile(
    r"\bML[-_][A-Za-z]+\b(?!_)|\bml_[a-z]+\b(?!_)", re.ASCII
)

# 手元の環境の絶対パス (URL の中の /home/ などは対象外)
LOCAL_PATH = re.compile(
    r"(^|[^:/a-zA-Z.])(/Users/|/home/|/private/(tmp|var)/|/Volumes/)"
    r"|[A-Z]:\\Users"
)


def name_key(name: str) -> str:
    """
    リポジトリの名前を, 大文字小文字と - と _ の違いを除いた形にする関数

    Parameters
    ----------
    name: str
        名前

    Returns
    ----------
    key: str
        小文字で, - と _ を除いた形
    """
    # 小文字にして区切りを除いた形
    key = name.lower().replace("-", "").replace("_", "")

    return key


def allowed_repos(root: Path) -> set[str]:
    """
    CLAUDE.md の触れてよいリポジトリの一覧を読む関数

    Parameters
    ----------
    root: Path
        リポジトリのルート

    Returns
    ----------
    names: set[str]
        一覧のリポジトリの名前 (name_key の形)

    Raises
    ----------
    ValueError
        CLAUDE.md に一覧 (「(今は ...)」) が無い場合
    """
    # 「(今は A, B, ...)」の括弧の中
    text = (root / "CLAUDE.md").read_text(encoding="utf-8")
    found = re.search(r"\(今は ([^)]*)\)", text)
    if found is None:
        raise ValueError("CLAUDE.md にリポジトリの一覧がありません")
    names = {name_key(name.strip()) for name in found.group(1).split(",")}

    return names


def tracked_files(root: Path) -> list[Path]:
    """
    git の管理下のファイルを返す関数

    Parameters
    ----------
    root: Path
        リポジトリのルート

    Returns
    ----------
    files: list[Path]
        管理下のファイル (submodule の中は含まない)
    """
    # git ls-files の並び
    listed = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True,
        check=True
    ).stdout.splitlines()
    files = [root / name for name in listed if (root / name).is_file()]

    return files


def text_errors(root: Path, names: set[str]) -> list[str]:
    """
    一覧に無いリポジトリの名前と手元のパスを探す関数

    Parameters
    ----------
    root: Path
        リポジトリのルート
    names: set[str]
        触れてよいリポジトリの名前 (name_key の形)

    Returns
    ----------
    errors: list[str]
        見つけた場所と中身 (このスクリプトの決まりの定義は除く)
    """
    # 文字として読めるファイルの行ごと
    errors = []
    for path in tracked_files(root):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        place = path.relative_to(root)
        for number, line in enumerate(lines, 1):
            for word in REPO_NAME.findall(line):
                if name_key(word) not in names:
                    errors.append(
                        f"{place}:{number}: 一覧に無いリポジトリ {word}"
                    )
            if place.parts[0] != "scripts" and LOCAL_PATH.search(line):
                errors.append(f"{place}:{number}: 手元の環境の絶対パス")

    return errors


def main() -> int:
    """
    決まりを全て確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    code: int
        崩れが無ければ 0, あれば 1
    """
    # 一覧, 名前とパスの順
    root = Path(__file__).resolve().parent.parent
    errors = text_errors(root, allowed_repos(root))
    for error in errors:
        print(error)
    code = 1 if errors else 0

    return code


if __name__ == "__main__":
    sys.exit(main())
