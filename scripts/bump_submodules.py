"""
取り込む側のリポジトリの submodule と git の依存を, 取り込まれる側の
main の先頭の版へ上げ, 検査とテストが通れば PR を作るスクリプト

docs/DESIGN.md の「取り込みのスクリプト」に流れを書く. 標準の Python
3.11 以上 (tomllib) で動かす. git, gh, uv を呼ぶ所は Shell で差し替え
られる (テストのため)
"""
import argparse
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import tomllib

# ML-Studio の根 (取り込む側のリポジトリを, その親の下で名前で探す)
STUDIO_ROOT = Path(__file__).resolve().parent.parent

# lock を作るときに求める uv の版 (CI と同じ)
UV_VERSION = "0.13.10"

# 取り込まれる側の上げる先の枝
BRANCH = "main"

# コミットと PR の本文の末尾
CO_AUTHOR = "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
PR_FOOTER = (
    "🤖 Generated with [Claude Code](https://claude.com/claude-code)"
)

# DESIGN.md の「共通のライブラリの版」の表の行
TABLE_HEADING = "### 共通のライブラリの版"
TABLE_ROW = re.compile(r"^(\| (ML-[A-Za-z]+) \| `)([0-9a-f]{7,40})(` \|.*)$")

# ログから落ちたテストの名前を拾う形 (pytest, vitest, Playwright)
FAILED_TEST = [
    re.compile(r"^FAILED (\S+)"),
    re.compile(r"^\s*(?:FAIL|×)\s+(\S.*?)\s*$"),
    re.compile(r"^\s*\d+\) (\[\w+\] › .+?)\s*$"),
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
        self, args: list[str], cwd: Path, log: Optional[Path] = None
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

        Returns
        ----------
        result: Result
            終了コードと出力
        """
        # 出力は標準エラー出力も合わせて 1 つにする
        done = subprocess.run(
            args, cwd=cwd, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True
        )
        if log is not None:
            with log.open("a", encoding="utf-8") as stream:
                stream.write(f"$ {' '.join(args)}\n{done.stdout}\n")
        result = Result(done.returncode, done.stdout)

        return result


class BumpError(Exception):
    """
    取り込みを止める誤りのクラス
    """


@dataclass
class Target:
    """
    上げる物 (submodule か git の依存) を持つクラス

    Attributes
    ----------
    name: str
        取り込まれる側のリポジトリの名前
    kind: str
        "submodule" か "git の依存"
    key: str
        submodule のパスか, git の依存のパッケージ名
    url: str
        取り込まれる側の URL
    old: str
        今の版 (コミット)
    new: str
        上げる先の版 (コミット)
    """
    name: str
    kind: str
    key: str
    url: str
    old: str
    new: str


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
        作業ツリーの根からのディレクトリ
    """
    name: str
    args: list[str]
    cwd: str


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
        リポジトリの根
    """
    # パス, ML-Studio の元の作業ツリーの親の下, ML-Studio の親の下の順
    # (このスクリプトを git worktree の中から流しても名前で探せるため)
    candidates = [Path(name).expanduser()]
    common = shell.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        STUDIO_ROOT
    )
    if common.code == 0 and common.output.strip():
        candidates.append(Path(common.output.strip()).parent.parent / name)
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
    取り込まれる側の main の先頭の版を読む関数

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
        main の先頭のコミット
    """
    output = must(
        shell, ["git", "ls-remote", url, f"refs/heads/{BRANCH}"], cwd
    )
    words = output.split()
    if not words or not re.fullmatch(r"[0-9a-f]{40}", words[0]):
        raise BumpError(f"{url}: {BRANCH} の版が読めません")
    commit = words[0]

    return commit


def lock_dir(tree: Path) -> Optional[Path]:
    """
    uv.lock を持つディレクトリを探す関数

    Parameters
    ----------
    tree: Path
        リポジトリの根

    Returns
    ----------
    found: Optional[Path]
        backend か根のうち uv.lock を持つ方 (どちらにも無ければ None)
    """
    found = None
    for place in (tree / "backend", tree):
        if (place / "uv.lock").is_file() and found is None:
            found = place

    return found


def read_blob(shell: Shell, repo: Path, spec: str) -> Optional[str]:
    """
    origin/main のファイルの中身を読む関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        リポジトリの根
    spec: str
        作業ツリーの根からのパス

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
    origin/main の submodule の今の版と上げる先を集める関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        取り込む側のリポジトリの根

    Returns
    ----------
    targets: list[Target]
        submodule ごとの上げる物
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

    # 記録した版は origin/main の木から読む
    targets = []
    for section, path in paths.items():
        url = urls.get(section, "")
        tree = must(
            shell, ["git", "ls-tree", f"origin/{BRANCH}", path], repo
        ).split()
        if len(tree) < 3 or tree[1] != "commit" or not url:
            raise BumpError(f"{path}: submodule の記録が読めません")
        targets.append(Target(
            name=repo_name(url), kind="submodule", key=path, url=url,
            old=tree[2], new=remote_head(shell, url, repo)
        ))

    return targets


def git_dependency_targets(shell: Shell, repo: Path) -> list[Target]:
    """
    origin/main の lock に固定した git の依存の今の版と上げる先を
    集める関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        取り込む側のリポジトリの根

    Returns
    ----------
    targets: list[Target]
        git の依存ごとの上げる物
    """
    # backend か根の pyproject.toml と uv.lock の組
    targets: list[Target] = []
    for prefix in ("backend/", ""):
        project_text = read_blob(shell, repo, f"{prefix}pyproject.toml")
        lock_text = read_blob(shell, repo, f"{prefix}uv.lock")
        if project_text is None or lock_text is None:
            continue
        project = tomllib.loads(project_text)
        lock = tomllib.loads(lock_text)
        sources = project.get("tool", {}).get("uv", {}).get("sources", {})
        for package, source in sorted(sources.items()):
            entries = source if isinstance(source, list) else [source]
            url = next((
                entry["git"] for entry in entries
                if isinstance(entry, dict) and "git" in entry
            ), None)
            if url is None:
                continue
            locked = [
                entry.get("source", {}).get("git", "")
                for entry in lock.get("package", [])
                if entry.get("name") == package
            ]
            if not locked or "#" not in locked[0]:
                raise BumpError(f"{prefix}uv.lock: {package} の版が無い")
            targets.append(Target(
                name=repo_name(url), kind="git の依存", key=package,
                url=url, old=locked[0].rsplit("#", 1)[1],
                new=remote_head(shell, url, repo)
            ))
        break

    return targets


def choose_targets(
    found: list[Target], names: list[str], take_all: bool
) -> list[Target]:
    """
    引数の名前から上げる物を選ぶ関数

    Parameters
    ----------
    found: list[Target]
        取り込む側が持つ全ての上げる物
    names: list[str]
        引数の名前 (リポジトリの名前か submodule のパス. 大文字小文字を
        区別しない)
    take_all: bool
        全てを選ぶか

    Returns
    ----------
    chosen: list[Target]
        選んだ上げる物
    """
    # 名前の無い指定と, 持っていない名前は誤り
    if take_all:
        return found
    if not names:
        raise BumpError("上げる物の名前か --all を指定してください")
    chosen = []
    for name in names:
        hits = [
            target for target in found
            if name.lower() in (target.name.lower(), target.key.lower())
        ]
        if not hits:
            known = ", ".join(sorted({t.name for t in found})) or "なし"
            raise BumpError(f"{name}: 上げる物にありません (持つ物: {known})")
        chosen += [target for target in hits if target not in chosen]

    return chosen


def version_lines(targets: list[Target]) -> list[str]:
    """
    上げる物の一覧の行を作る関数

    Parameters
    ----------
    targets: list[Target]
        上げる物

    Returns
    ----------
    lines: list[str]
        「名前 (種類): 古い → 新しい」の行の並び
    """
    lines = [
        f"{target.name} ({target.kind}): {target.old[:7]} → "
        f"{target.new[:7]}" + ("" if target.old != target.new else " (同じ)")
        for target in targets
    ]

    return lines


def pr_title(targets: list[Target]) -> str:
    """
    PR のタイトルを作る関数

    Parameters
    ----------
    targets: list[Target]
        版の変わる上げる物

    Returns
    ----------
    title: str
        PR のタイトル (コミットの 1 行目にも使う)
    """
    # 2 つは「と」, 3 つ以上は「, 」で並べる
    names = sorted({target.name for target in targets})
    joined = " と ".join(names) if len(names) <= 2 else ", ".join(names)
    title = f"{joined} を {BRANCH} の最新の版に更新する"

    return title


def update_design_table(design: Path, versions: dict[str, set[str]]) -> bool:
    """
    DESIGN.md の「共通のライブラリの版」の表を木の中の版に書き換える関数

    Parameters
    ----------
    design: Path
        docs/DESIGN.md
    versions: dict[str, set[str]]
        ライブラリの名前 (小文字) から, 木の中にある版の集まりへの対応

    Returns
    ----------
    changed: bool
        書き換えたか
    """
    # 版が 1 つに決まる行だけを書き換え, 残りは check_versions に任せる
    lines = design.read_text(encoding="utf-8").splitlines(keepends=True)
    inside = False
    changed = False
    for index, line in enumerate(lines):
        if line.startswith("#"):
            inside = line.strip() == TABLE_HEADING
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
    if changed:
        design.write_text("".join(lines), encoding="utf-8")

    return changed


def tree_versions(tree: Path) -> dict[str, set[str]]:
    """
    ML-Studio の木の中のライブラリの版を集める関数

    Parameters
    ----------
    tree: Path
        ML-Studio の作業ツリーの根

    Returns
    ----------
    versions: dict[str, set[str]]
        ライブラリの名前 (小文字) から版の集まりへの対応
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
        作業ツリーの根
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
        steps.append(Step(
            "uv sync", ["uv", "sync", "--locked"],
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
        steps.append(Step("e2e", ["pnpm", "e2e"], "frontend"))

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


def pr_body(
    targets: list[Target], passed: list[str],
    lock_changed: Optional[bool], table_changed: bool
) -> str:
    """
    PR の本文を作る関数

    Parameters
    ----------
    targets: list[Target]
        版の変わる上げる物
    passed: list[str]
        通った検査の名前
    lock_changed: Optional[bool]
        uv.lock が変わったか (lock が無ければ None)
    table_changed: bool
        DESIGN.md の版の表を書き換えたか

    Returns
    ----------
    body: str
        PR の本文
    """
    lines = ["## 上げた版", ""]
    lines += [f"- {line}" for line in version_lines(targets)]
    files = []
    if lock_changed is not None:
        files.append(
            "- uv.lock: 作り直した" if lock_changed
            else "- uv.lock: 変化なし"
        )
    if table_changed:
        files.append(
            "- docs/DESIGN.md: 「共通のライブラリの版」の表を新しい版にした"
        )
    if files:
        lines += ["", "## 合わせたファイル", ""] + files
    lines += ["", "## 確認", ""]
    lines += [f"- {name}: 通った" for name in passed]
    lines += ["", PR_FOOTER]
    body = "\n".join(lines) + "\n"

    return body


def bump(
    shell: Shell, repo: Path, names: list[str], take_all: bool,
    dry_run: bool, e2e: bool, workdir: Optional[Path], watch: bool
) -> int:
    """
    取り込みの全体を流す関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    repo: Path
        取り込む側のリポジトリの根
    names: list[str]
        上げる物の名前
    take_all: bool
        全てを上げるか
    dry_run: bool
        上げる物の一覧を出すだけにするか
    e2e: bool
        e2e も流すか
    workdir: Optional[Path]
        作業ツリーとログを置くディレクトリ (None なら一時の場所)
    watch: bool
        PR を作った後に CI を待つか

    Returns
    ----------
    code: int
        終了コード (通れば 0, 落ちれば 1)
    """
    # 上げる物と版 (origin/main の記録と, 取り込まれる側の main の先頭)
    must(shell, ["git", "fetch", "origin", BRANCH], repo)
    found = submodule_targets(shell, repo) + git_dependency_targets(
        shell, repo
    )
    if not found:
        print("上げる物がありません (submodule も, lock に固定した git の"
              "依存もありません)")
        return 0
    chosen = choose_targets(found, names, take_all)
    for line in version_lines(chosen):
        print(line)
    moving = [target for target in chosen if target.old != target.new]
    if dry_run:
        return 0
    if not moving:
        print("変化なし: 上げる先は今の版と同じです")
        return 0

    # uv の版 (lock を CI と同じ版で作るため)
    if lock_dir(repo) is not None:
        uv = must(shell, ["uv", "--version"], repo)
        if UV_VERSION not in uv.split():
            raise BumpError(
                f"uv は {UV_VERSION} が必要です (今は {uv.strip()})"
            )

    # 作業ツリー (新しいブランチ) とログの場所
    base = workdir or Path(tempfile.mkdtemp(prefix="bump-"))
    base.mkdir(parents=True, exist_ok=True)
    tree = base / "tree"
    logs = base / "logs"
    logs.mkdir(exist_ok=True)
    branch = "bump-" + "-".join(
        sorted({target.name.lower() for target in moving})
    ) + f"-{moving[0].new[:7]}"
    must(shell, ["git", "worktree", "add", "-b", branch, str(tree),
                 f"origin/{BRANCH}"], repo)

    # 作業ツリーを作った後に止めたときも, その場所を出す
    try:
        code = apply(shell, tree, logs, branch, moving, e2e, watch)
    except BumpError as error:
        raise BumpError(f"{error}\n作業ツリー: {tree} (ブランチ {branch})")

    return code


def apply(
    shell: Shell, tree: Path, logs: Path, branch: str,
    moving: list[Target], e2e: bool, watch: bool
) -> int:
    """
    作業ツリーで版を上げ, 検査とテストが通れば PR を作る関数

    Parameters
    ----------
    shell: Shell
        コマンドを流すもの
    tree: Path
        作業ツリーの根
    logs: Path
        検査のログを置くディレクトリ
    branch: str
        作業ツリーのブランチ
    moving: list[Target]
        版の変わる上げる物
    e2e: bool
        e2e も流すか
    watch: bool
        PR を作った後に CI を待つか

    Returns
    ----------
    code: int
        終了コード (通れば 0, 落ちれば 1)
    """
    # 今の記録の版で submodule を取る
    must(shell, ["git", "submodule", "update", "--init", "--recursive"],
         tree)

    # submodule を新しい版にして記録し, 中の submodule もそろえる
    changed_paths: list[str] = []
    for target in moving:
        if target.kind != "submodule":
            continue
        place = tree / target.key
        must(shell, ["git", "fetch", "origin", BRANCH], place)
        must(shell, ["git", "checkout", "--detach", target.new], place)
        must(shell, ["git", "add", target.key], tree)
        changed_paths.append(target.key)
    must(shell, ["git", "submodule", "update", "--init", "--recursive"],
         tree)

    # lock (git の依存は新しい版へ, editable の依存は変化を反映する)
    lock_changed: Optional[bool] = None
    locked = lock_dir(tree)
    if locked is not None:
        upgrade = [
            arg for target in moving if target.kind == "git の依存"
            for arg in ("--upgrade-package", target.key)
        ]
        must(shell, ["uv", "lock", *upgrade], locked)
        lock_file = str((locked / "uv.lock").relative_to(tree))
        diff = shell.run(["git", "diff", "--quiet", "--", lock_file], tree)
        lock_changed = diff.code != 0
        if lock_changed:
            changed_paths.append(lock_file)

    # ML-Studio の版の表
    table_changed = False
    design = tree / "docs" / "DESIGN.md"
    if (tree / "scripts" / "check_versions.py").is_file() and design.exists():
        table_changed = update_design_table(design, tree_versions(tree))
        if table_changed:
            changed_paths.append("docs/DESIGN.md")

    # 検査とテスト (1 つが落ちたら止める)
    passed: list[str] = []
    for step in check_steps(tree, e2e):
        log = logs / (re.sub(r"[^\w.-]+", "-", step.name) + ".log")
        print(f"流す: {step.name}", flush=True)
        result = shell.run(step.args, tree / step.cwd, log)
        if result.code != 0:
            print(f"落ちた検査: {step.name}")
            for name in failed_tests(log):
                print(f"  落ちたテスト: {name}")
            print(f"ログ: {log}")
            print(f"作業ツリー: {tree} (ブランチ {branch})")
            return 1
        passed.append(step.name)

    # コミット, プッシュ, PR
    title = pr_title(moving)
    must(shell, ["git", "add", "--", *changed_paths], tree)
    must(shell, ["git", "commit", "-m", f"{title}\n\n{CO_AUTHOR}"], tree)
    must(shell, ["git", "push", "-u", "origin", branch], tree)
    body = pr_body(moving, passed, lock_changed, table_changed)
    url = must(shell, ["gh", "pr", "create", "--base", BRANCH, "--head",
                       branch, "--title", title, "--body", body],
               tree).strip().splitlines()[-1]
    print(f"PR: {url}")
    print(f"作業ツリー: {tree}")
    if not watch:
        return 0
    checks = shell.run(["gh", "pr", "checks", url, "--watch"], tree)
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
        description="submodule と git の依存を main の先頭の版へ上げ, "
        "検査とテストが通れば PR を作る"
    )
    parser.add_argument("repo", help="取り込む側のリポジトリの名前かパス")
    parser.add_argument(
        "names", nargs="*",
        help="上げる物 (取り込まれる側のリポジトリの名前か submodule のパス)"
    )
    parser.add_argument("--all", action="store_true", dest="take_all",
                        help="submodule と git の依存の全てを上げる")
    parser.add_argument("--dry-run", action="store_true",
                        help="上げる物の一覧 (古い → 新しい) だけを出す")
    parser.add_argument("--e2e", action="store_true", help="e2e も流す")
    parser.add_argument("--workdir", type=Path,
                        help="作業ツリーとログを置くディレクトリ")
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
    # 止める誤りは 1 行で出して 1 で終わる
    args = parse_args(sys.argv[1:] if argv is None else argv)
    runner = shell or Shell()
    try:
        code = bump(
            runner, resolve_repo(runner, args.repo), args.names,
            args.take_all, args.dry_run, args.e2e, args.workdir, args.watch
        )
    except BumpError as error:
        print(f"止めました: {error}")
        code = 1

    return code


if __name__ == "__main__":
    sys.exit(main())
