"""
まだテーマに付いていない問題を測るために, 評価に使う行を先に取り分けるモジュール

2 つ目からの問いは, 次の問題を作るときに取り分けた行で測る. 1 つ目の問いにはそれが
無いので, 答えを決める画面を開いたときに, 同じ選び方 (theme_rows) で取り分ける. 答え
を確定すると, その行がそのままテーマの評価に使う行になるので, 1 つ目の答えの数と, 次
の問いで前のモデルの欄に出る数が同じになる

新しい期間で測る評価では, 測る期間を推論の段階が選ぶので, 行を取り分けずに測る

行を置くのは, 答えを確定したときに使うテーマのフォルダ. 評価のバージョンは行の表の
場所からも決まるので, 確定した後に場所を動かすと, 測り直しになるため. 確定するまでは
テーマとして一覧に出さず, 問題の設定にも何も書かない. 問題の無い問いから始めたテーマで
初めて作った問題では, テーマがもうあるので, そのフォルダに置く

答えを確定した後に学習し直すと, 新しいモデルが評価に使う行を学習に使っていたり, 問題
のデータが替わっていたりする. 次の問いがまだ無ければ, 新しいモデルに合わせて行を取り
直す. 次の問いがあれば, そちらも同じ行で測っているので替えない
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple, Optional, Union

from ml_quest import MEASURE_METHOD_NAMES
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import is_identifier, text
from ml_studio.theme_added import (
    LEFT_LIMIT,
    WRONG_BASE,
    left_words,
)
from ml_studio.theme_columns import ProblemRows
from ml_studio.theme_dropped import cleared_records, count_missing
from ml_studio.theme_looks import looked_limits
from ml_studio.theme_measures import (
    BROKEN_NEW,
    LOST_BUNDLE,
    UNKEPT,
    Measures,
    Standing,
)
from ml_studio.theme_period import PERIOD_METHOD
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    Added,
    AnswerInput,
    Dropped,
    Evaluation,
    EvaluationData,
    EvaluationInput,
    FirstRows,
    FirstTrial,
    QuestionDraft,
    SetAside,
    dropped_records,
    same_reading,
    unused_records,
)
from ml_studio.theme_results import (
    Asked,
    Measured,
    Source,
    decide,
    is_measured,
    used_evaluation,
)
from ml_studio.theme_rows import (
    BROKEN_BUNDLE,
    NO_BUNDLE,
    NOT_FILE,
    OTHER_DATA,
    OTHER_METHOD,
    UNFINISHED,
    UNREAD,
    Unmatched,
    Why,
    cut_rows,
    data_digest,
    is_changed,
    problem_data,
    problem_file,
    why_text,
)
from ml_studio.theme_store import (
    THEME_FILE,
    Attached,
    StoredTheme,
    ThemeError,
    ThemeStore,
    first_theme,
    has_tables,
    new_id,
    open_theme,
    replace_rows,
)
from ml_studio.theme_units import ROWS, data_unit, worded
from ml_studio.theme_ways import retakes_rows

LOGGER = logging.getLogger(__name__)

# 測る項目の選択肢に無い項目を書いたときの理由
UNKNOWN_METRIC = "「{}」は、自動では測れない項目です。"

# 取り分けられない理由のうち, 前の問題の話として書いてあるものの, 1 つ目の問いで
# の言い方
FIRST_REASONS = {
    NOT_FILE: (
        "この問題のデータのファイルかフォルダが見つからないか、読めないので、評価に"
        "使う行を取り分けられません。"
    ),
    UNREAD: (
        "問題の設定に、答えていない問いか直す所があるので、データの読み方を"
        "確かめられません。問題の設定を直してから、もう一度測ってください。"
    ),
    OTHER_DATA: (
        "画面を開いた後に、この問題のデータが替わりました。画面を開き直して、"
        "もう一度測ってください。"
    ),
    NO_BUNDLE: LOST_BUNDLE,
    BROKEN_BUNDLE: BROKEN_NEW,
    UNFINISHED: (
        "評価に使う行を取り分けられませんでした。しばらくしてから、もう一度"
        "測ってください。"
    ),
}

# 前の答えを確定した後に学習し直したときに, どの行で測ったかの文
RENEWED_ROWS = (
    "学習し直したモデルに合わせて、評価用の行を取り直しました。前の答えとは別の"
    "行で測っています。"
)
KEPT_ROWS = (
    "学習し直したモデルに合わせて評価用の行を取り直せなかったので、前の答えと"
    "同じ行で測っています。{}"
)

# 測るだけのテーマに入れる, 目指すことと問いと比べるもの. 記録には残らない
UNWRITTEN = "まだ書いていません。"


# 何から取り分けるか. bundle は推論パッケージ, digest は問題のデータの中身の値
class Origin(NamedTuple):
    bundle: str
    digest: str


# 測って分かったこと. standing は今の結果から言えること, attached は測る間だけ使う
# テーマと問い, rows は答えを確定するときに評価へ書く行 (取り分けられなければどちら
# も None. 新しい期間で測るときは rows だけが None), note は行を取り直したことか,
# 取り直せなかったことの文, trial は答えを確定するときに評価へ書く, 方策を動かした環境
# (動かしていなければ None)
class Looked(NamedTuple):
    standing: Standing
    attached: Optional[Attached]
    rows: Optional[FirstRows]
    note: Optional[str] = None
    trial: Optional[FirstTrial] = None


def first_reason(why: Why, unit: str = ROWS) -> str:
    """
    取り分けられない理由を, 1 つ目の問いでの言い方にする関数

    Parameters
    ----------
    why: Why
        取り分けられない理由
    unit: str = ROWS
        評価に使うデータの数え方

    Returns
    ----------
    reason: str
        画面に出す文. 推論の段階が返した理由は, そのまま
    """
    found = FIRST_REASONS.get(why)
    reason = worded(found, unit) if found else why_text(why, unit)

    return reason


def first_attached(
    problem: str,
    rows: Optional[FirstRows],
    evaluation: EvaluationInput,
    kind: str,
    directory: Path,
    trial: Optional[FirstTrial] = None,
) -> Attached:
    """
    測る間だけ使う, 答えを確定したときと同じ評価のテーマを作る関数

    ファイルには書かない. 測る仕組みを, テーマに付いた問いと同じにするため

    Parameters
    ----------
    problem: str
        問題の識別子
    rows: Optional[FirstRows]
        先に取り分けた行. 新しい期間で測る評価では None
    evaluation: EvaluationInput
        書きかけの評価
    kind: str
        書きかけの問い方
    directory: Path
        テーマの保存場所
    trial: Optional[FirstTrial] = None
        方策を動かすために先に残した環境. 残していなければ None

    Returns
    ----------
    attached: Attached
        テーマと, その 1 つ目の問い
    """
    question = QuestionDraft(text=UNWRITTEN, kind=kind, compare=[UNWRITTEN])
    data = AnswerInput(
        goal=UNWRITTEN, evaluation=evaluation, question=question
    )
    theme = first_theme(problem, data, rows, trial)
    path = directory / theme.id / THEME_FILE
    attached = (
        StoredTheme(theme.id, path, "", theme=theme),
        theme.questions[0],
    )

    return attached


def renews(attached: Optional[Attached], source: Source) -> bool:
    """
    1 つ目の答えを確定した後に学習し直していて, 評価に使う行を取り直してよいか
    を返す関数

    Parameters
    ----------
    attached: Optional[Attached]
        問題の付いたテーマと問い. まだ付いていなければ None
    source: Source
        答えの元にするもの

    Returns
    ----------
    renews: bool
        確定した後に新しい推論の結果が出ていて, 行を取り直してよい問い
        (retakes_rows) なら True
    """
    if attached is None or attached[0].theme is None or not source.renewed:
        return False
    renews = is_measured(attached, source) and retakes_rows(
        attached[0].theme, attached[1]
    )

    return renews


def renewed_attached(attached: Attached, rows: FirstRows) -> Attached:
    """
    評価に使う行を取り直した行に替えた, 測る間だけ使うテーマを作る関数

    Parameters
    ----------
    attached: Attached
        問題の付いたテーマと問い
    rows: FirstRows
        取り直した行

    Returns
    ----------
    renewed: Attached
        行だけを替えたテーマと問い. ファイルには書かない
    """
    stored, question = attached
    if stored.theme is None:
        return attached
    theme = stored.theme.model_copy(deep=True)
    replace_rows(theme, rows)
    renewed = (stored._replace(theme=theme), question)

    return renewed


def is_same_split(
    made: SetAside, added: Sequence[Added], rows: FirstRows
) -> bool:
    """
    取り分け直した行が, 前に取り分けた行と同じかを返す関数

    Parameters
    ----------
    made: SetAside
        前に取り分けた記録
    added: Sequence[Added]
        その後に, 評価に行を足した記録
    rows: FirstRows
        取り分け直した行

    Returns
    ----------
    same: bool
        評価に使う行が同じなら True. 後から行を足してあれば, 足す前の行と比べる. 足した
        行は残りの行と照らしてあるので, 残りの行も同じなら, 学習し直したモデルでもその
        まま使える
    """
    now = rows.made
    if not added:
        return made.evaluation_digest == now.evaluation_digest
    same = (
        added[0].evaluation_digest == now.evaluation_digest
        and made.rest_digest == now.rest_digest
        and made.original_digest == now.original_digest
    )

    return same


def is_whole(rows: FirstRows) -> bool:
    """
    先に取り分けたデータが, 取り分けたときのまま残っているかを返す関数

    Parameters
    ----------
    rows: FirstRows
        先に取り分けた行

    Returns
    ----------
    left: bool
        評価に使うデータか残りのデータが消えたか, そのフォルダの中身が変わっていれば
        False
    """
    made = rows.made
    left = has_tables(rows) and not (
        is_changed(rows.data, made.evaluation_digest)
        or is_changed(made.rest, made.rest_digest)
    )

    return left


async def read_origin(
    view: Mapping[str, Any], detail: Mapping[str, Any]
) -> Origin:
    """
    何から行を取り分けるかを読む関数

    Parameters
    ----------
    view: Mapping[str, Any]
        問題の設定の段階の GET /problems/{識別子} の応答
    detail: Mapping[str, Any]
        推論の段階の GET /results/{識別子} の応答

    Returns
    ----------
    origin: Origin
        推論パッケージとデータ

    Raises
    ----------
    Unmatched
        推論パッケージが分からないか, データを読めない場合
    """
    bundle = text(detail.get("bundle_id"))
    if bundle is None or not is_identifier(bundle):
        raise Unmatched(NO_BUNDLE)
    place = problem_file(view)
    data = problem_data(view)
    options = data.options if data else None
    digest = (
        await run_in_threadpool(data_digest, place, options) if place else None
    )
    if digest is None:
        raise Unmatched(NOT_FILE)
    origin = Origin(bundle, digest)

    return origin


# 1 つ目の問いのために, 行を取り分けて覚えておくもの
class Firsts:
    def __init__(
        self, problems: ThemeProblems, store: ThemeStore, measures: Measures
    ):
        self.problems = problems
        self.store = store
        self.measures = measures
        # 同じ問題を 2 つの窓で開いても, 取り分けるのは 1 度だけにする
        self.locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        # 問題の識別子から, 取り分けられなかったものと理由. 線を直すたびに
        # 試し直さないため
        self.failed: dict[str, tuple[Origin, Why]] = {}
        # 問題の識別子から, 取り直しても今の評価と同じ行だったものと, その行の
        # 表の sha256
        self.settled: dict[str, tuple[Origin, str]] = {}

    async def look(
        self,
        problem: str,
        view: Mapping[str, Any],
        detail: Mapping[str, Any],
        source: Source,
        evaluation: EvaluationInput,
        metrics: Sequence[Mapping[str, Any]],
        asked: Asked,
        reuse: bool = False,
        wait: bool = True,
        stored: Optional[StoredTheme] = None,
    ) -> Looked:
        """
        評価に使う行を取り分けるか, 新しい期間で測り, 今の結果から言えることを決
        める関数

        取り分けた後は, テーマに付いた問いと同じ Measures.look で決める

        Parameters
        ----------
        problem: str
            問題の識別子
        view: Mapping[str, Any]
            問題の設定の段階の GET /problems/{識別子} の応答
        detail: Mapping[str, Any]
            推論の段階の GET /results/{識別子} の応答
        source: Source
            答えの元にするもの
        evaluation: EvaluationInput
            書きかけの評価
        metrics: Sequence[Mapping[str, Any]]
            測れる項目の選択肢 (metric_choices の値)
        asked: Asked
            書きかけの問い方と線
        reuse: bool = False
            覚えている結果があれば, 答えだけを求め直すか
        wait: bool = True
            前に取り分けられなかったか, 時間内に測り終わらなかったものを, もう
            一度試すか
        stored: Optional[StoredTheme] = None
            評価をまだ決めていない問いのあるテーマ. 問題がまだテーマに付いていな
            ければ None

        Returns
        ----------
        looked: Looked
            測って分かったこと. 測れなければ, 理由と, 推論の結果の判定で決め
            た答え
        """
        name, method = evaluation.metric.name, evaluation.method
        unit = data_unit(evaluation.data)
        try:
            if method not in ("fixed", PERIOD_METHOD):
                words = worded(OTHER_METHOD, unit)
                words = words.format(MEASURE_METHOD_NAMES[method])
                raise Unmatched(Why(words))
            if name not in [item["name"] for item in metrics]:
                raise Unmatched(Why(UNKNOWN_METRIC.format(name)))
            if method == PERIOD_METHOD and evaluation.data is None:
                raise Unmatched(OTHER_DATA)
            rows = (
                await self.take(
                    problem,
                    view,
                    detail,
                    evaluation,
                    wait and not reuse,
                    stored,
                    source.kept,
                )
                if method == "fixed"
                else None
            )
        except Unmatched as error:
            measured = Measured(None, first_reason(error.why, unit))
            choices = decide(
                source, method, measured, asked.kind, first=True, unit=unit
            )
            held = await run_in_threadpool(
                self.store.first_held, problem, stored.id if stored else None
            )
            # 取り分けられなければ, 前に足した行もどれも使えない
            limit = left_words(LEFT_LIMIT, dropped_records(None, held), unit)
            looked = [limit] if limit else []
            standing = Standing(measured, choices, None, False, looked=looked)
            standing = await self.counted(
                problem, standing, evaluation, stored
            )
            return Looked(standing, None, None)
        attached = first_attached(
            problem,
            rows,
            evaluation,
            asked.kind,
            self.store.themes_dir,
        )
        standing = await self.measures.look(
            problem, attached, method, source, asked, reuse, wait
        )

        return Looked(standing, attached, rows)

    async def counted(
        self,
        problem: str,
        standing: Standing,
        evaluation: Optional[EvaluationInput],
        stored: Optional[StoredTheme] = None,
    ) -> Standing:
        """
        評価用の行で測らずに答えるときも, 前に行を足して測り直したことを限界に残す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        standing: Standing
            今の結果から言えること (評価の行で測っていないもの)
        evaluation: Optional[EvaluationInput]
            書きかけの評価. 送られていなければ None
        stored: Optional[StoredTheme] = None
            look と同じ

        Returns
        ----------
        counted: Standing
            looked の頭に looked_limits の値を足したもの
        """
        if evaluation is None:
            return standing
        held = await run_in_threadpool(
            self.store.first_held, problem, stored.id if stored else None
        )
        used = Evaluation(
            **evaluation.model_dump(),
            id=new_id(),
            dropped=dropped_records(None, held),
        )
        looked = [*looked_limits(used, False), *standing.looked]
        counted = standing._replace(looked=looked)

        return counted

    def lock_of(
        self, problem: str, stored: Optional[StoredTheme]
    ) -> asyncio.Lock:
        """
        評価に使う行を取り分けるか, 後から行を足す間に取るロックを返す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        stored: Optional[StoredTheme]
            問題の付いた問いのあるテーマ. まだテーマに付いていなければ None

        Returns
        ----------
        lock: asyncio.Lock
            テーマの中では, 次の問題を作るのと同じロック. 記録する前の行を, 使われてい
            ないものとして消されないようにするため. テーマに付いていなければ, 問題ごと
            のロック
        """
        lock = (
            self.problems.making[stored.id] if stored else self.locks[problem]
        )

        return lock

    async def add(self, looked: Looked, added: Added) -> None:
        """
        測った行の記録に, 後から集めた行を足す関数

        書き先は 4 通りある. テーマの評価 (add_rows), まだテーマに付いていない問題の
        first.json, テーマの中の評価の決まっていない問いの first-<問題>.json, 答えを確
        定した後に取り直した行の again-<問題>.json. 取り直した行で測っている問いでは,
        テーマの評価に足しても測る行が変わらない. 選び間違えないように, 行を足すときは
        この関数だけを呼ぶ

        同じ記録を書き換えるほかの操作と重なっても, 記録は壊れない (記録が替わっていれ
        ば断る). ただし断られると足した行が無駄になるので, 足す元の行を読むところから,
        この関数が返るまで, lock_of のロックを取り続けること. look と look_again は同じ
        ロックを取るので, 先に済ませる

        Parameters
        ----------
        looked: Looked
            行を足す前に, look か look_again などで測って分かったこと
        added: Added
            行を足した記録. 表は ThemeStore.added_place のフォルダに書いてあること.
            evaluation と evaluation_data は, looked の問いの評価のもの, 足す元の表は
            growth_base の値にする

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            取り分けた行の無い評価か, 測った後に記録か評価が替わっているか, 記録の中身
            が食い違えば 409. ほかは ThemeStore.add_rows と add_first_rows と同じ場合
        OSError
            書き込めない場合
        """
        rows = looked.rows
        if rows is not None:
            dropped = await self.count(rows, added)
            await run_in_threadpool(
                self.store.add_first_rows, rows, added, dropped
            )
            return
        used = used_evaluation(*looked.attached) if looked.attached else None
        if looked.attached is None or used is None or used.set_aside is None:
            unit = data_unit(added.data)
            raise ThemeError(409, worded(WRONG_BASE, unit))
        stored, question = looked.attached
        # 取り直した行にも足してあれば, その記録も引き継ぐ. テーマの評価に足すと, 取り直
        # した行はもう使わない
        again = await run_in_threadpool(
            self.store.again_held, stored.id, str(question.problem)
        )
        dropped = await self.count(used, added, again)
        await run_in_threadpool(
            self.store.add_rows, stored.id, question, used, added, dropped
        )

    async def clear_missing(
        self, looked: Looked, digest: str, theme_id: Optional[str]
    ) -> None:
        """
        外れた行のデータが, もう全て入っていると分かったことを記録に残す関数

        足し直しても足せる行が無いと, 新しい評価は作られない. 記録がそのままだと, 「入っ
        ていない. もう一度足してください」と伝え続け, 使う人には消す方法が無い. 書き先
        の決まりと, 取り続けるロックは add と同じ

        Parameters
        ----------
        looked: Looked
            足し直す前に, 測って分かったこと
        digest: str
            足し直そうとしたデータの中身の値
        theme_id: Optional[str]
            問題の付いた問いのあるテーマの識別子. まだテーマに付いていなければ None

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            測った後に記録か評価が替わっていれば 409, テーマが消されていれば 404
        OSError
            書き込めない場合
        """
        rows, used = looked.rows, None
        if rows is not None:
            dropped = cleared_records(rows.dropped, digest)
            cleared = rows.model_copy(update={"dropped": dropped})
            await run_in_threadpool(
                self.store.write_first, cleared, rows, theme_id
            )
            return
        if looked.attached is not None:
            used = used_evaluation(*looked.attached)
        if looked.attached is None or used is None:
            return
        stored, question = looked.attached
        again = await run_in_threadpool(
            self.store.again_held, stored.id, str(question.problem)
        )
        if (
            again is None
            or again.evaluation != used.id
            or again.made == used.set_aside
        ):
            dropped = cleared_records(used.dropped, digest)
            await run_in_threadpool(
                self.store.clear_missing, stored.id, question, used, dropped
            )
            return
        # 取り直した行を使わずに, テーマの評価の行で測っている. 記録は turn_back と同じ所
        # に残す
        dropped = cleared_records(unused_records(used, again), digest)
        kept = again.model_copy(update={"back": dropped})
        await run_in_threadpool(self.store.write_first, kept, again, stored.id)

    async def count(
        self,
        rows: Union[Evaluation, FirstRows],
        added: Added,
        again: Optional[FirstRows] = None,
    ) -> list[Dropped]:
        """
        行を足した後に, まだ入っていない行を数え直した, 外れた記録を返す関数

        Parameters
        ----------
        rows: Union[Evaluation, FirstRows]
            行を足す前の評価か行
        added: Added
            行を足した記録
        again: Optional[FirstRows] = None
            同じ問いの, 取り直した行の記録. 無ければ None

        Returns
        ----------
        dropped: list[Dropped]
            count_missing の値
        """
        made = rows.made if isinstance(rows, FirstRows) else rows.set_aside
        dropped = dropped_records(rows, again)
        if made is None:
            return dropped
        sources = {item.source_digest for item in (*rows.added, added)}
        counted = await run_in_threadpool(
            count_missing, dropped, added.data, made, sources
        )

        return counted

    async def follow(
        self, rows: FirstRows, *before: Union[Evaluation, FirstRows, None]
    ) -> FirstRows:
        """
        取り直した行に, 前の行に足した行が外れたことを残す関数

        Parameters
        ----------
        rows: FirstRows
            取り直した行
        *before: Union[Evaluation, FirstRows, None]
            前に測っていた行. 無ければ None

        Returns
        ----------
        renewed: FirstRows
            外れた記録と, まだ入っていない行の数を入れた行
        """
        dropped = await run_in_threadpool(
            count_missing,
            dropped_records(rows, *before),
            rows.data,
            rows.made,
        )
        renewed = rows.model_copy(update={"dropped": dropped})

        return renewed

    async def turn_back(
        self, found: FirstRows, evaluation: Evaluation
    ) -> None:
        """
        元の取り分け方に戻ったときに, 使わなくなった取り直した行の記録を整える関数

        取り直した行に足したことは, 答えを確定するまで伝える. テーマの評価は確定するまで
        替えないので, 数え直したものは取り直した行の記録に残す

        Parameters
        ----------
        found: FirstRows
            取り直した行の記録
        evaluation: Evaluation
            問いの評価 (取り分けてあるもの)

        Returns
        ----------
        None
        """
        dropped = dropped_records(evaluation, found)
        if len(dropped) == len(evaluation.dropped):
            await run_in_threadpool(self.store.drop_again, found)
            await run_in_threadpool(self.store.clear_rows, found.theme)
            return
        made, data = evaluation.set_aside, evaluation.data
        if made is None or data is None or found.evaluation != evaluation.id:
            return
        sources = {item.source_digest for item in evaluation.added}
        counted = await run_in_threadpool(
            count_missing, dropped, data, made, sources
        )
        kept = found.model_copy(update={"back": counted})
        try:
            await run_in_threadpool(
                self.store.write_first, kept, found, found.theme
            )
        except OSError as error:
            # 書けなくても, 外れたことは unused_records が記録から伝える
            LOGGER.warning("外れた行の数を書けません: %s", error)

    async def take(
        self,
        problem: str,
        view: Mapping[str, Any],
        detail: Mapping[str, Any],
        evaluation: EvaluationInput,
        retry: bool,
        stored: Optional[StoredTheme] = None,
        kept: bool = False,
    ) -> FirstRows:
        """
        評価に使う行を取り分ける関数. 前に取り分けた行が使えれば, それを返す

        学習し直した後に取り分け直しても同じ行になるなら, 後から足した行も残す. 別の行
        になれば, 足した行が外れたことを記録に残す

        Parameters
        ----------
        problem: str
            問題の識別子
        view: Mapping[str, Any]
            問題の設定の段階の GET /problems/{識別子} の応答
        detail: Mapping[str, Any]
            推論の段階の GET /results/{識別子} の応答
        evaluation: EvaluationInput
            書きかけの評価
        retry: bool
            前に取り分けられなかったものを, もう一度試すか
        stored: Optional[StoredTheme] = None
            look と同じ
        kept: bool = False
            前に取り分けた行だけを使うか

        Returns
        ----------
        rows: FirstRows
            取り分けた行

        Raises
        ----------
        Unmatched
            取り分けられない場合
        ThemeError
            待っている間に, ほかの画面でテーマが直されているか, 取り分けた行を記録する
            ときに前の記録が替わっているか, 前に取り分けた行だけを使うのに, 取り分け
            をまだ試していなければ 409. 取り分けている間に消されていれば 404
        """
        origin = await read_origin(view, detail)
        theme_id = stored.id if stored else None

        async def read_held() -> tuple[Optional[FirstRows], bool]:
            held = await run_in_threadpool(
                self.store.first_held, problem, theme_id
            )
            whole = held is not None and await run_in_threadpool(
                is_whole, held
            )
            return held, whole

        async with self.lock_of(problem, stored):
            if stored is not None:
                now = await run_in_threadpool(self.store.read, stored.id)
                open_theme(now, stored.revision)
            found, left = await read_held()
            if found and left and self.fits(found, origin, evaluation):
                return found
            # 前に足した行の表は, 後で数え直すのに使う. 同じフォルダを使い続けて残す
            place = theme_id or (found.theme if found else new_id())
            rows = await self.cut(
                problem,
                view,
                evaluation.data,
                origin,
                (place, new_id()),
                retry,
                kept,
            )
            # 取り分けている間に行が足されていれば, その記録から決め直す
            if found != await run_in_threadpool(
                self.store.first_held, problem, theme_id
            ):
                found, left = await read_held()
                if found and left and self.fits(found, origin, evaluation):
                    await self.discard(rows)
                    return found
            if found and left and found.added:
                if is_same_split(found.made, found.added, rows):
                    return await self.carry(found, rows, theme_id)
            rows = await self.follow(rows, found)
            await self.record(rows, found, theme_id)
            # 前の推論パッケージか前のデータから取り分けた行は, もう使わない
            await run_in_threadpool(self.store.clear_rows, rows.theme)

        return rows

    async def look_again(
        self,
        problem: str,
        view: Mapping[str, Any],
        detail: Mapping[str, Any],
        source: Source,
        attached: Attached,
        asked: Asked,
        reuse: bool = False,
        wait: bool = True,
    ) -> Looked:
        """
        1 つ目の答えを確定した後に学習し直したモデルを, 取り直した行で測る関数

        答えを確定し直すまで, 取り直した行をテーマには書かない. 取り直しても同
        じ行になるか, 取り直せなければ, 前の答えと同じ行で測る (学習に使った行は
        除かれる)

        Parameters
        ----------
        problem: str
            問題の識別子
        view: Mapping[str, Any]
            問題の設定の段階の GET /problems/{識別子} の応答
        detail: Mapping[str, Any]
            推論の段階の GET /results/{識別子} の応答
        source: Source
            答えの元にするもの
        attached: Attached
            問題の付いたテーマと問い (renews が True を返すもの)
        asked: Asked
            書きかけの問い方と線
        reuse: bool = False
            覚えている結果があれば, 答えだけを求め直すか
        wait: bool = True
            前に取り直せなかったか, 時間内に測り終わらなかったものを, もう一度
            試すか

        Returns
        ----------
        looked: Looked
            測って分かったこと
        """
        rows = note = None
        used = used_evaluation(*attached)
        unit = data_unit(used.data if used else None)
        try:
            rows = await self.retake(
                problem,
                view,
                detail,
                attached,
                wait and not reuse,
                source.kept,
            )
        except Unmatched as error:
            why = first_reason(error.why, unit)
            note = worded(KEPT_ROWS, unit).format(why)
        if rows is not None:
            attached = renewed_attached(attached, rows)
            note = worded(RENEWED_ROWS, unit)
        standing = await self.measures.look(
            problem,
            attached,
            used.method if used else None,
            source,
            asked,
            reuse,
            wait,
        )
        looked = Looked(standing, attached, rows, note)

        return looked

    async def retake(
        self,
        problem: str,
        view: Mapping[str, Any],
        detail: Mapping[str, Any],
        attached: Attached,
        retry: bool,
        kept: bool = False,
    ) -> Optional[FirstRows]:
        """
        学習し直したモデルに合わせて, 評価に使う行を取り直す関数

        別の行になれば, 前の行に後から足した行が外れたことを記録に残す

        Parameters
        ----------
        problem: str
            問題の識別子
        view: Mapping[str, Any]
            問題の設定の段階の GET /problems/{識別子} の応答
        detail: Mapping[str, Any]
            推論の段階の GET /results/{識別子} の応答
        attached: Attached
            問題の付いたテーマと問い
        retry: bool
            前に取り直せなかったものを, もう一度試すか
        kept: bool = False
            前に取り直した行だけを使うか

        Returns
        ----------
        rows: Optional[FirstRows]
            取り直した行. 今の評価の行 (後から行を足してあれば, 足す前の行) と同じにな
            り, その行が残っていれば None

        Raises
        ----------
        Unmatched
            取り直せない場合
        ThemeError
            待っている間に, ほかの画面でテーマが直されているか, 取り直した行を記録する
            ときに前の記録か問いの評価が替わっているか, 前に取り直した行だけを使うのに,
            取り直しをまだ試していなければ 409. 取り分けている間に消されていれば 404
        """
        stored, evaluation = attached[0], used_evaluation(*attached)
        made = evaluation.set_aside if evaluation else None
        if evaluation is None or made is None:
            return None
        origin = await read_origin(view, detail)
        used = evaluation

        async def read_held() -> tuple[Optional[FirstRows], bool]:
            held = await run_in_threadpool(
                self.store.again_held, stored.id, problem
            )
            whole = (
                held is not None
                and held.evaluation == used.id
                and await run_in_threadpool(is_whole, held)
            )
            return held, whole

        def fits(held: Optional[FirstRows], whole: bool) -> bool:
            return (
                held is not None
                and whole
                and Origin(held.bundle, held.made.original_digest) == origin
            )

        async with self.lock_of(problem, stored):
            now = await run_in_threadpool(self.store.read, stored.id)
            open_theme(now, stored.revision)
            found, left = await read_held()
            if fits(found, left):
                return found
            settled = (origin, made.evaluation_digest)
            lost = evaluation.data is None or await run_in_threadpool(
                is_changed, evaluation.data, made.evaluation_digest
            )
            if self.settled.get(problem) == settled and not lost:
                return None
            ids = (stored.id, evaluation.id)
            rows = await self.cut(
                problem, view, problem_data(view), origin, ids, retry, kept
            )
            # 取り分けている間に行が足されていれば, その記録から決め直す
            if found != await run_in_threadpool(
                self.store.again_held, stored.id, problem
            ):
                found, left = await read_held()
                if fits(found, left):
                    await self.discard(rows)
                    return found
            if not lost and is_same_split(made, evaluation.added, rows):
                await self.discard(rows)
                self.settled[problem] = settled
                if found is not None:
                    await self.turn_back(found, evaluation)
                return None
            if found and left and found.added:
                if is_same_split(found.made, found.added, rows):
                    return await self.carry(found, rows, stored.id)
            rows = await self.follow(rows, found, evaluation)
            await self.record(rows, found, stored.id)
            # 前に取り直して確定しなかった行は, もう使わない
            await run_in_threadpool(self.store.clear_rows, stored.id)

        return rows

    def fits(
        self, rows: FirstRows, origin: Origin, evaluation: EvaluationInput
    ) -> bool:
        """
        前に取り分けた行を, そのまま使えるかを返す関数

        Parameters
        ----------
        rows: FirstRows
            前に取り分けた行
        origin: Origin
            今の推論パッケージとデータ
        evaluation: EvaluationInput
            書きかけの評価

        Returns
        ----------
        fits: bool
            同じ推論パッケージで, 同じデータから取り分けていれば True
        """
        original = rows.made.original
        fits = (
            Origin(rows.bundle, rows.made.original_digest) == origin
            and evaluation.data is not None
            and evaluation.data.source == original.source
            and same_reading(evaluation.data, original)
        )

        return fits

    async def cut(
        self,
        problem: str,
        view: Mapping[str, Any],
        used: Optional[EvaluationData],
        origin: Origin,
        ids: tuple[str, str],
        retry: bool,
        kept: bool = False,
    ) -> FirstRows:
        """
        評価に使う行を取り分けて, 表に書く関数

        Parameters
        ----------
        problem: str
            問題の識別子
        view: Mapping[str, Any]
            問題の設定の段階の GET /problems/{識別子} の応答
        used: Optional[EvaluationData]
            評価に書くデータ
        origin: Origin
            推論パッケージとデータ
        ids: tuple[str, str]
            行を置くテーマと, その行を使う評価の識別子
        retry: bool
            前に取り分けられなかったものを, もう一度試すか
        kept: bool = False
            前に試したことだけを使い, 取り分けずに断るか

        Returns
        ----------
        rows: FirstRows
            取り分けた行. record で書くまで, 記録は残らない

        Raises
        ----------
        Unmatched
            取り分けられない場合. 前に取り分けられなかったものを試さないときも同じ
        ThemeError
            前に試したことだけを使うのに, まだ試していなければ 409
        """
        before, why = self.failed.get(problem, (None, None))
        if why is not None and before == origin and not retry:
            raise Unmatched(why)
        if kept:
            raise ThemeError(409, UNKEPT)
        theme_id, evaluation_id = ids
        place = self.store.rows_place(theme_id)
        try:
            data = problem_data(view)
            if data is None:
                raise Unmatched(UNREAD)
            if used is None or used.source != data.source:
                raise Unmatched(OTHER_DATA)
            if not same_reading(data, used):
                raise Unmatched(OTHER_DATA)
            table, made = await cut_rows(
                self.problems,
                origin.bundle,
                problem,
                data,
                used,
                origin.digest,
                place,
            )
        except BaseException as error:
            await self.remove(theme_id, place)
            if isinstance(error, Unmatched):
                self.failed[problem] = (origin, error.why)
            raise
        self.failed.pop(problem, None)
        # 取り分けられたので, 学習に使ったものは全てこのデータにある
        self.measures.tracing.remember_found(
            problem, origin.bundle, ProblemRows(data, origin.digest, ()), True
        )
        rows = FirstRows(
            theme=theme_id,
            evaluation=evaluation_id,
            bundle=origin.bundle,
            data=table,
            made=made,
        )

        return rows

    async def carry(
        self, before: FirstRows, rows: FirstRows, theme_id: Optional[str]
    ) -> FirstRows:
        """
        取り分け直しても同じ行だったときに, 後から行を足した記録を使い続ける関数

        Parameters
        ----------
        before: FirstRows
            後から行を足した, 前の記録
        rows: FirstRows
            取り分け直した行. 使わずに消す
        theme_id: Optional[str]
            問題の付いた問いのあるテーマの識別子. まだテーマに付いていなければ None

        Returns
        ----------
        carried: FirstRows
            推論パッケージだけを, 学習し直したモデルのものにした前の記録

        Raises
        ----------
        Unmatched
            書けない場合. 前の記録は元のまま
        ThemeError
            取り分けている間に, テーマが消されていれば 404, 記録が替わっていれば 409
        """
        carried = before.model_copy(
            update={"bundle": rows.bundle, "back": None}
        )
        await self.discard(rows)
        try:
            await run_in_threadpool(
                self.store.write_first, carried, before, theme_id
            )
        except OSError as error:
            raise self.unwritten(rows, error) from error

        return carried

    async def record(
        self,
        rows: FirstRows,
        before: Optional[FirstRows],
        theme_id: Optional[str],
    ) -> None:
        """
        取り分けた行が, どの問題のものかを書いておく関数

        Parameters
        ----------
        rows: FirstRows
            取り分けた行
        before: Optional[FirstRows]
            今ある記録. 無ければ None
        theme_id: Optional[str]
            問題の付いた問いのあるテーマの識別子. まだテーマに付いていなければ None

        Returns
        ----------
        None

        Raises
        ----------
        Unmatched
            書けない場合. 行の表も消す
        ThemeError
            取り分けている間に, テーマが消されていれば 404, 記録が替わっていれば 409.
            行の表も消す
        """
        try:
            await run_in_threadpool(
                self.store.write_first, rows, before, theme_id
            )
        except BaseException as error:
            await self.discard(rows)
            if isinstance(error, OSError):
                raise self.unwritten(rows, error) from error
            raise

    def unwritten(self, rows: FirstRows, error: OSError) -> Unmatched:
        """
        取り分けた行の記録を書けなかったことを, 取り分けられなかったものとして覚える関数

        Parameters
        ----------
        rows: FirstRows
            取り分けた行
        error: OSError
            書けなかったときの例外

        Returns
        ----------
        failure: Unmatched
            取り分けられないことの例外
        """
        LOGGER.warning("取り分けた行の記録を書けません: %s", error)
        origin = Origin(rows.bundle, rows.made.original_digest)
        self.failed[rows.made.problem] = (origin, UNFINISHED)

        return Unmatched(UNFINISHED)

    async def discard(self, rows: FirstRows) -> None:
        """
        取り分けた行を, 使わずに消す関数

        Parameters
        ----------
        rows: FirstRows
            取り分けた行

        Returns
        ----------
        None
        """
        await self.remove(rows.theme, Path(rows.data.source).parent)

    async def remove(self, theme_id: str, place: Path) -> None:
        """
        記録に残らない行の表を消す関数

        Parameters
        ----------
        theme_id: str
            行を置いたテーマの識別子
        place: Path
            行の表のフォルダ

        Returns
        ----------
        None
        """
        await run_in_threadpool(self.store.drop_rows, theme_id, place)
