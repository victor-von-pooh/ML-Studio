"""
テーマの API (/api/studio/themes) のモジュール

ホームと問題のページの API (create_studio_api) に足して載せる. 読む API も
変える API もテーマの全体を返し, 見直しの印と, 付いている問題が今もあるかは
返すたびに決める
"""

from collections.abc import Mapping, Sequence
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import (
    StageClient,
    StageError,
    dicts,
    is_identifier,
    text,
)
from ml_studio.theme_records import (
    ConclusionInput,
    EvaluationInput,
    KeepInput,
    Question,
    QuestionInput,
    Theme,
    ThemeInput,
    current_versions,
    review_marks,
)
from ml_studio.theme_store import ThemeError, ThemeStore, get_question

# 付ける問題と根拠の問題が, 問題の一覧に無いときの文
MISSING_ATTACHED = "選んだ問題は一覧にありません。"
MISSING_EVIDENCE = "根拠に選んだ問題は一覧にありません。"

# 送られた内容を JSON として読めないときの文
UNREADABLE_BODY = "送られた内容を読めません。"

# 書いていない項目のエラーの種類 (pattern は, 空白だけのデータの場所)
EMPTY_ERRORS = ("missing", "string_too_short", "string_pattern_mismatch")

# 送られた項目 (並びの番号を除いて . でつないだ場所) の, エラーの文での呼び方.
# 無い場所は 1 つ上の呼び方を使う
FIELD_LABELS = {
    "goal": "目指すこと",
    "scope": "使う範囲",
    "name": "評価の名前",
    "metric": "主な項目",
    "metric.name": "主な項目の名前",
    "metric.better": "主な項目の良い向き",
    "guards": "守る線",
    "guards.name": "守る線の項目の名前",
    "guards.better": "守る線の良い向き",
    "guards.line": "守る線の値",
    "method": "測り方",
    "data": "データ",
    "data.source": "データの場所",
    "data.loader": "データの読み込み",
    "data.options": "データの読み方の設定",
    "text": "問いの文",
    "kind": "問い方",
    "evaluation": "使う評価",
    "line": "線",
    "margin": "気にしない差の範囲",
    "compare": "比べるもの",
    "premises": "前提にする結論",
    "problem": "付ける問題",
    "answer": "答え",
    "verdict": "使ってよいかの答え",
    "evidence": "根拠",
    "evidence.kind": "根拠の種類",
    "evidence.id": "根拠の識別子",
    "evidence.problem": "根拠の問題",
    "evidence.text": "根拠の説明",
    "limits": "限界",
    "next": "次にすること",
    "versions": "見ていた問いのバージョン",
}


def invalid_text(errors: Sequence[Any]) -> str:
    """
    形の違う内容のエラーを, 画面に出す 1 つの文にする関数

    Parameters
    ----------
    errors: Sequence[Any]
        pydantic のエラーの並び

    Returns
    ----------
    detail: str
        最初のエラーの文
    """
    error = errors[0]
    kind = error["type"]
    keys = [key for key in error["loc"][1:] if isinstance(key, str)]
    if kind == "json_invalid":
        return UNREADABLE_BODY
    if kind == "extra_forbidden":
        return f"{keys[-1]} という項目は使えません。"

    # 項目の呼び方 (表に無い場所は 1 つずつ上へたどる)
    label = None
    while keys and label is None:
        label = FIELD_LABELS.get(".".join(keys))
        keys = keys[:-1]
    context = error.get("ctx") or {}
    own = str(context["error"]) if kind == "value_error" else ""
    if label is None:
        # 問いの全体を見た決まりのエラーは, 決まりの文だけで分かる
        detail = own or UNREADABLE_BODY
    elif kind in EMPTY_ERRORS or error["input"] is None:
        detail = f"{label}を入れてください。"
    elif kind == "string_too_long":
        detail = f"{label}は {context['max_length']} 字までにしてください。"
    elif kind == "greater_than_equal":
        detail = f"{label}は 0 以上の数にしてください。"
    else:
        detail = f"{label}の値が正しくありません。{own}"

    return detail


async def read_problem_names(stages: StageClient) -> dict[str, str]:
    """
    問題の設定の段階から, 今ある問題の名前を読む関数

    Parameters
    ----------
    stages: StageClient
        要求ごとの段階の API を呼ぶもの

    Returns
    ----------
    names: dict[str, str]
        問題の識別子から名前への表 (読めない問題も含む)

    Raises
    ----------
    StageError
        問題の設定の段階が答えない場合
    """
    body = await stages.get("problem", "/problems")
    names = {
        row["id"]: text(row.get("name")) or ""
        for row in dicts(body)
        if is_identifier(row.get("id"))
    }

    return names


def used_problems(theme: Theme) -> set[str]:
    """
    テーマの問いと根拠が指す問題の識別子を集める関数

    Parameters
    ----------
    theme: Theme
        テーマ

    Returns
    ----------
    problems: set[str]
        問題の識別子
    """
    problems = {
        item.problem for item in theme.questions if item.problem is not None
    } | {
        evidence.problem
        for item in theme.questions
        for past in item.conclusions
        for evidence in past.evidence
    }

    return problems


def problem_view(
    problem: Optional[str], names: Optional[Mapping[str, str]]
) -> Optional[dict[str, Any]]:
    """
    付いている問題を, 今もあるかと一緒に返す関数

    Parameters
    ----------
    problem: Optional[str]
        問題の識別子. 付いていなければ None
    names: Optional[Mapping[str, str]]
        今ある問題の名前. 問題の設定の段階を読めなければ None

    Returns
    ----------
    view: Optional[dict[str, Any]]
        id, name (消えたか分からなければ None), missing (消えていれば
        True. 段階を読めず分からなければ None). 付いていなければ None
    """
    if problem is None:
        return None
    view = {
        "id": problem,
        "name": names.get(problem) if names is not None else None,
        "missing": problem not in names if names is not None else None,
    }

    return view


def question_view(
    theme: Theme, question: Question, names: Optional[Mapping[str, str]]
) -> dict[str, Any]:
    """
    問いを画面に返す形にする関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    names: Optional[Mapping[str, str]]
        今ある問題の名前. 読めなければ None

    Returns
    ----------
    view: dict[str, Any]
        記録の項目に, versions (今のバージョン. 結論の確定と「このままで
        よい」にそのまま送り返す), marks (見直しの印) を足したもの.
        problem は問いも根拠も problem_view の値
    """
    view = question.model_dump(mode="json")
    view["problem"] = problem_view(question.problem, names)
    for past in view["conclusions"]:
        for evidence in past["evidence"]:
            evidence["problem"] = problem_view(evidence["problem"], names)
    view["versions"] = current_versions(theme, question).model_dump()
    view["marks"] = review_marks(theme, question)

    return view


def theme_view(
    theme_id: str,
    theme: Optional[Theme],
    names: Optional[Mapping[str, str]],
) -> dict[str, Any]:
    """
    テーマを画面に返す形にする関数

    Parameters
    ----------
    theme_id: str
        識別子
    theme: Optional[Theme]
        テーマ. ファイルを読めなければ None
    names: Optional[Mapping[str, str]]
        今ある問題の名前. 読めなければ None

    Returns
    ----------
    view: dict[str, Any]
        id, broken (ファイルを読めないか), goal, scope, created_at,
        updated_at, evaluations (記録の項目と version), questions
        (question_view の値). 読めないテーマは broken 以外が空
    """
    if theme is None:
        return {
            "id": theme_id,
            "broken": True,
            "goal": "",
            "scope": None,
            "created_at": None,
            "updated_at": None,
            "evaluations": [],
            "questions": [],
        }
    view = {
        "id": theme.id,
        "broken": False,
        "goal": theme.goal,
        "scope": theme.scope,
        "created_at": theme.created_at.isoformat(),
        "updated_at": theme.updated_at.isoformat(),
        "evaluations": [
            {**item.model_dump(mode="json"), "version": item.version()}
            for item in theme.evaluations
        ],
        "questions": [
            question_view(theme, item, names) for item in theme.questions
        ],
    }

    return view


def add_theme_routes(
    api: FastAPI, client: StageClient, store: ThemeStore, seconds: float
) -> None:
    """
    テーマの API をホームと問題のページの API に足す関数

    トークンと Origin の確認は, 載せる先と同じく ML-Studio の check_token と
    check_origin が行う

    Parameters
    ----------
    api: FastAPI
        ホームと問題のページの API
    client: StageClient
        段階の API を呼ぶもの (問題の一覧を読むのに使う)
    store: ThemeStore
        テーマの記録
    seconds: float
        1 つの要求の全体で段階の API を呼んでよい秒数

    Returns
    ----------
    None
    """

    @api.exception_handler(ThemeError)
    def theme_refused(request: Request, error: ThemeError) -> JSONResponse:
        """
        断った操作の状態の数と文を返す関数

        Parameters
        ----------
        request: Request
            リクエスト
        error: ThemeError
            断った理由

        Returns
        ----------
        response: JSONResponse
            detail に理由の文を入れた応答
        """
        response = JSONResponse(
            {"detail": error.detail}, status_code=error.status
        )

        return response

    @api.exception_handler(RequestValidationError)
    def invalid_body(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        """
        形の違う内容に, どの項目をどう直すかの文を返す関数

        Parameters
        ----------
        request: Request
            リクエスト
        error: RequestValidationError
            形の違う所

        Returns
        ----------
        response: JSONResponse
            detail に最初の 1 か所の文を入れた 422
        """
        response = JSONResponse(
            {"detail": invalid_text(error.errors())}, status_code=422
        )

        return response

    async def view_all(
        items: list[tuple[str, Optional[Theme]]],
    ) -> list[dict[str, Any]]:
        """
        テーマの並びを画面に返す形にする関数

        問題の設定の段階が答えなくても, テーマと結論は返す

        Parameters
        ----------
        items: list[tuple[str, Optional[Theme]]]
            識別子とテーマ (読めなければ None) の組

        Returns
        ----------
        views: list[dict[str, Any]]
            theme_view の値の並び
        """
        names: Optional[dict[str, str]] = {}
        if any(used_problems(theme) for _, theme in items if theme):
            try:
                names = await read_problem_names(client.for_request(seconds))
            except StageError:
                names = None
        views = [theme_view(key, theme, names) for key, theme in items]

        return views

    async def view_one(theme: Theme) -> dict[str, Any]:
        """
        読めたテーマ 1 つを画面に返す形にする関数

        Parameters
        ----------
        theme: Theme
            テーマ

        Returns
        ----------
        view: dict[str, Any]
            theme_view の値
        """
        view = (await view_all([(theme.id, theme)]))[0]

        return view

    async def check_problems(problems: set[str], missing: str) -> None:
        """
        新しく選んだ問題が今もあるかを確かめる関数

        Parameters
        ----------
        problems: set[str]
            問題の識別子
        missing: str
            無いときの文

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            一覧に無い問題があれば 400
        StageError
            問題の設定の段階が答えない場合 (確かめられないので付けない)
        """
        if not problems:
            return
        names = await read_problem_names(client.for_request(seconds))
        if not problems <= set(names):
            raise ThemeError(400, missing)

    @api.get("/themes")
    async def list_themes() -> dict[str, Any]:
        """
        テーマの一覧を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        body: dict[str, Any]
            items (theme_view の値. 更新の新しい順で, 読めないテーマは最後)
        """
        items = await run_in_threadpool(store.list_all)
        body = {"items": await view_all(items)}

        return body

    @api.post("/themes", status_code=201)
    async def create_theme(body: ThemeInput) -> dict[str, Any]:
        """
        テーマを作る関数

        Parameters
        ----------
        body: ThemeInput
            goal (目指すこと) と scope (使う範囲. 任意)

        Returns
        ----------
        view: dict[str, Any]
            作ったテーマ (theme_view の値)
        """
        theme = await run_in_threadpool(store.create, body)
        view = await view_one(theme)

        return view

    @api.get("/themes/{theme_id}")
    async def get_theme(theme_id: str) -> dict[str, Any]:
        """
        テーマを 1 つ返す関数 (無いテーマは 404)

        Parameters
        ----------
        theme_id: str
            テーマの識別子

        Returns
        ----------
        view: dict[str, Any]
            theme_view の値. ファイルを読めないテーマは broken が真
        """
        theme = await run_in_threadpool(store.read, theme_id)
        view = (await view_all([(theme_id, theme)]))[0]

        return view

    @api.put("/themes/{theme_id}")
    async def update_theme(theme_id: str, body: ThemeInput) -> dict[str, Any]:
        """
        テーマの目指すことと使う範囲を直す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        body: ThemeInput
            goal と scope. 送らない任意の項目は空にする

        Returns
        ----------
        view: dict[str, Any]
            直したテーマ (theme_view の値)
        """
        theme = await run_in_threadpool(store.update, theme_id, body)
        view = await view_one(theme)

        return view

    @api.delete("/themes/{theme_id}")
    async def delete_theme(theme_id: str) -> dict[str, str]:
        """
        テーマを消す関数 (付いている問題は消さない)

        Parameters
        ----------
        theme_id: str
            テーマの識別子

        Returns
        ----------
        body: dict[str, str]
            消したテーマの id
        """
        await run_in_threadpool(store.delete, theme_id)

        return {"id": theme_id}

    @api.post("/themes/{theme_id}/evaluations", status_code=201)
    async def add_evaluation(
        theme_id: str, body: EvaluationInput
    ) -> dict[str, Any]:
        """
        評価を足す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        body: EvaluationInput
            name, metric, guards, method, data

        Returns
        ----------
        view: dict[str, Any]
            足したテーマ (theme_view の値. 足した評価は最後)
        """
        theme = await run_in_threadpool(store.add_evaluation, theme_id, body)
        view = await view_one(theme)

        return view

    @api.put("/themes/{theme_id}/evaluations/{evaluation_id}")
    async def update_evaluation(
        theme_id: str, evaluation_id: str, body: EvaluationInput
    ) -> dict[str, Any]:
        """
        評価を直す関数

        名前のほかを直すと評価のバージョンが変わり, その評価で結論を確定した
        問いに見直しの印が付く. 前の中身は, 確定した結論に残っている

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        evaluation_id: str
            評価の識別子
        body: EvaluationInput
            評価の全ての項目. 送らない任意の項目は空にする

        Returns
        ----------
        view: dict[str, Any]
            直したテーマ (theme_view の値)
        """
        theme = await run_in_threadpool(
            store.update_evaluation, theme_id, evaluation_id, body
        )
        view = await view_one(theme)

        return view

    @api.delete("/themes/{theme_id}/evaluations/{evaluation_id}")
    async def delete_evaluation(
        theme_id: str, evaluation_id: str
    ) -> dict[str, Any]:
        """
        評価を消す関数 (問いが使っている評価は 409)

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        evaluation_id: str
            評価の識別子

        Returns
        ----------
        view: dict[str, Any]
            消したテーマ (theme_view の値)
        """
        theme = await run_in_threadpool(
            store.delete_evaluation, theme_id, evaluation_id
        )
        view = await view_one(theme)

        return view

    @api.post("/themes/{theme_id}/questions", status_code=201)
    async def add_question(
        theme_id: str, body: QuestionInput
    ) -> dict[str, Any]:
        """
        問いを足す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        body: QuestionInput
            text, kind, evaluation, line, margin, compare, premises (前提に
            する結論の問いの識別子), problem

        Returns
        ----------
        view: dict[str, Any]
            足したテーマ (theme_view の値. 足した問いは最後)
        """
        if body.problem is not None:
            await check_problems({body.problem}, MISSING_ATTACHED)
        theme = await run_in_threadpool(store.add_question, theme_id, body)
        view = await view_one(theme)

        return view

    @api.put("/themes/{theme_id}/questions/{question_id}")
    async def update_question(
        theme_id: str, question_id: str, body: QuestionInput
    ) -> dict[str, Any]:
        """
        問いを直す関数 (確定した結論は変えない)

        線, 気にしない差の範囲, 比べるものを直すと, 結論を確定した問いに
        見直しの印が付く. 文だけを直しても付かない

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        body: QuestionInput
            問いの全ての項目. 送らない任意の項目は空にする

        Returns
        ----------
        view: dict[str, Any]
            直したテーマ (theme_view の値)
        """
        # 前から付いている問題は, 消えていても問いを直せるように確かめない
        found = await run_in_threadpool(store.read, theme_id)
        before = get_question(found, question_id).problem if found else None
        if body.problem is not None and body.problem != before:
            await check_problems({body.problem}, MISSING_ATTACHED)
        theme = await run_in_threadpool(
            store.update_question, theme_id, question_id, body
        )
        view = await view_one(theme)

        return view

    @api.delete("/themes/{theme_id}/questions/{question_id}")
    async def delete_question(
        theme_id: str, question_id: str
    ) -> dict[str, Any]:
        """
        問いを, 確定した結論ごと消す関数

        付いている問題は消さない. ほかの問いが前提にしている問いは 409

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子

        Returns
        ----------
        view: dict[str, Any]
            消したテーマ (theme_view の値)
        """
        theme = await run_in_threadpool(
            store.delete_question, theme_id, question_id
        )
        view = await view_one(theme)

        return view

    @api.post(
        "/themes/{theme_id}/questions/{question_id}/conclusions",
        status_code=201,
    )
    async def confirm_conclusion(
        theme_id: str, question_id: str, body: ConclusionInput
    ) -> dict[str, Any]:
        """
        問いの結論を確定する関数 (前に確定した結論の後ろに足す)

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        body: ConclusionInput
            answer, verdict, evidence, limits, next と, 見ていた問いの
            versions

        Returns
        ----------
        view: dict[str, Any]
            足したテーマ (theme_view の値)
        """
        await check_problems(
            {item.problem for item in body.evidence}, MISSING_EVIDENCE
        )
        theme = await run_in_threadpool(
            store.confirm, theme_id, question_id, body
        )
        view = await view_one(theme)

        return view

    @api.post("/themes/{theme_id}/questions/{question_id}/kept")
    async def keep_question(
        theme_id: str, question_id: str, body: KeepInput
    ) -> dict[str, Any]:
        """
        見直しの印の付いた問いを「このままでよい」とする関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        body: KeepInput
            見ていた問いの versions

        Returns
        ----------
        view: dict[str, Any]
            印の消えたテーマ (theme_view の値)
        """
        theme = await run_in_threadpool(
            store.keep, theme_id, question_id, body
        )
        view = await view_one(theme)

        return view
