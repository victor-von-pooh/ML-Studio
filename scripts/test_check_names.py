"""
scripts/check_names.py のリテラルの読み取りと除き方のテスト (標準の
unittest. python -m unittest discover -s scripts. 持ち主の表の import は
ML-Studio のバックエンドの環境が要るので, ここでは確かめない)
"""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_names  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
