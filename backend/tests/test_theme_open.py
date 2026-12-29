"""問題の無い問いからテーマを始めて, 問いだけで次へ進むことのテスト"""

import asyncio
import json
import threading
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from ml_quest.environment_copy import COPY_DIR, COPY_LIST
from test_answers import CONCLUSION, NEXT, PROBLEM, RESULT, brief
from test_measures import ACCURACY, HELD, SECOND, sent_evidence
from test_mobile import MOBILE_TOKEN, TOKEN, build_app
from test_theme_columns import Widening
from test_theme_first import Starting
from test_theme_models import Carrying
from test_theme_outside import table
from test_theme_rows import read_rows
from test_theme_trials import FIRST, Trying
from test_theme_trials import SECOND as LATER
from test_themes import marks, premise

from ml_studio import theme_first, theme_trials
from ml_studio.answer_api import NO_SOURCE, NOT_MADE_BLANK
from ml_studio.theme_api import UNSETTLED
from ml_studio.theme_first_trials import FirstTrials
from ml_studio.theme_models import NO_NEW
from ml_studio.theme_policies import copy_environment
from ml_studio.theme_records import (
    FORMAT_VERSION,
    NUMBER_LIMITS,
    WRITE_RATE,
    Question,
    Theme,
    nearest_evaluation,
    previous_question,
)
from ml_studio.theme_results import is_first
from ml_studio.theme_rows import NO_RESULT
from ml_studio.theme_store import (
    ANSWERED_OPEN,
    CHANGED_THEME,
    FIRST_FILE,
    LOST_COPY,
    MISSING_QUESTION,
    MISSING_THEME,
    NO_ANSWER,
    NO_EVALUATION,
    NOTHING_SENT,
    OPEN_PROBLEM,
    TAKEN_QUESTION,
    TRIAL_FILE,
    USED_EVALUATION,
    ThemeStore,
    held_name,
)
from ml_studio.theme_trials import CONFIRM_FIRST

# 問題の無い問いと, その答え
ASKED = {"text": "どの層に品詞があるか", "kind": "describe"}
FOUND = {
    "answer": "8 層で一番よく当たる。",
    "evidence": [table()],
    "limits": ["英語の文だけで測った"],
}
FOLLOWING = {"text": "8 層だけで分類できるか", "kind": "usable"}


def add_blank(answers: Any, stage: FastAPI) -> FastAPI:
    """
    問題の設定の段階の代わりに, 空の問題を作る API を足す関数

    Parameters
    ----------
    answers: Any
        段階の代わりを持つ利用者
    stage: FastAPI
        問題の設定の段階の代わり

    Returns
    ----------
    stage: FastAPI
        API を足したもの
    """

    @stage.post("/problems", status_code=201)
    def create(body: dict[str, Any]) -> dict[str, Any]:
        answers.guard("blank")
        assert list(body) == ["name"]
        made = f"b{len(answers.written):011x}"
        answers.problems[made] = {"name": body["name"], "theme": None}
        answers.written.append(("blank", made))
        if answers.during is not None:
            answers.during()
        return {"id": made}

    return stage


class Opening(Starting):
    """問題の無い問いから始めて, 後から問題を作る人"""

    def problem_stage(self) -> FastAPI:
        """
        空の問題も作れる, 問題の設定の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        return add_blank(self, super().problem_stage())

    def begin(self) -> dict[str, Any]:
        """
        問題の無い 1 つ目の問いと一緒に, テーマを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        theme: dict[str, Any]
            テーマ
        """
        body = {"goal": "小さいモデルで済ませる", "question": ASKED}
        theme = self.call("POST", "/themes", body, 201)

        return dict(theme)

    def reply(
        self,
        theme: dict[str, Any],
        index: int = -1,
        status: int = 201,
        **extra: Any,
    ) -> dict[str, Any]:
        """
        問題の無い問いに答えて, 次の問いを足す関数

        Parameters
        ----------
        theme: dict[str, Any]
            見ていたテーマ
        index: int = -1
            問いの番号
        status: int = 201
            返るはずの状態の数
        **extra: Any
            上書きする項目

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        question = theme["questions"][index]
        path = f"/themes/{theme['id']}/questions/{question['id']}/answer"
        body = {
            "revision": theme["revision"],
            "question": ASKED,
            "conclusion": FOUND,
            "next_question": FOLLOWING,
            **extra,
        }

        return dict(self.call("POST", path, body, status))

    def grow(self) -> tuple[dict[str, Any], str]:
        """
        問題の無い問いに答え, 次の問いの問題を作って, 推論まで済ませる関数

        Parameters
        ----------
        None

        Returns
        ----------
        grown: tuple[dict[str, Any], str]
            テーマと, 作った問題の識別子
        """
        done = self.reply(self.begin())
        theme = self.make(done["theme"], done["next_question"], 201)
        problem = str(theme["questions"][-1]["problem"]["id"])
        self.fill(problem)

        return theme, problem

    def fill(self, problem: str) -> None:
        """
        空の問題にデータを入れて, 推論まで済ませる関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        None
        """
        data = {**self.problems[PROBLEM]["data"], "source": self.source}
        self.problems[problem]["data"] = data
        self.solved = problem

    def tried(self, problem: str, **extra: Any) -> dict[str, Any]:
        """
        評価の決まっていない問題を測った下書きを読む関数

        Parameters
        ----------
        problem: str
            問題の識別子
        **extra: Any
            上書きする項目

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        body = {"evaluation": self.chosen(problem), **extra}

        return self.measured(problem, **body)

    def chosen(self, problem: str) -> dict[str, Any]:
        """
        書きかけの評価を作る関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        evaluation: dict[str, Any]
            下書きの評価の測る項目を, 測れるものにしたもの
        """
        drafted = self.draft(problem)["draft"]["evaluation"]

        return {**drafted, "metric": ACCURACY}

    def decided(
        self, problem: str, status: int = 201, **extra: Any
    ) -> dict[str, Any]:
        """
        評価の決まっていない問題を測ってから, 答えを確定する関数

        Parameters
        ----------
        problem: str
            問題の識別子
        status: int = 201
            返るはずの状態の数
        **extra: Any
            上書きする項目

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        seen = self.tried(problem)
        sent = {
            "question": FOLLOWING,
            "evaluation": self.chosen(problem),
            "conclusion": {**CONCLUSION, "evidence": sent_evidence(seen)},
            "measurement": seen["measurement"],
            **extra,
        }

        return self.answer(problem, status, **sent)

    def rows_of(self, theme: dict[str, Any]) -> list[list[str]]:
        """
        テーマの最後の評価の, 評価に使う行を読む関数

        Parameters
        ----------
        theme: dict[str, Any]
            テーマ

        Returns
        ----------
        rows: list[list[str]]
            行
        """
        return read_rows(theme["evaluations"][-1]["data"]["source"])


class Attaching(Opening, Widening):
    """問題の無い問いに, 今ある問題を後から付ける人"""


class Crossing(Carrying):
    """モデルを作った問いの後に, 問題の無い問いを挟んで, 次のモデルを作る人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        self.detail = {"output_form": "class"}

    def cross(self) -> dict[str, Any]:
        """
        1 つ目の問いに, 評価に使う行を取り分けて測ったモデルで答え, 次の問題の無い問
        いにも答える関数

        Parameters
        ----------
        None

        Returns
        ----------
        theme: dict[str, Any]
            問いが 3 つのテーマ. 3 つ目は, まだ評価も問題も無い
        """
        drafted = self.draft()["draft"]["evaluation"]
        evaluation = {**drafted, "metric": ACCURACY}
        seen = self.measured(PROBLEM, evaluation=evaluation)
        done = self.answer(
            evaluation=evaluation,
            conclusion={**CONCLUSION, "evidence": sent_evidence(seen)},
            measurement=seen["measurement"],
            next_question=ASKED,
            with_problem=False,
        )

        return self.reply(done["theme"], FOLLOWING)

    def reply(
        self, theme: dict[str, Any], following: Optional[dict[str, str]]
    ) -> dict[str, Any]:
        """
        テーマの最後の, 問題の無い問いに答える関数

        Parameters
        ----------
        theme: dict[str, Any]
            見ていたテーマ
        following: Optional[dict[str, str]]
            次の問い. 足さなければ None

        Returns
        ----------
        theme: dict[str, Any]
            答えた後のテーマ
        """
        question = theme["questions"][-1]["id"]
        body = {
            "revision": theme["revision"],
            "question": ASKED,
            "conclusion": FOUND,
            "next_question": following,
        }
        path = f"/themes/{theme['id']}/questions/{question}/answer"

        return dict(self.call("POST", path, body, 201)["theme"])

    def grow(self, theme: dict[str, Any]) -> str:
        """
        テーマの最後の問いの問題を作り, 推論まで済ませる関数

        Parameters
        ----------
        theme: dict[str, Any]
            見ていたテーマ

        Returns
        ----------
        problem: str
            作った問題の識別子
        """
        made = self.make(theme, theme["questions"][-1]["id"], 201)
        following = {"problem": made["questions"][-1]["problem"]["id"]}

        return self.solve({"next": following})

    def chosen_fields(self, used: dict[str, Any]) -> dict[str, Any]:
        """
        ある評価と同じ測り方の, 別の評価を足すときに送る項目を作る関数

        Parameters
        ----------
        used: dict[str, Any]
            テーマにある, 行を取り分けた評価

        Returns
        ----------
        fields: dict[str, Any]
            取り分けた残りの行を, まだ取り分けていないデータにしたもの
        """
        marks = ("id", "set_aside", "simulated_at", "added")
        fields = {key: used[key] for key in used if key not in marks}
        rest = used["set_aside"]["rest"]

        return {**fields, "data": rest}

    def add(self, theme: dict[str, Any], **extra: Any) -> dict[str, Any]:
        """
        テーマに問いを足す関数

        Parameters
        ----------
        theme: dict[str, Any]
            見ていたテーマ
        **extra: Any
            上書きする項目

        Returns
        ----------
        theme: dict[str, Any]
            足した後のテーマ
        """
        path = f"/themes/{theme['id']}/questions"
        body = {**ASKED, **extra}

        return dict(self.call("POST", path, body, 201))


@pytest.fixture
def crossing(tmp_path: Path) -> Iterator[Crossing]:
    """
    一時ディレクトリを保存場所にした, 問題の無い問いを挟む人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    crossing: Crossing
        利用者
    """
    crossing = Crossing(tmp_path / "studio" / "themes")
    with crossing.client:
        yield crossing


def starts(theme: dict[str, Any]) -> list[tuple[Any, Any]]:
    """
    問いごとの, 引き継ぐ元の問題と, これから付ける問題の始まり方を返す関数

    Parameters
    ----------
    theme: dict[str, Any]
        テーマ

    Returns
    ----------
    found: list[tuple[Any, Any]]
        問いの順の, 元の問題の識別子 (無ければ None) と, start の値
    """
    found = [
        (item["source"] and item["source"]["problem"]["id"], item["start"])
        for item in theme["questions"]
    ]

    return found


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Opening]:
    """
    一時ディレクトリを保存場所にした, 問題の無い問いから始める人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Opening
        利用者
    """
    answers = Opening(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_start_without_problem(answers: Opening) -> None:
    """
    問題が 1 つも無い所から, 目指すことと最初の問いでテーマを始め, 数の表で答えて,
    問いだけを足して進めることを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    answers.problems.clear()
    # 問題の設定の段階が答えなくても, 問題の無い問いだけなら進める
    answers.fail.add("list")
    theme = answers.begin()
    (question,) = theme["questions"]
    assert (question["text"], question["kind"]) == (ASKED["text"], "describe")
    assert (question["evaluation"], question["problem"]) == (None, None)
    assert (theme["evaluations"], question["premises"]) == ([], [])

    done = answers.reply(theme)
    first, second = done["theme"]["questions"]
    assert (done["question"], done["next_question"]) == (
        first["id"],
        second["id"],
    )
    past = first["conclusions"][0]
    assert past["answer"] == FOUND["answer"]
    assert past["basis"]["evaluation"] is None
    # 数の表の限界は, 今までの確定の API と同じ関数で足す
    assert past["limits"] == [NUMBER_LIMITS["origin"], *FOUND["limits"]]
    assert second["premises"] == [premise(first)]
    assert (second["evaluation"], second["problem"]) == (None, None)
    assert marks(done["theme"]) == [[], []]

    # 2 つ目の問いも, 答えだけを確定できる
    after = answers.reply(
        done["theme"],
        question={"text": "分類できるか", "kind": "describe"},
        next_question=None,
    )
    assert after["next_question"] is None
    assert len(after["theme"]["questions"]) == 2
    assert after["theme"]["questions"][1]["text"] == "分類できるか"
    assert answers.themes() == [after["theme"]]
    record = yaml.safe_load(
        next(answers.directory.glob("*/theme.yaml")).read_text("utf-8")
    )
    assert record["format_version"] == FORMAT_VERSION == 16
    assert answers.written == []


@pytest.mark.parametrize("through", [False, True])
def test_rows_not_learned(answers: Opening, through: bool) -> None:
    """
    問題の無い問いの後で初めて問題を作ると, 1 つ目の問いと同じ流れで評価ができ, その
    評価に使う行が, 次の問題のデータに入らないことを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者
    through: bool
        次の問題までに, 問題の無い問いをもう 1 つ挟むか

    Returns
    ----------
    None
    """
    theme, problem = answers.grow()
    assert answers.problems[problem]["name"] == FOLLOWING["text"]
    question = theme["questions"][-1]
    assert (question["evaluation"], theme["evaluations"]) == (None, [])
    # 何で測るかが決まっていないので, 問題の側にはまだ書かない
    assert answers.problems[problem]["theme"] is None

    # 1 つ目の問いと同じ画面になる
    seen = answers.draft(problem)
    assert (seen["theme"]["id"], seen["question"]) == (
        theme["id"],
        question["id"],
    )
    assert (seen["measures"], seen["compares"]) == (True, False)
    assert (seen["previous"], seen["rows"], seen["unmatched"]) == (
        None,
        None,
        None,
    )
    assert "accuracy" in [item["name"] for item in seen["metrics"]]
    found = answers.tried(problem)
    assert found["report"]["headline"].startswith("accuracy は 0.600")
    assert "other_bundle" not in answers.meter.asked[0][1]

    # 行は今のテーマのフォルダに置き, 新しいテーマは作らない
    done = answers.decided(problem, with_problem=not through)
    assert [item["id"] for item in answers.themes()] == [theme["id"]]
    assert len(answers.asked) == 1
    (evaluation,) = done["theme"]["evaluations"]
    held = answers.rows_of(done["theme"])
    assert evaluation["set_aside"]["problem"] == problem
    assert len(held) == HELD
    # 確定した後も, 比べる前のモデルの無い 1 つ目の問いのまま
    again = answers.draft(problem)
    assert (again["compares"], again["measures"]) == (False, True)
    assert answers.problems[problem]["theme"]["id"] == theme["id"]

    if through:
        assert (done["failure"], done["next"]["problem"]) == (None, None)
        assert done["theme"]["questions"][-1]["evaluation"] is None
        between = answers.reply(done["theme"], next_question=NEXT)
        assert between["theme"]["questions"][-1]["evaluation"] is None
        made = answers.make(between["theme"], between["next_question"], 201)
        following = made["questions"][-1]
        after = following["problem"]["id"]
        assert following["passed"]["reason"] is None
        assert following["inherited"]["problem"] == problem
        assert following["evaluation"] == evaluation["id"]
    else:
        after = done["next"]["problem"]
    assert answers.problems[after]["source"] == problem
    learned = answers.data_of(after)
    assert not [row for row in learned if row in held]
    assert sorted(learned + held) == sorted(answers.data_of(problem))

    # 次の問いは, 前のモデルと同じ評価用の行で比べる
    answers.infer(after, "good")
    assert answers.draft(after)["compares"] is True
    assert answers.draft(after)["previous"]["id"] == problem


def test_attached_later(tmp_path: Path) -> None:
    """
    問題の無い問いに, 今ある問題を後から付けると, さかのぼって評価を引き継ぎ, その
    問題のデータに入っている評価に使う行を知らせて, 除けることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    answers = Attaching(tmp_path / "studio" / "themes")
    with answers.client:
        _, problem = answers.grow()
        done = answers.decided(problem, with_problem=False)
        theme, held = done["theme"], answers.rows_of(done["theme"])
        question = theme["questions"][-1]
        path = f"/themes/{theme['id']}/questions/{question['id']}"
        sent = {
            **NEXT,
            "premises": question["premises"],
            "revision": theme["revision"],
            "problem": PROBLEM,
        }
        edited = answers.call("PUT", path, sent)
        used = edited["questions"][-1]["evaluation"]
        assert used == theme["evaluations"][0]["id"]
        assert answers.draft(PROBLEM)["compares"] is True

        # 評価を引き継がなければ, 何も調べずに「入っていない」と答えてしまう
        assert [row for row in answers.data_of(PROBLEM) if row in held]
        path = f"/problems/{PROBLEM}/evaluation-rows"
        assert answers.call("GET", path)["rows"] == HELD
        assert answers.call("POST", path)["rows"] == HELD
        assert not [row for row in answers.data_of(PROBLEM) if row in held]


def test_add_with_problem(answers: Opening) -> None:
    """
    問題を付けて問いを足すときに評価を送らなければ引き継ぎ, 引き継ぐ評価も無ければ空
    のままになることを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    theme, problem = answers.grow()
    path = f"/themes/{theme['id']}/questions"
    sent = {**NEXT, "problem": PROBLEM}
    first = [premise(theme["questions"][0])]
    added = answers.call("POST", path, {**sent, "premises": first}, 201)
    assert added["questions"][-1]["evaluation"] is None
    last = added["questions"][-1]["id"]
    answers.call("DELETE", f"{path}/{last}?revision={added['revision']}", None)

    done = answers.decided(problem, next_question=None)["theme"]
    second = [premise(done["questions"][1])]
    added = answers.call("POST", path, {**sent, "premises": second}, 201)
    assert added["questions"][-1]["evaluation"] == done["evaluations"][0]["id"]


def test_line_not_fit(answers: Opening) -> None:
    """
    問題の無い問いに決めた線が, 引き継ぐ評価の値と比べられなければ, 問題を作らずに断
    ることを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    _, problem = answers.grow()
    asked = {"text": "使ってよいか", "kind": "usable", "line": 80}
    done = answers.decided(problem, with_problem=False, next_question=asked)
    path = answers.directory / done["theme"]["id"] / "theme.yaml"
    record = yaml.safe_load(path.read_text("utf-8"))
    evaluation = record["evaluations"][0]
    evaluation["method"] = "environment"
    evaluation["metric"] = {"name": "success", "better": "higher"}
    evaluation["data"]["options"] = {"episodes": 100}
    path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    (theme,) = answers.themes()
    before = len(answers.problems)
    refused = answers.make(theme, theme["questions"][-1]["id"], 400)
    assert refused["detail"].endswith(WRITE_RATE)
    assert len(answers.problems) == before


def test_other_evidence(answers: Opening) -> None:
    """
    問題の無い問いの根拠に, ほかの問題の推論の結果を挙げても, 前のモデル, 評価, 次の
    問題の元が, モデルを作った同じ問いから引き継がれることを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    _, problem = answers.grow()
    done = answers.decided(problem, with_problem=False)
    other = {"kind": "result", "id": "result-9", "problem": PROBLEM}
    cited = {**FOUND, "evidence": [other]}
    between = answers.reply(
        done["theme"], conclusion=cited, next_question=NEXT
    )
    made = answers.make(between["theme"], between["next_question"], 201)
    question = made["questions"][-1]
    assert question["inherited"]["problem"] == problem
    assert question["inherited"]["result"] == RESULT
    assert answers.problems[question["problem"]["id"]]["source"] == problem
    assert question["evaluation"] == made["evaluations"][0]["id"]
    held = answers.rows_of(made)
    learned = answers.data_of(question["problem"]["id"])
    assert not [row for row in learned if row in held]


def test_answer_refused(answers: Opening) -> None:
    """
    問題の無い問いの答えのうち, 確定できないものを断り, 何も書かないことを確かめる関
    数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    theme = answers.begin()
    path = answers.directory / theme["id"] / "theme.yaml"
    saved = path.read_bytes()

    def refuse(status: int, detail: str, **extra: Any) -> None:
        refused = answers.reply(theme, 0, status, **extra)
        assert refused == {"detail": detail}
        assert path.read_bytes() == saved

    refuse(400, NOTHING_SENT, conclusion=None, next_question=None)
    refuse(400, NO_ANSWER, conclusion=None)
    refuse(400, NO_NEW, conclusion={**FOUND, "carries": "new"})
    refuse(409, CHANGED_THEME, revision="0" * 64)
    refuse(
        400,
        "「数の表」は、「どうなっているか」の問いにだけ入れられます。",
        question=FOLLOWING,
        conclusion={**FOUND, "verdict": "unclear"},
    )
    refuse(422, "次の問いの文を入れてください。", next_question={"kind": "x"})
    missing = f"/themes/{theme['id']}/questions/{'0' * 12}/answer"
    body = {
        "revision": theme["revision"],
        "question": ASKED,
        "conclusion": FOUND,
    }
    refused = answers.call("POST", missing, body, 404)
    assert refused == {"detail": MISSING_QUESTION}

    # 問題のある問いの答えは, 測った結果を見る画面で確定する
    grown, _ = answers.grow()
    refused = answers.reply(grown, status=409)
    assert refused == {"detail": TAKEN_QUESTION + OPEN_PROBLEM}


def test_answered_stays_open(answers: Opening) -> None:
    """
    評価を持たないまま答えを確定した問いに, 後から評価や問題を付けられず, 評価を使っ
    ている問いから評価を外せないことを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    _, problem = answers.grow()
    done = answers.decided(problem, with_problem=False)
    theme = done["theme"]
    (evaluation,) = theme["evaluations"]
    first, second = theme["questions"][:2]
    before = len(answers.problems)

    def edit(question: dict[str, Any], status: int, **extra: Any) -> Any:
        path = f"/themes/{theme['id']}/questions/{question['id']}"
        sent = {
            key: question[key]
            for key in ("text", "kind", "line", "margin", "compare")
        }
        sent["premises"] = question["premises"]
        body = {**sent, **extra, "revision": theme["revision"]}
        return answers.call("PUT", path, body, status)

    for extra in ({"evaluation": evaluation["id"]}, {"problem": PROBLEM}):
        assert edit(first, 409, **extra) == {"detail": ANSWERED_OPEN}
    refused = answers.make(theme, first["id"], 409)
    assert refused == {"detail": ANSWERED_OPEN}
    assert len(answers.problems) == before
    refused = edit(second, 400, problem=problem)
    assert refused == {"detail": USED_EVALUATION}
    assert answers.themes() == [theme]
    # 文だけなら直せる
    theme = edit(first, 200, text="どの層に品詞が出るか")
    assert marks(theme) == [[], [], []]


def test_marks_through_open(answers: Opening) -> None:
    """
    問題の無い問いの数を直して確定し直すと, 次の問いに見直しの印が付き, 「このままで
    よい」で消せることを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    done = answers.reply(answers.begin())
    plain = {"answer": "分類できる。", "limits": []}
    done = answers.reply(
        done["theme"], question=ASKED, conclusion=plain, next_question=None
    )
    rows = [{"name": "8 層", "value": 0.7}]
    fixed = {**FOUND, "evidence": [table(rows=rows)]}
    again = answers.reply(
        done["theme"], 0, conclusion=fixed, next_question=None
    )
    theme = again["theme"]
    assert marks(theme) == [[], ["premise"]]
    assert theme["questions"][0]["conclusions"][-1]["limits"] == [
        *(NUMBER_LIMITS[key] for key in ("origin", "range", "count")),
        *FOUND["limits"],
    ]
    question = theme["questions"][1]["id"]
    path = f"/themes/{theme['id']}/questions/{question}/kept"
    kept = answers.call("POST", path, {"revision": theme["revision"]})
    assert marks(kept) == [[], []]
    assert kept["questions"][1]["kept"]["basis"]["evaluation"] is None


def test_same_following(answers: Opening) -> None:
    """
    同じ答えから同じ文の問いへ 2 回進んでも, 問いが増えず, 問題を作らずに足した問い
    の問題を, 後から作れることを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    done = answers.reply(answers.begin())
    again = answers.reply(done["theme"], 0, conclusion=None)
    assert again["next_question"] == done["next_question"]
    assert again["theme"] == done["theme"]

    done = answers.decided(PROBLEM, with_problem=False, next_question=NEXT)
    following = done["next"]
    assert (following["problem"], done["failure"]) == (None, None)
    assert "source" not in answers.problems[PROBLEM]
    again = answers.answer(conclusion=None, with_problem=False)
    assert again["next"] == following
    after = answers.answer(conclusion=None)
    assert after["next"]["question"] == following["question"]
    made = answers.problems[after["next"]["problem"]]
    assert made["source"] == PROBLEM


def test_unsettled(answers: Opening) -> None:
    """
    問題があるのに評価の決まっていない問いで, どの API も止まらず, 何で測るかを決めず
    には答えを確定できないことを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    theme, problem = answers.grow()
    question = theme["questions"][-1]["id"]
    base = f"/themes/{theme['id']}"
    body = {
        **CONCLUSION,
        "evidence": [],
        "revision": theme["revision"],
    }
    refused = answers.call(
        "POST", f"{base}/questions/{question}/conclusions", body, 409
    )
    assert refused == {"detail": UNSETTLED}
    evidence = [{"kind": "result", "id": RESULT, "problem": problem}]
    refused = answers.decided(
        problem,
        400,
        evaluation=None,
        measurement=None,
        conclusion={**CONCLUSION, "evidence": evidence},
    )
    assert refused == {"detail": NO_EVALUATION}
    refused = answers.call(
        "POST", f"/problems/{problem}/measurement", {"kind": "usable"}, 400
    )
    assert refused == {"detail": NO_EVALUATION}
    refused = answers.decided(problem, 409, revision="0" * 64)
    assert refused == {"detail": CHANGED_THEME}

    # 読む API は, 問題がまだテーマに付いていないときと同じ値を返す
    answers.concluded = True
    page = answers.call("GET", f"/problems/{problem}")["theme"]
    assert (page["id"], page["question"]) == (theme["id"], question)
    assert (page["answered"], page["review"]) == (False, False)
    assert (page["renewed"], page["decidable"]) == (False, True)
    items = answers.call("GET", f"/problems?theme={theme['id']}")["items"]
    assert [item["id"] for item in items] == [problem]
    rows = answers.call("GET", f"/problems/{problem}/evaluation-rows")
    assert (rows["rows"], rows["replaced"]) == (0, False)
    for path, sent in (
        ("evaluation-rows", None),
        ("side-by-side", None),
        ("comparison-way", {"way": "eye", "revision": theme["revision"]}),
        ("trials", {"kind": "usable", "simulator": True}),
        ("trials/stop", None),
    ):
        answers.call("POST", f"/problems/{problem}/{path}", sent, 409)
    assert answers.themes() == [theme]


def test_settled_without_rows(answers: Opening) -> None:
    """
    評価用の行を取り分けられないまま確定しても, 次の問題を作るときに取り分けて除くこと
    を確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    _, problem = answers.grow()
    split, answers.split = answers.split, None
    seen = answers.tried(problem)
    assert (seen["measurement"], seen["report"]) == (None, None)
    evidence = [{"kind": "result", "id": RESULT, "problem": problem}]
    done = answers.decided(
        problem,
        conclusion={**CONCLUSION, "evidence": evidence},
        next_question=None,
    )
    assert done["theme"]["evaluations"][0]["set_aside"] is None
    answers.split = split
    after = answers.answer(
        problem, question=FOLLOWING, conclusion=None, next_question=NEXT
    )
    held = answers.rows_of(after["theme"])
    learned = answers.data_of(after["next"]["problem"])
    assert held and not [row for row in learned if row in held]


def test_held_rows(answers: Opening) -> None:
    """
    評価の決まっていない問いが同じテーマに 2 つあっても, 先に取り分けた行が混ざらず,
    ほかの問いの問題を作っても消えず, 取り直した前の行だけが消えることを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    theme, problem = answers.grow()
    more = answers.reply(
        theme, 0, conclusion=None, next_question={**NEXT, "text": "別の問い"}
    )
    made = answers.make(more["theme"], more["next_question"], 201)
    other = made["questions"][-1]["problem"]["id"]
    # 前提でない問いの問題からは, 答えもデータも引き継がない
    assert "source" not in answers.problems[other]

    answers.tried(problem)
    answers.fill(other)
    answers.tried(other)
    place = answers.directory / theme["id"]
    records = [place / held_name(FIRST_FILE, key) for key in (problem, other)]
    held = [json.loads(item.read_text("utf-8")) for item in records]
    folders = [Path(item["data"]["source"]).parent for item in held]
    assert len(set(folders)) == 2
    assert answers.places() == sorted(folders)
    assert not (place / FIRST_FILE).exists()

    # 1 つ目を確定して次の問題を作っても, もう 1 つの行は残る
    answers.solved = problem
    done = answers.decided(problem)
    assert done["failure"] is None and len(answers.asked) == 2
    assert not records[0].exists() and records[1].exists()
    assert set(folders) <= set(answers.places())

    # 別のモデルになれば取り直し, 前の行は消す
    answers.solved = other
    answers.registered = ["b-2"]
    answers.bundles = {RESULT: "b-2"}
    answers.meter.hits["b-2"] = answers.meter.hits["b-1"]
    answers.tried(other)
    assert len(answers.asked) == 3
    assert folders[0].exists() and not folders[1].exists()
    done = answers.decided(other, next_question=None)
    used = {item["id"] for item in done["theme"]["evaluations"]}
    assert len(used) == 2
    assert not records[1].exists()


def test_blank_not_made(answers: Opening) -> None:
    """
    空の問題を作れないか, 作っている間に問いが消えたら, 作った問題を残さずに理由を伝え
    ることを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    done = answers.reply(answers.begin())
    theme, question = done["theme"], done["next_question"]
    answers.fail = {"blank"}
    refused = answers.make(theme, question, 502)
    assert refused == {"detail": NOT_MADE_BLANK}
    answers.fail = set()

    def drop() -> None:
        path = f"/themes/{theme['id']}/questions/{question}"
        answers.call("DELETE", f"{path}?revision={theme['revision']}")

    answers.during = drop
    refused = answers.make(theme, question, 404)
    assert refused == {"detail": MISSING_QUESTION}
    assert list(answers.problems) == [PROBLEM]


def test_remake_blank(answers: Opening) -> None:
    """
    評価を決める前に問題を消しても, 新しい空の問題を作り直せることを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    theme, problem = answers.grow()
    del answers.problems[problem]
    question = theme["questions"][-1]["id"]
    made = answers.make(theme, question, 201)
    after = made["questions"][-1]
    assert after["problem"]["id"] != problem
    assert (after["evaluation"], after["passed"]) == (None, None)
    refused = answers.make(made, question, 409)
    assert refused == {"detail": TAKEN_QUESTION}


def test_shown_start(answers: Opening) -> None:
    """
    次に付ける問題が何から始まるかを, 問題を作る前に返し, 作った問題と合うことを確かめる
    関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    answers.problems.pop(SECOND, None)
    blank = {"kind": "blank", "evaluation": None}
    theme = answers.begin()
    assert starts(theme) == [(None, blank)]
    theme, problem = answers.grow()
    # 問題を付けずに答えた 1 つ目の問いの値は, その次の問いに付ける問題のもの
    assert starts(theme) == [(None, blank), (None, None)]
    assert answers.draft(problem)["origin"] is None

    theme = answers.decided(problem, with_problem=False)["theme"]
    carried = {"kind": "carried", "evaluation": theme["evaluations"][0]["id"]}
    second, third = theme["questions"][1:]
    assert starts(theme) == [(None, blank), (None, None), (problem, carried)]
    assert third["source"] == {
        "question": second["id"],
        "problem": {
            "id": problem,
            "name": FOLLOWING["text"],
            "missing": False,
        },
    }
    done = answers.reply(theme, next_question=NEXT)
    assert starts(done["theme"])[2:] == [(problem, carried)] * 2
    theme = answers.make(done["theme"], done["next_question"], 201)
    made = theme["questions"][-1]["problem"]["id"]
    assert answers.problems[made]["source"] == problem
    # 後の問いに問題ができても, 引き継がずに作った問題の元にはしない
    assert starts(theme)[1:] == [
        (None, None),
        (problem, carried),
        (problem, None),
    ]
    assert answers.draft(made)["origin"]["id"] == problem

    # 問題の一覧を読めなければ, 残っているとみなし, 名前の分からない元は返さない
    answers.fail.add("list")
    (theme,) = [item for item in answers.themes() if item["id"] == theme["id"]]
    assert starts(theme) == [
        (None, blank),
        (None, None),
        (None, carried),
        (None, None),
    ]
    answers.fail.clear()

    # 元が全て消えていれば作れない
    for gone in (problem, made):
        del answers.problems[gone]
    (theme,) = [item for item in answers.themes() if item["id"] == theme["id"]]
    assert starts(theme) == [(None, blank), *[(None, None)] * 3]
    refused = answers.make(theme, theme["questions"][-1]["id"], 409)
    assert refused == {"detail": NO_SOURCE}


def test_detached_start(crossing: Crossing) -> None:
    """
    モデルで答えた後に問題を外した問いでは, 次の問いの問題が, 外した問題から始まることを
    返し, 作った問題と合うことを確かめる関数

    Parameters
    ----------
    crossing: Crossing
        利用者

    Returns
    ----------
    None
    """
    theme = crossing.cross()
    first = theme["questions"][0]
    keys = ("text", "kind", "evaluation", "premises")
    theme = crossing.call(
        "PUT",
        f"/themes/{theme['id']}/questions/{first['id']}",
        {**{key: first[key] for key in keys}, "revision": theme["revision"]},
    )
    first = theme["questions"][0]
    carried = {"kind": "carried", "evaluation": first["evaluation"]}
    assert first["problem"] is None
    assert starts(theme) == [(PROBLEM, carried)] * 3
    assert first["source"]["question"] is None
    problem = crossing.grow(theme)
    assert crossing.problems[problem]["source"] == PROBLEM
    assert crossing.rival(problem) == "b-1"


def test_compared_through_open(crossing: Crossing) -> None:
    """
    評価の無い問いを挟んで比べた相手の答えが変わると, 比べた問いに見直しの印が付き, 何と
    も比べていない評価の無い問いには, 直接の前提の印だけが付くことを確かめる関数

    Parameters
    ----------
    crossing: Crossing
        利用者

    Returns
    ----------
    None
    """
    theme = crossing.cross()
    problem = crossing.grow(theme)
    assert crossing.rival(problem) == "b-1"
    crossing.settle(problem, None, following=None)
    (theme,) = crossing.themes()
    first, between = theme["questions"][:2]
    theme = crossing.add(theme, premises=[premise(between)])
    theme = crossing.reply(theme, None)
    assert [
        item["conclusions"][-1]["basis"]["compared"]
        for item in theme["questions"]
    ] == [None, None, premise(first), None]
    assert marks(theme) == [[], [], [], []]

    crossing.show(1)
    crossing.settle(PROBLEM, None, following=None, answer="長く学習し直した")
    (theme,) = crossing.themes()
    assert marks(theme) == [[], ["premise"], ["compared"], []]
    path = f"/themes/{theme['id']}/questions/{between['id']}/kept"
    theme = crossing.call("POST", path, {"revision": theme["revision"]})
    assert marks(theme) == [[], [], ["compared"], []]
    assert theme["questions"][1]["kept"]["basis"]["compared"] is None
    crossing.show(2)
    crossing.keep(problem)
    assert marks(crossing.themes()[0]) == [[], [], [], []]


def test_moved_through_open(crossing: Crossing) -> None:
    """
    評価の無い問いを挟んで引き継いだモデルとは, 間の問いを前提に残していれば比べ続け, 別
    の問いに替えると比べないことを確かめる関数

    Parameters
    ----------
    crossing: Crossing
        利用者

    Returns
    ----------
    None
    """
    theme = crossing.cross()
    problem = crossing.grow(theme)
    theme = crossing.reply(crossing.add(crossing.themes()[0]), None)
    first, between, last, other = theme["questions"]
    assert last["inherited"]["question"] == first["id"]
    crossing.edit(problem, premises=[premise(between), premise(other)])
    assert crossing.question(problem)["inherited"] == last["inherited"]
    assert crossing.rival(problem) == "b-1"

    crossing.edit(problem, premises=[premise(other)])
    moved = crossing.question(problem)
    assert moved["inherited"] is None
    assert moved["evaluation"] == first["evaluation"]
    seen = crossing.draft(problem)
    assert (seen["previous"], seen["origin"]) == (None, None)


@pytest.mark.parametrize("together", [False, True])
def test_other_evaluation_through_open(
    crossing: Crossing, together: bool
) -> None:
    """
    別の評価に替えた問いにモデルを使わずに答えても, 「前の問いと同じ」を選んだ次の問い
    は, 問題を一緒に作っても後で作っても替えた後の評価になり, 前の評価に使う行も, 替え
    た後の評価に使う行も, その後の問題に渡さないことを確かめる関数

    Parameters
    ----------
    crossing: Crossing
        利用者
    together: bool
        答えを確定するときに, 次の問いの問題も一緒に作るか

    Returns
    ----------
    None
    """
    theme = crossing.reply(crossing.cross(), None)
    (first, *_), (held,) = theme["questions"], theme["evaluations"]
    kept = read_rows(held["data"]["source"])
    path = f"/themes/{theme['id']}/evaluations"
    other = {**crossing.chosen_fields(held), "name": "別の評価"}
    theme = crossing.call("POST", path, other, 201)
    used = theme["evaluations"][-1]["id"]
    before = premise(theme["questions"][-1])
    theme = crossing.add(theme, evaluation=used, premises=[before])
    carried = {"kind": "carried", "evaluation": used}
    assert starts(theme)[-1] == (PROBLEM, carried)
    problem = crossing.grow(theme)
    rows = crossing.data_of(problem)
    assert rows
    assert not [row for row in rows if row in kept]
    passed = crossing.question(problem)["passed"]
    assert (passed["dropped_rows"], passed["left"]) == (len(kept), None)

    # 一番近いモデルは前の評価で測ったものだが, 測るものは画面に出ていた問いと同じ
    crossing.results = []
    done = crossing.answer(
        problem,
        question=ASKED,
        conclusion={"answer": "回数の少ない会員で外す"},
        next_question=NEXT,
        with_problem=together,
    )
    if together:
        last = crossing.solve(done)
    else:
        theme = done["theme"]
        assert starts(theme)[-1] == (PROBLEM, carried)
        assert theme["questions"][-1]["evaluation_choice"] == used
        last = crossing.grow(theme)
    made = crossing.question(last)
    assert crossing.problems[last]["source"] == PROBLEM
    assert (made["evaluation"], made["evaluation_choice"]) == (used, None)
    assert (made["compares_with"], made["switched_from"]) == (
        None,
        first["id"],
    )
    assert made["inherited"] is None
    assert made["passed"]["reason"] == NO_RESULT.reason
    assert made["passed"]["dropped_rows"] == len(kept)
    assert crossing.data_of(last) == rows
    seen = crossing.draft(last)
    assert seen["previous"] is None
    assert any(NO_RESULT.reason[:20] in item for item in seen["cautions"])

    # 替えた後の評価に使う行は, モデルで答えた後で取り分ける
    evidence = [
        {"kind": "result", "id": seen["result"]["id"], "problem": last}
    ]
    done = crossing.answer(
        last,
        conclusion={**CONCLUSION, "evidence": evidence},
        next_question=ASKED,
    )
    final = crossing.solve(done)
    found = crossing.themes()[0]["evaluations"][-1]
    taken = read_rows(found["data"]["source"])
    assert taken and not [row for row in taken if row in kept]
    rows = crossing.data_of(final)
    assert rows and not [row for row in rows if row in kept + taken]
    made = crossing.question(final)
    assert made["compares_with"] == crossing.question(last)["id"]
    assert made["switched_from"] is None
    assert crossing.rival(final) == crossing.bundles[seen["result"]["id"]]


@pytest.mark.parametrize("version", [10, 11, 12])
def test_older_record(answers: Opening, version: int) -> None:
    """
    評価を必ず持っていた版の記録がそのまま読め, 印が付かず, 直すと今の版で保存される
    ことを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者
    version: int
        記録の版

    Returns
    ----------
    None
    """
    theme = answers.decided(PROBLEM)["theme"]
    path = answers.directory / theme["id"] / "theme.yaml"
    record = yaml.safe_load(path.read_text("utf-8"))
    record["format_version"] = version
    # 版ごとに, その後で足した項目を除く
    for question in record["questions"]:
        for past in question["conclusions"]:
            if version < 12:
                del past["basis"]["compared"]
            if version < 11:
                for item in past["evidence"]:
                    del item["numbers"]
    older = yaml.safe_dump(record, allow_unicode=True, sort_keys=False)
    path.write_text(older, "utf-8")

    (found,) = answers.themes()
    assert (found["broken"], marks(found)) == (False, [[], []])
    assert found["questions"] == theme["questions"]
    assert path.read_text("utf-8") == older
    answers.call(
        "PUT",
        f"/themes/{theme['id']}",
        {"goal": "解約を減らす", "revision": found["revision"]},
    )
    record = yaml.safe_load(path.read_text("utf-8"))
    assert record["format_version"] == FORMAT_VERSION


def asked(
    number: int,
    before: Optional[int],
    evaluation: Optional[str] = None,
    problem: Optional[str] = None,
    evidence: Optional[str] = None,
) -> Question:
    """
    答えを 1 つ確定した問いを作る関数

    Parameters
    ----------
    number: int
        問いの番号
    before: Optional[int]
        前提の問いの番号. 無ければ None
    evaluation: Optional[str] = None
        評価の識別子
    problem: Optional[str] = None
        問題の識別子
    evidence: Optional[str] = None
        答えの根拠に挙げる, 推論の結果の問題. 挙げなければ None

    Returns
    ----------
    question: Question
        問い
    """
    item = {"kind": "result", "id": f"r-{number}", "problem": evidence}
    stamp = "2026-12-01T09:00:00+09:00"
    question = Question.model_validate(
        {
            "id": f"q{number}",
            "text": "問い",
            "kind": "describe",
            "evaluation": evaluation,
            "problem": problem,
            "premises": (
                [{"question": f"q{before}", "conclusion": 1}] if before else []
            ),
            "conclusions": [
                {
                    "version": 1,
                    "answer": "答え",
                    "confirmed_at": stamp,
                    "evidence": [item] if evidence else [],
                    "basis": {
                        "question": {"text": "問い", "problem": problem}
                    },
                }
            ],
        }
    )

    return question


def test_first_question() -> None:
    """
    前提をさかのぼっても同じ評価で測った問題のある問いが無ければ 1 つ目の問いとし, 問題
    が外れただけの問いの後では 2 つ目以降のままにすることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    stamp = "2026-12-01T09:00:00+09:00"
    evaluation = {
        "id": "e1",
        "name": "評価",
        "metric": {"name": "accuracy", "better": "higher"},
        "method": "human",
    }

    def firsts(*questions: Question) -> list[bool]:
        theme = Theme.model_validate(
            {
                "id": "t1",
                "goal": "目指すこと",
                "created_at": stamp,
                "updated_at": stamp,
                "evaluations": [evaluation, {**evaluation, "id": "e2"}],
                "questions": [item.model_dump() for item in questions],
            }
        )
        last = theme.questions[-1]
        found = previous_question(theme, last)
        sources.append(
            (nearest_evaluation(theme, last), found.id if found else None)
        )
        return [is_first(theme, item) for item in theme.questions]

    sources: list[tuple[Optional[str], Optional[str]]] = []
    # 問題の無い問いの根拠に, ほかの問題の結果を挙げていても同じ
    assert firsts(
        asked(1, None), asked(2, 1, evidence=PROBLEM), asked(3, 2)
    ) == [True, True, True]
    # 問題のある問いの後と, 間に問題の無い問いを挟んだ後
    assert firsts(
        asked(1, None),
        asked(2, 1, "e1", PROBLEM, PROBLEM),
        asked(3, 2),
        asked(4, 3),
    ) == [True, True, False, False]
    # 問題を外した問いの後 (評価と根拠が残る)
    assert firsts(asked(1, None, "e1", None, PROBLEM), asked(2, 1)) == [
        True,
        False,
    ]
    # モデルの無い答えのほうが近くても, モデルを作った問いから引き継ぐ
    assert firsts(
        asked(1, None, "e1", PROBLEM, PROBLEM),
        asked(2, 1, "e2", SECOND),
        asked(3, 2),
    ) == [True, True, False]
    assert sources == [(None, None), ("e1", "q2"), ("e1", "q1"), ("e1", "q1")]


def relearned(answers: Opening, problem: str) -> None:
    """
    答えを確定した後に学習し直して, 別の行を評価に使うモデルができたことにする関数

    Parameters
    ----------
    answers: Opening
        利用者
    problem: str
        問題の識別子

    Returns
    ----------
    None
    """
    answers.solved = problem
    answers.turns = {"r-2": 1}
    answers.bundles = {"result-2": "r-2"}
    answers.meter.hits["r-2"] = answers.meter.hits["b-1"]
    later = "2099-01-01T10:00:00+09:00"
    answers.results = [brief("good"), brief("good", created_at=later)]


def confirm_between(
    monkeypatch: pytest.MonkeyPatch, reached: threading.Event, work: Any
) -> threading.Event:
    """
    答えを書く直前に別の窓の操作を始め, 操作が決めた所まで進んでから書くようにする関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        答えを書く関数の差し替え
    reached: threading.Event
        別の窓の操作が, 決めた所まで進んだ合図
    work: Any
        別の窓の操作を始める関数

    Returns
    ----------
    confirmed: threading.Event
        答えを書き終えた合図
    """
    confirmed, real = threading.Event(), ThemeStore.answer

    def answer(self: ThemeStore, *sent: Any, **extra: Any) -> Any:
        monkeypatch.setattr(ThemeStore, "answer", real)
        work()
        assert reached.wait(20)
        written = real(self, *sent, **extra)
        confirmed.set()
        return written

    monkeypatch.setattr(ThemeStore, "answer", answer)

    return confirmed


def test_rows_confirmed_meanwhile(
    answers: Opening, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    行を取り分けている間に, 別の窓で同じテーマの別の問いの答えを確定しても, その評価に
    使う行を消さないことを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者
    monkeypatch: pytest.MonkeyPatch
        答えを書く関数の差し替え

    Returns
    ----------
    None
    """
    theme, problem = answers.grow()
    more = answers.reply(
        theme, 0, conclusion=None, next_question={**NEXT, "text": "別の問い"}
    )
    made = answers.make(more["theme"], more["next_question"], 201)
    other = made["questions"][-1]["problem"]["id"]
    answers.fill(other)
    sent = {"kind": "usable", "evaluation": answers.chosen(other)}
    answers.solved = problem
    split, cut = answers.split, threading.Event()
    assert split is not None
    running: list[Future[Any]] = []

    async def wait(bundle: str, body: dict[str, Any]) -> Any:
        found = await split(bundle, body)
        cut.set()
        assert await asyncio.to_thread(confirmed.wait, 20)
        return found

    with ThreadPoolExecutor(1) as pool:

        def measure() -> None:
            answers.solved, answers.split = other, wait
            path = f"/problems/{other}/measurement"
            running.append(pool.submit(answers.call, "POST", path, sent))

        confirmed = confirm_between(monkeypatch, cut, measure)
        done = answers.decided(problem, next_question=None)
        seen = running[0].result(20)
    assert seen["reason"] is None and seen["measurement"] is not None
    (evaluation,) = done["theme"]["evaluations"]
    assert Path(evaluation["data"]["source"]).exists()
    assert Path(evaluation["set_aside"]["rest"]["source"]).exists()


def test_renewed_meanwhile(
    answers: Opening, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    次の問題を作っている間に, 前の問いの答えを確定し直して評価に使う行が替わったら, 新
    しい行の入った問題を付けずに断り, 作り直せば除けることを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者
    monkeypatch: pytest.MonkeyPatch
        答えを書く関数の差し替え

    Returns
    ----------
    None
    """
    _, problem = answers.grow()
    done = answers.decided(problem, with_problem=False, next_question=NEXT)
    theme, following = done["theme"], done["next"]["question"]
    relearned(answers, problem)
    seen = answers.measured(problem, kind="describe")
    created, running = threading.Event(), []

    def pause() -> None:
        created.set()
        assert confirmed.wait(20)

    with ThreadPoolExecutor(1) as pool:

        def make() -> None:
            answers.during = pause
            sent = (theme, following, 409)
            running.append(pool.submit(answers.make, *sent))

        confirmed = confirm_between(monkeypatch, created, make)
        after = answers.answer(
            problem,
            question=FOLLOWING,
            conclusion={**CONCLUSION, "evidence": sent_evidence(seen)},
            measurement=seen["measurement"],
            next_question=None,
        )["theme"]
        assert running[0].result(20) == {"detail": CHANGED_THEME}
    answers.during = None
    assert list(answers.problems) == [PROBLEM, problem]
    assert answers.rows_of(after) != answers.rows_of(theme)

    made = answers.make(after, following, 201)
    held = answers.rows_of(made)
    learned = answers.data_of(made["questions"][-1]["problem"]["id"])
    assert held and not [row for row in learned if row in held]


@pytest.mark.parametrize("again", [False, True])
def test_deleted_while_cutting(answers: Opening, again: bool) -> None:
    """
    行を取り分けている間にテーマを消しても, データの写しが残らないことを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者
    again: bool
        答えを確定した後に学習し直して, 行を取り直しているか

    Returns
    ----------
    None
    """
    theme, problem = answers.grow()
    sent: dict[str, Any] = {"kind": "usable"}
    if again:
        theme = answers.decided(problem, next_question=None)["theme"]
        relearned(answers, problem)
        sent = {"kind": "describe"}
    else:
        sent["evaluation"] = answers.chosen(problem)
    split = answers.split
    assert split is not None
    path = f"/themes/{theme['id']}?revision={theme['revision']}"

    async def drop(bundle: str, body: dict[str, Any]) -> Any:
        await asyncio.to_thread(answers.call, "DELETE", path)
        return await split(bundle, body)

    answers.split = drop
    refused = answers.call(
        "POST", f"/problems/{problem}/measurement", sent, 404
    )
    assert refused == {"detail": MISSING_THEME}
    assert list(answers.directory.iterdir()) == []


@pytest.mark.parametrize("again", [False, True])
def test_edited_before_cutting(
    answers: Opening, monkeypatch: pytest.MonkeyPatch, again: bool
) -> None:
    """
    行を取り分ける番を待っている間に, 別の窓でテーマが直されていたら, 取り分けずに断る
    ことを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者
    monkeypatch: pytest.MonkeyPatch
        取り分ける前に読むものの差し替え
    again: bool
        答えを確定した後に学習し直して, 行を取り直すか

    Returns
    ----------
    None
    """
    theme, problem = answers.grow()
    sent: dict[str, Any] = {"kind": "usable"}
    if again:
        theme = answers.decided(problem, next_question=None)["theme"]
        relearned(answers, problem)
        sent = {"kind": "describe"}
    else:
        sent["evaluation"] = answers.chosen(problem)
    real, asked = theme_first.read_origin, len(answers.asked)
    body = {"goal": "別の目的", "revision": theme["revision"]}

    async def edit(*given: Any) -> Any:
        path = f"/themes/{theme['id']}"
        await asyncio.to_thread(answers.call, "PUT", path, body)
        return await real(*given)

    monkeypatch.setattr(theme_first, "read_origin", edit)
    refused = answers.call(
        "POST", f"/problems/{problem}/measurement", sent, 409
    )
    assert refused == {"detail": CHANGED_THEME}
    assert len(answers.asked) == asked


def test_cutting_waits(answers: Opening) -> None:
    """
    行を取り分けて記録するまでの間は, 同じテーマのほかの問いの問題を作り始めず, 記録す
    る前の行を消さないことを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    # 1 つ目の評価は, まだ行を取り分けていない. 次の問題を作るときに取り分ける
    theme, problem = answers.grow()
    split, answers.split = answers.split, None
    assert split is not None
    evidence = [{"kind": "result", "id": RESULT, "problem": problem}]
    done = answers.decided(
        problem,
        conclusion={**CONCLUSION, "evidence": evidence},
        next_question=NEXT,
        with_problem=False,
    )
    following = done["next"]["question"]
    more = answers.reply(
        done["theme"],
        0,
        conclusion=None,
        next_question={**NEXT, "text": "別の問い"},
    )
    theme = answers.make(more["theme"], more["next_question"], 201)
    other = theme["questions"][-1]["problem"]["id"]
    answers.fill(other)
    running: list[Future[Any]] = []
    with ThreadPoolExecutor(1) as pool:

        async def cut(bundle: str, body: dict[str, Any]) -> Any:
            answers.split = split
            found = await split(bundle, body)
            running.append(pool.submit(answers.make, theme, following, 201))
            # 待たなければ, この間に使われていない行として消される
            await asyncio.sleep(0.5)
            assert not running[0].done()
            assert Path(found["evaluation"]["path"]).exists()
            return found

        answers.split = cut
        seen = answers.tried(other)
        assert (seen["reason"], len(running)) == (None, 1)
        made = running[0].result(20)
    record = answers.directory / theme["id"] / held_name(FIRST_FILE, other)
    held = json.loads(record.read_text("utf-8"))["data"]["source"]
    assert Path(held).exists()
    assert made["evaluations"][0]["set_aside"] is not None


def test_detached_remake(answers: Opening) -> None:
    """
    モデルで答えた後に問題を外した問いでは, 評価に使う行を除いていない空の問題を作らな
    いことを確かめる関数

    Parameters
    ----------
    answers: Opening
        利用者

    Returns
    ----------
    None
    """
    _, problem = answers.grow()
    theme = answers.decided(problem, next_question=None)["theme"]
    question = theme["questions"][-1]
    keys = ("text", "kind", "evaluation", "premises")
    path = f"/themes/{theme['id']}/questions/{question['id']}"
    sent = {key: question[key] for key in keys}
    theme = answers.call("PUT", path, {**sent, "revision": theme["revision"]})
    assert theme["questions"][-1]["problem"] is None
    refused = answers.make(theme, question["id"], 409)
    assert refused == {"detail": NO_SOURCE}
    assert list(answers.problems) == [PROBLEM, problem]


class Moving(Trying):
    """問題の無い問いから始めて, 方策を学習する人"""

    def problem_stage(self) -> FastAPI:
        """
        空の問題も作れる, 問題の設定の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        return add_blank(self, super().problem_stage())

    def branch(self) -> tuple[dict[str, Any], str, str]:
        """
        問題の無い 1 つ目の問いから枝分かれした, 評価の決まっていない方策の問題を 2 つ作
        る関数

        Parameters
        ----------
        None

        Returns
        ----------
        branched: tuple[dict[str, Any], str, str]
            テーマと, 2 つの問題の識別子
        """
        start = {"goal": "転ばずに歩く", "question": ASKED}
        theme = self.call("POST", "/themes", start, 201)
        base = f"/themes/{theme['id']}/questions"
        first = theme["questions"][0]["id"]
        made: list[str] = []
        for text in ("今の報酬でよいか", "別の報酬ならよいか"):
            sent = {
                "revision": theme["revision"],
                "question": ASKED,
                "conclusion": None if made else FOUND,
                "next_question": {**FOLLOWING, "text": text},
            }
            done = self.call("POST", f"{base}/{first}/answer", sent, 201)
            theme = self.call(
                "POST",
                f"{base}/{done['next_question']}/problem",
                {"revision": done["theme"]["revision"]},
                201,
            )
            made.append(str(theme["questions"][-1]["problem"]["id"]))

        return theme, made[0], made[1]

    def decided(
        self, problem: str, status: int = 201, **sent: Any
    ) -> dict[str, Any]:
        """
        動かした方策を見て, 評価の決まっていない問いの答えを確定する関数

        Parameters
        ----------
        problem: str
            問題の識別子
        status: int = 201
            返るはずの状態の数
        **sent: Any
            問い方と線

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        seen = self.seen(problem, **sent)
        found = self.answer(
            problem,
            status,
            evaluation=self.draft(problem)["draft"]["evaluation"],
            question={**FOLLOWING, "line": sent["line"]},
            conclusion={
                "answer": seen["draft"]["answer"],
                "verdict": seen["verdicts"][0],
                "evidence": sent_evidence(seen),
                "limits": [],
            },
            next_question=None,
            measurement=seen["measurement"],
        )

        return found

    def told(self, problem: str, status: int = 201) -> dict[str, Any]:
        """
        環境で動かさないまま, 「どうなっているか」で答えを確定する関数

        確定した後に, 学習した環境がテーマのフォルダへ写される

        Parameters
        ----------
        problem: str
            問題の識別子
        status: int = 201
            返るはずの状態の数

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        seen = self.seen(problem, kind="usable")
        found = self.answer(
            problem,
            status,
            evaluation=self.draft(problem)["draft"]["evaluation"],
            question={**FOLLOWING, "kind": "describe"},
            conclusion={
                "answer": "転ばずに歩けている",
                "evidence": sent_evidence(seen),
                "limits": [],
            },
            next_question=None,
            measurement=seen["measurement"],
        )

        return found


@pytest.fixture
def moving(tmp_path: Path) -> Iterator[Moving]:
    """
    一時ディレクトリを保存場所にした, 方策を学習する人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    moving: Moving
        利用者
    """
    made = Moving(tmp_path / "studio" / "themes")
    with made.client:
        yield made


def test_policy_confirmed_meanwhile(
    moving: Moving, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    方策の環境を写している間に, 別の窓で同じテーマの別の問いの答えを確定しても, その評
    価に使う環境を消さないことを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    monkeypatch: pytest.MonkeyPatch
        答えを書く関数と, 環境を写す関数の差し替え

    Returns
    ----------
    None
    """
    _, problem, other = moving.branch()
    moving.learned = [(FIRST, problem), (LATER, other)]
    sent: dict[str, Any] = {"kind": "usable", "line": 0.5}
    moving.run(problem, simulator=True, **sent)
    copied = threading.Event()

    def copy(source: Path, place: Path) -> None:
        copy_environment(source, place)
        copied.set()
        assert confirmed.wait(20)

    running: list[Future[Any]] = []
    with ThreadPoolExecutor(1) as pool:

        def start() -> None:
            monkeypatch.setattr(theme_trials, "copy_environment", copy)
            body = {"simulator": True, **sent}
            running.append(pool.submit(moving.run, other, **body))

        confirmed = confirm_between(monkeypatch, copied, start)
        theme = moving.decided(problem, **sent)["theme"]
        running[0].result(20)
    (evaluation,) = theme["evaluations"]
    assert Path(evaluation["data"]["source"]).is_dir()
    assert moving.seen(other, **sent)["trials"]["state"] == "done"


def test_policy_copied_meanwhile(
    moving: Moving, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    答えを確定した後に環境を写している間は, 同じテーマの別の問いで方策を動かし始めず, 記
    録する前の写しを消さないことを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    monkeypatch: pytest.MonkeyPatch
        環境を写す関数の差し替え

    Returns
    ----------
    None
    """
    _, problem, other = moving.branch()
    moving.learned = [(FIRST, problem), (LATER, other)]
    sent: dict[str, Any] = {"kind": "usable", "line": 0.5}
    running: list[Future[Any]] = []
    with ThreadPoolExecutor(1) as pool:

        def copy(source: Path, place: Path) -> None:
            monkeypatch.setattr(
                theme_trials, "copy_environment", copy_environment
            )
            copy_environment(source, place)
            path = f"/problems/{other}/trials"
            body = {"simulator": True, **sent}
            running.append(pool.submit(moving.client.post, path, json=body))
            # 待たなければ, この間に使われていない写しとして消される
            with pytest.raises(TimeoutError):
                running[0].result(0.5)

        monkeypatch.setattr(theme_trials, "copy_environment", copy)
        theme = moving.told(problem)["theme"]
        # 待っている間にテーマが直されたので, 読み込み直しを頼まれることがある
        assert running[0].result(20).status_code in (201, 409)
    place = Path(theme["evaluations"][0]["data"]["source"])
    assert place.is_relative_to(moving.directory.resolve())
    listed = json.loads((place / COPY_LIST).read_text("utf-8"))["files"]
    assert listed
    assert all((place / COPY_DIR / item["path"]).exists() for item in listed)
    moving.run(other, simulator=True, **sent)
    assert moving.seen(other, **sent)["trials"]["state"] == "done"


def test_policy_deleted_after_answer(
    moving: Moving, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    答えを確定した後に環境を写している間にテーマを消したら, 写した環境を残さないことを確
    かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    monkeypatch: pytest.MonkeyPatch
        環境を写す関数の差し替え

    Returns
    ----------
    None
    """
    _, problem, _ = moving.branch()
    moving.learned = [(FIRST, problem)]

    def drop(source: Path, place: Path) -> None:
        (theme,) = moving.themes()
        path = f"/themes/{theme['id']}?revision={theme['revision']}"
        moving.call("DELETE", path)
        copy_environment(source, place)

    monkeypatch.setattr(theme_trials, "copy_environment", drop)
    moving.told(problem)
    assert moving.themes() == [] and moving.folders() == []


def test_policy_replaced(
    moving: Moving, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    答えを書く直前に, 別の窓で環境を変えて学習し直した方策を動かし始めたら, 消えた環境を
    評価にせずに断ることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    monkeypatch: pytest.MonkeyPatch
        答えを書く関数の差し替え

    Returns
    ----------
    None
    """
    _, problem, _ = moving.branch()
    moving.learned = [(FIRST, problem)]
    sent: dict[str, Any] = {"kind": "usable", "line": 0.5}
    moving.run(problem, simulator=True, **sent)
    started = threading.Event()
    with ThreadPoolExecutor(1) as pool:

        def start() -> None:
            moving.change("d" * 64)
            moving.finishes[LATER] = "2099-01-01T00:00:00+09:00"
            moving.learned.append((LATER, problem))
            body = {"simulator": True, **sent}
            again = pool.submit(moving.run, problem, **body)
            again.add_done_callback(lambda _: started.set())

        confirm_between(monkeypatch, started, start)
        refused = moving.decided(problem, 409, **sent)
    assert refused == {"detail": LOST_COPY}
    (theme,) = moving.themes()
    assert theme["evaluations"] == []


def test_policy_kept(moving: Moving) -> None:
    """
    環境を変えて学習し直したら, 使わなくなった環境だけを消し, 増やした回数は答えを確定
    した後も残ることを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者

    Returns
    ----------
    None
    """
    theme, problem, other = moving.branch()
    place = moving.directory / theme["id"]
    sent: dict[str, Any] = {"kind": "usable", "line": 0.9}

    def kept(name: str) -> Path:
        record = place / held_name(TRIAL_FILE, name)
        return Path(json.loads(record.read_text("utf-8"))["data"]["source"])

    moving.learned = [(FIRST, problem), (FIRST, other)]
    for name in (problem, other):
        moving.run(name, simulator=True, **sent)
    before, beside = kept(problem), kept(other)
    moving.change("d" * 64)
    moving.finishes[LATER] = "2099-01-01T00:00:00+09:00"
    moving.learned.append((LATER, problem))
    moving.losses[LATER] = 6
    moving.run(problem, simulator=True, **sent)
    after = kept(problem)
    assert after.is_dir() and beside.is_dir() and not before.exists()
    # 名前を変えてから消すので, 変えた名前でも残らない
    assert list(place.rglob(".removing-*")) == []

    assert moving.seen(problem, **sent)["trials"]["more"] == 400
    moving.run(problem, more=True, **sent)
    seen = moving.seen(problem, **sent)
    theme = moving.decided(problem, **sent)["theme"]
    asked = [item["episodes"] for item in theme["questions"]]
    assert asked == [None, 400, None]
    again = moving.seen(problem, **sent)
    assert again["trials"]["episodes"] == 400
    assert again["measurement"] == seen["measurement"]


def test_policy_theme_changed(
    moving: Moving, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    方策を動かし始める番を待つ間にテーマが直されていれば断り, 環境を写している間にテー
    マが消されていれば, 写した環境を残さないことを確かめる関数

    Parameters
    ----------
    moving: Moving
        利用者
    monkeypatch: pytest.MonkeyPatch
        動かし始める関数と, 環境を写す関数の差し替え

    Returns
    ----------
    None
    """
    theme, problem, _ = moving.branch()
    moving.learned = [(FIRST, problem)]
    sent = {"kind": "usable", "line": 0.5, "simulator": True}
    path = f"/themes/{theme['id']}"
    body = {"goal": "別の目的", "revision": theme["revision"]}
    real = FirstTrials.start

    async def edit(self: FirstTrials, *given: Any) -> None:
        await asyncio.to_thread(moving.call, "PUT", path, body)
        await real(self, *given)

    with monkeypatch.context() as patch:
        patch.setattr(FirstTrials, "start", edit)
        refused = moving.run(problem, 409, **sent)
    assert refused == {"detail": CHANGED_THEME} and moving.started == []

    (theme,) = moving.themes()

    def drop(source: Path, place: Path) -> None:
        moving.call("DELETE", f"{path}?revision={theme['revision']}")
        copy_environment(source, place)

    monkeypatch.setattr(theme_trials, "copy_environment", drop)
    refused = moving.run(problem, 404, **sent)
    assert refused == {"detail": MISSING_THEME}
    assert moving.folders() == [] and moving.started == []


def test_open_policy(tmp_path: Path) -> None:
    """
    問題の無い問いの後で作った方策の問題でも, 確かめた環境を今のテーマのフォルダに残
    して動かし, 答えを確定すると評価になることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    answers = Moving(tmp_path / "studio" / "themes")
    with answers.client:
        start = {"goal": "転ばずに歩く", "question": ASKED}
        theme = answers.call("POST", "/themes", start, 201)
        base = f"/themes/{theme['id']}/questions"
        body = {
            "revision": theme["revision"],
            "question": ASKED,
            "conclusion": FOUND,
            "next_question": FOLLOWING,
        }
        first = theme["questions"][0]["id"]
        done = answers.call("POST", f"{base}/{first}/answer", body, 201)
        path = f"{base}/{done['next_question']}/problem"
        seen = {"revision": done["theme"]["revision"]}
        theme = answers.call("POST", path, seen, 201)
        problem = theme["questions"][-1]["problem"]["id"]
        answers.learned = [(FIRST, problem)]

        drafted = answers.draft(problem)
        assert (drafted["trial"], drafted["compares"]) == (True, False)
        sent: dict[str, Any] = {"kind": "usable", "line": 0.5}
        refused = answers.run(problem, 400, **sent)
        assert refused == {"detail": CONFIRM_FIRST}
        answers.run(problem, simulator=True, **sent)
        place = answers.directory / theme["id"]
        assert answers.folders() == [place]
        record = place / held_name(TRIAL_FILE, problem)
        copy = Path(json.loads(record.read_text("utf-8"))["data"]["source"])
        assert copy.is_relative_to(place.resolve())

        found = answers.seen(problem, **sent)
        assert found["measurement"] is not None
        done = answers.answer(
            problem,
            evaluation=drafted["draft"]["evaluation"],
            question={**FOLLOWING, "line": 0.5},
            conclusion={
                "answer": found["draft"]["answer"],
                "verdict": found["verdicts"][0],
                "evidence": sent_evidence(found),
                "limits": [],
            },
            next_question=None,
            measurement=found["measurement"],
        )
        (evaluation,) = done["theme"]["evaluations"]
        assert Path(evaluation["data"]["source"]) == copy
        assert evaluation["simulated_at"] is not None
        assert done["theme"]["questions"][-1]["evaluation"] == evaluation["id"]
        assert not record.exists() and copy.exists()
        # 確定した後も, 環境を確かめ直さずに同じ結果を読める
        again = answers.seen(problem, **sent)
        assert again["measurement"] == found["measurement"]


def test_shell_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    本物の段階で, 問題が 1 つも無い所からテーマを始めて空の問題を作り, その問題の画
    面, 答えを決める画面, スマホ用の API が, 評価が無くても読めることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え

    Returns
    ----------
    None
    """
    client = TestClient(build_app(tmp_path, monkeypatch))

    def call(
        method: str, path: str, body: Any = None, token: str = TOKEN
    ) -> Any:
        response = client.request(
            method,
            f"/api{path}",
            json=body,
            headers={"x-studio-token": token},
        )
        assert response.status_code in (200, 201), response.text
        return response.json()

    assert call("GET", "/studio/problems")["items"] == []
    start = {"goal": "小さいモデルで済ませる", "question": ASKED}
    theme = call("POST", "/studio/themes", start)
    path = f"/studio/themes/{theme['id']}/questions"
    done = call(
        "POST",
        f"{path}/{theme['questions'][0]['id']}/answer",
        {
            "revision": theme["revision"],
            "question": ASKED,
            "conclusion": FOUND,
            # 問題の名前は 1 行で, 長ければ切る
            "next_question": {"text": "8 層だけで\n" * 60, "kind": "describe"},
        },
    )
    theme = call(
        "POST",
        f"{path}/{done['next_question']}/problem",
        {"revision": done["theme"]["revision"]},
    )
    made = theme["questions"][-1]["problem"]
    assert made["name"].startswith("8 層だけで 8 層だけで ")
    assert theme["questions"][-1]["evaluation"] is None

    problem = f"/studio/problems/{made['id']}"
    assert call("GET", problem)["theme"]["id"] == theme["id"]
    seen = call("GET", f"{problem}/answer")
    assert (seen["theme"]["id"], seen["compares"]) == (theme["id"], False)
    assert seen["draft"]["evaluation"]["name"]
    (item,) = call("GET", "/studio/problems")["items"]
    assert item["theme"]["question"] == done["next_question"]
    assert call("GET", "/studio/themes")["items"] == [theme]
    listed = call("GET", "/mobile/v1/problems", token=MOBILE_TOKEN)
    assert made["id"] in json.dumps(listed)
    for name in ("training", "results", "photo-bundles"):
        path = f"/mobile/v1/problems/{made['id']}/{name}"
        call("GET", path, token=MOBILE_TOKEN)
