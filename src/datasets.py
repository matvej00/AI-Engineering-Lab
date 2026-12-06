"""Каталог демонстрационных наборов данных в ``data/``.

Модуль отвечает только за поиск CSV-файлов и выбор набора: сам разбор и
расчёты остаются в ``src.expenses``.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Callable

DATA_DIR = Path("data")


def discover(directory: Path | None = None) -> dict[str, Path]:
    """Найти CSV-наборы: имя без расширения -> путь, в алфавитном порядке."""
    root = directory or DATA_DIR
    if not root.is_dir():
        return {}
    return {path.stem: path for path in sorted(root.glob("*.csv")) if path.is_file()}


def resolve(name: str, directory: Path | None = None) -> Path:
    """Найти набор по имени без расширения или по пути к файлу.

    Поднимает ``ValueError`` с подсказкой, если набор не найден.
    """
    datasets = discover(directory)
    if name in datasets:
        return datasets[name]

    candidate = Path(name)
    if candidate.is_file():
        return candidate

    known = ", ".join(datasets) or "нет ни одного"
    raise ValueError(f"набор {name!r} не найден в data/; доступны: {known}")


def count_rows(path: Path) -> int | None:
    """Вернуть число строк с данными (без заголовка) или ``None``."""
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            return max(sum(1 for _ in csv.reader(handle)) - 1, 0)
    except (OSError, UnicodeDecodeError, csv.Error):
        return None


def listing(datasets: dict[str, Path]) -> list[str]:
    """Подготовить строки со списком доступных наборов."""
    if not datasets:
        return ["В каталоге data/ нет CSV-файлов."]
    lines = ["Доступные наборы данных:"]
    for number, (name, path) in enumerate(datasets.items(), start=1):
        rows = count_rows(path)
        amount = f"{rows} трат" if rows is not None else "не читается"
        lines.append(f"  {number}. {name} — {path} ({amount})")
    return lines


def choose(
    datasets: dict[str, Path],
    ask: Callable[[str], str] = input,
    echo: Callable[[str], None] = print,
) -> Path | None:
    """Спросить номер набора у пользователя.

    Возвращает путь к выбранному файлу или ``None``, если пользователь
    отказался (``q``, пустой ввод, конец ввода).
    """
    names = list(datasets)
    if not names:
        return None

    while True:
        try:
            answer = ask(f"Выберите набор [1-{len(names)}], q — выход: ").strip()
        except EOFError:
            return None
        if answer.lower() in {"q", "quit", "exit", ""}:
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(names):
            return datasets[names[int(answer) - 1]]
        echo(f"Некорректный выбор: {answer!r}. Введите число от 1 до {len(names)}.")
