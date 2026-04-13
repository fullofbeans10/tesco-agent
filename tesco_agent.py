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

    logged_in = await tesco_browser.ensure_logged_in(user_id, creds["email"], creds["password"])
    if not logged_in:
        return "I couldn't log into Tesco — the credentials may be wrong. Please check your email and password."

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
