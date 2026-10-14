# Transaction Categorizer

A small FastAPI server that accepts Slovenian bank CSV exports, combines `DOBRO` and `BREME` into `tip` and `znesek`, and uses the OpenAI Responses API to add a `category` column based only on `NAMEN`.

The classifier uses `gpt-6-luna` with low reasoning by default. Category definitions and examples guide classification, and `Unknown` is always available for ambiguous descriptions.

After each download, the browser displays API calls, input and output tokens, reasoning tokens, OpenAI prompt-cache tokens, local application-cache hits, and estimated USD cost. The token counts come from the Responses API. Cost is calculated from configured rates and is an estimate; the OpenAI billing dashboard is authoritative.

## Privacy boundary

The AI request contains only:

- an opaque, batch-local ID;
- the text from `NAMEN`;
- the user-supplied list of allowed categories.
- category definitions and examples.

Dates, amounts, account numbers, counterparties, balances, and all other CSV fields are not sent to the AI API. API response storage is disabled with `store=False`.

## Run locally

The frontend uses React, TypeScript, Vite, Tailwind CSS v4, and shadcn/ui preset `b1tempqpk` (Base UI Luma, cyan theme, Instrument Sans, Phosphor icons). Node.js 22.12+ is required; Node.js 24 is recommended.

Build the frontend before serving it through FastAPI:

```bash
cd frontend
npm ci
npm run build
cd ..
```


```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# Create .env with OPENAI_API_KEY set to your key.
uvicorn app.main:app --reload
```

The application loads `.env` automatically at startup. A value already exported in the process environment takes precedence over the corresponding `.env` value. The `.env` file is excluded from Git.

Open <http://127.0.0.1:8000>, choose a CSV, expand the category taxonomy if you want to edit it, and download the result. FastAPI serves `frontend/dist/index.html` and the generated `/assets` files. Rebuild after frontend changes.

For frontend development, keep FastAPI running on port 8000 and start Vite in a second terminal:

```bash
cd frontend
npm run dev
```

Open the URL printed by Vite (normally <http://localhost:5173>). Vite proxies `/api` and `/health` to FastAPI; no CORS configuration is needed. The Vite development server works without a production build.

The preset is recorded in `frontend/components.json` and `frontend/src/index.css`. Add matching components with `npx shadcn@latest add <component>` from `frontend/`.

## Persistent category memory

The application stores category memory in `data/category_cache.sqlite3` by default:

- Exact descriptions are deduplicated before an API request.
- AI results are reused only when the complete taxonomy, definitions, and examples match.
- Human-confirmed mappings take priority over AI results and remain valid across taxonomy changes when their category still exists.
- Matching ignores case, Unicode presentation differences, and repeated whitespace.

The **Review transaction tags** table displays NAMEN, Type, Recipient, and Select tag. Each row represents one normalized NAMEN + direction + recipient combination. Type comes from `tip` (`breme` means expense, `dobro` means income). Recipient comes from `UDELEŽENEC - NAZIV` or `recipient` and represents the sender for income. Missing context displays a dash.

The **Needs review** view starts with the most frequent unresolved groups. **Inconsistent tags** surfaces descriptions whose original tags differ across the selected file's contexts; differences may be legitimate and are retained for comparison. **All tagged** shows every group. File, text, type and tag filters preserve unsaved edits. Use the category dropdown or select groups and apply one category to the selection. Expand a row to see original tags and file/row references. **Skip for now** hides a group for the current page session until refresh; **Leave Unknown / reviewed** records an explicit reviewed decision.

Use the single **Save changes** button to save a batch atomically. A revision conflict or validation error saves none of the batch. **Undo last save** restores the previous exact rules unless newer edits would be overwritten. Exact rules apply to matching future transactions and take precedence over existing NAMEN-only mappings, which are preserved during migration. Editing a group never changes its recipient or direction. The legacy `/api/cache/categories` endpoints remain available for broad description mappings.

To import reviewed choices, use **Confirm reviewed categories**. CSVs containing direction/recipient context create exact rules, including distinct tags for the same NAMEN in different contexts. Files with only NAMEN/category retain the previous broad-mapping behavior.

**Recategorize using the current cache** accepts new bank exports and prior categorized files, uses the same resolver as new categorization, reports changed and Unknown rows, and makes no OpenAI call. Missing mappings become Unknown. During AI categorization, only uncovered descriptions are sent; transaction context remains local.

The application records file hashes, source filenames, row numbers, original NAMEN/recipient/tag values, and exact group IDs. Identical file uploads do not inflate transaction counts; different exports may overlap, so the review screen selects one file by default. The complete original CSV is not retained. Re-upload it to download updated tags.

On first use, the review migration creates a SQLite backup named `category_cache.sqlite3.pre-review-v1.bak` beside the configured database. Existing confirmed and AI mappings remain intact. The new tables hold observations, exact rules, revisions and Undo history. The supplied reviewed file has been imported as observations without overwriting existing choices.

The design's broader matching rules, alias suggestions and transaction-specific exceptions are later phases. The first implementation provides exact group decisions, batch review and Undo.

Set `CACHE_DB_PATH` to move the SQLite database.

The built-in cost estimator contains standard short-context pricing for `gpt-6-luna`. When selecting another model, configure all four `OPENAI_*_PRICE_PER_MILLION` variables shown in `.env.example`.

You can also call the API directly:

```bash
curl -X POST http://127.0.0.1:8000/api/categorize \
  -F 'file=@bank-export.csv' \
  -F 'categories=["Groceries","Cafés / bars","Bank fees","Income","Unknown"]' \
  --output categorized.csv
```

## CSV behavior

- Accepts UTF-8 (with or without BOM) and Windows-1250.
- Expects semicolon delimiters and the columns `DOBRO`, `BREME`, and `NAMEN` (case-insensitive).
- Requires exactly one of `DOBRO` or `BREME` on every row.
- Keeps the original decimal-comma amount spelling.
- Returns a UTF-8 BOM, semicolon-delimited CSV for spreadsheet compatibility.
- Rejects uploads larger than 10 MB.
- Automatically includes `Unknown` if it is omitted from the submitted taxonomy.

## Tests

The core transformation and AI data boundary use Python's standard test runner:

```bash
python3 -m unittest discover -s tests -v
```

Frontend checks:

```bash
cd frontend
npm run build
npm run lint
npm test
npx playwright install chromium
npm run test:e2e
```

Browser tests use synthetic CSVs and mocked API responses, covering review drafts, atomic saves, conflicts, Undo, CSV uploads and downloads, and mobile layout without changing the local database or making AI calls.
