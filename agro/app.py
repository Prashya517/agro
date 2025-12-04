import os
import sqlite3
from flask import (
    Flask, render_template, request, redirect, url_for, flash, session, g, send_from_directory
)
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime

youtube_list = [
    "5qap5aO4i9A",
    "ktvTqknDobU",
    "mV7vGrw6kQo"
]

products_list = [
    {"name": "Organic Fertilizer", "price": 299, "image": "fertilizer.jpg"},
    {"name": "Agri Sprayer", "price": 999, "image": "sprayer.jpg"},
    {"name": "Seed Pack", "price": 149, "image": "seeds.jpg"}
]


BASE_DIR = os.path.dirname(__file__)
DB_PATH = os.path.join(BASE_DIR, "agri.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__, static_folder="static", template_folder="templates")
app.secret_key = "replace_this_with_a_strong_secret"
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['DB_PATH'] = DB_PATH


def get_db():
    db = getattr(g, "_database", None)
    if db is None:
        db = g._database = sqlite3.connect(app.config['DB_PATH'])
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exc):
    db = getattr(g, "_database", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    cur = db.cursor()

    # Create tables
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT UNIQUE,
        password TEXT,
        role TEXT DEFAULT 'user'
    );

    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        short_desc TEXT,
        long_desc TEXT,
        price REAL,
        image TEXT,
        vendor_id INTEGER,
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        total REAL,
        created_at TEXT
    );
    """)
    db.commit()

    # Seed admin, vendor, sample products if not present
    cur.execute("SELECT COUNT(*) as c FROM users")
    if cur.fetchone()["c"] == 0:
        cur.execute(
            "INSERT INTO users (name,email,password,role) VALUES (?,?,?,?)",
            ("Admin", "admin@agri.local", generate_password_hash("adminpass"), "admin")
        )
        cur.execute(
            "INSERT INTO users (name,email,password,role) VALUES (?,?,?,?)",
            ("Vendor One", "vendor@agri.local", generate_password_hash("vendorpass"), "vendor")
        )
        cur.execute(
            "INSERT INTO users (name,email,password,role) VALUES (?,?,?,?)",
            ("Test User", "user@agri.local", generate_password_hash("userpass"), "user")
        )
        db.commit()

    cur.execute("SELECT COUNT(*) as c FROM products")
    if cur.fetchone()["c"] == 0:
        sample_products = [
            ("Basmati Rice (5kg)", "Premium basmati rice from local farms.", "Long-grain aromatic basmati rice.", 420.0, "rice.jpg", 2),
            ("Organic Fertilizer 1kg", "NPK-balanced organic fertilizer.", "Safe & sustainable fertilizer.", 180.0, "fertilizer.jpg", 2),
            ("Hand Hoe", "Durable hand hoe for fields.", "Ergonomic handle, long life.", 350.0, "hoe.jpg", 2)
        ]
        for p in sample_products:
            cur.execute("""
                INSERT INTO products (name, short_desc, long_desc, price, image, vendor_id, created_at)
                VALUES (?,?,?,?,?,?,?)
            """, (*p, datetime.utcnow().isoformat()))
        db.commit()

# Utilities
def query_products():
    cur = get_db().cursor()
    cur.execute("SELECT p.*, u.name as vendor_name FROM products p LEFT JOIN users u ON p.vendor_id = u.id ORDER BY p.id DESC")
    return cur.fetchall()

def get_product(pid):
    cur = get_db().cursor()
    cur.execute("SELECT p.*, u.name as vendor_name FROM products p LEFT JOIN users u ON p.vendor_id = u.id WHERE p.id=?", (pid,))
    return cur.fetchone()

# Blueprints omitted for brevity — simple routes below

@app.route("/")
def index():
    products = query_products()
    return render_template("index.html", products=products, current_year=datetime.utcnow().year)

@app.route("/product/<int:id>")
def product_view(id):
    product = get_product(id)
    if not product:
        flash("Product not found", "warning")
        return redirect(url_for("index"))
    return render_template("product_detail.html", product=product)

@app.route("/products")
def products():
    return render_template("products.html", title="Products", products=products_list)


# Simple cart in session
@app.route("/cart/add/<int:id>", methods=["POST"])
def cart_add(id):
    qty = int(request.form.get("quantity", 1))
    product = get_product(id)
    if not product:
        flash("Product not found", "warning")
        return redirect(url_for("index"))
    cart = session.get("cart", {})
    if str(id) in cart:
        cart[str(id)]["qty"] += qty
    else:
        cart[str(id)] = {"id": product["id"], "name": product["name"], "price": product["price"], "qty": qty, "image": product["image"]}
    session["cart"] = cart
    session["cart_count"] = sum(item["qty"] for item in cart.values())
    flash("Added to cart", "success")
    return redirect(request.referrer or url_for("index"))

@app.route("/cart")
def cart_view():
    cart = session.get("cart", {})
    items = list(cart.values())
    total = sum(i["price"] * i["qty"] for i in items)
    return render_template("cart.html", cart_items=items, total=total)

@app.route("/cart/remove/<int:id>", methods=["POST"])
def cart_remove(id):
    cart = session.get("cart", {})
    if str(id) in cart:
        del cart[str(id)]
        session["cart"] = cart
        session["cart_count"] = sum(item["qty"] for item in cart.values()) if cart else 0
        flash("Removed item", "info")
    return redirect(url_for("cart_view"))

# Auth (very simple)
@app.route("/auth/login", methods=["GET", "POST"])
def auth_login():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")
        cur = get_db().cursor()
        cur.execute("SELECT * FROM users WHERE email=?", (email,))
        user = cur.fetchone()
        if user and check_password_hash(user["password"], password):
            session["user"] = {"id": user["id"], "name": user["name"], "role": user["role"], "email": user["email"]}
            flash(f"Welcome back, {user['name']}!", "success")
            # Redirect based on role
            if user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))
            if user["role"] == "vendor":
                return redirect(url_for("vendor_dashboard"))
            return redirect(url_for("index"))
        flash("Invalid credentials", "danger")
    return render_template("auth/login.html")

@app.route("/contact")
def contact():
    message = "Hello"
    return render_template("contact.html", title="Contact", message=message)

@app.route("/auth/logout")
def logout():
    session.clear()
    return redirect("/")


# Admin simple dashboard
@app.route("/admin")
def admin_dashboard():
    user = session.get("user")
    if not user or user.get("role") != "admin":
        flash("Admin access only", "warning")
        return redirect(url_for("auth_login"))
    cur = get_db().cursor()
    cur.execute("SELECT COUNT(*) as users FROM users")
    users = cur.fetchone()["users"]
    cur.execute("SELECT COUNT(*) as products FROM products")
    products = cur.fetchone()["products"]
    cur.execute("SELECT id, user_id, total, created_at FROM orders ORDER BY id DESC LIMIT 8")
    recent_orders = cur.fetchall()
    stats = {"users": users, "products": products, "vendors": 1}
    return render_template("admin/dashboard.html", stats=stats, recent_orders=recent_orders)

# Vendor simple dashboard
@app.route("/vendor")
def vendor_dashboard():
    user = session.get("user")
    if not user or user.get("role") != "vendor":
        flash("Vendor access only", "warning")
        return redirect(url_for("auth_login"))
    cur = get_db().cursor()
    cur.execute("SELECT * FROM products WHERE vendor_id=?", (user["id"],))
    my_products = cur.fetchall()
    stats = {"orders": 0, "products": len(my_products)}
    return render_template("vendor/dashboard.html", my_products=my_products, stats=stats)

@app.route("/videos")
def videos():
    return render_template("video.html", title="Videos", youtube_links=youtube_list)

# Serve uploaded images (if needed)
@app.route("/uploads/<path:filename>")
def uploads(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

if __name__ == "__main__":
    # ensure DB exists & seed
    with app.app_context():
        init_db()
    app.run(debug=True)
