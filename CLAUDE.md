# tesco-agent

Standalone FastAPI service for Tesco grocery ordering. Runs in Docker on the same VM as whatsapp-mcp. All state stored in Yolanda. Serves any frontend (WhatsApp, Claude Desktop, ChatGPT, curl).

## Stack
- FastAPI + uvicorn, port 8090
- Playwright (Chromium, headless) — tesco_browser.py
- Anthropic Python SDK — tesco_agent.py
- httpx — yolanda.py (Yolanda HTTP client)

## Commands
- Run: `uvicorn app:app --host 0.0.0.0 --port 8090`
- Build Docker: `docker build -t tesco-agent .`
- Lint: `ruff check .`

## API Endpoints

### Shopping
- `POST /intent` — `{"message": "pasta"}` → `{"is_food": true}`
- `POST /message` — `{"user_id": "annette", "message": "pasta for 4"}` → `{"reply": "..."}`

### Credentials
- `POST /credentials` — `{"user_id": "...", "email": "...", "password": "..."}` → `{"ok": true}`
- `GET /credentials/{user_id}` → `{"email": "...", "password": "..."}`

### Diet Plan
- `POST /diet-plan` — `{"user_id": "...", "calories_per_day": 1800, ...}` → `{"ok": true}`
- `GET /diet-plan/{user_id}` → `{calories_per_day: 1800, sodium_max_mg: 1500, ...}`

### Session
- `GET /session/{user_id}` → `{"state": "shopping", "history": [...], "cookies": [...]}`
- `DELETE /session/{user_id}` → `{"ok": true}` (clears browser context + saved session)

### Health
- `GET /health` → `{"status": "ok"}`

## Env vars
- ANTHROPIC_API_KEY
- YOLANDA_API_URL — e.g. https://us-central1-yolanda-v2.cloudfunctions.net
- YOLANDA_API_KEY
- TESCO_API_KEY — optional, enables Bearer token auth on all endpoints except /health

## Architecture
```
Frontend ──HTTP──▶ tesco-agent (this app)
                     ├─ yolanda.py ←── Yolanda (state store)
                     ├─ tesco_agent.py ←── Claude API (shopping logic)
                     └─ tesco_browser.py ←── Playwright → Tesco.com
```

## Learned
