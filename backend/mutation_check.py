"""Поочерёдная проверка мутаций бизнес-логики во временной копии приложения."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
MUTANTS = [
    ("Длительность недели", "analytics", "timedelta(days=7)", "timedelta(days=6)"),
    ("Конец диапазона дат", "analytics", "while billing <= date_to:", "while billing < date_to:"),
    ("Начало диапазона дат", "analytics", "if billing >= date_from:", "if billing > date_from:"),
    ("Фильтр активных подписок", "analytics", '!= "active"', '== "active"'),
    ("Округление суммы", "analytics", "round(total, 2)", "round(total, 1)"),
    ("Проверка уникальности электронной почты", "auth", "is not None:", "is None:"),
    ("Отзыв токена", "auth", "store.revoke_token(jti)", "pass"),
    ("Название подписки", "subscriptions", '"title": title', '"title": ""'),
    ("Мягкое удаление", "subscriptions", 'subscription["status"] = "deleted"', 'subscription["status"] = "paused"'),
    ("Проверка владельца", "subscriptions", ' or subscription["user_id"] != user_id', ""),
]


def run_tests(workspace):
    tests = sorted(str(path.relative_to(workspace)) for path in workspace.glob("tests/test_*_service.py"))
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests],
        cwd=workspace, capture_output=True, encoding="utf-8", timeout=60,
    )


def main():
    with tempfile.TemporaryDirectory(prefix="lab4-mutation-") as directory:
        workspace = Path(directory)
        for folder in ("app", "tests"):
            shutil.copytree(ROOT / folder, workspace / folder, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(ROOT / "pytest.ini", workspace)
        baseline = run_tests(workspace)
        if baseline.returncode:
            print("Исходный набор юнит-тестов завершился с ошибкой")
            print(baseline.stdout, baseline.stderr)
            return 2

        killed = 0
        for label, service, original, replacement in MUTANTS:
            path = workspace / "app" / "services" / f"{service}_service.py"
            source = path.read_text(encoding="utf-8")
            if source.count(original) != 1:
                raise ValueError(f"{label}: ожидалось ровно одно совпадение в исходном коде")
            try:
                path.write_text(source.replace(original, replacement, 1), encoding="utf-8")
                result = run_tests(workspace)
            finally:
                path.write_text(source, encoding="utf-8")
            failed_tests = [line for line in result.stdout.splitlines() if line.startswith("FAILED ")]
            if result.returncode == 1 and failed_tests:
                killed += 1
                failed_test = failed_tests[0].removeprefix("FAILED ").split(" - ")[0]
                print(f"Мутация обнаружена: {label}. Тест: {failed_test}", flush=True)
            elif result.returncode == 0:
                print(f"Мутация не обнаружена: {label}", flush=True)
            else:
                print(f"Ошибка при проверке мутации «{label}»\n{result.stdout}\n{result.stderr}", flush=True)
                return 2

    print(f"Обнаружено мутаций: {killed} из {len(MUTANTS)} ({killed / len(MUTANTS):.0%})")
    return int(killed != len(MUTANTS))


if __name__ == "__main__":
    raise SystemExit(main())
