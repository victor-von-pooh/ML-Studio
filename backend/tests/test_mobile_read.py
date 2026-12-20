import asyncio
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from ml_quest.verdict import TITLES as VERDICT_TITLES
from starlette.types import ASGIApp, Receive, Scope, Send
from test_mobile import MOBILE_TOKEN, TOKEN, build_app

from ml_studio.mobile import create_mobile_api
from ml_studio.stages import (
    ALLOWED_CALLS,
    MAX_CONCURRENT,
    STAGE_NAMES,
    StageClient,
    pick_result_job,
)

# 段階の API の返すものに混ぜる, 外に出してはいけない値
LEAK = "secret-local-value"

# 実験の名前, 日付, 時刻と, 学習・評価の段階の実験の ID
RUN_ID = "run-1/2026-11-01/10-00-00"

# 問題の識別子 (12 桁の 16 進)
PROBLEM = "0123456789ab"


def make_job(
    job: str, problem: Any = PROBLEM, state: str = "running", **extra: Any
) -> dict[str, Any]:
    """
    学習・評価の段階の JobInfo に似た応答を作る関数 (外に出さない値入り)

    Parameters
    ----------
    job: str
        ジョブの識別子
    problem: Any = PROBLEM
        問題の識別子 (形の違う値も渡せる)
    state: str = "running"
        ジョブの状態
    **extra: Any
        上書きする項目

    Returns
    ----------
    info: dict[str, Any]
        ジョブの応答
    """
    info: dict[str, Any] = {
        "id": job,
        "project_id": "proj-1",
        "project_name": "p",
        "script": LEAK,
        "config": LEAK,
        "created_at": "2026-11-01T10:00:00+09:00",
        "finished_at": None,
        "status": "running",
        "hostname": LEAK,
        "return_code": None,
        "state": state,
        "remaining_sec": 12.5,
        "problem_id": problem,
        "run_id": RUN_ID,
        "config_text": LEAK,
        "run": {
            "id": RUN_ID,
            "name": "run-1",
            "epochs": 2,
            "planned_epochs": 10,
            "duration_sec": 30.0,
            "error": LEAK,
            "best": {
                "monitor": "valid/acc",
                "epoch": 2,
                "mode": "max",
                "value": 0.9,
            },
        },
        "progress": {
            "epoch": 3,
            "total_epochs": 10,
            "elapsed_sec": 45.5,
            "phase": "train",
            "batch": 1,
            "total_batches": 2,
        },
    }
    info.update(extra)

    return info


class Recorder:
    """段階の API の前に置き, 呼ばれたパスとメソッドを記録する ASGI"""

    def __init__(
        self, stage: str, app: ASGIApp, calls: list[tuple[str, str, str]]
    ):
        # 段階の鍵, 段階の API, 記録の置き場
        self.stage = stage
        self.app = app
        self.calls = calls

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """
        記録して段階の API に渡す関数

        Parameters
        ----------
        scope: Scope
            ASGI の scope
        receive: Receive
            受け取り
        send: Send
            送り

        Returns
        ----------
        None
        """
        self.calls.append((self.stage, scope["method"], scope["path"]))
        await self.app(scope, receive, send)


def fake_stages(state: dict[str, Any]) -> dict[str, FastAPI]:
    """
    段階の API の代わりの FastAPI を作る関数

    Parameters
    ----------
    state: dict[str, Any]
        返すもの (jobs, bundles, results, history, run_results, problems,
        fail, slow, fail_jobs, fail_run_results)

    Returns
    ----------
    apis: dict[str, FastAPI]
        段階の鍵ごとの API
    """
    apis = {key: FastAPI() for key in STAGE_NAMES}

    async def guard(stage: str) -> None:
        # 落ちる段階と遅い段階の再現
        if stage in state.get("fail", ()):
            raise HTTPException(500, LEAK)
        if stage in state.get("slow", ()):
            await asyncio.sleep(5)

    @apis["problem"].get("/problems")
    async def problems() -> Any:
        await guard("problem")
        return state["problems"]

    for key, api in apis.items():

        async def progress(
            problem: str, part: Optional[str] = None, key: str = key
        ) -> Any:
            await guard(key)
            state.setdefault("progress_calls", []).append((key, part))
            # 段に分けた問題の段ごとの進み (段を選ばない進みは progress)
            if part is not None:
                return state.get("part_progress", {}).get((key, part))
            return state["progress"].get(key)

        api.add_api_route("/progress", progress, methods=["GET"])

    @apis["train"].get("/jobs")
    async def jobs() -> Any:
        await guard("train")
        if state.get("fail_jobs"):
            raise HTTPException(500, LEAK)
        # 読み直しで終了時刻が付く段階の再現
        if "on_jobs" in state:
            state["on_jobs"]()
        return state["jobs"]

    @apis["train"].get("/jobs/{job}")
    async def job(job: str) -> Any:
        await guard("train")
        found = [item for item in state["jobs"] if item["id"] == job]
        if not found:
            raise HTTPException(404, LEAK)
        return found[0]

    @apis["train"].post("/jobs/{job}/stop")
    async def stop(job: str, body: dict[str, Any]) -> Any:
        await guard("train")
        state.setdefault("stops", []).append((job, body))
        # 頼んだときにジョブが変わる場合 (確かめた後に終わったなど)
        if "jobs_after_stop" in state:
            state["jobs"] = state["jobs_after_stop"]
        if state.get("stop_status"):
            raise HTTPException(state["stop_status"], LEAK)
        if "stop_result" in state:
            return state["stop_result"]
        found = [item for item in state["jobs"] if item["id"] == job]
        if not found:
            raise HTTPException(404, LEAK)
        return found[0]

    @apis["train"].post("/jobs/{job}/rerun", status_code=201)
    async def rerun(job: str, request: Request) -> Any:
        await guard("train")
        state.setdefault("reruns", []).append(job)
        state.setdefault("rerun_bodies", []).append(await request.body())
        if "on_rerun" in state:
            await state["on_rerun"]()
        if state.get("rerun_status"):
            raise HTTPException(
                state["rerun_status"], state.get("rerun_detail", LEAK)
            )
        if "rerun_result" in state:
            return state["rerun_result"]
        if not any(item["id"] == job for item in state["jobs"]):
            raise HTTPException(404, LEAK)
        return make_job(f"{job}-again")

    @apis["train"].get("/projects/{project}/runs/{name}/{date}/{time}/history")
    async def history(project: str, name: str, date: str, time: str) -> Any:
        await guard("train")
        if "history" not in state:
            raise HTTPException(404, LEAK)
        return state["history"]

    @apis["train"].get("/projects/{project}/runs/{name}/{date}/{time}/results")
    async def run_results(
        project: str, name: str, date: str, time: str
    ) -> Any:
        await guard("train")
        if state.get("fail_run_results"):
            raise HTTPException(500, LEAK)
        # 実験ごとの判定 (無い実験は判定の無い結果)
        found = state.get("run_results", {}).get(f"{name}/{date}/{time}")
        if found is None:
            return {"verdict": None, "notices": [LEAK]}
        return found

    @apis["infer"].get("/bundles")
    async def bundles() -> Any:
        await guard("infer")
        return state["bundles"]

    @apis["infer"].get("/chains/{problem}")
    async def chains(problem: str) -> Any:
        await guard("infer")
        # 段に分けた問題でなければ推論の段階と同じく 422
        if problem not in state.get("chains", {}):
            raise HTTPException(422, LEAK)
        return state["chains"][problem]

    @apis["infer"].get("/results/{result}")
    async def result(result: str) -> Any:
        await guard("infer")
        found = [item for item in state["results"] if item["id"] == result]
        if not found:
            raise HTTPException(404, LEAK)
        return found[0]

    @apis["infer"].get("/results/{result}/rows")
    async def rows(
        result: str, offset: int = 0, limit: int = 50, action: Any = None
    ) -> Any:
        await guard("infer")
        # 結果ごとの {"true": 応答, "false": 応答} (offset と limit は記録だけ)
        found = state.get("rows", {}).get(result)
        if found is None:
            raise HTTPException(404, LEAK)
        state.setdefault("row_calls", []).append(
            {"action": action, "offset": offset, "limit": limit}
        )
        return found[action]

    @apis["infer"].get("/results")
    async def results(bundle: str) -> Any:
        await guard("infer")
        if bundle in state.get("fail_bundles", ()):
            raise HTTPException(500, LEAK)
        if bundle in state.get("slow_bundles", ()):
            await asyncio.sleep(5)
        return [
            item for item in state["results"] if item["bundle_id"] == bundle
        ]

    return apis


def make_state() -> dict[str, Any]:
    """
    テストの段階の API の返すものを作る関数

    Parameters
    ----------
    None

    Returns
    ----------
    state: dict[str, Any]
        problems, progress, jobs, history, bundles, results
    """
    bundle = {
        "id": "b-1",
        "name": "写真の推論パッケージ",
        "path": LEAK,
        "ok": True,
        "problem_id": PROBLEM,
        "problem_ids": [],
        "accepts_photo": True,
        "description": {"kind": "image", "path": LEAK},
    }
    state = {
        "problems": [
            {
                "id": PROBLEM,
                "name": "解約",
                "updated_at": LEAK,
                "broken": None,
                "uses_ml": True,
            },
            {"id": "ffffffffffff", "name": "壊れ", "broken": LEAK},
            {"id": "a/b", "name": "悪い識別子", "broken": None},
        ],
        "progress": {
            key: {
                "state": "done",
                "summary": "済み",
                "back": None,
                "path": LEAK,
            }
            for key in STAGE_NAMES
        },
        "jobs": [
            make_job("job-new", state="finishing"),
            make_job(
                "job-done",
                state="completed",
                progress=None,
                finished_at="2026-11-01T11:00:00+09:00",
            ),
            make_job("job-other", problem="other"),
            make_job("job-none", problem=None, state="newstate"),
            make_job("bad.id"),
        ],
        "history": {
            "columns": [
                "epoch",
                "train/loss",
                "valid/loss",
                "valid/acc",
                "lr",
            ],
            "rows": [
                {
                    "epoch": 1,
                    "train/loss": 1.0,
                    "valid/loss": 1.2,
                    "valid/acc": 0.5,
                    "lr": 0.1,
                },
                {
                    "epoch": 2,
                    "train/loss": 0.8,
                    "valid/loss": None,
                    "valid/acc": 0.9,
                    "lr": 0.1,
                },
            ],
        },
        "bundles": [
            bundle,
            {
                **bundle,
                "id": "b-2",
                "name": "表の推論パッケージ",
                "accepts_photo": False,
                "problem_id": None,
                "problem_ids": [PROBLEM],
                "description": {"kind": "table"},
            },
            {**bundle, "id": "b-3", "problem_id": "other"},
            {**bundle, "id": "b/4"},
        ],
        "results": [
            {
                "id": "r-1",
                "bundle_id": "b-1",
                "bundle": LEAK,
                "created_at": "2026-11-01T10:00:00+09:00",
                "source": LEAK,
                "path": LEAK,
                "summary": LEAK,
                "brief": {
                    "decided": "決めた",
                    "verdict": "reliable",
                    "level": "good",
                    "reason": "信頼できる",
                    "next": "次",
                    "x": LEAK,
                },
                "experiment_verdict": {
                    "level": "good",
                    "title": "比べる相手を上回りました",
                    "text": LEAK,
                    "chance": LEAK,
                    "split": LEAK,
                },
                "job": "abc123def456",
            },
            {
                "id": "r-2",
                "bundle_id": "b-2",
                "bundle": "x",
                "created_at": "2026-11-02T10:00:00+09:00",
                "brief": None,
                "job": LEAK,
            },
            {
                "id": "r-3",
                "bundle_id": "b-3",
                "created_at": None,
                "brief": None,
            },
        ],
    }

    return state


class Setup:
    """スマホ用の API の TestClient と, 段階の API の呼ばれた記録"""

    def __init__(
        self,
        state: dict[str, Any],
        timeout: float = 5.0,
        clock: Optional[Callable[[], datetime]] = None,
    ):
        # 段階の API の呼ばれた (段階, メソッド, パス) の並びと, クライアント
        self.calls: list[tuple[str, str, str]] = []
        apis = {
            key: Recorder(key, api, self.calls)
            for key, api in fake_stages(state).items()
        }
        self.client = TestClient(
            create_mobile_api("ML-Studio", "0", apis, timeout, clock=clock)
        )

    def get(self, path: str) -> Any:
        """
        スマホ用の API を GET で呼ぶ関数

        Parameters
        ----------
        path: str
            /api/mobile/v1 の後のパス

        Returns
        ----------
        response: Any
            応答
        """
        return self.client.get(path)


def test_problems() -> None:
    """
    問題の一覧が v1 の項目だけで, 段階ごとの進みを持つことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(make_state())
    response = setup.get("/problems")
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["id"] for item in items] == [PROBLEM]
    assert set(items[0]) == {
        "id",
        "name",
        "progress",
        "parts",
        "part_progress",
    }
    # 段が 1 つの問題は段の値が空
    assert items[0]["parts"] == [] and items[0]["part_progress"] == []
    assert items[0]["name"] == "解約"
    assert set(items[0]["progress"]) == set(STAGE_NAMES)
    for progress in items[0]["progress"].values():
        assert progress == {"state": "done", "summary": "済み", "back": None}
    assert LEAK not in response.text


def test_problems_stage_down() -> None:
    """
    進みを読めない段階だけが null になり, 問題の一覧が落ちると 502 に
    なることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 落ちた段階と遅い段階と, 形の違う進みの null
    state = make_state()
    state["fail"] = ["data"]
    state["slow"] = ["model"]
    state["progress"]["infer"] = {"state": "?", "summary": "x"}
    setup = Setup(state, timeout=0.2)
    progress = setup.get("/problems").json()["items"][0]["progress"]
    assert progress["data"] is None
    assert progress["model"] is None
    assert progress["infer"] is None
    assert progress["problem"]["state"] == "done"
    assert progress["train"]["state"] == "done"

    # 問題の設定の段階が落ちると 502 (段階の名前だけ)
    state = make_state()
    state["fail"] = ["problem"]
    response = Setup(state).get("/problems")
    assert response.status_code == 502
    assert response.json() == {
        "detail": "問題の設定の段階が応答しません。"
        + "Mac の ML-Studio を起動し直してから、もう一度試してください。"
    }
    state["fail"] = []
    state["slow"] = ["problem"]
    response = Setup(state, timeout=0.2).get("/problems")
    assert response.status_code == 502
    assert LEAK not in response.text


def test_training() -> None:
    """
    ジョブが問題で絞られ, 状態が JobInfo の state の写しで, v1 の項目
    だけであることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(make_state())
    response = setup.get(f"/problems/{PROBLEM}/training")
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["job"] for item in items] == ["job-new", "job-done"]
    assert [item["state"] for item in items] == ["finishing", "completed"]
    for item in items:
        assert set(item) == {
            "job",
            "state",
            "state_name",
            "started_at",
            "finished_at",
            "epoch",
            "elapsed_sec",
            "remaining_sec",
            "may_stop_early",
            "remaining_after",
            "warning",
            "part",
            "early_stop",
        }
    assert items[0] == {
        "job": "job-new",
        "state": "finishing",
        "state_name": "終了処理中",
        "started_at": "2026-11-01T10:00:00+09:00",
        "finished_at": None,
        "epoch": {"current": 3, "total": 10},
        "elapsed_sec": 45.5,
        "remaining_sec": 12.5,
        "may_stop_early": False,
        "remaining_after": None,
        "warning": "none",
        "part": None,
        "early_stop": None,
    }
    assert items[1]["epoch"] == {"current": 2, "total": 10}
    assert items[1]["elapsed_sec"] == 30.0
    assert items[1]["finished_at"] == "2026-11-01T11:00:00+09:00"
    assert LEAK not in response.text

    # 早期終了を使う学習は, 残りを上限として出せるように写す (真偽値でな
    # い値は偽)
    state = make_state()
    state["jobs"][0]["may_stop_early"] = True
    state["jobs"][1]["may_stop_early"] = "yes"
    items = Setup(state).get(f"/problems/{PROBLEM}/training").json()["items"]
    assert [item["may_stop_early"] for item in items] == [True, False]
    # 残りがいつ出るかは, 知っている値だけを写す
    state = make_state()
    state["jobs"][0]["remaining_after"] = "valid"
    state["jobs"][1]["remaining_after"] = "later"
    items = Setup(state).get(f"/problems/{PROBLEM}/training").json()["items"]
    assert [item["remaining_after"] for item in items] == ["valid", None]

    # 知らない状態の写しと, 問題の無いジョブ
    state = make_state()
    state["jobs"][0]["problem_id"] = "other"
    state["jobs"][1]["problem_id"] = "other"
    state["jobs"][3]["problem_id"] = PROBLEM
    items = Setup(state).get(f"/problems/{PROBLEM}/training").json()["items"]
    assert [(i["job"], i["state"]) for i in items] == [
        ("job-none", "newstate")
    ]
    state["jobs"] = []
    assert Setup(state).get("/problems/none/training").json() == {"items": []}


def test_running_training() -> None:
    """
    動いている学習が, 問題の名前付きで新しい順に返ることを確かめる関数

    読めない問題のジョブ, 終わったジョブ, 上限を超えた件数の扱いも確かめる

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [
        make_job("job-new", state="finishing"),
        make_job("job-done", state="completed"),
        make_job(
            "job-old", state="running", created_at="2026-10-01T10:00:00+09:00"
        ),
        make_job("job-other", problem="other"),
        make_job("job-broken", problem="ffffffffffff"),
        make_job("job-none", problem=None),
        make_job("job-list", problem=["x"]),
        make_job("job-dict", problem={"x": 1}),
        make_job("job-unknown", state="unknown"),
    ]
    setup = Setup(state)
    response = setup.get("/training/running")
    assert response.status_code == 200
    body = response.json()
    assert body["truncated"] is False
    assert [item["job"] for item in body["items"]] == ["job-new", "job-old"]
    assert body["items"][0] == {
        "problem": PROBLEM,
        "problem_name": "解約",
        "job": "job-new",
        "state": "finishing",
        "state_name": "終了処理中",
        "started_at": "2026-11-01T10:00:00+09:00",
        "epoch": {"current": 3, "total": 10},
        "warning": "none",
        "part": None,
    }
    assert LEAK not in response.text
    # 段階への呼び出しは問題の一覧とジョブの一覧の GET だけ
    assert {call[:2] for call in setup.calls} == {
        ("problem", "GET"),
        ("train", "GET"),
    }

    # 上限を超えたら新しい順に切り, truncated を真にする
    state["jobs"] = [
        make_job(
            f"job-{index}", created_at=f"2026-11-01T10:{index:02d}:00+09:00"
        )
        for index in range(51)
    ]
    body = Setup(state).get("/training/running").json()
    assert len(body["items"]) == 50
    assert body["items"][0]["job"] == "job-50"
    assert body["items"][-1]["job"] == "job-1"
    assert body["truncated"] is True


def test_running_training_order() -> None:
    """
    並びが時差を考えた開始時刻の新しい順で, 読めない時刻が最後で,
    同じ時刻が段階の並びのままであることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    # 時刻は UTC にすると 01:00 (a), 02:00 (b), 02:00 (c), 00:30 (d)
    state["jobs"] = [
        make_job("a", created_at="2026-11-01T10:00:00+09:00"),
        make_job("none", created_at=None),
        make_job("b", created_at="2026-11-01T02:00:00Z"),
        make_job("bad", created_at="2026-11-01T02:00:00"),
        make_job("c", created_at="2026-11-01T02:00:00+00:00"),
        make_job("d", created_at="2026-11-01T00:30:00+00:00"),
    ]
    items = Setup(state).get("/training/running").json()["items"]
    # 文字の比べ方なら a が先頭になるので, 時差を考えていることも確かめる
    assert [item["job"] for item in items] == [
        "b",
        "c",
        "a",
        "d",
        "none",
        "bad",
    ]


def test_running_training_stage_failure() -> None:
    """
    問題の一覧か学習の一覧が読めない, または並びでないとき 502 に
    なることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    for stage in ("problem", "train"):
        state = make_state()
        state["fail"] = [stage]
        response = Setup(state).get("/training/running")
        assert response.status_code == 502
        assert LEAK not in response.text

        # 並びでない応答も 502 (空の一覧にしない)
        state = make_state()
        state["problems" if stage == "problem" else "jobs"] = {"x": 1}
        response = Setup(state).get("/training/running")
        assert response.status_code == 502
        assert LEAK not in response.text


def test_curve() -> None:
    """
    曲線が loss と見張る指標の列だけを持ち, 値の無い点を除くことを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(make_state())
    response = setup.get("/jobs/job-new/curve")
    assert response.status_code == 200
    assert response.json() == {
        "x": "epoch",
        "monitor": "valid/acc",
        "series": [
            {"name": "train/loss", "points": [[1, 1.0], [2, 0.8]]},
            {"name": "valid/loss", "points": [[1, 1.2]]},
            {"name": "valid/acc", "points": [[1, 0.5], [2, 0.9]]},
        ],
    }
    assert ("train", "GET", f"/projects/proj-1/runs/{RUN_ID}/history") in (
        setup.calls
    )

    # 日本語の名前の実験も, 名前を符号化して呼び, 段階は元の名前で受け取り,
    # 推移を返す
    state = make_state()
    state["jobs"][0]["run_id"] = "傘は5mm以上/2026-11-01/10-00-00"
    setup = Setup(state)
    assert len(setup.get("/jobs/job-new/curve").json()["series"]) == 3
    assert (
        "train",
        "GET",
        "/projects/proj-1/runs/傘は5mm以上/2026-11-01/10-00-00/history",
    ) in setup.calls

    # 推移に無い列は系列に出さない
    state = make_state()
    state["history"]["columns"] = ["epoch", "train/loss"]
    series = Setup(state).get("/jobs/job-new/curve").json()["series"]
    assert [item["name"] for item in series] == ["train/loss"]


def test_curve_empty_and_errors() -> None:
    """
    実験が無いかパスに使えない値では段階の実験を呼ばずに空の系列を返し,
    ジョブが無ければ 404, 段階が落ちれば 502 になることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 実験が無い, 実験の場所に使えない値, 推移が無い (404) の空の系列
    for change in (
        {"run_id": None, "run": None},
        {"project_id": "../x"},
        {"run_id": "a/../b/c"},
        {"run_id": "a/b"},
    ):
        state = make_state()
        state["jobs"][0].update(change)
        setup = Setup(state)
        response = setup.get("/jobs/job-new/curve")
        assert response.status_code == 200
        assert response.json()["series"] == []
        assert not any("history" in call[2] for call in setup.calls)
    state = make_state()
    del state["history"]
    response = Setup(state).get("/jobs/job-new/curve")
    assert response.status_code == 200
    assert response.json()["series"] == []

    # ジョブが無い (段階の文を出さない) と, 段階が落ちた場合
    response = Setup(make_state()).get("/jobs/nothing/curve")
    assert response.status_code == 404
    assert response.json() == {
        "detail": "ジョブが見つかりません。一覧を読み直してください。"
    }
    state = make_state()
    state["fail"] = ["train"]
    response = Setup(state).get("/jobs/job-new/curve")
    assert response.status_code == 502
    assert response.json() == {
        "detail": "学習・評価の段階が応答しません。"
        + "Mac の ML-Studio を起動し直してから、もう一度試してください。"
    }


def test_results() -> None:
    """
    結果が問題の推論パッケージ (problem_id か problem_ids が合う) だけで, 新しい順に
    v1 の項目だけで並ぶことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(make_state())
    response = setup.get(f"/problems/{PROBLEM}/results")
    assert response.status_code == 200
    items = response.json()["items"]
    # b-2 は problem_ids だけで合い, b-3 は他の問題で, b/4 は識別子が悪い
    assert [item["id"] for item in items] == ["r-2", "r-1"]
    assert items[0] == {
        "id": "r-2",
        "bundle": "表の推論パッケージ",
        "kind": "table",
        "kind_name": "表",
        "created_at": "2026-11-02T10:00:00+09:00",
        "brief": None,
        "experiment_verdict": {"level": None, "reason": None},
        "job": None,
        "part": None,
        "chain": None,
    }
    assert items[1] == {
        "id": "r-1",
        "bundle": "写真の推論パッケージ",
        "kind": "image",
        "kind_name": "画像",
        "created_at": "2026-11-01T10:00:00+09:00",
        "brief": {
            "decided": "決めた",
            "verdict": "reliable",
            "level": "good",
            "reason": "信頼できる",
            "next": "次",
        },
        "experiment_verdict": {
            "level": "good",
            "reason": "比べる相手を上回りました",
        },
        "job": "abc123def456",
        "part": None,
        "chain": None,
    }
    assert response.json()["truncated"] is False
    assert LEAK not in response.text
    assert sorted(
        call[2] for call in setup.calls if call[2] == "/results"
    ) == ["/results", "/results"]

    # 段階の結果に job の項目が無い場合も null
    state = make_state()
    for result in state["results"]:
        result.pop("job", None)
    items = Setup(state).get(f"/problems/{PROBLEM}/results").json()["items"]
    assert [item["job"] for item in items] == [None, None]

    # 段階が落ちた場合
    state = make_state()
    state["fail"] = ["infer"]
    response = Setup(state).get(f"/problems/{PROBLEM}/results")
    assert response.status_code == 502
    assert response.json() == {
        "detail": "推論の段階が応答しません。"
        + "Mac の ML-Studio を起動し直してから、もう一度試してください。"
    }


def test_results_limited_to_newest() -> None:
    """
    結果が 51 件以上あると新しい 50 件だけが新しい順に並び,
    truncated が真になることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["results"] = [
        {
            "id": f"r-{number:03d}",
            "bundle_id": "b-1",
            "created_at": f"2026-11-01T10:{number // 60:02d}:{number % 60:02d}",
            "brief": None,
        }
        for number in range(55)
    ]
    body = Setup(state).get(f"/problems/{PROBLEM}/results").json()
    ids = [item["id"] for item in body["items"]]
    assert ids == [f"r-{number:03d}" for number in range(54, 4, -1)]
    assert body["truncated"] is True

    # ちょうど 50 件なら切らない
    state["results"] = state["results"][:50]
    body = Setup(state).get(f"/problems/{PROBLEM}/results").json()
    assert len(body["items"]) == 50
    assert body["truncated"] is False


def test_results_limited_across_bundles() -> None:
    """
    2 つの推論パッケージの結果を合わせてから新しい 50 件に切ることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    # b-1 は偶数, b-2 は奇数の番号の結果を 30 件ずつ持つ
    state["results"] = [
        {
            "id": f"r-{number:03d}",
            "bundle_id": f"b-{number % 2 + 1}",
            "created_at": f"2026-11-01T10:{number // 60:02d}:{number % 60:02d}",
            "brief": None,
        }
        for number in range(60)
    ]
    body = Setup(state).get(f"/problems/{PROBLEM}/results").json()
    ids = [item["id"] for item in body["items"]]
    assert ids == [f"r-{number:03d}" for number in range(59, 9, -1)]
    assert {item["bundle"] for item in body["items"]} == {
        "写真の推論パッケージ",
        "表の推論パッケージ",
    }
    assert body["truncated"] is True


def test_photo_bundles() -> None:
    """
    問題の推論パッケージのうち, 写真を受け付けるものだけが識別子と名前と種類で並ぶことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(make_state())
    response = setup.get(f"/problems/{PROBLEM}/photo-bundles")
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": "b-1",
                "name": "写真の推論パッケージ",
                "kind": "image",
                "kind_name": "画像",
                "part": None,
            }
        ]
    }
    assert LEAK not in response.text
    assert Setup(make_state()).get("/problems/other/photo-bundles").json() == {
        "items": [
            {
                "id": "b-3",
                "name": "写真の推論パッケージ",
                "kind": "image",
                "kind_name": "画像",
                "part": None,
            }
        ]
    }


@pytest.mark.parametrize(
    "bad",
    [
        "a.b",
        "a%20b",
        "a%3Fb",
        "a%2Fb",
        "..",
        "a" * 129,
        "%E3%81%82",
        "a%00",
        "a%0A",
    ],
)
def test_bad_identifier(bad: str) -> None:
    """
    形に合わない識別子が段階を呼ばずに 404 になることを確かめる関数

    Parameters
    ----------
    bad: str
        形に合わない識別子 (URL の符号化を含む)

    Returns
    ----------
    None
    """
    setup = Setup(make_state())
    for path in (
        f"/problems/{bad}/training",
        f"/problems/{bad}/results",
        f"/problems/{bad}/photo-bundles",
        f"/jobs/{bad}/curve",
    ):
        response = setup.get(path)
        assert response.status_code == 404
        assert set(response.json()) == {"detail"}
    assert setup.calls == []

    # 128 字までは受け付ける
    assert (
        Setup(make_state()).get(f"/problems/{'a' * 128}/training").status_code
        == 200
    )


def test_stage_calls_fixed() -> None:
    """
    各エンドポイントが段階の API に送るパスとメソッドが表のものだけで, 書く呼び出しが
    無く, 表に無いエンドポイントは呼べないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(make_state())
    for path in (
        "/problems",
        f"/problems/{PROBLEM}/training",
        "/jobs/job-new/curve",
        "/training/running",
        f"/problems/{PROBLEM}/results",
        f"/problems/{PROBLEM}/photo-bundles",
        "/events?since=2026-11-01T00:00:00%2B09:00",
    ):
        assert setup.get(path).status_code == 200
    assert setup.calls
    assert {call[1] for call in setup.calls} == {"GET"}

    # 書く呼び出しは中断とやり直しだけ
    assert setup.client.post("/jobs/job-other/stop").status_code == 200
    assert setup.client.post("/jobs/job-other/rerun").status_code == 201
    posts = [call for call in setup.calls if call[1] == "POST"]
    assert posts == [
        ("train", "POST", "/jobs/job-other/stop"),
        ("train", "POST", "/jobs/job-other/rerun"),
    ]
    for stage, method, path in setup.calls:
        assert any(
            key in (None, stage)
            and verb == method
            and pattern.fullmatch(path) is not None
            for key, verb, pattern in ALLOWED_CALLS
        ), (stage, method, path)

    # 表のエンドポイントを全て呼んだこと
    called = {(stage, path) for stage, _, path in setup.calls}
    assert ("problem", "/problems") in called
    assert {stage for stage, path in called if path == "/progress"} == set(
        STAGE_NAMES
    )
    assert ("train", "/jobs") in called
    assert ("train", "/jobs/job-new") in called
    assert ("train", "/jobs/job-other/stop") in called
    assert ("train", "/jobs/job-other/rerun") in called
    assert ("infer", "/bundles") in called
    assert ("infer", "/results") in called

    # 表に無いパスとメソッドは呼ばない
    client = StageClient(
        {
            key: Recorder(key, api, [])
            for key, api in fake_stages(make_state()).items()
        }
    )
    for stage, path in (
        ("train", "/jobs/../x"),
        ("infer", "/bundles/b-1/predict"),
        ("problem", "/problems/x"),
        ("train", "/projects/a/runs/b/c/d"),
        ("data", "/problems"),
        ("train", "/jobs?x=1"),
    ):
        with pytest.raises(AssertionError):
            asyncio.run(client.get(stage, path))


def test_not_found_keeps_detail() -> None:
    """
    合わないパスは ML-Studio が決めた文の 404, エンドポイントの中の 404 は固有の文のまま
    であることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(make_state())
    response = setup.get("/nothing")
    assert response.status_code == 404
    assert response.json() == {"detail": "スマホ用の API が見つかりません。"}
    response = setup.get("/jobs/nothing/curve")
    assert response.json() == {
        "detail": "ジョブが見つかりません。一覧を読み直してください。"
    }
    response = setup.get("/problems/a.b/training")
    assert response.json() == {
        "detail": "問題が見つかりません。一覧を読み直してください。"
    }


def test_shell_reads_real_stages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    ML-Studio の FastAPI アプリが段階の API を渡して, 本物の段階から読めることを確かめる関数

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
    shell = {"x-studio-token": TOKEN}
    mobile = {"x-studio-token": MOBILE_TOKEN}
    created = client.post(
        "/api/problem/problems", json={"name": "解約"}, headers=shell
    )
    assert created.status_code == 201
    problem = created.json()["id"]
    base = "/api/mobile/v1"
    response = client.get(f"{base}/problems", headers=mobile)
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["id"] for item in items] == [problem]
    assert items[0]["name"] == "解約"
    assert set(items[0]["progress"]) == set(STAGE_NAMES)
    assert items[0]["progress"]["problem"]["state"] in {"none", "done"}
    for tail in ("training", "results", "photo-bundles"):
        response = client.get(
            f"{base}/problems/{problem}/{tail}", headers=mobile
        )
        assert response.status_code == 200
        expected: dict[str, Any] = {"items": []}
        if tail == "results":
            expected["truncated"] = False
        assert response.json() == expected
    response = client.get(f"{base}/jobs/none/curve", headers=mobile)
    assert response.status_code == 404
    assert response.json() == {
        "detail": "ジョブが見つかりません。一覧を読み直してください。"
    }


def test_results_partial_failure() -> None:
    """
    推論パッケージの 1 つの結果が失敗したらその推論パッケージを除いて
    残りを返し, 全部が失敗したら 502 になることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["fail_bundles"] = ["b-1"]
    response = Setup(state).get(f"/problems/{PROBLEM}/results")
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == ["r-2"]
    state["fail_bundles"] = ["b-1", "b-2"]
    response = Setup(state).get(f"/problems/{PROBLEM}/results")
    assert response.status_code == 502
    assert LEAK not in response.text


def test_brief_needs_four_values() -> None:
    """
    要約は 4 つの値がそろわなければ null になることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    for change in ({"verdict": "?"}, {"next": None}, {"reason": 1}):
        state = make_state()
        state["results"][0]["brief"].update(change)
        items = Setup(state).get(f"/problems/{PROBLEM}/results").json()
        assert items["items"][1]["id"] == "r-1"
        assert items["items"][1]["brief"] is None


def test_brief_level() -> None:
    """
    要約の判定の色 (level) は, 黄と灰を分けたまま写し, 無いか知らない値を
    灰 (unknown) にすることを確かめる関数 (黄と灰は verdict がどちらも
    unknown なので, スマホは level から語と色を決める)

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    for given, expected in (
        ({"verdict": "unknown", "level": "unclear"}, "unclear"),
        ({"verdict": "unknown", "level": "unknown"}, "unknown"),
        ({"verdict": "unknown", "level": "?"}, "unknown"),
        ({"verdict": "unknown", "level": None}, "unknown"),
    ):
        state = make_state()
        state["results"][0]["brief"].update(given)
        items = Setup(state).get(f"/problems/{PROBLEM}/results").json()
        assert items["items"][1]["brief"]["level"] == expected
    state = make_state()
    del state["results"][0]["brief"]["level"]
    items = Setup(state).get(f"/problems/{PROBLEM}/results").json()
    assert items["items"][1]["brief"]["level"] == "unknown"


def test_pick_result_job() -> None:
    """
    `pick_result_job` が 12 桁の 16 進数の文字列だけを写し, 他の値を None
    にすることを確かめる関数

    Returns
    ----------
    None
    """
    assert pick_result_job("abc123def456") == "abc123def456"
    for value in (
        None,
        12,
        ["abc123def456"],
        "",
        LEAK,
        "ABC123DEF456",
        "abc123def4567",
        "abc123def45",
        "abc123def45\n",
        " abc123def456",
        "abc123def456 ",
        "            ",
        "../x",
    ):
        assert pick_result_job(value) is None, value


def test_experiment_verdict_levels() -> None:
    """
    元の実験の判定は level と reason だけを写し, 赤 (bad), 判定の無い古い
    結果, 灰, 知らない値は決まった形になることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    bad = {"level": "bad", "title": "明らかに下回りました", "text": LEAK}
    unknown = {
        "level": "unknown",
        "title": "判定できません",
        "reason": "評価を読めません",
    }
    cases: list[tuple[Any, dict[str, Optional[str]]]] = [
        (bad, {"level": "bad", "reason": "明らかに下回りました"}),
        (
            {"level": "unclear", "title": "差があるとは言えません"},
            {"level": "unclear", "reason": "差があるとは言えません"},
        ),
        (unknown, {"level": None, "reason": "評価を読めません"}),
        (
            {"level": "new", "title": "新しい", "reason": "理由"},
            {"level": None, "reason": "理由"},
        ),
        # 段階が見出しを返さなければ, 見出しを持つ ML-Quest の表の見出し
        (
            {"level": "bad", "title": 1},
            {"level": "bad", "reason": VERDICT_TITLES["bad"]},
        ),
        (
            {"level": "good", "title": ""},
            {"level": "good", "reason": VERDICT_TITLES["good"]},
        ),
        (
            {"level": "unclear"},
            {"level": "unclear", "reason": VERDICT_TITLES["unclear"]},
        ),
        ({"level": None}, {"level": None, "reason": None}),
        ({"level": ["good"]}, {"level": None, "reason": None}),
        ({"level": {"x": 1}}, {"level": None, "reason": None}),
        (
            {"level": "good", "title": "あ" * 300},
            {"level": "good", "reason": "あ" * 200},
        ),
        ("bad", {"level": None, "reason": None}),
        (None, {"level": None, "reason": None}),
    ]
    for given, expected in cases:
        state = make_state()
        state["results"][0]["experiment_verdict"] = given
        response = Setup(state).get(f"/problems/{PROBLEM}/results")
        assert response.status_code == 200
        item = response.json()["items"][1]
        assert item["id"] == "r-1"
        assert item["experiment_verdict"] == expected
        assert LEAK not in response.text

    # 判定の項目が無い古い結果
    state = make_state()
    del state["results"][0]["experiment_verdict"]
    item = Setup(state).get(f"/problems/{PROBLEM}/results").json()["items"][1]
    assert item["experiment_verdict"] == {"level": None, "reason": None}


def test_curve_history_not_dict() -> None:
    """
    実験の推移が辞書でなくても曲線が 500 にならないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    histories: list[Any] = [[], None, "x", {"columns": "x", "rows": 3}]
    for history in histories:
        state = make_state()
        state["history"] = history
        response = Setup(state).get("/jobs/job-new/curve")
        assert response.status_code == 200
        assert response.json()["series"] == []


def test_free_text_passes_through() -> None:
    """
    段階の自由な文 (進みの summary, 推論パッケージの名前, 要約の文, 見張る指標) は
    そのまま写し, v1 の項目の外の値は混ざらないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    free = "free-text-value"
    state = make_state()
    state["progress"]["problem"]["summary"] = free
    state["bundles"][0]["name"] = free
    brief = state["results"][0]["brief"]
    brief.update(reason=free, next=free)
    state["jobs"][0]["run"]["best"]["monitor"] = free
    state["history"]["columns"].append(free)
    state["history"]["rows"][0][free] = 0.5
    setup = Setup(state)
    problems = setup.get("/problems").text
    results = setup.get(f"/problems/{PROBLEM}/results").text
    curve = setup.get("/jobs/job-new/curve").text
    assert problems.count(free) == 1
    assert results.count(free) == 3
    assert free in curve
    # 段階の他の項目 (パスなど) は混ざらない
    for body in (problems, results, curve):
        assert LEAK not in body


def test_concurrency_limited() -> None:
    """
    1 つの要求の段階の API への同時の呼び出しが上限を超えないことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["problems"] = [
        {"id": f"p{i}", "name": "x", "broken": None} for i in range(10)
    ]
    running = {"now": 0, "peak": 0}
    apis = fake_stages(state)

    class Counter:
        async def __call__(
            self, scope: Scope, receive: Receive, send: Send
        ) -> None:
            if scope["path"] != "/progress":
                await apis["problem"](scope, receive, send)
                return
            running["now"] += 1
            running["peak"] = max(running["peak"], running["now"])
            await asyncio.sleep(0.02)
            await apis["data"](scope, receive, send)
            running["now"] -= 1

    stages = {key: Counter() for key in STAGE_NAMES}
    client = TestClient(create_mobile_api("ML-Studio", "0", stages))
    response = client.get("/problems")
    assert response.status_code == 200
    assert len(response.json()["items"]) == 10
    assert running["peak"] == MAX_CONCURRENT
