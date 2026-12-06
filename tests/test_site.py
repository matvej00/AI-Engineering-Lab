"""Тесты сборки сайта со всеми наборами (src/site.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src import site

CSV_A = (
    "date,category,amount,description\n"
    "2026-01-05,еда,1500.50,магазин\n"
    "2026-01-12,транспорт,320.00,метро\n"
)
CSV_B = "date,category,amount,description\n2026-02-01,отель,2000.00,ночь в гостинице\n"


def make_data(tmp_path: Path) -> Path:
    """Создать каталог с двумя наборами."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "a.csv").write_text(CSV_A, encoding="utf-8")
    (data / "b.csv").write_text(CSV_B, encoding="utf-8")
    return data


def test_build_site_creates_page_per_dataset(tmp_path: Path) -> None:
    pages = site.build_site(make_data(tmp_path), tmp_path / "site")
    names = {page.name for page in pages}
    assert names == {"a.html", "b.html", "index.html"}
    for page in pages:
        assert page.is_file()
        assert "<select" in page.read_text(encoding="utf-8")


def test_each_page_has_all_options(tmp_path: Path) -> None:
    site.build_site(make_data(tmp_path), tmp_path / "site")
    page = (tmp_path / "site" / "b.html").read_text(encoding="utf-8")
    assert 'value="a.html"' in page
    assert 'value="b.html"' in page
    assert "1500.50" not in page  # на странице b нет данных набора a
    assert "2000.00" in page


def test_current_dataset_is_selected(tmp_path: Path) -> None:
    site.build_site(make_data(tmp_path), tmp_path / "site")
    page = (tmp_path / "site" / "a.html").read_text(encoding="utf-8")
    assert '<option value="a.html" selected>' in page
    assert '<option value="b.html">' in page


def test_index_is_default_dataset_page(tmp_path: Path) -> None:
    site.build_site(make_data(tmp_path), tmp_path / "site")
    index = (tmp_path / "site" / "index.html").read_text(encoding="utf-8")
    first = (tmp_path / "site" / "a.html").read_text(encoding="utf-8")
    assert index == first


def test_repository_datasets_are_all_on_site(tmp_path: Path) -> None:
    pages = site.build_site(Path("data"), tmp_path / "site")
    names = {page.name for page in pages}
    assert {
        "expenses.html",
        "vacation.html",
        "study.html",
        "family.html",
        "freelance.html",
        "moving.html",
        "index.html",
    } <= names
    index = (tmp_path / "site" / "index.html").read_text(encoding="utf-8")
    for dataset in ("expenses", "vacation", "study", "family", "freelance", "moving"):
        assert f'value="{dataset}.html"' in index


def test_site_escapes_descriptions(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "x.csv").write_text(
        "date,category,amount,description\n"
        "2026-01-05,еда,10.00,<script>alert(1)</script>\n",
        encoding="utf-8",
    )
    site.build_site(data, tmp_path / "site")
    page = (tmp_path / "site" / "x.html").read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_empty_directory_raises(tmp_path: Path) -> None:
    empty = tmp_path / "data"
    empty.mkdir()
    with pytest.raises(ValueError, match="нет CSV-наборов"):
        site.build_site(empty, tmp_path / "site")


def test_cli_builds_site(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    code = site.main(
        ["--data", str(make_data(tmp_path)), "--output", str(tmp_path / "site")]
    )
    assert code == 0
    assert (tmp_path / "site" / "index.html").is_file()
    assert "Собрано страниц: 3" in capsys.readouterr().out


def test_cli_reports_missing_data(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    code = site.main(
        ["--data", str(tmp_path / "nope"), "--output", str(tmp_path / "site")]
    )
    assert code == 1
    assert "нет CSV-наборов" in capsys.readouterr().err
