"""Функциональные тесты ExpenseLens.

Проверяются разбор CSV, валидация данных, расчёт сводки, генерация
артефактов, экранирование HTML и работа CLI.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src import expenses
from src.expenses import build_report, load_expenses, render_dashboard, summarize

CSV_OK = (
    "date,category,amount,description\n"
    "2026-01-05,продукты,1500.50,пятёрочка\n"
    "2026-01-12,транспорт,320,метро\n"
    "2026-02-03,продукты,2100,ашан\n"
)


def write_csv(tmp_path: Path, content: str = CSV_OK) -> Path:
    """Создать CSV-файл с заданным содержимым."""
    source = tmp_path / "expenses.csv"
    source.write_text(content, encoding="utf-8")
    return source


def test_load_expenses_parses_rows(tmp_path: Path) -> None:
    records = load_expenses(write_csv(tmp_path))
    assert len(records) == 3
    assert records[0].category == "продукты"
    assert records[0].amount == 1500.50
    assert records[0].date.isoformat() == "2026-01-05"
    assert records[2].description == "ашан"


def test_load_expenses_accepts_comma_decimal_separator(tmp_path: Path) -> None:
    source = write_csv(
        tmp_path, 'date,category,amount\n2026-01-05,продукты,"1500,50"\n'
    )
    records = load_expenses(source)
    assert records[0].amount == 1500.50


def test_summarize_computes_totals_and_splits(tmp_path: Path) -> None:
    summary = summarize(load_expenses(write_csv(tmp_path)))
    assert summary["count"] == 3
    assert summary["total"] == 3920.50
    assert summary["average"] == 1306.83
    assert summary["by_category"] == {"продукты": 3600.50, "транспорт": 320.0}
    assert summary["by_month"] == {"2026-01": 1820.50, "2026-02": 2100.0}
    assert summary["period"] == {"from": "2026-01-05", "to": "2026-02-03"}
    assert summary["top_expense"] == {
        "date": "2026-02-03",
        "category": "продукты",
        "amount": 2100.0,
        "description": "ашан",
    }


def test_categories_are_sorted_by_amount(tmp_path: Path) -> None:
    summary = summarize(load_expenses(write_csv(tmp_path)))
    assert list(summary["by_category"]) == ["продукты", "транспорт"]


def test_summary_is_internally_consistent(tmp_path: Path) -> None:
    summary = summarize(load_expenses(write_csv(tmp_path)))
    assert round(sum(summary["by_category"].values()), 2) == summary["total"]
    assert round(sum(summary["by_month"].values()), 2) == summary["total"]


def test_build_report_writes_all_artifacts(tmp_path: Path) -> None:
    output = tmp_path / "dist"
    build_report(write_csv(tmp_path), output)
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["project"] == "expense-lens"
    assert manifest["count"] == 3
    assert manifest["total"] == 3920.50
    assert sorted(manifest["files"]) == [
        "dashboard.html",
        "report.md",
        "summary.json",
    ]
    for name in manifest["files"]:
        assert (output / name).is_file()


def test_report_contains_totals_and_shares(tmp_path: Path) -> None:
    output = tmp_path / "dist"
    build_report(write_csv(tmp_path), output)
    report = (output / "report.md").read_text(encoding="utf-8")
    assert "# Отчёт о расходах" in report
    assert "Всего потрачено: **3920.50**" in report
    assert "| продукты | 3600.50 | 91.8% |" in report
    assert "| транспорт | 320.00 | 8.2% |" in report


def test_dashboard_escapes_user_data(tmp_path: Path) -> None:
    source = write_csv(
        tmp_path,
        "date,category,amount,description\n"
        "2026-01-05,<b>еда</b>,10.00,<script>alert(1)</script>\n",
    )
    output = tmp_path / "dist"
    build_report(source, output)
    dashboard = (output / "dashboard.html").read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in dashboard
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in dashboard
    assert "<b>еда</b>" not in dashboard
    assert "&lt;b&gt;еда&lt;/b&gt;" in dashboard


def test_render_dashboard_contains_total(tmp_path: Path) -> None:
    summary = summarize(load_expenses(write_csv(tmp_path)))
    summary["source"] = "expenses.csv"
    dashboard = render_dashboard(summary)
    assert "3920.50" in dashboard
    assert "ExpenseLens" in dashboard
    assert "<select" not in dashboard


def test_dashboard_has_dataset_switcher(tmp_path: Path) -> None:
    summary = summarize(load_expenses(write_csv(tmp_path)))
    summary["source"] = "expenses.csv"
    dashboard = render_dashboard(
        summary, datasets=["expenses", "vacation"], current="expenses"
    )
    assert "<select" in dashboard
    assert '<option value="vacation.html">vacation</option>' in dashboard
    assert '<option value="expenses.html" selected>expenses</option>' in dashboard


def test_rejects_missing_columns(tmp_path: Path) -> None:
    source = write_csv(tmp_path, "date,category\n2026-01-05,еда\n")
    with pytest.raises(ValueError, match="нет обязательных столбцов"):
        load_expenses(source)


def test_rejects_bad_date(tmp_path: Path) -> None:
    source = write_csv(tmp_path, "date,category,amount\n05.01.2026,еда,100\n")
    with pytest.raises(ValueError, match="не в формате"):
        load_expenses(source)


def test_rejects_non_numeric_amount(tmp_path: Path) -> None:
    source = write_csv(tmp_path, "date,category,amount\n2026-01-05,еда,много\n")
    with pytest.raises(ValueError, match="не является числом"):
        load_expenses(source)


def test_rejects_non_positive_amount(tmp_path: Path) -> None:
    source = write_csv(tmp_path, "date,category,amount\n2026-01-05,еда,-10\n")
    with pytest.raises(ValueError, match="больше нуля"):
        load_expenses(source)


def test_rejects_empty_category(tmp_path: Path) -> None:
    source = write_csv(tmp_path, "date,category,amount\n2026-01-05,   ,10\n")
    with pytest.raises(ValueError, match="пустая категория"):
        load_expenses(source)


def test_rejects_empty_file(tmp_path: Path) -> None:
    source = write_csv(tmp_path, "date,category,amount\n")
    with pytest.raises(ValueError, match="не содержит"):
        load_expenses(source)


def test_cli_builds_report(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    output = tmp_path / "dist"
    code = expenses.main(["--input", str(write_csv(tmp_path)), "--output", str(output)])
    assert code == 0
    assert (output / "summary.json").is_file()
    assert "Готово" in capsys.readouterr().out


def test_cli_returns_error_for_invalid_data(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    source = write_csv(tmp_path, "date,category,amount\n2026-13-01,еда,100\n")
    code = expenses.main(["--input", str(source), "--output", str(tmp_path / "dist")])
    assert code == 1
    assert "Ошибка" in capsys.readouterr().err


def test_cli_lists_datasets(capsys: pytest.CaptureFixture) -> None:
    code = expenses.main(["--list"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Доступные наборы данных" in out
    assert "vacation" in out
    assert "expenses" in out


def test_cli_uses_named_dataset(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    output = tmp_path / "vacation"
    code = expenses.main(["--dataset", "vacation", "--output", str(output)])
    assert code == 0
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert summary["source"] == "vacation.csv"
    assert summary["total"] == 55700.50
    assert "набор vacation" in capsys.readouterr().out


def test_cli_unknown_dataset_suggests_existing(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    code = expenses.main(["--dataset", "nope", "--output", str(tmp_path / "out")])
    assert code == 1
    error = capsys.readouterr().err
    assert "не найден" in error
    assert "vacation" in error


def test_cli_without_arguments_prints_catalog(
    capsys: pytest.CaptureFixture,
) -> None:
    code = expenses.main([])
    assert code == 2
    captured = capsys.readouterr()
    assert "Доступные наборы данных" in captured.out
    assert "--dataset" in captured.err
