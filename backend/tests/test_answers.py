import asyncio
import shutil
from collections.abc import Awaitable, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Optional

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from test_mobile import TOKEN, build_app

from ml_studio import theme_store
from ml_studio.answer_api import (
    BROKEN_PROBLEM,
    CHANGED_RESULT,
    LEFT_BEHIND,
    MISSING_PROBLEM,
    NO_SOURCE,
    NOT_CARRIED,
    NOT_MADE,
)
from ml_studio.studio import create_studio_api
from ml_studio.theme_drafts import (
    answer_draft,
    evaluation_draft,
    goal_draft,
    limit_drafts,
    question_draft,
    read_settings,
)
from ml_studio.theme_problems import MAX_PROBLEM_NAME
from ml_studio.theme_records import MAX_TEXT_CHARS
from ml_studio.theme_results import NO_CHAIN, NO_RESULT, UNDECIDED_RESULT
from ml_studio.theme_store import (
    CHANGED_THEME,
    MISSING_QUESTION,
    NO_ANSWER,
    NO_EVALUATION,
    NO_GOAL,
    NOTHING_SENT,
    TAKEN_QUESTION,
    UNSAVED,
    StoredTheme,
    ThemeStore,
)

# 最初の問題と, その推論の結果と元の実験
PROBLEM = "0123456789ab"
RESULT = "result-1"
JOB = "abc123def456"
RUN = "model/2026-11-01/09-00-00"

# 最初の問題の設定の答えと, 受け渡しの値
ANSWERS = {
    "issue.pain": "解約が増えている。\n理由は分からない。",
    "issue.kpi.name": "月の解約の件数",
    "issue.kpi.unit": "件 / 月",
    "issue.kpi.target": 1340,
    "issue.kpi.better": "lower",
    "action.what": "引き止めの連絡をする会員",
}
HANDOFF: dict[str, Any] = {
    "data": {
        "split": "random",
        "source": {"source": "/data/churn.csv", "loader": "csv"},
    },
    "training": {"metric": "roc_auc", "mode": "max"},
}

# 推論の結果の結論
BRIEF = {
    "level": "good",
    "verdict": "reliable",
    "decided": "比べる相手より良い。",
    "reason": "120 件で測った。差は 0.1。値は揺れる。",
    "next": "使い始める",
    "points": ["今のやり方とは比べていません。続きの説明。", "別の話。"],
}

# 送る問いと答えと次の問い
QUESTION = {"text": "作ったモデルを使ってよいか", "kind": "usable"}
CONCLUSION = {
    "answer": "差がまだはっきりしない。",
    "verdict": "unclear",
    "evidence": [
        {"kind": "result", "id": RESULT, "problem": PROBLEM, "text": "結果"}
    ],
    "limits": ["12 行だけで測った"],
}
NEXT = {"text": "問い合わせの回数を足すと良くなるか", "kind": "usable"}

# 評価の項目のうち, 人が送らず, ML-Studio だけが書くもの
OWN_FIELDS = (
    "id",
    "set_aside",
    "simulated_at",
    "added",
    "dropped",
)

# 評価に使う行を取り分ける操作の代わり (推論パッケージの識別子と, 送られた内容)
Split = Callable[[str, dict[str, Any]], Awaitable[Any]]

# 段をつないだ推論の結果の記録
CHAIN = {
    "problem_id": PROBLEM,
    "final": "傘",
    "parts": [{"id": "気温"}, {"id": "傘"}],
}


def brief(level: Optional[str], **extra: Any) -> dict[str, Any]:
    """
    判定の色を替えた推論の結果を作る関数

    Parameters
    ----------
    level: Optional[str]
        判定の色. 判定の無い結果は None
    **extra: Any
        結論のほかに足す項目 (chain)

    Returns
    ----------
    result: dict[str, Any]
        brief と, 足した項目
    """
    result = {"brief": {**BRIEF, "level": level}, **extra}

    return result


class Answers:
    """答えを確定する画面の利用者と, 段階の代わり"""

    def __init__(self, directory: Path):
        # 今ある問題 (識別子から名前と, 書かれた問いと評価), 最初の問題の段の
        # 名前, 推論の結果 (古い順), 失敗させる操作 (list, view, owned, make, data,
        # answers, write, delete, carry, model, settings, results), 問題を作る間に割り込む操作, 段階が
        # 受けた書き込みの並び, 分析の手順とモデルの定義と学習の設定の引き継ぎを頼まれた内容,
        # モデルの作成・選定の段階が返す, 引き継いだ定義 (無ければ None), 推論の結果
        # の実験 (書いていない結果は JOB), 実験ごとの学習の設定 (書いていない実験は,
        # 記録が無いものとする), 実験の名前 (書いていない実験は決定木), 進みを読まれた問題, 推論の結果を読まれた問題, 推論まで済んで
        # いるか, 推論の結果がある問題, 評価に使う行を取り分ける操作 (推論
        # パッケージと送られた内容を受け取る. 無ければ, 推論パッケージが無い
        # ものとする), 評価に使う行でモデルを測るもの (無ければ, 推論
        # パッケージが無いものとする), 推論の結果の推論パッケージ (書いていない
        # 結果は b-1), 登録してある推論パッケージ, 推論の結果の中身に足す項目, 推論パッケージに足す項目, 推論
        # パッケージが入力に使う列 (書いていなければ, 説明を返さない), 推論パッケ
        # ージのフォルダ (書いていなければ, 場所を返さない)
        self.problems: dict[str, dict[str, Any]] = {
            PROBLEM: {"name": "解約の引き止め", "theme": None}
        }
        self.settings = {
            "questions": [
                {"id": key, "value": value} for key, value in ANSWERS.items()
            ],
            "handoff": HANDOFF,
            "parts": [],
        }
        self.parts: list[str] = []
        self.results: list[dict[str, Any]] = [brief("good")]
        self.fail: set[str] = set()
        # ファイルが消えて読めない推論パッケージと, 登録を消した推論パッケージ
        self.unread: set[str] = set()
        self.gone: set[str] = set()
        self.during: Optional[Callable[[], Any]] = None
        self.written: list[tuple[str, str]] = []
        self.carried: list[dict[str, str]] = []
        self.modeled: list[dict[str, Any]] = []
        self.trained: list[dict[str, Any]] = []
        self.spec: Optional[dict[str, Any]] = {"name": "mlp"}
        self.jobs: dict[str, Optional[str]] = {}
        self.configs: dict[str, dict[str, Any]] = {}
        # 実験の詳細のうち, 設定のほかの項目 (使ったモデルの定義など)
        self.runs: dict[str, dict[str, Any]] = {}
        self.names: dict[str, str] = {}
        self.progress: list[str] = []
        self.reads: list[str] = []
        self.concluded = False
        self.solved = PROBLEM
        self.split: Optional[Split] = None
        self.widen: Optional[Split] = None
        self.meter: Any = None
        # 評価に行を足す操作 (無ければ, その API の無い版の推論の段階とする) と, 推論パッ
        # ケージの名前 (書いていなければ, 返さない)
        self.adder: Any = None
        self.titles: dict[str, str] = {}
        self.bundles: dict[str, str] = {}
        self.registered = ["b-1"]
        self.detail: dict[str, Any] = {}
        self.described: dict[str, Any] = {}
        self.columns: dict[str, list[str]] = {}
        self.packages: dict[str, Path] = {}
        self.directory = directory
        apis = {
            "problem": self.problem_stage(),
            "data": self.data_stage(),
            "model": self.model_stage(),
            "train": self.train_stage(),
            "infer": self.infer_stage(),
        }
        # 進みは, 推論まで済んでいなければ, どの段階も答えられないことにする
        # (答えの確定では読まない)
        for key, stage in apis.items():
            stage.add_api_route("/progress", self.read_progress(key))
        self.apis = apis
        self.restart()

    def restart(self) -> None:
        """
        サーバーを起動し直す関数. 保存したテーマのほかは, 何も覚えていない

        Parameters
        ----------
        None

        Returns
        ----------
        None
        """
        api = create_studio_api(self.apis, themes_dir=self.directory)
        self.client = TestClient(api)

    def read_progress(self, stage: str) -> Callable[..., Any]:
        """
        進みを読まれた問題を残す, 段階の API を作る関数

        Parameters
        ----------
        stage: str
            段階の鍵

        Returns
        ----------
        read: Callable[..., Any]
            段階の GET /progress
        """

        def read(problem: str) -> Any:
            if stage == "infer":
                self.progress.append(problem)
            if not self.concluded:
                return None
            # 推論の段階は, 最も新しい結果 (段に分けた問題では段をつないだ
            # 結果) の画面を指す
            newest = max(
                (
                    item
                    for item in self.made_results("b-1")
                    if item.get("chain", {}).get("problem_id") == PROBLEM
                    or not self.parts
                ),
                key=lambda item: str(item["created_at"]),
            )
            path = f"/results/{newest['id']}"
            step = {"label": "結論を見る", "detail": "", "path": path}
            return {
                "state": "done",
                "summary": "済みました。",
                "back": None,
                "next": step if stage == "infer" else None,
            }

        return read

    def made_results(self, bundle: str) -> list[dict[str, Any]]:
        """
        推論の段階が返す, 推論の結果の並びを作る関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子

        Returns
        ----------
        items: list[dict[str, Any]]
            results に識別子と日時と実験を足したもの (古い順)
        """
        items = [
            {
                "id": f"result-{index}",
                "bundle_id": bundle,
                "created_at": f"2026-11-0{index}T10:00:00+09:00",
                "job": JOB,
                **item,
            }
            for index, item in enumerate(self.results, start=1)
        ]

        return items

    def guard(self, name: str) -> None:
        """
        失敗させる操作なら 500 を返す関数

        Parameters
        ----------
        name: str
            操作の名前

        Returns
        ----------
        None

        Raises
        ----------
        HTTPException
            失敗させる操作の場合
        """
        if name in self.fail:
            raise HTTPException(500, "答えない段階")

    def owned(self, problem: str) -> dict[str, Any]:
        """
        今ある問題を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        found: dict[str, Any]
            問題

        Raises
        ----------
        HTTPException
            無い問題は 404
        """
        if problem not in self.problems:
            raise HTTPException(404, "無い問題")

        return self.problems[problem]

    def copied(
        self, problem: str, made: str, passed: Optional[dict[str, Any]]
    ) -> Optional[dict[str, Any]]:
        """
        作る問題の中に, 渡されたデータか前の問題のデータをコピーする関数

        Parameters
        ----------
        problem: str
            前の問題の識別子
        made: str
            作る問題の識別子
        passed: Optional[dict[str, Any]]
            前の問題のデータの代わりに渡された path と options. 無ければ None

        Returns
        ----------
        data: Optional[dict[str, Any]]
            コピーした source, loader, options. 前の問題にデータのファイルが
            無ければ None
        """
        data = self.problems[problem].get("data")
        if passed is not None:
            data = {
                "source": passed["path"],
                "loader": "csv",
                "options": passed["options"],
            }
        if data is None:
            return None
        source = Path(data["source"])
        copy = self.directory.parent / "problems" / made / source.name
        copy.parent.mkdir(parents=True)
        shutil.copy2(source, copy)

        return {**data, "source": str(copy)}

    def problem_stage(self) -> FastAPI:
        """
        問題の設定の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = FastAPI()

        @stage.get("/problems")
        def problems() -> list[dict[str, Any]]:
            self.guard("list")
            return [
                {
                    "id": key,
                    "name": item["name"],
                    "broken": None,
                    "parts": self.parts if key == PROBLEM else [],
                }
                for key, item in self.problems.items()
            ]

        @stage.get("/problems/{problem}")
        def view(problem: str) -> dict[str, Any]:
            self.guard("view")
            item = self.owned(problem)
            data = item.get("data") or HANDOFF["data"]["source"]
            source = {"source": data, "target": item.get("target")}
            given: Any = self.settings["handoff"]
            handoff = {**given, "data": {**given["data"], **source}}
            answers = {
                "data.source": data["source"],
                **item.get("answers", {}),
            }
            asked = [
                {"id": key, "value": value} for key, value in answers.items()
            ]
            settings = {
                **self.settings,
                "questions": [*self.settings["questions"], *asked],
                # 設定に直す所がある問題では, 受け渡しの値が無い
                "handoff": None if item.get("unfinished") else handoff,
            }
            return {"name": item["name"], **settings}

        @stage.get("/problems/{problem}/owned")
        def owned(problem: str) -> dict[str, Any]:
            self.guard("owned")
            self.owned(problem)
            return {"problem_file": self.file_of(problem)}

        @stage.post("/problems/{problem}/next", status_code=201)
        async def make(problem: str, body: dict[str, Any]) -> dict[str, Any]:
            self.guard("make")
            self.owned(problem)
            # 同時に作る操作が重なるための待ち
            await asyncio.sleep(0.02)
            made = f"{len(self.written):012x}"
            self.problems[made] = {
                "name": body["name"],
                "theme": None,
                "source": problem,
                "data": self.copied(problem, made, body.get("data")),
                "environment": body.get("environment"),
            }
            self.written.append(("make", made))
            if self.during is not None:
                self.during()
            return {"id": made}

        @stage.post("/problems/{problem}/data")
        def attach(problem: str, body: dict[str, Any]) -> dict[str, Any]:
            self.guard("data")
            item = self.owned(problem)
            shutil.rmtree(
                self.directory.parent / "problems" / problem,
                ignore_errors=True,
            )
            item["data"] = self.copied(problem, problem, body)
            # 使えるデータの列は, 表の全ての列で答え直される
            place = Path(body["path"])
            columns = (
                place.read_text(encoding="utf-8-sig").splitlines()[0]
                if place.is_file()
                else "image"
            )
            item["answers"] = {"information.columns": columns.split(",")}
            self.written.append(("data", problem))
            return view(problem)

        @stage.put("/problems/{problem}/answers")
        def write_answer(problem: str, body: dict[str, Any]) -> dict[str, Any]:
            self.guard("answers")
            self.owned(problem)["answers"][body["id"]] = body["value"]
            return view(problem)

        @stage.put("/problems/{problem}/theme")
        def write(problem: str, body: dict[str, Any]) -> dict[str, Any]:
            self.guard("write")
            self.owned(problem)["theme"] = body["theme"]
            self.written.append(("write", problem))
            return body

        @stage.delete("/problems/{problem}")
        def delete(problem: str) -> dict[str, Any]:
            self.guard("delete")
            self.owned(problem)
            del self.problems[problem]
            return {}

        return stage

    def file_of(self, problem: str) -> str:
        """
        問題のファイルの場所を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        place: str
            problem.yaml の場所
        """
        place = str(self.directory / "problems" / problem / "problem.yaml")

        return place

    def data_stage(self) -> FastAPI:
        """
        データの分析の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = FastAPI()

        @stage.post("/problems/carry")
        def carry(body: dict[str, str]) -> dict[str, Any]:
            self.guard("carry")
            self.carried.append(body)
            return {"parts": [None]}

        return stage

    def model_stage(self) -> FastAPI:
        """
        モデルの作成・選定の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = FastAPI()

        @stage.post("/problems/carry")
        def carry(body: dict[str, Any]) -> dict[str, Any]:
            self.guard("model")
            self.modeled.append(body)
            reason = None if self.spec else "引き継がない理由"
            return {"name": "前の問題", "spec": self.spec, "reason": reason}

        return stage

    def infer_stage(self) -> FastAPI:
        """
        推論の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = FastAPI()

        @stage.get("/bundles")
        def bundles() -> list[dict[str, Any]]:
            self.guard("results")
            return [
                {
                    "id": bundle,
                    "name": "解約の予測",
                    "problem_id": self.solved,
                    **self.described,
                }
                for bundle in self.registered
            ]

        @stage.get("/bundles/{bundle}")
        def one(bundle: str) -> dict[str, Any]:
            if bundle in self.gone:
                raise HTTPException(404, "無い推論パッケージ")
            view = {"id": bundle, "ok": bundle not in self.unread}
            if bundle in self.titles:
                view["name"] = self.titles[bundle]
            if bundle in self.packages:
                view["path"] = str(self.packages[bundle])
            if bundle in self.columns:
                view["description"] = {"features": self.columns[bundle]}
            return view

        @stage.get("/results")
        def results(bundle: str) -> list[dict[str, Any]]:
            return self.made_results(bundle)

        @stage.get("/chains/{problem}")
        def chains(problem: str) -> dict[str, Any]:
            self.reads.append(problem)
            return {"parts": []}

        @stage.post("/bundles/{bundle}/set-aside")
        async def set_aside(bundle: str, body: dict[str, Any]) -> Any:
            if self.split is None:
                raise HTTPException(404, "無い推論パッケージ")
            return await self.split(bundle, body)

        @stage.post("/bundles/{bundle}/widen-evaluation")
        async def widen(bundle: str, body: dict[str, Any]) -> Any:
            if self.widen is None:
                raise HTTPException(404, "無い推論パッケージ")
            return await self.widen(bundle, body)

        @stage.post("/evaluations/add-items")
        async def add_items(body: dict[str, Any]) -> Any:
            if self.adder is None:
                raise HTTPException(404, "Not Found")
            return await self.adder(body)

        @stage.post("/bundles/{bundle}/measure", status_code=201)
        async def measure(bundle: str, body: dict[str, Any]) -> Any:
            if self.meter is None:
                raise HTTPException(404, "無い推論パッケージ")
            return await self.meter.measure(bundle, body)

        @stage.post("/measurements/answer")
        async def answer(body: dict[str, Any]) -> Any:
            return await self.meter.answer(body)

        @stage.get("/measurements/{number}")
        def measurement(number: str) -> Any:
            return self.meter.found(number)

        @stage.get("/results/{result}")
        def result(result: str) -> dict[str, Any]:
            self.guard("result")
            if "gone-result" in self.fail:
                raise HTTPException(404, "無い推論の結果")
            return {
                "bundle_id": self.bundles.get(result, "b-1"),
                "brief": BRIEF,
                "decision": {"notes": ["件数が少ない。", "件数が少ない。"]},
                "table": {"notes": None},
                "job": self.jobs.get(result, JOB),
                **self.detail,
            }

        return stage

    def train_stage(self) -> FastAPI:
        """
        学習・評価の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        stage = FastAPI()

        @stage.get("/jobs/{job}")
        def job(job: str) -> dict[str, Any]:
            self.guard("job")
            if "gone-job" in self.fail:
                raise HTTPException(404, "無い実験")
            return {
                "id": job,
                "project_id": "p-1",
                "run_id": RUN if job == JOB else f"{job}/2026-11-02/09-00-00",
                "run": {"name": self.names.get(job, "決定木")},
                "created_at": "2026-11-01T09:00:00+09:00",
            }

        @stage.post("/problems/carry")
        def carry(body: dict[str, Any]) -> dict[str, Any]:
            self.guard("settings")
            self.trained.append(body)
            reason = None if body["run"] else "引き継がない理由"
            settings = {} if reason else {"trainer.epochs": 30}
            return {"name": "前の問題", "settings": settings, "reason": reason}

        @stage.get("/projects/p-1/runs/{name}/{date}/{time}")
        def run(name: str, date: str, time: str) -> dict[str, Any]:
            self.guard("run")
            if name not in self.configs:
                raise HTTPException(404, "無い実験")
            return {"config": self.configs[name], **self.runs.get(name, {})}

        return stage

    def call(
        self, method: str, path: str, body: Any = None, status: int = 200
    ) -> Any:
        """
        API を呼び, 状態の数を確かめて JSON を返す関数

        Parameters
        ----------
        method: str
            メソッド
        path: str
            /api/studio の後のパス
        body: Any = None
            送る JSON
        status: int = 200
            返るはずの状態の数

        Returns
        ----------
        found: Any
            応答の JSON
        """
        response = self.client.request(method, path, json=body)
        assert response.status_code == status, response.text
        found = response.json()

        return found

    def draft(self, problem: str = PROBLEM) -> dict[str, Any]:
        """
        答えを確定する画面の下書きを読む関数

        Parameters
        ----------
        problem: str = PROBLEM
            問題の識別子

        Returns
        ----------
        body: dict[str, Any]
            GET /problems/{problem}/answer の応答
        """
        body = self.call("GET", f"/problems/{problem}/answer")

        return dict(body)

    def body(self, problem: str = PROBLEM, **extra: Any) -> dict[str, Any]:
        """
        下書きを見た人が送る, 答えと次の問いを作る関数

        Parameters
        ----------
        problem: str = PROBLEM
            問題の識別子
        **extra: Any
            上書きする項目

        Returns
        ----------
        body: dict[str, Any]
            送る内容 (テーマがあれば見ていたバージョン, 無ければ目指すことと
            評価を入れる. 見ていた推論の結果は, いつも入れる)
        """
        seen = self.draft(problem)
        theme = seen["theme"]
        start = {
            "goal": seen["draft"]["goal"],
            "evaluation": seen["draft"]["evaluation"],
        }
        body = {
            **({"revision": theme["revision"]} if theme else start),
            "result": seen["result"] and seen["result"]["id"],
            "question": QUESTION,
            "conclusion": CONCLUSION,
            "next_question": NEXT,
            **extra,
        }

        return body

    def answer(
        self, problem: str = PROBLEM, status: int = 201, **extra: Any
    ) -> dict[str, Any]:
        """
        下書きを見てから, 答えを確定する関数

        Parameters
        ----------
        problem: str = PROBLEM
            問題の識別子
        status: int = 201
            返るはずの状態の数
        **extra: Any
            body で上書きする項目

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        found = self.call(
            "POST",
            f"/problems/{problem}/answer",
            self.body(problem, **extra),
            status,
        )

        return dict(found)

    def listed(self, problem: str = PROBLEM) -> dict[str, Any]:
        """
        ホームの一覧の 1 件を読む関数

        Parameters
        ----------
        problem: str = PROBLEM
            問題の識別子

        Returns
        ----------
        item: dict[str, Any]
            GET /problems の項目
        """
        items = self.call("GET", "/problems")["items"]
        item = next(item for item in items if item["id"] == problem)

        return dict(item)

    def themes(self) -> list[dict[str, Any]]:
        """
        今あるテーマを読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        items: list[dict[str, Any]]
            テーマの並び
        """
        items = self.call("GET", "/themes")["items"]

        return list(items)

    def link(self, problem: str) -> dict[str, Any]:
        """
        問題のページに出る, 付いているテーマと問いを読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        link: dict[str, Any]
            問題のページの theme
        """
        link = self.call("GET", f"/problems/{problem}")["theme"]

        return dict(link)


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Answers]:
    """
    一時ディレクトリを保存場所にした, 答えを確定する画面の利用者を作る関数

    本物のサーバと同じく, 全ての要求を 1 つのイベントループで受ける

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Answers
        利用者
    """
    answers = Answers(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_draft(answers: Answers) -> None:
    """
    初めて開いた画面に, 問題の設定と推論の結果から作った下書きが入り, 読む
    だけでは何も保存しないことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    body = answers.draft()
    assert body["problem"] == {"id": PROBLEM, "name": "解約の引き止め"}
    assert body["theme"] is None and body["question"] is None
    assert body["result"] == {
        "id": RESULT,
        "level": "good",
        "bundle": "b-1",
    }
    assert body["undecided"] is None and body["renewed"] is False
    assert body["verdicts"] == ["good", "unclear", "bad"]
    draft = body["draft"]
    assert draft["goal"] == "月の解約の件数を 1,340 件 / 月まで下げる"
    aim = "引き止めの連絡をする会員を決めるのに"
    assert draft["question"] == {
        "kind": "usable",
        "texts": {
            "usable": f"{aim}、作ったモデルを使ってよいか",
            "choose": f"{aim}、どれを使うか",
            "describe": f"{aim}、作ったモデルはどこまで役に立つか",
        },
    }
    assert draft["evaluation"]["metric"] == {
        "name": "roc_auc",
        "better": "higher",
    }
    assert draft["evaluation"]["method"] == "fixed"
    assert draft["evaluation"]["data"]["source"] == "/data/churn.csv"
    assert draft["answer"] == (
        "比べる相手より良い。120 件で測った。差は 0.1。"
    )
    # 良い結果でも, 線に届いているかは確かめていない
    assert draft["verdict"] == "unclear"
    assert draft["limits"] == [
        "今のやり方とは比べていません。",
        "件数が少ない。",
    ]
    result, experiment = draft["evidence"]
    assert result == {
        "kind": "result",
        "id": RESULT,
        "problem": PROBLEM,
        "text": f"解約の予測、2026-11-01 10:00: {BRIEF['reason']}",
        "name": "解約の予測",
        "created_at": "2026-11-01T10:00:00+09:00",
        "path": f"/results/{RESULT}",
    }
    assert experiment["kind"] == "experiment" and experiment["id"] == JOB
    assert experiment["name"] == "決定木"
    assert experiment["path"] == (
        "/projects/p-1/runs/model/2026-11-01/09-00-00"
    )
    assert answers.written == [] and not answers.directory.exists()


def test_first_answer(answers: Answers) -> None:
    """
    初めての確定で, テーマと評価と 2 つの問いができ, 次の問いの問題が前の
    問題から作られ, 両方の問題に同じ評価が書かれることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    done = answers.answer()
    assert done["failure"] is None
    theme = done["theme"]
    assert theme["goal"] == "月の解約の件数を 1,340 件 / 月まで下げる"
    first, second = theme["questions"]
    assert done["question"] == first["id"]
    assert first["text"] == QUESTION["text"]
    assert first["problem"]["id"] == PROBLEM
    (past,) = first["conclusions"]
    assert past["answer"] == CONCLUSION["answer"]
    assert past["limits"] == CONCLUSION["limits"]
    assert past["evidence"][0]["problem"]["id"] == PROBLEM

    # 次の問いは, 確定した答えを前提にし, 評価を引き継ぐ
    made = done["next"]["problem"]
    assert done["next"] == {
        "question": second["id"],
        "problem": made,
        "borrows": False,
    }
    assert second["problem"] == {
        "id": made,
        "name": NEXT["text"],
        "missing": False,
    }
    assert second["premises"] == [{"question": first["id"], "conclusion": 1}]
    assert second["evaluation"] == first["evaluation"]
    assert answers.problems[made]["source"] == PROBLEM

    # どちらの問題にも, 問いと評価だけを書く (答えやほかの問いは書かない)
    for problem, question in ((PROBLEM, first), (made, second)):
        content = answers.problems[problem]["theme"]
        assert content["id"] == theme["id"]
        assert content["question"]["id"] == question["id"]
        assert content["question"]["text"] == question["text"]
        assert "conclusions" not in content["question"]
        assert content["evaluation"]["id"] == first["evaluation"]
    assert [item["id"] for item in answers.themes()] == [theme["id"]]


def test_second_answer(answers: Answers) -> None:
    """
    次の問いの問題でも同じように確定でき, 同じテーマに 3 つ目の問いが付き,
    ホームの一覧に何番目の問いかと次の問いが出ることを確かめる関数

    2 つ目の問いではモデルを作っていないので, 3 つ目の問いの問題は, 比べる相手のモデル
    を作った 1 つ目の問いの問題から始まる

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    first = answers.answer()
    second = first["next"]["problem"]
    seen = answers.draft(second)
    assert seen["question"] == first["next"]["question"]
    assert seen["theme"]["revision"] == first["theme"]["revision"]

    # 推論の結果が無いので, 数えて分かる問いとして答える
    asked = {"text": NEXT["text"], "kind": "describe"}
    conclusion = {"answer": "良くならない"}
    third = {"text": "ほかに何が足りないか", "kind": "describe"}
    done = answers.answer(
        second, question=asked, conclusion=conclusion, next_question=third
    )
    assert len(answers.themes()) == 1
    texts = [item["text"] for item in done["theme"]["questions"]]
    assert texts == [QUESTION["text"], NEXT["text"], third["text"]]
    last = done["next"]["problem"]
    assert answers.problems[last]["source"] == PROBLEM

    items = answers.call("GET", "/problems")["items"]
    links = {item["id"]: item["theme"] for item in items}
    assert links[PROBLEM] == {
        "unit": "行",
        "id": done["theme"]["id"],
        "goal": done["theme"]["goal"],
        "question": first["question"],
        "order": 1,
        "answered": True,
        "review": False,
        "policy": False,
        "passed": None,
        "begun": None,
        "borrows": False,
        "uncarried": False,
        "uncarried_settings": False,
        "next": {
            "question": first["next"]["question"],
            "text": NEXT["text"],
            "problem": second,
        },
    }
    assert links[second]["order"] == 2
    assert links[second]["next"]["problem"] == last
    assert links[last]["answered"] is False and links[last]["next"] is None
    page = answers.call("GET", f"/problems/{second}")
    state = {"renewed": False, "decidable": True}
    assert page["theme"] == {**links[second], **state}


def test_answer_only(answers: Answers) -> None:
    """
    次の問いを書かずに答えだけを確定でき, その後で答えを変えずに次の問いだけ
    を足せることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    done = answers.answer(next_question=None)
    assert done["next"] is None and done["failure"] is None
    assert len(done["theme"]["questions"]) == 1
    assert list(answers.problems) == [PROBLEM]

    after = answers.answer(conclusion=None)
    first, second = after["theme"]["questions"]
    assert first["conclusions"] == done["theme"]["questions"][0]["conclusions"]
    assert second["premises"] == [{"question": first["id"], "conclusion": 1}]
    assert after["next"]["problem"] in answers.problems


@pytest.mark.parametrize(
    ("extra", "detail"),
    [
        ({"conclusion": None}, NO_ANSWER),
        ({"conclusion": None, "next_question": None}, NOTHING_SENT),
        ({"goal": None}, NO_GOAL),
        ({"evaluation": None}, NO_EVALUATION),
        (
            {"question": {"text": " ", "kind": "usable"}},
            "この問いの文を入れてください。",
        ),
        (
            {"next_question": {"text": "", "kind": "usable"}},
            "次の問いの文を入れてください。",
        ),
        (
            {"next_question": {"text": "どれか", "kind": "choose"}},
            "「どれにするか」の問いには、比べるものを入れてください。",
        ),
        (
            {"conclusion": {**CONCLUSION, "answer": ""}},
            "答えを入れてください。",
        ),
    ],
)
def test_refused(answers: Answers, extra: dict[str, Any], detail: str) -> None:
    """
    足りない内容を断る文を返し, テーマも問題も作らないことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    extra: dict[str, Any]
        送る内容の上書き
    detail: str
        返るはずの文

    Returns
    ----------
    None
    """
    sent = answers.body(**extra)
    response = answers.client.post(f"/problems/{PROBLEM}/answer", json=sent)
    assert response.status_code in (400, 422)
    assert response.json() == {"detail": detail}
    assert answers.themes() == [] and answers.written == []


def test_missing_problem(answers: Answers) -> None:
    """
    一覧に無い問題は 404 で断り, 問題の設定の段階が読めない問題は直し方を
    伝えることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    sent = answers.body()
    for method, body in (("GET", None), ("POST", sent)):
        for problem in ("ffffffffffff", "bad.id"):
            path = f"/problems/{problem}/answer"
            refused = answers.call(method, path, body, 404)
            assert refused == {"detail": MISSING_PROBLEM}
    answers.fail = {"view"}
    refused = answers.call("GET", f"/problems/{PROBLEM}/answer", None, 409)
    assert refused == {"detail": BROKEN_PROBLEM}
    answers.fail = {"list"}
    path = f"/problems/{PROBLEM}/answer"
    assert "応答しません" in answers.call("GET", path, None, 502)["detail"]
    answers.call("POST", path, sent, 502)
    answers.fail = set()
    assert answers.themes() == []


def test_draft_without_details(answers: Answers) -> None:
    """
    推論の結果の中身と元の実験を読めなくても, 分かることだけで下書きを作る
    ことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.fail = {"result", "job"}
    draft = answers.draft()["draft"]
    assert draft["limits"] == []
    assert [item["name"] for item in draft["evidence"]] == ["解約の予測", JOB]
    assert draft["evidence"][1]["path"] == f"/jobs/{JOB}"


def test_make_fails(answers: Answers) -> None:
    """
    次の問いの問題を作れなくても, 答えと次の問いが残り, テーマから作り直せる
    ことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.fail = {"make"}
    done = answers.answer()
    assert done["failure"] == NOT_MADE
    assert done["next"]["problem"] is None
    assert list(answers.problems) == [PROBLEM]
    (theme,) = answers.themes()
    first, second = theme["questions"]
    assert first["conclusions"][0]["answer"] == CONCLUSION["answer"]
    assert second["text"] == NEXT["text"] and second["problem"] is None

    # 作れるようになるまでは理由を返し, 作れたら問いに付く
    path = f"/themes/{theme['id']}/questions/{second['id']}/problem"
    sent = {"revision": theme["revision"]}
    assert answers.call("POST", path, sent, 502) == {"detail": NOT_MADE}
    answers.fail = set()
    fixed = answers.call("POST", path, sent, 201)
    made = fixed["questions"][1]["problem"]["id"]
    assert answers.problems[made]["name"] == NEXT["text"]
    assert answers.problems[made]["theme"]["question"]["id"] == second["id"]

    # もう問題のある問いには作らない. 古いテーマを見ている人にも作らない
    refused = answers.call("POST", path, sent, 409)
    assert refused == {"detail": CHANGED_THEME}
    sent = {"revision": fixed["revision"]}
    refused = answers.call("POST", path, sent, 409)
    assert refused == {"detail": TAKEN_QUESTION}
    assert list(answers.problems) == [PROBLEM, made]


def test_carry(answers: Answers) -> None:
    """
    次の問いの問題を作ると, 前の問題で決めた分析の手順の引き継ぎを, 2 つの問題のファ
    イルの場所だけを渡して 1 回頼むことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.answer(next_question=None)
    assert answers.carried == []
    done = answers.answer(conclusion=None)
    made = done["next"]["problem"]
    assert answers.carried == [
        {"path": answers.file_of(made), "previous": answers.file_of(PROBLEM)}
    ]


def test_carry_model(answers: Answers) -> None:
    """
    次の問いの問題を作ると, 選んだモデルを学習した実験を渡して, モデルの定義と学習の設
    定の引き継ぎを 1 回ずつ頼むことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    done = answers.answer()
    made = done["next"]["problem"]
    assert answers.modeled == [
        {
            "path": answers.file_of(made),
            "previous": answers.file_of(PROBLEM),
            "run": RUN,
        }
    ]
    # 2 つの段階に同じ中身を渡す
    assert answers.trained == answers.modeled
    question = done["theme"]["questions"][1]
    link = answers.link(made)
    for item in (question, link):
        assert item["uncarried"] is False
        assert item["uncarried_settings"] is False


@pytest.mark.parametrize("lost", ["gone-result", "gone-job", "no-job"])
def test_carry_lost_run(answers: Answers, lost: str) -> None:
    """
    選んだモデルを学習した実験をたどれなくても問題を作り, 実験が分からないと 2 つの段
    階に伝えることを確かめる関数. モデルの定義を引き継げなかったことは問題のページで伝
    え, 学習の設定を引き継がなかった理由は, 学習を始める画面に任せる

    Parameters
    ----------
    answers: Answers
        画面の利用者
    lost: str
        残っていないもの (推論の結果, 実験の記録, 推論の結果に書いた実験)

    Returns
    ----------
    None
    """
    answers.answer(next_question=None)
    answers.spec = None
    answers.fail = {lost}
    answers.jobs = {RESULT: None} if lost == "no-job" else {}
    done = answers.answer(conclusion=None)
    made = done["next"]["problem"]
    assert done["failure"] is None and made is not None
    assert [item["run"] for item in answers.modeled] == [None]
    assert answers.trained == answers.modeled
    link = answers.link(made)
    assert link["uncarried"] is True
    assert link["uncarried_settings"] is False


@pytest.mark.parametrize(
    ("fail", "model", "settings"),
    [
        ("result", False, False),
        ("job", False, False),
        ("model", False, True),
        ("settings", True, False),
    ],
)
def test_carry_model_fails(
    answers: Answers, fail: str, model: bool, settings: bool
) -> None:
    """
    段階が答えずにモデルの定義か学習の設定を引き継げなくても, 分析の手順を引き継いだ
    問題を作り, 渡せるほうは渡して, 引き継げなかったほうだけを問題のページで伝えること
    を確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    fail: str
        失敗させる段階の操作
    model: bool
        モデルの定義を引き継げるか
    settings: bool
        学習の設定を渡せるか

    Returns
    ----------
    None
    """
    answers.answer(next_question=None)
    answers.fail = {fail}
    done = answers.answer(conclusion=None)
    made = done["next"]["problem"]
    assert done["failure"] is None and made is not None
    assert len(answers.carried) == 1
    assert len(answers.modeled) == model
    assert len(answers.trained) == settings
    link = answers.link(made)
    assert link["uncarried"] is not model
    assert link["uncarried_settings"] is not settings


@pytest.mark.parametrize("fail", ["carry", "owned"])
def test_carry_fails(answers: Answers, fail: str) -> None:
    """
    分析の手順を引き継げなければ, 手順の違う問題を残さずに理由を伝え, 後から作り直せ
    ることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    fail: str
        失敗させる段階の操作

    Returns
    ----------
    None
    """
    answers.fail = {fail}
    done = answers.answer()
    assert done["failure"] == NOT_CARRIED
    assert done["next"]["problem"] is None
    assert list(answers.problems) == [PROBLEM]
    (theme,) = answers.themes()
    second = theme["questions"][1]

    path = f"/themes/{theme['id']}/questions/{second['id']}/problem"
    sent = {"revision": theme["revision"]}
    assert answers.call("POST", path, sent, 502) == {"detail": NOT_CARRIED}
    assert list(answers.problems) == [PROBLEM]
    answers.fail = set()
    fixed = answers.call("POST", path, sent, 201)
    made = fixed["questions"][1]["problem"]["id"]
    assert answers.carried == [
        {"path": answers.file_of(made), "previous": answers.file_of(PROBLEM)}
    ]


def test_carry_leaves(answers: Answers) -> None:
    """
    分析の手順を引き継げず, 作った問題を消すこともできなければ, ホームで消すように伝
    えることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.fail = {"carry", "delete"}
    done = answers.answer()
    assert done["failure"] == LEFT_BEHIND.format(NEXT["text"])
    assert done["next"]["problem"] is None


def test_attach_fails(answers: Answers) -> None:
    """
    問題を作っている間に問いが消えたら, 作った問題を消し, 答えは残る
    ことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.answer(next_question=None)

    def forget() -> None:
        # 問題を作っている間に, 別の窓で次の問いを消した場合
        store = theme_store.ThemeStore(answers.directory)
        (stored,) = store.list_all()
        assert stored.theme is not None
        store.delete_question(
            stored.id, stored.theme.questions[-1].id, stored.revision
        )

    answers.during = forget
    done = answers.answer(conclusion=None)
    assert done["failure"] == MISSING_QUESTION and done["next"] is None
    assert len(done["theme"]["questions"]) == 1
    assert list(answers.problems) == [PROBLEM]
    (theme,) = answers.themes()
    assert len(theme["questions"]) == 1
    assert len(theme["questions"][0]["conclusions"]) == 1


@pytest.mark.parametrize("fail", [set(), {"delete"}])
def test_attach_unsaved(
    answers: Answers, monkeypatch: pytest.MonkeyPatch, fail: set[str]
) -> None:
    """
    作った問題を問いに付けて書けなければ問題を消し, 消すこともできなければ
    ホームで消すように伝えることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    monkeypatch: pytest.MonkeyPatch
        書き込みの差し替え
    fail: set[str]
        失敗させる段階の操作

    Returns
    ----------
    None
    """

    def full(*values: Any) -> None:
        raise OSError("空きが無い")

    def fill() -> None:
        # 問題を作ったところで, ディスクの空きが無くなった場合
        monkeypatch.setattr("os.fsync", full)

    answers.fail, answers.during = fail, fill
    done = answers.answer()
    monkeypatch.undo()
    left = LEFT_BEHIND.format(NEXT["text"])
    assert done["failure"] == (left if fail else UNSAVED)
    assert done["next"]["problem"] is None
    assert len(answers.problems) == (2 if fail else 1)
    (theme,) = answers.themes()
    assert theme["questions"][0]["conclusions"][0]["answer"]
    assert theme["questions"][1]["problem"] is None


def test_unsaved(answers: Answers, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    答えを書けなければ, 次の問いの問題を作らず, 何も残さないことを確かめる
    関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    monkeypatch: pytest.MonkeyPatch
        書き込みの差し替え

    Returns
    ----------
    None
    """

    def full(*values: Any) -> None:
        raise OSError("空きが無い")

    sent = answers.body()
    monkeypatch.setattr("os.fsync", full)
    refused = answers.call("POST", f"/problems/{PROBLEM}/answer", sent, 500)
    assert refused == {"detail": UNSAVED}
    monkeypatch.undo()
    assert answers.themes() == []
    assert answers.written == [] and list(answers.problems) == [PROBLEM]


def test_write_later(answers: Answers) -> None:
    """
    問題に問いと評価を書けなくても操作は終わり, 次にテーマを開いたときに
    そろうことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.fail = {"write"}
    done = answers.answer()
    made = done["next"]["problem"]
    assert done["failure"] is None
    assert answers.problems[made]["theme"] is None
    answers.fail = set()
    answers.call("GET", f"/themes/{done['theme']['id']}")
    for problem in (PROBLEM, made):
        assert answers.problems[problem]["theme"]["id"] == done["theme"]["id"]


def test_changed(answers: Answers) -> None:
    """
    見ていた後にテーマが作られたか直されていれば 409 を返し, 答えも問題も
    増やさないことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    # 2 つの窓で同じ下書きを開き, 片方で確定した場合
    path = f"/problems/{PROBLEM}/answer"
    sent = answers.body()
    done = answers.call("POST", path, sent, 201)
    assert answers.call("POST", path, sent, 409) == {"detail": CHANGED_THEME}

    # 確定の後に評価が直された場合. 中身を断る前に, 変わったことを伝える
    old = answers.body(question={"text": "どれか", "kind": "usable"})
    theme = done["theme"]
    evaluation = {k: v for k, v in theme["evaluations"][0].items()}
    changed = {**evaluation, "name": "別の名前"}
    for name in OWN_FIELDS:
        del changed[name]
    answers.call(
        "PUT",
        f"/themes/{theme['id']}/evaluations/{evaluation['id']}",
        {**changed, "revision": theme["revision"]},
    )
    old["conclusion"] = {**CONCLUSION, "verdict": "good"}
    assert answers.call("POST", path, old, 409) == {"detail": CHANGED_THEME}
    (now,) = answers.themes()
    assert len(now["questions"]) == 2 and len(answers.problems) == 2

    # 見ていたテーマが消えた場合
    seen = answers.body()
    answers.call("DELETE", f"/themes/{theme['id']}?revision={now['revision']}")
    assert answers.call("POST", path, seen, 409) == {"detail": CHANGED_THEME}
    assert answers.themes() == []


@pytest.mark.parametrize(
    ("level", "method", "kind", "verdict", "status"),
    [
        # 良い結果は, 3 つのどれも選べる
        ("good", "fixed", "usable", "good", 201),
        ("good", "fixed", "usable", "unclear", 201),
        ("good", "moving", "usable", "bad", 201),
        ("good", "fixed", "choose", None, 201),
        # 差がはっきりしない結果と判定できない結果からは, 何も言い切れない
        ("unclear", "fixed", "usable", "good", 400),
        ("unclear", "fixed", "usable", "unclear", 400),
        ("unclear", "moving", "usable", "bad", 400),
        ("unclear", "human", "usable", "unclear", 400),
        ("unclear", "fixed", "choose", None, 400),
        ("unknown", "fixed", "usable", "unclear", 400),
        (None, "fixed", "usable", "unclear", 400),
        ("missing", "fixed", "usable", "unclear", 400),
        ("missing", "moving", "choose", None, 400),
        # 悪い結果は「使えない」だけ
        ("bad", "fixed", "usable", "good", 400),
        ("bad", "fixed", "usable", "unclear", 400),
        ("bad", "human", "usable", "unclear", 400),
        ("bad", "fixed", "usable", "bad", 201),
        ("bad", "fixed", "choose", None, 201),
        # 人の目と環境で確かめる評価は, 判定が無くても本人が選べる
        ("unknown", "human", "usable", "good", 201),
        ("unknown", "environment", "usable", "unclear", 201),
        ("missing", "human", "usable", "bad", 201),
        # 分かったことだけを残す問い
        ("unclear", "fixed", "describe", None, 201),
        ("unknown", "fixed", "describe", None, 201),
        ("missing", "fixed", "describe", None, 201),
        ("bad", "fixed", "describe", None, 201),
    ],
)
def test_levels(
    answers: Answers,
    level: Optional[str],
    method: str,
    kind: str,
    verdict: Optional[str],
    status: int,
) -> None:
    """
    推論の結果の判定と測り方から, 確定できる答えだけを受けることを確かめる
    関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    level: Optional[str]
        最も新しい推論の結果の判定の色 (missing は結果が無い)
    method: str
        測り方
    kind: str
        問い方
    verdict: Optional[str]
        「使ってよいか」の答え
    status: int
        返るはずの状態の数

    Returns
    ----------
    None
    """
    if level == "missing":
        answers.results = []
    else:
        answers.results = [brief("good"), brief(level)]
    evaluation = {**answers.draft()["draft"]["evaluation"], "method": method}
    question = {
        "text": "問い",
        "kind": kind,
        "line": 0.8 if kind == "usable" else None,
        "compare": ["今のやり方"] if kind == "choose" else [],
    }
    sent = answers.body(
        evaluation=evaluation,
        question=question,
        conclusion={"answer": "答え", "verdict": verdict},
    )
    path = f"/problems/{PROBLEM}/answer"
    answers.call("POST", path, sent, status)
    assert len(answers.themes()) == (1 if status == 201 else 0)
    assert bool(answers.written) is (status == 201)


@pytest.mark.parametrize(
    ("level", "verdict", "verdicts", "badge"),
    [
        ("good", "unclear", ["good", "unclear", "bad"], None),
        ("bad", "bad", ["bad"], None),
        ("unclear", None, [], "注意"),
        ("unknown", None, [], "判定できない"),
    ],
)
def test_level_draft(
    answers: Answers,
    level: str,
    verdict: Optional[str],
    verdicts: list[str],
    badge: Optional[str],
) -> None:
    """
    推論の結果の判定から, 選べる答えと先に選んでおく答えを決め, 言い切れない
    ときは足りないものと戻る先を返すことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    level: str
        推論の結果の判定の色
    verdict: Optional[str]
        先に選んでおく答え
    verdicts: list[str]
        選べる答え
    badge: Optional[str]
        言い切れない理由に入る, 判定の名前. 言い切れるときは None

    Returns
    ----------
    None
    """
    answers.results = [brief(level)]
    seen = answers.draft()
    assert seen["draft"]["verdict"] == verdict
    assert seen["verdicts"] == verdicts
    if badge is None:
        assert seen["undecided"] is None
        return
    assert seen["undecided"] == {
        "reason": UNDECIDED_RESULT.format(badge)
        + "120 件で測った。差は 0.1。",
        "next": BRIEF["next"],
        "path": f"/results/{RESULT}",
    }
    refused = answers.answer(status=400)
    assert seen["undecided"]["reason"] in refused["detail"]
    assert seen["undecided"]["next"] in refused["detail"]


def test_renewed(answers: Answers) -> None:
    """
    答えを確定した後に推論をやり直すと, 問題のページの値と下書きで分かり,
    新しい結果から答え直すと消えることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.answer()
    page = f"/problems/{PROBLEM}"
    assert answers.call("GET", page)["theme"]["renewed"] is False

    # 確定より前にできた結果は, 新しい結果ではない. 根拠にした結果を元にする
    answers.results = [
        brief("good"),
        brief("unclear", created_at="2026-12-01T10:00:00+09:00"),
    ]
    assert answers.call("GET", page)["theme"]["renewed"] is False
    seen = answers.draft()
    assert seen["renewed"] is False and seen["result"]["id"] == RESULT
    assert seen["undecided"] is None

    old = answers.body()
    answers.results[1] = brief("bad", created_at="2126-12-01T10:00:00+09:00")
    assert answers.call("GET", page)["theme"]["renewed"] is True
    seen = answers.draft()
    assert seen["renewed"] is True
    assert (seen["result"]["id"], seen["result"]["level"]) == (
        "result-2",
        "bad",
    )
    assert seen["draft"]["evidence"][0]["id"] == "result-2"

    # 前の結果を見て書いた答えは受けず, 次の問いだけなら足せる
    path = f"/problems/{PROBLEM}/answer"
    refused = answers.call("POST", path, old, 409)
    assert refused == {"detail": CHANGED_RESULT}
    added = answers.answer(
        conclusion=None, next_question={"text": "別の問い", "kind": "describe"}
    )
    assert len(added["theme"]["questions"][0]["conclusions"]) == 1
    assert answers.call("GET", page)["theme"]["renewed"] is True

    evidence = [{"kind": "result", "id": "result-2", "problem": PROBLEM}]
    answers.answer(
        conclusion={"answer": "無理", "verdict": "bad", "evidence": evidence}
    )
    assert answers.call("GET", page)["theme"]["renewed"] is False
    seen = answers.draft()
    assert seen["renewed"] is False and seen["result"]["id"] == "result-2"


@pytest.mark.parametrize(
    ("kind", "method", "level", "decidable"),
    [
        ("usable", "fixed", "good", True),
        ("usable", "fixed", "bad", True),
        ("usable", "fixed", "unclear", False),
        ("usable", "fixed", "unknown", False),
        ("choose", "fixed", "unclear", False),
        ("describe", "fixed", "unclear", True),
        ("usable", "human", "unknown", True),
        ("usable", "human", "unclear", False),
    ],
)
def test_decidable(
    answers: Answers, kind: str, method: str, level: str, decidable: bool
) -> None:
    """
    答えを確定した後の新しい結果で確定し直せるかを, 確定するときと同じ規則で
    問題のページに返すことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    kind: str
        問い方
    method: str
        評価の測り方
    level: str
        新しい推論の結果の判定の色
    decidable: bool
        確定し直せるか

    Returns
    ----------
    None
    """
    evaluation = {**answers.draft()["draft"]["evaluation"], "method": method}
    compare = ["今のやり方"] if kind == "choose" else []
    question = {"text": "問い", "kind": kind, "compare": compare}
    verdict = "bad" if kind == "usable" else None
    conclusion = {**CONCLUSION, "verdict": verdict}
    answers.answer(
        evaluation=evaluation, question=question, conclusion=conclusion
    )
    page = f"/problems/{PROBLEM}"
    theme = answers.call("GET", page)["theme"]
    assert theme["renewed"] is False and theme["decidable"] is True

    later = "2126-12-01T10:00:00+09:00"
    answers.results.append(brief(level, created_at=later))
    theme = answers.call("GET", page)["theme"]
    assert theme["renewed"] is True and theme["decidable"] is decidable
    # 問題のページの値と, 確定できるかが食い違わない
    answers.answer(
        question=question,
        conclusion=conclusion,
        next_question=None,
        status=201 if decidable else 400,
    )


@pytest.mark.parametrize("parted", [False, True])
@pytest.mark.parametrize("level", ["good", "bad", "unclear", "unknown"])
def test_list_renewed(answers: Answers, level: str, parted: bool) -> None:
    """
    答えた後に新しい推論の結果が出た問いだけ, 一覧でも結果を読み, 問題の
    ページと同じ値を返すことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    level: str
        新しい推論の結果の判定の色
    parted: bool
        段に分けた問題か

    Returns
    ----------
    None
    """
    chain = {"chain": CHAIN} if parted else {}
    answers.parts = ["気温", "傘"] if parted else []
    answers.results = [brief("good", **chain)]
    answers.concluded = True
    answers.reads.clear()
    assert answers.listed()["theme"] is None and answers.reads == []
    answers.answer()

    # 答えの根拠にした結果が最も新しい間は, 読まない
    later = "2126-12-01T10:00:00+09:00"
    if parted:
        # 1 つの段だけの結果と, 同じ推論パッケージを段に使うほかの問題の結果は,
        # 後からできても, この問題の最終の答えではない
        other = {"chain": {**CHAIN, "problem_id": "f" * 12}}
        answers.results.append(brief(level, created_at=later))
        answers.results.append(brief(level, created_at=later, **other))
    answers.reads.clear()
    link = answers.listed()["theme"]
    assert "renewed" not in link and answers.reads == []
    page = answers.call("GET", f"/problems/{PROBLEM}")["theme"]
    assert page == {**link, "renewed": False, "decidable": True}

    later = "2126-12-02T10:00:00+09:00"
    answers.results.append(brief(level, created_at=later, **chain))
    if parted:
        # その後に 1 つの段だけの結果ができても, 段をつないだ結果で決める
        single = "unknown" if level in ("good", "bad") else "good"
        later = "2126-12-03T10:00:00+09:00"
        answers.results.append(brief(single, created_at=later))
    answers.reads.clear()
    link = answers.listed()["theme"]
    assert answers.reads == [PROBLEM]
    assert link["renewed"] is True
    assert link["decidable"] is (level in ("good", "bad"))
    assert link == answers.call("GET", f"/problems/{PROBLEM}")["theme"]

    # 推論をやり直す所まで戻っていれば, 見直しより先に進めるので読まない
    answers.concluded = False
    answers.reads.clear()
    assert "renewed" not in answers.listed()["theme"]
    assert answers.reads == []


def test_list_review(answers: Answers) -> None:
    """
    答えの元にしたものが変わった問いは, 新しい結果が無くても一覧で結果を
    読み, 確定し直せるかを問題のページと同じに返すことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    # 人の目で確かめて答えた後に, 決まったデータで測ることにする
    answers.results = [brief("unknown")]
    answers.concluded = True
    evaluation = {**answers.draft()["draft"]["evaluation"], "method": "human"}
    theme = answers.answer(evaluation=evaluation)["theme"]
    page = f"/problems/{PROBLEM}"
    (used,) = theme["evaluations"]
    path = f"/themes/{theme['id']}/evaluations/{used['id']}"
    sent = {key: used[key] for key in used if key not in OWN_FIELDS}
    fixed = {**sent, "method": "fixed", "revision": theme["revision"]}
    answers.call("PUT", path, fixed)
    link = answers.listed()["theme"]
    assert link["review"] is True and link["renewed"] is False
    assert link["decidable"] is False
    assert link == answers.call("GET", page)["theme"]

    # 結果を読めなくても, 一覧は出す
    answers.fail = {"results"}
    link = answers.listed()["theme"]
    assert link["review"] is True and "renewed" not in link


def test_list_reads(answers: Answers, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    見直しが必要な問いが増えても, 一覧と問題のページがテーマのファイルを
    1 度ずつしか読まないことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者
    monkeypatch: pytest.MonkeyPatch
        テーマを読んだ回数を数えるため

    Returns
    ----------
    None
    """
    others = [f"{index:012x}" for index in range(0xA0, 0xA3)]
    compared = {"kind": "choose", "text": "どれにするか"}
    for problem in others:
        answers.problems[problem] = {"name": problem, "theme": None}
        asked = {"kind": "describe", "text": "どうなっているか"}
        answers.answer(
            problem,
            question=asked,
            conclusion={"answer": "分からない"},
            next_question=None,
        )
        answers.answer(
            problem,
            question={**asked, "compare": ["今のやり方"]},
            conclusion=None,
            next_question=compared | {"compare": ["A"]},
        )
    read: list[str] = []
    real = ThemeStore.read

    def count(store: ThemeStore, theme_id: str) -> StoredTheme:
        read.append(theme_id)
        return real(store, theme_id)

    monkeypatch.setattr(ThemeStore, "read", count)
    items = answers.call("GET", "/problems")["items"]
    links = {item["id"]: item["theme"] for item in items}
    assert [links[problem]["review"] for problem in others] == [True] * 3
    assert len(read) == len(set(read)) == 3
    read.clear()
    answers.call("GET", f"/problems/{others[0]}")
    assert len(read) == len(set(read)) == 3


def test_renewed_first(answers: Answers) -> None:
    """
    初めての確定でも, 書いている間に推論の結果が替わっていれば断ることを
    確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    sent = answers.body()
    answers.results.append(brief("good"))
    path = f"/problems/{PROBLEM}/answer"
    refused = answers.call("POST", path, sent, 409)
    assert refused == {"detail": CHANGED_RESULT}
    assert answers.themes() == [] and answers.written == []


def test_parts(answers: Answers) -> None:
    """
    段に分けた問題では, 1 つの段だけの新しい結果でなく, 段をつないだ結果を
    答えの元にすることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.results = []
    assert answers.draft()["undecided"]["reason"] == NO_RESULT
    answers.parts = ["気温", "傘"]
    later = "2126-12-01T10:00:00+09:00"
    answers.results = [brief("good")]
    seen = answers.draft()
    assert seen["result"] is None and seen["draft"]["evidence"] == []
    assert seen["undecided"]["reason"] == NO_CHAIN
    answers.answer(status=400)

    answers.results = [
        brief("unclear", chain=CHAIN),
        brief("good", created_at=later),
    ]
    seen = answers.draft()
    assert (seen["result"]["id"], seen["result"]["level"]) == (
        RESULT,
        "unclear",
    )
    assert seen["undecided"]["path"] == f"/results/{RESULT}"
    answers.answer(status=400)

    # 確定した後に 1 つの段だけを推論しても, 答えは見直さない
    answers.results[0] = brief("good", chain=CHAIN)
    answers.answer()
    page = f"/problems/{PROBLEM}"
    assert answers.call("GET", page)["theme"]["renewed"] is False
    answers.results[1]["chain"] = CHAIN
    assert answers.call("GET", page)["theme"]["renewed"] is True


def test_same_next(answers: Answers) -> None:
    """
    同じ答えから同じ文の次の問いを送り直しても, 問いも問題も増えず, 今ある
    問いを返すことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    first = answers.answer()
    again = answers.answer(conclusion=None)
    assert again["next"] == first["next"] and again["failure"] is None
    # 同じ答えで確定し直しても同じ
    again = answers.answer()
    assert again["next"] == first["next"]
    assert len(again["theme"]["questions"]) == 2 and len(answers.problems) == 2

    # 問題がまだ無ければ, 今ある問いに作って付ける
    del answers.problems[first["next"]["problem"]]
    again = answers.answer(conclusion=None)
    assert again["next"]["question"] == first["next"]["question"]
    assert again["next"]["problem"] in answers.problems
    assert len(again["theme"]["questions"]) == 2 and len(answers.problems) == 2

    # 文か答えが違えば, 別の問い
    other = {"text": "別の問い", "kind": "describe"}
    added = answers.answer(conclusion=None, next_question=other)
    assert len(added["theme"]["questions"]) == 3
    changed = {**CONCLUSION, "answer": "使えると分かった。"}
    added = answers.answer(conclusion=changed)
    assert len(added["theme"]["questions"]) == 4


def test_next_left(answers: Answers) -> None:
    """
    次の問いが 2 つあり, 先の問いの問題を消したときは, 問題の残っている問いを
    次に進む先として返すことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    first = answers.answer()
    other = {"text": "別の問い", "kind": "describe"}
    second = answers.answer(conclusion=None, next_question=other)

    def following() -> Any:
        items = answers.call("GET", "/problems")["items"]
        return items[0]["theme"]["next"]

    assert following()["problem"] == first["next"]["problem"]
    del answers.problems[first["next"]["problem"]]
    assert following() == {
        "question": second["next"]["question"],
        "problem": second["next"]["problem"],
        "text": other["text"],
    }
    del answers.problems[second["next"]["problem"]]
    assert following()["problem"] is None


def test_theme_problems(answers: Answers) -> None:
    """
    テーマを渡すと, そのテーマに付いた問題だけを返し, ほかの問題の進みは
    読まないことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    done = answers.answer()
    answers.problems["ba9876543210"] = {"name": "別の問題", "theme": None}
    mine = [PROBLEM, done["next"]["problem"]]

    def listed(query: str) -> list[str]:
        answers.progress.clear()
        items = answers.call("GET", f"/problems{query}")["items"]
        found = [item["id"] for item in items]
        assert sorted(answers.progress) == sorted(found)
        return found

    assert listed("") == [PROBLEM, mine[1], "ba9876543210"]
    assert listed(f"?theme={done['theme']['id']}") == mine
    assert listed("?theme=ffffffffffff") == []


def test_double_click(answers: Answers) -> None:
    """
    同じ内容を同時に送っても, 答えと次の問いの問題が 1 つずつしかできない
    ことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    sent = answers.body()

    def send(_: int) -> int:
        response = answers.client.post(
            f"/problems/{PROBLEM}/answer", json=sent
        )
        return response.status_code

    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(send, range(4)))
    assert codes == [201, 409, 409, 409]
    (theme,) = answers.themes()
    assert len(theme["questions"]) == 2 and len(answers.problems) == 2


def test_make_twice(answers: Answers) -> None:
    """
    1 つの問いの問題を同時に作ろうとしても, 1 つだけできることを確かめる
    関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    answers.fail = {"make"}
    done = answers.answer()
    answers.fail = set()
    theme = done["theme"]
    path = f"/themes/{theme['id']}/questions/{done['next']['question']}"

    def send(_: int) -> int:
        response = answers.client.post(
            f"{path}/problem", json={"revision": theme["revision"]}
        )
        return response.status_code

    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(send, range(4)))
    assert codes == [201, 409, 409, 409]
    assert len(answers.problems) == 2


def test_make_again(answers: Answers) -> None:
    """
    次の問いの問題を消した後に作り直せ, 前の問題も消えていれば引き継ぐ元が
    無いと伝えることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    done = answers.answer()
    del answers.problems[done["next"]["problem"]]
    theme = answers.call("GET", f"/themes/{done['theme']['id']}")
    assert theme["questions"][1]["problem"]["missing"] is True
    links = answers.call("GET", "/problems")["items"][0]["theme"]
    assert links["next"]["problem"] is None

    path = f"/themes/{theme['id']}/questions/{done['next']['question']}"
    sent = {"revision": theme["revision"]}
    again = answers.call("POST", f"{path}/problem", sent, 201)
    made = again["questions"][1]["problem"]["id"]
    assert answers.problems[made]["source"] == PROBLEM

    # 前提の問いの問題が無ければ, 同じテーマに残っている問題から引き継ぐ
    after = answers.answer(
        made,
        question={"text": NEXT["text"], "kind": "describe"},
        conclusion={"answer": "分かった"},
    )
    last = after["next"]["problem"]
    del answers.problems[made], answers.problems[last]
    path = f"/themes/{theme['id']}/questions/{after['next']['question']}"
    sent = {"revision": after["theme"]["revision"]}
    third = answers.call("POST", f"{path}/problem", sent, 201)
    last = third["questions"][2]["problem"]["id"]
    assert answers.problems[last]["source"] == PROBLEM

    answers.problems.clear()
    sent = {"revision": third["revision"]}
    refused = answers.call("POST", f"{path}/problem", sent, 409)
    assert refused == {"detail": NO_SOURCE}


def test_long_name(answers: Answers) -> None:
    """
    長い問いの問題の名前を, 1 行の決まった字数までにすることを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    text = "長い問い\nの文" * 40
    done = answers.answer(next_question={"text": text, "kind": "usable"})
    name = answers.problems[done["next"]["problem"]]["name"]
    assert len(name) == MAX_PROBLEM_NAME and "\n" not in name
    assert name.endswith("…")
    assert done["theme"]["questions"][1]["text"] == text


def test_detach(answers: Answers) -> None:
    """
    問いかテーマを消すと, 付いていた問題から問いと評価が除かれ, 除けない間は
    消さないことを確かめる関数

    Parameters
    ----------
    answers: Answers
        画面の利用者

    Returns
    ----------
    None
    """
    done = answers.answer()
    theme, made = done["theme"], done["next"]["problem"]
    root = f"/themes/{theme['id']}"
    path = f"{root}/questions/{done['next']['question']}"
    answers.fail = {"write"}
    revision = theme["revision"]
    answers.call("DELETE", f"{path}?revision={revision}", None, 502)
    answers.call("DELETE", f"{root}?revision={revision}", None, 502)
    answers.fail = set()
    assert len(answers.themes()[0]["questions"]) == 2

    # 断られた操作では, 除いたものを書き戻す (答えの前提に使われている問い)
    first = f"{root}/questions/{done['question']}?revision={revision}"
    answers.call("DELETE", first, None, 409)
    assert answers.problems[PROBLEM]["theme"]["id"] == theme["id"]

    left = answers.call("DELETE", f"{path}?revision={revision}")
    assert answers.problems[made]["theme"] is None
    assert answers.problems[PROBLEM]["theme"]["id"] == theme["id"]
    answers.call("DELETE", f"{root}?revision={left['revision']}")
    assert answers.problems[PROBLEM]["theme"] is None
    assert answers.themes() == []


@pytest.mark.parametrize(
    ("changes", "handoff", "goal", "question", "metric", "method"),
    [
        # 数字を答えていない問題は, 困っていることの最初の行
        (
            {"issue.kpi.name": None, "action.what": None},
            {},
            "解約が増えている",
            {
                "text": "「解約」に、作ったモデルを使ってよいか",
                "kind": "usable",
            },
            "人の目で見た良さ",
            "human",
        ),
        # 知るための課題は「どうなっているか」
        (
            {"issue.kind": "learn", "issue.kpi.target": None},
            HANDOFF,
            "月の解約の件数を下げる",
            {"text": "解約が増えている", "kind": "describe"},
            "roc_auc",
            "fixed",
        ),
        # 機械学習を使わないと決めた問題
        (
            {"ml.use": False, "issue.kpi.better": "higher"},
            {},
            "月の解約の件数を 1,340 件 / 月まで上げる",
            {
                "text": (
                    "引き止めの連絡をする会員を決めるのに、機械学習は必要か"
                ),
                "kind": "describe",
            },
            "月の解約の件数",
            "human",
        ),
        # 後の時期で確かめる分け方と, 自分で決めた指標
        (
            {"issue.kpi.unit": None, "issue.kpi.target": 0.5},
            {
                "data": {**HANDOFF["data"], "split": "time"},
                "training": {
                    "metric": "other",
                    "other": {"name": "費用", "better": "lower"},
                },
            },
            "月の解約の件数を 0.5まで下げる",
            {
                "text": (
                    "引き止めの連絡をする会員を決めるのに、"
                    "作ったモデルを使ってよいか"
                ),
                "kind": "usable",
            },
            "費用",
            "moving",
        ),
        # 良い向きに答えていなければ, 上げるか下げるかを書かない
        (
            {"issue.kpi.better": None, "action.what": None},
            HANDOFF,
            "月の解約の件数を 1,340 件 / 月にする",
            {
                "text": "「解約」に、作ったモデルを使ってよいか",
                "kind": "usable",
            },
            "roc_auc",
            "fixed",
        ),
        # 正解の無い生成は, 指標とデータがあっても人の目で確かめる
        (
            {"issue.kpi.better": None, "issue.kpi.target": None},
            {
                **HANDOFF,
                "part": {"role": "generate", "target_kind": "image"},
            },
            "月の解約の件数を良くする",
            {
                "text": (
                    "引き止めの連絡をする会員を決めるのに、"
                    "作ったモデルを使ってよいか"
                ),
                "kind": "usable",
            },
            "月の解約の件数",
            "human",
        ),
        # 正解と比べられる文の生成は, 指標で測る
        (
            {},
            {**HANDOFF, "part": {"role": "generate", "target_kind": "text"}},
            "月の解約の件数を 1,340 件 / 月まで下げる",
            {
                "text": (
                    "引き止めの連絡をする会員を決めるのに、"
                    "作ったモデルを使ってよいか"
                ),
                "kind": "usable",
            },
            "roc_auc",
            "fixed",
        ),
    ],
)
def test_drafts(
    changes: dict[str, Any],
    handoff: dict[str, Any],
    goal: str,
    question: dict[str, str],
    metric: str,
    method: str,
) -> None:
    """
    問題の設定の違いに合わせて, 下書きの文と測り方が変わることを確かめる関数

    Parameters
    ----------
    changes: dict[str, Any]
        問題の設定の答えの上書き
    handoff: dict[str, Any]
        受け渡しの値
    goal: str
        目指すことの下書き
    question: dict[str, str]
        問いの下書き
    metric: str
        測る項目の名前
    method: str
        測り方

    Returns
    ----------
    None
    """
    items = {**ANSWERS, **changes}
    # 段に分けた問題では, 最後の段の受け渡しを使う
    view = {
        "name": "解約",
        "questions": [
            {"id": key, "value": value} for key, value in items.items()
        ],
        "handoff": None,
        "parts": [{"handoff": {"training": {}}}, {"handoff": handoff}],
    }
    settings = read_settings(view)
    assert goal_draft(settings) == goal
    drafted = question_draft(settings)
    assert drafted["kind"] == question["kind"]
    assert drafted["texts"][question["kind"]] == question["text"]
    evaluation = evaluation_draft(settings)
    assert evaluation["metric"]["name"] == metric
    assert evaluation["method"] == method


def test_draft_edges() -> None:
    """
    段階の応答に無い項目や違う形の値があっても, 下書きを作れることを確かめる
    関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    empty = read_settings({"name": "名前だけ"})
    assert goal_draft(empty) == "名前だけ"
    assert evaluation_draft(empty)["method"] == "human"
    assert answer_draft(empty, None) == ""
    odd = read_settings(
        {
            "name": "場所が数",
            "handoff": {
                "data": {"source": {"source": "x", "options": {"a": [{1}]}}},
                "training": {"metric": "loss"},
            },
        }
    )
    assert evaluation_draft(odd)["data"] is None
    stopped = read_settings(
        {
            "name": "x",
            "questions": [
                {"id": "ml.use", "value": False},
                {"id": "ml.reason", "value": "表で足りる。"},
            ],
        }
    )
    assert answer_draft(stopped, None) == "必要ない。表で足りる。"

    assert limit_drafts({"brief": None, "x": {"notes": [1, " "]}}) == []
    long = {"decision": {"notes": ["あ" * (MAX_TEXT_CHARS + 1)]}}
    assert len(limit_drafts(long)[0]) == MAX_TEXT_CHARS


def test_shell_answer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    本物の問題の設定の段階で, 答えの確定から次の問いの問題までが通り, 前の
    問題の答えが引き継がれ, 問いと評価が問題のファイルに残ることを確かめる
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
    client = TestClient(build_app(tmp_path, monkeypatch, None))
    shell = {"x-studio-token": TOKEN}

    def call(method: str, path: str, body: Any = None) -> Any:
        response = client.request(
            method, f"/api{path}", json=body, headers=shell
        )
        assert response.status_code in (200, 201), response.text
        return response.json()

    problem = call("POST", "/problem/problems", {"name": "解約"})["id"]
    seen = call("GET", f"/studio/problems/{problem}/answer")
    assert seen["result"] is None and seen["draft"]["evidence"] == []
    done = call(
        "POST",
        f"/studio/problems/{problem}/answer",
        {
            "goal": "解約を減らす",
            "evaluation": seen["draft"]["evaluation"],
            "question": {"text": "誰が解約するか", "kind": "describe"},
            "conclusion": {"answer": "問い合わせの多い会員"},
            "next_question": {
                "text": "なぜ問い合わせるか",
                "kind": "describe",
            },
        },
    )
    assert done["failure"] is None
    made = done["next"]["problem"]
    listed = call("GET", "/studio/problems")["items"]
    assert {item["id"]: item["theme"]["order"] for item in listed} == {
        problem: 1,
        made: 2,
    }
    for item in (problem, made):
        content = call("GET", f"/problem/problems/{item}")
        assert content["name"] in ("解約", "なぜ問い合わせるか")
        file = next((tmp_path / "home").rglob(f"{item}/problem.yaml"))
        assert done["theme"]["id"] in file.read_text(encoding="utf-8")


# 日ごとの売れた数を 1 日先まで予測する問題の答え (答える順)
FORECAST: list[tuple[str, Any]] = [
    ("issue.owner", "店長"),
    ("issue.pain", "仕入れが余る"),
    ("issue.current", "勘で決める"),
    ("issue.kpi.name", "捨てた数"),
    ("issue.kpi.unit", "個"),
    ("issue.kpi.better", "lower"),
    (
        "decomposition",
        [{"cause": "売れる数が分からない", "lever": "予測する", "ml": True}],
    ),
    ("action.what", "仕入れる数"),
    ("action.who", "店長"),
    ("action.when", "前の日の夜"),
    ("ml.use", True),
    ("ml.parts.0.role", "predict"),
    ("ml.parts.0.unit", "window"),
    ("ml.parts.0.output", "value"),
    ("ml.parts.0.target.source", "column"),
    ("ml.parts.0.method", "scratch"),
    ("ml.parts.0.target.kind", "column"),
    ("ml.parts.0.what", "次の日に売れる数"),
    ("ml.parts.0.task", "forecasting"),
    ("ml.parts.0.target.column", "sales"),
    ("ml.parts.0.time_column", "date"),
    ("ml.parts.0.available_lag", 1),
    ("ml.parts.0.horizon", 1),
    ("ml.parts.0.horizon_mode", "point"),
    ("ml.parts.0.baseline", "前の日と同じと答える"),
    ("information.known", ["date"]),
    ("action.decision", {"type": "none"}),
    ("ml.parts.0.evaluation.metric", "mae"),
    ("verification.success", "前の日と同じと答えるより誤差が小さい"),
]


def test_shell_recipe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    本物の段階で, 1 つ目の問題で直したラグ幅と分割の割合が, 気温の列を足した次の
    問いの問題の分析の始まりにも入り, 引き継いだことを伝えることを確かめる関数

    引き継がないと, 気温を足した効き目を見たいのに, ラグ幅の違いも一緒に比べて, 逆
    の答えが出る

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
    client = TestClient(build_app(tmp_path, monkeypatch, None))
    headers = {"x-studio-token": TOKEN}

    def call(method: str, path: str, body: Any = None) -> Any:
        response = client.request(
            method, f"/api{path}", json=body, headers=headers
        )
        assert response.status_code in (200, 201), response.text
        return response.json()

    def attach(problem: str, columns: list[str]) -> None:
        # 200 日分の表. 気温は, 売れた数の後に続く列
        dates = [
            (date(2026, 1, 1) + timedelta(days=day)).isoformat()
            for day in range(200)
        ]
        rows = [
            [day, str(20 + place % 7), str(10 + place % 13)]
            for place, day in enumerate(dates)
        ]
        table = [",".join(columns)] + [
            ",".join(row[: len(columns)]) for row in rows
        ]
        file = tmp_path / f"{columns[-1]}.csv"
        file.write_text("\n".join(table) + "\n", encoding="utf-8")
        call("POST", f"/problem/problems/{problem}/data", {"path": str(file)})

    def begin(problem: str) -> tuple[str, dict[str, Any]]:
        owned = call("GET", f"/problem/problems/{problem}/owned")
        sent = {"path": owned["problem_file"]}
        started = call("POST", "/data/problems/start", sent)
        path = f"/data/sources/{started['source']['id']}/recipe"
        return path, {**call("GET", path), "notes": started["notes"]}

    problem = call("POST", "/problem/problems", {"name": "売れる数"})["id"]
    attach(problem, ["date", "sales"])
    answers = f"/problem/problems/{problem}/answers"
    for key, value in FORECAST:
        call("PUT", answers, {"id": key, "value": value})
    path, recipe = begin(problem)
    notes = recipe.pop("notes")
    assert not [note for note in notes if "引き継ぎました" in note]
    drafted = next(step for step in recipe["steps"] if step["op"] == "lag")
    assert drafted["lags"] == [1]
    drafted["lags"] = [1, 7, 14]
    recipe["split"]["test"] = 0.3
    call("PUT", path, {"recipe": recipe})

    seen = call("GET", f"/studio/problems/{problem}/answer")
    done = call(
        "POST",
        f"/studio/problems/{problem}/answer",
        {
            "goal": "捨てる数を減らす",
            "evaluation": seen["draft"]["evaluation"],
            "question": {"text": "何個売れるか", "kind": "describe"},
            "conclusion": {"answer": "曜日で決まる"},
            "next_question": {
                "text": "気温を足すと良くなるか",
                "kind": "describe",
            },
        },
    )
    assert done["failure"] is None
    made = done["next"]["problem"]
    attach(made, ["date", "sales", "temperature"])
    answers = f"/problem/problems/{made}/answers"
    known = ["date", "temperature"]
    call("PUT", answers, {"id": "information.known", "value": known})
    # 成功の基準は問いごとに違うので, 次の問題でもう一度答える
    success = "前のモデルより誤差が小さい"
    call("PUT", answers, {"id": "verification.success", "value": success})

    _, carried = begin(made)
    notes = carried.pop("notes")
    lag = next(step for step in carried["steps"] if step["op"] == "lag")
    assert lag["lags"] == [1, 7, 14] and carried["split"]["test"] == 0.3
    assert "前の問題「売れる数」の手順を引き継ぎました。" in notes
    assert carried["steps"] == recipe["steps"]
