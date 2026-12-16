"""Верифікатор: завдання з точним еталоном, який рахує наш код (план: claude/verified-tasks-harness-plan.md).

Модель код не виконує і нічого не змінює; тут лише генерація завдань і перевірка відповіді."""
from evals.verified.core import FAMILIES, Task, Verdict, check, make, parse_answer

__all__ = ["FAMILIES", "Task", "Verdict", "check", "make", "parse_answer"]
