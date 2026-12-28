"""
同じ問題で作った 3 つ以上のモデルを, 本物の段階をつないで並べるテスト

どの行で測ったか, 学習に使った行が混ざっていないかは, 問題の設定と推論の段階が決め
る. 段階を代わりのものに替えると確かめられないので, 本物の段階をつないで動かす. 学習
だけは, 重みを決めた小さなモデルで済ませる
"""

from pathlib import Path
from typing import Any, Optional

import ml_eda
import ml_inference
import ml_quest
import numpy as np
import pytest
import torch
from ml_modelcontrol import build_model
from test_measures import sent_evidence
from test_mobile import build_app
from test_theme_masks import FIRST, Studio, write_scenes

from ml_studio.theme_candidates import PICKED

# 入力の列と, 解約するかを決める列
COLUMNS = ("months", "inquiries", "monthly_fee")
TARGET = "churned"

# 損得で行動を決めない, 当たった割合で測る問題にする答え
ANSWERS = (
    ("action.decision", {"type": "none"}),
    ("ml.parts.0.evaluation.metric", "accuracy"),
)

# 行の数
ROWS = 1200

# モデルの名前と, 入力の列ごとの重み. 解約は初めの 2 つの列の和で決まるので, 「2 つの
# 列」が一番よく当たる
MODELS = {
    "1 つの列": (1.0, 0.0, 0.0),
    "2 つの列": (1.0, 1.0, 0.0),
    "関係の無い列": (0.0, 0.0, 1.0),
}


class Tables(Studio):
    """表の課題で, 重みを決めたモデルを何個でも作れる ML-Studio"""

    def begin(self) -> None:
        """
        1 つ目の問題を作り, 表を入れる関数

        Returns
        ----------
        None
        """
        random = np.random.default_rng(0)
        values = random.normal(size=(ROWS, len(COLUMNS)))
        marks = values[:, 0] + values[:, 1] + random.normal(size=ROWS) * 0.5
        lines = [",".join(("member_id", *COLUMNS, TARGET))]
        lines += [
            ",".join(
                (
                    f"m{place}",
                    *(f"{value:.4f}" for value in row),
                    "yes" if mark > 0 else "no",
                )
            )
            for place, (row, mark) in enumerate(
                zip(values, marks, strict=True)
            )
        ]
        table = self.root / "churn.csv"
        table.write_text("\n".join(lines) + "\n", encoding="utf-8")
        problem = ml_quest.example_problem("解約の引き止め")
        for key, value in ANSWERS:
            problem = ml_quest.answer(problem, key, value)
        self.file(FIRST).parent.mkdir(parents=True)
        ml_quest.save_problem(problem, self.file(FIRST))
        self.choose(FIRST, table)
        self.call(
            "PUT",
            f"/problem/problems/{FIRST}/answers",
            {"id": "information.known", "value": list(COLUMNS)},
        )

    def make(
        self, problem: str, name: str, source: Optional[Path] = None
    ) -> str:
        """
        問題のデータを書き出して学習し, 推論まで済ませたことにする関数

        Parameters
        ----------
        problem: str
            問題の識別子
        name: str
            モデルの名前 (MODELS の鍵)
        source: Optional[Path] = None
            代わりに学習に使う表. 省くと問題のデータ. 渡すと, 問題の手順とは違う分け
            方で学習に使う行を選ぶ

        Returns
        ----------
        result: str
            推論の結果の識別子
        """
        self.succeed(problem)
        start = ml_quest.recipe_from(ml_quest.load_problem(self.file(problem)))
        recipe, table = start["recipe"], Path(source or start["load"]["path"])
        if source is not None:
            recipe["split"]["seed"] += 1
        place = self.root / f"trained-{problem}-{name}"
        ml_eda.export_dataset(
            ml_eda.load_data(table), recipe, place / "dataset"
        )
        spec = {
            "format_version": 1,
            "name": "linear",
            "inputs": {"features": {"shape": [2, len(COLUMNS)]}},
            "nodes": {
                "head": {
                    "unit": "nn.Linear",
                    "inputs": "features",
                    "params": {
                        "in_features": len(COLUMNS),
                        "out_features": 2,
                    },
                }
            },
            "outputs": {"logits": "head"},
        }
        weight = torch.stack(
            [torch.zeros(len(COLUMNS)), torch.tensor(MODELS[name])]
        )
        keys = build_model(spec, seed=0).state_dict()
        parts = (weight, torch.zeros(2))
        torch.save(dict(zip(keys, parts, strict=True)), place / "w.pt")
        ml_inference.make_bundle(
            place / "bundle", spec, place / "dataset", place / "w.pt"
        )
        bundle = self.call(
            "POST",
            "/infer/bundles",
            {
                "path": str(place / "bundle"),
                "name": name,
                "problem": problem,
            },
            201,
        )["id"]
        made = self.call(
            "POST",
            f"/infer/bundles/{bundle}/predict",
            {"source": str(table)},
            201,
        )

        return str(made["id"])


@pytest.fixture
def tables(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tables:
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
    tables: Tables
        ML-Studio
    """
    (tmp_path / "empty").mkdir()

    return Tables(tmp_path, build_app(tmp_path, monkeypatch, None))


def rows_of(found: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """
    並べた表の行を, モデルの名前で引けるようにする関数

    Parameters
    ----------
    found: dict[str, Any]
        測った応答

    Returns
    ----------
    rows: dict[str, dict[str, Any]]
        名前ごとの行
    """
    return {row["name"]: row for row in found["lineup"]["rows"]}


def test_three_tables(tables: Tables) -> None:
    """
    3 つのモデルを, どれも学習に使っていない同じ行で測って選び, 次の問いでも前のモデル
    と並べられることを確かめる関数

    Parameters
    ----------
    tables: Tables
        ML-Studio

    Returns
    ----------
    None
    """
    tables.begin()
    results = {name: tables.make(FIRST, name) for name in MODELS}
    draft = tables.draft(FIRST)
    # 初めは, 一番新しい結果のモデルを選んでおく
    assert draft["result"]["id"] == results["関係の無い列"]
    assert draft["models"] == len(MODELS)
    sent = {"evaluation": draft["draft"]["evaluation"]}
    newest = tables.measure(FIRST, line=0.7, **sent)
    rows = rows_of(newest)
    assert {row["result"] for row in rows.values()} == set(results.values())
    assert rows["関係の無い列"]["chosen"] and not newest["lineup"]["left"]
    assert newest["draft"]["verdict"] == "bad"
    for name in ("1 つの列", "2 つの列"):
        assert rows[name]["side"] == "reached"

    chosen = results["2 つの列"]
    picked = tables.measure(FIRST, line=0.7, chosen=chosen, **sent)
    # どのモデルを選んでも, 測る行と値は替わらない
    assert picked["report"]["lead"] == newest["report"]["lead"]
    values = {name: row["value"] for name, row in rows.items()}
    assert {
        name: row["value"] for name, row in rows_of(picked).items()
    } == values
    assert picked["report"]["rows"][0]["value"] == values["2 つの列"]
    choose = tables.measure(FIRST, kind="choose", chosen=chosen, **sent)
    assert choose["undecided"] is None
    assert choose["draft"]["answer"].startswith("「2 つの列」を選びます。")

    answered = tables.call(
        "POST",
        f"/studio/problems/{FIRST}/answer",
        {
            **sent,
            "goal": "解約を減らす",
            "result": chosen,
            "chosen": chosen,
            "measurement": picked["measurement"],
            "question": {"text": "使えるか", "kind": "usable", "line": 0.7},
            "conclusion": {
                "answer": "2 つの列を使うモデルに決める。",
                "verdict": picked["draft"]["verdict"],
                "evidence": sent_evidence(picked),
                "limits": picked["draft"]["limits"],
            },
            "next_question": {
                "text": "作り直すと良くなるか",
                "kind": "choose",
                "compare": ["新しいモデル", "前のモデル"],
            },
        },
        201,
    )
    # 何と比べて選んだかと, 選んだために良く見えているおそれが, 答えに残る
    saved = answered["theme"]["questions"][0]["conclusions"][-1]
    text = saved["evidence"][0]["text"]
    assert all(
        f"「{name}」が {value}" in text for name, value in values.items()
    )
    assert PICKED.format(len(MODELS)) in saved["limits"]

    # 次の問いでは, 前の問いで選んだモデルが前のモデルになる
    problem = answered["next"]["problem"]
    again = {
        name: tables.make(problem, name) for name in ("2 つの列", "1 つの列")
    }
    # 評価用の行を学習に使ったモデルは, 並べずに理由を出す
    whole = tables.make(problem, "関係の無い列", tables.root / "churn.csv")
    found = tables.measure(
        problem, kind="choose", margin=0.0, chosen=again["2 つの列"]
    )
    lineup, rows = found["lineup"], rows_of(found)
    assert lineup["compares"] and set(rows) == {*again, "前のモデル"}
    assert rows["前のモデル"]["value"] == values["2 つの列"]
    assert rows["2 つの列"]["gap"] == "0.000"
    assert rows["1 つの列"]["side"] == "missed"
    assert [item["result"] for item in lineup["left"]] == [whole]
    assert lineup["left"][0]["reason"]


def test_three_masks(tables: Tables) -> None:
    """
    塗り分けの課題でも, 作ったモデルを同じ画像で測って並べることを確かめる関数

    Parameters
    ----------
    tables: Tables
        ML-Studio

    Returns
    ----------
    None
    """
    tables.open(write_scenes(tables.root / "scenes", range(80)))
    for bias in (0.5, 0.7, 5.0):
        tables.learn(FIRST, bias)
    draft = tables.draft(FIRST)
    assert draft["models"] == 3
    evaluation = draft["draft"]["evaluation"]
    evaluation["metric"]["positive"] = draft["metrics"][0]["classes"][0]
    sent = {"evaluation": evaluation}
    found = tables.measure(FIRST, line=0.01, **sent)
    rows = rows_of(found)
    assert not found["lineup"]["left"] and len(rows) == 3
    # 何も塗らないモデルは, 塗れているモデルよりはっきり悪い
    assert rows["色で塗る 5.0"]["chosen"]
    assert rows["色で塗る 0.5"]["side"] == "reached"
    assert found["draft"]["verdict"] != "good"
    # 塗れている 2 つは差が無いので, どちらにするかは言い切らない
    chosen = rows["色で塗る 0.5"]["result"]
    picked = tables.measure(FIRST, kind="choose", chosen=chosen, **sent)
    reason = picked["undecided"]["reason"]
    assert "「色で塗る 0.7」" in reason and "「色で塗る 5.0」" not in reason
