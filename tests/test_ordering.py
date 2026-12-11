import io
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from PIL import Image
from werkzeug.security import generate_password_hash

from biteclub import create_app
from biteclub.db import db


class HiddenFields(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.values = {}
        self.feed(page.get_data(as_text=True))

    def handle_starttag(self, tag, attrs):
        field = dict(attrs)
        if tag == "input" and field.get("type") == "hidden":
            self.values[field["name"]] = field.get("value", "")


class OrderingTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.config = dict(TESTING=True, SECRET_KEY="test", DATABASE=str(root / "test.db"),
                           UPLOAD_FOLDER=str(root / "uploads"))
        self.app = create_app(self.config)
        self.customer = self.app.test_client()
        self.admin = self.app.test_client()
        with self.app.app_context(), db() as conn:
            conn.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'admin')",
                         ("Kitchen", "admin@example.test", generate_password_hash("kitchen-test")))
        self.admin.get("/admin/login")
        self.post(self.admin, "/admin/login", email="admin@example.test", password="kitchen-test")
        self.customer.get("/")

    def post(self, client, path, **fields):
        with client.session_transaction() as state:
            fields["csrf"] = state["csrf"]
        return client.post(path, data=fields)

    def start_checkout(self):
        self.post(self.customer, "/cart/change", id=1)
        response = self.customer.get("/checkout", follow_redirects=True)
        self.assertEqual(response.request.path, "/login")
        response = self.post(self.customer, "/register", email="buyer@example.test",
                             name="Buyer", password="buyer-test", next="/checkout")
        self.assertEqual(response.location, "/checkout")
        data = HiddenFields(self.customer.get(response.location)).values
        return dict(token=data["token"], quote=data["quote"], recipient="Buyer",
                    phone="০১৭১২৩৪৫৬৭৮", address="House 5, Dhaka")

    def test_checkout_tracking_and_repeat_order(self):
        payload = self.start_checkout()
        location = self.post(self.customer, "/checkout", **payload).location
        self.assertEqual(location, "/orders/1")
        self.assertEqual(self.post(self.customer, "/checkout", **payload).location, location)
        order = self.customer.get(location).get_data(as_text=True)
        self.assertIn("৳৩৯৯", order)
        self.assertIn("01712345678", order)
        self.assertIn('action="/orders/1/cancel"', order)
        previous = "pending"
        for status in ("confirmed", "preparing", "on_the_way", "delivered"):
            self.post(self.admin, "/admin/orders/1", previous=previous, status=status)
            fragment = self.customer.get(location + "/progress").get_data(as_text=True)
            self.assertIn(f'data-status="{status}"', fragment)
            self.assertNotIn('action="/orders/1/cancel"', fragment)
            self.post(self.customer, location + "/cancel")
            previous = status
        self.assertEqual(fragment.count("<time "), 5)
        self.post(self.customer, "/cart/change", id=2)
        checkout = self.customer.get("/checkout").get_data(as_text=True)
        self.assertIn("House 5, Dhaka", checkout)
        self.assertIn("01712345678", checkout)
        for page in ("/orders", "/cart", "/checkout"):
            self.assertEqual(self.customer.get(page).status_code, 200)

    def test_cancellation_ownership_and_stale_admin_update(self):
        location = self.post(self.customer, "/checkout", **self.start_checkout()).location
        other = self.app.test_client()
        other.get("/")
        self.post(other, "/register", email="other@example.test", name="Other", password="other-test")
        self.assertEqual(other.get(location + "/progress").status_code, 404)
        self.assertEqual(self.post(other, location + "/cancel").status_code, 404)
        self.assertEqual(self.customer.post(location + "/cancel").status_code, 400)
        self.post(self.customer, location + "/cancel")
        self.post(self.customer, location + "/cancel")
        self.post(self.admin, "/admin/orders/1", previous="pending", status="confirmed")
        progress = self.customer.get(location + "/progress").get_data(as_text=True)
        self.assertIn('data-status="cancelled"', progress)
        self.assertEqual(progress.count("<time "), 2)

    def test_checkout_rechecks_fee_and_open_status(self):
        data = self.start_checkout()
        self.post(self.admin, "/admin/settings", delivery_fee="75", is_open="on")
        updated = self.post(self.customer, "/checkout", **data)
        self.assertIn("৳৪২৪", updated.get_data(as_text=True))
        data["quote"] = HiddenFields(updated).values["quote"]
        self.post(self.admin, "/admin/settings", delivery_fee="75")
        self.assertIn("অর্ডার নেওয়া বন্ধ", self.post(self.customer, "/checkout", **data).get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db().execute("SELECT count(*) FROM orders").fetchone()[0], 0)

    def test_legacy_timeline_survives_restart(self):
        self.post(self.customer, "/checkout", **self.start_checkout())
        with self.app.app_context(), db() as conn:
            conn.execute("UPDATE orders SET status='preparing'")
            conn.execute("DELETE FROM order_events")
        for _ in range(2):
            create_app(self.config)
        with self.app.app_context():
            events = db().execute("SELECT status,occurred FROM order_events ORDER BY id").fetchall()
            self.assertEqual([row["status"] for row in events], ["pending", "preparing"])
            self.assertIsNotNone(events[0]["occurred"])
            self.assertIsNone(events[1]["occurred"])

    def test_admin_catalog_and_menu(self):
        for path in ("/admin/orders", "/admin/menu", "/admin/menu/new", "/admin/categories", "/admin/settings"):
            self.assertEqual(self.admin.get(path).status_code, 200)
        self.post(self.admin, "/admin/categories", name="Test meals", icon="plate")
        with self.app.app_context():
            category = db().execute("SELECT id FROM categories WHERE name='Test meals'").fetchone()[0]
        photo = io.BytesIO()
        Image.new("RGB", (10, 10)).save(photo, "PNG")
        photo.seek(0)
        fields = dict(name="Lunch box", category_id=category, price=225, description="Lunch",
                      available="on", image="smash-burger.jpg")
        self.post(self.admin, "/admin/menu/new", **fields, photo=(photo, "meal.png"))
        with self.app.app_context():
            item = db().execute("SELECT id,image FROM dishes WHERE name='Lunch box'").fetchone()
        with self.customer.get("/media/" + item["image"]) as image:
            self.assertEqual(image.mimetype, "image/webp")
        page = self.customer.get(f"/?q=Lunch&category={category}&sort=low").get_data(as_text=True)
        self.assertIn("<h3>Lunch box</h3>", page)
        self.assertNotIn("<h3>Double Smash</h3>", page)
        self.post(self.customer, "/cart/change", id=item["id"])
        edit_url = f"/admin/menu/{item['id']}"
        del fields["available"]
        self.post(self.admin, edit_url, **fields)
        self.assertIn("আপনার কার্ট এখন খালি", self.customer.get("/cart").get_data(as_text=True))
        self.post(self.admin, edit_url + "/delete")
        self.post(self.admin, "/admin/categories", id=category, action="delete")
        self.assertEqual(self.admin.get(edit_url).status_code, 404)


if __name__ == "__main__":
    unittest.main()
