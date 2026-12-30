import asyncio
import time
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Optional

import httpx
import pytest
from test_mobile_read import (
    LEAK,
    PROBLEM,
    Setup,
    fake_stages,
    make_job,
    make_state,
)

import ml_studio.mobile as mobile
from ml_studio.mobile import (
    MAX_WARNING_CACHE,
    MAX_WARNING_JOBS,
    STALL_CHECKS,
    WARNING_CACHE_SEC,
    create_mobile_api,
    judge_warning,
)
from ml_studio.stages import (
    StageClient,
    StageError,
)

COLUMNS = ["epoch", "train/loss", "valid/loss", "lr"]


def make_history(
    train: Sequence[Optional[float]], valid: Sequence[Optional[float]]
) -> dict[str, Any]:
    """
    エポックごとの loss から, 学習・評価の段階が返す history を作る関数

    Parameters
    ----------
    train: Sequence[Optional[float]]
        エポックごとの学習の loss (NaN と無限大は段階が None にする)
    valid: Sequence[Optional[float]]
        エポックごとの検証の loss

    Returns
    ----------
    history: dict[str, Any]
        columns と rows
    """
    rows = [
        {
            "epoch": index + 1,
            "train/loss": loss,
            "valid/loss": check,
            "lr": 0.1,
        }
        for index, (loss, check) in enumerate(zip(train, valid, strict=True))
    ]

    return {"columns": COLUMNS, "rows": rows}


def falling(count: int) -> list[Optional[float]]:
    """
    下がり続ける loss の並びを作る関数

    Parameters
    ----------
    count: int
        エポック数

    Returns
    ----------
    values: list[Optional[float]]
        loss の並び
    """
    values: list[Optional[float]] = [
        1.0 / (index + 1) for index in range(count)
    ]

    return values


def test_judge_not_finite() -> None:
    """
    最新の loss が NaN か無限大の場合に loss_not_finite になることを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 学習の loss は毎エポック記録するので, 最新の None は NaN か無限大
    history = make_history([1.0, 0.8, None], [1.2, 1.0, 0.9])
    assert judge_warning(history) == "loss_not_finite"
    # 無限大と NaN がそのまま届いた場合も
    for bad in (float("nan"), float("inf")):
        history = make_history([1.0, bad], [1.2, 1.0])
        assert judge_warning(history) == "loss_not_finite"
    # 1 エポック目から NaN
    assert judge_warning(make_history([None], [None])) == "loss_not_finite"
    # 毎エポック検証している実験の最新の検証の loss が None
    history = make_history([1.0, 0.8, 0.7], [1.2, 1.0, None])
    assert judge_warning(history) == "loss_not_finite"
    # 最新より前の None は見ない (今は回復している)
    history = make_history([None, 0.8, 0.7], [None, 1.0, 0.9])
    assert judge_warning(history) == "none"


def test_judge_valid_interval() -> None:
    """
    検証の間隔が空く実験の検証の null を NaN とみなさないことを
    確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 2 エポックおきに検証する実験の最新のエポックは検証していない
    history = make_history([1.0, 0.9, 0.8, 0.7], [None, 1.0, None, 0.9])
    assert judge_warning(history) == "none"
    history = make_history([1.0, 0.9, 0.8], [None, 1.0, None])
    assert judge_warning(history) == "none"
    # 検証の loss を持たない実験
    history = {
        "columns": ["epoch", "train/loss"],
        "rows": [
            {"epoch": 1, "train/loss": 1.0},
            {"epoch": 2, "train/loss": 0.9},
        ],
    }
    assert judge_warning(history) == "none"


def stalled_history(after: int, interval: int = 1) -> dict[str, Any]:
    """
    最良の検証の後に, 下がらない検証が after 回ある推移を作る関数

    Parameters
    ----------
    after: int
        最良のエポックより後の検証の回数
    interval: int = 1
        検証するエポックの間隔 (検証しないエポックの検証の loss は None)

    Returns
    ----------
    history: dict[str, Any]
        columns と rows
    """
    # 最良は最初の検証 (エポック interval)
    count = interval * (after + 1)
    valid: list[Optional[float]] = [
        (0.5 if epoch == interval else 1.0) if epoch % interval == 0 else None
        for epoch in range(1, count + 1)
    ]

    return make_history([0.5] * count, valid)


@pytest.mark.parametrize("interval", [1, 5])
def test_judge_stalled_boundary(interval: int) -> None:
    """
    最良の後の検証が STALL_CHECKS 回になると loss_stalled になることを
    確認する関数

    検証の間隔が 5 のときは, エポック数でなく検証の回数で数える

    Parameters
    ----------
    interval: int
        検証するエポックの間隔

    Returns
    ----------
    None
    """
    below = stalled_history(STALL_CHECKS - 1, interval)
    assert judge_warning(below) == "none"
    assert judge_warning(stalled_history(STALL_CHECKS, interval)) == (
        "loss_stalled"
    )
    assert judge_warning(stalled_history(STALL_CHECKS + 3, interval)) == (
        "loss_stalled"
    )


def test_judge_stalled_last_epoch() -> None:
    """
    最後のエポックを残す実験では, 検証の loss が最良より下がらなくても警告を出さ
    ず, NaN は警告することを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    history = stalled_history(STALL_CHECKS + 3)
    assert judge_warning(history, last_kept=True) == "none"
    history = make_history([1.0, None], [1.2, None])
    assert judge_warning(history, last_kept=True) == "loss_not_finite"


def test_judge_stalled_interval_not_early() -> None:
    """
    検証の間隔が空く実験で, 最良から 10 エポックたっても, 検証が
    10 回に届かなければ loss_stalled にならないことを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 間隔 5 で最良の後に検証が 2 回 (最良から 10 エポック)
    history = stalled_history(2, interval=5)
    assert history["rows"][-1]["epoch"] - 5 == STALL_CHECKS
    assert judge_warning(history) == "none"


def test_judge_stalled_few_epochs() -> None:
    """
    エポックが少ないうちは判定せず, 下がり続ける間は警告がないことを
    確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 最良の後の検証が足りないうちは none
    assert judge_warning(stalled_history(1)) == "none"
    assert judge_warning(make_history([0.5], [0.5])) == "none"
    # 下がり続けていれば長くても none
    assert judge_warning(make_history([0.5] * 40, falling(40))) == "none"
    # 空と形式が違うレスポンス
    assert judge_warning({"columns": COLUMNS, "rows": []}) == "none"
    bodies: list[Any] = [
        None,
        [],
        "x",
        {"rows": 3},
        {"columns": 3, "rows": [1, {}]},
    ]
    for body in bodies:
        assert judge_warning(body) == "none"


def test_judge_missing_key() -> None:
    """
    最新の行にキーがない場合は判定せず, キーがあって値が null の場合と
    区別することを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 学習中の推移はログから作るので, 最新の行にキーがないことがある
    history = make_history([1.0, 0.8, 0.7], [1.2, 1.0, 0.9])
    history["rows"][-1] = {"epoch": 3}
    assert judge_warning(history) == "none"
    # valid/loss だけがない行 (train/loss は有限)
    history = make_history([1.0, 0.8, 0.7], [1.2, 1.0, 0.9])
    del history["rows"][-1]["valid/loss"]
    assert judge_warning(history) == "none"
    # train/loss だけがない行 (valid/loss は有限)
    history = make_history([1.0, 0.8, 0.7], [1.2, 1.0, 0.9])
    del history["rows"][-1]["train/loss"]
    assert judge_warning(history) == "none"
    # キーがあって null なら NaN か無限大
    history = make_history([1.0, 0.8, 0.7], [1.2, 1.0, 0.9])
    history["rows"][-1]["train/loss"] = None
    assert judge_warning(history) == "loss_not_finite"
    history = make_history([1.0, 0.8, 0.7], [1.2, 1.0, 0.9])
    history["rows"][-1]["valid/loss"] = None
    assert judge_warning(history) == "loss_not_finite"


def test_judge_resumed_epochs() -> None:
    """
    再開でエポックが重なる行は最後の行を使うことを確認する関数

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


def test_training_warning_last_epoch() -> None:
    """
    最良のエポックを選ばない実験のジョブ (best が null) には loss_stalled が付か
    ず, 選ぶ実験と, 実験の情報がまだ無いジョブには付くことを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = stalled_history(STALL_CHECKS)
    run = make_job("job-best")["run"]
    state["jobs"] = [
        make_job("job-best"),
        make_job("job-last", run={**run, "best": None}),
        make_job("job-start", run=None),
    ]
    setup = Setup(state)
    response = setup.get(f"/problems/{PROBLEM}/training")
    warnings = {
        item["job"]: item["warning"] for item in response.json()["items"]
    }
    assert warnings == {
        "job-best": "loss_stalled",
        "job-last": "none",
        "job-start": "loss_stalled",
    }


def test_training_warning() -> None:
    """
    問題のジョブの項目に警告が付き, 動いていないジョブは none で
    指標の推移を取得しないことを確認する関数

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
    動いている学習の一覧に警告が付くことと, 指標の推移の取得が
    他の問題のジョブや動いていない学習に増えないことを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = stalled_history(STALL_CHECKS + 2)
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
        "problem",
        "problem_name",
        "job",
        "state",
        "state_name",
        "started_at",
        "epoch",
        "warning",
        "part",
    }
    histories = [call for call in setup.calls if call[2].endswith("/history")]
    assert len(histories) == 1
    assert LEAK not in response.text


def test_running_warning_japanese_name() -> None:
    """
    日本語の名前の実験にも, 動いている学習の警告が付くことを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = stalled_history(STALL_CHECKS + 2)
    job = make_job("job-run")
    job["run_id"] = "傘は5mm以上/2026-11-01/10-00-00"
    state["jobs"] = [job]
    setup = Setup(state)
    items = setup.get("/training/running").json()["items"]
    assert items[0]["warning"] == "loss_stalled"
    # 段階は元の名前で受け取る
    assert (
        "train",
        "GET",
        "/projects/proj-1/runs/傘は5mm以上/2026-11-01/10-00-00/history",
    ) in setup.calls


def test_running_warning_limit() -> None:
    """
    指標の推移を取得するジョブが MAX_WARNING_JOBS 件までで, 新しい順に取得し,
    超えた分は none になることを確認する関数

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
        make_job(
            f"job-{index}", created_at=f"2026-11-01T10:{index:02d}:00+09:00"
        )
        for index in range(total)
    ]
    setup = Setup(state)
    items = setup.get("/training/running").json()["items"]
    warnings = [item["warning"] for item in items]
    assert items[0]["job"] == f"job-{total - 1}"
    assert warnings == (["loss_not_finite"] * MAX_WARNING_JOBS + ["none"] * 3)
    histories = [call for call in setup.calls if call[2].endswith("/history")]
    assert len(histories) == MAX_WARNING_JOBS


def test_warning_curve_unreadable() -> None:
    """
    指標の推移を取得できない場合は警告を出さず, 全体を失敗にしないことを
    確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    paths = ("/training/running", f"/problems/{PROBLEM}/training")

    # 指標の推移がない (404)
    state = make_state()
    del state["history"]
    state["jobs"] = [make_job("job-run")]
    for path in paths:
        response = Setup(state).get(path)
        assert response.status_code == 200
        assert response.json()["items"][0]["warning"] == "none"

    # 形式が違うレスポンス
    bodies: list[Any] = [{"x": 1}, [], "x", None]
    for body in bodies:
        state = make_state()
        state["history"] = body
        state["jobs"] = [make_job("job-run")]
        for path in paths:
            response = Setup(state).get(path)
            assert response.status_code == 200
            assert response.json()["items"][0]["warning"] == "none"

    # project_id か run_id が識別子の形でないジョブは指標の推移を取得しない
    for change in (
        {"run_id": None},
        {"run_id": "a/b"},
        {"project_id": "x/y"},
        {"run_id": LEAK},
    ):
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


def test_warning_curve_stage_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    指標の推移の取得で学習・評価の段階がエラーを返しても, 一覧は 200 で警告が none に
    なることを確認する関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [make_job("job-run")]
    original = StageClient.get

    async def get(self: StageClient, stage: str, path: str, *args: Any) -> Any:
        # history のエンドポイントだけエラーにする
        if path.endswith("/history"):
            raise StageError(stage, 500)
        return await original(self, stage, path, *args)

    monkeypatch.setattr(StageClient, "get", get)
    for path in ("/training/running", f"/problems/{PROBLEM}/training"):
        response = Setup(state).get(path)
        assert response.status_code == 200
        assert response.json()["items"][0]["warning"] == "none"


def test_warning_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    指標の推移の取得が遅くても, 制限時間で打ち切って none にし,
    取得し終えたジョブの警告は返し, 取得を取り消すことを確認する関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [
        make_job("job-fast", created_at="2026-11-01T10:02:00+09:00"),
        make_job("job-slow", created_at="2026-11-01T10:01:00+09:00"),
    ]
    original = StageClient.get
    cancelled: list[str] = []
    finished: list[str] = []

    async def get(self: StageClient, stage: str, path: str, *args: Any) -> Any:
        # job-slow の実験 (run_id が同じなので project_id で見分ける)
        if path.endswith("/history") and "slow" in path:
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                cancelled.append(path)
                raise
            finished.append(path)
        return await original(self, stage, path, *args)

    state["jobs"][1]["project_id"] = "proj-slow"
    monkeypatch.setattr(StageClient, "get", get)
    monkeypatch.setattr(mobile, "WARNING_TIMEOUT", 0.3)
    for path in ("/training/running", f"/problems/{PROBLEM}/training"):
        start = time.monotonic()
        response = Setup(state).get(path)
        assert time.monotonic() - start < 5
        assert response.status_code == 200
        items = {i["job"]: i["warning"] for i in response.json()["items"]}
        assert items == {"job-fast": "loss_not_finite", "job-slow": "none"}
    # 取り消され, 最後まで動いた取得はない
    assert len(cancelled) == 2
    assert finished == []


def test_judge_best_tie_uses_first_epoch() -> None:
    """
    最良の値が同じ値で並ぶとき, 最初のエポックを最良とすることを
    確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # エポック 1 と 2 が同じ最良の値. 最初のエポック 1 を最良にすると,
    # その後の検証は 10 回で loss_stalled になる (最後のエポック 2 を
    # 最良にすると 9 回で none になるので, 選び方の違いが結果に出る)
    valid: list[Optional[float]] = [0.5, 0.5]
    valid.extend([1.0] * (STALL_CHECKS - 1))
    history = make_history([0.5] * len(valid), valid)
    assert judge_warning(history) == "loss_stalled"
    # 後ろを 1 回減らすと 9 回になり none
    short = valid[:-1]
    assert judge_warning(make_history([0.5] * len(short), short)) == "none"


def test_judge_irregular_validation_epochs() -> None:
    """
    検証の間隔がばらばらな推移 (エポック 1, 2, 7, 12 で検証) で,
    検証の回数で数えることを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    epochs = [1, 2, 7, 12]
    values = [0.5, 1.0, 1.0, 1.0]
    rows = [
        {
            "epoch": epoch,
            "train/loss": 0.5,
            "valid/loss": values[epochs.index(epoch)]
            if epoch in epochs
            else None,
        }
        for epoch in range(1, 13)
    ]
    history = {"columns": COLUMNS, "rows": rows}
    # 最良の後の検証は 3 回だけ. 最良から 11 エポック後でも none
    assert judge_warning(history) == "none"
    # 最良の後の検証が 10 回になるまで足すと loss_stalled
    for epoch in range(13, 13 + 7):
        rows.append({"epoch": epoch, "train/loss": 0.5, "valid/loss": 1.0})
    assert judge_warning(history) == "loss_stalled"


def test_judge_huge_number() -> None:
    """
    float に直せない巨大な整数が来ても例外にならないことを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    history = make_history([1.0, 0.8], [1.2, 1.0])
    history["rows"][-1]["train/loss"] = 10**400
    assert judge_warning(history) == "loss_not_finite"
    history = make_history([1.0, 0.8, 0.7], [1.2, 1.0, 0.9])
    history["rows"][-1]["valid/loss"] = -(10**400)
    assert judge_warning(history) == "loss_not_finite"


def test_warning_no_targets() -> None:
    """
    対象のジョブがない (finishing と completed だけ) とき, 200 を返し,
    history を取得しないことを確認する関数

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
        make_job("job-fin", state="finishing"),
        make_job("job-done", state="completed"),
    ]
    for path in ("/training/running", f"/problems/{PROBLEM}/training"):
        setup = Setup(state)
        response = setup.get(path)
        assert response.status_code == 200
        assert {i["warning"] for i in response.json()["items"]} == {"none"}
        assert not [c for c in setup.calls if c[2].endswith("/history")]


class Clock:
    """テストで進められる時計"""

    def __init__(self) -> None:
        self.moment = datetime.fromisoformat("2026-11-01T10:00:00+09:00")

    def __call__(self) -> datetime:
        return self.moment

    def advance(self, seconds: float) -> None:
        self.moment += timedelta(seconds=seconds)


def history_calls(setup: Setup) -> int:
    """指標の推移を取得した回数を数える関数"""
    return len([c for c in setup.calls if c[2].endswith("/history")])


def test_warning_cache_ttl() -> None:
    """
    期限の内は指標の推移を取得し直さず, 期限が切れたら取得し直すことと,
    一覧のエンドポイントが違っても同じジョブの判定を共有することを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [make_job("job-run")]
    clock = Clock()
    setup = Setup(state, clock=clock)
    for path in ("/training/running", f"/problems/{PROBLEM}/training"):
        items = setup.get(path).json()["items"]
        assert items[0]["warning"] == "loss_not_finite"
    assert history_calls(setup) == 1
    clock.advance(WARNING_CACHE_SEC - 1)
    setup.get("/training/running")
    assert history_calls(setup) == 1
    clock.advance(1)
    items = setup.get("/training/running").json()["items"]
    assert items[0]["warning"] == "loss_not_finite"
    assert history_calls(setup) == 2


def test_warning_cache_state_change() -> None:
    """
    動いていたジョブが終わったら, 持っている判定を返さず none にすることと,
    ジョブの実験が変わったら取得し直すことを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [make_job("job-run")]
    clock = Clock()
    setup = Setup(state, clock=clock)
    setup.get("/training/running")
    state["jobs"] = [make_job("job-run", state="completed")]
    items = setup.get(f"/problems/{PROBLEM}/training").json()["items"]
    assert items[0]["warning"] == "none"
    assert history_calls(setup) == 1
    # 実験が変わったジョブは別のキー
    state["jobs"] = [make_job("job-run", project_id="proj-2")]
    items = setup.get(f"/problems/{PROBLEM}/training").json()["items"]
    assert items[0]["warning"] == "loss_not_finite"
    assert history_calls(setup) == 2


def test_warning_cache_skips_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    取得に失敗した結果は持たず, 次の取得でやり直すことを確認する関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [make_job("job-run")]
    original = StageClient.get
    fail = [True]

    async def get(self: StageClient, stage: str, path: str, *args: Any) -> Any:
        if fail[0] and path.endswith("/history"):
            raise StageError("train", 502)
        return await original(self, stage, path, *args)

    monkeypatch.setattr(StageClient, "get", get)
    setup = Setup(state, clock=Clock())
    assert setup.get("/training/running").json()["items"][0]["warning"] == (
        "none"
    )
    fail[0] = False
    assert setup.get("/training/running").json()["items"][0]["warning"] == (
        "loss_not_finite"
    )


def test_warning_cache_limit() -> None:
    """
    持つ判定の件数が MAX_WARNING_CACHE を超えないことと, 超えたら古いものから捨てられることを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    clock = Clock()
    setup = Setup(state, clock=clock)
    total = MAX_WARNING_CACHE + 5
    for index in range(total):
        state["jobs"] = [make_job(f"job-{index}")]
        setup.get("/training/running")
        clock.advance(0.001)
    assert history_calls(setup) == total
    # 古いものは捨てられ, 新しいものは残る
    state["jobs"] = [make_job(f"job-{total - 1}")]
    setup.get("/training/running")
    assert history_calls(setup) == total
    state["jobs"] = [make_job("job-0")]
    setup.get("/training/running")
    assert history_calls(setup) == total + 1


def test_warning_cache_concurrent(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    同じジョブの警告を求める要求が同時に来ても, 指標の推移の取得は 1 回で,
    全ての要求が同じ警告を受け取ることを確認する関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [make_job("job-run")]
    original = StageClient.get
    count = [0]

    async def get(self: StageClient, stage: str, path: str, *args: Any) -> Any:
        if path.endswith("/history"):
            count[0] += 1
            await asyncio.sleep(0.2)
        return await original(self, stage, path, *args)

    monkeypatch.setattr(StageClient, "get", get)
    api = create_mobile_api(
        "ML-Studio", "0", fake_stages(state), 5.0, clock=Clock()
    )

    async def run() -> list[str]:
        transport = httpx.ASGITransport(app=api)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            responses = await asyncio.gather(
                *[client.get("/training/running") for _ in range(5)]
            )
        return [r.json()["items"][0]["warning"] for r in responses]

    assert asyncio.run(run()) == ["loss_not_finite"] * 5
    assert count[0] == 1


def warning_of(response: httpx.Response) -> str:
    """一覧の先頭のジョブの警告を返す関数"""
    warning: str = response.json()["items"][0]["warning"]

    return warning


def test_warning_cache_owner_cancelled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    取得していた側が制限時間で取り消されたとき, 待っていた側が取得し直して
    警告を返し, 取り消された取得の結果は持たないことを確認する関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [make_job("job-run")]
    original = StageClient.get
    count = [0]

    async def get(self: StageClient, stage: str, path: str, *args: Any) -> Any:
        if path.endswith("/history"):
            count[0] += 1
            if count[0] == 1:
                await asyncio.sleep(30)
        return await original(self, stage, path, *args)

    monkeypatch.setattr(StageClient, "get", get)
    monkeypatch.setattr(mobile, "WARNING_TIMEOUT", 0.4)
    api = create_mobile_api(
        "ML-Studio", "0", fake_stages(state), 5.0, clock=Clock()
    )

    async def run() -> list[str]:
        transport = httpx.ASGITransport(app=api)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            first = asyncio.ensure_future(client.get("/training/running"))
            await asyncio.sleep(0.1)
            second = asyncio.ensure_future(client.get("/training/running"))
            results = [
                warning_of(r) for r in await asyncio.gather(first, second)
            ]
            # 取り消された取得は持たず, 取得し直した結果は持つ
            results.append(warning_of(await client.get("/training/running")))
        return results

    assert asyncio.run(run()) == ["none", "loss_not_finite", "loss_not_finite"]
    assert count[0] == 2


def test_warning_cache_owner_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    取得していた側が StageError になったとき, 待っていた側も none になり,
    取得は 1 回で, 次の取得でやり直すことを確認する関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [make_job("job-run")]
    original = StageClient.get
    count = [0]

    async def get(self: StageClient, stage: str, path: str, *args: Any) -> Any:
        if path.endswith("/history"):
            count[0] += 1
            if count[0] == 1:
                await asyncio.sleep(0.2)
                raise StageError("train", 502)
        return await original(self, stage, path, *args)

    monkeypatch.setattr(StageClient, "get", get)
    api = create_mobile_api(
        "ML-Studio", "0", fake_stages(state), 5.0, clock=Clock()
    )

    async def run() -> list[str]:
        transport = httpx.ASGITransport(app=api)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            first = asyncio.ensure_future(client.get("/training/running"))
            await asyncio.sleep(0.05)
            second = asyncio.ensure_future(client.get("/training/running"))
            results = [
                warning_of(r) for r in await asyncio.gather(first, second)
            ]
            assert count[0] == 1
            results.append(warning_of(await client.get("/training/running")))
        return results

    assert asyncio.run(run()) == ["none", "none", "loss_not_finite"]
    assert count[0] == 2


def test_warning_cache_timeout_not_cached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    制限時間で取り消した取得の結果をキャッシュせず, 取得中の印も残さず,
    次の取得で取得し直すことを確認する関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [make_job("job-run")]
    original = StageClient.get
    count = [0]

    async def get(self: StageClient, stage: str, path: str, *args: Any) -> Any:
        if path.endswith("/history"):
            count[0] += 1
            if count[0] == 1:
                await asyncio.sleep(30)
        return await original(self, stage, path, *args)

    monkeypatch.setattr(StageClient, "get", get)
    monkeypatch.setattr(mobile, "WARNING_TIMEOUT", 0.2)
    setup = Setup(state, clock=Clock())
    assert warning_of(setup.get("/training/running")) == "none"
    assert warning_of(setup.get("/training/running")) == "loss_not_finite"
    assert count[0] == 2


def test_warning_cache_clock_backward() -> None:
    """
    時計が戻ったとき, 期限切れとして取得し直すことを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["history"] = make_history([1.0, None], [1.2, None])
    state["jobs"] = [make_job("job-run")]
    clock = Clock()
    setup = Setup(state, clock=clock)
    setup.get("/training/running")
    clock.advance(-5)
    setup.get("/training/running")
    assert history_calls(setup) == 2
