from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_mobile_read import LEAK, PROBLEM, Recorder, fake_stages, make_job

from ml_studio.mobile import create_mobile_api

# 時差 (東京)
JST = timezone(timedelta(hours=9))

# 時刻を決めた ML-Studio の今 (10:00:30 から 1 秒引いた 10:00:29 が now)
NOW = datetime(2026, 11, 1, 10, 0, 30, 400000, tzinfo=JST)


@pytest.fixture(autouse=True)
def waits(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    """
    次の秒までの待ちを実際には待たずに記録する関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        差し替えの道具

    Returns
    ----------
    waits: list[datetime]
        待ちを始めた時刻の記録
    """
    records: list[datetime] = []

    async def record(moment: datetime) -> None:
        records.append(moment)

    monkeypatch.setattr("ml_studio.mobile.wait_until_next_second", record)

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
    client, _ = make_client(
        [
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
        ]
    )
    response = client.get(
        "/events", params={"since": "2026-11-01T09:30:00+09:00"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["now"] == "2026-11-01T10:00:29+09:00"
    assert [item["job"] for item in body["items"]] == ["j-a", "j-b", "j-now"]
    assert body["items"][0] == {
        "job": "j-a",
        "problem": None,
        "state": "x",
        "finished_at": "2026-11-01T09:40:00+09:00",
    }
    assert body["items"][1]["problem"] == PROBLEM
    assert [item["state"] for item in body["items"]] == [
        "x",
        "failed",
        "stopped",
    ]
    for item in body["items"]:
        assert set(item) == {"job", "problem", "state", "finished_at"}
    assert set(body) == {"now", "items", "running"}
    # 動いているジョブは running と finishing の 2 つ (識別子が形に
    # 合わない物と終わった物は数えない)
    assert body["running"] == 2
    assert LEAK not in response.text

    # 違う時差の since も同じ時刻として比べる (UTC の 00:30 は 09:30)
    other = client.get(
        "/events", params={"since": "2026-11-01T00:30:00Z"}
    ).json()
    assert [item["job"] for item in other["items"]] == ["j-a", "j-b", "j-now"]


def test_events_finished_at_with_z() -> None:
    """
    末尾が Z の finished_at を, 時差の付いた時刻として since と now で
    比べることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    client, _ = make_client(
        [
            # UTC の 00:29 は 09:29 なので since より前
            done("j-before", "2026-11-01T00:29:00Z"),
            # UTC の 00:45 は 09:45 なので since と now の間
            done("j-inside", "2026-11-01T00:45:00Z"),
            # UTC の 01:00:31 は 10:00:31 なので now より後
            done("j-after", "2026-11-01T01:00:31Z"),
        ]
    )
    body = client.get(
        "/events", params={"since": "2026-11-01T09:30:00+09:00"}
    ).json()
    assert [item["job"] for item in body["items"]] == ["j-inside"]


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
        [done("j-1", "2026-11-01T10:00:10+09:00")], clock=lambda: moment["now"]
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
    assert first["running"] == 1

    state["jobs"][0].update(
        state="completed", finished_at="2026-11-01T10:00:35+09:00"
    )
    moment["now"] = NOW + timedelta(seconds=10)
    second = client.get("/events", params={"since": first["now"]}).json()
    assert [(i["job"], i["state"]) for i in second["items"]] == [
        ("j-1", "completed")
    ]
    assert second["running"] == 0
    third = client.get("/events", params={"since": second["now"]}).json()
    assert third["items"] == []


def stamping_job(
    moment: dict[str, datetime], state: dict[str, Any], **extra: Any
) -> dict[str, Any]:
    """
    読み直したときに終了時刻が付く (誰も読み直していない) ジョブを
    作って段階に置く関数

    Parameters
    ----------
    moment: dict[str, datetime]
        時計の今 (now の鍵)
    state: dict[str, Any]
        段階の API の返す物 (on_jobs を足す)
    **extra: Any
        上書きする項目

    Returns
    ----------
    job: dict[str, Any]
        ジョブの応答
    """
    pending = make_job("j-1", state="completed", finished_at=None, **extra)
    state["jobs"].append(pending)

    def stamp() -> None:
        # 一覧を読み直した時刻 (時計の今) が終了時刻になる
        if pending["finished_at"] is None:
            pending["finished_at"] = moment["now"].isoformat(
                timespec="seconds"
            )

    state["on_jobs"] = stamp

    return pending


def test_events_announces_job_first_seen_by_this_call(
    waits: list[datetime],
) -> None:
    """
    終わってから誰も読み直していないジョブ (終了時刻は一覧を読み直した
    ときに付く) を, その回に 1 度だけ返し, 次の回では返さないことを
    確かめる関数

    Parameters
    ----------
    waits: list[datetime]
        待ちを始めた時刻の記録

    Returns
    ----------
    None
    """
    moment = {"now": NOW}
    client, state = make_client([], clock=lambda: moment["now"])
    pending = stamping_job(moment, state)
    first = client.get(
        "/events", params={"since": "2026-11-01T10:00:00+09:00"}
    ).json()
    assert pending["finished_at"] == "2026-11-01T10:00:30+09:00"
    assert [item["job"] for item in first["items"]] == ["j-1"]
    # 時刻の付いた秒を now にするため, 次の秒まで待つ
    assert first["now"] == "2026-11-01T10:00:30+09:00"
    assert waits == [NOW]

    # since が付いた時刻以後なら, 同じ秒でも待たず返さない
    again = client.get("/events", params={"since": first["now"]}).json()
    assert again["items"] == [] and len(waits) == 1
    moment["now"] = NOW + timedelta(seconds=30)
    second = client.get("/events", params={"since": first["now"]}).json()
    assert second["items"] == [] and len(waits) == 1


def test_events_job_stamped_after_now_goes_to_next_call(
    waits: list[datetime],
) -> None:
    """
    now を取った後に終了時刻が付いたジョブ (境目の秒) を今の回では返さず,
    次の回で 1 度だけ返すことを確かめる関数

    Parameters
    ----------
    waits: list[datetime]
        待ちを始めた時刻の記録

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


def test_events_job_stamped_while_waiting_is_returned(
    waits: list[datetime],
) -> None:
    """
    待っている間 (2 度目の読みまで) に今の秒の時刻が付いたジョブも,
    今の回で返し, 次の回で重複しないことを確かめる関数

    Parameters
    ----------
    waits: list[datetime]
        待ちを始めた時刻の記録

    Returns
    ----------
    None
    """
    moment = {"now": NOW}
    client, state = make_client([], clock=lambda: moment["now"])
    stamping_job(moment, state)
    late = make_job("j-2", state="failed", finished_at=None)
    state["jobs"].append(late)
    reads = {"count": 0}
    first_stamp = state["on_jobs"]

    def stamp() -> None:
        reads["count"] += 1
        first_stamp()
        if reads["count"] == 2:
            late["finished_at"] = "2026-11-01T10:00:30+09:00"

    state["on_jobs"] = stamp
    first = client.get(
        "/events", params={"since": "2026-11-01T10:00:00+09:00"}
    ).json()
    assert len(waits) == 1
    assert [item["job"] for item in first["items"]] == ["j-1", "j-2"]
    second = client.get("/events", params={"since": first["now"]}).json()
    assert second["items"] == []


def test_events_no_wait_for_job_before_since(waits: list[datetime]) -> None:
    """
    今の秒に付いていても since 以前のジョブ (返す見込みの無い物) では
    待たないことを確かめる関数

    Parameters
    ----------
    waits: list[datetime]
        待ちを始めた時刻の記録

    Returns
    ----------
    None
    """
    client, _ = make_client([done("j-1", "2026-11-01T10:00:30+09:00")])
    body = client.get(
        "/events", params={"since": "2026-11-01T10:00:30+09:00"}
    ).json()
    assert body["items"] == [] and waits == []
    # 時計が戻っても now は since より小さくならない
    assert body["now"] == "2026-11-01T10:00:30+09:00"


@pytest.mark.parametrize("failing", [1, 2])
def test_events_stage_fails_once_then_recovers(
    waits: list[datetime], failing: int
) -> None:
    """
    1 度目だけ, または 2 度目 (待った後) だけ一覧の読みが失敗しても 502
    になり, 付いた時刻は残るので次の呼び出しで 1 度だけ返ることを
    確かめる関数

    Parameters
    ----------
    waits: list[datetime]
        待ちを始めた時刻の記録
    failing: int
        失敗させる読みの番号

    Returns
    ----------
    None
    """
    moment = {"now": NOW}
    client, state = make_client([], clock=lambda: moment["now"])
    stamping_job(moment, state)
    stamp = state["on_jobs"]
    reads = {"count": 0}

    def flaky() -> None:
        reads["count"] += 1
        if reads["count"] == failing:
            raise HTTPException(500, LEAK)
        stamp()

    state["on_jobs"] = flaky
    params = {"since": "2026-11-01T10:00:00+09:00"}
    failed = client.get("/events", params=params)
    assert failed.status_code == 502 and LEAK not in failed.text
    # 2 度目の失敗は 1 度目で時刻が付き, 待った後に起きる
    assert len(waits) == failing - 1
    moment["now"] = NOW + timedelta(seconds=5)
    reads["count"] = 10
    body = client.get("/events", params=params).json()
    assert [item["job"] for item in body["items"]] == ["j-1"]
    again = client.get("/events", params={"since": body["now"]}).json()
    assert again["items"] == []


def test_events_reads_jobs_twice(waits: list[datetime]) -> None:
    """
    時刻を確定させる読みと返す読みで, 1 回の呼び出しに段階のジョブの
    一覧を 2 回だけ読み, 待たないことを確かめる関数

    Parameters
    ----------
    waits: list[datetime]
        待ちを始めた時刻の記録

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


@pytest.mark.parametrize(
    "since",
    [
        None,
        "",
        "yesterday",
        "2026-11-01T10:00:00",
        "2026-11-01 10:00:00 09:00",
        "2026-13-01T10:00:00+09:00",
        "1700000000",
    ],
)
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
