"""Unit and migration tests for db.py and utils.py."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import pandas as pd

import db
import utils


class InventoryBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_inventory.db"
        os.environ["INVENTORY_DB_PATH"] = str(self.db_path)
        db.init_db()

    def tearDown(self) -> None:
        os.environ.pop("INVENTORY_DB_PATH", None)
        self._tmpdir.cleanup()

    def test_first_user_is_admin_and_second_is_staff(self) -> None:
        ok, _ = db.register_user("alice", "Secure123", full_name="Alice Admin")
        self.assertTrue(ok)
        ok, _ = db.register_user("bob", "Secure456", full_name="Bob Staff")
        self.assertTrue(ok)

        ok, alice, _ = db.authenticate_user("ALICE", "Secure123")
        self.assertTrue(ok)
        self.assertEqual(alice["role"], "admin")

        ok, bob, _ = db.authenticate_user("bob", "Secure456")
        self.assertTrue(ok)
        self.assertEqual(bob["role"], "staff")

        # Cannot deactivate or demote the last active admin
        ok, msg = db.update_user_role_or_status(alice["id"], role="staff")
        self.assertFalse(ok)
        self.assertIn("admin", msg.lower())

    def test_lockout_after_failed_attempts(self) -> None:
        db.register_user("carol", "GoodPass9")
        for _ in range(db.MAX_FAILED_ATTEMPTS):
            ok, _, _ = db.authenticate_user("carol", "WrongPass1")
            self.assertFalse(ok)

        ok, _, msg = db.authenticate_user("carol", "GoodPass9")
        self.assertFalse(ok)
        self.assertIn("locked", msg.lower())

    def test_legacy_sha256_migration_and_bcrypt_upgrade(self) -> None:
        legacy_db = Path(self._tmpdir.name) / "legacy.db"
        conn = sqlite3.connect(str(legacy_db))
        conn.execute(
            """
            CREATE TABLE products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,
                price REAL NOT NULL DEFAULT 0.0,
                min_stock INTEGER NOT NULL DEFAULT 5
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO products (sku, name, category, quantity, price, min_stock) VALUES ('OLD-1', 'Lamp', 'Home', 4, 250.0, 2)"
        )
        legacy_hash = hashlib.sha256(b"legacy123").hexdigest()
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('founder', ?)", (legacy_hash,))
        conn.commit()
        conn.close()

        os.environ["INVENTORY_DB_PATH"] = str(legacy_db)
        db.init_db()

        # Existing product and category preserved
        products = db.get_all_products()
        self.assertEqual(len(products), 1)
        self.assertIn("Home", db.get_category_names())

        # Existing founder promoted to admin and silently upgraded to bcrypt
        ok, user, _ = db.authenticate_user("founder", "legacy123")
        self.assertTrue(ok)
        self.assertEqual(user["role"], "admin")

        with db.get_db() as c:
            stored = c.execute("SELECT password_hash FROM users WHERE username = 'founder'").fetchone()[0]
        self.assertTrue(stored.startswith("$2"))

    def test_product_crud_and_stock_movements(self) -> None:
        ok, _ = db.add_product(
            "SKU-100", "Notebook", "Stationery", 10, 50.0, 3,
            cost_price=30.0, supplier="Acme", performed_by="alice"
        )
        self.assertTrue(ok)

        # Duplicate SKU rejected case-insensitively
        ok, _ = db.add_product("sku-100", "Dup", "Stationery", 1, 10.0, 1)
        self.assertFalse(ok)

        pid = int(db.get_all_products().iloc[0]["id"])

        # Stock Out beyond available rejected
        ok, msg = db.adjust_stock(pid, "STOCK_OUT", 15, reason="Sale", performed_by="bob")
        self.assertFalse(ok)
        self.assertIn("insufficient", msg.lower())

        # Valid Stock In & Out & Adjustment
        self.assertTrue(db.adjust_stock(pid, "STOCK_IN", 5, reason="Restock", performed_by="bob")[0])
        self.assertTrue(db.adjust_stock(pid, "STOCK_OUT", 4, reason="Order #1", performed_by="bob")[0])
        self.assertTrue(db.adjust_stock(pid, "ADJUSTMENT", 9, reason="Cycle count", performed_by="alice")[0])
        self.assertEqual(int(db.get_product_by_id(pid)["quantity"]), 9)

        # Delete keeps movement history
        self.assertTrue(db.delete_product(pid, reason="Retired", performed_by="alice")[0])
        self.assertTrue(db.get_all_products().empty)
        movements = db.get_stock_movements()
        self.assertEqual(len(movements), 5)
        self.assertEqual(movements.iloc[0]["movement_type"], "DELETE")

    def test_category_rename_and_delete_case_insensitive(self) -> None:
        db.add_category("Office Gear")
        db.add_product("P-1", "Stapler", "office gear", 5, 120.0, 2)

        ok, _ = db.rename_category("Office Gear", "Workplace")
        self.assertTrue(ok)
        self.assertEqual(db.get_all_products().iloc[0]["category"], "Workplace")

        ok, _ = db.delete_category("workplace")
        self.assertTrue(ok)
        self.assertEqual(db.get_all_products().iloc[0]["category"], "Uncategorized")
        self.assertNotIn("Workplace", db.get_category_names())

        # Uncategorized cannot be deleted
        ok, _ = db.delete_category("Uncategorized")
        self.assertFalse(ok)

    def test_csv_sanitization_and_import_validation(self) -> None:
        df = pd.DataFrame([{"name": "=CMD|' /C calc'!A0", "sku": "+123", "qty": 5}])
        exported = utils.df_to_safe_csv(df).decode("utf-8")
        self.assertIn("'=CMD", exported)
        self.assertIn("'+123", exported)

        raw = (
            "sku,name,category,quantity,price,min_stock\n"
            "IMP-1,Cable,Electronics,20,150,5\n"
            "IMP-1,Duplicate,Electronics,1,10,1\n"
            "IMP-2,Bad Qty,Electronics,-3,100,2\n"
        ).encode("utf-8")
        valid, errors = utils.parse_import_csv(raw)
        self.assertEqual(len(valid), 1)
        self.assertEqual(len(errors), 2)

        summary = db.bulk_import_products(valid, on_duplicate="skip", performed_by="alice")
        self.assertEqual(summary["added"], 1)
        summary_skip = db.bulk_import_products(valid, on_duplicate="skip", performed_by="alice")
        self.assertEqual(summary_skip["skipped"], 1)

    def test_online_backup_returns_valid_sqlite(self) -> None:
        db.add_product("BK-1", "Backup Item", "Electronics", 3, 99.0, 1)
        data = db.create_database_backup_bytes()
        self.assertTrue(data.startswith(b"SQLite format 3\x00"))

    def test_category_update_with_description(self) -> None:
        ok, _, _ = db.add_category("Lighting", description="Bulbs and lamps")
        self.assertTrue(ok)
        db.add_product("LT-1", "LED Bulb", "Lighting", 12, 80.0, 3)

        cats = db.get_categories_df()
        cat_id = int(cats[cats["name"] == "Lighting"].iloc[0]["id"])
        ok, _ = db.update_category(cat_id, "Smart Lighting", description="IoT and LED bulbs")
        self.assertTrue(ok)
        self.assertEqual(db.get_all_products().iloc[0]["category"], "Smart Lighting")
        updated = db.get_categories_df()
        self.assertEqual(
            updated[updated["name"] == "Smart Lighting"].iloc[0]["description"],
            "IoT and LED bulbs",
        )

    def test_user_profile_update_and_delete_safeguards(self) -> None:
        db.register_user("admin1", "AdminPass1", full_name="Main Admin")
        db.register_user("staff1", "StaffPass1", full_name="Staff One")
        users = db.get_all_users()
        admin_id = int(users[users["username"] == "admin1"].iloc[0]["id"])
        staff_id = int(users[users["username"] == "staff1"].iloc[0]["id"])

        ok, _ = db.update_user_profile(staff_id, "Updated Staff", username="staff_new")
        self.assertTrue(ok)
        # Cannot delete self or last active admin
        self.assertFalse(db.delete_user(admin_id, actor_id=admin_id)[0])
        self.assertFalse(db.delete_user(admin_id, actor_id=staff_id)[0])
        # Can delete staff user
        self.assertTrue(db.delete_user(staff_id, actor_id=admin_id)[0])
        self.assertEqual(len(db.get_all_users()), 1)

    def test_movement_edit_and_delete_with_stock_reversal(self) -> None:
        db.add_product("MV-1", "Cable", "Electronics", 10, 50.0, 2)
        pid = int(db.get_all_products().iloc[0]["id"])
        db.adjust_stock(pid, "STOCK_IN", 5, reason="PO-1", performed_by="admin")

        mv_id = int(db.get_stock_movements().iloc[0]["id"])
        self.assertTrue(db.update_movement_reason(mv_id, "PO-1 Corrected")[0])
        self.assertEqual(db.get_stock_movements().iloc[0]["reason"], "PO-1 Corrected")

        ok, _ = db.delete_movement(mv_id, reverse_stock=True, performed_by="admin")
        self.assertTrue(ok)
        self.assertEqual(int(db.get_product_by_id(pid)["quantity"]), 10)

    def test_session_tokens_revocation_and_security_events(self) -> None:
        db.register_user("secuser", "StrongPass1!", full_name="Sec User")
        ok, user, _ = db.authenticate_user("secuser", "StrongPass1!")
        self.assertTrue(ok)
        uid = int(user["id"])

        # Password hash uses bcrypt cost 12
        info = db.get_password_hash_info(uid)
        self.assertIn("bcrypt", info)
        self.assertIn("12", info)

        # Session token default TTL is 3 hours (180 min)
        from datetime import datetime, timezone
        self.assertEqual(db.SESSION_DEFAULT_MINUTES, 180)
        tok1, exp1 = db.create_session_token(uid, remember=True)
        tok2, exp2 = db.create_session_token(uid, remember=False)
        exp2_dt = datetime.strptime(exp2, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        delta_mins = (exp2_dt - datetime.now(timezone.utc)).total_seconds() / 60
        self.assertTrue(175 <= delta_mins <= 181, f"Expected ~180 min TTL, got {delta_mins}")
        self.assertIsNotNone(exp1)
        with db.get_db() as c:
            stored_hashes = [r[0] for r in c.execute("SELECT token_hash FROM user_sessions").fetchall()]
        self.assertNotIn(tok1, stored_hashes)
        self.assertTrue(db.validate_session_token(tok1)[0])
        self.assertEqual(len(db.get_user_sessions(uid)), 2)

        # Revoke all except tok1
        self.assertEqual(db.revoke_user_sessions(uid, actor="secuser", except_token=tok1), 1)
        self.assertTrue(db.validate_session_token(tok1)[0])
        self.assertFalse(db.validate_session_token(tok2)[0])

        # Password reuse rejected; real change revokes remaining sessions
        self.assertFalse(db.change_password(uid, "StrongPass1!", "StrongPass1!")[0])
        self.assertTrue(db.change_password(uid, "StrongPass1!", "NewStrong2!")[0])
        self.assertFalse(db.validate_session_token(tok1)[0])

        # Security audit log recorded events without leaking passwords
        events = db.get_security_events()
        types = set(events["event_type"].tolist())
        self.assertTrue({"REGISTER", "LOGIN_SUCCESS", "SESSION_REVOKED", "PASSWORD_CHANGED"}.issubset(types))
        self.assertNotIn("StrongPass1!", events["details"].str.cat())
        self.assertNotIn("NewStrong2!", events["details"].str.cat())

    def test_password_strength_scoring(self) -> None:
        self.assertEqual(utils.password_strength("")[0], 0)
        self.assertLessEqual(utils.password_strength("abc123")[0], 2)
        self.assertEqual(utils.password_strength("Ultra$ecure99!")[0], 4)


if __name__ == "__main__":
    unittest.main()
