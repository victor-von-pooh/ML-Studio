import hashlib
import os
import shutil
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pytest
import yaml
from fastapi import HTTPException
from ml_eda.media import list_files
from ml_inference import folder_sides, pair_sides, set_aside
from ml_inference.folder_sides import EDITED
from test_answers import CONCLUSION, NEXT, PROBLEM, RESULT, brief
from test_measures import (
    HELD,
    NEW_BUNDLE,
    SECOND,
    Measuring,
    Meter,
    hits_of,
    sent_evidence,
)

from ml_studio import answer_api, theme_rows, theme_traces
from ml_studio.theme_folders import (
    REMEMBERED,
    FileKey,
    Remembered,
    find_repeated,
    folder_contents,
    folder_digest,
    is_stale,
    is_trained_on,
    link_files,
)
from ml_studio.theme_measures import (
    HELD_ITEMS,
    INFER_FIRST,
    LOST_FOLDER,
    LOST_OTHER,
)
from ml_studio.theme_reports import (
    KEEP_ITEMS,
    LEARNED_ROWS,
    REPLACED_ROWS,
    SEPARATE_FIRST,
    UNCHECKED_CHOICE,
    UNSURE_ITEMS,
    UNTRACED_ITEMS,
    UNUSED_ROWS,
)
from ml_studio.theme_rows import (
    LOST_REST,
    PAST_FOLDER,
    PAST_NOT_FILE,
    POINT_AGAIN,
    Why,
    data_digest,
    has_table,
)
from ml_studio.theme_separate import NOTHING_HELD, TABLED_FOLDER
from ml_studio.theme_store import LOST_ROWS, ROWS_DIR_NAME, ThemeStore
from ml_studio.theme_traces import LOST_LEARNED, Tracing, is_lost
from ml_studio.theme_units import ITEMS, ROWS, loader_unit, worded

# 画像の分類の課題のフォルダと, その読み込みの名前と設定
CLASSES = ("circle", "square")
LOADER = "image_folder"
OPTIONS = {"labels": True}

# 同じ組の画像か, 答えに使える「行」の言葉
KEPT_WORDS = ("実行", "行き", "行う", "行っ")


def write_images(folder: Path, numbers: range, mark: str = "") -> None:
    """
    クラスのフォルダに, 1 枚ずつ中身の違う画像の代わりを書く関数

    Parameters
    ----------
    folder: Path
        書くフォルダ
    numbers: range
        画像の番号
    mark: str = ""
        中身に足す文字 (足すと, 同じ番号でも違う中身になる)

    Returns
    ----------
    None
    """
    for number in numbers:
        place = folder / CLASSES[number % 2]
        place.mkdir(parents=True, exist_ok=True)
        path = place / f"{number:04}.png"
        path.write_text(f"{number}{mark}", encoding="utf-8")


def item_names(source: Any) -> set[str]:
    """
    フォルダの中の画像の場所を集める関数

    Parameters
    ----------
    source: Any
        フォルダの場所

    Returns
    ----------
    names: set[str]
        フォルダからの場所
    """
    return set(folder_contents(Path(source)))


def words_of(found: Any) -> str:
    """
    応答の中の全ての文をつなぐ関数

    Parameters
    ----------
    found: Any
        応答の JSON

    Returns
    ----------
    words: str
        文をつないだもの
    """
    if isinstance(found, dict):
        return "\n".join(words_of(item) for item in found.values())
    if isinstance(found, list):
        return "\n".join(words_of(item) for item in found)

    return found if isinstance(found, str) else ""


class FolderMeter(Meter):
    """学習に使った画像を中身で見分けて外し, 残りの画像で測るもの"""

    def __init__(self) -> None:
        super().__init__()
        self.unit = ITEMS
        # 推論パッケージごとの, 学習に使った画像の中身の値
        self.learned: dict[Optional[str], set[str]] = {}
        self.right = {"b-1": 60, NEW_BUNDLE: 80, "b-3": 90, "simple": 50}

    async def measure(self, bundle: str, body: dict[str, Any]) -> Any:
        """
        評価用のフォルダの画像でモデルを測る関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子
        body: dict[str, Any]
            evaluation, question, other_bundle

        Returns
        ----------
        reply: Any
            測った結果

        Raises
        ----------
        HTTPException
            フォルダが無いか, 全ての画像を学習に使っていて測れない場合
        """
        data = body["evaluation"]["data"]
        assert data["loader"] == LOADER and data["options"] == OPTIONS
        if not Path(data["source"]).is_dir():
            raise HTTPException(400, "データがありません。")
        contents = folder_contents(Path(data["source"])).values()
        for name, right in self.right.items():
            learned = self.learned.get(name, set())
            self.hits[name] = [
                None if digest in learned else hit
                for digest, hit in zip(contents, hits_of(right), strict=False)
            ]
        if not any(hit is not None for hit in self.hits[bundle]):
            raise HTTPException(400, "全ての件を学習に使っています。")

        return await super().measure(bundle, body)


class Folding(Measuring):
    """画像のフォルダの課題で, 次の問いへ進む人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        folder = directory.parent / "shapes"
        write_images(folder, range(4 * HELD))
        self.source = str(folder)
        self.problems[PROBLEM]["data"] = {
            "source": self.source,
            "loader": LOADER,
            "options": OPTIONS,
        }
        self.meter: FolderMeter = FolderMeter()
        self.widen = None
        self.detail = {"output_form": "class"}
        # 取り分けるときに, どちらにも入れない画像
        self.excluded: set[str] = set()

    def copied(
        self, problem: str, made: str, passed: Optional[dict[str, Any]]
    ) -> Optional[dict[str, Any]]:
        """
        作る問題の中に, 渡されたフォルダか前の問題のフォルダを写す関数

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
            写した source, loader, options
        """
        data = dict(self.problems[problem]["data"])
        if passed is not None:
            data |= {"source": passed["path"], "options": passed["options"]}
        source = Path(data["source"])
        copy = self.directory.parent / "problems" / made / source.name
        # (名前で始まる設定は, 本物の段階と同じく更新時刻も写す)
        shutil.copytree(source, copy)

        return {**data, "source": str(copy)}

    async def set_aside(self, bundle: str, body: dict[str, Any]) -> Any:
        """
        推論の段階の代わりに, 4 枚に 1 枚を評価用のフォルダに取り分ける関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子
        body: dict[str, Any]
            source, options, directory

        Returns
        ----------
        found: Any
            evaluation と rest の path, rows, options, loader と, unit,
            excluded, reason. 学習に使った画像が足りないか, 評価に使える画像が無ければ
            reason だけ
        """
        self.asked.append((bundle, body))
        source, place = Path(body["source"]), Path(body["directory"])
        assert not place.exists()
        contents = set(folder_contents(source).values())
        if not self.meter.learned.get(bundle, set()) <= contents:
            return {"reason": EDITED}
        if not any(self.is_held(name) for name in item_names(source)):
            return {"reason": "評価に使える件がありません。"}
        found: dict[str, Any] = {
            "reason": None,
            "excluded": len(self.excluded),
            "unit": ITEMS,
        }
        names = [
            name for name in item_names(source) if name not in self.excluded
        ]
        for side, held in (("evaluation", True), ("rest", False)):
            folder = place / f"{source.name}_{side}"
            picked = [name for name in names if self.is_held(name) is held]
            for name in picked:
                path = folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                os.link(source / name, path)
            found[side] = {
                "path": str(folder),
                "rows": len(picked),
                "options": OPTIONS,
                "loader": LOADER,
            }

        return found

    def is_held(self, name: str) -> bool:
        """
        評価用に取り分ける画像かを返す関数

        Parameters
        ----------
        name: str
            画像の場所

        Returns
        ----------
        held: bool
            番号を 4 で割った余りが 0 か 1 の組を, 8 枚ごとに 1 回選ぶ
        """
        return int(Path(name).stem) % 8 in (0, 1)

    def folder(self, problem: str) -> Path:
        """
        問題に入っているフォルダを返す関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        folder: Path
            フォルダ
        """
        return Path(self.problems[problem]["data"]["source"])

    def choose(self, problem: str, folder: Path) -> None:
        """
        問題の設定で, 使うフォルダを選び直す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        folder: Path
            選んだフォルダ

        Returns
        ----------
        None
        """
        sent = {"path": str(folder), "options": OPTIONS}
        stage = self.directory.parent / "problems" / problem
        shutil.rmtree(stage, ignore_errors=True)
        self.problems[problem]["data"] = self.copied(problem, problem, sent)

    def learn(
        self, problem: str, bundle: str = NEW_BUNDLE, result: str = SECOND
    ) -> None:
        """
        今のフォルダで学習し, 推論まで済ませる関数

        Parameters
        ----------
        problem: str
            問題の識別子
        bundle: str = NEW_BUNDLE
            作る推論パッケージの識別子
        result: str = SECOND
            推論の結果の識別子

        Returns
        ----------
        None
        """
        folder = self.folder(problem)
        self.meter.learned[bundle] = set(folder_contents(folder).values())
        package = self.directory.parent / "packages" / bundle
        write_dataset(package / "dataset", folder)
        self.packages[bundle] = package
        self.solved = problem
        self.results = [brief("good", id=result)]
        self.bundles[result] = bundle

    def first(self) -> dict[str, Any]:
        """
        1 つ目の問いを, 評価用の画像で測った下書きを読む関数

        Parameters
        ----------
        None

        Returns
        ----------
        found: dict[str, Any]
            応答の JSON
        """
        evaluation = self.draft()["draft"]["evaluation"]
        attached = self.draft()["theme"] is not None
        extra = {} if attached else {"evaluation": evaluation}

        return self.measured(PROBLEM, **extra)

    def go_on(self, problem: str) -> Any:
        """
        測った結果を見て分かったことだけを答えに残し, 3 つ目の問いへ進む関数

        Parameters
        ----------
        problem: str
            2 つ目の問題の識別子

        Returns
        ----------
        done: Any
            答えを確定した応答
        """
        seen = self.measured(problem, kind="describe")

        return self.answer(
            problem,
            question={"text": "どうなっているか", "kind": "describe"},
            conclusion={
                **CONCLUSION,
                "verdict": None,
                "evidence": sent_evidence(seen),
            },
            measurement=seen["measurement"],
            next_question={**NEXT, "text": "色も使うと良くなるか"},
        )

    def begin(self, **extra: Any) -> str:
        """
        1 つ目の問いに答えて, 次の問いの問題を作る関数 (まだ学習していない)

        Parameters
        ----------
        **extra: Any
            上書きする次の問いの項目

        Returns
        ----------
        problem: str
            2 つ目の問題の識別子
        """
        seen = self.first()
        asked = {"text": "大きなモデルにすると良くなるか", **extra}
        done = self.answer(
            conclusion={**CONCLUSION, "evidence": sent_evidence(seen)},
            measurement=seen["measurement"],
            next_question={**NEXT, **asked},
        )

        return str(done["next"]["problem"])

    def held(self, problem: str) -> dict[str, Any]:
        """
        問題のデータに入っている, 評価用の画像を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        view: dict[str, Any]
            応答の JSON
        """
        path = f"/problems/{problem}/evaluation-rows"

        return dict(self.call("GET", path))

    def take(self, problem: str, status: int = 200) -> dict[str, Any]:
        """
        問題のデータから, 評価用の画像を除く関数

        Parameters
        ----------
        problem: str
            問題の識別子
        status: int = 200
            返るはずの状態の数

        Returns
        ----------
        view: dict[str, Any]
            応答の JSON
        """
        path = f"/problems/{problem}/evaluation-rows"

        return dict(self.call("POST", path, None, status))

    def evaluation(self, problem: str) -> dict[str, Any]:
        """
        問題の付いたテーマの評価を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        evaluation: dict[str, Any]
            評価の記録
        """
        return dict(self.draft(problem)["theme"]["evaluations"][0])


def write_dataset(place: Path, folder: Path, **extra: Any) -> None:
    """
    学習に使ったデータセットの説明を, 本物と同じ項目で書く関数

    Parameters
    ----------
    place: Path
        書く場所
    folder: Path
        学習に使ったフォルダ
    **extra: Any
        上書きする項目

    Returns
    ----------
    None
    """
    place.mkdir(parents=True, exist_ok=True)
    info = {
        "created_at": datetime.now().astimezone().isoformat(),
        "source": {
            "name": folder.name,
            "loader": LOADER,
            "options": OPTIONS,
            "size": folder.stat().st_size,
            "modified": folder.stat().st_mtime,
        },
        **extra,
    }
    (place / "dataset.yaml").write_text(yaml.safe_dump(info), "utf-8")


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Folding]:
    """
    一時ディレクトリを保存場所にした, 画像のフォルダの課題を進める人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Folding
        利用者
    """
    answers = Folding(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_set_aside(answers: Folding) -> None:
    """
    次の問いへ進むと, 評価用の画像がテーマのフォルダに取り分けられ, 次の問題は残りの
    画像だけのフォルダから始まることを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    before = answers.draft()
    assert before["measures"] is True and before["unit"] == ITEMS
    whole = item_names(answers.source)
    problem = answers.begin()

    evaluation = answers.evaluation(problem)
    made = evaluation["set_aside"]
    held = item_names(evaluation["data"]["source"])
    rest = item_names(answers.folder(problem))
    assert evaluation["data"]["loader"] == made["rest"]["loader"] == LOADER
    assert len(held) == made["evaluation_rows"] == HELD
    assert len(rest) == made["rest_rows"] == 3 * HELD
    assert not held & rest and held | rest == whole

    # 写した先でも中身が同じなら同じ値になる. 元のフォルダは変わらない
    assert made["rest_digest"] == data_digest(str(answers.folder(problem)))
    assert made["original_digest"] == data_digest(answers.source)
    assert item_names(answers.source) == whole

    theme = answers.draft(problem)["theme"]
    question = theme["questions"][1]
    assert question["passed"]["reason"] is None
    assert question["unit"] == ITEMS and answers.link(problem)["unit"] == ITEMS
    assert theme["units"] == {evaluation["id"]: ITEMS}
    assert answers.held(problem)["rows"] == 0


def test_first_question_is_measured(answers: Folding) -> None:
    """
    1 つ目の問いでも評価用の画像で測り, その画像がそのままテーマの評価になることを確
    かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    seen = answers.first()
    assert seen["report"]["lead"] == (
        f"モデルが学習に使っていない {HELD} 件で測りました。"
    )
    (place,) = answers.directory.glob(f"*/{ROWS_DIR_NAME}/*")
    # 開き直しても取り分け直さない
    answers.first()
    assert len(answers.asked) == 1

    done = answers.answer(
        conclusion={**CONCLUSION, "evidence": sent_evidence(seen)},
        measurement=seen["measurement"],
    )
    used = done["theme"]["evaluations"][0]["data"]["source"]
    assert Path(used).parent == place


def test_touched_folder(
    answers: Folding, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    学習に使ったフォルダを更新時刻だけで見分けて, 替わったと出ても, フォルダの中身が取り
    分けた時のままなら, 1 つ目の問いの答えを控えめにしないことを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者
    monkeypatch: pytest.MonkeyPatch
        学習に使ったフォルダの見分け方の差し替え

    Returns
    ----------
    None
    """

    async def is_trained(*_: Any) -> bool:
        return False

    monkeypatch.setattr(Tracing, "is_trained", is_trained)
    assert answers.first()["report"]["lead"] == (
        f"モデルが学習に使っていない {HELD} 件で測りました。"
    )


@pytest.mark.parametrize("broken", ["gone", "less", "more"])
def test_first_folder_is_cut_again(answers: Folding, broken: str) -> None:
    """
    答えを確定する前に, 取り分けたフォルダが消えたか変わったら, 取り分け直すことを確
    かめる関数

    Parameters
    ----------
    answers: Folding
        利用者
    broken: str
        フォルダに起きたこと

    Returns
    ----------
    None
    """
    answers.first()
    (place,) = answers.directory.glob(f"*/{ROWS_DIR_NAME}/*")
    damage(place / "shapes_evaluation", broken)
    seen = answers.first()
    assert len(answers.asked) == 2
    assert f" {HELD} 件で測りました。" in seen["report"]["lead"]


def damage(folder: Path, broken: str) -> None:
    """
    フォルダを消すか, 画像を 1 枚消すか足す関数

    Parameters
    ----------
    folder: Path
        フォルダ
    broken: str
        gone (フォルダごと消す), less (1 枚消す), more (1 枚足す)

    Returns
    ----------
    None
    """
    if broken == "gone":
        shutil.rmtree(folder)
    elif broken == "less":
        next(folder.rglob("*.png")).unlink()
    else:
        write_images(folder, range(9000, 9001))


def test_second_question(answers: Folding) -> None:
    """
    次の問いでは, 前のモデルと同じ画像で比べて「良くなった」と答えられ, 文に「行」と
    書かないことを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.learn(problem)
    seen = answers.measured(problem, kind="choose")
    assert seen["improved"] is True
    assert seen["name"] == "前のモデルと同じデータで測った結果"
    assert seen["report"]["compared"] is True
    assert seen["report"]["lead"] == worded(UNUSED_ROWS, ITEMS).format(HELD)
    evidence = seen["draft"]["evidence"][0]
    assert evidence["name"] == "同じデータで測った結果"

    words = words_of([seen, answers.draft(problem)["unmatched"]])
    for kept in KEPT_WORDS:
        words = words.replace(kept, "")
    assert "行" not in words


def test_added_images_are_not_sure(answers: Folding) -> None:
    """
    渡したフォルダに新しい画像を足すと, 良くなったとは言い切れないことを学習の前にも
    後にも知らせることを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    write_images(answers.folder(problem), range(1000, 1005))
    view = answers.held(problem)
    assert view["rows"] == 0 and view["reason"] is None
    assert view["unsure"] == UNSURE_ITEMS.format(5)

    answers.learn(problem)
    seen = answers.measured(problem, kind="choose")
    assert seen["improved"] is False
    assert UNTRACED_ITEMS.format(5) in seen["report"]["notes"]
    undecided = words_of(seen)
    assert worded(UNCHECKED_CHOICE, ITEMS) in undecided
    assert KEEP_ITEMS in undecided and "番号の列" not in undecided
    usable = answers.measured(problem, line=0.5)
    assert usable["draft"]["verdict"] == "unclear"
    # 知らせのとおり, 足したまま学習してよく, 答えは「条件付き」までになる
    assert usable["verdicts"] == ["unclear", "bad"]
    for note in (UNSURE_ITEMS, UNTRACED_ITEMS):
        assert "足したデータなら、" in note and "かまいません。" in note
        assert "「使ってよいか」の答えは「条件付き」までになります。" in note
        assert "足したつもりが無ければ、前の問題と同じフォルダに戻し" in note


def test_removed_images_are_sure(answers: Folding) -> None:
    """
    学習の前に画像を減らしただけなら, 今までどおり言い切れることを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    damage(answers.folder(problem), "less")
    assert answers.held(problem)["unsure"] is None
    answers.learn(problem)
    assert answers.measured(problem, kind="choose")["improved"] is True


@pytest.mark.parametrize("broken", ["less", "more", "rewritten"])
def test_replaced_after_learning(answers: Folding, broken: str) -> None:
    """
    学習した後に問題のフォルダを変えたら, 良くなったと言い切らず, 学習し直すことを知
    らせることを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者
    broken: str
        フォルダに起きたこと

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.learn(problem)
    assert answers.measured(problem, kind="choose")["improved"] is True
    folder, later = answers.folder(problem), datetime.now().timestamp() + 60
    if broken == "rewritten":
        path = next(folder.rglob("*.png"))
        path.write_text("x", encoding="utf-8")
        os.utime(path, (later, later))
    else:
        damage(folder, broken)
        for place in folder.iterdir():
            os.utime(place, (later, later))
    seen = answers.measured(problem, kind="choose")
    assert seen["improved"] is False
    # 学習に使った画像が全て残っていれば, 足した画像があることだけを知らせる
    told = (
        UNTRACED_ITEMS.format(1)
        if broken == "more"
        else worded(REPLACED_ROWS, ITEMS)
    )
    assert told in seen["report"]["notes"]


def test_refusals(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    学習に使ったものが足りないという推論の段階の断りを, 全て見分けていることを確かめる関
    数

    見分けていない断りは, 名前と更新時刻で確かめる. 中だけを変えた写しで学習していても気
    付けない. 推論の段階の版を上げて断りが増えたら, LOST_LEARNED に足す

    Parameters
    ----------
    monkeypatch: pytest.MonkeyPatch
        列の名前の入る断りへの差し替え

    Returns
    ----------
    None
    """
    told = {
        words
        for module in (set_aside, folder_sides, pair_sides)
        for words in vars(module).values()
        if isinstance(words, str)
        and "取り分けるには、学習に使ったとき" in words
    }
    assert told == set(LOST_LEARNED)
    # 取り分けられない作り方の断りとは取り違えない
    assert all(is_lost(words.format("年齢")) for words in told)
    assert not is_lost(folder_sides.NO_RECORD)
    assert not is_lost(set_aside.NO_RECORD)
    # 列の名前の入る断りも見分ける
    words = "列 ({}) の値が、学習に使ったときと違います。"
    monkeypatch.setattr(theme_traces, "LOST_LEARNED", (words,))
    assert is_lost(words.format("年齢")) and not is_lost(EDITED)


def test_unanswered_check_is_not_sure(
    answers: Folding, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    学習に使った画像が全てあるかを推論の段階が答えなければ, 名前と更新時刻が同じでも言い
    切らず, 答えるようになれば言い切ることを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者
    monkeypatch: pytest.MonkeyPatch
        答えない呼び出しへの差し替え

    Returns
    ----------
    None
    """

    async def refuse(*_: Any) -> None:
        raise theme_rows.Unmatched(theme_rows.UNFINISHED)

    problem = answers.begin()
    answers.learn(problem)
    with monkeypatch.context() as patch:
        patch.setattr(theme_traces, "write_sides", refuse)
        seen = answers.measured(problem, kind="choose")
        assert seen["measurement"] and seen["improved"] is False
    assert answers.measured(problem, kind="choose")["improved"] is True


def test_unread_package_is_not_sure(answers: Folding) -> None:
    """
    学習に使ったデータセットの記録を読めなければ, 良くなったと言い切らないことを確かめ
    る関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.learn(problem)
    answers.packages.clear()
    assert answers.measured(problem, kind="choose")["improved"] is False


def test_original_folder_is_told(answers: Folding) -> None:
    """
    評価用の画像も入っている元のフォルダに選び直すと, 学習の前に知らせ, 押すと残りの
    画像だけのフォルダに替わることを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    answers.excluded = {"circle/0002.png"}
    problem = answers.begin()
    rest = item_names(answers.folder(problem))
    shared = answers.evaluation(problem)["set_aside"]["rest"]["source"]
    answers.choose(problem, Path(answers.source))
    view = answers.held(problem)
    assert (view["rows"], view["others"]) == (HELD, 1)
    assert view["rest_rows"] == len(rest) and view["unit"] == ITEMS
    assert view["unsure"] is None

    answers.take(problem)
    assert item_names(answers.folder(problem)) == rest
    assert answers.folder(problem).name == "shapes_rest"
    # ほかの問いにも渡す残りのフォルダは, 動かさない
    assert item_names(shared) == rest
    assert answers.held(problem)["rows"] == 0
    refused = answers.take(problem, 409)
    assert refused["detail"] == worded(NOTHING_HELD, ITEMS)

    answers.learn(problem)
    assert answers.measured(problem, kind="choose")["improved"] is True


def test_learned_images_are_not_mixed(answers: Folding) -> None:
    """
    元のフォルダのまま学習したら, 評価用の画像を学習に使ったことを書いて良くなったとは
    言わず, 除いて学習し直せば比べられることを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.choose(problem, Path(answers.source))
    answers.learn(problem)
    seen = answers.measured(problem, kind="choose")
    words = HELD_ITEMS.format(HELD) + worded(SEPARATE_FIRST, ITEMS)
    assert seen["reason"] == words
    assert seen["improved"] is False and seen["separable"] is True

    answers.take(problem)
    answers.learn(problem, "b-3", "result-3")
    assert answers.measured(problem, kind="choose")["improved"] is True


def test_learned_images_are_left_out(answers: Folding) -> None:
    """
    評価用の画像の一部だけを学習に使ったモデルは, 残りの画像だけで測り, 外した数を書く
    ことを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.choose(problem, Path(answers.source))
    answers.learn(problem)
    held = Path(answers.evaluation(problem)["data"]["source"])
    unused = set(list(folder_contents(held).values())[:40])
    answers.meter.learned[NEW_BUNDLE] -= unused
    seen = answers.measured(problem, kind="choose")
    words = worded(LEARNED_ROWS, ITEMS).format(HELD, HELD - 40, 40)
    assert seen["report"]["lead"] == words


def test_added_to_the_original(answers: Folding) -> None:
    """
    元のフォルダに画像を足したものを選ぶと, 足した画像は残して評価用の画像だけを除ける
    ことを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    write_images(Path(answers.source), range(1000, 1005))
    answers.choose(problem, Path(answers.source))
    view = answers.held(problem)
    assert (view["rows"], view["rest_rows"]) == (HELD, 3 * HELD + 5)
    assert view["unsure"] == UNSURE_ITEMS.format(5)

    answers.take(problem)
    folder = answers.folder(problem)
    held = answers.evaluation(problem)["data"]["source"]
    assert not item_names(held) & item_names(folder)
    assert len(item_names(folder)) == 3 * HELD + 5
    view = answers.held(problem)
    assert view["rows"] == 0 and view["unsure"] == UNSURE_ITEMS.format(5)

    # 足した画像も残したまま, 3 つ目の問題へ渡す
    answers.learn(problem)
    done = answers.go_on(problem)
    third = done["next"]["problem"]
    assert item_names(answers.folder(third)) == item_names(folder)
    assert answers.link(third)["passed"]["reason"] is None


def test_added_to_the_rest_is_handed(answers: Folding) -> None:
    """
    渡したフォルダに画像を足した問題から次へ進んでも, 足した画像ごと渡し, 評価用の画像
    は入らないことを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    write_images(answers.folder(problem), range(1000, 1005))
    answers.learn(problem)
    done = answers.go_on(problem)
    third = done["next"]["problem"]
    held = answers.evaluation(third)["data"]["source"]
    names = item_names(answers.folder(third))
    assert len(names) == 3 * HELD + 5 and not names & item_names(held)
    assert answers.link(third)["passed"]["reason"] is None


def test_folder_with_table(answers: Folding) -> None:
    """
    直下に表のあるフォルダに評価用の画像が入っていれば, 自動では除けないことと, 次にす
    ることを知らせることを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    Path(answers.source, "labels.csv").write_text("a,b\n", "utf-8")
    answers.choose(problem, Path(answers.source))
    words = TABLED_FOLDER.format(HELD)
    view = answers.held(problem)
    assert view["rows"] == 0 and view["reason"] == words
    assert answers.take(problem, 409)["detail"] == words
    answers.learn(problem)
    seen = answers.measured(problem, kind="choose")
    assert seen["reason"] == words and seen["separable"] is False


@pytest.mark.parametrize("broken", ["gone", "less", "more"])
def test_lost_evaluation(answers: Folding, broken: str) -> None:
    """
    評価用のフォルダが消えたか変わったら, 測らずに, 起きたことと次にすることを知らせ
    ることを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者
    broken: str
        フォルダに起きたこと

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.learn(problem)
    data = answers.evaluation(problem)["data"]
    damage(Path(data["source"]), broken)
    asked = len(answers.meter.asked)
    seen = answers.measured(problem, kind="choose")
    assert seen["reason"] == LOST_FOLDER + POINT_AGAIN
    assert seen["improved"] is False and seen["measurement"] is None
    assert len(answers.meter.asked) == asked

    # 書いてあるとおりに, データの場所を前の問題のデータに替えて足し直す
    theme = answers.draft(problem)["theme"]
    source = {"source": answers.source, "loader": None, "options": None}
    theme = answers.edit_evaluation(theme, data=source)
    answers.solved, answers.results = PROBLEM, [brief("good", id=RESULT)]
    done = answers.answer(
        conclusion=None,
        next_question={**NEXT, "text": "もう一度, 大きなモデルを試す"},
    )
    third = done["next"]["problem"]
    held = answers.evaluation(third)["data"]["source"]
    assert len(item_names(held)) == HELD
    assert not item_names(held) & item_names(answers.folder(third))


def test_lost_first_evaluation(answers: Folding) -> None:
    """
    1 つ目の答えを確定した後に評価用のフォルダが消えたら, 推論し直すと取り分け直せる
    ことを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    seen = answers.first()
    done = answers.answer(
        conclusion={**CONCLUSION, "evidence": sent_evidence(seen)},
        measurement=seen["measurement"],
        next_question=None,
    )
    used = Path(done["theme"]["evaluations"][0]["data"]["source"])
    shutil.rmtree(used)
    lost = answers.first()
    assert lost["reason"] == LOST_FOLDER + INFER_FIRST

    later = (datetime.now() + timedelta(days=1)).astimezone().isoformat()
    answers.results = [brief("good", id="result-again", created_at=later)]
    again = answers.first()
    assert again["reason"] is None and again["measurement"]


def test_lost_before_answering(answers: Folding) -> None:
    """
    測った後に評価用のフォルダが消えたら, 答えを確定できないことを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    store = ThemeStore(answers.directory)
    answers.first()
    rows = store.read_first(PROBLEM)
    assert rows is not None
    shutil.rmtree(rows.data.source)
    assert store.read_first(PROBLEM) is None
    assert worded(LOST_ROWS, ITEMS) == (
        "評価用に取り分けたフォルダが無くなりました。画面を開き直して、もう一度"
        "測ってから答えを確定してください。"
    )


def test_lost_rest(answers: Folding) -> None:
    """
    残りのフォルダが変わっていたら, 次の問題に渡さずに理由を残すことを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    rest = answers.evaluation(problem)["set_aside"]["rest"]["source"]
    damage(Path(rest), "less")
    done = answers.answer(
        conclusion=None,
        next_question={**NEXT, "text": "色も使うと良くなるか"},
    )
    passed = done["theme"]["questions"][2]["passed"]
    assert passed["reason"] == worded(LOST_REST.reason, ITEMS)
    assert "残りのフォルダが" in passed["reason"]


def test_past_refusal(
    answers: Folding, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    フォルダを取り分けられなかった頃に進んだ問いで, もう一度取り分けられることを知らせ,
    足し直すと取り分けることを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者
    monkeypatch: pytest.MonkeyPatch
        取り分けられなかった頃の動きにするための差し替え

    Returns
    ----------
    None
    """
    with monkeypatch.context() as patch:
        patch.setattr(answer_api, "has_data", has_table)
        patch.setattr(theme_rows, "data_digest", lambda *_: None)
        patch.setattr(theme_rows, "NOT_FILE", Why(PAST_NOT_FILE))
        done = answers.answer(next_question=NEXT)
    problem = str(done["next"]["problem"])
    (theme,) = answers.directory.glob("*/theme.yaml")
    # (YAML は長い文を折り返す)
    assert PAST_NOT_FILE in theme.read_text("utf-8").replace("\n        ", "")
    seen = answers.draft(problem)
    assert seen["unmatched"] == PAST_FOLDER.reason
    passed = seen["theme"]["questions"][1]["passed"]
    assert (passed["reason"], passed["again"]) == PAST_FOLDER
    assert answers.listed(problem)["theme"]["passed"] == passed

    text = "大きなモデルにすると良くなるか"
    done = answers.answer(
        conclusion=None, next_question={**NEXT, "text": text}
    )
    passed = done["theme"]["questions"][2]["passed"]
    assert (passed["evaluation_rows"], passed["reason"]) == (HELD, None)


def test_lost_previous_model(answers: Folding) -> None:
    """
    前のモデルの推論パッケージが消えていたら, 良くなったと言わず, 理由と次にすることを
    知らせることを確かめる関数

    Parameters
    ----------
    answers: Folding
        利用者

    Returns
    ----------
    None
    """
    problem = answers.begin()
    answers.learn(problem)
    answers.meter.gone = {"b-1"}
    seen = answers.measured(problem, kind="choose")
    assert seen["improved"] is False
    assert seen["report"]["compared"] is False
    told = f"{seen['report']['headline']}{seen['report']['detail']}"
    assert told.endswith(LOST_OTHER)


def test_digest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    フォルダの中身を見分ける値が, 名前と中身だけで決まり, 変わっていないファイルを読み
    直さないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    monkeypatch: pytest.MonkeyPatch
        読んだファイルを数えるための差し替え

    Returns
    ----------
    None
    """
    read: list[str] = []
    before = hashlib.file_digest

    def count(file: Any, name: Any) -> Any:
        read.append(file.name)
        return before(file, name)

    monkeypatch.setattr(hashlib, "file_digest", count)
    folder, copy = tmp_path / "shapes", tmp_path / "other"
    write_images(folder, range(8))
    digest = folder_digest(folder)
    assert digest is not None and len(digest) == 64
    assert len(read) == 8
    assert folder_digest(folder) == digest and len(read) == 8

    # ハードリンクは読み直さず, 写したものは読む. 隠しファイルでは変わらない
    link_files(folder, copy)
    assert folder_digest(copy) == digest and len(read) == 8
    (folder / ".DS_Store").write_text("x", "utf-8")
    (folder / ".cache").mkdir()
    (folder / ".cache" / "a.png").write_text("x", "utf-8")
    assert folder_digest(folder) == digest
    shutil.copytree(folder, tmp_path / "copied")
    assert folder_digest(tmp_path / "copied") == digest

    changed = {digest}
    path = folder / "circle" / "0000.png"
    path.write_text("z", "utf-8")
    os.utime(path, (1, 1))
    changed.add(str(folder_digest(folder)))
    path.rename(path.with_name("0099.png"))
    changed.add(str(folder_digest(folder)))
    path.with_name("0099.png").unlink()
    changed.add(str(folder_digest(folder)))
    assert len(changed) == 4

    (tmp_path / "empty").mkdir()
    assert folder_digest(tmp_path / "empty") is None
    assert data_digest(str(tmp_path / "none")) is None
    assert data_digest("\0") is None


def test_linked_folders(tmp_path: Path) -> None:
    """
    中のフォルダがリンクでも, 読み込みと, 問題に入れる写しと同じファイルを見て, 同じフォ
    ルダには 1 度だけ入ることを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    real, mixed = tmp_path / "元", tmp_path / "混ざり"
    write_images(real, range(8))
    shutil.copytree(real / CLASSES[0], mixed / CLASSES[0])
    (mixed / CLASSES[1]).symlink_to(real / CLASSES[1])
    names = item_names(real)
    assert folder_contents(mixed) == folder_contents(real)
    assert find_repeated(mixed) is None

    def read() -> set[str]:
        # データの分析の段階の読み込みが並べるファイル
        files = list_files(mixed, (".png",))
        return {file.relative_to(mixed).as_posix() for file in files}

    assert read() == names
    shutil.copytree(mixed, tmp_path / "写し")
    assert folder_digest(tmp_path / "写し") == folder_digest(mixed)
    link_files(mixed, tmp_path / "置いた")
    assert item_names(tmp_path / "置いた") == names
    # リンクの先で足したファイルも, 替わったとみなす
    limit = time.time() + 100
    assert not is_stale(mixed, limit)
    os.utime(real / CLASSES[1] / "0001.png", (limit + 1, limit + 1))
    assert is_stale(mixed, limit)

    # 隠れたリンクと, 先の無いリンクは見ない
    (mixed / ".隠れた").symlink_to(real / CLASSES[0])
    (mixed / "先の無い").symlink_to(tmp_path / "無い")
    assert item_names(mixed) == names and find_repeated(mixed) is None

    # 輪になったリンクでも終わる
    (mixed / CLASSES[0] / "輪").symlink_to(mixed)
    assert item_names(mixed) == read() == names
    assert find_repeated(mixed) == f"{CLASSES[0]}/輪"
    (mixed / CLASSES[0] / "輪").unlink()
    # 2 つの名前が同じフォルダを指していると, 読み込みは片方だけを読む
    (mixed / "別の名前").symlink_to(real / CLASSES[1])
    assert len(item_names(mixed)) == len(read()) == len(names)
    assert find_repeated(mixed) == "別の名前"
    assert find_repeated(tmp_path / "無い") is None


def test_unreadable_folder(tmp_path: Path) -> None:
    """
    読めないフォルダがあれば, 中身が無いものとして進まないことを確かめる関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    write_images(tmp_path / "shapes", range(4))
    closed = tmp_path / "shapes" / "circle"
    closed.chmod(0)
    try:
        assert folder_digest(tmp_path / "shapes") is None
    finally:
        closed.chmod(0o755)


def test_remembered() -> None:
    """
    覚えておく数の上限を超えたら, 長く使っていないものから忘れることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    remembered = Remembered(2)
    keys = [FileKey(0, number, 1, 1) for number in range(3)]
    remembered.keep(keys[0], "a")
    remembered.keep(keys[1], "b")
    assert remembered.find(keys[0]) == "a"
    remembered.keep(keys[2], "c")
    assert [remembered.find(key) for key in keys] == ["a", None, "c"]
    assert len(REMEMBERED.digests) <= REMEMBERED.limit


def test_trained_on(tmp_path: Path) -> None:
    """
    学習に使ったフォルダのままかを, 記録した中身か, 名前と更新時刻で見分けることを確か
    める関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    folder, dataset = tmp_path / "shapes", tmp_path / "dataset"
    write_images(folder, range(4))
    (folder / "labels.csv").write_text("a\n", "utf-8")
    os.utime(folder / "labels.csv", (1000, 1000))
    assert is_trained_on(dataset, folder) is None
    write_dataset(dataset, folder)
    assert is_trained_on(dataset, folder) is True

    # 同じフォルダを選び直しても, 更新時刻は写したままなので変わらない
    copy = tmp_path / "again" / "shapes"
    shutil.copytree(folder, copy)
    assert is_trained_on(dataset, copy) is True
    # 名前が同じでも, 別のときに作ったフォルダは違う
    os.utime(copy, (1, 1))
    assert is_trained_on(dataset, copy) is False
    shutil.copytree(folder, tmp_path / "other")
    assert is_trained_on(dataset, tmp_path / "other") is False
    (dataset / "dataset.yaml").write_text("source: 1", "utf-8")
    assert is_trained_on(dataset, folder) is None

    # 元のファイルの中身が記録してあれば, 時刻は見ない
    entries = {"image": {"role": "input", "placement": "file"}}
    write_dataset(dataset, folder, entries=entries, created_at="2000-01-01")
    digests = [
        bytes.fromhex(digest)[:16]
        for name, digest in folder_contents(folder).items()
        if name.endswith(".png")
    ]
    np.savez(dataset / "learned.npz", train=np.array(digests, dtype="S16"))
    assert is_trained_on(dataset, folder) is True
    damage(folder, "less")
    assert is_trained_on(dataset, folder) is False


@pytest.mark.parametrize(
    ("words", "found"),
    [
        ("評価用の {} 行で測りました。", "評価用の {} 件で測りました。"),
        ("同じ行で比べられません。", "同じデータで比べられません。"),
        ("データの行を増やす", "データを増やす"),
        ("行を除いたデータに替える", "データを除いたフォルダに替える"),
        ("残りの行のファイルが", "残りのフォルダが"),
        ("実行してから行うと行動が", "実行してから行うと行動が"),
    ],
)
def test_worded(words: str, found: str) -> None:
    """
    表の文は変えず, フォルダの文だけを言い換えることを確かめる関数

    Parameters
    ----------
    words: str
        表の言い方の文
    found: str
        フォルダでの言い方

    Returns
    ----------
    None
    """
    assert worded(words, ROWS) == words
    assert worded(words, ITEMS) == found


def test_loader_unit() -> None:
    """
    表の読み込みと, 読み方の書いていないデータだけを「行」で数えることを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    assert {loader_unit(name) for name in (None, "csv", "excel")} == {ROWS}
    assert {loader_unit(name) for name in (LOADER, "audio_folder")} == {ITEMS}
