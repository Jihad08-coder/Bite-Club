import re
import secrets
import sqlite3
from functools import wraps

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import db

bp = Blueprint("auth", __name__)


def valid_email(value):
    return len(value) <= 254 and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value) is not None


def requires(role):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                endpoint = "auth.admin_login" if role == "admin" else "auth.login"
                return redirect(url_for(endpoint, next=request.path))
            if g.user["role"] != role:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorate


def begin_session(user_id, keep_cart):
    cart = session.get("cart", {}) if keep_cart else {}
    session.clear()
    session.update(uid=user_id, cart=cart, csrf=secrets.token_urlsafe(32))
    session.permanent = True


def destination():
    target = request.values.get("next", "")
    if target in {"/checkout", "/orders", "/cart"} or re.fullmatch(r"/orders/[0-9]+", target):
        return target
    return url_for("shop.menu")


def sign_in(admin=False):
    target = destination()
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = db().execute("SELECT * FROM users WHERE email=? AND role=?",
                            (email, "admin" if admin else "customer")).fetchone()
        password = request.form.get("password", "")
        if user and len(password) <= 128 and check_password_hash(user["password_hash"], password):
            begin_session(user["id"], not admin)
            return redirect(url_for("admin.orders") if admin else target)
        flash("ইমেইল ও পাসওয়ার্ড আবার মিলিয়ে দেখুন।", "error")
    return render_template("auth.html", mode="admin" if admin else "login", target=target)


@bp.route("/login", methods=["GET", "POST"])
def login():
    return sign_in()


@bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    return sign_in(admin=True)


@bp.route("/register", methods=["GET", "POST"])
def register():
    target = destination()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not (1 <= len(name) <= 80 and valid_email(email) and 8 <= len(password) <= 128):
            flash("নাম, সঠিক ইমেইল ও ৮–১২৮ অক্ষরের পাসওয়ার্ড দিন।", "error")
        else:
            try:
                with db() as conn:
                    row = conn.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'customer')",
                                       (name, email, generate_password_hash(password)))
                begin_session(row.lastrowid, True)
                return redirect(target)
            except sqlite3.IntegrityError:
                flash("এই ইমেইল দিয়ে ইতিমধ্যেই অ্যাকাউন্ট খোলা হয়েছে।", "error")
    return render_template("auth.html", mode="register", target=target)


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("shop.menu"))
