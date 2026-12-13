import copy
from typing import Any

import pytest
from test_mobile_read import LEAK, PROBLEM, Setup, make_state

from ml_studio.chosen import (
    amount_text,
    chosen_words,
    probability_text,
    title_text,
)

# 論文を選ぶ結果 (問題の言葉は「を読む」と「本」と「読まない」)
PAPERS: dict[str, Any] = {
    "id": "r-5",
    "bundle_id": "b-2",
    "created_at": "2026-12-11T10:00:00+09:00",
    "path": LEAK,
    "brief": {
        "decided": "150 本のうち 30 本を読む。",
        "verdict": "reliable",
        "reason": "当てにできる",
        "next": "次",
        "answer_check": "正解と比べた 150 本のうち、「関係する」が正解なのは"
        " 38 本。",
    },
    "experiment_verdict": {"level": "good", "title": "上回りました"},
    "problem_info": {
        "id": PROBLEM,
        "name": "論文",
        "pain": LEAK,
        "success": "見逃す論文の数がキーワードの一致より少ない。",
        "baseline": None,
    },
    "problem_terms": {
        "action": "を読む",
        "unit": "本",
        "verb": "読む",
        "negative": "読まない",
    },
    "decision": {
        "decision": {"type": "select", "budget": None},
        "summary": {"rows": 150, "acting": 30},
    },
}


def rows_body(
    titles: list[Any], values: list[Any], sort: Any = "gain_if_acted"
) -> dict[str, Any]:
    """
    推論の段階の GET /results/{id}/rows に似た応答を作る関数

    Parameters
    ----------
    titles: list[Any]
        行ごとの題
    values: list[Any]
        行ごとの判断に使った値
    sort: Any = "gain_if_acted"
        並べ替えた列

    Returns
    ----------
    body: dict[str, Any]
        total, offset, columns, rows, sort, descending, title_column, titles
    """
    rows = [
        {"index": 10 + place, "abstract": LEAK, str(sort): value}
        for place, value in enumerate(values)
    ]
    body = {
        "total": 30,
        "offset": 0,
        "columns": ["index", "abstract", str(sort)],
        "rows": rows,
        "sort": sort,
        "descending": True,
        "title_column": "title",
        "titles": titles,
    }

    return body


def chosen_state(result: dict[str, Any], rows: Any = None) -> dict[str, Any]:
    """
    選ばれた行の一覧を読める段階の返すものを作る関数

    Parameters
    ----------
    result: dict[str, Any]
        足す結果 (推論パッケージ b-2 の結果)
    rows: Any = None
        行の応答 ({"true": ..., "false": ...}). None なら論文の見本

    Returns
    ----------
    state: dict[str, Any]
        make_state に結果と行の応答を足したもの
    """
    state = make_state()
    state["results"].append(copy.deepcopy(result))
    state["rows"] = {
        result["id"]: rows
        or {
            "true": rows_body(
                ["拡散モデルの汎化", "x" * 250, None], [28921.4, 3.456, 0.0]
            ),
            "false": rows_body(["対照学習の評価"], [21140.0]),
        }
    }

    return state


def test_chosen_list() -> None:
    """
    選んだ行の一覧が, 問題の言葉の文と, 題と値の並びを返すことを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = chosen_state(PAPERS)
    setup = Setup(state)
    path = f"/problems/{PROBLEM}/results/r-5/chosen"
    response = setup.get(path)
    assert response.status_code == 200
    assert response.json() == {
        "side": "chosen",
        "total": 30,
        "offset": 0,
        "title_column": "title",
        "value_label": "見込みの得",
        "sentence": "見込みの得が大きい順に並べた。",
        "boundary": None,
        "empty": "読む本が無い。",
        "items": [
            {
                "rank": 1,
                "row": 10,
                "title": "拡散モデルの汎化",
                "value": 28921.4,
                "value_text": "28,921",
            },
            {
                "rank": 2,
                "row": 11,
                "title": "x" * 199 + "…",
                "value": 3.456,
                "value_text": "3.46",
            },
            {
                "rank": 3,
                "row": 12,
                "title": "行 #12",
                "value": 0.0,
                "value_text": "0",
            },
        ],
    }
    # 入力の列の値は返さない
    assert LEAK not in response.text
    assert state["row_calls"] == [{"action": "true", "offset": 0, "limit": 30}]
    assert ("infer", "GET", "/results/r-5/rows") in setup.calls

    # 選ばなかった側は, どちらの側かを言い, 境目の文を添える
    body = setup.get(f"{path}?side=rest&offset=30&limit=50").json()
    assert body["side"] == "rest"
    assert body["sentence"] == "読まない方も、見込みの得が大きい順に並べた。"
    assert body["boundary"] == "上の方ほど、選ぶかどうかの境目に近い。"
    assert body["empty"] == "読まない本が無い。"
    assert body["items"][0]["rank"] == 31
    assert state["row_calls"][-1] == {
        "action": "false",
        "offset": 30,
        "limit": 50,
    }


def test_chosen_list_limited_and_quantity() -> None:
    """
    件数に上限がある意思決定では境目の文を出さず, 量を決める意思決定の
    選ばなかった側では値を出さないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    limited = copy.deepcopy(PAPERS)
    limited["decision"]["decision"]["budget"] = 30000
    body = (
        Setup(chosen_state(limited))
        .get(f"/problems/{PROBLEM}/results/r-5/chosen?side=rest")
        .json()
    )
    assert body["sentence"] == "読まない方も、見込みの得が大きい順に並べた。"
    assert body["boundary"] is None

    quantity = copy.deepcopy(PAPERS)
    quantity["problem_terms"] = None
    quantity["decision"]["decision"] = {"type": "quantity"}
    rows = {
        "true": rows_body(["店 A"], [12.0], sort="action"),
        "false": rows_body(["店 B"], [0.0], sort="action"),
    }
    setup = Setup(chosen_state(quantity, rows))
    path = f"/problems/{PROBLEM}/results/r-5/chosen"
    body = setup.get(path).json()
    assert body["value_label"] == "量"
    assert body["sentence"] == "量が大きい順に並べた。"
    assert body["empty"] == "量を足す行が無い。"
    body = setup.get(f"{path}?side=rest").json()
    assert body["value_label"] is None
    assert body["sentence"] is None
    assert body["boundary"] is None
    assert body["items"][0]["value"] is None
    assert body["items"][0]["value_text"] is None
    assert body["empty"] == "量を足さない行が無い。"


def test_chosen_list_probability() -> None:
    """
    確率で並べた振り分けの一覧が, 確率の名前と書き方を返すことを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    triage = copy.deepcopy(PAPERS)
    triage["problem_terms"] = None
    triage["decision"]["decision"] = {"type": "triage", "capacity": None}
    rows = {
        "true": rows_body(["a", "b"], [0.9996, 0.25], sort="p:悪い"),
        "false": rows_body(["c"], [0.2], sort="p:悪い"),
    }
    body = (
        Setup(chosen_state(triage, rows))
        .get(f"/problems/{PROBLEM}/results/r-5/chosen")
        .json()
    )
    assert body["value_label"] == "「悪い」の確率"
    assert [item["value_text"] for item in body["items"]] == [
        "99.9% 以上",
        "25.0%",
    ]
    assert body["empty"] == "回した行が無い。"


@pytest.mark.parametrize(
    "change",
    [
        lambda result: result.pop("decision"),
        lambda result: result.update({"column_output": False}),
        lambda result: result["brief"].update({"latest": {"text": "x"}}),
        lambda result: result["decision"]["summary"].update({"acting": 0}),
        lambda result: result["decision"]["summary"].update({"rows": None}),
    ],
)
def test_chosen_list_unavailable(change: Any) -> None:
    """
    一覧を出せない結果が 404 になり, 行を読まないことを確かめる関数

    Parameters
    ----------
    change: Any
        結果を一覧を出せない形に変える関数

    Returns
    ----------
    None
    """
    result = copy.deepcopy(PAPERS)
    change(result)
    setup = Setup(chosen_state(result))
    response = setup.get(f"/problems/{PROBLEM}/results/r-5/chosen")
    assert response.status_code == 404
    assert response.json() == {
        "detail": "この結果には選ばれた行の一覧がありません。"
    }
    assert ("infer", "GET", "/results/r-5/rows") not in setup.calls
    # 結果の詳細も, 一覧を開くボタンの文を返さない
    detail = setup.get(f"/problems/{PROBLEM}/results/r-5").json()
    assert detail["chosen"] is None


def test_chosen_list_bad_request() -> None:
    """
    読み方が合わなければ 400, 他の問題の結果と無い結果は 404 になることを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(chosen_state(PAPERS))
    path = f"/problems/{PROBLEM}/results/r-5/chosen"
    for query in (
        "side=all",
        "limit=0",
        "limit=51",
        "offset=-1",
        "offset=a",
        "limit=1.5",
    ):
        response = setup.get(f"{path}?{query}")
        assert response.status_code == 400, query
        assert response.json() == {"detail": "一覧の指定が正しくありません。"}
    assert setup.get(f"{path}?limit=50").status_code == 200

    other = copy.deepcopy(PAPERS)
    other["bundle_id"] = "b-3"
    setup = Setup(chosen_state(other))
    for result in ("r-5", "r-9"):
        response = setup.get(f"/problems/{PROBLEM}/results/{result}/chosen")
        assert response.status_code == 404
        assert response.json() == {
            "detail": "結果が見つかりません。一覧を読み直してください。"
        }
    assert ("infer", "GET", "/results/r-5/rows") not in setup.calls


def test_chosen_list_old_stage() -> None:
    """
    題を返さない古い推論の段階では 502 になることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    old = rows_body(["a"], [1.0])
    old.pop("titles")
    state = chosen_state(PAPERS, {"true": old, "false": old})
    response = Setup(state).get(f"/problems/{PROBLEM}/results/r-5/chosen")
    assert response.status_code == 502
    assert "推論" in response.json()["detail"]
    assert LEAK not in response.text


def test_result_detail_chosen_and_criteria() -> None:
    """
    結果の詳細が, 一覧を開くボタンの文と, 正解と比べた数の文と, 問題の
    基準を返すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(chosen_state(PAPERS))
    body = setup.get(f"/problems/{PROBLEM}/results/r-5").json()
    assert body["chosen"] == {
        "open": "読む 30 本を見る",
        "chosen": "読む 30 本",
        "rest": "読まない 120 本",
    }
    assert body["brief"]["answer_check"] == (
        "正解と比べた 150 本のうち、「関係する」が正解なのは 38 本。"
    )
    assert body["criteria"] == {
        "success": "見逃す論文の数がキーワードの一致より少ない。",
        "baseline": None,
    }
    assert LEAK not in str(body)

    # 問題につないでいない結果は基準が両方 null
    body = setup.get(f"/problems/{PROBLEM}/results/r-1").json()
    assert body["criteria"] == {"success": None, "baseline": None}
    assert body["brief"]["answer_check"] is None
    assert body["chosen"] is None


def test_chosen_words() -> None:
    """
    ボタンの文が, 問題の言葉と意思決定の型で変わることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    result = copy.deepcopy(PAPERS)
    result["decision"]["summary"] = {"rows": 1500, "acting": 1200}
    words = chosen_words(result)
    assert words is not None
    assert words["chosen"] == "読む 1,200 本"
    assert words["rest"] == "読まない 300 本"

    # 選ばない側の言い方が無ければ「選ばなかった」
    result["problem_terms"]["negative"] = " "
    words = chosen_words(result)
    assert words is not None
    assert words["rest"] == "選ばなかった 300 本"

    # 問題の言葉が無いか, 助詞だけなら既定の言葉
    for terms in (None, {"action": "を", "unit": "本"}):
        result["problem_terms"] = terms
        for kind, chosen, rest in (
            ("select", "選んだ 1,200 件", "選ばなかった 300 件"),
            ("triage", "回した 1,200 件", "回さなかった 300 件"),
            ("quantity", "量を足す 1,200 件", "量を足さない 300 件"),
        ):
            result["decision"]["decision"]["type"] = kind
            words = chosen_words(result)
            assert words is not None
            assert (words["chosen"], words["rest"]) == (chosen, rest)
            assert words["noun"] == "行"

    # verb が無ければ, action の頭の助詞を除く
    result["problem_terms"] = {"action": "に電話する", "unit": "人"}
    result["decision"]["decision"]["type"] = "select"
    words = chosen_words(result)
    assert words is not None
    assert words["open"] == "電話する 1,200 人を見る"


def test_value_texts() -> None:
    """
    値と題の書き方を確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert amount_text(1234567.8) == "1,234,568"
    assert amount_text(100.0) == "100"
    assert amount_text(99.999) == "100"
    assert amount_text(12.5) == "12.5"
    assert amount_text(-0.001) == "0"
    assert amount_text(-3.0) == "-3"
    assert probability_text(0.9995) == "99.9% 以上"
    assert probability_text(1.0) == "100.0%"
    assert probability_text(0.12345) == "12.3%"
    assert title_text("  題  ", 3) == "題"
    assert title_text("", 3) == "行 #3"
    assert title_text(5, 3) == "行 #3"
