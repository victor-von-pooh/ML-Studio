from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_mobile import MOBILE_TOKEN, TOKEN, build_app
from test_mobile_read import LEAK, Setup, make_job, make_state

ENDED = "このジョブはもう終わっています。一覧を読み直してください。"
MISSING = "ジョブが見つかりません。一覧を読み直してください。"


def stops(setup: Setup) -> list[tuple[str, str, str]]:
    """
    段階の API への中断の呼び出しだけを取り出す関数

    Parameters
    ----------
    setup: Setup
        スマホ用の API と段階の呼ばれた記録

    Returns
    ----------
    calls: list[tuple[str, str, str]]
        POST の記録
    """
    calls = [call for call in setup.calls if call[1] == "POST"]

    return calls


def test_stop_running_job() -> None:
    """
    動いているジョブの普通の中断を頼み, ジョブの項目だけが返り, 強制を
    送らないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [make_job("job-a")]
    setup = Setup(state)
    response = setup.client.post("/jobs/job-a/stop")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "job",
        "state",
        "state_name",
        "started_at",
        "finished_at",
        "epoch",
        "elapsed_sec",
        "remaining_sec",
        "may_stop_early",
        "remaining_after",
        "part",
        "early_stop",
    }
    assert body["job"] == "job-a" and body["state"] == "running"
    assert body["epoch"] == {"current": 3, "total": 10}
    assert LEAK not in response.text
    assert stops(setup) == [("train", "POST", "/jobs/job-a/stop")]
    assert state["stops"] == [("job-a", {"force": False, "now": False})]


@pytest.mark.parametrize("name", ["unknown"])
def test_stop_other_live_states(name: str) -> None:
    """
    状態が分からないジョブにも中断を頼めることを確かめる関数

    Parameters
    ----------
    name: str
        ジョブの状態

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [make_job("job-a", state=name)]
    setup = Setup(state)
    assert setup.client.post("/jobs/job-a/stop").status_code == 200
    assert len(stops(setup)) == 1


@pytest.mark.parametrize("name", ["completed", "stopped", "failed"])
def test_stop_ended_job_conflicts(name: str) -> None:
    """
    動いていないジョブは 409 で, 中断を段階に頼まないことを確かめる関数

    Parameters
    ----------
    name: str
        ジョブの状態

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [make_job("job-a", state=name)]
    setup = Setup(state)
    response = setup.client.post("/jobs/job-a/stop")
    assert response.status_code == 409
    assert response.json() == {"detail": ENDED, "reason": "ended"}
    assert stops(setup) == []


def test_stop_race_and_stage_conflict() -> None:
    """
    確かめた後に終わったジョブは 409, 段階が 409 を返したときは ML-Studio が決めた
    文の 409 で, 段階の文が混ざらないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 確かめた後に終わって, 段階の返したジョブが完了だった場合
    state = make_state()
    state["jobs"] = [make_job("job-a")]
    state["stop_result"] = make_job("job-a", state="completed")
    setup = Setup(state)
    response = setup.client.post("/jobs/job-a/stop")
    assert response.status_code == 409
    assert response.json() == {"detail": ENDED, "reason": "ended"}

    # 段階が 409 (プロセスに割り込めない)
    state = make_state()
    state["jobs"] = [make_job("job-a")]
    state["stop_status"] = 409
    setup = Setup(state)
    response = setup.client.post("/jobs/job-a/stop")
    assert response.status_code == 409
    assert LEAK not in response.text
    assert "止めてください" in response.json()["detail"]
    assert response.json()["reason"] == "refused"

    # 確かめた後に終わり, 段階が 409 を返した場合は, 読み直して終わったと返す
    state = make_state()
    state["jobs"] = [make_job("job-a")]
    state["jobs_after_stop"] = [make_job("job-a", state="completed")]
    state["stop_status"] = 409
    setup = Setup(state)
    response = setup.client.post("/jobs/job-a/stop")
    assert response.status_code == 409
    assert response.json() == {"detail": ENDED, "reason": "ended"}


def test_stop_missing_and_bad_identifier() -> None:
    """
    無いジョブと形の合わない識別子が 404 で, 形が合わなければ段階を呼ばない
    ことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(make_state())
    response = setup.client.post("/jobs/nothing/stop")
    assert response.status_code == 404
    assert response.json() == {"detail": MISSING}
    assert stops(setup) == []
    before = len(setup.calls)
    for job in ("a.b", "a%2Fb", "..", "a b"):
        response = setup.client.post(f"/jobs/{job}/stop")
        assert response.status_code == 404
    assert len(setup.calls) == before


def test_stop_stage_failure() -> None:
    """
    学習・評価の段階が落ちていれば 502 になり, 段階の文が混ざらない
    ことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [make_job("job-a")]
    state["fail"] = ["train"]
    setup = Setup(state)
    response = setup.client.post("/jobs/job-a/stop")
    assert response.status_code == 502
    assert LEAK not in response.text


def test_shell_stop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    ML-Studio の FastAPI アプリで, 中断はスマホ用のトークンだけで届き, Origin が無くても通り,
    違う Origin は 403, 本物の学習・評価の段階で無いジョブは 404 に
    なることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え

    Returns
    ----------
    None
    """
    client = TestClient(build_app(tmp_path, monkeypatch))
    path = "/api/mobile/v1/jobs/none/stop"
    assert client.post(path).status_code == 401
    assert (
        client.post(path, headers={"x-studio-token": TOKEN}).status_code == 401
    )
    mobile = {"x-studio-token": MOBILE_TOKEN}
    response = client.post(path, headers=mobile)
    assert response.status_code == 404
    assert response.json() == {"detail": MISSING}
    response = client.post(
        path, headers={**mobile, "origin": "http://evil.example"}
    )
    assert response.status_code == 403


def test_stop_finishing_conflicts() -> None:
    """
    後の処理中のジョブは 409 で, 中断を段階に頼まないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [make_job("job-a", state="finishing")]
    setup = Setup(state)
    response = setup.client.post("/jobs/job-a/stop")
    assert response.status_code == 409
    assert "後の処理中" in response.json()["detail"]
    assert response.json()["reason"] == "finishing"
    assert stops(setup) == []


def test_stop_result_states() -> None:
    """
    頼んだ後に段階が stopped を返せば 200, failed を返せば 409 になる
    ことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [make_job("job-a")]
    state["stop_result"] = make_job("job-a", state="stopped")
    setup = Setup(state)
    response = setup.client.post("/jobs/job-a/stop")
    assert response.status_code == 200
    assert response.json()["state"] == "stopped"
    state["stop_result"] = make_job("job-a", state="failed")
    response = setup.client.post("/jobs/job-a/stop")
    assert response.status_code == 409
    assert response.json() == {"detail": ENDED, "reason": "ended"}


def test_stop_body_fixed() -> None:
    """
    force を付けた体を送っても段階に届く体が毎回同じであることを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [make_job("job-a")]
    setup = Setup(state)
    fixed = ("job-a", {"force": False, "now": False})
    assert (
        setup.client.post(
            "/jobs/job-a/stop", json={"force": True, "now": True}
        ).status_code
        == 200
    )
    assert setup.client.post("/jobs/job-a/stop").status_code == 200
    assert setup.client.post("/jobs/job-a/stop").status_code == 200
    assert state["stops"] == [fixed, fixed, fixed]
