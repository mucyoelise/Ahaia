"""Gives an existing account access to the admin page (/admin), or takes it away.

Run from backend/:
    .venv/Scripts/python.exe make_admin.py someone@example.com
    .venv/Scripts/python.exe make_admin.py someone@example.com --remove
"""

import argparse
import sqlite3
import sys

import admin_report
import app  # resolves DB_PATH from .env and creates missing tables, like the server does
from seed import DEMO_ACCOUNTS


def main() -> int:
    parser = argparse.ArgumentParser(description="Give or remove admin access.")
    parser.add_argument("email")
    parser.add_argument("--remove", action="store_true", help="take admin access away")
    args = parser.parse_args()

    if args.email.strip().lower() in DEMO_ACCOUNTS and not args.remove:
        print("That is a demo account whose password is in the source code, so it can't be an admin.")
        return 1
    conn = sqlite3.connect(app.DB_PATH)
    try:
        found = admin_report.set_admin(conn, args.email, not args.remove)
    finally:
        conn.close()
    if not found:
        print("No account has that email. Register it in the app first, then run this again.")
        return 1
    print("Admin access removed." if args.remove else "Done. Sign in with that account to open the admin page.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
