from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_mobile import MOBILE_TOKEN, TOKEN, build_app
from test_mobile_read import LEAK, PROBLEM, Setup, make_state

from ml_studio.mobile import (
    MAX_HEADLINE_CHARS,
    MAX_MEASURES,
    MAX_POINTS,
    MAX_VERDICT_TEXT_CHARS,
    pick_brief_detail,
)


def detailed_state() -> dict[str, Any]:
    """
    結論の 1 文と理由の箇条を持つ結果のある段階の返すものを作る関数

    Parameters
    ----------
    None

    Returns
    ----------
    state: dict[str, Any]
        make_state の r-1 に要約の詳細と判定の 1 文を足したもの
    """
    state = make_state()
    first = state["results"][0]
    first["brief"].update(
        {
            "headline": "12 件のうち 7 件を「解約」と判断した",
            "headline_note": "保留の 1 件は accuracy に数えない。",
            "points": [
                "accuracy は 92% (12 件中 11 件)。",
                3,
                "",
                "差は小さい。",
            ],
            # 型の崩れた項目と知らない役割の項目は落とす
            "measures": [
                {
                    "text": "渡した表の、学習に使っていない 12 件で測った "
                    "accuracy は 92% (11 件が正解)。",
                    "role": "basis",
                },
                {"text": 3, "role": "other"},
                {"text": "役割が違う。", "role": "main"},
                "文だけ",
                {
                    "text": "学習のときの評価 (学習に使っていない行): "
                    "テスト用の 40 行で accuracy 90.0% (36/40)。",
                    "role": "other",
                },
            ],
        }
    )
    first["experiment_verdict"]["text"] = (
        "accuracy の 0.92 は比べる相手の 0.75 を上回る"
    )

    return state


def test_result_detail() -> None:
    """
    結果の詳細が, 一覧の項目に結論と理由の箇条と判定の 1 文を足して返す
    ことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(detailed_state())
    response = setup.get(f"/problems/{PROBLEM}/results/r-1")
    assert response.status_code == 200
    assert response.json() == {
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
            "headline": "12 件のうち 7 件を「解約」と判断した",
            "headline_note": "保留の 1 件は accuracy に数えない。",
            "points": ["accuracy は 92% (12 件中 11 件)。", "差は小さい。"],
            "answer_check": None,
            "measures": [
                {
                    "text": "渡した表の、学習に使っていない 12 件で測った "
                    "accuracy は 92% (11 件が正解)。",
                    "role": "basis",
                },
                {
                    "text": "学習のときの評価 (学習に使っていない行): "
                    "テスト用の 40 行で accuracy 90.0% (36/40)。",
                    "role": "other",
                },
            ],
        },
        "experiment_verdict": {
            "level": "good",
            "reason": "比べる相手を上回りました",
            "text": "accuracy の 0.92 は比べる相手の 0.75 を上回る",
        },
        "job": "abc123def456",
        "part": None,
        "chain": None,
        "criteria": {"success": None, "baseline": None},
        "chosen": None,
    }
    assert LEAK not in response.text
    assert ("infer", "GET", "/results/r-1") in setup.calls


def test_result_detail_without_extra() -> None:
    """
    要約の詳細を返さない結果では, 結論が null で箇条が空になることを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    body = Setup(make_state()).get(f"/problems/{PROBLEM}/results/r-1").json()
    assert body["brief"]["headline"] is None
    assert body["brief"]["headline_note"] is None
    assert body["brief"]["points"] == []
    # 判定の 1 文は段階の文をそのまま写す (見本の値は LEAK)
    assert body["experiment_verdict"]["text"] == LEAK
    body = Setup(make_state()).get(f"/problems/{PROBLEM}/results/r-2").json()
    assert body["brief"] is None
    assert body["experiment_verdict"] == {
        "level": None,
        "reason": None,
        "text": None,
    }


def test_result_detail_not_found() -> None:
    """
    無い結果, 他の問題の結果, 形の違う識別子が 404 になることを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(make_state())
    for path in (
        f"/problems/{PROBLEM}/results/r-9",
        # r-3 は他の問題の推論パッケージの結果
        f"/problems/{PROBLEM}/results/r-3",
        f"/problems/{PROBLEM}/results/r.1",
    ):
        response = setup.get(path)
        assert response.status_code == 404
        assert response.json() == {
            "detail": "結果が見つかりません。一覧を読み直してください。"
        }
    # 形の違う識別子は段階を呼ばない
    assert ("infer", "GET", "/results/r.1") not in setup.calls


def test_pick_brief_detail_limits() -> None:
    """
    結論と箇条を字数と数の上限で切ることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    brief = {
        "decided": "a",
        "verdict": "unknown",
        "reason": "b",
        "next": "c",
        "headline": "x" * 500,
        "headline_note": 3,
        "points": ["p" * 300] * 15,
    }
    picked = pick_brief_detail(brief)
    assert picked is not None
    assert picked["headline"] == "x" * (MAX_HEADLINE_CHARS - 1) + "…"
    assert picked["headline_note"] is None
    assert len(picked["points"]) == MAX_POINTS
    # 推論の段階が残した 6 つ (末尾の断りを含む) は切らない
    six = pick_brief_detail({**brief, "points": [f"p{i}" for i in range(6)]})
    assert six is not None
    assert six["points"] == [f"p{i}" for i in range(6)]
    assert all(len(point) == MAX_HEADLINE_CHARS for point in picked["points"])
    # 測った数が無い古い結果は空の並び
    assert picked["measures"] == []
    # 測った数も 1 つの文を 200 字, 項目を 3 つまでで切る
    many = pick_brief_detail(
        {**brief, "measures": [{"text": "m" * 300, "role": "other"}] * 5}
    )
    assert many is not None
    assert len(many["measures"]) == MAX_MEASURES
    assert all(
        item == {"text": "m" * (MAX_HEADLINE_CHARS - 1) + "…", "role": "other"}
        for item in many["measures"]
    )
    # 並びでない値は空の並び
    broken = pick_brief_detail({**brief, "measures": {"text": "a"}})
    assert broken is not None and broken["measures"] == []
    assert pick_brief_detail({"decided": "a"}) is None
    assert MAX_VERDICT_TEXT_CHARS == 400


def test_result_detail_needs_mobile_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    結果の詳細も, スマホ用のトークンが無いか ML-Studio の画面のトークン
    では 401 になることを確かめる関数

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
    path = f"/api/mobile/v1/problems/{PROBLEM}/results/r-1"
    assert client.get(path).status_code == 401
    shell = {"x-studio-token": TOKEN}
    assert client.get(path, headers=shell).status_code == 401
    wrong = {"x-studio-token": MOBILE_TOKEN + "x"}
    assert client.get(path, headers=wrong).status_code == 401
    # 合うトークンなら認証を通り, 結果が無いので 404
    mobile = {"x-studio-token": MOBILE_TOKEN}
    assert client.get(path, headers=mobile).status_code == 404
