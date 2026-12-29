# Site order intake

A site supervisor sends "6 bags cement" to a central store. The warehouse carries three kinds of cement. A fast match to the wrong grade would create more work than asking one question.

This local prototype turns short material requests into reviewed stock reservations. It handles spelling errors, shows the source line beside each suggestion and exports a pick list for an existing spreadsheet workflow. All sites, requests and stock counts are fictional.

![Reviewing a four-line request with a missing cement grade](preview.png)

## Try it

Use Python 3.12 in a new virtual environment.

~~~sh
python -m pip install -r requirements.txt
python -m uvicorn app:create_app --factory --port 8000
~~~

Open [the warehouse](http://127.0.0.1:8000/) or [API docs](http://127.0.0.1:8000/docs).

1. Start with EY-204. The typo in "elecric tape" should still match. The last line needs clarification. For this exercise assume the supervisor confirms OPC 43. Choose it and reserve stock.
2. Download the CSV. The file contains site, reference, item code, quantity and unit. It omits the original text. Repeating the same request ID and payload cannot reserve the stock twice.
3. Release the reservation to restore inventory. Discard any existing CSV for it. The app blocks new exports for released references. It cannot recall previously downloaded files.
4. Change the ID and try "4 pcs 12mm screws". The catalog contains 12 mm steel bars. Shared dimensions alone cannot justify a substitution.
5. Enter "30 pcs TMT 12mm" and "16 pcs 12mm rod" on separate lines. Each fits individually. Together they exceed the starting stock of 45.

A local Docker build is also provided. Bind only to loopback.

~~~sh
docker build -t site-intake .
docker run --rm -p 127.0.0.1:8000:8000 -v warehouse:/store/state site-intake
~~~

## Why use a small search model?

The [catalog](catalog.csv) has 17 items and a short list of site aliases. A local TF-IDF index is easy to inspect and requires no network call. [matching.py](matching.py) parses quantity and unit separately and ranks eligible names and aliases by cosine similarity. The best alias score represents each product.

A shared dimension can dominate a short description. An early version suggested a steel bar for screws. The revised matcher checks vocabulary coverage with limited spelling tolerance, exact numeric specifications and compatible stock units. Similarity below 0.52 or a lead below 0.14 prompts review. These are heuristics. A human still approves every reservation.

| Same 48 hand-written lines | Correct suggestions / 28 identifiable items | Suggestions on 20 lines requiring review |
|---|---:|---:|
| Word unigrams | 22 | 0 |
| Character n-grams, lengths 3 to 5 | 27 | 0 |

[Cases](cases.csv) include regression examples used during development. These are local checks, not an independent field accuracy estimate. [Results](results.json) show the remaining miss on "reinforcement bars". Confirm that term with a warehouse operator before adding it to the alias list.

## Inventory contract

[app.py](app.py) rechecks every selection on submission. It aggregates duplicate item lines, opens a SQLite write transaction and decrements each balance conditionally. If any item is short, the entire batch rolls back. A unique request reference guards retries. Releases restore quantities once and keep the original record.

The catalog seeds a new database in state/. Treat SKU and unit as immutable after first load. Use a fresh database for a different warehouse. The prototype assumes one inventory owner, one item per line, integer amounts and three demo locations. It has no login, live ERP sync or automatic dispatch. Use synthetic inputs on localhost.

## Verification

~~~sh
python evaluate.py
python -m unittest -v
python -m pip install playwright
python -m playwright install chromium
python browser_test.py
~~~

The browser script uses a temporary database, checks desktop reservation, CSV download and release, and checks mobile rejection of an incompatible item. It also regenerates the screenshot. Set CHROMIUM_PATH for a custom local browser binary.

## First pilot

Confirm the stock unit for each item with the storekeeper. Run previews alongside the existing spreadsheet and have a second person label ambiguous requests. Record overrides, clarification rate, wrong grades and review time on fresh messages. Stop at preview if any unsafe substitution appears. Only enable reservations once the inventory owner confirms which system controls available stock. Keep one export reference per order for downstream deduplication.
