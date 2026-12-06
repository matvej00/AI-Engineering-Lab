"""ExpenseLens — анализ личных расходов из CSV-файла.

На входе — CSV со столбцами date,category,amount,description. Программа
проверяет данные и собирает четыре артефакта в каталоге отчёта:

* ``summary.json`` — машинная сводка (итоги по категориям и месяцам);
* ``report.md`` — отчёт для человека;
* ``dashboard.html`` — автономная страница с диаграммами;
* ``manifest.json`` — опись созданных файлов.

Запуск::

    python -m src.expenses --input data/expenses.csv --output dist
    python -m src.expenses --dataset vacation
    python -m src.expenses --list
    python -m src.expenses            # интерактивный выбор набора из data/
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from src.datasets import choose, discover, listing, resolve

REQUIRED_COLUMNS = ("date", "category", "amount")
PROJECT_NAME = "expense-lens"


@dataclass(frozen=True, slots=True)
class Expense:
    """Одна запись о трате."""

    date: date
    category: str
    amount: float
    description: str = ""


def load_expenses(source: Path) -> list[Expense]:
    """Прочитать CSV, проверить каждую строку и вернуть записи о тратах.

    Проверяются: наличие обязательных столбцов, ISO-дата, положительная
    сумма и непустая категория. При нарушении поднимается ``ValueError``
    с номером строки, чтобы ошибку было просто найти.
    """
    with source.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames or []
        missing = [name for name in REQUIRED_COLUMNS if name not in columns]
        if missing:
            raise ValueError(
                f"В {source.name} нет обязательных столбцов {missing}; "
                f"найдены: {columns}"
            )
        rows = list(reader)

    if not rows:
        raise ValueError(f"Файл {source.name} не содержит ни одной записи")

    expenses: list[Expense] = []
    for number, row in enumerate(rows, start=2):
        raw_date = (row.get("date") or "").strip()
        try:
            day = date.fromisoformat(raw_date)
        except ValueError:
            raise ValueError(
                f"Строка {number}: дата {raw_date!r} не в формате ГГГГ-ММ-ДД"
            ) from None

        raw_amount = (row.get("amount") or "").strip().replace(",", ".")
        try:
            amount = float(raw_amount)
        except ValueError:
            raise ValueError(
                f"Строка {number}: сумма {raw_amount!r} не является числом"
            ) from None
        if amount <= 0:
            raise ValueError(f"Строка {number}: сумма должна быть больше нуля")

        category = (row.get("category") or "").strip()
        if not category:
            raise ValueError(f"Строка {number}: пустая категория")

        expenses.append(
            Expense(
                date=day,
                category=category,
                amount=amount,
                description=(row.get("description") or "").strip(),
            )
        )
    return expenses


def summarize(expenses: list[Expense]) -> dict:
    """Посчитать сводку: итоги, среднее, разрезы по категориям и месяцам."""
    if not expenses:
        raise ValueError("Нельзя построить сводку по пустому списку трат")

    by_category: dict[str, float] = defaultdict(float)
    by_month: dict[str, float] = defaultdict(float)
    for expense in expenses:
        by_category[expense.category] += expense.amount
        by_month[expense.date.strftime("%Y-%m")] += expense.amount

    total = sum(expense.amount for expense in expenses)
    top = max(expenses, key=lambda expense: expense.amount)
    ordered_categories = sorted(
        by_category.items(), key=lambda item: (-item[1], item[0])
    )
    return {
        "count": len(expenses),
        "total": round(total, 2),
        "average": round(total / len(expenses), 2),
        "period": {
            "from": min(expense.date for expense in expenses).isoformat(),
            "to": max(expense.date for expense in expenses).isoformat(),
        },
        "by_category": {name: round(value, 2) for name, value in ordered_categories},
        "by_month": {month: round(by_month[month], 2) for month in sorted(by_month)},
        "top_expense": {
            "date": top.date.isoformat(),
            "category": top.category,
            "amount": round(top.amount, 2),
            "description": top.description,
        },
    }


def render_report(summary: dict) -> str:
    """Сформировать Markdown-отчёт по сводке."""
    period = summary["period"]
    total = summary["total"]
    lines = [
        "# Отчёт о расходах",
        "",
        f"Источник: `{summary['source']}`",
        f"Период: {period['from']} — {period['to']}",
        "",
        f"- Всего потрачено: **{total:.2f}**",
        f"- Количество трат: {summary['count']}",
        f"- Средняя трата: {summary['average']:.2f}",
        "",
        "## Расходы по категориям",
        "",
        "| Категория | Сумма | Доля |",
        "|---|---:|---:|",
    ]
    for category, amount in summary["by_category"].items():
        share = 100 * amount / total if total else 0.0
        lines.append(f"| {category} | {amount:.2f} | {share:.1f}% |")

    lines += ["", "## Расходы по месяцам", "", "| Месяц | Сумма |", "|---|---:|"]
    for month, amount in summary["by_month"].items():
        lines.append(f"| {month} | {amount:.2f} |")

    top = summary["top_expense"]
    description = f" — {top['description']}" if top["description"] else ""
    lines += [
        "",
        "## Самая крупная трата",
        "",
        f"{top['date']}: {top['category']} на {top['amount']:.2f}{description}",
        "",
    ]
    return "\n".join(lines)


def render_switcher(datasets: list[str], current: str | None) -> str:
    """Сформировать выпадающий список наборов для навигации по страницам сайта."""
    options = []
    for name in datasets:
        selected = " selected" if name == current else ""
        options.append(
            f'<option value="{html.escape(name)}.html"{selected}>'
            f"{html.escape(name)}</option>"
        )
    return (
        '<div class="switcher"><label>Набор данных: '
        '<select onchange="if (this.value) location.href = this.value">'
        + "".join(options)
        + "</select></label></div>"
    )


def render_dashboard(
    summary: dict,
    datasets: list[str] | None = None,
    current: str | None = None,
) -> str:
    """Сформировать автономную HTML-страницу с диаграммами.

    Если передан список ``datasets``, в страницу добавляется выпадающий
    список выбора набора: он ведёт на ``<имя>.html`` — так работает сайт
    GitHub Pages, где для каждого CSV есть отдельная страница.
    """
    total = summary["total"]
    bars = []
    for category, amount in summary["by_category"].items():
        share = 100 * amount / total if total else 0.0
        bars.append(
            "<tr>"
            f"<th scope='row'>{html.escape(category)}</th>"
            "<td class='bar-cell'>"
            f"<span class='bar' style='width:{share:.1f}%'></span>"
            "</td>"
            f"<td class='num'>{amount:.2f}</td>"
            f"<td class='num'>{share:.1f}%</td>"
            "</tr>"
        )

    months = "".join(
        f"<li><span>{html.escape(month)}</span><b>{amount:.2f}</b></li>"
        for month, amount in summary["by_month"].items()
    )
    switcher = (
        render_switcher(datasets, current) if datasets and len(datasets) > 1 else ""
    )
    top = summary["top_expense"]
    period = summary["period"]
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ExpenseLens — отчёт о расходах</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{ font-family: system-ui, sans-serif; margin: 0 auto; max-width: 46rem;
         padding: 2rem 1rem; line-height: 1.5; }}
  h1 {{ margin-bottom: .25rem; }}
  .muted {{ opacity: .7; }}
  .switcher {{ margin: .75rem 0 1rem; }}
  .switcher select {{ font: inherit; padding: .3rem .5rem; border-radius: .4rem;
                     border: 1px solid #8886; background: transparent;
                     color: inherit; }}
  .cards {{ display: flex; gap: 1rem; flex-wrap: wrap; margin: 1.5rem 0; }}
  .card {{ border: 1px solid #8884; border-radius: .75rem; padding: .75rem 1rem;
          flex: 1 1 10rem; }}
  .card b {{ display: block; font-size: 1.5rem; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th, td {{ padding: .4rem .5rem; text-align: left; }}
  tbody tr + tr {{ border-top: 1px solid #8884; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .bar-cell {{ width: 40%; }}
  .bar {{ display: block; height: .6rem; border-radius: .3rem;
         background: #4c7dd8; min-width: 1px; }}
  ul {{ list-style: none; padding: 0; }}
  li {{ display: flex; justify-content: space-between; padding: .25rem 0; }}
  footer {{ margin-top: 2rem; font-size: .85rem; }}
</style>
</head>
<body>
<h1>ExpenseLens</h1>
{switcher}
<p class="muted">Источник: {html.escape(summary["source"])} · период
{period["from"]} — {period["to"]}</p>
<div class="cards">
  <div class="card">Всего потрачено<b>{total:.2f}</b></div>
  <div class="card">Количество трат<b>{summary["count"]}</b></div>
  <div class="card">Средняя трата<b>{summary["average"]:.2f}</b></div>
</div>
<h2>По категориям</h2>
<table>
<thead><tr><th>Категория</th><th></th><th class="num">Сумма</th>
<th class="num">Доля</th></tr></thead>
<tbody>
{chr(10).join(bars)}
</tbody>
</table>
<h2>По месяцам</h2>
<ul>{months}</ul>
<h2>Самая крупная трата</h2>
<p>{top["date"]}: {html.escape(top["category"])} на {top["amount"]:.2f}
({html.escape(top["description"])})</p>
<footer class="muted">Страница сгенерирована ExpenseLens без внешних зависимостей.</footer>
</body>
</html>
"""


def build_report(source: Path, output: Path) -> dict:
    """Полный цикл: прочитать CSV, посчитать сводку и записать артефакты."""
    summary = summarize(load_expenses(source))
    summary["source"] = source.name
    summary["project"] = PROJECT_NAME

    output.mkdir(parents=True, exist_ok=True)
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output / "report.md").write_text(render_report(summary), encoding="utf-8")
    (output / "dashboard.html").write_text(render_dashboard(summary), encoding="utf-8")

    files = ["summary.json", "report.md", "dashboard.html"]
    manifest = {
        "project": PROJECT_NAME,
        "source": source.name,
        "count": summary["count"],
        "total": summary["total"],
        "files": files,
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI."""
    parser = argparse.ArgumentParser(
        description="Построить отчёт о расходах из CSV",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Примеры:\n"
            "  python -m src.expenses --list\n"
            "  python -m src.expenses --dataset vacation\n"
            "  python -m src.expenses --input data/expenses.csv --output dist\n"
        ),
    )
    source_group = parser.add_mutually_exclusive_group()
    source_group.add_argument("--input", type=Path, help="путь к CSV с тратами")
    source_group.add_argument(
        "--dataset", help="имя набора из data/ (например, vacation)"
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="каталог для артефактов (по умолчанию dist/<набор>)",
    )
    parser.add_argument(
        "--list", action="store_true", help="показать наборы в data/ и выйти"
    )
    args = parser.parse_args(argv)

    datasets = discover()
    if args.list:
        for line in listing(datasets):
            print(line)
        return 0

    source: Path
    if args.dataset:
        try:
            source = resolve(args.dataset)
        except ValueError as error:
            print(f"Ошибка: {error}", file=sys.stderr)
            return 1
    elif args.input:
        source = args.input
    else:
        for line in listing(datasets):
            print(line)
        if not datasets:
            print("Создайте CSV в data/ или укажите --input ПУТЬ", file=sys.stderr)
            return 2
        if not sys.stdin.isatty():
            print(
                "Выберите набор: --dataset ИМЯ, --input ПУТЬ или --list",
                file=sys.stderr,
            )
            return 2
        selected = choose(datasets)
        if selected is None:
            print("Выбор отменён", file=sys.stderr)
            return 2
        source = selected

    output = args.output or Path("dist") / source.stem
    try:
        summary = build_report(source, output)
    except (OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1

    print(
        f"Готово: набор {source.stem}, трат — {summary['count']}, "
        f"всего — {summary['total']:.2f}, файлы — {output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
