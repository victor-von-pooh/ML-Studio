"""
ML-Studio の画面とスマホ用の API が出す, ジョブの状態と推論パッケージの
種類の名前を引く (DESIGN の 5 の節の「名前の置き場所」)

名前は値を決めている持ち主の表から読み, ここは表を組み合わせて引くだけに
する. ジョブの状態は学習・評価の段階 (ML-Dashboard の JOB_STATE_NAMES),
推論パッケージの種類はタスクに当たるものが ML-Quest の TASK_NAMES, データの
種類が ML-EDA の KIND_NAMES, 残りが ML-Inference の BUNDLE_KIND_NAMES
"""

import json
from importlib import resources
from typing import Optional

from ml_dashboard.core.job_state import JOB_STATE_NAMES
from ml_eda import KIND_NAMES
from ml_inference import BUNDLE_KIND_NAMES
from ml_quest import TASK_NAMES

# 段階の名前と段階の状態の名前. 正は ML-Studio の parts/stage-names.json で,
# パッケージの中のコピーを読む (check_parts.py が正と同じかを確かめる)
STAGE_WORDS: dict[str, dict[str, str]] = json.loads(
    resources.files("ml_studio")
    .joinpath("stage_names.json")
    .read_text(encoding="utf-8")
)

# 表に無い状態に出す名前 (スマホ用の API の v1 は状態の値を後から足して
# よいので, 知らない状態にも名前を返す)
UNKNOWN_JOB_STATE = JOB_STATE_NAMES["unknown"]

# 推論パッケージの種類のうち, タスクの名前 (ML-Quest の TASK_NAMES) で出す
# もの
TASK_KINDS = ("anomaly", "uplift", "price", "demand", "group", "rank")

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
    name: str = JOB_STATE_NAMES.get(state, UNKNOWN_JOB_STATE)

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
        name = TASK_NAMES.get(kind, UNKNOWN_KIND)
    elif kind in BUNDLE_KIND_NAMES:
        name = BUNDLE_KIND_NAMES[kind]
    else:
        name = KIND_NAMES.get(kind, UNKNOWN_KIND)

    return name
