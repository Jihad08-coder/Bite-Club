import sqlite3
import uuid
import warnings
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from PIL import Image, ImageOps, UnidentifiedImageError

from .auth import requires
from .db import GALLERY, db
from .shop import TRANSITIONS, dishes, order_events, order_items, settings

bp = Blueprint("admin", __name__, url_prefix="/admin")
ICONS = {"burger": "বার্গার", "rice": "বিরিয়ানি", "chicken": "চিকেন", "pizza": "পিৎজা",
         "drink": "পানীয়", "plate": "অন্যান্য"}


def get_categories():
    return db().execute("SELECT * FROM categories ORDER BY id").fetchall()


def find_dish(dish_id):
    row = db().execute("SELECT * FROM dishes WHERE id=?", (dish_id,)).fetchone()
    if row is None:
        abort(404)
    return row


@bp.get("")
@bp.get("/orders")
@requires("admin")
def orders():
    selected = request.args.get("status", "")
    rows = db().execute("SELECT * FROM orders WHERE (?='' OR status=?) ORDER BY id DESC",
                        (selected, selected)).fetchall()
    return render_template("admin/orders.html", orders=rows, selected=selected, tab="orders")


@bp.route("/orders/<int:order_id>", methods=["GET", "POST"])
@requires("admin")
def order(order_id):
    conn = db()
    row = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not row:
        abort(404)
    if request.method == "POST":
        status = request.form.get("status")
        before = request.form.get("previous")
        if before != row["status"] or status not in TRANSITIONS[row["status"]]:
            flash("অর্ডারের বর্তমান অবস্থা দেখে আবার চেষ্টা করুন।", "error")
        else:
            with conn:
                changed = conn.execute("UPDATE orders SET status=? WHERE id=? AND status=?", (status, order_id, before))
            if changed.rowcount:
                flash("অর্ডারের অবস্থা আপডেট হয়েছে।", "success")
            else:
                flash("অর্ডারের অবস্থা ইতিমধ্যে বদলেছে।", "error")
        return redirect(url_for("admin.order", order_id=order_id))
    return render_template("order.html", order=row, lines=order_items(order_id),
                           admin_view=True, events=order_events(order_id), transitions=TRANSITIONS[row["status"]])


@bp.get("/menu")
@requires("admin")
def menu():
    return render_template("admin/menu.html", foods=dishes(), tab="menu")


def uploaded_image(upload):
    if not upload or not upload.filename:
        return None
    upload.stream.seek(0, 2)
    if upload.stream.tell() > 5 * 1024 * 1024:
        raise ValueError("ছবি ৫ মেগাবাইটের মধ্যে রাখুন।")
    upload.stream.seek(0)
    filename = f"upload-{uuid.uuid4().hex}.webp"
    path = Path(current_app.config["UPLOAD_FOLDER"]) / filename
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(upload.stream, formats=("JPEG", "PNG", "WEBP")) as image:
                if image.width * image.height > 20_000_000:
                    raise ValueError("ছবিটি ২০ মেগাপিক্সেলের মধ্যে রাখুন।")
                image.thumbnail((1400, 1400))
                ImageOps.exif_transpose(image).convert("RGB").save(path, "WEBP", quality=85)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        path.unlink(missing_ok=True)
        raise ValueError("একটি সঠিক JPG, PNG অথবা WebP ছবি দিন।") from None
    return filename


@bp.route("/menu/new", methods=["GET", "POST"])
@bp.route("/menu/<int:dish_id>", methods=["GET", "POST"])
@requires("admin")
def edit_dish(dish_id=None):
    item = find_dish(dish_id) if dish_id is not None else None
    categories = get_categories()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        price = request.form.get("price", type=int)
        category = request.form.get("category_id", type=int)
        image = request.form.get("image", "")
        available = int("available" in request.form)
        try:
            if not (1 <= len(name) <= 70 and len(description) <= 220 and price and 1 <= price <= 100000
                    and category in {c["id"] for c in categories}):
                raise ValueError("খাবারের নাম, ক্যাটাগরি ও ১–১০০০০০ টাকার মধ্যে দাম দিন।")
            new_image = uploaded_image(request.files.get("photo"))
            image = new_image or image
            if not new_image and image not in GALLERY and not (item and image == item["image"]):
                raise ValueError("খাবারের একটি ছবি বেছে নিন।")
            values = (name, description, price, category, image, available)
            with db() as conn:
                if item:
                    conn.execute("""UPDATE dishes SET name=?,description=?,price=?,category_id=?,image=?,available=?
                                    WHERE id=?""", (*values, dish_id))
                else:
                    conn.execute("""INSERT INTO dishes(name,description,price,category_id,image,available)
                                    VALUES(?,?,?,?,?,?)""", values)
            flash("খাবারটি সংরক্ষণ করা হয়েছে।", "success")
            return redirect(url_for("admin.menu"))
        except ValueError as error:
            flash(str(error), "error")
    return render_template("admin/dish.html", item=item, categories=categories, tab="menu")


@bp.post("/menu/<int:dish_id>/delete")
@requires("admin")
def delete_dish(dish_id):
    find_dish(dish_id)
    with db() as conn:
        conn.execute("DELETE FROM dishes WHERE id=?", (dish_id,))
    flash("মেনু থেকে খাবারটি সরানো হয়েছে।", "success")
    return redirect(url_for("admin.menu"))


@bp.route("/categories", methods=["GET", "POST"])
@requires("admin")
def categories():
    if request.method == "POST":
        item_id = request.form.get("id", type=int)
        name = request.form.get("name", "").strip()
        icon = request.form.get("icon", "")
        deleting = request.form.get("action") == "delete"
        try:
            with db() as conn:
                if deleting:
                    conn.execute("DELETE FROM categories WHERE id=?", (item_id,))
                elif not (1 <= len(name) <= 35 and icon in ICONS):
                    raise ValueError("ক্যাটাগরির নাম ও আইকন দিন।")
                elif item_id is None:
                    conn.execute("INSERT INTO categories(name,icon) VALUES(?,?)", (name, icon))
                else:
                    conn.execute("UPDATE categories SET name=?,icon=? WHERE id=?", (name, icon, item_id))
            flash("ক্যাটাগরি আপডেট হয়েছে।", "success")
        except sqlite3.IntegrityError:
            flash("আগে এই ক্যাটাগরির খাবারগুলো সরিয়ে নিন।" if deleting else "এই নামের ক্যাটাগরি ইতিমধ্যে আছে।", "error")
        except ValueError as error:
            flash(str(error), "error")
        return redirect(url_for("admin.categories"))
    return render_template("admin/categories.html", categories=get_categories(), icons=ICONS, tab="categories")


@bp.route("/settings", methods=["GET", "POST"])
@requires("admin")
def preferences():
    if request.method == "POST":
        fee = request.form.get("delivery_fee", type=int)
        if fee is None or not 0 <= fee <= 10000:
            flash("ডেলিভারি চার্জ ০–১০০০০ টাকার মধ্যে দিন।", "error")
        else:
            with db() as conn:
                conn.execute("UPDATE settings SET delivery_fee=?,is_open=? WHERE id=1",
                             (fee, int("is_open" in request.form)))
            flash("সেটিংস সংরক্ষণ করা হয়েছে।", "success")
            return redirect(url_for("admin.preferences"))
    return render_template("admin/settings.html", settings=settings(), tab="settings")
