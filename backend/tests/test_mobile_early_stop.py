from typing import Any

import pytest
from test_mobile_read import LEAK, PROBLEM, Setup, make_job, make_state

from ml_studio.mobile import MAX_MONITOR_CHARS, pick_early_stop


def finished_job(**run: Any) -> dict[str, Any]:
    """
    25 エポックで終わった学習のジョブを作る関数

    Parameters
    ----------
    **run: Any
        実験 (run) に足す項目

    Returns
    ----------
    job: dict[str, Any]
        学習・評価の段階の JobInfo に似たもの
    """
    job = make_job(
        "job-early",
        state="completed",
        progress=None,
        finished_at="2026-11-01T11:00:00+09:00",
    )
    job["run"].update({"epochs": 25, "planned_epochs": 50, **run})

    return job


def test_training_early_stop() -> None:
    """
    早期終了で止まった学習の項目が, 止めたエポックと見ていた指標を返し,
    状態は完了のままであることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [
        finished_job(
            early_stopped_epoch=25,
            best={
                "monitor": "valid/loss",
                "mode": "min",
                "epoch": 15,
                "value": 0.31,
            },
        ),
        make_job("job-run"),
    ]
    response = Setup(state).get(f"/problems/{PROBLEM}/training")
    assert response.status_code == 200
    items = response.json()["items"]
    assert items[0]["state"] == "completed"
    assert items[0]["epoch"] == {"current": 25, "total": 50}
    assert items[0]["early_stop"] == {
        "epoch": 25,
        "best_epoch": 15,
        "monitor": "valid/loss",
        "mode": "min",
    }
    # 早期終了していない学習は null
    assert items[1]["early_stop"] is None
    assert LEAK not in response.text


@pytest.mark.parametrize(
    ("run", "expected"),
    [
        # 早期終了していない実験と, 形の違う値
        ({"early_stopped_epoch": None}, None),
        ({"early_stopped_epoch": 0}, None),
        ({"early_stopped_epoch": -3}, None),
        ({"early_stopped_epoch": 25.0}, None),
        ({"early_stopped_epoch": True}, None),
        ({"early_stopped_epoch": "25"}, None),
        ({}, None),
        # best が辞書でない実験
        (
            {"early_stopped_epoch": 7, "best": "valid/loss"},
            {"epoch": 7, "best_epoch": None, "monitor": None, "mode": None},
        ),
        # 最良の値が無い実験と, 想定にない向き
        (
            {"early_stopped_epoch": 7, "best": None},
            {"epoch": 7, "best_epoch": None, "monitor": None, "mode": None},
        ),
        (
            {
                "early_stopped_epoch": 7,
                "best": {"monitor": "", "mode": "up", "epoch": 0},
            },
            {"epoch": 7, "best_epoch": None, "monitor": None, "mode": None},
        ),
        (
            {
                "early_stopped_epoch": 9,
                "best": {"monitor": "valid/acc", "mode": "max", "epoch": 4},
            },
            {
                "epoch": 9,
                "best_epoch": 4,
                "monitor": "valid/acc",
                "mode": "max",
            },
        ),
    ],
)
def test_pick_early_stop(run: dict[str, Any], expected: Any) -> None:
    """
    実験の値から早期終了の項目を組み立てる決まりを確かめる関数

    Parameters
    ----------
    run: dict[str, Any]
        実験の値
    expected: Any
        期待する項目

    Returns
    ----------
    None
    """
    assert pick_early_stop(run) == expected


def test_pick_early_stop_long_monitor() -> None:
    """
    長い指標の名前を上限で切ることと, 実験が無いときを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    stop = pick_early_stop(
        {
            "early_stopped_epoch": 3,
            "best": {"monitor": "m" * 300, "mode": "min", "epoch": 1},
        }
    )
    assert stop is not None
    assert stop["monitor"] == "m" * (MAX_MONITOR_CHARS - 1) + "…"
    assert pick_early_stop(None) is None
    assert pick_early_stop("run") is None


# 早期終了の実験の値 (止めたエポックと最良の値)
EARLY = {
    "early_stopped_epoch": 25,
    "best": {
        "monitor": "valid/loss",
        "mode": "min",
        "epoch": 15,
        "value": 0.3,
    },
}


def test_running_training_without_early_stop() -> None:
    """
    動いている学習の一覧の項目には, 実験に早期終了の値があっても
    early_stop を付けないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    job = make_job("job-run")
    job["run"].update(EARLY)
    state["jobs"] = [job]
    items = Setup(state).get("/training/running").json()["items"]
    assert [item["job"] for item in items] == ["job-run"]
    assert "early_stop" not in items[0]


def test_stop_response_early_stop() -> None:
    """
    中断を頼んだ後の応答に, 値の入った early_stop が付くことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [make_job("job-a")]
    stopped = make_job("job-a", state="stopped", progress=None)
    stopped["run"].update(EARLY)
    state["stop_result"] = stopped
    response = Setup(state).client.post("/jobs/job-a/stop")
    assert response.status_code == 200
    assert response.json()["early_stop"] == {
        "epoch": 25,
        "best_epoch": 15,
        "monitor": "valid/loss",
        "mode": "min",
    }
