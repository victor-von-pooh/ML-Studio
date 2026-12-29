"""評価から外れた行が, まだどこにも入っていないかを数え直すことのテスト"""

import shutil
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Optional

import pytest
from test_answers import PROBLEM
from test_measures import sent_evidence
from test_theme_added import (
    COUNT,
    LATER,
    added_to,
    attached_of,
    digest_of,
    dropped_record,
    grow,
    grow_waiting,
    later_value,
    left_note,
    looked,
    measured_rows,
    split_evaluation,
    starting,
)
from test_theme_added_again import (
    SECOND,
    anew,
    grow_again,
    missing_of,
    settle_first,
)
from test_theme_first import Starting
from test_theme_folders import write_images
from test_theme_rows import read_rows, read_table, write_rows

import ml_studio.theme_dropped
import ml_studio.theme_first
from ml_studio.theme_added import LEFT_LIMIT
from ml_studio.theme_dropped import count_missing
from ml_studio.theme_first import RENEWED_ROWS
from ml_studio.theme_looks import LOOKED
from ml_studio.theme_records import (
    Dropped,
    EvaluationData,
    FirstRows,
    SetAside,
    looks_of,
)
from ml_studio.theme_store import ROWS_DIR_NAME, ThemeStore

__all__ = ["starting"]

# 初めに足す行の番号
FIRST = range(LATER, LATER + COUNT)


class Shelf:
    """評価の行と, 後から足した行を, 表かフォルダに書く人"""

    def __init__(self, place: Path, folder: bool):
        self.place, self.folder = place, folder

    def write(self, name: str, *parts: Sequence[int]) -> EvaluationData:
        """
        番号の行を, 順に並べたデータを書く関数

        Parameters
        ----------
        name: str
            ファイルかフォルダの名前
        *parts: Sequence[int]
            行の番号

        Returns
        ----------
        data: EvaluationData
            書いたデータ
        """
        numbers = [number for part in parts for number in part]
        path = self.place / (name if self.folder else f"{name}.csv")
        if self.folder:
            shutil.rmtree(path, ignore_errors=True)
            for number in numbers:
                write_images(path, range(number, number + 1))
        else:
            names = ["member_id", "churned", "fee"]
            rows = [
                [later_value(column, number) for column in names]
                for number in numbers
            ]
            write_rows(path, [names, *rows])

        return EvaluationData(source=str(path))

    def drop(
        self, name: str, base: Sequence[int], later: Sequence[int]
    ) -> Dropped:
        """
        評価の行に後から足した行が, 外れた記録を作る関数

        Parameters
        ----------
        name: str
            足した後のデータの名前
        base: Sequence[int]
            足す前の行の番号
        later: Sequence[int]
            足した行の番号

        Returns
        ----------
        dropped: Dropped
            まだ数え直していない記録
        """
        data = self.write(name, base, later)
        counts = {"added_rows": len(later), "given_rows": len(later) + 2}
        added = added_to(
            split_evaluation(),
            "2",
            evaluation_data=self.write(f"{name}-base", base),
            source_digest=f"{len(name):064x}",
            data=data,
            digest=digest_of(data),
            **counts,
        )

        return dropped_record(added, len(later))

    def made(self, *parts: Sequence[int]) -> SetAside:
        """
        評価の行を取り分けた記録を作る関数

        Parameters
        ----------
        *parts: Sequence[int]
            取り分ける前の, 問題のデータの行の番号

        Returns
        ----------
        made: SetAside
            取り分けた記録. 残りの行は 90 番台だけ
        """
        original = self.write("problem", *parts)
        changes = {
            "original": original,
            "original_digest": digest_of(original),
            "rest": self.write("rest", range(90, 100)),
        }
        made = split_evaluation().set_aside
        assert made is not None

        return made.model_copy(update=changes)


@pytest.fixture(params=[False, True], ids=["table", "folder"])
def shelf(tmp_path: Path, request: pytest.FixtureRequest) -> Shelf:
    """
    表と画像のフォルダに, 評価の行を書く人を作る関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    request: pytest.FixtureRequest
        フォルダに書くか

    Returns
    ----------
    shelf: Shelf
        書く人
    """
    shelf = Shelf(tmp_path, request.param)

    return shelf


def test_count_missing(shelf: Shelf, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    外れた行のうち, 今の評価にも問題のデータにも無い行を数え, 2 回足した同じ行は 1 度だ
    け数えることを確かめる関数

    Parameters
    ----------
    shelf: Shelf
        データを書く人
    monkeypatch: pytest.MonkeyPatch
        関数を差し替える道具

    Returns
    ----------
    None
    """
    base, kept = range(5), range(5, 10)
    left = [shelf.drop("one", base, range(100, 110))]

    def count(
        dropped: Sequence[Dropped],
        now: Sequence[int] = (),
        problem: Sequence[int] = (),
    ) -> list[Optional[int]]:
        data = shelf.write("now", kept, now)
        counted = count_missing(dropped, data, shelf.made(base, kept, problem))
        # 替えるのは行の数だけ
        assert [item.added for item in counted] == [
            item.added for item in dropped
        ]
        return [item.missing for item in counted]

    assert count(left) == [10]
    # 継ぎ足したデータを足し直した
    assert count(left, range(100, 130)) == [0]
    assert count(left, range(100, 104)) == [6]
    # 問題のデータに入れて学習し直した
    assert count(left, (), range(100, 110)) == [0]
    assert count(left, range(100, 104), range(104, 107)) == [3]
    # 足す前の評価の行は, 今はどこにも無くても数えない
    assert count([shelf.drop("lost", range(40, 45), range(100, 110))]) == [10]
    # 前に入っていた行も, 評価の行が替わってまた外れれば数える
    gone = [left[0].model_copy(update={"missing": 0})]
    assert count(gone) == [10]
    # 同じ行を 2 回足していれば, 新しいほうの記録で数える
    twice = [*left, shelf.drop("second", base, range(105, 115))]
    assert count(twice) == [5, 10]
    assert count(twice, range(100, 107)) == [0, 8]
    # 人がデータを丸ごと替えたものは, 数え直さない
    kept_none = left[0].model_copy(update={"missing": None})
    assert count([kept_none, twice[1]]) == [None, 10]

    def refuse(data: EvaluationData) -> bool:
        raise AssertionError("数え直すものが無いのに表を読んだ")

    monkeypatch.setattr(ml_studio.theme_dropped, "is_folder", refuse)
    assert count([kept_none]) == [None]
    assert count([]) == []


def test_count_without_data(shelf: Shelf) -> None:
    """
    足した後のデータが消えたか替わっていて数えられなければ, 前の数のままにし, 同じ中身の
    データを足し直してあるときだけ 0 にすることを確かめる関数

    Parameters
    ----------
    shelf: Shelf
        データを書く人

    Returns
    ----------
    None
    """
    base = range(5)
    left = [shelf.drop("one", base, range(100, 110))]
    left.append(shelf.drop("second", base, range(110, 120)))
    data, made = shelf.write("now", base, range(100, 115)), shelf.made(base)
    digest = left[0].added.source_digest

    def count(*sources: str) -> list[Optional[int]]:
        counted = count_missing(left, data, made, sources)
        return [item.missing for item in counted]

    assert count() == count(digest) == [0, 5]
    # 足した後のデータが替わった
    shelf.write("one", base)
    assert (count(), count(digest)) == ([10, 5], [0, 5])
    path = Path(left[1].added.data.source)
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    assert (count(), count(digest)) == ([10, 10], [0, 10])
    # 今の評価の行を読めない
    shutil.move(data.source, f"{data.source}.old")
    assert count(digest) == [10, 10]


def test_count_changed_problem(shelf: Shelf) -> None:
    """
    取り分けた後に問題のデータのファイルが替わっていれば, 取り分けたときの残りの行と見
    比べることを確かめる関数

    Parameters
    ----------
    shelf: Shelf
        データを書く人

    Returns
    ----------
    None
    """
    left = [shelf.drop("one", range(5), range(95, 105))]
    data, made = shelf.write("now", range(5)), shelf.made(range(5))
    assert count_missing(left, data, made)[0].missing == 10
    shelf.write("problem", range(5), range(100, 103))
    # 95 から 99 は残りの行にある
    assert count_missing(left, data, made)[0].missing == 5


@pytest.mark.parametrize("now", [False, True])
def test_count_other_kind(tmp_path: Path, now: bool) -> None:
    """
    前に足したデータと今の評価で, 表かフォルダかが違えば, 前の数のままにすることを確か
    める関数

    Parameters
    ----------
    tmp_path: Path
        一時ディレクトリ
    now: bool
        今の評価がフォルダか

    Returns
    ----------
    None
    """
    before, after = Shelf(tmp_path, not now), Shelf(tmp_path, now)
    left = [before.drop("one", range(5), range(100, 110))]
    data, made = after.write("now", range(5)), after.made(range(5))
    assert count_missing(left, data, made) == left


def add_first(user: Starting, numbers: range) -> None:
    """
    まだテーマに無い評価の行に, 行を足す関数

    Parameters
    ----------
    user: Starting
        利用者
    numbers: range
        足す行の番号

    Returns
    ----------
    None
    """
    grow_waiting(user, ThemeStore(user.directory).read_first(PROBLEM), numbers)


def paths_of(
    user: Starting, settled: bool
) -> tuple[Callable[[], Any], Callable[[range], Any], str]:
    """
    答えを確定する前か後の, 測り方と, 足し方と, 取り直したときの知らせを返す関数

    Parameters
    ----------
    user: Starting
        利用者
    settled: bool
        1 つ目の答えを確定した後か. True なら確定する

    Returns
    ----------
    found: tuple[Callable[[], Any], Callable[[range], Any], str]
        測る関数, 取り直した行に足す関数, 取り直したことの文
    """
    if not settled:
        user.first(0.5)
        return (
            lambda: user.first(0.5),
            lambda numbers: add_first(user, numbers),
            "",
        )
    theme = settle_first(user)

    return (
        lambda: anew(user),
        lambda numbers: grow_again(user, theme, numbers),
        RENEWED_ROWS,
    )


def test_missing_counted_once(starting: Starting) -> None:
    """
    数え直すのは評価の行が替わるときだけで, 画面を開くだけでは表を読まないことを確かめ
    る関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    theme = settle_first(starting)
    grow(starting, PROBLEM, SECOND)
    starting.retrain(1)
    anew(starting)
    # 足した 40 行のうちの 10 行は, テーマの評価に前に足したものと同じ
    mixed = range(SECOND.start, SECOND.start + COUNT)
    grow_again(starting, theme, mixed)
    # 元の取り分け方に戻る
    starting.retrain(0)
    left = COUNT - len(SECOND)
    assert anew(starting)["report"]["detail"] == left_note(left)
    held = ThemeStore(starting.directory).again_held(theme, PROBLEM)
    assert held is not None and held.back is not None
    assert [item.missing for item in held.back] == [left]

    def refuse(*_: Any) -> list[Dropped]:
        raise AssertionError("画面を開いただけで数え直した")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ml_studio.theme_first, "count_missing", refuse)
        for _ in range(2):
            seen = anew(starting)
            assert seen["report"]["detail"] == left_note(left)
            starting.draft(PROBLEM)
    # 確定する前は, テーマの評価を書き換えない
    assert starting.themes()[0]["evaluations"][-1]["dropped"] == []
    # 取り直した行の取り分け方にもう一度戻ると, その行のものに戻る
    starting.retrain(1)
    seen = anew(starting)
    detail, limits = seen["report"]["detail"], seen["fixed"]
    assert (detail, limits) == (RENEWED_ROWS, [looked(2)])
    assert measured_rows(starting)[0] == 100 + COUNT
    held = ThemeStore(starting.directory).again_held(theme, PROBLEM)
    assert held is not None and held.back is None
    # 答えを確定すると, 数えたまま評価に残る
    starting.retrain(0)
    seen = anew(starting)
    starting.settle("good", seen, goes=False, line=0.5)
    evaluation = starting.themes()[0]["evaluations"][-1]
    assert (len(evaluation["added"]), missing_of(evaluation)) == (1, [left])


@pytest.mark.parametrize("settled", [False, True])
def test_regrown_with_more(starting: Starting, settled: bool) -> None:
    """
    外れた行に新しい行を継ぎ足したデータを足し直すと, 知らせも限界も消えて測り直した回数だけが残り, 一部だけを足
    し直せば残りの数を伝えることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    settled: bool
        1 つ目の答えを確定した後か

    Returns
    ----------
    None
    """
    look, add, lead = paths_of(starting, settled)
    if settled:
        grow(starting, PROBLEM, FIRST)
    else:
        add(FIRST)
    starting.retrain(1)
    assert look()["report"]["detail"] == lead + left_note(COUNT)
    add(FIRST[:15])
    seen = look()
    assert seen["report"]["detail"] == lead + left_note(COUNT - 15)
    assert seen["fixed"] == [looked(2), left_note(COUNT - 15, LEFT_LIMIT)]
    # 40 行に 20 行を継ぎ足した, 1 つのファイル
    add(range(LATER, LATER + COUNT + 20))
    seen = look()
    detail, limits = seen["report"]["detail"], seen["fixed"]
    assert (detail, limits) == (lead or None, [looked(3)])
    starting.settle("good", seen, goes=False, line=0.5)
    (theme,) = starting.themes()
    (evaluation,) = theme["evaluations"][-1:]
    assert missing_of(evaluation) == [0]
    limits = theme["questions"][0]["conclusions"][-1]["limits"]
    assert not [text for text in limits if "後から評価に足した" in text]
    # 確定した後に開き直しても出ない
    seen = anew(starting)
    assert (seen["report"]["detail"], seen["fixed"]) == (None, [looked(3)])
    # 足し直した回数も, 外れた回数も数える
    used = attached_of(starting, PROBLEM)[0].evaluations[-1]
    assert looks_of(used) == 3


@pytest.mark.parametrize("settled", [False, True])
def test_left_in_problem(starting: Starting, settled: bool) -> None:
    """
    評価に足した行を問題のデータにも入れて学習し直すと, 評価に足し直せない行のことを,
    入っていないと知らせないことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者
    settled: bool
        1 つ目の答えを確定した後か

    Returns
    ----------
    None
    """
    look, add, lead = paths_of(starting, settled)
    if settled:
        grow(starting, PROBLEM, FIRST)
    else:
        add(FIRST)
    # 初めの 30 行だけを, 問題のデータに入れる
    source = Path(starting.problems[PROBLEM]["data"]["source"])
    if settled:
        records = attached_of(starting, PROBLEM)[0].evaluations[-1].added
    else:
        rows = ThemeStore(starting.directory).read_first(PROBLEM)
        records = rows.added if rows else []
    (added,) = records
    later = read_rows(added.source.source)
    plain = read_table(str(source))
    write_rows(source, [*plain, *later[:30]])
    starting.retrain(1)
    seen = look()
    assert seen["report"]["detail"] == lead + left_note(10)
    # 全て入れる
    write_rows(source, [*plain, *later])
    starting.retrain(1)
    seen = look()
    detail, limits = seen["report"]["detail"], seen["fixed"]
    assert (detail, limits) == (lead or None, [looked(1)])
    # 40 行のうちの 10 行は, 取り分けた評価の行に入っている
    assert measured_rows(starting)[0] == 110
    starting.settle("good", seen, goes=False, line=0.5)
    assert missing_of(starting.themes()[0]["evaluations"][-1]) == [0]


def test_looks_on_both(starting: Starting) -> None:
    """
    取り直した行に足し, 元の取り分け方に戻ってから, テーマの評価にも足すと, 2 回とも数
    え, 前に外れた行が入ったことも数え直すことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    theme = settle_first(starting)
    starting.retrain(1)
    anew(starting)
    grow_again(starting, theme)
    starting.retrain(0)
    assert anew(starting)["report"]["detail"] == left_note(COUNT)
    grow(starting, PROBLEM, FIRST[:25])
    used = attached_of(starting, PROBLEM)[0].evaluations[-1]
    assert (len(used.added), looks_of(used)) == (1, 2)
    assert [item.missing for item in used.dropped] == [COUNT - 25]
    # 開き直しても, 同じ記録を 2 度は数えない
    for _ in range(2):
        assert anew(starting)["report"]["detail"] == left_note(COUNT - 25)
    starting.retrain(1)
    seen = anew(starting)
    assert seen["report"]["detail"] == RENEWED_ROWS + left_note(COUNT)
    held = ThemeStore(starting.directory).read_again(theme, PROBLEM)
    assert held is not None and looks_of(held) == 2
    # 25 行は 2 回足してある. 新しいほうの記録で 1 度だけ数える
    assert missing_of(held) == [COUNT - 25, 25]


def test_same_source_after_lost(starting: Starting) -> None:
    """
    評価にも取り直した行にも同じデータを足した後, 取り直した行に足した後の表が消えても,
    元の取り分け方に戻れば, 入っていない行は無いと分かることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    theme = settle_first(starting)
    grow(starting, PROBLEM, FIRST)
    starting.retrain(1)
    anew(starting)
    grown = grow_again(starting, theme, FIRST)
    shutil.rmtree(Path(grown.data.source).parent)
    starting.retrain(0)
    seen = anew(starting)
    assert (seen["report"]["detail"], seen["fixed"]) == (None, [looked(2)])
    # 別のデータをさらに足しても同じ
    grown_twice = grow(starting, PROBLEM, SECOND)
    assert missing_of(grown_twice) == [0]
    assert anew(starting)["report"]["detail"] is None


def folders_of(user: Starting, rows: FirstRows) -> set[str]:
    """
    取り分けた行を置いてあるフォルダの名前を集める関数

    Parameters
    ----------
    user: Starting
        利用者
    rows: FirstRows
        先に取り分けた行の記録

    Returns
    ----------
    names: set[str]
        フォルダの名前
    """
    place = user.directory / rows.theme / ROWS_DIR_NAME

    return {path.name for path in place.iterdir()}


def folder_of(data: EvaluationData) -> str:
    """
    データの表を置いてあるフォルダの名前を返す関数

    Parameters
    ----------
    data: EvaluationData
        テーマのフォルダの中のデータ

    Returns
    ----------
    name: str
        フォルダの名前
    """
    return Path(data.source).parent.name


def test_same_first_folder(starting: Starting) -> None:
    """
    まだテーマに付いていない問題で取り分け直しても, 同じフォルダを使い続け, 足した行の表
    を残し, 使わない表は消すことを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    starting.first(0.5)
    store = ThemeStore(starting.directory)
    first = store.read_first(PROBLEM)
    # 何も足していなければ, 前の表は残らない
    starting.retrain(1)
    starting.first(0.5)
    before = store.read_first(PROBLEM)
    assert first is not None and before is not None
    assert before.theme == first.theme
    assert folders_of(starting, before) == {folder_of(before.data)}
    grown = grow_waiting(starting, before)
    kept = {folder_of(before.data), folder_of(grown.data)}

    # 取り分けられなくても, 前の記録と表は残る
    plain = starting.split

    async def refuse(bundle: str, body: dict[str, Any]) -> dict[str, Any]:
        Path(body["directory"]).mkdir(parents=True)
        return {"reason": "取り分けられない訳。"}

    starting.split = refuse
    starting.retrain(2)
    seen = starting.first(0.5)
    limits = [looked(1, LOOKED), left_note(COUNT, LEFT_LIMIT)]
    assert seen["fixed"] == limits
    assert store.read_first(PROBLEM) == grown
    assert folders_of(starting, grown) == kept
    starting.split = plain
    starting.retrain(1)
    starting.first(0.5)
    assert measured_rows(starting)[0] == 100 + COUNT
    starting.retrain(2)
    starting.first(0.5)
    now = store.read_first(PROBLEM)
    assert now is not None and now.theme == first.theme
    assert folders_of(starting, now) == {folder_of(now.data), *kept}
    assert [path.name for path in starting.directory.iterdir()] == [now.theme]


def test_confirmed_in_theme(starting: Starting) -> None:
    """
    テーマの画面から答えを確定し直しても, 足した行が入っていないことが, 答えの限界に残
    ることを確かめる関数

    Parameters
    ----------
    starting: Starting
        利用者

    Returns
    ----------
    None
    """
    settle_first(starting)
    grow(starting, PROBLEM)
    starting.retrain(1)
    starting.settle("good", anew(starting), goes=False, line=0.5)
    seen = anew(starting)
    (theme,) = starting.themes()
    (question,) = theme["questions"]
    body = {
        "answer": "使ってよい",
        "verdict": "good",
        "evidence": sent_evidence(seen),
        "limits": ["人の書いた限界"],
        "revision": theme["revision"],
    }
    path = f"/themes/{theme['id']}/questions/{question['id']}/conclusions"
    done = starting.call("POST", path, body, 201)
    limits = done["questions"][0]["conclusions"][-1]["limits"]
    limit = left_note(COUNT, LEFT_LIMIT)
    assert (limits.count(limit), "人の書いた限界" in limits) == (1, True)
