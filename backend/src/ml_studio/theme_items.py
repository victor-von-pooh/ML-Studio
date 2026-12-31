"""
言い切れない問いの評価に, 後から集めた行を足すモジュール

どの行を足せるかを決めて新しい評価を書くのは推論の段階 (add-items). ここでは, 比べるモ
デルと, その学習に渡したデータを集めて頼み, できた評価を問いの評価にする. 選んだモデル
か前のモデルの学習に使った行を見分けられなければ, 足さずに, どのモデルのことかと直し方
を返す

選んでいない候補は, 確かめられなければ, 比べる相手から外して足す. 今の評価とは違う分け方
で学習した候補が 1 つ残っているだけで足せなくなるのを防ぐため. 外した候補の名前は, 足した
結果に添えて伝える. 後でその候補を選ぶと, 学習に使った行と同じ人の行が足した行に入ってい
るかもしれない. 同じ人を表す列があるか, 学習に使った行を見分けられなければ, 測った値は出
すが, 使ってよいとは言い切らない (Measures.traced)

足せる問いかと, 足せない理由の文は theme_item_words で決める

推論の段階が書き終えるまで, テーマの記録は変えない. 途中で止まっても評価は元のまま残
り, 使われないフォルダは, 取り分けと同じ決まり (ThemeStore.clear_rows) で次に消える.
同じ頼みをもう一度受けたら, 足さずに, 前に足した結果を返す
"""

import asyncio
import logging
import math
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple, Optional

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, text
from ml_studio.theme_added import Base, growth_base
from ml_studio.theme_candidates import distinct_names
from ml_studio.theme_columns import is_separated, problem_rows
from ml_studio.theme_drafts import mapping
from ml_studio.theme_first import Firsts, Looked
from ml_studio.theme_item_words import (
    CHANGED_DATA,
    CLEARED,
    COLUMNS_FIRST,
    LATE,
    LENT_COLUMNS_FIRST,
    LOST_DATA,
    LOST_EVALUATION,
    LOST_MODEL,
    LOST_REST,
    MAX_NAMES,
    NO_SOURCE,
    NOT_HELD,
    OLD_PROVIDER,
    OTHER_SOURCE,
    PLACES,
    UNFINISHED,
    UNWRITTEN,
    Before,
    Compared,
    Outcome,
    Unaddable,
    answer_reason,
    apart_results,
    choice_reason,
    is_same_choice,
    kept_outcome,
    kind_reason,
    left_counts,
    lineup_names,
    lost_reason,
    outcome_view,
    read_outcome,
    split_reason,
    told_reason,
)
from ml_studio.theme_measures import INFER_FIRST, Measures
from ml_studio.theme_models import compared_model
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    Added,
    CheckedModel,
    Evaluation,
    EvaluationData,
    ItemsInput,
    Model,
    SetAside,
    Span,
    Undecided,
)
from ml_studio.theme_reports import learned_count
from ml_studio.theme_results import (
    Measured,
    Source,
    takes_own_rows,
    used_evaluation,
)
from ml_studio.theme_rows import (
    NO_BUNDLE,
    POINT_AGAIN,
    Unmatched,
    data_digest,
    model_bundle,
    own_model,
    written_rows,
)
from ml_studio.theme_store import (
    CHANGED_ROWS,
    CHANGED_THEME,
    Attached,
    ThemeError,
    ThemeStore,
    open_theme,
    settled,
)
from ml_studio.theme_units import data_unit, worded

LOGGER = logging.getLogger(__name__)

# 足し終えるのを待つ秒数の上限. 取り分けと同じ (SET_ASIDE_SECONDS). 超えたら足さなかっ
# たことにし, 推論の段階が後から書き終えたフォルダは, 使われないものとして片付ける
ADD_SECONDS = 300.0

# 見ていたものから変わったときの文
CHANGED_RESULT = (
    "画面を開いた後に、測った結果が変わりました。行は足していません。画面を開き直して、"
    "新しい結果を見てから、もう一度足してください。"
)
LOST_PROBLEM = "足している間に、この問題が消されました。評価は元のままです。"

# 推論の段階が返す理由の中での, モデルの呼び方 (ML-Provide の add_items と同じ形)
MODEL_NAME = "モデル「{}」"
SAME_NAME = "{} ({} つ目)"

# 足すデータの行が, もう評価か学習のデータに入っていることを表す, 足さなかった理由
HELD_KINDS = ("repeated", "rest", "learned")

# 足した API の無い版の ML-Provide が返す状態
NO_ROUTE = (404, 405)


# モデルの学習に渡したデータと, その中身の値
class Learned(NamedTuple):
    data: EvaluationData
    digest: str


# 足すように頼むもの. digest は足すデータの中身の値, evaluation は行を足す前の評価,
# made はその行を取り分けた記録, base は実際に行を足す表かフォルダ, models は照らす全て
# のモデル, measured は言い切れなかった結果, theme_id は足した行を置くフォルダのテーマ
# (まだテーマに付いていない問題では, 取り分けた行の theme). maker は, 前の問いで選んだ
# モデルをそのまま測っているときの, そのモデルを作った問題
class Order(NamedTuple):
    theme_id: str
    problem: str
    body: ItemsInput
    digest: str
    evaluation: Evaluation
    made: SetAside
    base: Base
    models: list[Compared]
    measured: Measured
    maker: Optional[str] = None

    def unit(self) -> str:
        """
        評価に使うデータの数え方を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        unit: str
            data_unit の値
        """
        unit = data_unit(self.base.data)

        return unit


def span_of(entry: Mapping[str, Any]) -> Optional[Span]:
    """
    測る API の返事の値か差を, 記録に残す形にする関数

    Parameters
    ----------
    entry: Mapping[str, Any]
        value, low, high のある辞書

    Returns
    ----------
    span: Optional[Span]
        値と幅. 値が無ければ None
    """
    numbers = {
        key: float(entry[key])
        for key in ("value", "low", "high")
        if isinstance(entry.get(key), (int, float))
        and math.isfinite(entry[key])
    }
    span = Span(**numbers) if "value" in numbers else None

    return span


def undecided_record(measured: Measured, evaluation: Evaluation) -> Undecided:
    """
    行を足す前の結果を, 行を足した記録に残す形にする関数

    Parameters
    ----------
    measured: Measured
        測った結果 (reply があるもの)
    evaluation: Evaluation
        行を足す前の評価

    Returns
    ----------
    undecided: Undecided
        測った結果の番号と, 項目と, 値と差
    """
    reply = mapping(measured.reply)
    metrics = mapping(reply.get("measurement")).get("metrics") or [{}]
    undecided = Undecided(
        measurement=measured.number() or "",
        metric=evaluation.metric,
        value=span_of(mapping(metrics[0])),
        gap=span_of(mapping(reply.get("gap"))),
    )

    return undecided


def distinct_models(models: Sequence[Compared]) -> list[Compared]:
    """
    同じ推論パッケージと同じデータの組を, 1 つにまとめる関数

    選んでいない候補が, 必ず確かめるモデルと同じなら, 必ず確かめるほうにする

    Parameters
    ----------
    models: Sequence[Compared]
        照らす全てのモデル

    Returns
    ----------
    distinct: list[Compared]
        推論の段階に渡すモデル (初めに出てきた順)
    """
    found: dict[tuple[str, str], Compared] = {}
    for item in models:
        key = (item.bundle, item.digest)
        if key not in found or (found[key].other and not item.other):
            found[key] = item
    distinct = list(found.values())

    return distinct


def without_model(
    models: Sequence[Compared], gone: Compared, rest: str
) -> Optional[list[Compared]]:
    """
    学習に使った行を見分けられないモデルを, 比べる相手から外す関数

    Parameters
    ----------
    models: Sequence[Compared]
        比べるモデル
    gone: Compared
        外すモデル (distinct_models の値の 1 つ)
    rest: str
        評価の行を取り分けた残りの行の, 中身の値

    Returns
    ----------
    left: Optional[list[Compared]]
        残りのモデル. 選んだモデルか前のモデルか, 残りの行と照らせる最後のモデルなら, 外
        せないので None
    """
    if gone.place != "divider" and not gone.other:
        return None
    key = (gone.bundle, gone.digest)
    left = [item for item in models if (item.bundle, item.digest) != key]

    return left if rest in {item.digest for item in left} else None


def named_model(
    reason: str, names: Sequence[str], models: Sequence[Compared]
) -> Optional[Compared]:
    """
    推論の段階が断った理由が, どのモデルのことかを, 文の中の名前から探す関数

    Parameters
    ----------
    reason: str
        理由の文
    names: Sequence[str]
        渡した順の, 推論パッケージの名前
    models: Sequence[Compared]
        渡した順のモデル

    Returns
    ----------
    model: Optional[Compared]
        名前の入っているモデル. 無いか, 1 つに決まらなければ None
    """
    counts = Counter(names)
    shown = [
        name if counts[name] == 1 else SAME_NAME.format(name, number)
        for number, name in enumerate(names, 1)
    ]
    found = [
        item
        for item, name in zip(models, shown, strict=True)
        if MODEL_NAME.format(name) in reason
    ]
    model = found[0] if len(found) == 1 else None

    return model


def written_names(names: Sequence[str]) -> list[str]:
    """
    列の名前を, 記録に残す形にする関数

    Parameters
    ----------
    names: Sequence[str]
        列の名前

    Returns
    ----------
    written: list[str]
        端の空白を落とした名前. 空になるものは入れない
    """
    written = [name.strip() for name in names if name.strip()]

    return written


def check_revision(
    placed: Optional[Attached], revision: Optional[str]
) -> None:
    """
    人が見ていたテーマから, 変わっていないかを確かめる関数

    Parameters
    ----------
    placed: Optional[Attached]
        問題の付いたテーマと問い. 付いていなければ None
    revision: Optional[str]
        人が見ていたテーマのバージョン. テーマに付いていなければ None

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        変わったか, 見ている間にテーマに付いたか外れていれば 409
    """
    if placed is not None:
        open_theme(placed[0], revision or "")
    elif revision is not None:
        raise ThemeError(409, CHANGED_THEME)


async def apart_places(
    problems: ThemeProblems, problem: str, source: Source, looked: Looked
) -> list[str]:
    """
    今の評価とは違う分け方で学習した, 必ず確かめるモデルを探す関数

    評価の行を取り分けた問題のモデルが, その行を学習に使っていれば, 別の分け方で学習した
    もの. ほかの問題のモデルは, 学習に渡したデータが残っていれば確かめられるので入れない

    Parameters
    ----------
    problems: ThemeProblems
        問題の一覧を読むもの
    problem: str
        問題の識別子
    source: Source
        答えの元にしたもの
    looked: Looked
        足す前に測って分かったこと

    Returns
    ----------
    places: list[str]
        MODELS の鍵

    Raises
    ----------
    StageError
        問題の設定の段階が答えない場合
    """
    attached = looked.attached
    evaluation = used_evaluation(*attached) if attached else None
    made = evaluation.set_aside if evaluation else None
    reply = mapping((looked.standing.measured or Measured(None)).reply)
    if attached is None or made is None or not reply:
        return []
    places, origin = [], source.origin(problem)
    if made.problem == origin and learned_count(reply.get("measurement")):
        places.append("lent" if source.lent else "this")
    if learned_count(mapping(reply.get("other")).get("measurement")):
        theme, question = open_theme(attached[0], None), attached[1]
        names = await problems.names()
        previous = compared_model(theme, question, names)
        if previous is not None and previous.problem == made.problem:
            places.append("previous")

    return places


def lost_advice(before: Before) -> str:
    """
    取り分けたデータが残っていないときに, 次にすることを返す関数

    Parameters
    ----------
    before: Before
        足す前に測って分かったこと

    Returns
    ----------
    advice: str
        画面の文. この問題のデータから取り直せる問いなら推論し直すこと, ほかは評価の
        データを替えて問いを足し直すこと
    """
    advice = INFER_FIRST if before.retakes else POINT_AGAIN

    return advice


# 言い切れない問いの評価に, 後から集めた行を足すもの
class Items:
    def __init__(
        self,
        problems: ThemeProblems,
        store: ThemeStore,
        measures: Measures,
        firsts: Firsts,
    ):
        self.problems = problems
        self.store = store
        self.measures = measures
        self.firsts = firsts
        # 同じ問題には 1 つずつ足す. 同じ頼みを 2 回受けても, 2 つ目は 1 つ目が終わって
        # から, 足した記録を見て同じ結果を返す
        self.adding: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def add(
        self,
        problem: str,
        body: ItemsInput,
        look: Callable[[], Awaitable[Before]],
    ) -> dict[str, Any]:
        """
        言い切れなかった答えを確かめ直してから, 評価に行を足す関数

        Parameters
        ----------
        problem: str
            問題の識別子 (一覧にあるもの)
        body: ItemsInput
            足すデータと, 見ていたもの
        look: Callable[[], Awaitable[Before]]
            今の評価で測って分かったことを読む関数

        Returns
        ----------
        view: dict[str, Any]
            outcome_view の値. 足せなければ reason に理由がある

        Raises
        ----------
        ThemeError
            見ていた後にテーマか測った結果か評価の行が変わっていれば 409, 足している間
            に問題かテーマが消されていれば 404, テーマを保存できなければ 500
        StageError
            測るのに要る段階が答えない場合
        """
        async with self.adding[problem]:
            digest = await run_in_threadpool(
                data_digest, body.data.source, body.data.options
            )
            placed = await run_in_threadpool(self.store.attached, problem)
            done = await run_in_threadpool(
                self.find_same, problem, placed, body, digest
            )
            if done is not None:
                revision = placed[0].revision if placed else None
                return outcome_view(kept_outcome(done), revision)
            check_revision(placed, body.revision)

            before = await look()
            check_revision(before.placed, body.revision)
            try:
                reason = self.refuse(before, body, digest)
                if reason is not None:
                    raise Unaddable(reason)
                outcome = await self.extend(problem, body, str(digest), before)
            except Unaddable as error:
                outcome = read_outcome(error.body, before.unit, error.reason)
            placed = await run_in_threadpool(self.store.attached, problem)
        view = outcome_view(outcome, placed[0].revision if placed else None)

        return view

    def refuse(
        self, before: Before, body: ItemsInput, digest: Optional[str]
    ) -> Optional[str]:
        """
        推論の段階に頼む前に, 足せない理由を返す関数

        Parameters
        ----------
        before: Before
            足す前に測って分かったこと
        body: ItemsInput
            足すデータと, 見ていたもの
        digest: Optional[str]
            足すデータの中身の値. 読めなければ None

        Returns
        ----------
        reason: Optional[str]
            画面の文. 頼んでよければ None

        Raises
        ----------
        ThemeError
            測った結果が, 見ていたものと違えば 409
        """
        reason = kind_reason(before)
        if reason is not None:
            return reason
        measured = before.looked.standing.measured or Measured(None)
        if measured.number() != body.measurement:
            raise ThemeError(409, worded(CHANGED_RESULT, before.unit))
        keys = written_names(body.key_columns)
        lost = before.left_from(digest)
        if not any(is_same_choice(item, body.data, keys) for item in lost):
            reason = answer_reason(before, body.kind)
            if reason is not None and lost:
                reason = choice_reason(lost[-1], keys)
        reason = reason or split_reason(before)
        if reason is None and digest is None:
            reason = NO_SOURCE
        # 足し直すつもりのデータの中身が替わっていれば, 新しいデータとしても足さない
        if reason is None and body.left_digest not in (None, digest):
            reason = OTHER_SOURCE

        return reason

    def find_same(
        self,
        problem: str,
        placed: Optional[Attached],
        body: ItemsInput,
        digest: Optional[str],
    ) -> Optional[Added]:
        """
        同じ頼みで, もう足してある記録を探す関数

        画面を閉じた後や, 返事を受け取れなかったときに送り直しても, 2 回足さないため.
        見ていた測った結果の番号も同じものだけを探すので, 足した後に測り直してから同じ
        データを足すのとは区別できる

        Parameters
        ----------
        problem: str
            問題の識別子
        placed: Optional[Attached]
            問題の付いたテーマと問い. 付いていなければ None
        body: ItemsInput
            足すデータと, 見ていたもの
        digest: Optional[str]
            足すデータの中身の値. 読めなければ None

        Returns
        ----------
        same: Optional[Added]
            足した記録. 無ければ None
        """
        attached = settled(placed)
        evaluation = used_evaluation(*attached) if attached else None
        rows = self.store.held_rows(problem, placed)
        # 元の取り分け方に戻っていれば, 取り直した行に足したものは使っていない
        held = rows.added if rows is not None and rows.back is None else []
        found = [*(evaluation.added if evaluation else []), *held]
        keys = written_names(body.key_columns)
        same = next(
            (
                item
                for item in reversed(found)
                if item.problem == problem
                and item.undecided.measurement == body.measurement
                and (item.source, item.source_digest) == (body.data, digest)
                and item.key_columns == keys
            ),
            None,
        )

        return same

    async def extend(
        self, problem: str, body: ItemsInput, digest: str, before: Before
    ) -> Outcome:
        """
        行を足した評価を書いてもらい, 問いの評価にする関数

        Parameters
        ----------
        problem: str
            問題の識別子
        body: ItemsInput
            足すデータと, 見ていたもの
        digest: str
            足すデータの中身の値
        before: Before
            足す前に測って分かったこと

        Returns
        ----------
        outcome: Outcome
            足した結果

        Raises
        ----------
        Unaddable
            足せない場合. 評価は元のまま
        ThemeError
            add と同じ場合
        """
        stored = before.placed[0] if before.placed else None
        # 次の問題を作るときと, 行を取り直すときと同じロック. 書いた行を, 記録する前に消
        # されないようにし, 元の行が替わらないようにする
        async with self.firsts.lock_of(problem, stored):
            await run_in_threadpool(self.check_current, problem, before)
            try:
                order = await self.order(problem, body, digest, before)
            except StageError as error:
                raise Unaddable(worded(UNFINISHED, before.unit)) from error
            theme_id = order.theme_id
            # 途中で止まったものと, 待つのをやめた後に書き終わったものを片付ける
            await run_in_threadpool(self.store.clear_rows, theme_id)
            place = await run_in_threadpool(self.store.added_place, theme_id)
            try:
                added = await self.write_checked(order, place)
                names = await self.unchecked_names(before, added)
                added = added.model_copy(update={"unchecked": names})
                if problem not in await self.problems.names():
                    raise ThemeError(404, worded(LOST_PROBLEM, order.unit()))
            except BaseException as error:
                await self.firsts.remove(theme_id, place)
                if isinstance(error, Exception) and before.placed:
                    # 消されたテーマに, もう一度足すようには伝えない
                    await run_in_threadpool(
                        self.store.read, before.placed[0].id
                    )
                if isinstance(error, StageError):
                    raise Unaddable(
                        worded(UNFINISHED, order.unit())
                    ) from error
                if isinstance(error, Unaddable):
                    error.reason += await self.clear(before, digest, error)
                raise
            await self.keep(before, order, added, place)
        outcome = kept_outcome(added)

        return outcome

    def check_current(self, problem: str, before: Before) -> None:
        """
        測ってから順番を待つ間に, テーマか取り分けた行が替わっていないかを確かめる関数

        Parameters
        ----------
        problem: str
            問題の識別子
        before: Before
            足す前に測って分かったこと

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            替わっていれば 409, テーマが消されていれば 404
        """
        placed, rows = before.placed, before.looked.rows
        if placed is not None:
            now = self.store.read(placed[0].id)
            open_theme(now, placed[0].revision)
        if rows is not None and self.store.held_rows(problem, placed) != rows:
            raise ThemeError(409, worded(CHANGED_ROWS, before.unit))

    async def order(
        self, problem: str, body: ItemsInput, digest: str, before: Before
    ) -> Order:
        """
        足す行を照らすモデルと, 行を足す評価を集める関数

        Parameters
        ----------
        problem: str
            問題の識別子
        body: ItemsInput
            足すデータと, 見ていたもの
        digest: str
            足すデータの中身の値
        before: Before
            足す前に測って分かったこと

        Returns
        ----------
        order: Order
            足すように頼むもの

        Raises
        ----------
        Unaddable
            学習に使った行を見分けられないモデルがあるか, 今の評価の行が残っていない場
            合
        StageError
            問題の設定の段階が答えない場合
        """
        attached = before.looked.attached
        measured = before.looked.standing.measured
        evaluation = used_evaluation(*attached) if attached else None
        made = evaluation.set_aside if evaluation else None
        if (
            attached is None
            or evaluation is None
            or made is None
            or measured is None
        ):
            raise Unaddable(worded(NOT_HELD, before.unit).format(""))
        models = await self.compared(problem, before, attached, made)
        base = await self.base(
            problem, before, attached, evaluation, made, models[0].digest
        )
        rows = before.looked.rows
        order = Order(
            rows.theme if rows else attached[0].id,
            problem,
            body,
            digest,
            evaluation,
            made,
            base,
            models,
            measured,
            before.source.lent and before.source.lent.problem,
        )

        return order

    async def compared(
        self,
        problem: str,
        before: Before,
        attached: Attached,
        made: SetAside,
    ) -> list[Compared]:
        """
        足す行を学習に使っていないかを確かめるモデルを集める関数

        選んだモデルと, 並べて比べているこの問題のモデルと, 比べる相手の前のモデルと, 評
        価に使う行を取り分けた問題のモデル. 前の問いで選んだモデルをそのまま測っていれば,
        選んだモデルがそれで, 比べる相手は無い. まだ推論していない学習は推論パッケージが無い
        ので渡せないが, 後で推論して測るときに, 足した行も入れて確かめる
        (Measures.traced)

        選んだモデルのほかに, 今の評価の行を学習に使っているので並べて比べられない候補
        があれば, 入れない. 違う分け方で学習していて, 今の評価の残りの行とは照らせない.
        後でその候補を選んだときは, 学習に使った行を除いて測り, 同じ人の行が残っている
        かもしれなければ, 使ってよいとは言い切らない

        Parameters
        ----------
        problem: str
            問題の識別子
        before: Before
            足す前に測って分かったこと (推論の結果があるもの)
        attached: Attached
            問題の付いたテーマと問い
        made: SetAside
            今の評価の行を取り分けた記録

        Returns
        ----------
        models: list[Compared]
            モデル. 初めは, 答えに選んだモデル

        Raises
        ----------
        Unaddable
            必ず確かめるモデルの, 学習に渡したデータか推論パッケージが残っていない場合
        StageError
            問題の設定の段階が答えない場合
        """
        theme, question = open_theme(attached[0], None), attached[1]
        names = await self.problems.names()
        chosen, source = mapping(before.source.result), before.source
        measured = before.looked.standing.measured or Measured(None)
        apart = apart_results(measured)
        origin = source.origin(problem)
        place = "lent" if source.lent else "this"
        learned = await self.learned(origin, place, before, made)
        # 選んだモデルを初めにする. 足すデータの読み方は, 初めのモデルのものになる
        items = sorted(
            source.models or (chosen,),
            key=lambda item: item["id"] != chosen["id"],
        )
        models = []
        for item in items:
            other = item["id"] != chosen["id"]
            if other and item["id"] in apart:
                continue
            bundle = text(item.get("bundle_id"))
            if bundle is None:
                raise Unaddable(lost_reason(place, before.unit))
            models.append(
                Compared(origin, item["id"], bundle, *learned, place, other)
            )
        previous = (
            None if source.lent else compared_model(theme, question, names)
        )
        # 問題を消すとモデルも消えるので, もう比べることはない
        if previous is not None and previous.problem in names:
            models.append(
                await self.earlier(previous, "previous", before, made)
            )
        if made.problem == origin:
            return models
        divider = own_model(theme, made.problem)
        known = {(item.problem, item.result) for item in models}
        if divider is not None and tuple(divider) in known:
            return models
        try:
            if divider is None or divider.problem not in names:
                name = PLACES["divider"]
                words = LOST_MODEL + lost_advice(before)
                raise Unaddable(worded(words, before.unit).format(name))
            models.append(await self.earlier(divider, "divider", before, made))
        except Unaddable:
            # 残りの行と照らせるモデルがほかにあれば, 足す行が後の問いの学習データに入
            # らないことは確かめられる
            if made.rest_digest not in {item.digest for item in models}:
                raise

        return models

    async def earlier(
        self, model: Model, place: str, before: Before, made: SetAside
    ) -> Compared:
        """
        前の問題のモデルの, 推論パッケージと学習に渡したデータを集める関数

        Parameters
        ----------
        model: Model
            モデル
        place: str
            PLACES の鍵
        before: Before
            足す前に測って分かったこと
        made: SetAside
            今の評価の行を取り分けた記録

        Returns
        ----------
        found: Compared
            モデル

        Raises
        ----------
        Unaddable
            どちらかが残っていない場合
        """
        try:
            bundle = await model_bundle(self.problems, model)
        except Unmatched as error:
            reason = (
                lost_reason(place, before.unit)
                if error.why == NO_BUNDLE
                else worded(UNFINISHED, before.unit)
            )
            raise Unaddable(reason) from error
        learned = await self.learned(model.problem, place, before, made)
        found = Compared(*model, bundle, *learned, place)

        return found

    async def learned(
        self, problem: str, place: str, before: Before, made: SetAside
    ) -> Learned:
        """
        問題のモデルの学習に渡したデータを返す関数

        評価に使う行を取り分けた問題では, 取り分けた残りの行. 問題のデータには評価に使
        う行も入っている

        Parameters
        ----------
        problem: str
            モデルを作った問題の識別子
        place: str
            PLACES の鍵
        before: Before
            足す前に測って分かったこと
        made: SetAside
            今の評価の行を取り分けた記録

        Returns
        ----------
        learned: Learned
            データと中身の値. 学習したときのままかは, 推論の段階が確かめる

        Raises
        ----------
        Unaddable
            データが残っていない場合
        """
        unit = before.unit
        if problem != made.problem:
            rows = await problem_rows(self.problems, problem)
            if rows is None:
                name = worded(PLACES[place], unit)
                raise Unaddable(worded(LOST_DATA, unit).format(name))
            return Learned(rows.data, rows.digest)
        digest = await run_in_threadpool(
            data_digest, made.rest.source, made.rest.options
        )
        if digest is None or digest != made.rest_digest:
            raise Unaddable(worded(LOST_REST, unit) + lost_advice(before))
        learned = Learned(made.rest, digest)

        return learned

    async def base(
        self,
        problem: str,
        before: Before,
        attached: Attached,
        evaluation: Evaluation,
        made: SetAside,
        digest: str,
    ) -> Base:
        """
        行を足す表かフォルダを決める関数

        問題のデータに列を足した問いでは, その列の値を入れた評価の行に足す (growth_base).
        値が評価の行にまだ入っていなければ, 測るたびに今のデータから入れているので, 足
        した行には値を入れられない

        Parameters
        ----------
        problem: str
            問題の識別子
        before: Before
            足す前に測って分かったこと
        attached: Attached
            問題の付いたテーマと問い
        evaluation: Evaluation
            今の評価
        made: SetAside
            今の評価の行を取り分けた記録
        digest: str
            この問題のモデルの学習に渡したデータの中身の値

        Returns
        ----------
        base: Base
            表かフォルダと, 記録に残っている中身の値

        Raises
        ----------
        Unaddable
            足した列の値がまだ評価の行に入っていないか, 評価の行が残っていない場合
        """
        theme, question = open_theme(attached[0], None), attached[1]
        lent = before.source.lent
        own = takes_own_rows(theme, question)
        if lent is not None:
            # 列の値は, モデルを作った問題のデータから入れている
            own = made.problem == lent.problem
            question = lent.viewed(question, made) or question.model_copy(
                update={"separated": None}
            )
        measured = before.looked.standing.measured or Measured(None)
        columns = mapping(mapping(measured.reply).get("widened")).get(
            "columns"
        )
        if not is_separated(question, made, digest):
            if columns:
                shown = "、".join(columns[:MAX_NAMES])
                words = LENT_COLUMNS_FIRST if lent else COLUMNS_FIRST
                raise Unaddable(words.format(shown))
            question = question.model_copy(update={"separated": None})
        data = evaluation.data or made.original
        base = growth_base(question, data, made)
        now = await run_in_threadpool(
            data_digest, base.data.source, base.data.options
        )
        if now != base.digest:
            words = worded(LOST_EVALUATION, before.unit)
            raise Unaddable(words + lost_advice(before))
        # 測るときと同じく, 前の問いで取り分けた画像には, 今の問題のまとまりを付ける
        if base.data == data and not own:
            origin = before.source.origin(problem)
            grouped = await self.measures.grouped(origin, evaluation)
            base = base._replace(data=grouped.data) if grouped else base

        return base

    async def write_checked(self, order: Order, place: Path) -> Added:
        """
        学習に使った行を見分けられない候補を外しながら, 行を足した評価を書いてもらう関数

        Parameters
        ----------
        order: Order
            足すように頼むもの
        place: Path
            書くフォルダ (まだ無いもの)

        Returns
        ----------
        added: Added
            行を足した記録. models は, 外さなかったモデル

        Raises
        ----------
        Unaddable
            外せないモデルのことで足せないか, write のほかの場合
        """
        while True:
            try:
                added = await self.write(order, place)
            except Unaddable as error:
                rest = order.made.rest_digest
                left = (
                    without_model(order.models, error.model, rest)
                    if error.model
                    else None
                )
                if left is None:
                    raise
                LOGGER.info("確かめられない候補を外します: %s", error.reason)
                order = order._replace(models=left)
                continue

            return added

    async def unchecked_names(self, before: Before, added: Added) -> list[str]:
        """
        確かめられないので外した候補の, 画面での名前を返す関数

        Parameters
        ----------
        before: Before
            足す前に測って分かったこと
        added: Added
            行を足した記録

        Returns
        ----------
        names: list[str]
            名前. 並べる数の上限を超えて画面に出ていない候補は, 並べるときと同じ呼び方
        """
        checked = {(item.problem, item.result) for item in added.models}
        gone = [
            item
            for item in before.source.models
            if (added.problem, item["id"]) not in checked
        ]
        shown = lineup_names(before.looked.standing.measured)
        others = [item for item in gone if item["id"] not in shown]
        abouts = [
            await self.measures.candidates.about(item) for item in others
        ]
        named = dict(
            zip(
                [item["id"] for item in others],
                distinct_names(abouts),
                strict=True,
            )
        )
        names = [{**shown, **named}[item["id"]] for item in gone]

        return written_names(names)

    async def write(self, order: Order, place: Path) -> Added:
        """
        推論の段階に, 行を足した評価を書いてもらう関数

        Parameters
        ----------
        order: Order
            足すように頼むもの
        place: Path
            書くフォルダ (まだ無いもの)

        Returns
        ----------
        added: Added
            行を足した記録

        Raises
        ----------
        Unaddable
            足せる行が無いか, 書けないか, 時間内に終わらない場合
        """
        models, unit = distinct_models(order.models), order.unit()
        sent = {
            "evaluation": order.base.data.source,
            "evaluation_options": order.base.data.options,
            "source": order.body.data.source,
            "options": order.body.data.options,
            "models": [
                {
                    "bundle": item.bundle,
                    "source": item.data.source,
                    "options": item.data.options,
                }
                for item in models
            ],
            "key_columns": order.body.key_columns,
            "directory": str(place),
        }
        stages = self.problems.owner.for_request(ADD_SECONDS)
        try:
            reply = mapping(
                await stages.post(
                    "infer",
                    "/evaluations/add-items",
                    sent,
                    timeout=ADD_SECONDS,
                )
            )
        except StageError as error:
            LOGGER.warning("評価に行を足せません (状態 %s)", error.status)
            failed = await self.failed(error, order, place)
            raise failed from error
        refused = text(reply.get("reason"))
        if refused:
            model = next(
                (
                    item
                    for number, item in enumerate(models)
                    if number == reply.get("reason_model")
                ),
                None,
            )
            raise Unaddable(self.told(refused, model, order), reply, model)
        written = written_rows(reply.get("evaluation"), place)
        if written is None:
            raise Unaddable(worded(UNFINISHED, unit))
        # 推論の段階が読む前と後に替わっていると, 記録に残す中身の値と, 実際に照らした
        # 中身が食い違う
        given = Learned(order.body.data, order.digest)
        read = [
            given,
            Learned(order.base.data, order.base.digest),
            *(Learned(item.data, item.digest) for item in models),
        ]
        for item in {one.data.source: one for one in read}.values():
            now = await run_in_threadpool(
                data_digest, item.data.source, item.data.options
            )
            if now != item.digest:
                raise Unaddable(worded(CHANGED_DATA, unit))
        data = EvaluationData(
            source=written.source,
            loader=written.loader,
            options=written.options,
        )
        digest = await run_in_threadpool(
            data_digest, data.source, data.options
        )
        told = read_outcome(reply, unit)
        # 数でなければ記録の形に合わないので使わない
        counts: dict[str, Any] = {
            "before_rows": told.before,
            "given_rows": told.given,
            "added_rows": told.added,
        }
        try:
            added = Added(
                evaluation=order.evaluation.id,
                evaluation_data=order.evaluation.data or order.made.original,
                evaluation_digest=order.made.evaluation_digest,
                base_digest=order.base.digest,
                problem=order.problem,
                maker=order.maker,
                source=order.body.data,
                source_digest=order.digest,
                data=data,
                # 読めなければ空になり, 記録の形に合わないので使わない
                digest=digest or "",
                **counts,
                lost=order.base.lost,
                lost_added_rows=order.base.lost_added_rows,
                left_out=left_counts(reply),
                key_columns=written_names(order.body.key_columns),
                unused_columns=written_names(told.unused_columns),
                notes=written_names(told.notes),
                models=[
                    CheckedModel(
                        problem=item.problem,
                        result=item.result,
                        bundle=item.bundle,
                        data_digest=item.digest,
                    )
                    for item in order.models
                ],
                undecided=undecided_record(order.measured, order.evaluation),
                added_at=datetime.now().astimezone(),
            )
        except ValidationError as error:
            LOGGER.error("行を足した返事を読めません: %s", error)
            raise Unaddable(worded(UNFINISHED, unit)) from error

        return added

    def told(
        self, reason: str, model: Optional[Compared], order: Order
    ) -> str:
        """
        推論の段階が足さなかった理由を, 画面の文にする関数

        Parameters
        ----------
        reason: str
            理由の文
        model: Optional[Compared]
            理由の元になったモデル. 1 つのモデルのことでなければ None
        order: Order
            足すように頼んだもの

        Returns
        ----------
        told: str
            told_reason の値. どのモデルのことかが分からなければ, 理由の文のまま
        """
        if model is None:
            return reason
        told = told_reason(reason, model, order.made.problem, order.unit())

        return told

    async def failed(
        self, error: StageError, order: Order, place: Path
    ) -> Unaddable:
        """
        推論の段階が答えなかったか断ったことを, 足せない理由にする関数

        Parameters
        ----------
        error: StageError
            段階の API のエラー
        order: Order
            足すように頼んだもの
        place: Path
            書くように頼んだフォルダ

        Returns
        ----------
        failed: Unaddable
            出すエラー. 行を足す API の無い版の ML-Provide なら, 新しくすることを伝える
        """
        unit, detail = order.unit(), text(error.detail)
        if error.late:
            return Unaddable(worded(LATE, unit))
        unfinished = Unaddable(worded(UNFINISHED, unit))
        told = error.status == 400 and detail is not None
        if not told and error.status not in NO_ROUTE:
            return unfinished
        models = distinct_models(order.models)
        stages = self.problems.owner.for_request(self.problems.seconds)
        names = []
        for item in models:
            try:
                found = await stages.get("infer", f"/bundles/{item.bundle}")
            except StageError as lost:
                if lost.status == 404:
                    reason = lost_reason(item.place, unit)
                    return Unaddable(reason, model=item)
                return unfinished
            names.append(text(mapping(found).get("name")) or "")
        if not told:
            return Unaddable(worded(OLD_PROVIDER, unit))
        # 400 の文は, 何が合わないかを人に伝える文. ただし, 失敗したのにフォルダがあると
        # きは, 使う人に直せることが無い
        if place.exists():
            return unfinished
        model = named_model(str(detail), names, models)
        reason = self.told(str(detail), model, order)
        failed = Unaddable(reason, model=model)

        return failed

    async def clear(
        self, before: Before, digest: str, error: Unaddable
    ) -> str:
        """
        外れた行を足し直そうとして, もう全てあったときに, 外れているという知らせを消す
        関数

        Parameters
        ----------
        before: Before
            足す前に測って分かったこと
        digest: str
            足すデータの中身の値
        error: Unaddable
            足せなかった理由

        Returns
        ----------
        cleared: str
            知らせを消したら, 理由に続ける文. 足し直す頼みでないか, 評価にも学習のデー
            タにも無い行があるか, 記録を書けなければ空

        Raises
        ----------
        ThemeError
            足している間に, 記録かテーマが替わっていれば 409, 消されていれば 404
        """
        given, counts = error.body.get("given"), left_counts(error.body)
        held = sum(counts.get(name, 0) for name in HELD_KINDS)
        if not before.left_from(digest) or not given or held != given:
            return ""
        stored = before.placed[0] if before.placed else None
        try:
            await self.firsts.clear_missing(
                before.looked, digest, stored.id if stored else None
            )
        except OSError as failed:
            LOGGER.warning("外れた行の数を書けません: %s", failed)
            return ""
        cleared = worded(CLEARED, before.unit)

        return cleared

    async def keep(
        self,
        before: Before,
        order: Order,
        added: Added,
        place: Path,
    ) -> None:
        """
        書き終えた評価を, 問いの評価として記録する関数

        Parameters
        ----------
        before: Before
            足す前に測って分かったこと
        order: Order
            足すように頼んだもの
        added: Added
            行を足した記録
        place: Path
            書いてもらったフォルダ

        Returns
        ----------
        None

        Raises
        ----------
        Unaddable
            記録できない場合. 評価は元のまま
        ThemeError
            足している間に評価が替わっていれば 409, 消されていれば 404
        """
        try:
            await self.firsts.add(before.looked, added)
        except Exception as error:
            # (取り消されたときは, もう記録し終えているかもしれないので消さない)
            await self.firsts.remove(order.theme_id, place)
            if not isinstance(error, OSError):
                raise
            LOGGER.error("行を足した記録を残せません: %s", error)
            raise Unaddable(worded(UNWRITTEN, order.unit())) from error
        if before.looked.rows is not None:
            return
        placed = await run_in_threadpool(self.store.attached, order.problem)
        if placed is not None and placed[0].theme is not None:
            await self.problems.write(placed[0].theme)
