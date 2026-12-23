"""
取り込む側のリポジトリの submodule と git の依存を, 取り込まれる側の
main の最新のコミットに更新し, 検査とテストが通れば PR を作るスクリプト

docs/DESIGN.md の「取り込みのスクリプト」に流れを書く. 標準の Python
3.11 以上 (tomllib) で動かす. git, gh, uv を呼ぶ所は Shell で差し替え
られる (テストのため)
"""
import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import tomllib

# 更新するものの種類 (submodule, tool.uv.sources の git の依存, pyproject の
# 依存の並びに「@ git+URL@<コミット>」で書いた固定, lock にだけある間接の依存)
SUBMODULE = "submodule"
GIT_SOURCE = "git の依存"
PINNED = "pyproject の固定"
INDIRECT = "間接の依存"

# 間接の依存を固定しているライブラリの名前が lock から分からないときの言い方
HOLDER = "間にあるライブラリ"

# pyproject の依存の並びの「名前[extra] @ git+URL@<コミット>」の 1 つ (後ろ
# の環境の条件や #subdirectory は見ない. URL は最後の @ の前まで)
PINNED_LINE = re.compile(
    r"^\s*([A-Za-z0-9_.-]+)\s*(?:\[[^\]]*\])?\s*@\s*git\+(\S+)"
    r"@([0-9a-fA-F]{7,40})(?![\w.-])"
)

# ML-Studio のルート (取り込む側のリポジトリを, その親の下で名前で探す)
STUDIO_ROOT = Path(__file__).resolve().parent.parent

# lock を作るときに求める uv のバージョン (CI と同じ)
UV_VERSION = "0.13.10"

# 取り込まれる側の更新先のブランチ
BRANCH = "main"

# 共同作者の行を渡す環境変数 (--co-author の既定. どちらも無ければ共同作者の行は付けない)
CO_AUTHOR_ENV = "BUMP_CO_AUTHOR"
CO_AUTHOR_PREFIX = "Co-Authored-By:"

# PR の本文の末尾
PR_FOOTER = (
    "🤖 Generated with [Claude Code](https://claude.com/claude-code)"
)

# PR を作った直後に CI の結果がまだ無いときに試し直す回数と間隔 (秒)
CHECKS_RETRIES = 6
CHECKS_INTERVAL = 10.0

# DESIGN.md の「共通のライブラリのバージョン」の表の行
TABLE_HEADING = "### 共通のライブラリのバージョン"
TABLE_ROW = re.compile(r"^(\| (ML-[A-Za-z]+) \| `)([0-9a-f]{7,40})(` \|.*)$")

# e2e の画面の操作 (locator) の待ちの上限 (ミリ秒). 欄が見つからないときに 1 本ごとに
# 長く待たないよう, スクリプトから渡す (CI と playwright.config の既定は変えない)
E2E_ACTION_TIMEOUT_MS = 30_000

# Playwright のログの, 落ちたテストの見出しと, 止まった操作と spec の行
PLAYWRIGHT_FAILURE = re.compile(r"^\s*\d+\) (\[\w+\] › .+?)[\s─]*$")
PLAYWRIGHT_LOCATOR = re.compile(
    r"^\s*(?:Locator:|- waiting for)\s+(\S.*?)\s*$"
)
PLAYWRIGHT_SPEC_LINE = re.compile(
    r"^\s*at (?:.*[/\\])?(\S+\.spec\.ts:\d+:\d+)"
)

# ログから落ちたテストの名前を拾う形 (pytest, vitest, Playwright)
FAILED_TEST = [
    re.compile(r"^FAILED (\S+)"),
    re.compile(r"^\s*(?:FAIL|×)\s+(\S.*?)\s*$"),
    re.compile(r"^\s*\d+\) (\[\w+\] › .+?)[\s─]*$"),
]


@dataclass
class Result:
    """
    コマンドの結果を持つクラス

    Attributes
    ----------
    code: int
        終了コード
    output: str
        標準出力と標準エラー出力をまとめた文字列
    """
    code: int
    output: str


class Shell:
    """
    コマンドを流すクラス (テストでは偽のものに差し替える)
    """

    def run(
        self, args: list[str], cwd: Path, log: Optional[Path] = None,
        env: Optional[dict[str, str]] = None
    ) -> Result:
        """
        コマンドを流す関数

        Parameters
        ----------
        args: list[str]
            コマンドと引数
        cwd: Path
            流すディレクトリ
        log: Optional[Path]
            出力を書き足すファイル (None なら書かない)
        env: Optional[dict[str, str]]
            今の環境変数に足す環境変数 (None なら足さない)

        Returns
        ----------
        result: Result
            終了コードと出力
        """
        # 出力は標準エラー出力も合わせて 1 つにする
        done = subprocess.run(
            args, cwd=cwd, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True,
            env={**os.environ, **env} if env else None
        )
        if log is not None:
            with log.open("a", encoding="utf-8") as stream:
                stream.write(f"$ {' '.join(args)}\n{done.stdout}\n")
        result = Result(done.returncode, done.stdout)

        return result

    def sleep(self, seconds: float) -> None:
        """
        指定の秒数だけ待つ関数

        Parameters
        ----------
        seconds: float
            待つ秒数

        Returns
        ----------
        None
        """
        time.sleep(seconds)


class BumpError(Exception):
    """
    取り込みを止めるエラーのクラス
    """


@dataclass
class Target:
    """
    更新するもの (submodule か git の依存) を持つクラス

    Attributes
    ----------
    name: str
        取り込まれる側のリポジトリの名前
    kind: str
        SUBMODULE, GIT_SOURCE, PINNED, INDIRECT のどれか
    key: str
        submodule のパスか, 依存のパッケージ名
    url: str
        取り込まれる側の URL
    old: str
        今のバージョン (コミット)
    new: str
        更新先のバージョン (コミット)
    held: str
        間接の依存を古いバージョンに固定している, 間にあるライブラリの名前
        (固定が無ければ空. 固定があれば, このリポジトリでは上げられない)
    """
    name: str
    kind: str
    key: str
    url: str
    old: str
    new: str
    held: str = ""

    def same(self) -> bool:
        """
        今のバージョンが更新先のバージョンと同じかを返す関数

        Returns
        ----------
        same: bool
            同じなら True (pyproject の固定は 7 桁などの短い書き方なので,
            更新先のコミットの頭が合えば同じとみなす)
        """
        same = self.new.startswith(self.old.lower())

        return same


@dataclass
class Step:
    """
    検査とテストの 1 つを持つクラス

    Attributes
    ----------
    name: str
        検査の名前 (落ちたときに出す)
    args: list[str]
        コマンドと引数
    cwd: str
        作業ツリーのルートからのディレクトリ
    env: dict[str, str]
        足す環境変数
    """
    name: str
    args: list[str]
    cwd: str
    env: Optional[dict[str, str]] = None

    def command(self) -> str:
        """
        手で流し直すときのコマンドの文字列を作る関数

        Returns
        ----------
        text: str
            作業ツリーのルートからの 1 行 (環境変数と移動を含む)
        """
        text = shlex.join(self.args)
        if self.env:
            pairs = " ".join(
                f"{key}={shlex.quote(value)}"
                for key, value in self.env.items()
            )
            text = f"{pairs} {text}"
        if self.cwd != ".":
            text = f"(cd {shlex.quote(self.cwd)} && {text})"

        return text


def must(shell: Shell, args: list[str], cwd: Path) -> str:
    """
    コマンドを流し, 落ちたら BumpError にする関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    args: list[str]
        コマンドと引数
    cwd: Path
        流すディレクトリ

    Returns
    ----------
    output: str
        出力
    """
    result = shell.run(args, cwd)
    if result.code != 0:
        raise BumpError(
            f"{' '.join(args[:4])} が失敗しました ({cwd})\n"
            f"{result.output.strip()}"
        )
    output = result.output

    return output


def resolve_repo(shell: Shell, name: str) -> Path:
    """
    取り込む側のリポジトリの場所を決める関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    name: str
        リポジトリの名前 (ML-Studio と同じ親の下) か, そのパス

    Returns
    ----------
    repo: Path
        リポジトリのルート
    """
    # 区切りを含む指定はパスとして読む
    if "/" in name or name.startswith(("~", ".")):
        candidates = [Path(name).expanduser()]
    else:
        # 名前だけなら, ML-Studio の元の作業ツリーの親の下, ML-Studio の
        # 親の下の順 (今のディレクトリの同じ名前の submodule を取り違え
        # ず, git worktree の中から流しても名前で探せるため)
        candidates = []
        common = shell.run(
            ["git", "rev-parse", "--path-format=absolute",
             "--git-common-dir"], STUDIO_ROOT
        )
        if common.code == 0 and common.output.strip():
            main_tree = Path(common.output.strip()).parent
            candidates.append(main_tree.parent / name)
        candidates.append(STUDIO_ROOT.parent / name)
    found = [place for place in candidates if (place / ".git").exists()]
    if not found:
        raise BumpError(f"{name}: git のリポジトリが見つかりません")
    repo = found[0].resolve()

    return repo


def repo_name(url: str) -> str:
    """
    git の URL からリポジトリの名前を取る関数

    Parameters
    ----------
    url: str
        git の URL

    Returns
    ----------
    name: str
        リポジトリの名前
    """
    name = url.split("#")[0].split("?")[0].rstrip("/").rsplit("/", 1)[-1]
    name = name.removesuffix(".git")

    return name


def remote_head(shell: Shell, url: str, cwd: Path) -> str:
    """
    取り込まれる側の main の最新のコミットを読む関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    url: str
        取り込まれる側の URL
    cwd: Path
        流すディレクトリ

    Returns
    ----------
    commit: str
        main の最新のコミット
    """
    output = must(
        shell, ["git", "ls-remote", url, f"refs/heads/{BRANCH}"], cwd
    )
    words = output.split()
    if not words or not re.fullmatch(r"[0-9a-f]{40}", words[0]):
        raise BumpError(f"{url}: {BRANCH} のバージョンが読めません")
    commit = words[0]

    return commit


def lock_dir(tree: Path) -> Optional[Path]:
    """
    uv.lock を持つディレクトリを探す関数

    Parameters
    ----------
    tree: Path
        リポジトリのルート

    Returns
    ----------
    found: Optional[Path]
        backend かルートのうち uv.lock を持つ方 (どちらにも無ければ None)
    """
    found = None
    for place in (tree / "backend", tree):
        if (place / "uv.lock").is_file() and found is None:
            found = place

    return found


def ci_extras(tree: Path) -> list[str]:
    """
    CI で実行する uv sync に指定された extra の名前を読み取る関数

    run の値が uv sync で始まる 1 行の `--extra 名前` だけを読む. コメント,
    echo の引数, && の後ろ, 複数の行に分けた書き方, --all-extras と -E
    は読まない

    Parameters
    ----------
    tree: Path
        リポジトリのルート

    Returns
    ----------
    extras: list[str]
        .github/workflows/ci.yml で uv sync を実行する行に書かれた extra
        の名前 (出てきた順に重複を除いて並べる. ファイルが無ければ空の
        リスト)
    """
    ci = tree / ".github" / "workflows" / "ci.yml"
    extras: list[str] = []
    if ci.is_file():
        for line in ci.read_text(encoding="utf-8").splitlines():
            # コメントを外し, run の値が uv sync で始まる行だけを見る
            command = re.sub(r"\s#.*$", "", line).strip()
            command = re.sub(r"^-?\s*run:\s*", "", command)
            if re.match(r"uv sync\b", command):
                for name in re.findall(r"--extra[ =]([\w.-]+)", command):
                    if name not in extras:
                        extras.append(name)

    return extras


def read_blob(shell: Shell, repo: Path, spec: str) -> Optional[str]:
    """
    origin/main のファイルの中身を読む関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        リポジトリのルート
    spec: str
        作業ツリーのルートからのパス

    Returns
    ----------
    text: Optional[str]
        中身 (無ければ None)
    """
    result = shell.run(["git", "show", f"origin/{BRANCH}:{spec}"], repo)
    text = result.output if result.code == 0 else None

    return text


def submodule_targets(shell: Shell, repo: Path) -> list[Target]:
    """
    origin/main の submodule の今のバージョンと更新先のバージョンを集める関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        取り込む側のリポジトリのルート

    Returns
    ----------
    targets: list[Target]
        submodule ごとの更新するもの
    """
    # .gitmodules のパスと URL (origin/main のもの. 無ければ submodule 無し)
    blob = f"origin/{BRANCH}:.gitmodules"
    if shell.run(["git", "cat-file", "-e", blob], repo).code != 0:
        return []
    output = must(
        shell, ["git", "config", "--blob", blob, "--get-regexp",
                r"^submodule\..*\.(path|url)$"], repo
    )
    paths: dict[str, str] = {}
    urls: dict[str, str] = {}
    for line in output.splitlines():
        key, _, value = line.partition(" ")
        section, field = key.rsplit(".", 1)
        (paths if field == "path" else urls)[section] = value

    # 記録したバージョンは origin/main の木から読む
    targets = []
    for section, path in paths.items():
        url = urls.get(section, "")
        tree = must(
            shell, ["git", "ls-tree", f"origin/{BRANCH}", path], repo
        ).split()
        if len(tree) < 3 or tree[1] != "commit" or not url:
            raise BumpError(f"{path}: submodule の記録が読めません")
        targets.append(Target(
            name=repo_name(url), kind=SUBMODULE, key=path, url=url,
            old=tree[2], new=remote_head(shell, url, repo)
        ))

    return targets


def pinned_lines(project: dict[str, object]) -> list[str]:
    """
    pyproject の依存の並びの文字列を全て集める関数

    Parameters
    ----------
    project: dict[str, object]
        pyproject.toml の中身

    Returns
    ----------
    lines: list[str]
        project の dependencies と optional-dependencies, dependency-groups
        の文字列 (書いた順)
    """
    table = project.get("project")
    groups: list[object] = []
    if isinstance(table, dict):
        groups.append(table.get("dependencies"))
        optional = table.get("optional-dependencies")
        if isinstance(optional, dict):
            groups += list(optional.values())
    dependency_groups = project.get("dependency-groups")
    if isinstance(dependency_groups, dict):
        groups += list(dependency_groups.values())
    lines = [
        item for group in groups if isinstance(group, list)
        for item in group if isinstance(item, str)
    ]

    return lines


def url_owner(url: str) -> str:
    """
    git の URL から持ち主までの部分を取る関数

    Parameters
    ----------
    url: str
        git の URL

    Returns
    ----------
    owner: str
        リポジトリの名前を除いた部分 (「https://github.com/持ち主」)
    """
    owner = url.split("#")[0].split("?")[0].rstrip("/").rsplit("/", 1)[0]

    return owner


def git_dependency_targets(
    shell: Shell, repo: Path, owners: Optional[set[str]] = None
) -> list[Target]:
    """
    origin/main の pyproject と lock に固定した git の依存の今のバージョンと
    更新先のバージョンを集める関数

    集めるのは次の 3 つ.

    - tool.uv.sources に書いて lock に固定した依存 (lock があるときだけ)
    - pyproject の依存の並びに「@ git+URL@<コミット>」で書いた固定 (lock
      が無くても集める)
    - lock にだけある間接の依存 (他のライブラリを通して入るもの. URL の
      持ち主が submodule と同じものだけ. 間にあるライブラリだけを上げても,
      lock の間接の依存は古いまま残るため)

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        取り込む側のリポジトリのルート
    owners: Optional[set[str]] = None
        間接の依存として集める URL の持ち主 (submodule の URL の持ち主.
        無ければ間接の依存は集めない)

    Returns
    ----------
    targets: list[Target]
        依存ごとの更新するもの
    """
    # backend かルートの pyproject.toml
    targets: list[Target] = []
    for prefix in ("backend/", ""):
        project_text = read_blob(shell, repo, f"{prefix}pyproject.toml")
        if project_text is None:
            continue
        lock_text = read_blob(shell, repo, f"{prefix}uv.lock")
        project = tomllib.loads(project_text)
        lock = tomllib.loads(lock_text) if lock_text is not None else {}
        packages = [
            entry for entry in lock.get("package", [])
            if isinstance(entry, dict)
        ]
        sources = project.get("tool", {}).get("uv", {}).get("sources", {})
        # tool.uv.sources の git の依存 (lock が無ければ固定が無いので見ない)
        for package, source in sorted(sources.items()):
            entries = source if isinstance(source, list) else [source]
            url = next((
                entry["git"] for entry in entries
                if isinstance(entry, dict) and "git" in entry
            ), None)
            if url is None or lock_text is None:
                continue
            locked = [
                entry.get("source", {}).get("git", "")
                for entry in packages if entry.get("name") == package
            ]
            if not locked or "#" not in locked[0]:
                raise BumpError(f"{prefix}uv.lock: {package} のバージョンが無い")
            targets.append(Target(
                name=repo_name(url), kind=GIT_SOURCE, key=package,
                url=url, old=locked[0].rsplit("#", 1)[1],
                new=remote_head(shell, url, repo)
            ))
        targets += pinned_targets(shell, repo, project, targets)
        targets += indirect_targets(shell, repo, packages, owners, targets)
        break

    return targets


def pinned_targets(
    shell: Shell, repo: Path, project: dict[str, object],
    found: list[Target]
) -> list[Target]:
    """
    pyproject の依存の並びに書いた固定を集める関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        取り込む側のリポジトリのルート
    project: dict[str, object]
        pyproject.toml の中身
    found: list[Target]
        先に集めた tool.uv.sources の git の依存 (同じパッケージは除く)

    Returns
    ----------
    targets: list[Target]
        パッケージごとの固定 (同じパッケージを同じ固定で何度書いても 1 つ)
    """
    # 同じパッケージを違う URL かコミットで固定していれば止める (1 つだけを
    # 書き換えると, 残りが古いまま残るため)
    pins: dict[str, tuple[str, str]] = {}
    written: dict[str, str] = {}
    for line in pinned_lines(project):
        matched = PINNED_LINE.match(line)
        if matched is None:
            if "git+" in line:
                print(f"警告: 読めない git の固定を飛ばします: {line}")
            continue
        package, url, rev = matched.groups()
        pin = (url, rev.lower())
        written.setdefault(package, rev)
        if pins.setdefault(package, pin) != pin:
            raise BumpError(
                f"pyproject.toml: {package} の固定が食い違っています"
                f" ({pins[package][0]}@{pins[package][1]} と {url}@{rev})."
                " 1 つにそろえてから流してください"
            )
    targets = [
        Target(
            name=repo_name(url), kind=PINNED, key=package, url=url,
            old=written[package], new=remote_head(shell, url, repo)
        )
        for package, (url, _) in pins.items()
        if not any(target.key == package for target in found)
    ]

    return targets


def needed_names(entry: dict[str, object]) -> set[str]:
    """
    lock の package 1 つが依存に持つパッケージの名前を集める関数

    Parameters
    ----------
    entry: dict[str, object]
        lock の package の 1 つ

    Returns
    ----------
    names: set[str]
        dependencies, optional-dependencies, dev-dependencies の名前
    """
    groups: list[object] = [entry.get("dependencies")]
    for key in ("optional-dependencies", "dev-dependencies"):
        table = entry.get(key)
        if isinstance(table, dict):
            groups += list(table.values())
    names = {
        str(item.get("name")) for group in groups if isinstance(group, list)
        for item in group if isinstance(item, dict)
    }

    return names


def indirect_targets(
    shell: Shell, repo: Path, packages: list[dict[str, object]],
    owners: Optional[set[str]], found: list[Target]
) -> list[Target]:
    """
    lock にだけある間接の依存を集める関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        取り込む側のリポジトリのルート
    packages: list[dict[str, object]]
        lock の package の並び
    owners: Optional[set[str]]
        集める URL の持ち主 (無ければ集めない)
    found: list[Target]
        先に集めた更新するもの (同じパッケージは除く)

    Returns
    ----------
    targets: list[Target]
        間接の依存ごとの更新するもの. lock の URL に ?rev= があれば, 間に
        あるライブラリが固定しているので, その名前を held に入れる
    """
    targets: list[Target] = []
    for entry in sorted(packages, key=lambda item: str(item.get("name"))):
        package = str(entry.get("name"))
        source = entry.get("source")
        locked = source.get("git", "") if isinstance(source, dict) else ""
        if (
            not owners or not isinstance(locked, str) or "#" not in locked
            or url_owner(locked) not in owners
            or any(target.key == package for target in found)
        ):
            continue
        held = ""
        if re.search(r"\?(rev|tag)=", locked.split("#")[0]):
            # 固定しているのは, この依存を依存に持つパッケージ (extra と
            # 開発用の依存の並びも見る)
            held = ", ".join(sorted(
                str(other.get("name")) for other in packages
                if package in needed_names(other)
            )) or HOLDER
        url = locked.split("#")[0].split("?")[0]
        targets.append(Target(
            name=repo_name(url), kind=INDIRECT, key=package, url=url,
            old=locked.rsplit("#", 1)[1], new=remote_head(shell, url, repo),
            held=held,
        ))

    return targets


def choose_targets(
    found: list[Target], names: list[str], take_all: bool
) -> list[Target]:
    """
    引数の名前から更新するものを選ぶ関数

    Parameters
    ----------
    found: list[Target]
        取り込む側が持つ全ての更新するもの
    names: list[str]
        引数の名前 (リポジトリの名前か submodule のパス. 大文字小文字を
        区別しない)
    take_all: bool
        全てを選ぶか

    Returns
    ----------
    chosen: list[Target]
        選んだ更新するもの
    """
    # 名前の無い指定と, 持っていない名前はエラー
    if take_all:
        return found
    if not names:
        raise BumpError("更新するものの名前か --all を指定してください")
    chosen = []
    for name in names:
        hits = [
            target for target in found
            if name.lower() in (target.name.lower(), target.key.lower())
        ]
        if not hits:
            known = ", ".join(sorted({t.name for t in found})) or "なし"
            raise BumpError(
                f"{name}: 更新するものにありません (持つもの: {known})"
            )
        chosen += [target for target in hits if target not in chosen]

    return chosen


def version_lines(targets: list[Target]) -> list[str]:
    """
    更新するものの一覧の行を作る関数

    Parameters
    ----------
    targets: list[Target]
        更新するもの

    Returns
    ----------
    lines: list[str]
        「名前 (種類): 古い → 新しい」の行の並び
    """
    lines = [
        f"{target.name} ({target.kind}): {target.old[:7]} → "
        f"{target.new[:7]}" + (
            " (同じ)" if target.same()
            else f" (上げない: {target.held}"
            + ("" if target.held == HOLDER else " ")
            + f"が {target.old[:7]} に固定して"
            f"います. 先にそのライブラリへ {target.name} を取り込むと"
            "上がります)" if target.held else ""
        )
        for target in targets
    ]

    return lines


def pr_title(targets: list[Target]) -> str:
    """
    PR のタイトルを作る関数

    Parameters
    ----------
    targets: list[Target]
        バージョンの変わる更新するもの

    Returns
    ----------
    title: str
        PR のタイトル (コミットの 1 行目にも使う)
    """
    # 2 つは「と」, 3 つ以上は「, 」で並べる
    names = sorted({target.name for target in targets})
    joined = " と ".join(names) if len(names) <= 2 else ", ".join(names)
    title = f"{joined} を最新の {BRANCH} に上げる"

    return title


def update_design_table(design: Path, versions: dict[str, set[str]]) -> bool:
    """
    DESIGN.md の「共通のライブラリのバージョン」の表を木の中のバージョンに書き換える関数

    見出しが見つからないときは, 警告を標準エラー出力に出して何も書き換えない

    Parameters
    ----------
    design: Path
        docs/DESIGN.md
    versions: dict[str, set[str]]
        ライブラリの名前 (小文字) から, 木の中にあるバージョンの集まりへの対応

    Returns
    ----------
    changed: bool
        書き換えたか
    """
    # バージョンが 1 つに決まる行だけを書き換え, 残りは check_versions に任せる
    lines = design.read_text(encoding="utf-8").splitlines(keepends=True)
    inside = False
    heading = False
    changed = False
    for index, line in enumerate(lines):
        if line.startswith("#"):
            inside = line.strip() == TABLE_HEADING
            heading = heading or inside
            continue
        found = TABLE_ROW.match(line.rstrip("\n")) if inside else None
        seen = versions.get(found.group(2).lower(), set()) if found else set()
        if found is None or len(seen) != 1:
            continue
        new = next(iter(seen))[:7]
        if found.group(3) != new:
            lines[index] = (
                f"{found.group(1)}{new}{found.group(4)}"
                + ("\n" if line.endswith("\n") else "")
            )
            changed = True
    if not heading:
        print(
            f"警告: {design} に見出し「{TABLE_HEADING.lstrip('# ')}」が"
            "見つからないので, 表を更新しませんでした. 見出しを確かめてください",
            file=sys.stderr,
        )
    if changed:
        design.write_text("".join(lines), encoding="utf-8")

    return changed


def check_locked_versions(lock: Path, targets: list[Target]) -> None:
    """
    lock の依存のバージョンが更新先のバージョンになったかを確かめる関数

    Parameters
    ----------
    lock: Path
        uv.lock
    targets: list[Target]
        バージョンの変わる更新するもの

    Returns
    ----------
    None
    """
    # 違えば BumpError (main が lock の後に進んだ場合, 間にあるライブラリが
    # 古いバージョンに固定している場合など)
    locked = tomllib.loads(lock.read_text(encoding="utf-8"))
    for target in targets:
        if target.kind == SUBMODULE:
            continue
        commits = [
            entry.get("source", {}).get("git", "").rsplit("#", 1)[-1]
            for entry in locked.get("package", [])
            if entry.get("name") == target.key
        ]
        if commits and all(c == target.new for c in commits):
            continue
        if target.kind == PINNED and not commits:
            # lock を通さない固定 (取り込む側が依存にしていない extra など)
            continue
        message = (
            f"uv.lock: {target.key} のバージョンが {target.new[:7]} になりません"
            f" (lock のバージョン: {', '.join(c[:7] for c in commits) or 'なし'})"
        )
        if target.kind == INDIRECT:
            message += (
                f". {target.key} は他のライブラリを通して入る依存です."
                f" 取り込まれる側の main が lock の後に進んだか, 間にある"
                f"ライブラリが {target.name} を古いバージョンに固定している"
                "かを確かめてください"
            )
        raise BumpError(message)


def update_pins(tree: Path, targets: list[Target]) -> Optional[str]:
    """
    pyproject の依存の並びに書いた固定を更新先のバージョンにする関数

    Parameters
    ----------
    tree: Path
        作業ツリーのルート
    targets: list[Target]
        バージョンの変わる更新するもの

    Returns
    ----------
    changed: Optional[str]
        書き換えた pyproject.toml の作業ツリーからのパス (無ければ None)
    """
    pins = [target for target in targets if target.kind == PINNED]
    changed = None
    for place in (tree / "backend", tree):
        project = place / "pyproject.toml"
        if not pins or not project.is_file():
            continue
        text = project.read_text(encoding="utf-8")
        updated = text
        for target in pins:
            # 書き方の桁 (7 桁など) は今の固定に合わせる
            pattern = re.compile(
                rf"(@\s*git\+{re.escape(target.url)}@){target.old}\b"
            )
            commit = target.new[:len(target.old)]
            updated = pattern.sub(rf"\g<1>{commit}", updated)
        if updated != text:
            project.write_text(updated, encoding="utf-8")
            changed = str(project.relative_to(tree))
        break

    return changed


def tree_versions(tree: Path) -> dict[str, set[str]]:
    """
    ML-Studio の木の中のライブラリのバージョンを集める関数

    Parameters
    ----------
    tree: Path
        ML-Studio の作業ツリーのルート

    Returns
    ----------
    versions: dict[str, set[str]]
        ライブラリの名前 (小文字) からバージョンの集まりへの対応
    """
    # check_versions.py と同じ読み方 (入れ子の submodule と各アプリの lock)
    sys.path.insert(0, str(tree / "scripts"))
    import check_versions

    versions: dict[str, set[str]] = {}
    statuses = check_versions.submodule_versions(tree)
    for _, path, commit in statuses:
        if "/" in path:
            versions.setdefault(Path(path).name.lower(), set()).add(commit)
    for _, path, _ in statuses:
        if "/" not in path:
            found, _ = check_versions.lock_versions(tree / path, tree)
            for library, commit in found:
                versions.setdefault(library.lower(), set()).add(commit)

    return versions


def check_steps(tree: Path, e2e: bool) -> list[Step]:
    """
    取り込む側の検査とテストの並びを作る関数

    Parameters
    ----------
    tree: Path
        作業ツリーのルート
    e2e: bool
        e2e も流すか

    Returns
    ----------
    steps: list[Step]
        流す順の検査とテスト
    """
    # 環境の用意 (lock のまま入れる)
    steps = []
    locked = lock_dir(tree)
    if locked is not None:
        # CI と同じ extra を付ける (付けないと, make check に必要な
        # パッケージがインストールされない)
        extras = [
            option
            for name in ci_extras(tree)
            for option in ("--extra", name)
        ]
        steps.append(Step(
            "uv sync", ["uv", "sync", "--locked", *extras],
            str(locked.relative_to(tree))
        ))
    has_frontend = (tree / "frontend" / "package.json").is_file()
    if has_frontend:
        steps.append(Step(
            "pnpm install", ["pnpm", "install", "--frozen-lockfile"],
            "frontend"
        ))

    # ML-Studio だけの確認
    scripts = tree / "scripts"
    for script, extra in (
        ("check_docs.py", []), ("check_versions.py", []),
        ("check_parts.py", ["--strict"]),
    ):
        if (scripts / script).is_file():
            steps.append(Step(
                script, [sys.executable, f"scripts/{script}", *extra], "."
            ))
    if (scripts / "lint_parts.sh").is_file():
        steps.append(Step("lint_parts.sh", ["sh", "scripts/lint_parts.sh"],
                          "."))

    # Makefile の検査とテスト, e2e
    if (tree / "Makefile").is_file():
        steps.append(Step("make check", ["make", "check"], "."))
    if e2e and has_frontend:
        steps.append(Step(
            "e2e", ["pnpm", "e2e"], "frontend",
            {"E2E_ACTION_TIMEOUT": str(E2E_ACTION_TIMEOUT_MS)}
        ))

    return steps


def failed_tests(log: Path) -> list[str]:
    """
    ログから落ちたテストの名前を拾う関数

    Parameters
    ----------
    log: Path
        検査のログ

    Returns
    ----------
    names: list[str]
        落ちたテストの名前 (重なりを除き, 出た順)
    """
    names: list[str] = []
    text = log.read_text(encoding="utf-8") if log.is_file() else ""
    for line in text.splitlines():
        for pattern in FAILED_TEST:
            found = pattern.match(line)
            if found and found.group(1) not in names:
                names.append(found.group(1))

    return names


def failure_details(log: Path) -> dict[str, tuple[str, str]]:
    """
    Playwright のログから, 落ちたテストごとに止まった操作 (locator) と
    spec の行を拾う関数

    Parameters
    ----------
    log: Path
        検査のログ

    Returns
    ----------
    details: dict[str, tuple[str, str]]
        落ちたテストの名前から (止まった操作, spec の行) への対応
        (見つからない方は空の文字列)
    """
    details: dict[str, tuple[str, str]] = {}
    text = log.read_text(encoding="utf-8") if log.is_file() else ""
    current = ""
    for line in text.splitlines():
        header = PLAYWRIGHT_FAILURE.match(line)
        if header:
            current = header.group(1)
            details[current] = ("", "")
            continue
        if not current:
            continue
        action, where = details[current]
        if not action:
            found = PLAYWRIGHT_LOCATOR.match(line)
            action = found.group(1) if found else ""
        if not where:
            found = PLAYWRIGHT_SPEC_LINE.match(line)
            where = found.group(1) if found else ""
        details[current] = (action, where)

    return details


def tree_changes(
    shell: Shell, tree: Path
) -> tuple[int, list[str], list[str]]:
    """
    作業ツリーの, コミットの件数と変更のファイルを調べる関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    tree: Path
        作業ツリーのルート

    Returns
    ----------
    changes: tuple[int, list[str], list[str]]
        origin の main に無いコミットの件数, add 済みの変更のファイル,
        add していない変更のファイル
    """
    ahead = shell.run(
        ["git", "rev-list", "--count", f"origin/{BRANCH}..HEAD"], tree
    ).output.strip()
    commits = int(ahead) if ahead.isdigit() else 0
    status = shell.run(["git", "status", "--porcelain"], tree).output
    staged: list[str] = []
    loose: list[str] = []
    for line in status.splitlines():
        if len(line) < 4:
            continue
        if line[0] not in " ?":
            staged.append(line[3:])
        if line[1] != " ":
            loose.append(line[3:])

    return commits, staged, loose


def tree_state(shell: Shell, tree: Path) -> list[str]:
    """
    止まった作業ツリーの状態 (コミットと変更) を説明する行を作る関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    tree: Path
        作業ツリーのルート

    Returns
    ----------
    lines: list[str]
        状態の説明 (1 行ずつ)
    """
    commits, staged, loose = tree_changes(shell, tree)
    lines = [
        f"状態: コミット済み {commits} 件 (コミットは検査が全て成功してから)"
        if commits == 0
        else f"状態: コミット済み {commits} 件",
        f"  add 済み (未コミット) の変更 {len(staged)} 件: "
        + (", ".join(staged) or "なし"),
        f"  add していない変更 {len(loose)} 件: "
        + (", ".join(loose) or "なし"),
    ]

    return lines


def co_author_line(value: Optional[str]) -> Optional[str]:
    """
    共同作者の指定から, コミットの末尾に付ける行を作る関数

    Parameters
    ----------
    value: Optional[str]
        指定 ("名前 <メール>" か, "Co-Authored-By: 名前 <メール>" の行.
        空か None なら付けない)

    Returns
    ----------
    line: Optional[str]
        コミットの末尾の行 (付けないなら None)
    """
    text = (value or "").strip()
    if not text:
        return None
    if text.lower().startswith(CO_AUTHOR_PREFIX.lower()):
        text = text[len(CO_AUTHOR_PREFIX):].strip()

    return f"{CO_AUTHOR_PREFIX} {text}"


def commit_message(title: str, co_author: Optional[str]) -> str:
    """
    コミットのメッセージを作る関数

    Parameters
    ----------
    title: str
        コミットのタイトル
    co_author: Optional[str]
        共同作者の指定 (付けなければ None か空)

    Returns
    ----------
    message: str
        タイトルと, あれば共同作者の行
    """
    line = co_author_line(co_author)

    return title if line is None else f"{title}\n\n{line}"


def next_steps(
    step: Step, rest: list[Step], changed_paths: list[str], title: str,
    branch: str, tree: Path, body_file: Path,
    co_author: Optional[str] = None
) -> list[str]:
    """
    止まったあとの手順 (直したら何を流すか) の行を作る関数. コマンドの行は
    そのまま貼って流せる形にし, 説明はコマンドの外の行に書く

    Parameters
    ----------
    step: Step
        落ちた検査
    rest: list[Step]
        落ちた検査より後に流す検査
    changed_paths: list[str]
        コミットする変えたファイル
    title: str
        コミットと PR のタイトル
    branch: str
        作業ツリーのブランチ
    tree: Path
        作業ツリーのルート
    body_file: Path
        PR の本文を書き出したファイル
    co_author: Optional[str] = None
        共同作者の指定 (付けなければ None)

    Returns
    ----------
    lines: list[str]
        手順の説明 (1 行ずつ)
    """
    message = commit_message(title, co_author)
    lines = [
        "次の手順 (コマンドの行はそのまま貼って流せます):",
        "  0. 作業ツリーへ移る",
        f"     cd {shlex.quote(str(tree))}",
        "  1. 直して, 落ちた検査を流し直す",
        f"     {step.command()}",
    ]
    if rest:
        lines.append("  2. 成功したら, 残りの検査を流す")
        lines.extend(f"     {item.command()}" for item in rest)
    lines.extend([
        f"  {3 if rest else 2}. 全て成功したら, 手でコミットして PR を作る "
        "(直したファイルを足したいときは git add に足す. PR の本文は検査の"
        "結果に合わせて直してよい)",
        f"     git add -- {shlex.join(changed_paths)}",
        f"     git commit -m {shlex.quote(message)}",
        f"     git push -u origin {shlex.quote(branch)}",
        f"     gh pr create --base {BRANCH} --head {shlex.quote(branch)} "
        f"--title {shlex.quote(title)} "
        f"--body-file {shlex.quote(str(body_file))}",
    ])

    return lines


def worktrees(shell: Shell, repo: Path) -> list[tuple[Path, str]]:
    """
    取り込む側の git の作業ツリーの一覧 (実パスとブランチ) を作る関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        取り込む側のリポジトリのルート

    Returns
    ----------
    found: list[tuple[Path, str]]
        実パスにそろえた作業ツリーの場所と, そのブランチ (無ければ空)
    """
    output = shell.run(["git", "worktree", "list", "--porcelain"], repo).output
    found: list[tuple[Path, str]] = []
    for block in output.split("\n\n"):
        path, branch = None, ""
        for line in block.splitlines():
            if line.startswith("worktree "):
                path = Path(line[len("worktree "):]).resolve()
            elif line.startswith("branch refs/heads/"):
                branch = line[len("branch refs/heads/"):]
        if path is not None:
            found.append((path, branch))

    return found


def prepare_tree(
    shell: Shell, repo: Path, tree: Path, branch: str
) -> None:
    """
    前の回のブランチや作業ツリーが残っていれば, 安全なときだけ消して作り直せる
    ようにする関数 (未コミットの変更や push していないコミットは消さずに止める)

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        取り込む側のリポジトリのルート
    tree: Path
        作る作業ツリーの場所
    branch: str
        作るブランチの名前

    Returns
    ----------
    None
    """
    tree = tree.resolve()
    shell.run(["git", "worktree", "prune"], repo)
    remote = shell.run(
        ["git", "ls-remote", "--exit-code", "--heads", "origin", branch], repo
    )
    if remote.code == 0:
        raise BumpError(
            f"origin に同じ名前のブランチ {branch} があります (前の回の PR "
            "が残っているかもしれません). PR を確かめ, 要らなければ "
            f"`git push origin --delete {branch}` で消してからやり直して"
            "ください"
        )
    if remote.code != 2:
        raise BumpError(
            f"origin のブランチを調べられませんでした (終了コード "
            f"{remote.code}): {remote.output.strip()}"
        )
    exists = shell.run(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"],
        repo
    ).code == 0

    # 同じ場所の作業ツリーと, 同じブランチを持つ作業ツリー (別の場所でもよい)
    listed = worktrees(shell, repo)
    here = repo.resolve()
    old = [(path, name) for path, name in listed
           if path != here and (path == tree or name == branch)]
    if tree.exists() and tree not in [path for path, _ in listed]:
        raise BumpError(
            f"{tree} が残っていますが git の作業ツリーではありません. "
            f"要らなければ `rm -rf {shlex.quote(str(tree))}` で消して"
            "からやり直してください"
        )

    # 消してよいか (未コミットの変更も, main に無いコミットも無いか)
    for path, name in old:
        commits, staged, loose = tree_changes(shell, path)
        if commits or staged or loose:
            # 消すブランチは, その作業ツリーのブランチ (新しいブランチとは限らない)
            remove = f"git worktree remove --force {shlex.quote(str(path))}"
            if name:
                remove += f" && git branch -D {shlex.quote(name)}"
            raise BumpError(
                f"前の回の作業ツリー {path} に消えてしまう物があります. "
                f"中身を確かめ, 要らなければ `{remove}` (取り込む側の"
                "リポジトリで) を流してからやり直してください. 続きを"
                "するなら, その作業ツリーで直して手でコミットしてください\n"
                + "\n".join(tree_state(shell, path))
            )
    for path, _ in old:
        must(shell, ["git", "worktree", "remove", "--force", str(path)], repo)
    if exists and not old:
        count = shell.run(
            ["git", "rev-list", "--count", f"origin/{BRANCH}..{branch}"], repo
        ).output.strip()
        if count.isdigit() and int(count) > 0:
            raise BumpError(
                f"前の回のブランチ {branch} に main に無いコミットが "
                f"{count} 件あります. 要らなければ `git branch -D {branch}` "
                "を流してからやり直してください"
            )
    if exists:
        must(shell, ["git", "branch", "-D", branch], repo)


PR_URL = re.compile(r"^https://github\.com/[^/\s]+/[^/\s]+/pull/\d+$")


def pr_url(output: str, branch: str) -> str:
    """
    gh pr create の出力から PR の URL の行を拾う関数 (警告や hint の行を
    URL と取り違えないため)

    Parameters
    ----------
    output: str
        gh pr create の出力
    branch: str
        push したブランチ (拾えないときの案内に使う)

    Returns
    ----------
    url: str
        PR の URL (最後に出た URL の行)
    """
    urls = [
        line.strip() for line in output.splitlines()
        if PR_URL.match(line.strip())
    ]
    if not urls:
        raise BumpError(
            f"gh の出力に PR の URL が見つかりません: {output}\n"
            f"(push 済みで PR が作られているかもしれません. "
            f"`gh pr list --head {branch}` で確かめてください)"
        )

    return urls[-1]


def pr_body(
    targets: list[Target], passed: list[str],
    lock_changed: Optional[bool], table_changed: bool,
    pinned: Optional[str] = None
) -> str:
    """
    PR の本文を作る関数

    Parameters
    ----------
    targets: list[Target]
        バージョンの変わる更新するもの
    passed: list[str]
        成功した検査の名前
    lock_changed: Optional[bool]
        uv.lock が変わったか (lock が無ければ None)
    table_changed: bool
        DESIGN.md のバージョンの表を書き換えたか
    pinned: Optional[str] = None
        依存の並びの固定を書き換えた pyproject.toml のパス (無ければ None)

    Returns
    ----------
    body: str
        PR の本文
    """
    lines = ["## 更新したバージョン", ""]
    lines += [f"- {line}" for line in version_lines(targets)]
    files = []
    if pinned is not None:
        files.append(f"- {pinned}: 依存の並びの固定を新しいバージョンにした")
    if lock_changed is not None:
        files.append(
            "- uv.lock: 作り直した" if lock_changed
            else "- uv.lock: 変化なし"
        )
    if table_changed:
        files.append(
            "- docs/DESIGN.md: 「共通のライブラリのバージョン」の表を新しいバージョンにした"
        )
    if files:
        lines += ["", "## ファイル", ""] + files
    lines += ["", "## 確認", ""]
    lines += [f"- {name}: 成功" for name in passed]
    lines += ["", PR_FOOTER]
    body = "\n".join(lines) + "\n"

    return body


def bump(
    shell: Shell, repo: Path, names: list[str], take_all: bool,
    dry_run: bool, e2e: bool, workdir: Optional[Path], watch: bool,
    co_author: Optional[str] = None
) -> int:
    """
    取り込みの全体を流す関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        取り込む側のリポジトリのルート
    names: list[str]
        更新するものの名前
    take_all: bool
        全てを更新するか
    dry_run: bool
        更新するものの一覧を出すだけにするか
    e2e: bool
        e2e も流すか
    workdir: Optional[Path]
        作業ツリーとログを置くディレクトリ (None なら一時の場所)
    watch: bool
        PR を作った後に CI を待つか
    co_author: Optional[str] = None
        コミットの末尾に付ける共同作者 (付けなければ None)

    Returns
    ----------
    code: int
        終了コード (通れば 0, 落ちれば 1)
    """
    # 更新するものとバージョン (origin/main の記録と, 取り込まれる側の main の
    # 最新のコミット)
    must(shell, ["git", "fetch", "origin", BRANCH], repo)
    modules = submodule_targets(shell, repo)
    found = modules + git_dependency_targets(
        shell, repo, {url_owner(target.url) for target in modules}
    )
    if not found:
        print("更新するものがありません (submodule も, git の依存も, "
              "pyproject の固定もありません)")
        return 0
    chosen = choose_targets(found, names, take_all)
    # 間接の依存は, 名前で選ばなくても一緒に上げる (間にあるライブラリだけを
    # 上げると, lock に古いバージョンが残るため)
    chosen += [
        target for target in found
        if target.kind == INDIRECT and target not in chosen
    ]
    for line in version_lines(chosen):
        print(line)
    moving = [
        target for target in chosen if not target.same() and not target.held
    ]
    if dry_run:
        return 0
    if not moving:
        print("変化なし: 更新先のバージョンは今のバージョンと同じです")
        return 0

    # uv のバージョン (lock を CI と同じバージョンで作るため)
    if lock_dir(repo) is not None:
        uv = must(shell, ["uv", "--version"], repo)
        if UV_VERSION not in uv.split():
            raise BumpError(
                f"uv は {UV_VERSION} が必要です (今は {uv.strip()})"
            )

    # 作業ツリー (新しいブランチ) とログの場所
    if workdir is None:
        base = Path(tempfile.mkdtemp(prefix="bump-"))
    else:
        base = workdir
    base = base.resolve()
    base.mkdir(parents=True, exist_ok=True)
    tree = base / "tree"
    logs = base / "logs"
    branch = "bump-" + "-".join(
        sorted({target.name.lower() for target in moving})
    ) + f"-{moving[0].new[:7]}"
    prepare_tree(shell, repo, tree, branch)
    # ログは回ごとに作り直す (前の回の落ちたテストを出さないため)
    shutil.rmtree(logs, ignore_errors=True)
    logs.mkdir()
    must(shell, ["git", "worktree", "add", "-b", branch, str(tree),
                 f"origin/{BRANCH}"], repo)

    # 作業ツリーを作った後に止めたときも, その場所を出す
    try:
        code = apply(
            shell, tree, logs, branch, moving, e2e, watch, co_author
        )
    except BumpError as error:
        raise BumpError(f"{error}\n作業ツリー: {tree} (ブランチ {branch})")

    return code


def apply(
    shell: Shell, tree: Path, logs: Path, branch: str,
    moving: list[Target], e2e: bool, watch: bool,
    co_author: Optional[str] = None
) -> int:
    """
    作業ツリーでバージョンを更新し, 検査とテストが通れば PR を作る関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    tree: Path
        作業ツリーのルート
    logs: Path
        検査のログを置くディレクトリ
    branch: str
        作業ツリーのブランチ
    moving: list[Target]
        バージョンの変わる更新するもの
    e2e: bool
        e2e も流すか
    watch: bool
        PR を作った後に CI を待つか
    co_author: Optional[str] = None
        コミットの末尾に付ける共同作者 (付けなければ None)

    Returns
    ----------
    code: int
        終了コード (通れば 0, 落ちれば 1)
    """
    # 今の記録のバージョンで submodule を取る
    must(shell, ["git", "submodule", "update", "--init", "--recursive"],
         tree)

    # submodule を新しいバージョンにして記録し, 中の submodule もそろえる
    changed_paths: list[str] = []
    for target in moving:
        if target.kind != SUBMODULE:
            continue
        place = tree / target.key
        must(shell, ["git", "fetch", "origin", BRANCH], place)
        must(shell, ["git", "checkout", "--detach", target.new], place)
        must(shell, ["git", "add", target.key], tree)
        changed_paths.append(target.key)
    must(shell, ["git", "submodule", "update", "--init", "--recursive"],
         tree)

    # pyproject の依存の並びに書いた固定
    pinned = update_pins(tree, moving)
    if pinned is not None:
        changed_paths.append(pinned)

    # lock (submodule 以外は新しいバージョンへ, editable の依存は変化を
    # 反映する)
    lock_changed: Optional[bool] = None
    locked = lock_dir(tree)
    if locked is not None:
        upgrade = [
            arg for target in moving if target.kind != SUBMODULE
            for arg in ("--upgrade-package", target.key)
        ]
        must(shell, ["uv", "lock", *upgrade], locked)
        check_locked_versions(locked / "uv.lock", moving)
        lock_file = str((locked / "uv.lock").relative_to(tree))
        diff = shell.run(["git", "diff", "--quiet", "--", lock_file], tree)
        lock_changed = diff.code != 0
        if lock_changed:
            changed_paths.append(lock_file)

    # ML-Studio のバージョンの表
    table_changed = False
    design = tree / "docs" / "DESIGN.md"
    if (tree / "scripts" / "check_versions.py").is_file() and design.exists():
        table_changed = update_design_table(design, tree_versions(tree))
        if table_changed:
            changed_paths.append("docs/DESIGN.md")

    # 変わるファイルが無ければ, 検査を流さずに終える
    if not changed_paths:
        print("変化なし: 作業ツリーで変わるファイルがありません")
        return 0

    # 検査とテスト (1 つが落ちたら止める)
    passed: list[str] = []
    title = pr_title(moving)
    steps = check_steps(tree, e2e)
    for index, step in enumerate(steps):
        log = logs / (re.sub(r"[^\w.-]+", "-", step.name) + ".log")
        print(f"流す: {step.name}", flush=True)
        result = shell.run(step.args, tree / step.cwd, log, step.env)
        if result.code != 0:
            print(f"落ちた検査: {step.name}")
            details = failure_details(log)
            for name in failed_tests(log):
                print(f"  落ちたテスト: {name}")
                action, where = details.get(name, ("", ""))
                if action:
                    print(f"    止まった操作: {action}")
                if where:
                    print(f"    spec の行: {where}")
            print(f"ログ: {log}")
            print(f"作業ツリー: {tree} (ブランチ {branch})")
            for line in tree_state(shell, tree):
                print(line)
            body_file = logs / "pr-body.md"
            body_file.write_text(
                pr_body(moving, [item.name for item in steps], lock_changed,
                        table_changed, pinned), encoding="utf-8"
            )
            for line in next_steps(
                step, steps[index + 1:], changed_paths, title, branch,
                tree, body_file, co_author
            ):
                print(line)
            return 1
        passed.append(step.name)

    # コミット, プッシュ, PR
    must(shell, ["git", "add", "--", *changed_paths], tree)
    must(shell, ["git", "commit", "-m", commit_message(title, co_author)],
         tree)
    must(shell, ["git", "push", "-u", "origin", branch], tree)
    body = pr_body(moving, passed, lock_changed, table_changed, pinned)
    created = must(shell, ["gh", "pr", "create", "--base", BRANCH, "--head",
                           branch, "--title", title, "--body", body], tree)
    url = pr_url(created, branch)
    print(f"PR: {url}")
    print(f"作業ツリー: {tree}")
    if not watch:
        return 0
    # 作った直後は CI の結果がまだ無いことがあるので, 待って試し直す
    checks = Result(1, "")
    for _ in range(CHECKS_RETRIES):
        checks = shell.run(["gh", "pr", "checks", url, "--watch"], tree)
        if "no checks reported" not in checks.output:
            break
        shell.sleep(CHECKS_INTERVAL)
    print(checks.output)
    code = 0 if checks.code == 0 else 1

    return code


def parse_args(argv: list[str]) -> argparse.Namespace:
    """
    引数を読む関数

    Parameters
    ----------
    argv: list[str]
        コマンドの引数

    Returns
    ----------
    args: argparse.Namespace
        読んだ引数
    """
    parser = argparse.ArgumentParser(
        description="submodule と git の依存を main の先頭のバージョンへ更新し, "
        "検査とテストが通れば PR を作る"
    )
    parser.add_argument("repo", help="取り込む側のリポジトリの名前かパス")
    parser.add_argument(
        "names", nargs="*",
        help="更新するもの (取り込まれる側のリポジトリの名前か "
        "submodule のパス)"
    )
    parser.add_argument("--all", action="store_true", dest="take_all",
                        help="submodule と git の依存の全てを更新する")
    parser.add_argument("--dry-run", action="store_true",
                        help="更新するものの一覧 (古い → 新しい) だけを出す")
    parser.add_argument("--e2e", action="store_true", help="e2e も流す")
    parser.add_argument("--workdir", type=Path,
                        help="作業ツリーとログを置くディレクトリ")
    parser.add_argument(
        "--co-author", default=os.environ.get(CO_AUTHOR_ENV),
        help="コミットの末尾に付ける共同作者 (\"名前 <メール>\". "
        f"環境変数 {CO_AUTHOR_ENV} でも渡せる. 渡さなければ付けない)"
    )
    parser.add_argument("--watch", action="store_true",
                        help="PR を作った後に CI を待つ")
    args = parser.parse_args(argv)

    return args


def main(
    argv: Optional[list[str]] = None, shell: Optional[Shell] = None
) -> int:
    """
    取り込みを流す関数

    Parameters
    ----------
    argv: Optional[list[str]]
        コマンドの引数 (None なら sys.argv)
    shell: Optional[Shell]
        コマンドを流すもの (None なら本物)

    Returns
    ----------
    code: int
        終了コード
    """
    # 止めるエラーは 1 行で出して 1 で終わる
    args = parse_args(sys.argv[1:] if argv is None else argv)
    runner = shell or Shell()
    try:
        code = bump(
            runner, resolve_repo(runner, args.repo), args.names,
            args.take_all, args.dry_run, args.e2e, args.workdir, args.watch,
            args.co_author
        )
    except BumpError as error:
        print(f"止めました: {error}")
        code = 1

    return code


if __name__ == "__main__":
    sys.exit(main())
