import json
from unittest.mock import patch
import ollama_agent

class FakeResponse:
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self): return b''

def test_ollama_unavailable_health():
    from urllib.error import URLError
    with patch.object(ollama_agent, 'urlopen', side_effect=URLError('down')):
        state, message = ollama_agent.ollama_status()
    assert state is False
    assert 'unavailable' in message.lower()

def test_grounded_answer_includes_real_inventory_json():
    seen=[]
    class Fake:
        def __enter__(self): return self
        def __exit__(self,*args): pass
    def fake_open(req,timeout):
        seen.append(json.loads(req.data.decode()))
        return Fake()
    with patch.object(ollama_agent,'urlopen',side_effect=fake_open), patch.object(ollama_agent.json,'load',return_value={'message':{'content':'2 eggs are recorded.'}}):
        result=ollama_agent.grounded_llm_answer('Do I have eggs?', [{'name':'eggs','quantity':2,'unit':None,'batches':[]}])
    assert '2 eggs' in result
    assert 'eggs' in seen[0]['messages'][1]['content']
    assert 'quantity' in seen[0]['messages'][1]['content']
