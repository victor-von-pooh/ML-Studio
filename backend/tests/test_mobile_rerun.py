import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_mobile import MOBILE_TOKEN, TOKEN, build_app
from test_mobile_read import LEAK, Setup, fake_stages, make_job, make_state

from ml_studio import mobile
from ml_studio.mobile import create_mobile_api

MISSING = "ジョブが見つかりません。一覧を読み直してください。"
LIVE = (
    "このジョブはまだ終わっていないか、学習の環境を準備しています。"
    "終わってから、もう一度試してください。"
)
BUSY = (
    "このジョブのやり直しを処理中です。しばらく待ってから、"
    "一覧を読み直してください。"
)
REFUSED = (
    "このジョブの設定では学習を開始できません。Mac の ML-Studio の画面で"
    "確認してください。"
)
COLAB = (
    "Google Colab で学習したジョブは、スマホからやり直せません。ファイルを"
    " Google に送るので、Mac の ML-Studio の画面でやり直してください。"
)
SILENT = (
    "学習・評価の段階が応答しません。一覧を読み直し、学習が始まって"
    "いなければもう一度試してください。"
)


def test_rerun_starts_job() -> None:
    """
    やり直しが学習・評価の段階の rerun を 1 回だけ呼び, 新しいジョブの項目を
    warning を null にして 201 で返すことを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [make_job("job-a", state="completed")]
    setup = Setup(state)
    response = setup.client.post("/jobs/job-a/rerun")
    assert response.status_code == 201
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
        "warning",
        "part",
        "early_stop",
    }
    assert body["job"] == "job-a-again" and body["state"] == "running"
    assert body["warning"] is None
    assert LEAK not in response.text
    # 学習した場所を見てから, rerun を 1 回だけ呼ぶ
    assert setup.calls == [
        ("train", "GET", "/jobs/job-a"),
        ("train", "POST", "/jobs/job-a/rerun"),
    ]
    assert state["reruns"] == ["job-a"]
    # 本文は送らない (前のジョブの設定だけを使うため)
    assert state["rerun_bodies"] == [b""]


def test_rerun_refuses_colab() -> None:
    """
    Google Colab で学習したジョブのやり直しは, 学習を始めずに断ることと,
    この PC で学習したジョブはやり直せることを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [
        make_job("job-a", state="completed", place="colab", gpu="T4"),
        make_job("job-b", state="completed", place="local", gpu=None),
    ]
    setup = Setup(state)
    response = setup.client.post("/jobs/job-a/rerun")
    assert response.status_code == 400
    assert response.json() == {"detail": COLAB}
    assert "reruns" not in state

    # 断った後も, 処理中の印が残らない
    assert setup.client.post("/jobs/job-a/rerun").status_code == 400
    assert setup.client.post("/jobs/job-b/rerun").status_code == 201
    assert state["reruns"] == ["job-b"]


@pytest.mark.parametrize(
    ("status", "code", "detail"),
    [
        (404, 404, MISSING),
        (409, 409, LIVE),
        (400, 400, REFUSED),
        (422, 502, SILENT),
        (500, 502, SILENT),
    ],
)
def test_rerun_stage_errors(status: int, code: int, detail: str) -> None:
    """
    学習・評価の段階のエラーを ML-Studio が決めた文に替え, 段階の文を
    載せないことを確認する関数

    Parameters
    ----------
    status: int
        段階が返すステータスコード
    code: int
        スマホに返すステータスコード
    detail: str
        スマホに返す文

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [make_job("job-a", state="completed")]
    state["rerun_status"] = status
    setup = Setup(state)
    response = setup.client.post("/jobs/job-a/rerun")
    assert response.status_code == code
    assert response.json() == {"detail": detail}
    assert LEAK not in response.text


LIMIT = (
    "同時に動かせる学習は 2 本までです。動いている学習が終わるのを待つか、"
    "学習を止めてから始めてください。"
)


def test_rerun_limit_detail() -> None:
    """
    段階の 409 が同時に動かせる学習の上限の文なら, その文をそのまま返し,
    それ以外の文 (形が合わない, 長い, 複数行) は載せないことを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [make_job("job-a", state="completed")]
    state["rerun_status"] = 409
    state["rerun_detail"] = LIMIT
    response = Setup(state).client.post("/jobs/job-a/rerun")
    assert response.status_code == 409
    assert response.json() == {"detail": LIMIT}

    # 頭が合わない文と, 頭が合っても長いか複数行の文は, 今までの文にする
    for detail in (
        f"{LEAK}同時に動かせる学習は 2 本までです。",
        "同時に動かせる学習は 2 本までです。" + LEAK * 100,
        f"同時に動かせる学習は 2 本までです。\n{LEAK}",
        "同時に動かせる学習は 多 本までです。",
    ):
        state["rerun_detail"] = detail
        response = Setup(state).client.post("/jobs/job-a/rerun")
        assert response.status_code == 409
        assert response.json() == {"detail": LIVE}
        assert LEAK not in response.text


def test_rerun_stage_failures() -> None:
    """
    段階が落ちたとき, 時間を超えたとき, 形の違う応答のときに, 開始している
    場合があることを伝える 502 になることを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["fail"] = ["train"]
    response = Setup(state).client.post("/jobs/job-a/rerun")
    assert response.status_code == 502
    assert response.json() == {"detail": SILENT}
    # 学習した場所が分からないので, 学習を始めない
    assert "reruns" not in state

    state = make_state()
    state["jobs"] = [make_job("job-a", state="completed")]
    state["rerun_result"] = ["not", "a", "job"]
    response = Setup(state).client.post("/jobs/job-a/rerun")
    assert response.status_code == 502
    assert response.json() == {"detail": SILENT}


def test_rerun_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    やり直しの上限は他の呼び出しと別の秒数で, 超えると 502 になることを
    確認する関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        上限の差し替え

    Returns
    ----------
    None
    """
    assert mobile.RERUN_TIMEOUT == 120.0
    monkeypatch.setattr(mobile, "RERUN_TIMEOUT", 0.2)
    state = make_state()
    state["jobs"] = [make_job("job-a", state="completed")]
    state["slow"] = ["train"]
    # 他の呼び出しの上限 (10 秒) より短い上限で切れる
    setup = Setup(state, timeout=10.0)
    response = setup.client.post("/jobs/job-a/rerun")
    assert response.status_code == 502
    assert response.json() == {"detail": SILENT}

    # 時間切れの後は処理中の記録が消え, もう一度やり直せる
    state["slow"] = []
    assert setup.client.post("/jobs/job-a/rerun").status_code == 201


def test_rerun_missing_and_bad_identifier() -> None:
    """
    形の合わない識別子は段階を呼ばずに 404 になることを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    setup = Setup(make_state())
    response = setup.client.post("/jobs/nothing/rerun")
    assert response.status_code == 404
    assert response.json() == {"detail": MISSING}
    before = len(setup.calls)
    for job in ("a.b", "a%2Fb", "..", "a b"):
        assert setup.client.post(f"/jobs/{job}/rerun").status_code == 404
    assert len(setup.calls) == before


def test_rerun_in_progress() -> None:
    """
    同じジョブのやり直しを処理中は段階を呼ばずに 409 になり, 応答を返した
    後 (失敗も含む) は記録が消えることを確認する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    state = make_state()
    state["jobs"] = [
        make_job("job-a", state="completed"),
        make_job("job-b", state="failed"),
    ]
    api = create_mobile_api("ML-Studio", "0", fake_stages(state), 5.0)

    async def scenario() -> list[httpx.Response]:
        entered = asyncio.Event()
        release = asyncio.Event()

        async def hold() -> None:
            entered.set()
            await release.wait()

        state["on_rerun"] = hold
        transport = httpx.ASGITransport(app=api)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://mobile"
        ) as client:
            first = asyncio.create_task(client.post("/jobs/job-a/rerun"))
            await entered.wait()
            del state["on_rerun"]
            second = await client.post("/jobs/job-a/rerun")
            # 別のジョブは処理中でも受け付ける
            other = await client.post("/jobs/job-b/rerun")
            release.set()
            done = await first
            third = await client.post("/jobs/job-a/rerun")
            state["rerun_status"] = 500
            failed = await client.post("/jobs/job-a/rerun")
            del state["rerun_status"]
            after = await client.post("/jobs/job-a/rerun")

        return [done, second, other, third, failed, after]

    done, second, other, third, failed, after = asyncio.run(scenario())
    assert second.status_code == 409
    assert second.json() == {"detail": BUSY}
    assert other.status_code == 201
    assert done.status_code == 201
    assert third.status_code == 201
    assert failed.status_code == 502
    assert after.status_code == 201
    # 処理中に断った回は段階を呼ばない
    assert state["reruns"] == ["job-a", "job-b", "job-a", "job-a", "job-a"]


def test_shell_rerun(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    ML-Studio の FastAPI アプリで, やり直しはスマホ用のトークンだけで届き,
    違う Origin は 403, 本物の学習・評価の段階に無いジョブは 404 になる
    ことを確認する関数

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
    path = "/api/mobile/v1/jobs/none/rerun"
    assert client.post(path).status_code == 401
    assert (
        client.post(path, headers={"x-studio-token": TOKEN}).status_code == 401
    )
    mobile_token: dict[str, Any] = {"x-studio-token": MOBILE_TOKEN}
    response = client.post(path, headers=mobile_token)
    assert response.status_code == 404
    assert response.json() == {"detail": MISSING}
    response = client.post(
        path, headers={**mobile_token, "origin": "http://evil.example"}
    )
    assert response.status_code == 403
