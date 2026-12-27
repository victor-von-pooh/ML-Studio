"""
まだテーマに付いていない問題を測るために, 評価に使う行を先に取り分けるモジュール

2 つ目からの問いは, 次の問題を作るときに取り分けた行で測る. 1 つ目の問いにはそれが
無いので, 答えを決める画面を開いたときに, 同じ選び方 (theme_rows) で取り分ける. 答え
を確定すると, その行がそのままテーマの評価に使う行になるので, 1 つ目の答えの数と, 次
の問いで前のモデルの欄に出る数が同じになる

新しい期間で測る評価では, 測る期間を推論の段階が選ぶので, 行を取り分けずに測る

行を置くのは, 答えを確定したときに使うテーマのフォルダ. 評価のバージョンは行の表の
場所からも決まるので, 確定した後に場所を動かすと, 測り直しになるため. 確定するまでは
テーマとして一覧に出さず, 問題の設定にも何も書かない
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple, Optional

from ml_quest import MEASURE_METHOD_NAMES
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import is_identifier, text
from ml_studio.theme_measures import (
    BROKEN_NEW,
    LOST_BUNDLE,
    Asked,
    Measures,
    Standing,
)
from ml_studio.theme_period import PERIOD_METHOD
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    AnswerInput,
    EvaluationInput,
    FirstRows,
    QuestionDraft,
    same_reading,
)
from ml_studio.theme_results import Measured, Source, decide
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
    file_digest,
    problem_data,
    problem_file,
)
from ml_studio.theme_store import (
    THEME_FILE,
    Attached,
    StoredTheme,
    ThemeStore,
    first_theme,
    new_id,
)

LOGGER = logging.getLogger(__name__)

# 測る項目の選択肢に無い項目を書いたときの理由
UNKNOWN_METRIC = "「{}」は、自動では測れない項目です。"

# 取り分けられない理由のうち, 前の問題の話として書いてあるものの, 1 つ目の問いで
# の言い方
FIRST_REASONS = {
    NOT_FILE: (
        "この問題のデータが 1 つの表のファイルではないので、評価に使う行を"
        "取り分けられません。"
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

# 測るだけのテーマに入れる, 目指すことと問いと比べるもの. 記録には残らない
UNWRITTEN = "まだ書いていません。"


# 何から取り分けるか. bundle は推論パッケージ, digest は問題のデータのファイルの
# sha256
class Origin(NamedTuple):
    bundle: str
    digest: str


# 測って分かったこと. standing は今の結果から言えること, attached は測る間だけ使う
# テーマと問い, rows は先に取り分けた行 (取り分けられなければどちらも None. 新しい期
# 間で測るときは rows だけが None)
class Looked(NamedTuple):
    standing: Standing
    attached: Optional[Attached]
    rows: Optional[FirstRows]


def first_reason(why: Why) -> str:
    """
    取り分けられない理由を, 1 つ目の問いでの言い方にする関数

    Parameters
    ----------
    why: Why
        取り分けられない理由

    Returns
    ----------
    reason: str
        画面に出す文. 推論の段階が返した理由は, そのまま
    """
    reason = FIRST_REASONS.get(why, why.reason)

    return reason


def first_attached(
    problem: str,
    rows: Optional[FirstRows],
    evaluation: EvaluationInput,
    kind: str,
    directory: Path,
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

    Returns
    ----------
    attached: Attached
        テーマと, その 1 つ目の問い
    """
    question = QuestionDraft(text=UNWRITTEN, kind=kind, compare=[UNWRITTEN])
    data = AnswerInput(
        goal=UNWRITTEN, evaluation=evaluation, question=question
    )
    theme = first_theme(problem, data, rows)
    path = directory / theme.id / THEME_FILE
    attached = (
        StoredTheme(theme.id, path, "", theme=theme),
        theme.questions[0],
    )

    return attached


# まだテーマに付いていない問題のために, 行を取り分けて覚えておくもの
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

        Returns
        ----------
        looked: Looked
            測って分かったこと. 測れなければ, 理由と, 推論の結果の判定で決め
            た答え
        """
        name, method = evaluation.metric.name, evaluation.method
        try:
            if method not in ("fixed", PERIOD_METHOD):
                words = OTHER_METHOD.format(MEASURE_METHOD_NAMES[method])
                raise Unmatched(Why(words))
            if name not in [item["name"] for item in metrics]:
                raise Unmatched(Why(UNKNOWN_METRIC.format(name)))
            if method == PERIOD_METHOD and evaluation.data is None:
                raise Unmatched(OTHER_DATA)
            rows = (
                await self.take(
                    problem, view, detail, evaluation, wait and not reuse
                )
                if method == "fixed"
                else None
            )
        except Unmatched as error:
            measured = Measured(None, first_reason(error.why))
            choices = decide(source, method, measured, asked.kind, first=True)
            return Looked(Standing(measured, choices, None, False), None, None)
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
        looked = Looked(standing, attached, rows)

        return looked

    async def take(
        self,
        problem: str,
        view: Mapping[str, Any],
        detail: Mapping[str, Any],
        evaluation: EvaluationInput,
        retry: bool,
    ) -> FirstRows:
        """
        評価に使う行を取り分ける関数. 前に取り分けた行が使えれば, それを返す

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

        Returns
        ----------
        rows: FirstRows
            取り分けた行

        Raises
        ----------
        Unmatched
            取り分けられない場合
        """
        bundle = text(detail.get("bundle_id"))
        if bundle is None or not is_identifier(bundle):
            raise Unmatched(NO_BUNDLE)
        place = problem_file(view)
        digest = await run_in_threadpool(file_digest, place) if place else None
        if digest is None:
            raise Unmatched(NOT_FILE)
        origin = Origin(bundle, digest)
        async with self.locks[problem]:
            found = await run_in_threadpool(self.store.read_first, problem)
            if found is not None and self.fits(found, origin, evaluation):
                return found
            before, why = self.failed.get(problem, (None, None))
            if why is not None and before == origin and not retry:
                raise Unmatched(why)
            try:
                rows = await self.cut(problem, view, evaluation, origin)
            except Unmatched as error:
                self.failed[problem] = (origin, error.why)
                raise
            self.failed.pop(problem, None)
            # 前の推論パッケージか前のデータから取り分けた行は, もう使わない
            if found is not None:
                await run_in_threadpool(self.store.drop_first, found.theme)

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
        evaluation: EvaluationInput,
        origin: Origin,
    ) -> FirstRows:
        """
        評価に使う行を取り分け, どの問題のものかを書いておく関数

        Parameters
        ----------
        problem: str
            問題の識別子
        view: Mapping[str, Any]
            問題の設定の段階の GET /problems/{識別子} の応答
        evaluation: EvaluationInput
            書きかけの評価
        origin: Origin
            推論パッケージとデータ

        Returns
        ----------
        rows: FirstRows
            取り分けた行

        Raises
        ----------
        Unmatched
            取り分けられない場合
        """
        data, used = problem_data(view), evaluation.data
        if data is None:
            raise Unmatched(UNREAD)
        if used is None or used.source != data.source:
            raise Unmatched(OTHER_DATA)
        if not same_reading(data, used):
            raise Unmatched(OTHER_DATA)
        theme_id = new_id()
        place = self.store.rows_place(theme_id)
        try:
            table, made = await cut_rows(
                self.problems,
                origin.bundle,
                problem,
                data,
                used,
                origin.digest,
                place,
            )
            rows = FirstRows(
                theme=theme_id,
                evaluation=new_id(),
                bundle=origin.bundle,
                data=table,
                made=made,
            )
            await run_in_threadpool(self.store.write_first, rows)
        except BaseException as error:
            # 記録に残らない表は, もう使われないので置いておかない
            await run_in_threadpool(self.store.drop_first, theme_id)
            if isinstance(error, OSError):
                LOGGER.warning("取り分けた行の記録を書けません: %s", error)
                raise Unmatched(UNFINISHED) from error
            raise

        return rows
