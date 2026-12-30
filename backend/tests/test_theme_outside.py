"""アプリの外で測った数を, 答えの根拠にする表のテスト"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from test_answers import CONCLUSION, PROBLEM, Answers
from test_themes import Themes, marks, premise

from ml_studio.theme_outside import MAX_NUMBER_ROWS
from ml_studio.theme_records import FORMAT_VERSION, NUMBER_LIMITS

# 3 つの層で測った数. どの行にも幅と件数がある
ROWS = [
    {"name": "4 層", "value": 0.61, "low": 0.58, "high": 0.64, "count": 200},
    {"name": "8 層", "value": 0.74, "low": 0.71, "high": 0.77, "count": 200},
    {"name": "12 層", "value": 0.7, "low": 0.66, "high": 0.73, "count": 200},
]
TABLE = {
    "what": "層ごとの、品詞を当てられた割合",
    "how": "層の出力から線形の分類器で当てた",
    "unit": "割合",
    "counted": "文",
    "measured_on": "2026-12-20",
    "rows": ROWS,
}

# 幅も件数もある表でも, 必ず残す文
CHECKED = [NUMBER_LIMITS["origin"]]


def table(**extra: Any) -> dict[str, Any]:
    """
    数の表の根拠を作る関数

    Parameters
    ----------
    **extra: Any
        上書きする表の項目

    Returns
    ----------
    evidence: dict[str, Any]
        送る根拠
    """
    evidence = {"kind": "numbers", "numbers": {**TABLE, **extra}}

    return evidence


def row(**extra: Any) -> dict[str, Any]:
    """
    数の表の 1 行を作る関数

    Parameters
    ----------
    **extra: Any
        足すか上書きする項目

    Returns
    ----------
    made: dict[str, Any]
        名前と値だけの行に, 項目を足したもの
    """
    made = {"name": "4 層", "value": 0.61, **extra}

    return made


@pytest.fixture
def themes(tmp_path: Path) -> Themes:
    """
    一時ディレクトリを保存場所にした, テーマの API の利用者を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    themes: Themes
        利用者
    """
    themes = Themes(tmp_path / "studio" / "themes")

    return themes


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Answers]:
    """
    一時ディレクトリを保存場所にした, 答えを確定する画面の利用者を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Answers
        利用者
    """
    answers = Answers(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_numbers_kept(themes: Themes) -> None:
    """
    数の表が, 書いたとおりに答えの根拠に残り, 問題の設定の段階が答えなくても確定でき
    ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に品詞があるか")
    themes.down = True
    sent = {**table(), "text": "3 回の平均"}
    theme = themes.confirm(theme, 0, evidence=[sent])
    (evidence,) = theme["questions"][0]["conclusions"][0]["evidence"]
    assert evidence == {
        "kind": "numbers",
        "id": None,
        "problem": None,
        "text": "3 回の平均",
        "numbers": {**TABLE, "origin": "manual", "source": None},
    }
    assert themes.read(theme) == theme
    record = yaml.safe_load(themes.file(theme).read_text(encoding="utf-8"))
    assert record["format_version"] == FORMAT_VERSION


def test_numbers_optional(themes: Themes) -> None:
    """
    幅, 件数, 単位, 数え方, 測った日を書かなくてもよく, 書いていないことが分かる
    ことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に品詞があるか")
    plain = {"what": "割合", "how": "数えた", "rows": [row(value=0)]}
    sent = {"kind": "numbers", "numbers": plain}
    theme = themes.confirm(theme, 0, evidence=[sent])
    (evidence,) = theme["questions"][0]["conclusions"][0]["evidence"]
    assert evidence["numbers"] == {
        **plain,
        "origin": "manual",
        "unit": None,
        "counted": None,
        "measured_on": None,
        "rows": [row(value=0, low=None, high=None, count=None)],
        "source": None,
    }


def test_numbers_renewed(themes: Themes) -> None:
    """
    答えの文が同じでも, 数を直して確定し直すと次の問いに見直しの印が付き, 数を変えず
    に確定し直しても付かないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に品詞があるか")
    theme = themes.confirm(theme, 0, evidence=[table()])
    first = premise(theme["questions"][0])
    theme = themes.ask(theme, "8 層の何が効くか", premises=[first])
    theme = themes.confirm(theme, 1)
    # 次の問いから, 前提にした数をたどれる
    source = next(
        item for item in theme["questions"] if item["id"] == first["question"]
    )
    kept = source["conclusions"][first["conclusion"] - 1]["evidence"][0]
    assert [item["value"] for item in kept["numbers"]["rows"]] == [
        0.61,
        0.74,
        0.7,
    ]

    # 行の並べ替えと, 0.70 を 0.7 と書いた違いでは, 数は変わらない
    theme = themes.confirm(theme, 0, evidence=[table(rows=ROWS[::-1])])
    assert marks(theme) == [[], []]

    # 表を足すと数が変わり, 2 つの表の順を入れ替えただけでは変わらない
    question = theme["questions"][1]["id"]
    both = [table(), table(what="層ごとの、係り受けを当てられた割合")]
    theme = themes.confirm(theme, 0, evidence=both)
    assert marks(theme) == [[], ["premise"]]
    theme = themes.edit("POST", f"/{theme['id']}/questions/{question}/kept")
    theme = themes.confirm(theme, 0, evidence=both[::-1])
    assert marks(theme) == [[], []]

    wrong = [ROWS[0], {**ROWS[1], "value": 0.72}, ROWS[2]]
    theme = themes.confirm(theme, 0, evidence=[table(rows=wrong)])
    assert marks(theme) == [[], ["premise"]]
    theme = themes.edit("POST", f"/{theme['id']}/questions/{question}/kept")
    assert marks(theme) == [[], []]

    # 測り方だけを直しても, 数の意味が変わるので印を付ける
    asked = table(rows=wrong, how="2 層の分類器で当てた")
    theme = themes.confirm(theme, 0, evidence=[asked])
    assert marks(theme) == [[], ["premise"]]


def test_other_evidence_not_marked(themes: Themes) -> None:
    """
    数の表のほかの根拠を替えて確定し直しても, 次の問いに印が付かないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    evidence = {"kind": "experiment", "id": "job-1", "problem": PROBLEM}
    theme = themes.ask(themes.start(), "1 つ目")
    theme = themes.confirm(theme, 0, evidence=[table(), evidence])
    asked = [premise(theme["questions"][0])]
    theme = themes.ask(theme, "2 つ目", premises=asked)
    again = {**evidence, "id": "job-2", "text": "見た数"}
    theme = themes.confirm(theme, 0, evidence=[again, table()])
    assert marks(theme) == [[], []]


@pytest.mark.parametrize(
    ("rows", "keys"),
    [
        (ROWS, ["origin"]),
        ([row(count=3)], ["origin", "range"]),
        ([row(low=0.5, high=0.7)], ["origin", "count"]),
        ([ROWS[1], row()], ["origin", "range", "count"]),
    ],
)
def test_limits(
    themes: Themes, rows: list[dict[str, Any]], keys: list[str]
) -> None:
    """
    ML-Studio が確かめていない数だということと, 幅か件数の無い行があることが, 送らなく
    ても答えの限界に残ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    rows: list[dict[str, Any]]
        数の表の行
    keys: list[str]
        残るはずの文の, NUMBER_LIMITS のキー

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に品詞があるか")
    own = "英語の文だけで測った"
    evidence = [table(rows=rows)]
    theme = themes.confirm(theme, 0, evidence=evidence, limits=[own])
    limits = theme["questions"][0]["conclusions"][0]["limits"]
    assert limits == [*(NUMBER_LIMITS[key] for key in keys), own]


def test_limits_settled(themes: Themes) -> None:
    """
    前の答えの限界をそのまま送っても, 直した表に当てはまらない文が外れ, 残る文が重ならな
    いことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に品詞があるか")
    own = "英語の文だけで測った"

    def confirm(evidence: list[dict[str, Any]], limits: list[str]) -> Any:
        found = themes.confirm(theme, 0, evidence=evidence, limits=limits)
        return found["questions"][0]["conclusions"][-1]["limits"]

    written = confirm([table(rows=[row()])], [own])
    keys = ("origin", "range", "count")
    assert written == [*(NUMBER_LIMITS[key] for key in keys), own]
    written = confirm([table()], written)
    assert written == [*CHECKED, own]
    # 使う人が文を下へ動かしても, 同じ文は足さない
    assert confirm([table()], written[::-1]) == [own, *CHECKED]
    assert confirm([], written) == [own]


@pytest.mark.parametrize(
    ("rows", "detail"),
    [
        (
            [row(name=f"{place} 層") for place in range(MAX_NUMBER_ROWS + 1)],
            "数の表は 200 行までにしてください (今は 201 行)。",
        ),
        (
            [*ROWS, row(name=" 8 層 ")],
            "数の表の 2 行目と 4 行目の名前が同じです。別の名前にしてください。",
        ),
        (
            [ROWS[1], row(low=0.5)],
            "数の表の 2 行目を直してください。幅の下と上は、両方とも入れるか、"
            "両方とも空にしてください。",
        ),
        (
            [row(high=0.7)],
            "数の表の 1 行目を直してください。幅の下と上は、両方とも入れるか、"
            "両方とも空にしてください。",
        ),
        (
            [row(low=0.62, high=0.7)],
            "数の表の 1 行目を直してください。値が、幅の下と上の間に入っていま"
            "せん。",
        ),
        (
            [row(low=0.7, high=0.5)],
            "数の表の 1 行目を直してください。値が、幅の下と上の間に入っていま"
            "せん。",
        ),
    ],
)
def test_rows_refused(
    themes: Themes, rows: list[dict[str, Any]], detail: str
) -> None:
    """
    行が多すぎる表, 行の名前が重なる表, 幅の書き方がおかしい表を断り, 何も書かないこと
    を確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    rows: list[dict[str, Any]]
        数の表の行
    detail: str
        返るはずの文

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に品詞があるか")
    saved = themes.file(theme).read_bytes()
    refused = themes.confirm(theme, 0, 400, evidence=[table(rows=rows)])
    assert refused == {"detail": detail}
    assert themes.file(theme).read_bytes() == saved


def test_most_rows(themes: Themes) -> None:
    """
    上限と同じ数の行と, 値が幅の端にある行は断らないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    rows = [
        row(name=f"{place} 層", low=0.61, high=0.61, count=1)
        for place in range(MAX_NUMBER_ROWS)
    ]
    theme = themes.ask(themes.start(), "どの層に品詞があるか")
    themes.confirm(theme, 0, evidence=[table(rows=rows)])


@pytest.mark.parametrize(
    ("kind", "extra", "conclusion"),
    [
        ("usable", {"line": 0.7}, {"verdict": "good"}),
        ("choose", {"compare": ["4 層", "8 層"]}, {}),
    ],
)
def test_other_kinds_refused(
    themes: Themes,
    kind: str,
    extra: dict[str, Any],
    conclusion: dict[str, Any],
) -> None:
    """
    確かめていない数で「使ってよい」「こちらが良い」と言い切れないように, 「どうなって
    いるか」のほかの問いでは数の表を断ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    kind: str
        問い方
    extra: dict[str, Any]
        問い方に要る問いの項目
    conclusion: dict[str, Any]
        問い方に要る答えの項目

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "8 層でよいか", kind=kind, **extra)
    refused = themes.confirm(theme, 0, 400, evidence=[table()], **conclusion)
    assert refused == {
        "detail": "「数の表」は、「どうなっているか」の問いにだけ入れられます。"
    }
    themes.confirm(theme, 0, **conclusion)


@pytest.mark.parametrize(
    ("evidence", "detail"),
    [
        (table(rows=[]), "数の表の行を入れてください。"),
        (table(what=" "), "数の表の「何の数か」を入れてください。"),
        (table(how=None), "数の表の「どうやって測ったか」を入れてください。"),
        (table(rows=[row(name="")]), "数の表の行の名前を入れてください。"),
        (table(rows=[row(value=None)]), "数の表の値を入れてください。"),
        (table(rows=[row(value="0.6")]), "数の表の値が正しくありません。"),
        (table(rows=[row(value=True)]), "数の表の値が正しくありません。"),
        (
            table(rows=[row(count=0)]),
            "数の表の件数は 1 以上の数にしてください。",
        ),
        (
            table(rows=[row(count=1.5)]),
            "数の表の件数の値が正しくありません。",
        ),
        (
            table(measured_on="2026-02-30"),
            "数の表の測った日の値が正しくありません。2026-12-29 の形で書いて"
            "ください。",
        ),
        (
            table(measured_on="20261229"),
            "数の表の測った日の値が正しくありません。2026-12-29 の形で書いて"
            "ください。",
        ),
        (
            table(origin="measured"),
            "数の表の数の出どころの値が正しくありません。使える値は manual、"
            "layers です。",
        ),
        (table(rows=[row(error=0.1)]), "error という項目は使えません。"),
        (
            {"kind": "numbers"},
            "根拠の値が正しくありません。「数の表」の根拠には、数を入れて"
            "ください。",
        ),
        (
            {**table(), "id": "job-1", "problem": PROBLEM},
            "根拠の値が正しくありません。「数の表」の根拠には、識別子と問題を"
            "入れられません。",
        ),
        (
            {"kind": "experiment", "id": "job-1"},
            "根拠の値が正しくありません。「実験」の根拠には、識別子と問題を"
            "入れてください。",
        ),
        (
            {**table(), "kind": "result", "id": "r-1", "problem": PROBLEM},
            "根拠の値が正しくありません。数は、「数の表」の根拠にだけ入れられ"
            "ます。",
        ),
    ],
)
def test_shape_refused(
    themes: Themes, evidence: dict[str, Any], detail: str
) -> None:
    """
    形の違う数の表を, どこをどう直すかの文で断り, 何も書かないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    evidence: dict[str, Any]
        送る根拠
    detail: str
        返るはずの文

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に品詞があるか")
    saved = themes.file(theme).read_bytes()
    refused = themes.confirm(theme, 0, 422, evidence=[evidence])
    assert refused == {"detail": detail}
    assert themes.file(theme).read_bytes() == saved


def test_older_theme(themes: Themes) -> None:
    """
    数の表を足す前の形 (バージョン 10) の記録がそのまま読め, 見直しの印が付かず, 読む
    だけでは書き直さないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    evidence = {"kind": "experiment", "id": "job-1", "problem": PROBLEM}
    theme = themes.ask(themes.start(), "1 つ目")
    theme = themes.confirm(theme, 0, evidence=[evidence], limits=["短い期間"])
    asked = [premise(theme["questions"][0])]
    theme = themes.ask(theme, "2 つ目", premises=asked)
    theme = themes.confirm(theme, 1)
    path = themes.file(theme)
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["format_version"] = 10
    for question in record["questions"]:
        for past in question["conclusions"]:
            for item in past["evidence"]:
                del item["numbers"]
    older = yaml.safe_dump(record, allow_unicode=True, sort_keys=False)
    path.write_text(older, encoding="utf-8")

    found = themes.read(theme)
    assert (found["broken"], marks(found)) == (False, [[], []])
    assert found["questions"] == theme["questions"]
    assert path.read_text(encoding="utf-8") == older

    # 前の形の答えに数の表を足すと, 答えの元が増えたので次の問いに印が付く
    theme = themes.confirm(theme, 0, evidence=[table()], limits=["短い期間"])
    assert marks(theme) == [[], ["premise"]]


def test_loose_record_read(themes: Themes) -> None:
    """
    送るときには断る表が記録にあっても, テーマを読めることを確かめる関数

    後から断る決まりを足したときに, 前に保存したテーマが読めなくならないようにするため

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に品詞があるか")
    theme = themes.confirm(theme, 0, evidence=[table()])
    path = themes.file(theme)
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    conclusion = record["questions"][0]["conclusions"][0]
    rows = conclusion["evidence"][0]["numbers"]["rows"]
    rows[0].update(name="8 層", low=0.9, high=None)
    path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    found = themes.read(theme)
    assert found["broken"] is False
    kept = found["questions"][0]["conclusions"][0]["evidence"][0]
    assert kept["numbers"]["rows"][0]["low"] == 0.9


def test_answer_with_problem(answers: Answers) -> None:
    """
    問題のある問いでも, 推論の結果と並べて数の表を根拠にでき, 数を直すと次の問いに印が
    付き, 次の問いの前のモデルは変わらないことを確かめる関数

    Parameters
    ----------
    answers: Answers
        答えを確定する画面の利用者

    Returns
    ----------
    None
    """

    def answer(value: Optional[float], status: int = 201) -> dict[str, Any]:
        rows = [{**ROWS[0], "value": value}, *ROWS[1:]]
        return answers.answer(
            status=status,
            question={"text": "どの層で外すか", "kind": "describe"},
            conclusion={
                **CONCLUSION,
                "verdict": None,
                "evidence": [*CONCLUSION["evidence"], table(rows=rows)],
            },
        )

    done = answer(0.61)
    first, second = done["theme"]["questions"]
    evidence = first["conclusions"][0]["evidence"]
    assert [item["kind"] for item in evidence] == ["result", "numbers"]
    assert first["conclusions"][0]["limits"][0] == NUMBER_LIMITS["origin"]
    assert second["inherited"]["problem"] == PROBLEM
    link = answers.link(PROBLEM)
    assert (link["answered"], link["review"]) == (True, False)

    # 確定し直すと, 新しい答えを前提にした問いがもう 1 つ足される
    again = answer(0.6)["theme"]
    assert marks(again) == [[], ["premise"], []]
    assert again["questions"][1]["inherited"] == second["inherited"]
    refused = answer(0.9, 400)["detail"]
    assert refused.startswith("数の表の 1 行目を直してください。")


def test_names(themes: Themes) -> None:
    """
    数の出どころの名前と, 必ず残す文が, 画面に返す名前の表にあることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    names = themes.client.get("/names").json()
    assert names["evidence_kinds"]["numbers"] == "数の表"
    assert names["number_origins"] == {
        "manual": "手で入れた数",
        "layers": "層ごとに測った数",
    }
    assert names["number_limits"] == NUMBER_LIMITS
