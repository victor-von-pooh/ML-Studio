"""
scripts/bump_submodules.py のテスト (標準の unittest. python -m unittest
discover -s scripts). git, gh, uv は偽の Shell に差し替える
"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Callable, Optional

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

### 共通のライブラリの版

| ライブラリ | 版 | 使うアプリ |
| --- | --- | --- |
| ML-Quest | `aaaaaaa` | ML-Pathfinder (submodule) |
| ML-EDA | `aaaaaaa` | ML-Fathom (submodule) |

## 9. 次の節

| ML-Quest | `aaaaaaa` | 表の外 |
"""


class FakeShell(bump.Shell):
    """
    コマンドの頭ごとに決めた結果を返し, 流したコマンドを記録する偽の
    Shell
    """

    def __init__(
        self, rules: dict[tuple[str, ...], bump.Result],
        hooks: Optional[dict[tuple[str, ...], Callable[[], None]]] = None
    ) -> None:
        self.rules = rules
        self.hooks = hooks or {}
        self.calls: list[list[str]] = []

    def run(
        self, args: list[str], cwd: Path, log: Optional[Path] = None
    ) -> bump.Result:
        self.calls.append(args)
        for head, hook in self.hooks.items():
            if tuple(args[:len(head)]) == head:
                hook()
        # 一番長く合う頭の結果 (無ければ通ったことにする)
        matched = [head for head in self.rules
                   if tuple(args[:len(head)]) == head]
        result = (self.rules[max(matched, key=len)] if matched
                  else bump.Result(0, ""))
        if log is not None:
            log.write_text(result.output, encoding="utf-8")
        return result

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

    def test_title(self) -> None:
        def target(name: str) -> bump.Target:
            return bump.Target(name, "submodule", name, "", OLD, NEW)

        self.assertEqual(bump.pr_title([target("ML-Quest")]),
                         "ML-Quest を main の最新の版に更新する")
        self.assertEqual(
            bump.pr_title([target("ML-Quest"), target("ML-Inference")]),
            "ML-Inference と ML-Quest を main の最新の版に更新する"
        )
        self.assertTrue(bump.pr_title(
            [target("ML-Quest"), target("ML-Found"), target("ML-EDA")]
        ).startswith("ML-EDA, ML-Found, ML-Quest を"))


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
        # 版が 2 つある行と表の外の行は書き換えない
        self.assertIn("| ML-EDA | `aaaaaaa` |", text)
        self.assertIn("| ML-Quest | `aaaaaaa` | 表の外", text)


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


class BumpTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.repo = make_repo(self.base)
        self.work = self.base / "work"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def shell(self, extra: dict[tuple[str, ...], bump.Result]) -> FakeShell:
        rules = remote_rules(NEW)
        rules.update(extra)
        return FakeShell(rules, {
            ("git", "worktree", "add"): lambda: make_tree(self.work / "tree")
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

    def test_success_creates_pr(self) -> None:
        shell = self.shell({
            ("git", "diff", "--quiet"): bump.Result(1, ""),
            ("gh", "pr", "checks"): bump.Result(0, "backend\tpass\n"),
        })
        code, out = run_bump(shell, self.repo, [], take_all=True,
                             workdir=self.work, e2e=True, watch=True)
        self.assertEqual(code, 0)
        # submodule を上げ, git の依存は lock で上げる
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
            "ML-EDA と ML-Quest を main の最新の版に更新する\n\n"
        ))
        self.assertTrue(commit[3].endswith(bump.CO_AUTHOR))
        create = next(
            c for c in shell.calls if c[:3] == ["gh", "pr", "create"]
        )
        body = create[create.index("--body") + 1]
        self.assertIn("ML-Quest (submodule): aaaaaaa → bbbbbbb", body)
        self.assertIn("- make check: 通った", body)
        self.assertTrue(body.rstrip().endswith(bump.PR_FOOTER))
        self.assertTrue(shell.called("gh", "pr", "checks"))
        self.assertIn("pull/7", out)


if __name__ == "__main__":
    unittest.main()
