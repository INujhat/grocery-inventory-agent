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


# Remember the conversation
# (Streamlit reruns this file every time you click something,
# so we save the messages to keep them.)
if "messages" not in st.session_state:
    st.session_state.messages = [new_message("agent", WELCOME)]

# Message bar at the bottom: attach button, message box and send button
message = st.chat_input(
    "Message",
    accept_file=True,
    file_type=["jpg", "jpeg", "png"],
)

# When the user sends something, add it and the agent's reply to the conversation
if message:
    if message.text:
        # Show what the user typed
        st.session_state.messages.append(new_message("user", message.text))
        # Ask Rahul's chat assistant for a reply
        reply = handle_message(message.text)
        st.session_state.messages.append(new_message("agent", reply["reply"]))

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