"""
2 つのモデルが作ったものを人が見比べた結果から, 問いに答えるモジュール

正解の無い生成と, 作った文の良し悪しを人が決める課題では, 同じ行で測る代わりに, 前
のモデルと新しいモデルが作ったものを人が見比べて選ぶ. 並べて見せるのも, 数えるのも
推論の段階がする. ここは, どの 2 つを何のデータで見比べるかを決め, 数え終えた結果を,
答えの下書きと選べる答えにする

見比べる前に「どれにするか」は答えられない. ほかの問い方では見比べずに確定できる
が, 見比べていないことを答えの限界に必ず残す. 見た人の数のような, 見比べ方の限界
も同じに残す (fixed_limits)
"""

import logging
import re
from collections.abc import Mapping, Sequence
from functools import cache
from typing import Any, NamedTuple, Optional, TypeVar

from ml_provide.image_ranges import DOUBTFUL, GUESSED
from ml_provide.side_by_side import (
    ADDED,
    ALIKE,
    ALIKE_PART,
    CHANGED,
    FEW_PAIRS,
    MISSING,
    MOST_ROUNDS,
    NOT_MADE,
    ONE_PERSON,
    ONLY_DIFFERENT,
    ROUND_PAIRS,
    SAME,
)
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, dicts, is_identifier, text
from ml_studio.theme_added import unfit_left
from ml_studio.theme_drafts import (
    Settings,
    is_unmeasured,
    mapping,
    read_settings,
)
from ml_studio.theme_looks import (
    LOOKS_KEY,
    Spread,
    counted_looks,
    is_chosen,
    is_looked,
    width_text,
)
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    EYE_METRIC,
    MAX_TEXT_CHARS,
    ConclusionDraft,
    Evaluation,
    previous_question,
)
from ml_studio.theme_rejudge import rejudged_choice
from ml_studio.theme_reports import CHOICE_HEADS, NEW_NAME, PREVIOUS_NAME
from ml_studio.theme_results import (
    Choices,
    Measured,
    Source,
    choices_of,
    used_evaluation,
)
from ml_studio.theme_rows import NO_BUNDLE, Unmatched, answer_bundle
from ml_studio.theme_store import Attached, ThemeError
from ml_studio.theme_trials import (
    TRIAL_LIMITS,
    UNCHECKED_LINE,
    trial_limits,
)
from ml_studio.theme_units import evaluation_unit
from ml_studio.theme_ways import (
    GOAL_UNCHECKED,
    LINE_UNCHECKED,
    TEXT,
    unchecked_goals,
)
from ml_studio.theme_widths import gap_view, widened_gap

LOGGER = logging.getLogger(__name__)

# 見比べられる出力の形と, 推論パッケージの種類 (推論の段階の値)
SIDED_FORM = "image"
SIDED_KIND = "noise"

# 見比べられる推論パッケージの種類から, 出力の形
SIDED_FORMS = {SIDED_KIND: SIDED_FORM, TEXT: TEXT}

# 推論の段階の中の, 見比べる画面のパスの頭 (API のパスも同じ)
SIDES_PATH = "/side-by-side"

# 見比べを始めるのを待つ秒数の上限. 出力は裏で作るが, 2 つの推論パッケージを開く
# ので, 初めは時間がかかる
START_SECONDS = 60.0

# 見比べの様子のうち, 推論の段階に記録が無いもの (ほかは推論の段階の値)
NOT_STARTED = "none"

# 見比べた結果の呼び方 (「...から下書きを入れました」のように続ける)
SIDED_NAME = "見比べた結果"

# 見比べられない理由の文
LOST_NEW = (
    "新しいモデルの推論パッケージが残っていません。推論の段階で登録し直して推論"
    "すると、見比べられます。"
)
LOST_OTHER = (
    "前のモデルの推論パッケージが残っていません。前の問題の推論の段階で登録し直して"
    "推論し、前の問いの答えを確定し直すと、見比べられます。"
)
UNREAD_OTHER = "前のモデルの推論パッケージを読めませんでした。"
NOT_SIDED = "この問いでは、2 つのモデルが作ったものを見比べられません。"
REMADE = (
    "見比べを始めた後に、{}の推論パッケージが作り直されました。前の見比べは使えない"
    "ので、もう一度見比べてください。"
)
CHANGED_DATA = (
    "見比べを始めた後に、評価に使うデータの中身が変わりました。前の見比べは使えな"
    "いので、もう一度見比べてください。"
)
UNREAD_COUNT = "見比べた結果を読めませんでした。しばらくしてから、画面を開き直してください。"

# 「どれにするか」にまだ答えられない理由と, 次にすることの文
UNCOMPARED = "2 つのモデルが作ったものを、まだ見比べ終えていません。"
COMPARE_FIRST = "見比べ終えると、数えた結果と答えの下書きが入ります。"
UNCLEAR = "{} 組を見比べても、どちらが良いかはまだ分かりません。"
ADD_PAIRS = "見比べた結果の画面で、組を 1 度だけ足せます。"

# 見比べずに確定した答えの限界に, 必ず残す文
NOT_COMPARED = "前のモデルが作ったものとは見比べていません。"

# 見比べの様子から限界に入れる文の全て. 今の様子に合わないものは, 前の答えに
# 残っていても当てはまらない
SIDED_LIMITS = (
    NOT_COMPARED,
    ONE_PERSON,
    GUESSED,
    DOUBTFUL,
    NOT_MADE.format(count=ROUND_PAIRS),
    *(
        ADDED.format(count=ROUND_PAIRS, added=ROUND_PAIRS * added)
        for added in range(1, MOST_ROUNDS)
    ),
)

# 数えた結果の文. 初めの文は, 組の数と, 選んだ組の数
COUNT_TEXT = (
    "{} 組を見比べて、新しいモデルが {} 組、前のモデルが {} 組、同じくらいが {} 組"
    "でした。"
)
RESULT_TEXTS = {
    "first": "新しいモデルのほうが良いと言えます。",
    "second": "前のモデルのほうが良いと言えます。",
    "same": "どちらを選んでも変わりません。",
}
UNCLEAR_TEXT = "どちらが良いかは、まだ分かりません。"
GAP_TEXT = "選ばれた割合の差（{} − {}）は {} ポイント（{}〜{}）で、幅は 90% 信頼区間です。"
# (行を足して測り直したときは, 後ろに幅の決め方の文が続く)
GAP_LOOKED = "選ばれた割合の差（{} − {}）は {} ポイント（{}〜{}）です。"
# (同じ出力だった件を外した分だけ, 差が大きく見えるため)
PART_TEXT = "違った件だけで数えた、"
SAME_NAME = "同じくらい"

# 確定するときに, 人が見ていた見比べの結果と違うときの文
CHANGED_SIDES = (
    "画面を開いた後に、見比べた結果が変わりました。画面を開き直して、今の結果を見て"
    "から答えを確定してください。"
)

# 測る API に渡す問い. 見比べた数から決める答えは, 問い方が何でも「どちらが良いか」
# だけなので, いつもこの問いで聞く
SIDED_QUESTION: dict[str, Any] = {
    "text": "新しいモデルに替えるか",
    "kind": "choose",
    "evaluation": {
        "name": EYE_METRIC["name"],
        "method": "human",
        "metric": {**EYE_METRIC, "form": "rate"},
    },
}

# 限界を足す結論の型 (送られた形のまま返す)
Draft = TypeVar("Draft", bound=ConclusionDraft)


# 見比べる 2 つの推論パッケージ. 無くて見比べられなければ None で, lost に理由.
# data は 2 つのモデルに渡す評価のデータ (推論の段階に渡す source と options. 入力の
# 要らないモデルでは None), goals は見比べでは確かめていない目標の文
class Pair(NamedTuple):
    bundle: Optional[str]
    other: Optional[str]
    lost: Optional[str] = None
    data: Optional[dict[str, Any]] = None
    goals: tuple[str, ...] = ()


def is_sided(attached: Optional[Attached], source: Source) -> bool:
    """
    2 つのモデルが作ったものを見比べられるかもしれない問いかを返す関数

    Parameters
    ----------
    attached: Optional[Attached]
        問題の付いたテーマと問い. まだ付いていなければ None
    source: Source
        答えの元にするもの

    Returns
    ----------
    sided: bool
        人の目で見る評価を使い, 前のモデルがあり, ノイズから作った結果か, 評価の
        データと文から作った結果があれば True. 出力の形は, 結果の中身を読むまで
        分からない
    """
    if attached is None or source.result is None or source.parted:
        return False
    stored, question = attached
    used = used_evaluation(stored, question)
    kind = source.result.get("kind")
    sided = (
        stored.theme is not None
        and used is not None
        and used.method == "human"
        and (kind == SIDED_KIND or (kind == TEXT and used.data is not None))
        and previous_question(stored.theme, question) is not None
    )

    return sided


def is_eyed(settings: Settings, source: Source) -> bool:
    """
    次の問いで, 2 つのモデルが作ったものを見比べて答えられる問題かを返す関数

    条件から画像を作る問題は, 設定ではノイズから作る問題と見分けられないので,
    推論の結果の種類も見る

    Parameters
    ----------
    settings: Settings
        問題の設定
    source: Source
        答えの元にするもの

    Returns
    ----------
    eyed: bool
        ノイズから画像を作った結果があれば True
    """
    part = mapping(settings.handoff.get("part"))
    eyed = (
        is_unmeasured(settings.handoff)
        and part.get("target_kind") == SIDED_FORM
        and source.result is not None
        and not source.parted
        and source.result.get("kind") == SIDED_KIND
    )

    return eyed


def points(value: float) -> str:
    """
    割合の差を, 符号の付いたポイントの文字にする関数

    Parameters
    ----------
    value: float
        割合の差 (-1 から 1)

    Returns
    ----------
    shown: str
        整数のポイント. 0 には符号を付けない
    """
    rounded = round(value * 100)
    shown = f"{rounded:+d}" if rounded else "0"

    return shown


def gap_sentence(
    gap: Mapping[str, Any], part: bool = False, width: str = ""
) -> str:
    """
    選ばれた割合の差の文を作る関数

    Parameters
    ----------
    gap: Mapping[str, Any]
        測る API の gap (値は 新しいモデル - 前のモデル)
    part: bool = False
        2 つのモデルの出力が違った件だけで数えたか
    width: str = ""
        幅を広げたときの, 幅の決め方の文. 広げていなければ空

    Returns
    ----------
    sentence: str
        差と幅の文. 値か幅が無いか, 全ての組が同じくらいで幅の無いときは空
    """
    value, low, high = (gap.get(key) for key in ("value", "low", "high"))
    if value is None or low is None or high is None or low == high:
        return ""
    sentence = (GAP_LOOKED + width if width else GAP_TEXT).format(
        NEW_NAME, PREVIOUS_NAME, points(value), points(low), points(high)
    )
    sentence = PART_TEXT + sentence if part else sentence

    return sentence


def count_sentence(sides: Mapping[str, Any]) -> str:
    """
    見比べた組を数えた文を作る関数

    Parameters
    ----------
    sides: Mapping[str, Any]
        数え終えた sides_view の値

    Returns
    ----------
    sentence: str
        組の数と, どちらを何組選んだか. 2 つのモデルの出力が同じだった件を外した
        なら, そのことから始める
    """
    counts = [row["count"] for row in sides["rows"]]
    counted = COUNT_TEXT.format(sides["total"], *counts)
    sentence = f"{sides['alike']}{counted}"

    return sentence


def result_sentence(reply: Mapping[str, Any]) -> str:
    """
    見比べた数から, どちらが良いと言えるかの文を作る関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    sentence: str
        言えること. 言い切れなければ, まだ分からないこと
    """
    found = str(mapping(reply.get("answer")).get("answer"))
    sentence = RESULT_TEXTS.get(found, UNCLEAR_TEXT)

    return sentence


def sided_draft(measured: Measured, kind: str) -> str:
    """
    見比べた結果から, 答えの下書きを作る関数

    Parameters
    ----------
    measured: Measured
        数え終えた見比べの結果
    kind: str
        問い方

    Returns
    ----------
    draft: str
        「どれにするか」では選ぶモデル, ほかの問い方ではどちらが良いと言えるか
        と, 数えた結果
    """
    reply = mapping(measured.reply)
    found = str(mapping(reply.get("answer")).get("answer"))
    result = result_sentence(reply)
    head = CHOICE_HEADS.get(found, result) if kind == "choose" else result
    draft = f"{head}{count_sentence(mapping(measured.sides))}"

    return draft


def preferred(reply: Mapping[str, Any]) -> str:
    """
    見比べた数から, どちらのモデルのほうが良いと言えるかを返す関数

    Parameters
    ----------
    reply: Mapping[str, Any]
        測る API の返事

    Returns
    ----------
    chosen: str
        first (新しいモデル), second (前のモデル), same, unknown のどれか
    """
    chosen = text(mapping(reply.get("answer")).get("answer")) or "unknown"

    return chosen


def sided_choices(
    source: Source, method: Optional[str], measured: Measured, kind: str
) -> Choices:
    """
    見比べて答える問いの, 選べる答えと言い切れない理由を決める関数

    見比べた数から言えるのは, どちらが良いかだけで, 使ってよいかは言えない.
    「どれにするか」のほかは, 見比べない問いと同じに, 見た本人が決める

    Parameters
    ----------
    source: Source
        答えの元にするもの
    method: Optional[str]
        評価の測り方. 評価が無ければ None
    measured: Measured
        見比べた結果か, まだ無いこと
    kind: str
        問い方

    Returns
    ----------
    choices: Choices
        「どれにするか」では, 見比べ終えてどちらが良いか分かるまで, 言い切れない
        理由. ほかは choices_of の値
    """
    if kind != "choose":
        return choices_of(source, method)
    undecided: dict[str, Optional[str]] = {"path": None}
    if measured.reply is None:
        lost = measured.reason
        undecided["reason"] = lost or UNCOMPARED
        undecided["next"] = "" if lost else COMPARE_FIRST
        return Choices((), undecided, "", False, None)
    if mapping(measured.reply.get("answer")).get("answer") in RESULT_TEXTS:
        return Choices((), None, "", False, None)
    sides = mapping(measured.sides)
    undecided["reason"] = UNCLEAR.format(sides["total"])
    undecided["next"] = ADD_PAIRS if sides["can_add"] else ""
    choices = Choices((), undecided, "", False, None)

    return choices


def sided_evidence(measured: Measured, problem: str) -> dict[str, Any]:
    """
    見比べた結果を, 根拠の下書きにする関数

    見比べの記録が消えても読めるように, 数えた結果と差を全て文に残す

    Parameters
    ----------
    measured: Measured
        数え終えた見比べの結果
    problem: str
        新しいモデルを作った問題の識別子

    Returns
    ----------
    evidence: dict[str, Any]
        theme_drafts の evidence_draft と同じ項目
    """
    measurement = mapping(mapping(measured.reply).get("measurement"))
    sides = mapping(measured.sides)
    words = count_sentence(sides) + sides["gap"]
    evidence = {
        "kind": "measurement",
        "id": measurement["id"],
        "problem": problem,
        "text": words[:MAX_TEXT_CHARS],
        "name": SIDED_NAME,
        "created_at": measurement.get("measured_at"),
        "path": None,
    }

    return evidence


def fixed_limits(
    measured: Optional[Measured],
    unchecked: Optional[bool] = None,
    looked: Sequence[str] = (),
) -> list[str]:
    """
    確定する答えの限界に, 必ず残す文を返す関数

    Parameters
    ----------
    measured: Optional[Measured]
        今の結果. 測らない問いでは None
    unchecked: Optional[bool] = None
        方策の問題で, 線に届いているかを確かめていないか. 方策の問題でなければ None
    looked: Sequence[str] = ()
        評価に行を足したことについて, 必ず残す文 (Standing の looked)

    Returns
    ----------
    limits: list[str]
        見比べて答える問いで, 見比べていなければそのこと, 見比べたら見た人の数と
        組を足したこと. 方策を動かして比べる問いでは trial_limits の値. 線を確かめて
        いなければそのこと. どの問いでも, 終わりに looked
    """
    lined = [UNCHECKED_LINE] if unchecked else []
    if measured is not None and measured.trials is not None:
        return [*trial_limits(measured), *lined, *looked]
    if measured is None or measured.sides is None:
        return [*lined, *looked]
    limits = (
        [NOT_COMPARED]
        if measured.reply is None
        else [str(limit) for limit in measured.sides["limits"]]
    )

    return [*limits, *looked]


@cache
def sided_patterns() -> tuple[re.Pattern[str], ...]:
    """
    見比べの様子から限界に入れる文のうち, 数や目標が入るものの形を返す関数

    Parameters
    ----------
    None

    Returns
    ----------
    patterns: tuple[re.Pattern[str], ...]
        文の形. 数や目標の所は, 何が入っていても当てはまる
    """
    # PyTorch を読むので, 使うときに読む
    from ml_provide.side_by_side_texts import FAILED, UNCHECKED

    texts = (
        FEW_PAIRS,
        ALIKE + ONLY_DIFFERENT,
        ALIKE_PART + ONLY_DIFFERENT,
        UNCHECKED,
        FAILED,
        ADDED,
        NOT_MADE,
        GOAL_UNCHECKED,
        LINE_UNCHECKED,
    )
    patterns = tuple(
        re.compile(".+".join(map(re.escape, re.split(r"\{\w*\}", text))))
        for text in texts
    )

    return patterns


def unfit_limits(
    measured: Optional[Measured],
    unchecked: Optional[bool] = None,
    written: Sequence[str] = (),
    looked: Sequence[str] = (),
    gone: Sequence[str] = (),
) -> list[str]:
    """
    前の答えの限界にあっても, 今は当てはまらない文を返す関数

    Parameters
    ----------
    measured: Optional[Measured]
        今の結果. 測らない問いでは None
    unchecked: Optional[bool] = None
        fixed_limits と同じ
    written: Sequence[str] = ()
        前の答えか, 送られた答えの限界. 件数や目標の入った文は, 数が違っても見比べ
        の文だと分かるように, ここから探す
    looked: Sequence[str] = ()
        fixed_limits と同じ
    gone: Sequence[str] = ()
        外れた行を足したときの, 知らせの文 (Standing の gone)

    Returns
    ----------
    limits: list[str]
        見比べて答える問いで, 今の様子に合わない見比べの文 (見比べ終えていれ
        ば見比べていないこと, 組を足せたなら足せなかったことなど). 方策を動か
        して比べる問いでは, 比べ終えていれば比べていないことと, 範囲を後から決
        めていなければそのこと. どの問いでも, 後から足した行が外れたことの文と, 行を
        足した回数の文と前の問いで比べたモデルの数の文のうち looked に無いものと, gone の
        文
    """
    lined = [UNCHECKED_LINE] if unchecked is False else []
    lined += unfit_left(written, looked)
    lined += [
        limit
        for limit in written
        if (is_looked(limit) or is_chosen(limit)) and limit not in looked
    ]
    lined += [limit for limit in written if limit in gone]
    if measured is None:
        return lined
    if measured.sides is None and measured.trials is None:
        return lined
    fixed = fixed_limits(measured)
    texts = [*(TRIAL_LIMITS if measured.sides is None else SIDED_LIMITS)]
    if measured.sides is not None:
        texts += [
            limit
            for limit in written
            if limit not in texts
            and any(item.fullmatch(limit) for item in sided_patterns())
        ]
    limits = [limit for limit in texts if limit not in fixed] + lined

    return limits


def with_fixed(
    conclusion: Draft,
    measured: Optional[Measured],
    unchecked: Optional[bool] = None,
    looked: Sequence[str] = (),
    gone: Sequence[str] = (),
) -> Draft:
    """
    確定する答えの限界に, 必ず残す文を入れる関数

    前の答えを直して送ると, 見比べていないことや, 組を足せなかったことのよう
    な, 今は当てはまらない文が残っているので外す

    Parameters
    ----------
    conclusion: Draft
        確定する答え
    measured: Optional[Measured]
        今の結果. 測らない問いでは None
    unchecked: Optional[bool] = None
        fixed_limits と同じ
    looked: Sequence[str] = ()
        fixed_limits と同じ
    gone: Sequence[str] = ()
        unfit_limits と同じ

    Returns
    ----------
    fixed: Draft
        足りない文を頭に足し, 当てはまらない文を外した答え
    """
    unfit = unfit_limits(measured, unchecked, conclusion.limits, looked, gone)
    limits = [limit for limit in conclusion.limits if limit not in unfit]
    missing = [
        limit
        for limit in fixed_limits(measured, unchecked, looked)
        if limit not in limits
    ]
    fixed = conclusion.model_copy(update={"limits": [*missing, *limits]})

    return fixed


def sides_view(record: Mapping[str, Any], pair: Pair) -> dict[str, Any]:
    """
    推論の段階の見比べの記録を, 画面に出す形にする関数

    Parameters
    ----------
    record: Mapping[str, Any]
        推論の段階の GET /side-by-side の 1 件. まだ無ければ空
    pair: Pair
        見比べる 2 つ

    Returns
    ----------
    view: dict[str, Any]
        state (NOT_STARTED か, 推論の段階の making, stopped, answering,
        counted), path (推論の段階の中の見比べる画面. まだ無ければ None),
        made (作り終えた組の数), answered (答えた組の数), total (組の数),
        error (作れずに止まった理由), can_add (組を足せるか), rows (数えた結果の
        name と count. 数え終えるまで空), alike (2 つのモデルの出力が同じだった
        件を外したことの文. 無ければ空), headline (言えること) と gap (選ばれた割
        合の差の文. 記録の差は 2 つの並びで向きが変わるので, どちらも Sides.read
        が測る API の返事から入れる), limits (見比べ方の限界と, 数え終えていれ
        ば確かめていない目標), notice (前の見比べを使えない理由. 使えるか, 前の
        見比べが無ければ空)
    """
    pairs = dicts(record.get("pairs"))
    result = mapping(record.get("result"))
    wins = {
        str(model.get("bundle")): model.get("wins")
        for model in dicts(result.get("models"))
    }
    rows = [
        {"name": NEW_NAME, "count": wins.get(str(pair.bundle))},
        {"name": PREVIOUS_NAME, "count": wins.get(str(pair.other))},
        {"name": SAME_NAME, "count": result.get("same")},
    ]
    view = {
        "state": text(record.get("state")) or NOT_STARTED,
        "path": f"{SIDES_PATH}/{record['id']}" if record else None,
        "made": record.get("made") or 0,
        "answered": sum(item.get("choice") is not None for item in pairs),
        "total": len(pairs),
        "error": text(record.get("error")),
        "can_add": result.get("can_add") is True,
        "rows": rows if result else [],
        "alike": text(result.get("alike")) or "",
        "headline": "",
        "gap": "",
        "limits": (
            [*(result.get("limits") or []), *pair.goals] if result else []
        ),
        "notice": "",
    }

    return view


def bundles_now(record: Mapping[str, Any]) -> dict[str, Any]:
    """
    見比べの記録にある 2 つの推論パッケージの, 今の様子を返す関数

    Parameters
    ----------
    record: Mapping[str, Any]
        推論の段階の GET /side-by-side の 1 件

    Returns
    ----------
    states: dict[str, Any]
        推論パッケージの識別子ごとの, bundle_now の値 (中身が, 見比べを始め
        たときと比べて今どうか. SAME, CHANGED, MISSING のどれか)
    """
    states = {
        str(model.get("bundle")): model.get("bundle_now")
        for model in dicts(record.get("models"))
    }

    return states


def same_input(record: Mapping[str, Any], pair: Pair) -> bool:
    """
    見比べの記録が, 今と同じデータを 2 つのモデルに渡したものかを返す関数

    Parameters
    ----------
    record: Mapping[str, Any]
        推論の段階の GET /side-by-side の 1 件
    pair: Pair
        見比べる 2 つ

    Returns
    ----------
    same: bool
        データの場所と読み込みの設定が同じか, 入力の要らないモデルなら True. 中身
        が変わったかは見ない
    """
    data = mapping(record.get("data"))
    given = {
        "source": data.get("source"),
        "options": data.get("options") or None,
    }
    same = given == pair.data if pair.data else not data

    return same


def is_kept(record: Mapping[str, Any]) -> bool:
    """
    見比べの記録の推論パッケージとデータが, 始めたときと同じ中身かを返す関数

    Parameters
    ----------
    record: Mapping[str, Any]
        推論の段階の GET /side-by-side の 1 件

    Returns
    ----------
    kept: bool
        どれも同じなら True
    """
    data = mapping(record.get("data"))
    states = {*bundles_now(record).values(), data.get("now", SAME)}
    kept = states == {SAME}

    return kept


def remade_notice(records: Sequence[Mapping[str, Any]], pair: Pair) -> str:
    """
    前の見比べを使えない理由の文を作る関数

    Parameters
    ----------
    records: Sequence[Mapping[str, Any]]
        2 つの見比べの記録 (新しい順). どれも使えないもの
    pair: Pair
        見比べる 2 つ

    Returns
    ----------
    notice: str
        最後の見比べの後に, どちらのモデルが作り直されたか, データが変わったか.
        前の見比べが無ければ空
    """
    states = bundles_now(records[0]) if records else {}
    names = [
        name
        for bundle, name in (
            (pair.bundle, NEW_NAME),
            (pair.other, PREVIOUS_NAME),
        )
        if states.get(str(bundle)) == CHANGED
    ]
    if names:
        return REMADE.format("と".join(names))
    data = mapping(records[0].get("data")) if records else {}
    notice = CHANGED_DATA if data.get("now") == CHANGED else ""

    return notice


# 見比べる 2 つを決め, 推論の段階から見比べの記録を受け取るもの
class Sides:
    def __init__(self, problems: ThemeProblems):
        self.problems = problems

    async def pair(
        self, attached: Optional[Attached], source: Source
    ) -> Optional[Pair]:
        """
        見比べて答える問いなら, 見比べる 2 つを返す関数

        Parameters
        ----------
        attached: Optional[Attached]
            問題の付いたテーマと問い. まだ付いていなければ None
        source: Source
            答えの元にするもの

        Returns
        ----------
        pair: Optional[Pair]
            新しいモデルと前のモデルの推論パッケージ. 見比べて答える問いで
            なければ None

        Raises
        ----------
        StageError
            推論の段階が答えない場合
        """
        if (
            attached is None
            or source.result is None
            or not is_sided(attached, source)
        ):
            return None
        stored, question = attached
        stages = self.problems.client.for_request(self.problems.seconds)
        detail = mapping(
            await stages.get("infer", f"/results/{source.result['id']}")
        )
        form = SIDED_FORMS[source.result["kind"]]
        if detail.get("output_form") != form or stored.theme is None:
            return None
        bundle = text(detail.get("bundle_id"))
        if not is_identifier(bundle):
            return Pair(None, None, LOST_NEW)
        try:
            other = await answer_bundle(self.problems, stored.theme, question)
        except Unmatched as error:
            gone = error.why == NO_BUNDLE
            return Pair(bundle, None, LOST_OTHER if gone else UNREAD_OTHER)
        pair = Pair(bundle, other)
        used = used_evaluation(stored, question)
        if form == TEXT and used is not None and used.data is not None:
            given = {
                "source": used.data.source,
                "options": used.data.options or None,
            }
            settings = await self.settings(str(question.problem))
            goals = unchecked_goals(stored.theme, question, used, settings)
            pair = pair._replace(data=given, goals=goals)

        return pair

    async def settings(self, problem: str) -> Settings:
        """
        問題の設定を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        settings: Settings
            問題の設定. 問題のファイルを読めなければ, 何も答えていないもの (見比べ
            た結果は, 目標が分からなくても読める)

        Raises
        ----------
        StageError
            問題の設定の段階が答えない場合
        """
        stages = self.problems.owner.for_request(self.problems.seconds)
        try:
            view = mapping(await stages.get("problem", f"/problems/{problem}"))
        except StageError as error:
            if error.status is None:
                raise
            view = {}
        settings = read_settings(view)

        return settings

    async def read(
        self, pair: Pair, evaluation: Optional[Evaluation] = None
    ) -> Measured:
        """
        見比べの記録を読み, 数え終えていれば答えを求める関数

        使うのは, 2 つの推論パッケージも評価のデータも始めたときと同じ中身の記録だ
        け. 作り直した後の画面で, 前のモデルを見比べた数から答えないため

        Parameters
        ----------
        pair: Pair
            見比べる 2 つ
        evaluation: Optional[Evaluation] = None
            問いが使う評価. 行を足して測り直していれば, 幅を広げて答えを決め直す

        Returns
        ----------
        measured: Measured
            sides に sides_view の値. 数え終えていれば reply に測る API の返事.
            見比べられなければ reason に理由. 前の見比べの後に作り直されていれ
            ば, まだ始めていないものとして, sides の notice に理由

        Raises
        ----------
        StageError
            推論の段階が答えない場合
        """
        if pair.bundle is None or pair.other is None:
            return Measured(None, pair.lost, sides=sides_view({}, pair))
        stages = self.problems.owner.for_request(self.problems.seconds)
        records = dicts(
            await stages.get("infer", SIDES_PATH, {"bundle": pair.bundle})
        )
        records = [
            record
            for record in records
            if set(bundles_now(record)) == {pair.bundle, pair.other}
            and same_input(record, pair)
        ]
        record = next((record for record in records if is_kept(record)), {})
        view = sides_view(record, pair)
        if not record:
            lost = await self.lost_text(pair, records)
            view["notice"] = "" if lost else remade_notice(records, pair)
            return Measured(None, lost, sides=view)
        numbers = {
            model.get("bundle"): model.get("measurement")
            for model in dicts(mapping(record.get("result")).get("models"))
        }
        if not numbers:
            return Measured(None, sides=view)
        try:
            found = await stages.post(
                "infer",
                "/measurements/answer",
                {
                    "question": SIDED_QUESTION,
                    "measurement": numbers[pair.bundle],
                    "other": numbers[pair.other],
                },
            )
        except StageError as error:
            if error.status is None:
                raise
            return Measured(None, UNREAD_COUNT, sides=view)
        reply, width = dict(mapping(found)), ""
        spread = Spread(looks=counted_looks(evaluation))
        if spread.looks:
            try:
                reply = await self.widen(reply, spread)
            except (KeyError, StageError, TypeError, ValueError) as error:
                LOGGER.warning("見比べた差の幅を広げられません: %r", error)
                return Measured(None, UNREAD_COUNT, sides=view)
            width = width_text(spread, evaluation_unit(evaluation))
        view["gap"] = gap_sentence(
            mapping(reply.get("gap")), bool(view["alike"]), width
        )
        view["headline"] = result_sentence(reply)
        measured = Measured(reply, sides=view)

        return measured

    async def widen(
        self, reply: Mapping[str, Any], spread: Spread
    ) -> dict[str, Any]:
        """
        見比べた差の幅を, 評価に行を足した回数に合わせて広げ, 答えを決め直す関数

        Parameters
        ----------
        reply: Mapping[str, Any]
            測る API の返事
        spread: Spread
            行を足した回数

        Returns
        ----------
        widened: dict[str, Any]
            幅と答えを替えた返事

        Raises
        ----------
        StageError
            推論の段階が答えない場合
        KeyError, TypeError, ValueError
            結果の形が違う場合
        """
        stages = self.problems.owner.for_request(self.problems.seconds)
        pair = (reply["measurement"], reply["other"]["measurement"])
        metric = pair[0]["metrics"][0]
        first, second = [
            dict(mapping(await stages.get("infer", f"/measurements/{number}")))
            for number in (item["id"] for item in pair)
        ]
        gap = await run_in_threadpool(
            widened_gap,
            first,
            second,
            metric["name"],
            metric["form"],
            spread.parts(),
        )
        widened = {
            **reply,
            "gap": {**mapping(reply.get("gap")), **gap_view(gap)},
            LOOKS_KEY: spread.looks,
        }
        widened["answer"] = rejudged_choice(widened, None)

        return widened

    async def lost_text(
        self, pair: Pair, records: Sequence[Mapping[str, Any]] = ()
    ) -> Optional[str]:
        """
        登録かファイルが残っていない推論パッケージを探し, 理由の文を返す関数

        Parameters
        ----------
        pair: Pair
            見比べる 2 つ
        records: Sequence[Mapping[str, Any]] = ()
            2 つの見比べの記録

        Returns
        ----------
        lost: Optional[str]
            見比べられない理由. どちらも残っていれば None

        Raises
        ----------
        StageError
            推論の段階が答えない場合
        """
        stages = self.problems.owner.for_request(self.problems.seconds)
        states = [bundles_now(record) for record in records]
        for bundle, reason in (
            (str(pair.bundle), LOST_NEW),
            (str(pair.other), LOST_OTHER),
        ):
            if any(state.get(bundle) == MISSING for state in states):
                return reason
            try:
                found = await stages.get("infer", f"/bundles/{bundle}")
            except StageError as error:
                if error.status == 404:
                    return reason
                raise
            if mapping(found).get("ok") is False:
                return reason

        return None

    async def start(self, pair: Optional[Pair]) -> str:
        """
        見比べを始めるか, 前の続きを開き, 見比べる画面のパスを返す関数

        Parameters
        ----------
        pair: Optional[Pair]
            見比べる 2 つ. 見比べて答える問いでなければ None

        Returns
        ----------
        path: str
            推論の段階の中のパス

        Raises
        ----------
        ThemeError
            見比べられない場合は 409. 推論パッケージが残っていなければ登録し
            直すこと, ほかは推論の段階が断った理由
        StageError
            推論の段階が答えない場合
        """
        if pair is None or pair.other is None:
            reason = pair.lost if pair else None
            raise ThemeError(409, reason or NOT_SIDED)
        try:
            # (並びは前のモデルが先. どちらが左に出るかは, 推論の段階が組ごと
            # に決める)
            given = {"data": pair.data} if pair.data else {}
            record = await self.problems.owner.post(
                "infer",
                SIDES_PATH,
                {"bundles": [pair.other, pair.bundle], **given},
                timeout=START_SECONDS,
            )
        except StageError as error:
            if error.status not in (400, 404) or not text(error.detail):
                raise
            lost = await self.lost_text(pair)
            raise ThemeError(409, lost or str(error.detail)) from error
        path = f"{SIDES_PATH}/{mapping(record)['id']}"

        return path
