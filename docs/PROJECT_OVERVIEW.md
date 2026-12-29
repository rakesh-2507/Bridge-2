# Bridge 2.0 — Project Overview

## Purpose

Bridge 2.0 is a project execution and document management system. Admins define reusable project templates. Coordinators configure projects, assign members and Key Persons, manage schedules, and monitor delivery. Project members work inside assigned folder areas. Key Persons maintain official folder progress.

## Organization scope

The first release supports one organization with multiple Admin users. The data model should avoid assumptions that prevent a future multi-organization extension, but multi-tenant infrastructure is out of scope for the initial release.

## Application roles

- **Admin:** manages users, system roles, templates and project creation; can perform authorized project administration.
- **Coordinator:** manages assigned projects, members, work-role assignments, folder assignments, schedules, Key Persons, delays and lifecycle actions.
- **Project Member:** works in permitted project folders.
- **Key Person:** a project member designated for one official folder; updates that folder's official progress.

System roles are separate from template work roles such as Developer, Researcher or QA Engineer.

## Project hierarchy

Project → Folders → Subfolders → Files.

Template-generated folders are official planned work items. Members may also create working folders and nested folders within their permitted areas. Member-created folders do not contribute to official project progress or project end-date calculation.

## Project lifecycle

- DRAFT
- ACTIVE
- ON_HOLD
- COMPLETED
- CANCELLED

A DRAFT project becomes ACTIVE automatically when required work roles, official folder assignments, Key Persons and schedule validations are complete.

Projects are not automatically completed when progress reaches 100%; the Coordinator reviews and confirms completion.

## Progress

Key Persons manually update official folder progress from 0 to 100 percent with a note. File uploads do not change progress.

Overall project progress is duration-weighted using the baseline duration of official leaf folders, captured when the project activates. Schedule extensions and hold/resume cycles do not silently alter those baseline weights.

## Scheduling

All durations use calendar days, including weekends and holidays. Folder dates are inclusive. Initial dependency support is proposed as Finish-to-Start (FS). Parent schedules bound child schedules. Project end date is calculated from official template-generated folders.

## File storage

File bytes are stored outside PostgreSQL in configured file/object storage. PostgreSQL stores file metadata, version history, ownership and storage keys.
