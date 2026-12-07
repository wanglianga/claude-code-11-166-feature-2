"""FastAPI entrypoint."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routers import auth as auth_router
from .routers import catalog as catalog_router
from .routers import common as common_router
from .routers import review as review_router
from .routers import registrar as registrar_router
from .routers import students as students_router
from .routers import transcript as transcript_router
from .routers import verify as verify_router
from .seed import init_db

app = FastAPI(
    title="高校履修、绩点与成绩单更正办理 API",
    version="2.0.0",
    description=(
        "在候选路线毕业预审之上，增加课程尝试、双重修政策（最高有效/最近有效）、"
        "整数 0-100 成绩与精确 GPA、成绩单更正案（证据→独立教务核准→成案发布）、"
        "不可拆关联组原子处理、不可变 HTML 正式成绩单、本地收件登记与核验端。"
        "正式生效办法采用成案发布（多课齐核后一次原子生效并签发完整单）。"
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router.router)
app.include_router(catalog_router.router)
app.include_router(common_router.router)
app.include_router(students_router.router)
app.include_router(review_router.router)
app.include_router(registrar_router.router)
app.include_router(transcript_router.router)
app.include_router(verify_router.verify_router)
app.include_router(verify_router.inbox_router)


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.get("/")
def root():
    return {
        "app": "degree-audit-transcript",
        "audit_protocol": "candidate-route",
        "transcript_release_protocol": "bundled_case",
        "retake_policies": ["highest_valid", "latest_valid"],
        "status": "ok",
    }
