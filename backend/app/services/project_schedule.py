"""Calculate project-owned folder schedules from durations and FS dependencies."""

from __future__ import annotations

import uuid
from collections import deque
from datetime import date, timedelta
from collections.abc import Mapping, Sequence


class ScheduleCalculationError(ValueError):
    """Raised when a project schedule cannot be calculated."""


def calculate_folder_schedule(
    project_start_date: date,
    durations: Mapping[uuid.UUID, int],
    dependencies: Sequence[tuple[uuid.UUID, uuid.UUID, int]],
    requested_starts: Mapping[uuid.UUID, date] | None = None,
) -> dict[uuid.UUID, tuple[date, date]]:
    """Calculate inclusive dates; FS successors begin after predecessor finish + lag."""
    folder_ids = set(durations)
    if not folder_ids:
        raise ScheduleCalculationError("Project has no official folders to schedule")

    successors: dict[uuid.UUID, list[tuple[uuid.UUID, int]]] = {
        folder_id: [] for folder_id in folder_ids
    }
    indegree = dict.fromkeys(folder_ids, 0)
    for predecessor, successor, lag_days in dependencies:
        if predecessor not in folder_ids or successor not in folder_ids:
            raise ScheduleCalculationError("Dependency references a folder outside this project")
        if predecessor == successor:
            raise ScheduleCalculationError("A folder cannot depend on itself")
        if lag_days < 0:
            raise ScheduleCalculationError("Dependency lag cannot be negative")
        successors[predecessor].append((successor, lag_days))
        indegree[successor] += 1

    starts = requested_starts or {}
    ready = deque(folder_id for folder_id in folder_ids if indegree[folder_id] == 0)
    calculated: dict[uuid.UUID, tuple[date, date]] = {}
    while ready:
        folder_id = ready.popleft()
        duration = durations[folder_id]
        if duration <= 0:
            raise ScheduleCalculationError("Folder duration must be greater than zero")
        start_date = max(project_start_date, starts.get(folder_id, project_start_date))
        for predecessor, successor, lag_days in dependencies:
            if successor == folder_id:
                predecessor_end = calculated[predecessor][1]
                start_date = max(start_date, predecessor_end + timedelta(days=lag_days + 1))
        end_date = start_date + timedelta(days=duration - 1)
        calculated[folder_id] = (start_date, end_date)
        for successor, _lag in successors[folder_id]:
            indegree[successor] -= 1
            if indegree[successor] == 0:
                ready.append(successor)

    if len(calculated) != len(folder_ids):
        raise ScheduleCalculationError("Schedule dependencies contain a cycle")
    return calculated
