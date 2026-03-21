import argparse
from datetime import date
from db import get_connection, init_db


COLS = ["calories_per_100g", "protein_per_100g", "carbs_per_100g",
        "fat_per_100g", "fibre_per_100g", "salt_per_100g"]
LABELS = ["Calories", "Protein(g)", "Carbs(g)", "Fat(g)", "Fibre(g)", "Salt(g)"]


def format_val(v):
    return f"{v:.1f}" if v is not None else "-"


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
            if v is not None and weight_g is not None:
                totals[i] += v * (weight_g / 100.0)
        print(line)
    print("-" * len(header))
    total_line = f"{'TOTAL (actual)':<45} {'':>9} " + " ".join(f"{t:>10.1f}" for t in totals)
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
