"""
Serves the frontend for CodeBuddy2API management interface.
"""
import os
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

router = APIRouter()

# Resolve frontend/admin.html against the repository root.
# This file lives at src/api/routers/frontend.py — repo root is parents[3].
# (It used to live at src/frontend_router.py where parents[1] was the root;
#  step 7 of the structure refactor moved the file and adjusted this path.)
FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend"
HTML_FILE_PATH = str(FRONTEND_DIR / "admin.html")
ASSETS_DIR = str(FRONTEND_DIR / "assets")

@router.get("/", response_class=FileResponse, include_in_schema=False)
async def serve_frontend():
    """Serves the CodeBuddy2API admin interface."""
    if not os.path.exists(HTML_FILE_PATH):
        return "Frontend file not found. Please ensure frontend/admin.html exists."

    # 添加缓存控制头，防止浏览器缓存
    headers = {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Pragma": "no-cache",
        "Expires": "0"
    }
    return FileResponse(HTML_FILE_PATH, media_type="text/html", headers=headers)

@router.get("/admin", response_class=FileResponse, include_in_schema=False)
async def serve_admin():
    """Alternative route for admin interface."""
    if not os.path.exists(HTML_FILE_PATH):
        return "Frontend file not found. Please ensure frontend/admin.html exists."

    # 添加缓存控制头，防止浏览器缓存
    headers = {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Pragma": "no-cache",
        "Expires": "0"
    }
    return FileResponse(HTML_FILE_PATH, media_type="text/html", headers=headers)
