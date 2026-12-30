"""
フォルダで持ち込んだデータの中身を見分けるモジュール

画像や音声の課題では, 問題のデータも取り分けたデータもフォルダになる. フォルダの
中身は, 中のファイルの名前と中身から決まる 1 つの値で見分ける. 1 万枚の画像を画面を
開くたびに読むと待たされるので, 1 度読んだファイルは大きさと更新時刻が同じなら読み
直さない

名前が「.」で始まるものは, フォルダを開いただけで足されることがあり, 学習にも使わ
れないので見ない
"""

import hashlib
import os
import shutil
import threading
from collections import OrderedDict
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import NamedTuple, Optional

import yaml
from ml_inference.learned import DIGEST_BYTES, original_inputs, read_learned
from ml_inference.side_rules import GROUP_SPLITS

# 同時に読むファイルの数
READERS = 8

# 中身の値を覚えておくファイルの数. 1 件が 200 バイトほどなので 100 MB に収まる
REMEMBERED_FILES = 500_000

# フォルダの直下に置く, 正解や説明の表の拡張子. 取り分けたそれぞれの側には, その側の
# 行だけを書いた表が置かれるので, 件としては比べない
TABLE_SUFFIXES = frozenset(
    (".csv", ".tsv", ".json", ".jsonl", ".parquet", ".xlsx", ".xls")
)

# データセットの説明のファイルと, その作り方のファイル
DATASET_FILE = "dataset.yaml"
RECIPE_FILE = "recipe.yaml"

# 同じ更新時刻とみなす差 (秒). 時刻を細かく残せないディスクに写すとずれるため
TIME_GAP = 2.0


# 読み直さなくてよいファイルかを見分ける値. ハードリンクは同じ中身なので, 場所では
# なく番号で見分ける
class FileKey(NamedTuple):
    device: int
    inode: int
    size: int
    modified: int


# 読んだファイルの中身の sha256 を覚えておくもの
class Remembered:
    def __init__(self, limit: int = REMEMBERED_FILES):
        self.limit = limit
        self.lock = threading.Lock()
        self.digests: OrderedDict[FileKey, str] = OrderedDict()

    def find(self, key: FileKey) -> Optional[str]:
        """
        覚えている中身の値を返す関数

        Parameters
        ----------
        key: FileKey
            ファイルを見分ける値

        Returns
        ----------
        digest: Optional[str]
            sha256 の 16 進の文字列. 覚えていなければ None
        """
        with self.lock:
            digest = self.digests.get(key)
            if digest is not None:
                self.digests.move_to_end(key)

        return digest

    def keep(self, key: FileKey, digest: str) -> None:
        """
        読んだ中身の値を覚える関数. 上限を超えたら, 長く使っていないものから忘れる

        Parameters
        ----------
        key: FileKey
            ファイルを見分ける値
        digest: str
            sha256 の 16 進の文字列

        Returns
        ----------
        None
        """
        with self.lock:
            self.digests[key] = digest
            self.digests.move_to_end(key)
            while len(self.digests) > self.limit:
                self.digests.popitem(last=False)


REMEMBERED = Remembered()


# フォルダの中のファイルの, 場所と見分ける値
class Entry(NamedTuple):
    path: Path
    key: FileKey


def is_folder(source: str) -> bool:
    """
    データの場所がフォルダかを返す関数

    Parameters
    ----------
    source: str
        データの場所

    Returns
    ----------
    folder: bool
        フォルダがあれば True. 消えていれば False
    """
    try:
        folder = Path(source).expanduser().is_dir()
    except (OSError, ValueError):
        return False

    return folder


def read_digest(entry: Entry) -> str:
    """
    ファイルの中身の sha256 を返す関数. 前に読んだときのままなら読み直さない

    Parameters
    ----------
    entry: Entry
        ファイル

    Returns
    ----------
    digest: str
        16 進の文字列

    Raises
    ----------
    OSError
        読めない場合
    """
    digest = REMEMBERED.find(entry.key)
    if digest is None:
        with entry.path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        REMEMBERED.keep(entry.key, digest)

    return digest


def raise_error(error: OSError) -> None:
    """
    読めないフォルダを, 中身が無いものとして飛ばさずにエラーにする関数

    Parameters
    ----------
    error: OSError
        os.walk が受け取ったエラー

    Returns
    ----------
    None

    Raises
    ----------
    OSError
        受け取ったエラー
    """
    raise error


# たどったフォルダの, 場所と, 中のファイルの名前と, 前にたどったフォルダを指していて入
# らなかったフォルダの名前
class Visited(NamedTuple):
    place: Path
    names: list[str]
    repeated: list[str]


def walk_folders(folder: Path) -> Iterator[Visited]:
    """
    フォルダの中のフォルダを, 1 度ずつたどる関数

    データの分析の段階の読み込みも, 問題の設定の段階が問題に入れる写しも, リンクの先の
    フォルダに入る. 入らないと, リンクの先にある評価用のファイルを見落とす. リンクが輪
    になっていても終わるように, 読み込みと同じく, 実体が同じフォルダには 1 度だけ入る

    Parameters
    ----------
    folder: Path
        フォルダ

    Yields
    ----------
    visited: Visited
        名前が「.」で始まるものを除いた, 1 つのフォルダの中身

    Raises
    ----------
    OSError
        読めないフォルダがある場合
    """
    stat = folder.stat()
    seen = {(stat.st_dev, stat.st_ino)}
    for place, folders, names in os.walk(
        folder, onerror=raise_error, followlinks=True
    ):
        inside: list[str] = []
        repeated: list[str] = []
        # (同じフォルダを 2 つの名前が指すとき, いつも同じほうに入るように並べる)
        for name in sorted(folders):
            if name.startswith("."):
                continue
            stat = Path(place, name).stat()
            key = (stat.st_dev, stat.st_ino)
            (repeated if key in seen else inside).append(name)
            seen.add(key)
        folders[:] = inside
        files = [name for name in names if not name.startswith(".")]
        yield Visited(Path(place), files, repeated)


def find_repeated(folder: Path) -> Optional[str]:
    """
    フォルダの中から, 同じフォルダを 2 度目に指しているリンクを探す関数

    読み込みは 1 度だけ読むのに, 問題に入れる写しは 2 度写すので, 件の数がそろわない

    Parameters
    ----------
    folder: Path
        フォルダ

    Returns
    ----------
    name: Optional[str]
        フォルダからの場所. 無いか, 読めなければ None
    """
    try:
        name = next(
            (
                (place / name).relative_to(folder).as_posix()
                for place, _, repeated in walk_folders(folder)
                for name in repeated
            ),
            None,
        )
    except OSError:
        return None

    return name


def list_entries(folder: Path) -> dict[str, Entry]:
    """
    フォルダの中のファイルを並べる関数

    Parameters
    ----------
    folder: Path
        フォルダ

    Returns
    ----------
    entries: dict[str, Entry]
        フォルダからの場所 (「/」で区切ったもの) からファイルへの表

    Raises
    ----------
    OSError
        読めないフォルダかファイルがある場合
    """
    entries = {}
    for place, names, _ in walk_folders(folder):
        for name in names:
            path = place / name
            if not path.is_file():
                continue
            stat = path.stat()
            key = FileKey(
                stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns
            )
            entries[path.relative_to(folder).as_posix()] = Entry(path, key)

    return entries


def folder_contents(folder: Path) -> dict[str, str]:
    """
    フォルダの中のファイルの中身の値を求める関数

    Parameters
    ----------
    folder: Path
        フォルダ

    Returns
    ----------
    contents: dict[str, str]
        フォルダからの場所から, 中身の sha256 への表 (場所の順)

    Raises
    ----------
    OSError
        読めないフォルダかファイルがある場合
    """
    entries = list_entries(folder)
    names = sorted(entries)
    with ThreadPoolExecutor(READERS) as readers:
        digests = readers.map(read_digest, [entries[name] for name in names])
        contents = dict(zip(names, digests, strict=True))

    return contents


def contents_digest(contents: Mapping[str, str]) -> Optional[str]:
    """
    フォルダの中身を 1 つの値にする関数

    Parameters
    ----------
    contents: Mapping[str, str]
        folder_contents の値

    Returns
    ----------
    digest: Optional[str]
        ファイルの場所と中身から決まる 16 進の文字列. フォルダの名前では変わら
        ない. ファイルが 1 つも無ければ None
    """
    if not contents:
        return None
    hasher = hashlib.sha256()
    for name, digest in contents.items():
        # (ファイルの名前に入らない文字で区切る)
        hasher.update(f"{name}\0{digest}\0".encode("utf-8", "surrogateescape"))

    return hasher.hexdigest()


def folder_digest(folder: Path) -> Optional[str]:
    """
    フォルダの中身を見分ける値を求める関数

    Parameters
    ----------
    folder: Path
        フォルダ

    Returns
    ----------
    digest: Optional[str]
        contents_digest の値. 読めなければ None
    """
    try:
        digest = contents_digest(folder_contents(folder))
    except (OSError, ValueError):
        return None

    return digest


def is_root_table(name: str) -> bool:
    """
    フォルダの直下に置いた, 正解や説明の表かを返す関数

    Parameters
    ----------
    name: str
        フォルダからの場所

    Returns
    ----------
    table: bool
        直下の表のファイルなら True
    """
    table = "/" not in name and Path(name).suffix.lower() in TABLE_SUFFIXES

    return table


def item_digests(contents: Mapping[str, str]) -> set[str]:
    """
    件のファイルの中身の値を集める関数

    Parameters
    ----------
    contents: Mapping[str, str]
        folder_contents の値

    Returns
    ----------
    digests: set[str]
        直下の表を除いた, 中身の値
    """
    digests = {
        digest for name, digest in contents.items() if not is_root_table(name)
    }

    return digests


def link_file(source: Path, path: Path) -> None:
    """
    ファイルを新しい場所に置く関数

    画像が多くてもディスクを使わないように, ハードリンクで置く. できない場所では
    コピーする

    Parameters
    ----------
    source: Path
        元のファイル. リンクなら, 先の中身を置く
    path: Path
        置く先 (まだ無いもの)

    Returns
    ----------
    None

    Raises
    ----------
    OSError
        読めないか, 書けない場合
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    real = source.resolve()
    try:
        os.link(real, path)
    except OSError:
        shutil.copy2(real, path)


def link_files(
    folder: Path, target: Path, dropped: frozenset[str] = frozenset()
) -> int:
    """
    フォルダのファイルを, 同じ並びのまま新しいフォルダに置く関数

    Parameters
    ----------
    folder: Path
        元のフォルダ
    target: Path
        置く先のフォルダ (まだ無いもの)
    dropped: frozenset[str] = frozenset()
        置かないファイルの, 中身の値

    Returns
    ----------
    count: int
        置いたファイルの数

    Raises
    ----------
    OSError
        読めないか, 書けない場合
    """
    count = 0
    target.mkdir(parents=True)
    for name, digest in folder_contents(folder).items():
        if digest in dropped:
            continue
        link_file(folder / name, target / name)
        count += 1

    return count


def changed_times(folder: Path) -> list[float]:
    """
    データセットに書かれる, フォルダの更新時刻になりうる時刻を返す関数

    Parameters
    ----------
    folder: Path
        フォルダ

    Returns
    ----------
    times: list[float]
        フォルダの更新時刻と, 直下の表のほうが新しければその時刻

    Raises
    ----------
    OSError
        読めない場合
    """
    changed = folder.stat().st_mtime
    tables = [
        path.stat().st_mtime
        for path in folder.iterdir()
        if is_root_table(path.name)
    ]
    times = [max(changed, item) for item in (changed, *tables)]

    return times


def is_stale(folder: Path, limit: float) -> bool:
    """
    フォルダの中に, 決まった時刻より後に足したか, 消したか, 直したものがあるかを返
    す関数

    問題の設定の段階がデータを写しても, 更新時刻は元のまま残る

    Parameters
    ----------
    folder: Path
        フォルダ
    limit: float
        時刻 (1970 年からの秒)

    Returns
    ----------
    stale: bool
        フォルダか中のファイルの更新時刻が, その時刻より後なら True

    Raises
    ----------
    OSError
        読めないフォルダかファイルがある場合
    """
    folders = {folder}
    for entry in list_entries(folder).values():
        if entry.key.modified / 1e9 > limit:
            return True
        place = entry.path.parent
        while place not in folders:
            folders.add(place)
            place = place.parent
    stale = any(place.stat().st_mtime > limit for place in folders)

    return stale


def keeps_groups(dataset: Path) -> Optional[bool]:
    """
    同じ人や物の行を同じ側に入れる分け方で, モデルを学習したかを返す関数

    Parameters
    ----------
    dataset: Path
        推論パッケージの中の, 学習に使ったデータセットのフォルダ

    Returns
    ----------
    keeps: Optional[bool]
        まとまりの列で分けていれば True. 分け方の記録を読めなければ None
    """
    try:
        recipe = yaml.safe_load((dataset / RECIPE_FILE).read_text("utf-8"))
        keeps = recipe["split"]["method"] in GROUP_SPLITS
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        return None

    return keeps


def is_trained_on(dataset: Path, folder: Path) -> Optional[bool]:
    """
    モデルの学習に使ったフォルダが, 今のフォルダのままかを返す関数

    学習に使った件の中身が記録してあれば, その全てが今のフォルダにあるかを見る. 前
    処理の後の値しか記録していないデータセットでは, フォルダの名前と更新時刻で見分ける

    Parameters
    ----------
    dataset: Path
        推論パッケージの中の, 学習に使ったデータセットのフォルダ
    folder: Path
        今のフォルダ

    Returns
    ----------
    trained: Optional[bool]
        替わっていれば False. 記録が無くて分からなければ None
    """
    try:
        info = yaml.safe_load((dataset / DATASET_FILE).read_text("utf-8"))
        learned = read_learned(dataset) or {}
        if learned and original_inputs(info) is not None:
            now = {
                bytes.fromhex(digest)[:DIGEST_BYTES]
                for digest in folder_contents(folder).values()
            }
            return all(items <= now for items in learned.values())
        source = info["source"]
        same = source["name"] == folder.name and any(
            abs(source["modified"] - item) < TIME_GAP
            for item in changed_times(folder)
        )
        written = datetime.fromisoformat(str(info["created_at"]))
        trained = same and not is_stale(folder, written.timestamp())
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        yaml.YAMLError,
    ):
        return None

    return trained
