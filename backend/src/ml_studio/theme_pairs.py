"""
画像と正解の領域の組のデータを扱うモジュール

画像を塗り分ける課題では, 学習に使う画像と領域のフォルダは, 問題に入れたデータの場
所ではなく, 問題の設定の data.export (ファイルの組の書き出しの設定) で決まる. 画像の
分類と同じ流れで評価用のデータを取り分けられるように, 問題を読むときに, データの場所
と読み方をその 2 つのフォルダに合わせる

2 つのフォルダが images と masks の名前で並んでいれば, 並べたフォルダをデータの場所に
する. 推論の段階が取り分けた 2 つの側も, この並びになる. 離れていれば, 画像のフォルダ
をデータの場所にし, 領域のフォルダを読み方の設定 (masks) に入れる

同じ画像かは, 画像のファイルだけで見分ける. 何も写っていない領域のように, 領域のファ
イルは別の画像と中身が同じことがある
"""

import hashlib
import logging
from collections.abc import Collection, Mapping
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple, Optional

import yaml
from ml_eda import load_data, transform_entry
from ml_eda.media import IMAGE_EXTENSIONS
from ml_inference.learned import item_digest, read_learned, stepped_image
from ml_quest import load_problem, recipe_from
from ml_quest.handoff import build_stages
from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageClient, StageError, dicts, text
from ml_studio.theme_drafts import mapping
from ml_studio.theme_folders import (
    DATASET_FILE,
    READERS,
    contents_digest,
    find_repeated,
    folder_contents,
    is_folder,
    is_trained_on,
    item_digests,
    link_file,
    link_files,
)
from ml_studio.theme_records import EvaluationData

LOGGER = logging.getLogger(__name__)

# 正解が領域の問題の, 受け渡しの値の正解の種類
MASK_KIND = "mask"

# 背景の, 領域の値
BACKGROUND = 0

# 並べて置いたときの, 画像と領域のフォルダの名前 (ML-EDA と ML-Inference と同じ)
IMAGES = "images"
MASKS = "masks"

# 画像のフォルダの読み込みの名前
PAIR_LOADER = "image_folder"

# 組の読み方の設定の名前. 領域のフォルダの場所, 領域の名前の終わりに付く文字, 画像の
# 名前からまとまり (同じ人の画像など) への表 (ML-Inference の PAIR_OPTIONS と同じ)
MASKS_OPTION = "masks"
SUFFIX_OPTION = "mask_suffix"
GROUPS_OPTION = "groups"
PAIR_OPTIONS = frozenset((MASKS_OPTION, SUFFIX_OPTION, GROUPS_OPTION))

# 問題の設定の, データの場所の問いの識別子
DATA_QUESTION = "data.source"


# 画像と領域のフォルダと, 領域の名前の終わりに付く文字
class Pair(NamedTuple):
    images: Path
    masks: Path
    suffix: str = ""


def find_pair(
    source: str, options: Optional[Mapping[str, Any]]
) -> Optional[Pair]:
    """
    データの場所と読み方から, 画像と領域のフォルダを決める関数

    Parameters
    ----------
    source: str
        データの場所
    options: Optional[Mapping[str, Any]]
        読み方の設定

    Returns
    ----------
    pair: Optional[Pair]
        2 つのフォルダ. 画像と領域の組でなければ None
    """
    given = options or {}
    if not set(given) <= PAIR_OPTIONS or not is_folder(source):
        return None
    folder = Path(source).expanduser()
    suffix = text(given.get(SUFFIX_OPTION)) or ""
    apart = text(given.get(MASKS_OPTION))
    if apart is not None:
        return Pair(folder, Path(apart).expanduser(), suffix)
    sides = (folder / IMAGES, folder / MASKS)
    pair = Pair(*sides, suffix) if all(map(Path.is_dir, sides)) else None

    return pair


def pair_of(data: Optional[EvaluationData]) -> Optional[Pair]:
    """
    データが画像と領域の組なら, 2 つのフォルダを返す関数

    Parameters
    ----------
    data: Optional[EvaluationData]
        データ. 無ければ None

    Returns
    ----------
    pair: Optional[Pair]
        find_pair の値
    """
    if data is None or data.loader not in (None, PAIR_LOADER):
        return None
    pair = find_pair(data.source, data.options)

    return pair


def pair_digest(pair: Pair) -> Optional[str]:
    """
    離れた 2 つのフォルダの中身を, 1 つの値にする関数

    Parameters
    ----------
    pair: Pair
        画像と領域のフォルダ

    Returns
    ----------
    digest: Optional[str]
        16 進の文字列. どちらかのフォルダを読めないか, 空なら None
    """
    try:
        digests = [
            contents_digest(folder_contents(folder))
            for folder in (pair.images, pair.masks)
        ]
    except (OSError, ValueError):
        return None
    if None in digests:
        return None
    digest = hashlib.sha256("\0".join(map(str, digests)).encode()).hexdigest()

    return digest


def image_contents(folder: Path) -> dict[str, str]:
    """
    フォルダの中の画像のファイルの, 中身の値を求める関数

    Parameters
    ----------
    folder: Path
        画像か領域のフォルダ

    Returns
    ----------
    contents: dict[str, str]
        folder_contents の値のうち, 画像のもの

    Raises
    ----------
    OSError
        読めないフォルダかファイルがある場合
    """
    contents = {
        name: digest
        for name, digest in folder_contents(folder).items()
        if Path(name).suffix.lower() in IMAGE_EXTENSIONS
    }

    return contents


def data_items(data: EvaluationData) -> set[str]:
    """
    フォルダのデータの, 件のファイルの中身の値を集める関数

    Parameters
    ----------
    data: EvaluationData
        フォルダのデータ

    Returns
    ----------
    digests: set[str]
        画像と領域の組なら画像の値だけ, ほかは直下の表を除いたファイルの値

    Raises
    ----------
    OSError
        読めないフォルダかファイルがある場合
    """
    pair = pair_of(data)
    digests = (
        set(image_contents(pair.images).values())
        if pair
        else item_digests(folder_contents(Path(data.source).expanduser()))
    )

    return digests


def repeated_place(data: EvaluationData) -> Optional[str]:
    """
    データのフォルダの中から, 同じフォルダを 2 度目に指しているリンクを探す関数

    Parameters
    ----------
    data: EvaluationData
        データ

    Returns
    ----------
    name: Optional[str]
        find_repeated の値. フォルダのデータでなければ None
    """
    if not is_folder(data.source):
        return None
    pair = pair_of(data)
    folders = (
        (pair.images, pair.masks)
        if pair
        else (Path(data.source).expanduser(),)
    )
    found = (find_repeated(folder) for folder in folders)
    name = next((item for item in found if item is not None), None)

    return name


def stem_of(name: str, suffix: str = "") -> str:
    """
    画像と領域を組にする名前を返す関数

    Parameters
    ----------
    name: str
        フォルダからの場所
    suffix: str = ""
        名前の終わりから除く文字

    Returns
    ----------
    stem: str
        拡張子と suffix を除いた名前. suffix が付いていなければ, 拡張子だけを除く
    """
    stem = Path(name).stem
    if suffix and stem.endswith(suffix) and len(stem) > len(suffix):
        stem = stem.removesuffix(suffix)

    return stem


def link_pairs(pair: Pair, target: Path, dropped: Collection[str]) -> set[str]:
    """
    画像と領域を, 組のまま新しいフォルダの images と masks に置く関数

    領域の名前は画像にそろえる. 推論の段階が取り分けた側と同じ形にして, 名前の終わり
    に付く文字を渡さなくても組にできるようにするため

    Parameters
    ----------
    pair: Pair
        元の画像と領域のフォルダ
    target: Path
        置く先のフォルダ (まだ無いもの)
    dropped: Collection[str]
        置かない画像の, 中身の値

    Returns
    ----------
    stems: set[str]
        置いた画像の, 組にする名前

    Raises
    ----------
    OSError
        読めないか, 書けない場合
    ValueError
        組にする名前が同じ画像か領域が 2 つある場合
    """
    images, masks = map(image_contents, (pair.images, pair.masks))
    found = {stem_of(name, pair.suffix): name for name in masks}
    stems = {stem_of(name) for name in images}
    if len(found) != len(masks) or len(stems) != len(images):
        raise ValueError("組にする名前が同じファイルがあります。")
    for folder in (IMAGES, MASKS):
        (target / folder).mkdir(parents=True)
    placed = set()
    for name, digest in images.items():
        if digest in dropped:
            continue
        link_file(pair.images / name, target / IMAGES / name)
        stem = stem_of(name)
        placed.add(stem)
        mask = found.get(stem)
        if mask is not None:
            place = (target / MASKS / name).with_name(
                f"{stem}{Path(mask).suffix}"
            )
            link_file(pair.masks / mask, place)

    return placed


# フォルダを分けたときの, 2 つのフォルダの名前の終わり (推論の段階が取り分けるときと
# 同じ)
EVALUATION_ENDING = "_evaluation"
REST_ENDING = "_rest"


# 新しいフォルダに置いたデータの, 件の数と読み方の設定
class Placed(NamedTuple):
    items: int
    options: Optional[dict[str, Any]]


# まとまりなしで取り分けた評価用の画像に, 今の問題の表からまとまりを付けたもの.
# shared は, 同じまとまりの画像が今の問題のデータにもあるか. clashed は, 名前が同じで
# 中身の違う画像が今の問題のデータにあり, 表の行がどちらの画像かを決められないか (この
# とき data はまとまりを付けていない)
class Grouped(NamedTuple):
    data: EvaluationData
    shared: bool = False
    clashed: bool = False


def place_data(
    data: EvaluationData,
    target: Path,
    dropped: Collection[str] = frozenset(),
) -> Placed:
    """
    フォルダのデータを, 決めた件を除いて新しいフォルダに置く関数

    Parameters
    ----------
    data: EvaluationData
        フォルダのデータ
    target: Path
        置く先のフォルダ (まだ無いもの)
    dropped: Collection[str] = frozenset()
        置かない件の, 中身の値 (data_items の値)

    Returns
    ----------
    placed: Placed
        置いた件の数と, 置いたフォルダの読み方の設定

    Raises
    ----------
    OSError
        読めないか, 書けない場合
    ValueError
        画像と領域の組を作れない場合
    """
    pair = pair_of(data)
    if pair is None:
        folder = Path(data.source).expanduser()
        count = link_files(folder, target, frozenset(dropped))
        return Placed(count, data.options)
    stems = link_pairs(pair, target, dropped)
    placed = Placed(len(stems), rest_options(data.options, stems))

    return placed


def pair_name(data: EvaluationData) -> str:
    """
    取り分けた 2 つのフォルダの名前の元になる, データのフォルダの名前を返す関数

    Parameters
    ----------
    data: EvaluationData
        フォルダのデータ

    Returns
    ----------
    name: str
        フォルダの名前. 組の画像のフォルダが images なら, その親の名前
    """
    folder = Path(data.source).expanduser()
    apart = MASKS_OPTION in (data.options or {}) and folder.name == IMAGES
    name = folder.parent.name if apart else folder.name

    return name


def rest_options(
    options: Optional[Mapping[str, Any]], stems: Collection[str]
) -> dict[str, Any]:
    """
    link_pairs で置いたフォルダの, 読み方の設定を返す関数

    Parameters
    ----------
    options: Optional[Mapping[str, Any]]
        元の組の読み方の設定
    stems: Collection[str]
        置いた画像の, 組にする名前

    Returns
    ----------
    rest: dict[str, Any]
        まとまりがあれば, 置いた画像の分だけを入れた設定. 無ければ空
    """
    groups = mapping((options or {}).get(GROUPS_OPTION))
    kept = {stem: group for stem, group in groups.items() if stem in stems}
    rest = {GROUPS_OPTION: kept} if kept else {}

    return rest


# 1 万枚の画像では時間がかかるので, 同じ画像と手順なら計算し直さない
@lru_cache(maxsize=16)
def stepped_digests(dataset: Path, images: Path, digest: str) -> set[bytes]:
    """
    今の画像に, 学習に使ったデータセットと同じ手順をかけた後の画素の値を求める関数

    Parameters
    ----------
    dataset: Path
        推論パッケージの中の, 学習に使ったデータセットのフォルダ
    images: Path
        今の画像のフォルダ
    digest: str
        今のデータの中身の値 (画像が替わったら計算し直すため)

    Returns
    ----------
    digests: set[bytes]
        ML-Inference の item_digest の値. 読めない画像の分は無い

    Raises
    ----------
    ValueError
        手順をかけた画像で学習したデータセットではないか, 画像が無い場合
    """
    info = yaml.safe_load((dataset / DATASET_FILE).read_text("utf-8"))
    entry = stepped_image(info)
    if entry is None:
        raise ValueError("画像に手順をかけていません。")
    data = load_data(
        images, loader=PAIR_LOADER, label_table=False, digest=False
    )

    def mark(place: int) -> Optional[bytes]:
        """
        1 枚の画像に手順をかけた後の, 画素の値を返す関数

        Parameters
        ----------
        place: int
            画像の番号

        Returns
        ----------
        pixels: Optional[bytes]
            画素の値. 読めない画像は None
        """
        try:
            image = data.load_item(place)
            pixels: bytes = item_digest(transform_entry(info, entry, image))
        except Exception:
            # (画像を読む道具ごとに違う例外が出る)
            return None

        return pixels

    with ThreadPoolExecutor(READERS) as readers:
        found = set(readers.map(mark, range(len(data.frame))))
    digests = {pixels for pixels in found if pixels is not None}

    return digests


def is_pair_learned(dataset: Path, pair: Pair, digest: str) -> Optional[bool]:
    """
    モデルが学習に使った画像が, 今のフォルダに全てあるかを返す関数

    大きさをそろえるなどの手順をかけて書き出した画像は元のファイルと中身が違うので,
    今のフォルダの画像にも同じ手順をかけて比べる

    Parameters
    ----------
    dataset: Path
        推論パッケージの中の, 学習に使ったデータセットのフォルダ
    pair: Pair
        今の画像と領域のフォルダ
    digest: str
        今のデータの中身の値

    Returns
    ----------
    learned: Optional[bool]
        無い画像があれば False. 記録が無くて分からなければ None
    """
    learned = is_trained_on(dataset, pair.images)
    if learned is not None:
        return learned
    try:
        known = read_learned(dataset)
        if not known:
            return None
        now = stepped_digests(dataset, pair.images, digest)
    except Exception as error:
        # (手順をかけていない, 壊れたデータセットと, 画像の無いフォルダ)
        LOGGER.warning("学習に使った画像と比べられません: %s", error)
        return None
    learned = all(marks <= now for marks in known.values())

    return learned


def mask_classes(bundle: Mapping[str, Any]) -> list[dict[str, str]]:
    """
    画像を塗り分けるモデルが答えるクラスのうち, 背景のほかを並べる関数

    Parameters
    ----------
    bundle: Mapping[str, Any]
        推論の段階の GET /bundles/{識別子} の応答

    Returns
    ----------
    classes: list[dict[str, str]]
        value (領域の値) と name (付けた名前. 付けていなければ value と同じ). 塗り
        分けるモデルでなければ空
    """
    description = mapping(bundle.get("description"))
    output = mapping(description.get("output"))
    values = mapping(description.get("items")).get("values")
    if output.get("form") != MASK_KIND or not isinstance(values, list):
        return []
    names = [str(name) for name in output.get("classes") or values]
    classes = [
        # 推論の段階は, 渡した文字を先に名前とみなす. 値がほかのクラスの名前と同じな
        # ら, 名前で渡す
        {"value": name if str(value) in names else str(value), "name": name}
        for value, name in zip(values, names, strict=False)
        if value != BACKGROUND
    ]

    return classes


def is_pair_problem(view: Mapping[str, Any]) -> bool:
    """
    画像を塗り分ける問題かを返す関数

    Parameters
    ----------
    view: Mapping[str, Any]
        問題の設定の段階の GET /problems/{識別子} の応答

    Returns
    ----------
    paired: bool
        受け渡しの正解の種類が領域なら True. 直す所があって受け渡しの値が無ければ
        False
    """
    training = mapping(mapping(view.get("handoff")).get("training"))
    paired = training.get("target_kind") == MASK_KIND

    return paired


def exported_pair(problem_file: str) -> Optional[dict[str, Any]]:
    """
    問題の設定のファイルから, 学習に使う画像と領域の場所と読み方を読む関数

    Parameters
    ----------
    problem_file: str
        problem.yaml の場所

    Returns
    ----------
    source: Optional[dict[str, Any]]
        受け渡しの値の data.source と同じ形 (source, loader, options). 問題を読めな
        いか, 画像のフォルダが決まっていなければ None
    """
    try:
        export = mapping(recipe_from(load_problem(problem_file))["export"])
    except Exception as error:
        # (手で直したファイルでは, 決まった例外にならない)
        LOGGER.warning("画像と領域のフォルダを読めません: %s", error)
        return None
    images, masks = (text(export.get(key)) for key in ("inputs", "targets"))
    if images is None:
        return None
    folder = Path(images).expanduser()
    options: dict[str, Any] = {}
    source = folder
    if (
        folder.name == IMAGES
        and masks is not None
        and Path(masks).expanduser() == folder.parent / MASKS
    ):
        source = folder.parent
    elif masks is not None:
        options[MASKS_OPTION] = masks
    suffix = text(mapping(export.get("options")).get(SUFFIX_OPTION))
    if suffix is not None:
        options[SUFFIX_OPTION] = suffix
    # まとまりの表には, 前の問題から引き継いだときに, 取り分けた画像の名前も残って
    # いる. 今のフォルダにある画像の分だけを使う
    groups = mapping(export.get(GROUPS_OPTION))
    if groups:
        try:
            stems = {stem_of(name) for name in image_contents(folder)}
        except OSError:
            return None
        options |= rest_options(export, stems)
    found = {
        "source": str(source),
        "loader": PAIR_LOADER,
        "options": options or None,
    }

    return found


def with_groups(problem_file: str, data: EvaluationData) -> Optional[Grouped]:
    """
    まとまりなしで取り分けた評価用の画像に, 今の問題のまとまりの表から, まとまりを
    付ける関数

    分析の段階は, データに無い画像の行が表にあっても受け取る. 評価用の画像の分も表に
    書いてあれば, まとまりごとに分けて学習したモデルも測れる

    Parameters
    ----------
    problem_file: str
        今の問題の problem.yaml の場所
    data: EvaluationData
        評価用のデータ

    Returns
    ----------
    grouped: Optional[Grouped]
        まとまりを付けたデータか, 名前が重なって付けられないこと. 画像と領域の組でな
        いか, もうまとまりが付いているか, 表に無い評価用の画像があれば None
    """
    pair = pair_of(data)
    options = data.options or {}
    if pair is None or options.get(GROUPS_OPTION):
        return None
    try:
        export = mapping(recipe_from(load_problem(problem_file))["export"])
        table = mapping(export.get(GROUPS_OPTION))
        images = text(export.get("inputs"))
        if not table or images is None:
            return None
        held, learned = (
            {
                stem_of(name): digest
                for name, digest in image_contents(folder).items()
            }
            for folder in (pair.images, Path(images).expanduser())
        )
    except Exception as error:
        # (手で直したファイルでは, 決まった例外にならない)
        LOGGER.warning("画像のまとまりを読めません: %s", error)
        return None
    # 番号を振り直したフォルダでは, 表の行は学習に使う画像を指す. 名前だけで合わせると,
    # 評価用の画像に別の画像のまとまりが付く
    if any(learned.get(name, held[name]) != held[name] for name in held):
        return Grouped(data, clashed=True)
    if not held.keys() <= table.keys():
        return None
    groups = {name: table[name] for name in sorted(held)}
    others = {table.get(name) for name in learned.keys() - held.keys()}
    grouped = Grouped(
        data.model_copy(
            update={"options": {**options, GROUPS_OPTION: groups}}
        ),
        shared=not others.isdisjoint(groups.values()),
    )

    return grouped


def paired_view(
    view: Mapping[str, Any], source: Optional[Mapping[str, Any]]
) -> dict[str, Any]:
    """
    問題のデータの場所と読み方を, 学習に使う画像と領域に替えた応答を作る関数

    Parameters
    ----------
    view: Mapping[str, Any]
        問題の設定の段階の応答
    source: Optional[Mapping[str, Any]]
        exported_pair の値

    Returns
    ----------
    paired: dict[str, Any]
        受け渡しの値と, データの場所の問いの答えを替えた応答. フォルダが分からなけれ
        ば, どちらも空
    """
    handoff = mapping(view.get("handoff"))
    place = source["source"] if source else None
    questions = [
        {**item, "value": place, "answered": place is not None}
        if isinstance(item, dict) and item.get("id") == DATA_QUESTION
        else item
        for item in view.get("questions") or []
    ]
    data = {**mapping(handoff.get("data")), "source": source}
    paired = {
        **view,
        "questions": questions,
        "handoff": {**handoff, "data": data},
    }

    return paired


def sent_options(data: EvaluationData) -> Optional[dict[str, Any]]:
    """
    問題のデータを替えるときに, 問題の設定の段階へ送る読み方を返す関数

    組の読み方の設定は問題の設定の data.export が持っていて, データの読み方として送る
    と, 読めないフォルダとして断られる

    Parameters
    ----------
    data: EvaluationData
        渡すデータ

    Returns
    ----------
    options: Optional[dict[str, Any]]
        読み方の設定. 画像と領域の組なら None
    """
    options = None if pair_of(data) else data.options

    return options


async def problem_place(stages: StageClient, problem: str) -> str:
    """
    問題の設定のファイルの場所を読む関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    problem: str
        問題の識別子

    Returns
    ----------
    place: str
        problem.yaml の場所

    Raises
    ----------
    StageError
        問題の設定の段階が答えない場合
    """
    owned = mapping(await stages.get("problem", f"/problems/{problem}/owned"))
    place = text(owned.get("problem_file"))
    if place is None:
        raise StageError("problem")

    return place


async def learned_source(
    stages: StageClient, problem: str
) -> Optional[dict[str, Any]]:
    """
    画像を塗り分ける問題の, 学習に使う画像と領域の場所と読み方を読む関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    problem: str
        問題の識別子

    Returns
    ----------
    source: Optional[dict[str, Any]]
        exported_pair の値

    Raises
    ----------
    StageError
        問題の設定の段階が答えない場合
    """
    place = await problem_place(stages, problem)
    source = await run_in_threadpool(exported_pair, place)

    return source


def recorded_data(problem_file: str) -> dict[str, Any]:
    """
    問題の設定のファイルから, 受け渡しの値の data のうち, データの場所と読み方と正解
    の列を読む関数

    問題の設定の段階は, 答えていない必須の問いが 1 つでもあれば, 受け渡しの値を返さ
    ない. 答える前でも, 入れたデータの場所はファイルに書いてある

    Parameters
    ----------
    problem_file: str
        problem.yaml の場所

    Returns
    ----------
    data: dict[str, Any]
        source, target, targets. 塗り分ける問題の source は exported_pair の値. 問題
        を読めなければ空
    """
    try:
        stages = build_stages(load_problem(problem_file))
    except Exception as error:
        # (手で直したファイルでは, 決まった例外にならない)
        LOGGER.warning("問題のデータの場所を読めません: %s", error)
        return {}
    data = {
        key: stages["data"].get(key) for key in ("source", "target", "targets")
    }
    if is_pair_problem({"handoff": stages}):
        data["source"] = exported_pair(problem_file)

    return data


async def read_problem(stages: StageClient, problem: str) -> dict[str, Any]:
    """
    問題の設定を読む関数. 画像を塗り分ける問題では, データの場所を, 学習に使う画像と
    領域のフォルダにして返す

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    problem: str
        問題の識別子

    Returns
    ----------
    view: dict[str, Any]
        問題の設定の段階の GET /problems/{識別子} の応答か, paired_view の値

    Raises
    ----------
    StageError
        問題の設定の段階が答えない場合
    """
    view = mapping(await stages.get("problem", f"/problems/{problem}"))
    if not is_pair_problem(view):
        return view
    paired = paired_view(view, await learned_source(stages, problem))

    return paired


async def read_recorded(stages: StageClient, problem: str) -> dict[str, Any]:
    """
    read_problem と同じに問題の設定を読み, 受け渡しの値が無ければ, データの場所と読み
    方をファイルに書いてあるもので補う関数

    Parameters
    ----------
    stages: StageClient
        段階の API を呼ぶもの
    problem: str
        問題の識別子

    Returns
    ----------
    view: dict[str, Any]
        read_problem の値. 補ったときの handoff は, recorded_data の値の data だけ. 段
        に分けた問題では補わない

    Raises
    ----------
    StageError
        問題の設定の段階が答えない場合
    """
    view = await read_problem(stages, problem)
    if mapping(view.get("handoff")) or dicts(view.get("parts")):
        return view
    place = await problem_place(stages, problem)
    data = await run_in_threadpool(recorded_data, place)

    return {**view, "handoff": {"data": data}}
