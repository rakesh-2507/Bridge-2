# Project Setup Workflow

## A. Admin: template preparation

1. Create a project template.
2. Create a draft template version.
3. Build the folder hierarchy, including nested folders.
4. Define template work roles.
5. Associate required or optional work roles with each official folder.
6. Configure folder durations and predecessor dependencies.
7. Validate the template.
8. Publish the version. Published versions are immutable.

## B. Admin: project creation

1. Select a published template version.
2. Enter project code, name and description.
3. Set the project start date.
4. Select the Coordinator.
5. Create the project in DRAFT status.
6. Generate project folders from the selected template version.
7. Copy schedule definitions and dependencies into project schedule records.
8. Calculate initial folder dates and the provisional project end date.

Project creation and folder generation must be atomic or recoverable through an idempotent setup operation. Retrying must not create duplicate folder trees.

## C. Coordinator: project configuration

1. Add existing active organization users as project members.
2. Assign project members to template work roles.
3. Generate direct folder assignments from work-role requirements.
4. Review folder assignments and resolve missing assignments.
5. For a folder with one direct assignee, automatically designate that member as Key Person.
6. For a folder with multiple direct assignees, require Coordinator selection of exactly one Key Person.
7. Review calculated schedules, parent boundaries and dependencies.
8. Resolve all setup validation errors.

## D. Automatic activation

The backend performs a final validation. The project changes from DRAFT to ACTIVE only when:
- every required work role is assigned;
- every official template-generated folder has at least one active direct assignee;
- every official folder has exactly one active Key Person;
- every official folder has a valid schedule;
- parent/child schedule boundaries are valid;
- dependencies are valid and acyclic;
- the project end date can be calculated.

At activation, capture each official leaf folder's baseline duration for project progress weighting.

There is no separate manual activation action for Admin.

## E. Resume setup

Setup changes are saved as the Coordinator works. The setup checklist reports completed items and blockers. The Coordinator can leave and resume DRAFT setup without losing valid configuration.

## F. Important authorization boundaries

- Admin creates organization-wide user accounts.
- Coordinator selects existing eligible users; Coordinator cannot create organization-wide accounts.
- Coordinator is not a project member merely because they coordinate the project.
- Coordinator management access is separate from folder membership and Key Person authority.
- A member's inherited folder access does not make them a direct assignee or Key Person.
