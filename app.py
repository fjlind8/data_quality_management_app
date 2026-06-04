import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse

from server.db import pool, init_schema
from server.routes import metadata, triage, tables


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open(wait=True, timeout=30.0)
    try:
        init_schema()
    except Exception as e:
        print(f"Schema init warning: {e}")
    yield
    pool.close()


app = FastAPI(title="Data Quality Management", lifespan=lifespan)

app.include_router(tables.router, prefix="/api")
app.include_router(metadata.router, prefix="/api")
app.include_router(triage.router, prefix="/api")


@app.get("/api/health")
def health():
    return {"ok": True}


frontend_dir = os.path.join(os.path.dirname(__file__), "frontend", "dist")
if os.path.isdir(frontend_dir):
    assets_dir = os.path.join(frontend_dir, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"error": "not found"}, status_code=404)
        index = os.path.join(frontend_dir, "index.html")
        if os.path.isfile(index):
            return FileResponse(index)
        return JSONResponse({"error": "frontend not built"}, status_code=404)
