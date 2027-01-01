"""
比べる 2 つのモデルの, 学習の設定の違いを求めるモジュール

次の問題は学習の設定を引き継がず, テンプレートの値から始まる. 前の問題でエポック数などを変えて
いると, 気付かないうちに設定も違うモデルどうしを比べることになり, 差が変えたつもりの所
のせいか, 設定のせいか分からない. 違うものを, 使う人が学習の画面で見る名前と値で出す
"""

import asyncio
import functools
import json
import logging
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any, Optional

from ml_dashboard.core.loader import optim_param_names
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, number, text
from ml_studio.theme_drafts import mapping
from ml_studio.theme_policies import result_run
from ml_studio.theme_problems import ThemeProblems

LOGGER = logging.getLogger(__name__)

# 測った結果に足す項目の名前
SETTINGS_KEY = "settings"

# 違いを知らせる設定の, 学習の画面の名前 (ML-Dashboard の configNames.ts と同じ. 画面
# の TypeScript の表なので読めず, 同じかはテストで確かめる)
SETTING_NAMES = {
    "trainer.epochs": "エポック数",
    "optimizer.name": "Optimizer の種類",
    "data.batch_size": "バッチサイズ",
    "trainer.early_stopping.use": "Early Stopping",
    "trainer.early_stopping.patience": "Early Stopping の猶予回数",
    "trainer.early_stopping.min_delta": (
        "Early Stopping の改善とみなす最小の幅"
    ),
    "scheduler.name": "Scheduler の種類",
    "scheduler.interval": "学習率を変える単位",
    "scheduler.warmup_steps": "Warmup の長さ",
    "scheduler.warmup_ratio": "Warmup の割合",
    "scheduler.warmup_start_factor": "Warmup の始めの学習率の倍率",
    "trainer.monitor": "監視する指標",
    "trainer.monitor_tiebreak": "同じ値のときに比べる指標",
    "trainer.restore_best": "ベストモデルの復元",
    "trainer.select_best": "ベストモデルの選択",
    "trainer.valid_every_n_epochs": "検証の間隔",
    "trainer.grad_clip_norm": "勾配クリッピングの上限",
    "trainer.accumulate_grad_batches": "勾配の蓄積回数",
    "trainer.precision": "計算の精度",
    "trainer.ema.decay": "EMA の減衰率",
    "trainer.ema.use_buffers": "EMA でのバッファの平均",
    "trainer.manual_optimization": "手動の最適化",
    "experiment.seed": "乱数シード",
    "trainer.valid_seed": "検証の乱数シード",
    "model.width": "仮のモデルの幅",
    "model.hidden_dim": "隠れ層の幅",
    "model.dropout": "Dropout の割合",
}

# 並べたモデルで, モデルの定義が違うときの呼び方
MODEL_NAME, MODEL_SIZE = "モデルの定義", "パラメータ数"

# Optimizer と Scheduler の引数の頭. 名前は ML-Found の表から引く
OPTIMIZER_PARAMS, SCHEDULER_PARAMS = "optimizer.params.", "scheduler.params."

# よく変えるので, 初めに出す設定. ほかは SETTING_NAMES の順
MAIN_SETTINGS = (
    "trainer.epochs",
    "optimizer.name",
    f"{OPTIMIZER_PARAMS}lr",
    "data.batch_size",
)

# ML-Found が型と既定の値を決めている節. 書いていない項目には既定の値が入るので, 名前の
# 表に無い項目は, 結果に関わらないもの (出力先, 記録や保存の仕方, 進捗の表示など)
FOUND_SECTIONS = ("experiment.", "trainer.", "optimizer.", "scheduler.")

# 使う人が変えるものではないので, 違いを知らせない設定 (問題ごとに決まる場所, 仮のモデル
# で学習することの目印, 学習のコードが使うライブラリ)
FIXED_SETTINGS = {
    "data.dataset",
    "data.source",
    "model.spec",
    "model.placeholder",
    "requires",
}

# 計算の速さだけに関わる, Optimizer の引数
SPEED_PARAMS = {
    f"{OPTIMIZER_PARAMS}{name}"
    for name in ("capturable", "differentiable", "foreach", "fused")
}

# 使っていなければ効かない設定の頭と, 使うかを決める項目
SWITCHES = {
    "trainer.early_stopping.": "trainer.early_stopping.use",
    "trainer.ema.": "trainer.ema.decay",
}

# 真偽値と, 値が無いときの書き方. 長い値は途中までを出す
SWITCHED = {True: "「する」", False: "「しない」"}
UNSET = "指定なし"
MAX_VALUE_CHARS = 40


@functools.cache
def param_names() -> dict[str, str]:
    """
    Optimizer と Scheduler の引数の, 設定の項目から画面の名前への表を返す関数

    Parameters
    ----------
    None

    Returns
    ----------
    names: dict[str, str]
        optimizer.params.<引数> と scheduler.params.<引数> の名前. どの種類の引数かの
        説明 (括弧の中) は除く
    """
    optimizer, scheduler = optim_param_names()
    names = {
        f"{head}{key}": name.split(" (")[0]
        for head, table in (
            (OPTIMIZER_PARAMS, optimizer),
            (SCHEDULER_PARAMS, scheduler),
        )
        for key, name in table.items()
    }

    return names


def flat_settings(config: Mapping[str, Any], head: str = "") -> dict[str, Any]:
    """
    入れ子の設定を, 項目を . でつないだ平らな辞書にする関数

    Parameters
    ----------
    config: Mapping[str, Any]
        設定
    head: str = ""
        項目の頭

    Returns
    ----------
    settings: dict[str, Any]
        項目から値への辞書
    """
    settings: dict[str, Any] = {}
    for key, value in config.items():
        if isinstance(value, Mapping):
            settings.update(flat_settings(value, f"{head}{key}."))
        else:
            settings[f"{head}{key}"] = value

    return settings


def is_compared(key: str, pair: tuple[dict[str, Any], dict[str, Any]]) -> bool:
    """
    違いを知らせる設定かを返す関数

    Parameters
    ----------
    key: str
        設定の項目
    pair: tuple[dict[str, Any], dict[str, Any]]
        2 つのモデルの flat_settings の値

    Returns
    ----------
    compared: bool
        使う人が変えられて, 結果に関わるものなら True
    """
    if key in FIXED_SETTINGS or key in SPEED_PARAMS:
        return False
    # 絶対パスは, 問題が違えば必ず違う場所
    if any(str(settings.get(key)).startswith(("/", "~")) for settings in pair):
        return False
    if key.startswith((OPTIMIZER_PARAMS, SCHEDULER_PARAMS)):
        return True
    if key.startswith(FOUND_SECTIONS):
        # 片方だけに無い項目は, 前の版の ML-Found で学習したもの
        known = key in SETTING_NAMES
        return known and all(key in settings for settings in pair)

    return True


def is_same(first: Any, second: Any) -> bool:
    """
    設定の値が同じかを返す関数

    Parameters
    ----------
    first: Any
        値
    second: Any
        もう一方の値

    Returns
    ----------
    same: bool
        同じなら True. 1 と 1.0 は同じで, 1 と真は違う
    """
    kinds = [isinstance(value, bool) for value in (first, second)]
    same = bool(kinds[0] == kinds[1] and first == second)

    return same


def value_text(value: Any) -> str:
    """
    設定の値を, 画面に出す文字にする関数

    Parameters
    ----------
    value: Any
        値

    Returns
    ----------
    shown: str
        真偽値は「する」「しない」, 値が無ければ「指定なし」, 小さい数は 1e-05 の形にし
        ない. 並びは JSON
    """
    if value is None:
        return UNSET
    if isinstance(value, bool):
        return SWITCHED[value]
    if number(value) is not None:
        found = Decimal(repr(value))
        return f"{found:f}" if found.is_finite() else str(value)
    shown = (
        value
        if isinstance(value, str)
        else json.dumps(value, ensure_ascii=False, default=str)
    )
    if len(shown) > MAX_VALUE_CHARS:
        shown = f"{shown[:MAX_VALUE_CHARS]}…"

    return shown


def spaced(*pieces: str) -> str:
    """
    英数字と日本語の間に空白を入れて, 文字をつなぐ関数

    Parameters
    ----------
    *pieces: str
        つなぐ文字

    Returns
    ----------
    joined: str
        つないだ文字
    """
    joined = ""
    for piece in filter(None, pieces):
        apart = joined and joined[-1].isascii() != piece[0].isascii()
        quoted = joined.endswith("」") or piece.startswith("「")
        joined += f" {piece}" if apart and not quoted else piece

    return joined


def changed_settings(
    new: Mapping[str, Any], previous: Mapping[str, Any]
) -> list[str]:
    """
    2 つのモデルで違う学習の設定を, 前と後の値と一緒に返す関数

    Parameters
    ----------
    new: Mapping[str, Any]
        新しいモデルを学習した設定
    previous: Mapping[str, Any]
        前のモデルを学習した設定

    Returns
    ----------
    changes: list[str]
        「エポック数は 50 から 200」の形の文字の並び. 知らない項目は, 設定ファイルに書
        いてある名前で, 知っている項目の後に並べる
    """
    pair = (flat_settings(previous), flat_settings(new))
    names = {**SETTING_NAMES, **param_names()}
    unused = tuple(
        head
        for head, switch in SWITCHES.items()
        if not all(settings.get(switch) for settings in pair)
    )
    changes = []
    for key in dict.fromkeys([*MAIN_SETTINGS, *names, *pair[0], *pair[1]]):
        before, after = [settings.get(key) for settings in pair]
        if is_same(before, after) or not is_compared(key, pair):
            continue
        if key.startswith(unused) and key not in SWITCHES.values():
            continue
        values = value_text(before), "から", value_text(after)
        changes.append(spaced(names.get(key, key), "は", *values))

    return changes


def apart_settings(configs: Sequence[Mapping[str, Any]]) -> list[list[str]]:
    """
    並べたモデルごとに, ほかのモデルと違う学習の設定を返す関数

    Parameters
    ----------
    configs: Sequence[Mapping[str, Any]]
        モデルを学習した設定. 分からなければ空

    Returns
    ----------
    apart: list[list[str]]
        configs と同じ順の, 「エポック数 200」の形の文字の並び. 設定の分からないモデルで
        は空. 項目を並べる順は changed_settings と同じ
    """
    flats = [flat_settings(config) for config in configs]
    known = [settings for settings in flats if settings]
    if len(known) < 2:
        return [[] for _ in configs]
    names, base = {**SETTING_NAMES, **param_names()}, known[0]
    unused = tuple(
        head
        for head, switch in SWITCHES.items()
        if not all(settings.get(switch) for settings in known)
    )
    every = [key for settings in known for key in settings]
    keys = [
        key
        for key in dict.fromkeys([*MAIN_SETTINGS, *names, *every])
        if any(
            not is_same(base.get(key), settings.get(key))
            and is_compared(key, (base, settings))
            for settings in known[1:]
        )
        and (not key.startswith(unused) or key in SWITCHES.values())
    ]
    apart = [
        [
            spaced(names.get(key, key), value_text(settings.get(key)))
            for key in keys
        ]
        if settings
        else []
        for settings in flats
    ]

    return apart


def model_mark(run: Mapping[str, Any]) -> dict[str, Any]:
    """
    実験の詳細から, 使ったモデルの定義を見分ける値を取り出す関数

    Parameters
    ----------
    run: Mapping[str, Any]
        学習・評価の段階が返す, 実験の詳細

    Returns
    ----------
    mark: dict[str, Any]
        name (定義の名前), digest (定義の中身の値), size (パラメータの数). 記録が無いも
        のは None
    """
    model = mapping(run.get("model"))
    mark = {
        "name": text(model.get("name")),
        "digest": text(model.get("sha256")),
        "size": run.get("parameter_count"),
    }

    return mark


def apart_models(marks: Sequence[Mapping[str, Any]]) -> list[list[str]]:
    """
    並べたモデルごとに, ほかのモデルと違うモデルの定義を返す関数

    名前が違えば名前で, 大きさが違えばパラメータの数で見分ける. どちらも同じで中身だけが
    違うときは, 作った順に番号を振る

    Parameters
    ----------
    marks: Sequence[Mapping[str, Any]]
        モデルごとの model_mark の値 (新しい順). 分からなければ空

    Returns
    ----------
    apart: list[list[str]]
        marks と同じ順の, 「モデルの定義 resnet」の形の文字の並び. 違いが無いか, 分から
        なければ空
    """
    known = {
        key: list(
            dict.fromkeys(
                mark[key]
                for mark in reversed(marks)
                if mark.get(key) is not None
            )
        )
        for key in ("name", "digest", "size")
    }
    named, sized = len(known["name"]) > 1, len(known["size"]) > 1
    counted = len(known["digest"]) > 1 and not (named or sized)
    apart = []
    for mark in marks:
        name, digest, size = [
            mark.get(key) for key in ("name", "digest", "size")
        ]
        words = [spaced(MODEL_NAME, name)] if named and name else []
        if sized and size is not None:
            words.append(f"{MODEL_SIZE} {size:,}")
        if counted and digest is not None:
            turn = known["digest"].index(digest) + 1
            words.append(f"{MODEL_NAME} {turn} 通り目")
        apart.append(words)

    return apart


async def run_settings(problems: ThemeProblems, result: str) -> dict[str, Any]:
    """
    推論に使ったモデルを学習した設定を読む関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    result: str
        推論の結果の識別子

    Returns
    ----------
    config: dict[str, Any]
        実験の config.yaml の中身. 実験の記録か設定が残っていなければ空

    Raises
    ----------
    StageError
        推論か学習・評価の段階が答えない場合
    """
    run = await result_run(problems, result)
    if run is None:
        return {}
    stages = problems.owner.for_request(problems.seconds)
    try:
        body = mapping(await stages.get("train", run["path"]))
    except StageError as error:
        if error.status == 404:
            return {}
        raise
    config = mapping(body.get("config"))

    return config


async def with_settings(
    problems: ThemeProblems,
    results: Optional[tuple[str, str]],
    reply: dict[str, Any],
) -> dict[str, Any]:
    """
    2 つのモデルの学習の設定の違いを, 測った結果に足す関数

    Parameters
    ----------
    problems: ThemeProblems
        段階の API を呼ぶもの
    results: Optional[tuple[str, str]]
        新しいモデルと前のモデルの推論の結果の識別子. 前のモデルが無ければ None
    reply: dict[str, Any]
        測る API の返事

    Returns
    ----------
    found: dict[str, Any]
        settings に changed_settings の値を足した返事. 前のモデルと比べていないか, ど
        ちらかの設定を読めなければそのまま
    """
    if results is None or not reply.get("gap"):
        return reply
    try:
        new, previous = await asyncio.gather(
            *(run_settings(problems, result) for result in results)
        )
    except StageError as error:
        LOGGER.warning(
            "学習の設定を比べられません (%s, 状態 %s)",
            error.stage,
            error.status,
        )
        return reply
    if not new or not previous:
        return reply
    # 引数の名前の表は, 学習が PyTorch を読んでいる間は待たされる
    changes = await run_in_threadpool(changed_settings, new, previous)

    return {**reply, SETTINGS_KEY: changes}
