#!/usr/bin/env python3
"""
Main entry point for The Apparatus API server.
"""

import sys
import argparse
import uvicorn

def main():
    parser = argparse.ArgumentParser(description="The Apparatus - Multi-Model Chain Review System")
    parser.add_argument("--port", type=int, default=8001, help="Port to run the API server on")
    parser.add_argument("--host", default="0.0.0.0", help="Host to bind the server to")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload for development")

    args = parser.parse_args()

    # Start the FastAPI server
    uvicorn.run(
        "apparatus.api:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        access_log=True,
        log_level="info"
    )

if __name__ == "__main__":
    main()