"""前提の答えで選んだ層から, 次の問いの問題を始めることのテスト"""

import asyncio
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from fastapi import FastAPI
from fastapi.routing import APIRoute
from test_answers import CONCLUSION, PROBLEM
from test_measures import sent_evidence
from test_theme_folders import item_names, write_images
from test_theme_layers import ASKED as MEASURED
from test_theme_layers import (
    BUNDLE,
    KEY,
    OTHER_KEY,
    LayerStage,
    evidence_of,
    result,
)
from test_theme_open import FOUND, Opening
from test_theme_rows import read_rows, read_table, write_rows
from test_themes import marks, premise

from ml_studio.stages import StageClient, StageError
from ml_studio.theme_begin import (
    HELD_DATA,
    LOST_LAYER,
    REASON,
    UNCHECKED_DATA,
    UNPLACED,
    UNREAD_DATA,
    UNWRITTEN,
    unplaced_text,
)
from ml_studio.theme_columns import WRITING_PREFIX
from ml_studio.theme_held import (
    LEFT_IN,
    LOST_HELD,
    UNKNOWN_HELD,
    UNSURE_HELD,
)
from ml_studio.theme_pairs import MASKS_OPTION
from ml_studio.theme_problems import MAKE_SECONDS, ThemeProblems
from ml_studio.theme_records import (
    FORMAT_VERSION,
    MAX_TEXT_CHARS,
    EvaluationData,
)
from ml_studio.theme_store import CHANGED_THEME
from ml_studio.theme_units import worded

# 使う人が選ぶ層 (一番良い層の次に良い層)
PICK = {"name": "層 12", "node": None, "layer": 12}

# 一番良い層
BEST = {"name": "層 8", "node": None, "layer": 8}

# 評価を直に書いたテーマの, 評価の名前と識別子
HAND_NAME = "前からある評価"
HAND_ID = "e" * 12


def sent_layer(shown: dict[str, Any]) -> dict[str, Any]:
    """
    問いに出ている層を, 問題を作るときに送る形にする関数

    Parameters
    ----------
    shown: dict[str, Any]
        問いの layers の 1 つ

    Returns
    ----------
    sent: dict[str, Any]
        送る層
    """
    return {key: shown[key] for key in ("question", "measure", "layer")}


class Beginning(Opening):
    """層ごとに測って選んだ層から, 次の問いの問題を作る人"""

    def __init__(self, directory: Path):
        # 層ごとに測る推論の段階の代わりと, 問題に書かれた元のモデルと層と, 問題の設定
        # の段階が操作を受けたときに 1 度だけ割り込む操作
        self.stage = LayerStage()
        self.bases: dict[str, Any] = {}
        self.hooks: dict[str, Callable[[], object]] = {}
        super().__init__(directory)

    def guard(self, name: str) -> None:
        """
        割り込む操作があれば行い, 失敗させる操作なら 500 を返す関数

        Parameters
        ----------
        name: str
            操作の名前

        Returns
        ----------
        None
        """
        hook = self.hooks.pop(name, None)
        if hook is not None:
            hook()
        super().guard(name)

    def copied(
        self, problem: str, made: str, passed: Optional[dict[str, Any]]
    ) -> Optional[dict[str, Any]]:
        """
        渡されたデータがフォルダなら, 丸ごとコピーする関数

        Parameters
        ----------
        problem: str
            前の問題の識別子
        made: str
            作る問題の識別子
        passed: Optional[dict[str, Any]]
            渡された path と options. 無ければ None

        Returns
        ----------
        data: Optional[dict[str, Any]]
            コピーした source, loader, options. データが無ければ None
        """
        if passed is None or not Path(passed["path"]).is_dir():
            return super().copied(problem, made, passed)
        source = Path(passed["path"])
        copy = self.directory.parent / "problems" / made / source.name
        shutil.copytree(source, copy)

        return {
            "source": str(copy),
            "loader": "folder",
            "options": passed["options"],
        }

    def infer_stage(self) -> FastAPI:
        """
        層ごとに測れる, 推論の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        return self.stage.add(super().infer_stage())

    def problem_stage(self) -> FastAPI:
        """
        元のモデルと層を書けて, 空の問題にデータがあるとは答えない, 問題の設定の段階の
        代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = super().problem_stage()
        path = "/problems/{problem}"
        before = next(
            route
            for route in stage.routes
            if isinstance(route, APIRoute)
            and route.path == path
            and "GET" in (route.methods or ())
        )
        stage.router.routes.remove(before)

        @stage.get(path)
        def view(problem: str) -> dict[str, Any]:
            found: dict[str, Any] = before.endpoint(problem)
            if problem != PROBLEM and "data" not in self.problems[problem]:
                blank = {"id": "data.source", "value": None}
                found["questions"] = [*found["questions"], blank]
            return found

        @stage.put("/problems/{problem}/base")
        def write_base(problem: str, body: dict[str, Any]) -> dict[str, Any]:
            self.guard("base")
            self.owned(problem)
            self.bases[problem] = body["base"]
            return body

        return stage

    def measure(
        self,
        theme: dict[str, Any],
        index: int = -1,
        key: str = KEY,
        **extra: Any,
    ) -> dict[str, Any]:
        """
        問いで層ごとに測り終える関数

        Parameters
        ----------
        theme: dict[str, Any]
            テーマ
        index: int = -1
            問いの番号
        key: str = KEY
            推論の段階の結果の番号
        **extra: Any
            結果のうち, 上書きする項目

        Returns
        ----------
        item: dict[str, Any]
            測り終えた様子
        """
        question = theme["questions"][index]["id"]
        path = f"/themes/{theme['id']}/questions/{question}/layers"
        given = self.problems[PROBLEM]["data"]
        self.stage.key = key
        body = {**MEASURED, "data": {**given, "source": self.source}}
        self.call("POST", path, body, 201)
        self.stage.enter("done", key, result=result(**extra))
        items = self.call("GET", path)["items"]

        return dict(next(item for item in items if item["id"] == key))

    def layered(
        self,
        theme: dict[str, Any],
        *items: dict[str, Any],
        pick: Optional[dict[str, Any]] = PICK,
        **extra: Any,
    ) -> dict[str, Any]:
        """
        測った表を根拠にして, 最後の問いの答えを確定する関数

        Parameters
        ----------
        theme: dict[str, Any]
            テーマ
        *items: dict[str, Any]
            測り終えた様子
        pick: Optional[dict[str, Any]] = PICK
            選ぶ層. None なら一番良い層のまま
        **extra: Any
            上書きする項目

        Returns
        ----------
        done: dict[str, Any]
            応答の JSON
        """
        evidence = [sent for item in items for sent in evidence_of(item, pick)]
        conclusion = {**FOUND, "evidence": evidence}

        return self.reply(theme, conclusion=conclusion, **extra)

    def find(self) -> tuple[dict[str, Any], str]:
        """
        1 つ目の問いで層を選び, 次の問いを足す関数

        Parameters
        ----------
        None

        Returns
        ----------
        found: tuple[dict[str, Any], str]
            テーマと, 次の問いの識別子
        """
        theme = self.begin()
        done = self.layered(theme, self.measure(theme))

        return done["theme"], done["next_question"]

    def begin_with(
        self,
        theme: dict[str, Any],
        question: str,
        layer: Optional[dict[str, Any]] = None,
        status: int = 201,
    ) -> dict[str, Any]:
        """
        層を選んで, 問いの問題を作る関数

        Parameters
        ----------
        theme: dict[str, Any]
            見ていたテーマ
        question: str
            問いの識別子
        layer: Optional[dict[str, Any]] = None
            送る層. None なら, 問いに出ている 1 つ目の層
        status: int = 201
            返るはずの状態の数

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        asked = next(
            item for item in theme["questions"] if item["id"] == question
        )
        sent = layer or sent_layer(asked["layers"][0])
        path = f"/themes/{theme['id']}/questions/{question}/problem"
        body = {"revision": theme["revision"], "layer": sent}

        return dict(self.call("POST", path, body, status))

    def grown(self, **extra: Any) -> dict[str, Any]:
        """
        選んだ層から組んだモデルで答え, 評価に使う行を取り分ける関数

        Parameters
        ----------
        **extra: Any
            答えに, 上書きする項目

        Returns
        ----------
        theme: dict[str, Any]
            行を取り分けた評価が 1 つある, 問いが 3 つのテーマ
        """
        theme, question = self.find()
        theme = self.begin_with(theme, question)
        problem = theme["questions"][-1]["problem"]["id"]
        self.solved = problem
        following = {"text": "もっと良くなるか", "kind": "usable"}
        self.decided(problem, next_question=following, **extra)

        return dict(self.themes()[0])

    def branch(self, theme: dict[str, Any], **extra: Any) -> dict[str, Any]:
        """
        層を選んだ 1 つ目の答えから, 別の枝の問いを足す関数

        Parameters
        ----------
        theme: dict[str, Any]
            見ていたテーマ
        **extra: Any
            上書きする項目

        Returns
        ----------
        theme: dict[str, Any]
            足したテーマ (足した問いが最後)
        """
        body = {
            "text": "別の作り方でも良いか",
            "kind": "usable",
            "premises": [premise(theme["questions"][0])],
            **extra,
        }

        return dict(
            self.call("POST", f"/themes/{theme['id']}/questions", body, 201)
        )

    def record(self) -> tuple[Path, dict[str, Any]]:
        """
        テーマの記録を, ファイルのまま読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        found: tuple[Path, dict[str, Any]]
            ファイルと中身
        """
        file = next(self.directory.glob("*/theme.yaml"))

        return file, yaml.safe_load(file.read_text(encoding="utf-8"))

    def judged(self, source: str, **extra: Any) -> dict[str, Any]:
        """
        人が用意したデータを使う評価を, テーマに直に書く関数

        Parameters
        ----------
        source: str
            評価に使うデータの場所
        **extra: Any
            評価の, 上書きする項目

        Returns
        ----------
        theme: dict[str, Any]
            評価を書いたテーマ
        """
        file, record = self.record()
        record["evaluations"] = [
            {
                "id": HAND_ID,
                "name": HAND_NAME,
                "metric": {"name": "mae", "better": "lower"},
                "method": "fixed",
                "data": {"source": source},
                **extra,
            }
        ]
        file.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")

        return dict(self.themes()[0])

    def placed(self, problem: str) -> set[tuple[str, ...]]:
        """
        問題に入ったデータの行を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        rows: set[tuple[str, ...]]
            行
        """
        return rows_in(self.problems[problem]["data"]["source"])

    def written_rows(self) -> list[Path]:
        """
        テーマのフォルダに書いた, 記録に残さない表のフォルダを探す関数

        Parameters
        ----------
        None

        Returns
        ----------
        places: list[Path]
            フォルダ
        """
        return list(self.directory.glob(f"*/*/{WRITING_PREFIX}*"))

    def revised(
        self, theme: dict[str, Any], pick: dict[str, Any], **extra: Any
    ) -> dict[str, Any]:
        """
        層を選んだ 1 つ目の答えを, 別の層に選び直して確定し直す関数

        Parameters
        ----------
        theme: dict[str, Any]
            見ていたテーマ
        pick: dict[str, Any]
            選ぶ層
        **extra: Any
            答えの, 上書きする項目

        Returns
        ----------
        theme: dict[str, Any]
            確定し直したテーマ
        """
        first = theme["questions"][0]["conclusions"][-1]["evidence"]
        main = {**first[0]["numbers"]}
        main["source"] = {**main["source"], "layer": pick}
        evidence = [
            {"kind": "numbers", "numbers": numbers}
            for numbers in (main, first[1]["numbers"])
        ]
        conclusion = {**FOUND, "evidence": evidence, **extra}
        done = self.reply(
            theme, index=0, conclusion=conclusion, next_question=None
        )

        return dict(done["theme"])

    def keep(self, theme: dict[str, Any], index: int) -> dict[str, Any]:
        """
        見直しの印の付いた問いを「このままでよい」とする関数

        Parameters
        ----------
        theme: dict[str, Any]
            見ていたテーマ
        index: int
            問いの番号

        Returns
        ----------
        theme: dict[str, Any]
            印の消えたテーマ
        """
        question = theme["questions"][index]["id"]
        path = f"/themes/{theme['id']}/questions/{question}/kept"

        return dict(self.call("POST", path, {"revision": theme["revision"]}))


def rows_in(place: str) -> set[tuple[str, ...]]:
    """
    表の行を, 比べられる形で読む関数

    Parameters
    ----------
    place: str
        CSV

    Returns
    ----------
    rows: set[tuple[str, ...]]
        行
    """
    return {tuple(row) for row in read_rows(place)}


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Beginning]:
    """
    一時ディレクトリを保存場所にした, 選んだ層から始める人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Beginning
        利用者
    """
    answers = Beginning(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_begin_from_layer(answers: Beginning) -> None:
    """
    選んだ層から始めると, 新しい問題に, 測ったデータとモデルと層が入り, 何から始めたか
    が問いに残ることを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, question = answers.find()
    first = theme["questions"][0]
    (shown,) = theme["questions"][-1]["layers"]
    source = first["conclusions"][-1]["evidence"][0]["numbers"]["source"]
    assert shown == {
        "question": first["id"],
        "measure": KEY,
        **{key: source[key] for key in ("model", "data", "target")},
        "layer": PICK,
    }
    assert first["layers"] == []

    made = answers.begin_with(theme, question)["questions"][-1]
    problem = made["problem"]["id"]
    # 層の番号と, 測ったときに読んだ重みの変更の番号を書く
    assert answers.bases == {
        problem: {
            "kind": "audio",
            "name": "someone/speech",
            "revision": "c0ffee1234567",
            "layer": 12,
            "rate": 16000,
        }
    }
    copied = Path(answers.problems[problem]["data"]["source"])
    assert copied.read_bytes() == Path(answers.source).read_bytes()
    assert copied != Path(answers.source)
    begun = {
        "question": first["id"],
        "measure": KEY,
        "layer": PICK,
        "conclusion": 1,
        "model": shown["model"],
        "data": shown["data"],
        "placed": True,
        "left": None,
        "unset": None,
    }
    # 評価がまだ無ければ, 除く行も, 知らせることも無い
    assert made["passed"] is None and made["marks"] == []
    assert (made["begun"], made["layers"]) == (begun, [])
    (item,) = (
        item
        for item in answers.call("GET", "/problems")["items"]
        if item["id"] == problem
    )
    assert item["theme"]["begun"] == begun

    # 問題に書く写しには入れない (段階のアプリは, 問題の設定に書いたものを読む)
    answers.solved = problem
    answers.decided(problem, next_question=None)
    copy = answers.problems[problem]["theme"]
    assert copy["question"]["id"] == question
    assert "begun" not in copy["question"]


def test_without_layer(answers: Beginning) -> None:
    """
    層を選ばずに作った問題には, 何も入れないことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, question = answers.find()
    made = answers.make(theme, question, 201)["questions"][-1]
    assert made["begun"] is None and answers.bases == {}
    assert "data" not in answers.problems[made["problem"]["id"]]


def test_layer_after_model(answers: Beginning) -> None:
    """
    前のモデルのある問いの後でも, 選んだ層から新しく組め, 前の問題のデータと比べる相手
    は引き継ぎ, 前のモデルの形に合わせた手順と定義は引き継がないことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, question = answers.find()
    theme = answers.begin_with(theme, question)
    problem = theme["questions"][-1]["problem"]["id"]
    answers.solved = problem
    following = {"text": "別の層から組むと良いか", "kind": "usable"}
    done = answers.decided(
        problem, next_question=following, with_problem=False
    )
    theme, question = done["theme"], done["next"]["question"]

    # 前提の前提で選んだ層も選べる
    (shown,) = theme["questions"][-1]["layers"]
    assert shown["question"] == theme["questions"][0]["id"]
    answers.carried.clear()
    # 測ったデータにだけ, 後から行が足されている
    names, *rows = read_table(answers.source)
    added = ["足した人", *rows[0][1:]]
    write_rows(Path(answers.source), [names, *rows, added])
    made = answers.begin_with(theme, question)["questions"][-1]
    new = made["problem"]["id"]
    assert answers.problems[new]["source"] == problem
    assert answers.bases[new]["layer"] == 12
    assert (answers.carried, answers.modeled, answers.trained) == ([], [], [])
    assert (made["uncarried"], made["uncarried_settings"]) == (False, False)
    assert made["inherited"]["problem"] == problem
    # 評価に使う行を除いた残りの行だけを渡す. 層を測ったデータは入れ直さない
    assert made["passed"]["evaluation_digest"] is not None
    assert made["begun"]["placed"] is False
    assert (made["begun"]["left"], made["begun"]["unset"]) == (None, None)
    (evaluation,) = theme["evaluations"]
    held = rows_in(evaluation["data"]["source"])
    assert answers.placed(new) == {tuple(row) for row in rows} - held
    # 除いた数は, 入れていない測ったデータでなく, 評価の数え方で出す
    file, record = answers.record()
    last = record["questions"][-1]
    last["passed"] = {"dropped_rows": 3}
    last["begun"]["data"]["loader"] = "folder"
    file.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    assert answers.link(new)["unit"] == "行"


@pytest.mark.parametrize(
    ("fail", "left", "unset"),
    [
        ("data", UNPLACED + REASON.format("答えない段階"), None),
        ("base", None, UNWRITTEN),
    ],
)
def test_partly_filled(
    answers: Beginning, fail: str, left: Optional[str], unset: Optional[str]
) -> None:
    """
    データか, モデルと層を入れられなくても, 問題は残し, 入れられなかった理由を伝えるこ
    とを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者
    fail: str
        失敗させる操作
    left: Optional[str]
        データを入れられなかった理由
    unset: Optional[str]
        モデルと層を書けなかった理由

    Returns
    ----------
    None
    """
    theme, question = answers.find()
    answers.fail = {fail}
    made = answers.begin_with(theme, question)["questions"][-1]
    begun, problem = made["begun"], made["problem"]["id"]
    assert (begun["left"], begun["unset"]) == (left, unset)
    assert begun["placed"] == (fail != "data")
    assert ("data" in answers.problems[problem]) == (fail != "data")
    assert (problem in answers.bases) == (fail != "base")


def test_held_rows_are_dropped(answers: Beginning) -> None:
    """
    評価に使う行を取り分ける前の表で層を測っていたら, 取り分けた行を除いてから入れ, 除
    いた数を残すことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme = answers.branch(answers.grown())
    (evaluation,) = theme["evaluations"]
    held = rows_in(evaluation["data"]["source"])
    asked = theme["questions"][-1]
    # 測ったのは, 取り分ける前の表
    assert asked["layers"][0]["data"]["source"] == answers.source
    assert held < rows_in(answers.source)

    made = answers.begin_with(theme, asked["id"])["questions"][-1]
    problem = made["problem"]["id"]
    assert answers.placed(problem) == rows_in(answers.source) - held
    count = len(read_rows(evaluation["data"]["source"]))
    assert made["passed"]["dropped_rows"] == count
    assert (made["passed"]["left"], made["begun"]["left"]) == (None, None)
    assert made["begun"]["placed"] is True
    assert made["begun"]["data"]["source"] == answers.source
    (link,) = (
        item["theme"]
        for item in answers.call("GET", "/problems")["items"]
        if item["id"] == problem
    )
    assert (link["passed"]["dropped_rows"], link["unit"]) == (count, "行")
    # 除いた後なので, 問題のページで除き直すことは無い
    path = f"/problems/{problem}/evaluation-rows"
    assert answers.call("GET", path)["rows"] == 0
    # 取り分けたときの残りの行は, 記録に残っているので消さない
    made_aside = evaluation["set_aside"]
    assert Path(made_aside["rest"]["source"]).is_file()
    file, record = answers.record()
    last = record["questions"][-1]
    assert last["held_digests"] == [made_aside["evaluation_digest"]]
    # 除いた数は, 入れたデータの数え方で出す
    last["begun"]["data"]["loader"] = "folder"
    file.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    assert answers.link(problem)["unit"] == "件"


@pytest.mark.parametrize("how", ["link", "folder", "dot", "slash", "copy"])
def test_same_data_elsewhere(
    answers: Beginning, tmp_path: Path, how: str
) -> None:
    """
    評価に使うデータを別の書き方の場所か写しで測っていても, 中身で見分けて, 学習に使う
    データとしては入れないことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者
    tmp_path: Path
        一時ディレクトリ
    how: str
        場所の書き方 (link はファイルへのリンク, folder はフォルダへのリンク)

    Returns
    ----------
    None
    """
    real = Path(answers.source)
    places = {
        "link": tmp_path / "リンク.csv",
        "folder": tmp_path / "リンク" / real.name,
        "dot": f"{real.parent}/./{real.name}",
        "slash": f"{real.parent}//{real.name}",
        "copy": tmp_path / "写し.csv",
    }
    (tmp_path / "リンク.csv").symlink_to(real)
    (tmp_path / "リンク").symlink_to(real.parent)
    (tmp_path / "写し.csv").write_bytes(real.read_bytes())
    answers.source = str(places[how])
    _, question = answers.find()
    theme = answers.judged(str(real))
    made = answers.begin_with(theme, question)["questions"][-1]
    assert (made["begun"]["left"], made["begun"]["placed"]) == (
        HELD_DATA,
        False,
    )
    assert made["passed"] is None
    problem = made["problem"]["id"]
    assert "data" not in answers.problems[problem]
    # モデルと層は入る
    assert answers.bases[problem]["layer"] == 12
    # 入れていないので, 評価に使う行を除いて渡したとは残さない
    _, record = answers.record()
    assert record["questions"][-1]["held_digests"] is None


def test_partly_held_data(answers: Beginning, tmp_path: Path) -> None:
    """
    人が用意した評価のデータと一部だけ重なっていたら, 重なった行だけを除いて入れ, 後か
    ら足した行も除くことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    names, *rows = read_table(answers.source)
    # 半分は測ったデータに無い行
    others = [[f"別{index}", *row[1:]] for index, row in enumerate(rows[:5])]
    held = tmp_path / "人が用意した.csv"
    write_rows(held, [names, *rows[-7:], *others])
    _, question = answers.find()
    theme = answers.judged(str(held))
    made = answers.begin_with(theme, question)["questions"][-1]
    problem = made["problem"]["id"]
    assert answers.placed(problem) == {tuple(row) for row in rows[:-7]}
    count = sum(row in rows[-7:] for row in rows)
    # 人が用意した表では, 見つからない行を, 値が変わったせいとは言わない
    assert made["passed"]["dropped_rows"] == count
    assert (made["passed"]["left"], made["begun"]["left"]) == (None, None)
    # 問題には写しが入るので, 書いた表は残さない
    assert answers.written_rows() == []


def test_folder_without_loader(answers: Beginning, tmp_path: Path) -> None:
    """
    画面で場所だけを書いたフォルダで測っていても, 評価に使うファイルを除いて入れ, 除いた
    数と比べられない理由を「件」と「データ」で出すことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    voices, held = tmp_path / "声", tmp_path / "評価の声"
    write_images(voices, range(30))
    write_images(held, range(6))
    _, question = answers.find()
    answers.judged(str(held))
    file, record = answers.record()
    # 層ごとに測る欄は, 場所だけを書くと, 読み方を空のまま送る
    written = {"source": str(voices), "loader": None, "options": None}
    for item in record["questions"][0]["conclusions"][-1]["evidence"]:
        item["numbers"]["source"]["data"] = written
    file.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    (theme,) = answers.themes()
    made = answers.begin_with(theme, question)["questions"][-1]
    problem = made["problem"]["id"]
    left = item_names(answers.problems[problem]["data"]["source"])
    assert left == item_names(voices) - item_names(held)
    assert made["passed"]["dropped_rows"] == 6
    link = answers.link(problem)
    assert (link["unit"], link["begun"]["placed"]) == ("件", True)

    # 比べられない理由も, フォルダの呼び方で出す
    del answers.problems[problem]
    (voices / "metadata.csv").write_text("file_name,高さ\n", "utf-8")
    made = answers.begin_with(answers.themes()[0], question)["questions"][-1]
    reason = UNKNOWN_HELD.format(f"評価「{HAND_NAME}」")
    told = made["begun"]["left"]
    assert told == UNCHECKED_DATA + REASON.format(worded(reason, "件"))
    assert told != UNCHECKED_DATA + REASON.format(reason)


def test_unrelated_evaluation(answers: Beginning, tmp_path: Path) -> None:
    """
    評価に使う行が 1 つも入っていないか, 方策を動かす環境を評価に使っていれば, そのまま
    入れ, 何も知らせないことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    names, *rows = read_table(answers.source)
    held = tmp_path / "別の人.csv"
    others = [[f"別{index}", *row[1:]] for index, row in enumerate(rows[:20])]
    write_rows(held, [names, *others])
    _, question = answers.find()
    walk = {"source": str(tmp_path / "消えた環境"), "options": {"episodes": 3}}
    for extra in ({}, {"method": "environment", "data": walk}):
        theme = answers.judged(str(held), **extra)
        made = answers.begin_with(theme, question)["questions"][-1]
        problem = made["problem"]["id"]
        assert answers.placed(problem) == {tuple(row) for row in rows}
        assert (made["passed"], made["begun"]["left"]) == (None, None)
        del answers.problems[problem]


def test_few_rows_left(answers: Beginning, tmp_path: Path) -> None:
    """
    評価に使う行を除くと学習に足りる行が残らなければ, 入れずに理由を残すことを確かめる
    関数

    Parameters
    ----------
    answers: Beginning
        利用者
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    names, *rows = read_table(answers.source)
    held = tmp_path / "ほとんど.csv"
    write_rows(held, [names, *rows[9:]])
    _, question = answers.find()
    theme = answers.judged(str(held))
    made = answers.begin_with(theme, question)["questions"][-1]
    assert made["begun"]["left"] == HELD_DATA
    assert "data" not in answers.problems[made["problem"]["id"]]
    assert answers.written_rows() == []


@pytest.mark.parametrize("how", ["lost", "columns", "unread", "changed"])
def test_uncompared_data(answers: Beginning, tmp_path: Path, how: str) -> None:
    """
    評価に使う行が入っているかを比べられなければ, 入れずに理由を残すことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者
    tmp_path: Path
        一時ディレクトリ
    how: str
        比べられない訳 (lost は人が用意した評価の表が消えた, changed は取り分けた評価の
        表が書き換わった, columns は列が合わない, unread は測ったデータが読めない)

    Returns
    ----------
    None
    """
    held = tmp_path / "評価.csv"
    write_rows(held, [["名前"], ["あ"], ["い"]])
    source = answers.source
    name = f"評価「{HAND_NAME}」"
    if how == "changed":
        theme = answers.branch(answers.grown())
        (evaluation,) = theme["evaluations"]
        name = evaluation["name"]
        Path(evaluation["data"]["source"]).write_text("名前\n", "utf-8")
        # 取り分けた残りの行も, 取り分ける前の表と同じでは無くなっている
        write_rows(Path(source), read_table(source)[:-1])
    else:
        answers.find()
        theme = answers.judged(str(held))
    if how == "lost":
        held.unlink()
    if how == "unread":
        Path(source).unlink()
    question = theme["questions"][-1]["id"]
    made = answers.begin_with(theme, question)["questions"][-1]
    words = LOST_HELD if how in ("lost", "changed") else UNKNOWN_HELD
    left = UNCHECKED_DATA + REASON.format(words.format(name))
    assert made["begun"]["left"] == (UNREAD_DATA if how == "unread" else left)
    assert made["begun"]["placed"] is False and made["passed"] is None
    problem = made["problem"]["id"]
    assert "data" not in answers.problems[problem]
    assert answers.bases[problem]["layer"] == 12


def test_stopped_halfway(answers: Beginning, tmp_path: Path) -> None:
    """
    評価が 2 つあり, 片方の行を除いた後でもう片方を比べられなければ, 除いた途中の表も
    入れずに消すことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    names, *rows = read_table(answers.source)
    held = tmp_path / "人が用意した.csv"
    write_rows(held, [names, *rows[-7:]])
    _, question = answers.find()
    answers.judged(str(held))
    file, record = answers.record()
    (one,) = record["evaluations"]
    lost = {"source": str(tmp_path / "消えた.csv")}
    other = {**one, "id": "f" * 12, "name": "消えた評価", "data": lost}
    record["evaluations"].append(other)
    file.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    (theme,) = answers.themes()
    made = answers.begin_with(theme, question)["questions"][-1]
    words = LOST_HELD.format("評価「消えた評価」")
    assert made["begun"]["left"] == UNCHECKED_DATA + REASON.format(words)
    assert "data" not in answers.problems[made["problem"]["id"]]
    assert answers.written_rows() == []


def test_corrected_answers(answers: Beginning) -> None:
    """
    取り分けた後に, 層から読み取った答えの列だけを直していても, 評価に使う行を見分けて
    除くことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme = answers.branch(answers.grown())
    (evaluation,) = theme["evaluations"]
    held = rows_in(evaluation["data"]["source"])
    names, *rows = read_table(answers.source)
    file, record = answers.record()
    for item in record["questions"][0]["conclusions"][-1]["evidence"]:
        item["numbers"]["source"]["target"] = names[-1]
    file.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    fixed = [[*row[:-1], "9"] if tuple(row) in held else row for row in rows]
    write_rows(Path(answers.source), [names, *fixed])
    Path(evaluation["set_aside"]["rest"]["source"]).unlink()
    (theme,) = answers.themes()
    question = theme["questions"][-1]["id"]
    made = answers.begin_with(theme, question)["questions"][-1]
    assert answers.placed(made["problem"]["id"]) == rows_in(answers.source) - {
        (*row[:-1], "9") for row in held
    }
    assert made["passed"]["left"] is None


def test_unsure_rows_are_told(answers: Beginning) -> None:
    """
    取り分けた後に値の変わった行がどれかを見分けられない表では, 見つかった行を除いて入
    れ, 残っているかもしれないことを知らせることを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme = answers.branch(answers.grown())
    (evaluation,) = theme["evaluations"]
    held = rows_in(evaluation["data"]["source"])
    names, *rows = read_table(answers.source)
    # 評価に使う行の 1 つの値が変わり, 残りの行の表も無いので, どの行かは分からない
    place = next(at for at, row in enumerate(rows) if tuple(row) in held)
    rows[place] = [*rows[place][:-1], "9"]
    write_rows(Path(answers.source), [names, *rows])
    Path(evaluation["set_aside"]["rest"]["source"]).unlink()
    question = theme["questions"][-1]["id"]
    made = answers.begin_with(theme, question)["questions"][-1]
    placed = answers.placed(made["problem"]["id"])
    assert placed == {tuple(row) for row in rows} - held
    assert tuple(rows[place]) in placed
    words = UNSURE_HELD.format(evaluation["name"], 1)
    assert made["passed"]["left"] == words + LEFT_IN
    count = len(read_rows(evaluation["data"]["source"])) - 1
    assert made["passed"]["dropped_rows"] == count
    assert made["begun"]["placed"] is True


def test_retaken_while_placing(answers: Beginning) -> None:
    """
    データを写している間に, 評価に使う行が取り直されたら, 除いていない行が入っているの
    で, 問題を付けずに消すことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme = answers.branch(answers.grown())
    before = list(answers.problems)

    def retake() -> None:
        file, record = answers.record()
        made = record["evaluations"][0]["set_aside"]
        made["evaluation_digest"] = "f" * 64
        file.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")

    answers.hooks["data"] = retake
    question = theme["questions"][-1]["id"]
    refused = answers.begin_with(theme, question, status=409)
    assert refused == {"detail": CHANGED_THEME}
    assert list(answers.problems) == before
    (theme,) = answers.themes()
    assert theme["questions"][-1]["begun"] is None


def test_unplaced_reason() -> None:
    """
    段階が返した理由を添え, 理由の文が無ければ今の文のままにし, 記録に残せる長さに収める
    ことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    for detail in (None, "", " "):
        assert unplaced_text(StageError("problem", 502, detail)) == UNPLACED
    reason = "データが見つかりません (/work/声.csv)。"
    told = unplaced_text(StageError("problem", 400, reason))
    assert told == UNPLACED + REASON.format(reason)
    told = unplaced_text(StageError("problem", 400, "長" * MAX_TEXT_CHARS))
    assert len(told) == MAX_TEXT_CHARS


def test_filled_later(answers: Beginning) -> None:
    """
    入れられなかった理由は, その後で問題に入ったら出さず, 入ったかを読めない間は出したま
    まにすることを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, question = answers.find()
    answers.fail = {"data", "base"}
    made = answers.begin_with(theme, question)["questions"][-1]
    problem = made["problem"]["id"]
    left = made["begun"]["left"]

    def told() -> tuple[Any, Any]:
        (seen,) = answers.themes()
        begun = seen["questions"][-1]["begun"]
        # 問題のページにも, ホームの一覧にも同じものを返す
        assert answers.link(problem)["begun"] == begun
        return begun["left"], begun["unset"]

    answers.fail = set()
    assert told() == (left, UNWRITTEN)
    answers.fill(problem)
    assert told() == (None, UNWRITTEN)
    answers.fail = {"view"}
    assert told() == (left, UNWRITTEN)
    file = Path(answers.file_of(problem))
    file.parent.mkdir(parents=True, exist_ok=True)
    base = {"kind": "audio", "name": "someone/speech"}
    content: dict[str, Any] = {"format_version": 1, "base": base}
    file.write_text(yaml.safe_dump(content), "utf-8")
    answers.fail = {"owned"}
    assert told() == (None, UNWRITTEN)
    answers.fail = set()
    assert told() == (None, None)
    del content["base"]
    file.write_text(yaml.safe_dump(content), "utf-8")
    assert told() == (None, UNWRITTEN)
    # 記録は, 作ったときのまま残す
    _, record = answers.record()
    begun = record["questions"][-1]["begun"]
    assert (begun["left"], begun["unset"]) == (left, UNWRITTEN)


@pytest.mark.parametrize(
    ("kind", "rate"), [("audio", 8000), ("image", None), ("text", None)]
)
def test_rate(answers: Beginning, kind: str, rate: Optional[int]) -> None:
    """
    音声のモデルが受け取る周波数を, 測った結果から問題の設定まで渡し, 音声でなければ書か
    ず, 周波数の無い前の記録も読めることを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者
    kind: str
        モデルに渡したデータの種類
    rate: Optional[int]
        推論の段階が返す周波数

    Returns
    ----------
    None
    """
    theme = answers.begin()
    item = answers.measure(theme, data_kind=kind, rate=rate)
    done = answers.layered(theme, item)
    theme, question = done["theme"], done["next_question"]
    made = answers.begin_with(theme, question)["questions"][-1]
    assert made["begun"]["model"]["rate"] == rate
    base = answers.bases[made["problem"]["id"]]
    given = {} if rate is None else {"rate": rate}
    assert base == {
        "kind": kind,
        "name": "someone/speech",
        "revision": "c0ffee1234567",
        "layer": 12,
        **given,
    }

    # 前の版の記録には, 周波数の項目が無い
    file, record = answers.record()
    first, last = record["questions"]
    models = [
        item["numbers"]["source"]["model"]
        for item in first["conclusions"][-1]["evidence"]
    ]
    for model in (*models, last["begun"]["model"]):
        del model["rate"]
    file.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    (read,) = answers.themes()
    assert read["questions"][-1]["begun"]["model"]["rate"] is None
    assert read["questions"][-1]["marks"] == []


def test_sent_settings(
    answers: Beginning, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    データを読み方と一緒に送り, 写し終わるまで待ち, 変更の番号が分からなければ版を書く
    ことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        差し替えるもの

    Returns
    ----------
    None
    """
    theme = answers.begin()
    item = answers.measure(theme, commit=None)
    done = answers.layered(theme, item)
    theme, question = done["theme"], done["next_question"]
    given = theme["questions"][-1]["layers"][0]["data"]["options"]
    assert given
    made = answers.begin_with(theme, question)["questions"][-1]
    problem = made["problem"]["id"]
    assert answers.problems[problem]["data"]["options"] == given
    assert answers.bases[problem]["revision"] == "main"

    sent: list[Any] = []

    async def post(
        self: StageClient, stage: str, path: str, body: Any, **extra: Any
    ) -> None:
        sent.append((path, body, extra))

    monkeypatch.setattr(StageClient, "post", post)
    problems = ThemeProblems({}, StageClient({}), 1.0)
    # 画像と領域の組の読み方は, 問題の設定がデータの外に持つので送らない
    (tmp_path / "画像").mkdir()
    options: dict[str, Any] = {MASKS_OPTION: str(tmp_path / "領域")}
    pair = EvaluationData(source=str(tmp_path / "画像"), options=options)
    asyncio.run(problems.place_data("b" * 12, pair))
    body = {"path": pair.source, "options": None}
    path = f"/problems/{'b' * 12}/data"
    assert sent == [(path, body, {"timeout": MAKE_SECONDS})]


def test_layers_to_choose(answers: Beginning) -> None:
    """
    同じ答えで 2 つのモデルの層を選んでいれば両方を出し, 推論パッケージの層は出さない
    ことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme = answers.begin()
    speech = answers.measure(theme)
    other = {**result()["subject"], "name": "someone/other"}
    second = answers.measure(theme, key=OTHER_KEY, subject=other)
    own = answers.measure(theme, key="c" * 32, subject=BUNDLE, commit=None)
    done = answers.layered(theme, speech, own, second, pick=None)
    theme, question = done["theme"], done["next_question"]
    shown = theme["questions"][-1]["layers"]
    assert [(item["measure"], item["model"]["name"]) for item in shown] == [
        (KEY, "someone/speech"),
        (OTHER_KEY, "someone/other"),
    ]
    sent = sent_layer(shown[1])
    made = answers.begin_with(theme, question, sent)["questions"][-1]
    assert made["begun"]["measure"] == OTHER_KEY
    (base,) = answers.bases.values()
    assert (base["name"], base["layer"]) == ("someone/other", 8)


def test_lost_layer(answers: Beginning) -> None:
    """
    前提の答えが直されて, 選んだ層が無くなっていたら, 問題を作らずに断ることを確かめる
    関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, question = answers.find()
    (shown,) = theme["questions"][-1]["layers"]
    sent = sent_layer(shown)
    # 別の問い, 別の測定, 同じ測定の別の層は, どれも選んだものではない
    others = ({"question": question}, {"measure": OTHER_KEY}, {"layer": BEST})
    for changed in others:
        refused = answers.begin_with(theme, question, {**sent, **changed}, 409)
        assert refused == {"detail": LOST_LAYER}
    # 見ていた間に別の層に選び直されていたら, 選んだものと違う層では作らない
    before = list(answers.problems)
    theme = answers.revised(theme, BEST)
    refused = answers.begin_with(theme, question, sent, 409)
    assert refused == {"detail": LOST_LAYER}
    done = answers.reply(theme, index=0, next_question=None)["theme"]
    assert done["questions"][-1]["layers"] == []
    refused = answers.begin_with(done, question, sent, 409)
    assert refused == {"detail": LOST_LAYER}
    assert list(answers.problems) == before and answers.bases == {}


def test_layers_of_deleted_problem(answers: Beginning) -> None:
    """
    作った問題が消えたら, 選んだ層からもう一度作れ, 問題の一覧を読めない間は, 作り直さ
    せないことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, question = answers.find()
    theme = answers.begin_with(theme, question)
    problem = theme["questions"][-1]["problem"]["id"]
    del answers.problems[problem]
    answers.fail = {"list"}
    (unread,) = answers.themes()
    assert unread["questions"][-1]["layers"] == []
    answers.fail = set()
    (theme,) = answers.themes()
    made = answers.begin_with(theme, question)["questions"][-1]
    assert made["problem"]["id"] != problem
    assert made["begun"]["measure"] == KEY and made["layers"] == []


def test_begun_is_kept(answers: Beginning) -> None:
    """
    問いの文を直しても記録は残り, 層を選び直しても作ったときのまま変わらず, 記録の無い
    版の記録もそのまま読めることを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, question = answers.find()
    theme = answers.begin_with(theme, question)
    begun = theme["questions"][-1]["begun"]
    body = {
        "revision": theme["revision"],
        "text": "直した問い",
        "kind": "usable",
        "problem": theme["questions"][-1]["problem"]["id"],
        "premises": [premise(theme["questions"][0])],
    }
    path = f"/themes/{theme['id']}/questions/{question}"
    theme = answers.call("PUT", path, body)
    assert theme["questions"][-1]["text"] == "直した問い"
    assert theme["questions"][-1]["begun"] == begun

    item = answers.measure(theme, 0)
    evidence = evidence_of(item)
    conclusion = {**FOUND, "evidence": evidence}
    done = answers.reply(
        theme, index=0, conclusion=conclusion, next_question=None
    )["theme"]
    last = done["questions"][-1]
    assert last["begun"] == begun
    # 選んだ層が替わったことは, 見直しの印で伝える
    assert last["marks"]

    file = next(answers.directory.glob("*/theme.yaml"))
    record = yaml.safe_load(file.read_text(encoding="utf-8"))
    assert record["format_version"] == FORMAT_VERSION == 17
    record["format_version"] = 16
    for item in record["questions"]:
        del item["begun"]
    file.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    (read,) = answers.themes()
    assert [item["begun"] for item in read["questions"]] == [None, None]


def test_layer_of_grand_premise(answers: Beginning) -> None:
    """
    前提の前提で選んだ層から始めた問いにも, その層が選び直されたら印を付け, 「このまま
    でよい」で消し, 層を元に戻すか, 層のほかだけを直したときは付けないことを確かめる関
    数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, _ = answers.find()
    # 2 つ目の問いは, 問題を作らずに答える
    between = {"text": "今のやり方の誤差はどれだけか", "kind": "describe"}
    done = answers.reply(theme, question=between)
    theme, question = done["theme"], done["next_question"]
    theme = answers.begin_with(theme, question)
    first = theme["questions"][0]["id"]
    assert theme["questions"][-1]["premises"] == [
        premise(theme["questions"][1])
    ]
    assert marks(theme) == [[], [], []]

    theme = answers.revised(theme, BEST)
    assert marks(theme) == [[], ["premise"], ["begun"]]
    assert theme["questions"][-1]["marks"] == [
        {"target": "begun", "id": first}
    ]
    problem = theme["questions"][-1]["problem"]["id"]
    assert answers.link(problem)["review"] is True
    # 間の問いを認めても, 始めた層が替わったことは消えない
    theme = answers.keep(theme, 1)
    assert marks(theme) == [[], [], ["begun"]]
    theme = answers.keep(theme, 2)
    assert marks(theme) == [[], [], []]
    begun = theme["questions"][-1]["begun"]
    assert (begun["layer"], begun["conclusion"]) == (PICK, 2)

    # 認めた後は, 文だけを直しても付けない
    theme = answers.revised(theme, BEST, answer="層 8 がよい。")
    assert marks(theme)[-1] == []
    # 始めた層に戻ったら付けず, また替わったら付ける
    theme = answers.revised(theme, PICK)
    assert marks(theme)[-1] == []
    four = {"name": "層 0", "node": None, "layer": 0}
    theme = answers.revised(theme, four)
    assert marks(theme)[-1] == ["begun"]
    # 選んだ層が答えから無くなっても付ける
    theme = answers.keep(theme, 2)
    theme = answers.reply(theme, index=0, next_question=None)["theme"]
    assert marks(theme)[-1] == ["begun"]


def test_layer_back_to_older_answer(answers: Beginning) -> None:
    """
    選び直した後の層から始め, 初めの答えの層に戻されたら, 印を付けることを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, question = answers.find()
    theme = answers.revised(theme, BEST)
    theme = answers.begin_with(theme, question)
    begun = theme["questions"][-1]["begun"]
    assert (begun["layer"], begun["conclusion"]) == (BEST, 2)
    theme = answers.revised(theme, PICK)
    assert "begun" in marks(theme)[-1]


def test_layer_of_answered_question(answers: Beginning) -> None:
    """
    選んだ層から組んだモデルで答えた問いにも, 層が選び直されたら印を付け, 「このままで
    よい」か, 答えを確定し直すと消えることを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme = answers.grown()
    problem = theme["questions"][1]["problem"]["id"]
    theme = answers.revised(theme, BEST)
    # 直接の前提の答えが変わったことに, 始めた層が替わったことを添える
    assert marks(theme) == [[], ["premise", "begun"], []]
    theme = answers.keep(theme, 1)
    assert marks(theme) == [[], [], []]
    theme = answers.revised(theme, PICK)
    theme = answers.revised(theme, BEST)
    theme = answers.keep(theme, 1)
    four = {"name": "層 0", "node": None, "layer": 0}
    theme = answers.revised(theme, four)
    assert marks(theme)[1] == ["premise", "begun"]
    seen = answers.measured(problem)
    evidence = sent_evidence(seen)
    answers.answer(
        problem,
        conclusion={**CONCLUSION, "evidence": evidence},
        measurement=seen["measurement"],
        next_question=None,
    )
    (theme,) = answers.themes()
    assert marks(theme)[1] == []
    assert theme["questions"][1]["begun"]["conclusion"] == 5


def test_same_layer_measured_again(answers: Beginning) -> None:
    """
    同じ重みの同じ層なら, 測り直して選び直しても始めた層は替わっていないとし, 配布元で
    重みが変わっていれば替わったとすることを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, question = answers.find()
    theme = answers.begin_with(theme, question)
    for key, commit, found in (
        (OTHER_KEY, "c0ffee1234567", ["premise"]),
        ("d" * 32, "beef1234567", ["premise", "begun"]),
    ):
        item = answers.measure(theme, 0, key=key, commit=commit)
        conclusion = {**FOUND, "evidence": evidence_of(item, PICK)}
        theme = answers.reply(
            theme, index=0, conclusion=conclusion, next_question=None
        )["theme"]
        assert marks(theme)[-1] == found


def test_other_model_picked_again(answers: Beginning) -> None:
    """
    始めた層が替わったのを認めた後に, 並べて選んだ別のモデルの層だけが替わっても, 始めた
    層の印は付けないことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme = answers.begin()
    speech = answers.measure(theme)
    subject = {**result()["subject"], "name": "someone/other"}
    other = answers.measure(theme, key=OTHER_KEY, subject=subject)
    done = answers.layered(theme, speech, other, pick=PICK)
    theme = answers.begin_with(done["theme"], done["next_question"])
    assert theme["questions"][-1]["begun"]["measure"] == KEY
    for picks, found in (
        ((BEST, PICK), ["premise", "begun"]),
        ((BEST, BEST), ["premise"]),
    ):
        evidence = [
            sent
            for item, pick in zip((speech, other), picks, strict=True)
            for sent in evidence_of(item, pick)
        ]
        conclusion = {**FOUND, "evidence": evidence}
        theme = answers.reply(
            theme, index=0, conclusion=conclusion, next_question=None
        )["theme"]
        assert marks(theme)[-1] == found
        theme = answers.keep(theme, 1)
        assert marks(theme)[-1] == []


def test_layer_changed_while_making(answers: Beginning) -> None:
    """
    問題を作っている間に層が選び直されたら, 見ていた層で作り, 替わったことを印で知らせる
    ことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, question = answers.find()

    def revise() -> None:
        # 同じ中身の 2 つ目の答えの, 層だけを替える
        file, record = answers.record()
        past = record["questions"][0]["conclusions"]
        later = yaml.safe_load(yaml.safe_dump(past[-1]))
        later["evidence"][0]["numbers"]["source"]["layer"] = BEST
        past.append({**later, "version": 2})
        file.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")

    answers.hooks["base"] = revise
    theme = answers.begin_with(theme, question)
    made = theme["questions"][-1]
    assert made["begun"]["layer"] == PICK
    assert made["begun"]["conclusion"] == 1
    assert "begun" in marks(theme)[-1]


def test_same_measurement_twice(answers: Beginning) -> None:
    """
    2 つの問いの答えで同じ測定から別の層を選んでいれば, どちらの層からも始められること
    を確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    again = {"text": "もう一度測るとどの層か", "kind": "describe"}
    theme = answers.begin()
    item = answers.measure(theme)
    theme = answers.layered(theme, item, next_question=again)["theme"]
    item = answers.measure(theme)
    done = answers.layered(theme, item, pick=BEST, question=again)
    theme, question = done["theme"], done["next_question"]
    first, second, _ = theme["questions"]
    shown = theme["questions"][-1]["layers"]
    assert [(item["question"], item["layer"]) for item in shown] == [
        (second["id"], BEST),
        (first["id"], PICK),
    ]
    sent = sent_layer(shown[1])
    made = answers.begin_with(theme, question, sent)["questions"][-1]
    assert made["begun"]["question"] == first["id"]
    assert made["begun"]["layer"] == PICK


def test_other_problem_forgets_layer(answers: Beginning) -> None:
    """
    層を使わずに作り直すか, 別の問題を付けたら, 前の問題を始めた層の記録を残さないこと
    を確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme, question = answers.find()
    theme = answers.begin_with(theme, question)
    del answers.problems[theme["questions"][-1]["problem"]["id"]]
    (theme,) = answers.themes()
    made = answers.make(theme, question, 201)["questions"][-1]
    assert made["begun"] is None

    del answers.problems[made["problem"]["id"]]
    (theme,) = answers.themes()
    theme = answers.begin_with(theme, question)
    assert theme["questions"][-1]["begun"]["layer"] == PICK
    body = {
        "revision": theme["revision"],
        "text": "直した問い",
        "kind": "usable",
        "problem": PROBLEM,
        "premises": [premise(theme["questions"][0])],
    }
    path = f"/themes/{theme['id']}/questions/{question}"
    theme = answers.call("PUT", path, body)
    assert theme["questions"][-1]["problem"]["id"] == PROBLEM
    assert theme["questions"][-1]["begun"] is None


def test_carried_data_is_not_judged(answers: Beginning) -> None:
    """
    前の問題のデータを引き継ぐときは, 層を測ったデータが評価に使うデータと同じでも, 入れ
    られなかったとは書かないことを確かめる関数

    Parameters
    ----------
    answers: Beginning
        利用者

    Returns
    ----------
    None
    """
    theme = answers.grown(with_problem=False)
    (evaluation,) = theme["evaluations"]
    file, record = answers.record()
    tables = record["questions"][0]["conclusions"][-1]["evidence"]
    for table in tables:
        table["numbers"]["source"]["data"] = evaluation["data"]
    file.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    (theme,) = answers.themes()
    asked = theme["questions"][-1]
    assert asked["layers"][0]["data"] == evaluation["data"]
    made = answers.begin_with(theme, asked["id"])["questions"][-1]
    begun = made["begun"]
    assert (begun["placed"], begun["left"]) == (False, None)
    held = rows_in(evaluation["data"]["source"])
    assert not answers.placed(made["problem"]["id"]) & held
