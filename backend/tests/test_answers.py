import asyncio
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from test_mobile import TOKEN, build_app
from test_studio import RED

from ml_studio import theme_store
from ml_studio.answer_api import (
    BROKEN_PROBLEM,
    LEFT_BEHIND,
    MISSING_PROBLEM,
    NO_SOURCE,
    NOT_MADE,
)
from ml_studio.studio import create_studio_api
from ml_studio.theme_drafts import (
    NO_RESULT,
    answer_draft,
    evaluation_draft,
    goal_draft,
    limit_drafts,
    question_draft,
    read_settings,
    undecided_of,
    verdict_draft,
)
from ml_studio.theme_problems import MAX_PROBLEM_NAME
from ml_studio.theme_records import MAX_TEXT_CHARS
from ml_studio.theme_store import (
    CHANGED_THEME,
    MISSING_QUESTION,
    NO_ANSWER,
    NO_EVALUATION,
    NO_GOAL,
    NOTHING_SENT,
    TAKEN_QUESTION,
    UNSAVED,
)

# 最初の問題と, その推論の結果と元の実験
PROBLEM = "0123456789ab"
RESULT = "result-1"
JOB = "abc123def456"

# 最初の問題の設定の答えと, 受け渡しの値
ANSWERS = {
    "issue.pain": "解約が増えている。\n理由は分からない。",
    "issue.kpi.name": "月の解約の件数",
    "issue.kpi.unit": "件 / 月",
    "issue.kpi.target": 1340,
    "issue.kpi.better": "lower",
    "action.what": "引き止めの連絡をする会員",
}
HANDOFF = {
    "data": {
        "split": "random",
        "source": {"source": "/data/churn.csv", "loader": "csv"},
    },
    "training": {"metric": "roc_auc", "mode": "max"},
}

# 推論の結果の結論
BRIEF = {
    "level": "good",
    "verdict": "reliable",
    "decided": "比べる相手より良い。",
    "reason": "120 件で測った。差は 0.1。値は揺れる。",
    "next": "使い始める",
    "points": ["今のやり方とは比べていません。続きの説明。", "別の話。"],
}

# 送る問いと答えと次の問い
QUESTION = {"text": "作ったモデルを使ってよいか", "kind": "usable"}
CONCLUSION = {
    "answer": "差がまだはっきりしない。",
    "verdict": "unclear",
    "evidence": [
        {"kind": "result", "id": RESULT, "problem": PROBLEM, "text": "結果"}
    ],
    "limits": ["12 行だけで測った"],
}
NEXT = {"text": "問い合わせの回数を足すと良くなるか", "kind": "usable"}


class Answers:
    """答えを確定する画面の利用者と, 段階の代わり"""

    def __init__(self, directory: Path):
        # 今ある問題 (識別子から名前と, 書かれた問いと評価), 失敗させる操作
        # (list, view, make, write, delete, results), 問題を作る間に
        # 割り込む操作, 段階が受けた書き込みの並び
        self.problems: dict[str, dict[str, Any]] = {
            PROBLEM: {"name": "解約の引き止め", "theme": None}
        }
        self.settings = {
            "questions": [
                {"id": key, "value": value} for key, value in ANSWERS.items()
            ],
            "handoff": HANDOFF,
            "parts": [],
        }
        self.briefs: list[dict[str, Any]] = [BRIEF]
        self.fail: set[str] = set()
        self.during: Optional[Callable[[], Any]] = None
        self.written: list[tuple[str, str]] = []
        self.directory = directory
        apis = {
            "problem": self.problem_stage(),
            "data": FastAPI(),
            "model": FastAPI(),
            "train": self.train_stage(),
            "infer": self.infer_stage(),
        }
        # 進みは, どの段階も答えられないことにする (答えの確定では読まない)
        for stage in apis.values():
            stage.add_api_route("/progress", lambda: None)
        self.client = TestClient(create_studio_api(apis, themes_dir=directory))

    def guard(self, name: str) -> None:
        """
        失敗させる操作なら 500 を返す関数

        Parameters
        ----------
        name: str
            操作の名前

        Returns
        ----------
        None

        Raises
        ----------
        HTTPException
            失敗させる操作の場合
        """
        if name in self.fail:
            raise HTTPException(500, "答えない段階")

    def owned(self, problem: str) -> dict[str, Any]:
        """
        今ある問題を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        found: dict[str, Any]
            問題

        Raises
        ----------
        HTTPException
            無い問題は 404
        """
        if problem not in self.problems:
            raise HTTPException(404, "無い問題")

        return self.problems[problem]

    def problem_stage(self) -> FastAPI:
        """
        問題の設定の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = FastAPI()

        @stage.get("/problems")
        def problems() -> list[dict[str, Any]]:
            self.guard("list")
            return [
                {"id": key, "name": item["name"], "broken": None}
                for key, item in self.problems.items()
            ]

        @stage.get("/problems/{problem}")
        def view(problem: str) -> dict[str, Any]:
            self.guard("view")
            return {"name": self.owned(problem)["name"], **self.settings}

        @stage.post("/problems/{problem}/next", status_code=201)
        async def make(problem: str, body: dict[str, Any]) -> dict[str, Any]:
            self.guard("make")
            self.owned(problem)
            # 同時に作る操作が重なるための待ち
            await asyncio.sleep(0.02)
            made = f"{len(self.written):012x}"
            self.problems[made] = {
                "name": body["name"],
                "theme": None,
                "source": problem,
            }
            self.written.append(("make", made))
            if self.during is not None:
                self.during()
            return {"id": made}

        @stage.put("/problems/{problem}/theme")
        def write(problem: str, body: dict[str, Any]) -> dict[str, Any]:
            self.guard("write")
            self.owned(problem)["theme"] = body["theme"]
            self.written.append(("write", problem))
            return body

        @stage.delete("/problems/{problem}")
        def delete(problem: str) -> dict[str, Any]:
            self.guard("delete")
            self.owned(problem)
            del self.problems[problem]
            return {}

        return stage

    def infer_stage(self) -> FastAPI:
        """
        推論の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = FastAPI()

        @stage.get("/bundles")
        def bundles() -> list[dict[str, Any]]:
            self.guard("results")
            return [{"id": "b-1", "name": "解約の予測", "problem_id": PROBLEM}]

        @stage.get("/results")
        def results(bundle: str) -> list[dict[str, Any]]:
            return [
                {
                    "id": f"result-{index}",
                    "bundle_id": bundle,
                    "created_at": f"2026-11-0{index}T10:00:00+09:00",
                    "brief": brief,
                    "job": JOB,
                }
                for index, brief in enumerate(self.briefs, start=1)
            ]

        @stage.get("/results/{result}")
        def result(result: str) -> dict[str, Any]:
            self.guard("result")
            return {
                "brief": self.briefs[-1],
                "decision": {"notes": ["件数が少ない。", "件数が少ない。"]},
                "table": {"notes": None},
            }

        return stage

    def train_stage(self) -> FastAPI:
        """
        学習・評価の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = FastAPI()

        @stage.get("/jobs/{job}")
        def job(job: str) -> dict[str, Any]:
            self.guard("job")
            return {
                "id": job,
                "project_id": "p-1",
                "run_id": "model/2026-11-01/09-00-00",
                "run": {"name": "決定木"},
                "created_at": "2026-11-01T09:00:00+09:00",
            }

        return stage

    def call(
        self, method: str, path: str, body: Any = None, status: int = 200
    ) -> Any:
        """
        API を呼び, 状態の数を確かめて JSON を返す関数

        Parameters
        ----------
        method: str
            メソッド
        path: str
            /api/studio の後のパス
        body: Any = None
            送る JSON
        status: int = 200
            返るはずの状態の数

        Returns
        ----------
        found: Any
            応答の JSON
        """
        response = self.client.request(method, path, json=body)
        assert response.status_code == status, response.text
        found = response.json()

        return found

    def draft(self, problem: str = PROBLEM) -> dict[str, Any]:
        """
        答えを確定する画面の下書きを読む関数

        Parameters
        ----------
        problem: str = PROBLEM
            問題の識別子

        Returns
        ----------
        body: dict[str, Any]
            GET /problems/{problem}/answer の応答
        """
        body = self.call("GET", f"/problems/{problem}/answer")

        return dict(body)

    def body(self, problem: str = PROBLEM, **extra: Any) -> dict[str, Any]:
        """
        下書きを見た人が送る, 答えと次の問いを作る関数

        Parameters
        ----------
        problem: str = PROBLEM
            問題の識別子
        **extra: Any
            上書きする項目

        Returns
        ----------
        body: dict[str, Any]
            送る内容 (テーマがあれば見ていたバージョン, 無ければ目指すことと
            評価を入れる)
        """
        seen = self.draft(problem)
        theme = seen["theme"]
        start = {
            "goal": seen["draft"]["goal"],
            "evaluation": seen["draft"]["evaluation"],
        }
        body = {
            **({"revision": theme["revision"]} if theme else start),
            "question": QUESTION,
            "conclusion": CONCLUSION,
            "next_question": NEXT,
            **extra,
        }

        return body

    def answer(
        self, problem: str = PROBLEM, status: int = 201, **extra: Any
    ) -> dict[str, Any]:
        """
        下書きを見てから, 答えを確定する関数

        Parameters
        ----------
        problem: str = PROBLEM
            問題の識別子
        status: int = 201
            返るはずの状態の数
        **extra: Any
            body で上書きする項目

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        found = self.call(
            "POST",
            f"/problems/{problem}/answer",
            self.body(problem, **extra),
            status,
        )

        return dict(found)

    def themes(self) -> list[dict[str, Any]]:
        """
        今あるテーマを読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        items: list[dict[str, Any]]
            テーマの並び
        """
        items = self.call("GET", "/themes")["items"]

        return list(items)


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Answers]:
    """
    一時ディレクトリを保存場所にした, 答えを確定する画面の利用者を作る関数

    本物のサーバと同じく, 全ての要求を 1 つのイベントループで受ける

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Answers
        利用者
    """
    answers = Answers(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_draft(answers: Answers) -> None:
    """
    初めて開いた画面に, 問題の設定と推論の結果から作った下書きが入り, 読む
    だけでは何も保存しないことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    body = answers.draft()
    assert body["problem"] == {"id": PROBLEM, "name": "解約の引き止め"}
    assert body["theme"] is None and body["question"] is None
    assert body["undecided"] is None
    draft = body["draft"]
    assert draft["goal"] == "月の解約の件数を 1,340 件 / 月まで下げる"
    assert draft["question"] == {
        "text": (
            "引き止めの連絡をする会員を決めるのに、作ったモデルを使ってよいか"
        ),
        "kind": "usable",
    }
    assert draft["evaluation"]["metric"] == {
        "name": "roc_auc",
        "better": "higher",
    }
    assert draft["evaluation"]["method"] == "fixed"
    assert draft["evaluation"]["data"]["source"] == "/data/churn.csv"
    assert draft["answer"] == (
        "比べる相手より良い。120 件で測った。差は 0.1。"
    )
    assert draft["verdict"] == "good"
    assert draft["limits"] == [
        "今のやり方とは比べていません。",
        "件数が少ない。",
    ]
    result, experiment = draft["evidence"]
    assert result == {
        "kind": "result",
        "id": RESULT,
        "problem": PROBLEM,
        "text": f"解約の予測、2026-11-01 10:00: {BRIEF['reason']}",
        "name": "解約の予測",
        "created_at": "2026-11-01T10:00:00+09:00",
        "path": f"/results/{RESULT}",
    }
    assert experiment["kind"] == "experiment" and experiment["id"] == JOB
    assert experiment["name"] == "決定木"
    assert experiment["path"] == (
        "/projects/p-1/runs/model/2026-11-01/09-00-00"
    )
    assert answers.written == [] and not answers.directory.exists()


def test_first_answer(answers: Answers) -> None:
    """
    初めての確定で, テーマと評価と 2 つの問いができ, 次の問いの問題が前の
    問題から作られ, 両方の問題に同じ評価が書かれることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    done = answers.answer()
    assert done["failure"] is None
    theme = done["theme"]
    assert theme["goal"] == "月の解約の件数を 1,340 件 / 月まで下げる"
    first, second = theme["questions"]
    assert done["question"] == first["id"]
    assert first["text"] == QUESTION["text"]
    assert first["problem"]["id"] == PROBLEM
    (past,) = first["conclusions"]
    assert past["answer"] == CONCLUSION["answer"]
    assert past["limits"] == CONCLUSION["limits"]
    assert past["evidence"][0]["problem"]["id"] == PROBLEM

    # 次の問いは, 確定した答えを前提にし, 評価を引き継ぐ
    made = done["next"]["problem"]
    assert done["next"] == {"question": second["id"], "problem": made}
    assert second["problem"] == {
        "id": made,
        "name": NEXT["text"],
        "missing": False,
    }
    assert second["premises"] == [{"question": first["id"], "conclusion": 1}]
    assert second["evaluation"] == first["evaluation"]
    assert answers.problems[made]["source"] == PROBLEM

    # どちらの問題にも, 問いと評価だけを書く (答えやほかの問いは書かない)
    for problem, question in ((PROBLEM, first), (made, second)):
        content = answers.problems[problem]["theme"]
        assert content["id"] == theme["id"]
        assert content["question"]["id"] == question["id"]
        assert content["question"]["text"] == question["text"]
        assert "conclusions" not in content["question"]
        assert content["evaluation"]["id"] == first["evaluation"]
    assert [item["id"] for item in answers.themes()] == [theme["id"]]


def test_second_answer(answers: Answers) -> None:
    """
    次の問いの問題でも同じように確定でき, 同じテーマに 3 つ目の問いが付き,
    ホームの一覧に何番目の問いかと次の問いが出ることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    first = answers.answer()
    second = first["next"]["problem"]
    seen = answers.draft(second)
    assert seen["question"] == first["next"]["question"]
    assert seen["theme"]["revision"] == first["theme"]["revision"]

    # 推論の結果が無いので, 数えて分かる問いとして答える
    asked = {"text": NEXT["text"], "kind": "describe"}
    conclusion = {"answer": "良くならない"}
    third = {"text": "ほかに何が足りないか", "kind": "describe"}
    done = answers.answer(
        second, question=asked, conclusion=conclusion, next_question=third
    )
    assert len(answers.themes()) == 1
    texts = [item["text"] for item in done["theme"]["questions"]]
    assert texts == [QUESTION["text"], NEXT["text"], third["text"]]
    last = done["next"]["problem"]
    assert answers.problems[last]["source"] == second

    items = answers.call("GET", "/problems")["items"]
    links = {item["id"]: item["theme"] for item in items}
    assert links[PROBLEM] == {
        "id": done["theme"]["id"],
        "goal": done["theme"]["goal"],
        "question": first["question"],
        "order": 1,
        "answered": True,
        "review": False,
        "next": {
            "question": first["next"]["question"],
            "text": NEXT["text"],
            "problem": second,
        },
    }
    assert links[second]["order"] == 2
    assert links[second]["next"]["problem"] == last
    assert links[last]["answered"] is False and links[last]["next"] is None
    page = answers.call("GET", f"/problems/{second}")
    assert page["theme"] == links[second]


def test_answer_only(answers: Answers) -> None:
    """
    次の問いを書かずに答えだけを確定でき, その後で答えを変えずに次の問いだけ
    を足せることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    done = answers.answer(next_question=None)
    assert done["next"] is None and done["failure"] is None
    assert len(done["theme"]["questions"]) == 1
    assert list(answers.problems) == [PROBLEM]

    after = answers.answer(conclusion=None)
    first, second = after["theme"]["questions"]
    assert first["conclusions"] == done["theme"]["questions"][0]["conclusions"]
    assert second["premises"] == [{"question": first["id"], "conclusion": 1}]
    assert after["next"]["problem"] in answers.problems


@pytest.mark.parametrize(
    ("extra", "detail"),
    [
        ({"conclusion": None}, NO_ANSWER),
        ({"conclusion": None, "next_question": None}, NOTHING_SENT),
        ({"goal": None}, NO_GOAL),
        ({"evaluation": None}, NO_EVALUATION),
        (
            {"question": {"text": " ", "kind": "usable"}},
            "この問いの文を入れてください。",
        ),
        (
            {"next_question": {"text": "", "kind": "usable"}},
            "次の問いの文を入れてください。",
        ),
        (
            {"next_question": {"text": "どれか", "kind": "choose"}},
            "「どれにするか」の問いには、比べるものを入れてください。",
        ),
        (
            {"conclusion": {**CONCLUSION, "answer": ""}},
            "答えを入れてください。",
        ),
    ],
)
def test_refused(answers: Answers, extra: dict[str, Any], detail: str) -> None:
    """
    足りない内容を断る文を返し, テーマも問題も作らないことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    extra: dict[str, Any]
        送る内容の上書き
    detail: str
        返るはずの文

    Returns
    ----------
    None
    """
    sent = answers.body(**extra)
    response = answers.client.post(f"/problems/{PROBLEM}/answer", json=sent)
    assert response.status_code in (400, 422)
    assert response.json() == {"detail": detail}
    assert answers.themes() == [] and answers.written == []


def test_missing_problem(answers: Answers) -> None:
    """
    一覧に無い問題は 404 で断り, 問題の設定の段階が読めない問題は直し方を
    伝えることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    sent = answers.body()
    for method, body in (("GET", None), ("POST", sent)):
        for problem in ("ffffffffffff", "bad.id"):
            path = f"/problems/{problem}/answer"
            refused = answers.call(method, path, body, 404)
            assert refused == {"detail": MISSING_PROBLEM}
    answers.fail = {"view"}
    refused = answers.call("GET", f"/problems/{PROBLEM}/answer", None, 409)
    assert refused == {"detail": BROKEN_PROBLEM}
    answers.fail = {"list"}
    path = f"/problems/{PROBLEM}/answer"
    assert "応答しません" in answers.call("GET", path, None, 502)["detail"]
    answers.call("POST", path, sent, 502)
    answers.fail = set()
    assert answers.themes() == []


def test_draft_without_details(answers: Answers) -> None:
    """
    推論の結果の中身と元の実験を読めなくても, 分かることだけで下書きを作る
    ことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.fail = {"result", "job"}
    draft = answers.draft()["draft"]
    assert draft["limits"] == []
    assert [item["name"] for item in draft["evidence"]] == ["解約の予測", JOB]
    assert draft["evidence"][1]["path"] == f"/jobs/{JOB}"


def test_make_fails(answers: Answers) -> None:
    """
    次の問いの問題を作れなくても, 答えと次の問いが残り, テーマから作り直せる
    ことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.fail = {"make"}
    done = answers.answer()
    assert done["failure"] == NOT_MADE
    assert done["next"]["problem"] is None
    assert list(answers.problems) == [PROBLEM]
    (theme,) = answers.themes()
    first, second = theme["questions"]
    assert first["conclusions"][0]["answer"] == CONCLUSION["answer"]
    assert second["text"] == NEXT["text"] and second["problem"] is None

    # 作れるようになるまでは理由を返し, 作れたら問いに付く
    path = f"/themes/{theme['id']}/questions/{second['id']}/problem"
    sent = {"revision": theme["revision"]}
    assert answers.call("POST", path, sent, 502) == {"detail": NOT_MADE}
    answers.fail = set()
    fixed = answers.call("POST", path, sent, 201)
    made = fixed["questions"][1]["problem"]["id"]
    assert answers.problems[made]["name"] == NEXT["text"]
    assert answers.problems[made]["theme"]["question"]["id"] == second["id"]

    # もう問題のある問いには作らない. 古いテーマを見ている人にも作らない
    refused = answers.call("POST", path, sent, 409)
    assert refused == {"detail": CHANGED_THEME}
    sent = {"revision": fixed["revision"]}
    refused = answers.call("POST", path, sent, 409)
    assert refused == {"detail": TAKEN_QUESTION}
    assert list(answers.problems) == [PROBLEM, made]


def test_attach_fails(answers: Answers) -> None:
    """
    問題を作っている間に問いが消えたら, 作った問題を消し, 答えは残る
    ことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.answer(next_question=None)

    def forget() -> None:
        # 問題を作っている間に, 別の窓で次の問いを消した場合
        store = theme_store.ThemeStore(answers.directory)
        (stored,) = store.list_all()
        assert stored.theme is not None
        store.delete_question(
            stored.id, stored.theme.questions[-1].id, stored.revision
        )

    answers.during = forget
    done = answers.answer(conclusion=None)
    assert done["failure"] == MISSING_QUESTION and done["next"] is None
    assert len(done["theme"]["questions"]) == 1
    assert list(answers.problems) == [PROBLEM]
    (theme,) = answers.themes()
    assert len(theme["questions"]) == 1
    assert len(theme["questions"][0]["conclusions"]) == 1


@pytest.mark.parametrize("fail", [set(), {"delete"}])
def test_attach_unsaved(
    answers: Answers, monkeypatch: pytest.MonkeyPatch, fail: set[str]
) -> None:
    """
    作った問題を問いに付けて書けなければ問題を消し, 消すこともできなければ
    ホームで消すように伝えることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    monkeypatch: pytest.MonkeyPatch
        書き込みの差し替え
    fail: set[str]
        失敗させる段階の操作

    Returns
    ----------
    None
    """

    def full(*values: Any) -> None:
        raise OSError("空きが無い")

    def fill() -> None:
        # 問題を作ったところで, ディスクの空きが無くなった場合
        monkeypatch.setattr(theme_store.os, "fsync", full)

    answers.fail, answers.during = fail, fill
    done = answers.answer()
    monkeypatch.undo()
    left = LEFT_BEHIND.format(NEXT["text"])
    assert done["failure"] == (left if fail else UNSAVED)
    assert done["next"]["problem"] is None
    assert len(answers.problems) == (2 if fail else 1)
    (theme,) = answers.themes()
    assert theme["questions"][0]["conclusions"][0]["answer"]
    assert theme["questions"][1]["problem"] is None


def test_unsaved(answers: Answers, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    答えを書けなければ, 次の問いの問題を作らず, 何も残さないことを確かめる
    関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    monkeypatch: pytest.MonkeyPatch
        書き込みの差し替え

    Returns
    ----------
    None
    """

    def full(*values: Any) -> None:
        raise OSError("空きが無い")

    sent = answers.body()
    monkeypatch.setattr(theme_store.os, "fsync", full)
    refused = answers.call("POST", f"/problems/{PROBLEM}/answer", sent, 500)
    assert refused == {"detail": UNSAVED}
    monkeypatch.undo()
    assert answers.themes() == []
    assert answers.written == [] and list(answers.problems) == [PROBLEM]


def test_write_later(answers: Answers) -> None:
    """
    問題に問いと評価を書けなくても操作は終わり, 次にテーマを開いたときに
    そろうことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.fail = {"write"}
    done = answers.answer()
    made = done["next"]["problem"]
    assert done["failure"] is None
    assert answers.problems[made]["theme"] is None
    answers.fail = set()
    answers.call("GET", f"/themes/{done['theme']['id']}")
    for problem in (PROBLEM, made):
        assert answers.problems[problem]["theme"]["id"] == done["theme"]["id"]


def test_changed(answers: Answers) -> None:
    """
    見ていた後にテーマが作られたか直されていれば 409 を返し, 答えも問題も
    増やさないことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    # 2 つの窓で同じ下書きを開き, 片方で確定した場合
    path = f"/problems/{PROBLEM}/answer"
    sent = answers.body()
    done = answers.call("POST", path, sent, 201)
    assert answers.call("POST", path, sent, 409) == {"detail": CHANGED_THEME}

    # 確定の後に評価が直された場合. 中身を断る前に, 変わったことを伝える
    old = answers.body(question={"text": "どれか", "kind": "usable"})
    theme = done["theme"]
    evaluation = {k: v for k, v in theme["evaluations"][0].items()}
    changed = {**evaluation, "name": "別の名前"}
    changed.pop("id")
    answers.call(
        "PUT",
        f"/themes/{theme['id']}/evaluations/{evaluation['id']}",
        {**changed, "revision": theme["revision"]},
    )
    old["conclusion"] = {**CONCLUSION, "verdict": "good"}
    assert answers.call("POST", path, old, 409) == {"detail": CHANGED_THEME}
    (now,) = answers.themes()
    assert len(now["questions"]) == 2 and len(answers.problems) == 2

    # 見ていたテーマが消えた場合
    seen = answers.body()
    answers.call("DELETE", f"/themes/{theme['id']}?revision={now['revision']}")
    assert answers.call("POST", path, seen, 409) == {"detail": CHANGED_THEME}
    assert answers.themes() == []


@pytest.mark.parametrize(
    ("briefs", "extra", "status"),
    [
        ([], {}, 400),
        ([{**BRIEF, "level": "unknown"}], {}, 400),
        ([{**BRIEF, "level": None}], {}, 400),
        ([BRIEF, {**BRIEF, "level": "unknown"}], {}, 400),
        ([{**BRIEF, "level": "unknown"}, BRIEF], {}, 201),
        ([], {"kind": "choose", "compare": ["今のやり方"]}, 400),
        ([], {"kind": "describe"}, 201),
        ([], {"method": "human"}, 201),
        ([], {"method": "environment"}, 201),
        ([], {"method": "moving"}, 400),
    ],
)
def test_undecided(
    answers: Answers,
    briefs: list[dict[str, Any]],
    extra: dict[str, Any],
    status: int,
) -> None:
    """
    最も新しい推論の結果から言い切れない間は確定できず, 結果の判定で決まら
    ない問いと評価では確定できることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    briefs: list[dict[str, Any]]
        推論の結果の結論 (古い順)
    extra: dict[str, Any]
        問い方, 比べるもの, 測り方
    status: int
        返るはずの状態の数

    Returns
    ----------
    None
    """
    answers.briefs = briefs
    seen = answers.draft()
    kind = extra.get("kind", "usable")
    evaluation = {
        **seen["draft"]["evaluation"],
        "method": extra.get("method", "fixed"),
    }
    body = answers.answer(
        status=status,
        evaluation=evaluation,
        question={
            "text": "問い",
            "kind": kind,
            "compare": extra.get("compare", []),
        },
        conclusion={
            "answer": "答え",
            "verdict": "unclear" if kind == "usable" else None,
        },
    )
    last = briefs[-1]["level"] if briefs else None
    assert (seen["undecided"] is None) is (last == "good")
    if status == 400:
        # 何が足りないかと, 次にすることを 1 つの文で返す
        assert seen["undecided"]["reason"] in body["detail"]
        assert seen["undecided"]["next"] in body["detail"]
        assert answers.themes() == [] and answers.written == []


def test_double_click(answers: Answers) -> None:
    """
    同じ内容を同時に送っても, 答えと次の問いの問題が 1 つずつしかできない
    ことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    sent = answers.body()

    def send(_: int) -> int:
        response = answers.client.post(
            f"/problems/{PROBLEM}/answer", json=sent
        )
        return response.status_code

    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(send, range(4)))
    assert codes == [201, 409, 409, 409]
    (theme,) = answers.themes()
    assert len(theme["questions"]) == 2 and len(answers.problems) == 2


def test_make_twice(answers: Answers) -> None:
    """
    1 つの問いの問題を同時に作ろうとしても, 1 つだけできることを確かめる
    関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.fail = {"make"}
    done = answers.answer()
    answers.fail = set()
    theme = done["theme"]
    path = f"/themes/{theme['id']}/questions/{done['next']['question']}"

    def send(_: int) -> int:
        response = answers.client.post(
            f"{path}/problem", json={"revision": theme["revision"]}
        )
        return response.status_code

    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(send, range(4)))
    assert codes == [201, 409, 409, 409]
    assert len(answers.problems) == 2


def test_make_again(answers: Answers) -> None:
    """
    次の問いの問題を消した後に作り直せ, 前の問題も消えていれば引き継ぐ元が
    無いと伝えることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    done = answers.answer()
    del answers.problems[done["next"]["problem"]]
    theme = answers.call("GET", f"/themes/{done['theme']['id']}")
    assert theme["questions"][1]["problem"]["missing"] is True
    links = answers.call("GET", "/problems")["items"][0]["theme"]
    assert links["next"]["problem"] is None

    path = f"/themes/{theme['id']}/questions/{done['next']['question']}"
    sent = {"revision": theme["revision"]}
    again = answers.call("POST", f"{path}/problem", sent, 201)
    made = again["questions"][1]["problem"]["id"]
    assert answers.problems[made]["source"] == PROBLEM

    # 前提の問いの問題が無ければ, 同じテーマに残っている問題から引き継ぐ
    after = answers.answer(
        made,
        question={"text": NEXT["text"], "kind": "describe"},
        conclusion={"answer": "分かった"},
    )
    last = after["next"]["problem"]
    del answers.problems[made], answers.problems[last]
    path = f"/themes/{theme['id']}/questions/{after['next']['question']}"
    sent = {"revision": after["theme"]["revision"]}
    third = answers.call("POST", f"{path}/problem", sent, 201)
    last = third["questions"][2]["problem"]["id"]
    assert answers.problems[last]["source"] == PROBLEM

    answers.problems.clear()
    sent = {"revision": third["revision"]}
    refused = answers.call("POST", f"{path}/problem", sent, 409)
    assert refused == {"detail": NO_SOURCE}


def test_long_name(answers: Answers) -> None:
    """
    長い問いの問題の名前を, 1 行の決まった字数までにすることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    text = "長い問い\nの文" * 40
    done = answers.answer(next_question={"text": text, "kind": "usable"})
    name = answers.problems[done["next"]["problem"]]["name"]
    assert len(name) == MAX_PROBLEM_NAME and "\n" not in name
    assert name.endswith("…")
    assert done["theme"]["questions"][1]["text"] == text


def test_detach(answers: Answers) -> None:
    """
    問いかテーマを消すと, 付いていた問題から問いと評価が除かれ, 除けない間は
    消さないことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    done = answers.answer()
    theme, made = done["theme"], done["next"]["problem"]
    root = f"/themes/{theme['id']}"
    path = f"{root}/questions/{done['next']['question']}"
    answers.fail = {"write"}
    revision = theme["revision"]
    answers.call("DELETE", f"{path}?revision={revision}", None, 502)
    answers.call("DELETE", f"{root}?revision={revision}", None, 502)
    answers.fail = set()
    assert len(answers.themes()[0]["questions"]) == 2

    # 断られた操作では, 除いたものを書き戻す (答えの前提に使われている問い)
    first = f"{root}/questions/{done['question']}?revision={revision}"
    answers.call("DELETE", first, None, 409)
    assert answers.problems[PROBLEM]["theme"]["id"] == theme["id"]

    left = answers.call("DELETE", f"{path}?revision={revision}")
    assert answers.problems[made]["theme"] is None
    assert answers.problems[PROBLEM]["theme"]["id"] == theme["id"]
    answers.call("DELETE", f"{root}?revision={left['revision']}")
    assert answers.problems[PROBLEM]["theme"] is None
    assert answers.themes() == []


@pytest.mark.parametrize(
    ("changes", "handoff", "goal", "question", "metric", "method"),
    [
        # 数字を答えていない問題は, 困っていることの最初の行
        (
            {"issue.kpi.name": None, "action.what": None},
            {},
            "解約が増えている",
            {
                "text": "「解約」に、作ったモデルを使ってよいか",
                "kind": "usable",
            },
            "人の目で見た良さ",
            "human",
        ),
        # 知るための課題は「どうなっているか」
        (
            {"issue.kind": "learn", "issue.kpi.target": None},
            HANDOFF,
            "月の解約の件数を下げる",
            {"text": "解約が増えている", "kind": "describe"},
            "roc_auc",
            "fixed",
        ),
        # 機械学習を使わないと決めた問題
        (
            {"ml.use": False, "issue.kpi.better": "higher"},
            {},
            "月の解約の件数を 1,340 件 / 月まで上げる",
            {
                "text": (
                    "引き止めの連絡をする会員を決めるのに、機械学習は必要か"
                ),
                "kind": "describe",
            },
            "月の解約の件数",
            "human",
        ),
        # 後の時期で確かめる分け方と, 自分で決めた指標
        (
            {"issue.kpi.unit": None, "issue.kpi.target": 0.5},
            {
                "data": {**HANDOFF["data"], "split": "time"},
                "training": {
                    "metric": "other",
                    "other": {"name": "費用", "better": "lower"},
                },
            },
            "月の解約の件数を 0.5まで下げる",
            {
                "text": (
                    "引き止めの連絡をする会員を決めるのに、"
                    "作ったモデルを使ってよいか"
                ),
                "kind": "usable",
            },
            "費用",
            "moving",
        ),
    ],
)
def test_drafts(
    changes: dict[str, Any],
    handoff: dict[str, Any],
    goal: str,
    question: dict[str, str],
    metric: str,
    method: str,
) -> None:
    """
    問題の設定の違いに合わせて, 下書きの文と測り方が変わることを確かめる関数

    Parameters
    ----------
    changes: dict[str, Any]
        問題の設定の答えの上書き
    handoff: dict[str, Any]
        受け渡しの値
    goal: str
        目指すことの下書き
    question: dict[str, str]
        問いの下書き
    metric: str
        測る項目の名前
    method: str
        測り方

    Returns
    ----------
    None
    """
    items = {**ANSWERS, **changes}
    # 段に分けた問題では, 最後の段の受け渡しを使う
    view = {
        "name": "解約",
        "questions": [
            {"id": key, "value": value} for key, value in items.items()
        ],
        "handoff": None,
        "parts": [{"handoff": {"training": {}}}, {"handoff": handoff}],
    }
    settings = read_settings(view)
    assert goal_draft(settings) == goal
    assert question_draft(settings) == question
    evaluation = evaluation_draft(settings)
    assert evaluation["metric"]["name"] == metric
    assert evaluation["method"] == method


def test_draft_edges() -> None:
    """
    段階の応答に無い項目や違う形の値があっても, 下書きを作れることを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    empty = read_settings({"name": "名前だけ"})
    assert goal_draft(empty) == "名前だけ"
    assert evaluation_draft(empty)["method"] == "human"
    assert answer_draft(empty, None) == ""
    odd = read_settings(
        {
            "name": "場所が数",
            "handoff": {
                "data": {"source": {"source": "x", "options": {"a": [{1}]}}},
                "training": {"metric": "loss"},
            },
        }
    )
    assert evaluation_draft(odd)["data"] is None
    stopped = read_settings(
        {
            "name": "x",
            "questions": [
                {"id": "ml.use", "value": False},
                {"id": "ml.reason", "value": "表で足りる。"},
            ],
        }
    )
    assert answer_draft(stopped, None) == "必要ない。表で足りる。"

    assert limit_drafts({"brief": None, "x": {"notes": [1, " "]}}) == []
    long = {"decision": {"notes": ["あ" * (MAX_TEXT_CHARS + 1)]}}
    assert len(limit_drafts(long)[0]) == MAX_TEXT_CHARS

    assert undecided_of(None) is not None
    assert undecided_of(None)["reason"] == NO_RESULT  # type: ignore[index]
    red = {"id": RESULT, "brief": {"level": RED["level"]}}
    assert undecided_of(red) is None and verdict_draft(red) == "bad"
    assert verdict_draft({"brief": {"level": "unknown"}}) is None


def test_shell_answer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    本物の問題の設定の段階で, 答えの確定から次の問いの問題までが通り, 前の
    問題の答えが引き継がれ, 問いと評価が問題のファイルに残ることを確かめる
    関数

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
    client = TestClient(build_app(tmp_path, monkeypatch, None))
    shell = {"x-studio-token": TOKEN}

    def call(method: str, path: str, body: Any = None) -> Any:
        response = client.request(
            method, f"/api{path}", json=body, headers=shell
        )
        assert response.status_code in (200, 201), response.text
        return response.json()

    problem = call("POST", "/problem/problems", {"name": "解約"})["id"]
    seen = call("GET", f"/studio/problems/{problem}/answer")
    assert seen["undecided"]["reason"] == NO_RESULT
    done = call(
        "POST",
        f"/studio/problems/{problem}/answer",
        {
            "goal": "解約を減らす",
            "evaluation": seen["draft"]["evaluation"],
            "question": {"text": "誰が解約するか", "kind": "describe"},
            "conclusion": {"answer": "問い合わせの多い会員"},
            "next_question": {
                "text": "なぜ問い合わせるか",
                "kind": "describe",
            },
        },
    )
    assert done["failure"] is None
    made = done["next"]["problem"]
    listed = call("GET", "/studio/problems")["items"]
    assert {item["id"]: item["theme"]["order"] for item in listed} == {
        problem: 1,
        made: 2,
    }
    for item in (problem, made):
        content = call("GET", f"/problem/problems/{item}")
        assert content["name"] in ("解約", "なぜ問い合わせるか")
        file = next((tmp_path / "home").rglob(f"{item}/problem.yaml"))
        assert done["theme"]["id"] in file.read_text(encoding="utf-8")
