import sqlite3
from pathlib import Path

from flask import current_app, g


CATEGORIES = [
    ("বার্গার", "burger"), ("বিরিয়ানি", "rice"), ("চিকেন ফ্রাই", "chicken"),
    ("পিৎজা", "pizza"), ("পানীয়", "drink"),
]

DISHES = [
    (1, "Double Smash", "দুই লেয়ার বিফ প্যাটি, মেল্টেড চেডার আর আমাদের নিজস্ব সস।", 349, "smash-burger.jpg"),
    (2, "Chicken Biriyani", "সুগন্ধি চাল, মশলাদার চিকেন আর বেরেস্তার দম বিরিয়ানি।", 249, "chicken-biryani.jpg"),
    (3, "Crispy Chicken Fry", "ক্রিসপি কোটিংয়ে মোড়ানো রসালো চিকেন, সঙ্গে হাউস ডিপ।", 199, "fried-chicken.jpg"),
    (1, "Chicken Burger", "চিকেন প্যাটি, ফ্রেশ লেটুস আর ক্রিমি মেয়ো।", 269, "chicken-burger.jpg"),
    (4, "Margherita Pizza", "টমেটো সস, মোৎজারেলা আর বেসিলের ক্লাসিক পিৎজা।", 399, "margherita.jpg"),
    (5, "Mint Lime Cooler", "লেবু, তাজা পুদিনা আর বরফের ঠান্ডা শরবত।", 99, "mint-lime.jpg"),
    (2, "Saffron Biriyani", "জাফরানি চাল আর মশলায় রান্না করা চিকেনের বিরিয়ানি।", 299, "saffron-biryani.jpg"),
    (3, "Chicken Basket", "ভাগ করে খাওয়ার জন্য ক্রিসপি ফ্রাইড চিকেন বাস্কেট।", 449, "chicken-basket.jpg"),
    (5, "Mango Lassi", "আম আর দই দিয়ে তৈরি ঘন, ঠান্ডা লাচ্ছি।", 149, "mango-lassi.jpg"),
]
GALLERY = [dish[-1] for dish in DISHES]


def db():
    if "db" not in g:
        conn = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        g.db = conn
    return g.db


def init_app(app):
    @app.teardown_appcontext
    def close_db(_error):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    with app.app_context():
        conn = db()
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            # Older orders only recorded the placement time and most recent status.
            conn.execute("""INSERT INTO order_events(order_id,status,occurred)
                            SELECT id,'pending',created FROM orders o
                            WHERE NOT EXISTS (SELECT 1 FROM order_events e WHERE e.order_id=o.id)""")
            conn.execute("""INSERT INTO order_events(order_id,status,occurred)
                            SELECT id,status,NULL FROM orders o WHERE status!='pending'
                            AND NOT EXISTS (SELECT 1 FROM order_events e
                                            WHERE e.order_id=o.id AND e.status=o.status)""")
            if conn.execute("SELECT 1 FROM settings").fetchone() is None:
                conn.execute("INSERT INTO settings(id,delivery_fee,is_open) VALUES(1,50,1)")
                conn.executemany("INSERT INTO categories(name,icon) VALUES(?,?)", CATEGORIES)
                conn.executemany("INSERT INTO dishes(category_id,name,description,price,image) VALUES(?,?,?,?,?)", DISHES)
