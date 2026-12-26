import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from ml_quest.problem import content_version
from test_mobile import MOBILE_TOKEN, TOKEN, build_app

from ml_studio.studio import create_studio_api
from ml_studio.theme_api import MISSING_ATTACHED, MISSING_EVIDENCE
from ml_studio.theme_records import METHOD_NAMES
from ml_studio.theme_store import (
    BROKEN_THEME,
    CHANGED_VERSIONS,
    MISSING_EVALUATION,
    MISSING_QUESTION,
    MISSING_THEME,
    UNSAVED,
)

# 問題の設定の段階にある 2 つの問題
PROBLEM = "0123456789ab"
OTHER = "ba9876543210"

# テストの評価
EVALUATION = {
    "name": "店ごとの 4 週間",
    "metric": {"name": "order_cost", "better": "lower"},
    "guards": [{"name": "欠品の割合", "better": "lower", "line": 0.05}],
    "method": "fixed",
    "data": {"source": "orders/test.csv"},
}

# データの場所だけを変えた評価 (バージョンが変わる)
MOVED = {**EVALUATION, "data": {"source": "orders/october.csv"}}


class Themes:
    """テーマの API の利用者と, 問題の設定の段階の代わり"""

    def __init__(self, directory: Path):
        # 保存場所, 今ある問題 (識別子から名前), 段階が答えるか
        self.directory = directory
        self.problems = {PROBLEM: "需要の予測", OTHER: "発注の量"}
        self.down = False
        stage = FastAPI()

        @stage.get("/problems")
        def problems() -> list[dict[str, Any]]:
            if self.down:
                raise HTTPException(500, "答えない段階")
            return [
                {"id": key, "name": name}
                for key, name in self.problems.items()
            ]

        self.client = TestClient(
            create_studio_api({"problem": stage}, themes_dir=directory)
        )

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
            /themes の後のパス
        body: Any = None
            送る JSON
        status: int = 200
            返るはずの状態の数

        Returns
        ----------
        found: Any
            応答の JSON
        """
        response = self.client.request(method, f"/themes{path}", json=body)
        assert response.status_code == status, response.text
        found = response.json()

        return found

    def start(self) -> dict[str, Any]:
        """
        評価が 1 つあるテーマを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        theme: dict[str, Any]
            テーマ
        """
        theme = self.call("POST", "", {"goal": "廃棄を減らす"}, 201)
        theme = self.call(
            "POST", f"/{theme['id']}/evaluations", EVALUATION, 201
        )

        return dict(theme)

    def ask(
        self,
        theme: dict[str, Any],
        sentence: str,
        status: int = 201,
        **extra: Any,
    ) -> dict[str, Any]:
        """
        「どうなっているか」の問いを足す関数

        Parameters
        ----------
        theme: dict[str, Any]
            テーマ
        sentence: str
            問いの文
        status: int = 201
            返るはずの状態の数
        **extra: Any
            上書きする項目

        Returns
        ----------
        body: dict[str, Any]
            足したテーマか, 断った応答
        """
        body = self.call(
            "POST",
            f"/{theme['id']}/questions",
            {
                "text": sentence,
                "kind": "describe",
                "evaluation": theme["evaluations"][0]["id"],
                **extra,
            },
            status,
        )

        return dict(body)

    def confirm(
        self,
        theme: dict[str, Any],
        index: int,
        status: int = 201,
        **extra: Any,
    ) -> dict[str, Any]:
        """
        問いの結論を, 今のバージョンで確定する関数

        Parameters
        ----------
        theme: dict[str, Any]
            テーマ
        index: int
            問いの番号 (0 から)
        status: int = 201
            返るはずの状態の数
        **extra: Any
            上書きする項目

        Returns
        ----------
        body: dict[str, Any]
            確定したテーマか, 断った応答
        """
        question = self.read(theme)["questions"][index]
        body = self.call(
            "POST",
            f"/{theme['id']}/questions/{question['id']}/conclusions",
            {
                "answer": "分かったこと",
                "versions": question["versions"],
                **extra,
            },
            status,
        )

        return dict(body)

    def read(self, theme: dict[str, Any]) -> dict[str, Any]:
        """
        テーマを読み直す関数

        Parameters
        ----------
        theme: dict[str, Any]
            テーマ

        Returns
        ----------
        found: dict[str, Any]
            今のテーマ
        """
        found = self.call("GET", f"/{theme['id']}")

        return dict(found)

    def file(self, theme: dict[str, Any]) -> Path:
        """
        テーマのファイルの場所を返す関数

        Parameters
        ----------
        theme: dict[str, Any]
            テーマ

        Returns
        ----------
        path: Path
            theme.yaml の場所
        """
        path: Path = self.directory / theme["id"] / "theme.yaml"

        return path


@pytest.fixture
def themes(tmp_path: Path) -> Themes:
    """
    一時ディレクトリを保存場所にした, テーマの API の利用者を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    themes: Themes
        利用者
    """
    themes = Themes(tmp_path / "studio" / "themes")

    return themes


def question_body(question: dict[str, Any], **extra: Any) -> dict[str, Any]:
    """
    API が返した問いから, 問いを直すときに送る内容を作る関数

    Parameters
    ----------
    question: dict[str, Any]
        API が返した問い
    **extra: Any
        上書きする項目

    Returns
    ----------
    body: dict[str, Any]
        送る内容
    """
    keys = ("text", "kind", "evaluation", "line", "margin", "compare")
    problem = question["problem"]
    body = {
        **{key: question[key] for key in keys},
        "problem": problem["id"] if problem else None,
        "premises": [item["question"] for item in question["premises"]],
        **extra,
    }

    return body


def marks(theme: dict[str, Any]) -> list[list[str]]:
    """
    問いごとの見直しの印の種類を並べる関数

    Parameters
    ----------
    theme: dict[str, Any]
        テーマ

    Returns
    ----------
    found: list[list[str]]
        問いの順の, 印の target の並び
    """
    found = [
        [mark["target"] for mark in question["marks"]]
        for question in theme["questions"]
    ]

    return found


def test_empty(themes: Themes) -> None:
    """
    テーマが 1 つも無ければ空の一覧を返し, 読むだけでは保存場所を作らない
    ことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    assert themes.call("GET", "") == {"items": []}
    assert not themes.directory.exists()


def test_theme_edit(themes: Themes) -> None:
    """
    テーマを作り, 直し, 消せることと, 一覧が更新の新しい順になることを
    確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    first = themes.call(
        "POST", "", {"goal": " 廃棄を減らす ", "scope": " "}, 201
    )
    assert first["goal"] == "廃棄を減らす" and first["scope"] is None
    assert first["evaluations"] == [] and first["questions"] == []
    second = themes.call("POST", "", {"goal": "欠品を減らす"}, 201)

    # 時刻は秒までなので, 片方のファイルの更新の時刻を先の日付にして比べる
    path = themes.file(first)
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["updated_at"] = "2099-01-01T00:00:00+09:00"
    path.write_text(yaml.safe_dump(record), encoding="utf-8")
    items = themes.call("GET", "")["items"]
    assert [item["id"] for item in items] == [first["id"], second["id"]]

    edited = themes.call(
        "PUT", f"/{second['id']}", {"goal": "欠品を無くす", "scope": "10 店"}
    )
    assert edited["goal"] == "欠品を無くす" and edited["scope"] == "10 店"
    assert themes.read(second) == edited

    assert themes.call("DELETE", f"/{first['id']}") == {"id": first["id"]}
    assert themes.call("GET", f"/{first['id']}", status=404) == {
        "detail": MISSING_THEME
    }
    assert [path.name for path in themes.directory.iterdir()] == [second["id"]]


def test_same_content_not_written(themes: Themes) -> None:
    """
    中身の変わらない直しでは, ファイルを書き換えないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    before = themes.file(theme).stat().st_mtime_ns
    themes.call("PUT", f"/{theme['id']}", {"goal": theme["goal"]})
    evaluation = theme["evaluations"][0]["id"]
    themes.call("PUT", f"/{theme['id']}/evaluations/{evaluation}", EVALUATION)
    assert themes.file(theme).stat().st_mtime_ns == before


def test_review_flow(themes: Themes) -> None:
    """
    評価を変えると結論のある問いに印が付き, 「このままでよい」で消え, もう
    一度変えるとまた付くことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    theme = themes.ask(
        theme,
        "この予測を発注に使ってよいか",
        kind="usable",
        line=0.8,
        compare=["今のやり方"],
        problem=PROBLEM,
    )
    theme = themes.confirm(
        theme,
        0,
        answer="使ってよい。損が今のやり方より 2 割少ない",
        verdict="good",
        evidence=[
            {
                "kind": "result",
                "id": "result-1",
                "problem": PROBLEM,
                "text": "損 0.78 (幅 0.75〜0.79)",
            }
        ],
        limits=["新しい店では確かめていない"],
        next="この答えを前提に次の問いへ進む",
    )
    assert marks(theme) == [[]]
    root = f"/{theme['id']}"
    evaluation = f"{root}/evaluations/{theme['evaluations'][0]['id']}"
    first = theme["evaluations"][0]["version"]

    # 名前だけの直しでは, バージョンも印も変わらない
    renamed = themes.call("PUT", evaluation, {**EVALUATION, "name": "別の名"})
    assert renamed["evaluations"][0]["version"] == first
    assert marks(renamed) == [[]]

    # 測り方の中身を変えると印が付く
    theme = themes.call("PUT", evaluation, MOVED)
    assert theme["evaluations"][0]["version"] != first
    question = theme["questions"][0]
    assert question["marks"] == [
        {"target": "evaluation", "id": theme["evaluations"][0]["id"]}
    ]
    assert question["conclusions"][0]["versions"]["evaluation"] == {
        "id": theme["evaluations"][0]["id"],
        "version": first,
    }

    # 「このままでよい」で消え, 記録するのは選んだこととバージョンだけ
    keep = f"{root}/questions/{question['id']}/kept"
    kept = themes.call("POST", keep, {"versions": question["versions"]})
    assert marks(kept) == [[]]
    saved = yaml.safe_load(themes.file(theme).read_text(encoding="utf-8"))
    assert set(saved["questions"][0]["kept"]) == {"versions", "kept_at"}
    assert saved["questions"][0]["kept"]["versions"] == question["versions"]
    assert "marks" not in themes.file(theme).read_text(encoding="utf-8")

    # 印が無いときの「このままでよい」は何も書かない
    before = themes.file(theme).read_bytes()
    themes.call("POST", keep, {"versions": question["versions"]})
    assert themes.file(theme).read_bytes() == before

    # もう一度変えるとまた付き, 確定したときの中身に戻すと消える
    again = themes.call("PUT", evaluation, {**EVALUATION, "method": "moving"})
    assert marks(again) == [["evaluation"]]
    assert marks(themes.call("PUT", evaluation, EVALUATION)) == [[]]


def test_kept_only_for_its_conclusion(themes: Themes) -> None:
    """
    前の結論についての「このままでよい」が, 確定し直した後の結論には効かない
    ことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.confirm(themes.ask(themes.start(), "損はいくらか"), 0)
    root = f"/{theme['id']}"
    evaluation = f"{root}/evaluations/{theme['evaluations'][0]['id']}"
    question = themes.call("PUT", evaluation, MOVED)["questions"][0]
    themes.call(
        "POST",
        f"{root}/questions/{question['id']}/kept",
        {"versions": question["versions"]},
    )
    themes.call("PUT", evaluation, EVALUATION)
    theme = themes.confirm(theme, 0)
    assert theme["questions"][0]["kept"] is None
    assert marks(themes.call("PUT", evaluation, MOVED)) == [["evaluation"]]


def test_mark_direct_premise_only(themes: Themes) -> None:
    """
    前提の結論が変わったときに直接の前提にした問いだけに印が付き, その先の
    問いには手前の結論が変わるまで付かないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    for index, name in enumerate(("1 つ目", "2 つ目", "3 つ目")):
        premises = [item["id"] for item in theme["questions"][-1:]]
        theme = themes.ask(theme, name, premises=premises)
        theme = themes.confirm(theme, index)
    ids = [item["id"] for item in theme["questions"]]
    assert marks(theme) == [[], [], []]

    theme = themes.confirm(theme, 0, answer="別の答え")
    assert marks(theme) == [[], ["premise"], []]
    assert theme["questions"][1]["marks"][0]["id"] == ids[0]

    # 手前の問いが「このままでよい」なら, その先には付かないまま
    keep = f"/{theme['id']}/questions/{ids[1]}/kept"
    versions = theme["questions"][1]["versions"]
    assert versions["premises"] == [{"question": ids[0], "conclusion": 2}]
    assert marks(themes.call("POST", keep, {"versions": versions})) == [
        [],
        [],
        [],
    ]

    # 手前の問いの答えが変わると, その先に付く
    theme = themes.confirm(theme, 1)
    assert marks(theme) == [[], [], []]
    theme = themes.confirm(theme, 1, answer="別の答え")
    assert marks(theme) == [[], [], ["premise"]]


def test_mark_open_question(themes: Themes) -> None:
    """
    結論の無い問いは, 評価が変わっても印が付かず, 前提の結論が変わると付いて,
    問いの文を直しても消えないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.confirm(themes.ask(themes.start(), "1 つ目"), 0)
    first = theme["questions"][0]["id"]
    theme = themes.ask(theme, "2 つ目", premises=[first, first])
    assert theme["questions"][1]["premises"] == [
        {"question": first, "conclusion": 1}
    ]
    root = f"/{theme['id']}"
    evaluation = f"{root}/evaluations/{theme['evaluations'][0]['id']}"
    changed = themes.call("PUT", evaluation, MOVED)
    assert marks(changed) == [["evaluation"], []]
    theme = themes.confirm(theme, 0, answer="別の答え")
    assert marks(theme) == [[], ["premise"]]

    question = theme["questions"][1]
    theme = themes.call(
        "PUT",
        f"{root}/questions/{question['id']}",
        question_body(question, text="直した文"),
    )
    assert theme["questions"][1]["text"] == "直した文"
    assert marks(theme) == [[], ["premise"]]

    # 印が付いたまま確定した結論は, 見ていた今の前提に基づく
    theme = themes.confirm(theme, 1)
    assert marks(theme) == [[], []]


def test_mark_new_premise_and_evaluation(themes: Themes) -> None:
    """
    結論のある問いに, 前提を足すか別の評価に替えると印が付くことを確かめる
    関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    theme = themes.call(
        "POST",
        f"/{theme['id']}/evaluations",
        {**EVALUATION, "name": "もう 1 つ"},
        201,
    )
    for index, name in enumerate(("1 つ目", "2 つ目")):
        theme = themes.confirm(themes.ask(theme, name), index)
    first, second = theme["questions"]
    path = f"/{theme['id']}/questions/{second['id']}"
    added = themes.call(
        "PUT", path, question_body(second, premises=[first["id"]])
    )
    assert marks(added) == [[], ["premise"]]
    other = theme["evaluations"][1]["id"]
    swapped = themes.call("PUT", path, question_body(second, evaluation=other))
    assert marks(swapped) == [[], ["evaluation"]]


def test_mark_same_answer(themes: Themes) -> None:
    """
    前提の結論を確定し直しても, 根拠と次にすることだけの違いなら次の問いに
    印が付かず, 答えの値か限界が変わると付いて, 元に戻すと消えることを
    確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "1 つ目", kind="usable")
    same: dict[str, Any] = {
        "answer": "使ってよい",
        "verdict": "good",
        "limits": ["10 店だけ"],
    }
    theme = themes.confirm(theme, 0, **same)
    first = theme["questions"][0]["id"]
    theme = themes.ask(theme, "2 つ目", premises=[first])
    theme = themes.confirm(theme, 1)
    theme = themes.ask(theme, "3 つ目", premises=[first])

    evidence = [{"kind": "result", "id": "result-2", "problem": PROBLEM}]
    theme = themes.confirm(
        theme, 0, **same, evidence=evidence, next="別のこと"
    )
    assert theme["questions"][0]["conclusions"][-1]["version"] == 2
    assert marks(theme) == [[], [], []]

    # 結論のある問いにも, まだ無い問いにも付く
    for extra in (
        {"limits": ["首都圏だけ"]},
        {"verdict": "unclear"},
        {"answer": "条件が合えば使ってよい"},
    ):
        theme = themes.confirm(theme, 0, **{**same, **extra})
        assert marks(theme) == [[], ["premise"], ["premise"]]
        theme = themes.confirm(theme, 0, **same)
        assert marks(theme) == [[], [], []]


@pytest.mark.parametrize(
    "change",
    [
        {"line": 0.9},
        {"line": None},
        {"margin": 0.05},
        {"compare": ["方策 A", "方策 C"]},
    ],
)
def test_mark_own_question(themes: Themes, change: dict[str, Any]) -> None:
    """
    線, 気にしない差の範囲, 比べるものを変えるとその問い自身だけに印が付き,
    「このままでよい」で消え, 文と比べるものの順だけの変更では付かないことを
    確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    change: dict[str, Any]
        変える項目

    Returns
    ----------
    None
    """
    theme = themes.ask(
        themes.start(),
        "どちらの方策にするか",
        kind="choose",
        line=0.8,
        margin=0.01,
        compare=["方策 A", "方策 B"],
    )
    path = f"/{theme['id']}/questions/{theme['questions'][0]['id']}"

    # 結論を確定する前は, 変えても印は付かない
    question = theme["questions"][0]
    assert marks(
        themes.call("PUT", path, question_body(question, **change))
    ) == [[]]
    themes.call("PUT", path, question_body(question))
    theme = themes.confirm(theme, 0)
    theme = themes.ask(theme, "次の問い", premises=[question["id"]])
    theme = themes.confirm(theme, 1)

    same = {"text": "直した文", "compare": ["方策 B", "方策 A"]}
    edited = themes.call("PUT", path, question_body(question, **same))
    assert marks(edited) == [[], []]

    edited = themes.call("PUT", path, question_body(question, **change))
    assert marks(edited) == [["question"], []]
    assert edited["questions"][0]["marks"][0]["id"] == question["id"]

    # 変える前のバージョンでは, 確定も「このままでよい」も断る
    old = {"versions": theme["questions"][0]["versions"]}
    refused = themes.call("POST", f"{path}/kept", old, 409)
    assert refused == {"detail": CHANGED_VERSIONS}
    now = {"versions": edited["questions"][0]["versions"]}
    assert marks(themes.call("POST", f"{path}/kept", now)) == [[], []]
    again = themes.call(
        "PUT", path, question_body(question, line=0.7, margin=0.3)
    )
    assert marks(again) == [["question"], []]
    assert marks(themes.call("PUT", path, question_body(question))) == [[], []]


def test_basis(themes: Themes) -> None:
    """
    確定したときの問いと評価の中身が結論に残り, 後で直しても変わらず, 人が
    送る中身では書き換えられないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(
        themes.start(),
        "どちらの方策にするか",
        kind="choose",
        line=0.8,
        margin=0.01,
        compare=["方策 A", "方策 B"],
    )
    refused = themes.confirm(theme, 0, 422, basis={})
    assert refused == {"detail": "basis という項目は使えません。"}
    theme = themes.confirm(theme, 0)
    evaluation = theme["evaluations"][0]
    question = theme["questions"][0]
    basis = question["conclusions"][0]["basis"]
    assert basis["question"] == {
        "text": "どちらの方策にするか",
        "line": 0.8,
        "margin": 0.01,
        "compare": ["方策 A", "方策 B"],
    }
    assert {**basis["evaluation"], "version": evaluation["version"]} == (
        evaluation
    )

    root = f"/{theme['id']}"
    themes.call(
        "PUT",
        f"{root}/evaluations/{evaluation['id']}",
        {**MOVED, "name": "別の名前"},
    )
    theme = themes.call(
        "PUT",
        f"{root}/questions/{question['id']}",
        question_body(question, text="直した文", line=0.9),
    )
    assert theme["questions"][0]["conclusions"][0]["basis"] == basis
    second = themes.confirm(theme, 0)["questions"][0]["conclusions"][1]
    assert second["basis"]["question"]["line"] == 0.9
    assert second["basis"]["evaluation"]["data"] == {
        "source": "orders/october.csv",
        "loader": None,
        "options": None,
    }


def test_evaluation_data(themes: Themes) -> None:
    """
    データの読み方をそのまま記録し, 環境と人の目の評価にはデータが無くても
    よく, 読み方を変えると評価のバージョンが変わることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    root = f"/{theme['id']}/evaluations"
    path = f"{root}/{theme['evaluations'][0]['id']}"
    data = {
        "source": "orders/test.tsv",
        "loader": "csv",
        "options": {"sep": "\t", "skip": [1, 2], "2026-01-01": True},
    }
    changed = themes.call("PUT", path, {**EVALUATION, "data": data})
    found = themes.read(theme)["evaluations"][0]
    assert found == changed["evaluations"][0]
    assert found["data"] == data
    assert found["version"] != theme["evaluations"][0]["version"]
    for method in ("environment", "human"):
        body = {**EVALUATION, "method": method}
        del body["data"]
        added = themes.call("POST", root, body, 201)
        assert added["evaluations"][-1]["data"] is None


def test_conclusions_kept(themes: Themes) -> None:
    """
    確定し直しても前の結論が残り, 問いを直す API では結論を書き換えられない
    ことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "損はいくらか")
    theme = themes.confirm(theme, 0, answer="100 円")
    first = theme["questions"][0]["conclusions"][0]
    assert first["version"] == 1 and first["confirmed_at"]
    theme = themes.confirm(theme, 0, answer="90 円")
    found = theme["questions"][0]["conclusions"]
    assert found[0] == first
    assert [item["answer"] for item in found] == ["100 円", "90 円"]
    assert [item["version"] for item in found] == [1, 2]

    question = theme["questions"][0]
    path = f"/{theme['id']}/questions/{question['id']}"
    refused = themes.call(
        "PUT", path, question_body(question, conclusions=[]), 422
    )
    assert refused == {"detail": "conclusions という項目は使えません。"}
    edited = themes.call("PUT", path, question_body(question, text="別の文"))
    assert edited["questions"][0]["conclusions"] == found

    # 問い方で答えの形が決まるので, 結論のある問いの問い方は変えない
    refused = themes.call(
        "PUT", path, question_body(question, kind="usable"), 409
    )
    assert "問い方は変えられません" in refused["detail"]


def test_stale_versions_refused(themes: Themes) -> None:
    """
    見ている間に評価が変わったら, 結論の確定も「このままでよい」も断ることを
    確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.confirm(themes.ask(themes.start(), "損はいくらか"), 0)
    question = theme["questions"][0]
    root = f"/{theme['id']}"
    themes.call(
        "PUT",
        f"{root}/evaluations/{theme['evaluations'][0]['id']}",
        MOVED,
    )
    old = {"versions": question["versions"]}
    path = f"{root}/questions/{question['id']}"
    refused = {"detail": CHANGED_VERSIONS}
    assert themes.call("POST", f"{path}/kept", old, 409) == refused
    body = {"answer": "同じ", **old}
    assert themes.call("POST", f"{path}/conclusions", body, 409) == refused
    found = themes.read(theme)["questions"][0]
    assert len(found["conclusions"]) == 1 and found["kept"] is None


def test_premise_loop_refused(themes: Themes) -> None:
    """
    前提が輪になる組み合わせと, 結論の無い問いや無い問いを前提にすることを
    断るのを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "1 つ目")
    first = theme["questions"][0]["id"]
    refused = themes.ask(theme, "2 つ目", 409, premises=[first])
    assert "「1 つ目」はまだ結論を確定していない" in refused["detail"]
    refused = themes.ask(theme, "2 つ目", 400, premises=["0" * 12])
    assert refused == {"detail": "前提に選んだ問いがテーマにありません。"}

    theme = themes.confirm(theme, 0)
    for index, name in enumerate(("2 つ目", "3 つ目"), start=1):
        last = theme["questions"][-1]["id"]
        theme = themes.ask(theme, name, premises=[last])
        theme = themes.confirm(theme, index)
    question = theme["questions"][0]
    before = themes.file(theme).read_bytes()
    # 自分, すぐ次の問い, 2 つ先の問い
    for item in theme["questions"]:
        refused = themes.call(
            "PUT",
            f"/{theme['id']}/questions/{first}",
            question_body(question, premises=[item["id"]]),
            409,
        )
        assert "輪になります" in refused["detail"]
    assert themes.file(theme).read_bytes() == before


def test_problem_only_once(themes: Themes) -> None:
    """
    1 つの問題を, 同じテーマの別の問いにも別のテーマの問いにも付けられず,
    外せば付けられることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "1 つ目", problem=PROBLEM)
    question = theme["questions"][0]
    assert question["problem"] == {
        "id": PROBLEM,
        "name": "需要の予測",
        "missing": False,
    }
    refused = themes.ask(theme, "2 つ目", 409, problem=PROBLEM)
    assert "「廃棄を減らす」の問い「1 つ目」" in refused["detail"]
    other = themes.start()
    themes.ask(other, "別のテーマの問い", 409, problem=PROBLEM)
    other = themes.ask(other, "別のテーマの問い")
    path = f"/{other['id']}/questions/{other['questions'][0]['id']}"
    body = question_body(other["questions"][0], problem=PROBLEM)
    themes.call("PUT", path, body, 409)

    # 付いている問いは, 付けたまま直せる. 外すとほかの問いに付けられる
    mine = f"/{theme['id']}/questions/{question['id']}"
    themes.call("PUT", mine, question_body(question, text="直した文"))
    themes.call("PUT", mine, question_body(question, problem=None))
    found = themes.call("PUT", path, body)
    assert found["questions"][0]["problem"]["id"] == PROBLEM

    # 一覧に無い問題は付けられない
    refused = themes.ask(theme, "3 つ目", 400, problem="ffffffffffff")
    assert refused == {"detail": MISSING_ATTACHED}


def test_problem_deleted(themes: Themes) -> None:
    """
    付いている問題と根拠の問題が消えても, テーマと結論が読めて, 無くなった
    ことが分かり, 問いも直せることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "1 つ目", problem=PROBLEM)
    evidence = {"kind": "experiment", "id": "job-1", "problem": PROBLEM}
    theme = themes.confirm(theme, 0, evidence=[evidence])
    saved = themes.file(theme).read_bytes()
    del themes.problems[PROBLEM]
    gone = {"id": PROBLEM, "name": None, "missing": True}
    question = themes.read(theme)["questions"][0]
    assert question["problem"] == gone
    assert question["conclusions"][0]["evidence"][0]["problem"] == gone
    assert question["conclusions"][0]["answer"] == "分かったこと"
    assert themes.call("GET", "")["items"][0]["questions"][0] == question
    assert themes.file(theme).read_bytes() == saved

    edited = themes.call(
        "PUT",
        f"/{theme['id']}/questions/{question['id']}",
        question_body(question, text="直した文"),
    )
    assert edited["questions"][0]["problem"] == gone
    refused = themes.confirm(theme, 0, 400, evidence=[evidence])
    assert refused == {"detail": MISSING_EVIDENCE}


def test_problem_stage_down(themes: Themes) -> None:
    """
    問題の設定の段階が答えなくてもテーマは読めて, 問題の有無だけが分からない
    ままになり, 問題を付ける操作は断ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "1 つ目", problem=PROBLEM)
    themes.down = True
    assert themes.read(theme)["questions"][0]["problem"] == {
        "id": PROBLEM,
        "name": None,
        "missing": None,
    }
    refused = themes.ask(theme, "2 つ目", 502, problem=OTHER)
    assert "問題の設定の段階が応答しません" in refused["detail"]
    # 問題に触らない操作は, 段階が答えなくてもできる
    theme = themes.ask(theme, "2 つ目")
    assert len(themes.confirm(theme, 1)["questions"][1]["conclusions"]) == 1


def test_delete_in_use_refused(themes: Themes) -> None:
    """
    問いが使っている評価と, 前提にされている問いは消せず, 使われていなければ
    消せることと, 評価を消しても結論に中身が残ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    root = f"/{theme['id']}"
    theme = themes.call(
        "POST", f"{root}/evaluations", {**EVALUATION, "name": "別"}, 201
    )
    used, spare = (item["id"] for item in theme["evaluations"])
    theme = themes.confirm(themes.ask(theme, "1 つ目"), 0)
    first = theme["questions"][0]
    theme = themes.ask(theme, "2 つ目", premises=[first["id"]])
    theme = themes.confirm(theme, 1)
    second = theme["questions"][1]

    refused = themes.call("DELETE", f"{root}/evaluations/{used}", status=409)
    assert "「1 つ目」がこの評価を使っている" in refused["detail"]
    refused = themes.call(
        "DELETE", f"{root}/questions/{first['id']}", status=409
    )
    assert "「2 つ目」がこの問いの結論を前提に" in refused["detail"]

    # 今は前提にしていなくても, 確定した結論が前提にしていれば消せない.
    # 評価は, 中身が結論に残っているので消せる
    for item in (first, second):
        themes.call(
            "PUT",
            f"{root}/questions/{item['id']}",
            question_body(item, evaluation=spare, premises=[]),
        )
    themes.call("DELETE", f"{root}/questions/{first['id']}", status=409)
    left = themes.call("DELETE", f"{root}/evaluations/{used}")
    assert [item["id"] for item in left["evaluations"]] == [spare]
    basis = left["questions"][0]["conclusions"][0]["basis"]
    assert basis["evaluation"]["id"] == used
    assert marks(left) == [["evaluation"], ["evaluation"]]

    themes.call("DELETE", f"{root}/questions/{second['id']}")
    left = themes.call("DELETE", f"{root}/questions/{first['id']}")
    assert left["questions"] == []


def test_methods(themes: Themes) -> None:
    """
    4 つの測り方を全て記録でき, 評価のバージョンが id と name を除いた中身の
    sha256 になることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.call("POST", "", {"goal": "廃棄を減らす"}, 201)
    assert list(METHOD_NAMES) == ["fixed", "moving", "environment", "human"]
    for method in METHOD_NAMES:
        theme = themes.call(
            "POST",
            f"/{theme['id']}/evaluations",
            {**EVALUATION, "method": method},
            201,
        )
    found = theme["evaluations"]
    assert [item["method"] for item in found] == list(METHOD_NAMES)
    for item in found:
        body = {
            key: item[key] for key in ("metric", "guards", "method", "data")
        }
        assert item["version"] == content_version(body)
    assert len({item["version"] for item in found}) == 4


@pytest.mark.parametrize(
    ("extra", "status", "part"),
    [
        ({"kind": "choose"}, 422, "比べるものを入れてください。"),
        ({"margin": 0.1}, 422, "気にしない差の範囲は、「どれにするか」"),
        (
            {"kind": "choose", "compare": ["A", "B"], "margin": -1},
            422,
            "気にしない差の範囲は 0 以上の数にしてください。",
        ),
        ({"kind": "other"}, 422, "問い方の値が正しくありません。使える値は"),
        ({"text": "  "}, 422, "問いの文を入れてください。"),
        ({"text": None}, 422, "問いの文を入れてください。"),
        ({"text": "あ" * 2001}, 422, "問いの文は 2000 字までにしてください。"),
        ({"line": "0.8"}, 422, "線の値が正しくありません。"),
        ({"line": True}, 422, "線の値が正しくありません。"),
        ({"problem": "../x"}, 422, "付ける問題の値が正しくありません。"),
        ({"evaluation": "0" * 12}, 400, "選んだ評価がテーマにありません。"),
        ({"id": "0" * 12}, 422, "id という項目は使えません。"),
    ],
)
def test_question_refused(
    themes: Themes, extra: dict[str, Any], status: int, part: str
) -> None:
    """
    形の違う問いを断り, どこをどう直すかを日本語の文で返すことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    extra: dict[str, Any]
        上書きする項目
    status: int
        返るはずの状態の数
    part: str
        文に入るはずの言葉

    Returns
    ----------
    None
    """
    refused = themes.ask(themes.start(), "損はいくらか", status, **extra)
    assert part in refused["detail"]


def test_evaluation_refused(themes: Themes) -> None:
    """
    形の違う評価と, JSON でない内容と, 数でない値を断ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    path = f"/{themes.start()['id']}/evaluations"
    guard = EVALUATION["guards"][0]  # type: ignore[index]
    for extra, detail in (
        ({"metric": {"name": "a"}}, "主な項目の良い向きを入れてください。"),
        (
            {"guards": [{"name": "a", "better": "lower"}]},
            "守る線の値を入れてください。",
        ),
        ({"method": "manual"}, "測り方の値が正しくありません。使える値は"),
        ({"data": None}, "「固定のデータ」で測る評価には、データを入れて"),
        (
            {"data": None, "method": "moving"},
            "「時間とともに進むデータ」で測る評価には、データを入れて",
        ),
        ({"data": "orders.csv"}, "データの値が正しくありません。"),
        ({"data": {"loader": "csv"}}, "データの場所を入れてください。"),
        ({"data": {"source": " "}}, "データの場所を入れてください。"),
        ({"data": {"source": "a", "size": 1}}, "size という項目は使えません"),
    ):
        refused = themes.call("POST", path, {**EVALUATION, **extra}, 422)
        assert refused["detail"].startswith(detail)
    for content in (
        '{"name": ',
        '{"name": "a", "metric": {"name": "a", "better": "lower"}, '
        '"method": "fixed", "data": {"source": "a"}, '
        '"guards": [{"name": "a", "better": "lower", "line": NaN}]}',
        '{"name": "a", "metric": {"name": "a", "better": "lower"}, '
        '"method": "fixed", '
        '"data": {"source": "a", "options": {"b": [Infinity]}}}',
    ):
        response = themes.client.post(
            f"/themes{path}",
            content=content,
            headers={"content-type": "application/json"},
        )
        assert response.status_code == 422
        assert isinstance(response.json()["detail"], str)
    assert guard["line"] == 0.05


@pytest.mark.parametrize(
    ("kind", "extra", "status", "part"),
    [
        ("usable", {"verdict": "good"}, 201, ""),
        ("usable", {"verdict": "unclear"}, 201, ""),
        ("usable", {"verdict": "bad"}, 201, ""),
        ("usable", {}, 400, "結論を確定せずに問いを開いたままに"),
        (
            "usable",
            {"verdict": "unknown"},
            422,
            "使える値は good、unclear、bad",
        ),
        ("describe", {}, 201, ""),
        ("describe", {"verdict": "good"}, 400, "「使ってよいか」の問いだけ"),
        (
            "describe",
            {"certain": False},
            422,
            "certain という項目は使えません",
        ),
    ],
)
def test_verdict(
    themes: Themes, kind: str, extra: dict[str, Any], status: int, part: str
) -> None:
    """
    「使ってよいか」の問いにだけ答えの値が必要で, 言い切れない結論を確定する
    道が無いことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    kind: str
        問い方
    extra: dict[str, Any]
        結論の項目
    status: int
        返るはずの状態の数
    part: str
        断る文に入るはずの言葉

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "使ってよいか", kind=kind)
    found = themes.confirm(theme, 0, status, **extra)
    if status == 201:
        conclusion = found["questions"][0]["conclusions"][0]
        assert conclusion["verdict"] == extra.get("verdict")
        assert "certain" not in conclusion
    else:
        assert part in found["detail"]
        assert themes.read(theme)["questions"][0]["conclusions"] == []


def test_missing_ids(themes: Themes) -> None:
    """
    無い識別子と, 保存場所の外を指す識別子が 404 になることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    outside = themes.directory.parent / "theme.yaml"
    outside.write_text("goal: 外", encoding="utf-8")
    for key in ("0" * 12, "..", "%2E%2E", "..%2F..", "A" * 12, ".removing-1"):
        response = themes.client.get(f"/themes/{key}")
        assert response.status_code == 404
        response = themes.client.delete(f"/themes/{key}")
        assert response.status_code in (404, 405)
    assert outside.exists()
    root = f"/{theme['id']}"
    refused = themes.call(
        "PUT", f"{root}/evaluations/{'0' * 12}", EVALUATION, 404
    )
    assert refused == {"detail": MISSING_EVALUATION}
    refused = themes.call("DELETE", f"{root}/questions/{'0' * 12}", None, 404)
    assert refused == {"detail": MISSING_QUESTION}


def test_write_stopped(
    themes: Themes, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    書いている途中で止まっても前の中身が残り, 書きかけのファイルも残らない
    ことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    monkeypatch: pytest.MonkeyPatch
        関数の差し替え

    Returns
    ----------
    None
    """
    theme = themes.start()
    before = themes.file(theme).read_bytes()

    def stop(handle: int) -> None:
        raise OSError("空きが無い")

    monkeypatch.setattr(os, "fsync", stop)
    refused = themes.call(
        "PUT", f"/{theme['id']}", {"goal": "別の目指すこと"}, 500
    )
    assert refused == {"detail": UNSAVED}
    assert themes.file(theme).read_bytes() == before
    assert [path.name for path in themes.file(theme).parent.iterdir()] == [
        "theme.yaml"
    ]
    monkeypatch.undo()
    assert themes.read(theme)["goal"] == "廃棄を減らす"


def test_edits_at_once(themes: Themes) -> None:
    """
    同じテーマに同時に問いを足しても 1 つも消えず, 同じ問題は 1 つの問いに
    だけ付くことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    body = {
        "kind": "describe",
        "evaluation": theme["evaluations"][0]["id"],
    }

    def add(index: int) -> int:
        problem = PROBLEM if index % 2 else None
        response = themes.client.post(
            f"/themes/{theme['id']}/questions",
            json={**body, "text": f"問い {index}", "problem": problem},
        )
        return response.status_code

    with ThreadPoolExecutor(8) as pool:
        statuses = list(pool.map(add, range(16)))
    assert statuses.count(201) == 9 and statuses.count(409) == 7
    found = themes.read(theme)["questions"]
    assert len(found) == 9
    assert sum(1 for item in found if item["problem"]) == 1


@pytest.mark.parametrize(
    "break_record",
    [
        lambda record: "goal: [",
        lambda record: "",
        lambda record: {**record, "format_version": 2},
        lambda record: {**record, "later": "新しい項目"},
        lambda record: {**record, "id": "0" * 12},
        lambda record: {**record, "evaluations": []},
        lambda record: {
            **record,
            "questions": [
                {
                    **record["questions"][0],
                    "premises": [
                        {
                            "question": record["questions"][0]["id"],
                            "conclusion": 1,
                        }
                    ],
                }
            ],
        },
    ],
)
def test_broken_file(themes: Themes, break_record: Any) -> None:
    """
    読めないテーマのファイルが, ほかのテーマの邪魔をせず, 書き換えられず,
    消せることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    break_record: Any
        記録から, 読めない中身 (文字か辞書) を作る関数

    Returns
    ----------
    None
    """
    theme = themes.confirm(themes.ask(themes.start(), "1 つ目"), 0)
    other = themes.start()
    path = themes.file(theme)
    made = break_record(yaml.safe_load(path.read_text(encoding="utf-8")))
    content = made if isinstance(made, str) else yaml.safe_dump(made)
    path.write_text(content, encoding="utf-8")

    items = themes.call("GET", "")["items"]
    assert [(item["id"], item["broken"]) for item in items] == [
        (other["id"], False),
        (theme["id"], True),
    ]
    assert themes.read(theme) == items[1]
    refused = themes.call("PUT", f"/{theme['id']}", {"goal": "別"}, 409)
    assert refused == {"detail": BROKEN_THEME}
    themes.ask(theme | {"evaluations": other["evaluations"]}, "2 つ目", 409)
    assert path.read_text(encoding="utf-8") == content
    themes.call("DELETE", f"/{theme['id']}")
    assert len(themes.call("GET", "")["items"]) == 1


def test_file_shape(themes: Themes) -> None:
    """
    theme.yaml に, 決めた名前の項目が人の読める形で書かれ, 数字だけの文も
    文字のまま読み戻せることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(
        themes.start(),
        "2026-12-26",
        kind="choose",
        compare=["100", "方策 B\n(実機)"],
        line=1,
        margin=0,
    )
    text = themes.file(theme).read_text(encoding="utf-8")
    assert text.startswith("format_version: 1\nid: ")
    assert "goal: 廃棄を減らす\n" in text
    record = yaml.safe_load(text)
    assert set(record) == {
        "format_version",
        "id",
        "goal",
        "scope",
        "created_at",
        "updated_at",
        "evaluations",
        "questions",
    }
    question = record["questions"][0]
    assert set(question) == {
        "id",
        "text",
        "kind",
        "evaluation",
        "line",
        "margin",
        "compare",
        "problem",
        "premises",
        "kept",
        "conclusions",
    }
    assert question["text"] == "2026-12-26"
    assert question["compare"] == ["100", "方策 B\n(実機)"]
    assert themes.read(theme)["questions"] == theme["questions"]


@pytest.mark.parametrize("mobile_token", [None, MOBILE_TOKEN])
def test_shell_themes(
    tmp_path: Path,
    studio_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    mobile_token: Optional[str],
) -> None:
    """
    ML-Studio のアプリで, 全てのテーマの API が画面のトークンを求め, 別の
    サイトからの書き込みを断り, ML_STUDIO_HOME の下に書き, 本物の問題を消した
    後もテーマが読めることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    studio_home: Path
        ML-Studio の保存場所
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え
    mobile_token: Optional[str]
        スマホ用のトークン (None は --mobile 無しの起動)

    Returns
    ----------
    None
    """
    client = TestClient(build_app(tmp_path, monkeypatch, mobile_token))
    routes = [
        (method, route.path)
        for route in create_studio_api().routes
        if isinstance(route, APIRoute) and route.path.startswith("/themes")
        for method in route.methods or ()
    ]
    assert len(routes) == 13
    for method, path in routes:
        for headers in ({}, {"x-studio-token": MOBILE_TOKEN}):
            refused = client.request(
                method, f"/api/studio{path}", json={}, headers=headers
            )
            assert refused.status_code == 401
    shell = {"x-studio-token": TOKEN}
    root = "/api/studio/themes"
    refused = client.post(
        root,
        json={"goal": "廃棄を減らす"},
        headers={**shell, "origin": "http://example.com"},
    )
    assert refused.status_code == 403
    assert not (studio_home / "themes").exists()

    problem = client.post(
        "/api/problem/problems", json={"name": "解約"}, headers=shell
    ).json()["id"]
    theme = client.post(root, json={"goal": "廃棄を減らす"}, headers=shell)
    assert theme.status_code == 201
    root = f"{root}/{theme.json()['id']}"
    assert (studio_home / "themes" / theme.json()["id"]).is_dir()
    theme = client.post(f"{root}/evaluations", json=EVALUATION, headers=shell)
    body = {
        "text": "使ってよいか",
        "kind": "usable",
        "evaluation": theme.json()["evaluations"][0]["id"],
        "problem": problem,
    }
    theme = client.post(f"{root}/questions", json=body, headers=shell)
    assert theme.json()["questions"][0]["problem"] == {
        "id": problem,
        "name": "解約",
        "missing": False,
    }
    deleted = client.delete(f"/api/studio/problems/{problem}", headers=shell)
    assert deleted.status_code == 200
    theme = client.get(root, headers=shell)
    assert theme.json()["questions"][0]["problem"] == {
        "id": problem,
        "name": None,
        "missing": True,
    }
