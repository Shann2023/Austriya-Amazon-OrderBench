# Developer notes

## Data flow
```
Seller Central order report (.txt, tab-separated)
        |  run_report -> read_report -> build_orders   (rows grouped into orders/items)
        v
process_order -- downloads item.customizationUrl --> extract() --> images + JSON in <order>\item<N>_<SKU>\
        |                                                   (ZIP, bare JSON or bare image are all accepted)
        v
order.json  +  job-ticket.html (ticket_html)  +  index.html per day and for all orders (build_index)
products.csv -> product_info / job_line decide count, size, finish, printer
```
Optional: with Amazon credentials, `fetch_orders` (Orders API v2026-01-01, UNSHIPPED) filters out shipped/cancelled orders
and supplies ship-by times.

## Run modes
| Command | Use |
|---|---|
| `--report FILE_OR_FOLDER` | Import a downloaded order report (the working route) |
| `--rebuild` | Re-make all tickets/indexes from saved `order.json` (after editing `products.csv` or layout) |
| `--demo` | Fake order, no Amazon needed |
| `--probe ORDER_ID` | Print the *structure* (no values) Amazon returns for an order; diagnoses missing API roles |
| *(no flag)* | Poll Amazon every `poll_minutes` - **needs restricted roles that are not yet approved** |
| `--force` | Re-download orders already done (polling mode only) |

## Key code
`product_info` / `job_line` (catalog + title parsing) - `ticket_html` / `build_index` (HTML) - `extract` (ZIP/JSON/image) -
`build_orders` (report columns by normalised name, e.g. `ship-address-1`) - `ship_by` (Amazon deadline, Pacific time) -
`state.json` in the output folder records finished orders (incomplete ones are retried).

## Amazon notes (learned the hard way)
- **Orders API v0 is removed 2027-03-27.** The code uses v2026-01-01 (`/orders/2026-01-01/orders`). The only v0 use is
  `buyer_info_v0`, a fallback in polling mode - remove it before the cut-off.
- **Customer name, address and the customization link are "restricted data".** Without the restricted roles, the API
  returns only city/state/country, and the restricted-token request fails with
  `Application does not have access to ... [buyerInfo]`. The approval application has not been made; the report route avoids it.
- The report's **Customized URL** points at an Amazon host (`zme-caps.amazon.com`) and downloads without login (verified Dec 2026).
- File names inside the customization ZIP decide which image is labelled "Cropped template" (`TEMPLATE_HINTS`). This is a guess; confirm against real orders.
- Shipping: Amazon offers Buy Shipping through the Shipping API v2 for merchant-fulfilled orders (not yet built or tested for this account).
- Size is read from the title (`8x20`, `3.5L x 5W`); short side <= 12 in -> Noritsu (Green III max roll 12 in), larger -> Canon PRO-4600.

## Decisions
- **Order report instead of the API** - avoids Amazon's restricted-role approval; one manual download per day.
- **Single file, plain Python, local HTML** - easy to run on any Windows PC, no server or database.
- **`products.csv` overrides parsing** - titles are inconsistent, so the owner can correct any SKU without code changes.
- **Credentials in `config.json`** (git-ignored). Move to Windows Credential Manager if more people use the PC.
