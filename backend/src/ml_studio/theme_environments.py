"""方策をどの環境で動かして比べるかを決めるモジュール

新しい方策を学習した環境が, 比べるために残した環境と違うときは, 報酬の付け方だけを変え
たのか, 場面や難しさを変えたのかをファイルからは見分けられない. なので, どちらで比べるか
を人に選んでもらう
"""

import json
from collections.abc import Mapping
from hashlib import sha256
from pathlib import Path
from typing import Any, NamedTuple, Optional

from ml_quest.environment_copy import COPY_LIST

from ml_studio.stages import dicts, text
from ml_studio.theme_drafts import mapping
from ml_studio.theme_records import (
    Evaluation,
    Question,
    Theme,
    previous_question,
)
from ml_studio.theme_store import new_id, shown

# 環境のコピーの一覧のうち, 替わると別の環境になる項目
IDENTITY = ("env_id", "entry_point", "max_episode_steps", "success_key")

# どちらの環境で比べるか. 順に, 前の問いから引き継いだ環境と, 新しい方策を学習した環境
PREVIOUS = "previous"
OWN = "own"

# 環境の呼び方 (「...で動かした結果です」のように続ける)
OWN_NAME = "この問題で方策を学習した環境"
PAST_NAME = "この問題で前に方策を学習した環境"
OTHER_NAME = "問い「{}」の方策を学習した環境"

# 新しい環境で比べるときに, テーマに足す評価の名前
ADDED_NAME = "問い「{}」の環境"

# 比べた環境と, 新しい方策を学習した環境が違うか, 違うか分からないときの限界の文
OTHER_ENVIRONMENT = (
    "新しい方策を学習した環境とは、中身の違う環境で比べました。場面や難しさを変えていれ"
    "ば、変えた後の環境で良いかは分かりません。"
)
LOST_ENVIRONMENT = "新しい方策を学習した環境が残っていないので、比べた環境と同じかは確かめていません。"
LOST_OWN = "この方策を学習した環境が残っていないので、動かした環境と同じかは確かめていません。"
PLACE_LIMITS = (OTHER_ENVIRONMENT, LOST_ENVIRONMENT, LOST_OWN)


# 比べる環境. name は今の評価の環境の呼び方, fresh は新しい方策を学習した環境の印 (残って
# いなければ None), base は「前と同じ環境」で使う評価, differs は 2 つの環境の中身が違う
# か, chosen は選んだほう (まだ選んでいなければ None)
class Places(NamedTuple):
    name: str
    fresh: Optional[str]
    base: Evaluation
    differs: bool
    chosen: Optional[str]

    def waits(self) -> bool:
        """
        どちらの環境で比べるかを, まだ選んでもらっていないかを返す関数

        Parameters
        ----------
        None

        Returns
        ----------
        waits: bool
            環境の中身が違い, まだ選んでいなければ True
        """
        waits = self.differs and self.chosen is None

        return waits

    def limits(self, single: bool = False) -> list[str]:
        """
        比べた環境について, 答えの限界に必ず残す文を返す関数

        Parameters
        ----------
        single: bool = False
            比べる前の方策が無く, 1 つだけを動かすか

        Returns
        ----------
        limits: list[str]
            違う環境で比べたことか, 違うか分からないこと. どちらでもなければ空
        """
        if self.fresh is None:
            return [LOST_OWN if single else LOST_ENVIRONMENT]
        limits = (
            [OTHER_ENVIRONMENT]
            if self.differs and self.chosen == PREVIOUS
            else []
        )

        return limits


def environment_digest(place: Optional[str]) -> Optional[str]:
    """
    環境のコピーの中身の印を作る関数

    環境が読むファイルの中身と, 環境の作り方が同じなら同じ印になる. ライブラリのバー
    ジョンと, 環境が読まないファイルは含めない

    Parameters
    ----------
    place: Optional[str]
        環境のコピーの場所

    Returns
    ----------
    digest: Optional[str]
        印. コピーが無いか, 一覧を読めなければ None
    """
    if place is None:
        return None
    try:
        written = (Path(place) / COPY_LIST).read_text(encoding="utf-8")
        record = mapping(json.loads(written))
    except (OSError, ValueError):
        return None
    files = {
        str(item.get("path")): item.get("sha256")
        for key in ("files", "left_out")
        for item in dicts(record.get(key))
        if item.get("read")
    }
    content = [[record.get(key) for key in IDENTITY], files]
    digest = sha256(
        json.dumps(content, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()

    return digest


def evaluation_digest(evaluation: Optional[Evaluation]) -> Optional[str]:
    """
    評価の環境の中身の印を作る関数

    Parameters
    ----------
    evaluation: Optional[Evaluation]
        評価

    Returns
    ----------
    digest: Optional[str]
        environment_digest の値. 方策を動かして比べる評価でなければ None
    """
    if evaluation is None or not evaluation.runs_policies():
        return None
    assert evaluation.data is not None
    digest = environment_digest(evaluation.data.source)

    return digest


def read_places(
    theme: Theme,
    question: Question,
    used: Evaluation,
    simulation: Mapping[str, Any],
) -> Places:
    """
    比べる環境と, 新しい方策を学習した環境が違うかを調べる関数

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    used: Evaluation
        問いが使う評価
    simulation: Mapping[str, Any]
        学習・評価の段階が返した, 新しい方策を学習した実験の環境のコピー

    Returns
    ----------
    places: Places
        比べる環境
    """
    copy = mapping(simulation.get("environment"))
    fresh, held = (
        environment_digest(text(copy.get("path"))),
        evaluation_digest(used),
    )
    # 新しい環境を選んだ後も, 前の問いの環境に戻せる
    base, known = used, held
    previous = previous_question(theme, question)
    if fresh is not None and held == fresh and previous is not None:
        before = theme.evaluation(previous.evaluation)
        found = evaluation_digest(before)
        if before is not None and found is not None:
            base, known = before, found
    chosen = None
    if held == fresh:
        chosen = OWN
    elif question.reused == fresh:
        chosen = PREVIOUS
    owner = next(
        item for item in theme.questions if item.evaluation == used.id
    )
    name = OTHER_NAME.format(shown(owner.text))
    if owner.id == question.id:
        name = OWN_NAME if held == fresh else PAST_NAME
    differs = None not in (fresh, known) and fresh != known
    places = Places(name, fresh, base, differs, chosen)

    return places


def own_evaluation(
    theme: Theme,
    question: Question,
    used: Evaluation,
    simulation: Mapping[str, Any],
) -> Optional[Evaluation]:
    """
    新しい方策を学習した環境で比べる評価を作る関数

    今の評価を書き換えると前の問いの答えに見直しの印が付くので, 新しい評価にする

    Parameters
    ----------
    theme: Theme
        テーマ
    question: Question
        テーマの中の問い
    used: Evaluation
        今の評価
    simulation: Mapping[str, Any]
        学習・評価の段階が返した, 新しい方策を学習した実験の環境のコピー

    Returns
    ----------
    evaluation: Optional[Evaluation]
        テーマに足す評価. 同じ環境の評価がテーマにあればそれ. 環境のコピーが残って
        いなければ None
    """
    copy = mapping(simulation.get("environment"))
    source = text(copy.get("path"))
    fresh = environment_digest(source)
    if fresh is None:
        return None
    for item in theme.evaluations:
        if evaluation_digest(item) == fresh:
            return item
    found = mapping(simulation.get("evaluation"))
    metric, data = mapping(found.get("metric")), mapping(found.get("data"))
    evaluation = Evaluation.model_validate(
        {
            **used.model_dump(mode="json"),
            "id": new_id(),
            "name": ADDED_NAME.format(shown(question.text)),
            "metric": {key: metric.get(key) for key in ("name", "better")},
            "data": {"source": source, "options": data.get("options")},
            "set_aside": None,
            "simulated_at": None,
            "dropped_looks": 0,
        }
    )

    return evaluation
