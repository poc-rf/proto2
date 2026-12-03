"""Serve the connected workspace and redirect legacy entry URLs."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse


def routes(directory: Path) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    @router.get("/")
    @router.get("/index.html")
    @router.get("/prototype.html")
    def workspace_entry() -> RedirectResponse:
        return RedirectResponse("/workspace", status_code=307)

    @router.get("/workspace", response_class=HTMLResponse)
    def workspace_page() -> str:
        try:
            html = (directory / "index.html").read_text(encoding="utf-8")
        except FileNotFoundError as error:
            raise HTTPException(status_code=503, detail="Build the frontend with pnpm --dir frontend build") from error
        marker = '<meta name="recipeforge-api" content="/api">'
        return html.replace("</head>", f"  {marker}\n</head>", 1)

    return router
