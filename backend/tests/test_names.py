import re
from pathlib import Path

import pytest
from ml_dashboard.core.job_state import JOB_STATE_NAMES

from ml_studio.names import job_state_name, kind_name

# スマホ用の API の節の, 推論パッケージの種類の表の行 (| `kind` | 意味 |)
KIND_ROW = re.compile(r"^\| `([a-z_]+)` \| (.+?) \|$")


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


def test_job_states_cover_design() -> None:
    """
    名前の表が DESIGN の「ジョブの状態」の状態を全て持つことを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert set(JOB_STATE_NAMES) == {
        "running",
        "finishing",
        "completed",
        "stopped",
        "failed",
        "unknown",
    }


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
