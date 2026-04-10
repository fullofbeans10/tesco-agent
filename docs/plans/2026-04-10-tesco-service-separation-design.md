# Tesco Bot Separation Design
_2026-04-10_

## Context

The Tesco bot (browser automation + Claude agent) currently lives inside `whatsapp-mcp/whatsapp-mcp-server/` as `tesco_browser.py` and `tesco_agent.py`. State is stored in WhatsApp's Firestore (`whatsapp-bot-ilon`). This makes Tesco inseparable from WhatsApp and blocks future integrations.

Goal: make `/Dev/tesco-agent/` a standalone FastAPI service. WhatsApp calls it over HTTP. All state lives in Yolanda.

This is part of a three-way separation: **Yolanda** (data platform) · **WhatsApp** (messaging relay) · **Tesco** (shopping service).

---

## Approach

Move `tesco_browser.py` and `tesco_agent.py` from whatsapp-mcp into `tesco-agent/` as-is. Replace all Firestore calls with Yolanda HTTP API calls. Add a minimal FastAPI wrapper. Dockerize. Add to whatsapp-mcp's `docker-compose.yml`.

The existing CLI/SQLite files (`cli.py`, `db.py`, `tesco_login.py`, `nutrition.db`, `tesco.db`) are deleted — the service replaces the manual tool entirely.

---

## API

### `POST /message`
```json
{ "user_id": "annette", "message": "I want to make a chicken stir fry" }
```
Returns:
```json
{ "reply": "I found these ingredients on Tesco..." }
```

Single endpoint. WhatsApp calls this when it detects food intent. The service manages the full conversation state, credential collection, browser session, and checkout confirmation.

---

## File Structure

```
/Dev/tesco-agent/
├── app.py              # FastAPI — POST /message
├── tesco_browser.py    # moved from whatsapp-mcp (Playwright, unchanged)
├── tesco_agent.py      # moved from whatsapp-mcp, adapted (no firestore_db imports)
├── yolanda.py          # NEW — Yolanda API client
├── Dockerfile
├── requirements.txt
├── .env
├── .env.example
└── docs/plans/
```

**Deleted from `/Dev/tesco-agent/`:** `cli.py`, `db.py`, `tesco_login.py`, `tesco-chrome.bat`, `nutrition.db`, `tesco.db`, screenshots (`*.png`).

---

## Yolanda Integration (`yolanda.py`)

Thin HTTP client. All state in Yolanda via the generic `data` endpoint.

| Function | Yolanda call |
|----------|-------------|
| `get_credentials(user_id)` | `GET /data?userId=&collection=credentials` → doc `tesco` |
| `get_diet_plan(user_id)` | `GET /data?userId=&collection=diet_plan` → doc `current` |
| `get_session(user_id)` | `GET /data?userId=&collection=tesco_sessions` → doc `current` |
| `save_session(user_id, state, history, cookies)` | `POST /data` → `tesco_sessions/current` |
| `save_order(user_id, items, total, date)` | `POST /data` → `orders/` |
| `save_meal_item(user_id, date, name, url, nutrition)` | `POST /meals` with all numeric fields (calories, protein, carbs, fat, fibre, salt per 100g + weight_g) |

### Nutrition data
Every product added to basket gets nutrition scraped and saved via `POST /meals` with full numeric fields. Yolanda's `dualWrite` creates both:
- **Structured record**: queryable by date range, numeric fields intact (for `SUM(calories)` style queries)
- **RAG embedding**: semantic search over meal history

Both representations coexist — structured for quantitative queries, RAG for semantic ones.

---

## Changes to `tesco_agent.py`

- Remove all `import firestore_db` — replace with `import yolanda`
- Replace `firestore_db.get_tesco_contact()` → `yolanda.get_session()` + `yolanda.get_credentials()`
- Replace `firestore_db.set_tesco_*()` → `yolanda.save_session()`
- Replace `firestore_db.set_tesco_credentials()` → not needed (credentials collected by WhatsApp, stored in Yolanda already)
- Remove `annette_context` parameter — dietary context now fetched directly from Yolanda inside the agent
- Remove credential state machine (`awaiting_email`, `awaiting_password`) — credentials come from Yolanda; if missing, return a message asking the user to set them up via WhatsApp
- Session key changes from `jid` → `user_id` throughout

---

## Deployment

**`tesco-agent/Dockerfile`:**
```dockerfile
FROM python:3.12-slim
RUN pip install playwright && playwright install chromium --with-deps
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8090"]
```

**Added to `whatsapp-mcp/docker-compose.yml`:**
```yaml
tesco-agent:
  build: ../tesco-agent
  env_file: ../tesco-agent/.env
  restart: unless-stopped
```

Port 8090 internal only — not exposed publicly.

**WhatsApp calls tesco-agent** at `http://tesco-agent:8090/message` (Docker Compose DNS).

**`whatsapp-mcp/app.py`:** replace `tesco_agent.handle_tesco_message()` call with `POST http://tesco-agent:8090/message`.

**GH Actions deploy:** existing `docker-compose up --build` picks up the new service automatically.

---

## Cleanup

**Deleted from `whatsapp-mcp/whatsapp-mcp-server/`:**
- `tesco_browser.py`
- `tesco_agent.py`
- All `tesco_*` functions from `firestore_db.py`

**`whatsapp-mcp/app.py`:**
- Remove `import tesco_agent`
- Replace direct `tesco_agent.handle_tesco_message()` call with HTTP call to `http://tesco-agent:8090/message`
- Remove `tesco_agent.is_food_intent()` call — either replicate inline (simple Claude call) or call `/intent` on tesco-agent (see below)

**Optional second endpoint on tesco-agent:**
```
POST /intent
{ "message": "I want pasta" }
→ { "is_food": true }
```
Keeps intent detection logic collocated with the shopping logic.

---

## Out of scope

- WhatsApp → Yolanda rewiring (separate task)
- Tesco delivery slot selection (requires manual completion — checkout navigates to the slot page and returns)
- Multi-user credential setup UI
