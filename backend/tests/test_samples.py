import csv
from pathlib import Path

import pytest

from ml_studio.samples import default_dir, make_samples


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
