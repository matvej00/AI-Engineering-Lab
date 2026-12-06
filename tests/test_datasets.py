"""Тесты выбора набора данных (src/datasets.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src import datasets

CSV = "date,category,amount\n2026-01-01,еда,10.00\n"


def make_csv(directory: Path, name: str, content: str = CSV) -> Path:
    """Создать CSV-файл в каталоге."""
    path = directory / name
    path.write_text(content, encoding="utf-8")
    return path


def test_discover_finds_only_csv_sorted(tmp_path: Path) -> None:
    make_csv(tmp_path, "b.csv", CSV * 2)
    make_csv(tmp_path, "a.csv")
    (tmp_path / "notes.txt").write_text("не набор", encoding="utf-8")
    (tmp_path / "nested").mkdir()

    assert list(datasets.discover(tmp_path)) == ["a", "b"]


def test_discover_missing_directory_returns_empty(tmp_path: Path) -> None:
    assert datasets.discover(tmp_path / "нет-такого") == {}


def test_resolve_by_name(tmp_path: Path) -> None:
    expected = make_csv(tmp_path, "vacation.csv")
    assert datasets.resolve("vacation", tmp_path) == expected


def test_resolve_by_existing_path(tmp_path: Path) -> None:
    path = make_csv(tmp_path, "my.csv")
    assert datasets.resolve(str(path), tmp_path) == Path(str(path))


def test_resolve_unknown_lists_available(tmp_path: Path) -> None:
    make_csv(tmp_path, "vacation.csv")
    with pytest.raises(ValueError, match="vacation"):
        datasets.resolve("nope", tmp_path)


def test_count_rows_skips_header(tmp_path: Path) -> None:
    path = make_csv(tmp_path, "a.csv", CSV + "2026-01-02,транспорт,5.00\n")
    assert datasets.count_rows(path) == 2


def test_count_rows_returns_none_for_broken_file(tmp_path: Path) -> None:
    path = tmp_path / "broken.csv"
    path.write_bytes(b"\xff\xfe\x00bad")
    assert datasets.count_rows(path) is None


def test_listing_contains_names_and_counts(tmp_path: Path) -> None:
    make_csv(tmp_path, "vacation.csv")
    lines = datasets.listing(datasets.discover(tmp_path))
    text = "\n".join(lines)
    assert "Доступные наборы данных" in text
    assert "vacation" in text
    assert "1 трат" in text


def test_listing_without_datasets(tmp_path: Path) -> None:
    assert datasets.listing({}) == ["В каталоге data/ нет CSV-файлов."]


def test_choose_by_number() -> None:
    answers = iter(["2"])
    chosen = datasets.choose(
        {"a": Path("a"), "b": Path("b")}, ask=lambda _: next(answers)
    )
    assert chosen == Path("b")


def test_choose_retries_after_invalid_input() -> None:
    answers = iter(["99", "x", "1"])
    echoed: list[str] = []
    chosen = datasets.choose(
        {"a": Path("a"), "b": Path("b")},
        ask=lambda _: next(answers),
        echo=echoed.append,
    )
    assert chosen == Path("a")
    assert len(echoed) == 2


def test_choose_cancel() -> None:
    assert datasets.choose({"a": Path("a")}, ask=lambda _: "q") is None


def test_choose_empty_catalog() -> None:
    assert datasets.choose({}, ask=lambda _: "1") is None


def test_repository_has_demo_datasets() -> None:
    names = set(datasets.discover())
    expected = {
        "expenses",
        "vacation",
        "study",
        "family",
        "freelance",
        "moving",
    }
    assert expected <= names
