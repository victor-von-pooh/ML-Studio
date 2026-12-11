from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_mobile import MOBILE_TOKEN, TOKEN, build_app
from test_mobile_read import LEAK, PROBLEM, Setup, make_state

from ml_studio.mobile import (
    MAX_HEADLINE_CHARS,
    MAX_POINTS,
    MAX_VERDICT_TEXT_CHARS,
    pick_brief_detail,
)


def detailed_state() -> dict[str, Any]:
    """
    結論の 1 文と理由の箇条を持つ結果のある段階の返す物を作る関数

    Parameters
    ----------
    None

    Returns
    ----------
    state: dict[str, Any]
        make_state の r-1 に要約の詳細と判定の 1 文を足した物
    """
    state = make_state()
    first = state["results"][0]
    first["brief"].update(
        {
            "headline": "12 件のうち 7 件を「解約」と判断した",
            "headline_note": "保留の 1 件は正解率に数えない。",
            "points": [
                "正解率は 92% (12 件中 11 件)。",
                3,
                "",
                "差は小さい。",
            ],
        }
    )
    first["experiment_verdict"]["text"] = (
        "正解率 0.92 は比べる相手の 0.75 を上回る"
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
        "created_at": "2026-11-01T10:00:00+09:00",
        "brief": {
            "decided": "決めた",
            "verdict": "reliable",
            "reason": "信頼できる",
            "next": "次",
            "headline": "12 件のうち 7 件を「解約」と判断した",
            "headline_note": "保留の 1 件は正解率に数えない。",
            "points": ["正解率は 92% (12 件中 11 件)。", "差は小さい。"],
            "answer_check": None,
        },
        "experiment_verdict": {
            "level": "good",
            "reason": "比べる相手を上回りました",
            "text": "正解率 0.92 は比べる相手の 0.75 を上回る",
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
        "points": ["p" * 300] * 9,
    }
    picked = pick_brief_detail(brief)
    assert picked is not None
    assert picked["headline"] == "x" * (MAX_HEADLINE_CHARS - 1) + "…"
    assert picked["headline_note"] is None
    assert len(picked["points"]) == MAX_POINTS
    assert all(len(point) == MAX_HEADLINE_CHARS for point in picked["points"])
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
