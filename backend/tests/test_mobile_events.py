from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_mobile_read import LEAK, PROBLEM, Recorder, fake_stages, make_job

from ml_studio.mobile import create_mobile_api

# 時差 (東京)
JST = timezone(timedelta(hours=9))

# 時刻を決めた殻の今 (10:00:30 から 1 秒引いた 10:00:29 が now)
NOW = datetime(2026, 11, 1, 10, 0, 30, 400000, tzinfo=JST)


@pytest.fixture(autouse=True)
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """
    次の秒までの待ちを実際には待たずに記録する関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        差し替えの道具

    Returns
    ----------
    waits: list[float]
        待ちの秒の記録
    """
    records: list[float] = []

    async def record(seconds: float) -> None:
        records.append(seconds)

    monkeypatch.setattr("ml_studio.mobile.asyncio.sleep", record)

    return records


def make_client(
    jobs: list[dict[str, Any]], clock: Any = None
) -> tuple[TestClient, dict[str, Any]]:
    """
    ジョブの一覧を決めた知らせの経路の TestClient を作る関数

    Parameters
    ----------
    jobs: list[dict[str, Any]]
        学習・評価の段階が返すジョブ
    clock: Any = None
        今の時刻を返す関数, None の場合は NOW

    Returns
    ----------
    pair: tuple[TestClient, dict[str, Any]]
        クライアントと, 段階の API の返す物 (後から jobs を差し替えられる)
    """
    state: dict[str, Any] = {"jobs": jobs}
    calls: list[tuple[str, str, str]] = []
    apis = {
        key: Recorder(key, api, calls)
        for key, api in fake_stages(state).items()
    }
    api = create_mobile_api(
        "ML-Studio", "0", apis, clock=clock or (lambda: NOW)
    )

    return TestClient(api), state


def done(
    job: str, finished_at: str, state: str = "completed", **extra: Any
) -> dict[str, Any]:
    """
    プロセスが終わったジョブを作る関数

    Parameters
    ----------
    job: str
        ジョブの識別子
    finished_at: str
        終わりの時刻
    state: str = "completed"
        ジョブの状態
    **extra: Any
        上書きする項目

    Returns
    ----------
    info: dict[str, Any]
        ジョブの応答
    """
    return make_job(job, state=state, finished_at=finished_at, **extra)


def test_events_window_and_shape() -> None:
    """
    since < finished_at <= now のジョブだけが古い順に, v1 の項目だけで
    返り, 状態が JobInfo の state の写しであることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    client, _ = make_client([
        done("j-before", "2026-11-01T09:00:00+09:00"),
        done("j-edge", "2026-11-01T09:30:00+09:00"),
        done("j-b", "2026-11-01T09:50:00+09:00", state="failed"),
        done("j-a", "2026-11-01T09:40:00+09:00", problem=None, state="x"),
        done("j-now", "2026-11-01T10:00:29+09:00", state="stopped"),
        done("j-after", "2026-11-01T10:00:31+09:00"),
        make_job("j-running"),
        make_job("j-finishing", state="finishing"),
        done("bad.id", "2026-11-01T09:45:00+09:00"),
        done("j-naive", "2026-11-01T09:45:00"),
        done("j-junk", "あ"),
    ])
    response = client.get(
        "/events", params={"since": "2026-11-01T09:30:00+09:00"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["now"] == "2026-11-01T10:00:29+09:00"
    assert [item["job"] for item in body["items"]] == [
        "j-a", "j-b", "j-now"
    ]
    assert body["items"][0] == {
        "job": "j-a", "problem": None, "state": "x",
        "finished_at": "2026-11-01T09:40:00+09:00"
    }
    assert body["items"][1]["problem"] == PROBLEM
    assert [item["state"] for item in body["items"]] == [
        "x", "failed", "stopped"
    ]
    for item in body["items"]:
        assert set(item) == {"job", "problem", "state", "finished_at"}
    assert LEAK not in response.text

    # 違う時差の since も同じ時刻として比べる (UTC の 00:30 は 09:30)
    other = client.get(
        "/events", params={"since": "2026-11-01T00:30:00Z"}
    ).json()
    assert [item["job"] for item in other["items"]] == ["j-a", "j-b", "j-now"]


def test_events_no_duplicates_and_no_loss() -> None:
    """
    前の応答の now を次の since にして続けて呼ぶと同じジョブを 2 度返さず,
    読む間に終わったジョブ (now より後の終わり) を次の回に返すことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    moment = {"now": NOW}
    client, state = make_client(
        [done("j-1", "2026-11-01T10:00:10+09:00")],
        clock=lambda: moment["now"]
    )
    first = client.get(
        "/events", params={"since": "2026-11-01T10:00:00+09:00"}
    ).json()
    assert [item["job"] for item in first["items"]] == ["j-1"]

    # 読んだ後に終わったジョブ (now より後の終わり) は今の回では返さない
    state["jobs"].append(done("j-2", "2026-11-01T10:00:31+09:00"))
    same = client.get("/events", params={"since": first["now"]}).json()
    assert same["items"] == []

    # 時間が進んだ後の回では, 前の回で返さなかったジョブだけを返す
    moment["now"] = NOW + timedelta(seconds=10)
    second = client.get("/events", params={"since": first["now"]}).json()
    assert second["now"] == "2026-11-01T10:00:39+09:00"
    assert [item["job"] for item in second["items"]] == ["j-2"]
    third = client.get("/events", params={"since": second["now"]}).json()
    assert third["items"] == []

    # 終わった後に状態が変わっても知らせ直さない
    state["jobs"][0]["state"] = "failed"
    moment["now"] = NOW + timedelta(seconds=20)
    fourth = client.get("/events", params={"since": third["now"]}).json()
    assert fourth["items"] == []


def test_events_running_job_announced_once_after_finish() -> None:
    """
    動いている間は知らせず, 終わった回に 1 度だけ知らせることを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    moment = {"now": NOW}
    client, state = make_client(
        [make_job("j-1", state="finishing")], clock=lambda: moment["now"]
    )
    first = client.get(
        "/events", params={"since": "2026-11-01T10:00:00+09:00"}
    ).json()
    assert first["items"] == []

    state["jobs"][0].update(
        state="completed", finished_at="2026-11-01T10:00:35+09:00"
    )
    moment["now"] = NOW + timedelta(seconds=10)
    second = client.get("/events", params={"since": first["now"]}).json()
    assert [(i["job"], i["state"]) for i in second["items"]] == [
        ("j-1", "completed")
    ]
    third = client.get("/events", params={"since": second["now"]}).json()
    assert third["items"] == []


def test_events_announces_job_first_seen_by_this_call(
    waits: list[float]
) -> None:
    """
    終わってから誰も読み直していないジョブ (終了時刻は一覧を読み直した
    ときに付く) を, その回に 1 度だけ返し, 次の回では返さないことを
    確かめる関数

    Parameters
    ----------
    waits: list[float]
        待ちの秒の記録

    Returns
    ----------
    None
    """
    moment = {"now": NOW}
    pending = make_job("j-1", state="completed", finished_at=None)
    client, state = make_client([pending], clock=lambda: moment["now"])

    def stamp() -> None:
        # 一覧を読み直した時刻 (殻の今) が終了時刻になる
        if pending["finished_at"] is None:
            pending["finished_at"] = moment["now"].isoformat(
                timespec="seconds"
            )

    state["on_jobs"] = stamp
    first = client.get(
        "/events", params={"since": "2026-11-01T10:00:00+09:00"}
    ).json()
    assert pending["finished_at"] == "2026-11-01T10:00:30+09:00"
    assert [item["job"] for item in first["items"]] == ["j-1"]
    # 時刻の付いた秒を now にするため, 次の秒まで待つ (0.6 秒 + 余裕)
    assert first["now"] == "2026-11-01T10:00:30+09:00"
    assert len(waits) == 1 and 0.6 < waits[0] < 0.7

    # 同じ秒の次の回 (今の秒に時刻が付いたジョブがまだ見える) は待つが
    # 返さず, 時間が進んだ次の回は待たずに返さない
    again = client.get("/events", params={"since": first["now"]}).json()
    assert again["items"] == [] and len(waits) == 2
    moment["now"] = NOW + timedelta(seconds=30)
    second = client.get("/events", params={"since": first["now"]}).json()
    assert second["items"] == []
    assert len(waits) == 2


def test_events_job_stamped_after_now_goes_to_next_call(
    waits: list[float]
) -> None:
    """
    now を取った後に終了時刻が付いたジョブ (境目の秒) を今の回では返さず,
    次の回で 1 度だけ返すことを確かめる関数

    Parameters
    ----------
    waits: list[float]
        待ちの秒の記録

    Returns
    ----------
    None
    """
    moment = {"now": NOW}
    pending = make_job("j-1", state="completed", finished_at=None)
    client, state = make_client([pending], clock=lambda: moment["now"])
    reads = {"count": 0}

    def stamp() -> None:
        # 2 度目の読み (now を取った後) で終わったことにする
        reads["count"] += 1
        if reads["count"] == 2 and pending["finished_at"] is None:
            pending["finished_at"] = "2026-11-01T10:00:30+09:00"

    state["on_jobs"] = stamp
    first = client.get(
        "/events", params={"since": "2026-11-01T10:00:00+09:00"}
    ).json()
    assert first["items"] == [] and first["now"] == "2026-11-01T10:00:29+09:00"
    assert waits == []
    moment["now"] = NOW + timedelta(seconds=5)
    second = client.get("/events", params={"since": first["now"]}).json()
    assert [item["job"] for item in second["items"]] == ["j-1"]
    third = client.get("/events", params={"since": second["now"]}).json()
    assert third["items"] == []


def test_events_calls_jobs_twice(waits: list[float]) -> None:
    """
    1 回の呼び出しで段階のジョブの一覧を 2 回だけ読むことを確かめる関数

    Parameters
    ----------
    waits: list[float]
        待ちの秒の記録

    Returns
    ----------
    None
    """
    client, state = make_client([done("j-1", "2026-11-01T09:00:00+09:00")])
    reads = {"count": 0}

    def count() -> None:
        reads["count"] += 1

    state["on_jobs"] = count
    client.get("/events", params={"since": "2026-11-01T08:00:00+09:00"})
    assert reads["count"] == 2 and waits == []


@pytest.mark.parametrize("since", [
    None, "", "yesterday", "2026-11-01T10:00:00", "2026-11-01 10:00:00 09:00",
    "2026-13-01T10:00:00+09:00", "1700000000"
])
def test_events_bad_since(since: Any) -> None:
    """
    since が無いか時差付きの ISO 8601 でなければ, 段階を呼ばずに 400 と
    何をするかを含む文を返すことを確かめる関数

    Parameters
    ----------
    since: Any
        since の値 (None は付けない)

    Returns
    ----------
    None
    """
    client, _ = make_client([done("j-1", "2026-11-01T09:00:00+09:00")])
    params = {} if since is None else {"since": since}
    response = client.get("/events", params=params)
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "読めませんでした" in detail and "更新してください" in detail


def test_events_stage_down() -> None:
    """
    学習・評価の段階が落ちているとき, 段階の文を載せずに 502 を返すことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state: dict[str, Any] = {"jobs": [], "fail": ["train"]}
    api = create_mobile_api(
        "ML-Studio", "0", fake_stages(state), clock=lambda: NOW
    )
    response = TestClient(api).get(
        "/events", params={"since": "2026-11-01T00:00:00+09:00"}
    )
    assert response.status_code == 502
    assert LEAK not in response.text
