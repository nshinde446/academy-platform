from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config.settings import get_settings
from app.core.logging.logger import setup_logging
from app.core.middleware.exception_handler import (
    general_exception_handler,
    http_exception_handler,
    validation_exception_handler,
)
from app.core.middleware.metrics import MetricsMiddleware, get_metrics_text
from app.core.middleware.request_id import RequestIDMiddleware
from app.core.middleware.teacher_allowlist import TeacherAllowlistMiddleware
from app.core.observability.sentry import init_sentry
from app.modules.academic.api.routes import router as academic_router
from app.modules.academic.api.syllabus_routes import router as syllabus_router
from app.modules.auth.api.routes import router as auth_router
from app.modules.teacher_portal.api.routes import me_router
from app.modules.teacher_portal.api.admin_routes import admin_router as teacher_accounts_router
from app.modules.teacher_portal.api.admin_leave_routes import leave_admin_router, leave_settings_router
from app.modules.teacher_portal.api.admin_weekend_routes import weekend_admin_router
from app.modules.teacher_portal.api.approvals_routes import approvals_router
from app.modules.teacher_portal.api.admin_assessment_routes import assessment_config_router
from app.modules.auth.api.access_routes import router as access_router
from app.modules.audit.api.routes import router as audit_router
from app.modules.monitoring.api.routes import router as monitoring_router
from app.modules.batch.api.routes import router as batch_router
from app.modules.classroom.api.routes import router as classroom_router
from app.modules.attendance.api.routes import router as attendance_router
from app.modules.attendance.integrations.biomax.routes import router as biomax_router
from app.modules.attendance.integrations.biomax.iclock import router as iclock_router
from app.modules.attendance.integrations.biomax.aidata import router as aidata_router
from app.modules.attendance.integrations.biomax.provisioning_routes import (
    router as biomax_provisioning_router,
)
from app.modules.attendance.integrations.etimeoffice.routes import (
    router as etimeoffice_router,
)
from app.modules.attendance.integrations.smartoffice.routes import (
    router as smartoffice_router,
)
from app.modules.analytics.api.routes import router as analytics_router
from app.modules.analytics.api.performance_routes import router as performance_router
from app.modules.events.api.routes import router as events_router
from app.modules.notifications.api.routes import router as notifications_router
from app.modules.reports.api.routes import router as reports_router
from app.modules.plugins.api.routes import router as plugins_router
from app.modules.ai.api.routes import router as ai_router
from app.modules.lectures.api.routes import router as lectures_router
from app.modules.materials.api.routes import router as materials_router
from app.modules.tests.api.routes import router as questions_router
from app.modules.tests.api.routes import tests_router
from app.modules.tests.api.routes import marks_router
from app.modules.student.api.routes import router as student_router
from app.modules.teacher.api.routes import router as teacher_router
from app.modules.staff.api.routes import router as staff_router
from app.modules.fees.api.routes import router as fees_router
from app.modules.payroll.api.routes import router as payroll_router

settings = get_settings()
logger = setup_logging()

# Must run before the app is constructed so the SDK can patch Starlette/FastAPI
# internals. No-ops when SENTRY_DSN is unset (local dev, CI).
init_sentry()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Application starting up")
    yield
    logger.info("Application shutting down")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestIDMiddleware)
app.add_middleware(MetricsMiddleware)
# Default-deny for teacher-only accounts: they may reach only /auth/* and /me/*.
app.add_middleware(TeacherAllowlistMiddleware)

app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, general_exception_handler)

app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
app.include_router(access_router, prefix=settings.API_V1_PREFIX)
app.include_router(audit_router, prefix=settings.API_V1_PREFIX)
app.include_router(monitoring_router, prefix=settings.API_V1_PREFIX)
app.include_router(academic_router, prefix=settings.API_V1_PREFIX)
app.include_router(syllabus_router, prefix=settings.API_V1_PREFIX)
app.include_router(student_router, prefix=settings.API_V1_PREFIX)
app.include_router(teacher_router, prefix=settings.API_V1_PREFIX)
app.include_router(staff_router, prefix=settings.API_V1_PREFIX)
app.include_router(fees_router, prefix=settings.API_V1_PREFIX)
app.include_router(payroll_router, prefix=settings.API_V1_PREFIX)
app.include_router(batch_router, prefix=settings.API_V1_PREFIX)
app.include_router(classroom_router, prefix=settings.API_V1_PREFIX)
app.include_router(lectures_router, prefix=settings.API_V1_PREFIX)
app.include_router(materials_router, prefix=settings.API_V1_PREFIX)
app.include_router(attendance_router, prefix=settings.API_V1_PREFIX)
app.include_router(biomax_router, prefix=settings.API_V1_PREFIX)
app.include_router(etimeoffice_router, prefix=settings.API_V1_PREFIX)
app.include_router(smartoffice_router, prefix=settings.API_V1_PREFIX)
app.include_router(biomax_provisioning_router, prefix=settings.API_V1_PREFIX)
# iclock devices POST to a fixed /iclock/* path — no API version prefix.
app.include_router(iclock_router)
# BioMax R6 (AIData) devices POST to a fixed /AIData.aspx — no API version prefix.
app.include_router(aidata_router)
app.include_router(questions_router, prefix=settings.API_V1_PREFIX)
app.include_router(tests_router, prefix=settings.API_V1_PREFIX)
app.include_router(marks_router, prefix=settings.API_V1_PREFIX)
app.include_router(events_router, prefix=settings.API_V1_PREFIX)
app.include_router(analytics_router, prefix=settings.API_V1_PREFIX)
app.include_router(performance_router, prefix=settings.API_V1_PREFIX)
app.include_router(notifications_router, prefix=settings.API_V1_PREFIX)
app.include_router(reports_router, prefix=settings.API_V1_PREFIX)
app.include_router(plugins_router, prefix=settings.API_V1_PREFIX)
app.include_router(ai_router, prefix=settings.API_V1_PREFIX)
app.include_router(me_router, prefix=settings.API_V1_PREFIX)
app.include_router(teacher_accounts_router, prefix=settings.API_V1_PREFIX)
app.include_router(leave_admin_router, prefix=settings.API_V1_PREFIX)
app.include_router(leave_settings_router, prefix=settings.API_V1_PREFIX)
app.include_router(weekend_admin_router, prefix=settings.API_V1_PREFIX)
app.include_router(approvals_router, prefix=settings.API_V1_PREFIX)
app.include_router(assessment_config_router, prefix=settings.API_V1_PREFIX)


@app.get("/health")
async def health_check():
    return {"status": "healthy", "version": "0.1.0"}


@app.get("/metrics")
async def metrics():
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(get_metrics_text(), media_type="text/plain")
