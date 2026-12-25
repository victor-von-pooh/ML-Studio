"""
ML-Studio の画面とスマホ用の API が出す名前を引く (docs/DESIGN.md の
「名前と言葉」)

名前は値を決めている持ち主の表から読み, ここは表を組み合わせて引くだけに
する. ジョブの状態は学習・評価の段階 (ML-Dashboard の job_state_names),
推論パッケージの種類はタスクに当たるものが ML-Quest の TASK_NAMES, データの
種類が ML-EDA の KIND_NAMES, 残りが ML-Inference の BUNDLE_KIND_NAMES.
学習の評価の段階は ML-Quest の ml_quest.verdict, この結果の判定は ML-Provide
の ml_provide.verdict_names. 学習の警告は, 警告を判定するスマホ用の API が
値を決めるので, 名前もここで持つ
"""

import functools
import json
from importlib import resources
from typing import Optional

from ml_dashboard.core.job_state import job_state_names
from ml_eda import KIND_NAMES
from ml_inference import BUNDLE_KIND_NAMES, SPLIT_NAMES
from ml_provide.verdict_names import (
    REASON_HEADINGS,
    REASON_HEADS,
    VERDICT_KEY_HEADINGS,
    VERDICT_KEY_HEADS,
    VERDICT_KEY_NAMES,
    VERDICT_NAMES,
)
from ml_quest import TASK_NAMES
from ml_quest.verdict import LEVEL_BADGES, LEVEL_NAMES

# 段階の名前と段階の状態の名前. 正は ML-Studio の parts/stage-names.json で,
# パッケージの中のコピーを読む (check_parts.py が正と同じかを確かめる)
STAGE_WORDS: dict[str, dict[str, str]] = json.loads(
    resources.files("ml_studio")
    .joinpath("stage_names.json")
    .read_text(encoding="utf-8")
)

# 学習の警告の値 (none は警告なし. 判定しなかった場合も none)
WARNING_NONE = "none"
WARNING_NOT_FINITE = "loss_not_finite"
WARNING_STALLED = "loss_stalled"

# 学習の警告の文 (警告なしの none には文を付けない)
WARNING_NAMES = {
    WARNING_NOT_FINITE: "loss が NaN か無限大になりました。",
    WARNING_STALLED: "loss が下がっていません。",
}

# loss の曲線の系列 (分割の名前に loss を付けて呼ぶ)
SERIES_SPLITS = ("train", "valid")

# 推論パッケージの種類のうち, タスクの名前 (ML-Quest の TASK_NAMES) で出す
# もの
TASK_KINDS = ("anomaly", "uplift", "price", "demand", "group", "rank")

# 種類が無いか, 表に無い種類の名前
UNKNOWN_KIND = "不明"


@functools.cache
def _job_state_table() -> dict[str, str]:
    """
    ジョブの状態の名前の表を 1 回だけ読んで返す関数

    ML-Dashboard の job_state_names() は読むたびに ML-Found の読み込みの
    排他を取る. 学習を初めて始めて PyTorch を読んでいる間にスマホ用の API
    から呼ぶと待たされるので, 表は起動の間に 1 回だけ読む

    Parameters
    ----------
    None

    Returns
    ----------
    table: dict[str, str]
        状態から名前への表
    """
    table: dict[str, str] = dict(job_state_names())

    return table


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
    # 表に無い状態は unknown の名前 (スマホ用の API の v1 は状態の値を後から
    # 足してよいので, 知らない状態にも名前を返す)
    names = _job_state_table()
    name = names.get(state, names["unknown"])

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


def screen_names() -> dict[str, dict[str, str]]:
    """
    ML-Studio の画面とスマホのアプリが出す名前の表を返す関数

    ML-Studio の画面の GET /api/studio/names と, スマホ用の API の
    GET /names が同じ表を返す (docs/DESIGN.md の「名前と言葉」)

    Parameters
    ----------
    None

    Returns
    ----------
    names: dict[str, dict[str, str]]
        名前の表. キーは次の 12 個
        stages: 段階の名前
        states: 段階の状態の名前
        levels: 学習の評価の短い名前
        level_badges: 学習の評価のバッジの語
        verdicts: この結果のラベル (キーは判定のキー verdict)
        verdict_heads: 理由の文の頭の言葉 (キーは verdict)
        reason_headings: 理由の見出し (キーは verdict)
        level_verdicts: この結果のラベル (キーは判定の色 level)
        level_verdict_heads: 理由の文の頭の言葉 (キーは level. 灰の
            unknown は頭を持たないので無い)
        level_reason_headings: 理由の見出し (キーは level)

        verdict で引く 3 つの表は, スマホ用の API の v1 の中でキーと意味を
        変えないために前の形のまま返す (docs/DESIGN.md の「スマホ用の API」). 新しい画面と
        スマホのアプリは level で引く 3 つの表を使う
        warnings: 学習の警告の文
        series: loss の曲線の系列名
    """
    names = {
        "stages": dict(STAGE_WORDS["stages"]),
        "states": dict(STAGE_WORDS["states"]),
        "levels": dict(LEVEL_NAMES),
        "level_badges": dict(LEVEL_BADGES),
        "verdicts": dict(VERDICT_KEY_NAMES),
        "verdict_heads": dict(VERDICT_KEY_HEADS),
        "reason_headings": dict(VERDICT_KEY_HEADINGS),
        "level_verdicts": dict(VERDICT_NAMES),
        "level_verdict_heads": dict(REASON_HEADS),
        "level_reason_headings": dict(REASON_HEADINGS),
        "warnings": dict(WARNING_NAMES),
        "series": {
            split: f"{SPLIT_NAMES[split]}の loss" for split in SERIES_SPLITS
        },
    }

    return names
