#!/usr/bin/env python3
"""Entry point: run the FastAPI server."""
import uvicorn

if __name__ == "__main__":
    # SECURITY FIX: Default to localhost binding to avoid unintentionally exposing the app/API to untrusted networks.
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
