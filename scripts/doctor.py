"""
ML-Studio を入れて起動するのに要るツールを確かめるスクリプト

uv (backend/pyproject.toml の required-version 以上), Node.js 24 以上,
pnpm (frontend/package.json の packageManager のバージョン), git,
待ち受けるポートが使えるかを確かめ, 足りなければ入れ方を 1 行で出して 1 で
終わる. 標準のツールだけで動く (make setup の前でも動くように)
"""
import argparse
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Callable, List, Optional, Tuple

# Node.js の必要な主バージョン
NODE_MAJOR = 24

# 既定のポート (Makefile の PORT と同じ)
DEFAULT_PORT = 8760

# ツールのバージョンを調べる処理の待つ秒数 (corepack がバージョンを取りに
# 行って止まる場合など)
TOOL_TIMEOUT = 15

# ツールのバージョンを調べる処理 (引数の列を渡し, 出力か None を返す)
Runner = Callable[[List[str], Optional[Path]], Optional[str]]


def run_tool(
    args: List[str], cwd: Optional[Path] = None
) -> Optional[str]:
    """
    ツールを動かして標準出力を返す関数

    Parameters
    ----------
    args: List[str]
        コマンドと引数
    cwd: Optional[Path]
        動かす場所

    Returns
    ----------
    output: Optional[str]
        標準出力. 見つからない, 失敗, 時間切れは None
    """
    # corepack がバージョンの取得を尋ねて待たないようにする
    env = dict(os.environ, COREPACK_ENABLE_DOWNLOAD_PROMPT="0")
    try:
        result = subprocess.run(
            args, cwd=cwd, env=env, capture_output=True, text=True,
            timeout=TOOL_TIMEOUT, stdin=subprocess.DEVNULL
        )
    except (OSError, subprocess.SubprocessError):
        return None
    output = result.stdout.strip() if result.returncode == 0 else None

    return output


def parse_version(text: str) -> Optional[Tuple[int, ...]]:
    """
    文章の中の最初のバージョン (1.2.3 の形) を数の組にする関数

    Parameters
    ----------
    text: str
        バージョンを含む文章 (uv 0.13.10 (...), v24.1.0 など)

    Returns
    ----------
    version: Optional[Tuple[int, ...]]
        数の組. 無ければ None
    """
    found = re.search(r"\d+(?:\.\d+)*", text)
    version = (
        tuple(int(part) for part in found.group().split("."))
        if found else None
    )

    return version


def is_mac(system: str) -> bool:
    """
    macOS かを返す関数

    Parameters
    ----------
    system: str
        platform.system() の値

    Returns
    ----------
    mac: bool
        macOS なら True
    """
    return system == "Darwin"


def uv_hint(system: str, missing: bool) -> str:
    """
    uv の入れ方を 1 行で返す関数

    Parameters
    ----------
    system: str
        platform.system() の値
    missing: bool
        無いなら True, バージョンが古いなら False

    Returns
    ----------
    hint: str
        入れ方
    """
    if is_mac(system):
        hint = "brew install uv" if missing else "brew upgrade uv"
    else:
        hint = (
            "curl -LsSf https://astral.sh/uv/install.sh | sh"
            if missing else "uv self update"
        )

    return hint


def node_hint(system: str) -> str:
    """
    Node.js の入れ方を 1 行で返す関数

    Parameters
    ----------
    system: str
        platform.system() の値

    Returns
    ----------
    hint: str
        入れ方
    """
    if is_mac(system):
        hint = (
            f"brew install node@{NODE_MAJOR} を実行し, "
            f"echo 'export PATH=\"$(brew --prefix node@{NODE_MAJOR})/bin:"
            "$PATH\"' >> ~/.zshrc で PATH を通して端末を開き直してください"
        )
    else:
        hint = (
            "https://nodejs.org/ のインストーラか "
            f"nvm install {NODE_MAJOR} で入れてください"
        )

    return hint


def pnpm_hint(version: str) -> str:
    """
    pnpm の入れ方を 1 行で返す関数

    Parameters
    ----------
    version: str
        frontend の packageManager のバージョン

    Returns
    ----------
    hint: str
        入れ方
    """
    hint = (
        f"corepack enable を実行してください (使えなければ npm i -g pnpm@{version})"
    )

    return hint


def required_uv(root: Path) -> str:
    """
    backend/pyproject.toml の uv の必要なバージョンを読む関数

    Parameters
    ----------
    root: Path
        リポジトリのルート

    Returns
    ----------
    version: str
        required-version の下限
    """
    text = (root / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    found = re.search(r'required-version\s*=\s*">=\s*([0-9.]+)"', text)
    if found is None:
        raise ValueError("backend/pyproject.toml に required-version がありません")

    return found.group(1)


def package_manager_version(root: Path) -> str:
    """
    frontend/package.json の packageManager の pnpm のバージョンを読む関数

    Parameters
    ----------
    root: Path
        リポジトリのルート

    Returns
    ----------
    version: str
        pnpm のバージョン
    """
    path = root / "frontend" / "package.json"
    spec = json.loads(path.read_text(encoding="utf-8"))["packageManager"]
    found = re.fullmatch(r"pnpm@([0-9][0-9.]*)(?:\+.*)?", spec)
    if found is None:
        raise ValueError(f"packageManager が pnpm のバージョンではありません: {spec}")

    return found.group(1)


def check_uv(root: Path, system: str, runner: Runner) -> Optional[str]:
    """
    uv を確かめる関数

    Parameters
    ----------
    root: Path
        リポジトリのルート
    system: str
        platform.system() の値
    runner: Runner
        ツールを動かす処理

    Returns
    ----------
    problem: Optional[str]
        直し方の 1 行. 問題が無ければ None
    """
    try:
        need = required_uv(root)
    except (OSError, ValueError) as error:
        return f"backend/pyproject.toml から uv のバージョンを読めません. {error}"
    out = runner(["uv", "--version"], None)
    if out is None:
        return f"uv がありません ({need} 以上が必要です). " + uv_hint(system, True)
    have = parse_version(out)
    if have is None or have < (parse_version(need) or ()):
        return f"uv が古いです (今は {out}, {need} 以上が必要です). " \
            + uv_hint(system, False)

    return None


def check_node(system: str, runner: Runner) -> Optional[str]:
    """
    Node.js を確かめる関数

    Parameters
    ----------
    system: str
        platform.system() の値
    runner: Runner
        ツールを動かす処理

    Returns
    ----------
    problem: Optional[str]
        直し方の 1 行. 問題が無ければ None
    """
    out = runner(["node", "--version"], None)
    if out is None:
        return f"Node.js がありません ({NODE_MAJOR} 以上が必要です). " \
            + node_hint(system)
    have = parse_version(out)
    if have is None or have[0] < NODE_MAJOR:
        return f"Node.js が古いです (今は {out}, " \
            f"{NODE_MAJOR} 以上が必要です). " \
            + node_hint(system)

    return None


def check_pnpm(root: Path, runner: Runner) -> Optional[str]:
    """
    frontend の中で pnpm が packageManager のバージョンで動くかを確かめる関数

    Parameters
    ----------
    root: Path
        リポジトリのルート
    runner: Runner
        ツールを動かす処理

    Returns
    ----------
    problem: Optional[str]
        直し方の 1 行. 問題が無ければ None
    """
    try:
        need = package_manager_version(root)
    except (OSError, ValueError, KeyError) as error:
        return f"frontend/package.json から pnpm のバージョンを読めません. {error!r}"
    out = runner(["pnpm", "--version"], root / "frontend")
    if out is None:
        return f"pnpm が使えません ({need} が必要です). " + pnpm_hint(need)
    have = parse_version(out)
    if have is None or have[0] != parse_version(need)[0]:  # type: ignore
        return f"pnpm のバージョンが違います (今は {out}, {need} が必要です). " \
            + pnpm_hint(need)

    return None


def check_git(root: Path, runner: Runner) -> Optional[str]:
    """
    git があり, submodule を取り出せる場所かを確かめる関数

    Parameters
    ----------
    root: Path
        リポジトリのルート
    runner: Runner
        ツールを動かす処理

    Returns
    ----------
    problem: Optional[str]
        直し方の 1 行. 問題が無ければ None
    """
    if runner(["git", "--version"], None) is None:
        return "git がありません. 入れてください (macOS は xcode-select --install)"
    top = runner(["git", "rev-parse", "--show-toplevel"], root)
    if (
        top is None or Path(top).resolve() != root.resolve()
        or not (root / ".gitmodules").is_file()
    ):
        return (
            "ML-Studio の git のリポジトリではありません (zip で取りましたか). "
            "git clone --recursive https://github.com/victor-von-pooh/"
            "ML-Studio.git で取り直してください"
        )

    return None


def check_port(port: int) -> Optional[str]:
    """
    待ち受けるポートが空いているかを確かめる関数

    Parameters
    ----------
    port: int
        ポート番号

    Returns
    ----------
    problem: Optional[str]
        直し方の 1 行. 空いていれば None
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        # 閉じた直後の TIME_WAIT を使用中と見なさない (uvicorn も同じ設定)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return (
                f"ポート {port} は使われています. 使っている物を止めるか, "
                "PORT=8800 のように別のポートを付けて実行してください "
                "(make serve PORT=8800)"
            )

    return None


def diagnose(
    root: Path, port: Optional[int], system: str, runner: Runner = run_tool,
    tools: bool = True
) -> List[Tuple[str, Optional[str]]]:
    """
    全ての確認を行う関数

    Parameters
    ----------
    root: Path
        リポジトリのルート
    port: Optional[int]
        待ち受けるポート (None なら確かめない)
    system: str
        platform.system() の値
    runner: Runner
        ツールを動かす処理
    tools: bool
        ツール (uv, Node.js, pnpm, git) を確かめるなら True

    Returns
    ----------
    results: List[Tuple[str, Optional[str]]]
        (確認の名前, 直し方の 1 行. 問題が無ければ None) の並び
    """
    results: List[Tuple[str, Optional[str]]] = []
    if tools:
        results += [
            ("uv", check_uv(root, system, runner)),
            ("Node.js", check_node(system, runner)),
            ("pnpm", check_pnpm(root, runner)),
            ("git", check_git(root, runner)),
        ]
    if port is not None:
        results.append((f"ポート {port}", check_port(port)))

    return results


def main() -> int:
    """
    確かめて結果を出す関数

    Parameters
    ----------
    None

    Returns
    ----------
    code: int
        全て通れば 0, 足りない物があれば 1
    """
    parser = argparse.ArgumentParser(description="導入の前の確認")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument(
        "--only", choices=["all", "tools", "port"], default="all",
        help="確かめる範囲 (ツールだけ, ポートだけ)"
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    results = diagnose(
        root, None if args.only == "tools" else args.port,
        platform.system(), tools=args.only != "port"
    )
    for name, problem in results:
        print(f"[OK] {name}" if problem is None else f"[NG] {problem}")
    failed = [name for name, problem in results if problem is not None]
    if failed and shutil.which("brew") is None and is_mac(platform.system()):
        print("brew が無い場合は https://brew.sh/ で先に入れてください")
    code = 1 if failed else 0
    if failed:
        print("上の [NG] を直してから, もう一度実行してください (ツールは make doctor で確かめられます)")
    else:
        print("問題は見つかりませんでした")

    return code


if __name__ == "__main__":
    sys.exit(main())
