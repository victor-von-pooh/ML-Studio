"""強化学習で学習した方策の問題で, 答えの元にする実験と環境を決めるモジュール"""

import json
import shutil
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any, NamedTuple, Optional

from ml_quest.environment_copy import (
    COPY_DIR,
    COPY_LIST,
    may_hold_secret,
    shown_names,
)
from pydantic import ValidationError

from ml_studio.stages import (
    StageError,
    dicts,
    is_identifier,
    run_api_path,
    text,
)
from ml_studio.theme_drafts import (
    Settings,
    evaluation_draft,
    evidence_draft,
    mapping,
    read_settings,
)
from ml_studio.theme_models import source_model, starts_from_policy
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    EvaluationBase,
    EvaluationData,
    EvaluationInput,
    Question,
    Theme,
)
from ml_studio.theme_results import Source, pick_source, read_source
from ml_studio.theme_store import Attached

# 書き出す学習のコードの種類のうち, 方策を学習するもの (問題の設定の段階の値)
POLICY_SKELETON = "policy"

# 答えの元にする実験の状態 (学習・評価の段階の値)
FINISHED = "completed"

# 環境をテーマに残すことの文と, 写せないファイルの文
KEEPS_ENVIRONMENT = (
    "この方策を学習したときの環境を、テーマに残します。次の問いでは、前の方策と"
    "新しい方策をこの環境で動かして比べます。"
)
KEEPS_LATER = (
    "この方策を学習したときの環境が残っていないので、次の問いで比べるときに、今の"
    "環境をコピーして使います。"
)
LEFT_OUT = (
    "環境が読む {} は写さずに、元の場所のものを使います。書き換えたり消したり"
    "すると、同じ環境では比べられなくなります。"
)

# 1 つ目の問いの, 答えの下書き
OUTCOME = (
    "書き出した方策を環境で {} 回動かし、安全上の制約で途中で止めた回は {} 回"
    "だった。"
)

UNCOUNTED = "成功した回数は数えていません。"


# 方策を学習した実験から読んだもの. simulation は環境のコピーと, 方策を比べるときの
# 評価, results は学習の後の評価 (どちらも, 学習・評価の段階の返事. 読めなければ空)
class Trained(NamedTuple):
    simulation: dict[str, Any]
    results: dict[str, Any]


# 方策の問題で, 答えの下書きを作る元. evaluation は, まだテーマに付いていない問題の
# 評価の下書き (付いているか, 学習し終えた方策が無ければ None)
class PolicyGround(NamedTuple):
    source: Source
    trained: Trained
    evaluation: Optional[dict[str, Any]]

    def counts_success(self) -> bool:
        """
        環境が成功を知らせるので, 成功率で比べる方策かを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        counts: bool
            学習・評価の段階が返した測る項目が, 成功率なら True
        """
        found = mapping(self.trained.simulation.get("evaluation"))
        counts = mapping(found.get("metric")).get("name") == "success"

        return counts


def policy_items(body: Any, problem: str) -> list[dict[str, Any]]:
    """
    学習・評価の段階の実験の並びから, 問題の方策を学習し終えた実験を取り出す関数

    Parameters
    ----------
    body: Any
        GET /jobs の応答 (新しい順)
    problem: str
        問題の識別子

    Returns
    ----------
    items: list[dict[str, Any]]
        id と job (実験の識別子), created_at (学習を終えた時刻), name, path
        (学習・評価の段階の中のパス), project_id と run_id. read_results の項目と
        同じように, 答えの元にできる (新しい順)
    """
    items = []
    for job in dicts(body):
        path = run_api_path(job.get("project_id"), job.get("run_id"))
        if (
            job.get("problem_id") != problem
            or job.get("state") != FINISHED
            or path is None
            or not is_identifier(job.get("id"))
        ):
            continue
        items.append(
            {
                "id": job["id"],
                "job": job["id"],
                "created_at": text(job.get("finished_at"))
                or text(job.get("created_at")),
                "name": text(mapping(job.get("run")).get("name")) or job["id"],
                "path": path,
                "project_id": job["project_id"],
                "run_id": job["run_id"],
                "chain": None,
            }
        )
    items.sort(key=lambda item: item["created_at"] or "", reverse=True)

    return items


async def read_policies(
    problems: ThemeProblems, problem: str
) -> list[dict[str, Any]]:
    """
    問題の方策を学習し終えた実験を, 新しい順に読む関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    problem: str
        問題の識別子

    Returns
    ----------
    items: list[dict[str, Any]]
        policy_items の項目

    Raises
    ----------
    StageError
        学習・評価の段階が答えない場合
    """
    stages = problems.client.for_request(problems.seconds)
    items = policy_items(await stages.get("train", "/jobs"), problem)

    return items


async def read_used(
    problems: ThemeProblems,
    problem: str,
    attached: Optional[Attached],
    evaluation: Optional[EvaluationBase],
) -> Source:
    """
    答えの元にするものを選ぶ関数

    方策を環境で動かして比べる評価では, 学習し終えた実験から, ほかの評価では,
    推論の結果から選ぶ

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    problem: str
        問題の識別子
    attached: Optional[Attached]
        問題の付いたテーマと問い. まだテーマに無ければ None
    evaluation: Optional[EvaluationBase]
        問いが使う評価. 無ければ None

    Returns
    ----------
    source: Source
        答えの元にするもの

    Raises
    ----------
    StageError
        段階が答えない場合
    """
    if evaluation is None or not evaluation.runs_policies():
        return await read_source(problems, problem, attached)
    items = await read_policies(problems, problem)
    question = attached[1] if attached else None
    source = policy_source(problem, items, question)

    return source


def policy_source(
    problem: str, items: Sequence[dict[str, Any]], question: Optional[Question]
) -> Source:
    """
    方策を学習し終えた実験から, 答えの元にするものを選ぶ関数

    Parameters
    ----------
    problem: str
        問題の識別子
    items: Sequence[dict[str, Any]]
        policy_items の項目
    question: Optional[Question]
        問題の付いた問い. まだテーマに無ければ None

    Returns
    ----------
    source: Source
        答えの元にするもの
    """
    source = pick_source(problem, items, question, False)
    source = source._replace(policy=True)

    return source


async def read_simulation(
    problems: ThemeProblems, item: Mapping[str, Any]
) -> dict[str, Any]:
    """
    方策を学習した実験の, 環境のコピーを読む関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    item: Mapping[str, Any]
        policy_items の項目

    Returns
    ----------
    simulation: dict[str, Any]
        学習・評価の段階の返事. 読めなければ空
    """
    try:
        body = await problems.owner.for_request(problems.seconds).get(
            "train", f"{item['path']}/simulation"
        )
    except StageError:
        body = None
    simulation = mapping(body)

    return simulation


async def read_trained(
    problems: ThemeProblems, item: Optional[Mapping[str, Any]]
) -> Trained:
    """
    方策を学習した実験の, 環境のコピーと, 学習の後の評価を読む関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    item: Optional[Mapping[str, Any]]
        policy_items の項目. 無ければ None

    Returns
    ----------
    trained: Trained
        読んだもの
    """
    found = []
    for client, name in (
        (problems.owner, "simulation"),
        (problems.client, "results"),
    ):
        try:
            body = item and await client.for_request(problems.seconds).get(
                "train", f"{item['path']}/{name}"
            )
        except StageError:
            body = None
        found.append(mapping(body))
    trained = Trained(*found)

    return trained


def policy_evaluation(
    settings: Settings, view: Mapping[str, Any], trained: Trained
) -> Optional[dict[str, Any]]:
    """
    方策を環境で動かして比べる, 評価の下書きを作る関数

    Parameters
    ----------
    settings: Settings
        問題の設定から取り出した値
    view: Mapping[str, Any]
        問題の設定の段階が返した問題
    trained: Trained
        方策を学習した実験から読んだもの

    Returns
    ----------
    evaluation: Optional[dict[str, Any]]
        評価の下書き. 実験に環境のコピーが無ければ, 場所は今のプロジェクトにして
        おく. 学習・評価の段階が比べ方を返さなければ None
    """
    found = mapping(trained.simulation.get("evaluation"))
    metric, data = mapping(found.get("metric")), mapping(found.get("data"))
    project = mapping(view.get("project"))
    content = {
        "name": evaluation_draft(settings)["name"],
        "metric": {key: metric.get(key) for key in ("name", "better")},
        "method": found.get("method"),
        "data": {
            "source": data.get("source") or project.get("path"),
            "options": data.get("options"),
        },
    }
    try:
        checked = EvaluationInput.model_validate(content)
    except ValidationError:
        return None
    evaluation = checked.model_dump(mode="json")

    return evaluation


def environment_note(simulation: Mapping[str, Any]) -> str:
    """
    1 つ目の問いの画面に出す, 環境をテーマに残すことの文を作る関数

    Parameters
    ----------
    simulation: Mapping[str, Any]
        学習・評価の段階が返した, 実験の環境のコピー

    Returns
    ----------
    note: str
        残すことと, 写せないファイル
    """
    copy = mapping(simulation.get("environment"))
    if not copy:
        return KEEPS_LATER
    left = [str(name) for name in copy.get("left_out") or []]
    names = shown_names([Path(name).name for name in left])
    note = KEEPS_ENVIRONMENT + (LEFT_OUT.format(names) if left else "")

    return note


def outcome_draft(results: Mapping[str, Any]) -> str:
    """
    学習の後に環境で動かした結果から, 1 つ目の問いの答えの下書きを作る関数

    Parameters
    ----------
    results: Mapping[str, Any]
        学習・評価の段階が返した, 実験の評価

    Returns
    ----------
    draft: str
        動かした回数と, 途中で止めた回数. 記録が無ければ空
    """
    outcome = next(iter(dicts(results.get("policy_outcomes"))), None)
    if outcome is None:
        return ""
    stopped = sum(
        end.get("count") or 0
        for end in dicts(outcome.get("ends"))
        if end.get("end") in ("stop", "handover")
    )
    draft = OUTCOME.format(outcome.get("episodes"), stopped)

    return draft


def policy_evidence(
    problem: str, item: Mapping[str, Any], results: Mapping[str, Any]
) -> dict[str, Any]:
    """
    方策を学習した実験を, 根拠の下書きにする関数

    Parameters
    ----------
    problem: str
        問題の識別子
    item: Mapping[str, Any]
        policy_items の項目
    results: Mapping[str, Any]
        学習・評価の段階が返した, 実験の評価

    Returns
    ----------
    evidence: dict[str, Any]
        根拠の下書き (形は evidence_draft と同じ)
    """
    evidence = evidence_draft(
        "experiment",
        item["id"],
        problem,
        item["name"],
        item["created_at"],
        outcome_draft(results) or None,
        item["path"],
    )

    return evidence


def has_copy(data: Optional[EvaluationData]) -> bool:
    """
    評価のデータの場所に, 環境のコピーがあるかを返す関数

    Parameters
    ----------
    data: Optional[EvaluationData]
        評価のデータ

    Returns
    ----------
    has: bool
        コピーの一覧があれば True
    """
    has = data is not None and (Path(data.source) / COPY_LIST).is_file()

    return has


def copy_environment(source: Path, place: Path) -> None:
    """
    実験に残した環境のコピーを, テーマのフォルダへ写す関数

    一覧にあるファイルだけを写す. 使う人が後から置いたファイルと, 鍵や認証の情報が
    入っていそうなファイルは写さない

    Parameters
    ----------
    source: Path
        実験の中の, 環境のコピーのディレクトリ
    place: Path
        写す先の, まだ無いディレクトリ

    Returns
    ----------
    None

    Raises
    ----------
    OSError
        読めないか書けない場合
    ValueError
        一覧の形が違う場合
    """
    record = json.loads((source / COPY_LIST).read_text(encoding="utf-8"))
    names = [str(item["path"]) for item in dicts(mapping(record).get("files"))]
    files = (source / COPY_DIR).resolve()
    try:
        (place / COPY_DIR).mkdir(parents=True)
        for name in names:
            path = PurePosixPath(name)
            outside = path.is_absolute() or (
                (files / path).resolve() != files / path
            )
            if outside or may_hold_secret(Path(name)):
                continue
            target = place / COPY_DIR / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(files / path, target)
        shutil.copyfile(source / COPY_LIST, place / COPY_LIST)
    except OSError:
        shutil.rmtree(place, ignore_errors=True)
        raise


async def read_run(
    problems: ThemeProblems, job: str
) -> Optional[dict[str, Any]]:
    """
    モデルを学習した実験の, 学習・評価の段階の中の場所を読む関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    job: str
        実験の識別子

    Returns
    ----------
    run: Optional[dict[str, Any]]
        project_id, run_id, path. 実験の記録が残っていなければ None

    Raises
    ----------
    StageError
        学習・評価の段階が答えない場合
    """
    stages = problems.client.for_request(problems.seconds)
    try:
        body = mapping(await stages.get("train", f"/jobs/{job}"))
    except StageError as error:
        if error.status == 404:
            return None
        raise
    path = run_api_path(body.get("project_id"), body.get("run_id"))
    run = (
        {
            "project_id": body["project_id"],
            "run_id": body["run_id"],
            "path": path,
        }
        if path is not None
        else None
    )

    return run


async def result_run(
    problems: ThemeProblems, result: str
) -> Optional[dict[str, Any]]:
    """
    推論に使ったモデルを学習した実験の, 学習・評価の段階の中の場所を読む関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    result: str
        推論の結果の識別子

    Returns
    ----------
    run: Optional[dict[str, Any]]
        read_run の値. 推論の結果か実験の記録が残っていないか, 学習・評価の段階を使わず
        に学習したモデルなら None

    Raises
    ----------
    StageError
        推論か学習・評価の段階が答えない場合
    """
    stages = problems.client.for_request(problems.seconds)
    try:
        body = mapping(await stages.get("infer", f"/results/{result}"))
    except StageError as error:
        if error.status == 404:
            return None
        raise
    job = text(body.get("job"))
    if job is None or not is_identifier(job):
        return None
    run = await read_run(problems, job)

    return run


async def passed_environment(
    problems: ThemeProblems,
    theme: Theme,
    question: Question,
    names: Collection[str],
) -> Optional[str]:
    """
    次の問いの問題に渡す, 選んだ方策を学習した環境のコピーを探す関数

    渡さなければ, 問題の設定の段階が, 前の問題の一番新しい実験から探す

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    theme: Theme
        テーマ
    question: Question
        これから問題を作る問い
    names: Collection[str]
        今ある問題の識別子

    Returns
    ----------
    place: Optional[str]
        実験の中の, 環境のコピーの場所. 元にするモデルが方策でないか, 残っていなければ
        None
    """
    model = source_model(theme, question, names)
    if model is None or not starts_from_policy(theme, question):
        return None
    try:
        run = await read_run(problems, model.result)
    except StageError:
        return None
    trained = await read_trained(problems, run)
    copy = mapping(trained.simulation.get("environment"))
    place = text(copy.get("path"))

    return place


async def read_policy(
    problems: ThemeProblems,
    problem: str,
    view: Mapping[str, Any],
    question: Optional[Question],
    used: Optional[EvaluationBase],
) -> Optional[PolicyGround]:
    """
    方策の問題で, 答えの下書きを作る元を読む関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    problem: str
        問題の識別子
    view: Mapping[str, Any]
        問題の設定の段階が返した問題
    question: Optional[Question]
        問題の付いた問い. まだテーマに無ければ None
    used: Optional[EvaluationBase]
        問いが使う評価. まだテーマに無ければ None

    Returns
    ----------
    ground: Optional[PolicyGround]
        下書きの元. 方策を環境で動かして比べられる問題でなければ None

    Raises
    ----------
    StageError
        学習・評価の段階が答えない場合
    """
    if used is None and view.get("skeleton_type") != POLICY_SKELETON:
        return None
    if used is not None and not used.runs_policies():
        return None
    items = await read_policies(problems, problem)
    source = policy_source(problem, items, question)
    trained = await read_trained(problems, source.result)
    evaluation = None
    if used is None and source.result is not None:
        evaluation = policy_evaluation(read_settings(view), view, trained)
        if evaluation is None:
            return None
    ground = PolicyGround(source, trained, evaluation)

    return ground


def policy_question(question: Mapping[str, Any]) -> dict[str, Any]:
    """
    問いの下書きの文を, 方策の問題の言い方にする関数

    Parameters
    ----------
    question: Mapping[str, Any]
        question_draft の値

    Returns
    ----------
    draft: dict[str, Any]
        「作ったモデル」を「学習した方策」に替えた下書き
    """
    texts = {
        kind: words.replace("作ったモデル", "学習した方策")
        for kind, words in question["texts"].items()
    }
    draft = {**question, "texts": texts}

    return draft
