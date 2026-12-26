# AGENTS.md - start here if you are an AI assistant new to this project

This file is written for an AI coding assistant (and the person working with it) that has never seen this project.
It tells you what the project is, what a computer needs to run it, how to install it, how the Amazon keys work, and the
rules you must follow. The human-facing overview is [README.md](README.md).

## 1. What this is

**Austriya Amazon OrderBench** is an internal tool for **Austriya Photo** (New Jersey, USA), which sells custom photo
prints and magnets on Amazon.com through **Amazon Custom**. It was called "PhotoLab Desk" before; the main file
(`photolab_desk.py`), the GitHub repo (`photolab-desk`) and some folder names still carry the old name. That is intended.

What it does, in order:

1. The operator downloads an **order report** from Seller Central and imports it.
2. For each unshipped order the tool downloads the customer's photos and choices into
   `Orders\<ship date>\<OrderID>_<Customer>\` (`order.json`, images, `job-ticket.html`).
3. It works out what to print (count, size, finish, printer) from the customer's choices and `products.csv`.
   It never guesses: unclear orders are flagged for a person to check.
4. It builds the operator's worklist `Orders\index.html` and copies print-ready files into `Orders\To print\`.
5. With Amazon keys it also asks Amazon which orders were shipped, cancelled or are new.

Printing itself (Noritsu QSS Green III, Canon imagePROGRAF PRO-4600) and buying shipping labels are still done by hand.
**Print automation is on hold until the owner says so.**

## 2. The owner and how to work with them

- The owner runs the business and is **not a developer**. They use Windows, PowerShell and VS Code.
- Explain in plain language. Give exact commands. Ask before product decisions (what the operator sees, print sizes,
  file names, printer rules).
- The owner wants a polished tool with **no bloat**: one Python file, plain HTML and JavaScript, no frameworks.
  Do not propose React, a database, a web server or a rewrite.
- **Ask before `git commit` and before `git push`.** Show what changed first and propose a commit message.

## 3. What a computer needs

| Need | Why | Notes |
|---|---|---|
| Windows 10 or 11 | The `.bat` files, scheduled task, Explorer and registry link are Windows-only | The lab's Noritsu PC is Windows 11 with Chrome |
| Chrome or Edge | The worklist and tickets are local HTML pages | Ticks are saved in that browser on that PC only |
| Git | To clone and update the code | Not needed on a PC that only uses the built app (section 5B) |
| Python 3.11 or newer | Runs the tool | The owner's PC has 3.14. Tick "Add to PATH" when installing. Not needed for the built app |
| Access to the private GitHub repo `Shann2023/photolab-desk` | The code | Ask the owner for access |
| `config.json` with the Amazon keys | Shipped / cancelled / new-order checks | Optional for importing reports; see section 6 |
| VS Code | Optional | The owner's editor; `.vscode/launch.json` has run buttons |

Python packages (in `requirements.txt`): `requests`, `pillow`, `tzdata`. Ask the owner before adding any other.
PyInstaller is used only to build the app on the `lab-installer` branch; it is installed by `build_app.bat`.

## 4. Branches

| Branch | What it is |
|---|---|
| `main` | The working version. All features. Run from source with Python. |
| `lab-installer` | `main` plus the Windows app build: `build_app.bat`, `setup.bat`, `--setup`. `auto_check_setup.bat` does not exist here; Setup replaces it. |

Rule from the owner: keep `lab-installer` up to date by merging `main` **into** it. **Do not merge `lab-installer` into
`main` until the owner says so.** Rebuild the app only when asked.

The scheduled Amazon check, the desktop icon and the page buttons on a PC run **whatever branch is checked out** in the
repo folder. Leave the folder on `main` when you finish.

## 5. Installing on another PC

There are two ways. Pick one per PC; do not run both against the same Orders folder.

### 5A. From source (a PC where someone will also change the code)

```powershell
git clone https://github.com/Shann2023/photolab-desk.git C:\Photolab\photolab-desk-repo
cd C:\Photolab\photolab-desk-repo
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python photolab_desk.py --demo          # fake orders, no Amazon needed
python -m unittest discover tests       # all tests should pass
```

Then:

1. Open `Demo_Orders\index.html` in Chrome to confirm the worklist and tickets look right.
2. Put `config.json` in the repo folder (section 6). Set `output_dir` to where orders should be saved.
3. Double-click `auto_check_setup.bat` once. It registers the 15-minute Amazon check and the `orderbench:` link that the
   **Check Amazon now** and **Open folder** buttons use.
4. Do the one-time Seller Central report setup (section 7).

### 5B. The built app (a lab PC with no Python or Git)

On the owner's PC, on the `lab-installer` branch, run `build_app.bat`. It runs the tests and makes
`dist\Austriya Amazon OrderBench.zip`. The zip never contains `config.json`.

On the lab PC:

1. Unzip the folder somewhere permanent (not Downloads or a temp folder).
2. Copy `config.json` into that folder (section 6).
3. Double-click `Setup.bat`. It asks where orders should be saved (use the folder shared with the printer PCs), adds two
   desktop icons, registers the 15-minute Amazon check and the `orderbench:` link.
4. Do the one-time Seller Central report setup (section 7).

A PC that was set up before 2026-12-25 needs step 3 run again, or the two page buttons do nothing.
The first click of a page button in Chrome may show an "Open Austriya Amazon OrderBench?" prompt.

### Sharing on the lab network

Share only the **Orders** folder. Never share the program folder: it holds `config.json`.

## 6. Amazon keys (`config.json`)

`config.json` is created with defaults on the first run. Template: `config.example.json`.

| Key | Meaning |
|---|---|
| `client_id`, `client_secret` | Login with Amazon (LWA) credentials of the seller's own SP-API app |
| `refresh_token` | Long-lived token from authorizing that app for the seller account |
| `marketplace_id` | `ATVPDKIKX0DER` = Amazon.com (US) |
| `output_dir` | Where orders are saved, e.g. `C:/PhotoLab/Orders` or a shared folder |
| `lookback_days`, `poll_minutes` | Used by the Amazon check and the polling mode |
| `retention_days` | `0` = never delete old orders. Set it to match Amazon's data-retention rules once the owner has checked them |

**Getting the keys onto a new PC:** the same keys work on every PC. The normal way is for the owner to copy their
existing `config.json` to the new PC privately (USB stick or the local network). Never send it through chat, email, a
ticket or git.

**If new keys are ever needed:** they come from the seller's own Amazon account, in Seller Central under the developer
area (Apps and Services > Develop Apps): a private, self-authorized SP-API app gives the client id and secret, and
authorizing it gives the refresh token. Menu names in Seller Central change, so have the owner follow Amazon's current
SP-API "self-authorization" instructions. Only the owner can do this; an AI assistant must not ask for the values.

**What the keys can and cannot do:**
- They can list orders and their status. That is what the shipped / cancelled / new-order checks use.
- They **cannot** fetch customer names, addresses or the photo links. Those are "restricted data" and need restricted
  roles that Amazon has not approved for this account. This is why the daily **order report** import exists. Do not try
  to replace the report with the API unless the owner has those roles.
- Without any keys the tool still imports reports. It just cannot tell which orders are shipped, cancelled or new.

**Rules for an AI assistant:** do not open, print or copy `config.json`. `.claude/settings.json` denies reading it.
Never put the keys in a commit, a log, a test or a message.

## 7. One-time Seller Central report setup

Seller Central > Orders > Order Reports > Add or remove order report columns. Turn on **Customized URL**,
**Customization info**, **Custom page**, **Item extensions data** and **Latest ship date**. The columns only appear in
reports generated after they are turned on. Without Customized URL the tool cannot download any photos.

## 8. Daily use and commands

| Task | How |
|---|---|
| Get a report | **Get order report** on the worklist opens the Seller Central report page |
| Import a report | Drag it onto `import_report.bat` (source) or the desktop icon (app), or `python photolab_desk.py --report "<file>"` |
| Check Amazon | **Check Amazon now** on the worklist, or `check_orders.bat`, or `--check`. Also runs every 15 minutes after setup |
| Rebuild pages | `python photolab_desk.py --rebuild` (after editing `products.csv` or changing the layout) |
| Fake orders | `python photolab_desk.py --demo` writes `Demo_Orders\` |
| Tests | `python -m unittest discover tests` |
| Look at one saved order's data shape | `--inspect ORDER_ID` (hides personal text) |
| Page-button handler | `--link orderbench://check` or `--link orderbench://open/<day>/<order folder>` |

Running with no flag asks for a report (it offers the newest one in Downloads). `--poll` / `--once` is an API polling
mode that cannot download photos without the restricted roles; do not use it.

## 9. Where things live

| Path | What |
|---|---|
| `photolab_desk.py` | The whole program. HTML is built with `%` formatting; page JavaScript and CSS are strings in this file |
| `products.csv` | Product sheet per SKU: size, prints per order (a number or `choose`), finish, printer, note. **The owner edits it. Only add rows; never reorder or overwrite** |
| `tests/test_parsing.py` | All tests |
| `docs/OPERATIONS.md` | Daily operation, for the operator and owner |
| `docs/DEVELOPER.md` | Design decisions and Amazon notes |
| `docs/ROADMAP.md` | Open items and ideas |
| `docs/TROUBLESHOOTING.md` | Symptoms and fixes |
| `docs/HANDOVER.md` | Older status snapshot (2026-12-20); this file is newer where they differ |
| `docs/PHASE3_PRINT_PIPELINE.md` | Notes for print automation. On hold |
| `CLAUDE.md`, `.claude/settings.json` | Instructions and enforced permissions for Claude Code |

Outside the repo, per Orders folder: `index.html` (worklist), `<date>\<order>\` (order folders), `To print\`,
`state.json` (imported orders), `to_print.json` (files already placed, so printed files never come back),
`amazon_status.json` (last Amazon check). `photolab.log` is next to the program.

Main code path: `run_report` > `read_report` / `build_orders` > `process_order` > `extract` > `ticket_html`,
`build_index`, `fill_to_print`. Product logic: `product_info`, `job_line`, `chosen_count`, `finish_of`.
Shared page pieces: `headline`, `item_notes`, `ship_panel`. 2x3 mini prints: `mini_cells`, `buyer_crop`, `make_sheets`.

## 10. Rules that protect customers and the business

- **Customer data:** order folders, the To print folder, order reports (`*.txt` named by a number) and `photolab.log`
  hold names, addresses and photos. They are git-ignored. Never commit them, never use `git add -f`, never paste names
  or addresses into chat, commits or issues. Test with `--demo` and made-up fixtures. Look at real orders only if the
  owner has said you may, read-only.
- **Keep the repo private.**
- **Never guess a print count, size or finish.** If the data is unclear, flag the order (`CHECK` / `DO NOT PRINT YET`).
- **The preview image is never a photo to print.** It only shows how the customer cropped.
- **The `orderbench:` link can be called by any web page.** Its handler (`open_link`) must only start the Amazon check or
  open a saved order's folders. Do not add actions that take a file path or a command from the link.
- Run the tests before proposing a commit. Add a small test for new logic. Update the docs when behaviour changes.

## 11. Owner's decisions already made (do not reopen without asking)

- To print naming: folder `<size finish> - <customer> - <order>`, file
  `<n> copies of <size finish> - photo k of N[ - LOW QUALITY]`.
- Photo quality: warn below 150 dpi (100 for prints over 12 in); hold under `CHECK FIRST` below 100 dpi (60 over 12 in).
- Routing: short side up to 12 in goes to the Noritsu, larger to the Canon. Magnets have no finish.
- 2x3 mini prints are built as 4x6 sheets, four per sheet, edge to edge, borderless, no cut marks, photos of one order
  mixed on a sheet. Only plain mini prints (not Retro Style). A black-bar warning appears on the ticket only.
- **Open folder** on a ticket opens the order's To print folder; the original photos only when that is already cleared.
- Shipped orders count as finished. Cancelled orders are their own list.
- Not built on purpose: a "Print Station" mode and a "verify shipping label" tick.

## 12. Current status (2026-12-25) and what is not verified

Working on the owner's PC with real orders: report import, worklist, tickets, To print folder, Amazon checks, 2x3 sheets,
the three page buttons. The app zip was built from `lab-installer` on 2026-12-25.

Not verified yet:
- Install on the lab PC (Windows 11, Chrome): running Setup from the built app, and the Chrome prompt for the buttons.
- A borderless test print of a 2x3 sheet on the Noritsu, with the cuts measured.
- Whether the Noritsu software shows each To print folder as its own job.
- How long Amazon allows buyer data to be kept (`retention_days` is `0`).
- Orders API v0 is removed on 2027-03-27; only the unused polling fallback `buyer_info_v0` calls it.

## 13. A good first session

1. Read this file, then `CLAUDE.md`, `docs/ROADMAP.md` and `docs/DEVELOPER.md`.
2. Run `python photolab_desk.py --demo` and the tests.
3. Tell the owner where things stand and what you suggest, then wait for their answer before changing anything.
