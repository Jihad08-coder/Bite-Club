import argparse
import getpass
import os
import sys
from sqlite3 import IntegrityError

from waitress import serve
from werkzeug.security import check_password_hash, generate_password_hash

from biteclub import create_app
from biteclub.db import db
from biteclub.auth import valid_email


def read_password(prompt):
    if os.name != "nt" or not sys.stdin.isatty():
        return getpass.getpass(prompt)

    import msvcrt

    print(prompt, end="", flush=True)
    characters = []
    while True:
        key = msvcrt.getwch()
        if key == "\r":
            print()
            return "".join(characters)
        if key == "\x03":
            raise KeyboardInterrupt
        if key in ("\x00", "\xe0"):
            msvcrt.getwch()
        elif key == "\b":
            if characters:
                characters.pop()
                print("\b \b", end="", flush=True)
        elif key.isprintable():
            characters.append(key)
            print("*", end="", flush=True)


def new_password():
    print("Type your new Bite Club password and press Enter.")
    while True:
        password = read_password("New password (10-128 characters, including a letter and a digit): ")
        if not 10 <= len(password) <= 128:
            print("Enter 10 to 128 characters. Try again.")
            continue
        if not any(ch.isalpha() for ch in password) or not any(ch.isdecimal() for ch in password):
            print("Include at least one letter and one digit. Try again.")
            continue
        if password == read_password("Type the same password again and press Enter: "):
            return password
        print("Passwords did not match. Try again.")


def create_admin(app):
    email = input("Admin email: ").strip().lower()
    if not valid_email(email):
        raise SystemExit("Enter a valid email address.")
    password = new_password()
    with app.app_context():
        try:
            with db() as conn:
                conn.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'admin')",
                             ("Admin", email, generate_password_hash(password)))
        except IntegrityError:
            raise SystemExit("This email is in use. Use a different admin email.")
    print("Admin created. Open /admin/login to sign in.")


def change_admin_password(app, *, reset=False):
    email = input("Admin email: ").strip().lower()
    with app.app_context():
        conn = db()
        admin = conn.execute("SELECT id,password_hash FROM users WHERE email=? AND role='admin'",
                             (email,)).fetchone()
        if not admin:
            raise SystemExit("No admin account found for this email.")
        if not reset and not check_password_hash(admin["password_hash"], read_password("Current password: ")):
            raise SystemExit("Check your current password.")
        replacement = generate_password_hash(new_password())
        with conn:
            updated = conn.execute("UPDATE users SET password_hash=? WHERE id=? AND role='admin' AND password_hash=?",
                                   (replacement, admin["id"], admin["password_hash"]))
            if not updated.rowcount:
                raise SystemExit("Account changed. Run the command again.")
    print("Admin password changed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Bite Club food ordering")
    parser.add_argument("command", choices=["run", "create-admin", "change-admin-password", "reset-admin-password"],
                        default="run", nargs="?")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    app = create_app()
    if args.command == "create-admin":
        create_admin(app)
    elif args.command in ("change-admin-password", "reset-admin-password"):
        change_admin_password(app, reset=args.command == "reset-admin-password")
    else:
        print(f"Bite Club is ready at http://127.0.0.1:{args.port}", flush=True)
        serve(app, host="127.0.0.1", port=args.port)
