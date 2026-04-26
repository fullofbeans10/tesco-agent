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


def save_credentials(user_id: str, email: str, password: str):
    _post("data", {
        "userId": user_id,
        "collection": "credentials",
        "id": "tesco",
        "email": email,
        "password": password,
    })


def get_diet_plan(user_id: str) -> dict:
    """Returns diet plan dict, or empty dict if not found."""
    data = _get("data", {"userId": user_id, "collection": "diet_plan"})
    doc = next((r for r in data.get("records", []) if r.get("id") == "current"), None)
    return doc or {}


def save_diet_plan(user_id: str, plan: dict):
    body = {"userId": user_id, "collection": "diet_plan", "id": "current"}
    body.update(plan)
    _post("data", body)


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


def clear_session(user_id: str):
    _post("data", {
        "userId": user_id,
        "collection": "tesco_sessions",
        "id": "current",
        "state": "shopping",
        "history": [],
        "cookies": [],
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
