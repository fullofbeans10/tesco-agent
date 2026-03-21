# Nutrition Tracking Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Automatically scrape nutritional information from Tesco product pages during every shop and store it in a local SQLite database, with a CLI to query purchase history.

**Architecture:** After each item is added to the Tesco basket, Claude navigates to the product's page, extracts the per-100g nutrition table using the browser tool, then calls `python db.py insert` via Bash to persist it. A separate `cli.py` provides simple queries. SQLite only — no external dependencies.

**Tech Stack:** Python 3 (stdlib only: sqlite3, argparse, json), superpowers-chrome MCP for scraping, Claude Code

---

### Task 1: Create db.py

**Files:**
- Create: `C:\Users\ilons\dev\tesco-agent\db.py`

**Step 1: Write db.py**

```python
import sqlite3
import argparse
import json
import os
from datetime import date

DB_PATH = os.path.join(os.path.dirname(__file__), "nutrition.db")


def get_connection():
    return sqlite3.connect(DB_PATH)


def init_db():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS purchases (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                shop_date         TEXT NOT NULL,
                product_name      TEXT NOT NULL,
                product_url       TEXT,
                weight_g          REAL,
                calories_per_100g REAL,
                protein_per_100g  REAL,
                carbs_per_100g    REAL,
                fat_per_100g      REAL,
                fibre_per_100g    REAL,
                salt_per_100g     REAL
            )
        """)
        conn.commit()
    print("DB initialised.")


def insert(args):
    init_db()
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO purchases
              (shop_date, product_name, product_url, weight_g,
               calories_per_100g, protein_per_100g, carbs_per_100g,
               fat_per_100g, fibre_per_100g, salt_per_100g)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            args.date or str(date.today()),
            args.name,
            args.url,
            args.weight,
            args.calories,
            args.protein,
            args.carbs,
            args.fat,
            args.fibre,
            args.salt,
        ))
        conn.commit()
    print(f"Stored: {args.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")

    init_p = sub.add_parser("init")

    ins = sub.add_parser("insert")
    ins.add_argument("--name",     required=True)
    ins.add_argument("--url",      default=None)
    ins.add_argument("--date",     default=None)
    ins.add_argument("--weight",   type=float, default=None)
    ins.add_argument("--calories", type=float, default=None)
    ins.add_argument("--protein",  type=float, default=None)
    ins.add_argument("--carbs",    type=float, default=None)
    ins.add_argument("--fat",      type=float, default=None)
    ins.add_argument("--fibre",    type=float, default=None)
    ins.add_argument("--salt",     type=float, default=None)

    args = parser.parse_args()

    if args.command == "init":
        init_db()
    elif args.command == "insert":
        insert(args)
    else:
        parser.print_help()
```

**Step 2: Verify it works**

```bash
cd C:\Users\ilons\dev\tesco-agent
python db.py init
```

Expected output:
```
DB initialised.
```

```bash
python db.py insert --name "Test Product" --weight 500 --calories 200 --protein 10 --carbs 30 --fat 5
```

Expected output:
```
Stored: Test Product
```

**Step 3: Verify row exists in DB**

```bash
python -c "import sqlite3; conn = sqlite3.connect('nutrition.db'); print(conn.execute('SELECT * FROM purchases').fetchall())"
```

Expected: one row with today's date and the test product values.

**Step 4: Commit**

```bash
cd C:\Users\ilons\dev\tesco-agent
git add db.py
git commit -m "feat: add SQLite db layer for nutrition tracking"
```

---

### Task 2: Create cli.py

**Files:**
- Create: `C:\Users\ilons\dev\tesco-agent\cli.py`

**Step 1: Write cli.py**

```python
import sqlite3
import argparse
from datetime import date
from db import get_connection, init_db


COLS = ["calories_per_100g", "protein_per_100g", "carbs_per_100g",
        "fat_per_100g", "fibre_per_100g", "salt_per_100g"]
LABELS = ["Calories", "Protein(g)", "Carbs(g)", "Fat(g)", "Fibre(g)", "Salt(g)"]


def format_val(v):
    return f"{v:.1f}" if v is not None else "—"


def print_rows(rows):
    if not rows:
        print("No purchases found.")
        return
    header = f"{'Product':<45} {'Weight':>8} " + " ".join(f"{l:>10}" for l in LABELS)
    print(header)
    print("-" * len(header))
    totals = [0.0] * len(COLS)
    for row in rows:
        name, url, weight_g = row[0], row[1], row[2]
        vals = row[3:]
        line = f"{name:<45} {format_val(weight_g):>8}g"
        for i, v in enumerate(vals):
            line += f" {format_val(v):>10}"
            if v is not None:
                totals[i] += v
        print(line)
    print("-" * len(header))
    total_line = f"{'TOTAL':<45} {'':>9} " + " ".join(f"{t:>10.1f}" for t in totals)
    print(total_line)


def query_by_date(shop_date):
    init_db()
    with get_connection() as conn:
        rows = conn.execute(f"""
            SELECT product_name, product_url, weight_g, {', '.join(COLS)}
            FROM purchases
            WHERE shop_date = ?
            ORDER BY id
        """, (shop_date,)).fetchall()
    print(f"\nShop: {shop_date}\n")
    print_rows(rows)


def history():
    init_db()
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT shop_date, COUNT(*) as items
            FROM purchases
            GROUP BY shop_date
            ORDER BY shop_date DESC
        """).fetchall()
    if not rows:
        print("No purchase history.")
        return
    print(f"\n{'Date':<15} {'Items':>6}")
    print("-" * 25)
    for shop_date, count in rows:
        print(f"{shop_date:<15} {count:>6}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tesco nutrition tracker")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("today")

    shop_p = sub.add_parser("shop")
    shop_p.add_argument("date", help="YYYY-MM-DD")

    sub.add_parser("history")

    args = parser.parse_args()

    if args.command == "today":
        query_by_date(str(date.today()))
    elif args.command == "shop":
        query_by_date(args.date)
    elif args.command == "history":
        history()
    else:
        parser.print_help()
```

**Step 2: Test today command**

```bash
cd C:\Users\ilons\dev\tesco-agent
python cli.py today
```

Expected: table showing the Test Product row inserted in Task 1 (with today's date).

**Step 3: Test history command**

```bash
python cli.py history
```

Expected: one row showing today's date and item count of 1.

**Step 4: Commit**

```bash
git add cli.py
git commit -m "feat: add CLI for nutrition query (today/shop/history)"
```

---

### Task 3: Update CLAUDE.md with nutrition scraping instructions

**Files:**
- Modify: `C:\Users\ilons\dev\tesco-agent\CLAUDE.md`

**Step 1: Add nutrition scraping section to CLAUDE.md**

Append the following to the end of `CLAUDE.md`:

```markdown
## Nutrition scraping

After adding each item to the basket, you MUST also capture its nutrition:

1. Navigate to the product page URL (e.g. `https://www.tesco.com/groceries/en-GB/products/297844134`)
2. Wait for the page to load, then extract the nutrition table using:
   ```javascript
   const rows = {};
   document.querySelectorAll('table tr, [class*="nutrition"] tr').forEach(tr => {
     const cells = tr.querySelectorAll('td, th');
     if (cells.length >= 2) {
       const label = cells[0].textContent.trim().toLowerCase();
       const val = parseFloat(cells[1].textContent.replace(/[^\d.]/g, ''));
       if (!isNaN(val)) rows[label] = val;
     }
   });
   JSON.stringify(rows);
   ```
3. Map the extracted values to the correct fields:
   - calories: look for "energy" with kj/kcal, or "calories" (use kcal value)
   - protein: "protein"
   - carbs: "carbohydrate" or "carbs"
   - fat: "fat" (the total fat row, not saturates)
   - fibre: "fibre" or "dietary fibre"
   - salt: "salt"
4. Get the pack weight from the product name or page (e.g. "500g" → 500)
5. Run via Bash:
   ```bash
   python db.py insert \
     --name "PRODUCT NAME" \
     --url "PRODUCT URL" \
     --weight WEIGHT_G \
     --calories CALORIES \
     --protein PROTEIN \
     --carbs CARBS \
     --fat FAT \
     --fibre FIBRE \
     --salt SALT
   ```
6. If no nutrition table is found, run insert with only --name and --url (all nutrition fields will be NULL).
7. Confirm "Stored: PRODUCT NAME" in the output before moving to the next ingredient.
```

**Step 2: Commit**

```bash
git add CLAUDE.md
git commit -m "feat: update CLAUDE.md with nutrition scraping instructions"
```

---

### Task 4: Live test — scrape one product and verify storage

**Step 1: Clean out the test row**

```bash
cd C:\Users\ilons\dev\tesco-agent
python -c "import sqlite3; conn = sqlite3.connect('nutrition.db'); conn.execute('DELETE FROM purchases WHERE product_name = \"Test Product\"'); conn.commit(); print('Cleaned')"
```

**Step 2: Navigate to Hearty Food Co. Spaghetti product page**

In Claude Code (this session), navigate the browser to:
```
https://www.tesco.com/groceries/en-GB/products/297844134
```

**Step 3: Run the nutrition extraction JS**

```javascript
const rows = {};
document.querySelectorAll('table tr, [class*="nutrition"] tr').forEach(tr => {
  const cells = tr.querySelectorAll('td, th');
  if (cells.length >= 2) {
    const label = cells[0].textContent.trim().toLowerCase();
    const val = parseFloat(cells[1].textContent.replace(/[^\d.]/g, ''));
    if (!isNaN(val)) rows[label] = val;
  }
});
JSON.stringify(rows);
```

Expected: JSON object with at least calories/energy, protein, carbohydrate, fat, salt keys.

**Step 4: Store it**

```bash
python db.py insert \
  --name "Hearty Food Co. Spaghetti Pasta 500G" \
  --url "https://www.tesco.com/groceries/en-GB/products/297844134" \
  --weight 500 \
  --calories <value> \
  --protein <value> \
  --carbs <value> \
  --fat <value> \
  --fibre <value> \
  --salt <value>
```

**Step 5: Verify with CLI**

```bash
python cli.py today
```

Expected: table with one row showing the spaghetti nutrition values.

**Step 6: If the nutrition JS selector didn't find the table**

Try this alternative selector and re-run:
```javascript
const text = document.body.innerText;
const match = text.match(/Per 100g[\s\S]{0,800}/i);
match ? match[0].substring(0, 500) : 'not found';
```

Use the extracted text to manually parse the values and insert them.

**Step 7: Commit**

```bash
git add nutrition.db
```

Wait — `nutrition.db` should be gitignored (contains personal purchase data). Add it first:

```bash
echo "nutrition.db" >> .gitignore
git add .gitignore
git commit -m "chore: gitignore nutrition.db (personal data)"
```

---

## Verification checklist

- [ ] `python db.py init` creates `nutrition.db`
- [ ] `python db.py insert --name "X" --calories 100 ...` stores a row
- [ ] `python cli.py today` shows the row with correct values
- [ ] `python cli.py history` shows date and item count
- [ ] Tesco product page nutrition JS extraction returns recognisable values
- [ ] Full shop test: run bolognese shop, check `python cli.py today` shows all 7 items
