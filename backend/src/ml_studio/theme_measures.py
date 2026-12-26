"""
前のモデルと同じ行で測った結果を, 推論の段階から受け取るモジュール

測るのは推論の段階で, ここは何を測るかを決めて渡し, 返事を覚えておくだけに
する. 数の計算と「使ってよいか」の答えは ML-Quest のものをそのまま使い, ここ
では決め直さない

返事は問題ごとに 1 つだけ覚える. 線を書き換えるたびに測り直さず, 番号で答えを
求め直すためと, 時間内に終わらなかった評価を, 確定するときにもう一度待たせない
ため. ML-Studio を起動し直すと忘れるが, 推論の段階が同じものを測った結果を残し
ているので, もう一度測ってもすぐに返る
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Mapping
from typing import Any, NamedTuple, Optional

from ml_quest import with_theme
from ml_quest.parts import THEME_KEY

from ml_studio.stages import StageError, is_identifier, text
from ml_studio.theme_drafts import mapping
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    Evaluation,
    Question,
    Theme,
    shared_evaluation,
)
from ml_studio.theme_results import (
    Choices,
    Measured,
    Source,
    decide,
    is_measured,
    used_evaluation,
)
from ml_studio.theme_rows import (
    MAKE_BUNDLE,
    NO_BUNDLE,
    Unmatched,
    Why,
    answer_bundle,
    is_broken,
)
from ml_studio.theme_store import Attached, StoredTheme, ThemeError

LOGGER = logging.getLogger(__name__)

# 測り終えるのを待つ秒数の上限. 超えても推論の段階は測り続けるので, 後でもう
# 一度測ると, その結果を受け取れる
MEASURE_SECONDS = 300.0

# 測れない理由の文
LOST_BUNDLE = (
    "推論の結果の元の推論パッケージが残っていません。推論の段階で登録し直して"
    "推論してください。"
)
BROKEN_NEW = (
    f"推論パッケージのファイルが、消えたか壊れています。{MAKE_BUNDLE}その後で"
    "推論し直すと測れます。"
)
REMAKE_OTHER = (
    f"前の問題の{MAKE_BUNDLE}その後で推論し、前の問いの答えを確定し直すと比べ"
    "られます。"
)
LOST_OTHER = f"前のモデルの推論パッケージが残っていません。{REMAKE_OTHER}"
BROKEN_OTHER = (
    "前のモデルの推論パッケージのファイルが、消えたか壊れています。"
    f"{REMAKE_OTHER}"
)
UNREAD_OTHER = "前のモデルの推論パッケージを読めませんでした。"
NO_ANSWERED = "前の問いの答えの根拠に、推論の結果がありません。"
UNREACHED = "時間内に測り終わりませんでした。しばらくしてから、もう一度測ってください。"
UNMEASURED = "推論の段階が、測った結果を返しませんでした。"

# 画面を開いた後に, 測った結果が替わったときの文
CHANGED_ROWS = (
    "画面を開いた後に、前のモデルと同じ行で測った結果が変わりました。画面を"
    "開き直して、新しい結果を見てから答えを確定してください。"
)


# 測るもの. bundle は新しいモデル, other は前のモデルの推論パッケージ (無ければ
# None で, lost に理由), evaluation は ML-Quest がそろえた評価 (バージョン入り)
class Subject(NamedTuple):
    bundle: str
    other: Optional[str]
    lost: Optional[str]
    evaluation: dict[str, Any]

    def key(self) -> tuple[Optional[str], ...]:
        """
        同じものを測るかを見分ける値を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        key: tuple[Optional[str], ...]
            2 つの推論パッケージと, 評価のバージョン
        """
        key = (self.bundle, self.other, self.evaluation["version"])

        return key


# 答えを求める問い. 文は答えに関わらないので, 今の問いのものを使う
class Asked(NamedTuple):
    kind: str
    line: Optional[float]
    margin: Optional[float]


def shared_question(question: Question, asked: Asked) -> dict[str, Any]:
    """
    問いを, 測る API に渡す形にする関数

    Parameters
    ----------
    question: Question
        テーマの中の問い
    asked: Asked
        書きかけの問い方と線

    Returns
    ----------
    content: dict[str, Any]
        ML-Quest の問いの形 (値の無い項目は除く)
    """
    content = {
        "id": question.id,
        "text": question.text,
        "kind": asked.kind,
        "line": asked.line if asked.kind == "usable" else None,
        "margin": asked.margin if asked.kind == "choose" else None,
    }
    found = {key: value for key, value in content.items() if value is not None}

    return found


def question_body(
    question: Question, asked: Asked, compared: bool
) -> dict[str, Any]:
    """
    測る API に送る内容のうち, 答えを求める問いの項目を作る関数

    Parameters
    ----------
    question: Question
        テーマの中の問い
    asked: Asked
        書きかけの問い方と線
    compared: bool
        前のモデルと比べられるか

    Returns
    ----------
    body: dict[str, Any]
        question だけの項目. 答えの出ない問い (「どうなっているか」と, 前の
        モデルと比べられない「どれにするか」) では空
    """
    answered = asked.kind == "usable" or (asked.kind == "choose" and compared)
    body = {"question": shared_question(question, asked)} if answered else {}

    return body


def measured_evaluation(
    theme: Theme, question: Question, evaluation: Evaluation
) -> dict[str, Any]:
    """
    評価を, 測る API に渡す形にする関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    evaluation: Evaluation
        問いが使う評価

    Returns
    ----------
    content: dict[str, Any]
        ML-Quest の with_theme がそろえた, バージョンの入った評価 (問題に書く
        ものと同じ形)
    """
    asked = Asked(question.kind, question.line, question.margin)
    written = with_theme(
        {},
        theme.id,
        shared_question(question, asked),
        shared_evaluation(evaluation),
    )
    content: dict[str, Any] = written[THEME_KEY]["evaluation"]

    return content


def previous_question(theme: Theme, question: Question) -> Optional[Question]:
    """
    前のモデルを作った問いを返す関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い

    Returns
    ----------
    previous: Optional[Question]
        前提にした問いのうち, 答えの根拠に推論の結果がある最初のもの.
        無ければ None
    """
    premises = [theme.question(item.question) for item in question.premises]
    previous = next(
        (
            item
            for item in premises
            if item is not None
            and (latest := item.latest()) is not None
            and any(found.kind == "result" for found in latest.evidence)
        ),
        None,
    )

    return previous


def failure_text(error: StageError) -> str:
    """
    測れなかったエラーを, 画面に出す理由の文にする関数

    Parameters
    ----------
    error: StageError
        段階の API のエラー

    Returns
    ----------
    reason: str
        理由. 段階が 400 で断ったときは, 段階の文 (使う人に向けて, 何を直せば
        測れるかを書いたもの)
    """
    reason = UNMEASURED
    if error.status is None:
        reason = UNREACHED
    elif error.status == 404:
        reason = LOST_BUNDLE
    elif error.status == 400 and text(error.detail):
        reason = str(error.detail)

    return reason


# 測った結果を受け取り, 問題ごとに覚えておくもの
class Measures:
    def __init__(self, problems: ThemeProblems):
        self.problems = problems
        # 問題の識別子から, 測ったもの (Subject.key) と結果
        self.taken: dict[str, tuple[tuple[Optional[str], ...], Measured]] = {}
        # 測るのは, 問題ごとに 1 つずつ (測っている間に線を直した画面や, もう
        # 1 つの窓が, 同じものを重ねて測らないように)
        self.locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def subject(
        self,
        stored: StoredTheme,
        question: Question,
        evaluation: Evaluation,
        result: str,
    ) -> Subject:
        """
        何を何で測るかを決める関数

        Parameters
        ----------
        stored: StoredTheme
            問いのあるテーマ
        question: Question
            テーマの中の問い
        evaluation: Evaluation
            問いが使う評価
        result: str
            答えの元にする推論の結果の識別子

        Returns
        ----------
        subject: Subject
            測るもの. 前のモデルが分からないときも, 新しいモデルは測れる

        Raises
        ----------
        Unmatched
            推論の結果か, その推論パッケージが分からない場合
        """
        stages = self.problems.client.for_request(self.problems.seconds)
        try:
            detail = mapping(await stages.get("infer", f"/results/{result}"))
        except StageError as error:
            gone = error.status == 404
            why = Why(LOST_BUNDLE if gone else UNMEASURED)
            raise Unmatched(why) from error
        bundle = text(detail.get("bundle_id"))
        if stored.theme is None or not is_identifier(bundle):
            raise Unmatched(Why(LOST_BUNDLE))

        previous = previous_question(stored.theme, question)
        other, lost = None, None if previous else NO_ANSWERED
        if previous is not None:
            try:
                other = await answer_bundle(self.problems, previous)
            except Unmatched as error:
                gone = error.why == NO_BUNDLE
                lost = LOST_OTHER if gone else UNREAD_OTHER
        subject = Subject(
            str(bundle),
            other,
            lost,
            measured_evaluation(stored.theme, question, evaluation),
        )

        return subject

    async def measure(
        self, subject: Subject, question: Question, asked: Asked
    ) -> Measured:
        """
        推論の段階に測ってもらう関数

        Parameters
        ----------
        subject: Subject
            測るもの
        question: Question
            テーマの中の問い
        asked: Asked
            書きかけの問い方と線

        Returns
        ----------
        measured: Measured
            測った結果か, 測れない理由
        """
        body = {
            "evaluation": subject.evaluation,
            "set_aside": True,
            **question_body(question, asked, subject.other is not None),
        }
        if subject.other is not None:
            body["other_bundle"] = subject.other
        try:
            reply = await self.problems.owner.post(
                "infer",
                f"/bundles/{subject.bundle}/measure",
                body,
                timeout=MEASURE_SECONDS,
            )
        except StageError as error:
            LOGGER.warning("測れません (状態 %s)", error.status)
            # どちらの推論パッケージが無いのかは分からないので, 前のモデルを
            # 外して新しいモデルだけを測ってみる
            if error.status == 404 and subject.other is not None:
                alone = subject._replace(other=None, lost=LOST_OTHER)
                return await self.measure(alone, question, asked)
            broken = error.status == 400 and await is_broken(
                self.problems, subject.bundle
            )
            reason = BROKEN_NEW if broken else failure_text(error)
            return Measured(None, reason)
        if not mapping(mapping(reply).get("measurement")).get("id"):
            return Measured(None, UNMEASURED)
        # 前のモデルを測れなかったときの, 差の側の理由は「測れなかった」とだけ
        # 書いてあるので, 測れなかった訳のほうに替える
        lost, other = subject.lost, mapping(reply.get("other"))
        if subject.other is not None and not other.get("measurement"):
            broken = await is_broken(self.problems, subject.other)
            lost = BROKEN_OTHER if broken else text(other.get("reason"))
        if lost is not None:
            reply = {**reply, "gap_reason": lost}
        measured = Measured(reply)

        return measured

    async def judge(
        self, reply: Mapping[str, Any], question: Question, asked: Asked
    ) -> dict[str, Any]:
        """
        前に測った結果から, 測り直さずに答えだけを求め直す関数

        Parameters
        ----------
        reply: Mapping[str, Any]
            前の返事
        question: Question
            テーマの中の問い
        asked: Asked
            書きかけの問い方と線

        Returns
        ----------
        renewed: dict[str, Any]
            答えを替えた返事. 測った数は変わらないので, 前のまま

        Raises
        ----------
        StageError
            測った結果が消えているか, 推論の段階が答えない場合
        """
        numbers = {
            key: mapping(mapping(reply.get(key)).get("measurement")).get("id")
            for key in ("current", "other")
        }
        body = question_body(question, asked, numbers["other"] is not None)
        found = {"answer": None, "answer_reason": None}
        if body:
            answered = await self.problems.owner.for_request(
                self.problems.seconds
            ).post(
                "infer",
                "/measurements/answer",
                {
                    **body,
                    **numbers,
                    "measurement": reply["measurement"]["id"],
                    "simple": mapping(reply.get("simple")).get("candidates"),
                    "set_aside": True,
                },
            )
            found = {key: answered[key] for key in found}
        renewed = {**reply, **found}

        return renewed

    async def read(
        self,
        problem: str,
        attached: Attached,
        result: str,
        asked: Asked,
        again: bool,
    ) -> Measured:
        """
        測った結果を返す関数. まだ測っていなければ測る

        Parameters
        ----------
        problem: str
            問題の識別子
        attached: Attached
            問題の付いたテーマと問い
        result: str
            答えの元にする推論の結果の識別子
        asked: Asked
            書きかけの問い方と線
        again: bool
            前に測った結果を使わず, 測る API をもう一度呼ぶか

        Returns
        ----------
        measured: Measured
            測った結果か, 測れない理由
        """
        stored, question = attached
        evaluation = used_evaluation(stored, question)
        if evaluation is None:
            return Measured(None, UNMEASURED)
        try:
            subject = await self.subject(stored, question, evaluation, result)
        except Unmatched as error:
            return Measured(None, error.why.reason)

        key, before = self.taken.get(problem, (None, None))
        if before is not None and key == subject.key() and not again:
            if before.reply is None:
                return before
            try:
                return Measured(
                    await self.judge(before.reply, question, asked)
                )
            except StageError as error:
                LOGGER.warning("答えを求め直せません (状態 %s)", error.status)
        measured = await self.measure(subject, question, asked)
        self.taken[problem] = (subject.key(), measured)

        return measured

    async def choose(
        self,
        problem: str,
        attached: Optional[Attached],
        method: Optional[str],
        source: Source,
        asked: Asked,
        again: bool = False,
    ) -> tuple[Optional[Measured], Choices]:
        """
        測る問いなら測り, 選べる答えを決める関数

        画面に出すときも, 答えを確定するときも, この関数で決める

        Parameters
        ----------
        problem: str
            問題の識別子
        attached: Optional[Attached]
            問題の付いたテーマと問い. まだ付いていなければ None
        method: Optional[str]
            評価の測り方. 評価が無ければ None
        source: Source
            答えの元にするもの
        asked: Asked
            書きかけの問い方と線
        again: bool = False
            前に測った結果を使わず, 測る API をもう一度呼ぶか

        Returns
        ----------
        chosen: tuple[Optional[Measured], Choices]
            測った結果 (測らない問いでは None) と, 選べる答え
        """
        measured = None
        if (
            attached is not None
            and source.result is not None
            and is_measured(attached, source)
        ):
            async with self.locks[problem]:
                measured = await self.read(
                    problem, attached, source.result["id"], asked, again
                )
        chosen = measured, decide(source, method, measured)

        return chosen


def check_measured(measured: Optional[Measured], seen: Optional[str]) -> None:
    """
    人が見ていた測った結果から, 替わっていないかを確かめる関数

    Parameters
    ----------
    measured: Optional[Measured]
        今の測った結果. 測らない問いでは None
    seen: Optional[str]
        人が見ていた測った結果の番号. 見ていなければ None

    Returns
    ----------
    None

    Raises
    ----------
    ThemeError
        違う結果になっていれば 409
    """
    if seen != (measured.number() if measured else None):
        raise ThemeError(409, CHANGED_ROWS)
