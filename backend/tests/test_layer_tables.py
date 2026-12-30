"""モデルの層ごとに測った数を, 答えの根拠として残す表のテスト"""

from pathlib import Path
from typing import Any, Optional

import pytest
import yaml
from test_theme_outside import ROWS, TABLE, row, table
from test_themes import Themes, marks, premise

from ml_studio.theme_outside import MAX_NUMBER_ROWS
from ml_studio.theme_records import (
    FORMAT_VERSION,
    NUMBER_LIMITS,
    ConclusionInput,
)
from ml_studio.theme_store import ThemeError, ThemeStore

# 測った側の知らせ
NOTES = [
    "公開のモデルが何で学習したかは分かりません。",
    "一番良い層は、3 個の層を同じ文で比べて選びました。",
]

# 選んだ層. 公開のモデルでは, 層の番号だけで決まる
PICK = {"name": "8 層", "node": None, "layer": 8}

# 公開のモデルの層ごとに測った表の元
SOURCE: dict[str, Any] = {
    "id": "0" * 32,
    "model": {
        "kind": "audio",
        "name": "someone/speech",
        "revision": "main",
        "commit": "c0ffee",
        "bundle": None,
        "title": None,
    },
    "data": {
        "source": "/data/声",
        "loader": "audio_folder",
        "options": {"sample_rate": 16000, "columns": []},
    },
    "target": "高さ",
    "best": "8 層",
    "even": ["12 層"],
    "layer": PICK,
    "notes": NOTES,
}

# 推論パッケージの, 部品の中の層を測ったモデル
BUNDLE = {
    "kind": None,
    "name": None,
    "revision": None,
    "commit": None,
    "bundle": "b-1",
    "title": "声の高さ",
}


def layers(
    source: Optional[dict[str, Any]] = None, **extra: Any
) -> dict[str, Any]:
    """
    層ごとに測った表の根拠を作る関数

    Parameters
    ----------
    source: Optional[dict[str, Any]] = None
        上書きする, 元の項目
    **extra: Any
        上書きする表の項目

    Returns
    ----------
    evidence: dict[str, Any]
        送る根拠
    """
    asked = {"origin": "layers", "source": {**SOURCE, **(source or {})}}
    evidence = table(**{**asked, **extra})

    return evidence


def baseline() -> dict[str, Any]:
    """
    比べる相手の表の根拠を作る関数 (選ぶ層が無いので, 元の後ろの項目は空)

    Parameters
    ----------
    None

    Returns
    ----------
    evidence: dict[str, Any]
        送る根拠
    """
    unset: dict[str, Any] = {
        "best": None,
        "even": [],
        "layer": None,
        "notes": [],
    }
    evidence = layers(unset, what="比べる相手の値", rows=[ROWS[0]])

    return evidence


def confirm(
    themes: Themes,
    theme: dict[str, Any],
    index: int,
    evidence: list[dict[str, Any]],
    **extra: Any,
) -> dict[str, Any]:
    """
    測った表のある答えを確定して, 読み直す関数

    元の結果を読まずに記録の形だけを確かめるので, API でなくテーマの記録に直接渡す

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    theme: dict[str, Any]
        テーマ
    index: int
        問いの番号 (0 から)
    evidence: list[dict[str, Any]]
        答えの根拠
    **extra: Any
        上書きする答えの項目

    Returns
    ----------
    found: dict[str, Any]
        読み直したテーマ
    """
    seen = themes.read(theme)
    sent = ConclusionInput(
        revision=seen["revision"],
        **{"answer": "8 層にある", "evidence": evidence, **extra},
    )
    question = seen["questions"][index]["id"]
    ThemeStore(themes.directory).confirm(theme["id"], question, sent)
    found = themes.read(theme)

    return found


def latest(theme: dict[str, Any], index: int = 0) -> dict[str, Any]:
    """
    問いの今の答えを返す関数

    Parameters
    ----------
    theme: dict[str, Any]
        テーマ
    index: int = 0
        問いの番号 (0 から)

    Returns
    ----------
    conclusion: dict[str, Any]
        最後に確定した答え
    """
    conclusion: dict[str, Any] = theme["questions"][index]["conclusions"][-1]

    return conclusion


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


@pytest.mark.parametrize(
    "source",
    [
        {},
        {
            "model": BUNDLE,
            "layer": {"name": "8 層", "node": "encoder", "layer": 0},
        },
        {"layer": {"name": "8 層", "node": "head", "layer": None}},
        {"data": {"source": "a.csv", "loader": None, "options": None}},
        {"model": {**SOURCE["model"], "kind": "audio", "rate": 16000}},
    ],
)
def test_layers_kept(themes: Themes, source: dict[str, Any]) -> None:
    """
    測った表が, 選んだ層と測ったモデルとデータまで, 書いたとおりに答えの根拠に残ること
    を確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    source: dict[str, Any]
        元のうち, 替える項目

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に高さがあるか")
    theme = confirm(themes, theme, 0, [layers(source), baseline()])
    kept = [item["numbers"] for item in latest(theme)["evidence"]]
    asked: dict[str, Any] = {"origin": "layers"}
    sent = [
        {**TABLE, **asked, "source": {**SOURCE, **source}},
        baseline()["numbers"],
    ]
    # 渡したデータの種類と, 音声の周波数は, 知らせなければ空で残る
    unsaid = {"kind": None, "rate": None}
    for item in sent:
        made = item["source"]
        item["source"] = {**made, "model": {**unsaid, **made["model"]}}
    assert kept == sent
    record = yaml.safe_load(themes.file(theme).read_text(encoding="utf-8"))
    assert record["format_version"] == FORMAT_VERSION


@pytest.mark.parametrize(
    ("numbers", "detail"),
    [
        (
            {"origin": "manual", "source": SOURCE},
            "数の表の値が正しくありません。「手で入れた数」の表には、測った元を"
            "入れられません。",
        ),
        # 出どころを書かなければ, 手で入れた数とみなす
        (
            {"source": SOURCE},
            "数の表の値が正しくありません。「手で入れた数」の表には、測った元を"
            "入れられません。",
        ),
        (
            {"origin": "layers"},
            "数の表の値が正しくありません。「層ごとに測った数」の表には、測った"
            "元を入れてください。",
        ),
        *(
            (
                {
                    "origin": "layers",
                    "source": {**SOURCE, "model": {"name": name, **bundle}},
                },
                "数の表の測った元の値が正しくありません。測ったモデルには、公開"
                "のモデルの名前か推論パッケージの、どちらか 1 つを入れてくだ"
                "さい。",
            )
            for name, bundle in ((None, {}), ("a/b", {"bundle": "b-1"}))
        ),
        (
            {
                "origin": "layers",
                "source": {**SOURCE, "layer": {**PICK, "layer": -1}},
            },
            "数の表の測った元は 0 以上の数にしてください。",
        ),
        (
            {"origin": "layers", "source": {**SOURCE, "id": "../secret"}},
            "数の表の測った元の値が正しくありません。識別子の形が違います。",
        ),
    ],
)
def test_source_refused(
    themes: Themes, numbers: dict[str, Any], detail: str
) -> None:
    """
    出どころと元の食い違う表と, どのモデルか決まらない元を断り, 何も書かないことを確か
    める関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    numbers: dict[str, Any]
        数の表のうち, 替える項目
    detail: str
        返るはずの文

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に高さがあるか")
    saved = themes.file(theme).read_bytes()
    refused = themes.confirm(theme, 0, 422, evidence=[table(**numbers)])
    assert refused == {"detail": detail}
    assert themes.file(theme).read_bytes() == saved


@pytest.mark.parametrize(
    ("evidence", "keys"),
    [
        ([layers()], []),
        ([layers(), baseline()], []),
        ([layers(rows=[ROWS[0], row(count=3)])], ["range"]),
        ([layers(rows=[row(low=0.5, high=0.7)])], ["count"]),
        ([layers(), table()], ["mixed"]),
        ([table(rows=[row()]), layers()], ["mixed", "range", "count"]),
        # 2 つのモデルを測っても, 同じ知らせは 1 つにまとめる
        ([layers(), layers({"id": "1" * 32, "model": BUNDLE})], []),
    ],
)
def test_layer_limits(
    themes: Themes, evidence: list[dict[str, Any]], keys: list[str]
) -> None:
    """
    測った表には, 確かめていないという文の代わりに測った側の知らせが必ず残り, 手で入れ
    た表も一緒にあれば, どの表を確かめていないかが残ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者
    evidence: list[dict[str, Any]]
        答えの根拠
    keys: list[str]
        知らせのほかに残るはずの文の, NUMBER_LIMITS のキー

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に高さがあるか")
    own = "女性の声だけで測った"
    theme = confirm(themes, theme, 0, evidence, limits=[own])
    needed = [*(NUMBER_LIMITS[key] for key in keys), *NOTES]
    assert latest(theme)["limits"] == [*needed, own]


def test_notes_settled(themes: Themes) -> None:
    """
    前の答えの限界をそのまま送っても, 替えたか外した表の知らせは残らず, 今の表の知らせ
    は消しても残ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に高さがあるか")
    own = "女性の声だけで測った"

    def written(evidence: list[Any], limits: list[str]) -> Any:
        found = confirm(themes, theme, 0, evidence, limits=limits)
        return latest(found)["limits"]

    first = written([layers()], [own])
    assert first == [*NOTES, own]
    # 使う人が文を下へ動かしても, 同じ文は足さない
    assert written([layers()], first[::-1]) == first[::-1]
    # 測り直して知らせが替わると, 前の表だけの知らせは外す
    again = layers({"id": "1" * 32, "notes": [NOTES[1], "別の知らせ"]})
    assert written([again], first) == ["別の知らせ", NOTES[1], own]
    # 2 つ前の答えの知らせが書きかけに残っていても, 外す
    assert written([table()], first) == [NUMBER_LIMITS["origin"], own]
    assert written([], [*first, "別の知らせ"]) == [own]


def test_pick_renewed(themes: Themes) -> None:
    """
    数が同じでも, 選んだ層を替えて確定し直すと次の問いに見直しの印が付き, 替えなければ
    付かないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に高さがあるか")
    theme = confirm(themes, theme, 0, [layers(), baseline()])
    asked = [premise(theme["questions"][0])]
    theme = themes.ask(theme, "その層から組むと良いか", premises=asked)
    theme = confirm(themes, theme, 0, [baseline(), layers()])
    assert marks(theme) == [[], []]
    other = {"layer": {"name": "12 層", "node": None, "layer": 12}}
    theme = confirm(themes, theme, 0, [layers(other), baseline()])
    assert marks(theme) == [[], ["premise"]]


def test_measured_rows(themes: Themes) -> None:
    """
    人が直せない測った表は, 行の数や幅の書き方で断らず, 手で入れた表は, 測った表と一緒
    でも今までどおり断ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    rows = [row(name=f"{at} 層") for at in range(MAX_NUMBER_ROWS + 1)]
    rows[0].update(low=0.7, high=0.8)
    theme = themes.ask(themes.start(), "どの層に高さがあるか")
    theme = confirm(themes, theme, 0, [layers(rows=rows)])
    kept = latest(theme)["evidence"][0]["numbers"]["rows"]
    assert len(kept) == MAX_NUMBER_ROWS + 1
    with pytest.raises(ThemeError, match="数の表は 200 行まで"):
        confirm(themes, theme, 0, [layers(), table(rows=rows)])


def test_other_kind_refused(themes: Themes) -> None:
    """
    モデルを測らずに「使ってよい」と言い切れないように, 「どうなっているか」のほかの問
    いでは測った表も断ることを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "使ってよいか", kind="usable", line=0.7)
    with pytest.raises(ThemeError, match="の問いにだけ入れられます。"):
        confirm(themes, theme, 0, [layers()], verdict="good")


def test_older_tables(themes: Themes) -> None:
    """
    測った表を足す前の形 (バージョン 14) の数の表がそのまま読め, 見直しの印が付かず, 読
    むだけでは書き直さないことを確かめる関数

    Parameters
    ----------
    themes: Themes
        テーマの API の利用者

    Returns
    ----------
    None
    """
    theme = themes.ask(themes.start(), "どの層に高さがあるか")
    theme = themes.confirm(theme, 0, evidence=[table()])
    asked = [premise(theme["questions"][0])]
    theme = themes.ask(theme, "2 つ目", premises=asked)
    path = themes.file(theme)
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["format_version"] = 14
    (item,) = record["questions"][0]["conclusions"][0]["evidence"]
    del item["numbers"]["source"]
    older = yaml.safe_dump(record, allow_unicode=True, sort_keys=False)
    path.write_text(older, encoding="utf-8")

    found = themes.read(theme)
    assert (found["broken"], marks(found)) == (False, [[], []])
    assert found["questions"] == theme["questions"]
    assert path.read_text(encoding="utf-8") == older

    # 同じ表のまま確定し直しても, 次の問いに印は付かない
    theme = themes.confirm(theme, 0, evidence=[table()])
    assert marks(theme) == [[], []]
