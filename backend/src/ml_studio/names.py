"""
ML-Studio の画面とスマホ用の API が出す名前の表 (DESIGN の 5 の節の
「名前の置き場所」)

ジョブの状態と推論パッケージの種類の名前は, ここから ML-Studio の画面と
ML-Mobile に返す. 画面とスマホは名前を書き写さない
"""

from typing import Optional

from ml_eda import KIND_NAMES
from ml_quest import TASK_NAMES

# 学習・評価の段階のジョブの状態 (JobInfo の state) の名前. 学習・評価の
# 段階の状態の表示と同じ語
JOB_STATE_NAMES = {
    "running": "実行中",
    "finishing": "終了処理中",
    "completed": "完了",
    "stopped": "中断",
    "failed": "失敗",
    "unknown": "未完了",
}

# 表に無い状態の名前 (知らない値は v1 の中で足してよい値の種類のため)
UNKNOWN_JOB_STATE = "未完了"

# 推論パッケージの種類のうち, タスクの名前 (ML-Quest の TASK_NAMES) で出す
# もの
TASK_KINDS = ("anomaly", "uplift", "price", "demand", "group", "rank")

# 推論パッケージの種類のうち, タスクでもデータの種類 (ML-EDA の
# KIND_NAMES) でもないものの名前
BUNDLE_KIND_NAMES = {
    "items": "ファイルの組",
    "noise": "ノイズだけ",
    "ready": "既製のモデル",
}

# 種類が無いか, 表に無い種類の名前
UNKNOWN_KIND = "不明"


def job_state_name(state: str) -> str:
    """
    ジョブの状態の名前を返す関数

    Parameters
    ----------
    state: str
        ジョブの状態 (running など)

    Returns
    ----------
    name: str
        状態の名前. 表に無い状態は「未完了」
    """
    name = JOB_STATE_NAMES.get(state, UNKNOWN_JOB_STATE)

    return name


def kind_name(kind: Optional[str]) -> str:
    """
    推論パッケージの種類の名前を返す関数

    Parameters
    ----------
    kind: Optional[str]
        推論パッケージの種類の符号 (image, uplift など) か None

    Returns
    ----------
    name: str
        種類の名前. タスクに当たる種類はタスクの名前, データの種類は
        データの種類の名前. 種類が無いか表に無ければ「不明」
    """
    if kind is None:
        name = UNKNOWN_KIND
    elif kind in TASK_KINDS:
        name = TASK_NAMES.get(kind, kind)
    elif kind in BUNDLE_KIND_NAMES:
        name = BUNDLE_KIND_NAMES[kind]
    else:
        name = KIND_NAMES.get(kind, UNKNOWN_KIND)

    return name
