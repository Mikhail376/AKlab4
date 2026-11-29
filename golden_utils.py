"""Общие функции для создания и проверки golden-журналов."""

import re


def select_journal_excerpt(lines: list[str]) -> list[str]:
    """Выбирает репрезентативные такты, события и итоговую сводку."""
    summary_at = next(
        index for index, line in enumerate(lines) if line == "SIMULATION SUMMARY"
    )
    cycle_starts = [
        index
        for index, line in enumerate(lines[:summary_at])
        if line.startswith("CYCLE ")
    ]
    selected: set[int] = set()

    for index in cycle_starts[:2] + cycle_starts[-2:]:
        end = next(
            (candidate for candidate in cycle_starts if candidate > index),
            summary_at,
        )
        selected.update(range(index, end))

    previous_state = None
    for index, line in enumerate(lines[:summary_at]):
        state_match = re.search(r"INTERRUPTS: state=([^ ]+)", line)
        important = "IO:" in line

        if state_match and state_match.group(1) != previous_state:
            important = True
            previous_state = state_match.group(1)

        if important:
            cycle_index = max(
                (candidate for candidate in cycle_starts if candidate <= index),
                default=None,
            )
            if cycle_index is not None:
                end = next(
                    (
                        candidate
                        for candidate in cycle_starts
                        if candidate > cycle_index
                    ),
                    summary_at,
                )
                selected.update(range(cycle_index, end))

    selected.update(range(summary_at, len(lines)))
    return [lines[index] for index in sorted(selected)]
