import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from ml_quest import MEASURE_METHOD_NAMES
from test_mobile import MOBILE_TOKEN, TOKEN, build_app

from ml_studio import theme_store
from ml_studio.studio import create_studio_api
from ml_studio.theme_api import MISSING_ATTACHED, MISSING_EVIDENCE
from ml_studio.theme_records import FORMAT_VERSION, Theme
from ml_studio.theme_store import (
    CHANGED_THEME,
    LOCKED_FILE,
    MISSING_EVALUATION,
    MISSING_QUESTION,
    MISSING_THEME,
    NEWER_FILE,
    UNDELETED,
    UNKEEPABLE,
    UNLISTED,
    UNSAVED,
    render,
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

# データの場所だけを変えた評価
MOVED = {**EVALUATION, "data": {"source": "orders/october.csv"}}


class Themes:
    """テーマの API の利用者と, 問題の設定と推論の段階の代わり"""

    def __init__(self, directory: Path):
        # 保存場所, 今ある問題 (識別子から名前), 段階が答えるか, 推論の結果の
        # 判定の色と, 推論の段階の代わり (ほかのテストが API を足す)
        self.directory = directory
        self.problems = {PROBLEM: "需要の予測", OTHER: "発注の量"}
        self.down = False
        self.level = "good"
        stage = FastAPI()

        @stage.get("/problems")
        def problems() -> list[dict[str, Any]]:
            if self.down:
                raise HTTPException(500, "答えない段階")
            return [
                {"id": key, "name": name}
                for key, name in self.problems.items()
            ]

        infer = FastAPI()

        @infer.get("/bundles")
        def bundles() -> list[dict[str, Any]]:
            return [
                {"id": key, "name": name, "problem_id": key}
                for key, name in self.problems.items()
            ]

        @infer.get("/results")
        def results(bundle: str) -> list[dict[str, Any]]:
            return [
                {
                    "id": f"result-{bundle}",
                    "bundle_id": bundle,
                    "created_at": "2026-11-01T10:00:00+09:00",
                    "brief": {
                        "level": self.level,
                        "verdict": "reliable",
                        "decided": "今のやり方より損が少ない。",
                        "reason": "4 週間分で測った。",
                        "next": "使い始める。",
                    },
                }
            ]

        self.infer = infer
        apis = {"problem": stage, "infer": infer}
        self.client = TestClient(create_studio_api(apis, themes_dir=directory))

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

    def edit(
        self, method: str, path: str, body: Any = None, status: int = 200
    ) -> Any:
        """
        今のテーマを見ている人として, 今あるものを変える API を呼ぶ関数

        Parameters
        ----------
        method: str
            メソッド
        path: str
            /themes の後のパス
        body: Any = None
            送る JSON (テーマのバージョンは, ここで足す)
        status: int = 200
            返るはずの状態の数

        Returns
        ----------
        found: Any
            応答の JSON
        """
        revision = self.call("GET", f"/{path.split('/')[1]}")["revision"]
        if method == "DELETE":
            found = self.call(
                method, f"{path}?revision={revision}", None, status
            )
        else:
            sent = {**(body or {}), "revision": revision}
            found = self.call(method, path, sent, status)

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
        今のテーマを見ている人として, 問いの結論を確定する関数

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
        body = self.edit(
            "POST",
            f"/{theme['id']}/questions/{question['id']}/conclusions",
            {"answer": "分かったこと", **extra},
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
        "premises": question["premises"],
        **extra,
    }

    return body


def premise(question: dict[str, Any]) -> dict[str, Any]:
    """
    API が返した問いの最後の結論を, 前提として送る形にする関数

    Parameters
    ----------
    question: dict[str, Any]
        API が返した, 結論のある問い

    Returns
    ----------
    chosen: dict[str, Any]
        問いの識別子と結論の番号
    """
    number = question["conclusions"][-1]["version"]
    chosen = {"question": question["id"], "conclusion": number}

    return chosen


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


def nested(depth: int) -> list[Any]:
    """
    空の並びを重ねた値を作る関数

    Parameters
    ----------
    depth: int
        重ねる数

    Returns
    ----------
    value: list[Any]
        depth 段の並び
    """
    value: list[Any] = []
    for _ in range(depth - 1):
        value = [value]

    return value


def with_options(
    record: dict[str, Any], options: dict[str, Any]
) -> dict[str, Any]:
    """
    最初の評価のデータの読み方の設定を替えた記録を作る関数

    Parameters
    ----------
    record: dict[str, Any]
        テーマのファイルの中身
    options: dict[str, Any]
        読み方の設定

    Returns
    ----------
    changed: dict[str, Any]
        替えた中身
    """
    first = record["evaluations"][0]
    data = {**first["data"], "options": options}
    changed = {**record, "evaluations": [{**first, "data": data}]}

    return changed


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

    edited = themes.edit(
        "PUT", f"/{second['id']}", {"goal": "欠品を無くす", "scope": "10 店"}
    )
    assert edited["goal"] == "欠品を無くす" and edited["scope"] == "10 店"
    assert themes.read(second) == edited

    assert themes.edit("DELETE", f"/{first['id']}") == {"id": first["id"]}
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
    themes.edit("PUT", f"/{theme['id']}", {"goal": theme["goal"]})
    evaluation = theme["evaluations"][0]["id"]
    themes.edit("PUT", f"/{theme['id']}/evaluations/{evaluation}", EVALUATION)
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

    # 名前だけの直しでは印が付かない
    renamed = themes.edit("PUT", evaluation, {**EVALUATION, "name": "別の名"})
    assert renamed["evaluations"][0]["name"] == "別の名"
    assert marks(renamed) == [[]]

    # 測り方の中身を変えると印が付く
    theme = themes.edit("PUT", evaluation, MOVED)
    question = theme["questions"][0]
    assert question["marks"] == [
        {"target": "evaluation", "id": theme["evaluations"][0]["id"]}
    ]

    # 「このままでよい」で消え, 記録するのは選んだことと, そのときの中身だけ
    keep = f"{root}/questions/{question['id']}/kept"
    kept = themes.edit("POST", keep)
    assert marks(kept) == [[]]
    saved = yaml.safe_load(themes.file(theme).read_text(encoding="utf-8"))
    record = saved["questions"][0]["kept"]
    assert set(record) == {"basis", "kept_at", "unmeasured"}
    assert record["unmeasured"] is None
    basis = saved["questions"][0]["kept"]["basis"]
    assert basis["evaluation"] == theme["evaluations"][0]
    assert basis["question"]["problem"] == PROBLEM
    assert "marks" not in themes.file(theme).read_text(encoding="utf-8")

    # 印が無いときの「このままでよい」は何も書かない
    before = themes.file(theme).read_bytes()
    themes.edit("POST", keep)
    assert themes.file(theme).read_bytes() == before

    # もう一度変えるとまた付き, 確定したときの中身に戻すと消える
    again = themes.edit("PUT", evaluation, {**EVALUATION, "method": "moving"})
    assert marks(again) == [["evaluation"]]
    assert marks(themes.edit("PUT", evaluation, EVALUATION)) == [[]]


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
    question = themes.edit("PUT", evaluation, MOVED)["questions"][0]
    themes.edit("POST", f"{root}/questions/{question['id']}/kept")
    themes.edit("PUT", evaluation, EVALUATION)
    theme = themes.confirm(theme, 0)
    assert theme["questions"][0]["kept"] is None
    assert marks(themes.edit("PUT", evaluation, MOVED)) == [["evaluation"]]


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
        premises = [premise(item) for item in theme["questions"][-1:]]
        theme = themes.ask(theme, name, premises=premises)
        theme = themes.confirm(theme, index)
    ids = [item["id"] for item in theme["questions"]]
    assert marks(theme) == [[], [], []]

    theme = themes.confirm(theme, 0, answer="別の答え")
    assert marks(theme) == [[], ["premise"], []]
    assert theme["questions"][1]["marks"][0]["id"] == ids[0]

    # 手前の問いが「このままでよい」なら, その先には付かないまま
    keep = f"/{theme['id']}/questions/{ids[1]}/kept"
    kept = themes.edit("POST", keep)
    assert kept["questions"][1]["kept"]["basis"]["premises"] == [
        {"question": ids[0], "conclusion": 2}
    ]
    assert marks(kept) == [[], [], []]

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
    first = premise(theme["questions"][0])
    theme = themes.ask(theme, "2 つ目", premises=[first, first])
    assert theme["questions"][1]["premises"] == [first]
    root = f"/{theme['id']}"
    evaluation = f"{root}/evaluations/{theme['evaluations'][0]['id']}"
    changed = themes.edit("PUT", evaluation, MOVED)
    assert marks(changed) == [["evaluation"], []]
    theme = themes.confirm(theme, 0, answer="別の答え")
    assert marks(theme) == [[], ["premise"]]

    question = theme["questions"][1]
    theme = themes.edit(
        "PUT",
        f"{root}/questions/{question['id']}",
        question_body(question, text="直した文"),
    )
    assert theme["questions"][1]["text"] == "直した文"
    assert marks(theme) == [[], ["premise"]]

    # 「このままでよい」で前提の番号が今の結論に進み, 別の前提を足しても,
    # 認めた前提と足したばかりの前提には印が付かない
    kept = themes.edit("POST", f"{root}/questions/{question['id']}/kept")
    assert marks(kept) == [[], []]
    question = kept["questions"][1]
    assert question["premises"] == [{**first, "conclusion": 2}]
    theme = themes.confirm(themes.ask(theme, "3 つ目"), 2)
    third = premise(theme["questions"][2])
    theme = themes.edit(
        "PUT",
        f"{root}/questions/{question['id']}",
        question_body(question, premises=[*question["premises"], third]),
    )
    assert marks(theme) == [[], [], []]

    # 印が付いたまま確定した結論は, 見ていた今の前提に基づく
    theme = themes.confirm(theme, 0, answer="もう 1 つの答え")
    assert marks(theme) == [[], ["premise"], []]
    theme = themes.confirm(theme, 1)
    assert marks(theme) == [[], [], []]
    assert theme["questions"][1]["premises"][0]["conclusion"] == 3


def test_seen_premise(themes: Themes) -> None:
    """
    前提には人が見ていた結論の番号を記録し, 見た後に答えが変わっていれば,
    足した問いにも直した問いにも印が付くことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "土台")
    theme = themes.confirm(theme, 0, answer="使える")
    seen = premise(theme["questions"][0])
    theme = themes.confirm(theme, 0, answer="使えない")
    theme = themes.ask(theme, "見た後に足した問い", premises=[seen])
    assert theme["questions"][1]["premises"] == [seen]
    assert marks(theme) == [[], ["premise"]]

    # 直すときも同じ. 今の結論を選び直せば消える
    question = theme["questions"][1]
    path = f"/{theme['id']}/questions/{question['id']}"
    now = premise(theme["questions"][0])
    for chosen, expected in ((now, []), (seen, ["premise"])):
        body = question_body(question, premises=[chosen])
        theme = themes.edit("PUT", path, body)
        assert theme["questions"][1]["premises"] == [chosen]
        assert marks(theme) == [[], expected]

    # 見た後に確定し直していても, 答えが同じなら付かない
    theme = themes.confirm(theme, 0, answer="使える")
    assert marks(theme) == [[], []]


@pytest.mark.parametrize(
    ("change", "status", "detail"),
    [
        (
            lambda seen: [{**seen, "conclusion": 2}],
            400,
            "問い「土台」に 2 番目の結論はありません。",
        ),
        (
            lambda seen: [{**seen, "conclusion": 0}],
            422,
            "前提にする結論の番号は 1 以上の数にしてください。",
        ),
        (
            lambda seen: [{"question": seen["question"]}],
            422,
            "前提にする結論の番号を入れてください。",
        ),
        (
            lambda seen: [seen["question"]],
            422,
            "前提にする結論の値が正しくありません。",
        ),
        (
            lambda seen: [{**seen, "question": "0" * 12}],
            400,
            "前提に選んだ問いがテーマにありません。",
        ),
    ],
)
def test_premise_refused(
    themes: Themes, change: Any, status: int, detail: str
) -> None:
    """
    テーマに無い問いと結論の番号と, 形の違う前提を断ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    change: Any
        ある前提から, 送る前提の並びを作る関数
    status: int
        返るはずの状態の数
    detail: str
        断る文

    Returns
    ----------
    None
    """
    theme = themes.confirm(themes.ask(themes.start(), "土台"), 0)
    chosen = change(premise(theme["questions"][0]))
    refused = themes.ask(theme, "次の問い", status, premises=chosen)
    assert refused == {"detail": detail}


def test_two_conclusions_refused(themes: Themes) -> None:
    """
    1 つの問いの 2 つの結論を同時に前提にするのを断ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.confirm(themes.ask(themes.start(), "土台"), 0)
    first = premise(theme["questions"][0])
    theme = themes.confirm(theme, 0)
    second = premise(theme["questions"][0])
    refused = themes.ask(theme, "次の問い", 400, premises=[first, second])
    assert refused == {
        "detail": "問い「土台」の結論は、1 つだけ選んでください。"
    }


def test_mark_new_premise_and_evaluation(themes: Themes) -> None:
    """
    結論のある問いに, 前提を足すか別の評価に替えると印が付くことと, 評価の
    違いが名前だけでも付いて, 元の評価に戻すと消えることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    for body in (MOVED, {**EVALUATION, "name": "名前だけ違う"}):
        theme = themes.call("POST", f"/{theme['id']}/evaluations", body, 201)
    for index, name in enumerate(("1 つ目", "2 つ目")):
        theme = themes.confirm(themes.ask(theme, name), index)
    first, second = theme["questions"]
    path = f"/{theme['id']}/questions/{second['id']}"
    added = themes.edit(
        "PUT", path, question_body(second, premises=[premise(first)])
    )
    assert marks(added) == [[], ["premise"]]
    for item in theme["evaluations"][1:]:
        body = question_body(second, evaluation=item["id"])
        swapped = themes.edit("PUT", path, body)
        assert swapped["questions"][1]["marks"] == [
            {"target": "evaluation", "id": item["id"]}
        ]
    assert marks(themes.edit("PUT", path, question_body(second))) == [[], []]


def test_mark_conditions(themes: Themes) -> None:
    """
    測る条件を書けて, 変えるか消すと印が付き, 空のままなら書かないのと同じ
    になることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    path = f"/{theme['id']}/evaluations/{theme['evaluations'][0]['id']}"
    people = {
        "name": "人の目で見る",
        "metric": {"name": "読みやすさ", "better": "higher"},
        "method": "human",
    }

    def put(**extra: Any) -> dict[str, Any]:
        found = themes.edit("PUT", path, {**people, **extra})
        assert themes.read(theme) == found
        return dict(found)

    assert put()["evaluations"][0]["conditions"] is None
    themes.confirm(themes.ask(theme, "読みやすいか"), 0)
    assert marks(put(conditions=" ")) == [[]]
    assert marks(put(conditions="熟練者 3 人")) == [["evaluation"]]
    theme = themes.confirm(theme, 0)
    basis = theme["questions"][0]["conclusions"][1]["basis"]
    assert basis["evaluation"]["conditions"] == "熟練者 3 人"
    assert marks(put(conditions="新人 1 人")) == [["evaluation"]]
    assert marks(put()) == [["evaluation"]]
    assert marks(put(conditions="熟練者 3 人", name="別の名")) == [[]]


def test_mark_unseen_pair(themes: Themes) -> None:
    """
    「このままでよい」の後に片方だけを確定したときの中身に戻すと, 誰も見て
    いない組み合わせなので印が付き, 見たことのある組み合わせなら付かない
    ことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "損はいくらか", line=5)
    theme = themes.confirm(theme, 0)
    question = theme["questions"][0]
    root = f"/{theme['id']}"
    path = f"{root}/questions/{question['id']}"
    evaluation = f"{root}/evaluations/{theme['evaluations'][0]['id']}"

    def line(value: int) -> list[list[str]]:
        body = question_body(question, line=value)
        return marks(themes.edit("PUT", path, body))

    assert marks(themes.edit("PUT", evaluation, MOVED)) == [["evaluation"]]
    assert line(4) == [["question", "evaluation"]]
    assert marks(themes.edit("POST", f"{path}/kept")) == [[]]

    # 線 5 と新しいデータの組は誰も見ていない. 印は新しいほうから変わった線に
    assert line(5) == [["question"]]
    # 確定したときの組と, 「このままでよい」のときの組
    assert marks(themes.edit("PUT", evaluation, EVALUATION)) == [[]]
    assert line(4) == [["evaluation"]]
    assert marks(themes.edit("PUT", evaluation, MOVED)) == [[]]


@pytest.mark.parametrize(
    ("level", "verdict", "status"),
    [
        ("good", "good", 201),
        ("good", "bad", 201),
        ("unclear", "unclear", 400),
        ("bad", "unclear", 400),
        ("bad", "bad", 201),
    ],
)
def test_confirm_level(
    themes: Themes, level: str, verdict: str, status: int
) -> None:
    """
    テーマの画面の API から確定するときも, 付いている問題の推論の結果から
    言い切れない答えを断ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    level: str
        推論の結果の判定の色
    verdict: str
        選ぶ答え
    status: int
        返るはずの状態の数

    Returns
    ----------
    None
    """
    themes.level = level
    theme = themes.ask(
        themes.start(), "使ってよいか", kind="usable", line=5, problem=PROBLEM
    )
    themes.confirm(theme, 0, status, verdict=verdict)
    found = themes.read(theme)["questions"][0]["conclusions"]
    assert len(found) == (1 if status == 201 else 0)


def test_keep_without_line_refused(themes: Themes) -> None:
    """
    「使ってよい」で確定した問いの線を消すと「このままでよい」を選べず,
    線を入れ直すか, 線が無くても言える答えで確定し直せることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "使ってよいか", kind="usable", line=5)
    theme = themes.confirm(theme, 0, verdict="good")
    question = theme["questions"][0]
    path = f"/{theme['id']}/questions/{question['id']}"
    themes.edit("PUT", path, question_body(question, line=None))
    refused = themes.edit("POST", f"{path}/kept", status=409)
    assert refused["detail"].startswith("問いの線を消したので、")
    found = themes.read(theme)["questions"][0]
    assert found["kept"] is None and found["marks"]

    changed = themes.edit("PUT", path, question_body(question, line=6))
    assert marks(changed) == [["question"]]
    assert marks(themes.edit("POST", f"{path}/kept")) == [[]]
    themes.edit("PUT", path, question_body(question, line=None))
    assert marks(themes.confirm(theme, 0, verdict="unclear")) == [[]]

    # 「使ってよい」のほかの答えなら, 線が無くても選べる
    evaluation = f"/{theme['id']}/evaluations/{theme['evaluations'][0]['id']}"
    themes.edit("PUT", evaluation, MOVED)
    assert marks(themes.edit("POST", f"{path}/kept")) == [[]]


def test_mark_same_answer(themes: Themes) -> None:
    """
    前提の結論を確定し直しても, 根拠と次にすることと限界の順だけの違いなら
    次の問いに印が付かず, 答えの値か限界が変わると付いて, 元に戻すと消える
    ことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "1 つ目", kind="usable", line=0.8)
    same: dict[str, Any] = {
        "answer": "使ってよい",
        "verdict": "good",
        "limits": ["10 店だけ", "夏だけ"],
    }
    theme = themes.confirm(theme, 0, **same)
    first = premise(theme["questions"][0])
    theme = themes.ask(theme, "2 つ目", premises=[first])
    theme = themes.confirm(theme, 1)
    theme = themes.ask(theme, "3 つ目", premises=[first])

    evidence = [{"kind": "result", "id": "result-2", "problem": PROBLEM}]
    theme = themes.confirm(
        theme, 0, **same, evidence=evidence, next="別のこと"
    )
    assert theme["questions"][0]["conclusions"][-1]["version"] == 2
    assert marks(theme) == [[], [], []]
    theme = themes.confirm(
        theme, 0, **{**same, "limits": ["夏だけ", "10 店だけ"]}
    )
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
        themes.edit("PUT", path, question_body(question, **change))
    ) == [[]]
    themes.edit("PUT", path, question_body(question))
    theme = themes.confirm(theme, 0)
    chosen = premise(theme["questions"][0])
    theme = themes.ask(theme, "次の問い", premises=[chosen])
    theme = themes.confirm(theme, 1)

    same = {"text": "直した文", "compare": ["方策 B", "方策 A"]}
    edited = themes.edit("PUT", path, question_body(question, **same))
    assert marks(edited) == [[], []]

    edited = themes.edit("PUT", path, question_body(question, **change))
    assert marks(edited) == [["question"], []]
    assert edited["questions"][0]["marks"][0]["id"] == question["id"]

    assert marks(themes.edit("POST", f"{path}/kept")) == [[], []]
    again = themes.edit(
        "PUT", path, question_body(question, line=0.7, margin=0.3)
    )
    assert marks(again) == [["question"], []]
    assert marks(themes.edit("PUT", path, question_body(question))) == [[], []]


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
        problem=PROBLEM,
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
        "problem": {"id": PROBLEM, "name": "需要の予測", "missing": False},
    }
    assert basis["evaluation"] == evaluation
    assert basis["premises"] == []

    root = f"/{theme['id']}"
    themes.edit(
        "PUT",
        f"{root}/evaluations/{evaluation['id']}",
        {**MOVED, "name": "別の名前"},
    )
    theme = themes.edit(
        "PUT",
        f"{root}/questions/{question['id']}",
        question_body(question, text="直した文", line=0.9, problem=OTHER),
    )
    assert theme["questions"][0]["conclusions"][0]["basis"] == basis
    second = themes.confirm(theme, 0)["questions"][0]["conclusions"][1]
    assert second["basis"]["question"]["line"] == 0.9
    assert second["basis"]["question"]["problem"]["id"] == OTHER
    assert second["basis"]["evaluation"]["data"] == {
        "source": "orders/october.csv",
        "loader": None,
        "options": None,
    }


def test_evaluation_data(themes: Themes) -> None:
    """
    データの読み方をそのまま記録し, 環境と人の目の評価にはデータが無くても
    よいことを確かめる関数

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
    changed = themes.edit("PUT", path, {**EVALUATION, "data": data})
    found = themes.read(theme)["evaluations"][0]
    assert found == changed["evaluations"][0]
    assert found["data"] == data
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
    refused = themes.edit(
        "PUT", path, question_body(question, conclusions=[]), 422
    )
    assert refused == {"detail": "conclusions という項目は使えません。"}
    edited = themes.edit("PUT", path, question_body(question, text="別の文"))
    assert edited["questions"][0]["conclusions"] == found

    # 問い方で答えの形が決まるので, 結論のある問いの問い方は変えない
    refused = themes.edit(
        "PUT", path, question_body(question, kind="usable"), 409
    )
    assert "問い方は変えられません" in refused["detail"]


def test_stale_screen_refused(themes: Themes) -> None:
    """
    見ている間にテーマが直されたら, 今あるものを直す, 消す, 確定する, 「この
    ままでよい」を選ぶ操作を全て断って何も変えず, 評価と問いを足すことは
    できるのを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "損はいくらか", line=0.8)
    theme = themes.confirm(theme, 0)
    question = theme["questions"][0]
    root = f"/{theme['id']}"
    evaluation = f"{root}/evaluations/{theme['evaluations'][0]['id']}"
    path = f"{root}/questions/{question['id']}"

    # 足すだけの操作では, 前に見ていたテーマでも断らない
    themes.call("POST", f"{root}/evaluations", MOVED, 201)
    themes.ask(theme, "もう 1 つの問い")

    # ほかの画面で線が直された後の, 古い画面からの操作
    themes.edit("PUT", path, question_body(question, line=0.9))
    saved = themes.file(theme).read_bytes()
    old = theme["revision"]
    refused = {"detail": CHANGED_THEME}
    changes: list[tuple[str, str, dict[str, Any]]] = [
        ("PUT", root, {"goal": "別"}),
        ("PUT", evaluation, EVALUATION),
        ("PUT", path, question_body(question, text="直した文")),
        ("POST", f"{path}/conclusions", {"answer": "同じ"}),
        ("POST", f"{path}/kept", {}),
    ]
    for method, place, body in changes:
        sent = {**body, "revision": old}
        assert themes.call(method, place, sent, 409) == refused
        missing = themes.call(method, place, body, 422)
        assert missing == {
            "detail": "見ていたテーマのバージョンを入れてください。"
        }
    for place in (root, evaluation, path):
        found = themes.call("DELETE", f"{place}?revision={old}", None, 409)
        assert found == refused
        themes.call("DELETE", place, None, 422)
    assert themes.file(theme).read_bytes() == saved


def test_revision(themes: Themes) -> None:
    """
    テーマのバージョンが, 直すたびに変わり, 読むだけと中身の変わらない直しと
    ほかのテーマの直しでは変わらず, どの応答でも同じ値になることを確かめる
    関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    first = themes.call("POST", "", {"goal": "廃棄を減らす"}, 201)
    theme = themes.call("POST", f"/{first['id']}/evaluations", EVALUATION, 201)
    assert theme["revision"] != first["revision"]
    themes.start()
    assert themes.read(theme) == theme
    same = themes.edit("PUT", f"/{theme['id']}", {"goal": "廃棄を減らす"})
    assert same == theme
    listed = themes.call("GET", "")["items"]
    assert theme in listed


def test_mark_added_item(themes: Themes) -> None:
    """
    前に残した中身に無い任意の項目が, 空か既定のままなら印が付かず, しきい値の
    順だけの違いでも付かないことを確かめる関数

    後のバージョンの ML-Studio が任意の項目を足したときと同じ形にするため,
    残した中身から項目を除いたファイルを読ませる

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    guards = [
        {"name": "欠品の割合", "better": "lower", "line": 0.05},
        {"name": "利益", "better": "higher", "line": 1},
    ]
    path = f"/{theme['id']}/evaluations/{theme['evaluations'][0]['id']}"
    themes.edit("PUT", path, {**EVALUATION, "guards": guards})
    theme = themes.confirm(themes.ask(theme, "損はいくらか"), 0)
    file = themes.file(theme)
    record = yaml.safe_load(file.read_text(encoding="utf-8"))
    basis = record["questions"][0]["conclusions"][0]["basis"]
    for part, names in (
        (basis["question"], ("line", "margin", "compare", "problem")),
        (basis["evaluation"], ("conditions",)),
        (basis["evaluation"]["data"], ("loader", "options")),
        (basis, ("premises",)),
    ):
        for name in names:
            del part[name]
    file.write_text(yaml.safe_dump(record), encoding="utf-8")
    assert marks(themes.read(theme)) == [[]]

    turned = {**EVALUATION, "guards": guards[::-1]}
    assert marks(themes.edit("PUT", path, turned)) == [[]]
    data = {"source": "orders/test.csv", "loader": " ", "options": {}}
    same = themes.edit(
        "PUT", path, {**EVALUATION, "guards": guards, "data": data}
    )
    assert marks(same) == [[]]
    moved = [guards[0], {**guards[1], "line": 2}]
    changed = themes.edit("PUT", path, {**EVALUATION, "guards": moved})
    assert marks(changed) == [["evaluation"]]


def test_problem_swapped(themes: Themes) -> None:
    """
    付いている問題を付け替えても印は付かず, 結論にはそのときの問題が残る
    ことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "損はいくらか", problem=PROBLEM)
    theme = themes.confirm(theme, 0)
    question = theme["questions"][0]
    path = f"/{theme['id']}/questions/{question['id']}"
    for problem in (OTHER, None):
        body = question_body(question, problem=problem)
        theme = themes.edit("PUT", path, body)
        assert marks(theme) == [[]]

    # 残した中身だけが指す問題も, 今もあるかが分かる
    def past() -> Any:
        found = themes.read(theme)["questions"][0]["conclusions"][0]
        return found["basis"]["question"]["problem"]

    there = {"id": PROBLEM, "name": "需要の予測", "missing": False}
    assert past() == there
    del themes.problems[PROBLEM]
    assert past() == {"id": PROBLEM, "name": None, "missing": True}


def test_options_kinds(themes: Themes) -> None:
    """
    データの読み方の設定の 0 と false の違いを, 保存でも見直しの印でも区別し,
    応答とファイルが同じ値になることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    path = f"/{theme['id']}/evaluations/{theme['evaluations'][0]['id']}"

    def put(header: Any) -> dict[str, Any]:
        data = {"source": "a.csv", "options": {"header": header}}
        found = themes.edit("PUT", path, {**EVALUATION, "data": data})
        assert found["evaluations"][0]["data"]["options"]["header"] is header
        assert themes.read(theme) == found
        return dict(found)

    put(0)
    theme = themes.confirm(themes.ask(theme, "損はいくらか"), 0)
    assert marks(put(False)) == [["evaluation"]]
    assert marks(put(None)) == [["evaluation"]]
    assert marks(put(0)) == [[]]


def test_premise_loop_refused(themes: Themes) -> None:
    """
    前提が輪になる組み合わせと, 結論の無い問いを前提にすることを断るのを
    確かめる関数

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
    early = {"question": first, "conclusion": 1}
    refused = themes.ask(theme, "2 つ目", 409, premises=[early])
    assert "「1 つ目」はまだ結論を確定していない" in refused["detail"]

    theme = themes.confirm(theme, 0)
    for index, name in enumerate(("2 つ目", "3 つ目"), start=1):
        last = premise(theme["questions"][-1])
        theme = themes.ask(theme, name, premises=[last])
        theme = themes.confirm(theme, index)
    question = theme["questions"][0]
    before = themes.file(theme).read_bytes()
    # 自分, すぐ次の問い, 2 つ先の問い
    for item in theme["questions"]:
        refused = themes.edit(
            "PUT",
            f"/{theme['id']}/questions/{first}",
            question_body(question, premises=[premise(item)]),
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
    themes.edit("PUT", path, body, 409)

    # 付いている問いは, 付けたまま直せる. 外すとほかの問いに付けられる
    mine = f"/{theme['id']}/questions/{question['id']}"
    themes.edit("PUT", mine, question_body(question, text="直した文"))
    themes.edit("PUT", mine, question_body(question, problem=None))
    found = themes.edit("PUT", path, body)
    assert found["questions"][0]["problem"]["id"] == PROBLEM

    # 一覧に無い問題は付けられない
    refused = themes.ask(theme, "3 つ目", 400, problem="ffffffffffff")
    assert refused == {"detail": MISSING_ATTACHED}


def test_problem_attached_twice(themes: Themes) -> None:
    """
    ファイルを直して 1 つの問題が 2 つの問いに付いた後でも, 問題を変えない
    直しはできて, 外してから付け直すことは断るのを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "1 つ目", problem=PROBLEM)
    file = themes.file(theme)
    saved = file.read_bytes()
    file.write_text("goal: [", encoding="utf-8")
    themes.ask(themes.start(), "2 つ目", problem=PROBLEM)
    file.write_bytes(saved)

    question = theme["questions"][0]
    path = f"/{theme['id']}/questions/{question['id']}"
    body = question_body(question, text="直した文", line=3)
    edited = themes.edit("PUT", path, body)["questions"][0]
    assert edited["text"] == "直した文"
    assert edited["problem"]["id"] == PROBLEM
    themes.edit("PUT", path, question_body(question, problem=None))
    themes.edit("PUT", path, question_body(question), 409)


def test_problem_deleted(themes: Themes) -> None:
    """
    付いている問題と根拠の問題が消えても, テーマと結論が読めて, 無くなった
    ことが分かり, 問いを直すことと, 前の結論の根拠で確定し直すことができる
    のを確かめる関数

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

    edited = themes.edit(
        "PUT",
        f"/{theme['id']}/questions/{question['id']}",
        question_body(question, text="直した文"),
    )
    assert edited["questions"][0]["problem"] == gone
    again = {**evidence, "text": "見た数"}
    theme = themes.confirm(theme, 0, answer="直した答え", evidence=[again])
    found = theme["questions"][0]["conclusions"][1]["evidence"][0]
    assert found == {**again, "problem": gone, "numbers": None}

    # 前の結論に無い根拠と, ほかの問いの結論の根拠は, 確かめられないので断る
    refused = themes.confirm(
        theme, 0, 400, evidence=[{**evidence, "id": "job-2"}]
    )
    assert refused == {"detail": MISSING_EVIDENCE}
    theme = themes.ask(theme, "2 つ目")
    themes.confirm(theme, 1, 400, evidence=[evidence])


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
    theme = themes.ask(theme, "2 つ目", premises=[premise(first)])
    theme = themes.confirm(theme, 1)
    second = theme["questions"][1]

    refused = themes.edit("DELETE", f"{root}/evaluations/{used}", status=409)
    assert "「1 つ目」がこの評価を使っている" in refused["detail"]
    refused = themes.edit(
        "DELETE", f"{root}/questions/{first['id']}", status=409
    )
    assert "「2 つ目」がこの問いの結論を前提に" in refused["detail"]

    # 今は前提にしていなくても, 確定した結論が前提にしていれば消せない.
    # 評価は, 中身が結論に残っているので消せる
    for item in (first, second):
        themes.edit(
            "PUT",
            f"{root}/questions/{item['id']}",
            question_body(item, evaluation=spare, premises=[]),
        )
    themes.edit("DELETE", f"{root}/questions/{first['id']}", status=409)
    left = themes.edit("DELETE", f"{root}/evaluations/{used}")
    assert [item["id"] for item in left["evaluations"]] == [spare]
    basis = left["questions"][0]["conclusions"][0]["basis"]
    assert basis["evaluation"]["id"] == used
    assert marks(left) == [["evaluation"], ["evaluation"]]

    themes.edit("DELETE", f"{root}/questions/{second['id']}")
    left = themes.edit("DELETE", f"{root}/questions/{first['id']}")
    assert left["questions"] == []


def test_methods(themes: Themes) -> None:
    """
    4 つの測り方を全て記録できることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.call("POST", "", {"goal": "廃棄を減らす"}, 201)
    assert list(MEASURE_METHOD_NAMES) == [
        "fixed",
        "moving",
        "environment",
        "human",
    ]
    for method in MEASURE_METHOD_NAMES:
        theme = themes.call(
            "POST",
            f"/{theme['id']}/evaluations",
            {**EVALUATION, "method": method},
            201,
        )
    found = theme["evaluations"]
    assert [item["method"] for item in found] == list(MEASURE_METHOD_NAMES)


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
            "しきい値の値を入れてください。",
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
    ("kind", "line", "extra", "status", "part"),
    [
        ("usable", 0, {"verdict": "good"}, 201, ""),
        ("usable", None, {"verdict": "good"}, 400, "問いに線が無いので"),
        ("usable", None, {"verdict": "unclear"}, 201, ""),
        ("usable", None, {"verdict": "bad"}, 201, ""),
        ("usable", 0, {}, 400, "結論を確定せずに問いを開いたままに"),
        (
            "usable",
            0,
            {"verdict": "unknown"},
            422,
            "使える値は good、unclear、bad",
        ),
        ("describe", None, {}, 201, ""),
        (
            "describe",
            0,
            {"verdict": "good"},
            400,
            "「使ってよいか」の問いだけ",
        ),
        (
            "describe",
            None,
            {"certain": False},
            422,
            "certain という項目は使えません",
        ),
    ],
)
def test_verdict(
    themes: Themes,
    kind: str,
    line: Optional[float],
    extra: dict[str, Any],
    status: int,
    part: str,
) -> None:
    """
    「使ってよいか」の問いにだけ答えの値が必要で, 線の無い問いは「使って
    よい」とは確定できないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    kind: str
        問い方
    line: Optional[float]
        問いの線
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
    theme = themes.ask(themes.start(), "使ってよいか", kind=kind, line=line)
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
        response = themes.client.delete(f"/themes/{key}?revision=")
        assert response.status_code in (404, 405)
    assert outside.exists()
    root = f"/{theme['id']}"
    refused = themes.edit(
        "PUT", f"{root}/evaluations/{'0' * 12}", EVALUATION, 404
    )
    assert refused == {"detail": MISSING_EVALUATION}
    refused = themes.edit("DELETE", f"{root}/questions/{'0' * 12}", None, 404)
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
    refused = themes.edit(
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
    ("break_record", "part"),
    [
        (
            lambda record: "goal: a\nscope: [",
            " 行目を YAML として読めません。",
        ),
        (lambda record: "", "テーマの形になっていません。"),
        (lambda record: "[" * 3000, "中身を読めません。"),
        (lambda record: "!!int ''", "中身を読めません。"),
        (
            lambda record: "goal: 廃棄".encode("cp932"),
            "UTF-8 ではありません。",
        ),
        (
            lambda record: {**record, "\ud800": 1},
            "テーマの形になっていません。",
        ),
        (
            lambda record: {**record, "id": "0" * 12},
            "フォルダの名前と違います。",
        ),
        (lambda record: {**record, "evaluations": []}, "無い評価を使う"),
        (lambda record: {**record, "goal": 3}, " goal が正しくありません。"),
        (
            lambda record: {**record, "updated_at": "2026-02-30"},
            " updated_at が正しくありません。",
        ),
        (
            lambda record: with_options(
                {**record, "questions": []}, {"a": "\ud800"}
            ),
            "中身を読めません。",
        ),
        (
            lambda record: with_options(record, {"a": nested(100)}),
            "入れ子は 20 段までにしてください。",
        ),
        (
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
            "問いの前提が輪になっています。",
        ),
    ],
)
def test_broken_file(themes: Themes, break_record: Any, part: str) -> None:
    """
    読めないテーマのファイルが, ほかのテーマの邪魔をせず, 理由と場所が分かり,
    書き換えられず, 消せることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    break_record: Any
        記録から, 読めない中身 (バイト列, 文字, 辞書のどれか) を作る関数
    part: str
        理由の文に入るはずの言葉

    Returns
    ----------
    None
    """
    theme = themes.confirm(themes.ask(themes.start(), "1 つ目"), 0)
    other = themes.start()
    path = themes.file(theme)
    made = break_record(yaml.safe_load(path.read_text(encoding="utf-8")))
    if isinstance(made, dict):
        made = yaml.safe_dump(made)
    content = made if isinstance(made, bytes) else made.encode("utf-8")
    path.write_bytes(content)

    items = themes.call("GET", "")["items"]
    assert [(item["id"], item["broken"]) for item in items] == [
        (other["id"], False),
        (theme["id"], True),
    ]
    broken = items[1]
    assert part in broken["reason"]
    assert broken["reason"].endswith(
        "ファイルを直すか、テーマを消してください。"
    )
    assert broken["file"] == str(path)
    assert items[0]["reason"] is None and items[0]["file"] is None
    assert set(broken) == set(items[0])
    assert themes.read(theme) == broken
    refused = themes.edit("PUT", f"/{theme['id']}", {"goal": "別"}, 409)
    assert refused == {"detail": broken["reason"]}
    themes.ask(theme | {"evaluations": other["evaluations"]}, "2 つ目", 409)
    assert path.read_bytes() == content
    themes.edit("DELETE", f"/{theme['id']}")
    assert len(themes.call("GET", "")["items"]) == 1


def test_unknown_field(themes: Themes) -> None:
    """
    知らない項目のあるファイルでは, ほかに読めない所があっても, 項目の名前を
    伝えて, テーマを消すことを勧めないのを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    path = themes.file(theme)
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["evaluations"][0]["later"] = "新しい項目"
    for extra in ({}, {"goal": 3}):
        path.write_text(yaml.safe_dump({**record, **extra}), encoding="utf-8")
        reason = themes.read(theme)["reason"]
        assert "知らない項目 (evaluations.0.later)" in reason
        assert "テーマを消して" not in reason


def test_older_record_read(themes: Themes) -> None:
    """
    送られた内容を断る決まりに合わない記録も, 読めて直せることを確かめる
    関数

    後で断る決まりを厳しくしても, 前の記録が読めなくならないようにするため

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(
        themes.start(), "どちらにするか", kind="choose", compare=["A", "B"]
    )
    theme = themes.ask(theme, "損はいくらか")
    path = themes.file(theme)
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["evaluations"][0]["data"] = None
    record["questions"][0]["compare"] = []
    record["questions"][1]["margin"] = 0.1
    path.write_text(yaml.safe_dump(record), encoding="utf-8")
    found = themes.read(theme)
    assert not found["broken"]
    assert found["evaluations"][0]["data"] is None
    edited = themes.edit("PUT", f"/{theme['id']}", {"goal": "別"})
    assert edited["questions"] == found["questions"]

    # 直して送るときは断る
    question = found["questions"][0]
    root = f"/{theme['id']}/questions/{question['id']}"
    themes.edit("PUT", root, question_body(question), 422)


def test_newer_file(themes: Themes) -> None:
    """
    新しい形のファイルには, 知らない項目があっても, 消すことでなく ML-Studio
    を新しくすることを勧めるのを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    path = themes.file(theme)
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record.update(format_version=FORMAT_VERSION + 1, later="新しい項目")
    path.write_text(yaml.safe_dump(record), encoding="utf-8")
    found = themes.read(theme)
    assert found["broken"] and found["reason"] == NEWER_FILE
    assert "消して" not in NEWER_FILE
    refused = themes.edit("PUT", f"/{theme['id']}", {"goal": "別"}, 409)
    assert refused == {"detail": NEWER_FILE}


@pytest.mark.skipif(os.geteuid() == 0, reason="root は権限が無くても読める")
@pytest.mark.parametrize("target", ["file", "folder"])
def test_locked_theme(themes: Themes, target: str) -> None:
    """
    読む権限の無いファイルかフォルダのテーマがあっても, ほかのテーマが出て,
    権限を確かめるよう伝えることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    target: str
        権限を外すもの

    Returns
    ----------
    None
    """
    theme, other = themes.start(), themes.start()
    path = themes.file(theme)
    locked = path if target == "file" else path.parent
    mode = locked.stat().st_mode
    locked.chmod(0)
    try:
        items = themes.call("GET", "")["items"]
        refused = themes.edit("PUT", f"/{theme['id']}", {"goal": "別"}, 409)
    finally:
        locked.chmod(mode)
    assert [(item["id"], item["reason"]) for item in items] == [
        (other["id"], None),
        (theme["id"], LOCKED_FILE),
    ]
    assert items[1]["revision"] == ""
    assert refused == {"detail": LOCKED_FILE}
    assert themes.read(theme) == theme


@pytest.mark.skipif(os.geteuid() == 0, reason="root は権限が無くても書ける")
def test_locked_directory(themes: Themes) -> None:
    """
    保存場所のフォルダの権限が足りないときに, 消せなかったことと一覧を読め
    なかったことを, それぞれの文で伝えることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.start()
    mode = themes.directory.stat().st_mode
    try:
        themes.directory.chmod(0o500)
        refused = themes.edit("DELETE", f"/{theme['id']}", status=500)
        assert refused == {"detail": UNDELETED}
        themes.directory.chmod(0)
        assert themes.call("GET", "", status=500) == {"detail": UNLISTED}
    finally:
        themes.directory.chmod(mode)
    assert themes.read(theme) == theme


@pytest.mark.parametrize(
    ("options", "status", "detail"),
    [
        ('{"a": "\\ud800"}', 400, UNKEEPABLE),
        ('{"\\ud800": 1}', 400, UNKEEPABLE),
        (
            f'{{"a": {"[" * 20}{"]" * 20}}}',
            422,
            "データの読み方の設定の値が正しくありません。"
            "入れ子は 20 段までにしてください。",
        ),
        (f'{{"a": {"[" * 19}{"]" * 19}}}', 201, None),
        ('{"a": "\\ud83d\\ude00", "b": "\\u0000\\u0085\\ufeff"}', 201, None),
        ('{"<<": 1, "=": 2, "null": 3, "1": 4, "": 5}', 201, None),
        ('{"b": 1, "id": 2, "a": {"c": 3, "format_version": 4}}', 201, None),
        (
            '{"a": 1e-7, "b": 1e22, "c": -0.0, "d": 12345678901234567890}',
            201,
            None,
        ),
    ],
)
def test_options_kept(
    themes: Themes, options: str, status: int, detail: Optional[str]
) -> None:
    """
    読み直すと別のものになるか返せなくなる設定は, 何も書かずに断り, 書けた
    設定は同じ値で読めることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    options: str
        データの読み方の設定の JSON
    status: int
        返るはずの状態の数
    detail: Optional[str]
        断る文. 断らないものは None

    Returns
    ----------
    None
    """
    theme = themes.start()
    before = themes.file(theme).read_bytes()
    body = json.dumps(EVALUATION).replace(
        '"source"', f'"options": {options}, "source"'
    )
    response = themes.client.post(
        f"/themes/{theme['id']}/evaluations",
        content=body,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == status, response.text
    found = themes.call("GET", "")["items"][0]
    if detail is None:
        saved = found["evaluations"][1]["data"]["options"]
        assert saved == json.loads(options)
    else:
        assert response.json() == {"detail": detail}
        assert found == theme
        assert themes.file(theme).read_bytes() == before


def test_changed_by_writing_refused(
    themes: Themes, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    書く文字列を読み直すと別の中身になるときに, 何も書かずに断ることを
    確かめる関数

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

    def lossy(record: Theme) -> str:
        return render(record).replace("欠品の割合", "欠品")

    monkeypatch.setattr(theme_store, "render", lossy)
    refused = themes.edit("PUT", f"/{theme['id']}", {"goal": "別"}, 400)
    assert refused == {"detail": UNKEEPABLE}
    assert themes.file(theme).read_bytes() == before


def test_unreadable_request(themes: Themes) -> None:
    """
    壊れた文字の項目の名前と, 深すぎる JSON と, UTF-8 でない内容を, 日本語の
    文で断ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    for content in (
        b'{"goal": "a", "\\ud800": 1}',
        b'{"goal": "\\ud800"}',
        b'{"goal": ' + b"[" * 100_000 + b"]" * 100_000 + b"}",
        b'{"goal": "\xff"}',
    ):
        response = themes.client.post(
            "/themes",
            content=content,
            headers={"content-type": "application/json"},
        )
        assert response.status_code in (400, 422), response.text
        assert response.json()["detail"].endswith("。")
    assert not themes.directory.exists()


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
    assert text.startswith(f"format_version: {FORMAT_VERSION}\nid: ")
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
    assert set(record["evaluations"][0]) == {
        "id",
        "name",
        "metric",
        "guards",
        "method",
        "conditions",
        "data",
        "set_aside",
        "simulated_at",
        "added",
        "dropped",
    }
    question = record["questions"][0]
    assert set(question) == {
        "id",
        "text",
        "kind",
        "evaluation",
        "evaluation_choice",
        "line",
        "margin",
        "compare",
        "problem",
        "passed",
        "begun",
        "borrows",
        "held_digests",
        "separated",
        "uncarried",
        "uncarried_settings",
        "inherited",
        "episodes",
        "started",
        "reused",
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
        if isinstance(route, APIRoute)
        and (route.path.startswith("/themes") or "answer" in route.path)
        for method in route.methods or ()
    ]
    # テーマの API が 15, 層ごとの測定の API が 4, 問題の答えを読むものと確定するもの
    # が 2
    assert len(routes) == 21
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
