import hashlib
import json
import re
import secrets

from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template,
                   request, send_from_directory, session, url_for)

from .auth import requires
from .db import db

bp = Blueprint("shop", __name__)
STATUSES = {"pending": "অপেক্ষমাণ", "confirmed": "নিশ্চিত হয়েছে", "preparing": "রান্না চলছে",
            "on_the_way": "ডেলিভারির পথে", "delivered": "পৌঁছেছে", "cancelled": "বাতিল"}
TRANSITIONS = {"pending": ("confirmed", "cancelled"), "confirmed": ("preparing", "cancelled"),
               "preparing": ("on_the_way", "cancelled"), "on_the_way": ("delivered", "cancelled"),
               "delivered": (), "cancelled": ()}


def settings():
    return db().execute("SELECT * FROM settings WHERE id=1").fetchone()


def dishes():
    return db().execute("""SELECT d.*,c.name AS category,c.icon FROM dishes d
                           JOIN categories c ON c.id=d.category_id ORDER BY d.id""").fetchall()


@bp.get("/")
def menu():
    foods = dishes()
    categories = db().execute("SELECT * FROM categories ORDER BY id").fetchall()
    selected = request.args.get("category", type=int)
    query = request.args.get("q", "").strip()[:100]
    sort = request.args.get("sort", "popular")
    visible = [item for item in foods if (not selected or item["category_id"] == selected)
               and query.casefold() in " ".join([item["name"], item["description"], item["category"]]).casefold()]
    if sort in ("low", "high"):
        visible.sort(key=lambda item: item["price"], reverse=sort == "high")
    featured = [d for d in foods if d["available"]][:3]
    return render_template("menu.html", foods=visible, categories=categories, selected=selected,
                           query=query, sort=sort, featured=featured, settings=settings())


@bp.get("/media/<name>")
def upload(name):
    if not re.fullmatch(r"upload-[a-f0-9]{32}\.webp", name):
        abort(404)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], name)


@bp.get("/credits")
def credits():
    return render_template("credits.html")


def cart_details():
    quantities = session.get("cart", {})
    lines = []
    if quantities:
        placeholders = ",".join("?" for _ in quantities)
        rows = db().execute(f"SELECT * FROM dishes WHERE id IN ({placeholders}) ORDER BY id", tuple(quantities))
        for dish in rows:
            if dish["available"]:
                quantity = quantities[str(dish["id"])]
                lines.append(dict(dish=dict(dish), quantity=quantity, total=quantity * dish["price"]))
    clean = {str(line["dish"]["id"]): line["quantity"] for line in lines}
    if clean != quantities:
        session["cart"] = clean
        flash("যেসব খাবার এখন পাওয়া যাচ্ছে না, সেগুলো কার্ট থেকে সরানো হয়েছে।", "info")
    subtotal = sum(line["total"] for line in lines)
    fee = settings()["delivery_fee"] if lines else 0
    return dict(lines=lines, subtotal=subtotal, fee=fee, total=subtotal+fee, count=sum(clean.values()))


def quote(cart):
    snapshot = [(r["dish"]["id"], r["dish"]["name"], r["dish"]["price"], r["quantity"]) for r in cart["lines"]]
    return hashlib.sha256(json.dumps([snapshot, cart["fee"]]).encode()).hexdigest()


@bp.get("/cart")
def cart():
    return render_template("cart.html", cart=cart_details())


@bp.get("/cart/panel")
def cart_panel():
    return render_template("_cart.html", cart=cart_details(), drawer=True)


@bp.post("/cart/change")
def change_cart():
    ajax = request.headers.get("X-Requested-With") == "fetch"
    item_id = request.form.get("id", type=int)
    action = request.form.get("action", "add")
    quantities = session.get("cart", {}).copy()
    key = str(item_id)
    message, error = "কার্ট আপডেট হয়েছে।", False
    amount = quantities.get(key, 0)
    if action == "add":
        available = db().execute("SELECT available FROM dishes WHERE id=?", (item_id,)).fetchone()
        if not available or not available["available"] or not settings()["is_open"]:
            message, error = "এই মুহূর্তে খাবারটি অর্ডার করা যাচ্ছে না।", True
        elif amount >= 20 or (not amount and len(quantities) >= 40):
            message, error = "একই খাবার ২০টি ও এক অর্ডারে ৪০ ধরনের খাবার নেওয়া যাবে।", True
        else:
            quantities[key] = amount + 1
            message = "খাবারটি কার্টে যোগ হয়েছে।"
    elif action in ("minus", "remove"):
        if action == "remove" or amount <= 1:
            quantities.pop(key, None)
        else:
            quantities[key] = amount - 1
    else:
        abort(400)
    session["cart"] = quantities
    detail = cart_details()
    if ajax:
        return jsonify(message=message, error=error, count=detail["count"],
                       panel=render_template("_cart.html", cart=detail, drawer=True)), (409 if error else 200)
    flash(message, "error" if error else "success")
    return redirect(url_for("shop.cart" if request.form.get("return_to") == "cart" else "shop.menu"))


@bp.route("/checkout", methods=["GET", "POST"])
@requires("customer")
def checkout():
    conn = db()
    if request.method == "POST":
        token = request.form.get("token", "")
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT id FROM orders WHERE user_id=? AND checkout_token=?",
                                    (g.user["id"], token)).fetchone()
            if existing:
                return redirect(url_for("shop.order", order_id=existing["id"]))
            detail = cart_details()
            if not detail["lines"]:
                return redirect(url_for("shop.cart"))
            name = request.form.get("recipient", "").strip()
            phone = request.form.get("phone", "").strip().translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
            phone = re.sub(r"[\s()-]", "", phone)
            address = request.form.get("address", "").strip()
            note = request.form.get("note", "").strip()
            if not settings()["is_open"]:
                flash("অর্ডার নেওয়া এখন বন্ধ আছে।", "error")
            elif not token or token != session.get("checkout_token") or request.form.get("quote") != quote(detail):
                flash("কার্ট বা দাম বদলেছে। নতুন হিসাব দেখে অর্ডার নিশ্চিত করুন।", "error")
            elif not (1 <= len(name) <= 80 and re.fullmatch(r"(?:\+?88)?01[3-9]\d{8}", phone)
                      and 5 <= len(address) <= 400 and len(note) <= 400):
                flash("নাম, বাংলাদেশের মোবাইল নম্বর ও সম্পূর্ণ ঠিকানা দিন।", "error")
            else:
                order_id = conn.execute("""INSERT INTO orders(user_id,recipient,phone,address,note,subtotal,
                    delivery_fee,checkout_token) VALUES(?,?,?,?,?,?,?,?)""",
                    (g.user["id"], name, phone, address, note, detail["subtotal"], detail["fee"], token)).lastrowid
                conn.executemany("INSERT INTO order_items(order_id,dish_name,price,quantity) VALUES(?,?,?,?)",
                                 [(order_id, r["dish"]["name"], r["dish"]["price"], r["quantity"]) for r in detail["lines"]])
                session["cart"] = {}
                session.pop("checkout_token", None)
                flash("আপনার অর্ডার পেয়েছি!", "success")
                return redirect(url_for("shop.order", order_id=order_id))
    detail = cart_details()
    if not detail["lines"]:
        return redirect(url_for("shop.cart"))
    session.setdefault("checkout_token", secrets.token_urlsafe(24))
    previous = conn.execute("""SELECT recipient,phone,address FROM orders
                               WHERE user_id=? ORDER BY id DESC LIMIT 1""", (g.user["id"],)).fetchone()
    return render_template("checkout.html", cart=detail, quote=quote(detail), token=session["checkout_token"],
                           previous=previous, is_open=settings()["is_open"])


def order_items(order_id):
    return db().execute("SELECT * FROM order_items WHERE order_id=? ORDER BY id", (order_id,)).fetchall()


def order_events(order_id):
    return db().execute("SELECT status,occurred FROM order_events WHERE order_id=? ORDER BY id",
                        (order_id,)).fetchall()


@bp.get("/orders")
@requires("customer")
def orders():
    rows = db().execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", (g.user["id"],)).fetchall()
    return render_template("orders.html", orders=rows)


def customer_order(order_id):
    row = db().execute("SELECT * FROM orders WHERE id=? AND user_id=?", (order_id, g.user["id"])).fetchone()
    if row is None:
        abort(404)
    return row


@bp.get("/orders/<int:order_id>")
@requires("customer")
def order(order_id):
    return render_template("order.html", order=customer_order(order_id), lines=order_items(order_id),
                           events=order_events(order_id))


@bp.get("/orders/<int:order_id>/progress")
@requires("customer")
def order_progress(order_id):
    return render_template("_order_progress.html", order=customer_order(order_id), events=order_events(order_id))


@bp.post("/orders/<int:order_id>/cancel")
@requires("customer")
def cancel_order(order_id):
    customer_order(order_id)
    with db() as conn:
        changed = conn.execute("UPDATE orders SET status='cancelled' WHERE id=? AND user_id=? AND status='pending'",
                               (order_id, g.user["id"]))
    if changed.rowcount:
        flash("আপনার অর্ডার বাতিল হয়েছে।", "success")
    else:
        flash("শুধু অপেক্ষমাণ অর্ডার বাতিল করা যায়।", "info")
    return redirect(url_for("shop.order", order_id=order_id))
