"""学習した方策を環境で動かした結果で, 問いに答えることのテスト"""

import json
import shutil
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from ml_dashboard.core import policy_trials as trials
from ml_quest.conclusion import REACHED, SAME_STARTS
from test_answers import CONCLUSION, PROBLEM, Answers
from test_measures import sent_evidence
from test_mobile import TOKEN, build_app

from ml_studio.theme_environments import (
    LOST_ENVIRONMENT,
    OTHER_ENVIRONMENT,
    OWN_NAME,
    PAST_NAME,
)
from ml_studio.theme_policies import (
    KEEPS_ENVIRONMENT,
    KEEPS_LATER,
    UNCOUNTED,
)
from ml_studio.theme_problems import problem_start
from ml_studio.theme_random_policy import (
    BEHIND_RANDOM,
    EVEN_RANDOM,
    LOOSE_LINE,
    NEAR_LINE,
    RANDOM_POLICY,
    UNSURE_RANDOM,
    random_doubts,
)
from ml_studio.theme_records import FORMAT_VERSION, WRITE_RATE, Theme
from ml_studio.theme_results import NO_POLICY
from ml_studio.theme_store import ThemeStore
from ml_studio.theme_trials import (
    CHANGED_TRIALS,
    CONFIRM_FIRST,
    HALTED,
    LATE_MARGIN,
    LOST_NEW,
    LOST_ONE,
    LOST_OTHER,
    NO_CHOICE,
    NO_LINE,
    NO_MORE,
    NOT_MOVING,
    NOT_TRIAL,
    NOT_TRIED,
    RETRAIN,
    SINGLE_NAME,
    TRIALS_NAME,
    UNCHECKED_LINE,
    UNTRIED_ONE,
    WIDER_MARGIN,
)

# 1 つ目と 2 つ目の問いの方策を学習した実験
FIRST, SECOND = "aaaaaaaaaaaa", "bbbbbbbbbbbb"

# でたらめに動く方策を動かした記録の名前
RANDOM = "random"

# 学習・評価の段階が動かせないと断るときの文
REFUSED = (
    "2 つの方策の、観測か行動の形が違うので、同じ環境では比べられません。"
)

# 環境のコピーに入る環境のコード
CODE = "class ProjectEnv:\n    goal = {!r}\n"

# 1 回ごとの記録のうち, どの回でも同じ値
ROW = {
    "length": 40,
    "end": "truncated",
    "ok": 40,
    "clipped": 0,
    "fallback": 0,
    "stop": 0,
    "handover": 0,
    "reasons": [],
    "unsure": [],
}


# 強化学習で方策を学習する問題の答え (データの表が無い)
POLICY: list[tuple[str, Any]] = [
    ("ml.use", True),
    ("ml.parts.0.role", "effect"),
    ("ml.parts.0.collect", "simulator"),
    ("ml.parts.0.simulator", "mujoco"),
    ("ml.parts.0.unit", "row"),
    ("ml.parts.0.output", "effect"),
    ("ml.parts.0.target.source", "intervention"),
    ("ml.parts.0.method", "scratch"),
    ("ml.parts.0.what", "関節を動かす力"),
    ("ml.parts.0.evaluation.metric", "reward"),
    ("ml.parts.0.autonomous", True),
]


class Trying(Answers):
    """
    学習した方策 2 つを同じ環境で動かして, 次の問いに答える人

    学習・評価の段階の代わりは, 環境を動かす所だけ. 送った内容の確かめ方, 数え方,
    返事の形は ML-Dashboard のものを使う
    """

    def __init__(self, directory: Path):
        # 学習し終えた実験 (古い順), 実験ごとの失敗する回数 (100 回あたり) と 1 回
        # の報酬の和, 環境が成功を知らせるか, 実験ごとの環境のコードの印 (無ければ
        # どれも同じ), 学習し終えた時刻 (無ければ, 名前から決まる時刻), 動かした記録
        # (送られた内容と状態), 次に動かしたときの状態, 受けた内容, 断る状態と理由,
        # でたらめに動く方策だけを動かせない理由
        self.learned: list[tuple[str, str]] = [(FIRST, PROBLEM)]
        self.losses = {FIRST: 6, SECOND: 0, RANDOM: 90}
        self.rewards = {FIRST: 1.0, SECOND: 1.5, RANDOM: 0.1}
        self.tells = True
        self.codes: dict[str, str] = {}
        self.finishes: dict[str, str] = {}
        self.records: dict[str, dict[str, Any]] = {}
        self.status = "done"
        self.started: list[dict[str, Any]] = []
        self.refusal: Optional[tuple[int, str]] = None
        self.broken: Optional[str] = None
        super().__init__(directory)
        self.root = directory.parent / "runs"
        self.settings["skeleton_type"] = "policy"
        self.settings["project"] = {"path": str(directory.parent / "project")}
        self.results = []
        self.copy_environment(FIRST)
        self.copy_environment(SECOND)

    def copy_environment(self, job: str, late: bool = False) -> None:
        """
        学習した環境のコピーを, 実験のフォルダに置く関数

        Parameters
        ----------
        job: str
            実験の識別子
        late: bool = False
            学習が終わった後のコピーか

        Returns
        ----------
        None
        """
        folder = self.root / job / trials.ENVIRONMENT_DIR
        code = folder / "files" / "parts" / "env.py"
        code.parent.mkdir(parents=True, exist_ok=True)
        code.write_text(CODE.format(job), encoding="utf-8")
        # 一覧に無いファイルは, 使う人が後から置いたもの
        (folder / "files" / ".env").write_text("KEY=1", encoding="utf-8")
        record = {
            "format_version": trials.COPY_VERSION,
            "env_id": None,
            "entry_point": trials.ENTRY_POINT,
            "max_episode_steps": None,
            "success_key": trials.SUCCESS_KEY,
            "copied_late": late,
            "files": [
                {
                    "path": "parts/env.py",
                    "read": True,
                    "sha256": self.codes.get(job),
                }
            ],
            "left_out": [],
        }
        (folder / "environment.json").write_text(
            json.dumps(record), encoding="utf-8"
        )

    def simulation(self, job: str) -> dict[str, Any]:
        """
        実験の環境のコピーと, 方策を比べるときの評価を返す関数

        Parameters
        ----------
        job: str
            実験の識別子

        Returns
        ----------
        found: dict[str, Any]
            GET .../simulation の応答
        """
        found: dict[str, Any] = trials.describe_simulation(
            self.root / job
        ).model_dump()
        name = "success" if self.tells else "reward"
        form = trials.METRICS[name]
        metric = {"name": name, "better": "higher", "form": form}
        found["evaluation"]["metric"] = metric

        return found

    def run_all(self, body: dict[str, Any]) -> dict[str, Any]:
        """
        方策を動かした 1 回ごとの記録を書き, 返す結果を作る関数

        Parameters
        ----------
        body: dict[str, Any]
            送られた内容

        Returns
        ----------
        result: dict[str, Any]
            ML-Dashboard が作る結果
        """
        request = trials.PolicyMeasurementRequest.model_validate(body)
        options = request.evaluation["data"]["options"]
        names = [
            body[key]["project_id"] for key in ("policy", "other") if body[key]
        ]
        lined = (body["question"] or {}).get("line") is not None
        for name in [*names, *([RANDOM] if lined else [])]:
            rows = []
            for index in range(options["episodes"]):
                won = index % 100 >= self.losses[name]
                rows.append(
                    {
                        **ROW,
                        "seed": options["seed"] + index,
                        "success": won if self.tells else None,
                        "reward": self.rewards[name]
                        + (index * ord(name[0])) % 7 / 10,
                        "start": f"start-{index}",
                        "trace": f"trace-{name}-{index}",
                    }
                )
            place = self.root / "rows" / name
            place.mkdir(parents=True, exist_ok=True)
            (place / "rows.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in rows),
                encoding="utf-8",
            )
            info = {
                "versions": {},
                "repeated": True,
                "measured_at": "2026-12-28T01:00:00+09:00",
            }
            (place / "info.json").write_text(
                json.dumps(info), encoding="utf-8"
            )
        job = {
            "keys": names,
            "weights": [name * 5 + "0000" for name in names],
            "environment": "e" * 64,
            "learned_checked": True,
            "changed": [],
            "notes": [],
            "copied_late": False,
            "packages": {},
            "secrets": [],
            "simple": RANDOM if lined else None,
            "simple_error": self.broken,
        }
        result: dict[str, Any] = trials.result_view(
            request, job, self.root / "rows"
        )

        return result

    def view(self, number: str) -> dict[str, Any]:
        """
        方策を動かした記録を, 返す形にする関数

        Parameters
        ----------
        number: str
            記録の番号

        Returns
        ----------
        found: dict[str, Any]
            GET /policy-measurements/{number} の応答
        """
        if number not in self.records:
            raise HTTPException(404, "無い記録")
        body, status = (
            self.records[number][key] for key in ("body", "status")
        )
        total = body["evaluation"]["data"]["options"]["episodes"]
        done = total if status == "done" else total // 4
        lined = (body["question"] or {}).get("line") is not None
        found = trials.PolicyMeasurement(
            id=number,
            status=status,
            started_at="2026-12-28T01:00:00+09:00",
            progress=[
                trials.TrialProgress(role=role, done=done, total=total)
                for role, key in (
                    ("measurement", "policy"),
                    ("other", "other"),
                    ("simple", None),
                )
                if (lined if key is None else body[key])
            ],
            error="環境でエラーが出ました。" if status == "failed" else None,
            result=self.run_all(body) if status == "done" else None,
        )

        return dict(found.model_dump())

    def train_stage(self) -> FastAPI:
        """
        方策の学習と比べる API を足した, 学習・評価の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = FastAPI()
        base = "/projects/{job}/runs/{name}/{date}/{time}"

        def job_view(job: str, problem: str) -> dict[str, Any]:
            return {
                "id": job,
                "project_id": job,
                "run_id": f"policy/2026-12-2{len(problem)}/09-00-00",
                "run": {"name": f"方策 {job[0]}"},
                "problem_id": problem,
                "state": "completed",
                "created_at": "2026-12-27T09:00:00+09:00",
                "finished_at": self.finishes.get(
                    job, f"2026-12-27T1{ord(job[0]) % 7}:00:00+09:00"
                ),
            }

        def found(job: str) -> None:
            if job not in dict(self.learned):
                raise HTTPException(404, "無い実験")

        @stage.get("/jobs")
        def jobs() -> list[dict[str, Any]]:
            return [job_view(*item) for item in reversed(self.learned)]

        @stage.get("/jobs/{job}")
        def one(job: str) -> dict[str, Any]:
            found(job)
            return job_view(job, dict(self.learned)[job])

        @stage.get(base + "/simulation")
        def simulation(job: str) -> dict[str, Any]:
            found(job)
            return self.simulation(job)

        @stage.post(base + "/simulation")
        def copy(job: str, simulator: bool = False) -> dict[str, Any]:
            found(job)
            assert simulator
            self.copy_environment(job, late=True)
            return self.simulation(job)

        @stage.get(base + "/results")
        def results(job: str) -> dict[str, Any]:
            ends = [
                {"end": "truncated", "count": 9},
                {"end": "stop", "count": 1},
            ]
            return {"policy_outcomes": [{"episodes": 10, "ends": ends}]}

        @stage.post("/policy-measurements", status_code=201)
        def start(body: dict[str, Any]) -> dict[str, Any]:
            if self.refusal is not None:
                raise HTTPException(*self.refusal)
            for key in ("policy", "other"):
                if body[key]:
                    found(body[key]["project_id"])
            request = trials.PolicyMeasurementRequest.model_validate(body)
            trials.check_request(request)
            trials.read_copy(Path(body["evaluation"]["data"]["source"]))
            number = trials.digest_of(body)[:32]
            # 同じ内容なら, 動いているか終わったものは動かし直さない
            before = self.records.get(number)
            if before is None or before["status"] in HALTED:
                self.started.append(body)
                self.records[number] = {"body": body, "status": self.status}
            return self.view(number)

        stage.get("/policy-measurements/{number}")(self.view)

        @stage.post("/policy-measurements/{number}/stop")
        def stop(number: str) -> dict[str, Any]:
            # 動き終えたものを止めても, 変わらない
            if self.records[number]["status"] == "running":
                self.records[number]["status"] = "stopped"
            return self.view(number)

        return stage

    def begin(
        self, kind: str = "choose", margin: Optional[float] = None
    ) -> str:
        """
        1 つ目の問いに学習した方策で答え, 2 つ目の問題で学習を終える関数

        Parameters
        ----------
        kind: str = "choose"
            2 つ目の問いの問い方
        margin: Optional[float] = None
            2 つ目の問いの, 気にしない差の範囲

        Returns
        ----------
        problem: str
            2 つ目の問題の識別子
        """
        done = self.answer(
            question={"text": "どんな動き方になるか", "kind": "describe"},
            conclusion={
                **CONCLUSION,
                "verdict": None,
                "evidence": sent_evidence(self.seen(PROBLEM, "describe")),
            },
            next_question=self.asked(kind, margin),
        )
        assert done["failure"] is None
        problem = str(done["next"]["problem"])
        self.learned.append((SECOND, problem))

        return problem

    def asked(
        self, kind: str, margin: Optional[float] = None
    ) -> dict[str, Any]:
        """
        2 つ目の問いを作る関数

        Parameters
        ----------
        kind: str
            問い方
        margin: Optional[float] = None
            気にしない差の範囲

        Returns
        ----------
        question: dict[str, Any]
            送る問い
        """
        question = {
            "text": "報酬を変えると良くなるか",
            "kind": kind,
            "compare": (
                ["前の方策", "新しい方策"] if kind == "choose" else []
            ),
            "margin": margin,
        }

        return question

    def seen(
        self,
        problem: str,
        kind: str = "choose",
        margin: Optional[float] = None,
        line: Optional[float] = None,
    ) -> dict[str, Any]:
        """
        方策を動かした様子と, 答えの下書きを読む関数

        Parameters
        ----------
        problem: str
            問題の識別子
        kind: str = "choose"
            問い方
        margin: Optional[float] = None
            気にしない差の範囲
        line: Optional[float] = None
            使ってよい線

        Returns
        ----------
        found: dict[str, Any]
            POST /problems/{problem}/measurement の応答
        """
        path = f"/problems/{problem}/measurement"
        body = {"kind": kind, "margin": margin, "line": line}

        return dict(self.call("POST", path, body))

    def run(
        self, problem: str, status: int = 201, **sent: Any
    ) -> dict[str, Any]:
        """
        確かめて, 動かして比べるボタンを押す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        status: int = 201
            返るはずの状態の数
        **sent: Any
            送る内容. 無ければ, 環境を確かめたことだけ

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        path = f"/problems/{problem}/trials"
        found = self.call("POST", path, sent or {"simulator": True}, status)

        return dict(found)

    def answer_first(
        self,
        seen: Mapping[str, Any],
        status: int = 201,
        following: Optional[dict[str, Any]] = None,
        line: Optional[float] = None,
        verdict: str = "unclear",
    ) -> dict[str, Any]:
        """
        見ていた下書きから, 1 つ目の問いの「使ってよいか」の答えを確定する関数

        Parameters
        ----------
        seen: Mapping[str, Any]
            見ていた下書き (seen の値)
        status: int = 201
            返るはずの状態の数
        following: Optional[dict[str, Any]] = None
            次の問い. 作らなければ None
        line: Optional[float] = None
            使ってよい線
        verdict: str = "unclear"
            使ってよいかの答え

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        found = self.answer(
            status=status,
            question={"text": "任せてよいか", "kind": "usable", "line": line},
            conclusion={
                "answer": seen["draft"]["answer"],
                "verdict": verdict,
                "evidence": sent_evidence(seen),
                "limits": [],
            },
            next_question=following,
            measurement=seen["measurement"],
        )

        return found

    def folders(self) -> list[Path]:
        """
        テーマの保存場所にあるフォルダを読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        folders: list[Path]
            フォルダ. まだテーマになっていないものも入る
        """
        folders = [item for item in self.directory.glob("*") if item.is_dir()]

        return folders

    def change(self, code: str) -> None:
        """
        2 つ目の問題の環境を書き換えて, 学習し直した形にする関数

        Parameters
        ----------
        code: str
            環境のコードの印

        Returns
        ----------
        None
        """
        self.codes[SECOND] = code
        self.copy_environment(SECOND)

    def confirm_first(self) -> None:
        """
        1 つ目の問いの環境を, 前に確かめてある形にする関数

        Parameters
        ----------
        None

        Returns
        ----------
        None
        """
        (theme,) = self.themes()
        ThemeStore(self.directory).allow_trials(
            theme["id"], theme["questions"][0]["id"]
        )

    def settle(
        self,
        problem: str,
        seen: Mapping[str, Any],
        status: int = 201,
        kind: str = "choose",
        following: Optional[dict[str, Any]] = None,
        margin: Optional[float] = None,
        line: Optional[float] = None,
        **extra: Any,
    ) -> dict[str, Any]:
        """
        見ていた下書きから, 2 つ目の問いの答えを確定する関数

        Parameters
        ----------
        problem: str
            問題の識別子
        seen: Mapping[str, Any]
            見ていた下書き (seen の値)
        status: int = 201
            返るはずの状態の数
        kind: str = "choose"
            問い方
        following: Optional[dict[str, Any]] = None
            次の問い. 作らなければ None
        margin: Optional[float] = None
            気にしない差の範囲
        line: Optional[float] = None
            使ってよい線
        **extra: Any
            上書きする答えの項目

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        previous = self.draft(problem)["previous"]
        found = self.answer(
            problem,
            status,
            question={**self.asked(kind, margin), "line": line},
            conclusion={
                "answer": seen["draft"]["answer"] or "まだ言えない",
                "verdict": "unclear" if kind == "usable" else None,
                "evidence": sent_evidence(seen),
                "limits": [],
                **extra,
            },
            next_question=following,
            measurement=seen["measurement"],
            previous=previous and previous["result"],
        )

        return found

    def environment(self) -> dict[str, Any]:
        """
        テーマの 1 つ目の評価を読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        evaluation: dict[str, Any]
            評価
        """
        (theme,) = self.themes()
        found = self.call("GET", f"/themes/{theme['id']}")

        return dict(found["evaluations"][0])


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Trying]:
    """
    一時ディレクトリを保存場所にした, 方策を比べて答える人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Trying
        利用者
    """
    answers = Trying(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_first_question(answers: Trying) -> None:
    """
    1 つ目の問いでは学習した方策が根拠に入り, 確定するとその環境がテーマに残り,
    次の問題を同じ環境から始めることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    seen = answers.draft()
    assert (seen["policy"], seen["trial"]) == (True, True)
    assert seen["compares"] is False
    assert seen["environment"] == KEEPS_ENVIRONMENT
    assert seen["result"]["id"] == FIRST
    assert "作ったモデル" not in json.dumps(
        seen["draft"]["question"], ensure_ascii=False
    )
    evaluation = seen["draft"]["evaluation"]
    copied = str(answers.root / FIRST / "environment")
    assert evaluation["method"] == "environment"
    assert evaluation["metric"] == {"name": "success", "better": "higher"}
    assert evaluation["data"]["source"] == copied
    asked = answers.seen(PROBLEM, "describe")
    (evidence,) = asked["draft"]["evidence"]
    assert (evidence["kind"], evidence["id"]) == ("experiment", FIRST)
    assert "10 回動かし" in evidence["text"]
    assert asked["draft"]["answer"].endswith(UNCOUNTED)

    problem = answers.begin()
    kept = answers.environment()
    place = Path(kept["data"]["source"])
    assert place.is_relative_to(answers.directory)
    assert kept["data"]["options"]["episodes"] == 100
    files = [item for item in place.rglob("*") if item.is_file()]
    assert sorted(item.name for item in files) == [
        "env.py",
        "environment.json",
    ]
    assert answers.problems[problem]["environment"] == copied
    # 環境の置き場所を替えただけなので, 確定した答えを見直さなくてよい
    assert answers.draft()["theme"]["questions"][0]["marks"] == []
    item = answers.listed(problem)["theme"]
    assert item["policy"] is True and item["answered"] is False


def test_unfinished(answers: Trying) -> None:
    """
    学習し終えた方策が無ければ, 推論の結果でなく学習を勧めることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.learned.pop()
    seen = answers.draft(problem)
    assert seen["policy"] is True and seen["trial"] is False
    assert seen["result"] is None
    assert seen["undecided"]["reason"] == NO_POLICY
    # 行で測らない問いなので, 同じ行では比べられないとは伝えない
    assert seen["unmatched"] is None
    assert answers.run(problem, 409)["detail"] == NOT_TRIAL


@pytest.mark.parametrize(
    ("pick", "job"), [("new", SECOND), ("previous", FIRST)]
)
def test_compare(answers: Trying, pick: str, job: str) -> None:
    """
    環境を確かめるまでは動かさず, 確かめると同じ環境で比べた結果が下書きになり,
    選んだ方策の環境を次の問題へ渡すことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    pick: str
        次の問いに引き継ぐ方策
    job: str
        引き継ぐ方策を学習した実験

    Returns
    ----------
    None
    """
    problem = answers.begin()
    assert answers.draft(problem)["trial"] is True
    before = answers.seen(problem)
    assert before["trials"]["state"] == "confirm"
    assert before["trials"]["copied"] is True
    assert before["measurement"] is None and before["fixed"] == [NOT_TRIED]
    refused = answers.run(problem, 400, simulator=False)
    assert refused["detail"] == CONFIRM_FIRST and answers.started == []

    answers.status = "running"
    assert answers.run(problem) == {"started": True}
    moving = answers.seen(problem)["trials"]
    assert moving["state"] == "running"
    assert moving["progress"] == [
        {"name": "前の方策", "done": 25},
        {"name": "新しい方策", "done": 25},
    ]
    (body,) = answers.started
    assert body["simulator"] is True and body["compared"] == 2
    assert [body[key]["project_id"] for key in ("policy", "other")] == [
        SECOND,
        FIRST,
    ]
    source = Path(body["evaluation"]["data"]["source"])
    assert source.is_relative_to(answers.directory)

    for record in answers.records.values():
        record["status"] = "done"
    seen = answers.seen(problem)
    place = seen["trials"]["environment"]
    assert seen["name"] == TRIALS_NAME.format(place)
    assert [row["count"] for row in seen["trials"]["rows"]] == [
        "94 回",
        "100 回",
    ]
    assert "6 ポイント高くなり、良くなりました" in seen["trials"]["headline"]
    assert seen["draft"]["answer"].startswith("新しい方策を選びます。")
    assert [item["kind"] for item in seen["draft"]["evidence"]] == [
        "measurement",
        "experiment",
    ]
    assert seen["improved"] is True and NOT_TRIED in seen["unfit"]

    done = answers.settle(
        problem, seen, following=answers.asked("choose"), carries=pick
    )
    assert done["failure"] is None
    passed = answers.problems[done["next"]["problem"]]["environment"]
    # 方策のモデルの定義と学習の設定は引き継がず, 引き継げなかったとも伝えない
    link = answers.link(done["next"]["problem"])
    assert answers.modeled == [] and link["uncarried"] is False
    assert answers.trained == [] and link["uncarried_settings"] is False
    assert passed == str(answers.root / job / "environment")
    assert len(answers.started) == 1


def test_reselected(answers: Trying) -> None:
    """
    同じ答えで引き継ぐ方策を選び直して別の問いを足しても, 先に作った問いは始まりに
    した方策と比べ続けることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    second = answers.begin()
    answers.run(second)
    made = []
    for text, pick in (("1 つ目", "previous"), ("2 つ目", "new")):
        seen = answers.seen(second)
        following = {**answers.asked("choose"), "text": text}
        done = answers.settle(second, seen, following=following, carries=pick)
        assert done["failure"] is None
        made.append(done["next"]["problem"])
    later = "c" * 12
    answers.losses[later], answers.rewards[later] = 0, 1.0
    answers.copy_environment(later)
    for problem, job in zip(made, (FIRST, SECOND), strict=True):
        answers.learned.append((later, problem))
        answers.run(problem)
        body = answers.started[-1]
        names = [body[key]["project_id"] for key in ("policy", "other")]
        assert names == [later, job]
        assert answers.draft(problem)["previous"]["result"] == job
        answers.learned.pop()


def test_changed(answers: Trying) -> None:
    """
    見ていた結果と違うものになっていれば, 答えを確定しないことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.run(problem)
    seen = answers.seen(problem)
    answers.losses[SECOND] = 50
    refused = answers.settle(problem, seen, 409)
    assert refused["detail"] == CHANGED_TRIALS


@pytest.mark.parametrize("status", ["failed", "stopped", "interrupted"])
def test_halted(answers: Trying, status: str) -> None:
    """
    失敗したか止めたものは, 画面を開いただけでは動かし直さず, 頼むと続きから
    動かすことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    status: str
        止まった様子

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.status = "running"
    answers.run(problem)
    path = f"/problems/{problem}/trials/stop"
    if status == "stopped":
        assert answers.call("POST", path, {}) == {"stopped": True}
    for record in answers.records.values():
        record["status"] = status
    for _ in range(2):
        seen = answers.seen(problem)
        assert seen["trials"]["state"] == status
        assert seen["measurement"] is None and seen["fixed"] == [NOT_TRIED]
    assert bool(seen["trials"]["error"]) is (status == "failed")
    assert len(answers.started) == 1

    # 確かめたことは残っているので, もう聞かない
    answers.status = "done"
    answers.run(problem, simulator=False)
    assert answers.seen(problem)["trials"]["state"] == "done"
    assert len(answers.started) == 2


def test_stop_nothing(answers: Trying) -> None:
    """
    動いていないものを止めようとすると断ることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    path = f"/problems/{problem}/trials/stop"
    assert answers.call("POST", path, {}, 409)["detail"] == NOT_MOVING


def test_more(answers: Trying) -> None:
    """
    どちらが良いか決まらなければ 1 度だけ回数を増やせて, 気にしない差の範囲を
    書いただけでは増やしたことにならないことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    answers.losses = {FIRST: 2, SECOND: 0}
    problem = answers.begin()
    answers.run(problem)
    seen = answers.seen(problem)
    assert seen["trials"]["more"] == 400
    assert "400 回に増やす" in seen["undecided"]["next"]
    assert seen["improved"] is False

    wide = answers.seen(problem, margin=0.2)
    assert wide["draft"]["answer"].startswith("どちらを選んでも変わりません。")
    assert answers.started[-1]["question"]["margin"] == 0.2
    assert answers.started[-1]["extended"] is False

    answers.run(problem, more=True)
    assert answers.started[-1]["extended"] is True
    more = answers.seen(problem)
    assert more["trials"]["episodes"] == 400 and more["trials"]["more"] is None
    assert more["draft"]["answer"].startswith("新しい方策を選びます。")
    assert answers.run(problem, 409, more=True)["detail"] == NO_MORE
    # 増やした回数は問いに書くので, 1 つ目の答えは見直さなくてよい
    assert answers.draft()["theme"]["questions"][0]["marks"] == []


@pytest.mark.parametrize(
    ("planned", "margin", "limit"),
    [
        (None, 0.2, LATE_MARGIN),
        (0.1, 0.2, WIDER_MARGIN),
        (0.2, 0.2, None),
        (0.2, 0.1, None),
        (0.2, None, None),
    ],
)
@pytest.mark.parametrize("opened", [False, True])
def test_late_margin(
    answers: Trying,
    opened: bool,
    planned: Optional[float],
    margin: Optional[float],
    limit: Optional[str],
) -> None:
    """
    動かし始めた後に気にしない差の範囲を足したか広げたときだけ, そのことが答えの限
    界に残り, 確定し直しても消えないことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    opened: bool
        環境を前に確かめてあり, 画面を開いただけで動き始めたか
    planned: Optional[float]
        動かし始めたときの範囲
    margin: Optional[float]
        結果を見た後の範囲
    limit: Optional[str]
        限界に残る文. 残らなければ None
    """
    answers.losses = {FIRST: 2, SECOND: 0}
    problem = answers.begin(margin=planned if opened else None)
    if opened:
        answers.confirm_first()
    else:
        answers.run(problem, simulator=True, margin=planned)
    first = answers.seen(problem, margin=planned)
    late = {LATE_MARGIN, WIDER_MARGIN}
    assert first["trials"]["state"] == "done"
    assert not late & set(first["fixed"])

    if margin is None or margin < 0.1:
        answers.run(problem, more=True, margin=margin)
    for _ in range(2):
        seen = answers.seen(problem, margin=margin)
        assert late & set(seen["fixed"]) == ({limit} if limit else set())
        assert late - {limit} <= set(seen["unfit"])
        done = answers.settle(problem, seen, margin=margin)
        limits = done["theme"]["questions"][1]["conclusions"][-1]["limits"]
        assert late & set(limits) == ({limit} if limit else set())


def test_late_copy(answers: Trying) -> None:
    """
    環境のコピーが無い前の実験では, 確かめた後に今の環境をコピーし, テーマに残し
    てから動かすことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    shutil.rmtree(answers.root / FIRST)
    (answers.root / FIRST).mkdir()
    seen = answers.draft()
    assert seen["environment"] == KEEPS_LATER
    source = seen["draft"]["evaluation"]["data"]["source"]
    assert source == str(answers.directory.parent / "project")
    problem = answers.begin()
    assert answers.problems[problem]["environment"] is None
    assert answers.seen(problem)["trials"]["copied"] is False
    answers.run(problem)
    kept = Path(answers.environment()["data"]["source"])
    assert kept.is_relative_to(answers.directory)
    assert (kept / "files" / "parts" / "env.py").is_file()
    assert answers.seen(problem)["trials"]["state"] == "done"


@pytest.mark.parametrize(
    ("lost", "reason"), [(FIRST, LOST_OTHER), (SECOND, LOST_NEW)]
)
def test_lost(answers: Trying, lost: str, reason: str) -> None:
    """
    比べる実験が消えていれば, どちらの方策を学習し直せばよいかを伝えることを
    確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    lost: str
        消した実験
    reason: str
        伝えるはずの理由

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.run(problem)
    if lost == FIRST:
        answers.learned.pop(0)
    else:
        # 学習し終えた並びを読んだ後に, 実験が消えた
        answers.refusal = (404, "無い実験")
    seen = answers.seen(problem, margin=0.01)
    assert seen["reason"] == reason and seen["measurement"] is None


def test_refused(answers: Trying) -> None:
    """
    学習・評価の段階が動かせないと断れば, その理由を伝えることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.refusal = (400, REFUSED)
    assert answers.run(problem, 409)["detail"] == REFUSED
    assert answers.seen(problem)["reason"] == REFUSED


def test_reward(answers: Trying) -> None:
    """
    環境が成功を知らせなければ, 報酬の合計の平均で比べることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    answers.tells = False
    problem = answers.begin()
    answers.run(problem)
    seen = answers.seen(problem)
    trials = seen["trials"]
    assert "報酬の合計の平均が 0.2 大きくなり" in trials["headline"]
    assert trials["value"] == "報酬の合計の平均"
    value = trials["rows"][0]["value"]
    assert f"前の方策が {value} でした。" in seen["draft"]["answer"]


def test_describe(answers: Trying) -> None:
    """
    「どうなっているか」でも, 比べた結果が下書きに入ることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin("describe")
    answers.run(problem, simulator=True, kind="describe")
    seen = answers.seen(problem, "describe")
    assert seen["draft"]["answer"].startswith(
        "新しい方策のほうが良いと言えます。"
    )
    done = answers.settle(problem, seen, kind="describe")
    assert done["next"] is None


@pytest.mark.parametrize(
    ("losses", "line", "verdicts", "shown"),
    [
        (
            0,
            0.9,
            ["good", "unclear", "bad"],
            "使ってよい線の 90% に届いています。",
        ),
        (50, 0.9, ["bad"], "使ってよい線の 90% に届いていません。"),
        # 線に届いていても, 前の方策よりはっきり悪い
        (
            50,
            0.3,
            ["good", "unclear", "bad"],
            "使ってよい線の 30% に届いています。",
        ),
        (
            4,
            0.95,
            [],
            "使ってよい線の 95% に届いているかは、まだ分かりません。",
        ),
    ],
)
def test_usable(
    answers: Trying,
    losses: int,
    line: float,
    verdicts: list[str],
    shown: str,
) -> None:
    """
    「使ってよいか」では, 新しい方策の成功率を線と比べて答えを決め, 幅が線をまたげ
    ば確定できないことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    losses: int
        新しい方策が 100 回のうち失敗する回数
    line: float
        使ってよい線
    verdicts: list[str]
        選べる答え
    shown: str
        結果に出る文
    """
    answers.losses[SECOND] = losses
    problem = answers.begin("usable")
    before = answers.seen(problem, "usable", line=line)
    assert before["undecided"] is not None and before["verdicts"] == []
    answers.run(problem, simulator=True, kind="usable", line=line)
    assert answers.started[-1]["question"]["line"] == line
    seen = answers.seen(problem, "usable", line=line)
    assert shown in seen["trials"]["headline"]
    assert seen["verdicts"] == verdicts
    assert seen["worsened"] is (losses == 50)
    assert UNCHECKED_LINE in seen["unfit"]
    assert answers.seen(problem, "usable")["undecided"]["reason"] == NO_LINE
    sent: dict[str, Any] = {"kind": "usable", "line": line}
    if verdicts:
        assert shown in seen["draft"]["answer"]
        name = TRIALS_NAME.format(seen["trials"]["environment"])
        assert seen["name"] == name and seen["ground"].startswith(name)
        if "good" not in verdicts:
            refused = answers.settle(
                problem, seen, 400, verdict="good", **sent
            )
            assert name in refused["detail"]
        done = answers.settle(problem, seen, verdict=verdicts[0], **sent)
        (last,) = done["theme"]["questions"][1]["conclusions"]
        assert UNCHECKED_LINE not in last["limits"]
        assert answers.seen(problem, **sent)["keeps"] is True
        return

    answers.settle(problem, seen, 400, verdict="good", **sent)
    answers.run(problem, more=True, **sent)
    last = answers.seen(problem, **sent)
    assert last["trials"]["episodes"] == 400
    assert last["undecided"]["next"] == RETRAIN


def test_percent_line(answers: Trying) -> None:
    """
    成功率の線を百分率で書いたら, 0 から 1 の数で書くように伝えることを確かめる
    関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin("usable")
    answers.run(problem, simulator=True, kind="usable", line=90.0)
    assert answers.started[-1]["question"]["kind"] == "choose"
    seen = answers.seen(problem, "usable", line=90.0)
    assert seen["undecided"]["next"] == WRITE_RATE
    refused = answers.settle(problem, seen, 400, kind="usable", line=90.0)
    assert WRITE_RATE in refused["detail"]


@pytest.mark.parametrize("line", [None, 0.9])
@pytest.mark.parametrize("first", [True, False])
def test_unchecked_line(
    answers: Trying, first: bool, line: Optional[float]
) -> None:
    """
    線と比べずに「使ってよいか」に答えると, 線を確かめていないことが答えの限界に
    必ず残ることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    first: bool
        1 つ目の問いか. 2 つ目の問いでは, 前の方策の実験を消しておく
    line: Optional[float]
        使ってよい線

    Returns
    ----------
    None
    """
    problem, place = PROBLEM, 0
    if not first:
        problem, place = answers.begin("usable"), 1
        answers.learned.pop(0)
    seen = answers.seen(problem, "usable", line=line)
    assert (UNCHECKED_LINE in seen["fixed"]) is (line is not None)
    assert NOT_TRIED not in seen["fixed"] or not first
    done = answers.answer(
        problem,
        question={"text": "任せてよいか", "kind": "usable", "line": line},
        conclusion={
            "answer": "任せてよい",
            "verdict": "good" if line else "unclear",
            "evidence": sent_evidence(seen),
            "limits": [],
        },
    )
    (last,) = done["theme"]["questions"][place]["conclusions"]
    assert (UNCHECKED_LINE in last["limits"]) is (line is not None)


@pytest.mark.parametrize("confirmed", [True, False])
@pytest.mark.parametrize("pick", ["previous", "own"])
def test_other_environment(
    answers: Trying, pick: str, confirmed: bool
) -> None:
    """
    新しい方策を学習した環境が前と違えば, どちらで比べるかを選ぶまで動かさず, 選んだ
    環境で比べて, 次の問いにも引き継ぐことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    pick: str
        選ぶ環境
    confirmed: bool
        前の環境が実機につながらないことを, 前に確かめてあるか

    Returns
    ----------
    None
    """
    answers.change("2" * 64)
    problem = answers.begin()
    if confirmed:
        answers.confirm_first()
    seen = answers.seen(problem)
    assert seen["trials"]["state"] == "choose"
    assert seen["trials"]["confirmed"] is confirmed
    # 環境を確かめただけでは, 動かさない
    answers.run(problem, simulator=True)
    assert answers.seen(problem)["trials"]["state"] == "choose"
    assert answers.started == []
    if pick == "own":
        refused = answers.run(problem, 400, environment=pick)
        assert refused["detail"] == CONFIRM_FIRST

    answers.run(problem, simulator=True, environment=pick)
    seen = answers.seen(problem)
    trials, own = seen["trials"], pick == "own"
    assert (trials["state"], trials["chosen"]) == ("done", pick)
    assert (trials["environment"] == OWN_NAME) is own
    assert trials["environment"] in seen["draft"]["evidence"][0]["text"]
    assert (OTHER_ENVIRONMENT in seen["fixed"]) is not own
    place = Path(answers.started[-1]["evaluation"]["data"]["source"])
    assert place.is_relative_to(answers.directory)
    code = (place / "files" / "parts" / "env.py").read_text(encoding="utf-8")
    assert code == CODE.format(SECOND if own else FIRST)

    done = answers.settle(problem, seen, following=answers.asked("choose"))
    theme = done["theme"]
    first, second, third = theme["questions"]
    assert len(theme["evaluations"]) == (2 if own else 1)
    assert (second["evaluation"] == first["evaluation"]) is not own
    assert third["evaluation"] == second["evaluation"]
    # 前の問いの評価は書き換えないので, 見直しの印は付かない
    assert first["marks"] == [] and second["marks"] == []


@pytest.mark.parametrize("recorded", [True, False])
def test_environment_links(answers: Trying, recorded: bool) -> None:
    """
    新しい環境で比べると選んで別の評価になっても, 前の方策と比べ続け, 測るものが替わっ
    たことにしないことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    recorded: bool
        問題を作ったときに引き継いだ方策の記録が, 問いにあるか (今ある問題を付けた問い
        と, 前の版の記録には無い)

    Returns
    ----------
    None
    """
    answers.change("2" * 64)
    problem = answers.begin()
    if not recorded:
        (path,) = answers.directory.glob("*/theme.yaml")
        record = yaml.safe_load(path.read_text("utf-8"))
        record["questions"][1]["inherited"] = None
        path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    answers.run(problem, simulator=True, environment="own")
    seen = answers.seen(problem)
    assert seen["trials"]["chosen"] == "own"
    assert answers.started[-1]["other"]["project_id"] == FIRST
    first, second = answers.draft(problem)["theme"]["questions"]
    assert second["evaluation"] != first["evaluation"]
    assert second["inherited"]["question"] == first["id"]
    assert (second["compares_with"], second["switched_from"]) == (
        first["id"],
        None,
    )
    assert answers.draft(problem)["previous"]["id"] == PROBLEM


def test_remade_environment(answers: Trying) -> None:
    """
    環境を替えて比べる問いの問題が消えたとき, 作り直す前の画面でも, 作り直した後でも,
    前の方策と比べ続けることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    answers.change("2" * 64)
    problem = answers.begin()
    answers.run(problem, simulator=True, environment="own")
    del answers.problems[problem]
    (theme,) = answers.themes()
    first, second = theme["questions"]
    assert first["evaluation"] != second["evaluation"]
    assert second["source"]["problem"]["id"] == PROBLEM
    assert (second["compares_with"], second["switched_from"]) == (
        first["id"],
        None,
    )
    path = f"/themes/{theme['id']}/questions/{second['id']}/problem"
    made = answers.call("POST", path, {"revision": theme["revision"]}, 201)
    first, second = made["questions"]
    assert second["inherited"]["question"] == first["id"]
    assert (second["compares_with"], second["switched_from"]) == (
        first["id"],
        None,
    )
    again = second["problem"]["id"]
    answers.learned.append((SECOND, again))
    assert answers.draft(again)["previous"]["id"] == PROBLEM


def test_remade_source(answers: Trying) -> None:
    """
    環境を替えた問いの前に別のものを測る問いがあっても, 消えた問題は, 比べる方策の問題
    から作り直すことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    answers.change("2" * 64)
    problem = answers.begin()
    answers.run(problem, simulator=True, environment="own")
    (path,) = answers.directory.glob("*/theme.yaml")
    record = yaml.safe_load(path.read_text("utf-8"))
    first, second = record["questions"]
    # 1 つ目の問いの写しを, 別の評価で測る問いとして間に挟む
    text = yaml.safe_dump(first, allow_unicode=True)
    between = yaml.safe_load(text.replace(PROBLEM, "b" * 12))
    between |= {"id": "a" * 12, "evaluation": "c" * 12}
    between["premises"] = second["premises"]
    second["premises"] = [{**second["premises"][0], "question": "a" * 12}]
    record["questions"].insert(1, between)
    other = {**record["evaluations"][0], "id": "c" * 12, "name": "別のもの"}
    record["evaluations"].append(other)
    theme = Theme.model_validate(record)
    names = {PROBLEM: "1 つ目", "b" * 12: "間"}
    start = problem_start(theme, theme.questions[2], names)
    assert start == (PROBLEM, second["evaluation"])


@pytest.mark.parametrize("version", [13, 14, 17, FORMAT_VERSION])
def test_older_environment(answers: Trying, version: int) -> None:
    """
    環境を替えた問いに引き継いだ方策の記録が無い前の版でも, 今までどおり前の方策と比べ,
    今の版の記録には補わないことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    version: int
        記録の版

    Returns
    ----------
    None
    """
    answers.change("2" * 64)
    problem = answers.begin()
    answers.run(problem, simulator=True, environment="own")
    (path,) = answers.directory.glob("*/theme.yaml")
    record = yaml.safe_load(path.read_text("utf-8"))
    record["format_version"] = version
    kept = record["questions"][1]["inherited"]
    record["questions"][1]["inherited"] = None
    for question in record["questions"] if version < 14 else []:
        del question["evaluation_choice"]
        passed = question["passed"] or {}
        for key in ("dropped_rows", "left", "rest_digest"):
            passed.pop(key, None)
    path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    (theme,) = answers.themes()
    first, second = theme["questions"]
    older = version < 14
    assert second["inherited"] == (kept if older else None)
    assert second["compares_with"] == (first["id"] if older else None)
    previous = answers.draft(problem)["previous"]
    assert (previous and previous["id"]) == (PROBLEM if older else None)


def test_other_after_policy(answers: Trying) -> None:
    """
    方策の問いの後で別のものを測ると, 選んだ方策を学習した環境から始めて, どの方策とも
    比べず, 方策に無い定義と設定を引き継ごうとしないことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    done = answers.answer(
        question={"text": "どんな動き方になるか", "kind": "describe"},
        conclusion={
            **CONCLUSION,
            "verdict": None,
            "evidence": sent_evidence(answers.seen(PROBLEM, "describe")),
        },
        next_question={
            **answers.asked("usable"),
            "evaluation_choice": "new",
        },
    )
    assert done["failure"] is None
    problem = str(done["next"]["problem"])
    made = answers.problems[problem]
    copy = answers.root / FIRST / trials.ENVIRONMENT_DIR
    assert (made["source"], made["environment"]) == (PROBLEM, str(copy))
    assert answers.modeled == []
    first, second = done["theme"]["questions"]
    assert (second["evaluation"], second["evaluation_choice"]) == (None, "new")
    assert (second["uncarried"], second["uncarried_settings"]) == (
        False,
        False,
    )
    assert (second["compares_with"], second["switched_from"]) == (
        None,
        first["id"],
    )
    answers.learned.append((SECOND, problem))
    seen = answers.draft(problem)
    assert (seen["trial"], seen["compares"]) == (True, False)
    answers.run(problem, simulator=True, kind="usable", line=0.5)
    assert answers.started[-1]["other"] is None
    assert answers.seen(problem, "usable", line=0.5)["measurement"]


def test_environment_again(answers: Trying) -> None:
    """
    選んだ環境は後から替えられて, 環境を変えて学習し直したら, もう一度選んでもらうこ
    とを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    answers.change("2" * 64)
    problem = answers.begin()
    for pick in ("own", "previous", "own"):
        answers.run(problem, simulator=True, environment=pick)
        trials = answers.seen(problem)["trials"]
        assert (trials["state"], trials["chosen"]) == ("done", pick)
        assert trials["differs"] is True
    # 同じ環境の評価を, 何度も足さない
    assert len(answers.draft(problem)["theme"]["evaluations"]) == 2

    answers.change("3" * 64)
    trials = answers.seen(problem)["trials"]
    assert trials["state"] == "choose"
    assert trials["environment"] == PAST_NAME
    # 前と同じ環境に戻して学習し直していれば, 選ぶものが無い
    answers.change("2" * 64)
    answers.run(problem, simulator=True, environment="previous")
    del answers.codes[SECOND]
    answers.copy_environment(SECOND)
    refused = answers.run(problem, 409, environment="own")
    assert refused["detail"] == NO_CHOICE
    assert answers.seen(problem)["trials"]["differs"] is False


def test_lost_environment(answers: Trying) -> None:
    """
    新しい方策を学習した環境が残っていなければ, 前と同じ環境で比べて, 同じ環境かを確
    かめていないことが限界に残ることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    shutil.rmtree(answers.root / SECOND)
    (answers.root / SECOND).mkdir()
    answers.run(problem)
    seen = answers.seen(problem)
    assert seen["trials"]["state"] == "done"
    assert LOST_ENVIRONMENT in seen["fixed"]


@pytest.mark.parametrize(
    ("losses", "line", "verdicts", "shown"),
    [
        (
            2,
            0.9,
            ["good", "unclear", "bad"],
            "使ってよい線の 90% に届いています。",
        ),
        (50, 0.9, ["bad"], "使ってよい線の 90% に届いていません。"),
    ],
)
def test_first_usable(
    answers: Trying,
    losses: int,
    line: float,
    verdicts: list[str],
    shown: str,
) -> None:
    """
    1 つ目の問いでも, 環境を確かめてから方策を動かして線と比べ, 動かした環境と確かめ
    たことを次の問いでそのまま使うことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    losses: int
        方策が 100 回のうち失敗する回数
    line: float
        使ってよい線
    verdicts: list[str]
        選べる答え
    shown: str
        結果に出る文
    """
    answers.losses[FIRST] = losses
    before = answers.seen(PROBLEM, "usable", line=line)
    assert before["trials"]["state"] == "confirm"
    assert before["trials"]["single"] is True
    assert before["trials"]["environment"] == OWN_NAME
    assert before["fixed"] == [UNCHECKED_LINE] and before["verdicts"]
    sent: dict[str, Any] = {"kind": "usable", "line": line}
    refused = answers.run(PROBLEM, 400, simulator=False, **sent)
    assert refused["detail"] == CONFIRM_FIRST
    assert answers.started == [] and answers.folders() == []

    answers.run(PROBLEM, simulator=True, **sent)
    (body,) = answers.started
    assert body["other"] is None and body["compared"] == 1
    seen = answers.seen(PROBLEM, "usable", line=line)
    assert seen["name"] == SINGLE_NAME and seen["verdicts"] == verdicts
    assert seen["trials"]["headline"].startswith("この方策の成功率は ")
    assert shown in seen["trials"]["headline"]
    assert [(row["name"], row["count"]) for row in seen["trials"]["rows"]] == [
        (RANDOM_POLICY, "10 回"),
        ("この方策", f"{100 - losses} 回"),
    ]
    assert shown in seen["draft"]["answer"]
    assert UNCHECKED_LINE in seen["unfit"] and NOT_TRIED not in seen["fixed"]
    assert any("シミュレータ" in limit for limit in seen["fixed"])
    # 動かしただけでは, テーマはまだ無い
    assert answers.themes() == []
    if "good" not in verdicts:
        refused = answers.answer_first(seen, 400, line=line, verdict="good")
        assert SINGLE_NAME in refused["detail"]
    done = answers.answer_first(
        seen, line=line, verdict=verdicts[0], following=answers.asked("choose")
    )
    (question, _) = done["theme"]["questions"]
    (last,) = question["conclusions"]
    assert UNCHECKED_LINE not in last["limits"]
    assert [item["kind"] for item in last["evidence"]] == [
        "measurement",
        "experiment",
    ]
    assert answers.seen(PROBLEM, "usable", line=line)["keeps"] is True
    assert len(answers.started) == 1

    # 次の問いでは, 確かめ直さずに同じ環境と同じ種で比べる
    (folder,) = answers.folders()
    assert not (folder / "trial.json").exists()
    problem = done["next"]["problem"]
    answers.learned.append((SECOND, problem))
    compared = answers.seen(problem)
    assert compared["trials"]["state"] == "done"
    assert compared["trials"]["single"] is False
    assert answers.started[-1]["evaluation"] == body["evaluation"]
    assert answers.started[-1]["other"] == body["policy"]


def test_first_more(answers: Trying) -> None:
    """
    1 つ目の問いでも, 幅が線をまたげば確定できず, 1 度だけ 400 回に増やせることを確か
    める関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    sent: dict[str, Any] = {"kind": "usable", "line": 0.9}
    answers.run(PROBLEM, simulator=True, **sent)
    seen = answers.seen(PROBLEM, **sent)
    assert seen["verdicts"] == [] and seen["trials"]["more"] == 400
    assert seen["undecided"]["reason"].startswith("100 回動かしても")
    answers.answer_first(seen, 400, line=0.9)
    answers.run(PROBLEM, more=True, **sent)
    assert answers.started[-1]["extended"] is True
    last = answers.seen(PROBLEM, **sent)
    assert last["trials"]["episodes"] == 400 and last["verdicts"]
    assert answers.run(PROBLEM, 409, more=True, **sent)["detail"] == NO_MORE
    done = answers.answer_first(last, line=0.9)
    (question,) = done["theme"]["questions"]
    assert question["episodes"] == 400
    assert answers.environment()["data"]["options"]["episodes"] == 100
    assert answers.seen(PROBLEM, **sent)["trials"]["episodes"] == 400


def test_first_line(answers: Trying) -> None:
    """
    1 つ目の問いで線を書かずに動かしても, 値と限界の注意が入り, 線を書くまでは答えを
    決められないことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    answers.run(PROBLEM, simulator=True, kind="usable")
    seen = answers.seen(PROBLEM, "usable")
    assert seen["undecided"]["reason"] == NO_LINE
    assert seen["trials"]["headline"].endswith("%）です。")
    percent = answers.seen(PROBLEM, "usable", line=90.0)
    assert percent["undecided"]["next"] == WRITE_RATE
    told = answers.seen(PROBLEM, "describe")
    assert told["undecided"] is None
    assert "成功したのは 94 回でした。" in told["draft"]["answer"]
    assert any("シミュレータ" in limit for limit in told["fixed"])
    done = answers.answer(
        question={"text": "どんな動き方になるか", "kind": "describe"},
        conclusion={
            **CONCLUSION,
            "verdict": None,
            "evidence": sent_evidence(told),
        },
        measurement=told["measurement"],
    )
    (last,) = done["theme"]["questions"][0]["conclusions"]
    assert set(told["fixed"]) <= set(last["limits"])


def test_first_stop(answers: Trying) -> None:
    """
    1 つ目の問いで動かしている間は確定できず, 止めれば動かさないまま確定できることを
    確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    sent: dict[str, Any] = {"kind": "usable", "line": 0.9}
    path = f"/problems/{PROBLEM}/trials/stop"
    assert answers.call("POST", path, {}, 409)["detail"] == NOT_MOVING
    answers.status = "running"
    answers.run(PROBLEM, simulator=True, **sent)
    moving = answers.seen(PROBLEM, **sent)
    assert moving["undecided"]["reason"] == UNTRIED_ONE
    assert moving["trials"]["progress"] == [
        {"name": "この方策", "done": 25},
        {"name": RANDOM_POLICY, "done": 25},
    ]
    answers.answer_first(moving, 400, line=0.9)
    answers.call("POST", path, {})
    stopped = answers.seen(PROBLEM, **sent)
    assert stopped["trials"]["state"] == "stopped"
    done = answers.answer_first(stopped, line=0.9)
    (last,) = done["theme"]["questions"][0]["conclusions"]
    assert UNCHECKED_LINE in last["limits"]
    # 確かめた環境は, 動かし終えていなくてもテーマに残る
    assert answers.environment()["simulated_at"] is not None


@pytest.mark.parametrize("settled", [True, False])
@pytest.mark.parametrize("same", [True, False])
def test_first_renewed(answers: Trying, same: bool, settled: bool) -> None:
    """
    1 つ目の問いで学習し直したとき, 同じ環境なら確かめ直さずに動かし, 環境を変えてい
    れば, どちらで比べるかは聞かずに新しい環境を確かめてもらうことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    same: bool
        同じ環境で学習し直したか
    settled: bool
        学習し直す前に答えを確定したか

    Returns
    ----------
    None
    """
    sent: dict[str, Any] = {"kind": "usable", "line": 0.8}
    if not same:
        answers.change("d" * 64)
    answers.finishes[SECOND] = "2099-01-01T00:00:00+09:00"
    answers.run(PROBLEM, simulator=True, **sent)
    before = answers.started[-1]["evaluation"]["data"]["source"]
    if settled:
        answers.answer_first(answers.seen(PROBLEM, **sent), line=0.8)
    answers.learned.append((SECOND, PROBLEM))
    seen = answers.seen(PROBLEM, **sent)
    assert seen["trials"]["state"] == ("done" if same else "confirm")
    assert seen["trials"]["environment"] == OWN_NAME
    assert seen["trials"]["differs"] is False
    if not same:
        refused = answers.run(PROBLEM, 400, simulator=False, **sent)
        assert refused["detail"] == CONFIRM_FIRST
        answers.run(PROBLEM, simulator=True, **sent)
        seen = answers.seen(PROBLEM, **sent)
    after = answers.started[-1]["evaluation"]["data"]["source"]
    assert answers.started[-1]["policy"]["project_id"] == SECOND
    assert (after == before) is same and Path(after).is_dir()
    assert seen["trials"]["rows"][-1]["count"] == "100 回"
    assert len(answers.folders()) == 1
    if not settled:
        answers.answer_first(seen, line=0.8)
        assert answers.environment()["data"]["source"] == after


@pytest.mark.parametrize("settled", [True, False])
def test_first_late_copy(answers: Trying, settled: bool) -> None:
    """
    環境を残していない実験の方策も, 今の環境をコピーして動かせることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    settled: bool
        動かす前に答えを確定してあるか

    Returns
    ----------
    None
    """
    shutil.rmtree(answers.root / FIRST / "environment")
    sent: dict[str, Any] = {"kind": "usable", "line": 0.8}
    seen = answers.seen(PROBLEM, **sent)
    assert seen["trials"]["copied"] is False
    if settled:
        answers.answer_first(seen, line=0.8)
    answers.run(PROBLEM, simulator=True, **sent)
    seen = answers.seen(PROBLEM, **sent)
    assert seen["trials"]["state"] == "done" and seen["verdicts"]
    source = Path(answers.started[-1]["evaluation"]["data"]["source"])
    assert source.is_relative_to(answers.directory)


def test_first_refused(answers: Trying) -> None:
    """
    1 つ目の問いの方策を動かせなければ理由を伝え, 動かさないまま確定できることを確か
    める関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    sent: dict[str, Any] = {"kind": "usable", "line": 0.8}
    for refusal, reason in (
        ((400, REFUSED), REFUSED),
        ((404, "無い実験"), LOST_ONE),
    ):
        answers.refusal = refusal
        assert answers.run(PROBLEM, 409, simulator=True, **sent)
        seen = answers.seen(PROBLEM, **sent)
        assert seen["reason"] == reason and seen["verdicts"]
        assert seen["fixed"] == [UNCHECKED_LINE]


def test_first_reward(answers: Trying) -> None:
    """
    環境が成功を知らせなければ, 1 つ目の問いでも報酬の合計の平均を線と比べることを確
    かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    answers.tells = False
    sent: dict[str, Any] = {"kind": "usable", "line": 0.5}
    before = answers.seen(PROBLEM, **sent)
    assert UNCOUNTED not in before["draft"]["answer"]
    answers.run(PROBLEM, simulator=True, **sent)
    seen = answers.seen(PROBLEM, **sent)
    assert "この方策の報酬の合計の平均は 1.3（幅は" in seen["draft"]["answer"]
    assert "使ってよい線の 0.5 に届いています。" in seen["draft"]["answer"]
    assert (
        "100 回動かしました。でたらめに動く方策では、報酬の合計の平均は 0."
        in seen["draft"]["answer"]
    )
    assert seen["verdicts"][0] == "good"


def test_even_random_policy() -> None:
    """
    でたらめに動く方策の値が線に届かなくても, 差がはっきりしなければ, 「使ってよい」と
    言い切れない理由を返すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    for low, high, told in (
        (0.1, 0.5, []),
        (0.0, 0.5, [EVEN_RANDOM]),
        (-0.1, 0.5, [EVEN_RANDOM]),
        (None, None, [EVEN_RANDOM]),
        (-0.5, -0.1, [BEHIND_RANDOM]),
    ):
        gap = {"low": low, "high": high}
        simple = {"measurement": {"metrics": []}, "gap": gap}
        reply = {"simple": simple, "answer": {"reasons": [REACHED]}}
        assert random_doubts(reply) == told


@pytest.mark.parametrize(
    ("losses", "chance", "told", "limited"),
    [
        (2, 90, [], False),
        (2, 52, [], True),
        # 線に届くかは値で決まる. 幅は線をまたいでいる
        (2, 48, [NEAR_LINE], False),
        (2, 10, [LOOSE_LINE], False),
        (2, 2, [LOOSE_LINE, EVEN_RANDOM.replace("ただし", "また")], False),
        (30, 20, [LOOSE_LINE, BEHIND_RANDOM.replace("ただし", "また")], False),
        (38, 42, [NEAR_LINE, EVEN_RANDOM.replace("ただし", "また")], False),
    ],
)
def test_random_policy(
    answers: Trying, losses: int, chance: int, told: list[str], limited: bool
) -> None:
    """
    線に届いていても, でたらめに動く方策よりはっきり良くなければ「使ってよい」にせず,
    理由と次にすることを伝えることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者
    losses: int
        学習した方策が 100 回のうち失敗する回数
    chance: int
        でたらめに動く方策が 100 回のうち失敗する回数
    told: list[str]
        線に届いていることの後に続く理由
    limited: bool
        でたらめに動く方策でも線に届くかがはっきりしないことが, 限界に残るか

    Returns
    ----------
    None
    """
    answers.losses.update({FIRST: losses, RANDOM: chance})
    sent: dict[str, Any] = {"kind": "usable", "line": 0.5}
    before = answers.seen(PROBLEM, **sent)
    assert before["trials"]["simple"] is True
    assert answers.seen(PROBLEM, "usable")["trials"]["simple"] is False
    answers.run(PROBLEM, simulator=True, **sent)
    seen = answers.seen(PROBLEM, **sent)
    reached = "使ってよい線の 50% に届いています。"
    draft = seen["draft"]["answer"]
    assert "".join([reached, *told, "100 回動かして"]) in draft
    assert draft.endswith(f"でたらめに動く方策では {100 - chance} 回でした。")
    verdicts = ["unclear", "bad"] if told else ["good", "unclear", "bad"]
    assert seen["verdicts"] == verdicts
    assert seen["draft"]["verdict"] == verdicts[0]
    assert (UNSURE_RANDOM in seen["fixed"]) is limited
    done = answers.answer_first(seen, line=0.5, verdict=verdicts[0])
    (last,) = done["theme"]["questions"][0]["conclusions"]
    assert last["verdict"] == verdicts[0]


def test_broken_random_policy(answers: Trying) -> None:
    """
    でたらめに動く方策だけを動かせなければ, 理由を伝えて「使ってよい」にしないことを
    確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    answers.losses[FIRST] = 0
    answers.broken = "環境でエラーが出ました。"
    sent: dict[str, Any] = {"kind": "usable", "line": 0.9}
    answers.run(PROBLEM, simulator=True, **sent)
    seen = answers.seen(PROBLEM, **sent)
    assert seen["verdicts"] == ["unclear", "bad"]
    assert (
        "線が低すぎないかは確かめられていません。環境でエラーが出ました。"
        in seen["trials"]["headline"]
    )
    assert [row["name"] for row in seen["trials"]["rows"]] == ["この方策"]


def test_line_after_running(answers: Trying) -> None:
    """
    動かした後に線を書くと, でたらめに動く方策を足して動かし, その間に止めても, 線を消
    せば前の結果に戻ることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    path = f"/problems/{PROBLEM}/trials/stop"
    answers.run(PROBLEM, simulator=True, kind="describe")
    assert answers.seen(PROBLEM, "describe")["trials"]["state"] == "done"
    assert "line" not in answers.started[-1]["question"]

    answers.status = "running"
    lined = answers.seen(PROBLEM, "usable", line=0.9)
    assert lined["trials"]["state"] == "running"
    assert len(answers.started) == 2
    answers.call("POST", path, {})
    # 線を直しても, 止めたものを動かし直さない
    for line in (0.9, 0.8):
        lined = answers.seen(PROBLEM, "usable", line=line)
        assert lined["trials"]["state"] == "stopped"
    assert answers.seen(PROBLEM, "describe")["trials"]["state"] == "done"
    assert len(answers.started) == 2


def test_line_removed_while_stopped(answers: Trying) -> None:
    """
    学習した方策を動かし終える前に止めたら, 線を消しても動かし直さないことを確かめる
    関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    answers.status = "running"
    answers.run(PROBLEM, simulator=True, kind="usable", line=0.9)
    seen = answers.seen(PROBLEM, "describe")
    assert seen["trials"]["state"] == "running"
    answers.call("POST", f"/problems/{PROBLEM}/trials/stop", {})
    seen = answers.seen(PROBLEM, "describe")
    assert seen["trials"]["state"] == "stopped"
    assert len(answers.started) == 1


def test_retrained_count(answers: Trying) -> None:
    """
    学習し直しながら同じ種で動かした方策の数が, 環境を変えても, 答えを確定して次の問
    いに進んでも減らず, 答えの限界に残ることを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """

    def train(job: str, problem: str, day: int, code: str) -> None:
        answers.losses[job], answers.rewards[job] = 2, 1.0
        answers.codes[job] = code
        answers.finishes[job] = f"2099-01-0{day}T00:00:00+09:00"
        answers.copy_environment(job)
        answers.learned.append((job, problem))

    def told(count: int) -> str:
        return str(SAME_STARTS.format(count=100, compared=count))

    sent: dict[str, Any] = {"kind": "usable", "line": 0.8}
    answers.codes[FIRST] = "1" * 64
    answers.copy_environment(FIRST)
    answers.run(PROBLEM, simulator=True, **sent)
    for _ in range(2):
        first = answers.seen(PROBLEM, **sent)
        assert first["trials"]["state"] == "done"
        assert "個の方策を比べてきた" not in "".join(first["fixed"])

    # 同じ環境で学習し直すと, 画面を開いただけで動かす
    train("c" * 12, PROBLEM, 1, "1" * 64)
    assert told(2) in answers.seen(PROBLEM, **sent)["fixed"]
    # 報酬を変えるなど, 環境を直して学習し直した方策も数える
    train("d" * 12, PROBLEM, 2, "2" * 64)
    assert answers.seen(PROBLEM, **sent)["trials"]["state"] == "confirm"
    answers.run(PROBLEM, simulator=True, **sent)
    seen = answers.seen(PROBLEM, **sent)
    assert [limit for limit in seen["fixed"] if "比べてきた" in limit] == [
        told(3)
    ]
    done = answers.answer_first(
        seen, line=0.8, verdict="good", following=answers.asked("choose")
    )
    (last,) = done["theme"]["questions"][0]["conclusions"]
    assert told(3) in last["limits"]
    assert answers.seen(PROBLEM, **sent)["keeps"] is True

    # 次の問いで学習し直したときも, 前の問いで試した数に続けて数える
    problem = done["next"]["problem"]
    for day, job in ((3, "e" * 12), (4, "f" * 12)):
        train(job, problem, day, "2" * 64)
        assert told(day + 1) in answers.seen(problem)["fixed"]
    # 後の問いで動かした方策は, 前の答えの限界には数えない
    again = answers.seen(PROBLEM, **sent)
    assert told(3) in again["fixed"] and again["keeps"] is True


def test_untried_policy_is_not_counted(answers: Trying) -> None:
    """
    動かさずに確定した方策は, 学習し直した方策の限界の数に入れないことを確かめる関数

    Parameters
    ----------
    answers: Trying
        利用者

    Returns
    ----------
    None
    """
    sent: dict[str, Any] = {"kind": "usable", "line": 0.8}
    answers.answer_first(answers.seen(PROBLEM, **sent), line=0.8)
    answers.finishes[SECOND] = "2099-01-01T00:00:00+09:00"
    answers.learned.append((SECOND, PROBLEM))
    answers.run(PROBLEM, simulator=True, **sent)
    seen = answers.seen(PROBLEM, **sent)
    assert seen["trials"]["state"] == "done"
    assert "比べてきた" not in "".join(seen["fixed"])


def test_shell_policy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    本物の段階で, 引き継ぐ分析の手順が無い強化学習の問題からも, 次の問いの問題を作
    れることを確かめる関数

    手順の引き継ぎを段階が断ると, 作った問題が消えて次の問いへ進めない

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
    headers = {"x-studio-token": TOKEN}

    def call(method: str, path: str, body: Any = None) -> Any:
        response = client.request(
            method, f"/api{path}", json=body, headers=headers
        )
        assert response.status_code in (200, 201), response.text
        return response.json()

    problem = call("POST", "/problem/problems", {"name": "歩き方"})["id"]
    for key, value in POLICY:
        sent = {"id": key, "value": value}
        call("PUT", f"/problem/problems/{problem}/answers", sent)
    seen = call("GET", f"/studio/problems/{problem}/answer")
    assert seen["policy"] is True
    done = call(
        "POST",
        f"/studio/problems/{problem}/answer",
        {
            "goal": "転ばずに歩かせる",
            "evaluation": seen["draft"]["evaluation"],
            "question": {"text": "歩けるか", "kind": "describe"},
            "conclusion": {"answer": "3 歩で転ぶ"},
            "next_question": {
                "text": "報酬を変えると良くなるか",
                "kind": "describe",
            },
        },
    )
    assert done["failure"] is None
    made = done["next"]["problem"]
    assert call("GET", f"/problem/problems/{made}")["skeleton_type"] == (
        "policy"
    )
    path, previous = (
        call("GET", f"/problem/problems/{item}/owned")["problem_file"]
        for item in (made, problem)
    )
    sent = {"path": path, "previous": previous}
    assert call("POST", "/data/problems/carry", sent) == {"parts": []}
