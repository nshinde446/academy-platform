"""Celery application + beat schedule.

This is the previously-missing infra: the codebase had Celery installed and
orphan task stubs but no app factory, no beat, no worker. The first real
periodic job is the nightly absent sweep (per branch, at that branch's local
23:30). Run with:

    celery -A app.core.jobs.celery_app.celery_app worker -B -l info

``-B`` runs the embedded beat scheduler. The sweep beat fires every 15 minutes;
each run marks only the branches whose *local* time is in the 23:00–23:59 hour,
and the sweep is idempotent so repeated firings in that window are harmless.
"""

from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.core.config.settings import get_settings

settings = get_settings()

celery_app = Celery(
    "academy",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    # Beat itself ticks in UTC; per-branch local 23:30 is resolved inside the
    # task from each branch's timezone.
    beat_schedule={
        "attendance-nightly-absent-sweep": {
            "task": "attendance.nightly_absent_sweep",
            "schedule": crontab(minute="*/15"),
        },
        # Per-lecture-end absent notify: mark+notify 120 min after a student's LAST
        # scheduled lecture. Fires every 15 min; the service only finalizes students
        # whose day of classes is done, and it's WhatsApp-gated per batch — so it's
        # a no-op for branches/batches that haven't enabled WhatsApp.
        "attendance-post-lecture-absent-notify": {
            "task": "attendance.post_lecture_absent_notify",
            "schedule": crontab(minute="*/15"),
        },
        # eTimeOffice is cloud/pull — poll its rolling lookback every 10 min.
        # No-op when ETO_ENABLED is false, so it's safe to always schedule.
        "attendance-etimeoffice-poll": {
            "task": "attendance.etimeoffice_poll",
            "schedule": crontab(minute="*/10"),
        },
        # SmartOffice is cloud/pull too — poll every 2 min for near-real-time
        # attendance. No-op when SMARTOFFICE_ENABLED is false, so always safe to
        # schedule; dedup makes the overlapping windows harmless.
        "attendance-smartoffice-poll": {
            "task": "attendance.smartoffice_poll",
            "schedule": crontab(minute="*/2"),
        },
        # Notification pipeline: consume emitted events -> queue -> deliver.
        # Safe to always schedule — WhatsApp sends are gated behind
        # WHATSAPP_ENABLED (default off), so this is a no-op charge-wise until a
        # token is set and the flag is flipped on.
        "notifications-process-pipeline": {
            "task": "notifications.process_pipeline",
            "schedule": crontab(minute="*/5"),
        },
        # Morning "your lectures today" reminders. Beat fires every 15 min; each
        # branch triggers only in its local reminder hour. Gated on the branch
        # WhatsApp master toggle, so it's a no-op for branches that haven't
        # enabled it.
        "notifications-lecture-reminders": {
            "task": "notifications.lecture_reminders",
            "schedule": crontab(minute="*/15"),
        },
        # Staff attendance policy: hourly re-judge of today's staff days (picks up
        # same-day lecture reschedules / no-shows); finalises yesterday at local
        # 00:xx. Never rewrites older days (explicit admin recalculation only).
        "attendance-staff-policy-refresh": {
            "task": "attendance.staff_policy_refresh",
            "schedule": crontab(minute="20"),
        },
        # Fees auto-overdue: mark past-due installments OVERDUE once a day. Beat
        # fires hourly; each branch triggers only in its local 06:00 hour, and the
        # sweep is idempotent so extra firings are no-ops.
        "fees-mark-overdue": {
            "task": "fees.mark_overdue",
            "schedule": crontab(minute="0"),
        },
        # Performance suite: fail stuck background jobs, delete expired PTM PDFs,
        # MATRIX month-end reminders + auto-close (branch-local dates). Hourly;
        # idempotent.
        "performance-housekeeping": {
            "task": "performance.housekeeping",
            "schedule": crontab(minute="35"),
        },
    },
    # Explicit import so the worker registers our tasks without autodiscover.
    # ``app.main`` is imported first so the worker loads the *full* SQLAlchemy
    # model registry (every router pulls in its models). Without it a task that
    # touches a cross-module FK — e.g. emitting an AcademicEvent whose
    # ``teacher_id`` references the teachers table — fails at flush with
    # NoReferencedTableError, because the referenced model was never imported in
    # the worker process. The web app gets this for free via router registration.
    imports=(
        "app.main",
        "app.modules.attendance.jobs.tasks",
        "app.modules.notifications.jobs.tasks",
        "app.modules.fees.jobs.tasks",
        "app.modules.analytics.jobs.tasks",
    ),
)
