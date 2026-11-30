import io
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_mobile import (
    INFO,
    MOBILE_TOKEN,
    TOKEN,
    Clock,
    build_app,
)

from ml_studio.cli import watch_enter
from ml_studio.mobile import (
    CODE_SECONDS,
    PAIR_PATH,
    FailureLimiter,
    PairingCodes,
    connect_uri,
)

# 接続元のアドレス
SOURCE = ("100.64.0.2", 50000)


def make_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: Clock
) -> tuple[TestClient, PairingCodes, str]:
    """
    時刻をテストで進める殻と, 起動ごとに作る接続コードを用意する関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え
    clock: Clock
        テストで進める時刻

    Returns
    ----------
    setup: tuple[TestClient, PairingCodes, str]
        トークンを付けない呼び出し, 接続コードの物, 作った接続コード
    """
    app = build_app(tmp_path, monkeypatch)
    pairing: PairingCodes = app.state.pairing

    # 経路が持つ物の時刻と失敗の数え方の差し替え
    pairing.clock = clock
    pairing.limiter = FailureLimiter(clock)
    app.state.limiter = pairing.limiter
    code = pairing.issue()

    return TestClient(app, client=SOURCE), pairing, code


def pair(client: TestClient, code: object) -> Any:
    """
    接続コードの交換を呼ぶ関数

    Parameters
    ----------
    client: TestClient
        トークンを付けない呼び出し
    code: object
        体の code の値

    Returns
    ----------
    response: Any
        応答
    """
    response = client.post(PAIR_PATH, json={"code": code})

    return response


def test_pair_exchange(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    接続コードをトークン無しでスマホ用のトークンと交換でき, 交換した
    トークンで読めることを確かめる関数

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
    client, _, code = make_client(tmp_path, monkeypatch, Clock())
    response = pair(client, code)
    assert response.status_code == 200
    assert response.json() == {"token": MOBILE_TOKEN}

    # 交換したトークンで読める
    read = client.get(INFO, headers={"x-studio-token": response.json()["token"]})
    assert read.status_code == 200


def test_pair_used_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    同じ接続コードの 2 度目の交換が 401 になることを確かめる関数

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
    client, _, code = make_client(tmp_path, monkeypatch, Clock())
    assert pair(client, code).status_code == 200
    again = pair(client, code)
    assert again.status_code == 401
    assert MOBILE_TOKEN not in again.text


def test_pair_expired(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    期限が切れた接続コードが 401 になり, 出し直したコードは使えることを
    確かめる関数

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
    clock = Clock()
    client, pairing, code = make_client(tmp_path, monkeypatch, clock)

    # 期限の 1 秒前は通り, 期限の時刻で切れる (別のコードで確かめる)
    clock.now = CODE_SECONDS - 1
    fresh = pairing.issue()
    clock.now += CODE_SECONDS - 1
    assert pair(client, fresh).status_code == 200
    second = pairing.issue()
    clock.now += CODE_SECONDS
    assert pair(client, second).status_code == 401

    # 切れたコードは消え, 出し直したコードで交換できる
    assert pair(client, second).status_code == 401
    assert pair(client, code).status_code == 401
    assert pair(client, pairing.issue()).status_code == 200


def test_pair_reissue_invalidates_old(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    出し直すと前の接続コードが使えなくなることを確かめる関数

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
    client, pairing, old = make_client(tmp_path, monkeypatch, Clock())
    new = pairing.issue()
    assert new != old
    assert pair(client, old).status_code == 401
    assert pair(client, new).status_code == 200


def test_pair_wrong_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    誤ったコード, 空のコード, 形の違う体が 401 になり, 本物のコードを
    消さないことを確かめる関数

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
    client, _, code = make_client(tmp_path, monkeypatch, Clock())
    assert pair(client, code + "x").status_code == 401
    assert pair(client, code[:-1]).status_code == 401
    assert pair(client, "").status_code == 401
    assert pair(client, 123).status_code == 401
    assert client.post(PAIR_PATH, content=b"not json").status_code == 401
    assert client.post(PAIR_PATH, json=["code"]).status_code == 401

    # 本物のコードは誤りの後も交換できる
    assert pair(client, code).status_code == 200


def test_pair_rate_limited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    交換の失敗がトークンの失敗と同じ回数の制限に数えられることを確かめる
    関数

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
    clock = Clock()
    client, _, code = make_client(tmp_path, monkeypatch, clock)
    app = cast(FastAPI, client.app)
    other = TestClient(app, client=("100.64.0.3", 50000))

    # 10 回までの 401, 11 回目の 429, 止めている間は合うコードも 429
    for _ in range(10):
        assert pair(client, "wrong").status_code == 401
    assert pair(client, "wrong").status_code == 429
    assert pair(client, code).status_code == 429

    # トークンの経路も同じ送り元は止まり, 他の送り元は止まらない
    good = {"x-studio-token": MOBILE_TOKEN}
    assert client.get(INFO, headers=good).status_code == 429
    assert pair(other, code).status_code == 200

    # トークンの失敗も交換の失敗と同じ回数に数える
    clock.now = 100.0
    for _ in range(5):
        assert (
            client.get(INFO, headers={"x-studio-token": "x"}).status_code
            == 401
        )
    for _ in range(5):
        assert pair(client, "wrong").status_code == 401
    assert pair(client, "wrong").status_code == 429

    # 60 秒の後は交換できる
    clock.now = 160.0
    assert pair(client, app.state.pairing.issue()).status_code == 200


def test_pair_only_open_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    トークン無しで呼べるスマホ用の経路が POST /pair だけであることを
    確かめる関数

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
    client, _, code = make_client(tmp_path, monkeypatch, Clock())
    assert pair(client, code).status_code == 200

    # 他のメソッドの /pair と他の経路は 401 (トークン無し)
    base = "/api/mobile/v1"
    assert client.get(PAIR_PATH).status_code == 401
    assert client.put(PAIR_PATH, json={"code": code}).status_code == 401
    for path in ("/info", "/problems", "/jobs", "/events", "/bundles"):
        assert client.get(base + path).status_code == 401
    assert client.post(base + "/pair/", json={"code": code}).status_code == 401
    assert client.post(base + "/jobs/a/stop").status_code == 401

    # 殻の画面のトークンでは通らず, 殻の他の /api も開かない
    shell = {"x-studio-token": TOKEN}
    assert client.get(INFO, headers=shell).status_code == 401
    assert client.get("/api/problem/problems").status_code == 401


def test_pair_absent_without_mobile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    --mobile 無しの殻に /pair が無いことを確かめる関数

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
    app = build_app(tmp_path, monkeypatch, mobile_token=None)
    client = TestClient(app)
    response = client.post(PAIR_PATH, json={"code": "x"})
    assert response.status_code == 401
    ok = client.post(
        PAIR_PATH, json={"code": "x"}, headers={"x-studio-token": TOKEN}
    )
    assert ok.status_code == 404


def test_pair_code_in_qr() -> None:
    """
    QR コードの中身が v=2 の接続コードだけで, 長く効くトークンを含まない
    ことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    limiter = FailureLimiter()
    code = PairingCodes(MOBILE_TOKEN, limiter).issue()
    uri = connect_uri("mac.tail1.ts.net", 8760, code)
    query = parse_qs(urlsplit(uri).query, strict_parsing=True)
    assert query == {
        "v": ["2"], "url": ["http://mac.tail1.ts.net:8760"], "code": [code]
    }
    assert MOBILE_TOKEN not in uri
    assert "token" not in query
    assert len(code) >= 16


def test_watch_enter() -> None:
    """
    端末の Enter ごとに接続コードを出し直すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    shown: list[int] = []
    watch_enter(io.StringIO("\n\n"), lambda: shown.append(1))
    assert shown == [1, 1]
