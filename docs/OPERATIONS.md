# Daily operation (print operator / owner)

## One-time Seller Central setup
Seller Central > **Orders > Order Reports > Add or remove order report columns**. Turn on:
**Customized URL**, **Customization info**, **Custom page**, **Item extensions data**, **Latest ship date** (gives the
ship-by date on tickets). Save. Columns only appear in reports generated *after* you enable them.

## Each day
1. Seller Central > Orders > Order Reports: generate/download a recent report (7 days is fine). The **Get order report** button on the worklist opens that page.
2. Run `python photolab_desk.py` (or press Run in VS Code, or double-click `import_report.bat`). It offers the newest
   report in Downloads - press Enter to import it, or paste/drag a different file. (`--report "<file>"` skips the question.)
   Orders already imported are skipped, so overlapping reports are safe.
3. Open `C:\PhotoLab\Orders\index.html` in Chrome or Edge. Orders are grouped by ship-by day, most urgent first:
   red **LATE**, then **TODAY**, **TOMORROW** and later days. Click a day at the top to jump to it.
   - Tick **Printed** on each item as it comes off the printer, then **Packed** when the order is packed. Packed unlocks once every item is printed.
   - Finished orders leave the **To print** list the next time the page is opened or a number at the top is clicked. Find them under **Finished**.
     **Put back to To do** on a finished order clears its ticks so it can be redone (also for shipped orders, e.g. a reprint for a lost package).
   - The numbers at the top count the work left; click one to see those orders. Click a printer's number to work one machine at a time
     (click it again to see all). **Needs checking** lists orders with a problem; **Cancelled** lists orders to set aside.
   - **Group by: Print job** shows the same orders under printer + size + finish (e.g. all Noritsu 5x5 Matte), soonest ship-by first,
     with the orders and prints left in each group. **Ship date** switches back. An order with two sizes gets its own group.
   - Red **DO NOT PRINT YET** on an item means photos are missing or the count is unclear: ticking Printed asks you to confirm.
     Orange **CHECK** means look first (low quality, retouch asked). Yellow notes are tips. The full ship-to address is on every card.
   - After importing new orders, refresh the page (F5). Ticks are kept.
   - Click an order number or picture to open its ticket; **Go back to orders** returns to the same place on the worklist.
   - **Shipping panel** (right side of each order and of each ticket): ship-by date, shipping service (red if faster than Standard - buy the matching label),
     deliver-by date and ship-to city. The ticket's panel also has the **full street address** and the customer's **delivery note**, so a lost package
     can be reprinted and resent after Seller Central stops showing the address. **Print Label** opens the order in Seller Central to buy and print the label.
   - **Open in Seller Central** (blue button on every order and ticket): use it whenever something looks off.
   - **LOW QUALITY** means the photo is small for the print size: under 150 dots per inch (100 for prints over 12 in wide). The order is still
     ready to print, and the file name in "To print" ends with `LOW QUALITY`. Under 100 dots per inch (60 over 12 in) the order goes to
     **Needs checking** and `CHECK FIRST` instead.
   - **Automatic Amazon check**: double-click `auto_check_setup.bat` once per computer. Windows then checks Amazon every 15 minutes while the PC
     is on (and soon after it starts), with no window. The worklist reloads itself every 5 minutes; the time of the last check is at the top.
     To stop it: Task Scheduler > `Austriya Amazon OrderBench - check Amazon` > Delete. Problems are written to `photolab.log`.
   - **New orders not imported yet**: each Amazon check (every 15 minutes with the automatic check) lists them in a yellow box at the top.
     Download a new order report and import it to get their photos and details.
   - **Cancelled orders**: every import checks Amazon. To check again before printing, press **Check Amazon now** on the worklist; the page reloads
     itself when the check is done (and every 5 minutes anyway). The button needs `auto_check_setup.bat` run once on the computer. So does **Open folder** on a job ticket, which opens the order's folder in To print - or its original photos once that folder has been cleared (run the file again on computers set up before this button existed).
     Orders Amazon says are **shipped** count as finished by themselves (no ticks needed).
     Cancelled orders turn red; do not print them, tick **Set aside**. A customer who only *asked* to cancel is not detected.
   - Ticks are saved **in that browser on that PC only**. Always use the same one, and do not clear its site data.
     Ticking **Packed** does not tell Amazon anything.
   - **`To print` folder** (inside the Orders folder): under each printer, **one folder per order**, named size and finish, customer, order number,
     e.g. `Noritsu\3.5x2.5 Glossy - Pat Lee - 113-...\2 copies of 3.5x2.5 Glossy - photo 2 of 4.jpg`. Folders sort by size, so the same paper is
     together; check ship-by dates on the worklist. An order with two sizes or finishes gets a folder for each. Photos are **not cropped**: follow the preview.
     **CHECK FIRST** holds the whole order if anything in it is under Needs checking (very low quality, unsure count, retouching requested...).
     **2x3 mini prints**: the Noritsu cannot print this small, so the folder holds ready 4x6 sheets instead of
     photos, e.g. `1 copy of 4x6 Glossy - sheet 1 of 3 - cut into 2x3.jpg`. Each sheet has four prints edge to edge, cropped the way the
     customer set it on Amazon: print borderless, cut once down the middle and once across. The ticket shows the sheets; compare with the
     preview. If Amazon gave no usable crop, the middle of the photo is used and the order goes to CHECK FIRST. A note on the
     ticket names prints with black or blank bars at the edge (e.g. a phone screenshot): they print as the customer framed them unless
     you fix the photo by hand.
     Delete or move the order's folder once it is printed; it will not come back. Shipped and cancelled orders are removed at the next Amazon check.
     Ticking Printed on the worklist does not touch these files.
4. Open each ticket. Big line = **total prints**, size, printer badge. Below it: how the count was worked out, finish,
   number of photos uploaded. A yellow box is a special instruction from `products.csv`.
   The image in the orange frame is the preview; the others are the customer's photos. Click an image to open it full size.
5. Print, pack, and buy the shipping label in Seller Central (still manual). The ticket has a ship-to line and an
   "Open in Seller Central" link (screen only, not printed).

## Things to know
- The report also lists shipped/cancelled orders. If `config.json` has Amazon credentials, the program skips orders that
  are no longer unshipped and flags saved orders that get cancelled; otherwise check cancelled orders in Seller Central before printing.
- **Orange frame = PREVIEW**: how the customer lined up the photo. Use it for cropping; it is not a photo to print and is not counted.
  With several photos, the ticket says whether they are stacked in the preview or each has its own box.
- **Print count**: the quantity the customer picked in the listing menu wins over `prints_per_unit` in `products.csv`.
- **Photos x copies**: the blue line (e.g. `4 photos x 2 copies each`) is total prints divided evenly over the uploaded photos.
- **Customer chooses count** (wallet prints): the count comes from the customer's choices. If no single clear number is there, the
  order says **count not found** and appears under **Needs checking** - the program never guesses.
- `printer` in `products.csv` is Noritsu, Canon, Magnet, Canvas, Cards or Drinkware (mugs, tumblers, bottles). Sheet last checked against the
  All Listings Report on 2026-12-20.
- Start a `note` in `products.csv` with `CHECK` to send every order of that product to **Needs checking**.
- New SKU? It is appended to `products.csv` automatically with a best guess. Open the file (Excel is fine), correct the row,
  save and close it, then run `python photolab_desk.py --rebuild` to refresh all tickets.
- Delete order folders you no longer need (they hold customer data).
