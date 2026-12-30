"""
前提の答えで選んだ層から, 次の問いの問題を始める

層ごとに測って選んだ公開のモデルと層を, 次の問いの問題の設定に書く. 使う人が, 名前と
層の番号を覚えて入れ直さなくてよいようにする
"""

import logging
from collections.abc import Collection, Mapping
from typing import Any, NamedTuple, Optional

from ml_quest import load_problem
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError
from ml_studio.theme_columns import ProblemRows
from ml_studio.theme_drafts import mapping
from ml_studio.theme_held import (
    Cleared,
    Undropped,
    clear_held,
    drop_written,
    every_evaluation,
    left_text,
    told_passed,
)
from ml_studio.theme_pairs import problem_place
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    MAX_TEXT_CHARS,
    Begun,
    LayerSource,
    LayerStart,
    Passed,
    Question,
    Seen,
    Theme,
    ancestors,
    held_digests,
    picked_layers,
)
from ml_studio.theme_rows import data_digest, problem_file
from ml_studio.theme_store import ThemeError, ThemeStore
from ml_studio.theme_units import written_unit

LOGGER = logging.getLogger(__name__)

# 問題の設定のファイルの, 元にする公開のモデルの項目 (ML-Quest が書く)
BASE_KEY = "base"

# 選んだ層が, 前提の答えからなくなっているときの文
LOST_LAYER = (
    "前提の答えに、選んだ層がありません。答えが見直されているので、読み込み直して"
    "選び直してください。"
)

# 測ったデータを, 新しい問題に入れられなかった理由
UNPLACED = (
    "層を測ったデータを、問題に入れられませんでした。問題の設定で、データを入れてく"
    "ださい。"
)
HELD_DATA = (
    "層を測ったデータから評価に使う分を除くと、学習に足りる数が残らないので、問題に"
    "は入れていません。学習に使うデータを、問題の設定で入れてください。"
)
UNREAD_DATA = (
    "層を測ったデータを読めず、評価に使う分が入っているかを確かめられないので、問題"
    "には入れていません。学習に使うデータを、問題の設定で入れてください。"
)
UNCHECKED_DATA = (
    "層を測ったデータから、評価に使う分を除けたと言えないので、問題には入れていませ"
    "ん。学習に使うデータを、問題の設定で入れてください。"
)
# 入れられなかったことに添える, 段階が返したか, 除くときに分かった理由
REASON = "理由: {}"

# 選んだモデルと層を, 問題の設定に書けなかった理由
UNWRITTEN = (
    "選んだモデルと層を、問題の設定に書けませんでした。モデルの作成・選定の段階で、"
    "モデルの名前と層の番号を入れてください。"
)


# 問いの問題を作るときに送る項目. layer を送ると, その層からモデルを組む問題にする
class BeginInput(Seen):
    layer: Optional[LayerStart] = None


class Placed(NamedTuple):
    """
    新しい問題に入れたデータの, 問いに残す記録

    Attributes
    ----------
    left: Optional[str]
        入れられなかった理由. 入れたか, 入れるものが無ければ None
    passed: Optional[Passed]
        評価に使う行を除いた記録. 知らせることが無ければ None
    known: Optional[frozenset[str]]
        入れるときに見た, 評価に取り分けた行 (held_digests の値). 入れていなければ None
    """

    left: Optional[str] = None
    passed: Optional[Passed] = None
    known: Optional[frozenset[str]] = None


class Filled(NamedTuple):
    """
    始めたときに入れられなかったものが, その後で問題に入ったか

    Attributes
    ----------
    data: bool
        問題にデータがあるか
    base: bool
        問題の設定に, 元にする公開のモデルがあるか
    """

    data: bool = False
    base: bool = False


class ChosenLayer(NamedTuple):
    """
    前提の答えで選んだ, 公開のモデルの層

    Attributes
    ----------
    question: Question
        層を選んだ答えのある問い
    source: LayerSource
        測った表の元 (選んだ層を持つ)
    """

    question: Question
    source: LayerSource


def chosen_layers(theme: Theme, question: Question) -> list[ChosenLayer]:
    """
    前提をさかのぼって, 今の答えで選んである公開のモデルの層を集める関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    found: list[ChosenLayer]
        近い問いから, 答えに並べた順. 同じ問いの, 同じ測定の表は 1 つにする
    """
    found: dict[tuple[str, str], ChosenLayer] = {}
    for item in ancestors(theme, question):
        for source in picked_layers(item.latest()):
            found.setdefault((item.id, source.id), ChosenLayer(item, source))

    return list(found.values())


def layer_starts(
    theme: Theme, question: Question, names: Optional[Collection[str]]
) -> list[dict[str, Any]]:
    """
    問いの問題を始められる層を, 画面に返す形にする関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    names: Optional[Collection[str]]
        今ある問題の識別子. 読めなければ None

    Returns
    ----------
    view: list[dict[str, Any]]
        question (問いの識別子), measure (測った結果の番号), model, layer, data (測
        ったデータ), target (読み取った答えの列). もう問題のある問いでは空
    """
    made = question.problem
    if made is not None and (names is None or made in names):
        return []
    view = [
        {
            "question": item.id,
            "measure": source.id,
            **source.model_dump(
                mode="json", include={"model", "layer", "data", "target"}
            ),
        }
        for item, source in chosen_layers(theme, question)
    ]

    return view


def begun_view(
    question: Question, filled: Mapping[str, Filled]
) -> Optional[dict[str, Any]]:
    """
    選んだ層から始めた記録を, 画面に返す形にする関数

    Parameters
    ----------
    question: Question
        テーマの中の問い
    filled: Mapping[str, Filled]
        read_filled の値

    Returns
    ----------
    view: Optional[dict[str, Any]]
        記録の項目. 入れられなかった理由 (left と unset) は, その後で問題に入っていれば
        None. 選んだ層から始めていなければ None
    """
    if question.begun is None:
        return None
    data, base = filled.get(question.problem or "", Filled())
    view = question.begun.model_dump(mode="json")
    if data:
        view["left"] = None
    if base:
        view["unset"] = None

    return view


def has_base(place: str) -> bool:
    """
    問題の設定のファイルに, 元にする公開のモデルが書いてあるかを返す関数

    Parameters
    ----------
    place: str
        problem.yaml の場所

    Returns
    ----------
    has: bool
        書いてあれば True. 無いか, ファイルを読めなければ False
    """
    try:
        problem = load_problem(place)
    except Exception as error:
        # (手で直したファイルでは, 決まった例外にならない)
        LOGGER.warning("元にする公開のモデルを読めません: %s", error)
        return False
    has = bool(mapping(problem.get(BASE_KEY)))

    return has


def find_layer(
    theme: Theme, question: Question, start: LayerStart
) -> ChosenLayer:
    """
    送られた層を, 前提の今の答えで選んである層から探す関数

    同じ測定で別の層に選び直されていたら, 見ていたものと違う層で作らないように断る

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        問題を作る問い
    start: LayerStart
        層を選んだ問いと, 測った結果の番号と, 画面で見ていた層

    Returns
    ----------
    chosen: ChosenLayer
        選んだ層

    Raises
    ----------
    ThemeError
        前提の今の答えに無ければ 409
    """
    asked = (start.question, start.measure, start.layer)
    chosen = next(
        (
            item
            for item in chosen_layers(theme, question)
            if (item.question.id, item.source.id, item.source.layer) == asked
        ),
        None,
    )
    if chosen is None:
        raise ThemeError(409, LOST_LAYER)

    return chosen


def warn_unset(what: str, error: StageError) -> None:
    """
    段階が受け取らずに, 問題の設定に入れられなかったことを記録に残す関数

    Parameters
    ----------
    what: str
        入れられなかったもの
    error: StageError
        段階の失敗

    Returns
    ----------
    None
    """
    LOGGER.warning(
        "%sを問題の設定に入れられません (%s, 状態 %s)",
        what,
        error.stage,
        error.status,
    )


def unplaced_text(error: StageError) -> str:
    """
    層を測ったデータを問題に入れられなかったことを, 段階が返した理由を添えた文にする関数

    Parameters
    ----------
    error: StageError
        段階の失敗

    Returns
    ----------
    words: str
        MAX_TEXT_CHARS 字までの文. 段階が理由の文を返していなければ UNPLACED のまま
    """
    reason = (error.detail or "").strip()
    words = f"{UNPLACED}{REASON.format(reason)}" if reason else UNPLACED

    return words[:MAX_TEXT_CHARS]


async def place_measured(
    problems: ThemeProblems,
    store: ThemeStore,
    theme: Theme,
    source: LayerSource,
    problem: str,
) -> Placed:
    """
    層を測ったデータから, テーマの評価に使う行を除いて, 新しい問題に入れる関数

    前の問題から引き継ぐときと同じに, 場所でなく中身で見分けて除く (clear_held). 引き継
    ぐデータと違って, 除けないまま入れることはしない. 使う人が, 学習に使うデータを自分で
    入れられるため

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    theme: Theme
        テーマ
    source: LayerSource
        層を測った表の元
    problem: str
        作った問題の識別子

    Returns
    ----------
    placed: Placed
        問いに残す記録
    """
    given, held = source.data, every_evaluation(theme)
    cleared: Optional[Cleared] = None
    passed: Optional[Passed] = None
    if held:
        digest = await run_in_threadpool(
            data_digest, given.source, given.options
        )
        if digest is None:
            return Placed(UNREAD_DATA)
        rows = ProblemRows(given, digest, (source.target,))
        try:
            cleared, doubts = await clear_held(
                store, theme, held, rows, strict=True
            )
        except Undropped as error:
            words = UNCHECKED_DATA + REASON.format(error.words)
            return Placed(HELD_DATA if error.found else words[:MAX_TEXT_CHARS])
        told = left_text(doubts, written_unit(given)) if doubts else None
        rows = cleared.rows if cleared else rows
        passed = told_passed(None, rows, cleared, told)
        given = rows.data
    try:
        await problems.place_data(problem, given)
    except StageError as error:
        warn_unset("層を測ったデータ", error)
        return Placed(unplaced_text(error))
    finally:
        if cleared is not None:
            # (問題には写しが入る)
            await run_in_threadpool(drop_written, cleared)
    placed = Placed(None, passed, held_digests(theme))

    return placed


async def begin_from_layer(
    problems: ThemeProblems,
    store: ThemeStore,
    theme: Theme,
    chosen: ChosenLayer,
    problem: str,
    blank: bool,
) -> tuple[Begun, Placed]:
    """
    作った問題を, 選んだ層からモデルを組む問題にする関数

    どちらを書けなくても, 使う人が後から入れられるので, 問題は残して理由を返す

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    store: ThemeStore
        テーマの記録
    theme: Theme
        テーマ
    chosen: ChosenLayer
        選んだ層
    problem: str
        作った問題の識別子
    blank: bool
        前の問題から引き継がずに作った, データの無い問題か. 引き継いだ問題のデータは,
        前のモデルと同じ行で比べられるように替えない

    Returns
    ----------
    found: tuple[Begun, Placed]
        問いに残す, 始めた層の記録と, 入れたデータの記録 (引き継いだ問題では空)
    """
    question, source = chosen
    latest = question.latest()
    assert source.layer is not None and latest is not None
    placed = Placed()
    if blank:
        placed = await place_measured(problems, store, theme, source, problem)
    unset = None
    try:
        await problems.write_base(problem, source.model, source.layer)
    except StageError as error:
        warn_unset("選んだモデルと層", error)
        unset = UNWRITTEN
    begun = Begun(
        question=question.id,
        measure=source.id,
        layer=source.layer,
        conclusion=latest.version,
        model=source.model,
        data=source.data,
        placed=blank and placed.left is None,
        left=placed.left,
        unset=unset,
    )

    return begun, placed


async def read_filled(
    problems: ThemeProblems, theme: Theme, names: Optional[Collection[str]]
) -> dict[str, Filled]:
    """
    選んだ層から始めたときに入れられなかったものが, その後で問題に入ったかを読む関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    theme: Theme
        テーマ
    names: Optional[Collection[str]]
        今ある問題の識別子. 読めなければ None

    Returns
    ----------
    filled: dict[str, Filled]
        入れられなかったものがある問題の識別子から, 入ったかへの表. 段階が答えないか問
        題を読めなければ, 入っていないものとする
    """
    asked = [
        (item.problem, item.begun)
        for item in theme.questions
        if item.begun is not None
        and item.problem is not None
        and item.problem in (names or ())
        and (item.begun.left or item.begun.unset)
    ]
    stages = problems.owner.for_request(problems.seconds)
    filled = {}
    for problem, begun in asked:
        data = base = False
        try:
            if begun.left:
                view = await stages.get("problem", f"/problems/{problem}")
                data = problem_file(mapping(view)) is not None
            if begun.unset:
                place = await problem_place(stages, problem)
                base = await run_in_threadpool(has_base, place)
        except StageError as error:
            LOGGER.warning(
                "問題 %s に後から入ったものを読めません (状態 %s)",
                problem,
                error.status,
            )
        filled[problem] = Filled(data, base)

    return filled
