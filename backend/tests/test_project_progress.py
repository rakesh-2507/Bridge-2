"""Tests for automatic official folder progress aggregation."""

import uuid
from types import SimpleNamespace

import pytest

from app.services.project_progress import calculate_official_descendant_leaf_progress


def _folder(folder_id, parent_id=None, source="TEMPLATE", deleted_at=None):
    return SimpleNamespace(
        id=folder_id,
        parent_folder_id=parent_id,
        folder_source=source,
        deleted_at=deleted_at,
    )


def _schedule(folder_id, percentage, baseline):
    return SimpleNamespace(
        project_folder_id=folder_id,
        folder_source="TEMPLATE",
        progress_percentage=percentage,
        baseline_duration_days=baseline,
    )


def test_parent_progress_uses_duration_weighted_official_descendant_leaves():
    root, branch, leaf_a, leaf_b, member_child = [uuid.uuid4() for _ in range(5)]
    folders = [
        _folder(root),
        _folder(branch, root),
        _folder(leaf_a, branch),
        _folder(leaf_b, root),
        _folder(member_child, branch, source="MEMBER_CREATED"),
    ]
    schedules = [
        _schedule(root, 99, 5),
        _schedule(branch, 88, 5),
        _schedule(leaf_a, 50, 2),
        _schedule(leaf_b, 100, 6),
    ]

    # 50% * 2 days + 100% * 6 days, divided by 8 baseline days.
    assert calculate_official_descendant_leaf_progress(root, folders, schedules) == 88
    assert calculate_official_descendant_leaf_progress(branch, folders, schedules) == 50


def test_parent_progress_rejects_missing_baseline_duration():
    root, leaf = uuid.uuid4(), uuid.uuid4()
    folders = [_folder(root), _folder(leaf, root)]
    schedules = [_schedule(leaf, 50, None)]

    with pytest.raises(ValueError, match="Baseline duration"):
        calculate_official_descendant_leaf_progress(root, folders, schedules)


def test_parent_progress_excludes_deleted_official_descendants():
    root, active_leaf, deleted_leaf = [uuid.uuid4() for _ in range(3)]
    folders = [
        _folder(root),
        _folder(active_leaf, root),
        _folder(deleted_leaf, root, deleted_at=object()),
    ]
    schedules = [
        _schedule(active_leaf, 60, 3),
        _schedule(deleted_leaf, 0, 100),
    ]

    assert calculate_official_descendant_leaf_progress(root, folders, schedules) == 60



def test_project_progress_aggregates_official_leaf_folders_once_by_baseline_duration():
    root, branch, leaf_a, leaf_b, member_leaf, deleted_leaf = [
        uuid.uuid4() for _ in range(6)
    ]
    folders = [
        _folder(root),
        _folder(branch, root),
        _folder(leaf_a, branch),
        _folder(leaf_b, root),
        _folder(member_leaf, branch, source="MEMBER_CREATED"),
        _folder(deleted_leaf, root, deleted_at=object()),
    ]
    schedules = [
        _schedule(root, 99, 10),
        _schedule(branch, 88, 10),
        _schedule(leaf_a, 50, 2),
        _schedule(leaf_b, 100, 6),
        _schedule(deleted_leaf, 0, 100),
    ]

    from app.services.project_progress import calculate_project_progress

    # Parent percentages, member-created folders and deleted folders are excluded.
    assert calculate_project_progress(folders, schedules) == 88


def test_project_progress_rejects_uninitialized_leaf_baseline():
    root, leaf = uuid.uuid4(), uuid.uuid4()
    folders = [_folder(root), _folder(leaf, root)]
    schedules = [_schedule(leaf, 50, None)]

    from app.services.project_progress import calculate_project_progress

    with pytest.raises(ValueError, match="Baseline duration"):
        calculate_project_progress(folders, schedules)
