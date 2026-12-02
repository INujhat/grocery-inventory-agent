# The "My inventory" pop-up: see everything you have, and tap an item to change it.

import html
import sqlite3
from datetime import date

import streamlit as st

import inventory
from chat_assistant import REMINDER_DAYS, expiry_text


def amount_text(quantity, unit):
    """Show an amount like "3 gallon" (3.0 becomes 3)."""
    text = "{:g}".format(quantity)
    if unit:
        text = text + " " + unit
    return text


# ----- Moving between the three screens of the pop-up -----

def open_inventory():
    """Start the pop-up on the list of items."""
    st.session_state.inventory_view = "list"
    st.session_state.inventory_item = None


def show_item(row):
    """Go to the screen for one item."""
    st.session_state.inventory_view = "item"
    st.session_state.inventory_item = row["id"]


def show_add():
    """Go to the "Add an item" screen."""
    st.session_state.inventory_view = "add"


def back_to_list():
    """Go back to the list of items."""
    st.session_state.inventory_view = "list"
    st.session_state.inventory_item = None


def finish(message):
    """Close the pop-up and tell the user in the chat what changed."""
    st.session_state.inventory_done = message
    st.rerun()


def try_change(action, *args, **kwargs):
    """Make one change. Return True if it worked, otherwise show what went wrong."""
    try:
        action(*args, **kwargs)
        return True
    except (ValueError, inventory.InventoryError):
        st.error("That didn't work. Check the name, amount and unit.")
    except (sqlite3.Error, OSError):
        st.error("I couldn't save just now. Please try again.")
    return False


def amount_now(name, unit, fallback):
    """Look up how much of an item there is after a change."""
    try:
        row = inventory.get_item(name, unit=unit)
    except (ValueError, inventory.InventoryError, sqlite3.Error, OSError):
        row = None
    if row:
        return amount_text(row["quantity"], row["unit"])
    return fallback


# ----- Screen 1: the list of items -----

def row_html(row):
    """Draw one row like the sketch: name and expiry on the left, amount on the right."""
    name = html.escape(row["display_name"])
    amount = html.escape(amount_text(row["quantity"], row["unit"]))

    if row["expires_on"]:
        words = expiry_text(row["expires_on"])
        words = words[0].upper() + words[1:]  # "expires tomorrow" -> "Expires tomorrow"
        days_left = (date.fromisoformat(row["expires_on"]) - date.today()).days
        if days_left <= REMINDER_DAYS:
            # Expiring soon (or already expired): warm tan pill
            note = '<span class="inv-chip">' + html.escape(words) + "</span>"
        else:
            note = '<span class="inv-sub">' + html.escape(words) + "</span>"
    else:
        note = '<span class="inv-sub">No expiry date</span>'

    return (
        '<div class="inv-row">'
        '<div class="inv-left"><span class="inv-name">' + name + "</span>" + note + "</div>"
        '<span class="inv-amount">' + amount + "</span>"
        "</div>"
    )


def list_view(rows):
    """Show every item as a row, with a small arrow button to change it."""
    word = "item" if len(rows) == 1 else "items"
    st.caption(str(len(rows)) + " " + word + " · Tap the arrow to change an item")

    if not rows:
        st.write("Your inventory is empty.")

    with st.container(key="inventory_list"):
        for row in rows:
            with st.container(key="row_" + str(row["id"])):
                info_col, arrow_col = st.columns([9, 1], vertical_alignment="center")
                # The row drawn like the sketch
                info_col.markdown(row_html(row), unsafe_allow_html=True)
                # The small arrow button, like the x on the receipt card
                arrow_col.button(
                    ":material/chevron_right:", key="item_" + str(row["id"]),
                    help="Change " + row["display_name"],
                    on_click=show_item, args=(row,), width="stretch",
                )

    st.button("+ Add an item", key="inventory_add", width="stretch", on_click=show_add)


# ----- Screen 2: change one item -----

def will_merge(row, rows, new_name):
    """True if renaming to new_name would combine this item with another one."""
    try:
        target = inventory.normalize_name(new_name)
    except (ValueError, inventory.InventoryError):
        return False
    for other in rows:
        same_unit = (other["unit"] or "") == (row["unit"] or "")
        if other["id"] != row["id"] and other["name"] == target and same_unit:
            return True
    return False


def item_view(row, rows):
    """Change one item's name, amount and expiry dates, or remove it."""
    st.button(":material/arrow_back: My inventory", key="inventory_back", type="tertiary", on_click=back_to_list)

    # The key includes when the item was last changed, so the boxes refresh after a change
    version = "{}_{}".format(row["id"], row["updated_at"])

    # The name box, with a short hint above it. Click the box to rename the item.
    st.caption("Tap the name to rename it")
    typed_name = st.text_input(
        "Item name", value=row["display_name"], key="rename_" + version,
        label_visibility="collapsed",
    )

    # How much you have, with the unit when there is one (3, not 3.00).
    # Setting it to 0 and saving removes the item.
    label = "How much you have" + (" (" + row["unit"] + ")" if row["unit"] else "")
    quantity = st.number_input(
        label, min_value=0.0, value=float(row["quantity"]), step=1.0, format="%g",
        key="qty_" + version,
    )

    # One expiry date for each purchase (from #28)
    batches = row["batches"]
    st.markdown("**Expiry dates**" if len(batches) > 1 else "**Expiry date**")
    if len(batches) > 1:
        st.caption("Each purchase can have its own date.")
    dates = {}
    for number, batch in enumerate(batches, start=1):
        old = date.fromisoformat(batch["expires_on"]) if batch["expires_on"] else None
        if len(batches) == 1:
            date_label = "Expiry date"
        else:
            date_label = "Purchase {} · {}".format(number, amount_text(batch["quantity"], row["unit"]))
        chosen = st.date_input(
            date_label, value=old, key="date_{}_{}".format(batch["id"], version),
            label_visibility="collapsed" if len(batches) == 1 else "visible",
        )
        if chosen != old:
            dates[batch["id"]] = chosen

    if st.button("Save changes", type="primary", width="stretch", key="inventory_save"):
        new_name = typed_name.strip()
        if new_name == "":
            st.error("Please type a name for this item.")
            return

        # 0 means they don't have any left, so remove the item
        if quantity == 0:
            if try_change(inventory.remove_item, row["name"], row["unit"] or ""):
                finish("Removed " + row["display_name"] + " from your inventory.")
            return

        renamed = new_name != row["display_name"]
        merging = renamed and will_merge(row, rows, new_name)
        new_quantity = None if quantity == row["quantity"] else quantity

        if not renamed and new_quantity is None and not dates:
            st.rerun()  # nothing changed, just close

        unit = row["unit"] or ""
        if try_change(
            inventory.edit_item, row["name"], new_quantity, dates, unit=unit,
            new_name=new_name if renamed else None,
        ):
            now = amount_now(new_name, unit, amount_text(quantity, row["unit"]))
            if merging:
                finish(
                    "Renamed to " + new_name + " and combined it with the " + new_name
                    + " you already had. You have " + now + "."
                )
            elif renamed:
                finish("Renamed " + row["display_name"] + " to " + new_name + ". You have " + now + ".")
            else:
                finish("Updated " + row["display_name"] + ". You have " + now + ".")

    if st.button("Remove " + row["display_name"], type="tertiary", key="inventory_remove"):
        if try_change(inventory.remove_item, row["name"], row["unit"] or ""):
            finish("Removed " + row["display_name"] + " from your inventory.")


# ----- Screen 3: add an item -----

def add_view():
    """Add a new item by hand."""
    st.button(":material/arrow_back: My inventory", key="add_back", type="tertiary", on_click=back_to_list)
    st.subheader("Add an item")

    name = st.text_input("Item name", key="add_name")
    quantity = st.number_input(
        "How many", min_value=0.01, value=1.0, step=1.0, format="%g", key="add_quantity"
    )
    unit = st.text_input("Unit (optional)", placeholder="e.g. gallon", key="add_unit")
    expiry = st.date_input("Expiry date (optional)", value=None, key="add_expiry")

    if st.button("Add item", type="primary", width="stretch", key="add_save"):
        name = name.strip()
        unit = unit.strip()
        if name == "":
            st.error("Please type the item's name.")
        elif try_change(inventory.add_item, name, quantity, unit or None, expires_on=expiry):
            # Clear the boxes for next time
            for key in ("add_name", "add_quantity", "add_unit", "add_expiry"):
                st.session_state.pop(key, None)
            finish("Added " + amount_text(quantity, unit) + " " + name + ".")


# ----- The pop-up itself -----

@st.dialog("My inventory")
def inventory_dialog():
    """Show the pop-up: the list, one item, or the "Add an item" screen."""
    try:
        rows = inventory.list_items()
    except (sqlite3.Error, OSError):
        st.error("I couldn't open the inventory.")
        return

    view = st.session_state.get("inventory_view", "list")

    if view == "item":
        chosen = st.session_state.get("inventory_item")
        for row in rows:
            if row["id"] == chosen:
                item_view(row, rows)
                return

    if view == "add":
        add_view()
        return

    list_view(rows)
