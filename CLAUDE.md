# Austriya Amazon OrderBench - guide for Claude Code

Internal tool for **Austriya Photo** (New Jersey, USA; sells custom photo prints and magnets on Amazon.com via Amazon Custom).
It turns a downloaded Amazon order report into one folder per order (customer photos + print-operator job ticket) and a
master list sorted by ship-by date. Single Python file: `photolab_desk.py`. Read `docs/HANDOVER.md` first, then
`docs/DEVELOPER.md`.

## The owner
Runs the business, is **not a developer**, works on **Windows (PowerShell) in VS Code**. Explain in plain language, give exact
commands, and ask before making product decisions (print sizes, printer settings, what the operator sees).

## Working agreement
- You may edit files freely. **Ask before `git commit` and before `git push`** (the settings file enforces this). Show `git status`/`git diff` summary first, propose a commit message, keep commits small.
- Run `python -m unittest discover tests` before proposing a commit. Add tests for new logic. Update `docs/` when behaviour changes.
- Never commit `config.json`, order folders, order reports (`*.txt` named by number) or anything with customer data. `.gitignore` covers these; never use `git add -f`.
- `products.csv` is edited by the owner. Never overwrite or reorder it; only add rows or ask first.
- Ask before adding dependencies (current: `requests`, `pillow`, `tzdata`). Phase 3 will likely need `pyvips` - ask first.

## Customer data - important
Real orders live **outside this repo** (`C:\PhotoLab\Orders`, reports in `Downloads`) and contain customers' names, addresses and
phone numbers. Do not read, open, list, paste or summarise them (settings deny it too). Use `python photolab_desk.py --demo`
and synthetic fixtures. If you need a real example, ask the owner for a redacted one. Log lines and folder names include
customer names - don't paste them into chat or commits.

## Commands (PowerShell, from the repo folder, venv active)
```
python -m venv .venv ; .venv\Scripts\activate ; pip install -r requirements.txt
python photolab_desk.py --demo            # fake order, safe
python -m unittest discover tests         # tests
python photolab_desk.py                   # asks for an order report (owner runs this with real data)
python photolab_desk.py --rebuild         # re-make tickets/index from saved orders (owner runs)
python photolab_desk.py --check           # ask Amazon for cancelled orders, then rebuild (owner runs)
```

## Code map (`photolab_desk.py`)
`run_report` -> `read_report` / `build_orders` -> `process_order` -> `extract` (downloads + unpacks customization files) ->
`ticket_html`, `build_index`. Product logic: `product_info` / `job_line` + `products.csv` (size, prints per unit, finish, printer).
2x3 mini prints (branch `mini-sheets`): `mini_cells` / `buyer_crop` rebuild the customer's crop from Amazon's `buyerPlacement`,
`make_sheets` puts four on a 4x6 sheet, `bars_tip` flags black bars. `ship_by` = Amazon deadline in Pacific time. State in `state.json` inside the Orders folder.

## Conventions
Python 3, plain functions, stdlib + requests + Pillow. Use `pathlib`; the owner's machine is Windows (backslashes, files can be locked by Excel).
HTML is built with `%` formatting (avoid nested-quote f-strings). Keep the ticket/index simple: they are printed/read by a print operator.

## Gotchas already learned
- Amazon's API will not give this app customer details or photos (restricted roles not approved). That is why the **order report** route exists. `--poll` mode exists but cannot download photos. Orders API v0 is removed 2027-03-27 (only `buyer_info_v0` uses it).
- Report column names are matched after normalising (`Ship address 1` -> `shipaddress1`).
- The preview image is never a photo to print or count. `split_images` finds it from the JSON; file-name hints (`TEMPLATE_HINTS`) alone failed on a real order.
- Amazon sometimes lists many line items per order; the index is one row per order.

## Current status
Phase 1 (report import, tickets, catalog) and the operator worklist are built, but **not yet installed on the lab PC**. The owner wants
the download and worklist perfected first. **Phase 3 (sending prints to the Noritsu and Canon) is on hold until the owner says so**;
then read `docs/PHASE3_PRINT_PIPELINE.md` and ask its "Questions to ask first" before writing code. Open items: `docs/ROADMAP.md`.
