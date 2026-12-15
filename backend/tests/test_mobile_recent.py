from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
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
    results: list[dict[str, Any]],
    clock: Any = None,
    **state_extra: Any,
) -> tuple[TestClient, list[tuple[str, str, str]]]:
    """
    結果を決めた TestClient を作る関数

    Parameters
    ----------
    results: list[dict[str, Any]]
        推論の段階が返す結果
    clock: Any = None
        今の時刻を返す関数, None の場合は NOW
    **state_extra: Any
        段階の API の状態への追加 (fail, fail_bundles, slow_bundles, problems,
        bundles)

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
    api = create_mobile_api(
        "ML-Studio", "0", apis, clock=clock or (lambda: NOW)
    )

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
        "kind_name": "画像",
        "created_at": "2026-11-01T09:10:00+09:00",
        "brief": None,
        "experiment_verdict": {"level": None, "reason": None},
        "job": None,
        "part": None,
        "chain": None,
    }
    assert body["now"] == "2026-11-01T10:00:25+09:00"
    assert body["truncated"] is False
    assert body["incomplete"] is False
    assert LEAK not in response.text
    # 問題の一覧と推論パッケージの一覧は 1 回ずつ
    assert [c[2] for c in calls].count("/problems") == 1
    assert [c[2] for c in calls].count("/bundles") == 1

    # now を since にすると同じ結果は返らない
    again = client.get("/results/recent", params={"since": body["now"]}).json()
    assert [item["id"] for item in again["items"]] == []
    assert again["now"] == body["now"]


def test_recent_late_result_comes_next_time() -> None:
    """
    now より後の結果 (一覧に載るのが遅れた結果) が, 時計が進んだ次の回で 1 度だけ
    返ることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    clock = {"now": NOW}
    client, _ = make_client(
        [
            make_result("r-old", "b-1", "2026-11-01T10:00:20+09:00"),
            make_result("r-fresh", "b-1", "2026-11-01T10:00:27+09:00"),
        ],
        clock=lambda: clock["now"],
    )
    first = client.get("/results/recent", params={"since": SINCE}).json()
    assert [item["id"] for item in first["items"]] == ["r-old"]
    clock["now"] = NOW + timedelta(seconds=10)
    second = client.get(
        "/results/recent", params={"since": first["now"]}
    ).json()
    assert [item["id"] for item in second["items"]] == ["r-fresh"]
    clock["now"] = NOW + timedelta(seconds=20)
    third = client.get(
        "/results/recent", params={"since": second["now"]}
    ).json()
    assert third["items"] == []


def test_recent_now_is_cut_to_the_second() -> None:
    """
    now を秒に切り捨ててから絞るので, 秒より細かい created_at の結果が次の回で
    2 度返らないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    clock = {"now": NOW}
    client, _ = make_client(
        [
            make_result("r-exact", "b-1", "2026-11-01T10:00:25+09:00"),
            make_result("r-frac", "b-1", "2026-11-01T10:00:25.200000+09:00"),
            make_result("r-next", "b-1", "2026-11-01T10:00:26+09:00"),
        ],
        clock=lambda: clock["now"],
    )
    first = client.get("/results/recent", params={"since": SINCE}).json()
    assert [item["id"] for item in first["items"]] == ["r-exact"]
    assert first["now"] == "2026-11-01T10:00:25+09:00"
    second = client.get(
        "/results/recent", params={"since": first["now"]}
    ).json()
    assert second["items"] == []
    # 時計が進むと, 秒より細かい結果は 1 度だけ返る
    clock["now"] = NOW + timedelta(seconds=10)
    third = client.get(
        "/results/recent", params={"since": first["now"]}
    ).json()
    assert [item["id"] for item in third["items"]] == ["r-frac", "r-next"]
    fourth = client.get(
        "/results/recent", params={"since": third["now"]}
    ).json()
    assert fourth["items"] == []


def test_recent_mixed_time_zones() -> None:
    """
    時差の違う値と Z が文字でなく時刻として比べられ, 並ぶことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    client, _ = make_client(
        [
            # 時刻では 09:30 JST (文字では 09:30 の方が後ろに並ぶ)
            make_result("r-utc", "b-1", "2026-11-01T00:30:00Z"),
            make_result("r-jst", "b-1", "2026-11-01T09:10:00+09:00"),
            make_result("r-zero", "b-1", "2026-11-01T00:50:00+00:00"),
            # 時刻では since 以前
            make_result("r-early", "b-1", "2026-10-31T23:59:00Z"),
        ]
    )
    body = client.get(
        "/results/recent", params={"since": "2026-11-01T09:00:00+09:00"}
    ).json()
    assert [item["id"] for item in body["items"]] == [
        "r-jst",
        "r-utc",
        "r-zero",
    ]


def test_recent_bundle_of_two_problems() -> None:
    """
    複数の問題に属する推論パッケージの結果が問題ごとに 1 件返り, 同じ時刻の
    結果が 50 件目をまたいでもまとめて返ることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    other = "cccccccccccc"
    state = make_state()
    state["problems"].append({"id": other, "name": "別", "broken": None})
    state["bundles"][1]["problem_ids"] = [PROBLEM, other]
    results = [
        make_result("a-1", "b-2", "2026-11-01T09:10:00+09:00"),
        make_result("a-2", "b-2", "2026-11-01T09:20:00+09:00"),
    ]
    client, _ = make_client(
        results, problems=state["problems"], bundles=state["bundles"]
    )
    body = client.get("/results/recent", params={"since": SINCE}).json()
    pairs = [(item["problem"], item["id"]) for item in body["items"]]
    assert sorted(pairs) == [
        (PROBLEM, "a-1"),
        (PROBLEM, "a-2"),
        (other, "a-1"),
        (other, "a-2"),
    ]

    # 49 件の後に, 同じ時刻の結果 2 件 x 問題 2 つの 4 項目が並ぶ
    many = [
        make_result(f"m-{n:02d}", "b-1", f"2026-11-01T09:{n:02d}:00+09:00")
        for n in range(1, 50)
    ]
    ties = [
        make_result("t-1", "b-2", "2026-11-01T09:50:00+09:00"),
        make_result("t-2", "b-2", "2026-11-01T09:50:00+09:00"),
    ]
    client, _ = make_client(
        many + ties + [make_result("z", "b-1", "2026-11-01T09:55:00+09:00")],
        problems=state["problems"],
        bundles=state["bundles"],
    )
    body = client.get("/results/recent", params={"since": SINCE}).json()
    assert body["truncated"] is True
    assert len(body["items"]) == 53
    assert body["now"] == "2026-11-01T09:50:00+09:00"
    assert "z" not in [item["id"] for item in body["items"]]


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
        assert "新しい結果の確認に使う時刻" in response.json()["detail"]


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


def test_recent_overall_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    時間内に返らない推論パッケージを取得できなかったものとして incomplete にし,
    全てが返らなければ 502 になることを確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        差し替えの道具

    Returns
    ----------
    None
    """
    monkeypatch.setattr("ml_studio.mobile.RECENT_TIMEOUT_SEC", 0.2)
    results = [
        make_result("r-1", "b-1", "2026-11-01T09:10:00+09:00"),
        make_result("r-2", "b-2", "2026-11-01T09:20:00+09:00"),
    ]
    client, _ = make_client(results, slow_bundles=["b-1"])
    body = client.get("/results/recent", params={"since": SINCE}).json()
    assert [item["id"] for item in body["items"]] == ["r-2"]
    assert body["incomplete"] is True
    client, _ = make_client(results, slow_bundles=["b-1", "b-2"])
    response = client.get("/results/recent", params={"since": SINCE})
    assert response.status_code == 502


def test_recent_without_bundles() -> None:
    """
    問題に属する推論パッケージが 0 件のとき 200 と空の items を返すことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    client, calls = make_client([], bundles=[])
    response = client.get("/results/recent", params={"since": SINCE})
    assert response.status_code == 200
    body = response.json()
    assert body["items"] == []
    assert body["incomplete"] is False
    assert body["truncated"] is False
    assert not any(call[2] == "/results" for call in calls)


def test_recent_clock_goes_back() -> None:
    """
    時計が戻っても now が since より前にならず, since の文字のまま返ることを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    client, _ = make_client(
        [make_result("r-1", "b-1", "2026-11-01T09:10:00+09:00")]
    )
    since = "2026-11-01T10:00:40.500000+09:00"
    body = client.get("/results/recent", params={"since": since}).json()
    assert body["items"] == []
    assert body["now"] == since
