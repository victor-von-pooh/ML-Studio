"""
ホームと問題のページの値を返す API (/api/studio) のモジュール

各アプリの API を中から読んでまとめる. 進捗と推論の結果のまとめ方は
スマホ用の API と同じ関数 (ml_studio.stages) を使い, 実験のまとめ方は
ここで作る. テーマの API (ml_studio.theme_api) もここで足す
"""

import asyncio
import logging
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp

from ml_studio.answer_api import add_answer_routes
from ml_studio.layer_api import add_layer_routes
from ml_studio.names import job_state_name, screen_names
from ml_studio.owned import (
    DELETE_REQUEST_SECONDS,
    DeleteFailed,
    delete_owned,
    read_owned,
    shown_path,
)
from ml_studio.rereads import Rereads
from ml_studio.stages import (
    OWNED_CALLS,
    STAGE_NAMES,
    STAGE_TIMEOUT,
    StageClient,
    StageError,
    dicts,
    is_identifier,
    part_name,
    part_names,
    pick_experiment_verdict,
    read_problem_items,
    read_results,
    run_api_path,
    text,
)
from ml_studio.theme_api import (
    add_theme_routes,
    read_all_filled,
    theme_links,
)
from ml_studio.theme_borrows import borrowers
from ml_studio.theme_first import Firsts
from ml_studio.theme_first_trials import FirstTrials
from ml_studio.theme_layers import Layers
from ml_studio.theme_measures import Measures
from ml_studio.theme_policies import policy_items
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import THEME_NAMES, learns_policies
from ml_studio.theme_results import (
    UNREAD_STATE,
    borrow_source,
    needs_results,
    review_state,
)
from ml_studio.theme_store import (
    Attached,
    ThemeError,
    ThemeStore,
    attached_questions,
    settled,
)
from ml_studio.trial_api import add_trial_routes
from ml_studio.version import studio_version

LOGGER = logging.getLogger(__name__)

# ホームと問題のページの API の頭 (段階の鍵と重ならない)
STUDIO_PREFIX = "/api/studio"

# 問題のページに出す, 段ごとの実験と, 問題の推論の結果の件数の上限
MAX_EXPERIMENTS = 5
MAX_OVERVIEW_RESULTS = 5

# 実験の名前の字数の上限 (問題のページの 1 行に出すため)
MAX_RUN_NAME_CHARS = 100

# 実験の判定を読むジョブの状態 (判定は完了した実験にだけ付くため)
JUDGED_STATES = frozenset({"completed"})

# 1 つの要求の全体で段階の API を呼んでよい秒数. 超えた後の呼び出しは
# 読めない段階として null にする (段のある問題が多いと呼ぶ数が増え, 段階が
# 止まったときに画面が長く固まらないようにするため)
REQUEST_SECONDS = 20.0

# 一覧に無い問題と, 形の違う識別子の 404 の文 (問題のページの文と同じ)
MISSING_PROBLEM = "この問題は一覧にありません。"


def broken_item(row: dict[str, Any]) -> dict[str, Any]:
    """
    読めない問題の一覧の 1 件を作る関数

    Parameters
    ----------
    row: dict[str, Any]
        問題の設定の段階の GET /problems の 1 行 (broken が真)

    Returns
    ----------
    item: dict[str, Any]
        id, name, updated_at, broken (真), parts (空), progress (None),
        part_progress (空)
    """
    item = {
        "id": row["id"],
        "name": text(row.get("name")) or "",
        "updated_at": text(row.get("updated_at")),
        "broken": True,
        "parts": [],
        "progress": None,
        "part_progress": [],
    }

    return item


def run_path(job: dict[str, Any]) -> Optional[str]:
    """
    ジョブの実験の, 学習・評価の段階の中のパスを作る関数

    Parameters
    ----------
    job: dict[str, Any]
        学習・評価の段階のジョブ (JobInfo)

    Returns
    ----------
    path: Optional[str]
        /projects/<プロジェクト>/runs/<名前>/<日付>/<時刻> (名前は %XX に
        符号化). 実験が無いか, 形が合わなければ None
    """
    path = run_api_path(job.get("project_id"), job.get("run_id"))

    return path


def pick_experiment(job: dict[str, Any]) -> Optional[dict[str, Any]]:
    """
    ジョブ (JobInfo) を問題のページの実験の 1 件に組み直す関数

    判定 verdict は level と reason が None の形で置き, 後で読んで埋める

    Parameters
    ----------
    job: dict[str, Any]
        学習・評価の段階のジョブ

    Returns
    ----------
    item: Optional[dict[str, Any]]
        job, state, state_name (状態の名前), started_at, name (実験の
        名前), model (モデルの定義の名前), verdict, path (実験の画面.
        実験が無ければジョブの画面). ジョブの識別子の形が合わなければ
        None
    """
    if not is_identifier(job.get("id")):
        return None
    run = job.get("run")
    model = run.get("model") if isinstance(run, dict) else None
    name = text(run.get("name")) if isinstance(run, dict) else None
    state = text(job.get("state")) or "unknown"
    item = {
        "job": job["id"],
        "state": state,
        # 状態の名前 (ML-Dashboard の job_state_names. 画面は名前を持たない)
        "state_name": job_state_name(state),
        "started_at": text(job.get("created_at")),
        "name": name[:MAX_RUN_NAME_CHARS] if name else None,
        "model": text(model.get("name")) if isinstance(model, dict) else None,
        "verdict": pick_experiment_verdict(None),
        "path": run_path(job) or f"/jobs/{job['id']}",
    }

    return item


async def read_experiments(
    stages: StageClient, problem: str, parts: list[str]
) -> list[dict[str, Any]]:
    """
    問題の実験を段ごとに新しい順に並べ, 判定を付けて返す関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    problem: str
        問題の識別子
    parts: list[str]
        段の名前の並び (段が 1 つの問題は空)

    Returns
    ----------
    groups: list[dict[str, Any]]
        段の順の part (段が 1 つの問題は None), items (新しい順に
        MAX_EXPERIMENTS 件まで), more (それより多いか), path (その段の
        学習のプロジェクトの画面. ジョブが無ければ None). 段に分けた問題で,
        どの段にも当たらないジョブがあれば, 最後に part が None の組を足す

    Raises
    ----------
    StageError
        学習・評価の段階のジョブの一覧を読めない場合
    """
    body = await stages.get("train", "/jobs")
    keys: list[Optional[str]] = [*parts] if parts else [None]
    grouped: dict[Optional[str], list[dict[str, Any]]] = {
        key: [] for key in keys
    }
    for job in dicts(body):
        if job.get("problem_id") != problem:
            continue
        part = part_name(job.get("part")) if parts else None
        grouped.setdefault(part if part in grouped else None, []).append(job)

    # 段ごとに新しい 5 件の, 完了した実験の判定を読む (同時に呼ぶ数は
    # 要求ごとの StageClient が絞る)
    async def read_verdict(job: dict[str, Any]) -> dict[str, Optional[str]]:
        path = run_path(job)
        if path is None or job.get("state") not in JUDGED_STATES:
            return pick_experiment_verdict(None)
        try:
            found = await stages.get("train", f"{path}/results")
        except StageError:
            return pick_experiment_verdict(None)
        verdict = found.get("verdict") if isinstance(found, dict) else None

        return pick_experiment_verdict(verdict)

    shown = {
        part: [
            (job, item)
            for job in jobs
            if (item := pick_experiment(job)) is not None
        ]
        for part, jobs in grouped.items()
    }
    targets = [
        pair for pairs in shown.values() for pair in pairs[:MAX_EXPERIMENTS]
    ]
    verdicts = await asyncio.gather(*(read_verdict(job) for job, _ in targets))
    for (_, item), verdict in zip(targets, verdicts, strict=True):
        item["verdict"] = verdict
    groups = []
    for part, pairs in shown.items():
        project = next(
            (
                job["project_id"]
                for job, _ in pairs
                if is_identifier(job.get("project_id"))
            ),
            None,
        )
        groups.append(
            {
                "part": part,
                "items": [item for _, item in pairs[:MAX_EXPERIMENTS]],
                "more": len(pairs) > MAX_EXPERIMENTS,
                "path": f"/projects/{project}" if project else None,
            }
        )

    return groups


def overview_results(found: list[dict[str, Any]]) -> dict[str, Any]:
    """
    問題の推論の結果のうち, 問題のページに出す分をまとめる関数

    Parameters
    ----------
    found: list[dict[str, Any]]
        read_results の項目 (新しい順)

    Returns
    ----------
    results: dict[str, Any]
        items (新しい順に MAX_OVERVIEW_RESULTS 件まで. スマホ用の API の結果
        の一覧の項目に, 推論の段階の中の結果の画面のパス path を足したもの)
        と, それより多いかを表す more
    """
    results = {
        "items": [
            {**item, "path": f"/results/{item['id']}"}
            for item in found[:MAX_OVERVIEW_RESULTS]
        ],
        "more": len(found) > MAX_OVERVIEW_RESULTS,
    }

    return results


def create_studio_api(
    apis: Optional[Mapping[str, ASGIApp]] = None,
    timeout: float = STAGE_TIMEOUT,
    request_seconds: float = REQUEST_SECONDS,
    themes_dir: Optional[Path] = None,
) -> FastAPI:
    """
    ホームと問題のページの値を返す API を作る関数

    トークンの確認は ML-Studio の check_token が行うので, ここでは持たない

    Parameters
    ----------
    apis: Optional[Mapping[str, ASGIApp]] = None
        段階の鍵 (problem, data, model, train, infer) ごとの段階の API,
        None の場合は段階を呼ぶエンドポイントが全て 502 になる
    timeout: float = STAGE_TIMEOUT
        段階の API の 1 回の呼び出しの秒数の上限
    request_seconds: float = REQUEST_SECONDS
        1 つの要求の全体で段階の API を呼んでよい秒数
    themes_dir: Optional[Path] = None
        テーマの保存場所, None の場合は ML-Studio の保存場所の下の themes

    Returns
    ----------
    api: FastAPI
        /api/studio に載せる API
    """
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    client = StageClient(apis or {}, timeout)
    # 問題を消す操作だけが使う, 数える API と消す API を呼べるもの. 消す操作は
    # 同時に 1 つだけにする (まとめて消すときも画面が 1 つずつ呼ぶ)
    owner = StageClient(apis or {}, timeout, calls=OWNED_CALLS)
    deleting = asyncio.Lock()
    rereads: Rereads[dict[str, Any]] = Rereads()
    store = ThemeStore(themes_dir)
    problems = ThemeProblems(apis or {}, client, request_seconds, timeout)
    measures = Measures(problems, store)
    firsts = Firsts(problems, store, measures)
    first_trials = FirstTrials(problems, store, measures)
    layers = Layers(problems, store)

    @api.exception_handler(404)
    def not_found(request: Request, error: Exception) -> JSONResponse:
        """
        404 を画面向けの文で返す関数

        エンドポイントが無いときは ML-Studio の合わない API のパスと同じ文にし, エンドポイントの
        中で決めた文 (一覧に無い問題) はそのまま返す

        Parameters
        ----------
        request: Request
            リクエスト
        error: Exception
            エンドポイントが無いエラーか, エンドポイントの中の 404

        Returns
        ----------
        response: JSONResponse
            404
        """
        detail = f"API が見つかりません ({request.url.path})。"
        if (
            isinstance(error, StarletteHTTPException)
            and error.detail != "Not Found"
        ):
            detail = str(error.detail)
        response = JSONResponse({"detail": detail}, status_code=404)

        return response

    @api.exception_handler(StageError)
    def stage_failed(request: Request, error: StageError) -> JSONResponse:
        """
        問題の一覧を読めないときに 502 を返す関数

        Parameters
        ----------
        request: Request
            リクエスト
        error: StageError
            段階のエラー

        Returns
        ----------
        response: JSONResponse
            ML-Studio が決めた文 (段階の名前だけを入れる) の 502
        """
        name = STAGE_NAMES.get(error.stage, error.stage)
        response = JSONResponse(
            {
                "detail": f"{name}の段階が応答しません。ML-Studio を"
                "起動し直してから、もう一度試してください。"
            },
            status_code=502,
        )

        return response

    async def read_items(
        stages: StageClient, rows: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        問題の設定の段階の行を, ホームの一覧の項目に組み直す関数

        Parameters
        ----------
        stages: StageClient
            要求ごとの段階の API を呼ぶもの
        rows: list[dict[str, Any]]
            問題の設定の段階の GET /problems の行 (識別子の形を確かめたもの)

        Returns
        ----------
        items: list[dict[str, Any]]
            rows と同じ順の id, name, updated_at, broken, parts, progress
            (段階の鍵ごとの state, summary, back, next. 読めない段階は
            None), part_progress (段ごとの part と progress)
        """
        readable = [row for row in rows if not row.get("broken")]
        found = await read_problem_items(stages, readable, with_next=True)
        listed = iter(found)
        items = []
        for row in rows:
            if row.get("broken"):
                items.append(broken_item(row))
                continue
            item = next(listed)
            items.append(
                {
                    "id": item["id"],
                    "name": item["name"],
                    "updated_at": text(row.get("updated_at")),
                    "broken": False,
                    "parts": item["parts"],
                    "progress": item["progress"],
                    "part_progress": item["part_progress"],
                }
            )

        return items

    async def read_links(
        rows: list[dict[str, Any]],
    ) -> tuple[dict[str, dict[str, Any]], dict[str, Attached]]:
        """
        テーマに付いている問題ごとの, テーマと問いの値を読む関数

        テーマのファイルは 1 度だけ読み, 答えを見直すかを決めるときにも同じ
        値を使う. テーマを読めなくても, 問題の一覧とページは出す

        Parameters
        ----------
        rows: list[dict[str, Any]]
            問題の設定の段階の GET /problems の行

        Returns
        ----------
        found: tuple[dict[str, dict[str, Any]], dict[str, Attached]]
            theme_links の値と attached_questions の値. 読めなければどちらも
            空
        """
        listed = {
            row["id"]: "" for row in rows if is_identifier(row.get("id"))
        }
        try:
            themes = await run_in_threadpool(store.list_all)
        except ThemeError:
            return {}, {}
        filled = await read_all_filled(problems, themes, listed)
        links = theme_links(themes, listed, filled)
        found = (links, attached_questions(themes))

        return found

    @api.get("/names")
    def names() -> dict[str, dict[str, str]]:
        """
        画面が出す名前の表を返す関数

        画面は判定のバッジなどの名前を自分で持たず, ここから受け取る.
        スマホ用の API の GET /names と同じ表に, テーマの表を足したもの

        Parameters
        ----------
        None

        Returns
        ----------
        body: dict[str, dict[str, str]]
            表の名前ごとの, キーから名前への表 (names.screen_names と
            theme_records.THEME_NAMES)
        """
        body = {
            **screen_names(),
            **{key: dict(table) for key, table in THEME_NAMES.items()},
        }

        return body

    @api.get("/version")
    def version() -> dict[str, Any]:
        """
        動いている ML-Studio のバージョンを返す関数

        画面は文を自分で組み立てず, 端末と同じ label をそのまま出す

        Parameters
        ----------
        None

        Returns
        ----------
        body: dict[str, Any]
            label (画面と端末に出す文), tag, ahead, commit, dirty
        """
        found = studio_version()
        body = {
            "label": found.label,
            "tag": found.tag,
            "ahead": found.ahead,
            "commit": found.commit,
            "dirty": found.dirty,
        }

        return body

    async def read_policy_state(
        stages: StageClient, problem: str, attached: Attached
    ) -> dict[str, bool]:
        """
        学習した方策から答える問いで, 答えを見直すかどうかの値を読む関数

        Parameters
        ----------
        stages: StageClient
            段階の API を呼ぶもの
        problem: str
            問題の識別子
        attached: Attached
            問題の付いたテーマと問い

        Returns
        ----------
        state: dict[str, bool]
            review_state の値. 実験を読めなければ, 新しい方策があるとは言わない
        """
        try:
            jobs = await stages.get("train", "/jobs")
        except StageError:
            return dict(UNREAD_STATE)
        items = policy_items(jobs, problem)
        state = review_state(problem, items, attached, False, policy=True)

        return state

    async def read_latest(
        stages: StageClient,
        problem: str,
        attached: Optional[Attached],
        parted: bool,
    ) -> tuple[dict[str, Any], dict[str, bool]]:
        """
        問題のページに出す推論の結果と, 答えを見直すかどうかの値を読む関数

        Parameters
        ----------
        stages: StageClient
            段階の API を呼ぶもの
        problem: str
            問題の識別子
        attached: Optional[Attached]
            問題の付いたテーマと問い. 付いていなければ None
        parted: bool
            段に分けた問題か

        Returns
        ----------
        latest: tuple[dict[str, Any], dict[str, bool]]
            overview_results の値と review_state の値

        Raises
        ----------
        StageError
            推論の結果を読めない場合 (read_results と同じ)
        """
        found = await read_results(stages, problem)
        placed = settled(attached)
        if attached and learns_policies(attached[0].theme, attached[1]):
            state = await read_policy_state(stages, problem, attached)
        else:
            borrowed = (
                await borrow_source(problems, placed)
                if placed and not found and not parted
                else None
            )
            state = review_state(
                problem, found, attached, parted, borrowed=borrowed
            )
        latest = (overview_results(found), state)

        return latest

    async def read_review(
        stages: StageClient,
        item: dict[str, Any],
        link: Optional[dict[str, Any]],
        attached: Optional[Attached],
    ) -> Optional[dict[str, Any]]:
        """
        一覧の 1 件の, テーマと問いの値を読む関数

        問題のページと同じことを勧めるために, 答えの見直しに関わる問いだけは
        推論の結果も読む (needs_results. ほかの問題の結果は, 一覧を遅くしない
        ために読まない)

        Parameters
        ----------
        stages: StageClient
            段階の API を呼ぶもの
        item: dict[str, Any]
            read_items の項目
        link: Optional[dict[str, Any]]
            theme_links の値. テーマに付いていなければ None
        attached: Optional[Attached]
            問題の付いたテーマと問い. 付いていなければ None

        Returns
        ----------
        review: Optional[dict[str, Any]]
            link に, 結果を読んだときだけ review_state の値を足したもの
        """
        if link is None or attached is None or item["progress"] is None:
            return link
        problem, infer = item["id"], item["progress"]["infer"]
        if link["policy"]:
            answered = attached[1].latest() is not None
            return {
                **link,
                **(
                    await read_policy_state(stages, problem, attached)
                    if answered
                    else {}
                ),
            }
        if not needs_results(problem, attached[1], link["review"], infer):
            return link
        parted = bool(item["parts"])
        try:
            _, state = await read_latest(stages, problem, attached, parted)
        except StageError:
            return link
        review = {**link, **state}

        return review

    @api.get("/problems")
    async def list_problems(theme: Optional[str] = None) -> dict[str, Any]:
        """
        ホームとテーマの画面の, 問題の一覧を返す関数

        並びは問題の設定の段階の一覧のまま (更新の新しい順). 読めない問題も
        載せる (ホームで「開けません」を出すため)

        Parameters
        ----------
        theme: Optional[str] = None
            テーマの識別子. 渡すと, このテーマに付いた問題だけを返す (ほかの
            問題の進みは読まない)

        Returns
        ----------
        body: dict[str, Any]
            items (read_items の項目に, テーマに付いていれば read_review の
            値, 付いていなければ None の theme を足したもの)
        """
        stages = client.for_request(request_seconds)
        body = await stages.get("problem", "/problems")
        rows = [row for row in dicts(body) if is_identifier(row.get("id"))]
        links, attached = await read_links(rows)
        if theme is not None:
            rows = [
                row
                for row in rows
                if row["id"] in links and links[row["id"]]["id"] == theme
            ]
        items = await read_items(stages, rows)
        reviews = await asyncio.gather(
            *(
                read_review(
                    stages,
                    item,
                    links.get(item["id"]),
                    attached.get(item["id"]),
                )
                for item in items
            )
        )
        body = {
            "items": [
                {**item, "theme": review}
                for item, review in zip(items, reviews, strict=True)
            ]
        }

        return body

    async def read_page(problem: str) -> dict[str, Any]:
        """
        問題のページの値を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子 (形を確かめたもの)

        Returns
        ----------
        body: dict[str, Any]
            一覧の 1 件の項目に, experiments (段ごとの実験. 読めなければ
            None) と results (推論の結果. 読めなければ None) を足したもの.
            読めない問題は 2 つとも None. テーマに付いていれば, theme には
            review_state の値も入れる

        Raises
        ----------
        HTTPException
            一覧に無い問題は 404
        """
        stages = client.for_request(request_seconds)
        rows = dicts(await stages.get("problem", "/problems"))
        row = next((row for row in rows if row.get("id") == problem), None)
        if row is None:
            raise HTTPException(404, MISSING_PROBLEM)
        links, attached = await read_links(rows)
        theme = links.get(problem)
        if row.get("broken"):
            return {
                **broken_item(row),
                "theme": theme,
                "experiments": None,
                "results": None,
            }

        parts = part_names(row.get("parts"))
        items, experiments, results = await asyncio.gather(
            read_items(stages, [row]),
            read_experiments(stages, problem, parts),
            read_latest(stages, problem, attached.get(problem), bool(parts)),
            return_exceptions=True,
        )
        if isinstance(items, BaseException):
            raise items
        # 実験と推論の結果は, 読めない段階の値だけを None にする
        for value in (experiments, results):
            if isinstance(value, BaseException) and not isinstance(
                value, StageError
            ):
                raise value
        # 結果を読めないときは, 新しい結果が出たとは言わない
        shown, state = (
            (None, UNREAD_STATE)
            if isinstance(results, BaseException)
            else results
        )
        found = {
            **items[0],
            "theme": {**theme, **state} if theme else None,
            "experiments": (
                None if isinstance(experiments, BaseException) else experiments
            ),
            "results": shown,
        }

        return found

    @api.get("/problems/{problem}")
    async def get_problem(problem: str) -> dict[str, Any]:
        """
        問題のページの値を返す関数

        答えを保存するたびに呼ばれるので, 同じ問題の要求はまとめて計算する

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        body: dict[str, Any]
            read_page の値

        Raises
        ----------
        HTTPException
            識別子の形が違うか, 一覧に無い問題は 404
        """
        if not is_identifier(problem):
            raise HTTPException(404, MISSING_PROBLEM)
        body = await rereads.read(problem, lambda: read_page(problem))

        return body

    async def read_borrowers(problem: str) -> list[dict[str, Any]]:
        """
        問題で作ったモデルを, 作り直さずに使っている問いを読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        found: list[dict[str, Any]]
            問いの text と answered. その問いの問題に推論の結果があれば, 自分のモデルで
            答えるので含めない. テーマを読めなければ空
        """
        try:
            themes = await run_in_threadpool(store.list_all)
        except ThemeError:
            return []
        stages = client.for_request(request_seconds)
        found = []
        for question in [
            question
            for item in themes
            if item.theme
            for question in borrowers(item.theme, problem)
            if question.problem is not None
        ]:
            made: list[dict[str, Any]] = []
            with suppress(StageError):
                made = await read_results(stages, str(question.problem))
            if not made:
                answered = question.latest() is not None
                found.append({"text": question.text, "answered": answered})

        return found

    @api.get("/problems/{problem}/owned")
    async def get_owned(problem: str) -> dict[str, Any]:
        """
        問題と一緒に消える物を段階ごとに数えて返す関数 (何も変えない)

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        body: dict[str, Any]
            id, stages (段階ごとの stage, name, remove, keep, busy),
            projects (今あるフォルダの path, shown (ホームを ~ にした
            場所), part, shared, reason), borrowers (この問題で作ったモデルを, 作り直
            さずに使っている問いの text と answered (答えを確定したか). 消すと測れなく
            なる)

        Raises
        ----------
        HTTPException
            識別子の形が違うか, 一覧に無い問題は 404
        """
        if not is_identifier(problem):
            raise HTTPException(404, MISSING_PROBLEM)
        stages = owner.for_request(DELETE_REQUEST_SECONDS)
        try:
            owned = await read_owned(stages, problem)
        except StageError as error:
            if error.stage == "problem" and error.status == 404:
                raise HTTPException(404, MISSING_PROBLEM) from error
            raise
        # 今は無いフォルダは消す物が無いので出さない
        projects = [
            {
                **{
                    key: item[key]
                    for key in ("path", "part", "shared", "reason")
                },
                "shown": shown_path(item["path"]),
            }
            for item in owned["projects"]
            if item["exists"]
        ]
        body = {
            "id": owned["id"],
            "stages": owned["stages"],
            "projects": projects,
            "borrowers": await read_borrowers(problem),
        }

        return body

    @api.delete("/problems/{problem}", response_model=None)
    async def delete_problem(
        problem: str, projects: bool = False
    ) -> dict[str, Any] | JSONResponse:
        """
        問題と, 問題につながる各段階の物を消す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        projects: bool = False
            学習のプロジェクトのフォルダも消すか

        Returns
        ----------
        body: dict[str, Any] | JSONResponse
            消せたら id と stages (段階ごとの消した物と残した物). 消せ
            なければ detail (どの段階まで消したかの文) と removed (消し
            終えた段階の鍵) を, 途中の処理なら 409, 段階が断ったなら
            その状態の数, 応答が無ければ 502 で返す

        Raises
        ----------
        HTTPException
            識別子の形が違うか, 一覧に無い問題は 404
        """
        if not is_identifier(problem):
            raise HTTPException(404, MISSING_PROBLEM)
        async with deleting:
            stages = owner.for_request(DELETE_REQUEST_SECONDS)
            try:
                deleted = await delete_owned(stages, problem, projects)
            except StageError as error:
                if error.stage == "problem" and error.status == 404:
                    raise HTTPException(404, MISSING_PROBLEM) from error
                raise
            except DeleteFailed as error:
                return JSONResponse(
                    {"detail": error.detail, "removed": error.removed},
                    status_code=error.status,
                )
        # 問題はもう消えているので, 残っても困らない行の記録では断らない
        try:
            await run_in_threadpool(store.drop_problem, problem)
        except ThemeError as error:
            LOGGER.warning("評価に使う行の記録を消せません: %s", error)

        return deleted

    add_theme_routes(api, problems, store, measures, layers)
    add_answer_routes(
        api, problems, store, measures, firsts, first_trials, layers
    )
    add_trial_routes(api, problems, store, measures.trials, first_trials)
    add_layer_routes(api, layers)

    return api
