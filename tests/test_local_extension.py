import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from shopping_db import add_need, list_needs, remove_need
from ollama_agent import grounded_inventory_summary
from store_optimizer import Need, load_catalog, compare_plans

def test_shopping_persists(tmp_path):
    path=tmp_path/'shopping.db'
    add_need('tomatoes',2,'lb',path)
    add_need('tomatoes',1,'lb',path)
    assert list_needs(path)==[Need('tomatoes',3,'lb')]
    remove_need('tomatoes',path=path)
    assert list_needs(path)==[]

def test_grounded_inventory():
    assert 'empty' in grounded_inventory_summary([], 'Do I have eggs?')
    text=grounded_inventory_summary([{'name':'eggs','quantity':4,'unit':'count'}], 'Do I have eggs?')
    assert 'eggs: 4 count' in text

def test_demo_optimizer():
    offers=load_catalog((Path(__file__).resolve().parents[1]/'store_catalog_DEMO.csv').read_bytes())
    plans=compare_plans([Need('tomatoes',2,'lb'),Need('eggs',1,'dozen')],offers,extra_stop_cost=2)
    assert plans['cheapest'].subtotal>0
    assert len(plans['fewest_stops'].stores) == 1

def test_unavailable_catalog_item():
    offers=load_catalog((Path(__file__).resolve().parents[1]/'store_catalog_DEMO.csv').read_bytes())
    plans=compare_plans([Need('dragonfruit',1,'lb')],offers)
    assert plans['best_with_travel'] is None
