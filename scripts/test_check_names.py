"""
scripts/check_names.py のリテラルの読み取りと除き方のテスト (標準の
unittest. python -m unittest discover -s scripts. 持ち主の表の import は
ML-Studio のバックエンドの環境が要るので, ここでは確かめない)
"""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_names  # noqa: E402
import check_parts  # noqa: E402


class ScriptLiteralsTest(unittest.TestCase):
    def literals(self, text: str) -> list[tuple[int, str]]:
        return list(check_names.script_literals(text))

    def test_quoted_strings(self) -> None:
        text = "const a = '検証用'\nconst b = \"テスト用\"\n"
        self.assertEqual(self.literals(text), [(1, "検証用"), (2, "テスト用")])

    def test_template_without_substitution(self) -> None:
        self.assertEqual(self.literals("x = `検証用`"), [(1, "検証用")])

    def test_template_with_substitution_is_skipped(self) -> None:
        # 置き換えを含むテンプレートは丸ごとの値ではないので出さない. 中の
        # 文字列は出す
        text = "x = `${a ? '検証用' : 'テスト用'} の数`"
        self.assertEqual(self.literals(text), [(1, "検証用"), (1, "テスト用")])

    def test_comments_are_skipped(self) -> None:
        text = "// '検証用'\n/* \"テスト用\" */\nconst a = 1\n"
        self.assertEqual(self.literals(text), [])

    def test_tag_text(self) -> None:
        text = "<th>\n  グループの数\n</th>\n<span>{n} 件</span>\n"
        self.assertIn((2, "グループの数"), self.literals(text))
        self.assertIn((4, "件"), self.literals(text))

    def test_regex_with_quote(self) -> None:
        # 正規表現の中の引用符で, 後ろの文字列を読み違えない
        text = "const r = /[\"']/g\nconst a = '検証用'\n"
        self.assertEqual(self.literals(text), [(2, "検証用")])

    def test_division_is_not_regex(self) -> None:
        text = "const a = b / 2\nconst c = '検証用' / 1\n"
        self.assertEqual(self.literals(text), [(2, "検証用")])

    def test_closing_tag_is_not_regex(self) -> None:
        # 閉じタグの / を正規表現の始まりと読んで, 後ろを読み落とさない
        text = "<b>x</b> {a ? '検証用' : ''}\n<p><b>y</b>テスト用</p>\n"
        self.assertIn((1, "検証用"), self.literals(text))
        self.assertIn((2, "テスト用"), self.literals(text))

    def test_self_closing_tag_is_not_regex(self) -> None:
        # 自分で閉じるタグの / を正規表現の始まりと読んで, 後ろを読み落とさない
        text = (
            "<Foo x={y} /> {a ? '検証用' : ''}\n"
            "<Bar /> {'テスト用'}\n"
            "<Baz a={[1]} />{'学習用'}\n"
        )
        found = self.literals(text)
        self.assertIn((1, "検証用"), found)
        self.assertIn((2, "テスト用"), found)
        self.assertIn((3, "学習用"), found)

    def test_regex_after_brace_is_still_skipped(self) -> None:
        # } の後の正規表現は今までどおり文字列として拾わない
        text = "if (a) {}\n/'検証用'/.test(s)\n"
        self.assertNotIn((2, "検証用"), self.literals(text))

    def test_unclosed_string_stops_at_line_end(self) -> None:
        text = "<p>It's</p>\nconst a = '検証用'\n"
        self.assertIn((2, "検証用"), self.literals(text))


class PythonLiteralsTest(unittest.TestCase):
    def test_docstrings_and_fstrings_are_skipped(self) -> None:
        text = (
            '"""検証用"""\n'
            "def f() -> str:\n"
            '    """テスト用"""\n'
            '    return f"{x}検証用" + "テスト用"\n'
        )
        self.assertEqual(
            list(check_names.python_literals(text)), [(4, "テスト用")]
        )


class FilterTest(unittest.TestCase):
    def test_is_shown(self) -> None:
        self.assertFalse(check_names.is_shown("loss"))
        self.assertFalse(check_names.is_shown("済み"))
        self.assertFalse(check_names.is_shown("値 "))
        self.assertTrue(check_names.is_shown("検証用"))
        self.assertTrue(check_names.is_shown("Qini 係数"))

    def test_repository(self) -> None:
        cases = {
            "ML-Fathom/ML-EDA/src/ml_eda/names.py": "ML-EDA",
            "ML-Provide/frontend/src/lib/a.ts": "ML-Provide",
            "frontend/src/lib/overview.ts": "ML-Studio",
        }
        for path, name in cases.items():
            self.assertEqual(check_names.repository(Path(path)), name)

    def test_is_skipped(self) -> None:
        excluded = {Path("/x/names.py")}
        for path in (
            "/r/ML-Provide/frontend/src/lib/a.test.ts",
            "/r/ML-Provide/frontend/src/test/a.ts",
            "/r/ML-Provide/frontend/e2e/a.ts",
            "/r/ML-Provide/backend/tests/test_a.py",
            "/r/ML-Provide/frontend/src/api/schema.d.ts",
            "/x/names.py",
        ):
            self.assertTrue(check_names.is_skipped(Path(path), excluded), path)
        self.assertFalse(
            check_names.is_skipped(
                Path("/r/ML-Provide/frontend/src/lib/a.ts"), excluded
            )
        )

    def test_is_skipped_looks_below_base(self) -> None:
        # ML-Studio を build という名前のディレクトリの下に取り出しても,
        # 走査する所の下だけを比べるので全てを飛ばさない
        base = Path("/build/ML-Provide/frontend/src")
        self.assertFalse(
            check_names.is_skipped(base / "lib" / "a.ts", set(), base)
        )
        self.assertTrue(
            check_names.is_skipped(base / "test" / "a.ts", set(), base)
        )


class AllowedTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.temp)

    def test_read_allowed(self) -> None:
        path = self.temp / "allow.txt"
        path.write_text(
            "# コメント\n\nML-Fathom/a.py: 検証用: 偶然の一致\n", encoding="utf-8"
        )
        self.assertEqual(
            check_names.read_allowed(path), {("ML-Fathom/a.py", "検証用")}
        )

    def test_reason_is_required(self) -> None:
        path = self.temp / "allow.txt"
        path.write_text("ML-Fathom/a.py: 検証用\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            check_names.read_allowed(path)

    def test_listed_pairs_are_well_formed(self) -> None:
        # 許可の一覧の各行が形どおりで, 理由を持つこと (使われているかは
        # check_names.py の本体が確かめる)
        path = Path(check_names.__file__).parent / check_names.ALLOW_NAME
        self.assertTrue(check_names.read_allowed(path))


class FindCopiesTest(unittest.TestCase):
    def test_same_repository_is_skipped(self) -> None:
        # 持ち主と同じリポジトリの中は出さず, 別のリポジトリだけを出す
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        own = root / "ML-Fathom" / "ML-EDA" / "src" / "a.py"
        other = root / "ML-Provide" / "frontend" / "src" / "b.ts"
        for path, text in ((own, "A = '検証用'\n"), (other, "a = '検証用'\n")):
            path.parent.mkdir(parents=True)
            path.write_text(text, encoding="utf-8")
        owners = {"検証用": [("ml_eda.names.SPLIT", "ML-EDA")]}
        copies = check_names.find_copies(
            root, owners, set(), [own.parent, other.parent]
        )
        self.assertEqual(
            copies,
            [
                (
                    "ML-Provide/frontend/src/b.ts",
                    1,
                    "検証用",
                    "ml_eda.names.SPLIT",
                )
            ],
        )


class StaleCopiesTest(unittest.TestCase):
    """
    名前の写し (names.json) と ML-Quest の表を比べる所のテスト. ML-Quest の
    表は import せず, 手で作った表を渡す
    """

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.tables: dict[str, Any] = {
            "metrics": {"rmse": "RMSE", "order_cost": "発注の損"},
            "evaluation_columns": {
                "demand": {"order_cost": "発注の損", "rows": "行の数"},
            },
        }
        # 全てのアプリの画面のディレクトリ (check_names.main が submodule の
        # 取り忘れを確認するため)
        for app in check_parts.APPS:
            (self.root / app / "frontend").mkdir(parents=True)
        for app in check_names.QUEST_COPY_APPS:
            self.write(app, {"tasks": {}, **self.tables})
        # 段階の画面のファイルが持つ名前 (screen_owners の返す値)
        self.screens: tuple[dict[str, Any], list[str]] = ({}, [])
        # screen_owners が投げるエラー (None なら self.screens を返す)
        self.screens_error: Exception | None = None

    def write(self, app: str, names: Any) -> None:
        path = self.root / app / check_names.QUEST_COPY
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(names, ensure_ascii=False)
        path.write_text(text, encoding="utf-8")

    def run_main(self) -> tuple[int, str]:
        # 持ち主の表の読み込みと走査は空にし, 名前の写しの比べだけを動かす
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(
                mock.patch.object(check_names, "ROOT", self.root)
            )
            stack.enter_context(
                mock.patch.object(
                    check_names, "owner_tables", return_value=({}, set(), [])
                )
            )
            stack.enter_context(
                mock.patch.object(
                    check_names,
                    "screen_owners",
                    return_value=self.screens,
                    side_effect=self.screens_error,
                )
            )
            stack.enter_context(
                mock.patch.object(check_names, "source_roots", return_value=[])
            )
            stack.enter_context(
                mock.patch.object(
                    check_names, "read_allowed", return_value=set()
                )
            )
            stack.enter_context(
                mock.patch.object(
                    check_names, "quest_tables", return_value=self.tables
                )
            )
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            code = check_names.main([])
        return code, out.getvalue()

    def test_same_copies(self) -> None:
        # 写しのキー以外の表 (tasks) は見ない
        self.assertEqual(check_names.stale_copies(self.root, self.tables), [])
        code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("名前の写しは ML-Quest の表と同じです", out)

    def test_changed_name(self) -> None:
        # ML-Quest で名前を変えたのに, 写しを作り直していない
        demand = self.tables["evaluation_columns"]["demand"]
        demand["order_cost"] = "発注のコスト"
        stale = check_names.stale_copies(self.root, self.tables)
        self.assertEqual(len(stale), len(check_names.QUEST_COPY_APPS))
        self.assertTrue(
            stale[0].startswith(
                "ML-Dashboard/frontend/src/test/names.json: "
                "evaluation_columns.demand.order_cost が違います"
            ),
            stale[0],
        )
        self.assertIn("発注の損", stale[0])
        self.assertIn("発注のコスト", stale[0])

    def test_added_and_removed_keys(self) -> None:
        # ML-Quest で足したキーと消したキーを, どちらも出す
        self.tables["metrics"]["miou"] = "mIoU"
        del self.tables["metrics"]["rmse"]
        stale = check_names.stale_copies(self.root, self.tables)
        place = "ML-Fathom/frontend/src/test/names.json"
        self.assertIn(f"{place}: metrics.miou が写しにありません", stale)
        self.assertIn(f"{place}: metrics.rmse は ML-Quest にありません", stale)

    def test_missing_table(self) -> None:
        self.write("ML-Provide", {"metrics": self.tables["metrics"]})
        self.assertEqual(
            check_names.stale_copies(self.root, self.tables),
            [
                "ML-Provide/frontend/src/test/names.json: "
                "evaluation_columns がありません"
            ],
        )

    def test_main_returns_1_when_copy_differs(self) -> None:
        names = {**self.tables, "metrics": {"rmse": "RMSE"}}
        self.write("ML-Provide", names)
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn(
            "ML-Provide/frontend/src/test/names.json: "
            "metrics.order_cost が写しにありません",
            out,
        )
        self.assertIn("名前の写しが ML-Quest の表と 1 か所違います", out)

    def test_main_returns_2_when_copy_is_missing(self) -> None:
        path = self.root / "ML-Dashboard" / check_names.QUEST_COPY
        path.unlink()
        code, _ = self.run_main()
        self.assertEqual(code, 2)

    def test_main_returns_2_when_copy_is_unreadable(self) -> None:
        path = self.root / "ML-Fathom" / check_names.QUEST_COPY
        path.write_text("{", encoding="utf-8")
        code, _ = self.run_main()
        self.assertEqual(code, 2)

    def test_main_returns_1_when_screen_name_is_gone(self) -> None:
        # 段階の画面で名前を変えて, 案内が写した名前が無くなった
        gone = "ML-Fathom/frontend/src/a.tsx に「書き出し中…」がありません"
        self.screens = ({}, [gone])
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn(gone, out)
        self.assertIn("段階の画面で見つけられない所が 1 件あります", out)

    def test_main_returns_2_when_screen_file_is_unreadable(self) -> None:
        # 持ち主の画面のファイルはあるが, 読めない
        self.screens_error = PermissionError("ProjectExport.tsx")
        code, _ = self.run_main()
        self.assertEqual(code, 2)

    def test_main_returns_2_when_screen_file_is_not_utf8(self) -> None:
        # 持ち主の画面のファイルが UTF-8 で読めない
        self.screens_error = UnicodeDecodeError(
            "utf-8", b"\xff", 0, 1, "invalid start byte"
        )
        code, _ = self.run_main()
        self.assertEqual(code, 2)


class ScreenOwnersTest(unittest.TestCase):
    """
    段階の画面のファイルが持つ名前 (SCREEN_OWNERS) を読む所のテスト. 持ち主
    のファイルは手で作る
    """

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.place = Path("ML-Fathom/frontend/src/features/Export.tsx")
        path = self.root / self.place
        path.parent.mkdir(parents=True)
        path.write_text(
            "<Button>{busy ? '書き出し中…' : '書き出す'}</Button>\n",
            encoding="utf-8",
        )

    def read(
        self, names: tuple[str, ...]
    ) -> tuple[dict[str, list[tuple[str, str]]], list[str]]:
        owners = ((self.place, names),)
        with mock.patch.object(check_names, "SCREEN_OWNERS", owners):
            return check_names.screen_owners(self.root)

    def test_name_in_owner_file(self) -> None:
        owners, missing = self.read(("書き出し中…",))
        place = self.place.as_posix()
        self.assertEqual(owners, {"書き出し中…": [(place, "ML-Fathom")]})
        self.assertEqual(missing, [])

    def test_name_gone_from_owner_file(self) -> None:
        # 無くなった名前も持ち主に入れ, 写しとして数える
        owners, missing = self.read(("書き出しています…",))
        self.assertIn("書き出しています…", owners)
        self.assertEqual(
            missing,
            [f"{self.place.as_posix()} に「書き出しています…」がありません"],
        )

    def test_owner_file_gone(self) -> None:
        # 段階の画面でファイルを動かした. 名前は持ち主に入れ, ファイルが無い
        # ことを出す
        (self.root / self.place).unlink()
        owners, missing = self.read(("書き出し中…",))
        self.assertIn("書き出し中…", owners)
        self.assertEqual(missing, [f"{self.place.as_posix()} がありません"])

    def test_listed_owner_files_have_names(self) -> None:
        # ML-Studio の SCREEN_OWNERS のファイルと名前が, 今の段階の画面に
        # あること (持ち主のアプリの submodule を取っていなければ見ない)
        root = Path(check_names.__file__).resolve().parent.parent
        apps = {place.parts[0] for place, _ in check_names.SCREEN_OWNERS}
        if not all((root / app / "frontend").is_dir() for app in apps):
            self.skipTest("submodule を取っていません")
        _, missing = check_names.screen_owners(root)
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
