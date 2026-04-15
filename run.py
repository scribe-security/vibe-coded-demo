#!/usr/bin/env python3
"""Entry point: run the FastAPI server."""
import os

import uvicorn

# SECURITY FIX: default to localhost so PAT-backed endpoints are not exposed on all interfaces
if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        reload=os.getenv("RELOAD", "true").lower() == "true",
    )
