"""
ML-Studio の環境に足す extra の名前を確かめるスクリプト

make extras (make setup EXTRAS=...) が, 渡した extra が
ML-CreateArchitecture の extra (外部のライブラリの部品の extra. project
を除く) にあり, 実際に入れる ML-ModelControl の同じ名前の extra にも
あるかを確かめるのに使う (片方だけにある名前は, uv が警告だけを出して
何も入れずに通るため). ML-Studio の環境の Python で動かし, 入っている 2 つの
パッケージの Provides-Extra を読む (名前の一覧を 2 か所に書かないため).
project は ML-Studio が既定で入れる extra なので, 渡してもエラーにしない
(ML-CreateArchitecture が出す単独の起動での入れ方をそのまま使えるように
するため. 入れ直す対象から外すのは Makefile). 名前が無いか知らない名前が
あれば, 選べる名前を出して 1 で終わる.
--list を渡すと選べる名前を出して 0 で終わる (make extras-list).
--installed を渡すと, 今の環境に足した extra の名前を出して 0 で終わる
(make update が, 切り替えた後に入れ直すため)
"""
import re
import sys
import tomllib
from collections.abc import Iterable
from importlib.metadata import PackageNotFoundError, distributions, metadata
from pathlib import Path

# 段階のアプリと, 実際に extra を入れるライブラリの名前
APP = "ml-createarchitecture"
LIBRARY = "ml-modelcontrol"

# ML-Studio が既定で入れる extra (選べる名前の一覧から外し, 渡しても
# エラーにしない)
DEFAULT_EXTRA = "project"

# 選べる名前を出す目印
LIST_FLAG = "--list"

# 今の環境に足した extra の名前を出す目印
INSTALLED_FLAG = "--installed"

# ML-Studio の環境の lock (既定で入るパッケージの一覧)
LOCK = Path(__file__).resolve().parent.parent / "backend" / "uv.lock"

# Requires-Dist の頭のパッケージの名前と, extra の印
REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
EXTRA_MARKER = re.compile(r"""extra\s*==\s*["']([^"']+)["']""")


def provided_extras(name: str) -> list[str]:
    """
    入っているパッケージの extra の名前を返す関数

    Parameters
    ----------
    name: str
        パッケージの名前

    Returns
    ----------
    extras: list[str]
        パッケージの情報の Provides-Extra の並び
    """
    # 入っているパッケージの情報
    extras = metadata(name).get_all("Provides-Extra") or []

    return extras


def known_extras() -> list[str]:
    """
    ML-Studio の環境に足せる extra の名前を返す関数

    Parameters
    ----------
    None

    Returns
    ----------
    extras: list[str]
        ML-CreateArchitecture と ML-ModelControl の両方にある extra の
        名前の並び (project を除く)
    """
    # 段階のアプリの extra のうち, ライブラリにもあるもの
    library = set(provided_extras(LIBRARY))
    extras = [
        extra for extra in provided_extras(APP)
        if extra != DEFAULT_EXTRA and extra in library
    ]

    return extras


def normalize(name: str) -> str:
    """
    パッケージの名前を比べられる形にそろえる関数

    Parameters
    ----------
    name: str
        パッケージの名前

    Returns
    ----------
    normalized: str
        小文字にし, 「-」「_」「.」の続きを「-」1 つにした名前
    """
    normalized = re.sub(r"[-_.]+", "-", name).lower()

    return normalized


def extra_requirements(requires: Iterable[str]) -> dict[str, list[str]]:
    """
    Requires-Dist の並びを, extra ごとのパッケージの名前に分ける関数

    Parameters
    ----------
    requires: Iterable[str]
        Requires-Dist の並び (timm>=1.0; extra == "timm" など)

    Returns
    ----------
    names: dict[str, list[str]]
        extra の名前ごとの, そろえたパッケージの名前の並び (extra の印が
        無いものは入れない)
    """
    names: dict[str, list[str]] = {}
    for line in requires:
        extra = EXTRA_MARKER.search(line)
        package = REQUIREMENT.match(line)
        if extra is None or package is None:
            continue
        names.setdefault(extra[1], []).append(normalize(package[1]))

    return names


def pick_installed(
    known: list[str],
    names: dict[str, list[str]],
    present: set[str],
    locked: set[str],
) -> list[str]:
    """
    今の環境に足した extra を選ぶ関数

    extra のパッケージが全て入っていて, そのうち 1 つでも lock に無い
    (make setup の uv sync では入らない) ものを, 足した extra とみなす

    Parameters
    ----------
    known: list[str]
        ML-Studio の環境に足せる extra の名前
    names: dict[str, list[str]]
        extra の名前ごとの, そろえたパッケージの名前
    present: set[str]
        環境に入っているパッケージの, そろえた名前
    locked: set[str]
        lock にあるパッケージの, そろえた名前

    Returns
    ----------
    extras: list[str]
        足した extra の名前の並び (known の順)
    """
    extras = [
        extra for extra in known
        if names.get(extra)
        and all(name in present for name in names[extra])
        and any(name not in locked for name in names[extra])
    ]

    return extras


def installed_extras() -> list[str]:
    """
    今の ML-Studio の環境に足した extra の名前を返す関数

    Parameters
    ----------
    None

    Returns
    ----------
    extras: list[str]
        足した extra の名前の並び
    """
    with LOCK.open("rb") as file:
        lock = tomllib.load(file)
    locked = {normalize(package["name"]) for package in lock["package"]}
    present = {
        normalize(found.metadata["Name"] or "") for found in distributions()
    }
    requires = metadata(LIBRARY).get_all("Requires-Dist") or []
    extras = pick_installed(
        known_extras(), extra_requirements(requires), present, locked
    )

    return extras


def main() -> int:
    """
    渡した extra の名前を確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    code: int
        全て選べる名前か既定の extra か, 名前の一覧か足した extra を出した場合は
        0, ML-Studio の
        環境が無いか, 名前が無いか知らない名前があれば 1
    """
    # ML-Studio の環境が無い場合と, 一覧を出す場合と, 名前が無い場合と, 知らない
    # 名前がある場合
    chosen = sys.argv[1:]
    try:
        known = known_extras()
    except PackageNotFoundError:
        print("ML-Studio の環境がありません. 先に make setup を実行してください")
        return 1
    if chosen == [LIST_FLAG]:
        print(" ".join(known))
        return 0
    if chosen == [INSTALLED_FLAG]:
        print(" ".join(installed_extras()))
        return 0
    unknown = [
        extra for extra in chosen
        if extra != DEFAULT_EXTRA and extra not in known
    ]
    choices = f"選べる extra: {' '.join(known)}"
    if not chosen:
        print(f"EXTRAS に extra を書いてください (make extras-list). {choices}")
        return 1
    if unknown:
        print(f"知らない extra です: {' '.join(unknown)}. {choices}")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
