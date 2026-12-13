from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_mobile import INFO, MOBILE_TOKEN, TOKEN, Clock, build_app
from test_mobile_pair import SOURCE, make_client, pair

from ml_studio.mobile import (
    DEVICE_NAME_DEFAULT,
    DEVICE_NAME_MAX,
    MAX_DEVICES,
    PairingCodes,
    clean_device_name,
)

# ML-Studio の画面のトークンで呼ぶ一覧と切り離しのエンドポイント
DEVICES = "/api/mobile-devices"
SHELL = {"x-studio-token": TOKEN}


def pair_phone(
    client: TestClient, app_pairing: PairingCodes, name: object = "Pixel 8"
) -> str:
    """
    接続コードを出し直して交換し, そのスマホのトークンを返す関数

    Parameters
    ----------
    client: TestClient
        トークンを付けない呼び出し
    app_pairing: PairingCodes
        接続コードを持つオブジェクト (PairingCodes)
    name: object = "Pixel 8"
        体の name の値

    Returns
    ----------
    token: str
        そのスマホだけのトークン
    """
    code = app_pairing.issue()
    response = client.post(
        "/api/mobile/v1/pair", json={"code": code, "name": name}
    )
    assert response.status_code == 200
    token: str = response.json()["token"]

    return token


def test_device_tokens_differ_and_detach(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    2 台が別のトークンを受け取り, 切り離した 1 台だけが 401 になり,
    他の 1 台は使えることを確かめる関数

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
    client, pairing, code = make_client(tmp_path, monkeypatch, Clock())
    first = pair(client, code).json()["token"]
    second = pair_phone(client, pairing, "Galaxy")
    assert first != second
    for token in (first, second):
        read = client.get(INFO, headers={"x-studio-token": token})
        assert read.status_code == 200

    # 一覧から id を引いて 1 台目を切り離す
    items = client.get(DEVICES, headers=SHELL).json()["items"]
    first_id = next(i["id"] for i in items if i["name"] == DEVICE_NAME_DEFAULT)
    gone = client.delete(f"{DEVICES}/{first_id}", headers=SHELL)
    assert gone.status_code == 200

    # 切り離した 1 台はすぐ 401, 他の 1 台は使える
    stale = client.get(INFO, headers={"x-studio-token": first})
    assert stale.status_code == 401
    assert (
        client.get(INFO, headers={"x-studio-token": second}).status_code == 200
    )

    # 同じ id をもう一度は 404
    again = client.delete(f"{DEVICES}/{first_id}", headers=SHELL)
    assert again.status_code == 404


def test_device_list_has_no_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    一覧が名前と時刻だけを返し, どのトークンも含まないことと,
    最後に使った時刻が使うと更新されることを確かめる関数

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
    client, pairing, _ = make_client(tmp_path, monkeypatch, Clock())
    stamps = iter(f"2026-11-30T10:00:{n:02d}+09:00" for n in range(60))
    pairing.devices.now = lambda: next(stamps)
    token = pair_phone(client, pairing, "Pixel 8")
    listed = client.get(DEVICES, headers=SHELL)
    items = listed.json()["items"]
    mine = next(i for i in items if i["name"] == "Pixel 8")
    assert set(mine) == {"id", "name", "paired_at", "last_used_at", "fixed"}
    assert mine["last_used_at"] is None
    assert mine["fixed"] is False

    # 使うと最後に使った時刻が入る
    client.get(INFO, headers={"x-studio-token": token})
    used = client.get(DEVICES, headers=SHELL).json()["items"]
    after = next(i for i in used if i["name"] == "Pixel 8")
    assert after["last_used_at"] is not None
    assert after["paired_at"] == mine["paired_at"]

    # どの応答にもトークンを出さない
    for text in (listed.text, client.get(DEVICES, headers=SHELL).text):
        assert token not in text
        assert MOBILE_TOKEN not in text
        assert "token" not in text


def test_device_routes_need_shell_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    一覧と切り離しが ML-Studio の画面のトークンだけで呼べ, スマホのトークンと
    トークン無しでは呼べないことを確かめる関数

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
    client, pairing, _ = make_client(tmp_path, monkeypatch, Clock())
    token = pair_phone(client, pairing)
    own = {"x-studio-token": token}
    assert client.get(DEVICES).status_code == 401
    assert client.get(DEVICES, headers=own).status_code == 401
    assert client.delete(f"{DEVICES}/fixed", headers=own).status_code == 401
    assert client.delete(f"{DEVICES}/fixed").status_code == 401

    # 自分自身も切り離せず, 切り離しは何も消していない
    assert client.get(INFO, headers=own).status_code == 200


def test_device_routes_absent_without_mobile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    --mobile 無しの ML-Studio に一覧と切り離しのエンドポイントが無いことを確かめる関数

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
    client = TestClient(app, client=SOURCE)
    assert client.get(DEVICES, headers=SHELL).status_code == 404


def test_fixed_token_is_one_device(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    決めた固定のトークンが 1 台として一覧に出て, 切り離せることを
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
    client, pairing, _ = make_client(tmp_path, monkeypatch, Clock())
    token = pair_phone(client, pairing, "Pixel 8")
    fixed = {"x-studio-token": MOBILE_TOKEN}
    assert client.get(INFO, headers=fixed).status_code == 200
    items = client.get(DEVICES, headers=SHELL).json()["items"]
    assert [i["fixed"] for i in items] == [False, True]

    # 固定のトークンを切り離しても, 交換したトークンは使える
    assert client.delete(f"{DEVICES}/fixed", headers=SHELL).status_code == 200
    assert client.get(INFO, headers=fixed).status_code == 401
    own = {"x-studio-token": token}
    assert client.get(INFO, headers=own).status_code == 200


def test_clean_device_name() -> None:
    """
    スマホの名前の長さと文字が整えられることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert clean_device_name("Pixel 8") == "Pixel 8"
    assert clean_device_name("  太郎の\nスマホ\x00 ") == "太郎のスマホ"
    assert clean_device_name("a" * 500) == "a" * DEVICE_NAME_MAX
    for value in (None, 123, ["x"], "", "   ", "\x00\x01"):
        assert clean_device_name(value) == DEVICE_NAME_DEFAULT


def test_pair_name_never_fails_exchange(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    名前の無い, 長い, 文字以外の name でも交換でき, 一覧の名前が整って
    いることを確かめる関数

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
    client, pairing, _ = make_client(tmp_path, monkeypatch, Clock())
    pair_phone(client, pairing, "b" * 300)
    pair_phone(client, pairing, 42)
    code = pairing.issue()
    assert (
        client.post("/api/mobile/v1/pair", json={"code": code}).status_code
        == 200
    )
    names = [
        i["name"] for i in client.get(DEVICES, headers=SHELL).json()["items"]
    ]
    assert "b" * DEVICE_NAME_MAX in names
    assert names.count(DEVICE_NAME_DEFAULT) == 2


def test_device_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    つないでおける台数の上限で交換が 409 になり, コードが残り,
    失敗に数えられず, 切り離した後に交換できることを確かめる関数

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
    client, pairing, _ = make_client(tmp_path, monkeypatch, Clock())

    # 固定の 1 台を含めて上限まで足す
    for _ in range(MAX_DEVICES - 1):
        pair_phone(client, pairing)
    code = pairing.issue()
    full = pair(client, code)
    assert full.status_code == 409
    assert "多すぎます" in full.json()["detail"]
    assert pairing.limiter.failures == {}

    # 1 台を切り離すと, 残っていた同じコードで交換できる
    assert client.delete(f"{DEVICES}/fixed", headers=SHELL).status_code == 200
    assert pair(client, code).status_code == 200


def test_mobile_enabled_tells_whether_started_with_mobile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    --mobile の起動かを返すエンドポイントが, 画面のトークンで呼べ,
    --mobile 無しでも 404 でなく false を返すことを確かめる関数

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
    path = "/api/mobile-enabled"
    on = TestClient(build_app(tmp_path, monkeypatch), client=SOURCE)
    assert on.get(path).status_code == 401
    # スマホのトークンでは呼べない
    assert (
        on.get(path, headers={"x-studio-token": MOBILE_TOKEN}).status_code
        == 401
    )
    assert on.get(path, headers=SHELL).json() == {"enabled": True}
    off = TestClient(
        build_app(tmp_path, monkeypatch, mobile_token=None), client=SOURCE
    )
    assert off.get(path, headers=SHELL).json() == {"enabled": False}
