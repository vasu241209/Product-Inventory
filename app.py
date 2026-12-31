import streamlit as st
import db

st.set_page_config(page_title="Product Inventory Management", page_icon="📦", layout="wide")
db.init_db()

# --- LOGIN & SIGN UP SYSTEM ---
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.username = ""

if not st.session_state.logged_in:
    st.title("🔐 Inventory System - Login / Sign Up")
    tab_login, tab_signup = st.tabs(["Login", "Sign Up"])

    with tab_login:
        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            login_btn = st.form_submit_button("Login")

            if login_btn:
                if db.verify_user(username.strip(), password):
                    st.session_state.logged_in = True
                    st.session_state.username = username.strip()
                    st.rerun()
                else:
                    st.error("Invalid username or password.")

    with tab_signup:
        with st.form("signup_form"):
            new_user = st.text_input("Choose a Username")
            new_pass = st.text_input("Choose a Password", type="password")
            confirm_pass = st.text_input("Confirm Password", type="password")
            signup_btn = st.form_submit_button("Create Account")

            if signup_btn:
                if not new_user.strip() or not new_pass:
                    st.error("Username and password are required.")
                elif new_pass != confirm_pass:
                    st.error("Passwords do not match.")
                else:
                    ok, msg = db.register_user(new_user.strip(), new_pass)
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)
    st.stop()

# --- LOGOUT BUTTON IN SIDEBAR ---
st.sidebar.success(f"Logged in as: **{st.session_state.username}**")
if st.sidebar.button("🚪 Logout"):
    st.session_state.logged_in = False
    st.session_state.username = ""
    st.rerun()
# ------------------------------

st.title("📦 Product Inventory Management System")

# Load current data
df = db.get_all_products()

# Sidebar navigation
menu = st.sidebar.radio("Menu", ["Dashboard & Inventory", "Add Product", "Update / Delete"])

if menu == "Dashboard & Inventory":
    # KPI Metrics
    total_products = len(df)
    total_units = int(df["quantity"].sum()) if not df.empty else 0
    total_value = float((df["quantity"] * df["price"]).sum()) if not df.empty else 0.0
    low_stock_df = df[df["quantity"] <= df["min_stock"]] if not df.empty else df

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Products", total_products)
    c2.metric("Total Units in Stock", total_units)
    c3.metric("Inventory Value (₹)", f"₹{total_value:,.2f}")
    c4.metric("Low Stock Alerts", len(low_stock_df))

    if not low_stock_df.empty:
        st.warning(f"⚠️ {len(low_stock_df)} item(s) are at or below minimum stock level!")
        st.dataframe(low_stock_df[["sku", "name", "quantity", "min_stock"]], use_container_width=True, hide_index=True)

    st.subheader("All Products")
    if df.empty:
        st.info("No products yet. Go to **Add Product** in the sidebar to add your first item.")
    else:
        filter_col1, filter_col2 = st.columns([2, 1])
        with filter_col1:
            search = st.text_input("Search by Name, SKU, or Category")
        with filter_col2:
            categories = ["All"] + sorted(df["category"].unique().tolist())
            selected_cat = st.selectbox("Filter by Category", categories)

        filtered_df = df.copy()
        if selected_cat != "All":
            filtered_df = filtered_df[filtered_df["category"] == selected_cat]
        if search:
            mask = (
                filtered_df["name"].str.contains(search, case=False, na=False)
                | filtered_df["sku"].str.contains(search, case=False, na=False)
                | filtered_df["category"].str.contains(search, case=False, na=False)
            )
            filtered_df = filtered_df[mask]

        def get_status(row):
            if row["quantity"] == 0:
                return "🔴 Out of Stock"
            elif row["quantity"] <= row["min_stock"]:
                return "🟡 Low Stock"
            return "🟢 In Stock"

        display_df = filtered_df.copy()
        if not display_df.empty:
            display_df["status"] = display_df.apply(get_status, axis=1)

        st.dataframe(display_df, use_container_width=True, hide_index=True)

        # Export to CSV
        csv = filtered_df.to_csv(index=False).encode("utf-8")
        st.download_button("⬇️ Download Inventory CSV", data=csv, file_name="inventory_export.csv", mime="text/csv")

        if not filtered_df.empty:
            st.divider()
            st.subheader("📊 Inventory Analytics")
            chart_col1, chart_col2 = st.columns(2)

            with chart_col1:
                st.caption("Total Stock Units by Product")
                st.bar_chart(filtered_df.set_index("name")["quantity"])

            with chart_col2:
                st.caption("Total Inventory Value (₹) by Category")
                cat_value = (
                    filtered_df.assign(total_val=filtered_df["quantity"] * filtered_df["price"])
                    .groupby("category")["total_val"]
                    .sum()
                )
                st.bar_chart(cat_value)

elif menu == "Add Product":
    st.subheader("Add a New Product")

    # 1. Track added and deleted categories in session_state
    default_categories = ["Electronics", "Groceries", "Stationery", "Clothing"]
    saved_categories = df["category"].dropna().unique().tolist() if not df.empty else []

    if "extra_categories" not in st.session_state:
        st.session_state.extra_categories = []
    if "deleted_categories" not in st.session_state:
        st.session_state.deleted_categories = []

    category_map = {}
    for cat in default_categories + saved_categories + st.session_state.extra_categories:
        clean_cat = cat.strip()
        if (
            clean_cat
            and clean_cat.lower() not in category_map
            and clean_cat.lower() not in [d.lower() for d in st.session_state.deleted_categories]
        ):
            category_map[clean_cat.lower()] = clean_cat

    dropdown_categories = sorted(category_map.values())
    if not dropdown_categories:
        dropdown_categories = ["Uncategorized"]

    # 2. Always-visible "Add / Select New Category" box right on the UI
    new_cat_col, btn_col = st.columns([3, 1])
    with new_cat_col:
        new_cat_input = st.text_input(
            "Add a New Category (auto-maps if it already exists)",
            placeholder="e.g. Furniture, Cosmetics, electronics..."
        )
    with btn_col:
        st.write("")
        st.write("")
        if st.button("➕ Add / Map Category"):
            raw_cat = new_cat_input.strip()
            if not raw_cat:
                st.warning("Enter a category name first.")
            elif raw_cat.lower() in category_map:
                matched = category_map[raw_cat.lower()]
                st.session_state.selected_cat = matched
                st.info(f"Mapped to existing category: **{matched}**")
            else:
                formatted = raw_cat.title()
                # If it was previously deleted, restore it
                st.session_state.deleted_categories = [
                    d for d in st.session_state.deleted_categories if d.lower() != formatted.lower()
                ]
                st.session_state.extra_categories.append(formatted)
                st.session_state.selected_cat = formatted
                st.success(f"Added new category: **{formatted}**")
                st.rerun()

    # Keep the dropdown synced with the newly added or mapped category
    default_index = 0
    if "selected_cat" in st.session_state and st.session_state.selected_cat in dropdown_categories:
        default_index = dropdown_categories.index(st.session_state.selected_cat)

    # Category Dropdown + Delete Category Button side by side
    cat_col, del_col = st.columns([3, 1])
    with cat_col:
        selected_category = st.selectbox("Category", dropdown_categories, index=default_index)
        st.session_state.selected_cat = selected_category
    with del_col:
        st.write("")
        st.write("")
        if st.button("🗑️ Delete Category", disabled=(selected_category == "Uncategorized")):
            # Remove from extra_categories and mark as deleted
            st.session_state.extra_categories = [
                c for c in st.session_state.extra_categories if c.lower() != selected_category.lower()
            ]
            if selected_category not in st.session_state.deleted_categories:
                st.session_state.deleted_categories.append(selected_category)

            # Reassign any existing products using this category to "Uncategorized"
            db.delete_category_from_products(selected_category)
            st.session_state.pop("selected_cat", None)
            st.warning(f"Deleted category: **{selected_category}** (existing products moved to 'Uncategorized').")
            st.rerun()

    # 3. Product Entry Form
    with st.form("add_product_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            sku = st.text_input("SKU (e.g. PRD-001)")
            name = st.text_input("Product Name")
        with col2:
            quantity = st.number_input("Quantity", min_value=0, step=1, value=10)
            price = st.number_input("Unit Price (₹)", min_value=0.0, step=1.0, value=100.0)
            min_stock = st.number_input("Low Stock Alert Level", min_value=0, step=1, value=5)

        submitted = st.form_submit_button("Add Product")
        if submitted:
            if not sku.strip() or not name.strip():
                st.error("SKU and Product Name are required.")
            else:
                ok, msg = db.add_product(
                    sku.strip(), name.strip(), selected_category, int(quantity), float(price), int(min_stock)
                )
                if ok:
                    st.success(f"{msg} (Category: **{selected_category}**)")
                else:
                    st.error(msg)

elif menu == "Update / Delete":
    st.subheader("Update or Delete Product")
    if df.empty:
        st.info("No products available to modify.")
    else:
        options = {f"{row['sku']} - {row['name']} (ID: {row['id']})": row for _, row in df.iterrows()}
        selected_label = st.selectbox("Select Product", list(options.keys()))
        selected = options[selected_label]

        col1, col2 = st.columns(2)
        with col1:
            new_qty = st.number_input("New Quantity", min_value=0, step=1, value=int(selected["quantity"]))
        with col2:
            new_price = st.number_input("New Unit Price (₹)", min_value=0.0, step=1.0, value=float(selected["price"]))

        btn_col1, btn_col2 = st.columns(2)
        with btn_col1:
            if st.button("Update Product", type="primary"):
                db.update_stock_and_price(int(selected["id"]), int(new_qty), float(new_price))
                st.success("Product updated! Refresh or switch tabs to see changes.")
                st.rerun()
        with btn_col2:
            if st.button("Delete Product"):
                db.delete_product(int(selected["id"]))
                st.warning("Product deleted.")
                st.rerun()
