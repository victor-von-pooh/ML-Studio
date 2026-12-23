"""
scripts/bump_submodules.py のテスト (標準の unittest. python -m unittest
discover -s scripts). git, gh, uv は偽の Shell に差し替える
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Callable, Optional
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bump_submodules as bump  # noqa: E402

OLD = "a" * 40
NEW = "b" * 40
QUEST_URL = "https://github.com/example/ML-Quest.git"
EDA_URL = "https://github.com/example/ML-EDA.git"

PYPROJECT = f"""
[project]
name = "app"

[tool.uv.sources]
ml-quest = {{ path = "../ML-Quest", editable = true }}
ml-eda = {{ git = "{EDA_URL}" }}
"""

LOCK = f"""
version = 1

[[package]]
name = "ml-eda"
source = {{ git = "{EDA_URL}#{OLD}" }}
"""

DESIGN = """# 設計

### 共通のライブラリのバージョン

| ライブラリ | バージョン | 使うアプリ |
| --- | --- | --- |
| ML-Quest | `aaaaaaa` | ML-Pathfinder (submodule) |
| ML-EDA | `aaaaaaa` | ML-Fathom (submodule) |

## 9. 次の節

| ML-Quest | `aaaaaaa` | 表の外 |
"""


class FakeShell(bump.Shell):
    """
    コマンドの先頭の引数ごとに決めた結果を返し, 流したコマンドを記録する偽の
    Shell
    """

    def __init__(
        self, rules: dict[tuple[str, ...], bump.Result],
        hooks: Optional[dict[tuple[str, ...], Callable[[], object]]] = None
    ) -> None:
        self.rules = rules
        self.hooks = hooks or {}
        self.calls: list[list[str]] = []
        self.envs: list[Optional[dict[str, str]]] = []
        self.slept: list[float] = []

    def run(
        self, args: list[str], cwd: Path, log: Optional[Path] = None,
        env: Optional[dict[str, str]] = None
    ) -> bump.Result:
        self.calls.append(args)
        self.envs.append(env)
        for head, hook in self.hooks.items():
            if tuple(args[:len(head)]) == head:
                hook()
        # 先頭の引数が一番長く合う結果 (無ければ通ったことにする)
        matched = [head for head in self.rules
                   if tuple(args[:len(head)]) == head]
        result = (self.rules[max(matched, key=len)] if matched
                  else bump.Result(0, ""))
        if log is not None:
            log.write_text(result.output, encoding="utf-8")
        return result

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)

    def called(self, *head: str) -> bool:
        return any(tuple(args[:len(head)]) == head for args in self.calls)


def remote_rules(new: str) -> dict[tuple[str, ...], bump.Result]:
    """
    submodule 1 つ (ML-Quest) と git の依存 1 つ (ML-EDA) を持つ
    取り込む側の結果を作る関数
    """
    return {
        ("git", "config"): bump.Result(
            0, f"submodule.ML-Quest.path ML-Quest\n"
            f"submodule.ML-Quest.url {QUEST_URL}\n"
        ),
        ("git", "ls-tree"): bump.Result(0, f"160000 commit {OLD}\tML-Quest"),
        ("git", "ls-remote"): bump.Result(0, f"{new}\trefs/heads/main\n"),
        ("git", "show", "origin/main:backend/pyproject.toml"):
            bump.Result(0, PYPROJECT),
        ("git", "show", "origin/main:backend/uv.lock"): bump.Result(0, LOCK),
        ("git", "show"): bump.Result(128, ""),
        ("git", "ls-remote", "--exit-code"): bump.Result(2, ""),
        ("git", "rev-parse"): bump.Result(1, ""),
        ("uv", "--version"): bump.Result(0, "uv 0.13.10 (Homebrew)\n"),
        ("gh", "pr", "create"): bump.Result(
            0, "https://github.com/example/app/pull/7\n"
        ),
    }


def make_repo(base: Path) -> Path:
    """
    取り込む側のリポジトリの形だけを作る関数
    """
    repo = base / "app"
    (repo / ".git").mkdir(parents=True)
    (repo / "backend").mkdir()
    (repo / "backend" / "uv.lock").write_text(LOCK, encoding="utf-8")
    return repo


def make_tree(tree: Path) -> None:
    """
    git worktree add の代わりに作業ツリーの形を作る関数
    """
    (tree / "backend").mkdir(parents=True)
    (tree / "backend" / "uv.lock").write_text(LOCK, encoding="utf-8")
    (tree / "frontend").mkdir()
    (tree / "frontend" / "package.json").write_text("{}", encoding="utf-8")
    (tree / "Makefile").write_text("check:\n", encoding="utf-8")


# テストで渡す共同作者 (本物のモデルの名前ではない)
CO_AUTHOR = "テスト担当 <test@example.com>"


def run_bump(
    shell: FakeShell, repo: Path, names: list[str], **options: object
) -> tuple[int, str]:
    """
    bump を流し, 終了コードと出力を返す関数
    """
    settings: dict[str, object] = {
        "take_all": False, "dry_run": False, "e2e": False,
        "workdir": None, "watch": False,
    }
    settings.update(options)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = bump.bump(shell, repo, names, **settings)  # type: ignore
    return code, out.getvalue()


class TargetTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.repo = make_repo(Path(self.temp.name))

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_collect_targets(self) -> None:
        shell = FakeShell(remote_rules(NEW))
        found = (bump.submodule_targets(shell, self.repo)
                 + bump.git_dependency_targets(shell, self.repo))
        self.assertEqual(
            [(t.name, t.kind, t.key, t.old, t.new) for t in found],
            [("ML-Quest", "submodule", "ML-Quest", OLD, NEW),
             ("ML-EDA", "git の依存", "ml-eda", OLD, NEW)]
        )

    def test_choose_targets(self) -> None:
        found = [
            bump.Target("ML-Quest", "submodule", "ML-Quest", "", OLD, NEW),
            bump.Target("ML-EDA", "git の依存", "ml-eda", "", OLD, NEW),
        ]
        self.assertEqual(bump.choose_targets(found, [], True), found)
        self.assertEqual(bump.choose_targets(found, ["ml-quest"], False),
                         found[:1])
        self.assertEqual(bump.choose_targets(found, ["ml-eda"], False),
                         found[1:])
        with self.assertRaises(bump.BumpError):
            bump.choose_targets(found, ["ML-Found"], False)
        with self.assertRaises(bump.BumpError):
            bump.choose_targets(found, [], False)

    def test_ci_extras(self) -> None:
        workflows = self.repo / ".github" / "workflows"
        self.assertEqual(bump.ci_extras(self.repo), [])
        workflows.mkdir(parents=True, exist_ok=True)
        (workflows / "ci.yml").write_text(
            "steps:\n"
            "  - run: uv sync --locked --python 3.13 --extra problem\n"
            "  - run: uv sync --locked --extra problem --extra=gpu\n"
            "  - run: echo --extra other\n"
            "  - run: echo \"uv sync --extra quoted\"\n"
            "  # uv sync --extra commented\n"
            "  - run: uv run a && uv sync --extra chained\n",
            encoding="utf-8",
        )
        self.assertEqual(bump.ci_extras(self.repo), ["problem", "gpu"])
        # uv.lock が backend にあっても, ci.yml はルートから読む
        (self.repo / "backend").mkdir(exist_ok=True)
        (self.repo / "backend" / "uv.lock").write_text("", encoding="utf-8")
        steps = bump.check_steps(self.repo, False)
        sync = [step for step in steps if step.name == "uv sync"]
        self.assertEqual(
            sync[0].args,
            ["uv", "sync", "--locked", "--extra", "problem", "--extra", "gpu"],
        )

    def test_pr_url_ignores_gh_warnings(self) -> None:
        # gh の hint や警告の行を URL と取り違えない
        output = (
            "hint: if you need to wait, use this instead of polling:\n"
            "  - Event subscriptions are in preview and may not be enabled.\n"
            "https://github.com/example/app/pull/12\n"
            "  - Event subscriptions are in preview and may not be enabled.\n"
        )
        self.assertEqual(bump.pr_url(output, "bump-x"),
                         "https://github.com/example/app/pull/12")
        # URL が複数なら最後の 1 つ
        self.assertEqual(
            bump.pr_url("https://github.com/a/b/pull/1\n"
                        "https://github.com/a/b/pull/2\n", "bump-x"),
            "https://github.com/a/b/pull/2"
        )
        # 空の出力と警告だけの出力は, ブランチを添えた案内付きのエラー
        for text in ("", "  - Event subscriptions are in preview\n"):
            with self.assertRaises(bump.BumpError) as caught:
                bump.pr_url(text, "bump-x")
            self.assertIn("見つかりません", str(caught.exception))
            self.assertIn("gh pr list --head bump-x", str(caught.exception))

    def test_body_headings(self) -> None:
        target = bump.Target("ML-Quest", "submodule", "ML-Quest", "", OLD, NEW)
        body = bump.pr_body([target], ["make check"], True, True)
        self.assertIn("## 更新したバージョン", body)
        self.assertIn("## ファイル", body)
        self.assertNotIn("通った", body)

    def test_title(self) -> None:
        def target(name: str) -> bump.Target:
            return bump.Target(name, "submodule", name, "", OLD, NEW)

        self.assertEqual(bump.pr_title([target("ML-Quest")]),
                         "ML-Quest を最新の main に上げる")
        self.assertEqual(
            bump.pr_title([target("ML-Quest"), target("ML-Inference")]),
            "ML-Inference と ML-Quest を最新の main に上げる"
        )
        self.assertTrue(bump.pr_title(
            [target("ML-Quest"), target("ML-Found"), target("ML-EDA")]
        ).startswith("ML-EDA, ML-Found, ML-Quest を"))


MODELCONTROL_URL = "https://github.com/example/ML-ModelControl.git"

# 依存の並びに固定を書いた pyproject (lock の無いライブラリの形)
PINNED_PROJECT = f"""
[project]
name = "library"
dependencies = ["numpy"]

[project.optional-dependencies]
data = ["ml-eda[image,audio] @ git+{EDA_URL}@{OLD[:7]}"]
"""

# 間接の依存 (ml-modelcontrol) と, 持ち主の違う git の依存を持つ lock
INDIRECT_LOCK = f"""
version = 1

[[package]]
name = "ml-eda"
source = {{ git = "{EDA_URL}#{OLD}" }}

[[package]]
name = "ml-modelcontrol"
source = {{ git = "{MODELCONTROL_URL}?rev={OLD[:7]}#{OLD}" }}

[[package]]
name = "other"
source = {{ git = "https://github.com/someone/other.git#{OLD}" }}
"""


class PinTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.work = self.base / "work"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_collect_pinned_and_indirect(self) -> None:
        rules = remote_rules(NEW)
        rules[("git", "show", "origin/main:backend/uv.lock")] = bump.Result(
            0, INDIRECT_LOCK
        )
        shell = FakeShell(rules)
        repo = make_repo(self.base)
        found = bump.git_dependency_targets(
            shell, repo, {"https://github.com/example"}
        )
        self.assertEqual(
            [(t.name, t.kind, t.key, t.old) for t in found],
            [("ML-EDA", bump.GIT_SOURCE, "ml-eda", OLD),
             ("ML-ModelControl", bump.INDIRECT, "ml-modelcontrol", OLD)]
        )
        self.assertEqual(found[1].url, MODELCONTROL_URL)

    def test_collect_pin_without_lock(self) -> None:
        rules = remote_rules(NEW)
        rules[("git", "show", "origin/main:backend/pyproject.toml")] = (
            bump.Result(128, "")
        )
        rules[("git", "show", "origin/main:pyproject.toml")] = bump.Result(
            0, PINNED_PROJECT
        )
        found = bump.git_dependency_targets(FakeShell(rules), self.base)
        self.assertEqual(
            [(t.name, t.kind, t.key, t.old, t.url) for t in found],
            [("ML-EDA", bump.PINNED, "ml-eda", OLD[:7], EDA_URL)]
        )
        self.assertFalse(found[0].same())
        same = bump.Target("ML-EDA", bump.PINNED, "ml-eda", EDA_URL,
                           NEW[:7], NEW)
        self.assertTrue(same.same())

    def test_bump_rewrites_pin(self) -> None:
        # lock も submodule も無いライブラリ (ML-Quest の形)
        repo = self.base / "library"
        (repo / ".git").mkdir(parents=True)
        rules = remote_rules(NEW)
        rules[("git", "cat-file")] = bump.Result(1, "")
        rules[("git", "show", "origin/main:backend/pyproject.toml")] = (
            bump.Result(128, "")
        )
        rules[("git", "show", "origin/main:pyproject.toml")] = bump.Result(
            0, PINNED_PROJECT
        )
        tree = self.work / "tree"

        def make_library() -> None:
            tree.mkdir(parents=True)
            (tree / "pyproject.toml").write_text(
                PINNED_PROJECT, encoding="utf-8"
            )
            (tree / "Makefile").write_text("check:\n", encoding="utf-8")

        shell = FakeShell(rules, {("git", "worktree", "add"): make_library})
        code, out = run_bump(shell, repo, [], take_all=True,
                             workdir=self.work)
        self.assertEqual(code, 0, out)
        self.assertIn("ML-EDA (pyproject の固定): aaaaaaa → bbbbbbb", out)
        text = (tree / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn(f"git+{EDA_URL}@{NEW[:7]}\"", text)
        self.assertNotIn(OLD[:7], text)
        self.assertIn(["git", "add", "--", "pyproject.toml"], shell.calls)
        self.assertFalse(shell.called("uv", "lock"))
        body = shell.calls[
            [args[:3] for args in shell.calls].index(["gh", "pr", "create"])
        ]
        self.assertIn("pyproject.toml: 依存の並びの固定", body[-1])

    def indirect_run(
        self, lock_text: str, upgrade: Callable[[str], str]
    ) -> tuple[Path, FakeShell]:
        """
        間接の依存を持つ取り込む側と, uv lock で lock を書き換える偽の
        Shell を作る関数
        """
        repo = make_repo(self.base)
        (repo / "backend" / "uv.lock").write_text(lock_text, encoding="utf-8")
        rules = remote_rules(NEW)
        rules[("git", "show", "origin/main:backend/uv.lock")] = bump.Result(
            0, lock_text
        )
        rules[("git", "diff", "--quiet")] = bump.Result(1, "")
        tree = self.work / "tree"

        def make_indirect() -> None:
            make_tree(tree)
            (tree / "backend" / "uv.lock").write_text(
                lock_text, encoding="utf-8"
            )

        def lock() -> None:
            (tree / "backend" / "uv.lock").write_text(
                upgrade(lock_text), encoding="utf-8"
            )

        shell = FakeShell(rules, {
            ("git", "worktree", "add"): make_indirect,
            ("uv", "lock"): lock,
        })
        return repo, shell

    def test_indirect_moves_with_others(self) -> None:
        # 固定の無い間接の依存は, 名前で選ばなくても一緒に上げて PR を作る
        unpinned = INDIRECT_LOCK.replace(f"?rev={OLD[:7]}", "")
        repo, shell = self.indirect_run(
            unpinned, lambda text: text.replace(OLD, NEW)
        )
        code, out = run_bump(shell, repo, ["ML-EDA"], workdir=self.work)
        self.assertEqual(code, 0, out)
        lock_call = next(args for args in shell.calls
                         if args[:2] == ["uv", "lock"])
        self.assertIn("ml-modelcontrol", lock_call)
        self.assertNotIn("other", lock_call)
        title = shell.calls[
            [args[:3] for args in shell.calls].index(["gh", "pr", "create"])
        ]
        self.assertIn("ML-EDA と ML-ModelControl を最新の main に上げる",
                      title)

    def test_indirect_not_upgraded_stops(self) -> None:
        unpinned = INDIRECT_LOCK.replace(f"?rev={OLD[:7]}", "")
        repo, shell = self.indirect_run(
            unpinned,
            lambda text: text.replace(f"{EDA_URL}#{OLD}", f"{EDA_URL}#{NEW}"),
        )
        with self.assertRaises(bump.BumpError) as caught:
            run_bump(shell, repo, ["ML-EDA"], workdir=self.work)
        message = str(caught.exception)
        self.assertIn("ml-modelcontrol のバージョンが bbbbbbb になりません",
                      message)
        self.assertIn("他のライブラリを通して入る依存", message)

    def test_held_indirect_is_listed_not_moved(self) -> None:
        # 間にあるライブラリが固定した間接の依存は上げずに, 一覧で案内する
        # (関係の無い取り込みまで止めないため)
        held = INDIRECT_LOCK + """
[[package]]
name = "ml-quest"
source = { editable = "../ML-Quest" }

[package.optional-dependencies]
data = [{ name = "ml-modelcontrol" }]
"""
        repo, shell = self.indirect_run(
            held,
            lambda text: text.replace(f"{EDA_URL}#{OLD}", f"{EDA_URL}#{NEW}"),
        )
        code, out = run_bump(shell, repo, ["ML-EDA"], workdir=self.work)
        self.assertEqual(code, 0, out)
        self.assertIn(
            "ML-ModelControl (間接の依存): aaaaaaa → bbbbbbb (上げない: "
            "ml-quest が aaaaaaa に固定しています. 先にそのライブラリへ "
            "ML-ModelControl を取り込むと上がります)", out
        )
        lock_call = next(args for args in shell.calls
                         if args[:2] == ["uv", "lock"])
        self.assertNotIn("ml-modelcontrol", lock_call)
        # 上げられる相手がほかに無ければ, 作業ツリーを作らずに終える
        repo2 = self.base / "only"
        shutil.copytree(repo, repo2)
        rules = dict(shell.rules)
        rules[("git", "config")] = bump.Result(0, "")
        rules[("git", "show", "origin/main:backend/uv.lock")] = bump.Result(
            0, held.replace(f"{EDA_URL}#{OLD}", f"{EDA_URL}#{NEW}")
        )
        quiet = FakeShell(rules)
        code, out = run_bump(quiet, repo2, [], take_all=True,
                             workdir=self.base / "work2")
        self.assertEqual(code, 0)
        self.assertFalse(quiet.called("git", "worktree", "add"))

    def test_indirect_needs_submodule_owner(self) -> None:
        # submodule の持ち主が分からなければ, 間接の依存は集めない
        rules = remote_rules(NEW)
        rules[("git", "show", "origin/main:backend/uv.lock")] = bump.Result(
            0, INDIRECT_LOCK
        )
        found = bump.git_dependency_targets(
            FakeShell(rules), make_repo(self.base)
        )
        self.assertEqual([t.kind for t in found], [bump.GIT_SOURCE])

    def test_sources_without_lock(self) -> None:
        # lock が無いリポジトリの tool.uv.sources は飛ばし, 固定だけを集める
        rules = remote_rules(NEW)
        rules[("git", "show", "origin/main:backend/uv.lock")] = bump.Result(
            128, ""
        )
        found = bump.git_dependency_targets(FakeShell(rules), self.base)
        self.assertEqual(found, [])

    def test_pin_forms(self) -> None:
        # 環境の条件, #subdirectory, ssh の URL, 大文字のハッシュも読む
        lines = [
            f'ml-eda @ git+{EDA_URL}@{OLD[:7]} ; python_version >= "3.10"',
            f"ml-found @ git+{EDA_URL}@{OLD[:7]}#subdirectory=x",
            f"ml-quest@git+ssh://git@github.com/example/ML-Quest.git"
            f"@{OLD[:7].upper()}",
        ]
        project = {"project": {"dependencies": lines}}
        found = bump.pinned_targets(FakeShell(remote_rules(NEW)), self.base,
                                    project, [])
        self.assertEqual(
            [(t.key, t.url, t.old) for t in found],
            [("ml-eda", EDA_URL, OLD[:7]), ("ml-found", EDA_URL, OLD[:7]),
             ("ml-quest", "ssh://git@github.com/example/ML-Quest.git",
              OLD[:7].upper())]
        )

    def test_pins_disagree_stop(self) -> None:
        project = {"project": {"optional-dependencies": {
            "a": [f"ml-eda[image] @ git+{EDA_URL}@{OLD[:7]}"],
            "b": [f"ml-eda[audio] @ git+{EDA_URL}@1234567"],
        }}}
        with self.assertRaises(bump.BumpError) as caught:
            bump.pinned_targets(FakeShell(remote_rules(NEW)), self.base,
                                project, [])
        self.assertIn("ml-eda の固定が食い違っています", str(caught.exception))
        # 16 進で始まるブランチ名はコミットと読まない
        branch = {"project": {"dependencies": [
            f"ml-eda @ git+{EDA_URL}@deadbeef-fix"
        ]}}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(bump.pinned_targets(
                FakeShell(remote_rules(NEW)), self.base, branch, []
            ), [])
        self.assertIn("警告: 読めない git の固定を飛ばします", out.getvalue())
        # 同じ固定を 2 か所に書くのは 1 つにまとめる
        same = {"project": {"optional-dependencies": {
            "a": [f"ml-eda[image] @ git+{EDA_URL}@{OLD[:7]}"],
            "b": [f"ml-eda[audio] @ git+{EDA_URL}@{OLD[:7]}"],
        }}}
        self.assertEqual(len(bump.pinned_targets(
            FakeShell(remote_rules(NEW)), self.base, same, []
        )), 1)


class DesignTableTest(unittest.TestCase):
    def test_update_only_decided_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            design = Path(temp) / "DESIGN.md"
            design.write_text(DESIGN, encoding="utf-8")
            changed = bump.update_design_table(
                design, {"ml-quest": {NEW}, "ml-eda": {OLD, NEW}}
            )
            text = design.read_text(encoding="utf-8")
        self.assertTrue(changed)
        self.assertIn("| ML-Quest | `bbbbbbb` | ML-Pathfinder", text)
        # バージョンが 2 つある行と表の外の行は書き換えない
        self.assertIn("| ML-EDA | `aaaaaaa` |", text)
        self.assertIn("| ML-Quest | `aaaaaaa` | 表の外", text)

    def test_warn_when_heading_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            design = Path(temp) / "DESIGN.md"
            design.write_text("# 設計\n\n本文\n", encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                changed = bump.update_design_table(design, {"ml-quest": {NEW}})
        self.assertFalse(changed)
        self.assertIn("警告: ", err.getvalue())


class FailedTestsTest(unittest.TestCase):
    def test_pick_names(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "x.log"
            log.write_text(
                "FAILED tests/test_a.py::test_one - AssertionError\n"
                " FAIL  src/a.test.ts > 見出し > 出る\n"
                "  1) [chromium] › e2e/journey.spec.ts:10:1 › 5 つの段階\n"
                "passed\n", encoding="utf-8"
            )
            names = bump.failed_tests(log)
        self.assertEqual(names, [
            "tests/test_a.py::test_one",
            "src/a.test.ts > 見出し > 出る",
            "[chromium] › e2e/journey.spec.ts:10:1 › 5 つの段階",
        ])


PLAYWRIGHT_LOG = """Running 3 tests using 1 worker
  1) [studio] › e2e/studio.spec.ts:12:5 › 問題を作る ──────────

    Test timeout of 60000ms exceeded.

    Error: locator.click: Target page, context or browser has been closed
    Call log:
      - waiting for getByRole('button', { name: '書き出す' })

      14 |   await page.getByRole('button', { name: '書き出す' }).click()
        at /work/tree/frontend/e2e/studio.spec.ts:14:58

  2) [journey] › e2e/journey.spec.ts:40:5 › 通す ──────────

    Error: expect(locator).toBeVisible() failed

    Locator: getByTitle('~/ml-projects/x')
    Expected: visible
      at journey.spec.ts:77:10
"""


class FailureDetailsTest(unittest.TestCase):
    def test_pick_locator_and_spec_line(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "e2e.log"
            log.write_text(PLAYWRIGHT_LOG, encoding="utf-8")
            details = bump.failure_details(log)
        self.assertEqual(details, {
            "[studio] › e2e/studio.spec.ts:12:5 › 問題を作る": (
                "getByRole('button', { name: '書き出す' })",
                "studio.spec.ts:14:58"
            ),
            "[journey] › e2e/journey.spec.ts:40:5 › 通す": (
                "getByTitle('~/ml-projects/x')", "journey.spec.ts:77:10"
            ),
        })


class RealGitWorktreeTest(unittest.TestCase):
    """
    本物の git の一時のリポジトリで, 作業ツリーの場所の比べ方 (リンクや
    /tmp のような別名) を確かめる
    """

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name).resolve()
        env = {
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
        }
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.shell = bump.Shell()
        origin = base / "origin.git"
        self.repo = base / "app"
        for args, cwd in (
            (["git", "init", "-q", "--bare", "-b", "main", str(origin)], base),
            (["git", "clone", "-q", str(origin), str(self.repo)], base),
        ):
            self.run_git(args, cwd)
        (self.repo / "a.txt").write_text("1", encoding="utf-8")
        for args in (["git", "add", "a.txt"], ["git", "commit", "-qm", "1"],
                     ["git", "push", "-q", "origin", "HEAD:main"],
                     ["git", "fetch", "-q", "origin", "main"]):
            self.run_git(args, self.repo)
        self.real = base / "real"
        self.link = base / "link"
        self.real.mkdir()
        self.link.symlink_to(self.real)
        self.run_git(["git", "worktree", "add", "-q", "-b", "bump-x",
                      str(self.real / "tree"), "origin/main"], self.repo)

    def run_git(self, args: list[str], cwd: Path) -> None:
        result = self.shell.run(args, cwd)
        self.assertEqual(result.code, 0, result.output)

    def test_clean_tree_through_link_is_removed(self) -> None:
        bump.prepare_tree(self.shell, self.repo, self.link / "tree", "bump-x")
        self.assertFalse((self.real / "tree").exists())
        branches = self.shell.run(["git", "branch", "--list", "bump-x"],
                                  self.repo).output
        self.assertEqual(branches.strip(), "")

    def test_dirty_tree_through_link_is_kept(self) -> None:
        (self.real / "tree" / "note.txt").write_text("x", encoding="utf-8")
        self.run_git(["git", "add", "note.txt"], self.real / "tree")
        with self.assertRaises(bump.BumpError) as caught:
            bump.prepare_tree(self.shell, self.repo, self.link / "tree",
                              "bump-x")
        self.assertIn("消えてしまう物", str(caught.exception))
        self.assertNotIn("rm -rf", str(caught.exception))
        self.assertTrue((self.real / "tree" / "note.txt").exists())


class BumpTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.repo = make_repo(self.base)
        self.work = self.base / "work"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def shell(
        self, extra: dict[tuple[str, ...], bump.Result],
        locked: str = NEW
    ) -> FakeShell:
        rules = remote_rules(NEW)
        rules.update(extra)
        lock = self.work / "tree" / "backend" / "uv.lock"
        return FakeShell(rules, {
            ("git", "worktree", "add"):
                lambda: make_tree(self.work / "tree"),
            ("uv", "lock"): lambda: lock.write_text(
                LOCK.replace(OLD, locked), encoding="utf-8"
            ),
        })

    def test_dry_run_lists_versions(self) -> None:
        shell = self.shell({})
        code, out = run_bump(shell, self.repo, [], take_all=True,
                             dry_run=True)
        self.assertEqual(code, 0)
        self.assertIn("ML-Quest (submodule): aaaaaaa → bbbbbbb", out)
        self.assertIn("ML-EDA (git の依存): aaaaaaa → bbbbbbb", out)
        self.assertFalse(shell.called("git", "worktree"))

    def test_no_change(self) -> None:
        shell = FakeShell(remote_rules(OLD))
        code, out = run_bump(shell, self.repo, ["ML-Quest"])
        self.assertEqual(code, 0)
        self.assertIn("変化なし", out)
        self.assertFalse(shell.called("git", "worktree"))
        self.assertFalse(shell.called("uv", "lock"))

    def test_wrong_uv(self) -> None:
        shell = self.shell({("uv", "--version"): bump.Result(0, "uv 0.9.0")})
        with self.assertRaises(bump.BumpError):
            run_bump(shell, self.repo, ["ML-Quest"], workdir=self.work)
        self.assertFalse(shell.called("git", "worktree"))

    def test_failed_check_stops_before_pr(self) -> None:
        shell = self.shell({
            ("make", "check"): bump.Result(
                2, "FAILED tests/test_api.py::test_status - assert\n"
            ),
        })
        code, out = run_bump(shell, self.repo, ["ML-Quest"],
                             workdir=self.work)
        self.assertEqual(code, 1)
        self.assertIn("落ちた検査: make check", out)
        self.assertIn("落ちたテスト: tests/test_api.py::test_status", out)
        self.assertIn(str(self.work / "logs" / "make-check.log"), out)
        self.assertIn(str(self.work / "tree"), out)
        self.assertFalse(shell.called("git", "commit"))
        self.assertFalse(shell.called("gh", "pr", "create"))

    def test_failed_e2e_shows_cause_state_and_next_steps(self) -> None:
        shell = self.shell({
            ("pnpm", "e2e"): bump.Result(1, PLAYWRIGHT_LOG),
            ("git", "status"): bump.Result(
                0, "M  ML-Quest\n M docs/DESIGN.md\n?? note.txt\n"
            ),
        })
        code, out = run_bump(shell, self.repo, ["ML-Quest"],
                             workdir=self.work, e2e=True)
        self.assertEqual(code, 1)
        self.assertIn("止まった操作: getByRole('button', { name: '書き出す' })",
                      out)
        self.assertIn("spec の行: studio.spec.ts:14:58", out)
        self.assertIn("コミット済み 0 件", out)
        self.assertIn("add 済み (未コミット) の変更 1 件: ML-Quest", out)
        self.assertIn("add していない変更 2 件: docs/DESIGN.md, note.txt", out)
        self.assertIn("(cd frontend && E2E_ACTION_TIMEOUT=30000 pnpm e2e)",
                      out)
        self.assertIn("\n     git add -- ML-Quest\n", out)
        self.assertIn("--body-file ", out)
        self.assertIn("--title ", out)
        self.assertTrue((self.work / "logs" / "pr-body.md").is_file())
        # e2e の待ちはスクリプトから渡す
        self.assertEqual(shell.envs[shell.calls.index(["pnpm", "e2e"])],
                         {"E2E_ACTION_TIMEOUT": "30000"})

    def test_ls_remote_error_stops(self) -> None:
        shell = self.shell({
            ("git", "ls-remote", "--exit-code"): bump.Result(128, "fatal")
        })
        with self.assertRaises(bump.BumpError) as caught:
            run_bump(shell, self.repo, ["ML-Quest"], workdir=self.work)
        self.assertIn("128", str(caught.exception))
        self.assertFalse(shell.called("git", "worktree", "add"))

    def test_branch_in_other_place_is_checked(self) -> None:
        other = self.base / "other"
        other.mkdir()
        listing = (f"worktree {self.repo}\nbranch refs/heads/main\n\n"
                   f"worktree {other}\nbranch refs/heads/bump-ml-quest-"
                   f"{NEW[:7]}\n")
        shell = self.shell({
            ("git", "rev-parse"): bump.Result(0, "abc\n"),
            ("git", "worktree", "list"): bump.Result(0, listing),
            ("git", "status"): bump.Result(0, " M note.txt\n"),
        })
        with self.assertRaises(bump.BumpError) as caught:
            run_bump(shell, self.repo, ["ML-Quest"], workdir=self.work)
        self.assertIn(str(other.resolve()), str(caught.exception))
        self.assertFalse(shell.called("git", "worktree", "remove"))
        shell = self.shell({
            ("git", "rev-parse"): bump.Result(0, "abc\n"),
            ("git", "worktree", "list"): bump.Result(0, listing),
            ("git", "status"): bump.Result(0, ""),
        })
        run_bump(shell, self.repo, ["ML-Quest"], workdir=self.work)
        self.assertTrue(shell.called(
            "git", "worktree", "remove", "--force", str(other.resolve())
        ))

    def test_logs_are_cleared_each_run(self) -> None:
        old = self.work / "logs" / "make-check.log"
        old.parent.mkdir(parents=True)
        old.write_text("FAILED tests/old.py::test_old\n", encoding="utf-8")
        shell = self.shell({
            ("make", "check"): bump.Result(2, "FAILED tests/new.py::t\n"),
        })
        _, out = run_bump(shell, self.repo, ["ML-Quest"], workdir=self.work)
        self.assertNotIn("tests/old.py", out)
        self.assertIn("tests/new.py::t", out)

    def test_stale_remote_branch_stops(self) -> None:
        shell = self.shell({
            ("git", "ls-remote", "--exit-code"): bump.Result(0, "x\trefs\n")
        })
        with self.assertRaises(bump.BumpError) as caught:
            run_bump(shell, self.repo, ["ML-Quest"], workdir=self.work)
        self.assertIn("git push origin --delete", str(caught.exception))
        self.assertFalse(shell.called("git", "worktree", "add"))

    def test_stale_clean_branch_is_recreated(self) -> None:
        shell = self.shell({
            ("git", "rev-parse"): bump.Result(0, "abc\n"),
            ("git", "rev-list"): bump.Result(0, "0\n"),
        })
        run_bump(shell, self.repo, ["ML-Quest"], workdir=self.work)
        self.assertTrue(shell.called("git", "branch", "-D"))
        self.assertTrue(shell.called("git", "worktree", "add"))

    def test_stale_branch_with_commits_is_kept(self) -> None:
        shell = self.shell({
            ("git", "rev-parse"): bump.Result(0, "abc\n"),
            ("git", "rev-list"): bump.Result(0, "2\n"),
        })
        with self.assertRaises(bump.BumpError) as caught:
            run_bump(shell, self.repo, ["ML-Quest"], workdir=self.work)
        self.assertIn("2 件", str(caught.exception))
        self.assertFalse(shell.called("git", "branch", "-D"))

    def test_stale_dirty_tree_is_kept(self) -> None:
        make_tree(self.work / "tree")
        shell = self.shell({
            ("git", "rev-parse"): bump.Result(0, "abc\n"),
            ("git", "worktree", "list"): bump.Result(
                0, f"worktree {self.work / 'tree'}\n"
            ),
            ("git", "status"): bump.Result(0, "M  ML-Quest\n"),
            ("git", "rev-list"): bump.Result(0, "0\n"),
        })
        with self.assertRaises(bump.BumpError) as caught:
            run_bump(shell, self.repo, ["ML-Quest"], workdir=self.work)
        message = str(caught.exception)
        self.assertIn("git worktree remove --force", message)
        self.assertIn("ML-Quest", message)
        self.assertFalse(shell.called("git", "worktree", "remove"))
        self.assertFalse(shell.called("git", "branch", "-D"))

    def test_dirty_tree_guides_its_own_branch_name(self) -> None:
        make_tree(self.work / "tree")
        shell = self.shell({
            ("git", "rev-parse"): bump.Result(0, "abc\n"),
            ("git", "worktree", "list"): bump.Result(
                0, f"worktree {self.work / 'tree'}\n"
                "branch refs/heads/bump-old-branch\n"
            ),
            ("git", "status"): bump.Result(0, "M  ML-Quest\n"),
            ("git", "rev-list"): bump.Result(0, "0\n"),
        })
        with self.assertRaises(bump.BumpError) as caught:
            run_bump(shell, self.repo, ["ML-Quest"], workdir=self.work)
        message = str(caught.exception)
        # 消すブランチは, 新しいブランチではなく, その作業ツリーのブランチ
        self.assertIn("git branch -D bump-old-branch", message)
        self.assertNotIn(f"git branch -D bump-ml-quest-{NEW[:7]}", message)

    def test_stale_clean_tree_is_removed(self) -> None:
        make_tree(self.work / "tree")
        shell = self.shell({
            ("git", "rev-parse"): bump.Result(0, "abc\n"),
            ("git", "worktree", "list"): bump.Result(
                0, f"worktree {self.work / 'tree'}\n"
            ),
            ("git", "status"): bump.Result(0, ""),
            ("git", "rev-list"): bump.Result(0, "0\n"),
        })
        shell.hooks[("git", "worktree", "remove")] = (
            lambda: shutil.rmtree(self.work / "tree")
        )
        run_bump(shell, self.repo, ["ML-Quest"], workdir=self.work)
        self.assertTrue(shell.called("git", "worktree", "remove", "--force"))
        self.assertTrue(shell.called("git", "worktree", "add"))

    def test_no_co_author_line_unless_given(self) -> None:
        # 共同作者を渡さなければ, コミットの末尾に共同作者の行を付けない
        shell = self.shell({
            ("git", "diff", "--quiet"): bump.Result(1, ""),
        })
        code, _ = run_bump(shell, self.repo, [], take_all=True,
                           workdir=self.work)
        self.assertEqual(code, 0)
        commit = next(c for c in shell.calls if c[:2] == ["git", "commit"])
        self.assertNotIn("Co-Authored-By", commit[3])
        self.assertEqual(
            commit[3], "ML-EDA と ML-Quest を最新の main に上げる"
        )

    def test_success_creates_pr(self) -> None:
        shell = self.shell({
            ("git", "diff", "--quiet"): bump.Result(1, ""),
            ("gh", "pr", "checks"): bump.Result(0, "backend\tpass\n"),
        })
        code, out = run_bump(shell, self.repo, [], take_all=True,
                             workdir=self.work, e2e=True, watch=True,
                             co_author=CO_AUTHOR)
        self.assertEqual(code, 0)
        # submodule を更新し, git の依存は lock で更新する
        self.assertTrue(shell.called("git", "checkout", "--detach", NEW))
        self.assertTrue(shell.called(
            "uv", "lock", "--upgrade-package", "ml-eda"
        ))
        self.assertTrue(shell.called("pnpm", "e2e"))
        self.assertTrue(shell.called(
            "git", "add", "--", "ML-Quest", "backend/uv.lock"
        ))
        commit = next(c for c in shell.calls if c[:2] == ["git", "commit"])
        self.assertTrue(commit[3].startswith(
            "ML-EDA と ML-Quest を最新の main に上げる\n\n"
        ))
        self.assertTrue(commit[3].endswith(f"\n\nCo-Authored-By: {CO_AUTHOR}"))
        create = next(
            c for c in shell.calls if c[:3] == ["gh", "pr", "create"]
        )
        body = create[create.index("--body") + 1]
        self.assertIn("ML-Quest (submodule): aaaaaaa → bbbbbbb", body)
        self.assertIn("- make check: 成功", body)
        self.assertTrue(body.rstrip().endswith(bump.PR_FOOTER))
        # プッシュ先は作業用のブランチで, main ではない
        push = next(c for c in shell.calls if c[:2] == ["git", "push"])
        self.assertTrue(push[-1].startswith("bump-"))
        self.assertNotIn("main", push)
        self.assertTrue(shell.called("gh", "pr", "checks"))
        self.assertIn("pull/7", out)

    def test_pr_url_ignores_warnings_in_apply(self) -> None:
        # gh の出力に警告の行が混ざっても, 作った PR の URL が出る
        shell = self.shell({
            ("git", "diff", "--quiet"): bump.Result(1, ""),
            ("gh", "pr", "create"): bump.Result(
                0, "hint: wait with gh event listen\n"
                "https://github.com/example/app/pull/9\n"
                "  - Event subscriptions are in preview and may not be "
                "enabled for your account.\n"
            ),
            ("gh", "pr", "checks"): bump.Result(0, "backend\tpass\n"),
        })
        code, out = run_bump(shell, self.repo, [], take_all=True,
                             workdir=self.work, watch=True)
        self.assertEqual(code, 0)
        self.assertIn("PR: https://github.com/example/app/pull/9", out)
        checks = next(c for c in shell.calls if c[:3] == ["gh", "pr", "checks"])
        self.assertEqual(checks[3], "https://github.com/example/app/pull/9")

    def test_no_pr_url_stops_after_push(self) -> None:
        # URL が拾えなければ, push 済みのまま止まり, 確かめ方を案内する
        shell = self.shell({
            ("git", "diff", "--quiet"): bump.Result(1, ""),
            ("gh", "pr", "create"): bump.Result(
                0, "  - Event subscriptions are in preview\n"
            ),
        })
        with self.assertRaises(bump.BumpError) as caught:
            run_bump(shell, self.repo, [], take_all=True, workdir=self.work)
        self.assertTrue(shell.called("git", "push"))
        self.assertIn("gh pr list --head bump-", str(caught.exception))
        self.assertIn(str(self.work / "tree"), str(caught.exception))
        self.assertFalse(shell.called("gh", "pr", "checks"))

    def test_lock_not_updated_stops(self) -> None:
        shell = self.shell({}, locked=OLD)
        with self.assertRaises(bump.BumpError) as caught:
            run_bump(shell, self.repo, ["ML-EDA"], workdir=self.work)
        self.assertIn("ml-eda のバージョンが bbbbbbb になりません",
                      str(caught.exception))
        self.assertIn(str(self.work / "tree"), str(caught.exception))
        self.assertFalse(shell.called("make", "check"))

    def test_no_changed_files(self) -> None:
        shell = self.shell({("git", "diff", "--quiet"): bump.Result(0, "")})
        code, out = run_bump(shell, self.repo, ["ML-EDA"], workdir=self.work)
        self.assertEqual(code, 0)
        self.assertIn("変わるファイルがありません", out)
        self.assertFalse(shell.called("make", "check"))
        self.assertFalse(shell.called("git", "commit"))

    def test_watch_retries_until_checks(self) -> None:
        answers = iter([
            bump.Result(1, "no checks reported on the 'x' branch"),
            bump.Result(0, "docs\tpass\n"),
        ])
        shell = self.shell({("git", "diff", "--quiet"): bump.Result(1, "")})
        original = shell.run

        def run(
            args: list[str], cwd: Path, log: Optional[Path] = None,
            env: Optional[dict[str, str]] = None
        ) -> bump.Result:
            if args[:3] == ["gh", "pr", "checks"]:
                shell.calls.append(args)
                return next(answers)
            return original(args, cwd, log, env)

        shell.run = run  # type: ignore[method-assign]
        code, out = run_bump(shell, self.repo, ["ML-Quest"],
                             workdir=self.work, watch=True)
        self.assertEqual(code, 0)
        self.assertEqual(shell.slept, [bump.CHECKS_INTERVAL])
        self.assertIn("docs\tpass", out)


class CoAuthorTest(unittest.TestCase):
    def test_line_from_name_or_whole_line(self) -> None:
        # "名前 <メール>" でも, 行ごとでも同じ行になる. 空は付けない
        expected = f"Co-Authored-By: {CO_AUTHOR}"
        self.assertEqual(bump.co_author_line(CO_AUTHOR), expected)
        self.assertEqual(bump.co_author_line(expected), expected)
        self.assertEqual(
            bump.co_author_line(f" co-authored-by: {CO_AUTHOR} "), expected
        )
        self.assertIsNone(bump.co_author_line(None))
        self.assertIsNone(bump.co_author_line("  "))

    def test_message_has_line_only_when_given(self) -> None:
        self.assertEqual(
            bump.commit_message("題", CO_AUTHOR),
            f"題\n\nCo-Authored-By: {CO_AUTHOR}"
        )
        self.assertEqual(bump.commit_message("題", None), "題")
        self.assertEqual(bump.commit_message("題", ""), "題")

    def test_option_and_environment(self) -> None:
        # 引数が環境変数より先. どちらも無ければ None
        with mock.patch.dict(os.environ, {bump.CO_AUTHOR_ENV: "環境 <e@x>"}):
            args = bump.parse_args(["ML-Studio", "--all"])
            self.assertEqual(args.co_author, "環境 <e@x>")
            args = bump.parse_args(["ML-Studio", "--co-author", "引数 <a@x>"])
            self.assertEqual(args.co_author, "引数 <a@x>")
        with mock.patch.dict(os.environ, clear=False):
            os.environ.pop(bump.CO_AUTHOR_ENV, None)
            args = bump.parse_args(["ML-Studio", "--all"])
            self.assertIsNone(args.co_author)


class ResolveRepoTest(unittest.TestCase):
    def test_name_is_not_read_as_path(self) -> None:
        # 今のディレクトリに同じ名前の submodule があっても, 名前は
        # ML-Studio の親の下で探す
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base / "ML-Pathfinder" / ".git").mkdir(parents=True)
            parent = base / "parent"
            (parent / "ML-Pathfinder" / ".git").mkdir(parents=True)
            shell = FakeShell({("git", "rev-parse"): bump.Result(
                0, f"{parent / 'ML-Studio' / '.git'}\n"
            )})
            here = os.getcwd()
            os.chdir(base)
            try:
                found = bump.resolve_repo(shell, "ML-Pathfinder")
                by_path = bump.resolve_repo(shell, "./ML-Pathfinder")
            finally:
                os.chdir(here)
            self.assertEqual(found, (parent / "ML-Pathfinder").resolve())
            self.assertEqual(by_path, (base / "ML-Pathfinder").resolve())


if __name__ == "__main__":
    unittest.main()
