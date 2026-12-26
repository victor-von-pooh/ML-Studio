from typing import Any, Optional

import pytest

from ml_studio.theme_reports import (
    gap_text,
    measured_cautions,
    measured_notes,
    report_view,
    table_rows,
)

# 測る項目
ACCURACY = {"name": "accuracy", "form": "rate", "better": "higher"}
RECALL = {"name": "recall", "form": "rate", "better": "higher"}
LOSS = {"name": "loss", "form": "ratio", "better": "lower"}
MAE = {"name": "mae", "form": "ratio", "better": "lower"}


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
    守る線を守れているかの文を確かめる関数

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
    assert text.startswith("守る線（recall 0.6 以上）") and words in text

    # 値を求められない守る線は, 理由を出す
    lost = {"value": None, "low": None, "high": None, "reason": "当たり無し。"}
    measurement["metrics"][1].update(lost)
    (text,) = report_view(reply_of(measurement=measurement), 360)["guards"]
    assert text == "守る線（recall 0.6 以上）を確かめられません。当たり無し。"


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
    drafts = [
        "比べる相手「問い合わせ順」とは比べていません。",
        "件数が少ない。",
    ]
    unsure = measurement_of(
        0.84, 0.8, 0.88, learned_checked=False, notes=["知らせ。"]
    )
    gap = {**gap_of(0.08, 0.05, 0.12), "notes": ["差の知らせ。"]}
    reply = reply_of(measurement=unsure, gap=gap)
    limits = measured_cautions(reply, drafts)
    assert limits[0].startswith("学習に使った件が混ざっていないかを確かめられ")
    assert limits[1:] == ["知らせ。", "差の知らせ。", *drafts]

    current = {"measurement": measurement_of(0.7, 0.66, 0.74), "reason": None}
    answer = {"limits": ["答えの限界。", "件数が少ない。"]}
    compared = {**reply, "current": current, "answer": answer}
    assert measured_cautions(compared, drafts) == [
        "答えの限界。",
        "件数が少ない。",
        "知らせ。",
        "差の知らせ。",
    ]
