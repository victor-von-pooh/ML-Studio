import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlsplit

import pytest
import segno
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ml_studio import mobile
from ml_studio.app import cookie_name, create_app
from ml_studio.cli import main
from ml_studio.mobile import (
    QR_COLOR,
    QR_RESET,
    FailureLimiter,
    connect_text,
    connect_uri,
    get_mobile_token,
)
from ml_studio.names import screen_names

# ML-Studio の画面のトークンと, スマホ用のトークン (24 字以上)
TOKEN = "test-token"
MOBILE_TOKEN = "mobile-token-0123456789abcdef"

# スマホ用の API の ML-Studio の情報のエンドポイント
INFO = "/api/mobile/v1/info"

# 接続コード
CODE = "code-0123456789abcdef"


def isolate_homes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    段階のアプリの既定の置き場を一時ディレクトリに替える関数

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
    for name, sub in (
        ("ML_PATHFINDER_HOME", "home"),
        ("ML_FATHOM_HOME", "fathom"),
        ("ML_CREATEARCHITECTURE_HOME", "createarchitecture"),
        ("ML_DASHBOARD_HOME", "dashboard"),
        ("ML_PROVIDE_HOME", "provide"),
    ):
        monkeypatch.setenv(name, str(tmp_path / sub))
    for name in (
        "ML_CREATEARCHITECTURE_MODULES",
        "ML_PROVIDE_UNITS",
        "ML_PROVIDE_PROCEDURES",
        "ML_STUDIO_MOBILE_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)


def build_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mobile_token: Optional[str] = MOBILE_TOKEN,
) -> FastAPI:
    """
    一時ディレクトリを置き場にした ML-Studio の FastAPI アプリを作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え
    mobile_token: Optional[str] = MOBILE_TOKEN
        スマホ用のトークン, None の場合は --mobile 無しの起動

    Returns
    ----------
    app: FastAPI
        画面を持たない ML-Studio の FastAPI アプリ
    """
    isolate_homes(tmp_path, monkeypatch)
    app = create_app(
        token=TOKEN,
        allowed_hosts=["testserver"],
        static_dir=tmp_path / "empty",
        mobile_token=mobile_token,
    )

    return app


# テストで進める時刻のクラス (呼ぶと今の時刻 now を返す)
class Clock:
    now = 0.0

    def __call__(self) -> float:
        """
        今の時刻を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        now: float
            今の時刻 (秒)
        """
        return self.now


def test_mobile_info(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    スマホ用のトークンで ML-Studio の情報を読めることを確かめる関数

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
    response = client.get(INFO, headers={"x-studio-token": MOBILE_TOKEN})
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "name",
        "version",
        "api_version",
        "versions",
        "machine",
        "now",
    }
    assert body["name"] == "ML-Studio"
    assert body["api_version"] == 1
    assert body["versions"] == [1]
    assert isinstance(body["machine"], str)
    now = datetime.fromisoformat(body["now"])
    assert now.tzinfo is not None
    # GET /events の最初の since に使うので, マイクロ秒まで返す
    assert "." in body["now"]


def test_mobile_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    スマホ用の API が名前の表を返し, 段階の名前と状態の名前は正の表のとおりで,
    トークンが無ければ断ることを確かめる関数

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
    path = "/api/mobile/v1/names"
    assert client.get(path).status_code == 401
    response = client.get(path, headers={"x-studio-token": MOBILE_TOKEN})
    assert response.status_code == 200
    canon = json.loads(
        (
            Path(__file__).resolve().parents[2] / "parts" / "stage-names.json"
        ).read_text(encoding="utf-8")
    )
    body = response.json()
    assert body == screen_names()
    # 段階の並びの順を保つ
    assert list(body["stages"]) == list(canon["stages"])
    assert body["states"] == canon["states"]


def test_mobile_token_scoped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    スマホ用のトークンの効く範囲を確かめる関数

    スマホ用のトークンが /api/mobile/v1 の下だけで効き, ML-Studio の画面の
    トークンと Cookie がそこで効かないこと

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
    mobile_header = {"x-studio-token": MOBILE_TOKEN}
    shell_header = {"x-studio-token": TOKEN}

    # 他の /api で効く ML-Studio の画面のトークンだけ
    assert (
        client.get("/api/problem/problems", headers=shell_header).status_code
        == 200
    )
    assert (
        client.get("/api/problem/problems", headers=mobile_header).status_code
        == 401
    )

    # /api/mobile/v1 の下で効かない ML-Studio の画面のトークンと Cookie
    assert client.get(INFO, headers=mobile_header).status_code == 200
    assert client.get(INFO).status_code == 401
    assert client.get(INFO, headers=shell_header).status_code == 401
    client.cookies.set(cookie_name(TOKEN), TOKEN)
    assert client.get(INFO).status_code == 401
    assert client.get("/api/problem/problems").status_code == 200
    client.cookies.set(cookie_name(TOKEN), MOBILE_TOKEN)
    assert client.get(INFO).status_code == 401
    client.cookies.clear()

    # ML-Studio の見本のデータを作るエンドポイントはスマホ用のトークンでは呼べない
    sample = {"example": "解約の引き止め"}
    same = {"origin": "http://testserver"}
    assert (
        client.post(
            "/api/samples", json=sample, headers={**mobile_header, **same}
        ).status_code
        == 401
    )
    assert client.post(
        "/api/mobile/v1/samples",
        json=sample,
        headers={**mobile_header, **same},
    ).status_code in (404, 405)

    # 区切りの無い /api/mobile/v10 の, 他の /api と同じ確認
    path = "/api/mobile/v10/info"
    assert client.get(path, headers=shell_header).status_code == 404
    assert client.get(path, headers=mobile_header).status_code == 401

    # 合わないパスと末尾の / の, ML-Studio が決めた文の 404
    for path in ("/api/mobile/v1/x", "/api/mobile/v1/"):
        response = client.get(path, headers=mobile_header)
        assert response.status_code == 404
        assert response.json() == {
            "detail": "スマホ用の API が見つかりません。"
        }

    # 空の区切りを含むパスの, 合うトークンでも 404
    for path in ("/api/mobile/v1//info", "/api/mobile/v1/x//info"):
        response = client.get(path, headers=mobile_header)
        assert response.status_code == 404
        assert response.headers["content-type"] == "application/json"


def test_mobile_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    --mobile 無しの起動に /api/mobile/v1 が無いことを確かめる関数

    ML-Studio の画面のトークンでは 404, スマホ用のトークンの形の値では 401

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
    assert app.state.devices is None
    client = TestClient(app)
    response = client.get(INFO, headers={"x-studio-token": TOKEN})
    assert response.status_code == 404
    response = client.get(INFO, headers={"x-studio-token": MOBILE_TOKEN})
    assert response.status_code == 401


def test_mobile_rate_limited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    トークンの失敗の回数の制限を確かめる関数

    送り元ごとに 60 秒で 10 回を超えて失敗すると, その後の 60 秒は 429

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
    app = build_app(tmp_path, monkeypatch)
    clock = Clock()
    app.state.limiter = FailureLimiter(clock)
    client = TestClient(app, client=("100.64.0.2", 50000))
    other = TestClient(app, client=("100.64.0.3", 50000))
    good = {"x-studio-token": MOBILE_TOKEN}
    wrong = {"x-studio-token": "wrong"}

    # 10 回までの 401, 11 回目の 429, 止めている間の合うトークンの 429
    for _ in range(10):
        assert client.get(INFO, headers=wrong).status_code == 401
    assert client.get(INFO, headers=wrong).status_code == 429
    assert client.get(INFO, headers=good).status_code == 429

    # 止めない他の送り元と他の /api
    assert other.get(INFO, headers=good).status_code == 200
    response = client.get(
        "/api/problem/problems", headers={"x-studio-token": TOKEN}
    )
    assert response.status_code == 200

    # 60 秒の後の通過
    clock.now = 59.0
    assert client.get(INFO, headers=good).status_code == 429
    clock.now = 60.0
    assert client.get(INFO, headers=good).status_code == 200

    # 数えない窓の外の失敗
    for step in range(10):
        clock.now = 100.0 + step * 10
        assert other.get(INFO, headers=wrong).status_code == 401
    assert other.get(INFO, headers=wrong).status_code == 401

    # 送り元の数えに使わない X-Forwarded-For (接続の相手の値だけ)
    clock.now = 1000.0
    third = TestClient(app, client=("100.64.0.4", 50000))
    for step in range(11):
        forwarded = {**wrong, "x-forwarded-for": f"100.64.1.{step}"}
        third.get(INFO, headers=forwarded)
    assert app.state.limiter.is_blocked("100.64.0.4")
    assert not app.state.limiter.is_blocked("100.64.1.0")


def test_limiter_table_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    数える送り元の表が上限を超えず, 古いものから消えることを確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        上限の差し替え

    Returns
    ----------
    None
    """
    monkeypatch.setattr(mobile, "MAX_SOURCES", 4)
    clock = Clock()
    limiter = FailureLimiter(clock)

    # 上限までの数えと, 新しい送り元での最後の失敗の古いものの削除
    for step, source in enumerate("abcd"):
        clock.now = float(step)
        limiter.fail(source)
    clock.now = 4.0
    limiter.fail("e")
    assert set(limiter.failures) == {"b", "c", "d", "e"}

    # 失敗の送り元より後の, 止めている送り元の削除
    for _ in range(10):
        limiter.fail("e")
    assert limiter.is_blocked("e")
    limiter.fail("f")
    limiter.fail("g")
    assert len(limiter.failures) + len(limiter.blocked) <= 4
    assert limiter.is_blocked("e")

    # 掃除での窓の外の失敗と終わった止めの削除
    clock.now = 200.0
    limiter.fail("h")
    assert set(limiter.failures) == {"h"}
    assert limiter.blocked == {}


def test_mobile_token_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    スマホ用のトークンの決め方と, 決めた値の検査を確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え

    Returns
    ----------
    None
    """
    # 既定の起動ごとの乱数
    monkeypatch.delenv("ML_STUDIO_MOBILE_TOKEN", raising=False)
    assert get_mobile_token(TOKEN) is None

    # 環境変数の値
    monkeypatch.setenv("ML_STUDIO_MOBILE_TOKEN", MOBILE_TOKEN)
    assert get_mobile_token(TOKEN) == MOBILE_TOKEN

    # 短い値, 表示できない文字, ML-Studio の画面のトークンと同じ値
    shell = "s" * 30
    for value in ("a" * 23, "a" * 23 + " ", "トークン" * 8, shell):
        monkeypatch.setenv("ML_STUDIO_MOBILE_TOKEN", value)
        with pytest.raises(ValueError):
            get_mobile_token(shell)
    assert get_mobile_token(TOKEN, "a" * 24) == "a" * 24


def test_create_app_refuses_mobile_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    ML-Studio の画面と同じスマホ用のトークンでアプリを作らないことを確かめる関数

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
    isolate_homes(tmp_path, monkeypatch)
    same = "t" * 30
    with pytest.raises(ValueError):
        create_app(token=same, static_dir=tmp_path, mobile_token=same)


def run_main(
    argv: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> str:
    """
    ML-Studio の起動が 1 で終わることを確かめて, 出した 1 行を返す関数

    Parameters
    ----------
    argv: list[str]
        ml-studio の後の引数
    monkeypatch: pytest.MonkeyPatch
        起動の引数の差し替え
    capsys: pytest.CaptureFixture[str]
        出力の受け取り

    Returns
    ----------
    line: str
        出した 1 行
    """
    monkeypatch.setattr(sys, "argv", ["ml-studio", *argv])
    with pytest.raises(SystemExit) as stopped:
        main()
    assert stopped.value.code == 1
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    line = lines[0]
    assert line.startswith("起動できません: ")

    return line


def test_cli_mobile_host_checked(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    --mobile の起動の --host と --mobile-host の検査を確かめる関数

    Tailscale の範囲の外の --host と, MagicDNS の形でない --mobile-host
    で 1 で終わること

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        起動の引数と環境変数の差し替え
    capsys: pytest.CaptureFixture[str]
        出力の受け取り

    Returns
    ----------
    None
    """
    monkeypatch.delenv("ML_STUDIO_MOBILE_TOKEN", raising=False)

    # 通る範囲の内のアドレスと名前 (段階のアプリは作らない)
    for host in ("100.64.0.0", "100.100.1.2", "100.127.255.255"):
        mobile.check_listen_host(host)
    mobile.check_mobile_host("mac.tail1234.ts.net")
    mobile.check_mobile_host("My-Mac.ts.net")
    mobile.check_mobile_host("a-b.tail-1.ts.net")

    # 範囲の外のアドレス, 全てのアドレス, 名前, IPv6
    for host in (
        "0.0.0.0",
        "127.0.0.1",
        "192.168.1.2",
        "100.63.255.255",
        "100.128.0.1",
        "studio.ts.net",
        "::",
        "fd7a:115c:a1e0::1",
    ):
        line = run_main(["--mobile", "--host", host], monkeypatch, capsys)
        assert "Tailscale の IP" in line
    line = run_main(["--mobile"], monkeypatch, capsys)
    assert "Tailscale の IP" in line

    # .ts.net で終わらない名前と, 他の文字を含む名前
    for name in (
        "mac.local",
        "mac.ts.net.example",
        "ts.net",
        ".ts.net",
        "mac..ts.net",
        "mac_1.ts.net",
        "mac.ts.net:80",
        "mac/x.ts.net",
        "mac.ts.net/",
        "-x.ts.net",
        "x-.ts.net",
        "mac.-x.ts.net",
    ):
        line = run_main(
            ["--mobile", "--host", "100.64.0.1", f"--mobile-host={name}"],
            monkeypatch,
            capsys,
        )
        assert "--mobile-host" in line

    # --mobile 無しの --mobile-host
    line = run_main(["--mobile-host", "mac.ts.net"], monkeypatch, capsys)
    assert "--mobile" in line


def test_cli_mobile_token_checked(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    --mobile の起動のトークンの検査を確かめる関数

    短いか ML-Studio の画面と同じ ML_STUDIO_MOBILE_TOKEN と, 短い ML_STUDIO_TOKEN
    で 1 で終わること

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        起動の引数と環境変数の差し替え
    capsys: pytest.CaptureFixture[str]
        出力の受け取り

    Returns
    ----------
    None
    """
    argv = ["--mobile", "--host", "100.64.0.1"]
    monkeypatch.delenv("ML_STUDIO_TOKEN", raising=False)
    monkeypatch.setenv("ML_STUDIO_MOBILE_TOKEN", "short")
    line = run_main(argv, monkeypatch, capsys)
    assert "ML_STUDIO_MOBILE_TOKEN が 5 文字で短すぎます" in line
    assert "24 文字以上" in line

    # --mobile での短い ML-Studio の画面のトークン (--mobile 無しでは求めない)
    monkeypatch.setenv("ML_STUDIO_MOBILE_TOKEN", MOBILE_TOKEN)
    monkeypatch.setenv("ML_STUDIO_TOKEN", "short-shell-token")
    line = run_main(argv, monkeypatch, capsys)
    assert "ML_STUDIO_TOKEN が 17 文字で短すぎます" in line
    same = "s" * 30
    monkeypatch.setenv("ML_STUDIO_TOKEN", same)
    monkeypatch.setenv("ML_STUDIO_MOBILE_TOKEN", same)
    line = run_main(argv, monkeypatch, capsys)
    assert "別の値" in line


def test_cli_mobile_starts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """
    --mobile の起動が作るアプリと待ち受けの設定を確かめる関数

    ML_STUDIO_MOBILE_TOKEN が create_app まで届き, --mobile-host の名前の
    Host を受け付けて他の Host を断り, 送られたヘッダーで接続の相手を
    替えない設定で待ち受けること

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        起動の引数, 環境変数, 待ち受けの差し替え
    capsys: pytest.CaptureFixture[str]
        出力の受け取り

    Returns
    ----------
    None
    """
    # 待ち受けずに設定を受け取る代わりのサーバー
    configs: list[uvicorn.Config] = []

    class Server:
        def __init__(self, config: uvicorn.Config):
            configs.append(config)

        def run(self) -> None:
            """
            待ち受けずに戻る関数

            Parameters
            ----------
            None

            Returns
            ----------
            None
            """

    isolate_homes(tmp_path, monkeypatch)
    monkeypatch.delenv("ML_STUDIO_TOKEN", raising=False)
    monkeypatch.setenv("ML_STUDIO_MOBILE_TOKEN", MOBILE_TOKEN)
    monkeypatch.setattr(uvicorn, "Server", Server)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "ml-studio",
            "--mobile",
            "--host",
            "100.64.0.1",
            "--mobile-host",
            "mac.tail1.ts.net",
        ],
    )
    main()
    out = capsys.readouterr().out
    assert "ML-Studio を開く: http://100.64.0.1:8760/" in out
    config = configs[0]
    assert config.proxy_headers is False
    assert isinstance(config.app, FastAPI)
    app = config.app

    # 端末に出すのは v=2 の接続コードだけ (スマホ用のトークンは出さない)
    code = app.state.pairing.code
    uri = connect_uri("mac.tail1.ts.net", 8760, code)
    assert f"ML-Mobile とつなぐ: {uri}\n" in out
    assert QR_COLOR in out
    assert MOBILE_TOKEN not in out
    assert "v=1" not in out
    assert app.state.devices.authenticate(MOBILE_TOKEN) == "fixed"

    # --mobile-host の名前と --host の IP の Host の 200, 他の Host の 400
    good = {"x-studio-token": MOBILE_TOKEN}
    for base in ("http://mac.tail1.ts.net:8760", "http://100.64.0.1:8760"):
        client = TestClient(app, base_url=base)
        assert client.get(INFO, headers=good).status_code == 200
    client = TestClient(app, base_url="http://other.ts.net:8760")
    assert client.get(INFO, headers=good).status_code == 400

    # --mobile-host 無しの, QR コードを出さない通知
    monkeypatch.setattr(
        sys, "argv", ["ml-studio", "--mobile", "--host", "100.64.0.1"]
    )
    main()
    out = capsys.readouterr().out
    assert "ML-Studio を開く: http://100.64.0.1:8760/" in out
    assert "--mobile-host で渡してください" in out
    assert "mlstudio://" not in out
    assert QR_COLOR not in out

    # --mobile 無しの, つなぐ文の無い起動
    monkeypatch.setattr(sys, "argv", ["ml-studio"])
    main()
    out = capsys.readouterr().out
    assert "ML-Studio を開く: http://127.0.0.1:8760/" in out
    assert "ML-Mobile" not in out
    assert "--mobile-host" not in out


def test_connect_uri() -> None:
    """
    ML-Mobile とつなぐ QR コードの中身の形を確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 符号化した ML-Studio の URL とトークン
    code = "a+b/c=d&e?f%g-_~"
    uri = connect_uri("mac.tail1.ts.net", 8800, code)
    assert uri == (
        "mlstudio://connect?v=2&url=http%3A%2F%2Fmac.tail1.ts.net%3A8800"
        "&code=a%2Bb%2Fc%3Dd%26e%3Ff%25g-_~"
    )

    # 読み戻した値
    parts = urlsplit(uri)
    assert (parts.scheme, parts.netloc, parts.path) == (
        "mlstudio",
        "connect",
        "",
    )
    query = parse_qs(parts.query, strict_parsing=True)
    assert query == {
        "v": ["2"],
        "url": ["http://mac.tail1.ts.net:8800"],
        "code": [code],
    }


def test_connect_text() -> None:
    """
    端末に出す ML-Mobile とつなぐ文を確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    # 案内の行, 色を決めた QR コードの行, 同じ中身の文の行
    lines = connect_text("mac.ts.net", 8760, CODE).splitlines()
    assert lines[0] == "ML-Mobile で次の QR コードを読んでください。"
    drawn = lines[1:-2]
    assert len(drawn) >= 20
    assert all(
        line.startswith(QR_COLOR) and line.endswith(QR_RESET) for line in drawn
    )
    widths = {len(line) for line in drawn}
    assert len(widths) == 1

    # 描いた点の, 中身の QR コードの点 (余白 4 点. 暗い点が 1) との一致
    # (上下の半分の点の文字を, 上と下の明るい点の組に戻した比べ)
    halves = {
        " ": (False, False),
        "\u2580": (True, False),
        "\u2584": (False, True),
        "\u2588": (True, True),
    }
    uri = connect_uri("mac.ts.net", 8760, CODE)
    expected = [
        [not bit for bit in row]
        for row in segno.make_qr(uri, error="m").matrix_iter(border=4)
    ]
    assert len(expected) % 2 == 1
    expected.append([True] * len(expected[0]))
    actual: list[list[bool]] = []
    for line in drawn:
        row = line[len(QR_COLOR) : -len(QR_RESET)]
        actual.append([halves[char][0] for char in row])
        actual.append([halves[char][1] for char in row])
    assert actual == expected
    assert lines[-2] == f"ML-Mobile とつなぐ: {uri}"
    assert lines[-1] == (
        "この接続コードは 5 分間、1 回だけ使えます。"
        "期限が切れたら Enter を押すと新しい QR コードを出します。"
    )

    # --mobile-host 無しの通知 (トークンを出さない)
    text = connect_text(None, 8760, CODE)
    assert "\n" not in text
    assert text.startswith("警告: --mobile-host が無いので")
    assert "MagicDNS の名前" in text
    assert CODE not in text


def test_e2e_loopback_needs_env_and_loopback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    試験の起動の待ち受けが, 環境変数と 127.0.0.1 の両方で許されることを確かめる関数

    環境変数が無いか 1 以外なら 127.0.0.1 も断り, 環境変数があっても
    127.0.0.1 以外のアドレスは Tailscale の範囲の確認のままであること

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え

    Returns
    ----------
    None
    """
    # 環境変数が無い, または 1 以外では断る
    monkeypatch.delenv(mobile.E2E_LOOPBACK_ENV, raising=False)
    with pytest.raises(ValueError, match="Tailscale の IP"):
        mobile.check_listen_host("127.0.0.1")
    for value in ("", "0", "true", "yes"):
        monkeypatch.setenv(mobile.E2E_LOOPBACK_ENV, value)
        assert not mobile.is_e2e_loopback("127.0.0.1")
        with pytest.raises(ValueError, match="Tailscale の IP"):
            mobile.check_listen_host("127.0.0.1")

    # 環境変数があれば 127.0.0.1 だけ通し, 他は今まで通り断る
    monkeypatch.setenv(mobile.E2E_LOOPBACK_ENV, "1")
    assert mobile.is_e2e_loopback("127.0.0.1")
    mobile.check_listen_host("127.0.0.1")
    for host in (
        "0.0.0.0",
        "::",
        "::1",
        "localhost",
        "127.0.0.2",
        "192.168.1.2",
    ):
        assert not mobile.is_e2e_loopback(host)
        with pytest.raises(ValueError, match="Tailscale の IP"):
            mobile.check_listen_host(host)
    mobile.check_listen_host("100.100.1.2")


def test_e2e_loopback_rejects_odd_hosts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    試験の起動が, 127.0.0.1 と少しでも違う値を通さないことを確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え

    Returns
    ----------
    None
    """
    monkeypatch.setenv(mobile.E2E_LOOPBACK_ENV, "1")
    for host in (
        "127.0.0.1 ",
        " 127.0.0.1",
        "127.0.0.1:8760",
        "127.000.000.001",
        "127.0.0.1\n",
        "",
    ):
        assert not mobile.is_e2e_loopback(host)
        with pytest.raises(ValueError, match="Tailscale の IP"):
            mobile.check_listen_host(host)
    for value in (" 1", "1 ", "01"):
        monkeypatch.setenv(mobile.E2E_LOOPBACK_ENV, value)
        assert not mobile.is_e2e_loopback("127.0.0.1")


def test_cli_e2e_loopback_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """
    環境変数が無ければ 127.0.0.1 の --mobile が 1 で終わり, あれば警告を出して
    起動することを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        起動の引数, 環境変数, 待ち受けの差し替え
    capsys: pytest.CaptureFixture[str]
        出力の受け取り

    Returns
    ----------
    None
    """

    class Server:
        def __init__(self, config: uvicorn.Config):
            self.config = config

        def run(self) -> None:
            """
            待ち受けずに戻る関数

            Parameters
            ----------
            None

            Returns
            ----------
            None
            """

    isolate_homes(tmp_path, monkeypatch)
    monkeypatch.delenv("ML_STUDIO_MOBILE_TOKEN", raising=False)
    monkeypatch.setenv("ML_STUDIO_TOKEN", "t" * 32)
    monkeypatch.setattr(uvicorn, "Server", Server)

    # 環境変数が無ければ 1 で終わる
    monkeypatch.delenv(mobile.E2E_LOOPBACK_ENV, raising=False)
    line = run_main(
        ["--mobile", "--host", "127.0.0.1", "--mobile-host", "e.ts.net"],
        monkeypatch,
        capsys,
    )
    assert "Tailscale の IP" in line

    # 環境変数があれば, 環境変数の名前を含む警告を出して起動する
    monkeypatch.setenv(mobile.E2E_LOOPBACK_ENV, "1")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "ml-studio",
            "--mobile",
            "--host",
            "127.0.0.1",
            "--mobile-host",
            "e.ts.net",
        ],
    )
    main()
    out = capsys.readouterr().out
    assert "警告: 環境変数 ML_STUDIO_E2E_LOOPBACK" in out
    assert "ML-Mobile とつなぐ: mlstudio://" in out
