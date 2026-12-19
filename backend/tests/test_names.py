import json
import re
from pathlib import Path

import pytest
from ml_dashboard.core.job_state import job_state_names
from ml_quest import TASK_NAMES

from ml_studio.names import (
    TASK_KINDS,
    job_state_name,
    kind_name,
    screen_names,
)

# スマホ用の API の節の, 推論パッケージの種類の表の行 (| `kind` | 意味 |)
KIND_ROW = re.compile(r"^\| `([a-z_]+)` \| (.+?) \|$")

# ジョブの状態の節の, 状態の表の行 (| `state` | 名前 | 意味 |)
STATE_ROW = re.compile(r"^\| `([a-z_]+)` \| (.+?) \| .+ \|$")


def design_kinds() -> dict[str, str]:
    """
    docs/DESIGN.md のスマホ用の API の節にある種類の表を読む関数

    Parameters
    ----------
    None

    Returns
    ----------
    kinds: dict[str, str]
        種類の符号から意味の欄の名前への対応
    """
    design = Path(__file__).resolve().parents[2] / "docs" / "DESIGN.md"
    lines = design.read_text(encoding="utf-8").splitlines()
    start = lines.index("| `kind` | 意味 |")
    kinds: dict[str, str] = {}
    for line in lines[start + 2 :]:
        match = KIND_ROW.match(line)
        if match is None:
            break
        kinds[match.group(1)] = match.group(2)

    return kinds


@pytest.mark.parametrize(
    ("state", "name"),
    [
        ("running", "実行中"),
        ("finishing", "終了処理中"),
        ("completed", "完了"),
        ("stopped", "中断"),
        ("failed", "失敗"),
        ("unknown", "未完了"),
        ("queued", "未完了"),
    ],
)
def test_job_state_name(state: str, name: str) -> None:
    """
    ジョブの状態の名前と, 表に無い状態が「未完了」になることを確かめる
    関数

    Parameters
    ----------
    state: str
        ジョブの状態
    name: str
        期待する名前

    Returns
    ----------
    None
    """
    assert job_state_name(state) == name


def design_states() -> dict[str, str]:
    """
    docs/DESIGN.md のジョブの状態の節にある状態の表を読む関数

    Parameters
    ----------
    None

    Returns
    ----------
    states: dict[str, str]
        状態から名前の欄への対応
    """
    design = Path(__file__).resolve().parents[2] / "docs" / "DESIGN.md"
    lines = design.read_text(encoding="utf-8").splitlines()
    start = lines.index("| 状態 | 名前 (`state_name`) | 意味 |")
    states: dict[str, str] = {}
    for line in lines[start + 2 :]:
        match = STATE_ROW.match(line)
        if match is None:
            break
        states[match.group(1)] = match.group(2)

    return states


def test_job_states_match_design() -> None:
    """
    DESIGN のジョブの状態の表と, 持ち主の表の状態と名前が同じことを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert design_states() == job_state_names()


def test_task_kinds_have_names() -> None:
    """
    タスクの名前で出す種類が, 全て ML-Quest の TASK_NAMES にあることを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert set(TASK_KINDS) <= set(TASK_NAMES)


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        ("uplift", "効果を見積もる (uplift)"),
        ("anomaly", "異常の検知"),
        ("pointcloud", "点群"),
        ("noise", "ノイズだけ"),
        ("my_kind", "不明"),
        (None, "不明"),
    ],
)
def test_kind_name(kind: str | None, name: str) -> None:
    """
    推論パッケージの種類の名前が, タスクの名前, データの種類の名前,
    ML-Studio の表の順に決まることを確かめる関数

    Parameters
    ----------
    kind: str | None
        種類の符号
    name: str
        期待する名前

    Returns
    ----------
    None
    """
    assert kind_name(kind) == name


def test_kind_names_match_design() -> None:
    """
    DESIGN のスマホ用の API の種類の表と, 返す名前が同じことを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    kinds = design_kinds()
    assert len(kinds) == 16
    for kind, name in kinds.items():
        assert kind_name(kind) == name, kind


def test_screen_names_match_owners() -> None:
    """
    画面とスマホが出す名前の表が, 持ち主の表と画面のテストのコピー
    (frontend/src/test/screen-names.json) と同じことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    from ml_inference import SPLIT_NAMES
    from ml_provide.verdict_names import (
        REASON_HEADINGS,
        REASON_HEADS,
        VERDICT_KEY_HEADINGS,
        VERDICT_KEY_HEADS,
        VERDICT_KEY_NAMES,
        VERDICT_NAMES,
    )
    from ml_quest.verdict import LEVEL_BADGES, LEVEL_NAMES

    names = screen_names()
    root = Path(__file__).resolve().parents[2]
    stages = json.loads(
        (root / "parts" / "stage-names.json").read_text(encoding="utf-8")
    )
    assert names["stages"] == stages["stages"]
    assert names["states"] == stages["states"]
    assert names["levels"] == LEVEL_NAMES
    assert names["level_badges"] == LEVEL_BADGES
    # v1 の前からある 3 つの表は, 判定のキー (verdict) で引く前の形のまま
    assert names["verdicts"] == VERDICT_KEY_NAMES
    assert names["verdict_heads"] == VERDICT_KEY_HEADS
    assert names["reason_headings"] == VERDICT_KEY_HEADINGS
    assert set(names["verdicts"]) == {"reliable", "unreliable", "unknown"}
    assert names["verdicts"]["unknown"] == "この結果: 注意"
    # 判定の色 (level) で引く表は別の名前で足す
    assert names["level_verdicts"] == VERDICT_NAMES
    assert names["level_verdict_heads"] == REASON_HEADS
    assert names["level_reason_headings"] == REASON_HEADINGS
    assert names["level_verdicts"]["unknown"] == "この結果: 判定できない"
    assert names["series"] == {
        split: f"{SPLIT_NAMES[split]}の loss" for split in ("train", "valid")
    }
    # 警告の文は, 警告の値の全てにある (none は警告なし)
    assert set(names["warnings"]) == {"loss_not_finite", "loss_stalled"}
    copy = root / "frontend" / "src" / "test" / "screen-names.json"
    assert names == json.loads(copy.read_text(encoding="utf-8"))
