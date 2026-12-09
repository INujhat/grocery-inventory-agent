# Grocery Agent AI · Local LLM + Shopping Intelligence

**Independent extension of a collaborative Illinois Institute of Technology CS415 Human–Computer Interaction project.** The original LettuceCompile team built a Streamlit grocery assistant with Tesseract receipt OCR, editable receipt review, persistent SQLite inventory, expiry tracking, a rule-based chat assistant, and Undo. The original class project earned **10/10**.

## My contributions

In the CS415 team project, my individual engineering work focused on receipt OCR parsing, quantities, filtering non-product lines, and regression tests. After the course, I independently developed an **additional local-LLM shopping interface** that interprets natural-language requests, reads **actual saved inventory**, keeps a separate shopping list, and calculates deterministic comparisons across store offers.

## Capabilities and current verification

| Capability | State |
| --- | --- |
| Real receipt scanning, review, SQLite inventory, Undo, expiration logic | Implemented in **original CS415 team app**; not included in this extension repository |
| Llama 3.2 through Ollama, no paid API key | Implemented; runs when model is installed locally |
| LLM-generated grounded inventory explanations | Implemented with factual SQLite source shown alongside model output |
| Shopping list database | Implemented in `shopping_ai.db` |
| Store comparison, package math, missing items, optional extra-stop penalty | Implemented; deterministic Python |
| Prices/stock for Jewel-Osco and ALDI | **Sample fictional catalog only**; real prices must be provided as a checked CSV or an authorized provider |
| Public web app | Not yet; Streamlit/Ollama is local |

The app intentionally avoids presenting speculative store prices as real, and inventory updates require approval then pass through the original assistant's rules. This is an **experimental extension**, not a fully validated production service. Automated unit tests do not establish end-to-end performance on every Mac or receipt.

## Run with the original app on macOS

1. Install Ollama from https://ollama.com/download and run `ollama pull llama3.2:3b`.
2. Create a personal local copy of the [CS415 team project](https://github.com/Rahulm0106/grocery-inventory-agent), preserving author attribution, and remove the remote to avoid modifying the team repo:

   ```bash
   git clone https://github.com/Rahulm0106/grocery-inventory-agent.git grocery-agent-personal
   cd grocery-agent-personal
   git remote remove origin
   ```

3. Copy the **files in this repository** into the local `grocery-agent-personal/` directory, keeping the team's existing source files intact. The `pages/2_AI_Shopping.py` page appears in the sidebar.
4. Start the existing app:

   ```bash
   brew install tesseract
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements-dev.txt -r requirements-scanner.txt
   python -m streamlit run app.py --server.port 8502
   ```

5. Scan and save a real receipt on the **app** page, then select **AI Shopping**. The model will answer using your stored inventory and show the actual SQLite records for checking. Try `What groceries do I have?` and `Add two pounds of tomatoes to my shopping list`.

## Project layout

- `ollama_agent.py`: local HTTP model integration, grounded answers, health check, intent proposals.
- `pages/2_AI_Shopping.py`: enhanced Streamlit interface and inventory/LLM bridge.
- `shopping_db.py`: persistent shopping list in separate SQLite file.
- `store_optimizer.py`: testable price comparison, with stock and package-size safeguards.
- `store_catalog_DEMO.csv`: **fictional** Jewel/ALDI examples.
- `tests/`: unit tests.

## Privacy and attribution

- Keep personal receipt photos, loyalty numbers, inventory database files, and secrets out of GitHub.
- The extension files were independently added to my **existing personal fork** of the original CS415 team repository. The inherited original code belongs to its respective team contributors; these added AI shopping modules are my post-course work.
- LLM inference through Ollama occurs locally; verify which models and services you run before entering sensitive data.

## Next engineering milestones

- Test end-to-end OCR → review → SQLite → LLM → shopping plan using several actual receipts.
- Connect an authorized grocery price feed; retain retailer location, modality, observation timestamp, and package units. Mark unknown or unavailable stock honestly.
- Add integration tests for chat behavior and confirmation flows, and eventually deploy with hosted inference, persistent storage, and authentication.
