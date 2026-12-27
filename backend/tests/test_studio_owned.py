from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.testclient import TestClient
from test_mobile import TOKEN, build_app

from ml_studio.owned import NO_ANSWER, shown_path
from ml_studio.stages import ALLOWED_CALLS, OWNED_CALLS
from ml_studio.studio import MISSING_PROBLEM, create_studio_api

# 消す問題の識別子と, problem.yaml の場所と, 学習のプロジェクトのフォルダ
PROBLEM = "0123456789ab"
PROBLEM_FILE = "/store/problems/0123456789ab/problem.yaml"
KEPT = "/projects/kept"
GONE = "/projects/gone"
SHARED = "/projects/shared"

# 共有しているフォルダと, 残る物の理由の文
SHARED_REASON = "ほかの問題でも使っているので残ります。"


class Stages:
    """
    4 つの段階の数える API と消す API の代わりと, 呼ばれた順の記録

    busy は段階の鍵ごとの途中の処理の文, fail は段階の鍵ごとの消す API の
    (状態の数, detail). 状態の数が 0 なら応答せずに例外を出す
    """

    def __init__(self) -> None:
        # 呼ばれた (段階, メソッド, パス) の並びと, 段階ごとの振る舞い
        self.calls: list[tuple[str, str, str]] = []
        self.bodies: list[Any] = []
        self.busy: dict[str, str] = {}
        self.fail: dict[str, tuple[int, Optional[str]]] = {}
        self.count_fail: set[str] = set()
        self.problems = {PROBLEM}
        self.queries: list[str] = []

    def answer(self, stage: str, delete: bool) -> dict[str, Any]:
        """
        数える API と消す API の答えを作る関数

        Parameters
        ----------
        stage: str
            段階の鍵
        delete: bool
            消す API か

        Returns
        ----------
        body: dict[str, Any]
            remove, keep, busy

        Raises
        ----------
        HTTPException
            fail に入れた段階の消す API (状態の数が 0 なら RuntimeError)
        """
        if delete and stage in self.fail:
            status, detail = self.fail[stage]
            if status == 0:
                raise RuntimeError("応答しない段階")
            raise HTTPException(status, detail)
        if not delete and stage in self.count_fail:
            raise HTTPException(500, "数えられません")
        labels = {
            "data": [("データ", 2), ("前処理の手順", 0)],
            "model": [],
            "train": [("学習の記録", 3)],
            "infer": [("推論パッケージの登録", 1), ("推論の結果", 4)],
        }
        body = {
            "remove": [
                {"label": label, "count": count}
                for label, count in labels[stage]
            ],
            "keep": (
                [{"label": "推論パッケージ", "count": 1, "reason": "x" * 400}]
                if stage == "infer"
                else []
            ),
            "busy": self.busy.get(stage),
        }

        return body

    def make(self, stage: str) -> FastAPI:
        """
        1 つの段階の API の代わりを作る関数

        Parameters
        ----------
        stage: str
            段階の鍵

        Returns
        ----------
        api: FastAPI
            段階の API の代わり
        """
        api = FastAPI()

        @api.middleware("http")
        async def record(request: Request, call_next: Any) -> Response:
            self.calls.append((stage, request.method, request.url.path))
            self.queries.append(request.url.query)
            response: Response = await call_next(request)
            return response

        if stage == "problem":

            @api.get("/problems/{problem}/owned")
            def owned(problem: str) -> dict[str, Any]:
                if problem not in self.problems:
                    raise HTTPException(404, "無い問題")
                return {
                    "problem_file": PROBLEM_FILE,
                    "projects": [
                        {
                            "path": KEPT,
                            "part": None,
                            "exists": True,
                            "shared": False,
                            "reason": None,
                        },
                        {
                            "path": GONE,
                            "part": "傘",
                            "exists": False,
                            "shared": False,
                            "reason": None,
                        },
                        {
                            "path": SHARED,
                            "part": None,
                            "exists": True,
                            "shared": True,
                            "reason": SHARED_REASON,
                        },
                    ],
                    "remove": [{"label": "問題", "count": 1}],
                    "keep": [],
                    "busy": self.busy.get("problem"),
                }

            @api.delete("/problems/{problem}", status_code=204)
            def delete(problem: str, projects: bool = False) -> Response:
                if "problem" in self.fail:
                    status, detail = self.fail["problem"]
                    raise HTTPException(status, detail)
                # 問題が消えた後は, ほかの段階が数えられない (推論の段階の
                # 数える API は問題の設定の記録を読むため)
                self.problems.discard(problem)
                return Response(status_code=204)

        else:

            @api.post("/problems/owned")
            def count(body: dict[str, Any]) -> dict[str, Any]:
                self.bodies.append(body)
                assert body["problem_id"] in self.problems
                return self.answer(stage, False)

            @api.post("/problems/owned/delete")
            def remove(body: dict[str, Any]) -> dict[str, Any]:
                self.bodies.append(body)
                assert body["problem_id"] in self.problems
                return self.answer(stage, True)

        return api

    def client(self) -> TestClient:
        """
        段階の代わりを載せた /api/studio のクライアントを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        client: TestClient
            クライアント (段階の例外は 500 で返す)
        """
        apis = {
            key: self.make(key)
            for key in ("problem", "data", "model", "train", "infer")
        }
        client = TestClient(
            create_studio_api(apis, 5.0, 20.0), raise_server_exceptions=False
        )

        return client


def test_owned_counts_stages() -> None:
    """
    数える API が段階の並びの順に答えを並べ, 今あるフォルダだけを出し,
    何も消さないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    stages = Stages()
    response = stages.client().get(f"/problems/{PROBLEM}/owned")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == PROBLEM
    assert [item["stage"] for item in body["stages"]] == [
        "problem",
        "data",
        "train",
        "infer",
    ]
    assert body["stages"][0] == {
        "stage": "problem",
        "name": "問題の設定",
        "remove": [{"label": "問題", "count": 1}],
        "keep": [],
        "busy": None,
    }
    # 数が 0 の行は出さず, 長すぎる理由は切る
    assert body["stages"][1]["remove"] == [{"label": "データ", "count": 2}]
    keep = body["stages"][3]["keep"]
    assert len(keep) == 1 and len(keep[0]["reason"]) == 300
    # 今は無いフォルダは出さない
    assert body["projects"] == [
        {
            "path": KEPT,
            "shown": KEPT,
            "part": None,
            "shared": False,
            "reason": None,
        },
        {
            "path": SHARED,
            "shown": SHARED,
            "part": None,
            "shared": True,
            "reason": SHARED_REASON,
        },
    ]
    # 今は無いフォルダも段階には渡す (登録が残っているかもしれないため)
    assert stages.bodies[0] == {
        "problem_id": PROBLEM,
        "problem_file": PROBLEM_FILE,
        "projects": [KEPT, GONE, SHARED],
    }
    assert all(path.endswith("/owned") for _, _, path in stages.calls), (
        stages.calls
    )


def test_delete_in_order() -> None:
    """
    消す API が, 全ての段階で数えた後に, 推論, 学習・評価, データの分析,
    問題の設定の順に消すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    stages = Stages()
    response = stages.client().delete(
        f"/problems/{PROBLEM}", params={"projects": "true"}
    )
    assert response.status_code == 200, response.text
    deletes = [
        (stage, method)
        for stage, method, path in stages.calls
        if path.endswith("/delete") or method == "DELETE"
    ]
    assert deletes == [
        ("infer", "POST"),
        ("train", "POST"),
        ("data", "POST"),
        ("model", "POST"),
        ("problem", "DELETE"),
    ]
    # 数えるのは消す前だけで, 問題の設定の段階の問題は最後まで残る
    first_delete = next(
        index
        for index, (_, _, path) in enumerate(stages.calls)
        if path.endswith("/delete")
    )
    assert all(not path.endswith("/delete") for _, _, path in stages.calls[:4])
    assert first_delete == 4
    assert stages.queries[-1] == "projects=true"
    assert stages.problems == set()
    body = response.json()
    assert [item["stage"] for item in body["stages"]] == [
        "problem",
        "data",
        "train",
        "infer",
    ]
    assert body["stages"][2]["remove"] == [{"label": "学習の記録", "count": 3}]


def test_delete_without_copy() -> None:
    """
    引き継いだモデルの定義の写しを消せなくても, 問題は消せることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    stages = Stages()
    stages.fail = {"model": (500, "写しを消せませんでした。")}
    response = stages.client().delete(f"/problems/{PROBLEM}")
    assert response.status_code == 200, response.text
    assert ("model", "POST", "/problems/owned/delete") in stages.calls
    assert stages.problems == set()


def test_delete_keeps_folders_by_default() -> None:
    """
    projects を付けないと, 問題の設定の段階に projects=false で頼むことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    stages = Stages()
    response = stages.client().delete(f"/problems/{PROBLEM}")
    assert response.status_code == 200
    assert stages.calls[-1] == ("problem", "DELETE", f"/problems/{PROBLEM}")
    assert stages.queries[-1] == "projects=false"


@pytest.mark.parametrize("busy", [["train"], ["train", "infer"]])
def test_delete_refuses_busy(busy: list[str]) -> None:
    """
    どれかの段階に途中の処理があれば, 何も消さずに 409 と理由を返すことを
    確かめる関数

    Parameters
    ----------
    busy: list[str]
        途中の処理がある段階の鍵

    Returns
    ----------
    None
    """
    stages = Stages()
    stages.busy = {
        "train": "学習が終わってから消してください。",
        "infer": "推論の途中です。推論が終わってから消してください。",
    }
    stages.busy = {key: stages.busy[key] for key in busy}
    client = stages.client()
    owned = client.get(f"/problems/{PROBLEM}/owned").json()
    assert [item["busy"] for item in owned["stages"]][2] == (
        "学習が終わってから消してください。"
    )
    response = client.delete(f"/problems/{PROBLEM}")
    assert response.status_code == 409
    names = "、".join(
        {"train": "学習・評価", "infer": "推論"}[key] for key in busy
    )
    detail = response.json()["detail"]
    assert detail.startswith(
        f"{names}の段階に途中の処理があるので、何も消していません。"
    )
    assert "学習が終わってから消してください。" in detail
    assert response.json()["removed"] == []
    assert not any(
        path.endswith("/delete") or method == "DELETE"
        for _, method, path in stages.calls
    )
    assert stages.problems == {PROBLEM}


def test_delete_stops_on_failure() -> None:
    """
    途中の段階が消せなければそこで止め, どの段階まで消したかを返すことを
    確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    stages = Stages()
    stages.fail = {
        "train": (500, "学習・評価の段階の記録を消せませんでした。")
    }
    response = stages.client().delete(f"/problems/{PROBLEM}")
    assert response.status_code == 500
    assert response.json() == {
        "detail": "推論の段階の物は消しました。学習・評価の段階で消せなかった"
        "ので、問題は一覧に残っています。学習・評価の段階の記録を消せません"
        "でした。",
        "removed": ["infer"],
    }
    called = [(stage, path) for stage, _, path in stages.calls]
    assert ("data", "/problems/owned/delete") not in called
    assert all(method != "DELETE" for _, method, _ in stages.calls)
    assert stages.problems == {PROBLEM}


@pytest.mark.parametrize("status", [400, 500])
def test_delete_passes_problem_detail(status: int) -> None:
    """
    問題の設定の段階が消せないときに, 段階の文と状態の数をそのまま返し,
    ほかの段階は消したと伝えることを確かめる関数

    Parameters
    ----------
    status: int
        問題の設定の段階が返す状態の数

    Returns
    ----------
    None
    """
    stages = Stages()
    detail = "学習のプロジェクトのフォルダ /x を消せませんでした。"
    stages.fail = {"problem": (status, detail)}
    response = stages.client().delete(
        f"/problems/{PROBLEM}", params={"projects": "true"}
    )
    assert response.status_code == status
    assert response.json() == {
        "detail": "推論、学習・評価、データの分析の段階の物は消しました。"
        "問題の設定の段階で消せなかったので、問題は一覧に残っています。"
        + detail,
        "removed": ["infer", "train", "data"],
    }


def test_delete_stage_without_answer() -> None:
    """
    応答しない段階は 502 と, 起動し直す文を返すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    stages = Stages()
    stages.fail = {"infer": (0, None)}
    response = stages.client().delete(f"/problems/{PROBLEM}")
    assert response.status_code == 502
    assert response.json() == {
        "detail": "推論の段階で消せなかったので、何も消していません。"
        + NO_ANSWER,
        "removed": [],
    }


def test_delete_needs_all_counts() -> None:
    """
    数えられない段階があれば, 何も消さずに 502 を返すことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    stages = Stages()
    stages.count_fail = {"data"}
    client = stages.client()
    assert client.get(f"/problems/{PROBLEM}/owned").status_code == 502
    response = client.delete(f"/problems/{PROBLEM}")
    assert response.status_code == 502
    assert "データの分析の段階が応答しません" in response.json()["detail"]
    assert not any(
        path.endswith("/delete") or method == "DELETE"
        for _, method, path in stages.calls
    )


@pytest.mark.parametrize("problem", ["000000000000", "a.b"])
def test_missing_problem(problem: str) -> None:
    """
    一覧に無い問題と形の違う識別子は, 数える API も消す API も 404 に
    なることを確かめる関数

    Parameters
    ----------
    problem: str
        問題の識別子

    Returns
    ----------
    None
    """
    stages = Stages()
    client = stages.client()
    for response in (
        client.get(f"/problems/{problem}/owned"),
        client.delete(f"/problems/{problem}"),
    ):
        assert response.status_code == 404
        assert response.json() == {"detail": MISSING_PROBLEM}
    assert not any(method == "DELETE" for _, method, _ in stages.calls)


def test_owned_calls_separate() -> None:
    """
    数える API と消す API が, ホーム, 問題のページ, スマホ用の API の表に
    入っていないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    allowed = {
        (key, verb, pattern.pattern) for key, verb, pattern in ALLOWED_CALLS
    }
    for key, verb, pattern in OWNED_CALLS:
        assert (key, verb, pattern.pattern) not in allowed
    assert all(verb != "DELETE" for _, verb, _ in ALLOWED_CALLS)


def test_delete_real_stages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    本物の段階を載せた ML-Studio で, 数えて消すと問題が一覧から消え,
    学習のプロジェクトのフォルダは印を付けたときだけ消えることを確かめる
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
    app = build_app(tmp_path, monkeypatch, None)
    client = TestClient(app)
    shell = {"x-studio-token": TOKEN}
    problems_dir: Path = app.state.problems_dir
    folders = []
    ids = []
    for name in ("残す", "消す"):
        created = client.post(
            "/api/problem/problems", json={"name": name}, headers=shell
        )
        assert created.status_code == 201
        problem = created.json()["id"]
        ids.append(problem)
        # 学習のプロジェクトを書き出した記録 (目印のファイルのあるフォルダ)
        folder = tmp_path / "projects" / name
        (folder / "configs" / "default").mkdir(parents=True)
        (folder / "configs" / "default" / "train.yaml").write_text("x: 1\n")
        folders.append(folder)
        place = problems_dir / problem / "problem.yaml"
        found = yaml.safe_load(place.read_text())
        found["project"] = {"path": str(folder)}
        place.write_text(yaml.safe_dump(found, allow_unicode=True))

    # 数えるとフォルダが出て, 何も変わらない
    owned = client.get(f"/api/studio/problems/{ids[0]}/owned", headers=shell)
    assert owned.status_code == 200, owned.text
    body = owned.json()
    assert [item["stage"] for item in body["stages"]] == [
        "problem",
        "data",
        "train",
        "infer",
    ]
    assert body["projects"] == [
        {
            "path": str(folders[0].resolve()),
            "shown": str(folders[0].resolve()),
            "part": None,
            "shared": False,
            "reason": None,
        }
    ]

    # 画面のトークンが無いと消せない
    refused = client.delete(f"/api/studio/problems/{ids[0]}")
    assert refused.status_code == 401

    # 印を付けずに消すとフォルダは残り, 付けると消える
    kept = client.delete(f"/api/studio/problems/{ids[0]}", headers=shell)
    assert kept.status_code == 200, kept.text
    assert folders[0].is_dir()
    removed = client.delete(
        f"/api/studio/problems/{ids[1]}?projects=true", headers=shell
    )
    assert removed.status_code == 200, removed.text
    assert not folders[1].exists()
    listed = client.get("/api/studio/problems", headers=shell).json()
    assert listed["items"] == []


def test_shown_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    ホームの下の場所だけを ~ にすることを確かめる関数

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え

    Returns
    ----------
    None
    """
    monkeypatch.setenv("HOME", "/srv/me")
    assert shown_path("/srv/me/ml-projects/傘") == "~/ml-projects/傘"
    assert shown_path("/srv/me") == "~"
    assert shown_path("/srv/mean/x") == "/srv/mean/x"
    assert shown_path("/data/x") == "/data/x"
