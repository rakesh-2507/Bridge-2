"""Pure scheduling calculations and dependency graph validation."""

from collections import defaultdict, deque
from collections.abc import Iterable
from datetime import date, timedelta


def calculate_fs_schedule(
    project_start: date,
    durations: dict[str, int],
    dependencies: Iterable[tuple[str, str, int]],
    parent_by_folder: dict[str, str] | None = None,
) -> dict[str, tuple[date, date]]:
    """Calculate inclusive calendar dates for folders using FS dependencies."""
    parents = parent_by_folder or {}
    nodes = set(durations)
    if not nodes:
        return {}
    if any(days <= 0 for days in durations.values()):
        raise ValueError("Every folder duration must be greater than zero")

    incoming: dict[str, list[tuple[str, int]]] = defaultdict(list)
    outgoing: dict[str, set[str]] = defaultdict(set)
    indegree = {node: 0 for node in nodes}

    def add_order_edge(before: str, after: str) -> None:
        if before not in nodes or after not in nodes:
            raise ValueError("Dependency or parent references an unknown folder")
        if before == after:
            raise ValueError("A folder cannot depend on itself")
        if after not in outgoing[before]:
            outgoing[before].add(after)
            indegree[after] += 1

    for predecessor, successor, lag in dependencies:
        if lag < 0:
            raise ValueError("Dependency lag cannot be negative")
        add_order_edge(predecessor, successor)
        incoming[successor].append((predecessor, lag))

    for child, parent in parents.items():
        add_order_edge(parent, child)

    queue = deque(sorted(node for node, degree in indegree.items() if degree == 0))
    result: dict[str, tuple[date, date]] = {}
    visited = 0
    while queue:
        folder_id = queue.popleft()
        visited += 1
        start = project_start
        parent_id = parents.get(folder_id)
        if parent_id:
            start = max(start, result[parent_id][0])
        for predecessor, lag in incoming[folder_id]:
            predecessor_end = result[predecessor][1]
            start = max(start, predecessor_end + timedelta(days=lag + 1))
        end = start + timedelta(days=durations[folder_id] - 1)
        if parent_id and end > result[parent_id][1]:
            raise ValueError("Child folder schedule exceeds its parent schedule")
        result[folder_id] = (start, end)
        for successor in sorted(outgoing[folder_id]):
            indegree[successor] -= 1
            if indegree[successor] == 0:
                queue.append(successor)

    if visited != len(nodes):
        raise ValueError("Folder dependencies or hierarchy contain a cycle")
    return result
