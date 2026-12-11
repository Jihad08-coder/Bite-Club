CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL COLLATE NOCASE UNIQUE,
  password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('customer','admin'))
);
CREATE TABLE IF NOT EXISTS settings (
  id INTEGER PRIMARY KEY CHECK(id=1), delivery_fee INTEGER NOT NULL CHECK(delivery_fee>=0),
  is_open INTEGER NOT NULL CHECK(is_open IN (0,1))
);
CREATE TABLE IF NOT EXISTS categories (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, icon TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dishes (
  id INTEGER PRIMARY KEY, category_id INTEGER NOT NULL REFERENCES categories(id),
  name TEXT NOT NULL, description TEXT NOT NULL, price INTEGER NOT NULL CHECK(price>0),
  image TEXT NOT NULL, available INTEGER NOT NULL DEFAULT 1 CHECK(available IN (0,1))
);
CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  recipient TEXT NOT NULL, phone TEXT NOT NULL, address TEXT NOT NULL, note TEXT NOT NULL,
  subtotal INTEGER NOT NULL, delivery_fee INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','confirmed','preparing','on_the_way','delivered','cancelled')),
  checkout_token TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(user_id,checkout_token)
);
CREATE TABLE IF NOT EXISTS order_items (
  id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
  dish_name TEXT NOT NULL, price INTEGER NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>0)
);
CREATE INDEX IF NOT EXISTS orders_by_customer ON orders(user_id,id DESC);
CREATE INDEX IF NOT EXISTS items_by_order ON order_items(order_id);

CREATE TABLE IF NOT EXISTS order_events (
  id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
  status TEXT NOT NULL, occurred TEXT
);
CREATE INDEX IF NOT EXISTS events_by_order ON order_events(order_id,id);
CREATE TRIGGER IF NOT EXISTS record_new_order AFTER INSERT ON orders
BEGIN
  INSERT INTO order_events(order_id,status,occurred) VALUES(NEW.id,NEW.status,NEW.created);
END;
CREATE TRIGGER IF NOT EXISTS record_order_status AFTER UPDATE OF status ON orders
WHEN OLD.status <> NEW.status
BEGIN
  INSERT INTO order_events(order_id,status,occurred) VALUES(NEW.id,NEW.status,CURRENT_TIMESTAMP);
END;
