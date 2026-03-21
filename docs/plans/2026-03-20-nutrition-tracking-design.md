# Nutrition Tracking Design

**Date:** 2026-03-20
**Status:** Approved

## Goal

Automatically capture nutritional information for every item added to the Tesco basket during a shop, store it locally in SQLite, and provide a CLI to query purchase history and nutrition totals.

Long-term direction: evolve into an app that tracks all nutrition from Tesco purchases and helps balance diet.

## Scope (PoC)

- Scrape nutrition from Tesco product pages during every shop
- Store to local SQLite database
- CLI to view per-shop and per-day nutrition totals
- No hosted backend, no UI — CLI only for now

## Architecture

```
tesco-agent/
  nutrition.db       — SQLite database (gitignored)
  db.py              — DB initialisation and insert/query functions
  cli.py             — CLI for viewing nutrition data
  CLAUDE.md          — updated with nutrition scraping instructions
  docs/plans/        — design documents
```

## Shopping Flow

Current flow: search → add to basket

New flow per ingredient:
1. Search Tesco for item
2. Add to basket
3. Navigate to the product's Tesco page (URL known from search results)
4. Extract nutrition table (per 100g values)
5. Run `python db.py insert` via Bash to write to SQLite
6. Move to next ingredient

## Data Model

Single `purchases` table:

```sql
CREATE TABLE purchases (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_date        TEXT NOT NULL,        -- YYYY-MM-DD
    product_name     TEXT NOT NULL,
    product_url      TEXT,
    weight_g         REAL,                 -- pack size in grams
    calories_per_100g  REAL,
    protein_per_100g   REAL,
    carbs_per_100g     REAL,
    fat_per_100g       REAL,
    fibre_per_100g     REAL,
    salt_per_100g      REAL
);
```

Each row = one item from one shop. `shop_date` groups a shop and enables daily/historical summaries.

## Error Handling

If a product page has no nutrition table (e.g. loose produce), store the item with all nutrition fields as NULL. The purchase record is kept complete; missing macros are flagged in CLI output.

## CLI Interface

```
python cli.py today                  # nutrition totals for today's shop
python cli.py shop 2026-03-20        # nutrition for a specific shop date
python cli.py history                # list all shop dates with item counts
```

Output columns: calories, protein, carbs, fat, fibre, salt — both per-item and summed total.

## Data Source

Tesco product pages scraped via superpowers-chrome MCP during shopping. No external APIs or third-party nutrition databases at this stage.

## Future Directions

- Per-recipe nutrition grouping
- Daily intake targets and balance tracking
- Firebase sync for mobile access
- Claude mobile → local bridge endpoint
