# AI Agent Guide for vmix-panel

## Purpose
This repository is a small FastAPI-based vMix control gateway with a minimal static frontend. The AI agent should focus on the backend service, configuration flow, and the vMix TCP client rather than inventing a larger architecture.

## Key files
- `app.py` – FastAPI application entrypoint, loads `config.json`, mounts static files, exposes REST API endpoints, manages vMix client lifecycle, and broadcasts WebSocket messages.
- `vmix_client.py` – TCP client for vMix. Handles connect/disconnect, send commands, request XML status, and parse vMix status responses.
- `config.json` – runtime configuration file. Defaults are created if missing.
- `static/` – frontend assets served by the backend.

## Architecture
- The backend runs as a FastAPI app (`app.py`) and is expected to be launched with `uvicorn app:app`.
- `app.py` initializes the `VMixClient` during the FastAPI lifespan and keeps one global `vmix_client` instance.
- WebSocket clients are tracked in `websocket_connections` and receive status updates and SMC/MIDI events.
- `vmix_client.py` communicates with vMix over TCP and parses XML responses.

## Project conventions
- This is a lightweight script-style Python app, not a packaged module.
- Use existing runtime config values from `config.json`, and preserve the intentional port migration from `8089` to `8099`.
- Prefer small, focused changes over major refactors unless the repo is explicitly being converted to a larger framework.

## Suggested development command
- `uvicorn app:app --host 0.0.0.0 --port 5050 --reload`

## Notes for the agent
- There is no README or tests in this repo.
- Do not assume there is a separate frontend framework; the UI is static files under `static/`.
- Preserve the existing behavior around `load_config`, `save_config`, and the `on_status_change` callback.
- If adding any runtime behavior, update `config.json` defaults carefully and keep schema compatible with `VMixSettings`.

## When to ask for clarification
- If a change affects environment assumptions (Raspberry Pi, port binding, or vMix host/port values).
- If the new behavior requires separate testing or deployment guidance.
