from fastapi import APIRouter

from config import get_settings
from core.response import ok

router = APIRouter(tags=["system"])


@router.get("/", summary="Service root")
async def root():
    settings = get_settings()
    return ok(
        {
            "service": settings.app_name,
            "version": settings.version,
            "docs": "/docs",
            "health": "/health",
        }
    )


@router.get("/health", summary="Liveness check")
async def health():
    settings = get_settings()
    return ok({"ok": True, "version": settings.version, "use_stubs": settings.use_stubs})
