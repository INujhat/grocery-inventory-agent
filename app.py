# The main screen of the Grocery Agent app.

from datetime import date, datetime, timedelta

import streamlit as st

from chat_assistant import handle_message
from ui.styles import agent_bubble, apply_styles, day_chip, show_header, user_bubble

# Page settings
st.set_page_config(page_title="Grocery Agent", layout="centered")

# Use our mood board colors, fonts and bubbles
apply_styles()

# Blue header bar at the top
show_header()

# Welcome message from P3
WELCOME = (
    "Hi! I'm your grocery agent. I'll keep track of what's in your kitchen "
    "so you don't have to. After your next grocery trip, just send me a "
    "photo of your receipt, a photo of your items, or type a quick list, "
    "and I'll update your inventory. You can also ask me anytime, "
    'like "Do I have eggs?"'
)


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


def new_message(role, text):
    """Make a message with its text, time and date."""
    return {"role": role, "text": text, "time": current_time(), "date": today()}


def send_text(text):
    """Add the user's message, ask Rahul's chat assistant, and add its reply."""
    st.session_state.messages.append(new_message("user", text))
    reply = handle_message(text)
    st.session_state.messages.append(new_message("agent", reply["reply"]))


def scan_receipt_tip():
    """Explain how to send a receipt photo."""
    st.session_state.messages.append(new_message("user", "Scan receipt"))
    st.session_state.messages.append(
        new_message("agent", "Tap + below to send a photo of your receipt.")
    )


def show_shortcut_buttons():
    """Show the three shortcut buttons side by side."""
    left, middle, right = st.columns(3)
    left.button("Scan receipt", on_click=scan_receipt_tip, width="stretch")
    middle.button("My inventory", on_click=send_text, args=("List my inventory",), width="stretch")
    right.button("Help", on_click=send_text, args=("help",), width="stretch")


# Remember the conversation
# (Streamlit reruns this file every time you click something,
# so we save the messages to keep them.)
if "messages" not in st.session_state:
    st.session_state.messages = [new_message("agent", WELCOME)]

# Shortcut buttons pinned right above the message box.
# st.bottom is the area Streamlit keeps at the bottom of the screen.
# Safety net: if it ever doesn't exist, bottom_area is None and the
# buttons are shown inside the conversation instead (see the end of this file).
bottom_area = getattr(st, "bottom", None)
if bottom_area is not None:
    with bottom_area:
        show_shortcut_buttons()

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
        # Reading receipts comes later (Nujhat's scanner)
        st.session_state.messages.append(
            new_message("agent", "Got your photo! Reading receipts is coming soon.")
        )

# Show every message as a bubble.
# Before the first message of each day, show a date pill like "Today".
last_date = None
for msg in st.session_state.messages:
    msg_date = msg.get("date", today())
    if msg_date != last_date:
        day_chip(day_label(msg_date))
        last_date = msg_date

    if msg["role"] == "agent":
        agent_bubble(msg["text"], msg.get("time", ""))
    else:
        user_bubble(msg["text"], msg.get("time", ""))

# Safety net: if the pinned area wasn't available, show the buttons here instead
if bottom_area is None:
    show_shortcut_buttons()