"""
scripts/update.py (make update) と, scripts/check_extras.py の足した extra
の調べ方のテスト (標準の unittest. python -m unittest discover -s scripts)

本物の git で, 一時のディレクトリに origin と clone を作って確かめる.
依存の入れ直し (make setup) は偽のものに替える
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_extras  # noqa: E402
import update  # noqa: E402

# テストのコミットの作者 (CI に git の設定が無くても動くように)
GIT_ENV = {
    "GIT_AUTHOR_NAME": "test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}


def git(cwd: Path, *args: str) -> str:
    """
    テストの中で git を動かし, 標準出力を返す関数

    Parameters
    ----------
    cwd: Path
        動かす場所
    args: str
        git の引数

    Returns
    ----------
    output: str
        標準出力
    """
    done = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
        env={**os.environ, **GIT_ENV},
    )

    return done.stdout.strip()


class Installs:
    """偽の make setup (渡した extra と場所を記録し, 決めた値で終わる)"""

    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.calls: List[Tuple[List[str], Path]] = []

    def __call__(self, extras: List[str], root: Path) -> int:
        self.calls.append((extras, root))
        return self.code


class UpdateTest(unittest.TestCase):
    def setUp(self) -> None:
        # origin (bare) と, そこに 2 つのタグを置く作業場と, 使う人の clone
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.origin = base / "origin.git"
        self.work = base / "work"
        self.user = base / "user"
        git(base, "init", "--quiet", "--bare", "-b", "main", str(self.origin))
        git(base, "clone", "--quiet", str(self.origin), str(self.work))
        self.commit("a.txt", "1", "v0.1.0")
        self.commit("a.txt", "2", "v0.2.0")
        git(base, "clone", "--quiet", str(self.origin), str(self.user))
        git(self.user, "checkout", "--quiet", "--detach", "v0.1.0")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def commit(self, name: str, text: str, tag: str = "") -> None:
        """作業場でコミットし (タグも付け), origin に送る"""
        (self.work / name).write_text(text)
        git(self.work, "add", name)
        git(self.work, "commit", "--quiet", "-m", text)
        if tag:
            git(self.work, "tag", tag)
        git(self.work, "push", "--quiet", "--tags", "origin", "HEAD:main")

    def run_update(
        self, wanted: str = "", install: Optional[Installs] = None
    ) -> Tuple[int, str]:
        """使う人の clone で update を動かし, 終わりのコードと出力を返す"""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = update.update(
                self.user, wanted or None, install=install or Installs()
            )
        return code, out.getvalue()

    def head(self) -> str:
        return git(self.user, "describe", "--tags", "--always")

    def test_newest_tag(self) -> None:
        # 新しいタグを origin から取り, そのコミットに切り替えて入れ直す
        self.commit("a.txt", "3", "v0.10.0")
        installs = Installs()
        code, out = self.run_update(install=installs)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), "v0.10.0")
        self.assertEqual(installs.calls, [([], self.user)])
        self.assertIn("v0.1.0 から v0.10.0 に切り替えます", out)
        self.assertIn("ML-Studio を v0.10.0 に更新しました (前は v0.1.0)", out)

    def test_wanted_tag(self) -> None:
        # VERSION で渡したタグ (古いタグに戻すのもここ)
        code, out = self.run_update("v0.2.0")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), "v0.2.0")
        code, out = self.run_update("v0.1.0")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.head(), "v0.1.0")
        code, out = self.run_update("v9.9.9")
        self.assertEqual(code, 1)
        self.assertIn("v9.9.9 というタグはありません", out)
        self.assertIn("v0.2.0 v0.1.0", out)

    def test_same_tag(self) -> None:
        # 既に一番新しいタグなら, 切り替えずに依存だけを入れ直す
        git(self.user, "checkout", "--quiet", "--detach", "v0.2.0")
        installs = Installs()
        code, out = self.run_update(install=installs)
        self.assertEqual(code, 0, out)
        self.assertIn("既に v0.2.0 です", out)
        self.assertIn("v0.2.0 の依存を入れ直しました", out)
        self.assertEqual(len(installs.calls), 1)

    def test_local_changes(self) -> None:
        # 変えたファイルも, 追跡していないファイルもあれば何も変えずに止まる
        for name in ("a.txt", "new.txt"):
            (self.user / name).write_text("手元の変更")
            installs = Installs()
            code, out = self.run_update(install=installs)
            self.assertEqual(code, 1)
            self.assertIn("手元にコミットしていない変更がある", out)
            self.assertIn(name, out)
            self.assertEqual(self.head(), "v0.1.0")
            self.assertEqual(installs.calls, [])
            self.assertEqual((self.user / name).read_text(), "手元の変更")
            git(self.user, "checkout", "--quiet", "--", ".")
        # .gitignore にあるファイル (環境など) は変更として数えない
        (self.user / ".git" / "info" / "exclude").write_text(".venv/\n")
        (self.user / ".venv").mkdir()
        (self.user / ".venv" / "x").write_text("")
        (self.user / "new.txt").unlink()
        code, out = self.run_update()
        self.assertEqual(code, 0, out)

    def test_newer_than_tag(self) -> None:
        # main がタグより新しいときは, 黙って古いタグに戻さない
        self.commit("a.txt", "3")
        git(self.user, "fetch", "--quiet", "origin")
        git(self.user, "checkout", "--quiet", "origin/main")
        installs = Installs()
        code, out = self.run_update(install=installs)
        self.assertEqual(code, 1)
        self.assertIn("一番新しいタグ v0.2.0 より新しい", out)
        self.assertIn("make update VERSION=v0.2.0", out)
        self.assertEqual(installs.calls, [])

    def test_no_tags(self) -> None:
        for tag in ("v0.1.0", "v0.2.0"):
            git(self.work, "push", "--quiet", "origin", f":refs/tags/{tag}")
            git(self.user, "tag", "-d", tag)
        code, out = self.run_update()
        self.assertEqual(code, 1)
        self.assertIn("バージョンのタグ (v0.1.0 の形) がまだありません", out)

    def test_install_failed(self) -> None:
        # 依存の入れ直しで止まったら, 切り替えたことと次の手順を出す
        code, out = self.run_update(install=Installs(code=2))
        self.assertEqual(code, 1)
        self.assertEqual(self.head(), "v0.2.0")
        self.assertIn("依存の入れ直しで止まりました", out)

    def test_extras(self) -> None:
        # 今の環境の Python で調べた extra を, 切り替えた後に渡す
        python = self.user / "backend" / ".venv" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.write_text("")
        (self.user / ".git" / "info" / "exclude").write_text("backend/\n")
        calls: List[List[str]] = []

        def run(args: List[str], cwd: Path) -> Tuple[int, str]:
            if args[0] == str(python):
                calls.append(list(args))
                return 0, "timm einops"
            return update.run_command(args, cwd)

        installs = Installs()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = update.update(self.user, None, run=run, install=installs)
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(calls[0][1:], [
            str(self.user / "scripts" / "check_extras.py"), "--installed"
        ])
        self.assertEqual(installs.calls, [(["timm", "einops"], self.user)])
        self.assertIn("足した extra: timm einops", out.getvalue())


class InstalledExtrasTest(unittest.TestCase):
    def test_extra_requirements(self) -> None:
        names = check_extras.extra_requirements([
            "torch>=2.2",
            'timm>=1.0; extra == "timm"',
            "segmentation_models.pytorch>=0.3 ; extra == 'smp'",
            'ml-modelcontrol[timm,smp]; extra == "all"',
        ])
        self.assertEqual(names, {
            "timm": ["timm"],
            "smp": ["segmentation-models-pytorch"],
            "all": ["ml-modelcontrol"],
        })

    def test_pick_installed(self) -> None:
        names = {
            "timm": ["timm"],
            "einops": ["einops"],
            "torchvision": ["torchvision"],
            "all": ["ml-modelcontrol"],
        }
        present = {"timm", "torchvision", "ml-modelcontrol"}
        locked = {"torchvision", "ml-modelcontrol"}
        # 入っていない einops と, lock にあり make setup で入る torchvision
        # と all は, 足した extra に数えない
        self.assertEqual(
            check_extras.pick_installed(
                ["timm", "einops", "torchvision", "all"], names, present,
                locked,
            ),
            ["timm"],
        )


if __name__ == "__main__":
    unittest.main()
