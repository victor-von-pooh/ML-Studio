import asyncio
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.types import ASGIApp, Receive, Scope, Send
from test_mobile import MOBILE_TOKEN, TOKEN, build_app
from test_mobile_parts import UMBRELLA, WEATHER, chained_state
from test_mobile_read import (
    LEAK,
    PROBLEM,
    RUN_ID,
    Recorder,
    Setup,
    fake_stages,
    make_job,
    make_state,
)

from ml_studio.names import screen_names
from ml_studio.stages import (
    ALLOWED_CALLS,
    MAX_CONCURRENT,
    MAX_PART_CHARS,
    STAGE_NAMES,
    StageClient,
    StageError,
    is_run_name,
    pick_progress,
    run_api_path,
)
from ml_studio.studio import (
    MAX_EXPERIMENTS,
    MAX_OVERVIEW_RESULTS,
    MISSING_PROBLEM,
    create_studio_api,
)
from ml_studio.theme_records import THEME_NAMES
from ml_studio.version import studio_version

# 読めない問題の識別子 (make_state の 2 つ目の問題)
BROKEN = "ffffffffffff"

# 赤の判定 (学習・評価の段階の RunResults の verdict)
RED = {
    "level": "bad",
    "title": "比べる相手を明らかに下回りました",
    "text": LEAK,
    "chance": LEAK,
}


class Counter:
    """段階の API の前に置き, 同時に呼ばれている数の最大を数える ASGI"""

    def __init__(self, app: ASGIApp, counts: dict[str, int]):
        # 段階の API と, 今の数 (now) と最大 (most) の置き場
        self.app = app
        self.counts = counts

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """
        数えて, 少し待ってから段階の API に渡す関数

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
        self.counts["now"] += 1
        self.counts["most"] = max(self.counts["most"], self.counts["now"])
        try:
            # 呼び出しを重ねるための待ち
            await asyncio.sleep(0.01)
            await self.app(scope, receive, send)
        finally:
            self.counts["now"] -= 1


class FirstSlow:
    """`/progress` の最初の呼び出し (always なら毎回) を遅らせる ASGI"""

    def __init__(self, app: ASGIApp, seconds: float, always: bool = False):
        # 段階の API と, 遅らせる秒数と, 2 回目からも遅らせるか
        self.app = app
        self.seconds = seconds
        self.always = always
        self.called = 0

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """
        /progress なら, 最初の 1 回 (always なら毎回) だけ待ってから段階の
        API に渡す関数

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
        if scope["type"] == "http" and scope["path"] == "/progress":
            self.called += 1
            if self.always or self.called == 1:
                await asyncio.sleep(self.seconds)
        await self.app(scope, receive, send)


class Studio:
    """ホームと問題のページの API の TestClient と, 段階の API の呼ばれた記録"""

    def __init__(
        self,
        state: dict[str, Any],
        timeout: float = 5.0,
        request_seconds: float = 20.0,
    ):
        # 段階の API の呼ばれた (段階, メソッド, パス) の並びと, 同時に
        # 呼ばれている数と, クライアント
        self.calls: list[tuple[str, str, str]] = []
        self.counts = {"now": 0, "most": 0}
        apis = {
            key: Counter(Recorder(key, api, self.calls), self.counts)
            for key, api in fake_stages(state).items()
        }
        self.client = TestClient(
            create_studio_api(apis, timeout, request_seconds)
        )

    def get(self, path: str) -> Any:
        """
        ホームと問題のページの API を GET で呼ぶ関数

        Parameters
        ----------
        path: str
            /api/studio の後のパス

        Returns
        ----------
        response: Any
            応答
        """
        return self.client.get(path)


def studio_state() -> dict[str, Any]:
    """
    更新の時刻と次にすることを足した, 段が 1 つの問題の段階の返すものを作る関数

    Parameters
    ----------
    None

    Returns
    ----------
    state: dict[str, Any]
        make_state に, 問題の更新の時刻と学習・評価の段階の next を足したもの
    """
    state = make_state()
    state["problems"][0]["updated_at"] = "2026-11-02T10:00:00+09:00"
    state["problems"][1]["updated_at"] = None
    state["progress"]["train"]["next"] = {
        "label": "直し方を見る",
        "detail": "比べる相手を下回りました。",
        "path": "/jobs/job-done",
        "x": LEAK,
    }

    return state


def without_studio_keys(item: dict[str, Any]) -> dict[str, Any]:
    """
    ホームの一覧の 1 件から, スマホ用の API に無い値を外す関数

    Parameters
    ----------
    item: dict[str, Any]
        ホームの一覧の 1 件

    Returns
    ----------
    picked: dict[str, Any]
        updated_at と broken を外し, 進みから next を外したもの
    """

    def strip(progress: Any) -> Any:
        if progress is None:
            return None
        return {k: v for k, v in progress.items() if k != "next"}

    picked = {
        "id": item["id"],
        "name": item["name"],
        "progress": {k: strip(v) for k, v in item["progress"].items()},
        "parts": item["parts"],
        "part_progress": [
            {
                "part": entry["part"],
                "progress": {
                    k: strip(v) for k, v in entry["progress"].items()
                },
            }
            for entry in item["part_progress"]
        ],
    }

    return picked


def test_list_single_part() -> None:
    """
    段が 1 つの問題の一覧が, 進みと次にすることと更新の時刻を持ち, 読めない
    問題も載せることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    studio = Studio(studio_state())
    response = studio.get("/problems")
    assert response.status_code == 200
    items = response.json()["items"]
    # 形の違う識別子は載せず, 並びは問題の設定の段階の一覧のまま
    assert [item["id"] for item in items] == [PROBLEM, BROKEN]
    first = items[0]
    assert first["name"] == "解約"
    assert first["updated_at"] == "2026-11-02T10:00:00+09:00"
    assert first["broken"] is False
    assert first["parts"] == [] and first["part_progress"] == []
    assert set(first["progress"]) == set(STAGE_NAMES)
    assert first["progress"]["data"] == {
        "state": "done",
        "summary": "済み",
        "back": None,
        "next": None,
    }
    assert first["progress"]["train"]["next"] == {
        "label": "直し方を見る",
        "detail": "比べる相手を下回りました。",
        "path": "/jobs/job-done",
    }
    # 読めない問題は進みを読まず, 名前と読めないことだけを返す
    assert items[1] == {
        "id": BROKEN,
        "name": "壊れ",
        "updated_at": None,
        "broken": True,
        "parts": [],
        "progress": None,
        "part_progress": [],
        "theme": None,
    }
    # テーマに付いていない問題には, テーマのことを何も出さない
    assert first["theme"] is None
    assert LEAK not in response.text
    # 進みを読んだのは読める問題だけ
    assert not any(BROKEN in path for _, _, path in studio.calls)


def test_list_two_parts() -> None:
    """
    段に分けた問題の一覧が, 段と段階の組ごとの進みを持つことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = chained_state()
    state["part_progress"][("data", UMBRELLA)]["next"] = {
        "label": "データセットを書き出す",
        "detail": "",
        "path": "/datasets?x=1",
    }
    studio = Studio(state)
    items = studio.get("/problems").json()["items"]
    item = items[0]
    assert item["parts"] == [WEATHER, UMBRELLA]
    assert [entry["part"] for entry in item["part_progress"]] == [
        WEATHER,
        UMBRELLA,
    ]
    umbrella = item["part_progress"][1]["progress"]
    assert set(umbrella) == {"problem", "data", "model", "train"}
    assert umbrella["data"] == {
        "state": "none",
        "summary": "データの分析がまだ",
        "back": None,
        "next": {
            "label": "データセットを書き出す",
            "detail": "",
            "path": "/datasets?x=1",
        },
    }
    assert umbrella["train"] is None
    # 段を選ばない進みはスマホ用の API と同じ決め方
    assert item["progress"]["data"]["summary"] == (
        "「傘」の段: データの分析がまだ"
    )


@pytest.mark.parametrize("make", [studio_state, chained_state])
def test_same_as_mobile(make: Any) -> None:
    """
    一覧の進みと問題のページの推論の結果が, スマホ用の API と食い違わない
    ことを確かめる関数

    Parameters
    ----------
    make: Any
        段階の API の返すものを作る関数 (段が 1 つの問題と段に分けた問題)

    Returns
    ----------
    None
    """
    studio, mobile = Studio(make()), Setup(make())
    mine = studio.get("/problems").json()["items"]
    theirs = mobile.get("/problems").json()["items"]
    readable = [item for item in mine if not item["broken"]]
    assert [without_studio_keys(item) for item in readable] == theirs

    page = studio.get(f"/problems/{PROBLEM}").json()
    results = mobile.get(f"/problems/{PROBLEM}/results").json()["items"]
    assert [
        {k: v for k, v in item.items() if k != "path"}
        for item in page["results"]["items"]
    ] == results[:MAX_OVERVIEW_RESULTS]
    assert without_studio_keys(page) == theirs[0]


def test_problem_single_part() -> None:
    """
    段が 1 つの問題のページが, 実験と推論の結果を新しい順に件数を絞って
    返すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = studio_state()
    # 7 件の実験 (完了 3 件, 動いている 4 件) と, 他の問題の実験
    state["jobs"] = [
        make_job(
            f"job-{index}",
            state="completed" if index < 3 else "running",
            run_id=f"run-{index}/2026-11-01/10-00-00",
            run={
                "name": f"傘は{index}mm以上" if index else "x" * 150,
                "model": {"name": f"model-{index}", "path": LEAK},
            },
        )
        for index in range(7)
    ] + [make_job("job-other", problem="other")]
    state["run_results"] = {"run-0/2026-11-01/10-00-00": {"verdict": RED}}
    # 7 件の推論の結果
    state["results"] = [
        {
            "id": f"r-{index}",
            "bundle_id": "b-1",
            "created_at": f"2026-11-0{index + 1}T10:00:00+09:00",
            "brief": None,
        }
        for index in range(7)
    ]
    studio = Studio(state)
    response = studio.get(f"/problems/{PROBLEM}")
    assert response.status_code == 200
    page = response.json()
    assert page["id"] == PROBLEM and page["broken"] is False
    assert page["progress"]["train"]["next"]["label"] == "直し方を見る"

    # 実験は段が 1 つなので 1 組. 新しい 5 件と, それより多いこと
    groups = page["experiments"]
    assert len(groups) == 1
    group = groups[0]
    assert group["part"] is None
    assert group["more"] is True
    assert group["path"] == "/projects/proj-1"
    assert [item["job"] for item in group["items"]] == [
        f"job-{index}" for index in range(MAX_EXPERIMENTS)
    ]
    first = group["items"][0]
    assert first == {
        "job": "job-0",
        "state": "completed",
        "state_name": "完了",
        "started_at": "2026-11-01T10:00:00+09:00",
        "name": "x" * 100,
        "model": "model-0",
        "verdict": {
            "level": "bad",
            "reason": "比べる相手を明らかに下回りました",
        },
        "path": "/projects/proj-1/runs/run-0/2026-11-01/10-00-00",
    }
    # 実験の名前は日本語もそのまま写す
    assert group["items"][1]["name"] == "傘は1mm以上"
    # 判定の無い実験と, 動いている実験は判定が無い
    assert group["items"][1]["verdict"] == {"level": None, "reason": None}
    assert group["items"][4]["verdict"] == {"level": None, "reason": None}
    # 判定を読んだのは, 見せる 5 件のうち完了した 3 件だけ
    judged = [
        path
        for stage, _, path in studio.calls
        if stage == "train" and path.endswith("/results")
    ]
    assert sorted(judged) == [
        f"/projects/proj-1/runs/run-{index}/2026-11-01/10-00-00/results"
        for index in range(3)
    ]

    # 推論の結果は新しい 5 件と, 結果の画面のパス
    results = page["results"]
    assert results["more"] is True
    assert [item["id"] for item in results["items"]] == [
        f"r-{index}" for index in range(6, 1, -1)
    ]
    assert results["items"][0]["path"] == "/results/r-6"
    assert LEAK not in response.text


def test_problem_two_parts() -> None:
    """
    段に分けた問題のページが, 実験を段の順に分け, どの段にも当たらない実験
    を最後に置くことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = chained_state()
    state["jobs"] = [
        make_job("job-u", part=UMBRELLA, state="completed"),
        make_job("job-w", part=WEATHER, project_id="proj-w"),
        make_job("job-x", part=None, run_id=None, run=None),
    ]
    studio = Studio(state)
    page = studio.get(f"/problems/{PROBLEM}").json()
    assert page["parts"] == [WEATHER, UMBRELLA]
    groups = page["experiments"]
    assert [group["part"] for group in groups] == [WEATHER, UMBRELLA, None]
    assert [item["job"] for item in groups[0]["items"]] == ["job-w"]
    assert groups[0]["path"] == "/projects/proj-w"
    assert [item["job"] for item in groups[1]["items"]] == ["job-u"]
    assert groups[1]["items"][0]["path"] == f"/projects/proj-1/runs/{RUN_ID}"
    # 実験の無いジョブはジョブの画面を開く
    assert groups[2]["items"][0]["path"] == "/jobs/job-x"
    assert groups[2]["items"][0]["model"] is None
    assert groups[2]["items"][0]["name"] is None
    # 推論の結果は問題に 1 つで, 作った段を持つ
    parts = {item["id"]: item["part"] for item in page["results"]["items"]}
    assert parts["r-1"] == UMBRELLA and parts["r-2"] == WEATHER

    # 実験が無い段も組を持つ
    state["jobs"] = []
    groups = Studio(state).get(f"/problems/{PROBLEM}").json()["experiments"]
    assert groups == [
        {"part": part, "items": [], "more": False, "path": None}
        for part in (WEATHER, UMBRELLA)
    ]


def test_problem_broken() -> None:
    """
    読めない問題のページが, 読めないことだけを返すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    studio = Studio(studio_state())
    response = studio.get(f"/problems/{BROKEN}")
    assert response.status_code == 200
    page = response.json()
    assert page["broken"] is True
    assert page["progress"] is None
    assert page["experiments"] is None and page["results"] is None
    assert studio.calls == [("problem", "GET", "/problems")]


@pytest.mark.parametrize("problem", ["000000000000", "a.b", "-" * 129])
def test_problem_missing(problem: str) -> None:
    """
    一覧に無い識別子と形の違う識別子が, 問題のページの文の 404 になる
    ことを確かめる関数

    Parameters
    ----------
    problem: str
        識別子

    Returns
    ----------
    None
    """
    studio = Studio(studio_state())
    response = studio.get(f"/problems/{problem}")
    assert response.status_code == 404
    assert response.json() == {"detail": MISSING_PROBLEM}
    # 形の違う識別子は段階を呼ばない
    if problem != "000000000000":
        assert studio.calls == []


def test_unknown_path() -> None:
    """
    合わないパスが, ML-Studio の合わない API と同じ形の 404 になることを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    studio = Studio(studio_state())
    response = studio.get(f"/problems/{PROBLEM}/x")
    assert response.status_code == 404
    assert response.json()["detail"].startswith("API が見つかりません")


def test_stage_down() -> None:
    """
    落ちた段階の値だけが null になり, 問題の一覧を読めなければ 502 に
    なることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = studio_state()
    state["fail"] = ["train"]
    page = Studio(state).get(f"/problems/{PROBLEM}").json()
    assert page["progress"]["train"] is None
    assert page["progress"]["data"]["state"] == "done"
    assert page["experiments"] is None
    assert page["results"]["items"]

    state["fail"] = ["infer"]
    page = Studio(state).get(f"/problems/{PROBLEM}").json()
    assert page["results"] is None
    assert page["experiments"][0]["items"]

    state["fail"] = ["problem"]
    studio = Studio(state)
    for path in ("/problems", f"/problems/{PROBLEM}"):
        response = studio.get(path)
        assert response.status_code == 502
        assert response.json() == {
            "detail": "問題の設定の段階が応答しません。ML-Studio を"
            "起動し直してから、もう一度試してください。"
        }
        assert LEAK not in response.text


def test_next_path_must_be_absolute() -> None:
    """
    次にすることの path が / で始まらなければ null に, label が無ければ
    次にすること全体を null にすることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = studio_state()
    state["progress"]["data"]["next"] = {"label": "開く", "path": "x/../y"}
    state["progress"]["model"]["next"] = {"label": "", "path": "/a"}
    progress = Studio(state).get("/problems").json()["items"][0]["progress"]
    assert progress["data"]["next"] == {
        "label": "開く",
        "detail": "",
        "path": None,
    }
    assert progress["model"]["next"] is None


def test_stage_calls_fixed() -> None:
    """
    ホームと問題のページが段階の API に送る呼び出しが, 表にあるものだけで,
    全て GET であることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = chained_state()
    state["jobs"] = [make_job("job-u", part=UMBRELLA, state="completed")]
    studio = Studio(state)
    assert studio.get("/problems").status_code == 200
    assert studio.get(f"/problems/{PROBLEM}").status_code == 200
    assert {method for _, method, _ in studio.calls} == {"GET"}
    for stage, method, path in studio.calls:
        assert any(
            key in (None, stage)
            and verb == method
            and pattern.fullmatch(path) is not None
            for key, verb, pattern in ALLOWED_CALLS
        ), (stage, method, path)
    called = {(stage, path) for stage, _, path in studio.calls}
    assert ("train", f"/projects/proj-1/runs/{RUN_ID}/results") in called
    assert ("infer", f"/chains/{PROBLEM}") in called


@pytest.mark.parametrize("mobile_token", [None, MOBILE_TOKEN])
def test_shell_reads_real_stages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mobile_token: Any
) -> None:
    """
    ML-Studio のアプリが --mobile の有無によらず /api/studio を載せ, 画面の
    トークンで本物の段階から読めることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え
    mobile_token: Any
        スマホ用のトークン (None は --mobile 無しの起動)

    Returns
    ----------
    None
    """
    client = TestClient(build_app(tmp_path, monkeypatch, mobile_token))
    shell = {"x-studio-token": TOKEN}
    created = client.post(
        "/api/problem/problems", json={"name": "解約"}, headers=shell
    )
    assert created.status_code == 201
    problem = created.json()["id"]

    # 画面のトークンが無いか, スマホ用のトークンでは読めない
    assert client.get("/api/studio/problems").status_code == 401
    refused = client.get(
        "/api/studio/problems", headers={"x-studio-token": MOBILE_TOKEN}
    )
    assert refused.status_code == 401

    # 名前の表も画面のトークンだけで読める
    assert client.get("/api/studio/names").status_code == 401
    names = client.get("/api/studio/names", headers=shell)
    assert names.status_code == 200
    assert names.json() == {**screen_names(), **THEME_NAMES}

    # 動いているバージョンも画面のトークンだけで読め, 端末と同じ文を返す
    assert client.get("/api/studio/version").status_code == 401
    version = client.get("/api/studio/version", headers=shell)
    assert version.status_code == 200
    assert version.json()["label"] == studio_version().label

    response = client.get("/api/studio/problems", headers=shell)
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["id"] for item in items] == [problem]
    assert items[0]["name"] == "解約"
    assert items[0]["updated_at"]
    assert set(items[0]["progress"]) == set(STAGE_NAMES)

    response = client.get(f"/api/studio/problems/{problem}", headers=shell)
    assert response.status_code == 200
    page = response.json()
    assert page["experiments"] == [
        {"part": None, "items": [], "more": False, "path": None}
    ]
    assert page["results"] == {"items": [], "more": False}
    missing = client.get("/api/studio/problems/000000000000", headers=shell)
    assert missing.status_code == 404
    assert missing.json() == {"detail": MISSING_PROBLEM}


def test_concurrency_limited() -> None:
    """
    1 つの要求の全体で, 段階の API を同時に呼ぶ数が MAX_CONCURRENT 以下に
    なることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = chained_state()
    # 段のある問題を 6 つ (進みだけで 6 x 10 回)
    state["problems"] = [
        {**state["problems"][0], "id": f"{index:012x}"} for index in range(6)
    ]
    state["problems"][0]["id"] = PROBLEM
    # 判定を読む実験 10 件と, 結果を読む推論パッケージ 10 個
    state["jobs"] = [
        make_job(
            f"job-{index}",
            part=UMBRELLA if index % 2 else WEATHER,
            state="completed",
        )
        for index in range(10)
    ]
    bundle = state["bundles"][0]
    state["bundles"] = [{**bundle, "id": f"b-{index}"} for index in range(10)]
    studio = Studio(state)
    assert studio.get("/problems").status_code == 200
    assert 1 < studio.counts["most"] <= MAX_CONCURRENT
    studio.counts["most"] = 0
    page = studio.get(f"/problems/{PROBLEM}")
    assert page.status_code == 200
    assert page.json()["experiments"] is not None
    assert 1 < studio.counts["most"] <= MAX_CONCURRENT


def test_jobs_down() -> None:
    """
    学習・評価の段階のジョブの一覧だけを読めないときに, experiments だけが
    null になることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = studio_state()
    state["fail_jobs"] = True
    response = Studio(state).get(f"/problems/{PROBLEM}")
    assert response.status_code == 200
    page = response.json()
    assert page["experiments"] is None
    assert page["progress"]["train"]["state"] == "done"
    assert page["results"]["items"]
    assert LEAK not in response.text


def test_verdict_down() -> None:
    """
    実験の判定だけを読めないときに, 判定の level と reason が null のまま
    200 で返ることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = studio_state()
    state["jobs"] = [make_job("job-done", state="completed")]
    state["run_results"] = {RUN_ID: {"verdict": RED}}
    state["fail_run_results"] = True
    response = Studio(state).get(f"/problems/{PROBLEM}")
    assert response.status_code == 200
    items = response.json()["experiments"][0]["items"]
    assert [item["job"] for item in items] == ["job-done"]
    assert items[0]["verdict"] == {"level": None, "reason": None}


def test_slow_stage() -> None:
    """
    1 回の呼び出しの上限を超えた段階の値だけが null になることを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = studio_state()
    state["slow"] = ["train"]
    started = time.monotonic()
    response = Studio(state, timeout=0.3).get(f"/problems/{PROBLEM}")
    assert time.monotonic() - started < 3
    assert response.status_code == 200
    page = response.json()
    assert page["progress"]["train"] is None
    assert page["experiments"] is None
    assert page["progress"]["data"]["state"] == "done"
    assert page["results"]["items"]


def test_first_call_waits_longer() -> None:
    """
    起動してから一度も呼び終えていないエンドポイントは 1 回の上限の 2 倍まで待ち,
    一度終わった後は元の上限に戻ることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 最初の進みだけ上限 (0.4 秒) を超える段階は, 1 回目から読める
    state = studio_state()
    apis: dict[str, ASGIApp] = dict(fake_stages(state))
    apis["model"] = FirstSlow(apis["model"], 0.6)
    client = TestClient(create_studio_api(apis, 0.4, 20.0))
    progress = client.get(f"/problems/{PROBLEM}").json()["progress"]
    assert progress["model"]["state"] == "done"

    # 毎回上限を超える段階は, 1 回目は 2 倍 (0.8 秒) で, 2 回目は元の上限
    # (0.4 秒) で切れる
    state = studio_state()
    apis = dict(fake_stages(state))
    apis["model"] = FirstSlow(apis["model"], 5.0, always=True)
    client = TestClient(create_studio_api(apis, 0.4, 20.0))
    started = time.monotonic()
    progress = client.get(f"/problems/{PROBLEM}").json()["progress"]
    first = time.monotonic() - started
    assert progress["model"] is None
    assert 0.8 <= first < 3
    started = time.monotonic()
    progress = client.get(f"/problems/{PROBLEM}").json()["progress"]
    second = time.monotonic() - started
    assert progress["model"] is None
    assert second < 0.8

    # 同じエンドポイントの最初の呼び出しが終わる前に始めた呼び出し (段ごとの進み)
    # も, 2 倍まで待つ
    state = chained_state()
    apis = dict(fake_stages(state))
    slow = FirstSlow(apis["model"], 0.6, always=True)
    apis["model"] = slow
    client = TestClient(create_studio_api(apis, 0.4, 20.0))
    page = client.get(f"/problems/{PROBLEM}").json()
    assert slow.called == 2
    assert [
        entry["progress"]["model"]["state"] for entry in page["part_progress"]
    ] == ["done", "blocked"]


def test_first_call_marks() -> None:
    """
    期限を過ぎて段階を呼ばなかったものは呼び終えたことにせず, 上限を渡して
    呼ぶもの (推論, やり直し, 中断) は最初でも延ばさないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = studio_state()
    apis: dict[str, ASGIApp] = dict(fake_stages(state))
    slow = FirstSlow(apis["model"], 0.6)
    apis["model"] = slow

    async def run() -> None:
        # 期限を過ぎた呼び出しは段階を呼ばず, 呼び終えたことにしない
        client = StageClient(apis, 0.4)
        late = client.for_request(0.0)
        with pytest.raises(StageError):
            await late.get("model", "/progress", {"problem": PROBLEM})
        assert client.finished == set()
        assert slow.called == 0

        # その後の最初の呼び出しは 2 倍 (0.8 秒) まで待って読める
        body = await client.get("model", "/progress", {"problem": PROBLEM})
        assert body["state"] == "done"
        assert client.finished == {("model", "GET", 1)}

    asyncio.run(run())


@pytest.mark.parametrize(
    "path",
    ["/bundles/b-1/predict", "/jobs/job-a/rerun", "/jobs/job-a/stop"],
)
def test_first_call_keeps_given_timeout(path: str) -> None:
    """
    呼ぶ所で上限を決めて呼ぶものは, 最初の呼び出しでも上限を延ばさないことを
    確かめる関数

    Parameters
    ----------
    path: str
        推論, やり直し, 中断の段階のパス

    Returns
    ----------
    None
    """

    async def slow(scope: Scope, receive: Receive, send: Send) -> None:
        await asyncio.sleep(5)

    stage = "infer" if path.startswith("/bundles") else "train"

    async def run() -> float:
        client = StageClient({stage: slow}, 10.0)
        started = time.monotonic()
        with pytest.raises(StageError):
            await client.post(stage, path, {}, timeout=0.3)
        return time.monotonic() - started

    assert asyncio.run(run()) < 0.6


@pytest.mark.parametrize("path", ["/problems", f"/problems/{PROBLEM}"])
def test_request_deadline(path: str) -> None:
    """
    1 回の呼び出しの上限より前でも, 要求の全体の上限を超えたら, 読めた分
    だけを返すことを確かめる関数

    Parameters
    ----------
    path: str
        ホームか問題のページのパス

    Returns
    ----------
    None
    """
    state = studio_state()
    state["slow"] = ["data", "infer"]
    studio = Studio(state, timeout=10.0, request_seconds=0.5)
    started = time.monotonic()
    response = studio.get(path)
    assert time.monotonic() - started < 3
    assert response.status_code == 200
    body = response.json()
    item = body["items"][0] if path == "/problems" else body
    assert item["progress"]["data"] is None
    assert item["progress"]["infer"] is None
    assert item["progress"]["model"]["state"] == "done"
    if path != "/problems":
        assert body["results"] is None
        assert body["experiments"] is not None


def test_run_name_in_path() -> None:
    """
    実験の名前を %XX に符号化してパスに入れ, パスの外を指す名前と区切りを
    含む名前は通さないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 日本語, 全角の空白, ? と # も符号化して通す
    assert run_api_path("proj-1", "傘は5mm以上/2026-12-09/08-40-42") == (
        "/projects/proj-1/runs/%E5%82%98%E3%81%AF5mm%E4%BB%A5%E4%B8%8A"
        "/2026-12-09/08-40-42"
    )
    assert run_api_path("p", "a b?c#d%/2026-12-09/08-40-42") == (
        "/projects/p/runs/a%20b%3Fc%23d%25/2026-12-09/08-40-42"
    )
    # 全角の空白と, ZWJ でつないだ絵文字は通す
    assert is_run_name("傘　5mm")
    assert is_run_name("\U0001f468\u200d\U0001f469\u200d\U0001f467")
    # 255 バイトまでは通す (日本語は 1 文字 3 バイト)
    assert is_run_name("あ" * 85)
    assert is_run_name("x" * 255)
    # パスの外を指す名前, 区切り, 制御文字, サロゲート, 空, 長すぎる名前は通さない
    for name in (
        "",
        ".",
        "..",
        "a/b",
        "a\\b",
        "a\nb",
        "a\x00b",
        "a\ud800",
        "x" * 256,
        "あ" * 86,
    ):
        assert not is_run_name(name)
    for run_id in (
        "../2026-12-09/08-40-42",
        "a/../b/c",
        "a/2026-12-09",
        "a/2026-12-09/08:40",
        None,
    ):
        assert run_api_path("p", run_id) is None
    assert run_api_path("../p", "a/2026-12-09/08-40-42") is None
    # 符号化したパスは, 段階を呼んでよいエンドポイントの表に合う. 符号化していない
    # 名前 (傘, a?b など) と . や .. は合わない
    results = [
        pattern
        for stage, verb, pattern in ALLOWED_CALLS
        if stage == "train" and pattern.pattern.endswith("/results")
    ][0]
    path = run_api_path("p", "傘は5mm以上/2026-12-09/08-40-42")
    assert results.fullmatch(f"{path}/results") is not None
    longest = run_api_path("p", f"{'あ' * 85}/2026-12-09/08-40-42")
    assert results.fullmatch(f"{longest}/results") is not None
    # 符号化した形の /, \, NUL, . だけの名前と, 小文字の %xx も合わない
    for name in (
        "傘",
        "..",
        ".",
        "a/b",
        "a?b",
        "a%2Fb",
        "%2F",
        "a%5Cb",
        "a%00b",
        "%2E%2E",
        "%2E",
        ".%2E",
        "%e5",
        "x" * 256,
    ):
        raw = f"/projects/p/runs/{name}/2026-12-09/08-40-42/results"
        assert results.fullmatch(raw) is None, name


def test_problem_japanese_run_name() -> None:
    """
    日本語の名前の実験にも判定と実験の画面へのパスが付くことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    name = "傘は5mm以上"
    run_id = f"{name}/2026-12-09/08-40-42"
    state = studio_state()
    state["jobs"] = [
        make_job("job-ja", state="completed", run_id=run_id),
        make_job(
            "job-dot", state="completed", run_id="../2026-12-09/08-40-42"
        ),
    ]
    state["run_results"] = {run_id: {"verdict": RED}}
    studio = Studio(state)
    page = studio.get(f"/problems/{PROBLEM}").json()
    items = {item["job"]: item for item in page["experiments"][0]["items"]}
    # 符号化したパスで呼び, 段階は元の名前で受け取り, 判定を返す
    assert items["job-ja"]["verdict"]["level"] == "bad"
    assert items["job-ja"]["path"] == (
        "/projects/proj-1/runs/%E5%82%98%E3%81%AF5mm%E4%BB%A5%E4%B8%8A"
        "/2026-12-09/08-40-42"
    )
    assert (
        "train",
        "GET",
        f"/projects/proj-1/runs/{run_id}/results",
    ) in studio.calls
    # パスに使えない名前は段階を呼ばず, ジョブの画面を開く
    assert items["job-dot"]["path"] == "/jobs/job-dot"
    assert items["job-dot"]["verdict"] == {"level": None, "reason": None}
    assert not any(".." in path for _, _, path in studio.calls)


def test_pick_progress_partial() -> None:
    """
    段階の進みの途中 (partial) を読めない段階にせず, そのまま返すことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    body = {
        "state": "partial",
        "summary": "必須の問いが残っています。",
        "back": None,
        "next": {
            "label": "問いに答える",
            "detail": "",
            "path": "/problems/x?section=2",
        },
    }
    picked = pick_progress(body, with_next=True)
    assert picked is not None and picked["state"] == "partial"
    assert picked["summary"] == "必須の問いが残っています。"
    assert pick_progress({"state": "half"}) is None


def test_progress_keeps_next_part() -> None:
    """
    次にすることが別の段の問いを指すとき, 段の名前 (part) を捨てずに返し,
    空か文字でない段の名前は返さないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    step = {
        "label": "問いに答える",
        "detail": "「傘」の段の「5. 作るもの」に、答えていない問いがあります。",
        "path": "/problems/x?section=5&handoff=1",
    }
    body = {"state": "none", "summary": "", "back": None}
    picked = pick_progress(
        {**body, "next": {**step, "part": UMBRELLA}}, with_next=True
    )
    assert picked is not None
    assert picked["next"] == {**step, "part": UMBRELLA}
    for part in ("", None, 1):
        picked = pick_progress(
            {**body, "next": {**step, "part": part}}, with_next=True
        )
        assert picked is not None and picked["next"] == step
    # 段の一覧と同じく, 長すぎる名前は字数の上限で切る
    picked = pick_progress(
        {**body, "next": {**step, "part": "あ" * (MAX_PART_CHARS + 1)}},
        with_next=True,
    )
    assert picked is not None
    assert picked["next"]["part"] == "あ" * MAX_PART_CHARS
