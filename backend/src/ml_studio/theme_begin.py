"""
前提の答えで選んだ層から, 次の問いの問題を始める

層ごとに測って選んだ公開のモデルと層を, 次の問いの問題の設定に書く. 使う人が, 名前と
層の番号を覚えて入れ直さなくてよいようにする
"""

import asyncio
import logging
from collections.abc import Collection, Mapping
from typing import Any, NamedTuple, Optional

from ml_quest import METHOD_NAMES, load_problem
from ml_quest.questions import BASED_METHODS, BASED_TEXT, PART
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageClient, StageError, dicts, text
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
from ml_studio.theme_pairs import problem_place, repeated_place
from ml_studio.theme_problems import ThemeProblems, layer_base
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

# 選んだ層から始めた問題の, 今の様子を読む 1 回の呼び出しの秒数の上限. ホームと, ほか
# の問題のページでも読むので, 返事の止まった問題を長く待たない. 順番を待つ間は数えない
FILLED_SECONDS = 3.0

# 問題の設定のファイルの, 元にする公開のモデルの項目 (ML-Quest が書く)
BASE_KEY = "base"

# 問題の設定の, 作り方の問い
METHOD_KEY = f"{PART}.method"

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
REPEATED_DATA = (
    "層を測ったデータの中に、同じフォルダを 2 度指すリンク ({}) があります。測ったとき"
    "と、問題に写したときで数が変わって比べられないので、問題には入れていません。学習に"
    "使うデータを、問題の設定で入れてください。"
)
# 入れられなかったことに添える, 段階が返したか, 除くときに分かった理由
REASON = "理由: {}"

# 選んだモデルと層を, 問題の設定に書けなかったことの文
UNWRITTEN = "選んだモデルと層を、問題の設定に書けませんでした。"
# それに続ける, 直し方. 問題の設定の画面にはモデルと層を書く所が無いので, 問題を作り直し
# てもらう. もう答えたか, 引き継いだ前の問題が消えていて作り直せなければ, 次の問いで選び
# 直してもらう
MAKE_AGAIN = (
    "この問題を消してから、テーマの画面の「この問いの問題を作る」で、もう一度この層を選ん"
    "で作り直してください。"
)
PICK_AGAIN = (
    "この層からモデルを組むには、答えを確定した後に次の問いを足して、その問いの問題を作"
    "るときに、もう一度この層を選んでください。"
)

# 書いたモデルと層を, 今の問題の設定では使わないことの文. 「モデルの名前と層の番号は、問
# 題の設定に入れてありますが、」に続ける
OTHER_METHOD = "今の作り方「{}」では使いません。"
NO_METHOD = "作り方を選んでいないので、使うかはまだ決まっていません。"
CHOOSE_METHOD = (
    "使うには、問題の設定の「{}」で、"
    + BASED_TEXT
    + "のどれかを選んでください。"
)
OTHER_REASON = "今の問題の設定では使いません。{}。"
UNDECIDED = "使うかどうかは、データと、残りの問いの答えで決まります。"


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


class Use(NamedTuple):
    """
    問題の設定に書いたモデルと層を, 今の問題の設定で使うか

    Attributes
    ----------
    used: Optional[bool]
        モデルのテンプレートが, その層から組むものになるか. 分からなければ None
    drafted: bool
        データの分析の手順の下書きも, その層に合わせて作るか
    unused: Optional[str]
        使わない理由と, 使うために選ぶもの. used が False のときだけある
    """

    used: Optional[bool] = None
    drafted: bool = False
    unused: Optional[str] = None


class Filled(NamedTuple):
    """
    選んだ層から始めた問題の, 今の様子

    Attributes
    ----------
    data: bool
        始めたときに入れられなかったデータが, その後で問題に入ったか
    base: bool
        始めたときに書けなかったとしたモデルと層が, 問題の設定にあるか
    use: Use
        問題の設定に書いたモデルと層を使うか
    """

    data: bool = False
    base: bool = False
    use: Use = Use()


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
    question: Question, filled: Mapping[str, Filled], again: bool
) -> Optional[dict[str, Any]]:
    """
    選んだ層から始めた記録を, 画面に返す形にする関数

    Parameters
    ----------
    question: Question
        テーマの中の問い
    filled: Mapping[str, Filled]
        read_filled の値
    again: bool
        今の問題を消したら, この問いから問題を作り直せるか

    Returns
    ----------
    view: Optional[dict[str, Any]]
        記録の項目に, Use の項目 (used, drafted, unused) を足したもの. 入れられなかった
        理由 (left と unset) は, その後で問題に入っていれば None. unset には直し方を続け
        る. 選んだ層から始めていなければ None
    """
    if question.begun is None:
        return None
    data, base, use = filled.get(question.problem or "", Filled())
    view = question.begun.model_dump(mode="json")
    if data:
        view["left"] = None
    if base:
        view["unset"] = None
    elif view["unset"] is not None:
        view["unset"] += MAKE_AGAIN if again else PICK_AGAIN
        # (書いてあっても, 前の問題から引き継いだ別の層)
        use = Use()
    view.update(use._asdict())

    return view


def read_use(view: Mapping[str, Any]) -> Use:
    """
    問題の設定に書いたモデルと層を, 今の問題の設定で使うかを読む関数

    Parameters
    ----------
    view: Mapping[str, Any]
        問題の設定の段階の GET /problems/{識別子} の値. base の example は, その層から組
        むテンプレートの名前で, 使わなければ None. 段に分けた問題では, 段ごとの base を見る

    Returns
    ----------
    use: Use
        使うか. 段階が base を返さなければ, 分からないとする
    """
    parts = dicts(view.get("parts")) or (view,)
    bases = dicts([part.get(BASE_KEY) for part in parts])
    if not bases:
        return Use()
    chosen = [base for base in bases if text(base.get("example"))]
    if chosen:
        drafted = any(base.get("drafted") is True for base in chosen)
        return Use(True, drafted)
    use = Use(False, unused=unused_text(view, text(bases[0].get("text"))))

    return use


def unused_text(view: Mapping[str, Any], name: Optional[str]) -> str:
    """
    問題の設定に書いたモデルと層を使わない理由と, 使うために選ぶものを文にする関数

    Parameters
    ----------
    view: Mapping[str, Any]
        問題の設定の段階の GET /problems/{識別子} の値
    name: Optional[str]
        段階が返した, モデルと層の言い方 (base の text)

    Returns
    ----------
    words: str
        文. 作り方を選べば使えるなら, 選ぶ問いと答えの名前. ほかの訳なら, 段階の確認の文
    """
    messages = [
        text(item.get("message")) or "" for item in dicts(view.get("findings"))
    ]
    reason = next((item for item in messages if name and name in item), None)
    if reason is not None and BASED_TEXT not in reason:
        # (データの種類が違うなど, 作り方を選び直しても使えない)
        return OTHER_REASON.format(reason.rstrip("。"))
    asked = next(
        (
            item
            for item in dicts(view.get("questions"))
            if item.get("id") == METHOD_KEY
        ),
        None,
    )
    method = text(asked.get("value")) if asked else None
    title = text(asked.get("title")) if asked else None
    if title is None or method in BASED_METHODS:
        return UNDECIDED
    now = (
        NO_METHOD
        if method is None
        else OTHER_METHOD.format(METHOD_NAMES.get(method, method))
    )
    words = f"{now}{CHOOSE_METHOD.format(title)}"

    return words


def has_base(place: str, begun: Begun) -> bool:
    """
    問題の設定のファイルに, 選んだモデルと層が書いてあるかを返す関数

    前の問題から引き継いだ問題には, 前に選んだ別の層が残っていることがあるので, 書いてあ
    るものが, 書こうとしたものと同じかまで見る

    Parameters
    ----------
    place: str
        problem.yaml の場所
    begun: Begun
        選んだ層から始めた記録

    Returns
    ----------
    has: bool
        書いてあれば True. 無いか, 別のモデルか層か, ファイルを読めなければ False
    """
    try:
        problem = load_problem(place)
    except Exception as error:
        # (手で直したファイルでは, 決まった例外にならない)
        LOGGER.warning("元にする公開のモデルを読めません: %s", error)
        return False
    base = mapping(problem.get(BASE_KEY))
    # (決まっていない項目は, 段階が書かない)
    has = all(
        base.get(key) == value
        for key, value in layer_base(begun.model, begun.layer).items()
    )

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
    repeated = await run_in_threadpool(repeated_place, given)
    if repeated is not None:
        words = REPEATED_DATA.format(repeated)
        return Placed(words[:MAX_TEXT_CHARS])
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


async def read_problem_now(
    stages: StageClient, problem: str, begun: Begun
) -> Filled:
    """
    選んだ層から始めた問題の, 今の様子を読む関数

    Parameters
    ----------
    stages: StageClient
        段階を呼ぶもの
    problem: str
        問題の識別子
    begun: Begun
        選んだ層から始めた記録

    Returns
    ----------
    filled: Filled
        今の様子. 段階が答えないか問題を読めなければ, 入れられなかったものは入っていない
        とし, 使うかは分からないとする
    """
    data = base = False
    use = Use()
    try:
        path = f"/problems/{problem}"
        view = mapping(
            await stages.get("problem", path, timeout=FILLED_SECONDS)
        )
        data = problem_file(view) is not None
        use = read_use(view)
        if begun.unset:
            place = await problem_place(stages, problem)
            base = await run_in_threadpool(has_base, place, begun)
    except StageError as error:
        LOGGER.warning(
            "選んだ層から始めた問題 %s を読めません (状態 %s)",
            problem,
            error.status,
        )
    filled = Filled(data, base, use)

    return filled


async def read_filled(
    stages: StageClient, theme: Theme, names: Optional[Collection[str]]
) -> dict[str, Filled]:
    """
    テーマの, 選んだ層から始めた問題の今の様子を読む関数

    Parameters
    ----------
    stages: StageClient
        段階を呼ぶもの. 全てのテーマで同じものを使うと, 同時に呼ぶ数の上限が全体に効く
    theme: Theme
        テーマ
    names: Optional[Collection[str]]
        今ある問題の識別子. 読めなければ None

    Returns
    ----------
    filled: dict[str, Filled]
        選んだ層から始めた問題の識別子から, read_problem_now の値への表
    """
    asked = {
        item.problem: item.begun
        for item in theme.questions
        if item.begun is not None
        and item.problem is not None
        and item.problem in (names or ())
    }
    found = await asyncio.gather(
        *(
            read_problem_now(stages, problem, begun)
            for problem, begun in asked.items()
        )
    )
    filled = dict(zip(asked, found, strict=True))

    return filled
