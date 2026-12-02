# The main screen of the Grocery Agent app.

import sqlite3
from datetime import date, datetime, timedelta

import streamlit as st

import inventory
from chat_assistant import REMINDER_DAYS, expiry_text, handle_message
from inventory import expiring_items, receipt_saved_at, undo_last
from receipt_service import receipt_fingerprint, scan_receipt, save_reviewed_items
from ui.inventory_editor import inventory_dialog, open_inventory
from ui.styles import (
    agent_bubble,
    apply_extra_styles,
    apply_styles,
    check_note,
    day_chip,
    flag_text,
    receipt_label,
    receipt_title,
    reminder_bubble,
    show_header,
    user_bubble,
)

# Page settings
st.set_page_config(page_title="Grocery Agent", layout="centered")

# Use our mood board colors, fonts and styles
apply_styles()
apply_extra_styles()

# Blue header bar at the top
show_header()

# Welcome message from P3
WELCOME = (
    "Hi! I'm your grocery agent. I'll keep track of what's in your kitchen "
    "so you don't have to. After your next grocery trip, send me a "
    'photo of your receipt, or type something like "Add 2 eggs". '
    'You can also ask me anytime, like "Do I have eggs?"'
)

# Receipt items the scanner is less sure about than this get highlighted
CHECK_BELOW = 0.6

# Widths of the receipt columns: item, quantity, unit, remove button
COLUMN_WIDTHS = [5, 2, 3, 1]


def current_time():
    """Return the time right now, like 4:31 PM."""
    return datetime.now().strftime("%I:%M %p").lstrip("0")


def today():
    """Return today's date, like 2026-11-30."""
    return date.today().isoformat()


def day_label(saved_date):
    """Turn a saved date into "Today", "Yesterday" or a date like "Nov 28"."""
    the_day = date.fromisoformat(saved_date)
    if the_day == date.today():
        return "Today"
    if the_day == date.today() - timedelta(days=1):
        return "Yesterday"
    return the_day.strftime("%b") + " " + str(the_day.day)


def new_message(role, text, can_undo=False):
    """Make a message with its text, time and date.
    can_undo=True means an Undo link can show under it."""
    return {"role": role, "text": text, "time": current_time(), "date": today(), "can_undo": can_undo}


def send_text(text):
    """Add the user's message, ask Rahul's chat assistant, and add its reply."""
    st.session_state.messages.append(new_message("user", text))
    # If the assistant asked which item was meant, send that question back with the answer
    reply = handle_message(text, pending=st.session_state.get("chat_pending"))
    st.session_state.chat_pending = reply.get("pending")
    # Offer Undo when the message changed the inventory (but not after an undo)
    can_undo = bool(reply.get("changed")) and reply.get("action") != "undo"
    st.session_state.messages.append(new_message("agent", reply["reply"], can_undo))


def undo_change():
    """Undo the last change to the inventory and say what was undone."""
    try:
        result = undo_last()
    except inventory.InventoryError:
        text = "I can't undo that, because your inventory changed in another way since."
    except (sqlite3.Error, OSError):
        text = "I couldn't undo just now. Please try again."
    else:
        text = "Undone: " + result + "." if result else "There is nothing to undo."
    st.session_state.messages.append(new_message("user", "Undo"))
    st.session_state.messages.append(new_message("agent", text))


def scan_receipt_tip():
    """Explain how to send a receipt photo."""
    st.session_state.messages.append(new_message("user", "Scan receipt"))
    st.session_state.messages.append(
        new_message("agent", "Tap + below to send a photo of your receipt.")
    )


def show_shortcut_buttons():
    """Show the three shortcut buttons side by side.
    Returns True when My inventory was tapped."""
    left, middle, right = st.columns(3)
    left.button("Scan receipt", on_click=scan_receipt_tip, width="stretch")
    inventory_tapped = middle.button("My inventory", on_click=open_inventory, width="stretch")
    right.button("Help", on_click=send_text, args=("help",), width="stretch")
    return inventory_tapped


def nice_number(number):
    """Show 6.0 as 6, but keep 1.5 as 1.5."""
    if float(number).is_integer():
        return str(int(number))
    return str(number)


def remove_item(item_id):
    """Remove one item from the receipt being reviewed."""
    st.session_state.pending_items = [
        item for item in st.session_state.pending_items if item["id"] != item_id
    ]
    if not st.session_state.pending_items:
        st.session_state.pending_items = None
        st.session_state.messages.append(new_message("agent", "You removed every item, so I didn't save anything."))


def show_expiry_box(item_id):
    """Show the expiry date box under one receipt item."""
    st.session_state["show_expiry_" + item_id] = True


def hide_expiry_box(item_id):
    """Clear the expiry date of one receipt item and close its date box."""
    st.session_state["show_expiry_" + item_id] = False
    st.session_state.pop("expiry_" + item_id, None)


def show_receipt_row(item):
    """Show one receipt item as a row: name, quantity, unit and a remove button."""
    item_id = item["id"]
    unsure = item["confidence"] is not None and item["confidence"] < CHECK_BELOW

    # Unsure items get a warm tan highlighted box around their row
    if unsure:
        row_area = st.container(key="flag_" + item_id)
    else:
        row_area = st.container()

    with row_area:
        name_col, qty_col, unit_col, remove_col = st.columns(
            COLUMN_WIDTHS, gap="small", vertical_alignment="center"
        )
        name_col.text_input(
            "Item name", value=item["name"], key="name_" + item_id, label_visibility="collapsed"
        )

        # Whole numbers step by 1, numbers like 1.5 step by 0.5
        if float(item["quantity"]).is_integer():
            qty_col.number_input(
                "Quantity", value=int(item["quantity"]), min_value=0, step=1,
                key="qty_" + item_id, label_visibility="collapsed",
            )
        else:
            qty_col.number_input(
                "Quantity", value=float(item["quantity"]), min_value=0.0, step=0.5,
                key="qty_" + item_id, label_visibility="collapsed",
            )

        unit_col.text_input(
            "Unit", value=item["unit"] or "", placeholder="unit",
            key="unit_" + item_id, label_visibility="collapsed",
        )
        remove_col.button(
            ":material/close:", key="remove_" + item_id, help="Remove " + item["name"],
            on_click=remove_item, args=(item_id,),
        )

        # Expiry date: hidden behind a small "+ Add expiry" link, so the card stays short.
        # Once opened (or once a date is picked), the date box stays open until "Remove expiry".
        if st.session_state.get("show_expiry_" + item_id) or st.session_state.get("expiry_" + item_id):
            st.date_input("Expiry date for " + item["name"], value=None, key="expiry_" + item_id)
            st.button(
                "Remove expiry", key="remove_expiry_" + item_id, type="tertiary",
                help="Remove the expiry date for " + item["name"],
                on_click=hide_expiry_box, args=(item_id,),
            )
        else:
            st.button(
                "+ Add expiry", key="add_expiry_" + item_id, type="tertiary",
                help="Add an expiry date for " + item["name"],
                on_click=show_expiry_box, args=(item_id,),
            )

        if unsure:
            flag_text("Check this quantity: I wasn't sure how to read \"" + item["raw_text"] + "\" on the receipt.")


def show_review():
    """Show the receipt card with every item, plus Discard and Save."""
    items = st.session_state.pending_items

    with st.container(key="receipt_card"):
        receipt_title(len(items))

        # Small gray column labels
        label_item, label_qty, label_unit, _ = st.columns(COLUMN_WIDTHS, gap="small")
        receipt_label(label_item, "Item")
        receipt_label(label_qty, "Qty")
        receipt_label(label_unit, "Unit")

        # One row per item
        for item in items:
            show_receipt_row(item)

        # Warn before the same receipt is added a second time
        fingerprint = st.session_state.get("receipt_fingerprint")
        repeat_allowed = True
        if fingerprint and receipt_saved_at(fingerprint):
            check_note("You already saved this receipt. Saving again adds these items twice.")
            repeat_allowed = st.checkbox(
                "Save it again anyway", key="repeat_" + items[0]["id"]
            )

        # Discard and Save buttons
        left, right = st.columns(2)
        discard = left.button("Discard", key="discard_receipt", width="stretch")
        word = "item" if len(items) == 1 else "items"
        save = right.button(
            "Save " + str(len(items)) + " " + word, type="primary", key="save_receipt", width="stretch"
        )

        if discard:
            st.session_state.pending_items = None
            st.session_state.messages.append(new_message("agent", "Okay, I didn't save anything."))
            st.rerun()

        if save and not repeat_allowed:
            check_note("Tick 'Save it again anyway', or tap Discard.")
            return

        if save:
            # Read what the user typed in each row
            to_save = []
            for item in items:
                name = st.session_state["name_" + item["id"]].strip()
                quantity = st.session_state["qty_" + item["id"]]
                unit = st.session_state["unit_" + item["id"]].strip() or None
                expiry = st.session_state.get("expiry_" + item["id"])
                to_save.append(
                    {"name": name, "quantity": quantity, "unit": unit, "expires_on": expiry}
                )

            # Don't silently drop rows: ask for a name, or removal with the x button
            if any(item["name"] == "" for item in to_save):
                check_note("Please name every item, or remove the row with the x button.")
                return

            # Every item needs a quantity above 0
            if any(item["quantity"] <= 0 for item in to_save):
                check_note("Please check the items. Every item needs a quantity above 0.")
                return

            try:
                extra = {"fingerprint": fingerprint} if fingerprint else {}
                save_reviewed_items(to_save, **extra)
            except ValueError:
                check_note(
                    "Please check the items. Every item needs a name and a quantity above 0. "
                    "Units must be words like pack or lb, or left blank."
                )
                return
            except (sqlite3.Error, OSError):
                check_note("I couldn't save just now. Your items are still here, so please try again.")
                return

            # Tell the user what was saved
            lines = []
            for item in to_save:
                amount = nice_number(item["quantity"])
                if item["unit"]:
                    amount = amount + " " + item["unit"]
                if item["expires_on"]:
                    amount = amount + " (" + expiry_text(item["expires_on"].isoformat()) + ")"
                lines.append("- " + item["name"] + ": " + amount)
            st.session_state.messages.append(
                new_message(
                    "agent",
                    "Saved " + str(len(to_save)) + " " + word + " to your inventory:\n" + "\n".join(lines),
                    can_undo=True,
                )
            )
            st.session_state.pending_items = None
            st.rerun()


def add_reminder():
    """Add a "Heads up" bubble to the chat when something expires soon.
    It's only added again when a different item or date starts expiring,
    so renaming an item or changing how many you have doesn't repeat it."""
    try:
        rows = expiring_items(REMINDER_DAYS)
    except (sqlite3.Error, OSError):
        return
    if not rows:
        st.session_state.last_reminder = None  # nothing expiring now, so a later one shows again

        return

    # What is expiring: each date and how many are due then (names and ids are left out,
    # so renaming an item doesn't count as a new reminder)
    expiring = sorted((row["expires_on"], row["due"]) for row in rows)

    if st.session_state.get("last_reminder") == expiring:
        return
    st.session_state.last_reminder = expiring

    text = "; ".join(
        # Say how much is due when only part of the stock is
        row["display_name"]
        + (" ({:g} of {:g})".format(row["due"], row["quantity"])
           if row["due"] < row["quantity"] else "")
        + " " + expiry_text(row["expires_on"])
        for row in rows
    )
    st.session_state.messages.append(new_message("reminder", text))


# Remember the conversation and any receipt waiting to be reviewed
# (Streamlit reruns this file every time you click something,
# so we save these to keep them.)
if "messages" not in st.session_state:
    st.session_state.messages = [new_message("agent", WELCOME)]
if "pending_items" not in st.session_state:
    st.session_state.pending_items = None
if "review_number" not in st.session_state:
    st.session_state.review_number = 0

# A change made in the My inventory pop-up shows up in the chat, with Undo
inventory_message = st.session_state.pop("inventory_done", None)
if inventory_message:
    st.session_state.messages.append(new_message("agent", inventory_message, can_undo=True))

# Shortcut buttons pinned right above the message box.
# st.bottom is the area Streamlit keeps at the bottom of the screen.
# Safety net: if it ever doesn't exist, bottom_area is None and the
# buttons are shown inside the conversation instead (see the end of this file).
inventory_tapped = False
bottom_area = getattr(st, "bottom", None)
if bottom_area is not None:
    with bottom_area:
        inventory_tapped = show_shortcut_buttons()

# Message bar at the bottom: attach button, message box and send button
message = st.chat_input(
    "Message",
    accept_file=True,
    file_type=["jpg", "jpeg", "png"],
)

# When the user sends something, add it and the agent's reply to the conversation
if message:
    if message.text:
        send_text(message.text)

    for photo in message.files:
        # Show that a photo was sent
        st.session_state.messages.append(new_message("user", "Sent a photo: " + photo.name))

        # A new receipt must not replace one that hasn't been saved yet
        if st.session_state.pending_items:
            st.session_state.messages.append(
                new_message("agent", "Please save or discard the receipt below first, then send the next one.")
            )
            continue

        # Read the receipt
        st.session_state.review_number += 1
        st.session_state.chat_pending = None  # a photo ends any waiting question
        try:
            items = scan_receipt(photo)
        except Exception as exc:
            st.session_state.messages.append(
                new_message("agent", "I couldn't read that receipt. Please try a clearer photo.")
            )
            st.error(f"Receipt scanning failed: {exc}")
            continue
        if not items:
            st.session_state.messages.append(
                new_message("agent", "I couldn't find any groceries. Please try another photo.")
            )
            continue
        for index, item in enumerate(items):
            # Give each item its own ID so its boxes keep the right values
            item["id"] = str(st.session_state.review_number) + "_" + str(index)
        st.session_state.pending_items = items
        st.session_state.receipt_fingerprint = receipt_fingerprint(items)

        st.session_state.messages.append(
            new_message("agent", "Here's what I found on your receipt. Change anything that's wrong, then tap Save.")
        )

# Expiry reminder, shown as a "Heads up" bubble in the chat
add_reminder()

# Undo shows only under the newest change since the user last wrote something
undo_index = None
for index, msg in enumerate(st.session_state.messages):
    if msg["role"] == "user":
        undo_index = None
    elif msg.get("can_undo"):
        undo_index = index

# Show every message as a bubble.
# Before the first message of each day, show a date pill like "Today".
last_date = None
for index, msg in enumerate(st.session_state.messages):
    msg_date = msg.get("date", today())
    if msg_date != last_date:
        day_chip(day_label(msg_date))
        last_date = msg_date

    if msg["role"] == "agent":
        agent_bubble(msg["text"], msg.get("time", ""))
        if index == undo_index:
            st.button("Undo", key="undo_" + str(index), type="tertiary", on_click=undo_change)
    elif msg["role"] == "reminder":
        reminder_bubble(msg["text"], msg.get("time", ""))
    else:
        user_bubble(msg["text"], msg.get("time", ""))

# If a receipt is waiting to be reviewed, show the receipt card under the conversation
if st.session_state.pending_items:
    show_review()

# Safety net: if the pinned area wasn't available, show the buttons here instead
if bottom_area is None:
    inventory_tapped = show_shortcut_buttons()

# Open the My inventory pop-up when its button was tapped
if inventory_tapped:
    inventory_dialog()
