import io
import json
import os
from collections.abc import Iterator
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

from ml_studio.cli import can_read_enter, watch_enter
from ml_studio.mobile import (
    CODE_SECONDS,
    MAX_PAIR_BYTES,
    PAIR_PATH,
    DeviceRegistry,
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
    時刻をテストで進める ML-Studio と, 起動ごとに作る接続コードを用意する関数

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
        トークンを付けない呼び出し, 接続コードを持つオブジェクト, 作った接続コード
    """
    app = build_app(tmp_path, monkeypatch)
    pairing: PairingCodes = app.state.pairing

    # エンドポイントが使う時刻と失敗の数え方の差し替え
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
    assert set(response.json()) == {"token"}
    assert response.json()["token"] != MOBILE_TOKEN

    # 交換したトークンで読める
    header = {"x-studio-token": response.json()["token"]}
    read = client.get(INFO, headers=header)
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
    issued = pair(client, code)
    assert issued.status_code == 200
    again = pair(client, code)
    assert again.status_code == 401
    assert issued.json()["token"] not in again.text


def test_pair_expired(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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

    # 期限の 1 秒前は通り, 期限の時刻で切れる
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

    # 本物のコードはエラーの後も交換できる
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

    # トークンのエンドポイントも同じ送り元は止まり, 他の送り元は止まらない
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
    トークン無しで呼べるスマホ用のエンドポイントが POST /pair だけであることを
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

    # 他のメソッドの /pair と他のエンドポイントは 401 (トークン無し)
    base = "/api/mobile/v1"
    assert client.get(PAIR_PATH).status_code == 401
    assert client.put(PAIR_PATH, json={"code": code}).status_code == 401
    for path in ("/info", "/problems", "/jobs", "/events", "/bundles"):
        assert client.get(base + path).status_code == 401
    assert client.post(base + "/pair/", json={"code": code}).status_code == 401
    assert client.post(base + "/jobs/a/stop").status_code == 401

    # ML-Studio の画面のトークンでは通らず, ML-Studio の他の /api も開かない
    shell = {"x-studio-token": TOKEN}
    assert client.get(INFO, headers=shell).status_code == 401
    assert client.get("/api/problem/problems").status_code == 401


def test_pair_absent_without_mobile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    --mobile 無しの ML-Studio に /pair が無いことを確かめる関数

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
    code = PairingCodes(DeviceRegistry(), limiter).issue()
    uri = connect_uri("mac.tail1.ts.net", 8760, code)
    query = parse_qs(urlsplit(uri).query, strict_parsing=True)
    assert query == {
        "v": ["2"],
        "url": ["http://mac.tail1.ts.net:8760"],
        "code": [code],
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


def test_pair_bad_bodies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    体の上限超えと壊れた体が 413 か 401 になり, 失敗に数えられ,
    本物のコードを消さないことを確かめる関数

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
    big = b'{"code": "' + b"a" * MAX_PAIR_BYTES + b'"}'
    assert client.post(PAIR_PATH, content=big).status_code == 413

    # Content-Length の無い (分割で送る) 体も読んだ量で 413
    def chunks() -> Iterator[bytes]:
        yield b'{"code": "'
        yield b"a" * MAX_PAIR_BYTES
        yield b'"}'

    assert client.post(PAIR_PATH, content=chunks()).status_code == 413

    # 深すぎる入れ子, 符号化できない文字, 壊れた UTF-8, 空の体
    def too_deep(data: object) -> object:
        raise RecursionError

    with monkeypatch.context() as patch:
        patch.setattr(json, "loads", too_deep)
        assert client.post(PAIR_PATH, content=b"[[]]").status_code == 401
    nested = b"[" * 500 + b"]" * 500
    assert client.post(PAIR_PATH, content=nested).status_code == 401
    lone = b'{"code": "\\ud800"}'
    assert client.post(PAIR_PATH, content=lone).status_code == 401
    assert client.post(PAIR_PATH, content=b"\xff\xfe").status_code == 401
    assert client.post(PAIR_PATH, content=b"").status_code == 401

    # 413 と壊れた体も失敗に数える (上の 7 回に 3 回足して 10 回, 次が 429)
    for _ in range(3):
        assert pair(client, "wrong").status_code == 401
    assert pair(client, "wrong").status_code == 429
    assert pair(client, code).status_code == 429


def test_pair_too_big_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    体が大きすぎる要求だけを続けても 429 になることを確かめる関数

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
    client, _, _ = make_client(tmp_path, monkeypatch, Clock())
    big = b"x" * (MAX_PAIR_BYTES + 1)
    codes = [
        client.post(PAIR_PATH, content=big).status_code for _ in range(11)
    ]
    assert codes == [413] * 10 + [429]


class Stream(io.StringIO):
    """端末かどうかを決められる入力"""

    def __init__(self, tty: bool):
        super().__init__("")
        self.tty = tty

    def isatty(self) -> bool:
        """
        端末かどうかを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        tty: bool
            決めた値
        """
        return self.tty

    def fileno(self) -> int:
        """
        ファイル記述子の代わりの値を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        fd: int
            3
        """
        return 3


def test_can_read_enter(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Enter を読むのは, 端末で前面のときだけであることを確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        前面の判定の差し替え

    Returns
    ----------
    None
    """
    monkeypatch.setattr(os, "getpgrp", lambda: 100)
    monkeypatch.setattr(os, "tcgetpgrp", lambda fd: 100)
    assert can_read_enter(Stream(True)) is True

    # 端末でない入力 (パイプ, ファイル)
    assert can_read_enter(Stream(False)) is False

    # 背景のプロセス (端末の前面の組が別)
    monkeypatch.setattr(os, "tcgetpgrp", lambda fd: 200)
    assert can_read_enter(Stream(True)) is False

    # 判定が失敗する入力
    def broken(fd: int) -> int:
        raise OSError("no tty")

    monkeypatch.setattr(os, "tcgetpgrp", broken)
    assert can_read_enter(Stream(True)) is False
