"""評価に行を足せない理由と, 足した結果の文のテスト"""

from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

import pytest
import test_answers
from ml_quest.conclusion import NO_LINE
from test_answers import PROBLEM
from test_measures import ACCURACY
from test_period_answers import MAE, Forecasting
from test_theme_first import Starting
from test_theme_sides import Siding
from test_theme_trials import Trying

from ml_studio.theme_candidates import MEASURE_REST, PICK_AHEAD, PICK_LINED
from ml_studio.theme_dropped import cleared_records
from ml_studio.theme_first import Looked
from ml_studio.theme_item_words import (
    COLUMNS_FIRST,
    DECIDED,
    DESCRIBED,
    KEYS_BEFORE,
    LEARN_THAT,
    LEARN_THIS,
    LEAVES_MODELS,
    LEFT_AGAIN,
    LEFT_LEARN,
    LEFT_MODELS,
    LOST_BUNDLE,
    MODELS,
    NO_KEYS_BEFORE,
    NOT_HELD,
    NOT_MEASURED,
    OTHER_CAUSE,
    OTHER_CHOICE,
    OTHER_METHOD,
    OTHER_READING,
    OTHER_SPLIT,
    OTHER_TRAINED,
    PARTED_ONLY,
    PERIOD_ONLY,
    PLACES,
    REMAKE_THAT,
    REMAKE_THIS,
    SEPARATE_THAT,
    SEPARATE_THIS,
    SIDES_ONLY,
    TRIALS_ONLY,
    Before,
    Compared,
    answer_reason,
    choice_reason,
    is_same_choice,
    items_view,
    kind_reason,
    left_counts,
    left_views,
    lost_reason,
    models_note,
    outcome_view,
    read_outcome,
    split_reason,
    told_reason,
)
from ml_studio.theme_items import named_model
from ml_studio.theme_measures import Standing
from ml_studio.theme_period import PERIOD_METHOD
from ml_studio.theme_records import Added, Dropped, EvaluationData
from ml_studio.theme_results import (
    NO_RESULT,
    NO_RESULT_NEXT,
    Choices,
    Measured,
    Source,
)
from ml_studio.theme_rows import TAKE_AGAIN
from ml_studio.theme_units import ITEMS, ROWS, worded

# 言い切れない理由と, 次にすることの文
UNSURE = {"reason": "幅が線をまたいでいます。", "next": "行を足します。"}

# 測れた結果. 学習に使った行を見分けられている
REPLY = {
    "measurement": {"learned_checked": True},
    "answer": {
        "missing": ["測る件数を増やすと、はっきりすることがあります。"]
    },
}

# 推論の段階が返す直し方の文
TRAINED = "学習のときのままのデータを選んでください。"
SPLIT = "評価に使う{}を取り分け直してください。"
UNRECORDED = "学習に使った{}の記録がありません。"


def before_of(
    reply: Optional[dict[str, Any]] = None,
    undecided: Optional[dict[str, Any]] = None,
    left: tuple[Any, ...] = (),
    unit: str = "行",
    measured: Optional[Measured] = None,
    **extra: Any,
) -> Before:
    """
    足す前に測って分かったことを作る関数

    Parameters
    ----------
    reply: Optional[dict[str, Any]] = None
        測る API の返事. None なら REPLY
    undecided: Optional[dict[str, Any]] = None
        言い切れない理由. 言い切れるなら None
    left: tuple[Any, ...] = ()
        外れた記録
    unit: str = "行"
        数え方
    measured: Optional[Measured] = None
        測った結果. None なら reply から作る
    **extra: Any
        上書きする項目. unmeasured が真なら測った結果を無しにする

    Returns
    ----------
    before: Before
        測って分かったこと
    """
    found = measured or Measured(reply or REPLY)
    unmeasured = extra.pop("unmeasured", False)
    standing = Standing(
        None if unmeasured else found,
        Choices(("good",), undecided, "", False, None),
        None,
        False,
    )
    before = Before(
        None,
        Source({"id": "result-1"}, False, False),
        "fixed",
        None,
        False,
        unit,
        Looked(standing, None, None),
        left,
    )

    return before._replace(**extra)


def dropped(count: Optional[int], digest: str = "d-1") -> Any:
    """
    外れた記録の代わりを作る関数

    Parameters
    ----------
    count: Optional[int]
        入っていない行の数
    digest: str = "d-1"
        足したデータの中身の値

    Returns
    ----------
    record: Any
        Dropped と同じ名前の項目を持つもの
    """
    added = SimpleNamespace(
        source=EvaluationData(source="/data/later.csv"),
        source_digest=digest,
        key_columns=["id"],
    )

    return SimpleNamespace(missing=count, added=added)


@pytest.mark.parametrize("unit", ["行", "件"])
def test_kind_reason(unit: str) -> None:
    """
    評価用の行で測らない問いの種類ごとに, 足せない理由が, データの数え方に合わせた文で出
    ることを確かめる関数

    Parameters
    ----------
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    None
    """
    source = Source({"id": "result-1"}, False, False)
    parted, empty = [
        source._replace(parted=True),
        source._replace(result=None),
    ]
    trials, sides = [
        Measured(None, trials={"state": "waiting"}),
        Measured(None, sides={"state": "waiting"}),
    ]
    lost = "測れない理由。"
    cases: list[tuple[dict[str, Any], Optional[str]]] = [
        ({}, None),
        ({"policy": True}, TRIALS_ONLY),
        ({"measured": trials}, TRIALS_ONLY),
        ({"measured": sides, "method": "human"}, SIDES_ONLY),
        ({"source": parted, "unmeasured": True}, PARTED_ONLY),
        ({"method": PERIOD_METHOD}, PERIOD_ONLY),
        (
            {"method": "human", "unmeasured": True},
            OTHER_METHOD.format("人の目"),
        ),
        (
            {"source": empty, "unmeasured": True},
            NOT_HELD.format(NO_RESULT + NO_RESULT_NEXT),
        ),
        (
            {"unmatched": "除けませんでした。", "unmeasured": True},
            NOT_HELD.format("除けませんでした。"),
        ),
        ({"unmeasured": True}, NOT_HELD.format("")),
        ({"measured": Measured(None, lost)}, NOT_MEASURED.format(lost)),
    ]
    for extra, reason in cases:
        found = kind_reason(before_of(unit=unit, **extra))
        # 方策と新しい期間の問いは, いつも同じ数え方
        if reason not in (None, TRIALS_ONLY, PERIOD_ONLY):
            reason = worded(str(reason), unit)
        assert found == reason, extra


def test_answer_reason() -> None:
    """
    言い切れていない答えのうち, 行を増やせばはっきりするものにだけ足せることを確かめる関
    数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    unsure = before_of(undecided=UNSURE)
    assert answer_reason(unsure, "usable") is None
    assert answer_reason(unsure, "choose") is None
    # どうなっているかの問いは, いつでも確定できる
    assert answer_reason(unsure, "describe") == DESCRIBED
    assert answer_reason(before_of(), "usable") == DECIDED

    other = OTHER_CAUSE.format("幅が線をまたいでいます。行を足します。")
    for word in (NO_LINE, PICK_AHEAD, MEASURE_REST, PICK_LINED):
        reply = {**REPLY, "answer": {"missing": [word]}}
        before = before_of(reply, UNSURE)
        assert answer_reason(before, "usable") == other
    # 答えが出ていなければ, 言い切れない理由は推論の結果の判定なので, 足しても変わらない
    silent = before_of({**REPLY, "answer": None}, UNSURE)
    assert answer_reason(silent, "choose") == other
    # 学習に使った行を見分けられないモデルは, 行を増やしても選べない
    unchecked = {**REPLY, "measurement": {"learned_checked": None}}
    for reply in (unchecked, {**REPLY, "previous_untraced": True}):
        before = before_of(reply, UNSURE)
        assert answer_reason(before, "choose") == other
        assert answer_reason(before, "usable") is None
    # 違う分け方で学習したモデルの行を見分けられなければ, 言い切れているとは言わない
    apart = before_of(unchecked, apart=("this",))
    assert answer_reason(apart, "usable") == split_reason(apart)
    for before in (before_of(apart=("this",)), before_of(unchecked)):
        assert answer_reason(before, "usable") == DECIDED


def test_left_reason() -> None:
    """
    外れた行があれば, 足せない理由に, 同じデータを足し直せることが続き, 学習し直すと評価
    の行を取り直す問いでだけ, 学習し直す道も続くことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    left = (dropped(30), dropped(None, "d-2"), dropped(0, "d-3"))
    again = LEFT_AGAIN.format(30, "later.csv")
    before = before_of(left=left)
    assert answer_reason(before, "usable") == DECIDED + again + LEFT_LEARN
    kept = before._replace(retakes=False)
    assert answer_reason(kept, "usable") == DECIDED + again
    assert answer_reason(kept, "describe") == DESCRIBED + again
    # 行の話をしない記録だけなら, 続けない
    quiet = before_of(left=left[1:])
    assert answer_reason(quiet, "usable") == DECIDED
    # 行の外れている, 同じ中身のデータの記録だけを足し直せる
    names = ("d-1", "d-2", "d-3", None)
    assert [before.left_from(name) for name in names] == [
        [left[0].added],
        [],
        [],
        [],
    ]
    view = items_view(before, "usable")
    assert view == {
        "reason": DECIDED + again + LEFT_LEARN,
        "left": [
            {
                "data": left[0].added.source.model_dump(),
                "key_columns": ["id"],
                "count": 30,
                "digest": "d-1",
            }
        ],
        "notes": [],
    }


def test_same_choice() -> None:
    """
    外れた行を足し直せるのが, 足したときと同じ列 (並びは問わない) と同じ読み方のときだけ
    で, 違えば, 足したときの選び方を伝えることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    source = EvaluationData(
        source="/data/later.csv", loader="csv", options={"sep": ","}
    )
    moved = source.model_copy(update={"source": "/data/moved.csv"})
    added = Added.model_construct(
        source=source, key_columns=["人", "日"], data=source
    )
    bare = added.model_copy(update={"key_columns": []})
    others = [
        source.model_copy(update={"options": {"sep": ";"}}),
        source.model_copy(update={"loader": "tsv"}),
        source.model_copy(update={"options": {}}),
    ]
    # 置き場所だけが違う同じ中身のデータと, 並びの違う列は同じ
    for data in (source, moved):
        assert is_same_choice(added, data, ["日", "人"])
        assert is_same_choice(bare, data, [])
    for data in others:
        assert not is_same_choice(added, data, ["人", "日"])
        assert choice_reason(added, ["日", "人"]) == (
            OTHER_CHOICE + OTHER_READING
        )
    for keys in ([], ["人"], ["人", "日", "店"]):
        assert not is_same_choice(added, source, keys)
        reason = choice_reason(added, keys)
        assert reason == OTHER_CHOICE + KEYS_BEFORE.format("人、日")
    assert not is_same_choice(bare, source, ["人"])
    assert choice_reason(bare, ["人"]) == OTHER_CHOICE + NO_KEYS_BEFORE


@pytest.mark.parametrize("suffix", ["_mask", "_m"])
def test_moved_masks(suffix: str) -> None:
    """
    画像と離れた領域のフォルダを移しても同じ選び方とし, 領域の名前の終わりが違えば, 違う
    選び方とすることを確かめる関数

    Parameters
    ----------
    suffix: str
        足すときに選んだ, 領域の名前の終わり

    Returns
    ----------
    None
    """
    before, now = [
        EvaluationData(
            source=f"/{place}/cells",
            options={"masks": f"/{place}/marks", "mask_suffix": end},
        )
        for place, end in (("data", "_mask"), ("archive", suffix))
    ]
    added = Added.model_construct(source=before, key_columns=[], data=before)
    assert is_same_choice(added, now, []) is (suffix == "_mask")


def test_apart_notes() -> None:
    """
    確かめられないので外す候補を, 足せるときと, 外れた行を足し直せるときにだけ, 足す前に
    伝え, 多ければ 1 つの文に数だけを書くことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    view = {
        "rows": [
            {"result": "r-1", "name": "深い木"},
            {"result": None, "name": "前のモデル"},
        ],
        "left": [
            {"result": "r-2", "name": "浅い木"},
            {"result": "r-3", "name": "広い木"},
        ],
    }
    lineup = {"view": view, "apart": ["r-3"]}
    measured = Measured(REPLY, lineup=lineup)
    note = LEAVES_MODELS.format("「広い木」")
    for undecided, left, notes in (
        (UNSURE, (), [note]),
        (None, (dropped(30),), [note]),
        (None, (), []),
        # 行の外れていない記録は, 足し直せない
        (None, (dropped(None),), []),
    ):
        before = before_of(None, undecided, left, measured=measured)
        assert items_view(before, "usable")["notes"] == notes
    alone = before_of(undecided=UNSURE)
    assert items_view(alone, "usable")["notes"] == []

    names = ["甲", "行", "丙", "丁", "戊"]
    assert models_note(LEFT_MODELS, [], ROWS) == []
    for count, told in (
        (1, "「甲」"),
        (3, "「甲」と「行」と「丙」"),
        (4, "「甲」と「行」と「丙」と、ほか 1 個のモデル"),
        (5, "「甲」と「行」と「丙」と、ほか 2 個のモデル"),
    ):
        words = LEFT_MODELS.format(told)
        assert models_note(LEFT_MODELS, names[:count], ROWS) == [words]
    # 画像の課題では「行」と書かない. モデルの名前は替えない
    (words,) = models_note(LEFT_MODELS, names[:2], ITEMS)
    assert words.count("行") == 1 and "「行」" in words


def test_split_reason() -> None:
    """
    選んだモデルと前のモデルが, 今の評価とは違う分け方で学習したものなら, 当てはまるもの
    を全て挙げ, 言い切れない理由の次に出して, 足し直しの案内の代わりにすることを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    this, previous = MODELS["this"], MODELS["previous"]
    cases = [
        (("this",), OTHER_SPLIT.format(this) + LEARN_THIS),
        (("previous",), OTHER_SPLIT.format(previous) + TAKE_AGAIN),
        (
            ("this", "previous"),
            OTHER_SPLIT.format(f"{this}と、{previous}")
            + LEARN_THIS
            + TAKE_AGAIN,
        ),
    ]
    left = (dropped(30),)
    for apart, reason in cases:
        unsure = before_of(undecided=UNSURE, apart=apart)
        assert split_reason(unsure) == reason
        assert items_view(unsure, "usable")["reason"] == reason
        sure = before_of(apart=apart)
        assert items_view(sure, "usable")["reason"] == DECIDED
        # 足し直せると案内してから断らない
        lost = before_of(left=left, apart=apart)
        assert items_view(lost, "usable")["reason"] == DECIDED + reason
    assert split_reason(before_of()) is None
    counted = split_reason(before_of(unit="件", apart=("this",)))
    assert counted and "評価用のデータを取り分けた" in counted


def compared(problem: str, place: str, other: bool = False) -> Compared:
    """
    比べるモデルを作る関数

    Parameters
    ----------
    problem: str
        モデルを作った問題の識別子
    place: str
        PLACES の鍵
    other: bool = False
        答えに選んでいない候補か

    Returns
    ----------
    model: Compared
        モデル
    """
    data = EvaluationData(source="/data/x.csv")

    return Compared(problem, "result-1", "b-1", data, "d", place, other)


@pytest.mark.parametrize("unit", ["行", "件"])
def test_told_reason(unit: str) -> None:
    """
    推論の段階の直し方が, どのモデルのことでも, ML-Studio でできることに替わり, 知らない
    文はそのまま残り, 使う人が見たことの無いファイルの名前は出ないことを確かめる関数

    Parameters
    ----------
    unit: str
        評価に使うデータの数え方

    Returns
    ----------
    None
    """
    split, unrecorded = SPLIT.format(unit), UNRECORDED.format(unit)
    cases = [
        (compared("p", "this"), "q", LEARN_THIS, SEPARATE_THIS),
        # 評価の行を取り分けた問題は, 推論し直すと行も取り直す
        (compared("p", "this"), "p", LEARN_THIS, LEARN_THIS),
        (compared("p", "previous"), "q", LEARN_THAT, SEPARATE_THAT),
        (compared("p", "previous"), "p", TAKE_AGAIN, TAKE_AGAIN),
        (compared("p", "divider"), "p", TAKE_AGAIN, TAKE_AGAIN),
    ]
    for model, divider, learn, separate in cases:
        name = worded(PLACES[model.place], unit)
        fixes = [
            worded(words, unit).format(name) for words in (learn, separate)
        ]
        # 取り分けた残りの行と合わなければ, 学習に渡したデータは変わっておらず, 分け方が
        # 違う
        words = OTHER_SPLIT if model.problem == divider else OTHER_TRAINED
        fact = worded(words, unit).format(
            worded(MODELS[model.place], unit), name
        )
        told = told_reason(
            f"データ (x.csv) が。{TRAINED}", model, divider, unit
        )
        assert told == fact + fixes[0]
        told = told_reason(f"前 (x.csv)。{split}", model, divider, unit)
        assert told == f"前。{fixes[1]}"
        told = told_reason(unrecorded, model, divider, unit)
        assert told == f"{unrecorded}{fixes[0]}"
        assert told_reason("別の文。", model, divider, unit) == "別の文。"


def test_lost_reason() -> None:
    """
    推論パッケージの残っていないモデルの直し方が, どのモデルかで変わることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    this = (LOST_BUNDLE + REMAKE_THIS).format("この問題")
    assert lost_reason("this", "行") == this
    previous = (LOST_BUNDLE + REMAKE_THAT).format("前の問題", "前の問題")
    assert lost_reason("previous", "行") == previous
    divider = lost_reason("divider", "件")
    assert "評価用のデータを取り分けた問題のモデル" in divider


def test_left_views() -> None:
    """
    足さなかった理由が決まった順で並び, 知らない名前でも数が出て, 数でないものと 0 は出
    ないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    body = {
        "left_out": {
            "strange": 4,
            "failed": 2,
            "learned": 3,
            "rest": 0,
            "repeated": "多い",
        }
    }
    counts = left_counts(body)
    assert counts == {"strange": 4, "failed": 2, "learned": 3}
    views = left_views(counts, "件")
    assert [(item["name"], item["count"]) for item in views] == [
        ("learned", 3),
        ("failed", 2),
        ("strange", 4),
    ]
    assert views[0]["text"] == "どれかのモデルが学習に使ったデータ"
    assert views[2]["text"] == "ほかの理由で足さなかったデータ（strange）"
    assert left_counts({"left_out": None}) == {}


def test_read_outcome() -> None:
    """
    足せなかった返事に足した数が入っていても, 足していないと伝えることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    body = {"added": 3, "given": 5, "before": 10}
    view = outcome_view(read_outcome(body, "行", "理由。"), "r")
    assert (view["added"], view["before"], view["after"]) == (0, 10, 10)
    view = outcome_view(read_outcome(body, "行"), "r")
    assert (view["added"], view["given"], view["after"]) == (3, 5, 13)


def test_named_model() -> None:
    """
    理由の文の中の名前から, 1 つに決まるモデルだけを見つけることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    models = [compared("p", "this"), compared("q", "previous")]
    names = ["新しい予測", "予測"]
    found = named_model("モデル「予測」が違います。", names, models)
    assert found == models[1]
    both = "モデル「新しい予測」とモデル「予測」が違います。"
    assert named_model(both, names, models) is None
    assert named_model("データが違います。", names, models) is None


def test_cleared_records() -> None:
    """
    同じ中身のデータの記録だけ, 入っていない行を 0 にし, 行の話をしない記録は変えないこ
    とを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    records = [
        Dropped.model_construct(
            added=Added.model_construct(source_digest=digest), missing=count
        )
        for digest, count in (("a", 3), ("b", 4), ("a", None))
    ]
    cleared = cleared_records(records, "a")
    assert [item.missing for item in cleared] == [0, 4, None]


@pytest.mark.parametrize("kind", ["sides", "trials", "period", "parted"])
def test_other_kinds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """
    評価用の行で測らない問いでは, 測った応答にも, 行を足すように頼んだ返事にも, 同じ理由
    が出て, 推論の段階に頼まないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        問題の設定を替えるもの
    kind: str
        問いの種類

    Returns
    ----------
    None
    """
    place = tmp_path / "studio" / "themes"
    data = {
        "data": {**test_answers.HANDOFF["data"], "split": "time"},
        "training": {"metric": "mae", "mode": "min"},
    }
    data["data"]["task"] = "forecasting"
    made, reason = {
        "sides": (Siding, SIDES_ONLY),
        "trials": (Trying, TRIALS_ONLY),
        "period": (Forecasting, PERIOD_ONLY),
        "parted": (Starting, PARTED_ONLY),
    }[kind]
    if kind == "period":
        monkeypatch.setattr(test_answers, "HANDOFF", data)
    user: Any = made(place)
    problem, seen = PROBLEM, {"measurement": None}
    asked: dict[str, Any] = {"kind": "choose"}
    with user.client:
        if kind in ("sides", "trials"):
            problem = user.begin()
            seen = user.seen(problem)
        elif kind == "period":
            asked = {
                "kind": "usable",
                "line": 10,
                "evaluation": user.evaluation(MAE),
            }
            seen = user.first(10)
        else:
            asked["evaluation"] = user.evaluation(ACCURACY)
            user.parts = ["気温", "傘"]
        if kind != "parted":
            told = {"reason": reason, "left": [], "notes": []}
            assert seen["items"] == told
        theme = user.draft(problem)["theme"]
        body = {
            "data": {"source": str(tmp_path / "later.csv")},
            "measurement": seen["measurement"],
            "revision": theme and theme["revision"],
            **asked,
        }
        path = f"/problems/{problem}/evaluation-items"
        found = user.call("POST", path, body)
    assert (found["reason"], found["added"]) == (reason, 0)
    assert COLUMNS_FIRST not in found["reason"]
