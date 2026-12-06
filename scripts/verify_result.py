"""Независимая проверка результата ExpenseLens.

Скрипт заново читает исходный CSV (своим кодом, не через ``src.expenses``),
считает ожидаемые суммы с ``Decimal`` и сверяет их с артефактами из
каталога отчёта. Так Project CI доказывает, что отчёт построен именно по
входным данным, а не просто «команда завершилась успешно».

Запуск::

    python scripts/verify_result.py --input data/expenses.csv --report dist
"""

from __future__ import annotations

import argparse
import csv
import html
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

ARTIFACTS = ("summary.json", "report.md", "dashboard.html")
FILES = (*ARTIFACTS, "manifest.json")
TOLERANCE = Decimal("0.005")
PROJECT_NAME = "expense-lens"


class Checker:
    """Накапливает результаты проверок и печатает их в журнал."""

    def __init__(self) -> None:
        self.failed = 0
        self.checks: list[dict[str, str]] = []

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        """Зафиксировать одну проверку."""
        status = "PASS" if ok else "FAIL"
        print(f"[VERIFY] {status:4} {name}" + (f" — {detail}" if detail else ""))
        self.checks.append({"name": name, "status": status, "detail": detail})
        if not ok:
            self.failed += 1

    def as_dict(self) -> dict:
        """Вернуть отчёт о проверке для артефакта."""
        return {
            "status": "FAIL" if self.failed else "PASS",
            "checks": self.checks,
        }


def read_rows(path: Path) -> list[dict]:
    """Прочитать CSV и вернуть записи с Decimal-суммами."""
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    records = []
    for row in rows:
        records.append(
            {
                "date": date.fromisoformat(row["date"].strip()),
                "category": row["category"].strip(),
                "amount": Decimal(row["amount"].strip()),
                "description": (row.get("description") or "").strip(),
            }
        )
    return records


def expected_summary(records: list[dict]) -> dict:
    """Пересчитать ожидаемую сводку независимо от модуля проекта."""
    by_category: dict[str, Decimal] = defaultdict(Decimal)
    by_month: dict[str, Decimal] = defaultdict(Decimal)
    for record in records:
        by_category[record["category"]] += record["amount"]
        by_month[record["date"].strftime("%Y-%m")] += record["amount"]

    total = sum((record["amount"] for record in records), Decimal("0"))
    top = records[0]
    for record in records[1:]:
        if record["amount"] > top["amount"]:
            top = record
    return {
        "count": len(records),
        "total": total,
        "by_category": dict(by_category),
        "by_month": dict(by_month),
        "top": top,
        "period": (
            min(record["date"] for record in records),
            max(record["date"] for record in records),
        ),
    }


def close_to(value: object, expected: Decimal) -> bool:
    """Сравнить число из JSON с ожидаемым Decimal в пределах копейки."""
    try:
        return abs(Decimal(str(value)) - expected) <= TOLERANCE
    except (InvalidOperation, TypeError):
        return False


def compare_mapping(
    checker: Checker, title: str, actual: dict, expected: dict[str, Decimal]
) -> None:
    """Сверить словарь сумм (категории или месяцы)."""
    actual_values = {str(key): value for key, value in actual.items()}
    if set(actual_values) != set(expected):
        missing = sorted(set(expected) - set(actual_values))
        extra = sorted(set(actual_values) - set(expected))
        checker.check(
            title, False, f"состав не совпал; нет: {missing}, лишние: {extra}"
        )
        return
    wrong = [
        f"{key}: {actual_values[key]} вместо {expected[key]}"
        for key in sorted(expected)
        if not close_to(actual_values[key], expected[key])
    ]
    checker.check(title, not wrong, "; ".join(wrong) or f"{len(expected)} ключей")


def verify(input_path: Path, report_dir: Path) -> int:
    """Выполнить все проверки и вернуть код выхода."""
    checker = Checker()
    print(f"[VERIFY] входные данные: {input_path}")
    print(f"[VERIFY] каталог отчёта: {report_dir}")

    missing_files = [name for name in FILES if not (report_dir / name).is_file()]
    checker.check(
        "Все артефакты отчёта на месте",
        not missing_files,
        f"нет файлов: {missing_files}" if missing_files else ", ".join(FILES),
    )
    if missing_files:
        print("[VERIFY] Результат: FAIL (проверять дальше нечего)")
        return 1

    summary = json.loads((report_dir / "summary.json").read_text(encoding="utf-8"))
    manifest = json.loads((report_dir / "manifest.json").read_text(encoding="utf-8"))
    report_text = (report_dir / "report.md").read_text(encoding="utf-8")
    dashboard_text = (report_dir / "dashboard.html").read_text(encoding="utf-8")
    expected = expected_summary(read_rows(input_path))

    checker.check(
        "Количество трат совпадает с CSV",
        summary.get("count") == expected["count"],
        f"в отчёте {summary.get('count')}, в CSV {expected['count']}",
    )
    checker.check(
        "Итоговая сумма совпадает с CSV",
        close_to(summary.get("total"), expected["total"]),
        f"в отчёте {summary.get('total')}, в CSV {expected['total']:.2f}",
    )
    compare_mapping(
        checker,
        "Суммы по категориям совпадают",
        summary.get("by_category", {}),
        expected["by_category"],
    )
    compare_mapping(
        checker,
        "Суммы по месяцам совпадают",
        summary.get("by_month", {}),
        expected["by_month"],
    )

    top = summary.get("top_expense", {})
    top_ok = (
        top.get("date") == expected["top"]["date"].isoformat()
        and top.get("category") == expected["top"]["category"]
        and close_to(top.get("amount"), expected["top"]["amount"])
    )
    checker.check(
        "Самая крупная трата определена верно",
        top_ok,
        f"в отчёте {top.get('date')} / {top.get('category')} / {top.get('amount')}, "
        f"в CSV {expected['top']['date']} / {expected['top']['category']}",
    )

    period = summary.get("period", {})
    checker.check(
        "Период совпадает с CSV",
        period.get("from") == expected["period"][0].isoformat()
        and period.get("to") == expected["period"][1].isoformat(),
        f"{period.get('from')}..{period.get('to')}",
    )

    manifest_ok = (
        manifest.get("project") == PROJECT_NAME
        and manifest.get("count") == expected["count"]
        and close_to(manifest.get("total"), expected["total"])
        and sorted(manifest.get("files", [])) == sorted(ARTIFACTS)
    )
    checker.check(
        "manifest.json согласован с отчётом",
        manifest_ok,
        f"files={sorted(manifest.get('files', []))}",
    )

    total_text = f"{expected['total']:.2f}"
    report_ok = total_text in report_text and all(
        category in report_text for category in expected["by_category"]
    )
    checker.check(
        "report.md содержит итог и все категории",
        report_ok,
        f"итог {total_text}",
    )

    dashboard_ok = total_text in dashboard_text and all(
        html.escape(category) in dashboard_text for category in expected["by_category"]
    )
    checker.check(
        "dashboard.html содержит итог и все категории",
        dashboard_ok,
        f"итог {total_text}",
    )

    status = "FAIL" if checker.failed else "PASS"
    if checker.failed:
        print(f"[VERIFY] Провалено проверок: {checker.failed}")
    print(f"[VERIFY] Результат: {status}")

    (report_dir / "verification.json").write_text(
        json.dumps(checker.as_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return 0 if status == "PASS" else 1


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI."""
    parser = argparse.ArgumentParser(description="Проверить артефакты ExpenseLens")
    parser.add_argument("--input", type=Path, default=Path("data/expenses.csv"))
    parser.add_argument("--report", type=Path, default=Path("dist"))
    args = parser.parse_args(argv)
    try:
        return verify(args.input, args.report)
    except (OSError, ValueError) as error:
        print(f"[VERIFY] Ошибка: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
