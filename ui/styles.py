# Colors, fonts, chat bubbles and the receipt card from our mood board.

import html

import streamlit as st

# Colors (all from the mood board)
BACKGROUND = "#FCFCFC"   # clean white (agent bubbles, cards, buttons)
CREAM = "#F3E9E0"        # chat background
SOFT_BLUE = "#9CABB6"    # avatar circle
DEEP_BLUE = "#156082"    # header bar, user bubbles, outlines and buttons
WARM_TAN = "#986C4F"     # items to check
TEXT = "#312D22"         # normal text

# Fonts (free web fonts close to Tenorite and Segoe UI)
HEADER_FONT = "Figtree"
BODY_FONT = "Open Sans"

# Shopping bag icon (decoration only, so screen readers skip it)
BAG_ICON = (
    '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="' + BACKGROUND + '"'
    ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M5 8h14l-1.5 11h-11z"></path>'
    '<path d="M9 8V6a3 3 0 0 1 6 0v2"></path>'
    "</svg>"
)

# Receipt icon for the receipt card title (decoration only)
RECEIPT_ICON = (
    '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="' + DEEP_BLUE + '"'
    ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"></path>'
    '<path d="M9 8h6"></path><path d="M9 12h6"></path>'
    "</svg>"
)


def apply_styles():
    """Apply our colors, fonts and styles to the page."""

    # Load the fonts
    font_link = (
        '<link href="https://fonts.googleapis.com/css2?'
        'family=Figtree:wght@600;700&family=Open+Sans:wght@400;600'
        '&display=swap" rel="stylesheet">'
    )

    # Set the colors, fonts and styles
    style_rules = (
        "<style>"
        # Normal text and background
        "html, body, p, div { font-family: '" + BODY_FONT + "', sans-serif; color: " + TEXT + "; }"
        ".stApp { background-color: " + CREAM + "; }"
        # Hide Streamlit's top bar and reduce the space at the top
        "header[data-testid='stHeader'] { display: none; }"
        ".block-container { padding-top: 1rem !important; }"
        # The blue header bar
        ".chat-header { background-color: " + DEEP_BLUE + "; padding: 14px 16px; border-radius: 12px;"
        " display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }"
        # The circle with the bag icon in the middle
        ".chat-avatar { width: 40px; height: 40px; border-radius: 50%; background-color: " + SOFT_BLUE + ";"
        " display: flex; align-items: center; justify-content: center; }"
        ".chat-title { margin: 0; color: " + BACKGROUND + " !important; font-family: '" + HEADER_FONT + "', sans-serif;"
        " font-weight: 700; font-size: 17px; }"
        ".chat-subtitle { margin: 0; color: #DCE7EE !important; font-size: 12px; }"
        # Date pill (like "Today"), centered
        ".day-row { display: flex; justify-content: center; margin: 8px 0; }"
        ".day-chip { background-color: " + BACKGROUND + "; border-radius: 10px; padding: 4px 10px;"
        " font-size: 12px; color: #5C574B; }"
        # Agent bubbles (clean white, on the left)
        ".bubble-agent { background-color: " + BACKGROUND + "; border-radius: 4px 14px 14px 14px;"
        " padding: 10px 12px; max-width: 80%; margin: 6px 0; line-height: 1.45; }"
        # User bubbles (blue, on the right)
        ".bubble-row-user { display: flex; justify-content: flex-end; }"
        ".bubble-user { background-color: " + DEEP_BLUE + "; border-radius: 14px 4px 14px 14px;"
        " padding: 10px 12px; max-width: 80%; margin: 6px 0; line-height: 1.45; }"
        ".bubble-user, .bubble-user * { color: " + BACKGROUND + " !important; }"
        # Keep line breaks in messages (for replies with more than one line)
        ".bubble-agent, .bubble-user { white-space: pre-line; }"
        # Timestamps (small text in the bottom-right corner of each bubble)
        ".bubble-time { font-size: 11px; text-align: right; margin-top: 4px; color: #5C574B; }"
        ".bubble-user .bubble-time { color: #DCE7EE !important; }"
        # "Please check" note (warm tan)
        ".check-note { background-color: #FBF3EC; border: 1.5px solid " + WARM_TAN + "; border-radius: 8px;"
        " padding: 8px 12px; margin: 6px 0; font-size: 14px; color: #7A5238 !important; }"
        # ----- Receipt card -----
        # The white card with rounded corners and a soft shadow
        ".st-key-receipt_card { background-color: " + BACKGROUND + "; border-radius: 16px; padding: 16px;"
        " box-shadow: 0 6px 20px rgba(49, 45, 34, 0.12); margin: 6px 0; }"
        # Title row: icon, "Your receipt" and the item count
        ".receipt-title { display: flex; align-items: center; gap: 8px; }"
        ".receipt-title-text { font-family: '" + HEADER_FONT + "', sans-serif; font-weight: 700;"
        " font-size: 18px; color: " + DEEP_BLUE + " !important; }"
        ".receipt-count { margin-left: auto; font-size: 13px; color: #5C574B !important; }"
        # Small gray column labels (ITEM, QTY, UNIT)
        ".receipt-label { margin: 0; font-size: 12px; font-weight: 600; letter-spacing: 0.05em;"
        " text-transform: uppercase; color: #5C574B !important; }"
        # Highlighted row for an unsure item (warm tan)
        "[class*='st-key-flag_'] { background-color: #FBF3EC; border: 1.5px solid " + WARM_TAN + ";"
        " border-radius: 10px; padding: 8px; }"
        ".flag-text { margin: 0 0 4px 0 !important; font-size: 13px; font-weight: 600; color: #7A5238 !important; }"
        "[class*='st-key-flag_'] [data-testid='stMarkdownContainer'] { margin-bottom: 0 !important; }"

        # Input boxes in the card: soft rounded borders, deep blue when selected
        ".st-key-receipt_card [data-baseweb='input'] { border: 1px solid #C9D1D7 !important;"
        " border-radius: 8px !important; background-color: white; }"
        ".st-key-receipt_card [data-baseweb='input']:focus-within { border: 2px solid " + DEEP_BLUE + " !important; }"
        # Hide the - / + buttons on the quantity boxes (simpler look)
        "[data-testid='stNumberInputStepUp'], [data-testid='stNumberInputStepDown'] { display: none; }"
        # The remove (x) buttons: no outline, just the icon
        "[class*='st-key-remove_'] button { border: none !important; background-color: transparent !important;"
        " min-height: 40px; }"
        "[class*='st-key-remove_'] button * { color: #5C574B !important; }"
        # ----- Buttons -----
        # Shortcut and outlined buttons: clean white pills with a deep blue outline
        ".stButton button { background-color: " + BACKGROUND + "; border: 1.5px solid " + DEEP_BLUE + ";"
        " border-radius: 22px; min-height: 44px; }"
        ".stButton button p { color: " + DEEP_BLUE + " !important; font-weight: 600; }"
        # Main action buttons (like Save): filled deep blue
        ".stButton button[data-testid='stBaseButton-primary'] { background-color: " + DEEP_BLUE + "; }"
        ".stButton button[data-testid='stBaseButton-primary'] p { color: " + BACKGROUND + " !important; }"
        # ----- Message box -----
        # One clear deep blue outline
        "[data-testid='stChatInput'] { border: 1.5px solid " + DEEP_BLUE + " !important; border-radius: 0.75rem; }"
        # Remove Streamlit's own thin border inside the message box
        "[data-testid='stChatInput'] * { border-color: transparent !important; box-shadow: none !important; }"
        # A soft blue glow when the message box is selected (helps keyboard users)
        "[data-testid='stChatInput']:focus-within { box-shadow: 0 0 0 3px rgba(21, 96, 130, 0.3) !important; }"
        "</style>"
    )

    # Add them to the page
    st.markdown(font_link + style_rules, unsafe_allow_html=True)


def show_header():
    """Show the blue header bar at the top."""
    st.markdown(
        '<div class="chat-header">'
        '<div class="chat-avatar">' + BAG_ICON + "</div>"
        "<div>"
        '<p class="chat-title">Grocery Agent</p>'
        '<p class="chat-subtitle">Your groceries, handled</p>'
        "</div>"
        "</div>",
        unsafe_allow_html=True,
    )


def day_chip(label):
    """Show a small centered date pill, like "Today"."""
    st.markdown(
        '<div class="day-row"><div class="day-chip">' + html.escape(label) + "</div></div>",
        unsafe_allow_html=True,
    )


def agent_bubble(text, time=""):
    """Show a clean white message bubble from the agent on the left, with its time."""
    safe_text = html.escape(text)  # keeps the text from breaking the page
    st.markdown(
        '<div class="bubble-agent">' + safe_text + '<div class="bubble-time">' + time + "</div></div>",
        unsafe_allow_html=True,
    )


def user_bubble(text, time=""):
    """Show a blue message bubble from the user on the right, with its time."""
    safe_text = html.escape(text)  # keeps the text from breaking the page
    st.markdown(
        '<div class="bubble-row-user"><div class="bubble-user">' + safe_text
        + '<div class="bubble-time">' + time + "</div></div></div>",
        unsafe_allow_html=True,
    )


def check_note(text):
    """Show a warm tan note asking the user to check something."""
    st.markdown('<div class="check-note">' + html.escape(text) + "</div>", unsafe_allow_html=True)


def receipt_title(count):
    """Show the receipt card's title row: icon, "Your receipt" and the item count."""
    word = "item" if count == 1 else "items"
    st.markdown(
        '<div class="receipt-title">' + RECEIPT_ICON
        + '<span class="receipt-title-text">Your receipt</span>'
        + '<span class="receipt-count">' + str(count) + " " + word + "</span></div>",
        unsafe_allow_html=True,
    )


def receipt_label(column, text):
    """Show a small gray column label, like ITEM, inside one column."""
    column.markdown('<p class="receipt-label">' + html.escape(text) + "</p>", unsafe_allow_html=True)


def flag_text(text):
    """Show the small warm tan "Please check" message under an unsure item."""
    st.markdown('<p class="flag-text">' + html.escape(text) + "</p>", unsafe_allow_html=True)


def apply_extra_styles():
    """Styles for the reminder, the Undo link and the My inventory pop-up.
    Uses the color names above, plus a few extra shades: light tan backgrounds,
    dark tan text, a light gray divider, gray box borders and gray small text."""
    rules = (
        "<style>"
        # Reminder bubble (warm tan, on the left)
        ".bubble-reminder { background-color: #FBF3EC; border: 1.5px solid " + WARM_TAN + ";"
        " border-radius: 4px 14px 14px 14px; padding: 10px 12px; max-width: 80%; margin: 6px 0;"
        " line-height: 1.45; }"
        ".reminder-title { margin: 0 0 4px 0; font-weight: 600; color: #7A5238 !important; }"
        # Small text buttons, like Undo and Remove: no outline, just underlined text
        ".stButton button[data-testid='stBaseButton-tertiary'] { border: none; background-color: transparent;"
        " min-height: 36px; padding: 0; }"
        ".stButton button[data-testid='stBaseButton-tertiary'] p { text-decoration: underline; }"
        # ----- My inventory pop-up -----
        # Clean white sheet with rounded corners
        "[role='dialog'], [data-testid='stDialog'] [role='dialog'] {"
        " background-color: " + BACKGROUND + " !important; border-radius: 20px !important; }"
        # Titles in the header font and deep blue
        "[role='dialog'] h1, [role='dialog'] h2, [role='dialog'] h3 {"
        " font-family: '" + HEADER_FONT + "', sans-serif !important; color: " + DEEP_BLUE + " !important; }"
        # Boxes you can type in (name, amount, dates): a clear gray border so they look editable,
        # deep blue when selected. The gray has 3:1 contrast, enough to see the outline.
        # The date box is built differently in different Streamlit versions, so it has two rules:
        # the first works on newer versions, the second on 1.50 (and skips newer versions).
        "[role='dialog'] [data-testid='stTextInputRootElement'],"
        " [role='dialog'] [data-testid='stNumberInputContainer'],"
        " [role='dialog'] div:has(> [data-testid='stDateInputFieldsScroller']),"
        " [role='dialog'] div:has(> div > [data-testid='stDateInputField'])"
        ":not(:has([data-testid='stDateInputFieldsScroller'])) {"
        " border: 1px solid #87939C !important; border-radius: 8px !important; background-color: white; }"
        "[role='dialog'] [data-testid='stTextInputRootElement']:focus-within,"
        " [role='dialog'] [data-testid='stNumberInputContainer']:focus-within,"
        " [role='dialog'] div:has(> [data-testid='stDateInputFieldsScroller']):focus-within,"
        " [role='dialog'] div:has(> div > [data-testid='stDateInputField'])"
        ":not(:has([data-testid='stDateInputFieldsScroller'])):focus-within {"
        " border: 2px solid " + DEEP_BLUE + " !important; }"
        # The list: no extra space between rows (the divider lines separate them)
        ".st-key-inventory_list { gap: 0 !important; }"
        # One row: a divider line underneath and a little space
        "[class*='st-key-row_'] { border-bottom: 1px solid #EEF1F3; padding: 8px 0; }"
        "[class*='st-key-row_'] [data-testid='stMarkdownContainer'] p { margin: 0; }"
        # Inside a row: name and expiry on the left, amount on the right
        ".inv-row { display: flex; align-items: center; gap: 10px; }"
        ".inv-left { flex: 1; display: flex; flex-direction: column; align-items: flex-start; gap: 4px; }"
        ".inv-name { font-weight: 600; color: " + TEXT + "; }"
        ".inv-sub { font-size: 12px; color: #5C574B; }"
        ".inv-chip { font-size: 12px; font-weight: 600; color: #7A5238; background-color: #FBF3EC;"
        " border: 1px solid " + WARM_TAN + "; border-radius: 10px; padding: 1px 8px; }"
        ".inv-amount { font-weight: 600; color: " + TEXT + "; }"
        # The small arrow button on the right: no outline, just the arrow
        "[class*='st-key-item_'] button { border: none !important; background-color: transparent !important;"
        " width: 44px; min-height: 44px; border-radius: 22px; padding: 0; }"
        "[class*='st-key-item_'] button * { color: #5C574B !important; }"
        # Hovering the arrow: a small cream circle behind it
        "[class*='st-key-item_'] button:hover { background-color: " + CREAM + " !important; }"
        # Reaching the arrow with the keyboard: a thin deep blue outline, only around the arrow
        "[class*='st-key-item_'] button:focus-visible { outline: 2px solid " + DEEP_BLUE + "; }"
        # Outlined buttons when hovered or selected: stay white, with a soft deep blue ring
        ".stButton button[data-testid='stBaseButton-secondary']:hover,"
        " .stButton button[data-testid='stBaseButton-secondary']:focus-visible,"
        " .stButton button[data-testid='stBaseButton-secondary']:active {"
        " background-color: " + BACKGROUND + " !important; border-color: " + DEEP_BLUE + " !important;"
        " box-shadow: 0 0 0 3px " + DEEP_BLUE + "4D !important; }"
        "</style>"
    )
    st.markdown(rules, unsafe_allow_html=True)


def reminder_bubble(text, time=""):
    """Show a warm tan "Heads up" bubble with an expiry reminder."""
    st.markdown(
        '<div class="bubble-reminder"><p class="reminder-title">Heads up</p>'
        + html.escape(text) + '<div class="bubble-time">' + time + "</div></div>",
        unsafe_allow_html=True,
    )
