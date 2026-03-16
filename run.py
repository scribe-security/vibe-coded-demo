#!/usr/bin/env python3
"""Entry point: run the FastAPI server."""
import uvicorn

if __name__ == "__main__":
    # SECURITY FIX: Bind to localhost and disable auto-reload to reduce unintended exposure and dev-mode risks.
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=False)
