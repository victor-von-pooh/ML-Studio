"""
scripts/check_repository_table.py の表の作り方と比べ方のテスト (標準の
unittest. python -m unittest discover -s scripts. ML-Quest の表の読み込みは
ML-Studio のバックエンドの環境が要るので, ここでは仮の行で確かめる)
"""

import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_repository_table as table  # noqa: E402

# 仮の行 (question_table() と同じ形)
ROWS = [
    {"key": "issue.owner", "section": 1, "section_title": "課題",
     "title": "誰の課題ですか", "kind": "text", "required": True,
     "choices": []},
    {"key": "ml.use", "section": 5, "section_title": "機械学習の役割",
     "title": "機械学習を使いますか", "kind": "boolean", "required": True,
     "choices": [{"value": True, "label": "はい"},
                 {"value": False, "label": "いいえ"}]},
    {"key": "ml.parts.N.evaluation.metric", "section": 8,
     "section_title": "学習で見る指標", "title": "最も良いモデルを何で選びますか",
     "kind": "choice", "required": True,
     "choices": [
         {"value": "mae", "label": "MAE (小さいほど良い)"},
         {"value": "loss", "label": "cross-entropy loss (小さいほど良い)"},
         {"value": "loss", "label": "loss (検証用の分割。小さいほど良い)"},
         {"value": "loss", "label": "loss (報酬の和の平均の符号を反転)"},
     ]},
    {"key": "ml.parts.N.type", "section": 5,
     "section_title": "機械学習の役割", "title": "この段に近い型はどれですか",
     "kind": "choice", "required": False,
     "choices": [{"value": "manual", "label": "どれにも近くない（1 つずつ答える）"}]},
]


class RenderTest(unittest.TestCase):
    def test_short_label(self) -> None:
        # 括弧の前だけを名前にする (半角と全角の括弧)
        self.assertEqual(table.short_label("予測する (正解が 1 つ)"), "予測する")
        self.assertEqual(
            table.short_label("どれにも近くない（1 つずつ答える）"), "どれにも近くない"
        )
        self.assertEqual(table.short_label("日"), "日")

    def test_choices_merge_and_drop_same_name(self) -> None:
        # 値と同じ名前は値だけ, 同じ値の違う名前は 1 つにまとめる
        text = table.choices_text(ROWS[2]["choices"])
        self.assertEqual(text, "`mae`, `loss` (cross-entropy loss / loss)")

    def test_boolean_values_are_yaml(self) -> None:
        text = table.choices_text(ROWS[1]["choices"])
        self.assertEqual(text, "`true` (はい), `false` (いいえ)")

    def test_sections_in_order_keep_row_order(self) -> None:
        # 節の番号の順に並べ, 同じ節の中は元の順 (型の行は use の後)
        text = table.render(ROWS)
        headings = [line for line in text.splitlines() if line.startswith("###")]
        self.assertEqual(
            headings,
            ["### 1 の節: 課題", "### 5 の節: 機械学習の役割",
             "### 8 の節: 学習で見る指標"],
        )
        self.assertLess(text.index("`ml.use`"), text.index("`ml.parts.N.type`"))
        self.assertIn("| `ml.parts.N.type` | この段に近い型はどれですか | "
                      "選べる値の 1 つ | 任意 | `manual` (どれにも近くない) |", text)

    def test_open_choice_says_answer_decides(self) -> None:
        # 選べる値が答えで決まる問いは, 書き方の列で伝え, 値の欄を空にする
        rows = [{**ROWS[0], "key": "action.part", "kind": "choice"}]
        self.assertIn("| 今の答えで決まる値の 1 つ | 必須 |  |", table.render(rows))

    def test_pipe_is_escaped(self) -> None:
        rows = [{**ROWS[0], "title": "A | B"}]
        self.assertIn("A \\| B", table.render(rows))

    def test_unknown_kind_stops(self) -> None:
        rows = [{**ROWS[0], "kind": "new_kind"}]
        with self.assertRaises(ValueError):
            table.render(rows)


class GuideTest(unittest.TestCase):
    def setUp(self) -> None:
        # 仮の手引き (印の間に作った表を置く)
        self.temp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.temp)
        self.guide = self.temp / "REPOSITORY.md"
        self.text = (
            "# 手引き\n\n" + table.TABLE_START + "\n"
            + table.built_table(ROWS) + table.TABLE_END + "\n\n後ろの文\n"
        )
        self.guide.write_text(self.text, encoding="utf-8")
        patches = [
            mock.patch.object(table, "GUIDE", self.guide),
            mock.patch.object(table, "ROOT", self.temp),
            mock.patch.object(table, "quest_rows", lambda: ROWS),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def run_main(self, *args: str) -> int:
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            return table.main(list(args))

    def test_same_table_passes(self) -> None:
        self.assertEqual(self.run_main(), 0)

    def test_changed_table_fails_and_write_fixes(self) -> None:
        # 手で直した表は落ち, --write で ML-Quest の表に戻る
        self.guide.write_text(
            self.text.replace("誰の課題ですか", "誰の課題か"), encoding="utf-8"
        )
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.run_main("--write"), 0)
        self.assertEqual(self.guide.read_text(encoding="utf-8"), self.text)
        self.assertEqual(self.run_main(), 0)

    def test_missing_mark_stops(self) -> None:
        self.guide.write_text(
            self.text.replace(table.TABLE_END, ""), encoding="utf-8"
        )
        self.assertEqual(self.run_main(), 2)


if __name__ == "__main__":
    unittest.main()
