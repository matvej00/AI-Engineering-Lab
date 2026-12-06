"""Сборка статического сайта ExpenseLens со всеми наборами данных.

Сайт — это страница на каждый CSV из ``data/`` и корневой ``index.html``.
На каждой странице есть выпадающий список наборов, поэтому файл для анализа
выбирается прямо в дашборде, без запуска CLI.

Запуск::

    python -m src.site --data data --output site
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.datasets import DATA_DIR, discover
from src.expenses import load_expenses, render_dashboard, summarize

DEFAULT_DATASET = "expenses"


def build_site(
    data_dir: Path | None = None, output_dir: Path | None = None
) -> list[Path]:
    """Собрать страницы для всех наборов и корневой ``index.html``."""
    root = data_dir or DATA_DIR
    target = output_dir or Path("site")

    datasets = discover(root)
    if not datasets:
        raise ValueError(f"в каталоге {root} нет CSV-наборов")

    names = list(datasets)
    target.mkdir(parents=True, exist_ok=True)
    for name, source in datasets.items():
        summary = summarize(load_expenses(source))
        summary["source"] = source.name
        page = render_dashboard(summary, datasets=names, current=name)
        (target / f"{name}.html").write_text(page, encoding="utf-8")

    default = DEFAULT_DATASET if DEFAULT_DATASET in datasets else names[0]
    index = target / "index.html"
    index.write_text(
        (target / f"{default}.html").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return [target / f"{name}.html" for name in names] + [index]


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI сборки сайта."""
    parser = argparse.ArgumentParser(description="Собрать сайт ExpenseLens")
    parser.add_argument("--data", type=Path, default=DATA_DIR, help="каталог с CSV")
    parser.add_argument(
        "--output", type=Path, default=Path("site"), help="каталог сайта"
    )
    args = parser.parse_args(argv)

    try:
        pages = build_site(args.data, args.output)
    except (OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1

    print(f"Собрано страниц: {len(pages)} в {args.output}")
    for page in pages:
        print(f"  {page.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
