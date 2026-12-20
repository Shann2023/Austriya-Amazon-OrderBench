# Daily operation (print operator / owner)

## One-time Seller Central setup
Seller Central > **Orders > Order Reports > Add or remove order report columns**. Turn on:
**Customized URL**, **Customization info**, **Custom page**, **Item extensions data**, **Latest ship date** (gives the
ship-by date on tickets). Save. Columns only appear in reports generated *after* you enable them.

## Each day
1. Seller Central > Orders > Order Reports: generate/download a recent report (7 days is fine).
2. Run `python photolab_desk.py` (or press Run in VS Code, or double-click `import_report.bat`). It offers the newest
   report in Downloads - press Enter to import it, or paste/drag a different file. (`--report "<file>"` skips the question.)
   Orders already imported are skipped, so overlapping reports are safe.
3. Open `C:\PhotoLab\Orders\index.html`: one row per order under a ship-by day header, with total prints, printer and a thumbnail of each item. Work top to bottom. Orders marked **CHECK** have missing data.
4. Open each ticket. Big line = **total prints**, size, printer badge. Below it: how the count was worked out, finish,
   number of photos uploaded. A yellow box is a special instruction from `products.csv`.
   The bordered image is the customer's cropped template; the others are originals. Click an image to open it full size.
5. Print, pack, and buy the shipping label in Seller Central (still manual). The ticket has a ship-to line and an
   "Open in Seller Central" link (screen only, not printed).

## Things to know
- The report also lists shipped/cancelled orders. If `config.json` has Amazon credentials, the program skips orders that
  are no longer unshipped; otherwise check cancelled orders in Seller Central before printing.
- **Customer chooses count** (wallet prints): count the photos in the folder and check the customer's choices on the ticket.
- New SKU? It is appended to `products.csv` automatically with a best guess. Open the file (Excel is fine), correct the row,
  save and close it, then run `python photolab_desk.py --rebuild` to refresh all tickets.
- Delete order folders you no longer need (they hold customer data).
