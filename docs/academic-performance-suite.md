# Academic Performance Suite — Analytics, Compiled Rank List, PTM, MATRIX

Source: `PRD_Analytics_RankList_PTM_MATRIX.pdf` (v1.0). This doc maps the PRD
onto the existing system and records where we deliberately go *beyond* it —
what a mature product would do — and why.

## 1. What already exists (and is reused, not rebuilt)

| PRD entity | Existing table | Notes |
|---|---|---|
| Test | `tests` (+ `test_batches` for multi-batch papers) | `scheduled_at`, `total_marks` |
| TestSubject | `test_subjects` (`total_marks` per subject) | |
| TestResult | `student_marks` (`is_absent`, `marks_obtained`, `max_marks`) | upload writes an **absent row for every batch member** not in the CSV |
| TestSubjectResult | `test_subject_marks` (`absent`, `marks_obtained`) | |
| Unmatched-row review | `test_import_review` | already "ID first, then review list" |
| TeacherBatch | `teacher_batch_mappings` + `teacher_batch_subject_mappings`, `teachers.user_id` | |
| Class attendance | `daily_attendance` (biometric day ledger, PRESENT/LATE/ABSENT) | real class attendance, not just test attendance |
| AuditLog | `audit_logs` via `audit_service` | |
| PDF | headless-Chromium service (`pdf_browser_service`) | static SVG charts render 1:1 |
| Excel | openpyxl (`ranklist_export`) | |

So the CSV → per-student result flow is done; the suite is a **read model +
policy layer + four products** on top of it.

## 2. Architecture

```
student_marks / test_subject_marks / daily_attendance        (facts, unchanged)
            │  performance_repository  (one bulk load per request, branch-scoped)
            ▼
performance_engine  (PURE: no DB) ── absent modes, aggregation, ranking,
            │                        tie-breaks, trends, flags, group scores
            ▼
services: analytics · compiled_rank · ptm · matrix   (+ policy resolution, scope)
            ▼
/api/v1/performance/*    →   /performance/* pages, PDF, Excel
```

* **One pure engine.** Every number on every screen, PDF, Excel and
  leaderboard comes from the same functions, so Module 1, 2, 3 and 4 can never
  disagree. It is unit-tested against the PRD §12 worked example verbatim.
* **Computed on read, snapshotted on save.** Volumes are small (tens of tests
  per batch per year), so analytics are computed live from facts — no
  pre-aggregated tables to drift. Anything a person *saves or shares* (compiled
  list, PTM report, closed competition) stores an immutable JSON snapshot plus
  the engine version and policy used.
* **Lives in the existing `analytics` module** (new `performance_*` files and a
  `/performance` router) rather than a 19th module.

## 3. Global rules, made concrete

* **Absent mode A/B** with precedence Competition > List > Batch > Global.
  Resolution returns the value **and its provenance** ("B — from batch 12th
  IMPULSE"), printed as the mode label on every output.
* **AB is a state, never a number.** The engine carries `attended: bool`; the UI
  renders `AB`; charts break the line.
* **"Conducted for this student"** = the student has a result row (marks or
  absent) for the test. The upload already writes rows for every batch member at
  upload time, so mid-period joiners are handled by construction — more
  accurate than a `join_date` field (which is often blank). `enrollment_date`,
  when set, is applied as an extra floor.
* **Normalise to %** whenever max marks differ (prod has 15-, 25-, 50-, 100- and
  200-mark papers side by side).

## 4. Beyond the PRD — what a mature product adds

1. **Data-quality guard (void tests).** A test where *nobody* attended is almost
   always "results not uploaded yet", not a real test (prod today: two such
   tests, 311 and 81 all-AB rows). The engine marks it **void**: excluded from
   averages, ranks, attendance and competitions, and listed as a warning with a
   link to upload results. Without this, one un-uploaded test turns a whole
   batch's attendance to 0% and every PTM flag red.
2. **Data fingerprints instead of "changed" flags.** Each test's results get a
   content fingerprint (count + max(updated_at) + sum of marks). Snapshots store
   the fingerprints they were built from; "Underlying data changed — regenerate"
   is computed by comparison, so it is never stale and needs no triggers.
3. **Explainable ranks and flags.** Each compiled row records *which tie-break
   step* separated it from its neighbour; each PTM flag records the rule and the
   numbers that fired it ("attendance 50% < 75%, marks −5 pp over 2 tests").
   Disputes are settled by the screen, not by a developer.
4. **Relative standing (percentile) next to raw %.** Raw % swings with paper
   difficulty; a student going 80%→60% on a much harder paper may have *improved*
   relative to the batch. Every test row shows the batch percentile, and the PTM
   adds "relative to batch" so a teacher does not misread a hard paper as a
   decline. (Trend flags still follow the PRD formula, so behaviour is as
   specified.)
5. **Privacy by construction.** Parent View is a separate, server-redacted DTO
   (no other names, no flags, no notes) — not a client-side `hide`. Shared
   reports carry a revocable share row, re-checked against current teacher
   assignment on every open.
6. **Scope is one server-side function.** `performance_scope(user)` →
   all batches (admin/academic head) or the teacher's assigned batches
   (`teacher_batch_mappings` ∪ `teacher_batch_subject_mappings`). Every route,
   export and chart endpoint passes through it; tests assert a teacher gets 403
   on another batch's student, list, report, export and leaderboard.
7. **Engine version on snapshots.** If a rule changes later, old PTM PDFs and
   compiled lists still reproduce exactly what was shown at the meeting.
8. **Fair-play guards everywhere Option B is used.** Minimum attendance for
   ranking (compiled), participation minimum (MATRIX), and "fewer than 2 attended
   tests → no trend" (PTM) all come from one policy row.
9. **Balanced-group assist for MATRIX** (PRD Phase 3, cheap with the engine):
   snake-draft by prior Average % to propose even groups; the teacher can accept,
   shuffle or ignore. Groups remain a teacher decision.
10. **Charts that print.** One small SVG chart kit, used on screen and inside the
    PDF; series are distinguished by dash pattern and marker shape, not colour
    alone, so A4 black-and-white prints stay readable.

## 5. Policy (one row per scope)

`performance_policies(branch_id, batch_id NULL=global, absent_mode,
min_rank_attendance_pct, priority_subjects[], thresholds{})` — batch rows
override only the fields they set. Thresholds (all admin-editable):

| key | default | used by |
|---|---|---|
| `attendance_high` / `attendance_medium` | 85 / 70 | M1 indicator |
| `trend_flat_pp` | 3 | M1 trend label |
| `ptm_attendance_low` | 75 | M3 flags |
| `ptm_falling_pp` | 5 | M3 halves rule |
| `matrix_participation_pct` | 60 | M4 eligibility |
| `min_rank_attendance_pct` | 50 | M2 Option B |

Default global mode is **B** (the PRD's worked example and the fairer choice for
a coaching academy where students miss tests for school exams).

## 6. Delivery slices

| Slice | Contents | Migration |
|---|---|---|
| 1 | Engine + policy + scope + Module 1 (student, batch, academy) + chart kit | 0077 |
| 2 | Compiled rank list: create/save/snapshot/regenerate-diff, subject tabs, PDF + Excel | 0078 |
| 3 | PTM: teacher/parent views, flags + talking points, notes, share, batch summary, PDF | 0079 |
| 4 | MATRIX: competitions, group builder + name pool + balanced assist, lock, live leaderboard, close/winner, certificate, history | 0080 |

Each slice ships as its own PR, deploys, and is verified on prod before the next.

## Slice 3 notes — PTM report (as built)

* **One batch load per request.** `ptm_service._context` loads marks, members
  and the day ledger for the whole batch once; the batch summary and a
  whole-batch generate reuse it, so 100+ students stay a handful of queries.
* **Attendance basis.** Class attendance (biometric day ledger) when the
  student has any rows in the period; otherwise test attendance, with a note
  on the report (PRD §5.7). The flag's "why" names the basis.
* **Parent View is redacted on the server** (`view=parent`), and the PDF is
  rendered only from that redacted view: no other students' names, no flag
  colour/rule, no private notes (notes reach the PDF only via the opt-in toggle).
* **Snapshots + fingerprints** as in slice 2: "Outdated — regenerate" also
  fires when a *new* test with results lands inside the report period.
  Regenerate keeps the teacher's talking point, notes, outcome and state.
* **Workflow:** Generated → Shared (admin → a teacher assigned to the batch;
  appears under "Shared with me") → Discussed (outcome recorded). Access is
  re-checked against the batch on every read, so unassigning a teacher removes
  their access to reports shared earlier.
* **Deliberately deferred:** the optional "teacher requests need admin
  approval" setting (PRD default is off for assigned batches) and a background
  job for very large batch PDFs. Batch generate/print is capped at 250 per
  call and rendered synchronously (move to a Celery job if prod timings say so).

## Slice 4 notes — MATRIX competition (as built)

- **One competition per batch per month** (`matrix_competitions`, mig 0080). States DRAFT → ACTIVE (Lock & Start) → CLOSED (winner frozen into `result`). Admin can unlock only while no test has counted, and reopen a closed one only with a reason (audit-logged).
- **Mode is fixed at lock.** Default comes from the batch policy (Competition > Batch > Global); `mode_source` records which. Mode B adds a participation minimum (default 60% of member-test slots) — below it a group shows but can't win.
- **Size rules (PRD §6.6)** live in `matrix_service.layout_issues` and are mirrored client-side in `_lib/matrix.ts` for live feedback; the server is authoritative at lock. At most one smaller group (≥3 for size 5, ≥6 for size 10) *or* one +1 group when the admin allows it.
- **Membership windows.** `counts_from` (late joiner, = join day) and `left_on` (cancelled admission) bound which tests count per member; nothing is deleted, so history stays explainable.
- **Balanced suggestion** = snake draft by each student's prior-90-day average; it is a proposal the teacher edits, never auto-applied.
- **Tests counted**: every non-void test of the month by default, or an admin's manual list (covers a test uploaded after month end). Void tests (nobody attended) are listed as left out.
- **Ties**: score → % of max → member attendance → latest test; still tied = joint winners (each gets a certificate).
- Deferred: WhatsApp winner announcement.

## Slice 5 notes — workflows (as built)

Migration **0081**. Settings live on the academy (global) policy row only — a batch override can't change them.

- **PTM request approval** (`ptm_request_approval`, default off, PRD 5.3). Off: teachers generate for their batches instantly. On: teacher `POST /ptm` is refused (403) and the New report page shows *Request*; admins get a bell notification; *Approve & generate* creates the reports already shared with the teacher (notified), *Decline* needs a note (notified), the teacher can withdraw while pending. Requests of `BACKGROUND_FROM` (30) students or more are generated by a background job.
- **Background PDF jobs** (`perf_jobs`, PRD 5.7). From 30 students the New report page queues `PTM_BATCH`: the Celery worker generates the reports (progress every 10), renders one PDF with a cover page, stores it (`performance/jobs/<id>.pdf`) and notifies the requester. Files expire after 7 days. The worker replays the requester's scope snapshotted at request time, so a job never reaches a batch they couldn't. Hourly `performance.housekeeping` fails stuck jobs (running > 45 min, queued > 2 h) and deletes expired files.
- **MATRIX month end** (`matrix_auto_close_days`, default 3; 0 = manual). The same hourly task reminds the teacher and creator once when the period ends, then closes the competition after the grace period (`auto_closed` in the frozen result, `closed_by` empty), notifying the winner. Reopen clears the reminder.
- **Classroom display** `/performance/matrix/[id]/display`: full-screen, read-only, big type, refreshes every minute; winner screen after close. No student login exists (PRD: no parent login), so this is the student-facing view.
- **Group progress chart**: cumulative score per group after each test (`progress` on each leaderboard row).
- **Notifications deep-link** from the bell (`lib/notification-links.ts`): `ptm_report`, `ptm_reports`, `ptm_request`, `perf_job`, `matrix`. Sharing a report now notifies the teacher too.
