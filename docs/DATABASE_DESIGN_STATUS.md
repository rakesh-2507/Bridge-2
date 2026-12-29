# Bridge 2.0 — Database Design Status

## Phase 1 — Foundation

Reviewed areas:
- Users and system RBAC
- Project templates and immutable versions
- Template folder hierarchy
- Template work roles and folder role requirements
- Projects and Coordinator assignments
- Project membership and work-role assignments

## Phase 2 — Project execution

Design areas drafted:
- Unified project folder hierarchy
- Direct folder assignments and Key Persons
- Template and project schedules
- Dependencies and schedule history
- Delay requests
- Current folder progress and progress history
- Duration-weighted project progress
- Document metadata and versions
- Folder comments and document activity
- Notifications and preferences
- Audit and project lifecycle history
- Member leave and rejoin requests
- Dashboard and reporting queries

## Key progress calculation

Use official leaf folders only, to avoid counting both a parent and its descendants.

For each official leaf folder:

- Weight = baseline duration in calendar days captured at project activation.
- Contribution = current completion percentage × baseline duration.

Project progress:

`sum(completion_percentage * baseline_duration_days) / sum(baseline_duration_days)`

Round the result to the nearest whole percentage. Do not change baseline weights when schedules are extended or paused/resumed.

## Required next reviews

1. Consolidate Phase 1 and Phase 2 into one ER model.
2. Resolve open design items in DECISION_LOG.md.
3. Produce a complete data dictionary with types, nullability, constraints and indexes.
4. Produce API request/response contracts.
5. Review the schema and API contracts before coding.
