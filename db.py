import sqlite3
import pandas as pd
import hashlib

DB_NAME = "inventory.db"

def get_connection():
    return sqlite3.connect(DB_NAME, check_same_thread=False)

def init_db():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,
                price REAL NOT NULL DEFAULT 0.0,
                min_stock INTEGER NOT NULL DEFAULT 5
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            )
        """)
        conn.commit()

def add_product(sku, name, category, quantity, price, min_stock):
    try:
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO products (sku, name, category, quantity, price, min_stock) VALUES (?, ?, ?, ?, ?, ?)",
                (sku, name, category, quantity, price, min_stock),
            )
            conn.commit()
        return True, "Product added successfully!"
    except sqlite3.IntegrityError:
        return False, f"SKU '{sku}' already exists."

def get_all_products():
    with get_connection() as conn:
        return pd.read_sql_query("SELECT * FROM products ORDER BY id DESC", conn)

def update_stock_and_price(product_id, quantity, price):
    with get_connection() as conn:
        conn.execute(
            "UPDATE products SET quantity = ?, price = ? WHERE id = ?",
            (quantity, price, product_id),
        )
        conn.commit()

def delete_product(product_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        conn.commit()

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def register_user(username, password):
    try:
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (username, hash_password(password)),
            )
            conn.commit()
        return True, "Account created successfully! Please switch to the Login tab."
    except sqlite3.IntegrityError:
        return False, f"Username '{username}' is already taken."

def verify_user(username, password):
    with get_connection() as conn:
        cur = conn.execute(
            "SELECT password_hash FROM users WHERE username = ?",
            (username,),
        )
        row = cur.fetchone()
    return row is not None and row[0] == hash_password(password)
def delete_category_from_products(category_name):
    with get_connection() as conn:
        conn.execute(
            "UPDATE products SET category = 'Uncategorized' WHERE category = ?",
            (category_name,),
        )
        conn.commit()
