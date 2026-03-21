import sqlite3
import argparse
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
