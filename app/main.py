from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.database import create_tables
from app.routers import config, github

app = FastAPI(
    title="GitHub Integration App",
    description="Browse and edit GitHub issues with style",
    version="1.0.0",
)

# Create DB tables on startup
create_tables()

# Routers
app.include_router(config.router)
app.include_router(github.router)

# Serve static frontend
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", include_in_schema=False)
async def serve_spa():
    return FileResponse("static/index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}
