"""
Playwright wrapper for Tesco grocery ordering.
Targets tesco.com — selectors may need updating if Tesco changes their UI.
"""

from __future__ import annotations
import asyncio
import re
from typing import Optional
from urllib.parse import quote_plus

_playwright = None
_browser = None
_contexts: dict[str, object] = {}  # user_id -> BrowserContext
_browser_lock = asyncio.Lock()


async def _get_browser():
    global _playwright, _browser
    async with _browser_lock:
        if _browser is None:
            from playwright.async_api import async_playwright
            _playwright = await async_playwright().start()
            _browser = await _playwright.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],  # required on Linux VMs
            )
    return _browser


async def get_context(user_id: str):
    global _contexts
    if user_id not in _contexts:
        browser = await _get_browser()
        _contexts[user_id] = await browser.new_context(
            viewport={"width": 390, "height": 844},  # iPhone-sized for mobile site
            user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
        )
    return _contexts[user_id]


async def restore_cookies(user_id: str, cookies: list):
    ctx = await get_context(user_id)
    await ctx.add_cookies(cookies)


async def get_cookies(user_id: str) -> list:
    ctx = await get_context(user_id)
    return await ctx.cookies()


async def close_context(user_id: str):
    if user_id in _contexts:
        await _contexts[user_id].close()
        del _contexts[user_id]


async def login(user_id: str, email: str, password: str) -> bool:
    """Log into Tesco. Returns True on success."""
    ctx = await get_context(user_id)
    page = await ctx.new_page()
    try:
        await page.goto("https://www.tesco.com/account/login", timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=15000)

        # Accept cookies if banner present
        try:
            await page.click('[data-testid="cookie-policy-banner-accept"]', timeout=3000)
        except Exception:
            pass

        await page.fill('[name="email"]', email)
        await page.fill('[name="password"]', password)
        await page.click('[data-testid="login-submit-button"]')
        await page.wait_for_load_state("networkidle", timeout=15000)

        # Check if login succeeded (redirected away from login page)
        success = "/account/login" not in page.url
        return success
    except Exception as e:
        print(f"[tesco_browser] login error: {e}")
        return False
    finally:
        await page.close()


async def search_products(user_id: str, query: str) -> list[dict]:
    """Search Tesco for products. Returns list of {id, name, price, unit}."""
    ctx = await get_context(user_id)
    page = await ctx.new_page()
    results = []
    try:
        url = f"https://www.tesco.com/groceries/en-GB/search?query={quote_plus(query)}&count=5"
        await page.goto(url, timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=15000)

        items = await page.query_selector_all('[data-testid="product-list"] li')
        for item in items[:5]:
            try:
                name_el = await item.query_selector('[data-testid="product-title"]')
                price_el = await item.query_selector('[data-testid="price-value"]')
                unit_el = await item.query_selector('[data-testid="price-per-quantity-weight"]')
                id_el = await item.query_selector('a[href*="/products/"]')

                name = await name_el.inner_text() if name_el else "Unknown"
                price = await price_el.inner_text() if price_el else ""
                unit = await unit_el.inner_text() if unit_el else ""
                href = await id_el.get_attribute("href") if id_el else ""
                product_id = href.split("/products/")[1].split("?")[0] if "/products/" in href else ""
                if not product_id:
                    continue
                results.append({"id": product_id, "name": name.strip(), "price": price.strip(), "unit": unit.strip()})
            except Exception:
                continue
    except Exception as e:
        print(f"[tesco_browser] search error: {e}")
    finally:
        await page.close()
    return results


async def add_to_basket(user_id: str, product_id: str, qty: int = 1) -> bool:
    """Add a product to basket by its product ID."""
    ctx = await get_context(user_id)
    page = await ctx.new_page()
    try:
        url = f"https://www.tesco.com/groceries/en-GB/products/{product_id}"
        await page.goto(url, timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=15000)

        add_btn = await page.query_selector('[data-testid="add-button"]')
        if not add_btn:
            return False
        await add_btn.click()
        await page.wait_for_timeout(1000)

        # If qty > 1, click the increase button (qty-1) more times
        for _ in range(qty - 1):
            inc_btn = await page.query_selector('[data-testid="increase-button"]')
            if inc_btn:
                await inc_btn.click()
                await page.wait_for_timeout(500)
        return True
    except Exception as e:
        print(f"[tesco_browser] add_to_basket error: {e}")
        return False
    finally:
        await page.close()


async def view_basket(user_id: str) -> list[dict]:
    """Returns current basket contents as list of {name, price, qty}."""
    ctx = await get_context(user_id)
    page = await ctx.new_page()
    items = []
    try:
        await page.goto("https://www.tesco.com/groceries/en-GB/trolley", timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=15000)

        rows = await page.query_selector_all('[data-testid="basket-item"]')
        for row in rows:
            try:
                name_el = await row.query_selector('[data-testid="product-title"]')
                price_el = await row.query_selector('[data-testid="product-price"]')
                qty_el = await row.query_selector('[data-testid="quantity-input"]')
                name = await name_el.inner_text() if name_el else "?"
                price = await price_el.inner_text() if price_el else "?"
                qty = await qty_el.get_attribute("value") if qty_el else "1"
                items.append({"name": name.strip(), "price": price.strip(), "qty": qty})
            except Exception:
                continue
    except Exception as e:
        print(f"[tesco_browser] view_basket error: {e}")
    finally:
        await page.close()
    return items


async def checkout(user_id: str) -> Optional[str]:
    """
    Navigates to Tesco checkout page. Returns the checkout URL.
    Full order placement (slot selection + payment) requires manual completion.
    """
    ctx = await get_context(user_id)
    page = await ctx.new_page()
    try:
        await page.goto("https://www.tesco.com/groceries/en-GB/checkout", timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=15000)
        return page.url
    except Exception as e:
        print(f"[tesco_browser] checkout error: {e}")
        return None
    finally:
        await page.close()


async def ensure_logged_in(user_id: str, email: str, password: str) -> bool:
    """
    Check if the current session is authenticated. If not, attempt login.
    Returns True if logged in, False if login failed.
    """
    ctx = await get_context(user_id)
    page = await ctx.new_page()
    try:
        await page.goto("https://www.tesco.com/account/myaccount", timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=15000)
        if "/account/login" not in page.url and "/login" not in page.url:
            return True  # already authenticated
    except Exception:
        pass
    finally:
        await page.close()

    # Not logged in — attempt login with credentials
    print(f"[tesco_browser] session expired or missing for {user_id}, logging in...")
    return await login(user_id, email, password)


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
