import asyncio
import csv
import hashlib
import os
import re
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from fastapi import HTTPException
from ml_quest import MEASURE_METHOD_NAMES
from test_answers import (
    CHAIN,
    CONCLUSION,
    NEXT,
    OWN_FIELDS,
    PROBLEM,
    RESULT,
    Answers,
    brief,
)

from ml_studio import theme_rows, theme_store
from ml_studio.answer_api import NOT_MADE
from ml_studio.stages import (
    ALLOWED_CALLS,
    PREDICT_TIMEOUT,
    THEME_CALLS,
    StageClient,
)
from ml_studio.theme_held import FEW_LEFT, LEFT_IN
from ml_studio.theme_records import FORMAT_VERSION
from ml_studio.theme_rows import (
    BROKEN_BUNDLE,
    CHANGED,
    LOST_REST,
    MAKE_BUNDLE,
    NO_BUNDLE,
    NO_RESULT,
    NOT_FILE,
    OTHER_DATA,
    OTHER_METHOD,
    OTHER_READING,
    PARTED,
    POINT_AGAIN,
    REPLACED,
    TAKE_AGAIN,
    UNFINISHED,
    UNPASSED,
    UNREAD,
    Why,
    file_digest,
)
from ml_studio.theme_store import (
    ROWS_DIR_NAME,
    THEME_FILE,
    ThemeStore,
)

# 前の問題のデータ (12 行) と, その読み方. 代わりの取り分けは, 4 行に 1 行を
# 評価に使う行にする
ROWS = [["member_id", "churned"], *([str(i), str(i % 2)] for i in range(12))]
OPTIONS = {"time_column": None, "kind": "table"}
# 取り分けた行の読み方 (推論の段階が CSV に書き直すので, 前の問題の読み方とは
# 違う. 値の無い項目は, 後のモデルに残っている設定を打ち消して, どのモデルで
# 測っても同じ順で読むための指示なので, 落とすと意味が変わる). COUNTS は, 次の
# 問いに残る記録
READING = {"encoding": "utf-8-sig", "sep": ",", "time_column": None}
HELD = b"member_id,churned\r\n0,0\r\n4,0\r\n8,0\r\n"
COUNTS = {
    "evaluation_digest": hashlib.sha256(HELD).hexdigest(),
    "evaluation_rows": 3,
    "rest_rows": 9,
    "excluded_rows": 0,
    "reason": None,
    "again": None,
    "dropped_rows": None,
    "left": None,
}


def reason_of(why: Why, rest: Optional[int] = None) -> dict[str, Any]:
    """
    評価に使う行を除けなかったときに, 問いに残る記録を作る関数

    Parameters
    ----------
    why: Why
        理由と, 次にすること
    rest: Optional[int] = None
        中身で見分けて除くと少なすぎるので除かなかったときの, 除いた後に残る行の数.
        評価に使う行が入っていなければ None

    Returns
    ----------
    passed: dict[str, Any]
        問いの passed
    """
    passed = {**dict.fromkeys(COUNTS), **why._asdict()}
    if rest is not None:
        name = "「解約の引き止め」の評価"
        passed["left"] = f"{FEW_LEFT.format(name, rest)}{LEFT_IN}"

    return passed


# 前の形 (バージョン 1) のテーマの記録
OLD_THEME = """\
format_version: 1
id: 9e87269bcb77
goal: 解約を減らす
scope: null
created_at: '2026-12-27T03:04:35+09:00'
updated_at: '2026-12-27T03:04:35+09:00'
evaluations:
- id: 1616c749a280
  name: 来月の会員
  metric:
    name: accuracy
    better: higher
  guards: []
  method: fixed
  conditions: null
  data:
    source: /data/churn.csv
    loader: csv
    options: null
questions:
- id: 33d721ab0eb9
  text: 作ったモデルを使ってよいか
  kind: usable
  evaluation: 1616c749a280
  line: 0.8
  margin: null
  compare: []
  problem: 0123456789ab
  premises: []
  kept: null
  conclusions:
  - answer: 線に届いた。
    verdict: good
    evidence:
    - id: result-1
      kind: result
      problem: 0123456789ab
      text: 正しい割合 0.82
    limits:
    - 12 行だけで測った
    next: null
    basis:
      question:
        text: 作ったモデルを使ってよいか
        line: 0.8
        margin: null
        compare: []
        problem: 0123456789ab
      evaluation:
        id: 1616c749a280
        name: 来月の会員
        metric:
          name: accuracy
          better: higher
        guards: []
        method: fixed
        conditions: null
        data:
          source: /data/churn.csv
          loader: csv
          options: null
      premises: []
    version: 1
    confirmed_at: '2026-12-27T03:04:35+09:00'
- id: 8cab532c1b78
  text: 問い合わせの回数を足すと良くなるか
  kind: usable
  evaluation: 1616c749a280
  line: 0.8
  margin: null
  compare: []
  problem: null
  premises:
  - question: 33d721ab0eb9
    conclusion: 1
  kept: null
  conclusions: []
"""


def write_rows(path: Path, rows: list[list[str]]) -> None:
    """
    表を CSV に書く関数

    Parameters
    ----------
    path: Path
        書くファイル
    rows: list[list[str]]
        列の名前と行

    Returns
    ----------
    None
    """
    with path.open("w", newline="", encoding="utf-8") as file:
        csv.writer(file).writerows(rows)


def read_table(path: str) -> list[list[str]]:
    """
    CSV を, 列の名前も入れて読む関数

    Parameters
    ----------
    path: str
        読むファイル

    Returns
    ----------
    table: list[list[str]]
        列の名前と行
    """
    with Path(path).open(newline="", encoding="utf-8") as file:
        table = list(csv.reader(file))

    return table


def read_rows(path: str) -> list[list[str]]:
    """
    CSV の行を, 列の名前を除いて読む関数

    Parameters
    ----------
    path: str
        読むファイル

    Returns
    ----------
    rows: list[list[str]]
        行
    """
    return read_table(path)[1:]


class Rows(Answers):
    """データのファイルがある問題で, 次の問いへ進む人"""

    def __init__(self, directory: Path):
        super().__init__(directory)
        source = directory.parent / "churn.csv"
        source.parent.mkdir(parents=True)
        write_rows(source, ROWS)
        self.source = str(source)
        self.problems[PROBLEM]["data"] = {
            "source": self.source,
            "loader": "csv",
            "options": OPTIONS,
        }
        # 取り分けを頼まれた内容, 取り分けにかかる秒数, 表を書いた後に割り込む
        # 操作, 推論パッケージごとの, 4 行のうち何番目を評価に使う行にするか
        # (書いていなければ最初の行)
        self.split = self.set_aside
        self.asked: list[tuple[str, dict[str, Any]]] = []
        self.seconds = 0.0
        self.between: Any = None
        self.turns: dict[str, int] = {}

    async def set_aside(self, bundle: str, body: dict[str, Any]) -> Any:
        """
        推論の段階の代わりに, 評価に使う行と残りの行を書く関数

        Parameters
        ----------
        bundle: str
            推論パッケージの識別子
        body: dict[str, Any]
            source, options, directory

        Returns
        ----------
        found: Any
            evaluation と rest の path, rows, options と, excluded と reason
        """
        self.asked.append((bundle, body))
        place = Path(body["directory"])
        assert not place.exists()
        rows = read_table(body["source"])
        await asyncio.sleep(self.seconds)
        place.mkdir(parents=True)
        found: dict[str, Any] = {"reason": None, "excluded": 0}
        for name, held in (("evaluation", True), ("rest", False)):
            picked = [
                row
                for index, row in enumerate(rows[1:])
                if (index % 4 == self.turns.get(bundle, 0)) is held
            ]
            path = place / f"churn_{name}.csv"
            write_rows(path, [rows[0], *picked])
            found[name] = {
                "path": str(path),
                "rows": len(picked),
                "options": READING if held else {"sep": ","},
            }
        if self.between is not None:
            self.between()

        return found

    def places(self) -> list[Path]:
        """
        テーマの保存場所に残っている, 取り分けた行のフォルダを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        places: list[Path]
            フォルダ
        """
        places = sorted(self.directory.glob(f"*/{ROWS_DIR_NAME}/*"))

        return places

    def data_of(self, problem: str) -> list[list[str]]:
        """
        問題に入っているデータの行を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        rows: list[list[str]]
            行
        """
        rows = read_rows(self.problems[problem]["data"]["source"])

        return rows

    def edit_evaluation(self, theme: dict[str, Any], **extra: Any) -> Any:
        """
        テーマの最初の評価を直す関数

        Parameters
        ----------
        theme: dict[str, Any]
            見ていたテーマ
        **extra: Any
            上書きする項目

        Returns
        ----------
        theme: Any
            直したテーマ
        """
        used = theme["evaluations"][0]
        sent = {k: v for k, v in used.items() if k not in OWN_FIELDS}
        path = f"/themes/{theme['id']}/evaluations/{used['id']}"
        body = {**sent, **extra, "revision": theme["revision"]}

        return self.call("PUT", path, body)

    def go_on(self, problem: str) -> Any:
        """
        次の問題でも推論まで済ませて答えを確定し, 3 つ目の問いへ進む関数

        Parameters
        ----------
        problem: str
            次の問題の識別子

        Returns
        ----------
        done: Any
            答えを確定した応答
        """
        self.solved = problem
        evidence = [{"kind": "result", "id": RESULT, "problem": problem}]
        done = self.answer(
            problem,
            conclusion={**CONCLUSION, "evidence": evidence},
            next_question={**NEXT, "text": "年代を足すと良くなるか"},
        )
        self.solved = PROBLEM

        return done

    def make(self, theme: dict[str, Any], question: str, status: int) -> Any:
        """
        テーマの画面から, 次の問いの問題を作る関数

        Parameters
        ----------
        theme: dict[str, Any]
            見ていたテーマ
        question: str
            問いの識別子
        status: int
            返るはずの状態の数

        Returns
        ----------
        found: Any
            応答の JSON
        """
        path = f"/themes/{theme['id']}/questions/{question}/problem"

        return self.call("POST", path, {"revision": theme["revision"]}, status)


@pytest.fixture
def answers(tmp_path: Path) -> Iterator[Rows]:
    """
    一時ディレクトリを保存場所にした, 次の問いへ進む人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ

    Yields
    ----------
    answers: Rows
        利用者
    """
    answers = Rows(tmp_path / "studio" / "themes")
    with answers.client:
        yield answers


def test_set_aside(answers: Rows) -> None:
    """
    次の問いへ進むと, 前のモデルが学習に使っていない行がテーマのフォルダに
    取り分けられ, 残りの行だけが次の問題に渡ることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    assert answers.draft()["sets_aside"] is True
    done = answers.answer()
    theme, made = done["theme"], done["next"]["problem"]
    assert done["failure"] is None

    # 頼んだ内容
    ((bundle, sent),) = answers.asked
    (place,) = answers.places()
    assert bundle == "b-1"
    assert sent == {
        "source": answers.source,
        "options": OPTIONS,
        "directory": str(place),
    }
    assert place.parent.parent == answers.directory / theme["id"]

    # 評価は取り分けた行で測り, 次の問題には残りの行だけが入る
    (evaluation,) = theme["evaluations"]
    held = read_rows(evaluation["data"]["source"])
    rest = answers.data_of(made)
    assert held == [["0", "0"], ["4", "0"], ["8", "0"]]
    assert sorted([*held, *rest]) == sorted(ROWS[1:])
    assert evaluation["data"] == {
        "source": str(place / "churn_evaluation.csv"),
        "loader": "csv",
        "options": READING,
    }
    record = evaluation["set_aside"]
    assert record["problem"] == PROBLEM
    assert record["bundle"] == answers.asked[0][0]
    assert record["original"]["source"] == answers.source
    assert record["original"]["options"] == OPTIONS
    assert record["original_digest"] == file_digest(answers.source)
    assert record["rest_digest"] == file_digest(record["rest"]["source"])
    assert record["rest"]["source"] == str(place / "churn_rest.csv")
    assert {key: record.get(key) for key in COUNTS} == COUNTS

    # 確定した答えに見直しの印は付かず, 元の問題のデータは変わらない
    first, second = theme["questions"]
    assert first["marks"] == [] and first["passed"] is None
    assert first["conclusions"][0]["basis"]["evaluation"] == evaluation
    assert second["passed"] == COUNTS
    assert read_rows(answers.source) == ROWS[1:]

    # 問題のページに行の数を返し, 問題には記録を書かない
    link = answers.call("GET", f"/problems/{made}")["theme"]
    assert link["passed"] == COUNTS
    assert answers.listed()["theme"]["passed"] is None
    for problem in (PROBLEM, made):
        copied = answers.problems[problem]["theme"]
        assert copied["evaluation"]["data"] == evaluation["data"]
        assert "set_aside" not in copied["evaluation"]
        assert "passed" not in copied["question"]
    assert answers.draft()["sets_aside"] is False


def test_empty_options(answers: Rows) -> None:
    """
    評価に使う行の読み方の, 値の無い項目が, ファイルに残して読み直した後も,
    問題に書く評価でも, 評価を直した後でも落ちないことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    theme = answers.answer()["theme"]
    path = answers.directory / theme["id"] / THEME_FILE
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    (written,) = record["evaluations"]
    basis = record["questions"][0]["conclusions"][0]["basis"]
    for evaluation in (written, basis["evaluation"]):
        assert evaluation["data"]["options"] == READING

    stored = ThemeStore(answers.directory).read(theme["id"])
    assert stored.theme is not None and stored.revision == theme["revision"]
    data = stored.theme.evaluations[0].data
    assert data is not None and data.options == READING

    # 画面から名前だけを直したとき
    (theme,) = answers.themes()
    theme = answers.edit_evaluation(theme, name="別の名前")
    assert theme["evaluations"][0]["data"]["options"] == READING
    for problem in answers.problems.values():
        copied = problem["theme"]["evaluation"]
        assert copied["name"] == "別の名前"
        assert copied["data"]["options"] == READING


def test_same_rows(answers: Rows) -> None:
    """
    別の次の問いへ枝分かれしても, 3 つ目の問いへ進んでも, 取り分けは 1 回
    だけで, 同じ残りの行が渡ることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    made = answers.answer()["next"]["problem"]
    rest = answers.data_of(made)

    # 1 つ目の問いから, 別の次の問いへ
    other = {**NEXT, "text": "平日だけ使うと良くなるか"}
    branch = answers.answer(conclusion=None, next_question=other)
    assert answers.data_of(branch["next"]["problem"]) == rest

    # 2 つ目の問題のデータは, もう残りの行だけになっている
    third = answers.go_on(made)
    assert answers.data_of(third["next"]["problem"]) == rest
    questions = third["theme"]["questions"]
    assert [item["passed"] for item in questions] == [None, *[COUNTS] * 3]
    assert [item["marks"] for item in questions] == [[]] * 4
    assert len(answers.asked) == len(answers.places()) == 1

    # 消えた問題を作り直しても同じ
    del answers.problems[made]
    theme = answers.make(third["theme"], questions[1]["id"], 201)
    again = theme["questions"][1]
    assert again["passed"] == COUNTS
    assert answers.data_of(again["problem"]["id"]) == rest
    assert len(answers.asked) == 1

    # テーマを消すと, 取り分けた行も消える
    revision = answers.themes()[0]["revision"]
    answers.call("DELETE", f"/themes/{theme['id']}?revision={revision}")
    assert list(answers.directory.iterdir()) == []


def test_copied_data(answers: Rows) -> None:
    """
    データを丸ごと引き継いだ問題からは, 場所が違っても中身が同じなら取り
    分けることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    split, answers.split = answers.split, None
    first = answers.answer()
    made = first["next"]["problem"]
    assert answers.data_of(made) == ROWS[1:]
    assert first["theme"]["questions"][1]["passed"] == reason_of(NO_BUNDLE)

    answers.split = split
    third = answers.go_on(made)
    assert third["theme"]["questions"][2]["passed"] == COUNTS
    (evaluation,) = third["theme"]["evaluations"]
    assert evaluation["set_aside"]["problem"] == made
    assert evaluation["set_aside"]["original"]["source"] == answers.source


def test_replaced_data(answers: Rows) -> None:
    """
    取り分けた後に使う人が前の問題のデータを替えていれば, 同じ行で比べられない理由を
    残し, 評価に使う行を除くと少なすぎるデータは, そのまま渡すことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    made = answers.answer()["next"]["problem"]
    data = answers.problems[made]["data"]
    write_rows(Path(data["source"]), ROWS[:6])
    third = answers.go_on(made)
    assert answers.data_of(third["next"]["problem"]) == ROWS[1:6]
    passed = [item["passed"] for item in third["theme"]["questions"]]
    assert passed[1:] == [COUNTS, reason_of(REPLACED, 3)]

    # 中身が同じで読み方だけが違うデータも, 読み方が同じで中身だけが違う
    # データも, 取り分ける前のデータとはみなさない
    data = answers.problems[PROBLEM]["data"]
    for text, changed, rest in (
        ("読み方を替えた後の問い", {**data, "options": {"kind": "x"}}, 9),
        ("中身を替えた後の問い", data, 5),
    ):
        answers.problems[PROBLEM]["data"] = changed
        if changed is data:
            write_rows(Path(data["source"]), ROWS[:8])
        branch = answers.answer(
            conclusion=None, next_question={**NEXT, "text": text}
        )
        passed = branch["theme"]["questions"][-1]["passed"]
        assert passed == reason_of(REPLACED, rest)
        assert passed["again"] == POINT_AGAIN
    assert len(answers.asked) == 1


def test_unfinished_source(answers: Rows) -> None:
    """
    設定に直す所がある問題から進んでも, もう残りの行だけなら同じ行で比べられ
    ると記録し, 取り分ける前のデータなら読み方を確かめられない理由を残すこと
    を確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    made = answers.answer()["next"]["problem"]
    answers.problems[made]["unfinished"] = True
    third = answers.go_on(made)
    assert third["theme"]["questions"][2]["passed"] == COUNTS
    assert answers.data_of(third["next"]["problem"]) == answers.data_of(made)

    answers.problems[PROBLEM]["unfinished"] = True
    other = {**NEXT, "text": "別の問い"}
    branch = answers.answer(conclusion=None, next_question=other)
    assert branch["theme"]["questions"][3]["passed"] == reason_of(UNREAD)
    assert answers.data_of(branch["next"]["problem"]) == ROWS[1:]


def test_lost_rest(answers: Rows) -> None:
    """
    取り分けた残りの行のファイルが変わっていれば渡さないことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    theme = answers.answer()["theme"]
    rest = Path(theme["evaluations"][0]["set_aside"]["rest"]["source"])
    for text in ("書き替えた後の問い", "消した後の問い"):
        if text.startswith("消した"):
            rest.unlink()
        else:
            rest.write_text("x", encoding="utf-8")
        other = {**NEXT, "text": text}
        done = answers.answer(conclusion=None, next_question=other)
        passed = done["theme"]["questions"][-1]["passed"]
        assert passed == reason_of(LOST_REST, 9)
        assert answers.data_of(done["next"]["problem"]) == ROWS[1:]


@pytest.mark.parametrize("method", ["environment", "human"])
def test_other_method(answers: Rows, method: str) -> None:
    """
    固定のデータでも新しい期間でも測らない評価では取り分けず, その理由を残すことを
    確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    method: str
        測り方

    Returns
    ----------
    None
    """
    evaluation = answers.draft()["draft"]["evaluation"]
    done = answers.answer(evaluation={**evaluation, "method": method})
    reason = OTHER_METHOD.format(MEASURE_METHOD_NAMES[method])
    check_whole(answers, done, Why(reason))
    assert answers.asked == [] and answers.draft()["sets_aside"] is False


def check_whole(answers: Rows, done: dict[str, Any], why: Why) -> None:
    """
    データを丸ごと渡して次へ進み, 理由だけを残したことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    done: dict[str, Any]
        答えを確定した応答
    why: Why
        残るはずの理由と, 次にすること

    Returns
    ----------
    None
    """
    assert done["failure"] is None
    assert answers.data_of(done["next"]["problem"]) == ROWS[1:]
    theme = done["theme"]
    assert theme["questions"][-1]["passed"] == reason_of(why)
    assert theme["questions"][0]["marks"] == []
    (evaluation,) = theme["evaluations"]
    assert evaluation["set_aside"] is None
    assert evaluation["data"]["source"] == answers.source
    assert answers.places() == []


@pytest.mark.parametrize(
    ("case", "why"),
    [
        ("parted", PARTED),
        ("unfinished", UNREAD),
        ("folder", NOT_FILE),
        ("no-data", NOT_FILE),
        ("other-data", OTHER_DATA),
        ("other-reading", OTHER_READING),
        ("no-evidence", NO_RESULT),
        ("gone-result", NO_BUNDLE),
        ("result", UNFINISHED),
        ("gone-bundle", NO_BUNDLE),
    ],
)
def test_not_taken(answers: Rows, case: str, why: Why) -> None:
    """
    取り分ける場合に当てはまらなければ, 理由を残して次へ進むことを確かめる
    関数

    Parameters
    ----------
    answers: Rows
        利用者
    case: str
        当てはまらない場合
    why: Why
        残るはずの理由と, 次にすること

    Returns
    ----------
    None
    """
    body: dict[str, Any] = {}
    item = answers.problems[PROBLEM]
    evaluation = answers.draft()["draft"]["evaluation"]
    if case == "parted":
        answers.parts = ["気温", "傘"]
        answers.settings["parts"] = [
            {"handoff": {"data": {"source": item["data"]}}}
        ]
        answers.results = [brief("good", chain=CHAIN)]
        assert answers.draft()["sets_aside"] is False
    elif case == "unfinished":
        body["evaluation"] = evaluation
        item["unfinished"] = True
    elif case in ("folder", "no-data"):
        folder = Path(answers.source).parent / "empty"
        folder.mkdir()
        data = {**item["data"], "source": str(folder)}
        item["data"] = data if case == "folder" else {"source": ""}
        # 中にファイルがあるフォルダかは, 取り分けるときに確かめる
        assert answers.draft()["sets_aside"] is (case == "folder")
        body["evaluation"] = evaluation
    elif case == "other-data":
        other = Path(answers.source).with_name("other.csv")
        write_rows(other, ROWS[:4])
        body["evaluation"] = {
            **evaluation,
            "data": {**evaluation["data"], "source": str(other)},
        }
    elif case == "other-reading":
        body["evaluation"] = {
            **evaluation,
            "data": {**evaluation["data"], "options": {"kind": "timeseries"}},
        }
    elif case == "no-evidence":
        body["conclusion"] = {**CONCLUSION, "evidence": []}
    elif case == "gone-bundle":
        answers.split = None
    else:
        answers.fail = {case}
    if case in ("folder", "no-data"):
        # データのファイルが無くても, 問題は作れるものとする
        answers.copied = lambda *_: None  # type: ignore[method-assign]
    done = answers.answer(**body)
    assert done["failure"] is None and done["next"]["problem"] is not None
    passed = done["theme"]["questions"][1]["passed"]
    assert passed == reason_of(why)
    assert done["theme"]["evaluations"][0]["set_aside"] is None
    assert answers.asked == [] and answers.places() == []


@pytest.mark.parametrize(
    ("found", "why"),
    [
        ({"reason": "全て使っています。"}, Why("全て使っています。")),
        (HTTPException(400, "列がない。"), Why("列がない。", TAKE_AGAIN)),
        (HTTPException(404, "無い"), NO_BUNDLE),
        (HTTPException(500, "Internal"), UNFINISHED),
        (HTTPException(409, "使用中"), UNFINISHED),
        (RuntimeError("壊れた"), UNFINISHED),
        (None, UNFINISHED),
        ({}, UNFINISHED),
        ({"evaluation": None, "rest": None, "reason": None}, UNFINISHED),
    ],
)
def test_split_fails(answers: Rows, found: Any, why: Why) -> None:
    """
    推論の段階が取り分けられなくても次の問いへ進み, 理由を残すことを確かめる
    関数

    Parameters
    ----------
    answers: Rows
        利用者
    found: Any
        推論の段階の応答か失敗
    why: Why
        残るはずの理由と, 次にすること

    Returns
    ----------
    None
    """

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        if isinstance(found, Exception):
            raise found
        return found

    answers.split = split
    check_whole(answers, answers.answer(), why)

    # 次に進むときには, もう一度取り分けを試す
    answers.split = answers.set_aside
    other = {**NEXT, "text": "別の問い"}
    again = answers.answer(conclusion=None, next_question=other)
    assert again["theme"]["questions"][2]["passed"] == COUNTS
    assert again["theme"]["questions"][1]["passed"] == reason_of(why)


def test_broken_bundle(answers: Rows) -> None:
    """
    前のモデルの推論パッケージのファイルが消えていたら, 長い場所の入った段階の
    文の代わりに, 作り直し方を伝えることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        raise HTTPException(400, "/長い/場所 に inference.yaml がありません。")

    answers.split = split
    answers.unread = {"b-1"}
    check_whole(answers, answers.answer(), BROKEN_BUNDLE)

    # 文の中のボタンの名前は, 推論の段階の画面にある
    page = "ML-Provide/frontend/src/features/bundles/BundlesPage.tsx"
    code = (Path(__file__).parents[2] / page).read_text(encoding="utf-8")
    names = re.findall("「(.+?)」", MAKE_BUNDLE)
    assert names and all(name in code for name in names)
    assert BROKEN_BUNDLE.again and MAKE_BUNDLE in BROKEN_BUNDLE.again


@pytest.mark.parametrize(
    "broken",
    [
        {"rows": True},
        {"rows": 0},
        {"rows": "9"},
        {"path": None},
        {"path": "churn_rest.csv"},
        {"options": ["kind"]},
        "missing",
        "outside",
        "uncounted",
    ],
)
@pytest.mark.parametrize("side", ["evaluation", "rest"])
def test_broken_sides(answers: Rows, side: str, broken: Any) -> None:
    """
    できあがっていない表を, 取り分けたものとして使わないことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    side: str
        崩す側
    broken: Any
        崩し方

    Returns
    ----------
    None
    """

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        found = await answers.set_aside(bundle, body)
        path = Path(found[side]["path"])
        if broken == "missing":
            path.unlink()
        elif broken == "outside":
            found[side]["path"] = answers.source
        elif broken == "uncounted":
            del found["excluded"]
        else:
            found[side].update(broken)
        return found

    answers.split = split
    check_whole(answers, answers.answer(), UNFINISHED)


def test_taken_place(answers: Rows, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    書き出すフォルダがもうあれば別の名前を選び, それでも埋まっていたときに,
    その文を使う人に見せないことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    monkeypatch: pytest.MonkeyPatch
        同じ名前が 2 度出るようにするため

    Returns
    ----------
    None
    """
    theme = answers.answer()["theme"]
    (used,) = answers.places()
    names = iter([used.name, used.name, "b" * 12])
    with monkeypatch.context() as patch:
        patch.setattr(theme_store, "new_id", lambda: next(names))
        place = ThemeStore(answers.directory).rows_place(theme["id"])
    assert place == used.with_name("b" * 12)

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        Path(body["directory"]).mkdir()
        raise HTTPException(400, f"{body['directory']} は既にあります。")

    answers.split = split
    data = answers.problems[PROBLEM]["data"]
    answers.edit_evaluation(theme, data=data)
    other = {**NEXT, "text": "別の問い"}
    done = answers.answer(conclusion=None, next_question=other)
    assert done["theme"]["questions"][2]["passed"] == reason_of(UNFINISHED)
    assert answers.places() == [used]


def test_too_slow(answers: Rows, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    待つ時間の上限を超えたら丸ごと渡して進み, 後から書き終わった表を使わずに
    次のときに片付けることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    monkeypatch: pytest.MonkeyPatch
        上限を短くするため

    Returns
    ----------
    None
    """
    monkeypatch.setattr(theme_rows, "SET_ASIDE_SECONDS", 0.05)
    late: list[Path] = []
    checked = threading.Event()

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        # 呼び出し側が待つのをやめても, 推論の段階のスレッドは書き続ける
        def write() -> None:
            checked.wait(10)
            place = Path(body["directory"])
            place.mkdir(parents=True)
            late.append(place)

        threading.Thread(target=write).start()
        await asyncio.sleep(10)

    answers.split = split
    check_whole(answers, answers.answer(), UNFINISHED)
    checked.set()
    for _ in range(100):
        if late:
            break
        time.sleep(0.02)
    assert answers.places() == late != []

    monkeypatch.undo()
    answers.split = answers.set_aside
    other = {**NEXT, "text": "別の問い"}
    done = answers.answer(conclusion=None, next_question=other)
    assert done["theme"]["questions"][2]["passed"] == COUNTS
    (place,) = answers.places()
    assert place not in late


def test_long_wait(answers: Rows, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    大きな表でも途中で諦めないように, 取り分けにはほかの呼び出しより長い上限
    を使うことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    monkeypatch: pytest.MonkeyPatch
        上限を読み取るため

    Returns
    ----------
    None
    """
    post, waits = StageClient.post, {}

    async def watch(
        self: StageClient, stage: str, path: str, payload: Any, **options: Any
    ) -> Any:
        waits[path] = options.get("timeout")
        return await post(self, stage, path, payload, **options)

    monkeypatch.setattr(StageClient, "post", watch)
    assert answers.answer()["theme"]["questions"][1]["passed"] == COUNTS
    assert waits["/bundles/b-1/set-aside"] == theme_rows.SET_ASIDE_SECONDS
    assert theme_rows.SET_ASIDE_SECONDS > PREDICT_TIMEOUT


def test_excluded(answers: Rows) -> None:
    """
    前のモデルが重複として落とす行があれば, どちらにも入れなかった行の数を
    評価と問いに残すことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        return {**await answers.set_aside(bundle, body), "excluded": 2}

    answers.split = split
    theme = answers.answer()["theme"]
    assert theme["evaluations"][0]["set_aside"]["excluded_rows"] == 2
    assert theme["questions"][1]["passed"] == {**COUNTS, "excluded_rows": 2}


def test_leftovers(answers: Rows) -> None:
    """
    途中で止まって残ったフォルダは片付け, 前の答えに残した評価の表と, 書いて
    いる途中かもしれない新しいフォルダは残すことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    # 取り分けた行で答えを確定し直してから, 評価を別のデータに替える
    theme = answers.answer()["theme"]
    (used,) = answers.places()
    changed = answers.edit_evaluation(
        theme, data=answers.problems[PROBLEM]["data"]
    )
    assert changed["evaluations"][0]["set_aside"] is None
    assert changed["questions"][0]["marks"] != []

    names = {"aaaaaaaaaaaa": 0, ".bbbbbbbbbbbb.writing": 0, ".old.writing": 2}
    for name, days in names.items():
        left = used.with_name(name)
        left.mkdir()
        stamp = time.time() - days * 24 * 60 * 60
        os.utime(left, (stamp, stamp))
    other = {**NEXT, "text": "別の問い"}
    done = answers.answer(conclusion=None, next_question=other)
    assert done["theme"]["questions"][2]["passed"] == COUNTS
    left_names = {path.name for path in answers.places()}
    taken = Path(done["theme"]["evaluations"][0]["data"]["source"]).parent
    assert left_names == {used.name, ".bbbbbbbbbbbb.writing", taken.name}


def test_marks_stay(answers: Rows) -> None:
    """
    取り分けても, 前から付いていた見直しの印は消えず, 新しい印も付かないこと
    と, 印の元になった項目を戻せば消えることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    # 同じ評価で, 答えを確定した問いを 3 つにする. 2 つ目は測る項目を替える前,
    # 3 つ目は「このままでよい」を選んだもの
    theme = answers.answer(next_question=None)["theme"]
    path = f"/themes/{theme['id']}/questions"
    evaluation = theme["evaluations"][0]["id"]
    for text in ("別の問い", "認めた問い"):
        asked = {"text": text, "kind": "describe", "evaluation": evaluation}
        theme = answers.call("POST", path, asked, 201)
        question = theme["questions"][-1]["id"]
        theme = answers.call(
            "POST",
            f"{path}/{question}/conclusions",
            {"answer": "分かった", "revision": theme["revision"]},
            201,
        )
    metric = {"name": "f1", "better": "higher"}
    theme = answers.edit_evaluation(theme, metric=metric)
    kept = f"{path}/{theme['questions'][2]['id']}/kept"
    theme = answers.call("POST", kept, {"revision": theme["revision"]})
    before = [item["marks"] for item in theme["questions"]]
    mark = {"target": "evaluation", "id": evaluation}
    assert before == [[mark], [mark], []]

    # 1 つ目の問いは, 新しい項目で確定し直してから進む
    done = answers.answer()
    after = done["theme"]["questions"]
    assert done["theme"]["evaluations"][0]["set_aside"] is not None
    assert [item["marks"] for item in after] == [[], [mark], [], []]
    (used,) = done["theme"]["evaluations"]
    old, new = (item["basis"] for item in after[0]["conclusions"])
    assert new["evaluation"] == used
    past = theme["questions"][1]["conclusions"][0]["basis"]
    taken = {key: used[key] for key in ("data", "set_aside")}
    for basis in (old, after[1]["conclusions"][0]["basis"]):
        assert basis["evaluation"] == {**past["evaluation"], **taken}

    # 測る項目を元に戻すと, 替える前に答えた問いの印が消える
    metric = past["evaluation"]["metric"]
    back = answers.edit_evaluation(done["theme"], metric=metric)["questions"]
    assert [item["marks"] for item in back] == [[mark], [], [], []]


def test_other_basis(answers: Rows, tmp_path: Path) -> None:
    """
    取り分けても, ほかのデータや, ほかの評価で確定した答えの中身は替えない
    ことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    theme = answers.answer(next_question=None)["theme"]
    path = f"/themes/{theme['id']}"
    (used,) = theme["evaluations"]
    moved = {"source": str(tmp_path / "old.csv")}
    copied = {key: used[key] for key in ("name", "metric", "method", "data")}

    # 2 つ目の問いはデータを替えた評価で, 3 つ目の問いは同じデータを使う別の
    # 評価で確定する
    theme = answers.edit_evaluation(theme, data=moved)
    theme = answers.call("POST", f"{path}/evaluations", copied, 201)
    other = theme["evaluations"][1]["id"]
    for text, evaluation in (("替えた後", used["id"]), ("別の評価", other)):
        asked = {"text": text, "kind": "describe", "evaluation": evaluation}
        theme = answers.call("POST", f"{path}/questions", asked, 201)
        question = theme["questions"][-1]["id"]
        theme = answers.call(
            "POST",
            f"{path}/questions/{question}/conclusions",
            {"answer": "分かった", "revision": theme["revision"]},
            201,
        )
    answers.edit_evaluation(theme, data=used["data"])

    after = answers.answer()["theme"]
    bases = [
        question["conclusions"][0]["basis"]["evaluation"]
        for question in after["questions"][:3]
    ]
    assert after["evaluations"][0]["set_aside"] is not None
    assert bases[0]["data"] == after["evaluations"][0]["data"]
    assert [item["set_aside"] for item in bases[1:]] == [None, None]
    assert bases[1]["data"]["source"] == moved["source"]
    assert bases[2]["data"] == used["data"]


def test_changed_meanwhile(answers: Rows) -> None:
    """
    取り分けている間に評価が直されたら, 直した評価を取り分けた行で上書き
    しないことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    store = ThemeStore(answers.directory)

    def between() -> None:
        (found,) = store.list_all()
        assert found.theme is not None
        found.theme.evaluations[0].metric.name = "f1"
        store.write(found.theme)

    answers.between = between
    done = answers.answer()
    assert done["failure"] is None
    theme = done["theme"]
    assert theme["questions"][1]["passed"] == reason_of(CHANGED)
    (evaluation,) = theme["evaluations"]
    assert evaluation["metric"]["name"] == "f1"
    assert evaluation["data"]["source"] == answers.source
    assert evaluation["set_aside"] is None and answers.places() == []
    assert answers.data_of(done["next"]["problem"]) == ROWS[1:]


def test_make_fails(answers: Rows) -> None:
    """
    取り分けた後に問題を作れなくても, 取り分けた行を残し, 作り直すときに
    使うことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    answers.fail = {"make"}
    done = answers.answer()
    assert done["failure"] == NOT_MADE and done["next"]["problem"] is None
    theme = done["theme"]
    assert theme["evaluations"][0]["set_aside"] is not None
    assert theme["questions"][1]["passed"] is None
    assert theme["questions"][0]["marks"] == []

    answers.fail = set()
    made = answers.make(theme, theme["questions"][1]["id"], 201)
    second = made["questions"][1]
    assert second["passed"] == COUNTS
    assert len(answers.data_of(second["problem"]["id"])) == 9
    assert len(answers.asked) == len(answers.places()) == 1


def test_unread_rest(answers: Rows, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    問題の設定の段階が残りの行を読めなければ, 丸ごと渡して問題を作ることを
    確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    monkeypatch: pytest.MonkeyPatch
        残りの行だけを断らせるため

    Returns
    ----------
    None
    """
    copied, status = answers.copied, 500

    def refuse(
        problem: str, made: str, passed: Optional[dict[str, Any]]
    ) -> Optional[dict[str, Any]]:
        if passed is not None:
            raise HTTPException(status, "読めないデータ")
        return copied(problem, made, passed)

    # 読めないと断られたのでなければ, 丸ごと渡して済ませず, 作り直してもらう
    monkeypatch.setattr(answers, "copied", refuse)
    theme = answers.answer()["theme"]
    assert theme["questions"][1]["problem"] is None
    assert len(answers.problems) == 1

    status = 400
    done = answers.answer(conclusion=None)
    assert done["failure"] is None
    assert answers.data_of(done["next"]["problem"]) == ROWS[1:]
    second = done["theme"]["questions"][1]
    assert second["passed"] == reason_of(UNPASSED)
    assert len(answers.problems) == 2


def test_unsaved_rows(answers: Rows, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    取り分けた記録を残せなければ, 表も残さず, 理由を伝えることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    monkeypatch: pytest.MonkeyPatch
        書き込みを失敗させるため

    Returns
    ----------
    None
    """

    def refuse(path: Path, content: bytes) -> None:
        raise OSError("書けない")

    def between() -> None:
        monkeypatch.setattr(theme_store, "write_atomic", refuse)

    answers.between = between
    done = answers.answer()
    assert done["failure"] == theme_store.UNSAVED
    assert done["next"]["problem"] is None
    assert len(answers.problems) == 1 and answers.places() == []


def test_double_click(answers: Rows) -> None:
    """
    2 つの窓から同時に問題を作っても, 取り分けは 1 回で, 問題は 1 つだけに
    なることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    answers.fail = {"make"}
    split, answers.split = answers.split, None
    theme = answers.answer()["theme"]
    answers.fail, answers.split, answers.seconds = set(), split, 0.2
    question = theme["questions"][1]["id"]
    path = f"/themes/{theme['id']}/questions/{question}/problem"
    body = {"revision": theme["revision"]}
    with ThreadPoolExecutor(3) as pool:
        replies = list(
            pool.map(lambda _: answers.client.post(path, json=body), range(3))
        )
    assert sorted(item.status_code for item in replies) == [201, 409, 409]
    assert len(answers.asked) == len(answers.places()) == 1
    assert len(answers.problems) == 2


def test_other_theme(answers: Rows) -> None:
    """
    行を取り分けている間も, ほかのテーマの次の問いの問題は待たずに作れること
    を確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    other = "b" * 12
    answers.problems[other] = {"name": "来店の予測", "theme": None}
    written = answers.body(
        other,
        question={"text": "誰が来店するか", "kind": "describe"},
        conclusion={"answer": "近くに住む会員"},
        next_question={"text": "年代で違うか", "kind": "describe"},
    )
    answers.seconds = 1.0
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(answers.answer)
        while not answers.asked:
            time.sleep(0.01)
        done = answers.call("POST", f"/problems/{other}/answer", written, 201)
        assert not first.done()
        assert done["failure"] is None and done["next"]["problem"]
        assert first.result()["failure"] is None


def test_edit_evaluation(answers: Rows) -> None:
    """
    評価の名前や項目を直しても取り分けた記録は残り, データを替えると外れる
    ことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    theme = answers.answer()["theme"]
    record = theme["evaluations"][0]["set_aside"]
    metric = {"name": "f1", "better": "higher"}
    theme = answers.edit_evaluation(theme, name="別の名前", metric=metric)
    assert theme["evaluations"][0]["set_aside"] == record
    data = theme["evaluations"][0]["data"]
    theme = answers.edit_evaluation(theme, data={**data, "options": None})
    assert theme["evaluations"][0]["set_aside"] is None

    # 記録は人が書くものではないので, 送られても受け取らない
    (used,) = theme["evaluations"]
    path = f"/themes/{theme['id']}/evaluations/{used.pop('id')}"
    body = {**used, "set_aside": record, "revision": theme["revision"]}
    answers.call("PUT", path, body, 422)


@pytest.mark.parametrize("place", ["original", "typed", "reread", "moved"])
def test_take_again(answers: Rows, tmp_path: Path, place: str) -> None:
    """
    評価のデータの場所を替えると, 次に問題を作るときに取り分け直すことと,
    前と同じ行になったら見直しの印が消えることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    tmp_path: Path
        一時ディレクトリ
    place: str
        替える場所 (取り分ける前のデータ, 読み方を書かずに同じ場所, 前の
        問題の読み方を替えてから同じ場所, 中身を替えた前の問題のデータを
        別の場所に置いたもの)

    Returns
    ----------
    None
    """
    first = answers.answer()
    used = first["theme"]["evaluations"][0]
    assert used["data"]["options"] == READING
    rows, data = ROWS, used["set_aside"]["original"]
    if place != "original":
        data = {"source": answers.source, "loader": None, "options": None}
    options = OPTIONS
    if place == "reread":
        options = {**OPTIONS, "encoding": "cp932"}
        answers.problems[PROBLEM]["data"]["options"] = options
    if place == "moved":
        # 前の問題のデータは取り分けた後に替わっていて, そのままでは使えない
        rows = [*ROWS, ["12", "0"], ["13", "1"]]
        write_rows(Path(answers.source), rows)
        data["source"] = str(tmp_path / "copied.csv")
        write_rows(Path(data["source"]), rows)
    theme = answers.edit_evaluation(first["theme"], data=data)
    assert theme["evaluations"][0]["set_aside"] is None
    assert theme["questions"][0]["marks"] != []

    asked = {**NEXT, "text": "別の列を足すと良くなるか"}
    done = answers.answer(conclusion=None, next_question=asked)
    passed = done["theme"]["questions"][-1]["passed"]
    assert passed["reason"] is None
    made = done["theme"]["evaluations"][0]["set_aside"]
    assert made["original"] == {
        **data,
        "loader": "csv",
        "options": options,
    }
    held = read_rows(done["theme"]["evaluations"][0]["data"]["source"])
    rest = answers.data_of(done["next"]["problem"])
    assert sorted([*held, *rest]) == sorted(rows[1:])
    assert len(answers.asked) == 2
    mark = {"target": "evaluation", "id": used["id"]}
    marks = done["theme"]["questions"][0]["marks"]
    assert marks == ([mark] if place == "moved" else [])


@pytest.mark.parametrize("turn", [0, 1])
@pytest.mark.parametrize("confirmed", [False, True])
def test_other_rows(answers: Rows, turn: int, confirmed: bool) -> None:
    """
    前のモデルを作り直してから取り分け直したとき, 前と同じ行になれば見直しの
    印が消え, 別の行になれば, 前の行で測った答えの印と中身が残ることを確かめ
    る関数

    Parameters
    ----------
    answers: Rows
        利用者
    turn: int
        作り直したモデルが, 4 行のうち何番目を学習に使わなかったか (前のモデ
        ルは 0)
    confirmed: bool
        作り直したモデルの結果で, 1 つ目の答えを確定し直してから取り分け直す
        か

    Returns
    ----------
    None
    """
    first = answers.answer()
    second = first["next"]["problem"]
    theme = answers.go_on(second)["theme"]
    olds = [
        item["conclusions"][0]["basis"]["evaluation"]
        for item in theme["questions"][:2]
    ]
    used = theme["evaluations"][0]
    assert olds == [used, used]

    # 作り直したモデルの推論パッケージに替えて, 評価のデータを取り分ける前に
    # 戻す
    answers.bundles[RESULT] = "b-2"
    answers.turns["b-2"] = turn
    data = {"source": answers.source, "loader": None, "options": None}
    theme = answers.edit_evaluation(theme, data=data)
    mark = {"target": "evaluation", "id": used["id"]}
    assert [q["marks"] for q in theme["questions"][:2]] == [[mark], [mark]]
    asked = {**NEXT, "text": "別の列を足すと良くなるか"}
    extra: dict[str, Any] = {} if confirmed else {"conclusion": None}
    done = answers.answer(next_question=asked, **extra)
    assert [bundle for bundle, _ in answers.asked] == ["b-1", "b-2"]

    after = done["theme"]["questions"]
    (now,) = done["theme"]["evaluations"]
    held = read_rows(now["data"]["source"])
    assert held == [[str(i), str(i % 2)] for i in range(turn, 12, 4)]
    bases = [
        item["conclusions"][0]["basis"]["evaluation"] for item in after[:2]
    ]
    marks = [item["marks"] for item in after[:2]]
    if turn == 0:
        assert marks == [[], []] and bases == [now, now]
    else:
        assert marks == [[] if confirmed else [mark], [mark]]
        assert bases == olds
    if confirmed:
        latest = after[0]["conclusions"][-1]
        assert latest["version"] == 2
        assert latest["basis"]["evaluation"] == now

    # 2 つ目の問題のデータに今の評価の行が入っていることは, 記録で分かる
    digests = [item["passed"]["evaluation_digest"] for item in after[1:]]
    current = now["set_aside"]["evaluation_digest"]
    assert [item == current for item in digests] == [turn == 0] * 2 + [True]
    mixed = [row for row in answers.data_of(second) if row in held]
    assert mixed == ([] if turn == 0 else held)


def test_add_again(answers: Rows) -> None:
    """
    評価に使う行が替わった後に, 前の問いから次の問いを足し直すと, 今の行を
    除いたデータが渡り, 前の問いの問題とモデルは残ることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    first = answers.answer()
    old = first["next"]["problem"]
    answers.bundles[RESULT] = "b-2"
    answers.turns["b-2"] = 1
    data = {"source": answers.source, "loader": None, "options": None}
    answers.edit_evaluation(first["theme"], data=data)
    for text in ("別の列を足すと良くなるか", "渡し直すと良くなるか"):
        asked = {**NEXT, "text": text}
        done = answers.answer(conclusion=None, next_question=asked)
    (now,) = done["theme"]["evaluations"]
    second, _, added = done["theme"]["questions"][1:]
    held = read_rows(now["data"]["source"])
    assert now["set_aside"]["problem"] == PROBLEM
    assert (
        added["premises"][0]["question"] == second["premises"][0]["question"]
    )
    current = now["set_aside"]["evaluation_digest"]
    assert added["passed"]["evaluation_digest"] == current
    rest = answers.data_of(done["next"]["problem"])
    assert sorted([*held, *rest]) == sorted(ROWS[1:])
    assert second["problem"]["id"] == old and old in answers.problems
    assert len(answers.asked) == 2

    # 今と同じ文なら, 今ある問いの問題を開く
    done = answers.answer(conclusion=None, next_question=NEXT)
    assert done["next"]["problem"] == old
    assert len(done["theme"]["questions"]) == 4


def test_added_column(answers: Rows, tmp_path: Path) -> None:
    """
    2 つ目の問題で列を足し, そのデータから取り分け直すと, 取り分けた問題とし
    て 2 つ目の問題が残り, 1 つ目の問いから足し直しても, 評価に使う行を除け
    ないことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    second = answers.answer()["next"]["problem"]
    rows = answers.data_of(second)
    added = {"source": str(tmp_path / "added.csv"), "loader": "csv"}
    write_rows(
        Path(added["source"]),
        [[*ROWS[0], "age"], *([*row, "30"] for row in rows)],
    )
    answers.problems[second]["data"] = {**added, "options": None}
    theme = answers.go_on(second)["theme"]
    assert theme["questions"][2]["passed"] == reason_of(REPLACED)

    # 理由の勧めのとおりに, 場所を替えて, 2 つ目の問いから足し直す
    data = {"source": added["source"], "loader": None, "options": None}
    theme = answers.edit_evaluation(theme, data=data)
    asked = {**NEXT, "text": "年代を足し直すと良くなるか"}
    answers.solved = second
    done = answers.answer(second, conclusion=None, next_question=asked)
    (now,) = done["theme"]["evaluations"]
    questions = done["theme"]["questions"]
    current = now["set_aside"]["evaluation_digest"]
    assert now["set_aside"]["problem"] == second
    assert questions[3]["passed"]["evaluation_digest"] == current
    assert questions[1]["passed"]["evaluation_digest"] != current

    # 1 つ目の問いから足し直すと, 残りの行の表は渡せない. 評価に使う行を中身で見分けて
    # 除くと少なすぎるので, 1 つ目の問題のデータを丸ごと渡す
    answers.solved = PROBLEM
    asked = {**NEXT, "text": "問い合わせを足し直すと良くなるか"}
    done = answers.answer(conclusion=None, next_question=asked)
    passed = done["theme"]["questions"][4]["passed"]
    assert passed == reason_of(REPLACED, 9)


@pytest.mark.parametrize("changed", ["evaluation", "rest", "reading"])
def test_partly_same_rows(answers: Rows, changed: str) -> None:
    """
    取り分け直した行の片側だけか, 評価に使う行の読み方だけが前と違うときも,
    見直しの印が残ることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者
    changed: str
        前と違うもの (評価に使う行, 残りの行, 評価に使う行の読み方)

    Returns
    ----------
    None
    """
    theme = answers.answer()["theme"]
    old = theme["evaluations"][0]

    async def split(bundle: str, body: dict[str, Any]) -> Any:
        found = await answers.set_aside(bundle, body)
        if changed == "reading":
            found["evaluation"]["options"] = {**READING, "sep": ";"}
        else:
            side = found[changed]
            rows = [ROWS[0], *read_rows(side["path"]), ["12", "0"]]
            write_rows(Path(side["path"]), rows)
            side["rows"] += 1
        return found

    answers.split = split
    theme = answers.edit_evaluation(theme, data=old["set_aside"]["original"])
    asked = {**NEXT, "text": "別の列を足すと良くなるか"}
    after = answers.answer(conclusion=None, next_question=asked)["theme"]
    assert after["evaluations"][0]["set_aside"] is not None
    first = after["questions"][0]
    assert first["marks"] == [{"target": "evaluation", "id": old["id"]}]
    assert first["conclusions"][0]["basis"]["evaluation"] == old


def test_edit_question(answers: Rows) -> None:
    """
    問いの文を直しても渡したデータの記録は残り, 別の問題を付けると外れること
    を確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    theme = answers.answer()["theme"]
    second = theme["questions"][1]
    path = f"/themes/{theme['id']}/questions/{second['id']}"
    names = ("text", "kind", "evaluation", "premises")
    body = {name: second[name] for name in names} | {
        "text": "直した問い",
        "problem": second["problem"]["id"],
    }
    theme = answers.call("PUT", path, {**body, "revision": theme["revision"]})
    assert theme["questions"][1]["passed"] == COUNTS
    answers.problems["f" * 12] = {"name": "別の問題", "theme": None}
    body["problem"] = "f" * 12
    theme = answers.call("PUT", path, {**body, "revision": theme["revision"]})
    assert theme["questions"][1]["passed"] is None


def test_old_theme(answers: Rows) -> None:
    """
    前の形の記録をそのまま読み, 見直しの印を付けずに次の問いへ進めることと,
    書くと今の形になることを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    record = yaml.safe_load(OLD_THEME)
    path = answers.directory / record["id"] / THEME_FILE
    path.parent.mkdir(parents=True)
    text = OLD_THEME.replace("/data/churn.csv", answers.source)
    path.write_text(text, encoding="utf-8")
    answers.problems[PROBLEM]["data"]["options"] = None

    # 読むだけでは書き直さない
    (theme,) = answers.themes()
    assert theme["broken"] is False and theme["questions"][0]["marks"] == []
    assert answers.draft()["theme"]["id"] == record["id"]
    assert path.read_text(encoding="utf-8") == text

    made = answers.make(theme, theme["questions"][1]["id"], 201)
    # 読み方の設定が無ければ省き, 推論パッケージの設定で読んでもらう
    assert "options" not in answers.asked[0][1]
    assert made["questions"][0]["marks"] == []
    assert made["questions"][1]["passed"] == COUNTS
    written = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert written["format_version"] == FORMAT_VERSION
    first = written["questions"][0]["conclusions"][0]
    before = record["questions"][0]["conclusions"][0]
    evidence = [{**item, "numbers": None} for item in before["evidence"]]
    assert {**first, "basis": None} == {
        **before,
        "evidence": evidence,
        "carried": None,
        "basis": None,
        "borrowed": None,
        "candidates": None,
    }


def test_second_theme(answers: Rows) -> None:
    """
    評価に使う行を取り分けた, 1 つ前の形 (バージョン 2) の記録も読め, 見直しの
    印が付かないことを確かめる関数

    Parameters
    ----------
    answers: Rows
        利用者

    Returns
    ----------
    None
    """
    theme = answers.answer()["theme"]
    path = answers.directory / theme["id"] / THEME_FILE
    text = path.read_text(encoding="utf-8")
    now = f"format_version: {FORMAT_VERSION}"
    assert text.startswith(now)
    path.write_text(
        text.replace(now, "format_version: 2", 1), encoding="utf-8"
    )
    (found,) = answers.themes()
    assert found["broken"] is False
    assert [item["marks"] for item in found["questions"]] == [[], []]
    assert found["questions"][1]["passed"] == COUNTS
    assert found["evaluations"] == theme["evaluations"]


def test_missing_reading(answers: Rows, tmp_path: Path) -> None:
    """
    読めないファイルとフォルダの中身を, 同じデータとみなさないことを確かめる
    関数

    Parameters
    ----------
    answers: Rows
        利用者
    tmp_path: Path
        一時ディレクトリ

    Returns
    ----------
    None
    """
    assert file_digest(str(tmp_path)) is None
    assert file_digest(str(tmp_path / "none.csv")) is None
    assert file_digest("\0") is None
    copy = tmp_path / "copy.csv"
    copy.write_bytes(Path(answers.source).read_bytes())
    assert file_digest(str(copy)) == file_digest(answers.source) is not None


def test_only_theme_calls() -> None:
    """
    取り分けを呼べるのが, テーマのためだけの表に限られ, 段階を読むだけの表では
    呼べないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    path = "/bundles/b-1/set-aside"
    allowed = [
        any(
            stage in (None, "infer") and verb == "POST" and pattern.match(path)
            for stage, verb, pattern in calls
        )
        for calls in (THEME_CALLS, ALLOWED_CALLS)
    ]
    assert allowed == [True, False]
