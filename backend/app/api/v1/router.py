from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.health import router as health_router
from app.api.v1.pdf import router as pdf_router
from app.api.v1.records import router as records_router

router = APIRouter()
router.include_router(health_router)
router.include_router(auth_router)
router.include_router(records_router)
router.include_router(pdf_router)
