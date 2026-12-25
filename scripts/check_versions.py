"""
ML-Studio の木の中の共通のライブラリが, 1 つのバージョンにそろっているかを
確かめるスクリプト

submodule の中の submodule と, 載せた各アプリが git の依存で直に持つライブラリの
lock から, ライブラリごとのバージョンを集める. 同じライブラリに違うバージョンが
あれば, 場所とバージョンを出して 1 で終わる. 1 つの環境でどのバージョンが動いて
いるかを分かるようにするため. submodule を取ってから (git submodule update
--init --recursive), Python 3.11 以上 (tomllib) で動かす
"""
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import tomllib

# git submodule status の行 (目印, コミット, パス, 名前の付いたバージョン).
# 目印は空白 (記録と同じ), - (取っていない), + (記録と違う), U (衝突)
STATUS_ROW = re.compile(r"^([ +\-U])([0-9a-f]{40}) (.+?)(?: \(.*\))?$")

# 目印ごとの崩れの説明 (空白の目印は崩れでない)
FLAG_ERRORS = {
    "-": "取っていません (git submodule update --init --recursive)",
    "+": "記録したバージョンと取り出したバージョンが違います (git submodule update "
    "--recursive)",
    "U": "衝突しています",
}


def submodule_versions(root: Path) -> list[tuple[str, str, str]]:
    """
    submodule の中の submodule までの, パスとバージョンの並びを返す関数

    Parameters
    ----------
    root: Path
        リポジトリのルート

    Returns
    ----------
    found: list[tuple[str, str, str]]
        目印, パス, バージョン (コミット) の組の並び
    """
    # 取っていない submodule の中には入らないので, 目印も返して崩れにする
    output = subprocess.run(
        ["git", "submodule", "status", "--recursive"], cwd=root,
        capture_output=True, text=True, check=True
    ).stdout
    found = []
    for line in output.splitlines():
        matched = STATUS_ROW.match(line)
        if matched:
            found.append(
                (matched.group(1), matched.group(3), matched.group(2))
            )

    return found


def package_key(name: str) -> str:
    """
    パッケージ名を, 小文字と - だけの形にそろえる関数

    Parameters
    ----------
    name: str
        パッケージ名 (pyproject.toml の書き方のまま)

    Returns
    ----------
    key: str
        uv.lock と同じ形の名前
    """
    key = re.sub(r"[-_.]+", "-", name).lower()

    return key


def library_name(url: str) -> str:
    """
    git の URL から, ライブラリの名前 (リポジトリの名前) を取る関数

    Parameters
    ----------
    url: str
        git の URL (末尾の .git と # の後ろのバージョンは無くてよい)

    Returns
    ----------
    name: str
        リポジトリの名前 (大文字小文字は URL のまま)
    """
    name = url.split("#")[0].split("?")[0].rstrip("/").rsplit("/", 1)[-1]
    name = name.removesuffix(".git")

    return name


def read_toml(path: Path, root: Path) -> tuple[dict[str, Any], list[str]]:
    """
    TOML のファイルを読む関数

    Parameters
    ----------
    path: Path
        読むファイル
    root: Path
        崩れの場所を書くときの基準のディレクトリ

    Returns
    ----------
    data: dict[str, Any]
        読んだ中身 (読めなければ空)
    errors: list[str]
        読めない理由の説明の並び
    """
    # 壊れたファイルも場所付きの 1 行の崩れ (traceback で落とさないため)
    try:
        data: dict[str, Any] = tomllib.loads(
            path.read_text(encoding="utf-8")
        )
    except (OSError, tomllib.TOMLDecodeError) as error:
        return {}, [f"{path.relative_to(root)}: 読めません ({error})"]

    return data, []


def git_sources(project: dict[str, Any]) -> dict[str, str]:
    """
    pyproject.toml の tool.uv.sources から, git の依存を集める関数

    Parameters
    ----------
    project: dict[str, Any]
        pyproject.toml の中身

    Returns
    ----------
    direct: dict[str, str]
        そろえたパッケージ名からライブラリの名前への対応
    """
    # 1 つの書き方と, marker ごとの並びの書き方の両方
    sources = project.get("tool", {}).get("uv", {}).get("sources", {})
    direct: dict[str, str] = {}
    for package, source in sources.items():
        entries = source if isinstance(source, list) else [source]
        for entry in entries:
            if isinstance(entry, dict) and "git" in entry:
                direct[package_key(package)] = library_name(entry["git"])

    return direct


def lock_versions(
    app: Path, root: Path
) -> tuple[list[tuple[str, str]], list[str]]:
    """
    アプリが git の依存で直に持つライブラリの, lock のバージョンを読む関数

    Parameters
    ----------
    app: Path
        段階のアプリのディレクトリ (backend/pyproject.toml と
        backend/uv.lock を持つ)
    root: Path
        ML-Studio のリポジトリのルート (崩れの場所の基準)

    Returns
    ----------
    found: list[tuple[str, str]]
        ライブラリの名前と lock のバージョン (コミット) の組の並び (同じ名前の
        パッケージが lock に複数あれば全て)
    errors: list[str]
        読めない pyproject.toml と lock の説明の並び
    """
    # pyproject.toml の git の依存 (無ければ見ない)
    project_file = app / "backend" / "pyproject.toml"
    if not project_file.is_file():
        return [], []
    project, errors = read_toml(project_file, root)
    direct = git_sources(project)
    if not direct:
        return [], errors

    # uv.lock の同じ名前のパッケージの git のバージョン (# の後ろ)
    lock = app / "backend" / "uv.lock"
    if not lock.is_file():
        return [], errors + [f"{lock.relative_to(root)}: ありません"]
    locked, lock_errors = read_toml(lock, root)
    errors += lock_errors
    found: list[tuple[str, str]] = []
    for package, name in sorted(direct.items()):
        urls = [
            entry.get("source", {}).get("git", "")
            for entry in locked.get("package", [])
            if package_key(entry.get("name", "")) == package
        ]
        if not urls or any("#" not in url for url in urls):
            errors.append(
                f"{lock.relative_to(root)}: {package} の git のバージョンが"
                "ありません"
            )
            continue
        found += [(name, url.rsplit("#", 1)[1]) for url in urls]

    return found, errors


def version_errors(root: Path) -> list[str]:
    """
    同じライブラリなのにバージョンが違う submodule と lock を探す関数

    Parameters
    ----------
    root: Path
        リポジトリのルート

    Returns
    ----------
    errors: list[str]
        崩れの説明の並び
    """
    # 全ての submodule の目印と, 段階のアプリの中のライブラリのバージョン
    # (ML-Studio の直下の段階のアプリのバージョンは ML-Studio が選ぶので比べ
    # ない). 名前は大文字小文字を除いて比べる (GitHub の URL は区別しないため)
    errors: list[str] = []
    places: dict[str, list[tuple[str, str]]] = {}
    statuses = submodule_versions(root)
    for flag, path, commit in statuses:
        if flag in FLAG_ERRORS:
            errors.append(f"{path}: {FLAG_ERRORS[flag]}")
            continue
        if "/" in path:
            name = Path(path).name.lower()
            places.setdefault(name, []).append((path, commit))

    # ML-Studio の直下の段階のアプリが git の依存で直に持つライブラリの lock の
    # バージョン
    apps = [
        path for flag, path, _ in statuses
        if "/" not in path and flag not in FLAG_ERRORS
    ]
    for app in apps:
        found, lock_errors = lock_versions(root / app, root)
        errors.extend(lock_errors)
        for library, commit in found:
            place = f"{app}/backend/uv.lock の {library}"
            places.setdefault(library.lower(), []).append((place, commit))

    # 同じライブラリに 2 つ以上のバージョンがあれば, 全ての場所を出す
    for name in sorted(places):
        commits = {commit for _, commit in places[name]}
        if len(commits) < 2:
            continue
        for place, commit in places[name]:
            errors.append(
                f"{place}: {commit[:7]} (同じライブラリに {len(commits)} 通りの"
                "バージョンがあります)"
            )

    return errors


def main() -> int:
    """
    共通のライブラリのバージョンを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    code: int
        ずれが無ければ 0, あれば 1
    """
    # 崩れを全て出して終わる
    root = Path(__file__).resolve().parent.parent
    errors = version_errors(root)
    for error in errors:
        print(error)
    code = 1 if errors else 0

    return code


if __name__ == "__main__":
    sys.exit(main())
