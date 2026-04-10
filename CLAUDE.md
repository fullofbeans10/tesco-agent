# tesco-agent

Standalone FastAPI service for Tesco grocery ordering. Runs in Docker on the same VM as whatsapp-mcp. All state stored in Yolanda.

## Stack
- FastAPI + uvicorn, port 8090
- Playwright (Chromium, headless) — tesco_browser.py
- Anthropic Python SDK — tesco_agent.py
- httpx — yolanda.py (Yolanda HTTP client)

## Commands
- Run: `uvicorn app:app --host 0.0.0.0 --port 8090`
- Build Docker: `docker build -t tesco-agent .`
- Test intent: `curl -X POST http://localhost:8090/intent -H "Content-Type: application/json" -d '{"message":"pasta"}'`

## Env vars
- ANTHROPIC_API_KEY
- YOLANDA_API_URL — e.g. https://us-central1-yolanda-v2.cloudfunctions.net
- YOLANDA_API_KEY

## Learned
