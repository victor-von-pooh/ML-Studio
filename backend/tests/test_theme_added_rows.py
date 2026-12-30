"""足した行と, 足した列の値を入れられずに外した行を数え分け, 後の問いに渡すことのテスト"""

from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import pytest
import yaml
from test_answers import CONCLUSION, PROBLEM, brief
from test_measures import HELD, NEW_BUNDLE
from test_theme_added import (
    COUNT,
    LATER,
    added_to,
    attached_of,
    choosing,
    digest_of,
    dropped_record,
    eyed,
    grow,
    grown_by,
    record_for,
    refill_all,
    refilling,
    split_evaluation,
    theme_of,
)
from test_theme_choices import Choosing, Sorting
from test_theme_columns import ADDED, FROM_DATA
from test_theme_held import Refilling
from test_theme_rows import read_rows, read_table, write_rows
from test_theme_separate import Separating
from test_theme_ways import Reading
from test_theme_ways import answers as reading

from ml_studio.stages import StageError
from ml_studio.theme_added import (
    WRONG_BASE,
    Base,
    growth_base,
    since_lost,
)
from ml_studio.theme_columns import (
    KEPT_PREFIX,
    Unwidened,
    lost_rows,
    write_whole,
)
from ml_studio.theme_held import held_evaluations
from ml_studio.theme_kept import unkeepable_text
from ml_studio.theme_records import (
    Basis,
    BasisQuestion,
    Conclusion,
    Evaluation,
    EvaluationData,
    Separated,
    added_digests,
    is_added_pair,
)
from ml_studio.theme_reports import ADDED_COLUMNS
from ml_studio.theme_rows import passed_rows
from ml_studio.theme_separate import count_later
from ml_studio.theme_store import (
    CHANGED_ROWS,
    CHANGED_THEME,
    THEME_FILE,
    ThemeError,
    ThemeStore,
)
from ml_studio.theme_units import worded
from ml_studio.theme_ways import numbers_evaluation

__all__ = ["choosing", "reading", "refilling"]

# 初めに取り分ける前のデータの行の数と, 後から集めた行の番号
WHOLE = 4 * HELD
FIRST = range(WHOLE, WHOLE + COUNT)
SECOND = range(5 * HELD, 5 * HELD + 10)
THIRD = range(6 * HELD, 6 * HELD + 5)


@pytest.fixture
def separating(tmp_path: Path) -> Iterator[Separating]:
    """
    足した行も測れる, 列を足したデータから評価に使う行を除く人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    separating: Separating
        利用者
    """
    separating = Separating(tmp_path / "studio" / "themes")
    hits = separating.meter.hits
    hits.update({name: found * 2 for name, found in hits.items()})
    with separating.client:
        yield separating


def counts_of(evaluation: Mapping[str, Any]) -> tuple[int, int, int]:
    """
    評価の行の数を, 記録と実際の表の両方から読み, 同じことを確かめて返す関数

    Parameters
    ----------
    evaluation: Mapping[str, Any]
        行を足した評価

    Returns
    ----------
    counts: tuple[int, int, int]
        取り分ける前のデータの行, 後から足した行, 外した行の数
    """
    made = evaluation["set_aside"]
    numbers = [int(row[0]) for row in read_rows(evaluation["data"]["source"])]
    split = sum(number < WHOLE for number in numbers)
    assert made["evaluation_rows"] == len(numbers)
    assert made["added_rows"] == len(numbers) - split
    # 取り分ける前のデータの行は, どれかの側に必ず数える
    assert split + made["rest_rows"] + made["excluded_rows"] == WHOLE

    return split, made["added_rows"], made["excluded_rows"]


def add_plan(user: Separating, problem: str, missing: int) -> None:
    """
    前に足した列に加えて, もう 1 つ列を足したデータで学習し直す関数

    Parameters
    ----------
    user: Separating
        利用者
    problem: str
        問題の識別子
    missing: int
        初めの何行を表に入れないか

    Returns
    ----------
    None
    """
    user.swap(problem, missing)
    path = Path(user.problems[problem]["data"]["source"])
    names, *rows = read_table(str(path))
    user.meter.trained = [*names, "plan"]
    user.meter.needs[NEW_BUNDLE] = "plan"
    changed = [[*row, str(int(row[0]) % 5)] for row in rows]
    write_rows(path, [user.meter.trained, *changed])


def told(user: Separating, problem: str) -> tuple[str, str, dict[str, Any]]:
    """
    測った結果の, 画面の文と, 推論の段階に送った内容を読む関数

    Parameters
    ----------
    user: Separating
        利用者
    problem: str
        問題の識別子

    Returns
    ----------
    told: tuple[str, str, dict[str, Any]]
        測った行の文, 答えの限界の文, 送った内容
    """
    seen = user.measured(problem, line=0.5)
    assert (seen["reason"], seen["undecided"]) == (None, None)
    limits = "".join(seen["draft"]["limits"])

    return seen["report"]["lead"], limits, user.meter.asked[-1][1]


def test_lost_later_rows(separating: Separating) -> None:
    """
    前に足した行が列の値を入れられずに外れた後, もう一度足しても, 外れたのが足した行だ
    と数え分け, 次の問いに渡した数も, 外したことの知らせも合うことを確かめる関数

    Parameters
    ----------
    separating: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = separating.start()
    once = grow(separating, problem, FIRST)
    assert counts_of(once) == (HELD, COUNT, 0)
    separating.swap(problem)
    separating.take(problem)
    record = separating.question(problem)["separated"]
    assert (record["left_out"], record["added_rows"]) == ({"missing": 40}, 0)
    lead = told(separating, problem)[0]
    assert "140 行のうち、100 行で" in lead and "40 行は外しました" in lead

    twice = grow(separating, problem, SECOND)
    assert counts_of(twice) == (HELD, len(SECOND), 0)
    added = twice["added"][1]
    assert (added["lost"], added["lost_added_rows"]) == ({"missing": 40}, 40)
    lead, limits, sent = told(separating, problem)
    assert "150 行のうち、110 行で" in lead and "40 行は外しました" in lead
    assert lead.endswith(FROM_DATA)
    assert "外した 40 行を除くと" in limits
    # 残った行の偏りは, 外す前の行に, 後から足した行をつないだ表で見る
    assert sent["left_out"] == 40
    whole = read_table(sent["whole_data"]["source"])
    names = [int(row[0]) for row in whole[1:]]
    assert names == [*range(0, WHOLE, 4), *FIRST, *SECOND]
    assert ADDED not in whole[0]

    # もう一度外れても, 初めに外したときからの数を合わせて伝える
    add_plan(separating, problem, 20)
    separating.take(problem)
    record = separating.question(problem)["separated"]
    assert (record["left_out"], record["added_rows"]) == ({"missing": 15}, 0)
    last = grow(separating, problem, THIRD)
    assert counts_of(last) == (HELD - 5, len(THIRD), 5)
    assert last["added"][2]["lost_added_rows"] == len(SECOND)
    lead, limits, sent = told(separating, problem)
    assert "155 行のうち、100 行で" in lead and "55 行は外しました" in lead
    assert lead.endswith(ADDED_COLUMNS.format(f"{ADDED}、plan"))
    assert sent["left_out"] == 55
    whole = read_table(sent["whole_data"]["source"])
    names = [int(row[0]) for row in whole[1:]]
    assert names == [*range(0, WHOLE, 4), *FIRST, *SECOND, *THIRD]

    # 次の問いに渡した数は, 取り分ける前のデータのもので, 実際の表と合う
    third = separating.third(problem)
    passed = separating.question(third)["passed"]
    counts = passed["evaluation_rows"], passed["rest_rows"]
    assert counts == (HELD - 5, len(separating.data_of(third)))
    # 前のモデルが, 外した行を測れるとは限らないので, 次の問いでは伝えない
    separating.solved, separating.results = third, [brief("good", id="third")]
    separating.bundles["third"] = "b-3"
    separating.meter.hits["b-3"] = separating.meter.hits[NEW_BUNDLE]
    lead, limits, sent = told(separating, third)
    assert "100 行で測りました" in lead
    assert "外し" not in lead + limits and "left_out" not in sent


@pytest.mark.parametrize("readable", [True, False])
def test_lost_split_rows(separating: Separating, readable: bool) -> None:
    """
    取り分けた行が列の値を入れられずに外れた知らせと, 残った行の偏りの注意が, 行を足し
    た後も, 足した後の行の数で出ることを確かめる関数

    Parameters
    ----------
    separating: Separating
        利用者
    readable: bool
        外す前の評価の行の表を, まだ読めるか

    Returns
    ----------
    None
    """
    problem = separating.start()
    separating.swap(problem, missing=20)
    separating.take(problem)
    lead, limits, _ = told(separating, problem)
    assert "100 行のうち、95 行で" in lead and "5 行は外しました" in lead
    assert "外した 5 行を除くと" in limits
    before = separating.themes()[0]["evaluations"][0]
    grown = grow(separating, problem, FIRST)
    assert counts_of(grown) == (HELD - 5, COUNT, 5)
    added = grown["added"][0]
    assert (added["lost"], added["lost_added_rows"]) == ({"missing": 5}, 0)
    assert added["evaluation_data"] == before["data"]
    if not readable:
        table = read_table(before["data"]["source"])
        write_rows(Path(before["data"]["source"]), table[:-1])
    lead, limits, sent = told(separating, problem)
    assert "140 行のうち、135 行で" in lead and "5 行は外しました" in lead
    assert lead.endswith(FROM_DATA) and sent["left_out"] == 5
    assert ("外した 5 行を除くと" in limits) is readable
    assert ("whole_data" in sent) is readable
    if not readable:
        # 偏りが分からなければ, 分からないと書いて, 控えめに見る
        assert "5 行を外して測りましたが" in limits
    place = separating.directory / separating.themes()[0]["id"]
    left = [path.name for path in (place / "evaluations").glob("widening-*")]
    assert left == []


def test_lost_with_new_columns(separating: Separating) -> None:
    """
    行を足した後に列を足したデータへ替え, 「除く」を押さずに測っても, 前に外した行と今
    測れない行の両方を合わせて伝えることを確かめる関数

    Parameters
    ----------
    separating: Separating
        利用者

    Returns
    ----------
    None
    """
    problem = separating.start()
    separating.swap(problem, missing=20)
    separating.take(problem)
    grow(separating, problem, FIRST)
    add_plan(separating, problem, 40)
    lead, _, sent = told(separating, problem)
    # 足した 40 行と, 取り分けた行のもう 5 行も, 新しい列の値を入れられない
    assert "140 行のうち、90 行で" in lead and "50 行は外しました" in lead
    assert sent["left_out"] == 50
    names = [int(row[0]) for row in read_rows(sent["whole_data"]["source"])]
    assert names == [*range(0, WHOLE, 4), *FIRST]


def test_grown_while_taking_out(
    separating: Separating, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    問題のデータから評価の行を除いている間に, ほかの画面で評価に行を足したら, 足す前の
    行を除いた記録を残さず, もう一度除けば足した行も除くことを確かめる関数

    Parameters
    ----------
    separating: Separating
        利用者
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    problem = separating.start()
    separating.swap(problem)
    theme, question, before, added = record_for(separating, problem, FIRST)
    separate = ThemeStore.separate

    def late(self: ThemeStore, *sent: Any) -> Any:
        self.add_rows(theme.id, question, before, added, [])
        return separate(self, *sent)

    with monkeypatch.context() as patch:
        patch.setattr(ThemeStore, "separate", late)
        assert separating.take(problem, 409) == {"detail": CHANGED_THEME}
    assert separating.question(problem)["separated"] is None
    separating.take(problem)
    record = separating.question(problem)["separated"]
    assert record["set_aside_digest"] == added.digest


def test_shifted_whole(tmp_path: Path) -> None:
    """
    一部の列だけを読む設定の表のように, 続けた行の列がずれて読まれるなら, 書いた表を使
    わないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    source = tmp_path / "before.csv"
    names = ["会員番号", "メモ", "解約"]
    write_rows(source, [names, ["1", "a", "0"], ["2", "b", "1"]])
    options: dict[str, Any] = {"encoding": "utf-8-sig", "sep": ","}
    options.update(header_row=0, columns=[0, 2])
    base = EvaluationData(source=str(source), loader="csv", options=options)
    fields = {"evaluation_data": base, "evaluation_digest": digest_of(base)}
    added = added_to(split_evaluation(), "2", **fields)
    later = pd.DataFrame({"会員番号": ["3"], "解約": ["1"]})
    with pytest.raises(ValueError, match="元の文字と違います"):
        write_whole(added, [later], tmp_path / "whole.csv")


@pytest.mark.parametrize(
    ("encoding", "comma", "ending", "readable"),
    [
        ("utf-8-sig", ",", "\n", True),
        ("utf-8-sig", ",", "", True),
        ("cp932", ";", "\n", True),
        # 途中の行だけを書けない文字コードでは, 書いた表が元の文字と合わない
        ("utf-16", ",", "\n", False),
    ],
)
def test_whole_table(
    tmp_path: Path, encoding: str, comma: str, ending: str, readable: bool
) -> None:
    """
    外す前の評価の行の表を, 元の読み方のまま読める形で書き, 書けなければ残さないことを
    確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    encoding: str
        元の表の文字コード
    comma: str
        元の表の区切り文字
    ending: str
        元の表の終わりの文字
    readable: bool
        書けるか

    Returns
    ----------
    None
    """
    names = ["会員番号", "メモ", "解約"]
    old = [["1", f"a{comma}b", "0"], ["2", "", "1"], ["3", "改行", "0"]]
    source = tmp_path / "before.csv"
    lines = [
        comma.join(f'"{item}"' if comma in item else item for item in row)
        for row in [names, *old]
    ]
    source.write_bytes(("\n".join(lines) + ending).encode(encoding))
    options: dict[str, Any] = {"encoding": encoding, "sep": comma}
    base = EvaluationData(source=str(source), loader="csv", options=options)
    later = [["4", "", "1", "9"], ["5", f"c{comma}d", "0", "8"]]
    path = tmp_path / "grown.csv"
    write_rows(path, [[*names, "回数"], ["1", "x", "0", "7"], *later])
    grown = EvaluationData(
        source=str(path),
        loader="csv",
        options={"encoding": "utf-8-sig", "sep": ","},
    )
    fields: dict[str, Any] = {
        "evaluation_data": base,
        "evaluation_digest": digest_of(base),
        "data": grown,
        "digest": digest_of(grown),
        "before_rows": 1,
        "given_rows": 4,
        "added_rows": 2,
        "lost": {"missing": 2},
    }
    added = added_to(split_evaluation(), "2", **fields)
    place = tmp_path / "rows" / "widening-1"
    lost = lost_rows([added], place)
    assert (lost.left_out, lost.columns) == ({"missing": 2}, ["回数"])
    assert not place.exists()
    if not readable:
        assert lost.data is None and not [*(tmp_path / "rows").iterdir()]
        return
    assert lost.data is not None and lost.data.options == options
    path = Path(lost.data.source)
    assert path.parent.name.startswith(KEPT_PREFIX)
    text = path.read_bytes().decode(encoding)
    # 読む人のために付ける文字コードの印は, 初めの 1 つだけ
    assert "\ufeff" not in text
    found = [
        line.replace(f'"a{comma}b"', "AB").replace(f'"c{comma}d"', "CD")
        for line in text.splitlines()
    ]
    rows = [
        names,
        ["1", "AB", "0"],
        *old[1:],
        ["4", "", "1"],
        ["5", "CD", "0"],
    ]
    assert found == [comma.join(row) for row in rows]
    # 同じ中身なら, もう一度書いても同じ場所になる
    assert lost_rows([added], place) == lost

    changed = added.model_copy(update={"digest": "0" * 64})
    assert lost_rows([changed], place).data is None


def test_growth_base() -> None:
    """
    列の値を入れた評価の行があるときだけそれに足し, 外れた行を, 取り分けた行と前に足し
    た行に分けることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    once = grown_by(split_evaluation(), "2")
    made = once.set_aside
    assert made is not None and once.data is not None
    question = theme_of(once).questions[0]
    plain = Base(once.data, "2" * 64, 120, {}, 0)
    assert growth_base(question, once.data, made) == plain
    filled = EvaluationData(source="/data/wide.csv", loader="csv")
    record = Separated(
        set_aside_digest=made.evaluation_digest,
        evaluation=filled,
        evaluation_digest="d" * 64,
        added_rows=5,
        rest=filled,
        rest_digest="e" * 64,
        rest_rows=250,
        left_out={"missing": 16, "changed": 1},
        columns=["calls"],
    )
    question.separated = record
    lost = {"missing": 16, "changed": 1}
    assert growth_base(question, once.data, made) == (
        filled,
        "d" * 64,
        103,
        lost,
        15,
    )
    # 列を足していないか, 替わる前の評価の行を除いた記録なら, 今の評価の行に足す
    others: list[dict[str, Any]] = [
        {"columns": []},
        {"set_aside_digest": "1" * 64},
    ]
    for changed in others:
        question.separated = record.model_copy(update=changed)
        assert growth_base(question, once.data, made) == plain


def test_since_lost() -> None:
    """
    この問いの問題で, 引き継がなかった行のある初めの回からの記録だけを選ぶことを確かめ
    る関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = grown_by(split_evaluation(), "2")
    lost = grown_by(first, "3", before_rows=110, lost={"missing": 10})
    more = grown_by(lost, "4")
    last = grown_by(more, "5", before_rows=145, lost={"missing": 5})
    assert since_lost(first.added, PROBLEM) == []
    assert since_lost(last.added, PROBLEM) == last.added[1:]
    assert since_lost(last.added, "2" * 12) == since_lost([], None) == []
    # 前の問いで選んだモデルを測るときは, そのモデルのために外した行も伝える
    assert since_lost(last.added, "2" * 12, PROBLEM) == last.added[1:]


def test_count_later(tmp_path: Path) -> None:
    """
    列の値を入れた評価の行に, 後から足した行がいくつ残っているかを, 並びが違っても数え
    ることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    made = grown_by(split_evaluation(), "2").set_aside
    assert made is not None
    made = made.model_copy(update={"evaluation_rows": 9, "added_rows": 4})
    rows = [[str(number), str(number % 3)] for number in range(9)]

    def write(name: str, table: list[list[str]]) -> EvaluationData:
        write_rows(tmp_path / name, table)
        return EvaluationData(
            source=str(tmp_path / name),
            loader="csv",
            options={"encoding": "utf-8-sig", "sep": ","},
        )

    used = write("used.csv", [["会員番号", "回数"], *rows])
    kept = [[*rows[place], "x"] for place in (7, 0, 5, 3)]
    filled = write("filled.csv", [["会員番号", "回数", "月数"], *kept])
    assert count_later(made, used, filled) == 2
    gone = filled.model_copy(update={"source": str(tmp_path / "gone.csv")})
    with pytest.raises(Unwidened):
        count_later(made, used, gone)
    # 足した行が無ければ, 表は読まない
    plain = made.model_copy(update={"added_rows": 0})
    assert count_later(plain, used, gone) == 0


def links_of(user: Choosing) -> list[tuple[Optional[int], Optional[int]]]:
    """
    問いごとに, 測る評価と選んだ評価の番号を集める関数

    Parameters
    ----------
    user: Choosing
        利用者

    Returns
    ----------
    links: list[tuple[Optional[int], Optional[int]]]
        テーマの評価の番号. 無ければ None
    """
    (theme,) = user.themes()
    places: dict[Optional[str], Optional[int]] = {
        item["id"]: place for place, item in enumerate(theme["evaluations"])
    }
    links = [
        (
            places.get(item["evaluation"]),
            places.get(item["evaluation_choice"]),
        )
        for item in theme["questions"]
    ]

    return links


def test_following_unmade(choosing: Choosing) -> None:
    """
    次の問いの問題を作れなかった後に行を足すと, 作り直した問題は足した後の評価で測るこ
    とを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    choosing.fail.add("make")
    done = choosing.go(second, None, "問い 3")
    assert done["failure"] is not None
    choosing.fail.clear()
    assert links_of(choosing)[-1] == (0, None)
    choosing.show(2)
    grown = grow(choosing, second)
    assert links_of(choosing) == [(0, None), (1, None), (1, None)]
    (theme,) = choosing.themes()
    theme = choosing.make(theme, theme["questions"][-1]["id"], 201)
    made = theme["questions"][-1]["problem"]["id"]
    third = choosing.ready({"next": {"problem": made}})
    assert choosing.question(third)["evaluation"] == grown["id"]
    assert choosing.rival(third) == "b-2"
    assert choosing.measured_on() == grown["data"]["source"]
    assert not choosing.learned(third) & choosing.taken(1)


def answer_open(user: Choosing, text: str, following: str) -> None:
    """
    問題の無い最後の問いに答えて, 次の問いを足す関数

    Parameters
    ----------
    user: Choosing
        利用者
    text: str
        答える問いの文
    following: str
        次の問いの文

    Returns
    ----------
    None
    """
    (theme,) = user.themes()
    asked = theme["questions"][-1]["id"]
    limits = {"evidence": [], "limits": ["少し"]}
    body = {
        "revision": theme["revision"],
        "question": {"text": text, "kind": "describe"},
        "conclusion": {"answer": "見た", "verdict": None, **limits},
        "next_question": {"text": following, "kind": "usable"},
    }
    path = f"/themes/{theme['id']}/questions/{asked}/answer"
    user.call("POST", path, body, 201)


@pytest.mark.parametrize("chosen", [False, True])
def test_following_answered(choosing: Choosing, chosen: bool) -> None:
    """
    間に問題の無い問いを答えて次へ進んだ後に行を足すと, その先の問いも足した後の評価で
    測り, 答えた問いの記録は変わらないことを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    chosen: bool
        間の問いで, 測るものを評価の識別子で選んであるか

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    choosing.go(second, None, "問い 3", with_problem=False)
    if chosen:

        def pick(record: dict[str, Any]) -> None:
            used = record["evaluations"][0]["id"]
            record["questions"][-1]["evaluation_choice"] = used

        choosing.edit_record(pick)
    answer_open(choosing, "問い 3", "問い 4")
    between = links_of(choosing)[2]
    choosing.show(2)
    grown = grow(choosing, second)
    (theme,) = choosing.themes()
    last = theme["questions"][-1]
    assert links_of(choosing)[2] == between
    assert last["start"] == {"kind": "carried", "evaluation": grown["id"]}
    theme = choosing.make(theme, last["id"], 201)
    made = theme["questions"][-1]["problem"]["id"]
    fourth = choosing.ready({"next": {"problem": made}})
    assert choosing.question(fourth)["evaluation"] == grown["id"]
    assert choosing.rival(fourth) == "b-2"
    assert choosing.measured_on() == grown["data"]["source"]


def test_following_unmeasured(choosing: Choosing) -> None:
    """
    測る前に答えて次の問いを足した後に, 測って行を足しても, 次の問いを足した後の評価で
    測ることを確かめる関数

    答えに推論の結果が無いと, 次の問いの評価は, もっと前の問いのものになる

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    choosing.go(second, None, "問い 3", with_problem=False)

    def unmeasure(record: dict[str, Any]) -> None:
        record["questions"][1]["conclusions"][0]["evidence"] = []

    choosing.edit_record(unmeasure)
    choosing.show(2)
    grown = grow(choosing, second)
    start = choosing.themes()[0]["questions"][-1]["start"]
    assert start["evaluation"] == grown["id"]


def test_following_unmodeled(choosing: Choosing) -> None:
    """
    間の問いに問題があっても, そのモデルを根拠にせずに答えていれば, 比べる相手は行を足
    した問いのモデルなので, その先の問いも足した後の評価で測ることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    third = choosing.ready(choosing.go(second, None, "問い 3"))
    choosing.fail.add("make")
    choosing.go(third, None, "問い 4")
    choosing.fail.clear()

    def unmodel(record: dict[str, Any]) -> None:
        record["questions"][2]["conclusions"][0]["evidence"] = []

    choosing.edit_record(unmodel)
    between = links_of(choosing)[2]
    choosing.show(2)
    grown = grow(choosing, second)
    # 問題を作った間の問いは, 元の評価のまま
    assert links_of(choosing)[2] == between
    (theme,) = choosing.themes()
    theme = choosing.make(theme, theme["questions"][-1]["id"], 201)
    made = theme["questions"][-1]["problem"]["id"]
    fourth = choosing.ready({"next": {"problem": made}})
    assert choosing.question(fourth)["evaluation"] == grown["id"]
    assert choosing.rival(fourth) == "b-2"
    assert choosing.measured_on() == grown["data"]["source"]


def test_not_following_made(choosing: Choosing) -> None:
    """
    次の問いの問題を作ってあれば, まだ答えていなくても, 学習データを決めた元の評価のまま
    にすることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    third = choosing.ready(choosing.go(second, None, "問い 3"))
    before = choosing.question(third)
    choosing.show(2)
    grow(choosing, second)
    after = choosing.question(third)
    kept = ("evaluation", "evaluation_choice", "passed", "separated")
    assert [after[key] for key in kept] == [before[key] for key in kept]
    assert after["evaluation"] == choosing.themes()[0]["evaluations"][0]["id"]
    assert links_of(choosing) == [(0, None), (1, None), (0, None)]


@pytest.mark.parametrize("apart", [False, True])
def test_not_following(choosing: Choosing, apart: bool) -> None:
    """
    行を足した問いに続かない問いと, 間に元の評価で測った問いのある後の問いは, 元の評価
    のままにすることを確かめる関数

    Parameters
    ----------
    choosing: Choosing
        利用者
    apart: bool
        間の問いで, 答えた後に問題を外したか

    Returns
    ----------
    None
    """
    second = choosing.walk(None)
    third = choosing.ready(choosing.go(second, None, "問い 3"))
    choosing.fail.add("make")
    # 問い 3 のモデルは, 足す行と照らさない
    choosing.go(third, None, "問い 4")
    choosing.show(1)
    choosing.answer(
        conclusion=None, next_question={"text": "枝", "kind": "usable"}
    )
    choosing.fail.clear()
    if apart:

        def detach(record: dict[str, Any]) -> None:
            record["questions"][2]["problem"] = None

        choosing.edit_record(detach)
    before = links_of(choosing)
    (theme,) = choosing.themes()
    starts = [item["start"] for item in theme["questions"]]
    choosing.show(2)
    grow(choosing, second)
    assert links_of(choosing) == [before[0], (1, None), *before[2:]]
    (theme,) = choosing.themes()
    after = [item["start"] for item in theme["questions"]]
    assert after[2:] == starts[2:]


def test_numbers_source() -> None:
    """
    見比べる評価に足した行のまま数字に戻すときに, 同じ行を足した所が一番長い評価を, 同
    じなら新しいほうを元にすることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    once, other = [
        grown_by(first, mark).model_copy(update={"name": name})
        for mark, name in (("2", "20 行を足した評価"), ("3", "別の 20 行"))
    ]
    for source, name in ((once, once.name), (first, other.name)):
        seen = eyed(grown_by(source, "4"))
        made = numbers_evaluation(theme_of(first, once, other, seen), seen)
        assert made is not None
        assert (made.name, made.method) == (name, "fixed")
        assert added_digests(made) == added_digests(seen)
        assert made.added[0].evaluation == first.id


def test_numbers_after_eye(reading: Reading) -> None:
    """
    見比べで答える問いの評価に行を足した後でも, 足した行のまま, 数字で比べる方法に戻せ
    ることを確かめる関数

    Parameters
    ----------
    reading: Reading
        利用者

    Returns
    ----------
    None
    """
    problem = reading.next()
    numbers = reading.used(problem)[1]
    reading.choose(problem, "eye")
    grow(reading, problem)
    left = dropped_record(added_to(split_evaluation(), "5"), 3)
    (path,) = reading.directory.glob(f"*/{THEME_FILE}")
    record = yaml.safe_load(path.read_text("utf-8"))
    record["evaluations"][-1]["dropped"] = [left.model_dump(mode="json")]
    path.write_text(yaml.safe_dump(record, allow_unicode=True), "utf-8")
    grown = reading.used(problem)[1]
    assert (grown["method"], len(grown["dropped"])) == ("human", 1)
    assert reading.draft(problem)["way"] == {"now": "eye", "numbers": True}
    reading.choose(problem, "numbers")
    used = reading.used(problem)[1]
    names = ("method", "metric", "guards", "name")
    assert [used[name] for name in names] == [numbers[name] for name in names]
    rows = ("data", "set_aside", "dropped")
    assert [used[name] for name in rows] == [grown[name] for name in rows]
    # 数字で測る元の評価に足したものなので, 1 つ目の問いのモデルと比べられる
    (added,) = grown["added"]
    assert used["added"] == [{**added, "evaluation": numbers["id"]}]
    assert reading.draft(problem)["way"] == {"now": "numbers", "numbers": True}
    assert used["id"] not in (numbers["id"], grown["id"])
    # もう一度替えても, 評価は増えない
    count = len(reading.themes()[0]["evaluations"])
    reading.choose(problem, "eye")
    assert reading.used(problem)[1]["id"] == grown["id"]
    reading.choose(problem, "numbers")
    assert reading.used(problem)[1]["id"] == used["id"]
    assert len(reading.themes()[0]["evaluations"]) == count


@pytest.mark.parametrize("name", [None, ADDED])
def test_taken_while_adding(
    separating: Separating, name: Optional[str]
) -> None:
    """
    足す行を書いている間に, 問題のデータから評価に使う行を除き直されていれば断り, もう
    一度足せば測れることを確かめる関数

    Parameters
    ----------
    separating: Separating
        利用者
    name: Optional[str]
        問題のデータに足した列の名前

    Returns
    ----------
    None
    """
    problem = separating.start()
    theme, question, before, added = record_for(separating, problem, FIRST)
    separating.swap(problem, added=name)
    if name is None:
        separating.meter.needs.clear()
    separating.take(problem)
    with pytest.raises(ThemeError) as raised:
        ThemeStore(separating.directory).add_rows(
            theme.id, question, before, added, []
        )
    assert (raised.value.status, raised.value.detail) == (409, CHANGED_ROWS)
    grown = grow(separating, problem, FIRST)
    assert counts_of(grown) == (HELD, COUNT, 0)
    assert "140 行で測りました" in told(separating, problem)[0]


def test_total_of_others(refilling: Refilling) -> None:
    """
    元の評価に別々に行を足した評価があるとき, 入れ直したデータの評価の行を 1 度だけ数え,
    問いの評価の行を分けてもらえないときは, ほかの評価の行を全て数えることを確かめる関
    数

    Parameters
    ----------
    refilling: Refilling
        利用者

    Returns
    ----------
    None
    """
    second = refilling.walk(None)
    refilling.show(1)
    branch = refilling.ready(
        refilling.answer(
            conclusion=None, next_question={"text": "枝", "kind": "usable"}
        )
    )
    refilling.show(1)
    last = refilling.ready(
        refilling.answer(
            conclusion=None,
            next_question={
                "text": "別のもの",
                "kind": "usable",
                "evaluation_choice": "new",
            },
        )
    )
    once = grow(refilling, second)
    other = grow(refilling, branch, range(2000, 2010))
    both = {"added": [once["added"][0], other["added"][0]]}
    refill_all(refilling, last, both, lambda row: row)
    found = refilling.held(last)
    assert (found["rows"], found["total"]) == (150, 150)

    # 推論の段階が答えなければ, 中身で見分けて除くほかの評価の行だけを, 全て数える
    refill_all(refilling, branch, both, lambda row: row)

    async def fail(bundle: str, body: dict[str, Any]) -> dict[str, Any]:
        raise StageError("推論の段階が答えない", 503)

    refilling.widen = refilling.split = fail
    found = refilling.held(branch)
    assert (found["rows"], found["total"]) == (140, 140)


def test_apart_evaluations() -> None:
    """
    テーマから外れた評価でも, その元の評価を重ねて除かず, 足していない評価どうしは組と
    みなさないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    first = split_evaluation()
    once = grown_by(first, "2")
    assert held_evaluations(theme_of(first), once) == []
    twin = first.model_copy(update={"id": "e8"})
    assert is_added_pair(first, once) and is_added_pair(once, first)
    assert not is_added_pair(first, twin)
    # 測り方を人の目に替えただけの組は, 行を足したことにならない
    assert not is_added_pair(
        first, twin.model_copy(update={"method": "human"})
    )
    made = once.set_aside
    assert made is not None
    assert passed_rows(made).evaluation_rows == 100
    # 取り分けた行が 1 行も残っていなければ, 行の数は書かない
    every = made.model_copy(update={"evaluation_rows": 20, "added_rows": 20})
    assert passed_rows(every).evaluation_rows is None


def basis_of(evaluation: Evaluation, line: float) -> Basis:
    """
    答えを確定したときの線と評価の記録を作る関数

    Parameters
    ----------
    evaluation: Evaluation
        評価
    line: float
        使ってよい線

    Returns
    ----------
    basis: Basis
        記録
    """
    question = BasisQuestion(text="使ってよいか", line=line)
    basis = Basis(question=question, evaluation=evaluation)

    return basis


@pytest.mark.parametrize(
    ("line", "conditions", "words"),
    [
        (0.7, "平日", ""),
        (0.6, "平日", "線が 0.6 で、"),
        # いつかを表す形は, 後に続く文につながるように終わりに置く
        (0.7, "週末", "測る条件が「週末」で、"),
    ],
)
def test_decided_words(line: float, conditions: str, words: str) -> None:
    """
    問題の消えた問いの答えが, 行を足す前に確定したものだということを, つながる文で書く
    ことを確かめる関数

    Parameters
    ----------
    line: float
        答えを確定したときの線
    conditions: str
        答えを確定したときの, 測る条件. 今は「平日」
    words: str
        行を足したことのほかに, 変わったことを書く画面の文

    Returns
    ----------
    None
    """
    first = split_evaluation().model_copy(update={"conditions": conditions})
    once = grown_by(first, "2").model_copy(update={"conditions": "平日"})
    theme = theme_of(first, once, uses=(1,))
    question = theme.questions[0]
    question.kind, question.line = "usable", 0.7
    question.conclusions = [
        Conclusion.model_validate(
            {
                **CONCLUSION,
                "version": 1,
                "confirmed_at": "2026-12-20T10:00:00+09:00",
                "basis": basis_of(first, line).model_dump(),
            }
        )
    ]
    text = unkeepable_text(theme, question, {})
    timed = "評価に、後から集めた 20 行を足す前に確定したものです。"
    assert text is not None and text.startswith(f"この答えは、{words}{timed}")
    # 別の評価に替わったときの書き方は, 今までどおり
    question.conclusions[0].basis = basis_of(split_evaluation("e9", "7"), 0.7)
    text = unkeepable_text(theme, question, {})
    assert text is not None and "のときに確定したものです。" in text


def test_refused_words(tmp_path: Path) -> None:
    """
    画像のフォルダの評価では, 断る文でも「行」でなく「件」と書くことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    sorting = Sorting(tmp_path / "studio" / "themes")
    with sorting.client:
        second = sorting.walk(None)
        numbers = range(LATER, LATER + COUNT)
        theme, question, before, added = record_for(sorting, second, numbers)
        store = ThemeStore(sorting.directory)
        store.add_rows(theme.id, question, before, added, [])
        with pytest.raises(ThemeError) as raised:
            store.add_rows(theme.id, question, before, added, [])
        assert raised.value.detail == worded(CHANGED_ROWS, "件")
        after, asked = attached_of(sorting, second)
        grown = after.evaluation(asked.evaluation)
        assert grown is not None
        with pytest.raises(ThemeError) as raised:
            store.add_rows(theme.id, asked, grown, added, [])
        assert raised.value.detail == worded(WRONG_BASE, "件")
        assert "行を" not in raised.value.detail
