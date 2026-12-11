import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, abort, g, render_template, request, session, url_for

from .db import GALLERY, db, init_app


def create_app(config=None):
    root = Path(__file__).resolve().parent.parent
    app = Flask(__name__, template_folder=str(root / "templates"), static_folder=str(root / "static"),
                instance_path=str(root / "instance"))
    app.config.update(DATABASE=str(root / "instance" / "biteclub.sqlite3"),
                      UPLOAD_FOLDER=str(root / "instance" / "uploads"), MAX_CONTENT_LENGTH=6 * 1024 * 1024,
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_REFRESH_EACH_REQUEST=False,
                      SESSION_COOKIE_SECURE=os.getenv("BITECLUB_HTTPS") == "1",
                      PERMANENT_SESSION_LIFETIME=timedelta(days=7))
    app.config.update(config or {})
    if not app.config.get("SECRET_KEY"):
        folder = Path(app.instance_path)
        folder.mkdir(exist_ok=True)
        key_path = folder / "session.key"
        if not key_path.exists():
            try:
                with key_path.open("xb") as f:
                    f.write(secrets.token_bytes(48))
            except FileExistsError:
                pass
        app.secret_key = os.environ.get("BITECLUB_SECRET_KEY") or key_path.read_bytes()
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    init_app(app)

    from . import admin, auth, shop
    app.register_blueprint(auth.bp)
    app.register_blueprint(shop.bp)
    app.register_blueprint(admin.bp)

    @app.before_request
    def load_session():
        if request.endpoint == "static":
            return
        g.user = db().execute("SELECT id,name,email,role FROM users WHERE id=?", (session.get("uid"),)).fetchone()
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        if request.method == "POST" and not hmac.compare_digest(
                request.form.get("csrf", "").encode(), session["csrf"].encode()):
            abort(400, description="পেজটি রিফ্রেশ করে আবার চেষ্টা করুন।")

    @app.context_processor
    def shared():
        return dict(csrf=session.get("csrf"), cart_count=sum(session.get("cart", {}).values()),
                    statuses=shop.STATUSES, gallery=GALLERY)

    @app.template_filter("bn")
    def bn(value):
        return str(value).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))

    @app.template_filter("dhaka")
    def dhaka(value):
        local = datetime.fromisoformat(value).replace(tzinfo=timezone.utc).astimezone(timezone(timedelta(hours=6)))
        months = "জানুয়ারি ফেব্রুয়ারি মার্চ এপ্রিল মে জুন জুলাই আগস্ট সেপ্টেম্বর অক্টোবর নভেম্বর ডিসেম্বর".split()
        return bn(f"{local.day} {months[local.month-1]} {local.year}, {local:%H:%M}")

    @app.template_global()
    def food_image(name):
        if name.startswith("upload-"):
            return url_for("shop.upload", name=name)
        return url_for("static", filename="images/" + name)

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        if response.mimetype in ("text/html", "application/json"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def error_page(error):
        messages = {400:"অনুরোধটি যাচাই করা যায়নি।", 403:"এই পেজটি দেখার অনুমতি নেই।",
                    404:"পেজটি খুঁজে পাওয়া যায়নি।", 413:"ছবির ফাইল ৫ মেগাবাইটের মধ্যে রাখুন।"}
        return render_template("error.html", code=error.code, message=messages[error.code]), error.code
    return app
