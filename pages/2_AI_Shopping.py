"""Local LLM + shopping companion to the original Grocery Inventory Agent.
Run `streamlit run app.py` from the merged project; select AI Shopping in sidebar.
"""
from __future__ import annotations
import csv
import io
import os
from pathlib import Path
import sys

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import inventory
import shopping_db
from ollama_agent import classify, grounded_inventory_summary, grounded_llm_answer, ollama_status, OllamaUnavailable
from store_optimizer import Need, compare_plans, load_catalog, remove_owned_stock

st.set_page_config(page_title='Grocery Agent · AI Lab', page_icon='🛒', layout='wide')
st.markdown('''<style>
[data-testid="stAppViewContainer"] {background:#FCF8F6;}
.block-container {max-width:1200px;padding-top:2rem;}
h1,h2,h3 {letter-spacing:-.035em;}
[data-testid="stSidebar"] {background:#F9EFF3;}
div.stButton>button[kind="primary"] {background:#B45E79;border-color:#B45E79;}
[data-testid="stChatMessage"] {border-radius:14px;}
</style>''', unsafe_allow_html=True)
st.title('Grocery Agent · AI Lab')
st.caption('Your CS415 grocery app, extended with a local LLM and a store-aware shopping planner.')
st.warning('Jewel-Osco / ALDI catalog contains FICTIONAL demonstration prices, not live prices or verified store availability.')

if 'ai_history' not in st.session_state:
    st.session_state.ai_history = []
if 'ai_pending' not in st.session_state:
    st.session_state.ai_pending = None

with st.sidebar:
    st.subheader('Local AI settings')
    model = st.text_input('Ollama model', value=os.getenv('GROCERY_LOCAL_MODEL', 'llama3.2:3b'))
    st.caption('Install Ollama and run `ollama pull llama3.2:3b`. No cloud API key required.')
    st.markdown('**Original app** → choose **app** in navigation for receipt OCR, inventory, expiry and Undo.')
    connected, health = ollama_status(model)
    if connected:
        st.success(health)
    else:
        st.error(health)
    if st.button('Recheck Ollama connection'):
        st.rerun()
    st.divider()
    st.subheader('Store data')
    uploaded_catalog = st.file_uploader('Store-price CSV', type=['csv'], help='Upload a legal, verified price/availability CSV')
    st.caption('Bundled data is illustrative. The app never claims it is live.')

try:
    offers = load_catalog(uploaded_catalog.getvalue() if uploaded_catalog else (ROOT / 'store_catalog_DEMO.csv').read_bytes())
except (ValueError, OSError) as e:
    st.error(f'Invalid store catalog: {e}')
    st.stop()

def answer(message: str):
    # The LLM interprets intent; actual data read/write and price arithmetic are deterministic.
    try:
        command = classify(message, st.session_state.ai_history[-6:], model=model)
    except OllamaUnavailable as exc:
        return f'Local AI unavailable. Start Ollama and download the selected model. Details: {exc}'
    kind = command['intent']
    if kind == 'inventory_question':
        actual = inventory.list_items()
        # Keep a deterministic inventory view as a verifiable reference even if the model paraphrases it.
        factual = grounded_inventory_summary(actual, message)
        try:
            llm_text = grounded_llm_answer(message, actual, model=model)
        except OllamaUnavailable:
            return factual + '\n\n(Local AI explanation unavailable; the quantities above came from SQLite.)'
        return llm_text + '\n\n---\n**Inventory records from SQLite**\n' + factual
    if kind == 'inventory_change':
        st.session_state.ai_pending = {'command': command['inventory_command'], 'source': message}
        return f"Proposed inventory action: **{command['inventory_command']}**\n\nReview this carefully and click **Confirm inventory action** below to execute with the original app's existing rules."
    if kind == 'shopping_add':
        shopping_db.add_need(command['item'], command['quantity'], command.get('unit') or '')
        return f"Added {command['quantity']:g} {command.get('unit') or 'units'} of {command['item']} to your saved shopping list."
    if kind == 'shopping_remove':
        shopping_db.remove_need(command['item'])
        return f"Removed {command['item']} from your shopping list."
    if kind == 'shopping_compare':
        return 'I can compare the stores from the shopping plan below using recorded product prices. No live availability is implied.'
    if kind == 'shopping_view':
        needs = shopping_db.list_needs()
        return '\n'.join(f'• {x.item}: {x.quantity:g} {x.unit}' for x in needs) if needs else 'Your shopping list is empty.'
    return str(command.get('reply') or 'I can help with inventory, shopping-list changes, and store comparisons.')

left, right = st.columns([1.25, 1])
with left:
    st.subheader('Chat with your local LLM')
    st.caption('Llama 3.2 interprets your requests. Existing Python functions handle stock and comparisons.')
    for msg in st.session_state.ai_history:
        with st.chat_message(msg['role']):
            st.markdown(msg['content'])
    prompt = st.chat_input('e.g. Add 2 lb of tomatoes to my shopping list')
    if prompt:
        st.session_state.ai_history.append({'role': 'user', 'content': prompt})
        try:
            reply = answer(prompt)
        except Exception as exc:
            reply = 'I could not finish that request. No inventory changes were made. (' + type(exc).__name__ + ')'
        st.session_state.ai_history.append({'role': 'assistant', 'content': reply})
        st.rerun()
    if st.session_state.ai_pending:
        proposal = st.session_state.ai_pending
        st.warning(f"Inventory change awaiting approval: {proposal['command']}")
        yes, no = st.columns(2)
        if yes.button('Confirm inventory action', type='primary'):
            from chat_assistant import handle_message
            result = handle_message(proposal['command'])
            st.session_state.ai_pending = None
            st.session_state.ai_history.append({'role': 'assistant', 'content': str(result.get('reply', 'Processed.'))})
            st.rerun()
        if no.button('Cancel action'):
            st.session_state.ai_pending = None
            st.rerun()
    st.caption('The model cannot directly edit SQLite. Inventory changes go through the original rule-based validator after explicit approval.')

with right:
    st.subheader('Your saved inventory · SQLite')
    try:
        current = inventory.list_items()
        if current:
            st.dataframe([{'item':x.get('name'), 'quantity':x.get('quantity'), 'unit':x.get('unit') or ''} for x in current], use_container_width=True, hide_index=True)
        else:
            st.write('No inventory yet. Use the original **app** page to scan a receipt.')
    except Exception as exc:
        st.error(f'Inventory unavailable: {type(exc).__name__}')
        current = []
    st.subheader('Shopping list')
    with st.form('need_form'):
        item = st.text_input('Item', placeholder='tomatoes')
        qty = st.number_input('Quantity', min_value=0.5, max_value=100.0, value=1.0, step=0.5)
        unit = st.text_input('Unit', value='lb')
        submitted = st.form_submit_button('Add to shopping list')
    if submitted:
        try:
            shopping_db.add_need(item, qty, unit)
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))
    for need in shopping_db.list_needs():
        a, b = st.columns([5, 1])
        a.write(f'{need.item}: {need.quantity:g} {need.unit}')
        if b.button('✕', key=f'rm_{need.item}_{need.unit}'):
            shopping_db.remove_need(need.item, need.unit)
            st.rerun()
    subtract = st.checkbox('Subtract groceries already owned (exact name + unit only)', value=False)
    stop_cost = st.number_input('Estimated cost of an additional store visit ($)', min_value=0.0, max_value=100.0, value=2.0, step=0.5)
    needs = shopping_db.list_needs()
    if subtract:
        needs = remove_owned_stock(needs, current)
    results = compare_plans(needs, offers, extra_stop_cost=stop_cost)
    if not needs:
        st.info('Add shopping items to see store comparisons.')
    elif results['best_with_travel'] is None:
        st.warning('Not all items are available from the provided catalog. Unmatched: ' + ', '.join(f'{n.item} ({n.unit})' for n in results['unavailable']))
    else:
        for label, key in [('Cheapest basket', 'cheapest'), ('Fewest stops', 'fewest_stops'), ('Best including extra stop cost', 'best_with_travel')]:
            plan = results[key]
            st.markdown(f'**{label}: ${plan.subtotal:.2f}** · {len(plan.stores)} store(s) · effective cost ${plan.effective_cost:.2f}')
        best = results['best_with_travel']
        st.dataframe([{'Store':p.store, 'Item':p.item, 'Packages':p.packages, 'Package unit':p.unit, 'Subtotal':p.total_price, 'Data source':p.price_source} for p in best.purchases], use_container_width=True, hide_index=True)
        buf = io.StringIO(); w = csv.writer(buf)
        w.writerow(['store','item','packages','unit','subtotal','price_source','checked_at'])
        for p in best.purchases:
            w.writerow([p.store,p.item,p.packages,p.unit,p.total_price,p.price_source,p.checked_at])
        st.download_button('Download store-by-store list', data=buf.getvalue(), file_name='shopping_plan.csv', mime='text/csv')
    st.caption('Package rounding and availability are handled by deterministic Python code, not model-generated prices.')
