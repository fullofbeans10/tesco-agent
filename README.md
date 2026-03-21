# Tesco Shopping Assistant

An AI agent that automates grocery shopping on [tesco.com](https://www.tesco.com) using Claude Code and a Chrome browser. It searches for ingredients, adds them to your basket, scrapes nutritional information from each product page, and stores it in a local SQLite database for tracking.

## How It Works

1. You give Claude Code a recipe or shopping list
2. Claude controls your Chrome browser to search Tesco, pick products, and add them to your basket
3. After each item is added, Claude navigates to the product page, extracts the per-100g nutrition table, and saves it locally
4. Once done, Claude summarises your basket and waits for your go-ahead before checkout

## Prerequisites

- [Claude Code](https://claude.ai/code) with the **superpowers-chrome** MCP tool configured
- Python 3
- Google Chrome

## Setup

1. Launch Chrome with remote debugging enabled:

   **Windows:**
   ```
   tesco-chrome.bat
   ```

   **macOS:**
   ```bash
   /Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome \
     --remote-debugging-port=9222 \
     --user-data-dir="$HOME/.chrome-tesco-profile" \
     https://www.tesco.com
   ```

2. Log into your Tesco account in the browser if prompted.

3. Start Claude Code in this directory and give it a shopping list.

## Nutrition Tracking

Every product added to the basket gets its nutrition scraped and stored in a local SQLite database (`nutrition.db`).

### Querying nutrition data

```bash
# View today's shop
python cli.py today

# View a specific date
python cli.py shop 2026-03-20

# List all shopping dates
python cli.py history
```

### Example output

```
Shop: 2026-03-20

Product                                       Weight   Calories  Protein(g)  Carbs(g)    Fat(g)  Fibre(g)   Salt(g)
--------------------------------------------------------------------------------------------------------------
Tesco British Beef Mince 500G                   500.0g      171.0       17.1       0.0      11.4        0.0      0.6
Hearty Food Co. Spaghetti Pasta 500G            500.0g      355.0       12.5      72.0       1.5        3.0      0.0
--------------------------------------------------------------------------------------------------------------
TOTAL (actual)                                            2630.0      148.0     360.0      64.5       15.0      3.0
```

### Manual insert

```bash
python db.py insert \
  --name "Product Name" \
  --url "https://www.tesco.com/groceries/en-GB/products/12345" \
  --weight 500 \
  --calories 200 \
  --protein 10 \
  --carbs 30 \
  --fat 5 \
  --fibre 3 \
  --salt 0.5
```

## Project Structure

```
tesco-agent/
  CLAUDE.md          # Instructions for Claude Code
  db.py              # SQLite database layer (init + insert)
  cli.py             # CLI for querying nutrition data
  nutrition.db       # SQLite database (gitignored, created on first use)
  tesco-chrome.bat   # Windows script to launch Chrome with remote debugging
  docs/plans/        # Design documents
```
