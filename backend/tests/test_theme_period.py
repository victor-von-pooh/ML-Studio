"""
新しい期間で測った結果を, 文と表にすることのテスト

period_replies.json は, 30 店 × 760 日の売上で学習した本物の 2 つのモデル (前のモデ
ルは 2026-07-07 まで, 新しいモデルは 2026-08-02 までの正解を使った) を, 推論の段階
で測った返事. 期間に関わらない項目は除いてある. 値は, 同じ表から別に数えたものと合う
ことを確かめてある
"""

import json
from pathlib import Path
from typing import Any, Optional

import pytest
from ml_quest.conclusion import REACHED, SIMPLE_NEAR
from ml_quest.verdict import MIN_METRIC_ROWS

from ml_studio.theme_period import (
    ADDED_COLUMNS,
    ALONE_PERIOD,
    COMPARED_PERIOD,
    EVEN_PERIOD,
    LEARNED_UNTIL,
    ONE_SEASON,
    OTHER_PERIOD,
    SEEN_PERIOD,
    UNCOMPARED_PERIOD,
    UNKNOWN_PERIOD,
    WAIT,
    WHOLE_YEAR,
    lead_text,
    period_notes,
    period_of,
    screen_reason,
    wait_text,
)
from ml_studio.theme_reports import (
    BEHIND_SIMPLE,
    RARE_ERRORS,
    careful_reply,
    measured_cautions,
    measured_evidence,
    report_view,
    table_rows,
)
from ml_studio.theme_results import measured_choices, rows_name
from ml_studio.theme_rivals import EDGE_KEY

# 本物の返事
FOUND = json.loads(
    Path(__file__).with_name("period_replies.json").read_text(encoding="utf-8")
)

# 期間の最初と最後と長さ
RANGE = ("2026-08-04", "2026-11-23", "16 週間")
LEAD = "2026-08-04 から 2026-11-23 までの 16 週間に出した予測（30 系列）で測りました。"

# 30 週間分がそろう日. 最後の予測の 2026-11-23 に, 足りない 14 週間と, その予測の
# 正解がそろうまでの 1 週間を足した日
READY = WAIT.format("2027-03-08", "30 週間")


def reply_of(
    kind: Optional[str] = "usable", side: str = "reached", **changed: Any
) -> dict[str, Any]:
    """
    本物の返事に, 簡単なやり方と比べた結果を足す関数

    Parameters
    ----------
    kind: Optional[str] = "usable"
        答え (usable は線に届いた, strict は幅が線をまたいだ, choose は差がはっき
        りしない). None なら答えを求めていない
    side: str = "reached"
        簡単なやり方と比べた結果
    **changed: Any
        上書きする項目

    Returns
    ----------
    reply: dict[str, Any]
        測る API の返事
    """
    edge = {"side": side, "reason": None, "replaced": False}
    answer = FOUND["answers"][kind] if kind else None
    reply = {**FOUND["reply"], "answer": answer, EDGE_KEY: edge, **changed}

    return reply


def first_of(kind: str = "usable") -> dict[str, Any]:
    """
    前のモデルが無い, 1 つ目の問いの返事を作る関数

    Parameters
    ----------
    kind: str = "usable"
        答え

    Returns
    ----------
    reply: dict[str, Any]
        測る API の返事
    """
    alone = {"measurement": None, "reason": None}

    return reply_of(kind, other=alone, gap=None, first=True)


def with_period(reply: dict[str, Any], **changed: Any) -> dict[str, Any]:
    """
    差を求めた期間を替えた返事を作る関数

    Parameters
    ----------
    reply: dict[str, Any]
        測る API の返事
    **changed: Any
        上書きする期間の項目

    Returns
    ----------
    replaced: dict[str, Any]
        期間を替えた返事
    """
    period = {**reply["gap"]["period"], **changed}

    return {**reply, "gap": {**reply["gap"], "period": period}}


def test_short_period() -> None:
    """
    簡単なやり方のために「条件付き」になった答えでも, 期間が短いことを, 推論の段階と
    同じ文で限界に残すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    limits = FOUND["answers"]["usable"]["limits"]
    simple = FOUND["reply"]["simple"]["measurement"]["metrics"][0]
    near = {
        **FOUND["answers"]["usable"],
        "level": "unclear",
        "reasons": [REACHED, SIMPLE_NEAR],
        "limits": [],
    }
    line = simple["value"] * 1.01
    found = careful_reply(reply_of(answer=near), line)["answer"]
    assert found["level"] == "unclear"
    assert limits and found["limits"] == limits

    # 足りていれば書かない
    enough = json.loads(json.dumps(reply_of(answer=near)))
    for entry in enough["measurement"]["metrics"]:
        entry["groups"] = MIN_METRIC_ROWS
    assert careful_reply(enough, line)["answer"]["limits"] == []


def test_report() -> None:
    """
    前のモデルと比べた値が, 同じ期間のものにそろい, 期間が文と限界に出ることを確か
    める関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    reply = reply_of("choose")
    report = report_view(reply, None)
    assert report["lead"] == (
        f"{LEAD}どちらのモデルも学習に使っていない期間です。"
    )
    assert report["headline"].startswith(
        "前のモデルより、MAE が 0.01 大きくなりました。ただし"
    )
    # 前のモデルを 1 つで測った値 (19 週間分の 15.69) ではなく, 同じ 16 週間の値
    rows = [(row["name"], row["value"]) for row in report["rows"]]
    assert rows == [
        ("新しいモデル", "15.8"),
        ("前のモデル", "15.8"),
        ("今のやり方", "23.5"),
        ("簡単なやり方（7 期前と同じ値を返すモデル）", "20.1"),
    ]
    assert report["rows"][1]["note"] is None
    assert "7 期ごとの繰り返しがある" in report["rows"][3]["note"]
    assert rows_name(reply) == COMPARED_PERIOD
    evidence = measured_evidence(reply, None, "p-1")
    assert evidence["name"] == COMPARED_PERIOD
    assert evidence["text"].startswith(report["lead"])

    limits = [
        ONE_SEASON.format(*RANGE),
        LEARNED_UNTIL.format("2026-07-07", "2026-08-02"),
        SEEN_PERIOD.format("新しいモデル"),
    ]
    assert measured_cautions(reply) == report["notes"] == limits


def test_first_report() -> None:
    """
    1 つ目の問いでは, 前のモデルの話をせずに, 測った期間と値を出すことを確かめる関
    数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    reply = first_of()
    report = report_view(reply, None)
    assert report["lead"] == f"{LEAD}モデルが学習に使っていない期間です。"
    assert report["headline"] == ("MAE は 15.8（15.2〜16.4）です。")
    assert [row["name"] for row in report["rows"]] == [
        "このモデル",
        "今のやり方",
        "簡単なやり方（7 期前と同じ値を返すモデル）",
    ]
    evidence = measured_evidence(reply, None, "p-1")
    assert rows_name(reply) == evidence["name"] == ALONE_PERIOD
    cautions = measured_cautions(reply)
    assert cautions[1:] == [
        READY,
        ONE_SEASON.format(*RANGE),
        SEEN_PERIOD.format("このモデル"),
        RARE_ERRORS,
    ]
    shown = json.dumps([report, evidence, cautions], ensure_ascii=False)
    assert "前のモデル" not in shown and "新しいモデル" not in shown


def test_wait() -> None:
    """
    期間が短くて言い切れないときに, いつ頃まで待てばよいかを, 言い切れない理由か限
    界のどちらか 1 か所に出すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 線に届いても, 短いので「条件付き」
    cautions = measured_cautions(reply_of())
    assert "言い切るには 30 週間分以上必要です。" in cautions[0]
    assert cautions[1] == READY

    # まだ分からなければ, 次にすることに続ける
    for kind in ("strict", "choose"):
        reply = reply_of(kind)
        undecided = measured_choices(reply).undecided
        assert undecided is not None
        assert (undecided["next"] or "").endswith(READY)
        assert "新しい日付のデータが増えてから" in (undecided["next"] or "")
        assert READY not in measured_cautions(reply)

    # 使えないと分かったときは, 待っても変わらない
    bad = {**FOUND["answers"]["usable"], "level": "bad", "limits": []}
    assert READY not in measured_cautions(reply_of(answer=bad))

    # 足りていれば, 待つように勧めない
    enough = with_period(reply_of("choose"), blocks=MIN_METRIC_ROWS)
    assert wait_text(enough) == ""
    assert wait_text(with_period(enough, blocks=MIN_METRIC_ROWS - 1)) != ""


@pytest.mark.parametrize(
    ("changed", "words"),
    [
        (
            {"series": {"columns": [], "count": 1}},
            LEAD.replace("（30 系列）", ""),
        ),
        # 1 日ごとのまとまりで, 週で割り切れない. 1 時間ごとの記録
        (
            {"blocks": 20, "days": 1, "end": "2026-08-23T23:00:00"},
            "2026-08-04 00:00 から 2026-08-23 23:00 までの 20 日間に出した"
            "予測（30 系列）で測りました。",
        ),
    ],
)
def test_lead(changed: dict[str, Any], words: str) -> None:
    """
    系列が 1 つのときと, 1 日より細かい記録のときの, 期間の書き方を確かめる関数

    Parameters
    ----------
    changed: dict[str, Any]
        期間の項目のうち, 替えるもの
    words: str
        出るはずの初めの文

    Returns
    ----------
    None
    """
    both = "どちらのモデルも学習に使っていない期間です。"
    assert lead_text(with_period(reply_of(), **changed)) == words + both


@pytest.mark.parametrize(
    ("other", "added", "blocks", "expected"),
    [
        # 同じ日まで学習していれば, 時期の違いは書かない
        (
            "2026-08-02T00:00:00",
            None,
            16,
            [ONE_SEASON.format(*RANGE), SEEN_PERIOD.format("新しいモデル")],
        ),
        # 1 年分あれば, 季節のことは書かない
        (
            "2026-07-07T00:00:00",
            ["a", "b", "c", "d"],
            53,
            [
                WHOLE_YEAR.format(*RANGE[:2], "53 週間"),
                LEARNED_UNTIL.format("2026-07-07", "2026-08-02"),
                SEEN_PERIOD.format("新しいモデル"),
                ADDED_COLUMNS.format("a、b、c など"),
            ],
        ),
    ],
)
def test_notes(
    other: str, added: Optional[list[str]], blocks: int, expected: list[str]
) -> None:
    """
    当てはまる注意だけが出ることを確かめる関数

    Parameters
    ----------
    other: str
        前のモデルが学習に使った最後の時刻
    added: Optional[list[str]]
        前の問題のデータに無い列
    blocks: int
        まとまりの数
    expected: list[str]
        出るはずの文

    Returns
    ----------
    None
    """
    reply = reply_of("choose", added=added)
    until = {**reply["gap"]["period"]["learned_until"], "other": other}
    found = with_period(reply, blocks=blocks, learned_until=until)
    assert period_notes(found) == expected


def test_shorter_period() -> None:
    """
    前のモデルのほうが後まで学習していたら, 表の 2 つのモデルの値を短いほうの期間に
    そろえ, ほかのやり方の値の期間が違うことを書くことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    reply = {**reply_of("choose"), **FOUND["back"]}
    rows = table_rows(reply)
    # 1 つで測った値は 19 週間分の 15.69 (幅あり)
    assert [(row["value"], row["width"]) for row in rows[:2]] == [
        ("15.8", None),
        ("15.8", None),
    ]
    note = OTHER_PERIOD.format("2026-07-14", "2026-11-23", "19 週間")
    assert rows[3]["note"].endswith(note)
    assert LEARNED_UNTIL.format("2026-08-02", "2026-07-07") in period_notes(
        reply
    )


def test_previous_unmeasured() -> None:
    """
    前のモデルを測れなければ, 新しいモデルの期間だけを書き, 比べていないことを限界
    に残すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    reason = "学習に使った行が見つかりません。行を戻してください。"
    alone = {"measurement": None, "reason": reason}
    reply = reply_of(other=alone, gap=None, gap_reason=reason)
    assert lead_text(reply) == (
        f"新しいモデルは、{LEAD}学習に使っていない期間です。"
    )
    assert rows_name(reply) == ALONE_PERIOD
    cautions = measured_cautions(reply)
    assert cautions[0] == UNCOMPARED_PERIOD.format(
        "学習に使った行が見つかりません。"
    )
    assert not [item for item in cautions if "前のモデルが 20" in item]


@pytest.mark.parametrize(
    ("side", "words"),
    [
        ("reached", None),
        ("unsure", EVEN_PERIOD),
        ("missed", BEHIND_SIMPLE),
        (None, UNKNOWN_PERIOD),
    ],
)
def test_careful(side: Any, words: Optional[str]) -> None:
    """
    簡単なやり方よりはっきり良いと言えなければ, 線に届いて期間が足りていても「条件
    付き」になることを確かめる関数

    Parameters
    ----------
    side: Any
        簡単なやり方と比べた結果
    words: Optional[str]
        答えの理由に出るはずの文 (下げなければ None)

    Returns
    ----------
    None
    """
    good = {**FOUND["answers"]["usable"], "level": "good", "limits": []}
    answer = careful_reply(reply_of(answer=good, side=side), 18.0)["answer"]
    if words is None:
        assert (answer["level"], answer["reasons"]) == (
            "good",
            good["reasons"],
        )
        return
    assert answer["level"] == "unclear" and len(answer["reasons"]) == 2
    assert answer["reasons"][1].startswith(words.split("{}")[0])


def test_fixed() -> None:
    """
    固定のデータで測った返事では, 期間の文を出さず, 推論の段階の理由だけを画面の言
    い方にすることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    reply = {
        "measurement": {"subject": {"kind": "bundle"}},
        "gap": {"value": 0.1, "period": None},
    }
    assert period_of(reply) is None and period_notes(reply) == []
    assert wait_text(reply) == "" and screen_reason(None) is None
    assert screen_reason("2 行が、渡されたデータに見つかりません。") == (
        "2 行が、この問題のデータに見つかりません。"
    )
