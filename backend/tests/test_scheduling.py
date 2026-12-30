from datetime import date

import pytest

from app.services.scheduling import calculate_fs_schedule


def test_finish_to_start_schedule_uses_inclusive_calendar_days_and_lag() -> None:
    start = date(2027, 1, 1)
    result = calculate_fs_schedule(
        start,
        {"a": 3, "b": 2, "c": 1},
        [("a", "b", 1), ("a", "c", 0)],
    )
    assert result["a"] == (date(2027, 1, 1), date(2027, 1, 3))
    assert result["b"] == (date(2027, 1, 5), date(2027, 1, 6))
    assert result["c"] == (date(2027, 1, 4), date(2027, 1, 4))


def test_multiple_predecessors_wait_for_latest_finish() -> None:
    result = calculate_fs_schedule(
        date(2027, 2, 1),
        {"a": 2, "b": 5, "c": 2},
        [("a", "c", 0), ("b", "c", 0)],
    )
    assert result["c"] == (date(2027, 2, 6), date(2027, 2, 7))


def test_parent_bounds_child_schedule() -> None:
    result = calculate_fs_schedule(
        date(2027, 3, 1),
        {"parent": 10, "child": 4},
        [],
        {"child": "parent"},
    )
    assert result["child"] == (date(2027, 3, 1), date(2027, 3, 4))


def test_invalid_durations_and_cycles_are_rejected() -> None:
    with pytest.raises(ValueError, match="duration"):
        calculate_fs_schedule(date(2027, 1, 1), {"a": 0}, [])
    with pytest.raises(ValueError, match="cycle"):
        calculate_fs_schedule(
            date(2027, 1, 1),
            {"a": 1, "b": 1},
            [("a", "b", 0), ("b", "a", 0)],
        )


def test_child_must_fit_within_parent_schedule() -> None:
    with pytest.raises(ValueError, match="exceeds"):
        calculate_fs_schedule(
            date(2027, 4, 1),
            {"parent": 2, "child": 3},
            [],
            {"child": "parent"},
        )
