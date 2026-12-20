# PhotoLab Desk

Order-prep tool for **Austriya Photo** (New Jersey, USA), which sells custom photo prints and magnets on Amazon.com using
**Amazon Custom**. It replaces the manual routine of opening each order, downloading the customer's photos, and working
out what to print. Private, internal business tool - all rights reserved.

**Status (v0.1, Dec 2026): Phase 1 works.** Import an Amazon order report and it creates one folder per order with the
customer's photos, a print-operator job ticket, and a worklist sorted by ship-by date. Resizing, printing and shipping
labels are still manual (see [docs/ROADMAP.md](docs/ROADMAP.md)).

## What it does
1. Reads an **order report** downloaded from Seller Central (no restricted Amazon API access needed).
2. Downloads each customer's customization files (cropped template + original photos) from the report's Customized URL.
3. Writes `C:\PhotoLab\Orders\<date>\<OrderID>_<Customer>\` with the images, `job-ticket.html` and `order.json`.
4. Builds `Orders\index.html`, the print operator's worklist: orders grouped by ship-by day with the preview, **total prints**,
   copies per photo, size, finish and printer, plus Printed / Packed ticks, filters and search.
5. Works out counts from the customer's menu choices and the product catalog (`products.csv`): e.g. 2 x "Set of 20" = 40 prints.
6. Flags orders to check first: missing photos, unclear counts, low-quality photos, and orders cancelled on Amazon
   (the last needs the Amazon connection).

## Quick start (Windows)
1. Install Python 3.11+ (tick "Add to PATH") and VS Code with the Python extension.
2. Clone this repo, open the folder in VS Code, then in the terminal:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. Try it without Amazon: `python photolab_desk.py --demo` and open `Demo_Orders\<date>\index.html`.
4. Real use: download an order report (see [docs/OPERATIONS.md](docs/OPERATIONS.md)), then run
   `python photolab_desk.py` (or press Run in VS Code). It offers the newest report in your Downloads folder -
   press Enter to import it. You can also drag a report onto `import_report.bat`.

`config.json` is created on first run (copy `config.example.json` for reference). It is only needed for the optional
Amazon connection and to change folders. **It holds credentials - never commit it.**

## Repo layout
| Path | Purpose |
|---|---|
| `photolab_desk.py` | The whole program (single file) |
| `products.csv` | Product catalog: size, prints per order, finish, printer, notes per SKU |
| `import_report.bat` | Windows launcher - drag a downloaded order report onto it |
| `check_orders.bat` | Windows launcher - checks Amazon for cancelled orders and refreshes the worklist |
| `config.example.json` | Settings template |
| `tests/` | Unit tests: `python -m unittest discover tests` |
| `docs/` | Operations runbook, developer notes, troubleshooting, roadmap |

## Working with Claude Code
See [CLAUDE.md](CLAUDE.md) (instructions), [docs/HANDOVER.md](docs/HANDOVER.md) (status, history, what is verified) and
[docs/PHASE3_PRINT_PIPELINE.md](docs/PHASE3_PRINT_PIPELINE.md) (printing, on hold until the worklist is settled). Permissions are enforced by `.claude/settings.json`.

## Data protection
Order folders and reports contain **customer names, addresses and phone numbers**. They are excluded by `.gitignore`;
keep this repo **private** and never commit them. Delete old order folders regularly (or set `retention_days`).
Amazon's Data Protection Policy applies to buyer data - check its current retention rules.
