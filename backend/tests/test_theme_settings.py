"""
比べる 2 つのモデルで学習の設定が違うときに, その違いを出すことのテスト
"""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Optional

import ml_dashboard
import pytest
from test_answers import RESULT
from test_measures import SECOND, Measuring

from ml_studio.theme_reports import SETTINGS_HEAD, settings_text
from ml_studio.theme_settings import SETTING_NAMES, changed_settings

# 前のモデルを学習した設定 (使う節だけ). 場所は問題ごとに違う
BEFORE: dict[str, Any] = {
    "experiment": {"name": "churn", "output_dir": "outputs", "seed": 0},
    "optimizer": {"name": "Adam", "params": {"lr": 0.001}},
    "scheduler": {"name": None, "params": {}},
    "trainer": {
        "epochs": 50,
        "monitor": "valid/loss",
        "progress_bar": True,
        "early_stopping": {"use": True, "patience": 10},
        "ema": {"decay": None, "use_buffers": False},
    },
    "data": {"dataset": "/前/outputs/dataset", "batch_size": 64},
    "model": {"spec": "models/model.yaml"},
}

# エポック数だけが違うときの文
EPOCHS = (
    "学習の設定が、前のモデルと違います（エポック数は 50 から 200）。差には、この違い"
    "の影響も入っているかもしれません。"
)


def after(**sections: dict[str, Any]) -> dict[str, Any]:
    """
    前のモデルの設定から, 節の中の一部を変えた設定を作る関数

    Parameters
    ----------
    **sections: dict[str, Any]
        節ごとの, 変える項目

    Returns
    ----------
    config: dict[str, Any]
        設定
    """
    config = {
        **BEFORE,
        **{
            name: {**BEFORE.get(name, {}), **changed}
            for name, changed in sections.items()
        },
    }

    return config


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Measuring]:
    """
    一時ディレクトリを保存場所にした, 2 つのモデルを別の実験で学習した人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Measuring
        利用者
    """
    answers = Measuring(tmp_path / "studio" / "themes")
    answers.jobs = {RESULT: "job-1", SECOND: "job-2"}
    with answers.client:
        yield answers


def test_changed(answers: Measuring) -> None:
    """
    設定の違いを画面と根拠に出し, 確定した答えに残すことを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.configs = {
        "job-1": BEFORE,
        "job-2": after(trainer={"epochs": 200}),
    }
    found = answers.measured(problem, line=0.65)
    assert found["report"]["settings"] == EPOCHS
    # 線だけを直して答えを求め直しても残る. 違いは事実なので, 答えの限界には入れない
    again = answers.measured(problem, line=0.7, reuse=True)
    assert again["report"]["settings"] == EPOCHS
    assert len(answers.meter.asked) == 1
    assert not any(SETTINGS_HEAD in text for text in again["draft"]["limits"])
    done = answers.decide(problem, "good", again, line=0.7)
    conclusion = done["theme"]["questions"][1]["conclusions"][0]
    assert conclusion["evidence"][0]["text"].endswith(EPOCHS)


@pytest.mark.parametrize("lost", [False, True])
def test_kept(answers: Measuring, lost: bool) -> None:
    """
    設定の違いが後から分かったり, 実験が消えて分からなくなったりしても, 確定した答えは
    そのまま使えることを確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者
    lost: bool
        確定した後に実験が消えたか. でなければ, 確定した後に分かった

    Returns
    ----------
    None
    """
    problem = answers.start()
    known = {"job-1": BEFORE, "job-2": after(trainer={"epochs": 200})}
    answers.configs = known if lost else {}
    seen = answers.measured(problem, line=0.7)
    answers.decide(problem, "good", seen, line=0.7)
    answers.configs = {} if lost else known
    found = answers.measured(problem, line=0.7)
    assert found["report"]["settings"] == (None if lost else EPOCHS)
    assert found["keeps"] is True


@pytest.mark.parametrize("fail", [None, "run", "job"])
def test_unknown(answers: Measuring, fail: Optional[str]) -> None:
    """
    実験が消えているか, 学習の段階が答えなければ, 違いを出さずに今までどおり答えること
    を確かめる関数

    Parameters
    ----------
    answers: Measuring
        利用者
    fail: Optional[str]
        失敗させる API. 実験が消えているだけなら None

    Returns
    ----------
    None
    """
    problem = answers.start()
    answers.configs = {"job-2": BEFORE}
    if fail is not None:
        answers.configs["job-1"] = after(trainer={"epochs": 200})
        answers.fail = {fail}
    found = answers.measured(problem, line=0.7)
    assert found["report"]["settings"] is None
    assert (found["draft"]["verdict"], found["improved"]) == ("good", True)


@pytest.mark.parametrize(
    ("config", "changes"),
    [
        (BEFORE, []),
        (
            after(
                optimizer={"name": "SGD", "params": {"lr": 3e-05}},
                experiment={"name": "churn_2", "seed": 1},
                data={"dataset": "/次/outputs/dataset", "batch_size": 128},
            ),
            [
                "Optimizer の種類は Adam から SGD",
                "学習率は 0.001 から 0.00003",
                "バッチサイズは 64 から 128",
                "乱数シードは 0 から 1",
            ],
        ),
        # 使っていない側の猶予回数は, 効いていない
        (
            after(trainer={"early_stopping": {"use": False, "patience": 5}}),
            ["Early Stopping は「する」から「しない」"],
        ),
        (
            after(trainer={"early_stopping": {"use": True, "patience": 5}}),
            ["Early Stopping の猶予回数は 10 から 5"],
        ),
        # 引数の名前は ML-Found の表から引き, 足した引数は「指定なし」から
        (
            after(
                optimizer={
                    "name": "Adam",
                    "params": {
                        "lr": 1e-3,
                        "weight_decay": 0.01,
                        "fused": True,
                    },
                }
            ),
            ["重み減衰の強さは指定なしから 0.01"],
        ),
        # 記録や表示の仕方と, 片方の版の ML-Found だけにある項目は出さない
        (after(trainer={"progress_bar": False, "precision": "fp32"}), []),
        # 知らない設定は, 設定ファイルの名前のまま出す
        (
            after(demand={"levels": [0.5, 0.9]}),
            ["demand.levels は指定なしから [0.5, 0.9]"],
        ),
        (after(data={"file": "/次/points.csv"}), []),
        ({**BEFORE, "requires": ["eda"]}, []),
    ],
)
def test_changes(config: dict[str, Any], changes: list[str]) -> None:
    """
    使う人が変えられて結果に関わる設定だけを, 前と後の値と並べることを確かめる関数

    Parameters
    ----------
    config: dict[str, Any]
        新しいモデルを学習した設定
    changes: list[str]
        違いの並び

    Returns
    ----------
    None
    """
    assert changed_settings(config, BEFORE) == changes


def test_many() -> None:
    """
    違いが多ければ, 初めのいくつかと残りの数だけを書くことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    sentence = settings_text({"settings": [f"項目{n}" for n in range(8)]})
    assert "（項目0、項目1、項目2、項目3、項目4、ほか 3 項目）" in str(
        sentence
    )


def test_names() -> None:
    """
    設定の名前が, 学習の画面の名前 (configNames.ts) と同じことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    app = Path(ml_dashboard.__file__).parents[3]
    table = app / "frontend" / "src" / "lib" / "configNames.ts"
    found = re.findall(
        r"^  '([\w.]+)': '([^']+)',$", table.read_text(encoding="utf-8"), re.M
    )
    screen = dict(found)
    assert {key: screen.get(key) for key in SETTING_NAMES} == SETTING_NAMES
