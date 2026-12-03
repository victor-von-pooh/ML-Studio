from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi.testclient import TestClient
from test_mobile_read import (
    LEAK,
    PROBLEM,
    Recorder,
    fake_stages,
    make_state,
)

from ml_studio.mobile import create_mobile_api

JST = timezone(timedelta(hours=9))

# 今の時刻 (5 秒引いた 10:00:25 が now)
NOW = datetime(2026, 11, 1, 10, 0, 30, 400000, tzinfo=JST)
SINCE = "2026-11-01T09:00:00+09:00"


def make_result(
    result: str, bundle: str, created_at: Any, **extra: Any
) -> dict[str, Any]:
    """
    推論の段階の結果を作る関数

    Parameters
    ----------
    result: str
        結果の識別子
    bundle: str
        推論パッケージの識別子
    created_at: Any
        作成時刻
    **extra: Any
        上書きする項目

    Returns
    ----------
    result: dict[str, Any]
        結果
    """
    return {
        "id": result,
        "bundle_id": bundle,
        "created_at": created_at,
        "brief": None,
        **extra,
    }


def make_client(
    results: list[dict[str, Any]], **state_extra: Any
) -> tuple[TestClient, list[tuple[str, str, str]]]:
    """
    結果を決めた TestClient を作る関数

    Parameters
    ----------
    results: list[dict[str, Any]]
        推論の段階が返す結果
    **state_extra: Any
        段階の API の状態への追加 (fail, fail_bundles)

    Returns
    ----------
    pair: tuple[TestClient, list[tuple[str, str, str]]]
        クライアントと, 段階の API の呼ばれた記録
    """
    state = make_state()
    state["results"] = results
    state.update(state_extra)
    calls: list[tuple[str, str, str]] = []
    apis = {
        key: Recorder(key, api, calls)
        for key, api in fake_stages(state).items()
    }
    api = create_mobile_api("ML-Studio", "0", apis, clock=lambda: NOW)

    return TestClient(api), calls


def test_recent_window_shape_and_order() -> None:
    """
    since < created_at <= now の結果だけが古い順に, 結果の 1 件と同じ形に
    problem を足した項目で返り, now を次の since にしても重ならないことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    client, calls = make_client(
        [
            make_result("r-edge", "b-1", SINCE),
            make_result("r-before", "b-1", "2026-11-01T08:00:00+09:00"),
            make_result("r-late", "b-2", "2026-11-01T09:50:00+09:00"),
            make_result("r-a", "b-1", "2026-11-01T09:10:00+09:00"),
            make_result("r-now", "b-1", "2026-11-01T10:00:25+09:00"),
            make_result("r-fresh", "b-1", "2026-11-01T10:00:27+09:00"),
            make_result("r-none", "b-1", None),
            make_result("r-junk", "b-1", "あ"),
            make_result("r-naive", "b-1", "2026-11-01T09:20:00"),
            make_result("r-other", "b-3", "2026-11-01T09:30:00+09:00"),
        ]
    )
    response = client.get("/results/recent", params={"since": SINCE})
    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body["items"]] == [
        "r-a",
        "r-late",
        "r-now",
    ]
    assert body["items"][0] == {
        "problem": PROBLEM,
        "id": "r-a",
        "bundle": "写真の推論パッケージ",
        "kind": "image",
        "created_at": "2026-11-01T09:10:00+09:00",
        "brief": None,
        "experiment_verdict": {"level": None, "reason": None},
        "job": None,
    }
    assert body["now"] == "2026-11-01T10:00:25+09:00"
    assert body["truncated"] is False
    assert body["incomplete"] is False
    assert LEAK not in response.text
    # 問題の一覧と推論パッケージの一覧は 1 回ずつ
    assert [c[2] for c in calls].count("/problems") == 1
    assert [c[2] for c in calls].count("/bundles") == 1

    # now を since にすると同じ結果は返らず, 直後に載った結果は返る
    again = client.get("/results/recent", params={"since": body["now"]}).json()
    assert [item["id"] for item in again["items"]] == []
    assert again["now"] == body["now"]


def test_recent_since_is_required() -> None:
    """
    since が無いか形式が違えば 400 になることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    client, _ = make_client([])
    for params in ({}, {"since": "あ"}, {"since": "2026-11-01T09:00:00"}):
        response = client.get("/results/recent", params=params)
        assert response.status_code == 400
        assert "新しい結果の時刻" in response.json()["detail"]


def test_recent_truncated_and_ties() -> None:
    """
    50 件を超えたら古い方から返して truncated にし, now を最後の項目の
    created_at にし, 同じ created_at は 50 件を超えてもまとめて返すことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """

    def stamp(minute: int) -> str:
        return f"2026-11-01T09:{minute:02d}:00+09:00"

    results = [
        make_result(f"r-{n:02d}", "b-1", stamp(n)) for n in range(1, 56)
    ]
    # 50 件目 (9:50) の前後に同じ時刻の結果 (b-2 は同じ問題)
    results += [
        make_result("t-1", "b-2", stamp(50)),
        make_result("t-2", "b-2", stamp(50)),
    ]
    client, _ = make_client(results)
    first = client.get("/results/recent", params={"since": SINCE}).json()
    assert first["truncated"] is True
    ids = [item["id"] for item in first["items"]]
    assert ids[:49] == [f"r-{n:02d}" for n in range(1, 50)]
    assert sorted(ids[49:]) == ["r-50", "t-1", "t-2"]
    assert first["now"] == stamp(50)

    # 続きは 51 件目から. 同じ結果は返らない
    second = client.get(
        "/results/recent", params={"since": first["now"]}
    ).json()
    assert [item["id"] for item in second["items"]] == [
        f"r-{n:02d}" for n in range(51, 56)
    ]
    assert second["truncated"] is False
    assert second["now"] == "2026-11-01T10:00:25+09:00"


def test_recent_incomplete() -> None:
    """
    一部の推論パッケージが取得できなければ取得できた分を返して incomplete に
    し, truncated と重なっても now は最後の項目の created_at になることを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    results = [
        make_result("r-1", "b-1", "2026-11-01T09:10:00+09:00"),
        make_result("r-2", "b-2", "2026-11-01T09:20:00+09:00"),
    ]
    client, _ = make_client(results, fail_bundles=["b-1"])
    body = client.get("/results/recent", params={"since": SINCE}).json()
    assert [item["id"] for item in body["items"]] == ["r-2"]
    assert body["incomplete"] is True
    assert body["truncated"] is False
    assert body["now"] == "2026-11-01T10:00:25+09:00"

    many = [
        make_result(f"m-{n:02d}", "b-2", f"2026-11-01T09:{n:02d}:00+09:00")
        for n in range(1, 52)
    ]
    client, _ = make_client(many + results[:1], fail_bundles=["b-1"])
    body = client.get("/results/recent", params={"since": SINCE}).json()
    assert body["truncated"] is True
    assert body["incomplete"] is True
    assert len(body["items"]) == 50
    assert body["now"] == "2026-11-01T09:50:00+09:00"


def test_recent_stage_failures_are_502() -> None:
    """
    問題の一覧, GET /bundles, 全ての推論パッケージの結果が取得できなければ
    502 になることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    results = [make_result("r-1", "b-1", "2026-11-01T09:10:00+09:00")]
    for failing in (["problem"], ["infer"]):
        client, _ = make_client(results, fail=failing)
        response = client.get("/results/recent", params={"since": SINCE})
        assert response.status_code == 502
        assert LEAK not in response.text
    client, _ = make_client(results, fail_bundles=["b-1", "b-2"])
    response = client.get("/results/recent", params={"since": SINCE})
    assert response.status_code == 502
    assert LEAK not in response.text
