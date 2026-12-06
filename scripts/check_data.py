"""Проверка входных данных ExpenseLens.

Скрипт не импортирует ``src.expenses``: он проверяет сам CSV-файл как
данные (контракт), а не работу парсера. Так Quality CI ловит испорченные
или неполные данные ещё до построения отчёта.

Запуск::

    python scripts/check_data.py data/expenses.csv
"""

from __future__ import annotations

import csv
import glob
import re
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

REQUIRED_COLUMNS = ("date", "category", "amount")
AMOUNT_PATTERN = re.compile(r"^\d+\.\d{2}$")
MAX_REPORTED_ERRORS = 10


def check_file(path: Path) -> tuple[list[str], list[str]]:
    """Вернуть (ошибки, предупреждения) для одного CSV-файла."""
    errors: list[str] = []
    warnings: list[str] = []

    if not path.is_file():
        return [f"файл не найден: {path}"], warnings

    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        return [f"файл не читается как UTF-8: {error}"], warnings

    rows = list(csv.DictReader(text.splitlines()))
    header = text.splitlines()[0] if text.strip() else ""
    columns = [name.strip() for name in header.split(",")] if header else []
    missing = [name for name in REQUIRED_COLUMNS if name not in columns]
    if missing:
        errors.append(
            f"в заголовке нет обязательных столбцов {missing}; найдено: {columns}"
        )

    if not rows:
        errors.append("в файле нет ни одной записи о тратах")

    seen: dict[tuple[str, str, str, str], int] = {}
    total = Decimal("0")
    for number, row in enumerate(rows, start=2):
        raw_date = (row.get("date") or "").strip()
        raw_amount = (row.get("amount") or "").strip()
        category = (row.get("category") or "").strip()
        description = (row.get("description") or "").strip()

        try:
            date.fromisoformat(raw_date)
        except ValueError:
            errors.append(f"строка {number}: дата {raw_date!r} не в формате ГГГГ-ММ-ДД")

        if not AMOUNT_PATTERN.match(raw_amount):
            errors.append(
                f"строка {number}: сумма {raw_amount!r} должна быть числом "
                "с точкой и ровно двумя знаками после неё"
            )
            continue
        try:
            amount = Decimal(raw_amount)
        except InvalidOperation:
            errors.append(f"строка {number}: сумма {raw_amount!r} не разбирается")
            continue
        if amount <= 0:
            errors.append(f"строка {number}: сумма должна быть больше нуля")
        total += amount

        if not category:
            errors.append(f"строка {number}: пустая категория")

        key = (raw_date, category, raw_amount, description)
        if key in seen:
            warnings.append(
                f"строка {number} полностью повторяет строку {seen[key]} "
                "(возможно, дубликат)"
            )
        else:
            seen[key] = number

    if rows:
        print(f"[DATA] файл: {path}")
        print(f"[DATA] заголовок: {columns}")
        print(f"[DATA] записей: {len(rows)}")
        print(f"[DATA] уникальных категорий: {len({key[1] for key in seen})}")
        print(f"[DATA] итого по файлу: {total:.2f}")
        dates = sorted(
            row["date"].strip() for row in rows if row.get("date", "").strip()
        )
        if dates:
            print(f"[DATA] период: {dates[0]} .. {dates[-1]}")
    return errors, warnings


def expand(argument: str) -> list[Path]:
    """Развернуть аргумент CLI: файл, каталог или маска ``data/*.csv``."""
    path = Path(argument)
    if path.is_dir():
        return sorted(path.glob("*.csv"))
    if any(symbol in argument for symbol in "*?["):
        return [Path(item) for item in sorted(glob.glob(argument))]
    return [path]


def main(argv: list[str] | None = None) -> int:
    """Проверить переданные CSV-файлы (по умолчанию все из data/)."""
    arguments = argv if argv is not None else sys.argv[1:]
    if not arguments:
        arguments = ["data"]

    paths: list[Path] = []
    all_errors: list[str] = []
    for argument in arguments:
        found = expand(argument)
        if not found:
            all_errors.append(f"не найдено CSV-файлов: {argument}")
        paths.extend(found)

    seen: set[Path] = set()
    unique_paths = []
    for path in paths:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique_paths.append(path)
    print(f"[DATA] файлов к проверке: {len(unique_paths)}")

    for path in unique_paths:
        errors, warnings = check_file(path)
        if warnings:
            print(f"[DATA] предупреждения для {path}:")
            for warning in warnings:
                print(f"[DATA]  ! {warning}")
        all_errors.extend(errors)

    print()
    if all_errors:
        print(f"[DATA] ошибок: {len(all_errors)}")
        for error in all_errors[:MAX_REPORTED_ERRORS]:
            print(f"[DATA]  - {error}")
        if len(all_errors) > MAX_REPORTED_ERRORS:
            print(f"[DATA]  ... и ещё {len(all_errors) - MAX_REPORTED_ERRORS}")
        print("[DATA] Результат: FAIL")
        return 1

    print("[DATA] ошибок: 0")
    print("[DATA] Результат: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
