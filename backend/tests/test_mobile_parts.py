from collections import Counter
from datetime import UTC, datetime
from typing import Any

from test_mobile_read import LEAK, PROBLEM, Setup, make_job, make_state

from ml_studio.stages import (
    MAX_PART_CHARS,
    bundle_parts,
    overall_progress,
    part_names,
    pick_chain,
)

# 段の名前 (傘の課題の 2 つの段)
WEATHER, UMBRELLA = "天気", "傘"


def progress(state: str, summary: str = "文") -> dict[str, Any]:
    """
    段階の進みの応答を作る関数 (外に出さない値入り)

    Parameters
    ----------
    state: str
        進みの状態
    summary: str = "文"
        状態の短い文

    Returns
    ----------
    body: dict[str, Any]
        段階の GET /progress の応答
    """
    body = {"state": state, "summary": summary, "back": None, "path": LEAK}

    return body


def chained_state() -> dict[str, Any]:
    """
    段に分けた問題を持つ段階の API の返すものを作る関数

    1 段目「天気」は学習が済み, 2 段目「傘」はデータの分析から未着手.
    推論パッケージ b-1 は傘の段, b-2 は天気の段から作ったもの

    Parameters
    ----------
    None

    Returns
    ----------
    state: dict[str, Any]
        make_state に段の値を足したもの
    """
    state = make_state()
    state["problems"][0]["parts"] = [WEATHER, UMBRELLA]
    state["part_progress"] = {
        **{
            (key, WEATHER): progress("done", f"{key} 済み")
            for key in ("problem", "data", "model", "train")
        },
        ("problem", UMBRELLA): progress("done", "答え済み"),
        ("data", UMBRELLA): progress("none", "データの分析がまだ"),
        ("model", UMBRELLA): progress("blocked", "前提が不足"),
        ("train", UMBRELLA): None,
    }
    state["chains"] = {
        PROBLEM: {
            "id": PROBLEM,
            "final": UMBRELLA,
            "parts": [
                {
                    "id": WEATHER,
                    "project": LEAK,
                    "choices": [
                        {"id": "b-2", "from_part": True},
                        {"id": "b-1", "from_part": False},
                    ],
                },
                {
                    "id": UMBRELLA,
                    "project": LEAK,
                    "choices": [
                        {"id": "b-1", "from_part": True},
                        {"id": "b-2", "from_part": False},
                    ],
                },
            ],
        }
    }

    return state


def test_part_names() -> None:
    """
    段の名前の並びを, 2 つ以上の名前がそろうときだけ返すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert part_names([WEATHER, UMBRELLA]) == [WEATHER, UMBRELLA]
    # 段が 1 つ, 無い, 形の違う値は段に分けた問題として扱わない
    assert part_names([WEATHER]) == []
    assert part_names(None) == []
    assert part_names([WEATHER, 3]) == []
    assert part_names([WEATHER, ""]) == []
    # 長い名前は字数の上限で切る
    assert part_names(["a" * 300, "b"]) == ["a" * MAX_PART_CHARS, "b"]


def test_overall_progress() -> None:
    """
    段を選ばない進みが, 最初に済んでいない段の進みになることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    done = {"state": "done", "summary": "済み", "back": None}
    skip = {"state": "skip", "summary": "不要", "back": None}
    none = {"state": "none", "summary": "まだ", "back": "data"}
    assert overall_progress([(WEATHER, done), (UMBRELLA, none)]) == {
        "state": "none",
        "summary": "「傘」の段: まだ",
        "back": "data",
    }
    # 全ての段が済んでいれば最後の段
    assert overall_progress([(WEATHER, skip), (UMBRELLA, done)]) == {
        "state": "done",
        "summary": "「傘」の段: 済み",
        "back": None,
    }
    # 前の段が済んでいなければ, 後の段が済んでいても前の段
    earlier = overall_progress([(WEATHER, none), (UMBRELLA, done)])
    assert earlier is not None
    assert earlier["summary"].startswith("「天気」の段: ")
    # 選んだ段が読めなければ null. 段が無ければ null
    assert overall_progress([(WEATHER, done), (UMBRELLA, None)]) is None
    assert overall_progress([]) is None


def test_problems_with_parts() -> None:
    """
    段に分けた問題の一覧が, 段の名前と段ごとの進みと, 段を選ばない進みを
    返すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = chained_state()
    response = Setup(state).get("/problems")
    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["parts"] == [WEATHER, UMBRELLA]
    assert item["part_progress"] == [
        {
            "part": WEATHER,
            "progress": {
                key: {"state": "done", "summary": f"{key} 済み", "back": None}
                for key in ("problem", "data", "model", "train")
            },
        },
        {
            "part": UMBRELLA,
            "progress": {
                "problem": {
                    "state": "done",
                    "summary": "答え済み",
                    "back": None,
                },
                "data": {
                    "state": "none",
                    "summary": "データの分析がまだ",
                    "back": None,
                },
                "model": {
                    "state": "blocked",
                    "summary": "前提が不足",
                    "back": None,
                },
                "train": None,
            },
        },
    ]
    # 問題の設定と推論は段を渡さない値. 他は最初に済んでいない段
    assert item["progress"] == {
        "problem": {"state": "done", "summary": "済み", "back": None},
        "data": {
            "state": "none",
            "summary": "「傘」の段: データの分析がまだ",
            "back": None,
        },
        "model": {
            "state": "blocked",
            "summary": "「傘」の段: 前提が不足",
            "back": None,
        },
        "train": None,
        "infer": {"state": "done", "summary": "済み", "back": None},
    }
    assert LEAK not in response.text
    # 段を渡さずに読むのは問題の設定と推論だけ. 推論は段ごとに読まない
    calls = state["progress_calls"]
    assert sorted(key for key, part in calls if part is None) == [
        "infer",
        "problem",
    ]
    assert Counter(calls) == Counter(
        [("problem", None), ("infer", None)]
        + [
            (key, part)
            for part in (WEATHER, UMBRELLA)
            for key in ("problem", "data", "model", "train")
        ]
    )


def test_training_part() -> None:
    """
    学習の項目が, 学習・評価の段階の段の名前を写すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [
        make_job("job-a", part=WEATHER),
        make_job("job-b", part=3, created_at="2026-11-01T09:00:00+09:00"),
    ]
    items = Setup(state).get(f"/problems/{PROBLEM}/training").json()["items"]
    assert [item["part"] for item in items] == [WEATHER, None]
    running = Setup(state).get("/training/running").json()["items"]
    assert [item["part"] for item in running] == [WEATHER, None]


def test_pick_chain() -> None:
    """
    段をつないだ結果の記録から, 最終の段と段の名前だけを取り出すことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    chain = {
        "problem_id": PROBLEM,
        "problem": LEAK,
        "final": UMBRELLA,
        "parts": [
            {"id": WEATHER, "bundle": LEAK, "bundle_id": "b-2"},
            {"id": UMBRELLA, "bundle": LEAK, "bundle_id": "b-1"},
        ],
    }
    assert pick_chain(chain) == {
        "final": UMBRELLA,
        "parts": [WEATHER, UMBRELLA],
    }
    assert pick_chain(None) is None
    assert pick_chain({"final": UMBRELLA, "parts": []}) is None
    assert pick_chain({"final": None, "parts": chain["parts"]}) is None
    assert pick_chain({"final": UMBRELLA, "parts": [{"id": 1}]}) is None


def test_bundle_parts() -> None:
    """
    段のつなぎから, 段の学習のプロジェクトで作った推論パッケージだけを段に
    当てることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    body = chained_state()["chains"][PROBLEM]
    assert bundle_parts(body) == {"b-1": UMBRELLA, "b-2": WEATHER}
    assert bundle_parts(None) == {}
    assert bundle_parts({"parts": [{"id": None, "choices": []}]}) == {}


def test_results_with_parts() -> None:
    """
    結果の項目が, 推論パッケージの段と, 段をつないだ結果の記録を持つことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = chained_state()
    # r-1 は傘の段の推論パッケージを段をつないで使った結果
    state["results"][0]["chain"] = {
        "problem_id": PROBLEM,
        "problem": LEAK,
        "final": UMBRELLA,
        "parts": [
            {"id": WEATHER, "bundle": LEAK},
            {"id": UMBRELLA, "bundle": LEAK},
        ],
    }
    setup = Setup(state)
    response = setup.get(f"/problems/{PROBLEM}/results")
    assert response.status_code == 200
    items = {item["id"]: item for item in response.json()["items"]}
    assert items["r-1"]["chain"] == {
        "final": UMBRELLA,
        "parts": [WEATHER, UMBRELLA],
    }
    assert items["r-1"]["part"] == UMBRELLA
    assert items["r-2"]["chain"] is None
    assert items["r-2"]["part"] == WEATHER
    assert LEAK not in response.text
    assert ("infer", "GET", f"/chains/{PROBLEM}") in setup.calls

    # 段のつなぎを読めなければ段は null で, 一覧は返す
    del state["chains"]
    items = Setup(state).get(f"/problems/{PROBLEM}/results").json()["items"]
    assert {item["id"]: item["part"] for item in items} == {
        "r-1": UMBRELLA,
        "r-2": None,
    }


def test_photo_bundles_with_parts() -> None:
    """
    写真の推論パッケージの項目が, 作った段の名前を持つことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = chained_state()
    items = Setup(state).get(f"/problems/{PROBLEM}/photo-bundles").json()
    assert items == {
        "items": [
            {
                "id": "b-1",
                "name": "写真の推論パッケージ",
                "kind": "image",
                "kind_name": "画像",
                "part": UMBRELLA,
            }
        ]
    }


def test_recent_with_parts() -> None:
    """
    新しい結果が段の値を持ち, 段のつなぎは段に分けた問題だけ読むことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = chained_state()
    later = datetime(2026, 11, 3, tzinfo=UTC)
    setup = Setup(state, clock=lambda: later)
    response = setup.client.get(
        "/results/recent", params={"since": "2026-10-01T00:00:00+09:00"}
    )
    assert response.status_code == 200
    items = {
        (item["problem"], item["id"]): item
        for item in response.json()["items"]
    }
    assert items[(PROBLEM, "r-2")]["part"] == WEATHER
    assert items[(PROBLEM, "r-1")]["part"] == UMBRELLA
    assert items[(PROBLEM, "r-1")]["chain"] is None
    # 段に分けた問題だけ段のつなぎを読む
    chains = [call for call in setup.calls if call[2].startswith("/chains/")]
    assert chains == [("infer", "GET", f"/chains/{PROBLEM}")]
