# A panel to view and correct the inventory without typing commands.

import sqlite3
from datetime import date

import streamlit as st

import inventory


def _run(action, *args, **kwargs):
    """Make one change and remember a short result to show after the rerun."""
    try:
        result = action(*args, **kwargs)
    except (ValueError, inventory.InventoryError):
        st.session_state.editor_note = "That didn't work. Check the name, amount and unit."
    except (sqlite3.Error, OSError):
        st.session_state.editor_note = "I couldn't save just now. Please try again."
    else:
        st.session_state.editor_note = "Saved."
        if action is inventory.undo_last:
            st.session_state.editor_note = (
                "Undone: " + result + "." if result else "There is nothing to undo."
            )


def _update(row, quantity_key, date_keys):
    quantity = st.session_state[quantity_key]
    dates = {}
    for batch, key in date_keys:
        chosen = st.session_state[key]
        old = date.fromisoformat(batch["expires_on"]) if batch["expires_on"] else None
        if chosen != old:
            dates[batch["id"]] = chosen
    if quantity == row["quantity"]:
        quantity = None
    if dates or quantity is not None:
        _run(inventory.edit_item, row["name"], quantity, dates, unit=row["unit"] or "")


def _add():
    name = st.session_state.new_name
    _run(
        inventory.add_item, name, st.session_state.new_quantity,
        st.session_state.new_unit.strip() or None, expires_on=st.session_state.new_expiry,
    )
    if st.session_state.editor_note == "Saved.":
        st.session_state.new_name = ""
        st.session_state.new_unit = ""


def show_inventory_editor():
    with st.expander("Edit inventory"):
        note = st.session_state.pop("editor_note", None)
        if note:
            st.info(note)
        try:
            rows = inventory.list_items()
        except (sqlite3.Error, OSError):
            st.info("I couldn't open the inventory.")
            return
        st.button("Undo last change", key="undo_change", on_click=_run, args=(inventory.undo_last,))
        if not rows:
            st.write("Your inventory is empty.")

        for row in rows:
            st.markdown("**" + row["display_name"].replace("*", "") + "**")
            # The key includes the saved values, so boxes refresh after any change
            version = "{}_{}_{}".format(row["id"], row["quantity"], row["updated_at"])
            quantity_key = "edit_quantity_" + version
            label = "Quantity" + (" (" + row["unit"] + ")" if row["unit"] else "")
            st.number_input(
                label, min_value=0.0, value=float(row["quantity"]), step=1.0, key=quantity_key
            )
            date_keys = []
            for batch in row["batches"]:
                key = "edit_date_{}_{}".format(batch["id"], batch["expires_on"])
                old = date.fromisoformat(batch["expires_on"]) if batch["expires_on"] else None
                st.date_input(
                    "Expiry date for {:g}".format(batch["quantity"]), value=old, key=key
                )
                date_keys.append((batch, key))
            left, right = st.columns(2)
            left.button(
                "Update", key="update_" + str(row["id"]), width="stretch",
                on_click=_update, args=(row, quantity_key, date_keys),
            )
            right.button(
                "Remove", key="delete_" + str(row["id"]), width="stretch",
                on_click=_run, args=(inventory.remove_item, row["name"], row["unit"] or ""),
            )

        st.markdown("**Add an item**")
        st.text_input("New item name", key="new_name")
        st.number_input("New item quantity", min_value=0.01, value=1.0, step=1.0, key="new_quantity")
        st.text_input("New item unit (optional)", key="new_unit")
        st.date_input("New item expiry date (optional)", value=None, key="new_expiry")
        st.button("Add item", key="add_new_item", on_click=_add)
