"""問いのためにモデルの層ごとに測ってもらい, 答えの根拠にすることのテスト"""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Optional

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from test_answers import CONCLUSION
from test_measures import sent_evidence
from test_theme_open import FOUND, Opening
from test_theme_outside import table
from test_themes import PROBLEM, Themes

from ml_studio import theme_store
from ml_studio.theme_layers import (
    BROKEN_RESULT,
    CHANGED,
    FAILED,
    GONE,
    HALTED,
    LOST,
    LOST_BUNDLE,
    LOST_RESULT,
    MISSING_LAYERS,
    NOT_STARTED,
    REBUILT,
    TOO_FEW,
    UNASKED,
    UNFINISHED,
    UNMEASURED,
    UNREACHED,
    VALUELESS,
)
from ml_studio.theme_records import MAX_TEXT_CHARS
from ml_studio.theme_store import MISSING_QUESTION, UNSAVED_LAYERS

# 推論の段階の結果の番号
KEY = "a" * 32
OTHER_KEY = "b" * 32

# 頼む内容
ASKED: dict[str, Any] = {
    "model": {"name": "someone/speech"},
    "data": {
        "source": "/data/声",
        "loader": "audio_folder",
        "options": {"sample_rate": 16000},
    },
    "metric": {"name": "mae", "better": "lower"},
    "target": "高さ",
}

# 推論の段階が消すのを断る文
STILL = "測っている途中です。先に止めてください。"


def measured(
    value: Optional[float], count: int = 200, **extra: Any
) -> list[dict[str, Any]]:
    """
    推論の段階が返す, 測った値の並びを作る関数

    Parameters
    ----------
    value: Optional[float]
        値
    count: int = 200
        件数
    **extra: Any
        上書きする項目

    Returns
    ----------
    metrics: list[dict[str, Any]]
        主な項目だけの並び
    """
    ends = (None, None) if value is None else (value - 2, value + 2)
    main = {
        "name": "mae",
        "better": "lower",
        "form": "ratio",
        "guard": False,
        "line": None,
        "value": value,
        "low": ends[0],
        "high": ends[1],
        "count": count,
        "groups": count,
        "reason": None,
        **extra,
    }

    return [main]


def layer(number: int, value: Optional[float], **extra: Any) -> dict[str, Any]:
    """
    推論の段階が返す, 1 つの層の結果を作る関数

    Parameters
    ----------
    number: int
        層の番号
    value: Optional[float]
        値
    **extra: Any
        上書きする項目

    Returns
    ----------
    entry: dict[str, Any]
        層の結果
    """
    entry = {
        "name": str(number),
        "title": f"層 {number}",
        "node": None,
        "layer": number,
        "width": 512,
        "metrics": measured(value),
        "from_best": None,
        "from_untrained": None,
        "from_blind": {"side": "better", "gap": 1},
        **extra,
    }

    return entry


def result(**extra: Any) -> dict[str, Any]:
    """
    推論の段階が返す, 測り終えた結果を作る関数

    Parameters
    ----------
    **extra: Any
        上書きする項目

    Returns
    ----------
    found: dict[str, Any]
        結果
    """
    found = {
        "subject": {
            "kind": "public",
            "name": "someone/speech",
            "revision": "main",
            "mark": None,
            "title": "someone/speech",
        },
        "reading": {
            "target": "高さ",
            "positive": None,
            "id_column": None,
            "group_column": None,
            "untrained": True,
            "limit": 10000,
        },
        "measured_at": "2026-12-05T23:30:00+09:00",
        "unit": "件",
        "count": 200,
        "left_out": {"failed": 0, "learned": 0},
        "learned_checked": False,
        "over_limit": 0,
        "reasons": [],
        "skipped": [],
        "classes": None,
        "commit": "c0ffee1234567",
        "data_kind": "audio",
        "rate": 16000,
        "metric": {"name": "mae", "better": "lower", "form": "ratio"},
        "layers": [layer(0, 40), layer(8, 12.5), layer(12, 13)],
        "untrained": [
            {
                "name": str(number),
                "title": f"層 {number}",
                "metrics": measured(value),
            }
            for number, value in ((0, 45), (8, 44), (12, 46))
        ],
        "blind": measured(52),
        "best": "8",
        "even": ["12"],
        "notes": [
            "何で学習したかは分かりません。",
            "3 個の層から選びました。",
        ],
        "rebuilt": None,
        **extra,
    }

    return found


# 推論パッケージを測った結果の, 測ったもの
BUNDLE = {
    "kind": "bundle",
    "bundle_id": "b-1",
    "bundle_mark": "0" * 64,
    "title": "声の高さ",
}


class LayerStage:
    """層ごとに測る, 推論の段階の代わり"""

    def __init__(self) -> None:
        # 次に頼まれた測定の番号, 番号から様子への表, 頼まれた内容の並び, 呼ばれた操作
        # の並び, 失敗させる操作 (start, view, stop, delete から, 状態の数と文への表)
        self.key = KEY
        self.jobs: dict[str, dict[str, Any]] = {}
        self.asked: list[dict[str, Any]] = []
        self.calls: list[tuple[str, str]] = []
        self.fail: dict[str, tuple[int, Any]] = {}
        # 測り始めている間にほかの画面ですること
        self.meanwhile: Callable[[], Any] = lambda: None

    def enter(self, state: str, key: str = KEY, **extra: Any) -> None:
        """
        測定の様子を変える関数

        Parameters
        ----------
        state: str
            様子
        key: str = KEY
            測定の番号
        **extra: Any
            上書きする項目

        Returns
        ----------
        None
        """
        self.jobs[key] = {
            "id": key,
            "state": state,
            "share": 1.0 if state == "done" else 0.25,
            "left": None if state == "done" else 90,
            "error": None,
            "result": result() if state == "done" else None,
            **extra,
        }

    def find(self, name: str, key: str) -> dict[str, Any]:
        """
        呼ばれた操作を残し, 測定の様子を返す関数

        Parameters
        ----------
        name: str
            操作の名前
        key: str
            測定の番号

        Returns
        ----------
        job: dict[str, Any]
            様子

        Raises
        ----------
        HTTPException
            失敗させる操作と, 無い測定の場合
        """
        self.calls.append((name, key))
        if name in self.fail:
            raise HTTPException(*self.fail[name])
        if key not in self.jobs:
            raise HTTPException(
                404, f"層ごとに測った結果 {key} が見つかりません。"
            )

        return self.jobs[key]

    def add(self, stage: FastAPI) -> FastAPI:
        """
        推論の段階の代わりに, 層ごとに測る API を足す関数

        Parameters
        ----------
        stage: FastAPI
            推論の段階の代わり

        Returns
        ----------
        stage: FastAPI
            API を足したもの
        """
        running = ("waiting", "gathering", "reading", "stopping")

        @stage.post("/layer-measurements", status_code=202)
        def start(body: dict[str, Any]) -> dict[str, Any]:
            if "start" in self.fail:
                raise HTTPException(*self.fail["start"])
            self.asked.append(body)
            self.meanwhile()
            job = self.jobs.get(self.key)
            if job is None or job["state"] in ("stopped", "failed"):
                self.enter("waiting", self.key)
            return self.jobs[self.key]

        @stage.get("/layer-measurements/{key}")
        def view(key: str) -> dict[str, Any]:
            return self.find("view", key)

        @stage.post("/layer-measurements/{key}/stop")
        def stop(key: str) -> dict[str, Any]:
            if self.find("stop", key)["state"] in running:
                self.enter("stopped", key)
            return self.jobs[key]

        @stage.delete("/layer-measurements/{key}", status_code=204)
        def delete(key: str) -> Response:
            if self.find("delete", key)["state"] in running:
                raise HTTPException(409, STILL)
            del self.jobs[key]
            return Response(status_code=204)

        return stage


class Measuring(Themes):
    """層ごとに測って, 問いに答える人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        self.stage = LayerStage()
        self.stage.add(self.infer)

    def begin(self) -> dict[str, Any]:
        """
        層を調べる問いが 1 つあるテーマを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        theme: dict[str, Any]
            テーマ
        """
        theme = self.ask(self.start(), "どの層に高さがあるか")

        return theme

    def layers(
        self,
        theme: dict[str, Any],
        method: str = "GET",
        path: str = "",
        body: Any = None,
        status: Optional[int] = None,
        index: int = 0,
    ) -> Any:
        """
        問いで頼んだ測定の API を呼ぶ関数

        Parameters
        ----------
        theme: dict[str, Any]
            テーマ
        method: str = "GET"
            メソッド
        path: str = ""
            layers の後のパス
        body: Any = None
            送る JSON
        status: Optional[int] = None
            返るはずの状態の数. None なら, うまくいったときの値
        index: int = 0
            問いの番号 (0 から)

        Returns
        ----------
        found: Any
            うまくいけば items, 断られれば detail
        """
        question = self.read(theme)["questions"][index]["id"]
        found = self.call(
            method,
            f"/{theme['id']}/questions/{question}/layers{path}",
            body,
            status or (201 if body is not None else 200),
        )

        return found["detail"] if status else found["items"]

    def record(self, theme: dict[str, Any]) -> Path:
        """
        頼んだ測定の記録の場所を返す関数

        Parameters
        ----------
        theme: dict[str, Any]
            テーマ

        Returns
        ----------
        path: Path
            layers.json の場所
        """
        return self.file(theme).parent / "layers.json"


@pytest.fixture
def themes(tmp_path: Path) -> Measuring:
    """
    一時ディレクトリを保存場所にした, 層ごとに測れる利用者を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    themes: Measuring
        利用者
    """
    themes = Measuring(tmp_path / "studio" / "themes")

    return themes


def evidence_of(
    item: dict[str, Any], pick: Optional[dict[str, Any]] = None
) -> list[dict[str, Any]]:
    """
    測定の表を, 答えの根拠として送る形にする関数

    Parameters
    ----------
    item: dict[str, Any]
        測定の API が返した 1 つ
    pick: Optional[dict[str, Any]] = None
        選び直す層. None なら一番良い層のまま

    Returns
    ----------
    evidence: list[dict[str, Any]]
        送る根拠
    """
    main, *others = json.loads(json.dumps(item["tables"]))
    if pick is not None:
        main["source"]["layer"] = pick
    evidence = [
        {"kind": "numbers", "numbers": numbers} for numbers in (main, *others)
    ]

    return evidence


def finish(themes: Measuring, theme: dict[str, Any], **extra: Any) -> Any:
    """
    測定を頼み, 測り終えた様子を読む関数

    Parameters
    ----------
    themes: Measuring
        利用者
    theme: dict[str, Any]
        テーマ
    **extra: Any
        結果のうち, 上書きする項目

    Returns
    ----------
    item: Any
        測定の API が返した, 最後の 1 つ
    """
    themes.layers(theme, "POST", body=ASKED)
    themes.stage.enter("done", themes.stage.key, result=result(**extra))
    item = themes.layers(theme)[-1]

    return item


def test_ask(themes: Measuring) -> None:
    """
    頼んだ内容を推論の段階の形で送り, 頼んだことをテーマのフォルダに残して, 今の様子を
    返すことを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.begin()
    saved = themes.file(theme).read_bytes()
    assert themes.layers(theme) == []
    (item,) = themes.layers(theme, "POST", body=ASKED)
    # 書かなかった項目は送らず, 推論の段階の既定に任せる
    assert themes.stage.asked == [
        {
            "model": {"name": "someone/speech"},
            "target": "高さ",
            "untrained": True,
            "evaluation": {
                "metric": ASKED["metric"],
                "guards": [],
                "method": "fixed",
                "data": ASKED["data"],
            },
        }
    ]
    assert (item["id"], item["state"]) == (KEY, "waiting")
    assert (item["share"], item["left"], item["reason"]) == (0.25, 90, None)
    assert (item["result"], item["tables"], item["choices"]) == (None, [], [])
    assert item["asked"]["model"]["name"] == "someone/speech"
    assert themes.layers(theme) == [item]
    (kept,) = json.loads(themes.record(theme).read_text("utf-8"))["items"]
    assert kept["question"] == theme["questions"][0]["id"]
    assert (kept["id"], kept["asked_at"]) == (KEY, item["asked_at"])
    # テーマの記録は変えないので, ほかの画面の直しを断らせない
    assert themes.file(theme).read_bytes() == saved

    # 全ての項目
    themes.stage.key = OTHER_KEY
    more = {
        **ASKED,
        "model": {"bundle": "b-1"},
        "positive": "高い",
        "id_column": "file",
        "group_column": "人",
        "untrained": False,
        "limit": 500,
    }
    items = themes.layers(theme, "POST", body=more)
    assert [found["id"] for found in items] == [KEY, OTHER_KEY]
    sent = themes.stage.asked[-1]
    assert sent.pop("evaluation")["data"] == ASKED["data"]
    keys = ("data", "metric")
    assert sent == {key: more[key] for key in more if key not in keys}


def test_spaces_are_kept(themes: Measuring) -> None:
    """
    「, 」で区切った表のように, 空白で始まる列とクラスの名前を, 頼むときも残した記録
    を読むときも, そのまま使うことを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.begin()
    spaced = {
        "target": " 年収",
        "positive": " >50K",
        "id_column": " 番号",
        "group_column": " 人 ",
    }
    themes.layers(theme, "POST", body={**ASKED, **spaced})
    (sent,) = themes.stage.asked
    assert {key: sent[key] for key in spaced} == spaced
    (item,) = themes.layers(theme)
    assert {key: item["asked"][key] for key in spaced} == spaced
    # 空白だけの欄は, 書いていないものとする
    blank = {"positive": " ", "id_column": "", "group_column": "  "}
    themes.layers(theme, "POST", body={**ASKED, **blank})
    assert not blank.keys() & themes.stage.asked[-1].keys()


def test_ask_twice(themes: Measuring) -> None:
    """
    同じ測定をもう一度頼んでも記録は 1 つのままで, 一番新しく頼んだものとして最後に並ぶ
    ことを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.begin()
    themes.layers(theme, "POST", body=ASKED)
    themes.stage.key = OTHER_KEY
    themes.layers(theme, "POST", body={**ASKED, "target": "長さ"})
    themes.stage.key = KEY
    items = themes.layers(theme, "POST", body=ASKED)
    assert [item["id"] for item in items] == [OTHER_KEY, KEY]


def test_tables(themes: Measuring) -> None:
    """
    測り終えた結果から, 層ごとの値の表と, 比べる相手の表を作ることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    item = finish(themes, themes.begin())
    assert (item["state"], item["reason"]) == ("done", None)
    assert item["result"] == result()
    main, baseline = item["tables"]
    assert item["choices"] == [
        {"name": f"層 {number}", "node": None, "layer": number}
        for number in (0, 8, 12)
    ]
    assert main["what"] == (
        "層ごとに「高さ」を読み取ったときの MAE（小さいほど良い）"
    )
    assert "「高さ」を当てる" in main["how"]
    assert "入れていません" not in main["how"]
    # 後で表だけを読んでも, 何の幅かが分かる
    assert "幅は 90% 信頼区間です。" in main["how"]
    assert "幅は 90% 信頼区間です。" in baseline["how"]
    shared = {
        "origin": "layers",
        "unit": None,
        "counted": "件",
        "measured_on": "2026-12-05",
    }
    assert {key: main[key] for key in shared} == shared
    assert {key: baseline[key] for key in shared} == shared
    assert [list(row.values()) for row in main["rows"]] == [
        ["層 0", 40, 38, 42, 200],
        ["層 8", 12.5, 10.5, 14.5, 200],
        ["層 12", 13, 11, 15, 200],
    ]
    source = {
        "id": KEY,
        "model": {
            "kind": "audio",
            "rate": 16000,
            "name": "someone/speech",
            "revision": "main",
            "commit": "c0ffee1234567",
            "bundle": None,
            "title": None,
        },
        "data": ASKED["data"],
        "target": "高さ",
        "best": "層 8",
        "even": ["層 12"],
        "layer": item["choices"][1],
        "notes": result()["notes"],
    }
    assert main["source"] == source

    # 比べる相手の表だけを見ても, 何と比べるのかが分かる
    assert baseline["what"] == "層の値と比べる相手の MAE（小さいほど良い）"
    assert "「中身を見ない答え」は、モデルを使わずに" in baseline["how"]
    assert "「重みが乱数」の行は" in baseline["how"]
    names = [(row["name"], row["value"]) for row in baseline["rows"]]
    assert names == [
        ("中身を見ない答え", 52),
        ("層 0（重みが乱数）", 45),
        ("層 8（重みが乱数）", 44),
        ("層 12（重みが乱数）", 46),
    ]
    unset: dict[str, Any] = {
        "best": None,
        "even": [],
        "layer": None,
        "notes": [],
    }
    assert baseline["source"] == {**source, **unset}


def test_table_words(themes: Measuring) -> None:
    """
    測り方の違いが, 表の文と行に出ることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.begin()
    inner = [
        layer(0, None, name="a", title="「encoder」の層 0", node="encoder"),
        layer(
            1,
            0.8,
            name="b",
            title="「head」の出力",
            node="head",
            layer=None,
            metrics=measured(0.8, 0, low=None, high=None),
        ),
    ]
    reading = {**result()["reading"], "positive": "高い", "group_column": "人"}
    item = finish(
        themes,
        theme,
        subject=BUNDLE,
        commit=None,
        metric={"name": "recall", "better": "higher", "form": "rate"},
        reading=reading,
        layers=inner,
        untrained=None,
        best="b",
        even=[],
        rebuilt=True,
    )
    main, baseline = item["tables"]
    assert "recall（大きいほど良い）" in main["what"]
    assert "「高さ」が「高い」のものを、当てたいもの" in main["how"]
    assert "「人」が同じものは、同じ組に" in main["how"]
    # 値を求められなかった層は選べず, 表に無いことが分かる
    assert "入れていません（「encoder」の層 0）" in main["how"]
    pick = {"name": "「head」の出力", "node": "head", "layer": None}
    assert item["choices"] == [pick]
    assert main["source"]["layer"] == pick
    (row,) = main["rows"]
    assert row == {
        "name": "「head」の出力",
        "value": 0.8,
        "low": None,
        "high": None,
        "count": None,
    }
    assert main["source"]["model"] == {
        "kind": None,
        "rate": None,
        "name": None,
        "revision": None,
        "commit": None,
        "bundle": "b-1",
        "title": "声の高さ",
    }
    # 測った後に作り直した推論パッケージでは, 前のモデルの数だと知らせる
    rebuilt = REBUILT.format(title="声の高さ")
    assert main["source"]["notes"] == [*result()["notes"], rebuilt]
    # 幅の無い表に, 幅の説明は書かない
    assert "信頼区間" not in main["how"]
    assert "信頼区間" in baseline["how"]
    # 重みが乱数のモデルを測らなくても, 中身を見ない答えとは比べられる
    assert [row["name"] for row in baseline["rows"]] == ["中身を見ない答え"]
    assert "重みが乱数" not in baseline["how"]


@pytest.mark.parametrize("blind", [0.5, None])
@pytest.mark.parametrize(
    ("metric", "clue"),
    [
        ("accuracy", True),
        ("loss", True),
        ("mae", True),
        ("rmse", True),
        ("recall", False),
        ("precision", False),
        # 後から増えて, 基準になるかを決めていない項目
        ("balance", False),
    ],
)
def test_clue_words(
    themes: Measuring, metric: str, clue: bool, blind: Optional[float]
) -> None:
    """
    手がかりがあるかと, 学習で身に付いたかを, 中身を見ない答えが基準になる項目の表だけ
    で言い, ほかの項目では分からないと書くことを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者
    metric: str
        測った項目
    clue: bool
        手がかりがあるかを言える項目か
    blind: Optional[float]
        中身を見ない答えの値 (求められなければ None)

    Returns
    ----------
    None
    """
    theme = themes.begin()
    form = {"name": metric, "better": "higher", "form": "rate"}
    item = finish(themes, theme, metric=form, blind=measured(blind))
    main, baseline = item["tables"]
    # 画面も, 同じ決まりで文を出す
    question = theme["questions"][0]["id"]
    path = f"/{theme['id']}/questions/{question}/layers"
    view = themes.call("GET", path, None, 200)
    assert (metric in view["clue_metrics"]) == clue

    unknown = "手がかりがあるかも、学習で身に付いたものかも分かりません。"
    assert (unknown in main["how"]) != clue
    assert ("accuracy、loss、MAE、RMSE のうち" in main["how"]) != clue
    assert ("でも測って確かめてください。" in main["how"]) != clue
    learned = "学習で身に付いたものとは言えません。"
    assert (learned in baseline["how"]) == clue
    assert ("基準になりません。" in baseline["how"]) != clue
    # 値を求められなければ, 表に無い行のことは書かない
    shown = blind is not None
    assert ("「中身を見ない答え」は" in baseline["how"]) == shown
    read = "その層から「高さ」を読み取れたとは言えません。"
    assert (read in baseline["how"]) == (clue and shown)


def test_valueless_untrained(themes: Measuring) -> None:
    """
    重みが乱数のモデルのどの層も値を求められなければ, 表に無い行のことを書かないこと
    を確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    bare = [{"name": "8", "title": "層 8", "metrics": measured(None)}]
    item = finish(themes, themes.begin(), untrained=bare)
    baseline = item["tables"][1]
    assert [row["name"] for row in baseline["rows"]] == ["中身を見ない答え"]
    assert "重みが乱数" not in baseline["how"]


@pytest.mark.parametrize(
    ("rebuilt", "note"), [(True, REBUILT), (False, None), (None, GONE)]
)
def test_changed_bundle_is_told(
    themes: Measuring, rebuilt: Optional[bool], note: Optional[str]
) -> None:
    """
    測った推論パッケージが作り直されたか, もう無ければ, 答えの限界に残る知らせを付け,
    そのままなら付けないことを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者
    rebuilt: Optional[bool]
        作り直されたか (無ければ None)
    note: Optional[str]
        付くはずの知らせ

    Returns
    ----------
    None
    """
    item = finish(
        themes, themes.begin(), subject=BUNDLE, commit=None, rebuilt=rebuilt
    )
    added = [] if note is None else [note.format(title="声の高さ")]
    notes = item["tables"][0]["source"]["notes"]
    assert notes == [*result()["notes"], *added]


def test_same_titles_are_refused(themes: Measuring) -> None:
    """
    同じ呼び名の層が 2 つある結果は, 選んだ層と違う層を記録しないように, 使わないこと
    を確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    twins = [layer(8, 12.5), layer(12, 13, title="層 8")]
    item = finish(themes, themes.begin(), layers=twins)
    assert (item["state"], item["reason"]) == (LOST, BROKEN_RESULT)
    assert item["tables"] == item["choices"] == []


def test_long_words(themes: Measuring) -> None:
    """
    層や列の名前が長くても, 記録に残せる長さの文にすることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    layers = [
        layer(number, None if number else 1.0, title=f"「{'n' * 40}」{number}")
        for number in range(100)
    ]
    item = finish(
        themes,
        themes.begin(),
        layers=layers,
        best="0",
        even=[],
        notes=["長" * 5000, " "],
    )
    main = item["tables"][0]
    # 値の無い層が多くても, 初めの 5 つと数だけを書く
    assert main["how"].count("「n") == 5
    assert main["how"].endswith("」5 など 99 個）。")
    (note,) = main["source"]["notes"]
    assert len(note) == MAX_TEXT_CHARS

    # 1 つの名前が長くて後ろを切っても, 幅と, 値から言えないことは残る
    long = [layer(0, 1.0), layer(1, None, title="長" * MAX_TEXT_CHARS)]
    recall = {"name": "recall", "better": "higher", "form": "rate"}
    item = finish(
        themes, themes.begin(), layers=long, best="0", even=[], metric=recall
    )
    how = item["tables"][0]["how"]
    assert len(how) == MAX_TEXT_CHARS and how.endswith("…")
    assert "幅は 90% 信頼区間です。" in how
    assert "手がかりがあるかも、学習で身に付いたものかも分かりません。" in how


@pytest.mark.parametrize(
    ("job", "state", "reason"),
    [
        ({"state": "gathering"}, "gathering", None),
        ({"state": "stopping"}, "stopping", None),
        ({"state": "stopped"}, "stopped", None),
        (
            {"state": "failed", "error": "音声を読めません。"},
            "failed",
            "音声を読めません。",
        ),
        ({"state": "failed"}, "failed", UNMEASURED),
        ({"state": "sleeping"}, "lost", BROKEN_RESULT),
        ({"state": "done", "result": None}, "lost", BROKEN_RESULT),
        (
            {"state": "done", "result": result(layers=[])},
            "lost",
            BROKEN_RESULT,
        ),
        # 数の代わりに文が入っているか, 一番良い層が並びに無いか, そこに値が無い結果
        (
            {
                "state": "done",
                "result": result(
                    layers=[layer(8, 1, metrics=[{"value": "12"}])]
                ),
            },
            "lost",
            BROKEN_RESULT,
        ),
        ({"state": "done", "result": result(best="9")}, "lost", BROKEN_RESULT),
        (
            {
                "state": "done",
                "result": result(
                    layers=[layer(0, None), layer(8, 12)], best="0", even=[]
                ),
            },
            "lost",
            BROKEN_RESULT,
        ),
        (
            {"state": "done", "result": result(even=["9"])},
            "lost",
            BROKEN_RESULT,
        ),
        # 受け取る周波数が正の整数でない結果
        ({"state": "done", "result": result(rate=0)}, "lost", BROKEN_RESULT),
        (
            {"state": "done", "result": result(rate=16000.5)},
            "lost",
            BROKEN_RESULT,
        ),
        (
            {
                "state": "done",
                "result": result(subject={**BUNDLE, "bundle_id": None}),
            },
            "lost",
            BROKEN_RESULT,
        ),
        (
            {
                "state": "done",
                "result": result(layers=[layer(8, None)], best=None, even=[]),
            },
            "done",
            VALUELESS.format(metric="MAE"),
        ),
    ],
)
def test_states(
    themes: Measuring, job: dict[str, Any], state: str, reason: Optional[str]
) -> None:
    """
    推論の段階の様子をそのまま伝え, 使えない結果には理由を付け, 表を作らないことを確か
    める関数

    Parameters
    ----------
    themes: Measuring
        利用者
    job: dict[str, Any]
        推論の段階の様子
    state: str
        返るはずの様子
    reason: Optional[str]
        返るはずの理由

    Returns
    ----------
    None
    """
    theme = themes.begin()
    themes.layers(theme, "POST", body=ASKED)
    themes.stage.enter(**job)
    (item,) = themes.layers(theme)
    assert (item["state"], item["reason"]) == (state, reason)
    assert item["tables"] == []


@pytest.mark.parametrize(
    ("failure", "state", "reason"),
    [
        ((404, "無い"), "lost", LOST_RESULT),
        ((400, "測り直してください。"), "lost", "測り直してください。"),
        ((500, "落ちた"), "unread", UNREACHED),
    ],
)
def test_unread(
    themes: Measuring, failure: tuple[int, str], state: str, reason: str
) -> None:
    """
    1 つの測定を読めなくても, 無くなったのか今だけ読めないのかを見分けて, ほかの測定と一
    緒に返すことを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者
    failure: tuple[int, str]
        推論の段階の応答
    state: str
        返るはずの様子
    reason: str
        返るはずの理由

    Returns
    ----------
    None
    """
    theme = themes.begin()
    themes.layers(theme, "POST", body=ASKED)
    themes.stage.fail["view"] = failure
    (item,) = themes.layers(theme)
    assert (item["state"], item["reason"]) == (state, reason)
    assert item["asked"]["target"] == "高さ"


@pytest.mark.parametrize(
    ("failure", "status", "detail"),
    [
        (
            (400, "評価のデータがありません。"),
            400,
            "評価のデータがありません。",
        ),
        ((404, "推論パッケージ b-9 が無い。"), 404, LOST_BUNDLE),
        # 測る API が無いときの, 英語の文を出さない
        ((404, None), 404, LOST_BUNDLE),
        ((404, {"id": "b-9"}), 404, LOST_BUNDLE),
        ((422, [{"loc": ["limit"]}]), 400, TOO_FEW),
        ((500, "落ちた"), 502, NOT_STARTED),
    ],
)
def test_start_refused(
    themes: Measuring, failure: tuple[int, Any], status: int, detail: str
) -> None:
    """
    測り始められなければ, 直し方の分かる文で断り, 頼んだことにしないことを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者
    failure: tuple[int, Any]
        推論の段階の応答
    status: int
        返るはずの状態の数
    detail: str
        返るはずの文

    Returns
    ----------
    None
    """
    theme = themes.begin()
    themes.stage.fail["start"] = failure
    refused = themes.layers(theme, "POST", body=ASKED, status=status)
    assert refused == detail
    assert not themes.record(theme).exists()


@pytest.mark.parametrize(
    ("changed", "detail"),
    [
        ({"target": " "}, "読み取る答えの列を入れてください。"),
        ({"limit": 0}, "測る件数の上限は 1 以上の数にしてください。"),
        ({"model": {"path": "a"}}, "path という項目は使えません。"),
    ],
)
def test_body_refused(
    themes: Measuring, changed: dict[str, Any], detail: str
) -> None:
    """
    形の違う頼みを, どの項目を直すかの分かる文で断ることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者
    changed: dict[str, Any]
        替える項目
    detail: str
        返るはずの文

    Returns
    ----------
    None
    """
    body = {**ASKED, **changed}
    refused = themes.layers(themes.begin(), "POST", body=body, status=422)
    assert refused == detail
    assert themes.stage.asked == []


@pytest.mark.parametrize("state", ["waiting", "done"])
def test_unsaved(
    themes: Measuring, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    """
    頼んだことを残せなければ, 測り始めたものを止めて消し, 前に測ってあったものは残すこと
    を確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者
    monkeypatch: pytest.MonkeyPatch
        書き込みの差し替え
    state: str
        頼んだときの, 推論の段階の様子

    Returns
    ----------
    None
    """
    theme = themes.begin()
    themes.stage.enter(state)

    def full(path: Path, content: bytes) -> None:
        raise OSError("空きがありません")

    monkeypatch.setattr(theme_store, "write_atomic", full)
    refused = themes.layers(theme, "POST", body=ASKED, status=500)
    assert refused == UNSAVED_LAYERS
    assert list(themes.stage.jobs) == ([KEY] if state == "done" else [])


def test_question_deleted_meanwhile(themes: Measuring) -> None:
    """
    測り始めている間に問いが消されたら, 頼んだことを残さず, 測り始めたものを止めて消すこ
    とを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.begin()
    path = f"/{theme['id']}/questions/{theme['questions'][0]['id']}"
    themes.stage.meanwhile = lambda: themes.edit("DELETE", path)
    refused = themes.call("POST", f"{path}/layers", ASKED, 404)
    assert refused == {"detail": MISSING_QUESTION}
    assert not themes.record(theme).exists()
    assert themes.stage.jobs == {}


def test_missing(themes: Measuring) -> None:
    """
    無い問いと, この問いで頼んでいない測定を断ることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.begin(), "別の問い")
    path = f"/{theme['id']}/questions/000000000000/layers"
    for method, body in (("GET", None), ("POST", ASKED)):
        refused = themes.call(method, path, body, 404)
        assert refused == {"detail": MISSING_QUESTION}
    assert themes.stage.asked == []
    themes.layers(theme, "POST", body=ASKED)
    themes.stage.calls.clear()
    for method, end in (("POST", "/stop"), ("DELETE", "")):
        for index, key in ((1, KEY), (0, OTHER_KEY)):
            place = f"/{key}{end}"
            detail = themes.layers(theme, method, place, None, 404, index)
            assert detail == MISSING_LAYERS
    assert themes.stage.calls == []


def test_confirm(themes: Measuring) -> None:
    """
    測った表を根拠に答えを確定でき, 一番良い層のほかの層も選べることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.begin()
    item = finish(themes, theme)
    # 手で入れた表は, 今までどおり一緒に付けられる
    pairs = [
        [*evidence_of(item), table()],
        evidence_of(item, item["choices"][2]),
    ]
    for evidence in pairs:
        done = themes.confirm(theme, 0, evidence=evidence)
        past = done["questions"][0]["conclusions"][-1]
        kept = [found["numbers"] for found in past["evidence"]][:2]
        assert kept == [found["numbers"] for found in evidence[:2]]
        assert past["limits"][-2:] == result()["notes"]
    assert kept[0]["source"]["layer"]["layer"] == 12


def broken(evidence: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    """
    測った表の根拠を, 今の結果と違うものにする関数

    Parameters
    ----------
    evidence: list[dict[str, Any]]
        測った表の根拠
    name: str
        違わせる所

    Returns
    ----------
    changed: list[dict[str, Any]]
        送る根拠
    """
    main, baseline = (item["numbers"] for item in evidence)
    source = main["source"]
    if name == "value":
        main["rows"][1]["value"] = 11
    elif name == "baseline":
        baseline["rows"][0]["value"] = 90
    elif name == "notes":
        source["notes"] = []
    elif name == "how":
        main["how"] = "数えた"
    elif name == "model":
        source["model"]["commit"] = "000"
    elif name == "data":
        source["data"]["source"] = "/data/別"
    elif name == "order":
        main["rows"].reverse()
    elif name == "unpicked":
        source["layer"] = None
    elif name == "unknown":
        source["layer"] = {"name": "層 9", "node": None, "layer": 9}
    elif name == "mixed":
        source["layer"]["layer"] = 0
    elif name == "alone":
        return evidence[:1]
    elif name == "bare":
        return evidence[1:]
    elif name == "twice":
        return [evidence[0], *evidence]

    return evidence


@pytest.mark.parametrize(
    "name",
    [
        "value",
        "baseline",
        "notes",
        "how",
        "model",
        "data",
        "order",
        "unpicked",
        "unknown",
        "mixed",
        "alone",
        "bare",
        "twice",
    ],
)
def test_changed_tables(themes: Measuring, name: str) -> None:
    """
    送られた表が, 今残っている結果から作る表と 1 か所でも違えば断ることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者
    name: str
        違わせる所

    Returns
    ----------
    None
    """
    theme = themes.begin()
    evidence = broken(evidence_of(finish(themes, theme)), name)
    saved = themes.file(theme).read_bytes()
    refused = themes.confirm(theme, 0, 409, evidence=evidence)
    assert refused == {"detail": CHANGED}
    assert themes.file(theme).read_bytes() == saved


@pytest.mark.parametrize(
    ("job", "failure", "status", "detail"),
    [
        ({"state": "waiting"}, None, 409, UNFINISHED),
        ({"state": "stopping"}, None, 409, UNFINISHED),
        ({"state": "stopped"}, None, 409, HALTED),
        (
            {"state": "failed", "error": "音声を読めません。"},
            None,
            409,
            FAILED.format(reason="音声を読めません。"),
        ),
        (
            # 測り直すと, 番号が同じでも重みが替わっていることがある
            {"state": "done", "result": result(commit="beef")},
            None,
            409,
            CHANGED,
        ),
        ({"state": "done", "result": {}}, None, 409, BROKEN_RESULT),
        (
            {
                "state": "done",
                "result": result(layers=[layer(8, None)], best=None, even=[]),
            },
            None,
            409,
            VALUELESS.format(metric="MAE"),
        ),
        (None, (404, "無い"), 409, LOST_RESULT),
        (None, (400, "測り直してください。"), 409, "測り直してください。"),
        (None, (500, "落ちた"), 502, UNREACHED),
    ],
)
def test_unconfirmable(
    themes: Measuring,
    job: Optional[dict[str, Any]],
    failure: Optional[tuple[int, str]],
    status: int,
    detail: str,
) -> None:
    """
    画面で見た後に結果が使えなくなっていれば, 直し方の分かる文で断り, 答えを残さないこと
    を確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者
    job: Optional[dict[str, Any]]
        替わった後の様子. None なら替えない
    failure: Optional[tuple[int, str]]
        推論の段階の応答. None なら失敗させない
    status: int
        返るはずの状態の数
    detail: str
        返るはずの文

    Returns
    ----------
    None
    """
    theme = themes.begin()
    evidence = evidence_of(finish(themes, theme))
    if job is not None:
        themes.stage.enter(**job)
    if failure is not None:
        themes.stage.fail["view"] = failure
    refused = themes.confirm(theme, 0, status, evidence=evidence)
    assert refused == {"detail": detail}
    assert themes.read(theme)["questions"][0]["conclusions"] == []


def test_other_question(themes: Measuring) -> None:
    """
    別の問いで測った表は, この問いで測り直すまで根拠にできないことを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.begin(), "別の問い")
    evidence = evidence_of(finish(themes, theme))
    refused = themes.confirm(theme, 1, 409, evidence=evidence)
    assert refused == {"detail": UNASKED}
    # 同じ設定で頼めば, 前の結果をそのまま使える
    (item,) = themes.layers(theme, "POST", body=ASKED, index=1)
    assert item["state"] == "done"
    themes.confirm(theme, 1, evidence=evidence)


def test_correct_after_delete(themes: Measuring) -> None:
    """
    測定を消すか, 推論の段階が答えないか, 記録を読めなくても, 確定した表のまま答えの文を
    直せて, 選んだ層を替えるときは測り直しを求めることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.begin()
    item = finish(themes, theme)
    evidence = evidence_of(item)
    themes.confirm(theme, 0, evidence=evidence)
    themes.confirm(theme, 0, evidence=evidence_of(item, item["choices"][0]))
    themes.layers(theme, "DELETE", f"/{KEY}")
    themes.stage.fail["view"] = (500, "落ちた")
    # 1 つ前に確定した表も使える
    done = themes.confirm(theme, 0, evidence=evidence, answer="直した答え")
    assert done["questions"][0]["conclusions"][-1]["answer"] == "直した答え"
    other = evidence_of(item, item["choices"][2])
    refused = themes.confirm(theme, 0, 409, evidence=other)
    assert refused == {"detail": UNASKED}
    themes.record(theme).write_text("{", encoding="utf-8")
    themes.confirm(theme, 0, evidence=evidence)


def test_two_measurements(themes: Measuring) -> None:
    """
    2 つの測定の表を 1 つの答えに付けたとき, 片方だけが違っても断ることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.begin()
    first = evidence_of(finish(themes, theme))
    themes.stage.key = OTHER_KEY
    second = evidence_of(finish(themes, theme, blind=measured(60)))
    themes.confirm(theme, 0, evidence=[*first, *second])
    themes.stage.enter("done", OTHER_KEY)
    # 前に確定した組はそのまま使え, 初めて付ける組は今の結果と比べる
    themes.confirm(theme, 0, evidence=[*second, *first])
    theme = themes.ask(theme, "別の問い")
    themes.layers(theme, "POST", body=ASKED, index=1)
    themes.stage.key = KEY
    themes.layers(theme, "POST", body=ASKED, index=1)
    both = [*first, *second]
    refused = themes.confirm(theme, 1, 409, evidence=both)
    assert refused == {"detail": CHANGED}


def test_stop(themes: Measuring) -> None:
    """
    測っている途中のものを止められ, 消えた測定を止めても今の様子が返ることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.begin()
    themes.layers(theme, "POST", body=ASKED)

    def stop(status: Optional[int] = None) -> Any:
        question = theme["questions"][0]["id"]
        path = f"/{theme['id']}/questions/{question}/layers/{KEY}/stop"
        return themes.call("POST", path, None, status or 200)

    assert stop()["items"][0]["state"] == "stopped"
    themes.stage.jobs.clear()
    assert stop()["items"][0]["state"] == "lost"
    themes.stage.fail["stop"] = (500, "落ちた")
    assert stop(502) == {"detail": UNREACHED}


def test_delete(themes: Measuring) -> None:
    """
    測定を消すと結果も消え, 測っている途中か推論の段階が答えなければ, 問いに残すことを確
    かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.begin()
    themes.layers(theme, "POST", body=ASKED)
    path = f"/{KEY}"
    assert themes.layers(theme, "DELETE", path, status=409) == STILL
    themes.stage.enter("done")
    themes.stage.fail["delete"] = (500, "落ちた")
    assert themes.layers(theme, "DELETE", path, status=502) == UNREACHED
    assert [item["id"] for item in themes.layers(theme)] == [KEY]
    themes.stage.fail.clear()
    assert themes.layers(theme, "DELETE", path) == []
    assert themes.stage.jobs == {}

    # 結果がもう無い測定も, 問いから外せる
    themes.layers(theme, "POST", body=ASKED)
    themes.stage.jobs.clear()
    assert themes.layers(theme, "DELETE", path) == []


@pytest.mark.parametrize("place", ["question", "theme"])
def test_delete_shared(themes: Measuring, place: str) -> None:
    """
    同じ結果を使う問いがほかに残っていれば, 問いから外すだけにすることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者
    place: str
        もう 1 つの問いがある所 (同じテーマか, 別のテーマ)

    Returns
    ----------
    None
    """
    theme = themes.begin()
    if place == "question":
        other, index = themes.ask(theme, "別の問い"), 1
    else:
        other, index = themes.begin(), 0
    themes.layers(theme, "POST", body=ASKED)
    themes.layers(other, "POST", body=ASKED, index=index)
    themes.stage.enter("done")
    assert themes.layers(theme, "DELETE", f"/{KEY}") == []
    (item,) = themes.layers(other, index=index)
    assert item["state"] == "done"
    themes.layers(other, "DELETE", f"/{KEY}", index=index)
    assert themes.stage.jobs == {}


@pytest.mark.parametrize("whole", [False, True])
def test_delete_parent(themes: Measuring, whole: bool) -> None:
    """
    問いかテーマを消すと, そこで頼んだ測定も止めて消し, ほかの問いも使う結果は残すことを
    確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者
    whole: bool
        テーマごと消すか

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.begin(), "別の問い")
    other = themes.begin()
    themes.layers(theme, "POST", body=ASKED)
    themes.layers(other, "POST", body=ASKED)
    themes.stage.key = OTHER_KEY
    themes.layers(theme, "POST", body={**ASKED, "target": "長さ"})
    path = f"/{theme['id']}"
    if not whole:
        path += f"/questions/{theme['questions'][0]['id']}"
    themes.edit("DELETE", path)
    assert list(themes.stage.jobs) == [KEY]
    assert themes.stage.jobs[KEY]["state"] == "waiting"
    if not whole:
        left = json.loads(themes.record(theme).read_text("utf-8"))
        assert left == {"items": []}


def test_delete_while_down(themes: Measuring) -> None:
    """
    推論の段階が答えなくても, 問いとテーマを消せることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.begin(), "別の問い")
    themes.layers(theme, "POST", body=ASKED)
    themes.layers(theme, "POST", body=ASKED, index=1)
    themes.stage.fail.update(stop=(500, "落ちた"), delete=(500, "落ちた"))
    first = theme["questions"][0]["id"]
    left = themes.edit("DELETE", f"/{theme['id']}/questions/{first}")
    assert len(left["questions"]) == 1
    # 残った問いで頼んだものは, そのまま見られる
    assert [item["id"] for item in themes.layers(theme)] == [KEY]
    themes.edit("DELETE", f"/{theme['id']}")
    assert not themes.file(theme).parent.exists()


def test_unreadable_record(themes: Measuring) -> None:
    """
    記録を読めなければ, 上書きせずに直し方を伝え, ほかのテーマの測定の結果を消さないこと
    と, テーマは消せることを確かめる関数

    Parameters
    ----------
    themes: Measuring
        利用者

    Returns
    ----------
    None
    """
    theme, other = themes.begin(), themes.begin()
    evidence = evidence_of(finish(themes, theme))
    themes.layers(other, "POST", body=ASKED)
    themes.record(theme).write_text("{", encoding="utf-8")
    themes.stage.asked.clear()
    for method, body in (("GET", None), ("POST", ASKED)):
        detail = themes.layers(theme, method, body=body, status=409)
        assert "layers.json を読めません" in detail
    # 残せないものは, 測り始めもしない
    assert themes.stage.asked == []
    refused = themes.confirm(theme, 0, 409, evidence=evidence)
    assert "layers.json を読めません" in refused["detail"]
    assert themes.record(theme).read_text("utf-8") == "{"
    # 読めないテーマも使っているかもしれないので, 結果は残す
    assert themes.layers(other, "DELETE", f"/{KEY}") == []
    assert list(themes.stage.jobs) == [KEY]
    themes.edit("DELETE", f"/{theme['id']}")
    assert not themes.file(theme).parent.exists()


class Growing(Opening):
    """問題の無い問いから始めて, 層ごとに測った数でも答える人"""

    def __init__(self, directory: Path):
        self.stage = LayerStage()
        super().__init__(directory)

    def infer_stage(self) -> FastAPI:
        """
        層ごとにも測れる, 推論の段階の代わりを作る関数

        Parameters
        ----------
        None

        Returns
        ----------
        stage: FastAPI
            段階の API
        """
        return self.stage.add(super().infer_stage())

    def finish(self, theme: dict[str, Any], index: int) -> Any:
        """
        問いのために測り終えた表を, 答えの根拠として送る形で返す関数

        Parameters
        ----------
        theme: dict[str, Any]
            テーマ
        index: int
            問いの番号

        Returns
        ----------
        evidence: Any
            送る根拠
        """
        question = theme["questions"][index]["id"]
        path = f"/themes/{theme['id']}/questions/{question}/layers"
        self.call("POST", path, ASKED, 201)
        self.stage.enter("done")
        (item,) = self.call("GET", path, None)["items"]

        return evidence_of(item)


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Growing]:
    """
    一時ディレクトリを保存場所にした, 問題の無い問いから始める利用者を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    answers: Iterator[Growing]
        利用者
    """
    answers = Growing(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_open_answer(answers: Growing) -> None:
    """
    問題の無い問いに答えて次の問いへ進む API でも, 測った表を今の結果と比べることを確かめ
    る関数

    Parameters
    ----------
    answers: Growing
        利用者

    Returns
    ----------
    None
    """
    theme = answers.begin()
    evidence = answers.finish(theme, 0)
    wrong = broken(json.loads(json.dumps(evidence)), "value")
    refused = answers.reply(
        theme, status=409, conclusion={**FOUND, "evidence": wrong}
    )
    assert refused == {"detail": CHANGED}
    done = answers.reply(theme, conclusion={**FOUND, "evidence": evidence})
    past = done["theme"]["questions"][0]["conclusions"][0]
    assert past["evidence"][0]["numbers"]["origin"] == "layers"
    assert past["limits"] == [*result()["notes"], *FOUND["limits"]]


def test_problem_answer(answers: Growing) -> None:
    """
    問題のある問いに答える API でも, 何で測るかを決める前から, その問いで測った表を根拠に
    でき, 違う表は断ることを確かめる関数

    Parameters
    ----------
    answers: Growing
        利用者

    Returns
    ----------
    None
    """
    theme, problem = answers.grow()
    evidence = answers.finish(theme, -1)
    wrong = broken(json.loads(json.dumps(evidence)), "value")
    asked = {"text": "どの層にあるか", "kind": "describe"}
    seen = answers.tried(problem, kind="describe")
    made = sent_evidence(seen)

    def answer(tables: list[Any], status: int) -> Any:
        return answers.decided(
            problem,
            status,
            question=asked,
            conclusion={
                "answer": "8 層にある。",
                "evidence": [*made, *tables],
                "limits": [],
            },
            measurement=seen["measurement"],
            next_question=None,
        )

    assert answer(wrong, 409) == {"detail": CHANGED}
    done = answer(evidence, 201)
    past = done["theme"]["questions"][-1]["conclusions"][-1]
    tables = [item for item in past["evidence"] if item["kind"] == "numbers"]
    assert [item["numbers"] for item in tables] == [
        item["numbers"] for item in evidence
    ]


def test_problem_without_theme(answers: Growing) -> None:
    """
    テーマの無い問題では, ほかの問いで測った表を根拠にできず, テーマも作らないことを確か
    める関数

    Parameters
    ----------
    answers: Growing
        利用者

    Returns
    ----------
    None
    """
    evidence = answers.finish(answers.begin(), 0)
    before = answers.themes()
    refused = answers.answer(
        PROBLEM,
        409,
        question={"text": "どの層にあるか", "kind": "describe"},
        conclusion={
            "answer": "8 層にある。",
            "evidence": [*CONCLUSION["evidence"], *evidence],
            "limits": [],
        },
        next_question=None,
    )
    assert refused == {"detail": UNASKED}
    assert answers.themes() == before
