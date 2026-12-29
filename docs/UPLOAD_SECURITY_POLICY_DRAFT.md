# Bridge 2.0 — Upload Security Policy

Status: Initial-release security policy. Malware scanning/quarantine (D-040), the file-type allowlist (D-041), quarantine evidence retention (D-044), and ClamAV as the initial self-hosted scanner (D-045) are confirmed.

## 1. Approved initial file allowlist (D-041)

| Category | Extensions |
|---|---|
| Documents | .pdf, .doc, .docx, .txt |
| Spreadsheets | .xls, .xlsx, .csv |
| Presentations | .ppt, .pptx |
| Images | .jpg, .jpeg, .png, .gif, .webp |
| Archives | .zip |

Excluded by default: executable files, scripts, macro-enabled Office formats (including .docm, .xlsm and .pptm), disk images and unknown/binary formats. Additional formats require explicit configuration and security review.

## 2. Required server-side validation

- Treat the client filename, extension and Content-Type as untrusted input.
- Validate extension against the configured allowlist.
- Detect and validate actual file signature/content; reject extension/content mismatches.
- Validate detected MIME type against the allowed type for that extension.
- Enforce the approved 100 MiB per-file, 500 MiB per-batch and 20-file limits on the backend.
- Reject path traversal, null-byte and malformed filenames; store generated object keys rather than user-supplied paths.
- Generate opaque storage keys independently of the original filename; the key must not expose a physical path. Release 1 stores bytes on the application server's private local filesystem through the storage service adapter, not in a public static directory.
- Keep the original filename only as display metadata after safe normalization.
- Do not execute, render inline or automatically extract uploaded content on the API server.
- Do not automatically extract ZIP archives in the initial release.
- Malware scanning is mandatory for every uploaded file and every new document version. The file bytes and version metadata remain quarantined/unavailable until a scanner returns CLEAN.
- Only a CLEAN version may be downloaded. The API must deny download and preview for PENDING_SCAN, INFECTED or SCAN_FAILED versions.
- If a new version is uploaded, keep the prior CLEAN current version as the document's current downloadable version until the new version is CLEAN. Promote the new version to current atomically only after a CLEAN result. If no prior clean version exists, the document has no downloadable current version while scanning.
- INFECTED files are rejected, retained only in isolated private quarantine for 30 days from the scanner detection timestamp (D-044), and the uploader is notified. After 30 days, an internal idempotent cleanup job permanently deletes the bytes while preserving scan metadata and audit history. They must never be released to project members.
- Scanner errors, timeouts or unavailability fail closed: retain the file in quarantine with SCAN_FAILED (or retry-pending operational state); never treat an unknown result as CLEAN. Retry scanning operationally without requiring the user to upload again. Notify the uploader if the file cannot be scanned and remains unavailable.
- Store scan status, scan completion timestamp, scanner identifier/version and a safe result code for each immutable document version. Do not store raw scanner output or expose internal quarantine/storage keys through APIs.
- Never expose internal storage keys or local filesystem paths in API responses. Only authorized download endpoints may stream CLEAN content.

## 3. Upload outcome behavior

- Preserve the approved partial-success behavior: valid files can succeed while invalid files fail individually.
- A file failing extension, MIME, signature, malware or size validation receives a per-item failure code.
- If the aggregate batch size exceeds 500 MiB, reject the entire batch before accepting any item.
- A retry revalidates the replacement payload and cannot duplicate successful sibling items.
- Keep the allowlist and size limits configurable in server-side settings; the frontend is informational only.

## 4. Soft-deleted document storage retention (D-043)

- When an eligible document is soft-deleted, retain its stored file bytes for 90 days from the document's `deleted_at` timestamp.
- After the 90-day period, a scheduled cleanup process permanently deletes the document's stored version bytes, but only after confirming no active document/version references the storage object.
- Keep document/version metadata, uploader attribution and audit history in PostgreSQL after byte deletion. Do not expose storage keys or local paths.
- This rule applies to soft-deleted documents; infected/quarantined upload evidence has a separate retention policy and is not implicitly covered by the 90-day rule.
- The cleanup process must be idempotent, log successful/failed cleanup outcomes and safely retry transient filesystem errors.

## 5. Quarantine evidence retention (D-044)

- Retain INFECTED bytes in isolated private quarantine for 30 days from the scanner detection timestamp, then permanently delete the bytes through an internal idempotent cleanup job.
- Preserve document/version metadata, scan results and audit history after byte deletion; use the existing per-version physical cleanup timestamp to record successful deletion.
- PENDING_SCAN remains quarantined until scanning completes. SCAN_FAILED remains quarantined and is retried operationally; the 30-day infected retention rule applies only after an INFECTED result.
- This is separate from D-043's 90-day retention for soft-deleted documents.

## 6. ClamAV scanner integration (D-045)

- ClamAV is the initial self-hosted malware scanning engine for Release 1.
- Run ClamAV within the application's controlled environment and scan files from private local quarantine; do not send project files to a public scanning service.
- Invoke ClamAV only through an internal scanner adapter/worker. Public APIs expose safe per-version scan status, not scanner commands, raw output or quarantine paths.
- Keep the adapter replaceable so another scanner can be adopted later without changing document APIs or business workflows.
- A ClamAV CLEAN result is required before a version can be downloaded. Scanner outage, timeout or error remains fail-closed as specified by D-040.
- ClamAV signatures must be kept updated and scanner health monitored. Exact deployment placement, update cadence, resource limits, timeouts, retry schedule and alerts remain operational implementation settings.
- ClamAV does not guarantee detection of every malicious file; file allowlisting, signature validation, quarantine, authorization and non-execution safeguards remain mandatory.

## 7. Remaining operational decisions

- Finalize ClamAV deployment details: service placement, signature update cadence, resource limits, health monitoring, scan timeout/retry policy and operational alerts.
- Additional archive formats (such as .7z) are not allowed in Release 1; any future addition requires explicit security review and a new decision.