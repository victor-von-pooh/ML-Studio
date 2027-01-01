from typing import Any, Optional

import pytest
from ml_quest.conclusion import (
    BEATS_CURRENT,
    NOT_CHECKED,
    REACHED,
    SIMPLE_ABSENT,
    SIMPLE_BEATS_CURRENT,
    SIMPLE_NEAR,
    SIMPLE_NEAR_CURRENT,
    SIMPLE_REACHED,
    SIMPLE_UNCHECKED,
    SIMPLE_UNSURE,
)

from ml_studio.theme_reports import (
    BEHIND_SIMPLE,
    CHANCE_SIMPLE,
    EVEN_SIMPLE,
    KEEP_NUMBERS,
    LEARN_WITHOUT,
    LEARNED_ROWS,
    LEFT_EASIER,
    LEFT_UNKNOWN,
    NEW_ROWS,
    NO_GAP,
    PREVIOUS_LEARNED,
    RARE_ERRORS,
    SHARED_DOUBT,
    SIMPLE_LATER,
    SIMPLE_NEXT,
    STRICT_LINE,
    STRICTER_LINE,
    UNCHECKED_ANSWER,
    UNCHECKED_CHOICE,
    UNCOMPARED,
    UNKNOWN_CURRENT,
    UNKNOWN_SIMPLE,
    careful_reply,
    gap_text,
    is_improved,
    is_worsened,
    measured_cautions,
    measured_evidence,
    measured_notes,
    report_view,
    table_rows,
    untested_dropped,
)
from ml_studio.theme_rivals import EDGE_KEY
from ml_studio.theme_widths import PLAIN_KEY

# 測る項目
ACCURACY = {"name": "accuracy", "form": "rate", "better": "higher"}
RECALL = {"name": "recall", "form": "rate", "better": "higher"}
LOSS = {"name": "loss", "form": "ratio", "better": "lower"}
MAE = {"name": "mae", "form": "ratio", "better": "lower"}
ERROR_RATE = {"name": "error_rate", "form": "rate", "better": "lower"}
RMSE = {"name": "rmse", "form": "root", "better": "lower"}
GAIN = {"name": "gain", "form": "ratio", "better": "higher"}


def gap_of(
    value: Optional[float],
    low: Optional[float],
    high: Optional[float],
    new: float = 0.84,
    old: float = 0.76,
    reason: Optional[str] = None,
) -> dict[str, Any]:
    """
    前のモデルとの差を作る関数

    Parameters
    ----------
    value: Optional[float]
        差
    low: Optional[float]
        差の幅の下の端
    high: Optional[float]
        差の幅の上の端
    new: float = 0.84
        新しいモデルの値
    old: float = 0.76
        前のモデルの値
    reason: Optional[str] = None
        差か幅が無い理由

    Returns
    ----------
    gap: dict[str, Any]
        測る API の gap の形
    """
    gap: dict[str, Any] = {
        "value": value,
        "low": low,
        "high": high,
        "count": 360,
        "groups": 360,
        "reason": reason,
        "measurement": new,
        "other": old,
        "notes": [],
    }

    return gap


def measurement_of(
    value: Optional[float], low: float, high: float, **extra: Any
) -> dict[str, Any]:
    """
    測った結果を作る関数

    Parameters
    ----------
    value: Optional[float]
        accuracy の値
    low: float
        幅の下の端
    high: float
        幅の上の端
    **extra: Any
        上書きする項目 (left_out は, 0 でないものだけ)

    Returns
    ----------
    measurement: dict[str, Any]
        測る API の measurement の形
    """
    left = {"failed": 0, "unlabeled": 0, "learned": 0}
    left_out = {**left, **extra.pop("left_out", {})}
    width = {"low": low, "high": high, "count": 360, "groups": 360}
    metric = {**ACCURACY, "guard": False, "line": None, "reason": None}
    measurement = {
        "id": "m-1",
        "metrics": [{**metric, "value": value, **width}],
        "unit": "行",
        "left_out": left_out,
        "learned_checked": True,
        "unknown_labels": 0,
        "subject": {"kind": "bundle", "name": "モデル"},
        "measured_at": "2026-11-03T10:00:00+09:00",
        "notes": [],
        **extra,
    }

    return measurement


def reply_of(**extra: Any) -> dict[str, Any]:
    """
    測る API の返事を作る関数

    Parameters
    ----------
    **extra: Any
        上書きする項目

    Returns
    ----------
    reply: dict[str, Any]
        測る API の返事の形
    """
    reply = {
        "measurement": measurement_of(0.84, 0.8, 0.88),
        "current": {"measurement": None, "reason": "今のやり方が無い。"},
        "simple": {"measurement": None, "reason": None, "candidates": []},
        "other": {
            "measurement": measurement_of(0.76, 0.72, 0.8),
            "reason": None,
        },
        "gap": gap_of(0.08, 0.05, 0.12),
        "gap_reason": None,
        "answer": None,
        "answer_reason": None,
        **extra,
    }

    return reply


@pytest.mark.parametrize(
    ("metric", "gap", "sentence"),
    [
        (
            ACCURACY,
            gap_of(0.0833, 0.0543, 0.1155),
            "前のモデルより、100 件あたり 8 件多く当たります（差の幅は "
            "5〜12 件）。",
        ),
        (
            ACCURACY,
            gap_of(-0.0833, -0.1155, -0.0543),
            "前のモデルより、当たる件が 100 件あたり 8 件少なくなりました"
            "（差の幅は 5〜12 件）。",
        ),
        # 小さい差は, 0 に見えない桁まで出す
        (
            ACCURACY,
            gap_of(0.004, 0.001, 0.007),
            "前のモデルより、100 件あたり 0.4 件多く当たります（差の幅は "
            "0.1〜0.7 件）。",
        ),
        (
            ACCURACY,
            gap_of(0.04, -0.03, 0.11),
            "前のモデルより、当たった件が 100 件あたり 4 件多くなりました。"
            "ただし差の幅は「3 件少ない」から「11 件多い」までなので、良く"
            "なったとはまだ言えません。",
        ),
        (
            ACCURACY,
            gap_of(-0.02, -0.07, 0.0),
            "前のモデルより、当たった件が 100 件あたり 2 件少なくなりました。"
            "ただし差の幅は「7 件少ない」から「差が無い」までなので、悪く"
            "なったとはまだ言えません。",
        ),
        (
            ACCURACY,
            gap_of(0.0, -0.03, 0.03),
            "前のモデルと、当たった件の数が同じでした。差の幅は「3 件少ない」"
            "から「3 件多い」までです。",
        ),
        (
            ACCURACY,
            gap_of(0.0, 0.0, 0.0),
            "前のモデルと、当たった件の数が同じでした。",
        ),
        (
            ACCURACY,
            gap_of(0.1, None, None, reason="1 件だけです。"),
            "前のモデルより、当たった件が 100 件あたり 10 件多くなりました。"
            "1 件だけです。",
        ),
        (
            ACCURACY,
            gap_of(None, None, None, reason="測れた件がありません。"),
            "前のモデルとは比べられませんでした。測れた件がありません。",
        ),
        # loss のような数は言い換えない. 小さいほど良い項目は, 幅も悪い方から
        (
            LOSS,
            gap_of(-0.19, -0.22, -0.15, 0.31, 0.5),
            "前のモデルより、loss が 0.190 小さくなり、良くなりました（差の幅"
            "は 0.150〜0.220）。",
        ),
        (
            LOSS,
            gap_of(0.02, 0.01, 0.03, 0.52, 0.5),
            "前のモデルより、loss が 0.020 大きくなり、悪くなりました（差の幅"
            "は 0.010〜0.030）。",
        ),
        (
            LOSS,
            gap_of(-0.03, -0.08, 0.02, 0.47, 0.5),
            "前のモデルより、loss が 0.030 小さくなりました。ただし差の幅は"
            "「0.020 大きい」から「0.080 小さい」までなので、良くなったとは"
            "まだ言えません。",
        ),
        (
            RECALL,
            gap_of(0.05, 0.01, 0.09, 0.7, 0.65),
            "前のモデルより、recall が 0.050 高くなり、良くなりました（差の幅"
            "は 0.010〜0.090）。",
        ),
        (
            MAE,
            gap_of(-1234.0, -2000.4, -800.2, 10200.0, 11434.0),
            "前のモデルより、MAE が 1,234 小さくなり、良くなりました（差の幅"
            "は 800〜2,000）。",
        ),
    ],
)
def test_gap_text(
    metric: dict[str, Any], gap: dict[str, Any], sentence: str
) -> None:
    """
    差と幅が, 良くなったかの分かる文になることを確かめる関数

    Parameters
    ----------
    metric: dict[str, Any]
        測る項目
    gap: dict[str, Any]
        前のモデルとの差
    sentence: str
        出るはずの文

    Returns
    ----------
    None
    """
    assert gap_text(gap, metric) == sentence


def test_paired_rows() -> None:
    """
    比べた件が違うときは, 前のモデルを測れた全ての件の値を並べず, 同じ件での
    双方の値を出すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    learned = measurement_of(0.9, 0.86, 0.94, left_out={"learned": 60})
    reply = reply_of(
        other={"measurement": learned, "reason": None},
        gap=gap_of(0.08, 0.05, 0.12, 0.82, 0.74),
    )
    previous = table_rows(reply)[1]
    assert (previous["value"], previous["width"]) == ("0.740", None)
    assert "同じ行での新しいモデルの値は 0.820 です。" in previous["note"]
    assert measured_notes(reply) == [
        "前のモデルが学習に使った 60 行は、前のモデルとの比較に入れていません。"
    ]

    # 同じ件なら, 幅も並べる
    same = table_rows(reply_of())[1]
    assert (same["value"], same["width"]) == ("0.760", "0.720〜0.800")
    assert same["note"] is None


@pytest.mark.parametrize(
    ("new", "old", "total", "lead"),
    [
        (
            {},
            {},
            360,
            "どのモデルも学習に使っていない、評価用の同じ 360 行で測りました。",
        ),
        (
            {"learned_checked": False},
            {},
            360,
            "評価用に取り分けた、同じ 360 行で測りました。",
        ),
        (
            {},
            {"learned_checked": False},
            360,
            "評価用に取り分けた、同じ 360 行で測りました。",
        ),
        (
            {"left_out": {"learned": 288, "failed": 2}},
            {},
            1360,
            "評価用に取り分けた 1,360 行のうち、新しいモデルが学習に使った "
            "288 行を除いた 1,070 行で測りました。",
        ),
        (
            {"unit": "件"},
            {},
            360,
            "評価用に取り分けた、同じ行で測りました。",
        ),
    ],
)
def test_lead(
    new: dict[str, Any], old: dict[str, Any], total: int, lead: str
) -> None:
    """
    測った行の数と, 学習に使ったので外した行の数が分かることを確かめる関数

    Parameters
    ----------
    new: dict[str, Any]
        新しいモデルの, 上書きする項目
    old: dict[str, Any]
        前のモデルの, 上書きする項目
    total: int
        取り分けた評価に使う行の数
    lead: str
        出るはずの文

    Returns
    ----------
    None
    """
    reply = reply_of(
        measurement=measurement_of(0.84, 0.8, 0.88, **new),
        other={
            "measurement": measurement_of(0.76, 0.72, 0.8, **old),
            "reason": None,
        },
    )
    assert report_view(reply, total)["lead"] == lead


def test_rivals() -> None:
    """
    今のやり方と簡単なやり方の行に, 相手の名前と知らせが出ることを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    subject = {"kind": "simple", "name": "常に「no」を返すモデル"}
    notes = ["3 行は比べていません。"]
    reply = reply_of(
        simple={
            "measurement": measurement_of(
                0.66, 0.62, 0.7, subject=subject, notes=notes
            ),
            "reason": None,
        }
    )
    current, simple = table_rows(reply)[2:]
    assert (current["value"], current["note"]) == (None, "今のやり方が無い。")
    assert simple["name"] == "簡単なやり方（常に「no」を返すモデル）"
    assert simple["note"] == notes[0]


@pytest.mark.parametrize(
    ("low", "high", "words"),
    [
        (0.65, 0.77, "を守れています。新しいモデルの値は 0.710（0.650〜"),
        (0.4, 0.55, "を守れていません。"),
        (0.55, 0.65, "を守れているかは、まだはっきりしません。"),
    ],
)
def test_guards(low: float, high: float, words: str) -> None:
    """
    しきい値を守れているかの文を確かめる関数

    Parameters
    ----------
    low: float
        幅の下の端
    high: float
        幅の上の端
    words: str
        文に入るはずの言葉

    Returns
    ----------
    None
    """
    measurement = measurement_of(0.84, 0.8, 0.88)
    guard = {**RECALL, "guard": True, "line": 0.6, "reason": None}
    width = {"value": 0.71, "low": low, "high": high}
    measurement["metrics"].append({**guard, **width})
    (text,) = report_view(reply_of(measurement=measurement), 360)["guards"]
    assert text.startswith("しきい値（recall 0.6 以上）") and words in text

    # 値を求められないしきい値は, 理由を出す
    lost = {"value": None, "low": None, "high": None, "reason": "当たり無し。"}
    measurement["metrics"][1].update(lost)
    (text,) = report_view(reply_of(measurement=measurement), 360)["guards"]
    assert (
        text == "しきい値（recall 0.6 以上）を確かめられません。当たり無し。"
    )


@pytest.mark.parametrize(
    ("low", "high", "improved"),
    [(0.65, 0.77, True), (0.55, 0.65, True), (0.4, 0.55, False)],
)
def test_broken_guard_is_not_improved(
    low: float, high: float, improved: bool
) -> None:
    """
    前のモデルよりはっきり良くても, しきい値を割った新しいモデルは, 次の問いに引き継ぐ
    ほうに選ばないことを確かめる関数

    Parameters
    ----------
    low: float
        しきい値の指標の, 幅の下の端
    high: float
        幅の上の端
    improved: bool
        求める値

    Returns
    ----------
    None
    """
    measurement = measurement_of(0.84, 0.8, 0.88)
    guard = {**RECALL, "guard": True, "line": 0.6, "reason": None}
    width = {"value": 0.6, "low": low, "high": high}
    measurement["metrics"].append({**guard, **width})
    reply = reply_of(measurement=measurement)
    assert is_improved(reply, "usable") is improved
    assert is_improved(reply, "describe") is improved


@pytest.mark.parametrize(
    ("changed", "worsened"),
    [
        ({"gap": gap_of(0.08, 0.05, 0.12)}, False),
        ({"gap": gap_of(-0.02, -0.05, 0.01)}, False),
        ({"gap": gap_of(-0.08, -0.12, -0.05)}, True),
        # 前のモデルが学習に使った行を見分けられなければ, 差は前のモデルに有利に出る
        (
            {"gap": gap_of(-0.08, -0.12, -0.05), "previous_untraced": True},
            False,
        ),
        # 前のモデルを測れていない
        ({"gap": None, "gap_reason": "列が合いません。"}, False),
        # 項目は良くなったが, 得が減った
        ({"gain": {"value": -48.0}}, True),
        ({"gain": {"value": 48.0}}, False),
    ],
)
def test_worsened(changed: dict[str, Any], worsened: bool) -> None:
    """
    前のモデルよりはっきり悪いか, 得が減ったときだけ, 悪くなったとすることを確かめ
    る関数

    Parameters
    ----------
    changed: dict[str, Any]
        返事の上書きする項目
    worsened: bool
        求める値

    Returns
    ----------
    None
    """
    assert is_worsened(reply_of(**changed)) is worsened


def test_cautions() -> None:
    """
    測った結果の注意が限界の下書きになり, 同じ行で比べた今のやり方を, 比べて
    いないと書かないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    untested = "比べる相手「問い合わせ順」とは比べていません。"
    drafts = [untested, "件数が少ない。"]
    unsure = measurement_of(
        0.84, 0.8, 0.88, learned_checked=False, notes=["知らせ。"]
    )
    gap = {**gap_of(0.08, 0.05, 0.12), "notes": ["差の知らせ。"]}
    reply = reply_of(measurement=unsure, gap=gap)
    first, *cautions = measured_cautions(reply)
    assert first.startswith("学習に使った件が混ざっていないかを確かめられ")
    assert cautions == ["知らせ。", "差の知らせ。"]
    assert untested_dropped(reply, drafts) == drafts

    current = {"measurement": measurement_of(0.7, 0.66, 0.74), "reason": None}
    answer = {"limits": ["答えの限界。", "件数が少ない。"]}
    compared = {**reply, "current": current, "answer": answer}
    assert measured_cautions(compared) == [
        "答えの限界。",
        "件数が少ない。",
        "知らせ。",
        "差の知らせ。",
    ]
    assert untested_dropped(compared, drafts) == ["件数が少ない。"]

    # 前のモデルと比べられなければ, 理由の初めの文と一緒に残す
    lost = {"gap": None, "gap_reason": "ファイルが無い。作り直してください。"}
    first, *rest = measured_cautions({**compared, **lost})
    assert first == UNCOMPARED.format("ファイルが無い。")
    assert rest == ["答えの限界。", "件数が少ない。", "知らせ。"]
    # 差を求められなかったときも同じ
    blank = gap_of(None, None, None, reason="同じ件が無い。詳しい訳。")
    unknown = {**compared, "gap": blank}
    assert measured_cautions(unknown)[0] == UNCOMPARED.format("同じ件が無い。")
    report = report_view(unknown, 360)
    assert report["headline"] == NO_GAP.format("同じ件が無い。")
    assert (report["detail"], report["compared"]) == ("詳しい訳。", False)


def test_previous_learned() -> None:
    """
    前のモデルが評価用の行の一部を学習に使っていたら, どのモデルも使って
    いないとは書かないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    past = measurement_of(0.76, 0.72, 0.8, left_out={"learned": 10})
    reply = reply_of(other={"measurement": past, "reason": None})
    note = PREVIOUS_LEARNED.format("10")
    report = report_view(reply, 360)
    assert report["lead"] == NEW_ROWS.format("360")
    assert report["notes"][-1] == note
    evidence = measured_evidence(reply, 360, "p-1")["text"]
    assert evidence.startswith(NEW_ROWS.format("360") + note)

    # 新しいモデルも使っていれば, 除いた数を書く
    both = measurement_of(0.84, 0.8, 0.88, left_out={"learned": 5})
    report = report_view({**reply, "measurement": both}, 360)
    assert report["lead"] == LEARNED_ROWS.format("360", "5", "355")
    assert report["notes"][-1] == note

    # 行で数えていなければ, 行の数は書かない
    past["unit"] = "件"
    assert note not in report_view(reply, 360)["notes"]


def test_spaces() -> None:
    """
    幅の閉じ括弧の後ろに要らない空白を入れず, 数だけなら 1 字空けることを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    measurement = measurement_of(0.84, 0.8, 0.88)
    guard = {**RECALL, "guard": True, "line": 0.6, "reason": None}
    width = {"value": 0.71, "low": 0.65, "high": 0.77}
    measurement["metrics"].append({**guard, **width})
    reply = reply_of(measurement=measurement)
    text = measured_evidence(reply, 360, "p-1")["text"]
    assert "（0.650〜0.770）です。" in text
    assert "（0.720〜0.800）です。" in text
    assert "） " not in text
    for entry in (measurement, reply["other"]["measurement"]):
        for metric in entry["metrics"]:
            metric.update({"low": None, "high": None})
    text = measured_evidence(reply, 360, "p-1")["text"]
    assert "値は 0.710 です。" in text and "が 0.760 です。" in text


def test_careful_reply() -> None:
    """
    学習に使った行を確かめられないときと, 簡単なやり方よりはっきり良いと言えない
    ときだけ, 「使ってよい」を「条件付き」に替え, 理由と限界を書き足すことを確か
    める関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    usable: dict[str, Any] = {"kind": "usable", "limits": []}
    good = {
        **usable,
        "level": "good",
        "label": "使ってよい",
        "reasons": [REACHED],
    }
    # 推論の段階が, 簡単なやり方を測れなかったとき
    alone = {
        **usable,
        "level": "unclear",
        "label": "条件付き",
        "reasons": [REACHED, SIMPLE_UNCHECKED],
    }
    bad = {**good, "level": "bad", "label": "使えない", "reasons": ["訳。"]}
    # しきい値を守れているかがはっきりしないとき
    unsure = {**alone, "level": "unknown", "label": "まだ分からない"}

    def careful(*reasons: str) -> dict[str, Any]:
        return {**alone, "reasons": [REACHED, *reasons]}

    even = EVEN_SIMPLE.format("平均")
    for name, checked, side, answer, expected in (
        ("mae", False, "reached", good, careful(UNCHECKED_ANSWER)),
        ("mae", True, "reached", good, good),
        # 両方に当てはまれば, 理由も両方出す
        (
            "mae",
            False,
            "unsure",
            good,
            careful(
                UNCHECKED_ANSWER, f"また、{even.removeprefix('ただし、')}"
            ),
        ),
        ("mae", True, "unsure", good, careful(even)),
        ("mae", True, "missed", good, careful(BEHIND_SIMPLE.format("平均"))),
        ("mae", True, None, good, careful(UNKNOWN_SIMPLE.format("訳。"))),
        (
            "loss",
            True,
            None,
            good,
            careful(CHANCE_SIMPLE.format("loss", "accuracy")),
        ),
        ("mae", True, "reached", alone, good),
        ("mae", False, "reached", alone, careful(UNCHECKED_ANSWER)),
        ("mae", True, None, alone, careful(UNKNOWN_SIMPLE.format("訳。"))),
        ("mae", True, "reached", unsure, {**unsure, "reasons": [REACHED]}),
        (
            "mae",
            True,
            None,
            unsure,
            {**unsure, "reasons": [REACHED, UNKNOWN_SIMPLE.format("訳。")]},
        ),
        ("mae", True, "unsure", careful("別の訳。"), careful("別の訳。")),
        ("mae", False, None, bad, bad),
        ("mae", False, None, None, None),
    ):
        metric = {
            **{"name": name, "form": "ratio", "better": "lower"},
            **{"low": 8.0, "high": 9.0, "count": 60, "groups": 60},
        }
        reply = {
            "measurement": {
                "learned_checked": checked,
                "metrics": [metric],
                "unit": "行",
            },
            "simple": {
                "measurement": {
                    "subject": {"name": "平均"},
                    "metrics": [{**metric, "value": 8.5}],
                }
            },
            # 推論の段階が測れなかったのに比べられたのは, 相手を替えたとき
            EDGE_KEY: {
                "side": side,
                "reason": "訳。",
                "replaced": answer in (alone, unsure) and side is not None,
            },
            "answer": answer,
        }
        if expected is not None and not checked:
            expected = {**expected, "limits": [NOT_CHECKED]}
        assert careful_reply(reply, 5.0)["answer"] == expected


@pytest.mark.parametrize(
    ("metrics", "answer", "told"),
    [
        ([MAE], {"level": "good"}, True),
        ([RMSE], {"level": "unclear"}, True),
        ([LOSS], {"level": "good"}, True),
        # 1 件の重みに上限がある割合と, 誤差でない項目
        ([ACCURACY], {"level": "good"}, False),
        ([ERROR_RATE], {"level": "good"}, False),
        ([GAIN], {"level": "good"}, False),
        # 使えると答えていないときと, 選ぶ問い
        ([MAE], {"level": "bad"}, False),
        ([MAE], {"level": "unknown"}, False),
        ([MAE], {"answer": "first"}, False),
        ([MAE], None, False),
        # 答えを決めた項目のほかは, しきい値の項目だけを見る
        ([ACCURACY, MAE], {"level": "good"}, False),
        ([ACCURACY, {**MAE, "guard": True}], {"level": "good"}, True),
        ([ACCURACY, {**RECALL, "guard": True}], {"level": "good"}, False),
    ],
)
def test_rare_errors(
    metrics: list[dict[str, Any]],
    answer: Optional[dict[str, Any]],
    told: bool,
) -> None:
    """
    誤差の大きさで「使ってよい」か「条件付き」と答えるときだけ, 大きな外れを見落とし
    ているおそれを, 表の注意と答えの限界に書くことを確かめる関数

    Parameters
    ----------
    metrics: list[dict[str, Any]]
        測った項目
    answer: Optional[dict[str, Any]]
        答え. limits のほか
    told: bool
        書くか

    Returns
    ----------
    None
    """
    entries = [{"guard": False, **metric} for metric in metrics]
    reply = reply_of(
        measurement=measurement_of(0.84, 0.8, 0.88, metrics=entries),
        answer=None if answer is None else {**answer, "limits": []},
    )
    notes = [RARE_ERRORS] if told else []
    assert measured_notes(reply) == notes
    assert measured_cautions({**reply, "first": True}) == notes


def test_restored_answer() -> None:
    """
    比べる相手を替えて「使ってよい」に戻すときも, 推論の段階が「使ってよい」のと
    きに見る確かめ (外した行と, しきい値の件の数) を通すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    alone: dict[str, Any] = {
        "kind": "usable",
        "level": "unclear",
        "label": "条件付き",
        "reasons": [REACHED, SIMPLE_UNCHECKED],
        "missing": [],
        "limits": [SIMPLE_ABSENT, "別。"],
    }
    counts = {"form": "rate", "count": 20, "groups": 20, "reason": None}
    main = {**RECALL, **counts, "low": 0.6, "high": 0.8}
    rival = {**main, "value": 0.2, "low": 0.1, "high": 0.3}
    guard = {**main, "name": "precision", "guard": True, "line": 0.5}
    reply: dict[str, Any] = {
        "measurement": {
            "learned_checked": True,
            "metrics": [main, guard],
            "unit": "行",
        },
        "simple": {"measurement": {"metrics": [rival]}},
        EDGE_KEY: {"side": "reached", "reason": None, "replaced": True},
        "answer": alone,
    }
    # 比べられたときは, 比べていないという限界を消す. 替えた相手が線に届くかがは
    # っきりしなければ, 限界に残す
    for line, limits in ((0.25, ["別。", SIMPLE_UNSURE]), (0.5, ["別。"])):
        found = careful_reply(reply, line)["answer"]
        assert found["level"] == "good" and found["reasons"] == [REACHED]
        assert found["limits"] == limits

    # 替えた相手の値が線に届いていれば, 幅が線をまたいでいても条件付きまで. 幅で変わ
    # るのは文だけ
    for line, words in (
        (0.2, SIMPLE_NEAR),
        (0.15, SIMPLE_NEAR),
        (0.05, SIMPLE_REACHED),
    ):
        found = careful_reply(reply, line)["answer"]
        assert found["level"] == "unclear" and found["label"] == "条件付き"
        assert found["reasons"] == [REACHED, words + SIMPLE_NEXT[words]]
        assert found["limits"] == ["別。"]

    # 並べたモデルの数に合わせて広げた幅があっても, やり方は選んでいないので, 広げる
    # 前の幅で見る
    wide = {**rival, "low": 0.0, "high": 0.4, PLAIN_KEY: [0.1, 0.3]}
    simple: dict[str, Any] = {"measurement": {"metrics": [wide]}}
    found = careful_reply({**reply, "simple": simple}, 0.05)["answer"]
    assert SIMPLE_REACHED in found["reasons"][-1]

    # 元の相手のための文は, どれも残さない
    for words in (
        SIMPLE_REACHED,
        SIMPLE_NEAR,
        SIMPLE_BEATS_CURRENT,
        SIMPLE_NEAR_CURRENT,
    ):
        before = {**alone, "reasons": [REACHED, words]}
        found = careful_reply({**reply, "answer": before}, 0.5)["answer"]
        assert found["level"] == "good" and found["reasons"] == [REACHED]

    # 相手を替えなかったときは, 次にすることを足す. 届くかもしれないとだけ言われて, 差
    # もはっきりしなければ, 差の理由に替える
    subject = {"kind": "simple", "name": "常に「no」を返すモデル"}
    simple = {"measurement": {"metrics": [rival], "subject": subject}}
    even = EVEN_SIMPLE.format(subject["name"])
    behind = BEHIND_SIMPLE.format(subject["name"])
    for own, words, then, unsure in (
        (0.15, SIMPLE_NEAR, STRICTER_LINE, even),
        (0.05, SIMPLE_REACHED, STRICTER_LINE, None),
        (None, SIMPLE_NEAR_CURRENT, STRICT_LINE, even),
        (None, SIMPLE_BEATS_CURRENT, STRICT_LINE, None),
    ):
        before, same = REACHED if own else BEATS_CURRENT, words + then
        for side, told in (
            ("reached", same),
            ("unsure", unsure or same),
            # 簡単なやり方のほうが良ければ, 線を直すようには言わない
            ("missed", behind),
        ):
            edge = {"side": side, "reason": None, "replaced": False}
            answer = {**alone, "reasons": [before, words]}
            seen = {"simple": simple, EDGE_KEY: edge, "answer": answer}
            found = careful_reply({**reply, **seen}, own)["answer"]
            assert found["level"] == "unclear"
            assert found["reasons"] == [before, told]
            # ほかの理由と重なっても, 消えない
            both = {**reply, **seen, "shared_groups": True}
            found = careful_reply(both, own)["answer"]
            more = told.replace("ただし", "また", 1)
            assert found["reasons"] == [before, SHARED_DOUBT, more]

    # 割合でない項目を数えた件が少なければ, 条件付きまで. 線が無ければ, 今のやり方を
    # 測れた件を数える
    enough = {**main, "form": "mean", "count": 60, "groups": 60}
    short = {**enough, "count": 20, "groups": 20}
    for own, first, second, current, few in (
        (0.5, enough, {**guard, **short, "line": 0.5}, None, True),
        (0.5, short, guard, enough, True),
        (0.5, enough, guard, short, False),
        (None, enough, guard, short, True),
        (None, short, guard, enough, False),
    ):
        told = [BEATS_CURRENT, SIMPLE_NEAR_CURRENT]
        if own is not None:
            told = [REACHED, SIMPLE_UNCHECKED]
        seen = {
            "measurement": {
                **reply["measurement"],
                "metrics": [first, second],
            },
            "current": {
                "measurement": {"metrics": [current]} if current else None
            },
            "answer": {**alone, "reasons": told},
        }
        found = careful_reply({**reply, **seen}, own)["answer"]
        assert found["level"] == ("unclear" if few else "good")
        assert found["reasons"] == told[:1]
        assert few == any("20 行と少ない" in item for item in found["limits"])

    # 同じまとまりの画像が学習にもあれば, 線にも簡単なやり方にもはっきり勝っていても,
    # 条件付きまで
    found = careful_reply({**reply, "shared_groups": True}, 0.5)["answer"]
    assert found["level"] == "unclear" and found["label"] == "条件付き"
    assert found["reasons"] == [REACHED, SHARED_DOUBT]

    # 残った行で良くなった分だけ, 線としきい値を厳しくして見直す
    def moved(first: float, second: float) -> list[dict[str, float]]:
        return [{"eased": first}, {"eased": second}]

    for metrics, words in (
        (moved(0.05, 0.05), None),
        (moved(-0.2, -0.2), None),
        (moved(0.15, 0.0), LEFT_EASIER),
        (moved(0.0, 0.15), LEFT_EASIER),
        (None, LEFT_UNKNOWN),
    ):
        effect = {"count": 1200, "metrics": metrics, "gap": None}
        left = careful_reply({**reply, "left_out_effect": effect}, 0.5)
        told = left["answer"]["reasons"]
        if words is None:
            assert told == [REACHED]
        else:
            assert told == [
                REACHED,
                words.format("1,200", "行", LEARN_WITHOUT),
            ]

    # 簡単なやり方でも届くかもしれないときも, 外した行の理由を消さない. 線が無ければ,
    # 今のやり方との差が残った行で良くなったかを見る
    near, near_current = [
        "また" + words.removeprefix("ただし") + SIMPLE_NEXT[words]
        for words in (SIMPLE_NEAR, SIMPLE_NEAR_CURRENT)
    ]
    for own, metrics, gap, words in (
        (0.15, moved(0.5, 0.0), None, LEFT_EASIER),
        (0.15, moved(0.0, 0.0), None, None),
        (None, moved(0.5, 0.0), {"eased": 0.0}, None),
        (None, moved(0.0, 0.0), {"eased": 0.1}, LEFT_EASIER),
        (None, moved(0.0, 0.15), {"eased": 0.0}, LEFT_EASIER),
        (None, moved(0.0, 0.0), None, LEFT_UNKNOWN),
    ):
        first, last = BEATS_CURRENT, SIMPLE_NEAR_CURRENT
        if own is not None:
            first, last = REACHED, SIMPLE_NEAR
        seen = {
            "simple": {"measurement": {"metrics": [rival]}},
            EDGE_KEY: {"side": "reached", "reason": None, "replaced": False},
            "left_out_effect": {"count": 5, "metrics": metrics, "gap": gap},
            "answer": {**alone, "reasons": [first, last]},
        }
        found = careful_reply({**reply, **seen}, own)["answer"]
        assert found["level"] == "unclear"
        if words is None:
            assert found["reasons"] == [first, last + SIMPLE_NEXT[last]]
        else:
            assert found["reasons"] == [
                first,
                words.format("5", "行", LEARN_WITHOUT),
                near if own is not None else near_current,
            ]
        # しきい値を守れているかがはっきりしなければ, その理由だけを出す
        unknown = {**alone, "level": "unknown", "reasons": [first, last]}
        found = careful_reply({**reply, **seen, "answer": unknown}, own)
        assert found["answer"]["reasons"] == [first, last + SIMPLE_NEXT[last]]


def test_replaced_against_current() -> None:
    """
    線が無いとき, 替えた相手と今のやり方の差で決め, 差を求められなければ言い切ら
    ないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    counts = {"form": "rate", "count": 60, "groups": 60, "reason": None}
    main = {**RECALL, **counts, "low": 0.6, "high": 0.8}
    rival = {**main, "value": 0.2, "low": 0.1, "high": 0.3}
    subject = {"kind": "simple", "name": "平均"}
    good = {
        "kind": "usable",
        "level": "good",
        "label": "使ってよい",
        "reasons": [BEATS_CURRENT],
        "missing": [],
        "limits": [],
    }

    def answer_of(
        gap: dict[str, Any],
        side: str = "reached",
        reason: str = BEATS_CURRENT,
        line: Optional[float] = None,
    ) -> Any:
        """今のやり方との差を渡して, 決め直した答えを返す関数"""
        reply: dict[str, Any] = {
            "measurement": {
                "learned_checked": True,
                "metrics": [main],
                "unit": "行",
            },
            "simple": {
                "measurement": {"subject": subject, "metrics": [rival]}
            },
            "current": {"measurement": {"metrics": [main]}},
            EDGE_KEY: {
                "side": side,
                "reason": None,
                "replaced": True,
                "current": gap,
            },
            "answer": {**good, "reasons": [reason]},
        }
        return careful_reply(reply, line)["answer"]

    # 差を求められなければ, 理由か, もう一度測ることを伝える
    unknown = {"side": None, "better": None, "reason": None}
    for reason, told in ((None, SIMPLE_LATER), ("同じ行がありません。",) * 2):
        found = answer_of({**unknown, "reason": reason})
        assert found["level"] == "unclear" and found["label"] == "条件付き"
        words = UNKNOWN_CURRENT.format("平均", told)
        assert found["reasons"] == [BEATS_CURRENT, words]

    # はっきりしないことは, 簡単なやり方よりはっきり良いときだけ限界に残す
    near = {"side": "unsure", "better": False, "reason": None}
    assert answer_of(near)["limits"] == [SIMPLE_UNSURE]
    assert answer_of(near)["level"] == "good"
    found = answer_of(near, "unsure")
    assert found["level"] == "unclear" and found["limits"] == []
    # 線で決めた答えでは, 今のやり方との差ではなく, 相手の幅が線をまたぐかで決める
    for line, limits in ((0.25, [SIMPLE_UNSURE]), (0.5, [])):
        found = answer_of(near, reason=REACHED, line=line)
        assert found["limits"] == limits
    # 今のやり方より良いと言えていない答えには足さない
    assert answer_of(near, reason="ほかの理由。")["limits"] == []


def test_careful_choice() -> None:
    """
    学習に使った行を確かめられないときは, 前のモデルのほうが良いときのほかは, ど
    ちらかを選ばないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = {
        "kind": "choose",
        "answer": "first",
        "reasons": ["理由。"],
        "missing": [],
        "limits": ["限界。"],
    }
    second = {**first, "answer": "second"}
    limits = ["限界。", NOT_CHECKED]
    unsettled = {
        **first,
        "answer": "unknown",
        "reasons": [UNCHECKED_CHOICE],
        "missing": [KEEP_NUMBERS],
        "limits": limits,
    }
    for checked, answer, expected in (
        (False, first, unsettled),
        (False, {**first, "answer": "same"}, unsettled),
        (False, unsettled, unsettled),
        (True, first, first),
        (False, second, {**second, "limits": limits}),
    ):
        reply = {
            "measurement": {"learned_checked": checked},
            "answer": answer,
        }
        assert careful_reply(reply)["answer"] == expected
