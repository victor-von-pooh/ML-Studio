import asyncio
import os
import stat
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from ml_quest.verdict import TITLES as VERDICT_TITLES
from test_mobile import MOBILE_TOKEN, TOKEN, build_app
from test_mobile_read import LEAK, Recorder, fake_stages, make_state

from ml_studio.mobile import (
    MAX_PHOTO_BYTES,
    MAX_PHOTO_PIXELS,
    create_mobile_api,
    read_limited_body,
)
from ml_studio.stages import (
    ALLOWED_CALLS,
    StageClient,
)

PHOTO = "/bundles/b-1/photo"


def make_png(width: int, height: int, size: int = 0) -> bytes:
    """
    頭だけの PNG を作る関数

    Parameters
    ----------
    width: int
        幅
    height: int
        高さ
    size: int = 0
        後ろに足す 0 のバイト数

    Returns
    ----------
    data: bytes
        PNG の頭と IHDR と, 足した 0
    """
    header = b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR"
    header += width.to_bytes(4, "big") + height.to_bytes(4, "big")
    header += b"\x08\x02\x00\x00\x00"

    data = header + b"\x00" * size

    return data


def make_jpeg(width: int, height: int, size: int = 0) -> bytes:
    """
    頭だけの JPEG (APP0 の後に SOF0) を作る関数

    Parameters
    ----------
    width: int
        幅
    height: int
        高さ
    size: int = 0
        後ろに足す 0 のバイト数

    Returns
    ----------
    data: bytes
        JPEG の頭と SOF0 と, 足した 0
    """
    app0 = b"\xff\xe0" + (16).to_bytes(2, "big") + b"JFIF\x00" + b"\x00" * 9
    sof = b"\xff\xc0" + (17).to_bytes(2, "big") + b"\x08"
    sof += height.to_bytes(2, "big") + width.to_bytes(2, "big")
    sof += b"\x03" + b"\x00" * 9

    data = b"\xff\xd8" + app0 + sof + b"\x00" * size

    return data


# 写真の推論の TestClient と, 段階の呼ばれた記録と, 推論に渡ったもの
class PhotoSetup:
    def __init__(
        self,
        tmp_path: Path,
        top_classes: Any = "ok",
        predict_status: int = 201,
        delay: float = 0.0,
        verdict: Any = None,
    ):
        self.photos = tmp_path / "photos"
        self.state = make_state()
        self.calls: list[tuple[str, str, str]] = []
        self.bodies: list[dict[str, Any]] = []
        # 推論を呼ばれた時点の, 写真の有無と権限と置き場の権限
        self.seen: list[tuple[bool, int, int]] = []
        apis = fake_stages(self.state)

        @apis["infer"].post("/bundles/{bundle}/predict", status_code=201)
        async def predict(bundle: str, request: Request) -> Any:
            body = await request.json()
            await asyncio.sleep(delay)
            self.bodies.append(body)
            place = Path(body["source"])
            self.seen.append(
                (
                    place.is_file(),
                    stat.S_IMODE(place.stat().st_mode),
                    stat.S_IMODE(place.parent.stat().st_mode),
                )
            )
            if predict_status != 201:
                raise HTTPException(predict_status, LEAK)
            classes = (
                [
                    {"name": "cat", "probability": 0.9, "x": LEAK},
                    {"name": "dog", "probability": 0.1},
                ]
                if top_classes == "ok"
                else top_classes
            )
            return {
                "id": "r-9",
                "bundle": LEAK,
                "bundle_id": bundle,
                "source": body["source"],
                "path": LEAK,
                "created_at": "2026-11-01T10:00:00+09:00",
                "sentences": ["猫と判断しました", "二つ目"],
                "top_classes": classes,
                "experiment_verdict": verdict,
            }

        wrapped = {
            key: Recorder(key, api, self.calls) for key, api in apis.items()
        }
        self.api = create_mobile_api(
            "ML-Studio", "0", wrapped, 5.0, photo_dir=self.photos
        )
        self.client = TestClient(self.api)

    def post(
        self,
        data: Any,
        path: str = PHOTO,
        name: str = "photo",
        filename: str = "x.jpg",
        mime: str = "image/jpeg",
    ) -> Any:
        """
        写真を multipart で送る関数

        Parameters
        ----------
        data: Any
            写真の中身
        path: str = PHOTO
            送り先のパス
        name: str = "photo"
            部分の名前
        filename: str = "x.jpg"
            送るファイル名
        mime: str = "image/jpeg"
            送る Content-Type

        Returns
        ----------
        response: Any
            応答
        """
        response = self.client.post(path, files={name: (filename, data, mime)})

        return response

    def left(self) -> list[str]:
        """
        一時の置き場に残った名前を返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        names: list[str]
            残った名前 (置き場が無ければ空)
        """
        names = os.listdir(self.photos) if self.photos.exists() else []

        return names

    def predicted(self) -> bool:
        """
        推論 (POST) が呼ばれたかを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        called: bool
            呼ばれたかどうか
        """
        called = any(call[1] == "POST" for call in self.calls)

        return called


def test_photo_ok(tmp_path: Path) -> None:
    """
    写真が推論され, v1 の項目だけが返り, 場所だけが段階に渡り, 写真が
    0600 で書かれて推論の後に消えることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path)
    response = setup.post(make_jpeg(640, 480), filename="../../evil name.png")
    assert response.status_code == 201
    assert response.json() == {
        "id": "r-9",
        "bundle": "写真の推論パッケージ",
        "created_at": "2026-11-01T10:00:00+09:00",
        "classes": [
            {"name": "cat", "probability": 0.9},
            {"name": "dog", "probability": 0.1},
        ],
        "conclusion": "猫と判断しました",
    }
    assert LEAK not in response.text
    assert str(tmp_path) not in response.text
    assert "source" not in response.json() and "path" not in response.json()

    # 段階に渡ったのは ML-Studio が決めた場所だけ (名前は無関係なランダム名)
    assert len(setup.bodies) == 1
    body = setup.bodies[0]
    assert set(body) == {"source"}
    place = Path(body["source"])
    assert place.parent == setup.photos
    assert place.suffix == ".jpg"
    assert "evil" not in place.name and "x" != place.stem
    assert setup.seen == [(True, 0o600, 0o700)]
    assert setup.left() == []
    assert ("infer", "POST", "/bundles/b-1/predict") in setup.calls


def test_photo_png(tmp_path: Path) -> None:
    """
    PNG が .png で書かれ, Content-Type が嘘でも中身で受け付けることを
    確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path)
    response = setup.post(
        make_png(10, 10), filename="a.txt", mime="text/plain"
    )
    assert response.status_code == 201
    assert Path(setup.bodies[0]["source"]).suffix == ".png"
    assert setup.left() == []


def test_photo_too_large_content_length(tmp_path: Path) -> None:
    """
    Content-Length が上限を超える体が 413 になり, 何も書かず段階を呼ばない
    ことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path)
    response = setup.post(make_jpeg(10, 10, MAX_PHOTO_BYTES))
    assert response.status_code == 413
    assert "10 MB" in response.json()["detail"]
    assert setup.calls == []
    assert setup.left() == []


def test_photo_too_large_chunked(tmp_path: Path) -> None:
    """
    Content-Length の無い chunked の体も読んだ量で 413 になることを
    確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path)

    def chunks() -> Iterator[bytes]:
        for _ in range(MAX_PHOTO_BYTES // 65536 + 2):
            yield b"x" * 65536

    response = setup.client.post(
        PHOTO,
        content=chunks(),
        headers={"content-type": "multipart/form-data; boundary=b"},
    )
    assert response.status_code == 413
    assert setup.calls == []
    assert setup.left() == []


@pytest.mark.parametrize(
    "data", [b"hello", b"GIF89a....", b"", b"\xff\xd8", b"%PDF-1.4"]
)
def test_photo_kind_unsupported(tmp_path: Path, data: bytes) -> None:
    """
    頭の印が JPEG と PNG でない中身が, ファイル名と Content-Type が画像
    でも 415 になることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    data: bytes
        写真でない中身

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path)
    response = setup.post(data, filename="a.jpg", mime="image/jpeg")
    assert response.status_code == 415
    assert "JPEG" in response.json()["detail"]
    assert not setup.predicted()
    assert setup.left() == []


def test_photo_pixels(tmp_path: Path) -> None:
    """
    画素が上限を超えると 400, 上限ちょうどは通ることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path)
    for data in (make_png(40001, 1000), make_jpeg(20000, 2001)):
        response = setup.post(data)
        assert response.status_code == 400
        assert "4000 万画素" in response.json()["detail"]
    assert not setup.predicted()
    assert setup.left() == []
    edge = make_png(8000, MAX_PHOTO_PIXELS // 8000)
    assert setup.post(edge).status_code == 201
    assert setup.post(make_jpeg(100, 100)).status_code == 201


@pytest.mark.parametrize(
    "data",
    [
        make_png(0, 5),
        make_jpeg(0, 5),
        b"\x89PNG\r\n\x1a\n",
        b"\xff\xd8\xff\xe0\x00\x02",
        b"\xff\xd8\xff\xda\x00\x02\x00\x00",
    ],
)
def test_photo_size_unreadable(tmp_path: Path, data: bytes) -> None:
    """
    幅と高さを読めない写真が「読めない」の 400 になることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    data: bytes
        頭の印だけが合う中身

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path)
    response = setup.post(data)
    assert response.status_code == 400
    assert "読めません" in response.json()["detail"]
    assert not setup.predicted()


def test_photo_bundle_checks(tmp_path: Path) -> None:
    """
    推論パッケージが無ければ 404, 写真を受け付けなければ 400 で, 写真を書かず推論を
    呼ばないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path)
    data = make_jpeg(10, 10)
    response = setup.post(data, path="/bundles/nothing/photo")
    assert response.status_code == 404
    assert "一覧を読み直して" in response.json()["detail"]
    response = setup.post(data, path="/bundles/b-2/photo")
    assert response.status_code == 400
    assert (
        "この推論パッケージは写真を受け付けません" in response.json()["detail"]
    )
    response = setup.post(data, path="/bundles/a.b/photo")
    assert response.status_code == 404
    assert not setup.predicted()
    assert not setup.photos.exists()


@pytest.mark.parametrize("value", [None, [], [{"name": 1}], "bad"])
def test_photo_unreadable_result(tmp_path: Path, value: Any) -> None:
    """
    推論の段階が top_classes を null などで返すと「読めない」の 400 に
    なり, 写真が残らないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    value: Any
        段階が返す top_classes

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path, top_classes=value)
    response = setup.post(make_jpeg(10, 10))
    assert response.status_code == 400
    assert response.json()["detail"].startswith("写真が読めません")
    assert len(setup.bodies) == 1
    assert setup.left() == []


def test_photo_stage_errors(tmp_path: Path) -> None:
    """
    推論の段階がエラーを返すと 502 (400 は「読めない」) になり, 段階の文が
    漏れず, 写真が残らないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path, predict_status=500)
    response = setup.post(make_jpeg(10, 10))
    assert response.status_code == 502
    assert "推論" in response.json()["detail"]
    assert LEAK not in response.text
    assert setup.left() == []
    setup = PhotoSetup(tmp_path, predict_status=400)
    response = setup.post(make_jpeg(10, 10))
    assert response.status_code == 400
    assert LEAK not in response.text
    assert setup.left() == []


def test_photo_bad_requests(tmp_path: Path) -> None:
    """
    photo の部分が無い, 別の名前, multipart でない要求が 400 になり,
    余計な部分の値が段階に渡らないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path)
    data = make_jpeg(10, 10)
    assert setup.post(data, name="file").status_code == 400
    response = setup.client.post(PHOTO, json={"photo": "x"})
    assert response.status_code == 400
    assert "写真が送られていません" in response.json()["detail"]
    response = setup.client.post(PHOTO, content=b"")
    assert response.status_code == 400
    response = setup.client.post(
        PHOTO,
        files={"photo": ("a.jpg", data, "image/jpeg")},
        data={"source": "/etc/passwd"},
    )
    assert response.status_code == 201
    assert len(setup.bodies) == 1
    assert setup.bodies[0]["source"] != "/etc/passwd"
    assert set(setup.bodies[0]) == {"source"}
    assert setup.left() == []


def test_photo_dir_cleaned_on_start(tmp_path: Path) -> None:
    """
    起動の時に置き場の中だけを掃除し, リンクの先と置き場の外を消さない
    ことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    photos = tmp_path / "photos"
    photos.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    (photos / "old.jpg").write_bytes(b"x")
    (photos / "sub").mkdir()
    (photos / "sub" / "deep.png").write_bytes(b"x")
    (photos / "link").symlink_to(outside)
    (photos / "flink").symlink_to(outside / "keep.txt")
    sibling = tmp_path / "other.txt"
    sibling.write_text("keep")
    create_mobile_api("ML-Studio", "0", {}, photo_dir=photos)
    assert os.listdir(photos) == []
    assert (outside / "keep.txt").read_text() == "keep"
    assert sibling.exists()

    # 置き場自体がリンクなら, 先の中身は消さない
    link = tmp_path / "linked"
    link.symlink_to(outside)
    create_mobile_api("ML-Studio", "0", {}, photo_dir=link)
    assert (outside / "keep.txt").read_text() == "keep"

    # 置き場が無くても起動できる
    create_mobile_api("ML-Studio", "0", {}, photo_dir=tmp_path / "none")


def test_photo_dir_link_refused(tmp_path: Path) -> None:
    """
    置き場がリンクのときは写真を書かず, 理由付きの 500 にすることを
    確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    setup.photos.symlink_to(outside)
    response = setup.post(make_jpeg(10, 10))
    assert response.status_code == 500
    assert "写真を保存できませんでした" in response.json()["detail"]
    assert "mobile-photos" not in response.json()["detail"]
    assert os.listdir(outside) == []
    assert not setup.predicted()


def test_post_call_fixed(tmp_path: Path) -> None:
    """
    表の POST が推論, 中断, やり直しの 3 本だけで, 他の POST は呼べない
    ことを確認する関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    posts = [call for call in ALLOWED_CALLS if call[1] == "POST"]
    assert [(call[0], call[2].pattern) for call in posts] == [
        ("infer", r"/bundles/[A-Za-z0-9_-]{1,128}/predict"),
        ("train", r"/jobs/[A-Za-z0-9_-]{1,128}/stop"),
        ("train", r"/jobs/[A-Za-z0-9_-]{1,128}/rerun"),
    ]
    setup = PhotoSetup(tmp_path)
    assert setup.post(make_jpeg(10, 10)).status_code == 201
    methods = {(call[1], call[2]) for call in setup.calls}
    assert methods == {("GET", "/bundles"), ("POST", "/bundles/b-1/predict")}
    client = StageClient(
        {"infer": Recorder("infer", fake_stages(make_state())["infer"], [])}
    )
    for stage, path in (
        ("infer", "/bundles/b-1/predict/x"),
        ("infer", "/bundles"),
        ("train", "/bundles/b-1/predict"),
        ("infer", "/bundles/a%2Fb/predict"),
        ("infer", "/bundles/../predict"),
    ):
        with pytest.raises(AssertionError):
            asyncio.run(client.post(stage, path, {}))
    with pytest.raises(AssertionError):
        asyncio.run(client.get("infer", "/bundles/b-1/predict"))


def test_shell_photo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    ML-Studio の FastAPI アプリで, スマホ用のトークンだけで写真のエンドポイントに届き, 本物の
    推論の段階で推論パッケージが無ければ 404 になり, 置き場が ML_STUDIO_HOME の
    下に 0700 で作られないことを確かめる関数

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
    home = tmp_path / "studio-home"
    monkeypatch.setenv("ML_STUDIO_HOME", str(home))
    (home / "mobile-photos").mkdir(parents=True)
    (home / "mobile-photos" / "old.jpg").write_bytes(b"x")
    client = TestClient(build_app(tmp_path, monkeypatch))
    monkeypatch.setenv("ML_STUDIO_HOME", str(home))
    assert os.listdir(home / "mobile-photos") == []
    path = "/api/mobile/v1/bundles/none/photo"
    files = {"photo": ("a.jpg", make_jpeg(10, 10), "image/jpeg")}
    assert client.post(path, files=files).status_code == 401
    assert (
        client.post(
            path, files=files, headers={"x-studio-token": TOKEN}
        ).status_code
        == 401
    )
    response = client.post(
        path, files=files, headers={"x-studio-token": MOBILE_TOKEN}
    )
    assert response.status_code == 404
    assert "推論パッケージが見つかりません" in response.json()["detail"]


def test_photo_concurrency_limited(tmp_path: Path) -> None:
    """
    同時に処理する写真が 3 枚までで, 超えた要求は待たせず 429 になり,
    終われば次を受け付けることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path, delay=0.5)
    data = make_jpeg(10, 10)

    async def send(client: httpx.AsyncClient) -> int:
        response = await client.post(
            PHOTO, files={"photo": ("a.jpg", data, "image/jpeg")}
        )
        status: int = response.status_code

        return status

    async def run() -> list[int]:
        transport = httpx.ASGITransport(app=setup.api)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://m"
        ) as client:
            first = [asyncio.create_task(send(client)) for _ in range(3)]
            await asyncio.sleep(0.2)
            extra = await send(client)
            codes = [extra, *[await task for task in first]]
            codes.append(await send(client))
            return codes

    codes = asyncio.run(run())
    assert codes == [429, 201, 201, 201, 201]
    assert setup.left() == []


def test_photo_client_disconnect(tmp_path: Path) -> None:
    """
    読む途中でクライアントが切れても 500 でなく 400 になることを確かめる
    関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """

    async def receive() -> dict[str, Any]:
        return {"type": "http.disconnect"}

    scope = {
        "type": "http",
        "method": "POST",
        "headers": [],
        "path": "/",
        "query_string": b"",
    }
    with pytest.raises(HTTPException) as caught:
        asyncio.run(read_limited_body(Request(scope, receive)))
    assert caught.value.status_code == 400
    assert "途中で切れ" in str(caught.value.detail)


def test_photo_write_failure_removes_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    書き込みに失敗したら書きかけのファイルを消し, 500 にすることを
    確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        差し替え

    Returns
    ----------
    None
    """
    real = os.fdopen

    def broken(descriptor: int, mode: str) -> Any:
        file = real(descriptor, mode)
        original = file.write

        def write(data: bytes) -> int:
            original(data[:1])
            raise OSError("disk full")

        monkeypatch.setattr(file, "write", write, raising=False)
        return file

    setup = PhotoSetup(tmp_path)
    monkeypatch.setattr(os, "fdopen", broken)
    response = setup.post(make_jpeg(10, 10))
    assert response.status_code == 500
    assert "空き" in response.json()["detail"]
    assert setup.left() == []
    assert not setup.predicted()


RED = {
    "level": "bad",
    "title": "比べる相手を明らかに下回りました",
    "text": "accuracy の 0.40 は, いつも一番多い答えを返した場合の 0.60 より低いです",
    "chance": LEAK,
    "split": LEAK,
}


def test_photo_red_verdict_holds_conclusion(tmp_path: Path) -> None:
    """
    赤の実験から作った推論パッケージでは結論と種類の確からしさを返さず
    判定を返すこと, 緑, 黄, 灰, 判定が無い場合は従来の形のままであることを
    確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    setup = PhotoSetup(tmp_path, verdict=RED)
    response = setup.post(make_jpeg(640, 480))
    assert response.status_code == 201
    assert response.json() == {
        "id": "r-9",
        "bundle": "写真の推論パッケージ",
        "created_at": "2026-11-01T10:00:00+09:00",
        "experiment_verdict": {
            "level": "bad",
            "reason": "比べる相手を明らかに下回りました",
            "text": RED["text"],
        },
    }
    assert "猫と判断しました" not in response.text
    assert LEAK not in response.text
    assert setup.left() == []

    # 1 文が無い赤は text が null
    setup = PhotoSetup(tmp_path / "a", verdict={"level": "bad", "title": "赤"})
    body = setup.post(make_jpeg(640, 480)).json()
    assert body["experiment_verdict"] == {
        "level": "bad",
        "reason": "赤",
        "text": None,
    }
    assert "classes" not in body and "conclusion" not in body

    for index, given in enumerate(
        [
            None,
            {"level": "good", "title": "緑"},
            {"level": "unclear", "title": "黄"},
            {"level": "unknown", "title": "灰", "reason": "数が無い"},
            "bad",
            {"level": "weird"},
        ]
    ):
        setup = PhotoSetup(tmp_path / f"b{index}", verdict=given)
        body = setup.post(make_jpeg(640, 480)).json()
        assert set(body) == {
            "id",
            "bundle",
            "created_at",
            "classes",
            "conclusion",
        }
        assert body["conclusion"] == "猫と判断しました"


def test_photo_red_verdict_text_limits(tmp_path: Path) -> None:
    """
    赤の判定の text が長ければ切って「…」を付け, 文字列でなければ null,
    title が無ければ reason が見出しを持つ ML-Quest の表の見出しになることを
    確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    cases = [
        (
            {"level": "bad", "title": "赤", "text": "あ" * 500},
            "赤",
            "あ" * 399 + "…",
        ),
        (
            {"level": "bad", "title": "赤", "text": "あ" * 400},
            "赤",
            "あ" * 400,
        ),
        ({"level": "bad", "title": "赤", "text": 12}, "赤", None),
        ({"level": "bad", "text": "文"}, VERDICT_TITLES["bad"], "文"),
    ]
    for index, (given, reason, expected) in enumerate(cases):
        setup = PhotoSetup(tmp_path / f"c{index}", verdict=given)
        body = setup.post(make_jpeg(640, 480)).json()
        assert body["experiment_verdict"] == {
            "level": "bad",
            "reason": reason,
            "text": expected,
        }
