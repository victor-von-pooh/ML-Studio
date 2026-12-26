"""
問題の答えを確定し, 次の問いへ進む API のモジュール

使う人には 1 回の操作に見えるが, 中では, 答えと次の問いをテーマに書くこと,
評価に使う行を取り分けること, 残りの行で次の問いの問題を作ること, 問いと評価を
問題に書くことの 4 つを行う. 書いた文を失わないよう, 先にテーマへ書く. その後で
問題を作れなくても, 答えと次の問いは残り, テーマの画面から問題だけを作り直せる.
作った問題を問いにつなげなければ, 作った問題を消す
"""

import asyncio
from typing import Any, Optional

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, is_identifier
from ml_studio.theme_api import check_evidence, read_view
from ml_studio.theme_drafts import (
    answer_draft,
    evaluation_draft,
    evidence_drafts,
    goal_draft,
    limit_drafts,
    mapping,
    question_draft,
    read_settings,
)
from ml_studio.theme_problems import (
    ThemeProblems,
    problem_name,
    source_problem,
)
from ml_studio.theme_records import AnswerInput, Passed, Seen
from ml_studio.theme_results import (
    VERDICT_DRAFTS,
    check_decided,
    choices_of,
    level_of,
    read_source,
    used_evaluation,
)
from ml_studio.theme_rows import UNPASSED, Handed, hand_rows, has_table, whole
from ml_studio.theme_store import (
    CHANGED_THEME,
    TAKEN_QUESTION,
    StoredTheme,
    ThemeError,
    ThemeStore,
    get_question,
    open_theme,
    shown,
)

# 答えの元にする問題を開けないときの文
MISSING_PROBLEM = "この問題は一覧にありません。"
BROKEN_PROBLEM = (
    "この問題のファイルを読めないので、答えを確定できません。問題の設定の"
    "段階で開いて、直し方を確かめてください。"
)

# 画面を開いた後に, 元にする推論の結果が替わったときの文
CHANGED_RESULT = (
    "画面を開いた後に、推論の結果が新しくなりました。画面を開き直して、新しい"
    "結果を見てから答えを確定してください。"
)

# 次の問いの問題を作れないときの文
NO_SOURCE = "引き継ぐ元の問題が残っていないので、次の問いの問題を作れません。"
NOT_MADE = (
    "次の問いの問題を作れませんでした。ディスクの空きと、前の問題のデータが"
    "あるかを確かめてください。"
)
LEFT_BEHIND = (
    "次の問いの問題「{}」を作りましたが、問いにつなげませんでした。ホームで"
    "この問題を消してから、もう一度作ってください。"
)


async def create_next(
    problems: ThemeProblems, source: str, name: str, handed: Handed
) -> tuple[str, Passed]:
    """
    次の問いの問題を作る関数

    取り分けた残りの行を問題の設定の段階が読めないときは, 前の問題のデータを
    丸ごと渡して作る

    Parameters
    ----------
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    source: str
        引き継ぐ元の問題の識別子
    name: str
        作る問題の名前
    handed: Handed
        渡すデータと, 問いに残す記録

    Returns
    ----------
    created: tuple[str, Passed]
        作った問題の識別子と, 渡したデータの記録

    Raises
    ----------
    ThemeError
        問題を作れなければ 502
    """
    try:
        made = await problems.create(source, name, handed.data)
    except StageError as error:
        if handed.data is None or error.status != 400:
            raise ThemeError(502, NOT_MADE) from error
        return await create_next(problems, source, name, whole(UNPASSED))

    return made, handed.passed


async def make_problem(
    problems: ThemeProblems,
    store: ThemeStore,
    theme_id: str,
    question_id: str,
    reuse: bool = False,
) -> StoredTheme:
    """
    まだ問題の無い問いの問題を作り, 問いに付ける関数

    前のモデルと次のモデルを同じ行で比べられるように, 評価に使う行を除いた
    データを渡す (hand_rows). 問題が消えた問いにも, 新しい問題を作って付け
    直せる

    Parameters
    ----------
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    store: ThemeStore
        テーマの記録
    theme_id: str
        テーマの識別子
    question_id: str
        問いの識別子
    reuse: bool = False
        もう問題のある問いを, 断らずにそのまま返すか

    Returns
    ----------
    stored: StoredTheme
        問題を付けたテーマ

    Raises
    ----------
    ThemeError
        もう問題があるか, 引き継ぐ元の問題が無ければ 409, 問題を作れなければ
        502. 問いに付けられなければ, 作った問題を消して, 付けられない理由
    StageError
        問題の一覧を読めない場合
    """
    async with problems.making[theme_id]:
        found = await run_in_threadpool(store.read, theme_id)
        theme = open_theme(found, None)
        question = get_question(theme, question_id)
        names = await problems.names()
        if question.problem in names:
            if reuse:
                return found
            raise ThemeError(409, TAKEN_QUESTION)
        source = source_problem(theme, question, names)
        if source is None:
            raise ThemeError(409, NO_SOURCE)
        name = problem_name(question)
        handed = await hand_rows(problems, store, found, question, source)
        made, passed = await create_next(problems, source, name, handed)
        try:
            stored = await run_in_threadpool(
                store.attach,
                theme_id,
                question_id,
                made,
                question.problem,
                passed,
            )
        except ThemeError as error:
            if not await problems.discard(made):
                left = LEFT_BEHIND.format(shown(name))
                raise ThemeError(500, left) from error
            raise

    return stored


def add_answer_routes(
    api: FastAPI, problems: ThemeProblems, store: ThemeStore
) -> None:
    """
    答えを確定する API を, ホームと問題のページの API に足す関数

    Parameters
    ----------
    api: FastAPI
        ホームと問題のページの API (テーマの API を足したもの)
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    store: ThemeStore
        テーマの記録

    Returns
    ----------
    None
    """

    async def check_listed(problem: str) -> None:
        """
        問題が一覧にあるかを確かめる関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            一覧に無い問題は 404
        """
        if not is_identifier(problem) or problem not in await problems.names():
            raise ThemeError(404, MISSING_PROBLEM)

    async def read_optional(
        stage: str, name: str, identifier: Optional[str]
    ) -> dict[str, Any]:
        """
        読めなくても答えは書ける, 推論の結果か実験の中身を読む関数

        Parameters
        ----------
        stage: str
            段階の鍵
        name: str
            段階の API のパスの頭 (results か jobs)
        identifier: Optional[str]
            推論の結果か実験のジョブの識別子. 無ければ None

        Returns
        ----------
        body: dict[str, Any]
            段階の応答. 読むものが無いか読めなければ空
        """
        if identifier is None:
            return {}
        stages = problems.client.for_request(problems.seconds)
        try:
            body = mapping(await stages.get(stage, f"/{name}/{identifier}"))
        except StageError:
            return {}

        return body

    @api.get("/problems/{problem}/answer")
    async def get_answer(problem: str) -> dict[str, Any]:
        """
        答えを確定する画面の, 今のテーマと下書きを返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        body: dict[str, Any]
            problem (id と name), theme (付いているテーマの theme_view の値.
            付いていなければ None), question (付いている問いの識別子),
            result (答えの元にした推論の結果の id と level (判定の色).
            無ければ None), renewed (答えを確定した後に新しい結果が出たか),
            draft (goal, question, evaluation, answer, verdict, evidence,
            limits の下書き), verdicts (「使ってよいか」で選べる答え),
            undecided (「どうなっているか」のほかの問い方で, 答えを言い
            切れない理由. 言い切れるときは None), sets_aside (次の問いへ
            進むと, 評価に使う行を取り分けるか. 時間がかかることを画面が
            先に伝えるため)
        """
        await check_listed(problem)
        try:
            view = mapping(
                await problems.owner.for_request(problems.seconds).get(
                    "problem", f"/problems/{problem}"
                )
            )
        except StageError as error:
            if error.status is None:
                raise
            raise ThemeError(409, BROKEN_PROBLEM) from error
        attached = await run_in_threadpool(store.attached, problem)
        source = await read_source(
            problems, problem, attached[1] if attached else None
        )
        result = source.result
        detail, job = await asyncio.gather(
            read_optional("infer", "results", (result or {}).get("id")),
            read_optional("train", "jobs", (result or {}).get("job")),
        )
        settings = read_settings(view)
        evaluation = evaluation_draft(settings)
        used = attached and used_evaluation(*attached)
        method = used.method if used else evaluation["method"]
        verdicts, undecided = choices_of(source, method)
        body = {
            "problem": {"id": problem, "name": settings.name},
            "theme": (
                await read_view(problems, attached[0]) if attached else None
            ),
            "question": attached[1].id if attached else None,
            "result": (
                {"id": result["id"], "level": level_of(source)}
                if result
                else None
            ),
            "renewed": source.renewed,
            "draft": {
                "goal": goal_draft(settings),
                "question": question_draft(settings),
                "evaluation": evaluation,
                "answer": answer_draft(settings, result),
                "verdict": VERDICT_DRAFTS.get(level_of(source)),
                "evidence": (
                    evidence_drafts(problem, result, job) if result else []
                ),
                "limits": limit_drafts(detail),
            },
            "verdicts": verdicts,
            "undecided": undecided,
            "sets_aside": (
                method == "fixed"
                and not (used and used.set_aside)
                and result is not None
                and not source.parted
                and has_table(view)
            ),
        }

        return body

    @api.post("/problems/{problem}/answer", status_code=201)
    async def confirm_answer(
        problem: str, body: AnswerInput
    ) -> dict[str, Any]:
        """
        問題の答えを確定し, 次の問いがあれば, その問題を作る関数

        Parameters
        ----------
        problem: str
            問題の識別子
        body: AnswerInput
            question, conclusion, next_question と, 見ていたテーマの revision
            と推論の結果の result. まだテーマに付いていない問題では, revision
            の代わりに goal と evaluation

        Returns
        ----------
        view: dict[str, Any]
            theme (theme_view の値), question (確定した問いの識別子), next
            (次の問いの question と problem の識別子. 次の問いを送らなければ
            None), failure (答えは確定したが, 次の問いの問題を作れなかった
            理由. 作れたら None. このとき next の problem は None で, 問い
            ごと消されていれば next も None)
        """
        await check_listed(problem)
        # 見ていた後に変わっていれば, 中身を確かめる前に知らせる (中身の断り方
        # は, 変わる前のテーマを見て書いた人には意味が通らないため)
        attached = await run_in_threadpool(store.attached, problem)
        if attached is not None:
            open_theme(attached[0], body.revision or "")
        elif body.revision is not None:
            raise ThemeError(409, CHANGED_THEME)
        if body.conclusion is not None:
            question = attached[1] if attached else None
            await check_evidence(problems, question, body.conclusion.evidence)
            source = await read_source(problems, problem, question)
            if body.result != (source.result and source.result["id"]):
                raise ThemeError(409, CHANGED_RESULT)
            used = used_evaluation(*attached) if attached else body.evaluation
            check_decided(
                source,
                used.method if used else None,
                body.question.kind,
                body.conclusion.verdict,
            )
        answered = await run_in_threadpool(store.answer, problem, body)
        stored, failure = answered.stored, None
        if answered.next_id is not None:
            try:
                stored = await make_problem(
                    problems, store, stored.id, answered.next_id, reuse=True
                )
            except ThemeError as error:
                failure = error.detail
            except StageError:
                failure = NOT_MADE
        if failure is not None:
            # 問題を作っている間に, 別の窓で直されていることがある
            stored = await run_in_threadpool(store.read, stored.id)
        added = (
            stored.theme.question(answered.next_id)
            if stored.theme and answered.next_id
            else None
        )
        following = (
            {"question": added.id, "problem": added.problem} if added else None
        )
        view = {
            "theme": await read_view(problems, stored),
            "question": answered.question_id,
            "next": following,
            "failure": failure,
        }

        return view

    @api.post(
        "/themes/{theme_id}/questions/{question_id}/problem", status_code=201
    )
    async def add_problem(
        theme_id: str, question_id: str, body: Seen
    ) -> dict[str, Any]:
        """
        まだ問題の無い問いの問題を, 前の問題の答えとデータを引き継いで作る
        関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        body: Seen
            見ていたテーマの revision

        Returns
        ----------
        view: dict[str, Any]
            問題を付けたテーマ (theme_view の値)
        """
        found = await run_in_threadpool(store.read, theme_id)
        open_theme(found, body.revision)
        stored = await make_problem(problems, store, theme_id, question_id)
        view = await read_view(problems, stored)

        return view
