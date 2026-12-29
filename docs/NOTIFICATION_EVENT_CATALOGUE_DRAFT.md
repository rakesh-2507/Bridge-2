# Bridge 2.0 — In-App Notification Event Catalogue

Status: Draft implementation catalogue for the confirmed Release 1 in-app-only channel. Notification panel, recipient privacy, unread state and read timestamps are confirmed. Email and notification preference controls are excluded.

## 1. General rules

- Create notifications only after the triggering business transaction commits; use a transactional outbox if event processing is asynchronous.
- Each logical event/target/recipient combination has a deterministic, unique deduplication key. Retried jobs must not create duplicate notifications.
- Store a short title, concise message, event_type, optional project_id and a typed reference to the related resource.
- Never include secrets, private account data or file contents in notification text.
- A notification is a navigation hint, not an authorization grant. Recheck access when the user opens the referenced resource.
- List, unread count, mark-read and mark-all-read APIs always filter by the authenticated recipient.
- New notifications are unread by default. Marking read sets read_at; marking unread is not in Release 1.
- Notifications are mandatory workflow messages in Release 1. No per-event preferences or email delivery are included.
- Do not delete notification history as a side effect of project/member removal.
- Retain notification rows for one year from `created_at` (D-047). An idempotent scheduled cleanup job permanently deletes rows older than the retention window.
- Cleanup applies only to notification rows; it must not delete audit logs, project status/progress/schedule history, comments, documents, or other business records.
- Cleanup must be safely repeatable and processed in bounded batches. Expired notifications may disappear from the user's panel and unread count.

## 2. Initial event catalogue

| Event type | Trigger | Recipient(s) | Reference |
|---|---|---|---|
| PROJECT_COORDINATOR_ASSIGNED | Coordinator is assigned/replaced for a project | Newly assigned Coordinator | Project |
| PROJECT_ACTIVATED | DRAFT project becomes ACTIVE | Active project members | Project |
| PROJECT_ON_HOLD | Project enters ON_HOLD | Active project members | Project |
| PROJECT_RESUMED | Project resumes ACTIVE | Active project members | Project |
| PROJECT_COMPLETION_READY | All official template folders reach 100% | Coordinator | Project |
| PROJECT_END_DATE_REACHED | Calculated project end date is reached and official folders remain incomplete | Coordinator | Project |
| PROJECT_COMPLETED | Coordinator confirms completion | Active project members | Project |
| PROJECT_CANCELLED | Project is cancelled | Active project members | Project |
| PROJECT_REOPENED | Completed/cancelled project is selectively reopened | Active project members; optionally limit folder-specific detail to affected assignees | Project |
| PROJECT_MEMBER_ADDED | Coordinator adds a member | Newly added member | Project |
| FOLDER_ASSIGNMENT_ADDED | Direct folder assignment is created | Newly assigned member | Folder |
| FOLDER_ASSIGNMENT_REVOKED | Direct folder assignment is revoked while the recipient can still receive messages | Affected member and Coordinator | Folder |
| KEY_PERSON_ASSIGNED | A member becomes Key Person | Selected Key Person | Folder |
| KEY_PERSON_PENDING | Folder has multiple direct assignees and needs Coordinator selection | Coordinator | Folder |
| FOLDER_OVERDUE | Official folder passes planned end date below 100% | Coordinator and exact folder Key Person | Folder |
| FOLDER_DELAY_REQUESTED | Key Person submits delay explanation | Coordinator | Folder / delay request |
| FOLDER_DELAY_DECIDED | Coordinator approves/rejects delay request | Requesting Key Person | Folder / delay request |
| MEMBER_LEAVE_REQUESTED | Member submits leave request | Coordinator | Membership request |
| MEMBER_LEAVE_DECIDED | Coordinator approves/rejects leave request | Requesting member (when still eligible to receive) | Membership request |
| MEMBER_REJOIN_REQUESTED | Former member submits rejoin request | Coordinator | Membership request |
| MEMBER_REJOIN_DECIDED | Coordinator approves/rejects rejoin request | Requesting user | Membership request |
| USER_DEACTIVATED_IMPACT | Admin deactivates a user and project assignments are affected | Coordinators of affected projects | Project / affected folder |

Events that have multiple recipients create one notification row per recipient, each with its own deduplication key.

## 3. Deduplication key

Use a stable key derived from the domain event identifier, event type, target reference and recipient user ID, for example:

`<event_id>:<event_type>:<reference_type>:<reference_id>:<recipient_user_id>`

Do not use only event_type + reference_id; the same folder may legitimately become overdue again after an approved schedule revision. Use a distinct event ID for each occurrence.

Enforce uniqueness in PostgreSQL with `UNIQUE(deduplication_key)`. The application should use insert-on-conflict semantics and return the existing notification for a duplicate.

## 4. Read APIs and response fields

Initial endpoints:
- `GET /notifications` — paginated current-recipient notifications, newest first; supports unread-only filtering.
- `GET /notifications/unread-count` — unread count for current recipient.
- `PATCH /notifications/{notification_id}/read` — mark one own notification read.
- `POST /notifications/mark-all-read` — mark all own unread notifications read.

Suggested notification item fields:

```json
{
  "id": "uuid",
  "event_type": "FOLDER_DELAY_REQUESTED",
  "title": "Delay explanation submitted",
  "message": "A Key Person submitted a delay explanation for a folder.",
  "project_id": "uuid",
  "reference": {
    "type": "folder_delay_request",
    "id": "uuid"
  },
  "is_read": false,
  "read_at": null,
  "created_at": "2026-12-29T10:00:00Z"
}
```

Do not return deduplication_key to the client.

## 5. Event delivery reliability

- For synchronous domain operations, insert notification rows in the same database transaction where practical.
- For background/scheduled jobs, persist a domain event/outbox row transactionally and let a worker create recipient notifications idempotently.
- Worker retries must be safe; unique deduplication_key is the final duplicate guard.
- If notification creation fails, do not roll back an already committed business action; retry from the outbox.
- Record processing failures operationally without exposing internal errors to end users.
- Scheduled events (folder overdue, project end date) must be generated once per schedule occurrence; a revised due date creates a new event occurrence.

## 6. Items requiring later operational definition

- Exact cleanup batch size, schedule cadence and operational monitoring for the confirmed one-year notification retention policy (D-047).
- Exact title/message copy and localization strategy.
- Whether optional browser push notifications are ever added; not included in Release 1.

## 7. Membership removal and notification history

- Do not delete or hide existing notification rows when a user's project membership is removed, a user leaves a project, or a membership is otherwise revoked.
- Notifications remain visible only to their original recipient in that recipient's own notification history, subject to the one-year retention rule (D-047).
- A notification is only a navigation hint. Opening a project, folder, document or request referenced by an old notification must re-evaluate current authentication, membership, assignment, lifecycle and resource permissions.
- If access has been revoked, the destination returns the normal inaccessible-resource response; the notification must never recreate membership, assignments, roles or access.
- New notifications after removal are generated only when the event catalogue explicitly identifies the user as an eligible recipient (for example, a decision on their own pending request). Do not send general project-member notifications to former members.
