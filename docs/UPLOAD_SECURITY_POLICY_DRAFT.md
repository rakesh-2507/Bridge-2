# Bridge 2.0 — Upload Security Policy

Status: Proposed initial-release policy. The extension allowlist is not yet confirmed.

## 1. Proposed initial file allowlist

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
- Generate storage object keys independently of the original filename.
- Keep the original filename only as display metadata after safe normalization.
- Do not execute, render inline or automatically extract uploaded content on the API server.
- Do not automatically extract ZIP archives in the initial release.
- Apply malware scanning before making files available for download where the deployment supports it; define quarantine/failure behavior before production.
- Never expose internal object-storage keys in API responses.

## 3. Upload outcome behavior

- Preserve the approved partial-success behavior: valid files can succeed while invalid files fail individually.
- A file failing extension, MIME, signature, malware or size validation receives a per-item failure code.
- If the aggregate batch size exceeds 500 MiB, reject the entire batch before accepting any item.
- A retry revalidates the replacement payload and cannot duplicate successful sibling items.
- Keep the allowlist and size limits configurable in server-side settings; the frontend is informational only.

## 4. Open decisions

- Confirm or amend the proposed extension allowlist.
- Decide whether malware scanning is mandatory at launch and select the scanner/quarantine workflow.
- Decide whether additional archive formats (such as .7z) are required; do not enable them by default.