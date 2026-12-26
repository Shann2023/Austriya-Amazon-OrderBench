# Austriya Amazon OrderBench

Order-prep tool for **Austriya Photo** (New Jersey, USA), which sells custom photo prints and magnets on Amazon.com through
**Amazon Custom**. It replaces opening each order by hand, downloading the customer's photos and working out what to print.
Private, internal business tool - all rights reserved.

**Status (Dec 2026):** download, worklist, job tickets and the "To print" folder work on the owner's PC; not yet installed in
the lab. Printing to the Noritsu / Canon and buying shipping labels are still manual (see [docs/ROADMAP.md](docs/ROADMAP.md)).

## How it works
1. **Import an order report** downloaded from Seller Central (one file a day; Amazon will not give this app photos or
   addresses directly). Orders already imported are skipped, so overlapping reports are safe.
2. For each unshipped order it downloads the customer's photos and choices and writes
   `Orders\<date>\<OrderID>_<Customer>\` with the images, `job-ticket.html` and `order.json`.
3. It works out what to print from the customer's menu choices and the product sheet `products.csv`
   (e.g. 2 x "Set of 20" = 40 prints; 8 prints from 4 photos = 2 copies each). It never guesses: unclear orders are flagged.
4. It builds the worklist `Orders\index.html` and copies the photos into `Orders\To print\`.
5. With Amazon credentials it checks Amazon on every import and, if set up, every 15 minutes: shipped orders finish by
   themselves, cancelled ones turn red, and new orders not imported yet are listed at the top.

## For the print operator
**Worklist** (`Orders\index.html`, open in Chrome or Edge; press F5 to refresh)
- Orders grouped by ship-by day: **LATE**, **TODAY**, **TOMORROW**, later days.
- Each order: preview (orange frame - how the customer cropped it, not a photo to print), total prints, copies per photo,
  size, finish, printer, and a **shipping panel** (ship by, service - red if faster than Standard, deliver by, full address).
- Tick **Printed** per item and **Packed** per order. **Put back to To do** reopens a finished order (e.g. a reprint).
- The row of numbers at the top is the dashboard; click one to see those orders: To print (orders and prints), one per printer,
  Ready to pack, **Needs checking** (missing photos, unclear counts, very low-quality photos, retouch requests), Cancelled,
  Finished, All. Search is next to it.
- **Group by Print job** puts the same cards under printer + size + finish, to print the same paper together.
- Notes on a card: red **DO NOT PRINT YET** (ticking Printed asks first), orange **CHECK**, yellow tips.
- Buttons: **Open in Seller Central** to double-check an order, **Print Label** to buy the label there.
- Ticks are saved in that browser on that PC only.

**Job ticket** (click an order): everything above in large print, every photo, the customer's choices, and the **full
address and delivery note** - kept for reprints after Seller Central stops showing the address. **Go back to orders** returns
to the same place on the worklist.

**To print folder**: one folder per order under each printer, ready to open in the printer software:
`Noritsu\3.5x2.5 Glossy - Customer - 113-...\2 copies of 3.5x2.5 Glossy - photo 2 of 4.jpg`.
Orders that need a look go under `CHECK FIRST`. Photos are not cropped - follow the preview. Exception: 2x3 mini prints
come as ready-cropped 4x6 sheets, four per sheet, to cut by hand. Delete or move a folder once
printed; it will not come back. Shipped and cancelled orders are removed automatically.

## Install on a lab computer (no Python needed)
1. On the owner's PC, double-click `build_app.bat`. It makes `dist\Austriya Amazon OrderBench.zip` (the program as a Windows app).
2. Copy the zip to the lab computer (USB stick or Google Drive) and unzip it, e.g. to `C:\PhotoLab\Austriya Amazon OrderBench`.
3. Copy the owner's `config.json` (Amazon keys) into that folder - separately, never by email or GitHub.
4. Double-click **Setup** in that folder and type the shared orders folder (e.g. `\\LAB-PC\Orders`). It adds two desktop
   icons and turns on the 15-minute Amazon check. Windows may say "Windows protected your PC" the first time: **More info > Run anyway**.

Every morning: download the order report and **drag it onto the "Austriya Amazon OrderBench - drop report here" icon**. The worklist opens
when the import is done; the **Orders to print** icon opens it any time. To update the app, rebuild and unzip the new folder
over the old one (orders and ticks are kept).

## Setup for development (Windows)
1. Install Python 3.11+ (tick "Add to PATH"). Clone this repo, then in its folder:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Try it with fake orders: `python photolab_desk.py --demo`, then open `Demo_Orders\index.html`.
3. In Seller Central turn on the extra report columns listed in [docs/OPERATIONS.md](docs/OPERATIONS.md).
4. Optional Amazon connection (shipped/cancelled/new-order checks): fill in `config.json` (created on first run; see
   `config.example.json`). **It holds credentials - never commit or share it.**
5. Double-click `setup.bat` once: it asks where orders go, adds the desktop icons and checks Amazon every 15 minutes,
   and makes the worklist's **Check Amazon now** button and the ticket's **Open folder** button work.

## Daily use
| Do | How |
|---|---|
| Import today's orders | Download an order report, then `python photolab_desk.py` (offers the newest report in Downloads - press Enter), or drag the report onto `import_report.bat` |
| Check Amazon now | Press **Check Amazon now** on the worklist (needs Setup run once). The page reloads itself. Or double-click `check_orders.bat` |
| After editing `products.csv` | Save and close Excel, then `python photolab_desk.py --rebuild` |
| Something looks wrong | See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md); details are in `photolab.log` |

## Files
| Path | Purpose |
|---|---|
| `photolab_desk.py` | The whole program (one file) |
| `products.csv` | Product sheet per SKU: size, prints per order (number or `choose`), finish, printer, note (`CHECK...` sends orders to Needs checking) |
| `import_report.bat`, `run.bat` | Import a report (drag onto it / asks for one) |
| `check_orders.bat` | Check Amazon now |
| `setup.bat` | One-time setup per computer: orders folder, desktop icons, 15-minute Amazon check |
| `build_app.bat` | Makes the Windows app zip for the lab (installs PyInstaller in `.venv` on first use) |
| `config.example.json` | Settings template (`output_dir`, `retention_days`, Amazon keys) |
| `tests/` | `python -m unittest discover tests` |
| `docs/` | [Operations](docs/OPERATIONS.md), [developer notes](docs/DEVELOPER.md), [troubleshooting](docs/TROUBLESHOOTING.md), [roadmap](docs/ROADMAP.md), [handover](docs/HANDOVER.md) |

## Data protection
Order folders, the To print folder, reports and `photolab.log` contain **customer names and addresses**. `.gitignore`
keeps them out of this repo; keep the repo **private** and never commit them. On the lab network, share only the Orders
folder - never the program folder (it holds `config.json`). Old orders are kept until deleted (`retention_days` is 0);
check how long Amazon's Data Protection Policy allows buyer data to be kept and set `retention_days` to match.

## Working with Claude Code
See [AGENTS.md](AGENTS.md) first (full onboarding for an AI assistant: tools, install, Amazon keys, rules), then
[CLAUDE.md](CLAUDE.md) (instructions) and [docs/HANDOVER.md](docs/HANDOVER.md) (status and what is verified).
Permissions are enforced by `.claude/settings.json`.
