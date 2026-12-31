"""Tests for project-owned schedule date calculation."""

import uuid
from datetime import date

import pytest

from app.services.project_schedule import ScheduleCalculationError, calculate_folder_schedule


def test_finish_to_start_dependency_calculates_successor_after_predecessor() -> None:
    first = uuid.uuid4()
    second = uuid.uuid4()

    result = calculate_folder_schedule(
        date(2027, 1, 1),
        {first: 5, second: 3},
        [(first, second, 0)],
    )

    assert result[first] == (date(2027, 1, 1), date(2027, 1, 5))
    assert result[second] == (date(2027, 1, 6), date(2027, 1, 8))


def test_finish_to_start_dependency_applies_lag_and_requested_start() -> None:
    first = uuid.uuid4()
    second = uuid.uuid4()

    result = calculate_folder_schedule(
        date(2027, 1, 1),
        {first: 2, second: 4},
        [(first, second, 2)],
        {second: date(2027, 1, 2)},
    )

    assert result[first] == (date(2027, 1, 1), date(2027, 1, 2))
    assert result[second] == (date(2027, 1, 5), date(2027, 1, 8))


def test_schedule_rejects_dependency_cycles() -> None:
    first = uuid.uuid4()
    second = uuid.uuid4()

    with pytest.raises(ScheduleCalculationError, match="contain a cycle"):
        calculate_folder_schedule(
            date(2027, 1, 1),
            {first: 2, second: 2},
            [(first, second, 0), (second, first, 0)],
        )


def test_schedule_rejects_dependencies_outside_project() -> None:
    first = uuid.uuid4()
    external = uuid.uuid4()

    with pytest.raises(ScheduleCalculationError, match="outside this project"):
        calculate_folder_schedule(
            date(2027, 1, 1),
            {first: 2},
            [(first, external, 0)],
        )
