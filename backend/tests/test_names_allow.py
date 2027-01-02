import json
import re
from pathlib import Path

import pytest
from ml_eda.names import KIND_NAMES as DATA_KIND_NAMES
from ml_eda.names import STEP_NAMES, UNIT_NAMES
from ml_eda.segments import unseen_labels
from ml_inference.names import FORM_NAMES, OWN_BUNDLE_KIND_NAMES, SPLIT_NAMES
from ml_modelcontrol.templates import ARG_NAMES
from ml_quest.verdict import KIND_NAMES

# ML-Studio のルート
ROOT = Path(__file__).resolve().parents[2]

# 段階の名前の正
STAGE_NAMES: dict[str, str] = json.loads(
    (ROOT / "parts" / "stage-names.json").read_text(encoding="utf-8")
)["stages"]

# 許可の一覧 (scripts/names_allow.txt) の「依存の向きで import できない写し」の
# うち, 持ち主のリポジトリのテストで確かめていない組と, その持ち主の値. 各
# リポジトリは依存の向きで持ち主を import できないが, ML-Studio は 5 つの
# アプリと全てのライブラリを持つので, ここで同じ値かを確かめる
COPIES: dict[tuple[str, str], str] = {
    (
        "ML-Provide/ML-Inference/src/ml_inference/baseline.py",
        "今のやり方",
    ): KIND_NAMES["current"],
    (
        "ML-Provide/ML-Inference/src/ml_inference/decision.py",
        "今のやり方",
    ): KIND_NAMES["current"],
    (
        "ML-Provide/frontend/src/lib/headings.ts",
        "今のやり方",
    ): KIND_NAMES["current"],
    (
        "ML-Fathom/ML-Quest/src/ml_quest/contract.py",
        "条件の次元",
    ): ARG_NAMES["condition"],
    (
        "ML-Fathom/ML-Quest/src/ml_quest/compose_public.py",
        "RGB への変換",
    ): STEP_NAMES["rgb"],
    (
        "ML-Fathom/frontend/src/features/source/ItemPreviewCard.tsx",
        "学習済みのモデル",
    ): OWN_BUNDLE_KIND_NAMES["ready"],
    (
        "ML-Fathom/frontend/src/features/source/ModelHintsView.tsx",
        "学習済みのモデル",
    ): OWN_BUNDLE_KIND_NAMES["ready"],
    (
        "ML-CreateArchitecture/backend/src/ml_createarchitecture/project.py",
        "ベクトル",
    ): FORM_NAMES["vector"],
    (
        "ML-Fathom/ML-Quest/src/ml_quest/bridge.py",
        "グラフ",
    ): UNIT_NAMES["graph"],
    (
        "ML-Fathom/ML-Quest/src/ml_quest/compose_names.py",
        "グラフ",
    ): UNIT_NAMES["graph"],
    (
        "ML-Fathom/ML-Quest/src/ml_quest/reduction_values.py",
        "グラフ",
    ): DATA_KIND_NAMES["graph"],
    (
        "ML-Fathom/ML-Quest/src/ml_quest/compose_skeleton.py",
        "データの分析",
    ): STAGE_NAMES["data"],
    (
        "ML-Fathom/ML-Quest/src/ml_quest/compose_skeleton.py",
        "モデルの作成・選定",
    ): STAGE_NAMES["model"],
    (
        "ML-Fathom/ML-Quest/src/ml_quest/compose_skeleton.py",
        "学習・評価",
    ): STAGE_NAMES["train"],
    (
        "ML-Fathom/ML-Quest/src/ml_quest/given_split.py",
        "学習用",
    ): SPLIT_NAMES["train"],
    (
        "ML-Fathom/ML-Quest/src/ml_quest/given_split.py",
        "検証用",
    ): SPLIT_NAMES["valid"],
    (
        "ML-Fathom/ML-Quest/src/ml_quest/given_split.py",
        "テスト用",
    ): SPLIT_NAMES["test"],
    (
        "ML-Fathom/ML-EDA/src/ml_eda/graphset.py",
        "学習用",
    ): SPLIT_NAMES["train"],
    (
        "ML-Fathom/ML-EDA/src/ml_eda/graphset.py",
        "検証用",
    ): SPLIT_NAMES["valid"],
    (
        "ML-Fathom/ML-EDA/src/ml_eda/graphset.py",
        "テスト用",
    ): SPLIT_NAMES["test"],
    (
        "ML-Fathom/frontend/src/lib/givenSplit.ts",
        "学習用",
    ): SPLIT_NAMES["train"],
    (
        "ML-Fathom/frontend/src/lib/givenSplit.ts",
        "検証用",
    ): SPLIT_NAMES["valid"],
    (
        "ML-Fathom/frontend/src/lib/givenSplit.ts",
        "テスト用",
    ): SPLIT_NAMES["test"],
}


def allowed_pairs() -> set[tuple[str, str]]:
    """
    許可の一覧の (ファイル, 値) の組を読む関数

    Parameters
    ----------
    None

    Returns
    ----------
    pairs: set[tuple[str, str]]
        許可の一覧に書いた (ファイル, 値) の組 (# で始まる行と空の行は
        読まない)
    """
    path = ROOT / "scripts" / "names_allow.txt"
    pairs: set[tuple[str, str]] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        place, value, _ = line.split(": ", 2)
        pairs.add((place, value))

    return pairs


@pytest.mark.parametrize(("pair", "owner"), list(COPIES.items()))
def test_allowed_copy_matches_owner(pair: tuple[str, str], owner: str) -> None:
    """
    依存の向きで import できない写しが, 持ち主の値と同じことを確かめる関数

    許可の一覧に書いてあり, 写した側のファイルに今もその値があることも
    確かめる (一覧とこのテストの組がずれないように)

    Parameters
    ----------
    pair: tuple[str, str]
        写したファイル (ML-Studio のルートからのパス) と値
    owner: str
        持ち主の表の値

    Returns
    ----------
    None
    """
    place, value = pair
    assert value == owner
    assert pair in allowed_pairs()
    assert value in (ROOT / place).read_text(encoding="utf-8")


def test_e2e_head_rival_matches_owner() -> None:
    """
    E2E テストが判定と結論の文で探す, 頭だけ学習したモデルの呼び方
    (frontend/e2e/problems.ts の HEAD_RIVAL) が, ML-Quest の KIND_NAMES の
    head と同じことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    problems = ROOT / "frontend" / "e2e" / "problems.ts"
    found = re.search(
        r"^export const HEAD_RIVAL = '([^']+)'$",
        problems.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert found is not None
    assert found.group(1) == KIND_NAMES["head"]


def test_eda_unseen_labels_split_names() -> None:
    """
    ML-EDA の区間の正解の手順が, 検証用とテスト用の分割に学習用に無い区間の
    種類があると止めるときの文 (ml_eda.segments の unseen_labels) が, 分割を
    ML-Inference の SPLIT_NAMES の valid と test の名前で呼ぶことを確かめる
    関数

    ML-EDA は ML-Inference に依存できないので, 名前を写している. 許可の
    一覧にその写しが書いてあることも確かめる

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    found = {
        "train": [[(0.0, 0.5, "low")]],
        "valid": [[(0.0, 0.5, "mid")]],
        "test": [[(0.1, 0.4, "high")]],
    }
    message = unseen_labels(found, ["low"])
    assert message is not None
    assert f"{SPLIT_NAMES['valid']}: mid" in message
    assert f"{SPLIT_NAMES['test']}: high" in message
    place = "ML-Fathom/ML-EDA/src/ml_eda/segments.py"
    for split in ("valid", "test"):
        assert (place, SPLIT_NAMES[split]) in allowed_pairs()
