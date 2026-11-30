import csv
from pathlib import Path

import pytest

from ml_studio.samples import (
    EXAMPLE_DATA,
    MARKER,
    SamplesError,
    default_dir,
    make_samples,
    prepare_example,
)


def test_make_samples(tmp_path: Path) -> None:
    root = tmp_path / "samples"
    paths = make_samples(root)
    assert [p.name for p in paths] == ["churn.csv", "shapes", "coupons"]
    churn = (root / "churn.csv").read_text().splitlines()
    assert churn[0] == "member_id,plan,months,inquiries,monthly_fee,churned"
    assert len(churn) == 81
    for kind in ("circle", "square"):
        assert len(list((root / "shapes" / kind).glob("*.png"))) == 20
    assert sorted(p.name for p in (root / "shapes").iterdir()) == [
        "circle", "square"
    ]
    for name, rows in (("coupons", 600), ("coupons_trial", 400)):
        with (root / "coupons" / f"{name}.csv").open() as file:
            table = list(csv.reader(file))
        assert table[0] == [
            "customer_id", "age", "visits", "region", "coupon", "used",
            "purchased"
        ]
        assert len(table) == rows + 1
        assert {row[4] for row in table[1:]} == {"0", "1"}


def test_make_samples_twice_keeps_same_content(tmp_path: Path) -> None:
    make_samples(tmp_path)
    first = (tmp_path / "coupons" / "coupons.csv").read_text()
    make_samples(tmp_path)
    assert (tmp_path / "coupons" / "coupons.csv").read_text() == first


def test_default_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ML_STUDIO_HOME", str(tmp_path))
    assert default_dir() == tmp_path / "samples"
    monkeypatch.delenv("ML_STUDIO_HOME")
    assert default_dir() == Path.home() / ".ml-studio" / "samples"


def test_refuses_to_overwrite_users_files(tmp_path: Path) -> None:
    (tmp_path / "churn.csv").write_text("mine")
    (tmp_path / "coupons").mkdir()
    (tmp_path / "coupons" / "coupons.csv").write_text("mine")
    with pytest.raises(SamplesError, match="churn.csv, coupons"):
        make_samples(tmp_path)
    assert (tmp_path / "churn.csv").read_text() == "mine"
    assert (tmp_path / "coupons" / "coupons.csv").read_text() == "mine"
    assert not (tmp_path / MARKER).exists()


def test_refuses_users_images_folder(tmp_path: Path) -> None:
    (tmp_path / "shapes" / "circle").mkdir(parents=True)
    (tmp_path / "shapes" / "circle" / "mine.png").write_bytes(b"x")
    with pytest.raises(SamplesError, match="shapes"):
        make_samples(tmp_path)
    assert not (tmp_path / "shapes" / "square").exists()


def test_remake_keeps_users_extra_images(tmp_path: Path) -> None:
    make_samples(tmp_path)
    assert (tmp_path / MARKER).exists()
    extra = tmp_path / "shapes" / "circle" / "mine.png"
    extra.write_bytes(b"x")
    (tmp_path / "shapes" / "circle" / "19.png").write_bytes(b"old")
    make_samples(tmp_path)
    assert extra.read_bytes() == b"x"
    assert (tmp_path / "shapes" / "circle" / "19.png").read_bytes() != b"old"
    assert len(list((tmp_path / "shapes" / "circle").glob("[0-9][0-9].png"))) == 20


def test_empty_existing_dir_is_fine(tmp_path: Path) -> None:
    (tmp_path / "other.txt").write_text("x")
    make_samples(tmp_path)
    assert (tmp_path / "churn.csv").exists()


def test_prepare_example(tmp_path: Path) -> None:
    root = tmp_path / "samples"
    assert prepare_example("解約の引き止め", root) == root / "churn.csv"
    assert (root / "churn.csv").is_file()
    assert (root / MARKER).exists()
    assert prepare_example("図形の写真の仕分け (自前の学習)", root) == (
        root / "shapes"
    )
    path = prepare_example("クーポンを配る相手 (効果の見積もり)", root)
    assert path == root / "coupons" / "coupons.csv"
    for relative in EXAMPLE_DATA.values():
        assert (root / relative).exists()


def test_prepare_example_without_data(tmp_path: Path) -> None:
    # 当てるデータが無い見本は何も作らずに None
    root = tmp_path / "samples"
    assert prepare_example("写真の仕分け (既製のモデル)", root) is None
    assert prepare_example("知らない見本", root) is None
    assert not root.exists()


def test_prepare_example_default_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ML_STUDIO_HOME", str(tmp_path))
    path = prepare_example("解約の引き止め")
    assert path == (tmp_path / "samples" / "churn.csv").resolve()


def test_prepare_example_refuses_users_files(tmp_path: Path) -> None:
    (tmp_path / "churn.csv").write_text("mine")
    with pytest.raises(SamplesError) as caught:
        prepare_example("解約の引き止め", tmp_path)
    assert caught.value.found == ["churn.csv"]
    assert (tmp_path / "churn.csv").read_text() == "mine"
