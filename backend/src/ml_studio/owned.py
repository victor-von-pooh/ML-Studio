"""
問題と一緒に消える物を数え, 問題を消すモジュール

ホームの問題の一覧から問題を消すときに, 各段階の数える API と消す API を
順に呼ぶ. 各段階が消すのは
自分の保存場所の中の物だけで, 何が問題につながるかは各段階が決める.
ML-Studio は段階の答えを並べ, 消す順を守るだけにする
"""

import asyncio
import logging
from pathlib import Path
from typing import Any, Optional

from ml_studio.stages import STAGE_NAMES, StageClient, StageError, text

LOGGER = logging.getLogger(__name__)

# 数える API を呼ぶ段階 (問題の設定の段階を除く). 消す順は後の段階から
# (後の段階が前の段階の物を指すため. 推論パッケージは実験を, 学習の
# 記録は学習のプロジェクトの場所を指す). 問題の設定の段階は最後に消す
# (ほかの段階が数えるときに, 問題の設定の記録を読むため)
OWNED_STAGES = ("data", "train", "infer")
DELETE_ORDER = ("infer", "train", "data")

# 画面に出す段階の並び (段階の並びの順. モデルの作成・選定の段階が持つのは, 前の問題
# から引き継いだ定義の写しだけで, 使う人が作った物は無いので並べない)
SHOWN_STAGES = ("problem", "data", "train", "infer")

# 数える API の 1 回の呼び出しの秒数の上限 (保存場所の一覧を全て読むため,
# 一覧の読み出しより長くする)
OWNED_TIMEOUT = 60.0

# 消す API の 1 回の呼び出しの秒数の上限. 段階は消す処理を途中で止めない
# ので, 上限で待つのをやめても段階は消し続ける. 消し終わる前に失敗を返さ
# ないよう, 重みや .venv の入ったフォルダを消すのに足りる長さにする
DELETE_TIMEOUT = 600.0

# 1 つの消す要求の全体に許す秒数 (数える API と, 4 つの段階の消す API)
DELETE_REQUEST_SECONDS = OWNED_TIMEOUT + DELETE_TIMEOUT * len(SHOWN_STAGES)

# 一覧の 1 行の物の名前と理由の字数の上限
MAX_LABEL_CHARS = 100
MAX_REASON_CHARS = 300

# 段階が理由の文を返さずに消せなかったときに足す文
NO_ANSWER = (
    "段階が応答しませんでした。ML-Studio を起動し直してから、もう一度"
    "消してください。"
)


# 問題を消せなかったことを表すエラー (画面に返す状態の数, 画面に出す文,
# 消し終えた段階の鍵の並び)
class DeleteFailed(Exception):
    def __init__(self, status: int, detail: str, removed: list[str]):
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.removed = removed


def pick_rows(value: Any, with_reason: bool) -> list[dict[str, Any]]:
    """
    段階が返した remove か keep の並びから, 形の合う行だけを取る関数

    Parameters
    ----------
    value: Any
        段階が返した並び
    with_reason: bool
        理由の文 reason を持つ行か (keep)

    Returns
    ----------
    rows: list[dict[str, Any]]
        label, count (1 以上の整数) と, with_reason なら reason. 数が 0 の
        行と形の合わない行は除く
    """
    rows: list[dict[str, Any]] = []
    if not isinstance(value, list):
        return rows
    for item in value:
        if not isinstance(item, dict):
            continue
        label = text(item.get("label"))
        count = item.get("count")
        if (
            label is None
            or isinstance(count, bool)
            or not isinstance(count, int)
            or count < 1
        ):
            continue
        row: dict[str, Any] = {
            "label": label[:MAX_LABEL_CHARS],
            "count": count,
        }
        if with_reason:
            reason = text(item.get("reason"))
            row["reason"] = reason[:MAX_REASON_CHARS] if reason else None
        rows.append(row)

    return rows


def pick_owned(stage: str, body: Any) -> dict[str, Any]:
    """
    段階の数える API (か消す API) の答えを, 画面に出す 1 つの段階の値にする
    関数

    Parameters
    ----------
    stage: str
        段階の鍵
    body: Any
        段階が返した remove, keep, busy

    Returns
    ----------
    owned: dict[str, Any]
        stage, name (段階の名前), remove, keep, busy (途中の処理の理由の
        文か None)
    """
    found = body if isinstance(body, dict) else {}
    busy = text(found.get("busy"))
    owned = {
        "stage": stage,
        "name": STAGE_NAMES.get(stage, stage),
        "remove": pick_rows(found.get("remove"), False),
        "keep": pick_rows(found.get("keep"), True),
        "busy": busy[:MAX_REASON_CHARS] if busy else None,
    }

    return owned


def pick_projects(value: Any) -> list[dict[str, Any]]:
    """
    問題の設定の段階が返した学習のプロジェクトのフォルダの並びを読む関数

    Parameters
    ----------
    value: Any
        問題の設定の段階の owned の projects

    Returns
    ----------
    projects: list[dict[str, Any]]
        path, part (段の名前か None), exists, shared, reason (欄に印を
        付けても消さない理由の文か None). path の無い行は除く
    """
    projects: list[dict[str, Any]] = []
    if not isinstance(value, list):
        return projects
    for item in value:
        if not isinstance(item, dict):
            continue
        path = text(item.get("path"))
        if path is None:
            continue
        reason = text(item.get("reason"))
        projects.append(
            {
                "path": path,
                "part": text(item.get("part")),
                "exists": item.get("exists") is True,
                "shared": item.get("shared") is True,
                "reason": reason[:MAX_REASON_CHARS] if reason else None,
            }
        )

    return projects


def shown_path(path: str) -> str:
    """
    フォルダの場所を, ホームの下ならホームを ~ にした形にする関数

    Parameters
    ----------
    path: str
        絶対パス

    Returns
    ----------
    shown: str
        画面に出す場所 (ホームの下は ~/..., ほかはそのまま. ほかの画面と
        同じく, ホームの外に置かない限り全体のパスを出さないため)
    """
    home = str(Path.home())
    shown = path
    if path == home:
        shown = "~"
    elif home not in ("", "/") and path.startswith(home + "/"):
        shown = "~" + path[len(home) :]

    return shown


async def read_owned(stages: StageClient, problem: str) -> dict[str, Any]:
    """
    問題と一緒に消える物を段階ごとに数える関数 (何も変えない)

    Parameters
    ----------
    stages: StageClient
        OWNED_CALLS を呼べる, 段階の API を呼ぶもの
    problem: str
        問題の識別子 (形を確かめたもの)

    Returns
    ----------
    owned: dict[str, Any]
        id, stages (SHOWN_STAGES の順の pick_owned の値), projects
        (pick_projects の値. 今は無いフォルダも含む), payload (ほかの段階に
        渡す値)

    Raises
    ----------
    StageError
        どれかの段階が数えられない場合 (問題の設定の段階の 404 は, 一覧に
        無い問題)
    """
    found = await stages.get(
        "problem", f"/problems/{problem}/owned", timeout=OWNED_TIMEOUT
    )
    body = found if isinstance(found, dict) else {}
    projects = pick_projects(body.get("projects"))
    payload = {
        "problem_id": problem,
        "problem_file": text(body.get("problem_file")) or "",
        # 今は無いフォルダも渡す (フォルダを手で消した後も, 学習・評価の
        # 段階の登録などは残っているため)
        "projects": [item["path"] for item in projects],
    }
    counted = await asyncio.gather(
        *(
            stages.post(
                stage, "/problems/owned", payload, timeout=OWNED_TIMEOUT
            )
            for stage in OWNED_STAGES
        )
    )
    answers = {
        "problem": body,
        **dict(zip(OWNED_STAGES, counted, strict=True)),
    }
    owned = {
        "id": problem,
        "stages": [
            pick_owned(stage, answers[stage]) for stage in SHOWN_STAGES
        ],
        "projects": projects,
        "payload": payload,
    }

    return owned


def busy_text(owned: dict[str, Any]) -> Optional[str]:
    """
    途中の処理がある段階の名前と理由を 1 つの文にする関数

    Parameters
    ----------
    owned: dict[str, Any]
        read_owned の値

    Returns
    ----------
    detail: Optional[str]
        「<段階の名前>の段階に途中の処理があるので、何も消していません。」と
        各段階の理由の文. 途中の処理が無ければ None
    """
    busy = [item for item in owned["stages"] if item["busy"]]
    if not busy:
        return None
    names = "、".join(item["name"] for item in busy)
    reasons = "".join(item["busy"] for item in busy)
    detail = (
        f"{names}の段階に途中の処理があるので、何も消していません。{reasons}"
    )

    return detail


def failed_text(
    stage: str, error: StageError, removed: list[str]
) -> DeleteFailed:
    """
    段階が消せなかったときに画面に返すエラーを作る関数

    Parameters
    ----------
    stage: str
        消せなかった段階の鍵
    error: StageError
        段階のエラー
    removed: list[str]
        消し終えた段階の鍵 (消した順)

    Returns
    ----------
    failed: DeleteFailed
        状態の数 (段階が返した 400, 409, 500 はそのまま. 応答が無いか
        ほかの数は 502) と, どの段階まで消したかの文
    """
    name = STAGE_NAMES.get(stage, stage)
    # 消す API の detail は, 各段階が画面に出すために書いた文
    reason = error.detail or NO_ANSWER
    if removed:
        done = "、".join(STAGE_NAMES.get(key, key) for key in removed)
        head = (
            f"{done}の段階の物は消しました。{name}の段階で消せなかったので、"
            "問題は一覧に残っています。"
        )
    else:
        head = f"{name}の段階で消せなかったので、何も消していません。"
    status = error.status if error.status in (400, 409, 500) else 502
    failed = DeleteFailed(status, head + reason, list(removed))

    return failed


async def delete_owned(
    stages: StageClient, problem: str, projects: bool
) -> dict[str, Any]:
    """
    問題と, 問題につながる各段階の物を消す関数

    先に全ての段階で数えて途中の処理が無いかを確かめ, どこかにあれば何も
    消さない. 次に DELETE_ORDER の順に各段階の消す API を呼び, 最後に問題の
    設定の段階で問題を消す. 途中で消せなければ, そこで止める

    Parameters
    ----------
    stages: StageClient
        OWNED_CALLS を呼べる, 段階の API を呼ぶもの
    problem: str
        問題の識別子 (形を確かめたもの)
    projects: bool
        学習のプロジェクトのフォルダも消すか (問題の設定の段階が, 消して
        よいフォルダだけを消す)

    Returns
    ----------
    deleted: dict[str, Any]
        id, stages (SHOWN_STAGES の順の, 消した物と残した物)

    Raises
    ----------
    StageError
        消す前に数えられない場合 (何も消していない)
    DeleteFailed
        途中の処理がある場合 (409. 何も消していない) と, 段階が消せなかった
        場合
    """
    owned = await read_owned(stages, problem)
    busy = busy_text(owned)
    if busy is not None:
        raise DeleteFailed(409, busy, [])

    answers: dict[str, Any] = {}
    removed: list[str] = []
    for stage in DELETE_ORDER:
        try:
            answers[stage] = await stages.post(
                stage,
                "/problems/owned/delete",
                owned["payload"],
                timeout=DELETE_TIMEOUT,
            )
        except StageError as error:
            raise failed_text(stage, error, removed) from error
        removed.append(stage)
    # 引き継いだ定義の写しは, 消せなくても段階が後で片付けるので, 問題を消すのを止めない
    try:
        await stages.post("model", "/problems/owned/delete", owned["payload"])
    except StageError as error:
        LOGGER.warning(
            "引き継いだモデルの定義の写しを消せません (状態 %s)", error.status
        )
    try:
        await stages.delete(
            "problem",
            f"/problems/{problem}",
            params={"projects": "true" if projects else "false"},
            timeout=DELETE_TIMEOUT,
        )
    except StageError as error:
        raise failed_text("problem", error, removed) from error
    answers["problem"] = next(
        item for item in owned["stages"] if item["stage"] == "problem"
    )
    deleted = {
        "id": problem,
        "stages": [
            pick_owned(stage, answers[stage]) for stage in SHOWN_STAGES
        ],
    }

    return deleted
