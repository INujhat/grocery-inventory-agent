"""Optional integration/demo UI while the team builds the final Streamlit UI.

Run from the repository root: streamlit run prototype_demo.py
Requires db.py, inventory.py, chat_assistant.py from Rahul's merged pull requests.
"""
import streamlit as st

import db
from chat_assistant import handle_message
from inventory import list_items
from receipt_service import scan_receipt, save_reviewed_items

st.set_page_config(page_title="Grocery Inventory Agent", page_icon="🛒", layout="wide")
db.init_db()
st.title("🛒 Grocery Inventory Agent")
st.caption("CS415 interactive prototype — review OCR results before saving")

receipt_tab, inventory_tab, chat_tab = st.tabs(["Scan receipt", "My inventory", "Ask the agent"])
with receipt_tab:
    uploaded = st.file_uploader("Upload a grocery receipt (JPG or PNG)", type=["jpg", "jpeg", "png"])
    if uploaded is not None:
        raw = uploaded.getvalue()
        import hashlib
        upload_key = hashlib.sha256(raw).hexdigest()
        if st.session_state.get("upload_key") != upload_key:
            try:
                with st.spinner("Reading receipt..."):
                    st.session_state.review_items = scan_receipt(raw)
                st.session_state.upload_key = upload_key
            except (ValueError, OSError, RuntimeError) as exc:
                st.error(f"Could not scan receipt: {exc}")
        if st.session_state.get("upload_key") == upload_key:
            st.image(uploaded, caption="Uploaded receipt", width=330)
            st.write("Review these results. Fix quantities and delete incorrect charges before saving.")
            reviewed = st.data_editor(
                st.session_state.review_items,
                num_rows="dynamic", hide_index=True, key="review_table_" + upload_key[:12],
                column_config={
                    "name": st.column_config.TextColumn("Grocery item", required=True),
                    "quantity": st.column_config.NumberColumn("Quantity", min_value=0.01, required=True),
                    "unit": st.column_config.TextColumn("Unit"),
                    "raw_text": None,
                    "confidence": None,
                },
            )
            # Saved receipts are remembered so a second click cannot add them twice.
            saved_counts = st.session_state.setdefault("saved_counts", {})
            if st.button("Save reviewed groceries", type="primary",
                         disabled=upload_key in saved_counts):
                try:
                    saved = save_reviewed_items(reviewed)
                except Exception as exc:
                    st.error(f"Could not save: {exc}. Please review names and quantities.")
                else:
                    if saved:
                        saved_counts[upload_key] = len(saved)
                        st.rerun()
                    st.warning("There are no items to save.")
            if upload_key in saved_counts:
                st.success(f"Saved {saved_counts[upload_key]} grocery rows to inventory.")

with inventory_tab:
    if st.button("Refresh inventory"):
        st.rerun()
    rows = list_items()
    if rows:
        st.dataframe([{k: row[k] for k in ("display_name", "quantity", "unit", "source")}
                      for row in rows], hide_index=True)
    else:
        st.info("Your inventory is empty. Scan a receipt or add items through chat.")

with chat_tab:
    st.write("Try: **Do I have eggs?** or **Add 2 apples** or **List my groceries**")
    for message in st.session_state.get("chat_history", []):
        with st.chat_message(message["role"]):
            st.write(message["text"])
    question = st.chat_input("Ask about your groceries...")
    if question:
        st.session_state.setdefault("chat_history", []).append({"role":"user", "text":question})
        try:
            result = handle_message(question)
            response = result["reply"]
        except Exception as exc:
            response = f"Sorry, that didn't work: {exc}"
        st.session_state.chat_history.append({"role":"assistant", "text":response})
        st.rerun()

st.caption("Prototype only: rule-based chat, local OCR, and SQLite inventory; no automatic reminders.")
