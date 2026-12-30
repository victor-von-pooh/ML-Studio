"""
scripts/check_parts.py の比べのテスト (標準の unittest. python -m unittest
discover -s scripts)
"""
import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_parts  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class CheckPartsTest(unittest.TestCase):
    def setUp(self) -> None:
        # 正のファイルをコピーした仮の ML-Studio と, ライブラリを並べる場所
        self.temp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.temp)
        self.root = self.temp / "studio"
        self.libraries = self.temp / "libraries"
        shutil.copytree(ROOT / "parts", self.root / "parts")
        for app in check_parts.APPS:
            (self.root / app / "frontend").mkdir(parents=True)
        for library in check_parts.LIBRARIES:
            (self.libraries / library).mkdir(parents=True)

    def canon(self, name: str) -> bytes:
        return (self.root / "parts" / name).read_bytes()

    def put(self, path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def copy_all_words(self, data: bytes) -> None:
        for app in check_parts.APPS:
            for place in check_parts.APP_WORD_COPIES:
                self.put(self.root / app / place, data)
        for library in check_parts.LIBRARIES:
            self.put(self.libraries / library / check_parts.LIBRARY_WORD_COPY,
                     data)

    def words(self, libraries: Path | None) -> tuple[list[str], str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            differences = check_parts.report_words(self.root, libraries)
        return differences, out.getvalue()

    def test_canon_words_compile(self) -> None:
        # 正の語の表が並びで, 各行の正規表現が Python の re で読める
        entries = json.loads(
            (ROOT / "parts" / check_parts.WORDS_NAME).read_text("utf-8")
        )
        self.assertIsInstance(entries, list)
        self.assertTrue(entries)
        for entry in entries:
            self.assertEqual(set(entry), {"pattern", "instead"})
            re.compile(entry["pattern"])

    def test_app_words_missing(self) -> None:
        # アプリのコピーが無いときは差に数える
        self.copy_all_words(self.canon(check_parts.WORDS_NAME))
        (self.root / "ML-Pathfinder" / check_parts.APP_WORD_COPIES[1]).unlink()
        differences, out = self.words(self.libraries)
        line = ("ML-Pathfinder: frontend/src/screenWords.json がありません "
                "(正をコピーしてください)")
        self.assertEqual(differences, [line])
        self.assertIn(line, out)

    def test_library_words_not_copied_yet(self) -> None:
        # ライブラリのコピーが無いときは出すだけで差に数えない
        for app in check_parts.APPS:
            for place in check_parts.APP_WORD_COPIES:
                self.put(self.root / app / place,
                         self.canon(check_parts.WORDS_NAME))
        differences, out = self.words(self.libraries)
        self.assertEqual(differences, [])
        self.assertIn(
            "ML-Found: tests/screen_words.json はまだコピーしていません", out
        )

    def test_words_match(self) -> None:
        self.copy_all_words(self.canon(check_parts.WORDS_NAME))
        differences, out = self.words(self.libraries)
        self.assertEqual(differences, [])
        self.assertIn(
            "ML-Dashboard: backend/tests/screen_words.json は合っています",
            out,
        )
        self.assertIn("ML-EDA: tests/screen_words.json は合っています", out)

    def test_words_differ(self) -> None:
        # コピーが 1 バイトでも違えば差に数える
        self.copy_all_words(self.canon(check_parts.WORDS_NAME))
        changed = self.canon(check_parts.WORDS_NAME).replace(
            "ユーザー".encode(), "利用者".encode(), 1
        )
        self.put(self.root / "ML-Fathom" / check_parts.APP_WORD_COPIES[1],
                 changed)
        self.put(self.libraries / "ML-Quest" / check_parts.LIBRARY_WORD_COPY,
                 changed)
        differences, _ = self.words(self.libraries)
        self.assertEqual(differences, [
            "ML-Fathom: frontend/src/screenWords.json が正と違います (2 行)",
            "ML-Quest: tests/screen_words.json が正と違います (2 行)",
        ])

    def test_libraries_only_when_given(self) -> None:
        self.copy_all_words(self.canon(check_parts.WORDS_NAME))
        differences, out = self.words(None)
        self.assertEqual(differences, [])
        self.assertNotIn("ML-Quest", out)

    def test_missing_library_and_submodule(self) -> None:
        # 取っていない submodule と, 渡した場所に無いライブラリは差に数える
        self.copy_all_words(self.canon(check_parts.WORDS_NAME))
        shutil.rmtree(self.root / "ML-Provide")
        shutil.rmtree(self.libraries / "ML-Inference")
        differences, _ = self.words(self.libraries)
        self.assertEqual(differences, [
            "ML-Provide: submodule を取っていません",
            f"ML-Inference: {self.libraries / 'ML-Inference'} がありません",
        ])

    def stage_names(self) -> tuple[list[str], str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            differences = check_parts.report_stage_names(self.root)
        return differences, out.getvalue()

    def test_canon_stage_names_shape(self) -> None:
        # 正の段階の名前の表は 5 つの段階と 7 つの状態を持つ
        names = json.loads(
            (ROOT / "parts" / check_parts.STAGE_NAMES_NAME).read_text("utf-8")
        )
        self.assertEqual(
            list(names["stages"]),
            ["problem", "data", "model", "train", "infer"],
        )
        self.assertEqual(
            set(names["states"]),
            {"skip", "blocked", "running", "stale", "partial", "done",
             "none"},
        )

    def test_stage_names_studio_copies(self) -> None:
        # ML-Studio 自身のコピーは無ければ差に数え, アプリのコピーは
        # 無くても数えない
        canon = self.canon(check_parts.STAGE_NAMES_NAME)
        self.put(self.root / check_parts.STUDIO_STAGE_COPIES[0], canon)
        differences, out = self.stage_names()
        self.assertEqual(differences, [
            "ML-Studio: backend/src/ml_studio/stage_names.json がありません "
            "(正をコピーしてください)",
        ])
        self.assertIn(
            "ML-Fathom: frontend/src/components/stage-names.json は"
            "まだコピーしていません",
            out,
        )

    def test_stage_names_differ(self) -> None:
        # コピーが正と違えば, アプリのコピーも差に数える
        canon = self.canon(check_parts.STAGE_NAMES_NAME)
        for place in check_parts.STUDIO_STAGE_COPIES:
            self.put(self.root / place, canon)
        changed = canon.replace("済み".encode(), "完了".encode(), 1)
        self.put(self.root / "ML-Dashboard" / check_parts.APP_STAGE_COPY,
                 changed)
        differences, _ = self.stage_names()
        self.assertEqual(differences, [
            "ML-Dashboard: frontend/src/components/stage-names.json が"
            "正と違います (2 行)",
        ])

    def unexpected(self) -> tuple[list[str], str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            differences = check_parts.report_unexpected(self.root)
        return differences, out.getvalue()

    def test_canon_unexpected_shape(self) -> None:
        # 正の固定の文は理由と, 受けずに上がってきた例外の文の 2 つ. 後者は
        # 「処理に失敗しました。」に理由を続けた文
        messages = json.loads(
            (ROOT / "parts" / check_parts.UNEXPECTED_NAME).read_text("utf-8")
        )
        self.assertEqual(set(messages), {"reason", "message"})
        self.assertEqual(
            messages["message"], "処理に失敗しました。" + messages["reason"]
        )

    def test_unexpected_copies(self) -> None:
        # 無いコピーは数えず, 正と違うコピーは差に数える
        canon = self.canon(check_parts.UNEXPECTED_NAME)
        self.put(self.root / "ML-Fathom" / check_parts.APP_UNEXPECTED_COPY,
                 canon)
        changed = canon.replace("処理に".encode(), "処理を".encode(), 1)
        self.put(self.root / "ML-Provide" / check_parts.APP_UNEXPECTED_COPY,
                 changed)
        differences, out = self.unexpected()
        self.assertEqual(differences, [
            "ML-Provide: backend/tests/unexpected_messages.json が"
            "正と違います (2 行)",
        ])
        self.assertIn(
            "ML-Fathom: backend/tests/unexpected_messages.json は合っています",
            out,
        )
        self.assertIn(
            "ML-Pathfinder: backend/tests/unexpected_messages.json は"
            "まだコピーしていません",
            out,
        )

    def test_finder_copies(self) -> None:
        # Finder を使う 3 つのアプリだけを比べる. 正と違うコピーと無いコピーを
        # 差に数える
        self.assertEqual(
            set(check_parts.FINDER_COPIES),
            {"ML-Pathfinder", "ML-Fathom", "ML-Provide"},
        )
        backend, buttons = check_parts.FINDER_COPIES["ML-Fathom"]
        self.put(self.root / "ML-Fathom" / backend, self.canon("finder.py"))
        changed = self.canon("finder-buttons.tsx") + b"// x\n"
        self.put(self.root / "ML-Fathom" / buttons, changed)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            differences = check_parts.report_finder(self.root)
        self.assertEqual(differences, [
            "ML-Pathfinder: backend/src/ml_pathfinder/finder.py がありません "
            "(正をコピーしてください)",
            "ML-Pathfinder: frontend/src/components/finder-buttons.tsx が"
            "ありません (正をコピーしてください)",
            "ML-Fathom: frontend/src/components/finder-buttons.tsx が"
            "正と違います (1 行)",
            "ML-Provide: backend/src/ml_provide/finder.py がありません "
            "(正をコピーしてください)",
            "ML-Provide: frontend/src/components/finder-buttons.tsx が"
            "ありません (正をコピーしてください)",
        ])
        self.assertIn(
            "ML-Fathom: backend/src/ml_fathom/finder.py は合っています",
            out.getvalue(),
        )
        self.assertNotIn("ML-Dashboard", out.getvalue())

    def test_array_copies(self) -> None:
        # 使う 2 つのアプリだけを比べる. 正と違うコピーと無いコピーを差に
        # 数える
        self.assertEqual(
            set(check_parts.ARRAY_APPS), {"ML-Fathom", "ML-Provide"}
        )
        place = check_parts.COPY_DIR
        view, utils = check_parts.ARRAY_NAMES
        self.put(self.root / "ML-Fathom" / place / view, self.canon(view))
        self.put(
            self.root / "ML-Fathom" / place / utils,
            self.canon(utils) + b"// x\n",
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            differences = check_parts.report_array(self.root)
        self.assertEqual(differences, [
            "ML-Fathom: frontend/src/components/array-view-utils.ts が"
            "正と違います (1 行)",
            "ML-Provide: frontend/src/components/array-view.tsx がありません "
            "(正をコピーしてください)",
            "ML-Provide: frontend/src/components/array-view-utils.ts が"
            "ありません (正をコピーしてください)",
        ])
        self.assertIn(
            "ML-Fathom: frontend/src/components/array-view.tsx は合っています",
            out.getvalue(),
        )
        self.assertNotIn("ML-Dashboard", out.getvalue())

    def test_real_studio_copies_match(self) -> None:
        # このリポジトリの ML-Studio 自身のコピーが正と同じ
        canon = (ROOT / "parts" / check_parts.STAGE_NAMES_NAME).read_bytes()
        for place in check_parts.STUDIO_STAGE_COPIES:
            self.assertEqual((ROOT / place).read_bytes(), canon, str(place))

    def test_parts_unchanged(self) -> None:
        # 部品の比べは今まで通り, コピーが無いときも差に数える
        for app in check_parts.APPS:
            for name in check_parts.NAMES:
                self.put(self.root / app / check_parts.COPY_DIR / name,
                         self.canon(name))
        (self.root / "ML-Pathfinder" / check_parts.COPY_DIR
         / "common.tsx").unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            differences = check_parts.report(self.root)
        self.assertEqual(differences, [
            "ML-Pathfinder: frontend/src/components/common.tsx がありません",
        ])


if __name__ == "__main__":
    unittest.main()
