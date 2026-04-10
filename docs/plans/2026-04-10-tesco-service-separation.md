# Tesco Service Separation Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Extract the Tesco bot from whatsapp-mcp into a standalone FastAPI service at `/Dev/tesco-agent/`, with all state stored in Yolanda.

**Architecture:** Move `tesco_browser.py` and `tesco_agent.py` from `whatsapp-mcp/whatsapp-mcp-server/` into `tesco-agent/`, strip all Firestore calls, replace with a thin `yolanda.py` HTTP client. A minimal FastAPI `app.py` exposes `POST /message` and `POST /intent`. WhatsApp calls these over HTTP via Docker Compose DNS (`http://tesco-agent:8090`).

**Tech Stack:** Python 3.12, FastAPI, uvicorn, Playwright (Chromium), Anthropic Python SDK, httpx, Docker.

---

## Context

Two repos are being modified:
- `/Dev/tesco-agent/` — becomes the new standalone service
- `/Dev/whatsapp-mcp/` — loses its embedded tesco code, gains HTTP calls to tesco-agent

Yolanda API base URL: stored as `YOLANDA_API_URL` env var (e.g. `https://us-central1-yolanda-v2.cloudfunctions.net`).
Yolanda API key: `YOLANDA_API_KEY`.

Session state in Yolanda:
- Credentials: `GET /data?userId={user_id}&collection=credentials` → find doc with id="tesco"
- Diet plan: `GET /data?userId={user_id}&collection=diet_plan` → find doc with id="current"
- Session (history + cookies): `POST /data` with `{id: "current", collection: "tesco_sessions", userId, state, history, cookies}`
- Meal items: `POST /meals` with full nutrition fields

WhatsApp `user_id` mapping: `app.py` reads `contact.get("yolanda_user_id") or jid` from the contact Firestore doc and passes it as `user_id` to tesco-agent. Annette's contact doc needs `yolanda_user_id: "annette"` set in Firestore (done manually or via a one-off script — documented in Task 7).

---

## Task 1: Create `yolanda.py`

**Files:**
- Create: `tesco-agent/yolanda.py`

Thin synchronous HTTP client wrapping Yolanda's Cloud Functions. All functions are called with `user_id` (Yolanda userId, e.g. "annette").

```python
import os
import httpx

BASE_URL = os.environ.get("YOLANDA_API_URL", "").rstrip("/")
API_KEY = os.environ.get("YOLANDA_API_KEY", "")
_headers = {"x-api-key": API_KEY, "Content-Type": "application/json"}


def _get(path: str, params: dict) -> dict:
    r = httpx.get(f"{BASE_URL}/{path}", params=params, headers=_headers, timeout=10)
    r.raise_for_status()
    return r.json()


def _post(path: str, body: dict) -> dict:
    r = httpx.post(f"{BASE_URL}/{path}", json=body, headers=_headers, timeout=10)
    r.raise_for_status()
    return r.json()


def get_credentials(user_id: str) -> dict | None:
    """Returns {"email": ..., "password": ...} or None."""
    data = _get("data", {"userId": user_id, "collection": "credentials"})
    doc = next((r for r in data.get("records", []) if r.get("id") == "tesco"), None)
    if doc and doc.get("email"):
        return {"email": doc["email"], "password": doc.get("password", "")}
    return None


def get_diet_plan(user_id: str) -> dict:
    """Returns diet plan dict, or empty dict if not found."""
    data = _get("data", {"userId": user_id, "collection": "diet_plan"})
    doc = next((r for r in data.get("records", []) if r.get("id") == "current"), None)
    return doc or {}


def get_session(user_id: str) -> dict:
    """Returns {state, history, cookies} or defaults."""
    data = _get("data", {"userId": user_id, "collection": "tesco_sessions"})
    doc = next((r for r in data.get("records", []) if r.get("id") == "current"), None)
    if doc:
        return {
            "state": doc.get("state", "shopping"),
            "history": doc.get("history", []),
            "cookies": doc.get("cookies"),
        }
    return {"state": "shopping", "history": [], "cookies": None}


def save_session(user_id: str, state: str, history: list, cookies: list | None):
    _post("data", {
        "userId": user_id,
        "collection": "tesco_sessions",
        "id": "current",
        "state": state,
        "history": history,
        "cookies": cookies or [],
    })


def save_order(user_id: str, items: list, total: float):
    from datetime import date
    _post("data", {
        "userId": user_id,
        "collection": "orders",
        "date": date.today().isoformat(),
        "items": items,
        "total": total,
        "text": f"Tesco order: {len(items)} items, £{total:.2f}",
    })


def save_meal_item(user_id: str, date: str, name: str, url: str, nutrition: dict):
    """nutrition keys: calories, protein, carbs, fat, fibre, salt (per 100g), weight_g"""
    _post("meals", {
        "userId": user_id,
        "date": date,
        "name": name,
        "url": url,
        "meal_time": "tesco_order",
        "calories": nutrition.get("calories"),
        "protein": nutrition.get("protein"),
        "carbs": nutrition.get("carbs"),
        "fat": nutrition.get("fat"),
        "fibre": nutrition.get("fibre"),
        "salt": nutrition.get("salt"),
        "weight_g": nutrition.get("weight_g"),
    })
```

**Verify:** `python -c "import yolanda; print('ok')"` from `tesco-agent/` with `.venv` active.

**Commit:**
```bash
cd /c/Users/ilons/Dev/tesco-agent
git add yolanda.py
git commit -m "add yolanda HTTP client"
```

---

## Task 2: Create `tesco_browser.py`

**Files:**
- Create: `tesco-agent/tesco_browser.py` (copy from whatsapp-mcp, add `get_nutrition`)

Copy `whatsapp-mcp/whatsapp-mcp-server/tesco_browser.py` verbatim, then make two changes:
1. Replace every `jid` parameter name with `user_id` (it's just a dict key for `_contexts`, no functional change)
2. Add `get_nutrition()` function

The `_contexts` dict keys change from jid strings to user_id strings — behaviour identical.

**Change 1:** In `tesco_browser.py`, bulk-rename `jid` → `user_id` in all function signatures and bodies. The `_contexts: dict[str, object] = {}` line stays the same (it's just a dict).

**Change 2:** Add `get_nutrition` after `get_cookies`:

```python
async def get_nutrition(user_id: str, product_id: str) -> dict:
    """
    Scrape nutrition table from a Tesco product page.
    Returns dict with keys: name, calories, protein, carbs, fat, fibre, salt, weight_g.
    Missing values are None.
    """
    ctx = await get_context(user_id)
    page = await ctx.new_page()
    result = {"name": None, "calories": None, "protein": None, "carbs": None,
              "fat": None, "fibre": None, "salt": None, "weight_g": None}
    try:
        url = f"https://www.tesco.com/groceries/en-GB/products/{product_id}"
        await page.goto(url, timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=15000)

        # Product name
        name_el = await page.query_selector('h1[data-testid="product-details-title"]')
        if not name_el:
            name_el = await page.query_selector('h1')
        if name_el:
            result["name"] = (await name_el.inner_text()).strip()

        # Weight from name (e.g. "500g", "1kg")
        import re
        if result["name"]:
            kg_match = re.search(r'(\d+(?:\.\d+)?)\s*kg', result["name"], re.I)
            g_match = re.search(r'(\d+)\s*g\b', result["name"], re.I)
            if kg_match:
                result["weight_g"] = float(kg_match.group(1)) * 1000
            elif g_match:
                result["weight_g"] = float(g_match.group(1))

        # Nutrition table
        rows = await page.eval_on_selector_all(
            'table tr, [class*="nutrition"] tr',
            """els => els.map(tr => {
                const cells = tr.querySelectorAll('td, th');
                if (cells.length < 2) return null;
                return [cells[0].textContent.trim().toLowerCase(), cells[1].textContent.trim()];
            }).filter(Boolean)"""
        )
        for label, val_str in rows:
            if "energy" in label:
                m = re.search(r'(\d+)\s*kcal', val_str, re.I)
                if m:
                    result["calories"] = float(m.group(1))
            elif "protein" in label:
                m = re.search(r'[\d.]+', val_str)
                if m:
                    result["protein"] = float(m.group())
            elif "carbohydrate" in label or "carbs" in label:
                m = re.search(r'[\d.]+', val_str)
                if m:
                    result["carbs"] = float(m.group())
            elif label.strip() == "fat" or label.startswith("fat "):
                m = re.search(r'[\d.]+', val_str)
                if m:
                    result["fat"] = float(m.group())
            elif "fibre" in label or "fiber" in label:
                m = re.search(r'[\d.]+', val_str)
                if m:
                    result["fibre"] = float(m.group())
            elif "salt" in label:
                m = re.search(r'[\d.]+', val_str)
                if m:
                    result["salt"] = float(m.group())
    except Exception as e:
        print(f"[tesco_browser] get_nutrition error: {e}")
    finally:
        await page.close()
    return result
```

**Verify:** `python -c "import tesco_browser; print('ok')"` from `tesco-agent/` with `.venv` active.

**Commit:**
```bash
git add tesco_browser.py
git commit -m "add tesco_browser with nutrition scraping"
```

---

## Task 3: Create `tesco_agent.py`

**Files:**
- Create: `tesco-agent/tesco_agent.py`

This is a full rewrite of the whatsapp-mcp version. Key changes from original:
- `import yolanda` instead of `import firestore_db`
- `user_id` replaces `jid` (and `uid` is gone — not needed)
- No credential collection state machine — credentials come from Yolanda; if missing, return error message
- No `annette_context` parameter
- Diet plan fetched directly from `yolanda.get_diet_plan(user_id)`
- After successful `add_to_basket`, scrape nutrition and call `yolanda.save_meal_item()`
- Session saved via `yolanda.save_session()` instead of multiple firestore calls

```python
"""
Tesco shopping agent — Claude with tool use, drives tesco_browser.py.
Called from app.py POST /message endpoint.
"""

import os
from datetime import date
import anthropic
import yolanda
import tesco_browser

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

_client = None

def _get_client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _client


INTENT_PROMPT = """You are a classifier. Does the following message relate to food, recipes, diet, grocery shopping, or cooking? Reply with exactly "yes" or "no"."""

def is_food_intent(text: str) -> bool:
    try:
        resp = _get_client().messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=5,
            system=INTENT_PROMPT,
            messages=[{"role": "user", "content": text}],
        )
        return resp.content[0].text.strip().lower() == "yes"
    except Exception as e:
        print(f"[tesco_agent] intent check error: {e}")
        return False


TESCO_SYSTEM = """You are a friendly Tesco grocery shopping assistant integrated into WhatsApp.

You help users find recipes, discover ingredients, search Tesco for products, build a basket, and order groceries for home delivery.

You have access to tools to interact with Tesco:
- search_products: search for a product by name
- add_to_basket: add a product to the basket by its ID
- view_basket: see what's currently in the basket
- remove_from_basket: remove an item from the basket
- checkout: proceed to Tesco checkout

Be conversational, helpful, and concise. When suggesting recipes, list the key ingredients and offer to search for them. Always confirm before placing orders. If a tool fails, tell the user plainly and suggest an alternative."""


def _build_shopping_prompt(diet: dict, email: str) -> str:
    constraints = []
    if diet.get("sodium_max_mg"):
        constraints.append(f"sodium max {diet['sodium_max_mg']}mg/day")
    if diet.get("saturated_fat_max_g"):
        constraints.append(f"saturated fat max {diet['saturated_fat_max_g']}g/day")
    if diet.get("calories_per_day"):
        constraints.append(f"{diet['calories_per_day']} kcal/day target")
    constraints_str = "; ".join(constraints) if constraints else "no specific constraints"
    return (
        f"You are shopping on Tesco for a user logged in as {email}.\n"
        f"Diet constraints: {constraints_str}.\n"
        "Prefer Tesco own-brand. After all items are added, call view_basket, "
        "then stop and return the basket contents for confirmation."
    )


TOOLS = [
    {
        "name": "search_products",
        "description": "Search Tesco for products matching a query. Returns up to 5 results with name, price, and product ID.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Product name or search term"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "add_to_basket",
        "description": "Add a product to the Tesco basket using its product ID from search_products results.",
        "input_schema": {
            "type": "object",
            "properties": {
                "product_id": {"type": "string"},
                "quantity": {"type": "integer", "default": 1}
            },
            "required": ["product_id"]
        }
    },
    {
        "name": "view_basket",
        "description": "Show the current Tesco basket contents.",
        "input_schema": {"type": "object", "properties": {}}
    },
    {
        "name": "remove_from_basket",
        "description": "Remove an item from the basket.",
        "input_schema": {
            "type": "object",
            "properties": {"product_id": {"type": "string"}},
            "required": ["product_id"]
        }
    },
    {
        "name": "checkout",
        "description": "Proceed to Tesco checkout page to complete the order.",
        "input_schema": {"type": "object", "properties": {}}
    }
]


async def _execute_tool(user_id: str, tool_name: str, tool_input: dict) -> str:
    try:
        if tool_name == "search_products":
            results = await tesco_browser.search_products(user_id, tool_input["query"])
            if not results:
                return "No products found."
            lines = [f"- {r['name']} — {r['price']} {r['unit']} (ID: {r['id']})" for r in results]
            return "\n".join(lines)

        elif tool_name == "add_to_basket":
            qty = tool_input.get("quantity", 1)
            product_id = tool_input["product_id"]
            ok = await tesco_browser.add_to_basket(user_id, product_id, qty)
            if ok:
                try:
                    nutrition = await tesco_browser.get_nutrition(user_id, product_id)
                    yolanda.save_meal_item(
                        user_id,
                        date.today().isoformat(),
                        nutrition.get("name") or product_id,
                        f"https://www.tesco.com/groceries/en-GB/products/{product_id}",
                        nutrition,
                    )
                except Exception as e:
                    print(f"[tesco_agent] nutrition save error: {e}")
                return "Added to basket."
            return "Failed to add — product may be unavailable."

        elif tool_name == "view_basket":
            items = await tesco_browser.view_basket(user_id)
            if not items:
                return "Basket is empty."
            lines = [f"- {i['name']} x{i['qty']} — {i['price']}" for i in items]
            return "\n".join(lines)

        elif tool_name == "remove_from_basket":
            return "Item removal not yet supported — please view basket and let me know what to remove."

        elif tool_name == "checkout":
            url = await tesco_browser.checkout(user_id)
            if url:
                return f"Checkout initiated. Complete your order at: {url}"
            return "Checkout failed — please try again."

    except Exception as e:
        return f"Tool error: {e}"

    return "Unknown tool."


async def handle_tesco_message(user_id: str, text: str) -> str:
    return await _handle_async(user_id, text)


async def _handle_async(user_id: str, text: str) -> str:
    creds = yolanda.get_credentials(user_id)
    if not creds:
        return (
            "I need your Tesco credentials to shop for you. "
            "Please set them up by sending your Tesco email and password via WhatsApp settings."
        )

    session = yolanda.get_session(user_id)
    cookies = session.get("cookies")
    history = session.get("history", [])

    if cookies and user_id not in tesco_browser._contexts:
        await tesco_browser.restore_cookies(user_id, cookies)

    history.append({"role": "user", "content": text})
    if len(history) > 20:
        history = history[-20:]

    messages = [h for h in history if h.get("role") in ("user", "assistant")]

    diet = yolanda.get_diet_plan(user_id)
    if diet:
        system_prompt = _build_shopping_prompt(diet, creds["email"])
    else:
        system_prompt = TESCO_SYSTEM

    max_iterations = 5
    reply = ""

    for _ in range(max_iterations):
        response = _get_client().messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=500,
            system=system_prompt,
            tools=TOOLS,
            messages=messages,
        )

        if response.stop_reason == "end_turn":
            for block in response.content:
                if hasattr(block, "text"):
                    reply = block.text.strip()
            break

        if response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    result = await _execute_tool(user_id, block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    })
            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": tool_results})
            continue

        break

    if not reply:
        reply = "Sorry, something went wrong. Please try again."

    history.append({"role": "assistant", "content": reply})

    try:
        updated_cookies = await tesco_browser.get_cookies(user_id)
    except Exception:
        updated_cookies = cookies or []

    yolanda.save_session(user_id, "shopping", history, updated_cookies)

    return reply
```

**Verify:** `python -c "import tesco_agent; print('ok')"` from `tesco-agent/` with `.venv` active.

**Commit:**
```bash
git add tesco_agent.py
git commit -m "add tesco_agent using yolanda for state"
```

---

## Task 4: Create `app.py`

**Files:**
- Create: `tesco-agent/app.py`

```python
import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel
import tesco_agent

app = FastAPI()


class MessageRequest(BaseModel):
    user_id: str
    message: str


class IntentRequest(BaseModel):
    message: str


@app.post("/message")
async def message(req: MessageRequest):
    reply = await tesco_agent.handle_tesco_message(req.user_id, req.message)
    return {"reply": reply}


@app.post("/intent")
async def intent(req: IntentRequest):
    is_food = tesco_agent.is_food_intent(req.message)
    return {"is_food": is_food}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8090)
```

**Verify:**
```bash
cd /c/Users/ilons/Dev/tesco-agent
source .venv/Scripts/activate
uvicorn app:app --port 8090 &
curl -s -X POST http://localhost:8090/intent \
  -H "Content-Type: application/json" \
  -d '{"message": "I want pasta"}' | python -m json.tool
# Expected: {"is_food": true}
kill %1
```

**Commit:**
```bash
git add app.py
git commit -m "add FastAPI app with /message and /intent"
```

---

## Task 5: Create `Dockerfile`, `requirements.txt`, `.env.example`

**Files:**
- Create: `tesco-agent/Dockerfile`
- Create: `tesco-agent/requirements.txt`
- Create: `tesco-agent/.env.example`

**`Dockerfile`:**
```dockerfile
FROM python:3.12-slim
RUN pip install playwright && playwright install chromium --with-deps
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8090"]
```

**`requirements.txt`:**
```
fastapi
uvicorn[standard]
anthropic
playwright
httpx
```

**`.env.example`:**
```
ANTHROPIC_API_KEY=
YOLANDA_API_URL=https://us-central1-yolanda-v2.cloudfunctions.net
YOLANDA_API_KEY=
```

**Verify:** `docker build -t tesco-agent-test .` from `tesco-agent/` (confirms Dockerfile is valid). This will take several minutes on first run.

**Commit:**
```bash
git add Dockerfile requirements.txt .env.example
git commit -m "add Dockerfile and requirements"
```

---

## Task 6: Update `whatsapp-mcp/docker-compose.yml`

**Files:**
- Modify: `whatsapp-mcp/docker-compose.yml`

Add the `tesco-agent` service. Find the end of the file and append:

```yaml
  tesco-agent:
    build: ../tesco-agent
    env_file: ../tesco-agent/.env
    restart: unless-stopped
```

The service uses Docker Compose internal DNS — `http://tesco-agent:8090` — no port exposure needed.

**Verify:** `docker-compose config` from `whatsapp-mcp/` — should parse without errors and show tesco-agent service.

**Commit:**
```bash
cd /c/Users/ilons/Dev/whatsapp-mcp
git add docker-compose.yml
git commit -m "add tesco-agent to docker-compose"
```

---

## Task 7: Update `whatsapp-mcp/whatsapp-mcp-server/app.py`

**Files:**
- Modify: `whatsapp-mcp/whatsapp-mcp-server/app.py`

**Step 1: Remove `import tesco_agent`** (line 15).

**Step 2: Add `TESCO_AGENT_URL`** near the other constants at the top:
```python
TESCO_AGENT_URL = os.environ.get("TESCO_AGENT_URL", "http://tesco-agent:8090")
```

**Step 3: Replace the tesco routing block** (lines ~573–606). Find:
```python
    if auto_reply_globally:
        tesco_data = firestore_db.get_tesco_contact(uid, payload.chat_jid)
        is_tesco = tesco_data["tesco_mode"]

        if "(AI reply" in payload.content or "(AI response" in payload.content:
            pass
        else:
            if not is_tesco and contact_auto_reply and not is_voice_note:
                is_tesco = tesco_agent.is_food_intent(payload.content)
                if is_tesco:
                    firestore_db.set_tesco_mode(uid, payload.chat_jid, True)
                    _log(uid, "tesco", f"activated for {sender_short}")

            if is_tesco:
                contact_for_tesco = firestore_db.get_contact(uid, payload.chat_jid)
                contact_name_for_tesco = (contact_for_tesco.get("name") if contact_for_tesco else None) or sender_short
                try:
                    reply = await tesco_agent.handle_tesco_message(
                        uid, payload.chat_jid, payload.content,
                        contact_name_for_tesco, annette_context=None,
                    )
                except Exception as e:
                    print(f"[webhook] tesco_agent error: {e}")
                    _log(uid, "error", f"tesco: {str(e)[:60]}")
                    return {"status": "error", "reason": str(e)}

                resp = requests.post(send_url, json={"recipient": payload.sender, "message": reply}, timeout=10)
                status = "sent" if resp.ok else "failed"
                _log(uid, status, f"tesco→{sender_short}: {reply[:60]}")
                return {"status": status}
```

Replace with:
```python
    if auto_reply_globally:
        tesco_data = firestore_db.get_tesco_contact(uid, payload.chat_jid)
        is_tesco = tesco_data["tesco_mode"]

        if "(AI reply" in payload.content or "(AI response" in payload.content:
            pass
        else:
            if not is_tesco and contact_auto_reply and not is_voice_note:
                try:
                    ir = requests.post(
                        f"{TESCO_AGENT_URL}/intent",
                        json={"message": payload.content},
                        timeout=5,
                    )
                    is_tesco = ir.ok and ir.json().get("is_food", False)
                except Exception:
                    is_tesco = False
                if is_tesco:
                    firestore_db.set_tesco_mode(uid, payload.chat_jid, True)
                    _log(uid, "tesco", f"activated for {sender_short}")

            if is_tesco:
                contact_for_tesco = firestore_db.get_contact(uid, payload.chat_jid)
                yolanda_user_id = (contact_for_tesco.get("yolanda_user_id") if contact_for_tesco else None) or payload.chat_jid
                try:
                    tr = requests.post(
                        f"{TESCO_AGENT_URL}/message",
                        json={"user_id": yolanda_user_id, "message": payload.content},
                        timeout=120,
                    )
                    reply = tr.json().get("reply", "Sorry, something went wrong.") if tr.ok else "Tesco service unavailable."
                except Exception as e:
                    print(f"[webhook] tesco_agent error: {e}")
                    _log(uid, "error", f"tesco: {str(e)[:60]}")
                    return {"status": "error", "reason": str(e)}

                resp = requests.post(send_url, json={"recipient": payload.sender, "message": reply}, timeout=10)
                status = "sent" if resp.ok else "failed"
                _log(uid, status, f"tesco→{sender_short}: {reply[:60]}")
                return {"status": status}
```

**Step 4: Set Annette's `yolanda_user_id` in Firestore** (one-time manual step). Run from whatsapp-mcp-server with the venv active:
```python
# One-off: run this once in a Python shell on the VM, or add it to a setup script
import firestore_db
# uid = Ilon's Firebase Auth uid (same as used for bridge), jid = Annette's JID
# Find Annette's JID from the contacts table in whatsapp.db, or check the Firestore console
# Then:
firestore_db.db().collection("users").document(UID).collection("contacts").document(ANNETTE_JID).set(
    {"yolanda_user_id": "annette"}, merge=True
)
```
Document the JID → Yolanda userId mapping in `whatsapp-mcp/CLAUDE.md` Learned section once done.

**Step 5: Add `TESCO_AGENT_URL` to `whatsapp-mcp/whatsapp-mcp-server/.env`** (on VM: `/app/.env`):
```
TESCO_AGENT_URL=http://tesco-agent:8090
```

**Verify:** `python -c "import app" 2>&1 | head -5` from `whatsapp-mcp-server/` — no ImportError for tesco_agent.

**Commit:**
```bash
cd /c/Users/ilons/Dev/whatsapp-mcp
git add whatsapp-mcp-server/app.py
git commit -m "route tesco via HTTP to tesco-agent service"
```

---

## Task 8: Clean up old files

**Step 1: Delete CLI/db files from tesco-agent (they're replaced by the service):**
```bash
cd /c/Users/ilons/Dev/tesco-agent
rm cli.py db.py tesco_login.py tesco-chrome.bat nutrition.db tesco.db
rm -f *.png
```

**Step 2: Delete tesco files from whatsapp-mcp:**
```bash
cd /c/Users/ilons/Dev/whatsapp-mcp
rm whatsapp-mcp-server/tesco_browser.py
rm whatsapp-mcp-server/tesco_agent.py
```

**Step 3: Remove tesco functions from `whatsapp-mcp/whatsapp-mcp-server/firestore_db.py`.**

Delete lines 148–197 (the entire `# --- Tesco ---` section):
```python
# --- Tesco ---

def get_tesco_contact(uid: str, jid: str) -> dict:
    ...

def set_tesco_mode(...):
    ...

def set_tesco_state(...):
    ...

def set_tesco_history(...):
    ...

def set_tesco_credentials(...):
    ...

def set_tesco_cookies(...):
    ...

def reset_tesco_state(...):
    ...
```

The `get_tesco_contact` and `set_tesco_mode` calls are still needed in `app.py` for tesco_mode routing. Keep those — only remove the functions that are no longer called: `set_tesco_state`, `set_tesco_history`, `set_tesco_credentials`, `set_tesco_cookies`, `reset_tesco_state`.

Wait — `app.py` still calls `firestore_db.get_tesco_contact()` (for `tesco_data["tesco_mode"]`) and `firestore_db.set_tesco_mode()`. Keep those two. Remove the rest (5 functions that are now dead code).

**Verify:** `python -c "import app" 2>&1 | head -5` — no errors.

**Commit:**
```bash
cd /c/Users/ilons/Dev/tesco-agent
git add -A
git commit -m "remove legacy CLI and db files"

cd /c/Users/ilons/Dev/whatsapp-mcp
git add -A
git commit -m "remove embedded tesco code, keep tesco_mode routing"
```

---

## Task 9: Update `tesco-agent/CLAUDE.md`

Replace the existing CLAUDE.md (it's written for the old manual CLI tool, not the service). New content:

```markdown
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
```

**Commit:**
```bash
cd /c/Users/ilons/Dev/tesco-agent
git add CLAUDE.md
git commit -m "update CLAUDE.md for service architecture"
```
