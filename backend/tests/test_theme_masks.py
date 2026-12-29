"""
画像を塗り分ける課題で, 評価用の画像を取り分けて次の問いへ進むテスト

評価用の画像が次の学習に入らないことは, 問題の設定の段階が作る書き出しの設定で決ま
る. 段階を代わりのものに替えると確かめられないので, 本物の段階をつないで動かす. 学習
だけは, 重みを決めた小さなモデルで済ませる
"""

import json
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Optional

import ml_inference
import ml_quest
import numpy as np
import pytest
import torch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from ml_eda import export_image_masks
from ml_modelcontrol import build_model
from PIL import Image
from test_measures import sent_evidence
from test_mobile import TOKEN, build_app
from test_theme_folders import KEPT_WORDS, words_of

from ml_studio import answer_api
from ml_studio.theme_folders import folder_contents
from ml_studio.theme_kept import evaluation_changes
from ml_studio.theme_measures import CLASHED, UNGROUPED, UNPAINTED
from ml_studio.theme_pairs import (
    IMAGES,
    MASKS,
    Pair,
    data_items,
    exported_pair,
    is_pair_learned,
    link_pairs,
    mask_classes,
    pair_name,
    pair_of,
    rest_options,
)
from ml_studio.theme_records import (
    Evaluation,
    EvaluationData,
    Metric,
    Positive,
)
from ml_studio.theme_reports import SHARED_DOUBT, SHARED_GROUPS
from ml_studio.theme_rows import data_digest
from ml_studio.theme_separate import OWN_FOLDERS

# 1 つ目と 2 つ目の問題の識別子
FIRST = "aaaaaaaaaaaa"

# 背景のほかの, 領域の値の名前
CLASSES = {1: "きず", 2: "汚れ"}

# 画像の数と大きさ (縦, 横)
COUNT, SIZE = 24, (16, 20)

# 学習用, 検証用, テスト用に分ける割合
SPLIT = {"method": "random", "valid": 0.2, "test": 0.4, "seed": 0}

# 塗り分けの問題にする答え
ANSWERS = (
    ("what", "画素ごとの領域"),
    ("baseline", "今のやり方"),
    ("unit", "pair"),
    ("output", "region"),
    ("target.source", "process"),
    ("target.process.name", "今の塗り分け"),
    ("target.process.settings", "細かさ 1 画素"),
    ("method", "scratch"),
    ("target.kind", "mask"),
    ("evaluation.metric", "iou"),
)


def write_scenes(
    folder: Path, numbers: Sequence[int], suffix: str = "", mark: int = 0
) -> Path:
    """
    予測と正解が 1 枚ごとに少しずつずれる, 画像と領域の組を書く関数

    Parameters
    ----------
    folder: Path
        images と masks を置くフォルダ
    numbers: Sequence[int]
        画像の番号
    suffix: str = ""
        領域の名前の終わりに付ける文字
    mark: int = 0
        画像の中身を変える数 (変えると, 同じ番号でも違う画像になる)

    Returns
    ----------
    folder: Path
        書いたフォルダ
    """
    for name in (IMAGES, MASKS):
        (folder / name).mkdir(parents=True, exist_ok=True)
    for number in numbers:
        value = 1 + number % len(CLASSES)
        random = np.random.default_rng(number + mark)
        image = random.integers(0, 60, (*SIZE, 3))
        # (モデルが領域と予測する四角. 値ごとに決めた色だけが明るい)
        image[2:8, 2:8, value - 1] = 255
        truth = np.zeros(SIZE, dtype=np.uint8)
        left = 2 + number % 4
        truth[2:8, left : left + 6] = value
        Image.fromarray(image.astype(np.uint8)).save(
            folder / IMAGES / f"写真{number:02}.png"
        )
        Image.fromarray(truth).save(
            folder / MASKS / f"写真{number:02}{suffix}.png"
        )

    return folder


def names_of(folder: Any) -> set[str]:
    """
    フォルダの中の画像の, 拡張子を除いた名前を集める関数

    Parameters
    ----------
    folder: Any
        画像か領域のフォルダ

    Returns
    ----------
    names: set[str]
        名前
    """
    return {Path(name).stem for name in folder_contents(Path(folder))}


class Studio:
    """本物の段階をつないだ ML-Studio"""

    def __init__(self, root: Path, app: FastAPI):
        self.root = root
        self.client = TestClient(app, headers={"x-studio-token": TOKEN})

    def call(
        self, method: str, path: str, body: Any = None, status: int = 200
    ) -> Any:
        """
        API を呼び, 決めた状態で答えることを確かめる関数

        Parameters
        ----------
        method: str
            メソッド
        path: str
            /api の後のパス
        body: Any = None
            送る内容
        status: int = 200
            答えの状態

        Returns
        ----------
        found: Any
            応答の JSON
        """
        response = self.client.request(method, f"/api{path}", json=body)
        assert response.status_code == status, response.text

        return response.json()

    def file(self, problem: str) -> Path:
        """
        問題の設定のファイルの場所を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        file: Path
            problem.yaml の場所
        """
        return self.root / "home" / "problems" / problem / "problem.yaml"

    def export(self, problem: str) -> dict[str, Any]:
        """
        問題から作る, 学習用のデータセットの書き出しの設定を返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        export: dict[str, Any]
            分析の段階が使う設定 (inputs, targets, groups, options など)
        """
        problem_file = ml_quest.load_problem(self.file(problem))
        export: dict[str, Any] = ml_quest.recipe_from(problem_file)["export"]

        return export

    def edit(self, problem: str, **export: Any) -> None:
        """
        分析の段階で決めた書き出しの設定を, 問題に書く関数

        Parameters
        ----------
        problem: str
            問題の識別子
        **export: Any
            data.export の項目

        Returns
        ----------
        None
        """
        saved = ml_quest.load_problem(self.file(problem))
        saved["data"]["export"] = {**self.export(problem), **export}
        ml_quest.save_problem(saved, self.file(problem))

    def open(self, folder: Path, **export: Any) -> None:
        """
        1 つ目の問題を作り, 画像と領域のフォルダを入れる関数

        Parameters
        ----------
        folder: Path
            images と masks を並べたフォルダ
        **export: Any
            data.export の項目

        Returns
        ----------
        None
        """
        problem = ml_quest.example_problem("総菜を作る量")
        problem["ml"]["parts"] = [{}]
        for key in ("decision", "basis", "current"):
            problem["action"].pop(key, None)
        problem = ml_quest.answer(problem, "ml.parts.0.role", "predict")
        for key, value in ANSWERS:
            problem = ml_quest.answer(problem, f"ml.parts.0.{key}", value)
        self.file(FIRST).parent.mkdir(parents=True)
        ml_quest.save_problem(problem, self.file(FIRST))
        self.choose(FIRST, folder)
        self.edit(FIRST, **{"split": SPLIT, **export})

    def succeed(self, problem: str) -> None:
        """
        前の問題から引き継がずに書き直す, 成功の基準に答える関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        None
        """
        self.call(
            "PUT",
            f"/problem/problems/{problem}/answers",
            {"id": "verification.success", "value": "見落としが減る"},
        )

    def learn(
        self,
        problem: str,
        bias: float = 0.5,
        classes: Optional[dict[int, str]] = None,
        folder: Optional[Path] = None,
        **changed: Any,
    ) -> str:
        """
        問題のデータを書き出して学習し, 推論まで済ませたことにする関数

        Parameters
        ----------
        problem: str
            問題の識別子
        bias: float = 0.5
            背景と答えやすくする数. 大きいほど, 塗る所が減る
        classes: Optional[dict[int, str]] = None
            塗り分けるクラス. 省くと CLASSES
        folder: Optional[Path] = None
            代わりに学習に使う, images と masks を並べたフォルダ
        **changed: Any
            export_image_masks の設定のうち, 問題の設定から替えるもの

        Returns
        ----------
        bundle: str
            推論パッケージの識別子
        """
        classes = classes or CLASSES
        self.succeed(problem)
        export = self.export(problem)
        place = self.root / f"trained-{problem}-{bias}-{len(classes)}"
        images, masks = (
            (folder / IMAGES, folder / MASKS)
            if folder
            else (export["inputs"], export["targets"])
        )
        info = export_image_masks(
            images,
            masks,
            place / "dataset",
            classes={0: "背景", **classes},
            **{
                "split": export["split"],
                "groups": export["groups"],
                **export["options"],
                **changed,
            },
        )
        height, width = info["entries"]["image"]["shape"][:2]
        spec = {
            "format_version": 1,
            "name": "color",
            "inputs": {"image": {"shape": [2, 3, height, width]}},
            "nodes": {
                "head": {
                    "unit": "nn.Conv2d",
                    "inputs": "image",
                    "params": {
                        "in_channels": 3,
                        "out_channels": len(classes) + 1,
                        "kernel_size": 1,
                    },
                }
            },
            "outputs": {"logits": "head"},
        }
        weight = torch.zeros(len(classes) + 1, 3, 1, 1)
        for index, value in enumerate(classes, start=1):
            weight[index, value - 1] = 1.0
        parts = (weight, torch.tensor([bias] + [0.0] * len(classes)))
        keys = build_model(spec, seed=0).state_dict()
        torch.save(dict(zip(keys, parts, strict=True)), place / "w.pt")
        ml_inference.make_bundle(
            place / "bundle", spec, place / "dataset", place / "w.pt"
        )
        bundle = self.call(
            "POST",
            "/infer/bundles",
            {
                "path": str(place / "bundle"),
                "name": f"色で塗る {bias}",
                "problem": problem,
            },
            201,
        )["id"]
        self.call(
            "POST",
            f"/infer/bundles/{bundle}/predict",
            {"source": export["inputs"]},
            201,
        )

        return str(bundle)

    def choose(self, problem: str, folder: Path) -> None:
        """
        問題のデータを, 別のフォルダに選び直す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        folder: Path
            images と masks を並べたフォルダ

        Returns
        ----------
        None
        """
        path = f"/problem/problems/{problem}/data"
        self.call("POST", path, {"path": str(folder)})

    def held(self, problem: str) -> dict[str, Any]:
        """
        問題のデータに入っている, 評価用の画像の数を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        view: dict[str, Any]
            応答
        """
        found: dict[str, Any] = self.call(
            "GET", f"/studio/problems/{problem}/evaluation-rows"
        )

        return found

    def take(self, problem: str, status: int = 200) -> dict[str, Any]:
        """
        評価用の画像を除いたフォルダに替える関数

        Parameters
        ----------
        problem: str
            問題の識別子
        status: int = 200
            答えの状態

        Returns
        ----------
        view: dict[str, Any]
            応答
        """
        found: dict[str, Any] = self.call(
            "POST", f"/studio/problems/{problem}/evaluation-rows", None, status
        )

        return found

    def draft(self, problem: str) -> dict[str, Any]:
        """
        答えの画面の下書きを読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        draft: dict[str, Any]
            応答
        """
        found: dict[str, Any] = self.call(
            "GET", f"/studio/problems/{problem}/answer"
        )

        return found

    def measure(self, problem: str, **body: Any) -> dict[str, Any]:
        """
        評価用の画像で測る関数

        Parameters
        ----------
        problem: str
            問題の識別子
        **body: Any
            送る項目. kind を省くと「使ってよいか」

        Returns
        ----------
        measured: dict[str, Any]
            応答
        """
        found: dict[str, Any] = self.call(
            "POST",
            f"/studio/problems/{problem}/measurement",
            {"kind": "usable", **body},
        )

        return found

    def answer(
        self,
        problem: str,
        status: int = 201,
        chosen: str = "2",
        **extra: Any,
    ) -> dict[str, Any]:
        """
        測った結果で答えを確定し, 次の問いへ進む関数

        Parameters
        ----------
        problem: str
            問題の識別子
        status: int = 201
            答えの状態
        chosen: str = "2"
            測るクラスの値 (評価がまだ決まっていないときに使う)
        **extra: Any
            上書きする項目

        Returns
        ----------
        answered: dict[str, Any]
            応答
        """
        draft = self.draft(problem)
        evaluation = draft["draft"]["evaluation"]
        first = draft["theme"] is None
        decided = not first and any(
            item["problem"]
            and item["problem"]["id"] == problem
            and item["evaluation"]
            for item in draft["theme"]["questions"]
        )
        if not decided:
            evaluation["metric"]["positive"] = next(
                item
                for item in draft["metrics"][0]["classes"]
                if item["value"] == chosen
            )
        question = {"text": "使ってよいか", "kind": "usable", "line": 0.01}
        sent = {} if decided else {"evaluation": evaluation}
        measured = self.measure(problem, line=0.01, **sent)
        assert measured["measurement"], measured["reason"]
        body = {
            "result": draft["result"]["id"],
            "measurement": measured["measurement"],
            "question": question,
            "conclusion": {
                "answer": "使えそうだが、もっとよく塗りたい。",
                "verdict": measured["draft"]["verdict"] or "unclear",
                "evidence": sent_evidence(measured),
                "limits": measured["draft"]["limits"],
            },
            "next_question": {
                "text": "塗り方を変えると良くなるか",
                "kind": "usable",
            },
            **sent,
            **(
                {"goal": "見落としを減らす"}
                if first
                else {"revision": draft["theme"]["revision"]}
            ),
            **extra,
        }
        answered: dict[str, Any] = self.call(
            "POST", f"/studio/problems/{problem}/answer", body, status
        )

        return answered


@pytest.fixture
def studio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Studio:
    """
    本物の段階をつないだ ML-Studio を用意する関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        環境変数の差し替え

    Returns
    ----------
    studio: Studio
        ML-Studio
    """
    (tmp_path / "empty").mkdir()

    return Studio(tmp_path, build_app(tmp_path, monkeypatch, None))


def evaluation_of(body: dict[str, Any]) -> dict[str, Any]:
    """
    テーマの 1 つ目の評価を取り出す関数

    Parameters
    ----------
    body: dict[str, Any]
        答えの API の応答

    Returns
    ----------
    evaluation: dict[str, Any]
        評価
    """
    evaluation: dict[str, Any] = body["theme"]["evaluations"][0]

    return evaluation


def check_sides(
    studio: Studio, problem: str, evaluation: dict[str, Any], total: int
) -> set[str]:
    """
    次の問題の書き出しの設定が, 評価用の画像を除いた残りの画像と領域だけを指している
    ことを確かめる関数

    Parameters
    ----------
    studio: Studio
        ML-Studio
    problem: str
        次の問題の識別子
    evaluation: dict[str, Any]
        評価
    total: int
        取り分ける前の画像の数

    Returns
    ----------
    held: set[str]
        評価用の画像の名前
    """
    export = studio.export(problem)
    held = names_of(Path(evaluation["data"]["source"]) / IMAGES)
    kept = names_of(export["inputs"])
    assert held and kept and not held & kept
    assert len(held | kept) == total
    # 画像だけでなく, 領域のフォルダも残りの側に替わっている
    assert names_of(export["targets"]) == kept
    contents = [
        set(folder_contents(place).values())
        for place in (
            Path(evaluation["data"]["source"]) / IMAGES,
            Path(export["inputs"]),
        )
    ]
    assert not contents[0] & contents[1]

    return held


def groups_of(numbers: Sequence[int]) -> dict[str, str]:
    """
    2 枚ずつを同じ人の画像とみなす, 画像の名前からまとまりへの表を作る関数

    Parameters
    ----------
    numbers: Sequence[int]
        画像の番号

    Returns
    ----------
    groups: dict[str, str]
        まとまりの表
    """
    return {f"写真{number:02}": f"人{number // 2}" for number in numbers}


@pytest.mark.parametrize("grouped", [False, True])
def test_two_questions(studio: Studio, grouped: bool) -> None:
    """
    取り分けた評価用の画像で測り, 次の問題には残りの画像と領域だけを渡して, 2 つの
    モデルを同じ画像と同じクラスで比べることを確かめる関数

    分析の段階で決めた書き出しの設定には, 元の画像と領域のフォルダの場所が書いてあ
    る. 次の問題でも元のフォルダを指したままだと, 評価用の画像も学習に入る

    Parameters
    ----------
    studio: Studio
        ML-Studio
    grouped: bool
        同じ人の画像などのまとまりごとに分け, 領域の名前の終わりに文字が付くか

    Returns
    ----------
    None
    """
    suffix = "_mask" if grouped else ""
    source = write_scenes(studio.root / "photos", range(COUNT), suffix)
    settings: dict[str, Any] = (
        {
            "groups": groups_of(range(COUNT)),
            "split": {**SPLIT, "method": "group"},
            "options": {"mask_suffix": suffix},
        }
        if grouped
        else {}
    )
    studio.open(source, **settings)
    before = studio.export(FIRST)
    studio.learn(FIRST)

    draft = studio.draft(FIRST)
    assert draft["measures"] is True and draft["unit"] == "件"
    [choice] = draft["metrics"]
    classes = [
        {"value": "1", "name": "きず"},
        {"value": "2", "name": "汚れ"},
    ]
    assert (choice["name"], choice["classes"]) == ("iou", classes)
    assert draft["draft"]["evaluation"]["metric"] == {
        "name": "iou",
        "better": "higher",
        "positive": classes[0],
    }

    # クラスを替えると, 答えだけでなく測り直す
    written = draft["draft"]["evaluation"]
    texts = [
        studio.measure(
            FIRST,
            evaluation={
                **written,
                "metric": {**written["metric"], "positive": item},
            },
            reuse=item is classes[1],
        )["report"]["headline"]
        for item in classes
    ]
    assert texts[0].startswith("「きず」の IoU は ")
    assert texts[1].startswith("「汚れ」の IoU は ")

    # 2 つ目のクラスで測って確定すると, 次の問いも同じクラスで測る
    answered = studio.answer(FIRST)
    assert answered["failure"] is None
    evaluation = evaluation_of(answered)
    assert evaluation["metric"]["positive"] == classes[1]
    second = answered["next"]["problem"]
    held = check_sides(studio, second, evaluation, COUNT)
    after = studio.export(second)
    assert not {after["inputs"], after["targets"]} & {
        before["inputs"],
        before["targets"],
        str(source / IMAGES),
        str(source / MASKS),
    }
    if grouped:
        # まとまりは人ごと評価か残りのどちらかに入り, 学習に使うのは残りの分だけ
        people = groups_of(range(COUNT))
        kept = names_of(after["inputs"])
        assert not {people[name] for name in held} & {
            people[name] for name in kept
        }
        found = exported_pair(str(studio.file(second)))
        assert found is not None and set(found["options"]["groups"]) == kept

    studio.learn(second, bias=2.0)
    measured = studio.measure(second)
    report = measured["report"]
    assert report["metric"] == "「汚れ」の IoU" and report["compared"] is True
    assert report["headline"].startswith("前のモデルより、「汚れ」の IoU が ")
    rows = {row["name"]: row["value"] for row in report["rows"]}
    assert rows["新しいモデル"] == "0.000" and rows["前のモデル"] > "0.3"
    assert f"評価用の同じ {len(held)} 件で測りました" in report["lead"]
    assert measured["worsened"] is True
    words = json.dumps(measured, ensure_ascii=False)
    assert "領域の値" not in words and "行で" not in words


def scenes_of(studio: Studio, problem: str) -> set[str]:
    """
    問題の学習に使う画像を, 画像と領域の両方のフォルダから集める関数

    Parameters
    ----------
    studio: Studio
        ML-Studio
    problem: str
        問題の識別子

    Returns
    ----------
    names: set[str]
        画像の, 拡張子を除いた名前
    """
    export = studio.export(problem)
    names = names_of(export["inputs"])
    assert names_of(export["targets"]) == names

    return names


@pytest.mark.parametrize("path", ["back", "open", "same"])
def test_switched_evaluation(studio: Studio, path: str) -> None:
    """
    次の問いで別のものを測り, 前の評価に戻っても, 同じ評価のモデルと同じ画像で比べ, ど
    の評価に使う画像も領域も, その後の学習に入らないことを確かめる関数

    Parameters
    ----------
    studio: Studio
        ML-Studio
    path: str
        測るものの替え方. 前の評価に戻ってもう一度替える back, 問題の無い問いを挟む
        open, 同じものを測った後で替える same

    Returns
    ----------
    None
    """
    count = 60
    source = write_scenes(studio.root / "photos", range(count))
    whole = names_of(source / IMAGES)
    studio.open(source)
    studio.learn(FIRST)
    biases = {FIRST: 0.5}
    taken: list[set[str]] = []

    def go(problem: str, choice: Optional[str], **extra: Any) -> Any:
        asked = {"text": f"{len(biases)} の次", "kind": "usable"}
        if choice is not None:
            asked["evaluation_choice"] = choice
        # 別のものとして, 別のクラスで測る
        chosen = "2" if problem == FIRST else "1"
        found = studio.answer(
            problem, chosen=chosen, next_question=asked, **extra
        )
        assert found["failure"] is None
        for item in found["theme"]["evaluations"][len(taken) :]:
            assert item["set_aside"] is not None
            taken.append(names_of(Path(item["data"]["source"]) / IMAGES))
        return found

    def learn(problem: str) -> str:
        # 測り終えた評価に使う画像は, 学習に使うデータのどこにも無い
        assert scenes_of(studio, problem) == whole.difference(*taken)
        biases[problem] = 0.5 + len(biases) / 10
        studio.learn(problem, bias=biases[problem])
        return problem

    def compared(problem: str, other: Optional[str], index: int) -> None:
        seen, measured = studio.draft(problem), studio.measure(problem)
        assert (seen["previous"] and seen["previous"]["id"]) == other
        assert measured["report"]["compared"] is (other is not None)
        words = f"評価用の同じ {len(taken[index])} 件で測りました"
        assert words in measured["report"]["lead"]

    if path == "open":
        theme = go(FIRST, "new", with_problem=False)["theme"]
        last = theme["questions"][-1]
        body = {
            "revision": theme["revision"],
            "question": {"text": last["text"], "kind": "describe"},
            "conclusion": {"answer": "分かった", "limits": []},
            "next_question": {"text": "その次", "kind": "usable"},
        }
        place = f"/studio/themes/{theme['id']}/questions"
        theme = studio.call("POST", f"{place}/{last['id']}/answer", body, 201)
        theme = theme["theme"]
        last = theme["questions"][-1]
        assert last["evaluation_choice"] == "new"
        theme = studio.call(
            "POST",
            f"{place}/{last['id']}/problem",
            {"revision": theme["revision"]},
            201,
        )
        third = learn(theme["questions"][-1]["problem"]["id"])
        assert studio.draft(third)["previous"] is None
        fourth = learn(go(third, None)["next"]["problem"])
        assert len(taken) == 2 and not taken[0] & taken[1]
        compared(fourth, third, 1)
        return

    first = go(FIRST, "new" if path == "back" else None)
    used = first["theme"]["evaluations"][0]["id"]
    second = learn(first["next"]["problem"])
    if path == "same":
        compared(second, FIRST, 0)
        third = learn(go(second, "new")["next"]["problem"])
        assert studio.draft(third)["previous"] is None
        learn(go(third, None)["next"]["problem"])
        assert len(taken) == 2 and not taken[0] & taken[1]
        return
    done = go(second, used)
    assert len(taken) == 2 and not taken[0] & taken[1]
    third = learn(done["next"]["problem"])
    compared(third, FIRST, 0)
    other = done["theme"]["evaluations"][1]["id"]
    fourth = learn(go(third, other)["next"]["problem"])
    compared(fourth, second, 1)


def test_refilled_pairs(studio: Studio) -> None:
    """
    前の評価に戻った問いで, 画像と領域を全て入れ直すと, 2 つの評価に使う画像の数を知
    らせて, どちらも除けることを確かめる関数

    Parameters
    ----------
    studio: Studio
        ML-Studio

    Returns
    ----------
    None
    """
    source = write_scenes(studio.root / "photos", range(60))
    whole = names_of(source / IMAGES)
    studio.open(source)
    studio.learn(FIRST)
    asked = {"text": "次の問い", "kind": "usable", "evaluation_choice": "new"}
    done = studio.answer(FIRST, chosen="2", next_question=asked)
    before = done["next"]["problem"]
    studio.learn(before, bias=0.6)
    asked["evaluation_choice"] = done["theme"]["evaluations"][0]["id"]
    done = studio.answer(before, chosen="1", next_question=asked)
    problem = done["next"]["problem"]
    first, second = [
        names_of(Path(item["data"]["source"]) / IMAGES)
        for item in done["theme"]["evaluations"]
    ]
    assert first and second and not first & second
    assert scenes_of(studio, problem) == whole - first - second
    assert studio.held(problem)["replaced"] is False

    studio.choose(problem, source)
    assert scenes_of(studio, problem) == whole
    found = studio.held(problem)
    assert found["rows"] == found["total"] == len(first | second)
    assert found["replaced"] is True
    studio.take(problem)
    assert scenes_of(studio, problem) == whole - first - second
    assert studio.held(problem)["replaced"] is False


def test_apart_folders(studio: Studio) -> None:
    """
    画像と領域を離れたフォルダに置いた課題でも, 次の問題には残りの画像と領域だけを
    渡すことを確かめる関数

    Parameters
    ----------
    studio: Studio
        ML-Studio

    Returns
    ----------
    None
    """
    source = write_scenes(studio.root / "photos", range(COUNT))
    masks = studio.root / "labels" / "regions"
    masks.parent.mkdir()
    (source / MASKS).rename(masks)
    studio.open(source / IMAGES, targets=str(masks))
    studio.learn(FIRST)
    answered = studio.answer(FIRST)
    evaluation = evaluation_of(answered)
    assert evaluation["set_aside"]["original"]["options"] == {
        "masks": str(masks)
    }
    second = answered["next"]["problem"]
    check_sides(studio, second, evaluation, COUNT)
    studio.learn(second, bias=2.0)
    assert studio.measure(second)["report"]["compared"] is True

    # 離れた領域のフォルダに戻しても, 評価用の画像が入っていることに気付く
    studio.edit(second, inputs=str(source / IMAGES), targets=str(masks))
    assert (
        studio.held(second)["rows"]
        == evaluation["set_aside"]["evaluation_rows"]
    )


@pytest.mark.parametrize(
    ("added", "answered_first"), [(False, True), (True, True), (True, False)]
)
def test_original_folder_is_told(
    studio: Studio, added: bool, answered_first: bool
) -> None:
    """
    評価用の画像も入っているフォルダに選び直すと, 学習の前に知らせ, 押すと残りの画像
    と領域だけに替わることを確かめる関数

    Parameters
    ----------
    studio: Studio
        ML-Studio
    added: bool
        元のフォルダに, 新しい画像を足してから選び直すか
    answered_first: bool
        選び直す前に, 前の問題から引き継がない成功の基準に答えるか

    Returns
    ----------
    None
    """
    source = write_scenes(studio.root / "photos", range(COUNT), "_mask")
    studio.open(source, options={"mask_suffix": "_mask"})
    studio.learn(FIRST)
    answered = studio.answer(FIRST)
    evaluation, second = evaluation_of(answered), answered["next"]["problem"]
    held = check_sides(studio, second, evaluation, COUNT)
    if answered_first:
        studio.succeed(second)
    assert studio.held(second)["rows"] == 0

    total = COUNT + 6 if added else COUNT
    write_scenes(source, range(COUNT, total), "_mask")
    studio.choose(second, source)
    assert names_of(studio.export(second)["inputs"]) >= held
    view = studio.held(second)
    assert (view["rows"], view["rest_rows"]) == (len(held), total - len(held))
    assert view["unit"] == "件"
    studio.take(second)
    assert check_sides(studio, second, evaluation, total) == held
    assert studio.held(second)["rows"] == 0


def test_own_folders_are_told(studio: Studio) -> None:
    """
    分析の段階で選んだ画像と領域のフォルダは, 問題のデータを替えても残るので, 替わっ
    たことにせず, 選び直すフォルダを伝えることを確かめる関数

    Parameters
    ----------
    studio: Studio
        ML-Studio

    Returns
    ----------
    None
    """
    source = write_scenes(studio.root / "photos", range(COUNT))
    studio.open(source)
    studio.learn(FIRST)
    answered = studio.answer(FIRST)
    evaluation, second = evaluation_of(answered), answered["next"]["problem"]
    studio.succeed(second)
    studio.edit(
        second, inputs=str(source / IMAGES), targets=str(source / MASKS)
    )
    assert studio.held(second)["rows"] > 0

    words = studio.take(second, 409)["detail"]
    start, *_ = OWN_FOLDERS.split("{}")
    assert words.startswith(start)
    images, masks = [
        next(
            place
            for place in (studio.root / "ml-studio-home").rglob(name)
            if str(place) in words
        )
        for name in (IMAGES, MASKS)
    ]
    # まだ入っているので, 知らせは出たまま. 伝えたフォルダに替えると消える
    assert studio.held(second)["rows"] > 0
    studio.edit(second, inputs=str(images), targets=str(masks))
    assert studio.held(second)["rows"] == 0
    check_sides(studio, second, evaluation, COUNT)


def test_stopped_before_learning(
    studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    次の問題の学習に使うフォルダが残りの側になっていなければ, 作った問題を消して止
    め, 理由と次にすることを出すことを確かめる関数

    Parameters
    ----------
    studio: Studio
        ML-Studio
    monkeypatch: pytest.MonkeyPatch
        問題のフォルダを読む処理の差し替え

    Returns
    ----------
    None
    """
    studio.open(write_scenes(studio.root / "photos", range(COUNT)))
    studio.learn(FIRST)
    before = exported_pair(str(studio.file(FIRST)))

    async def read_first(*_: Any) -> Any:
        """
        どの問題でも, 1 つ目の問題のフォルダを返す関数

        Parameters
        ----------
        *_: Any
            渡された値

        Returns
        ----------
        source: Any
            1 つ目の問題の画像と領域
        """
        return before

    with monkeypatch.context() as patch:
        patch.setattr("ml_studio.theme_rows.learned_source", read_first)
        answered = studio.answer(FIRST)
    assert answered["failure"] == answer_api.NOT_SEPARATED
    assert answered["next"]["problem"] is None
    problems = studio.call("GET", "/problem/problems")
    assert [item["id"] for item in problems] == [FIRST]


@pytest.mark.parametrize("reason", ["moved", "unpainted", "ungrouped"])
def test_not_compared(studio: Studio, reason: str) -> None:
    """
    前のモデルと比べられないときは, 2 つの IoU を並べず, 理由と次にできることを出すこ
    とを確かめる関数

    Parameters
    ----------
    studio: Studio
        ML-Studio
    reason: str
        比べられない訳. moved は領域の値が別のクラスを指すとき, unpainted は測るクラ
        スを塗り分けないとき, ungrouped は評価用の画像のまとまりが分からないとき

    Returns
    ----------
    None
    """
    studio.open(write_scenes(studio.root / "photos", range(COUNT)))
    studio.learn(FIRST)
    second = studio.answer(FIRST)["next"]["problem"]
    if reason == "moved":
        studio.learn(second, classes={1: "汚れ", 2: "きず"})
        measured = studio.measure(second)
        report = measured["report"]
        assert report["compared"] is False
        assert "片方のモデルでは「" in report["headline"]
        assert report["detail"] is not None
        names = [row["name"] for row in report["rows"] if row["value"]]
        assert names == ["新しいモデル"]
        # 答えに残す根拠にも, 前のモデルの IoU を書かない
        [found, *_] = measured["draft"]["evidence"]
        assert "前のモデルとは比べられませんでした。" in found["text"]
        assert "前のモデルが" not in found["text"]
        return
    if reason == "unpainted":
        only = write_scenes(studio.root / "only", range(0, COUNT, 2))
        studio.learn(second, classes={1: "きず"}, folder=only)
        words = UNPAINTED.format("汚れ")
    else:
        studio.learn(
            second,
            groups=groups_of(range(COUNT)),
            split={**SPLIT, "method": "group"},
        )
        words = UNGROUPED
    measured = studio.measure(second)
    assert (measured["reason"], measured["report"]) == (words, None)


def test_groups_added_later(studio: Studio) -> None:
    """
    まとまりなしで取り分けた評価でも, 次の問題のまとまりの表に評価用の画像の分があれ
    ば, 学習し直さずに測れることを確かめる関数

    同じ人の画像が評価と学習の両方にあると, 新しい人の画像より良く見える. 測れるよう
    になったことだけを伝えず, 答えの限界にも残す

    Parameters
    ----------
    studio: Studio
        ML-Studio

    Returns
    ----------
    None
    """
    studio.open(write_scenes(studio.root / "photos", range(COUNT)))
    studio.learn(FIRST)
    answered = studio.answer(FIRST)
    second = answered["next"]["problem"]
    [held, rest] = [
        names_of(folder)
        for folder in (
            Path(evaluation_of(answered)["data"]["source"]) / IMAGES,
            studio.export(second)["inputs"],
        )
    ]
    people = groups_of(range(COUNT))
    # 評価用の画像の分が 1 枚でも足りなければ, まとまりを付けたことにしない
    short = {name: people[name] for name in rest | set(sorted(held)[1:])}
    split = {**SPLIT, "method": "group"}
    studio.edit(second, groups=short, split=split)
    studio.learn(second)
    assert studio.measure(second)["reason"] == UNGROUPED

    studio.edit(second, groups=people, split=split)
    measured = studio.measure(second)
    report = measured["report"]
    assert report["compared"] is True and measured["reason"] is None
    assert f"評価用の同じ {len(held)} 件で測りました" in report["lead"]
    assert {people[name] for name in held} & {people[name] for name in rest}
    assert SHARED_GROUPS in report["notes"]
    assert SHARED_GROUPS in measured["draft"]["limits"]
    # 答えだけを求め直しても注意は消えず, 線に届いていても「使ってよい」とは言い切
    # らない
    again = studio.measure(second, line=0.01, reuse=True)
    assert SHARED_GROUPS in again["draft"]["limits"]
    assert again["draft"]["verdict"] == "unclear"
    assert SHARED_DOUBT.removeprefix("ただし、") in again["draft"]["answer"]

    # 同じ人の画像が学習に無ければ, 知らせない
    alone = {**people, **{name: f"別の人 {name}" for name in held}}
    studio.edit(second, groups=alone, split=split)
    measured = studio.measure(second)
    assert measured["report"]["compared"] is True
    assert SHARED_GROUPS not in measured["report"]["notes"]


def test_renumbered_images(studio: Studio) -> None:
    """
    名前が同じで中身の違う画像があるときは, まとまりを付けないことを確かめる関数

    番号を振り直したフォルダに替えると, 表の行は新しいフォルダの画像を指す. 名前だけ
    で合わせると, 評価用の画像に別の画像のまとまりが付き, 幅が違う数になる

    Parameters
    ----------
    studio: Studio
        ML-Studio

    Returns
    ----------
    None
    """
    studio.open(write_scenes(studio.root / "photos", range(COUNT)))
    studio.learn(FIRST)
    second = studio.answer(FIRST)["next"]["problem"]
    other = write_scenes(studio.root / "others", range(COUNT), mark=100)
    people = groups_of(range(COUNT))
    studio.choose(second, other)
    settings = {
        "inputs": str(other / IMAGES),
        "targets": str(other / MASKS),
        "groups": people,
        "split": {**SPLIT, "method": "group"},
    }
    studio.edit(second, **settings)
    studio.learn(second, bias=2.0)
    assert studio.measure(second)["reason"] == CLASHED

    # 重ならない名前にして, 評価用の画像の分も表に書けば測れる
    apart = studio.root / "apart"
    for side in (IMAGES, MASKS):
        (apart / side).mkdir(parents=True)
        for file in (other / side).iterdir():
            shutil.copy(file, apart / side / f"新しい{file.name}")
    names = {f"新しい{name}": f"新しい{people[name]}" for name in people}
    studio.choose(second, apart)
    studio.edit(
        second,
        **{
            **settings,
            "inputs": str(apart / IMAGES),
            "targets": str(apart / MASKS),
            "groups": {**people, **names},
        },
    )
    measured = studio.measure(second)
    assert measured["reason"] is None
    assert measured["report"]["compared"] is True


def test_learned_images_are_left_out(studio: Studio) -> None:
    """
    評価用の画像も入ったフォルダのまま学習したら, その画像を外して測り, 「行」とは書
    かないことを確かめる関数

    Parameters
    ----------
    studio: Studio
        ML-Studio

    Returns
    ----------
    None
    """
    source = write_scenes(studio.root / "photos", range(COUNT))
    studio.open(source)
    studio.learn(FIRST)
    second = studio.answer(FIRST)["next"]["problem"]
    studio.choose(second, source)
    # 前と同じ分け方では, 評価用の画像がまたテスト用になり, 学習に使われない
    studio.learn(second, bias=2.0, split={**SPLIT, "seed": 1})
    measured = studio.measure(second, line=0.3)
    words = words_of(measured)
    assert "新しいモデルが学習に使った " in measured["report"]["lead"]
    assert "データを外す前は " in words
    for word in KEPT_WORDS:
        words = words.replace(word, "")
    assert "行" not in words


def test_resized_images(studio: Studio) -> None:
    """
    大きさをそろえて学習したモデルでも, 学習に使った画像が今のフォルダにあるかを見分
    けることを確かめる関数

    Parameters
    ----------
    studio: Studio
        ML-Studio

    Returns
    ----------
    None
    """
    source = write_scenes(studio.root / "photos", range(COUNT))
    steps = {"image": [{"op": "resize", "height": 8, "width": 10}]}
    studio.open(source, options={"item_steps": steps})
    studio.learn(FIRST)
    dataset = studio.root / f"trained-{FIRST}-0.5-2" / "bundle" / "dataset"
    pair = Pair(source / IMAGES, source / MASKS)
    digest = data_digest(str(source))
    assert digest is not None
    assert is_pair_learned(dataset, pair, digest) is True
    write_scenes(source, range(COUNT), mark=100)
    changed = data_digest(str(source))
    assert changed is not None and changed != digest
    assert is_pair_learned(dataset, pair, changed) is False
    shutil.rmtree(dataset)
    assert is_pair_learned(dataset, pair, changed) is None


def test_link_pairs(tmp_path: Path) -> None:
    """
    画像と領域を組のまま置き, 除いた画像の領域も, 組にならないファイルも置かないこと
    を確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    source = write_scenes(tmp_path / "photos", range(6), "_mask")
    (source / IMAGES / "メモ.txt").write_text("撮影の記録", encoding="utf-8")
    (source / MASKS / "写真05_mask.png").unlink()
    options: dict[str, Any] = {
        "mask_suffix": "_mask",
        "groups": groups_of(range(6)),
    }
    data = EvaluationData(
        source=str(source), loader="image_folder", options=options
    )
    pair = pair_of(data)
    assert pair == Pair(source / IMAGES, source / MASKS, "_mask")
    digest = folder_contents(source / IMAGES)["写真00.png"]
    assert len(data_items(data)) == 6 and digest in data_items(data)
    stems = link_pairs(pair, tmp_path / "rest", {digest})
    kept = {f"写真0{number}" for number in range(1, 6)}
    assert stems == names_of(tmp_path / "rest" / IMAGES) == kept
    assert names_of(tmp_path / "rest" / MASKS) == kept - {"写真05"}
    assert rest_options(options, stems) == {
        "groups": {name: groups_of(range(6))[name] for name in kept}
    }
    assert rest_options(None, stems) == {}

    # 同じ名前の画像が 2 つあると, どの領域と組にするか決まらない
    shutil.copy(source / IMAGES / "写真01.png", source / IMAGES / "写真01.bmp")
    with pytest.raises(ValueError, match="同じファイル"):
        link_pairs(pair, tmp_path / "again", set())


def test_pair_folders(tmp_path: Path) -> None:
    """
    データの場所と読み方から, 画像と領域のフォルダを決め, 離れた領域の中身が替わった
    ことにも気付くことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    source = write_scenes(tmp_path / "photos", range(3))
    images, masks = str(source / IMAGES), str(source / MASKS)

    def data(
        place: str, options: Optional[dict[str, Any]] = None
    ) -> EvaluationData:
        """
        画像のフォルダのデータを作る関数

        Parameters
        ----------
        place: str
            データの場所
        options: Optional[dict[str, Any]] = None
            読み方の設定

        Returns
        ----------
        found: EvaluationData
            データ
        """
        return EvaluationData(
            source=place, loader="image_folder", options=options
        )

    assert pair_of(data(str(source))) == Pair(Path(images), Path(masks))
    # 画像の分類のフォルダと, 分類の読み方の設定のあるデータは, 組とみなさない
    assert pair_of(data(images)) is None
    assert pair_of(data(str(source), {"labels": True})) is None
    assert pair_of(data(str(tmp_path / "無い"))) is None
    apart = data(images, {"masks": masks})
    assert pair_of(apart) == Pair(Path(images), Path(masks))
    assert (pair_name(apart), pair_name(data(images))) == ("photos", IMAGES)

    before = data_digest(images, apart.options)
    assert before not in (None, data_digest(images))
    Image.fromarray(np.ones(SIZE, dtype=np.uint8)).save(
        source / MASKS / "写真00.png"
    )
    assert data_digest(images, apart.options) != before
    shutil.rmtree(masks)
    assert data_digest(images, apart.options) is None


@pytest.mark.parametrize(
    ("values", "names", "found"),
    [
        ([0, 1], None, [("1", "1")]),
        ([0, 1, 5], ["背景", "きず", "5"], [("1", "きず"), ("5", "5")]),
        # 値がほかのクラスの名前と同じなら, 推論の段階が取り違えないように名前で渡す
        ([0, 1, 2], ["背景", "2", "汚れ"], [("1", "2"), ("汚れ", "汚れ")]),
        ([1, 2], ["きず", "汚れ"], [("1", "きず"), ("2", "汚れ")]),
        (None, None, []),
    ],
)
def test_mask_classes(
    values: Any, names: Any, found: list[tuple[str, str]]
) -> None:
    """
    背景のほかのクラスだけを, 値と名前で選べることを確かめる関数

    Parameters
    ----------
    values: Any
        領域の値
    names: Any
        値の名前
    found: list[tuple[str, str]]
        選べるクラスの, 値と名前

    Returns
    ----------
    None
    """
    output = {"form": "mask", "classes": names}
    description = {"output": output, "items": {"values": values}}
    classes = mask_classes({"description": description})
    assert [(item["value"], item["name"]) for item in classes] == found
    output["form"] = "class"
    assert mask_classes({"description": description}) == []


def test_class_is_changed() -> None:
    """
    確定した後に測るクラスを替えたら, 前のクラスを名前で伝えることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    before, now = [
        Evaluation(
            id="e1",
            name="見落とし",
            metric=Metric(name="iou", better="higher", positive=positive),
            method="human",
        )
        for positive in (
            Positive(value="1", name="きず"),
            Positive(value="2", name="2"),
        )
    ]
    [change] = evaluation_changes(before, now)
    assert change.was == "測るクラスが「きず」"
    [change] = evaluation_changes(now, before)
    assert change.was == "測るクラスが「領域の値 2」"
    assert not evaluation_changes(now, now)


def test_metric_without_class() -> None:
    """
    クラスを決めない項目では, positive を記録に書かないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    metric = Metric(name="accuracy", better="higher")
    assert metric.model_dump() == {"name": "accuracy", "better": "higher"}
