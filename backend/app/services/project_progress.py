"""Calculated progress for official project folder hierarchies."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from decimal import Decimal, ROUND_HALF_UP

from app.models.project import FolderSchedule, ProjectFolder


def calculate_official_descendant_leaf_progress(
    folder_id: uuid.UUID,
    folders: Sequence[ProjectFolder],
    schedules: Sequence[FolderSchedule],
) -> int:
    """Return duration-weighted progress for official descendant leaf folders.

    Member-created folders are excluded from the hierarchy. Parent folders are never
    counted as progress inputs; each official descendant leaf is counted exactly once.
    """
    official = {
        folder.id: folder
        for folder in folders
        if folder.folder_source == "TEMPLATE" and folder.deleted_at is None
    }
    if folder_id not in official:
        raise ValueError("Official folder not found")

    children: dict[uuid.UUID, list[uuid.UUID]] = {}
    for item in official.values():
        if item.parent_folder_id in official:
            children.setdefault(item.parent_folder_id, []).append(item.id)

    descendants: list[uuid.UUID] = []
    pending = list(children.get(folder_id, []))
    visited = {folder_id}
    while pending:
        current = pending.pop()
        if current in visited:
            raise ValueError("Folder hierarchy contains a cycle")
        visited.add(current)
        descendants.append(current)
        pending.extend(children.get(current, []))

    if not descendants:
        raise ValueError("Folder has no official descendant folders")

    leaf_ids = [
        item_id for item_id in descendants if not children.get(item_id)
    ]
    schedule_by_folder = {
        item.project_folder_id: item
        for item in schedules
        if item.folder_source == "TEMPLATE"
    }
    weighted_total = Decimal("0")
    total_weight = 0
    for leaf_id in leaf_ids:
        schedule = schedule_by_folder.get(leaf_id)
        if schedule is None:
            raise ValueError("An official descendant leaf is missing its schedule")
        weight = schedule.baseline_duration_days
        if weight is None or weight <= 0:
            raise ValueError("Baseline duration is not initialized for every official leaf")
        weighted_total += Decimal(schedule.progress_percentage) * weight
        total_weight += weight

    if total_weight == 0:
        raise ValueError("No scheduled official descendant leaves are available")
    return int(
        (weighted_total / Decimal(total_weight)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
