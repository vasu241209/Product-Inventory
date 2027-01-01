"""SQLite persistence layer with migrations, bcrypt auth, RBAC, and audit ledger."""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

import bcrypt
import pandas as pd

import utils

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "inventory.db"
SCHEMA_VERSION = 3
DEFAULT_CATEGORIES = ("Electronics", "Groceries", "Stationery", "Clothing", "Uncategorized")
VALID_ROLES = ("admin", "staff")
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 5
BCRYPT_ROUNDS = 12
SESSION_DEFAULT_MINUTES = 180  # 3 hours
SESSION_REMEMBER_DAYS = 7

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def get_db_path() -> Path:
    """Return the active SQLite database path (env-overridable for deployment/tests)."""
    override = os.environ.get("INVENTORY_DB_PATH")
    if override:
        return Path(override)
    return DEFAULT_DB_PATH


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_str() -> str:
    return _utc_now().strftime("%Y-%m-%d %H:%M:%S")


def _parse_utc(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        parsed = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
        return parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


@contextlib.contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    """Yield a managed SQLite connection that commits/rolls back and always closes."""
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
    return {row["name"] for row in rows}


def _add_column_if_missing(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    if column not in _table_columns(conn, table):
        conn.execute(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {definition}')


def init_db() -> None:
    """Create tables and run non-destructive migrations for existing databases."""
    now = _utc_now_str()
    with get_db() as conn:
        conn.execute("PRAGMA journal_mode = WAL")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Uncategorized',
                quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
                price REAL NOT NULL DEFAULT 0.0 CHECK (price >= 0),
                min_stock INTEGER NOT NULL DEFAULT 5 CHECK (min_stock >= 0),
                cost_price REAL NOT NULL DEFAULT 0.0,
                supplier TEXT NOT NULL DEFAULT '',
                unit TEXT NOT NULL DEFAULT 'pcs',
                location TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT '',
                updated_by TEXT NOT NULL DEFAULT ''
            )
            """
        )

        # Migrate pre-existing products table columns non-destructively
        product_migrations = {
            "cost_price": "REAL NOT NULL DEFAULT 0.0",
            "supplier": "TEXT NOT NULL DEFAULT ''",
            "unit": "TEXT NOT NULL DEFAULT 'pcs'",
            "location": "TEXT NOT NULL DEFAULT ''",
            "description": "TEXT NOT NULL DEFAULT ''",
            "created_at": "TEXT NOT NULL DEFAULT ''",
            "updated_at": "TEXT NOT NULL DEFAULT ''",
            "updated_by": "TEXT NOT NULL DEFAULT ''",
        }
        for col, definition in product_migrations.items():
            _add_column_if_missing(conn, "products", col, definition)
        conn.execute("UPDATE products SET created_at = ? WHERE created_at = ''", (now,))
        conn.execute("UPDATE products SET updated_at = ? WHERE updated_at = ''", (now,))

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL DEFAULT '',
                role TEXT NOT NULL DEFAULT 'staff',
                is_active INTEGER NOT NULL DEFAULT 1,
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until TEXT,
                created_at TEXT NOT NULL DEFAULT '',
                last_login_at TEXT
            )
            """
        )

        user_migrations = {
            "full_name": "TEXT NOT NULL DEFAULT ''",
            "role": "TEXT NOT NULL DEFAULT 'staff'",
            "is_active": "INTEGER NOT NULL DEFAULT 1",
            "failed_attempts": "INTEGER NOT NULL DEFAULT 0",
            "locked_until": "TEXT",
            "created_at": "TEXT NOT NULL DEFAULT ''",
            "last_login_at": "TEXT",
        }
        for col, definition in user_migrations.items():
            _add_column_if_missing(conn, "users", col, definition)
        conn.execute("UPDATE users SET created_at = ? WHERE created_at = ''", (now,))
        conn.execute("UPDATE users SET full_name = username WHERE full_name = ''")

        # Promote the earliest existing account to admin if none exists yet
        admin_count = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0]
        if admin_count == 0:
            first_user = conn.execute("SELECT id FROM users ORDER BY id ASC LIMIT 1").fetchone()
            if first_user:
                conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (first_user["id"],))

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL COLLATE NOCASE,
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT ''
            )
            """
        )
        _add_column_if_missing(conn, "categories", "description", "TEXT NOT NULL DEFAULT ''")

        # Seed defaults only on first creation so deleted defaults stay deleted
        cat_count = conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
        if cat_count == 0:
            for cat in DEFAULT_CATEGORIES:
                conn.execute(
                    "INSERT OR IGNORE INTO categories (name, created_at) VALUES (?, ?)",
                    (cat, now),
                )
        # Ensure Uncategorized always exists as the fallback bucket
        conn.execute(
            "INSERT OR IGNORE INTO categories (name, created_at) VALUES ('Uncategorized', ?)",
            (now,),
        )
        # Sync any existing product categories into categories table
        existing_cats = conn.execute(
            "SELECT DISTINCT TRIM(category) AS cat FROM products WHERE TRIM(category) != ''"
        ).fetchall()
        for row in existing_cats:
            conn.execute(
                "INSERT OR IGNORE INTO categories (name, created_at) VALUES (?, ?)",
                (row["cat"], now),
            )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS stock_movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER,
                sku TEXT NOT NULL,
                product_name TEXT NOT NULL,
                movement_type TEXT NOT NULL,
                quantity_change INTEGER NOT NULL,
                previous_qty INTEGER NOT NULL,
                new_qty INTEGER NOT NULL,
                unit_price REAL NOT NULL DEFAULT 0.0,
                reason TEXT NOT NULL DEFAULT '',
                performed_by TEXT NOT NULL DEFAULT 'system',
                created_at TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE SET NULL
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_hash TEXT UNIQUE NOT NULL,
                device_label TEXT NOT NULL DEFAULT 'Web Browser',
                created_at TEXT NOT NULL DEFAULT '',
                expires_at TEXT NOT NULL DEFAULT '',
                last_used_at TEXT NOT NULL DEFAULT '',
                is_revoked INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS security_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL DEFAULT '',
                event_type TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT ''
            )
            """
        )

        # Helpful indexes for dashboards & lookups
        conn.execute("CREATE INDEX IF NOT EXISTS idx_products_category ON products(category)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_products_sku_nocase ON products(sku COLLATE NOCASE)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_movements_product ON stock_movements(product_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_movements_created ON stock_movements(created_at DESC)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_nocase ON users(username COLLATE NOCASE)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON user_sessions(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_security_created ON security_events(created_at DESC)")
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def get_schema_version() -> int:
    """Return the active database's PRAGMA user_version integer."""
    with get_db() as conn:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _log_movement(
    conn: sqlite3.Connection,
    *,
    product_id: int | None,
    sku: str,
    product_name: str,
    movement_type: str,
    quantity_change: int,
    previous_qty: int,
    new_qty: int,
    unit_price: float,
    reason: str,
    performed_by: str,
) -> None:
    conn.execute(
        """
        INSERT INTO stock_movements (
            product_id, sku, product_name, movement_type,
            quantity_change, previous_qty, new_qty, unit_price,
            reason, performed_by, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            product_id,
            sku,
            product_name,
            movement_type,
            int(quantity_change),
            int(previous_qty),
            int(new_qty),
            float(unit_price),
            reason.strip(),
            performed_by or "system",
            _utc_now_str(),
        ),
    )


# ---------------------------------------------------------------------------
# Authentication & User Management
# ---------------------------------------------------------------------------

def _hash_token(token: str) -> str:
    """One-way SHA-256 hash for opaque high-entropy session tokens."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _log_security_event(
    conn: sqlite3.Connection,
    username: str,
    event_type: str,
    details: str = "",
) -> None:
    conn.execute(
        "INSERT INTO security_events (username, event_type, details, created_at) VALUES (?, ?, ?, ?)",
        (username or "system", event_type, details.strip(), _utc_now_str()),
    )


def log_security_event(username: str, event_type: str, details: str = "") -> None:
    """Public helper to record a security event (never pass raw passwords or tokens)."""
    with get_db() as conn:
        _log_security_event(conn, username, event_type, details)


def get_security_events(limit: int = 300) -> pd.DataFrame:
    """Return recent security/login audit events."""
    with get_db() as conn:
        return pd.read_sql_query(
            """
            SELECT id, created_at, username, event_type, details
            FROM security_events
            ORDER BY id DESC
            LIMIT ?
            """,
            conn,
            params=(int(limit),),
        )


def hash_password(password: str) -> str:
    """Hash a password with salted bcrypt (cost factor 12)."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode("utf-8")


def get_password_hash_info(user_id: int) -> str:
    """Return a human-readable summary of a user's stored password hash algorithm."""
    with get_db() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (int(user_id),)).fetchone()
    if row is None:
        return "Unknown"
    stored = row["password_hash"] or ""
    if stored.startswith(("$2a$", "$2b$", "$2y$")):
        parts = stored.split("$")
        cost = parts[2] if len(parts) > 2 else "?"
        return f"bcrypt (cost {cost}, salted)"
    if _SHA256_RE.fullmatch(stored.lower()):
        return "Legacy SHA-256 (upgrades to bcrypt on next sign-in)"
    return "Unknown format"


def create_session_token(
    user_id: int,
    *,
    remember: bool = False,
    device_label: str = "Web Browser",
) -> tuple[str, str]:
    """Create a CSPRNG session token; store only its SHA-256 hash in SQLite.

    Returns (raw_token, expires_at_utc_str).
    """
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    now = _utc_now()
    delta = timedelta(days=SESSION_REMEMBER_DAYS) if remember else timedelta(minutes=SESSION_DEFAULT_MINUTES)
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    exp_str = (now + delta).strftime("%Y-%m-%d %H:%M:%S")

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO user_sessions (user_id, token_hash, device_label, created_at, expires_at, last_used_at, is_revoked)
            VALUES (?, ?, ?, ?, ?, ?, 0)
            """,
            (int(user_id), token_hash, device_label[:60], now_str, exp_str, now_str),
        )
    return raw_token, exp_str


def validate_session_token(raw_token: str | None) -> tuple[bool, dict[str, Any] | None]:
    """Validate an opaque session token and refresh its last_used_at timestamp."""
    if not raw_token:
        return False, None
    token_hash = _hash_token(raw_token)
    now = _utc_now()
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT s.id AS session_id, s.expires_at, s.is_revoked,
                   u.id, u.username, u.full_name, u.role, u.is_active
            FROM user_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if row is None or row["is_revoked"] or not row["is_active"]:
            return False, None
        expires = _parse_utc(row["expires_at"])
        if expires is None or expires <= now:
            conn.execute("UPDATE user_sessions SET is_revoked = 1 WHERE id = ?", (row["session_id"],))
            return False, None
        conn.execute(
            "UPDATE user_sessions SET last_used_at = ? WHERE id = ?",
            (now.strftime("%Y-%m-%d %H:%M:%S"), row["session_id"]),
        )
        return True, {
            "id": int(row["id"]),
            "username": row["username"],
            "full_name": row["full_name"] or row["username"],
            "role": row["role"],
            "session_expires_at": row["expires_at"],
        }


def revoke_session_token(raw_token: str | None, username: str = "") -> None:
    """Revoke a single session token (e.g., on logout)."""
    if not raw_token:
        return
    token_hash = _hash_token(raw_token)
    with get_db() as conn:
        cur = conn.execute(
            "UPDATE user_sessions SET is_revoked = 1 WHERE token_hash = ? AND is_revoked = 0",
            (token_hash,),
        )
        if cur.rowcount and username:
            _log_security_event(conn, username, "LOGOUT", "Signed out and revoked session token")


def revoke_user_sessions(user_id: int, *, actor: str = "system", except_token: str | None = None) -> int:
    """Revoke all active sessions for a user (optionally keeping one current token)."""
    with get_db() as conn:
        if except_token:
            cur = conn.execute(
                "UPDATE user_sessions SET is_revoked = 1 WHERE user_id = ? AND is_revoked = 0 AND token_hash != ?",
                (int(user_id), _hash_token(except_token)),
            )
        else:
            cur = conn.execute(
                "UPDATE user_sessions SET is_revoked = 1 WHERE user_id = ? AND is_revoked = 0",
                (int(user_id),),
            )
        if cur.rowcount:
            user_row = conn.execute("SELECT username FROM users WHERE id = ?", (int(user_id),)).fetchone()
            uname = user_row["username"] if user_row else str(user_id)
            _log_security_event(conn, actor, "SESSION_REVOKED", f"Revoked {cur.rowcount} session(s) for '{uname}'")
        return int(cur.rowcount)


def get_user_sessions(user_id: int) -> pd.DataFrame:
    """Return active (non-revoked, unexpired) sessions for a user."""
    now_str = _utc_now_str()
    with get_db() as conn:
        return pd.read_sql_query(
            """
            SELECT id, device_label, created_at, last_used_at, expires_at
            FROM user_sessions
            WHERE user_id = ? AND is_revoked = 0 AND expires_at > ?
            ORDER BY last_used_at DESC
            """,
            conn,
            params=(int(user_id), now_str),
        )


def _verify_password_hash(password: str, stored_hash: str) -> tuple[bool, bool]:
    """Verify password against bcrypt (or legacy SHA-256).

    Returns (is_valid, needs_upgrade).
    """
    if not stored_hash:
        return False, False
    if stored_hash.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            valid = bcrypt.checkpw(password.encode("utf-8"), stored_hash.encode("utf-8"))
            return valid, False
        except ValueError:
            return False, False
    if _SHA256_RE.fullmatch(stored_hash.lower()):
        legacy = hashlib.sha256(password.encode("utf-8")).hexdigest()
        valid = hmac.compare_digest(stored_hash.lower(), legacy)
        return valid, valid
    return False, False


def register_user(
    username: str,
    password: str,
    full_name: str = "",
    role: str | None = None,
) -> tuple[bool, str]:
    """Register a new user account. First account on an empty DB becomes admin."""
    ok, cleaned_user_or_err = utils.validate_username(username)
    if not ok:
        return False, cleaned_user_or_err
    cleaned_user = cleaned_user_or_err

    ok, msg = utils.validate_password(password)
    if not ok:
        return False, msg

    pw_hash = hash_password(password)
    display_name = full_name.strip() or cleaned_user

    try:
        with get_db() as conn:
            if role is None:
                user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                assigned_role = "admin" if user_count == 0 else "staff"
            else:
                if role not in VALID_ROLES:
                    return False, f"Invalid role '{role}'."
                assigned_role = role

            conn.execute(
                """
                INSERT INTO users (username, password_hash, full_name, role, is_active, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (cleaned_user, pw_hash, display_name, assigned_role, _utc_now_str()),
            )
            _log_security_event(conn, cleaned_user, "REGISTER", f"Created account with role '{assigned_role}'")
        return True, f"Account '{cleaned_user}' created ({assigned_role}). You can now sign in."
    except sqlite3.IntegrityError:
        return False, f"Username '{cleaned_user}' is already taken."


def authenticate_user(username: str, password: str) -> tuple[bool, dict[str, Any] | None, str]:
    """Authenticate a user with lockout protection and transparent bcrypt upgrade.

    Returns (success, user_dict_or_none, message).
    """
    cleaned = username.strip()
    if not cleaned or not password:
        return False, None, "Username and password are required."

    now = _utc_now()
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT id, username, full_name, role, password_hash, is_active, failed_attempts, locked_until
            FROM users
            WHERE username = ? COLLATE NOCASE
            """,
            (cleaned,),
        ).fetchone()

        if row is None:
            return False, None, "Invalid username or password."

        if not row["is_active"]:
            _log_security_event(conn, row["username"], "LOGIN_FAILED", "Deactivated account attempt")
            return False, None, "This account is deactivated. Contact an administrator."

        locked_until = _parse_utc(row["locked_until"])
        if locked_until and locked_until > now:
            remaining = max(1, int((locked_until - now).total_seconds() // 60) + 1)
            _log_security_event(conn, row["username"], "LOGIN_BLOCKED", f"Account locked ({remaining} min left)")
            return False, None, f"Account temporarily locked due to failed attempts. Try again in {remaining} min."

        is_valid, needs_upgrade = _verify_password_hash(password, row["password_hash"])
        if not is_valid:
            attempts = int(row["failed_attempts"] or 0) + 1
            if attempts >= MAX_FAILED_ATTEMPTS:
                lock_ts = (now + timedelta(minutes=LOCKOUT_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")
                conn.execute(
                    "UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
                    (attempts, lock_ts, row["id"]),
                )
                _log_security_event(conn, row["username"], "ACCOUNT_LOCKED", f"Locked for {LOCKOUT_MINUTES} min after {attempts} failures")
                return False, None, f"Too many failed attempts. Account locked for {LOCKOUT_MINUTES} minutes."
            conn.execute(
                "UPDATE users SET failed_attempts = ? WHERE id = ?",
                (attempts, row["id"]),
            )
            _log_security_event(conn, row["username"], "LOGIN_FAILED", f"Invalid password (attempt {attempts}/{MAX_FAILED_ATTEMPTS})")
            return False, None, "Invalid username or password."

        # Successful login: reset lockout counters, update timestamp, upgrade legacy hash
        new_hash = hash_password(password) if needs_upgrade else row["password_hash"]
        conn.execute(
            """
            UPDATE users
            SET password_hash = ?, failed_attempts = 0, locked_until = NULL, last_login_at = ?
            WHERE id = ?
            """,
            (new_hash, _utc_now_str(), row["id"]),
        )
        upgrade_note = " (upgraded legacy hash to bcrypt)" if needs_upgrade else ""
        _log_security_event(conn, row["username"], "LOGIN_SUCCESS", f"Signed in{upgrade_note}")

        user_info = {
            "id": int(row["id"]),
            "username": row["username"],
            "full_name": row["full_name"] or row["username"],
            "role": row["role"],
        }
        return True, user_info, "Signed in successfully."


def verify_user(username: str, password: str) -> bool:
    """Boolean compatibility helper for authentication."""
    ok, _, _ = authenticate_user(username, password)
    return ok


def get_all_users() -> pd.DataFrame:
    """Return all users without password hashes."""
    with get_db() as conn:
        return pd.read_sql_query(
            """
            SELECT id, username, full_name, role, is_active, created_at, last_login_at
            FROM users
            ORDER BY id ASC
            """,
            conn,
        )


def change_password(user_id: int, current_password: str, new_password: str) -> tuple[bool, str]:
    """Allow a user to change their own password, blocking reuse and revoking old sessions."""
    ok, msg = utils.validate_password(new_password)
    if not ok:
        return False, msg

    with get_db() as conn:
        row = conn.execute("SELECT username, password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            return False, "User not found."
        valid, _ = _verify_password_hash(current_password, row["password_hash"])
        if not valid:
            _log_security_event(conn, row["username"], "PASSWORD_CHANGE_FAILED", "Incorrect current password")
            return False, "Current password is incorrect."
        same_as_old, _ = _verify_password_hash(new_password, row["password_hash"])
        if same_as_old:
            return False, "New password must be different from your current password."
        conn.execute(
            "UPDATE users SET password_hash = ?, failed_attempts = 0, locked_until = NULL WHERE id = ?",
            (hash_password(new_password), user_id),
        )
        conn.execute("UPDATE user_sessions SET is_revoked = 1 WHERE user_id = ? AND is_revoked = 0", (user_id,))
        _log_security_event(conn, row["username"], "PASSWORD_CHANGED", "Password updated; previous sessions revoked")
    return True, "Password updated successfully. Previous sessions have been revoked."


def admin_reset_password(user_id: int, new_password: str, actor: str = "admin") -> tuple[bool, str]:
    """Admin password reset for any user; revokes all their active sessions."""
    ok, msg = utils.validate_password(new_password)
    if not ok:
        return False, msg
    with get_db() as conn:
        row = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            return False, "User not found."
        conn.execute(
            "UPDATE users SET password_hash = ?, failed_attempts = 0, locked_until = NULL WHERE id = ?",
            (hash_password(new_password), user_id),
        )
        conn.execute("UPDATE user_sessions SET is_revoked = 1 WHERE user_id = ? AND is_revoked = 0", (user_id,))
        _log_security_event(conn, actor, "PASSWORD_RESET", f"Reset password and revoked sessions for '{row['username']}'")
    return True, "Password reset successfully. User's active sessions have been revoked."


def update_user_role_or_status(
    user_id: int,
    *,
    role: str | None = None,
    is_active: bool | None = None,
    actor_id: int | None = None,
) -> tuple[bool, str]:
    """Update a user's role or active status while protecting the last active admin."""
    if role is not None and role not in VALID_ROLES:
        return False, f"Invalid role '{role}'."

    with get_db() as conn:
        target = conn.execute("SELECT id, username, role, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            return False, "User not found."

        new_role = role if role is not None else target["role"]
        new_active = int(is_active) if is_active is not None else int(target["is_active"])

        if actor_id is not None and int(actor_id) == int(user_id):
            if new_active == 0:
                return False, "You cannot deactivate your own account."
            if new_role != target["role"]:
                return False, "You cannot change your own role."

        # Prevent removing the last active admin
        if target["role"] == "admin" and target["is_active"] == 1 and (new_role != "admin" or new_active == 0):
            other_admins = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1 AND id != ?",
                (user_id,),
            ).fetchone()[0]
            if other_admins == 0:
                return False, "At least one active admin account must remain."

        conn.execute(
            "UPDATE users SET role = ?, is_active = ? WHERE id = ?",
            (new_role, new_active, user_id),
        )
    return True, f"Updated account '{target['username']}'."


def update_user_profile(user_id: int, full_name: str, username: str | None = None) -> tuple[bool, str]:
    """Update a user's display name and optionally their username."""
    clean_name = full_name.strip()
    if not clean_name:
        return False, "Full name cannot be empty."
    if len(clean_name) > 80:
        return False, "Full name must be 80 characters or fewer."

    with get_db() as conn:
        target = conn.execute("SELECT id, username FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if target is None:
            return False, "User not found."

        new_username = target["username"]
        if username is not None and username.strip().lower() != target["username"].lower():
            ok, validated = utils.validate_username(username)
            if not ok:
                return False, validated
            conflict = conn.execute(
                "SELECT id FROM users WHERE username = ? COLLATE NOCASE AND id != ?",
                (validated, int(user_id)),
            ).fetchone()
            if conflict:
                return False, f"Username '{validated}' is already taken."
            new_username = validated

        conn.execute(
            "UPDATE users SET full_name = ?, username = ? WHERE id = ?",
            (clean_name, new_username, int(user_id)),
        )
    return True, f"Profile updated for '{new_username}'."


def delete_user(user_id: int, actor_id: int | None = None) -> tuple[bool, str]:
    """Delete a user account while preventing self-deletion or removing the last active admin."""
    with get_db() as conn:
        target = conn.execute("SELECT id, username, role, is_active FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if target is None:
            return False, "User not found."
        if actor_id is not None and int(actor_id) == int(user_id):
            return False, "You cannot delete your own account."
        if target["role"] == "admin" and target["is_active"] == 1:
            other_admins = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1 AND id != ?",
                (int(user_id),),
            ).fetchone()[0]
            if other_admins == 0:
                return False, "At least one active admin account must remain."
        conn.execute("DELETE FROM users WHERE id = ?", (int(user_id),))
    return True, f"Deleted user '{target['username']}'."


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------

def get_categories_df() -> pd.DataFrame:
    """Return all categories along with their descriptions and product counts."""
    with get_db() as conn:
        return pd.read_sql_query(
            """
            SELECT c.id, c.name, c.description, c.created_at,
                   COUNT(p.id) AS product_count,
                   COALESCE(SUM(p.quantity), 0) AS total_units
            FROM categories c
            LEFT JOIN products p ON LOWER(TRIM(p.category)) = LOWER(TRIM(c.name))
            GROUP BY c.id, c.name, c.description, c.created_at
            ORDER BY c.name COLLATE NOCASE ASC
            """,
            conn,
        )


def get_category_names() -> list[str]:
    """Return sorted category names from the database."""
    df = get_categories_df()
    if df.empty:
        return ["Uncategorized"]
    return df["name"].tolist()


def add_category(name: str, description: str = "") -> tuple[bool, str, str | None]:
    """Add a category (case-insensitive deduplication). Returns (ok, msg, canonical_name)."""
    cleaned = name.strip()
    if not cleaned:
        return False, "Category name is required.", None
    if len(cleaned) > 60:
        return False, "Category name must be 60 characters or fewer.", None

    with get_db() as conn:
        existing = conn.execute(
            "SELECT name FROM categories WHERE name = ? COLLATE NOCASE",
            (cleaned,),
        ).fetchone()
        if existing:
            return False, f"Category '{existing['name']}' already exists.", existing["name"]

        conn.execute(
            "INSERT INTO categories (name, description, created_at) VALUES (?, ?, ?)",
            (cleaned, description.strip(), _utc_now_str()),
        )
    return True, f"Category '{cleaned}' added.", cleaned


def update_category(
    category_id: int,
    name: str,
    description: str = "",
    performed_by: str = "system",
) -> tuple[bool, str]:
    """Update a category's name and/or description and sync products atomically."""
    cleaned_new = name.strip()
    if not cleaned_new:
        return False, "Category name is required."
    if len(cleaned_new) > 60:
        return False, "Category name must be 60 characters or fewer."

    with get_db() as conn:
        row = conn.execute("SELECT id, name FROM categories WHERE id = ?", (int(category_id),)).fetchone()
        if row is None:
            return False, "Category not found."
        if row["name"].lower() == "uncategorized" and cleaned_new.lower() != "uncategorized":
            return False, "'Uncategorized' is a system fallback category and cannot be renamed."

        conflict = conn.execute(
            "SELECT id, name FROM categories WHERE name = ? COLLATE NOCASE AND id != ?",
            (cleaned_new, int(category_id)),
        ).fetchone()
        if conflict:
            return False, f"Category '{conflict['name']}' already exists."

        conn.execute(
            "UPDATE categories SET name = ?, description = ? WHERE id = ?",
            (cleaned_new, description.strip(), int(category_id)),
        )
        updated_products = 0
        if row["name"] != cleaned_new:
            cur = conn.execute(
                "UPDATE products SET category = ?, updated_at = ?, updated_by = ? WHERE category = ? COLLATE NOCASE",
                (cleaned_new, _utc_now_str(), performed_by, row["name"]),
            )
            updated_products = cur.rowcount
    suffix = f" ({updated_products} product(s) updated)" if updated_products else ""
    return True, f"Updated category '{cleaned_new}'{suffix}."


def rename_category(old_name: str, new_name: str, performed_by: str = "system") -> tuple[bool, str]:
    """Rename a category and update all associated products atomically."""
    cleaned_old = old_name.strip()
    cleaned_new = new_name.strip()
    if cleaned_old.lower() == "uncategorized":
        return False, "'Uncategorized' is a system fallback category and cannot be renamed."
    if not cleaned_new:
        return False, "New category name is required."
    if len(cleaned_new) > 60:
        return False, "Category name must be 60 characters or fewer."

    with get_db() as conn:
        row = conn.execute("SELECT id, name FROM categories WHERE name = ? COLLATE NOCASE", (cleaned_old,)).fetchone()
        if row is None:
            return False, f"Category '{cleaned_old}' not found."

        conflict = conn.execute(
            "SELECT id, name FROM categories WHERE name = ? COLLATE NOCASE AND id != ?",
            (cleaned_new, row["id"]),
        ).fetchone()
        if conflict:
            return False, f"Category '{conflict['name']}' already exists."

        conn.execute("UPDATE categories SET name = ? WHERE id = ?", (cleaned_new, row["id"]))
        cur = conn.execute(
            "UPDATE products SET category = ?, updated_at = ?, updated_by = ? WHERE category = ? COLLATE NOCASE",
            (cleaned_new, _utc_now_str(), performed_by, row["name"]),
        )
    return True, f"Renamed '{row['name']}' to '{cleaned_new}' ({cur.rowcount} product(s) updated)."


def delete_category(category_name: str, performed_by: str = "system") -> tuple[bool, str]:
    """Delete a category and reassign affected products to 'Uncategorized'."""
    cleaned = category_name.strip()
    if cleaned.lower() == "uncategorized":
        return False, "'Uncategorized' cannot be deleted."

    with get_db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO categories (name, created_at) VALUES ('Uncategorized', ?)",
            (_utc_now_str(),),
        )
        cur_cat = conn.execute("DELETE FROM categories WHERE name = ? COLLATE NOCASE", (cleaned,))
        cur_prod = conn.execute(
            "UPDATE products SET category = 'Uncategorized', updated_at = ?, updated_by = ? WHERE category = ? COLLATE NOCASE",
            (_utc_now_str(), performed_by, cleaned),
        )
        if cur_cat.rowcount == 0 and cur_prod.rowcount == 0:
            return False, f"Category '{cleaned}' not found."
    return True, f"Deleted category '{cleaned}'. {cur_prod.rowcount} product(s) moved to 'Uncategorized'."


# ---------------------------------------------------------------------------
# Products & Stock Movements
# ---------------------------------------------------------------------------

def get_all_products() -> pd.DataFrame:
    """Return all products ordered newest first."""
    with get_db() as conn:
        return pd.read_sql_query("SELECT * FROM products ORDER BY id DESC", conn)


def get_product_by_id(product_id: int) -> dict[str, Any] | None:
    """Fetch a single product as a dict."""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (int(product_id),)).fetchone()
    return dict(row) if row else None


def add_product(
    sku: str,
    name: str,
    category: str,
    quantity: int,
    price: float,
    min_stock: int,
    *,
    cost_price: float = 0.0,
    supplier: str = "",
    unit: str = "pcs",
    location: str = "",
    description: str = "",
    performed_by: str = "system",
    movement_type: str = "INITIAL",
) -> tuple[bool, str]:
    """Create a product, ensure its category exists, and record an initial ledger entry."""
    ok, err = utils.validate_product_fields(sku, name, category, quantity, price, min_stock, cost_price)
    if not ok:
        return False, err

    clean_sku = sku.strip()
    clean_name = name.strip()
    clean_cat = category.strip()
    clean_unit = unit.strip() or "pcs"
    now = _utc_now_str()

    try:
        with get_db() as conn:
            existing_sku = conn.execute(
                "SELECT id FROM products WHERE sku = ? COLLATE NOCASE", (clean_sku,)
            ).fetchone()
            if existing_sku:
                return False, f"SKU '{clean_sku}' already exists."

            cat_row = conn.execute(
                "SELECT name FROM categories WHERE name = ? COLLATE NOCASE", (clean_cat,)
            ).fetchone()
            if cat_row:
                canonical_cat = cat_row["name"]
            else:
                conn.execute("INSERT INTO categories (name, created_at) VALUES (?, ?)", (clean_cat, now))
                canonical_cat = clean_cat

            cur = conn.execute(
                """
                INSERT INTO products (
                    sku, name, category, quantity, price, min_stock,
                    cost_price, supplier, unit, location, description,
                    created_at, updated_at, updated_by
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_sku,
                    clean_name,
                    canonical_cat,
                    int(quantity),
                    float(price),
                    int(min_stock),
                    float(cost_price),
                    supplier.strip(),
                    clean_unit,
                    location.strip(),
                    description.strip(),
                    now,
                    now,
                    performed_by or "system",
                ),
            )
            product_id = cur.lastrowid
            _log_movement(
                conn,
                product_id=product_id,
                sku=clean_sku,
                product_name=clean_name,
                movement_type=movement_type,
                quantity_change=int(quantity),
                previous_qty=0,
                new_qty=int(quantity),
                unit_price=float(price),
                reason="Initial product entry" if movement_type == "INITIAL" else "Bulk CSV import",
                performed_by=performed_by,
            )
        return True, f"Product '{clean_name}' ({clean_sku}) added successfully."
    except sqlite3.IntegrityError:
        return False, f"SKU '{clean_sku}' already exists."


def update_product(
    product_id: int,
    *,
    sku: str,
    name: str,
    category: str,
    price: float,
    min_stock: int,
    cost_price: float = 0.0,
    supplier: str = "",
    unit: str = "pcs",
    location: str = "",
    description: str = "",
    performed_by: str = "system",
) -> tuple[bool, str]:
    """Update all metadata/pricing fields for a product."""
    ok, err = utils.validate_product_fields(sku, name, category, 0, price, min_stock, cost_price)
    if not ok:
        return False, err

    clean_sku = sku.strip()
    clean_name = name.strip()
    clean_cat = category.strip()
    now = _utc_now_str()

    try:
        with get_db() as conn:
            current = conn.execute("SELECT * FROM products WHERE id = ?", (int(product_id),)).fetchone()
            if current is None:
                return False, "Product not found."

            dup = conn.execute(
                "SELECT id FROM products WHERE sku = ? COLLATE NOCASE AND id != ?",
                (clean_sku, int(product_id)),
            ).fetchone()
            if dup:
                return False, f"Another product already uses SKU '{clean_sku}'."

            cat_row = conn.execute(
                "SELECT name FROM categories WHERE name = ? COLLATE NOCASE", (clean_cat,)
            ).fetchone()
            if cat_row:
                canonical_cat = cat_row["name"]
            else:
                conn.execute("INSERT INTO categories (name, created_at) VALUES (?, ?)", (clean_cat, now))
                canonical_cat = clean_cat

            conn.execute(
                """
                UPDATE products
                SET sku = ?, name = ?, category = ?, price = ?, min_stock = ?,
                    cost_price = ?, supplier = ?, unit = ?, location = ?, description = ?,
                    updated_at = ?, updated_by = ?
                WHERE id = ?
                """,
                (
                    clean_sku,
                    clean_name,
                    canonical_cat,
                    float(price),
                    int(min_stock),
                    float(cost_price),
                    supplier.strip(),
                    unit.strip() or "pcs",
                    location.strip(),
                    description.strip(),
                    now,
                    performed_by or "system",
                    int(product_id),
                ),
            )
            _log_movement(
                conn,
                product_id=int(product_id),
                sku=clean_sku,
                product_name=clean_name,
                movement_type="EDIT",
                quantity_change=0,
                previous_qty=int(current["quantity"]),
                new_qty=int(current["quantity"]),
                unit_price=float(price),
                reason="Product details updated",
                performed_by=performed_by,
            )
        return True, f"Updated '{clean_name}' ({clean_sku})."
    except sqlite3.IntegrityError:
        return False, f"SKU '{clean_sku}' is already in use."


def adjust_stock(
    product_id: int,
    movement_type: str,
    amount: int,
    reason: str = "",
    performed_by: str = "system",
) -> tuple[bool, str]:
    """Atomically adjust stock quantity and append a stock_movements ledger entry.

    movement_type:
      - 'STOCK_IN': adds `amount` (>= 1)
      - 'STOCK_OUT': subtracts `amount` (>= 1), rejects negative resulting stock
      - 'ADJUSTMENT': sets stock directly to `amount` (>= 0)
    """
    mtype = movement_type.upper()
    if mtype not in ("STOCK_IN", "STOCK_OUT", "ADJUSTMENT"):
        return False, f"Invalid movement type '{movement_type}'."

    if mtype in ("STOCK_IN", "STOCK_OUT") and int(amount) <= 0:
        return False, "Quantity must be greater than zero."
    if mtype == "ADJUSTMENT" and int(amount) < 0:
        return False, "New stock quantity cannot be negative."

    with get_db() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (int(product_id),)).fetchone()
        if row is None:
            return False, "Product not found."

        prev_qty = int(row["quantity"])
        if mtype == "STOCK_IN":
            new_qty = prev_qty + int(amount)
        elif mtype == "STOCK_OUT":
            new_qty = prev_qty - int(amount)
            if new_qty < 0:
                return False, f"Insufficient stock. Available: {prev_qty} {row['unit']}."
        else:
            new_qty = int(amount)

        delta = new_qty - prev_qty
        conn.execute(
            "UPDATE products SET quantity = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (new_qty, _utc_now_str(), performed_by or "system", int(product_id)),
        )
        _log_movement(
            conn,
            product_id=int(product_id),
            sku=row["sku"],
            product_name=row["name"],
            movement_type=mtype,
            quantity_change=delta,
            previous_qty=prev_qty,
            new_qty=new_qty,
            unit_price=float(row["price"]),
            reason=reason or mtype.replace("_", " ").title(),
            performed_by=performed_by,
        )
    return True, f"{row['name']} ({row['sku']}): {prev_qty} → {new_qty} {row['unit']}."


def delete_product(product_id: int, reason: str = "", performed_by: str = "system") -> tuple[bool, str]:
    """Delete a product while preserving its audit trail in stock_movements."""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (int(product_id),)).fetchone()
        if row is None:
            return False, "Product not found."

        _log_movement(
            conn,
            product_id=int(product_id),
            sku=row["sku"],
            product_name=row["name"],
            movement_type="DELETE",
            quantity_change=-int(row["quantity"]),
            previous_qty=int(row["quantity"]),
            new_qty=0,
            unit_price=float(row["price"]),
            reason=reason or "Product removed",
            performed_by=performed_by,
        )
        conn.execute("DELETE FROM products WHERE id = ?", (int(product_id),))
    return True, f"Deleted '{row['name']}' ({row['sku']})."


def get_stock_movements(limit: int = 500, product_id: int | None = None) -> pd.DataFrame:
    """Fetch recent stock movement audit entries."""
    with get_db() as conn:
        if product_id is not None:
            return pd.read_sql_query(
                """
                SELECT id, created_at, sku, product_name, movement_type,
                       quantity_change, previous_qty, new_qty, unit_price, reason, performed_by
                FROM stock_movements
                WHERE product_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                conn,
                params=(int(product_id), int(limit)),
            )
        return pd.read_sql_query(
            """
            SELECT id, created_at, sku, product_name, movement_type,
                   quantity_change, previous_qty, new_qty, unit_price, reason, performed_by
            FROM stock_movements
            ORDER BY id DESC
            LIMIT ?
            """,
            conn,
            params=(int(limit),),
        )


def update_movement_reason(movement_id: int, reason: str) -> tuple[bool, str]:
    """Update the reference/reason note on a stock movement entry."""
    cleaned = reason.strip()
    if not cleaned:
        return False, "Reason / reference cannot be empty."
    with get_db() as conn:
        cur = conn.execute(
            "UPDATE stock_movements SET reason = ? WHERE id = ?",
            (cleaned, int(movement_id)),
        )
        if cur.rowcount == 0:
            return False, "Movement entry not found."
    return True, "Movement note updated."


def delete_movement(
    movement_id: int,
    *,
    reverse_stock: bool = False,
    performed_by: str = "system",
) -> tuple[bool, str]:
    """Delete a stock movement record, optionally reversing its quantity delta on the product."""
    with get_db() as conn:
        mv = conn.execute("SELECT * FROM stock_movements WHERE id = ?", (int(movement_id),)).fetchone()
        if mv is None:
            return False, "Movement entry not found."

        reversed_msg = ""
        if reverse_stock and mv["product_id"] is not None and int(mv["quantity_change"]) != 0:
            prod = conn.execute("SELECT id, quantity, unit FROM products WHERE id = ?", (mv["product_id"],)).fetchone()
            if prod is not None:
                reverted_qty = int(prod["quantity"]) - int(mv["quantity_change"])
                if reverted_qty < 0:
                    return False, f"Cannot reverse movement: resulting stock would be negative ({reverted_qty} {prod['unit']})."
                conn.execute(
                    "UPDATE products SET quantity = ?, updated_at = ?, updated_by = ? WHERE id = ?",
                    (reverted_qty, _utc_now_str(), performed_by or "system", prod["id"]),
                )
                reversed_msg = f" Product stock adjusted to {reverted_qty} {prod['unit']}."

        conn.execute("DELETE FROM stock_movements WHERE id = ?", (int(movement_id),))
    return True, f"Deleted movement #{movement_id}.{reversed_msg}"


def bulk_import_products(
    rows: list[dict[str, Any]],
    *,
    on_duplicate: str = "skip",
    performed_by: str = "system",
) -> dict[str, Any]:
    """Import validated CSV rows atomically.

    on_duplicate: 'skip' or 'update'.
    """
    added = 0
    updated = 0
    skipped = 0
    errors: list[str] = []
    now = _utc_now_str()

    with get_db() as conn:
        for item in rows:
            try:
                existing = conn.execute(
                    "SELECT * FROM products WHERE sku = ? COLLATE NOCASE",
                    (item["sku"],),
                ).fetchone()

                cat_row = conn.execute(
                    "SELECT name FROM categories WHERE name = ? COLLATE NOCASE",
                    (item["category"],),
                ).fetchone()
                if cat_row:
                    canonical_cat = cat_row["name"]
                else:
                    conn.execute(
                        "INSERT INTO categories (name, created_at) VALUES (?, ?)",
                        (item["category"], now),
                    )
                    canonical_cat = item["category"]

                if existing:
                    if on_duplicate == "skip":
                        skipped += 1
                        continue
                    prev_qty = int(existing["quantity"])
                    new_qty = int(item["quantity"])
                    conn.execute(
                        """
                        UPDATE products
                        SET name = ?, category = ?, quantity = ?, price = ?, min_stock = ?,
                            cost_price = ?, supplier = ?, unit = ?, location = ?, description = ?,
                            updated_at = ?, updated_by = ?
                        WHERE id = ?
                        """,
                        (
                            item["name"],
                            canonical_cat,
                            new_qty,
                            item["price"],
                            item["min_stock"],
                            item["cost_price"],
                            item["supplier"],
                            item["unit"],
                            item["location"],
                            item["description"],
                            now,
                            performed_by or "system",
                            existing["id"],
                        ),
                    )
                    _log_movement(
                        conn,
                        product_id=existing["id"],
                        sku=existing["sku"],
                        product_name=item["name"],
                        movement_type="IMPORT",
                        quantity_change=new_qty - prev_qty,
                        previous_qty=prev_qty,
                        new_qty=new_qty,
                        unit_price=item["price"],
                        reason="Bulk CSV update",
                        performed_by=performed_by,
                    )
                    updated += 1
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO products (
                            sku, name, category, quantity, price, min_stock,
                            cost_price, supplier, unit, location, description,
                            created_at, updated_at, updated_by
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            item["sku"],
                            item["name"],
                            canonical_cat,
                            item["quantity"],
                            item["price"],
                            item["min_stock"],
                            item["cost_price"],
                            item["supplier"],
                            item["unit"],
                            item["location"],
                            item["description"],
                            now,
                            now,
                            performed_by or "system",
                        ),
                    )
                    _log_movement(
                        conn,
                        product_id=cur.lastrowid,
                        sku=item["sku"],
                        product_name=item["name"],
                        movement_type="IMPORT",
                        quantity_change=item["quantity"],
                        previous_qty=0,
                        new_qty=item["quantity"],
                        unit_price=item["price"],
                        reason="Bulk CSV import",
                        performed_by=performed_by,
                    )
                    added += 1
            except Exception as exc:
                errors.append(f"SKU '{item.get('sku', '?')}': {exc}")

    return {"added": added, "updated": updated, "skipped": skipped, "errors": errors}


def create_database_backup_bytes() -> bytes:
    """Create a consistent SQLite binary snapshot via the online backup API."""
    db_path = get_db_path()
    tmp_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp_path = Path(tmp_file.name)
    tmp_file.close()
    try:
        src = sqlite3.connect(str(db_path), timeout=10.0)
        dst = sqlite3.connect(str(tmp_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        return tmp_path.read_bytes()
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
