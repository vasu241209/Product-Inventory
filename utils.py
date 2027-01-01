"""Validation, formatting, and CSV helper utilities for the inventory app."""

from __future__ import annotations

import io
import re
from typing import Any

import pandas as pd

DEFAULT_CURRENCY = "₹"

CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

IMPORT_REQUIRED_COLUMNS = ["sku", "name", "category", "quantity", "price"]
IMPORT_OPTIONAL_COLUMNS = ["min_stock", "cost_price", "supplier", "unit", "location", "description"]


def format_currency(amount: float | int, symbol: str = DEFAULT_CURRENCY) -> str:
    """Format a numeric value as currency."""
    try:
        value = float(amount)
    except (TypeError, ValueError):
        value = 0.0
    return f"{symbol}{value:,.2f}"


def compute_stock_status(quantity: int, min_stock: int) -> str:
    """Return a consistent human-readable stock status label."""
    if quantity <= 0:
        return "Out of Stock"
    if quantity <= min_stock:
        return "Low Stock"
    return "In Stock"


def validate_username(username: str) -> tuple[bool, str]:
    """Validate username format."""
    cleaned = username.strip()
    if len(cleaned) < 3:
        return False, "Username must be at least 3 characters long."
    if len(cleaned) > 40:
        return False, "Username must be at most 40 characters long."
    if not re.fullmatch(r"[A-Za-z0-9._-]+", cleaned):
        return False, "Username may only contain letters, numbers, dots, underscores, and hyphens."
    return True, cleaned


def validate_password(password: str) -> tuple[bool, str]:
    """Enforce baseline password strength."""
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[A-Za-z]", password):
        return False, "Password must contain at least one letter."
    if not re.search(r"\d", password):
        return False, "Password must contain at least one number."
    return True, ""


def password_strength(password: str) -> tuple[int, str, list[str]]:
    """Evaluate password strength on a 0-4 scale with actionable hints."""
    if not password:
        return 0, "Empty", ["Enter at least 8 characters."]
    score = 0
    tips: list[str] = []
    if len(password) >= 8:
        score += 1
    else:
        tips.append("At least 8 characters")
    if len(password) >= 12:
        score += 1
    if re.search(r"[A-Z]", password) and re.search(r"[a-z]", password):
        score += 1
    else:
        tips.append("Mix uppercase and lowercase letters")
    if re.search(r"\d", password) and re.search(r"[^A-Za-z0-9]", password):
        score += 1
    elif not re.search(r"\d", password):
        tips.append("Include a number")
    else:
        tips.append("Add a symbol (e.g. ! @ #) for maximum strength")

    labels = {0: "Very Weak", 1: "Weak", 2: "Fair", 3: "Strong", 4: "Very Strong"}
    return min(score, 4), labels[min(score, 4)], tips


def has_cryptography() -> bool:
    """Return True if the optional `cryptography` package is available for encrypted backups."""
    import importlib.util
    return importlib.util.find_spec("cryptography") is not None


def _derive_fernet_key(passphrase: str, salt: bytes) -> bytes:
    """Derive a Fernet key from a passphrase using PBKDF2-HMAC-SHA256 (600,000 iterations)."""
    import base64
    import hashlib
    derived = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, 600_000, dklen=32)
    return base64.urlsafe_b64encode(derived)


def encrypt_bytes_with_passphrase(data: bytes, passphrase: str) -> bytes:
    """Encrypt bytes with PBKDF2-HMAC-SHA256 + Fernet (AES-128-CBC + HMAC-SHA256).

    File format: b'SFENC1' + 16-byte salt + Fernet token.
    """
    import os
    from cryptography.fernet import Fernet

    if not passphrase or len(passphrase) < 8:
        raise ValueError("Encryption passphrase must be at least 8 characters long.")
    salt = os.urandom(16)
    key = _derive_fernet_key(passphrase, salt)
    token = Fernet(key).encrypt(data)
    return b"SFENC1" + salt + token


def decrypt_bytes_with_passphrase(payload: bytes, passphrase: str) -> bytes:
    """Decrypt a backup created by encrypt_bytes_with_passphrase()."""
    from cryptography.fernet import Fernet

    if not payload.startswith(b"SFENC1") or len(payload) < 22:
        raise ValueError("Invalid encrypted backup format.")
    salt = payload[6:22]
    token = payload[22:]
    key = _derive_fernet_key(passphrase, salt)
    return Fernet(key).decrypt(token)


def validate_product_fields(
    sku: str,
    name: str,
    category: str,
    quantity: int,
    price: float,
    min_stock: int,
    cost_price: float = 0.0,
) -> tuple[bool, str]:
    """Validate core product fields before database persistence."""
    if not sku or not sku.strip():
        return False, "SKU is required."
    if len(sku.strip()) > 64:
        return False, "SKU must be 64 characters or fewer."
    if not name or not name.strip():
        return False, "Product name is required."
    if len(name.strip()) > 150:
        return False, "Product name must be 150 characters or fewer."
    if not category or not category.strip():
        return False, "Category is required."
    if quantity < 0:
        return False, "Quantity cannot be negative."
    if price < 0:
        return False, "Unit price cannot be negative."
    if cost_price < 0:
        return False, "Cost price cannot be negative."
    if min_stock < 0:
        return False, "Minimum stock level cannot be negative."
    return True, ""


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula injection in string CSV cells."""
    if isinstance(value, str) and value.startswith(CSV_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def df_to_safe_csv(df: pd.DataFrame) -> bytes:
    """Convert a DataFrame to UTF-8 CSV bytes with formula-injection protection."""
    safe_df = df.copy()
    for col in safe_df.columns:
        if safe_df[col].dtype == object:
            safe_df[col] = safe_df[col].map(sanitize_csv_cell)
    return safe_df.to_csv(index=False).encode("utf-8")


def build_import_template_csv() -> bytes:
    """Return a sample CSV template for bulk product imports."""
    sample = pd.DataFrame(
        [
            {
                "sku": "PRD-101",
                "name": "Wireless Mouse",
                "category": "Electronics",
                "quantity": 25,
                "price": 799.0,
                "cost_price": 450.0,
                "min_stock": 5,
                "supplier": "TechCorp Supplies",
                "unit": "pcs",
                "location": "Aisle A1",
                "description": "Ergonomic optical mouse",
            },
            {
                "sku": "PRD-102",
                "name": "A4 Copier Paper (500 sheets)",
                "category": "Stationery",
                "quantity": 40,
                "price": 320.0,
                "cost_price": 240.0,
                "min_stock": 10,
                "supplier": "PaperMart",
                "unit": "ream",
                "location": "Aisle B3",
                "description": "75 GSM multipurpose paper",
            },
        ]
    )
    return sample.to_csv(index=False).encode("utf-8")


def _parse_int(raw: Any, field: str, default: int = 0) -> tuple[int | None, str | None]:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)) or str(raw).strip() == "":
        return default, None
    try:
        num = float(str(raw).strip())
        if not num.is_integer():
            return None, f"{field} must be a whole number (got '{raw}')."
        value = int(num)
        if value < 0:
            return None, f"{field} cannot be negative (got '{raw}')."
        return value, None
    except ValueError:
        return None, f"Invalid {field} '{raw}'."


def _parse_float(raw: Any, field: str, default: float = 0.0) -> tuple[float | None, str | None]:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)) or str(raw).strip() == "":
        return default, None
    try:
        value = float(str(raw).strip().replace(",", ""))
        if value < 0:
            return None, f"{field} cannot be negative (got '{raw}')."
        return value, None
    except ValueError:
        return None, f"Invalid {field} '{raw}'."


def parse_import_csv(raw_bytes: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse and validate a bulk product import CSV.

    Returns (valid_rows, errors).
    """
    errors: list[str] = []
    try:
        df = pd.read_csv(io.BytesIO(raw_bytes), dtype=str, keep_default_na=False)
    except Exception as exc:
        return [], [f"Could not read CSV file: {exc}"]

    if df.empty:
        return [], ["The uploaded CSV file has no data rows."]

    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [col for col in IMPORT_REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        return [], [f"Missing required column(s): {', '.join(missing)}"]

    valid_rows: list[dict[str, Any]] = []
    seen_skus: set[str] = set()

    for idx, row in df.iterrows():
        row_num = int(idx) + 2  # 1-indexed header + row
        sku = str(row.get("sku", "")).strip()
        name = str(row.get("name", "")).strip()
        category = str(row.get("category", "")).strip() or "Uncategorized"

        row_errs: list[str] = []
        if not sku:
            row_errs.append("SKU is required.")
        elif sku.lower() in seen_skus:
            row_errs.append(f"Duplicate SKU '{sku}' inside CSV.")
        if not name:
            row_errs.append("Product name is required.")

        qty, err = _parse_int(row.get("quantity", ""), "quantity", default=0)
        if err:
            row_errs.append(err)
        price, err = _parse_float(row.get("price", ""), "price", default=0.0)
        if err:
            row_errs.append(err)
        cost_price, err = _parse_float(row.get("cost_price", ""), "cost_price", default=0.0)
        if err:
            row_errs.append(err)
        min_stock, err = _parse_int(row.get("min_stock", ""), "min_stock", default=5)
        if err:
            row_errs.append(err)

        if row_errs:
            errors.append(f"Row {row_num} ({sku or 'no SKU'}): {' '.join(row_errs)}")
            continue

        seen_skus.add(sku.lower())
        valid_rows.append(
            {
                "sku": sku,
                "name": name,
                "category": category,
                "quantity": int(qty or 0),
                "price": float(price or 0.0),
                "cost_price": float(cost_price or 0.0),
                "min_stock": int(min_stock if min_stock is not None else 5),
                "supplier": str(row.get("supplier", "")).strip(),
                "unit": str(row.get("unit", "")).strip() or "pcs",
                "location": str(row.get("location", "")).strip(),
                "description": str(row.get("description", "")).strip(),
            }
        )

    return valid_rows, errors
