from collections.abc import Sequence
from typing import Any, Optional

import pytest
from test_mobile_read import LEAK, PROBLEM, Setup, make_job, make_state

from ml_studio.mobile import (
    MAX_WARNING_JOBS,
    STALL_EPOCHS,
    STALL_MIN_EPOCHS,
    StageClient,
    StageError,
    judge_warning,
)

COLUMNS = ["epoch", "train/loss", "valid/loss", "lr"]


def make_history(
    train: Sequence[Optional[float]], valid: Sequence[Optional[float]]
) -> dict[str, Any]:
    """
    エポックごとの損失から, 段階の history の応答を作る関数

    Parameters
    ----------
    train: Sequence[Optional[float]]
        エポックごとの学習の損失 (NaN と無限大は段階が None にする)
    valid: Sequence[Optional[float]]
        エポックごとの検証の損失

    Returns
    ----------
    history: dict[str, Any]
        columns と rows
    """
    rows = [
        {"epoch": index + 1, "train/loss": loss, "valid/loss": check,
         "lr": 0.1}
        for index, (loss, check) in enumerate(zip(train, valid, strict=True))
    ]

    return {"columns": COLUMNS, "rows": rows}


def falling(count: int) -> list[Optional[float]]:
    """
    下がり続ける損失の並びを作る関数

    Parameters
    ----------
    count: int
        エポック数

    Returns
    ----------
    values: list[Optional[float]]
        損失の並び
    """
    values: list[Optional[float]] = [1.0 / (index + 1) for index in range(count)]

    return values


def flat_after_best(count: int) -> list[Optional[float]]:
    """
    1 エポック目が最良で, その後は下がらない検証の損失を作る関数

    Parameters
    ----------
    count: int
        エポック数

    Returns
    ----------
    values: list[Optional[float]]
        検証の損失の並び
    """
    values: list[Optional[float]] = [0.5]
    values.extend([1.0] * (count - 1))

    return values


def test_judge_not_finite() -> None:
    """
    最新の損失が数でない場合に loss_not_finite になることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 学習の損失は毎エポック記録するので, 最新の None は数でない
    history = make_history([1.0, 0.8, None], [1.2, 1.0, 0.9])
    assert judge_warning(history) == "loss_not_finite"
    # 無限大と NaN がそのまま届いた場合も
    for bad in (float("nan"), float("inf")):
        history = make_history([1.0, bad], [1.2, 1.0])
        assert judge_warning(history) == "loss_not_finite"
    # 1 エポック目から数でない
    assert judge_warning(make_history([None], [None])) == "loss_not_finite"
    # 毎エポック検証していた実験の検証の損失が最新で None
    history = make_history([1.0, 0.8, 0.7], [1.2, 1.0, None])
    assert judge_warning(history) == "loss_not_finite"
    # 最新より前の None は見ない (今は回復している)
    history = make_history([None, 0.8, 0.7], [None, 1.0, 0.9])
    assert judge_warning(history) == "none"


def test_judge_valid_interval() -> None:
    """
    検証の間隔が空く実験の検証の null を数でないとみなさないことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 2 エポックおきに検証する実験の最新のエポックは検証していない
    history = make_history(
        [1.0, 0.9, 0.8, 0.7], [None, 1.0, None, 0.9]
    )
    assert judge_warning(history) == "none"
    history = make_history([1.0, 0.9, 0.8], [None, 1.0, None])
    assert judge_warning(history) == "none"
    # 検証の損失を持たない実験
    history = {"columns": ["epoch", "train/loss"], "rows": [
        {"epoch": 1, "train/loss": 1.0}, {"epoch": 2, "train/loss": 0.9}
    ]}
    assert judge_warning(history) == "none"


@pytest.mark.parametrize(("stale", "expected"), [
    (STALL_EPOCHS - 1, "none"),
    (STALL_EPOCHS, "loss_stalled"),
    (STALL_EPOCHS + 3, "loss_stalled"),
])
def test_judge_stalled_boundary(stale: int, expected: str) -> None:
    """
    最良のエポックから STALL_EPOCHS 以上たつと loss_stalled になる
    ことを確かめる関数

    Parameters
    ----------
    stale: int
        最良のエポックから最新のエポックまでの差
    expected: str
        期待する警告

    Returns
    ----------
    None
    """
    count = STALL_MIN_EPOCHS + 5
    best = count - stale
    valid: list[Optional[float]] = [
        1.0 / (index + 1) if index + 1 <= best else 1.0
        for index in range(count)
    ]
    history = make_history([0.5] * count, valid)
    assert judge_warning(history) == expected


def test_judge_stalled_few_epochs() -> None:
    """
    エポックが少ないうちは判定せず, 下がり続ける間は警告が無いことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 最良が 1 エポック目でも, 判定を始めるエポック数の前は none
    count = STALL_MIN_EPOCHS - 1
    flat = flat_after_best(count)
    assert judge_warning(make_history([0.5] * count, flat)) == "none"
    # 始めるエポック数ちょうどなら判定する
    count = STALL_MIN_EPOCHS
    flat = flat_after_best(count)
    assert judge_warning(make_history([0.5] * count, flat)) == "loss_stalled"
    # 下がり続けていれば長くても none
    assert judge_warning(
        make_history([0.5] * 40, falling(40))
    ) == "none"
    # 空と形の違う応答
    assert judge_warning({"columns": COLUMNS, "rows": []}) == "none"
    bodies: list[Any] = [
        None, [], "x", {"rows": 3}, {"columns": 3, "rows": [1, {}]}
    ]
    for body in bodies:
        assert judge_warning(body) == "none"


def test_judge_resumed_epochs() -> None:
    """
    再開でエポックが重なる行は最後の行を使うことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    history = make_history([1.0, 0.9, 0.8], [1.2, 1.1, 1.0])
    history["rows"].append(
        {"epoch": 3, "train/loss": None, "valid/loss": None, "lr": 0.1}
    )
    assert judge_warning(history) == "loss_not_finite"


def test_training_warning() -> None:
    """
    問題のジョブの項目に警告が付き, 動いていないジョブは none で
    曲線を読まないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [
        make_job("job-run"),
        make_job("job-fin", state="finishing"),
        make_job("job-done", state="completed"),
    ]
    setup = Setup(state)
    response = setup.get(f"/problems/{PROBLEM}/training")
    items = {item["job"]: item for item in response.json()["items"]}
    assert items["job-run"]["warning"] == "loss_not_finite"
    assert items["job-fin"]["warning"] == "none"
    assert items["job-done"]["warning"] == "none"
    histories = [call for call in setup.calls if call[2].endswith("/history")]
    assert len(histories) == 1
    assert LEAK not in response.text


def test_running_warning() -> None:
    """
    動いている学習の一覧に警告が付くことと, 曲線の読み込みが
    他の問題のジョブと動いていない学習に増えないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    count = STALL_MIN_EPOCHS + 5
    flat = flat_after_best(count)
    state["history"] = make_history([0.5] * count, flat)
    state["jobs"] = [
        make_job("job-run"),
        make_job("job-fin", state="finishing"),
        make_job("job-done", state="completed"),
        make_job("job-other", problem="other"),
    ]
    setup = Setup(state)
    response = setup.get("/training/running")
    assert response.status_code == 200
    items = {item["job"]: item for item in response.json()["items"]}
    assert set(items) == {"job-run", "job-fin"}
    assert items["job-run"]["warning"] == "loss_stalled"
    assert items["job-fin"]["warning"] == "none"
    assert set(items["job-run"]) == {
        "problem", "problem_name", "job", "state", "started_at", "epoch",
        "warning"
    }
    histories = [call for call in setup.calls if call[2].endswith("/history")]
    assert len(histories) == 1
    assert LEAK not in response.text


def test_running_warning_limit() -> None:
    """
    曲線を読むジョブが MAX_WARNING_JOBS 件までで, 新しい順に読み,
    超えた分は none になることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    total = MAX_WARNING_JOBS + 3
    state["jobs"] = [
        make_job(f"job-{index}", created_at=f"2026-11-01T10:{index:02d}:00+09:00")
        for index in range(total)
    ]
    setup = Setup(state)
    items = setup.get("/training/running").json()["items"]
    warnings = [item["warning"] for item in items]
    assert items[0]["job"] == f"job-{total - 1}"
    assert warnings == (
        ["loss_not_finite"] * MAX_WARNING_JOBS + ["none"] * 3
    )
    histories = [call for call in setup.calls if call[2].endswith("/history")]
    assert len(histories) == MAX_WARNING_JOBS


def test_warning_curve_unreadable() -> None:
    """
    曲線が読めない場合は警告を出さず, 全体を失敗にしないことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    paths = ("/training/running", f"/problems/{PROBLEM}/training")

    # 曲線が無い (404)
    state = make_state()
    del state["history"]
    state["jobs"] = [make_job("job-run")]
    for path in paths:
        response = Setup(state).get(path)
        assert response.status_code == 200
        assert response.json()["items"][0]["warning"] == "none"

    # 形の違う曲線
    bodies: list[Any] = [{"x": 1}, [], "x", None]
    for body in bodies:
        state = make_state()
        state["history"] = body
        state["jobs"] = [make_job("job-run")]
        for path in paths:
            response = Setup(state).get(path)
            assert response.status_code == 200
            assert response.json()["items"][0]["warning"] == "none"

    # 実験の場所が使えない値のジョブは曲線を呼ばない
    for change in ({"run_id": None}, {"run_id": "a/b"},
                   {"project_id": "x/y"}, {"run_id": LEAK}):
        state = make_state()
        state["history"] = make_history([1.0, None], [1.2, None])
        state["jobs"] = [make_job("job-run", **change)]
        setup = Setup(state)
        for path in paths:
            response = setup.get(path)
            assert response.status_code == 200
            assert response.json()["items"][0]["warning"] == "none"
        assert not [c for c in setup.calls if c[2].endswith("/history")]
        assert LEAK not in response.text


def test_warning_curve_stage_error(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    曲線の読み込みが段階の誤りで落ちても, 一覧は 200 で警告が none に
    なることを確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        差し替えの道具

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [make_job("job-run")]
    original = StageClient.get

    async def get(self: StageClient, stage: str, path: str, *args: Any) -> Any:
        # 曲線の経路だけ段階が落ちた場合にする
        if path.endswith("/history"):
            raise StageError(stage, 500)
        return await original(self, stage, path, *args)

    monkeypatch.setattr(StageClient, "get", get)
    for path in ("/training/running", f"/problems/{PROBLEM}/training"):
        response = Setup(state).get(path)
        assert response.status_code == 200
        assert response.json()["items"][0]["warning"] == "none"
