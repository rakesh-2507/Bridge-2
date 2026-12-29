# Bridge 2.0 — Decision Log

This file records decisions confirmed during requirements and design discussions. Items marked **Proposed** still require review.

| ID | Area | Decision | Status |
|---|---|---|---|
| D-001 | Architecture | Modular monolith | Confirmed |
| D-002 | Backend | Python + FastAPI | Confirmed |
| D-003 | Frontend | React + TypeScript | Confirmed |
| D-004 | Database | PostgreSQL | Confirmed |
| D-005 | Organization | Single organization for initial release | Confirmed |
| D-006 | Hierarchy | Project → folders → subfolders → files | Confirmed |
| D-007 | Templates | Published template versions are immutable | Confirmed |
| D-008 | Roles | System roles are separate from template work roles | Confirmed |
| D-009 | Project activation | Automatic after setup validations pass | Confirmed |
| D-010 | Coordinator | Exactly one active Coordinator per project | Confirmed |
| D-011 | Folder assignment | Multiple direct assignees are supported | Confirmed |
| D-012 | Key Person | Exactly one Key Person per official folder | Confirmed |
| D-013 | Key Person selection | Auto-select if only one assignee; Coordinator selects if multiple | Confirmed |
| D-014 | Inherited access | Parent direct assignment grants descendant access | Confirmed |
| D-015 | Progress authority | Only the exact folder's Key Person updates official progress | Confirmed |
| D-016 | Progress source | Manual percentage and note; never inferred from uploads | Confirmed |
| D-017 | Project progress | Duration-weighted aggregate | Confirmed |
| D-018 | Progress weight | Baseline duration captured at project activation | Design decision adopted |
| D-019 | Aggregation | Official leaf folders counted once; parents excluded from project aggregate | Proposed |
| D-020 | Calendar | All calendar days count; start/end dates are inclusive | Confirmed |
| D-021 | Dependencies | Finish-to-Start only for initial release | Proposed |
| D-022 | Project end date | Calculated from latest official folder end date | Confirmed |
| D-023 | Hold/resume | Unfinished schedules preserve remaining duration | Confirmed |
| D-024 | Completion | Coordinator reviews and confirms; no automatic completion | Confirmed |
| D-025 | Reopening | Coordinator can selectively reopen folders with reason and revised dates | Confirmed |
| D-026 | Storage | File bytes external to PostgreSQL; metadata in database | Confirmed |
| D-027 | File versions | Updating a document creates a new version | Proposed |
| D-028 | Deletion | Soft deletion and preservation of ownership history | Confirmed |

## Open design items

- Finalize Phase 2 schema and constraints.
- Confirm whether parent folder progress is manually updated or derived from children, while preserving the rule that a parent cannot be 100% if official descendants are incomplete.
- Confirm initial FS-only dependency scope.
- Finalize Coordinator/Admin content override permissions.
- Finalize notification delivery channels.
- Finalize file storage provider and upload limits.
- Complete the data dictionary and API contracts.
