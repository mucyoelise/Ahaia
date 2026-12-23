"""Gives an account access to the admin portal. There is deliberately no way to become
an admin through the website.

Usage (from the backend/ folder):
    python make_admin.py someone@example.com            # promote, or create if new
    python make_admin.py someone@example.com --revoke   # back to a normal learner

A new account's password comes from ADMIN_PASSWORD if set, otherwise you're asked for
it. Promoting an existing account never changes its password. Admins aren't counted as
students in reports, so a separate account is best if you also study on the site.
"""

import argparse
import getpass
import os
import sqlite3
import sys

from werkzeug.security import generate_password_hash

import app

MIN_PASSWORD_LENGTH = 8


def set_role(conn: sqlite3.Connection, email: str, role: str) -> bool:
    cursor = conn.execute("UPDATE users SET role = ? WHERE email = ?", (role, email))
    conn.commit()
    return cursor.rowcount > 0


def create_admin(conn: sqlite3.Connection, email: str, password: str) -> None:
    conn.execute(
        "INSERT INTO users (email, password_hash, role) VALUES (?, ?, 'admin')",
        (email, generate_password_hash(password)),
    )
    conn.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description="Give an account access to the admin portal.")
    parser.add_argument("email")
    parser.add_argument("--revoke", action="store_true", help="turn an admin back into a learner")
    args = parser.parse_args()
    email = args.email.strip().lower()

    conn = sqlite3.connect(app.DB_PATH)
    try:
        if set_role(conn, email, "learner" if args.revoke else "admin"):
            print(f"{email} is {'no longer' if args.revoke else 'now'} an admin. They should log in again.")
            return
        if args.revoke:
            sys.exit(f"No account with the email {email}.")
        password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass(f"New password for {email}: ")
        if len(password) < MIN_PASSWORD_LENGTH:
            sys.exit(f"The password must be at least {MIN_PASSWORD_LENGTH} characters.")
        create_admin(conn, email, password)
        print(f"Created admin account {email}.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
