# Roadmap and open items

## Done
- Phase 1: report import, image download, job tickets, master list, product catalog, `--rebuild`, tests.
- Operator worklist: ship-by days, Printed / Packed ticks, filters, search, previews, copies per photo, go-back and Seller Central buttons.
- Flags for low-quality photos, unclear counts and orders cancelled on Amazon (`--check`).

## Next
- **Start here:** finish the worklist with the owner, then install on the lab PC and test on the Noritsu PC (Chrome).
- **"To print" folder:** one folder per order under each printer, with the copies in the file name. Built; check how the Noritsu job list shows it.
- **2x3 mini prints on 4x6 sheets:** built from the customer's own crop. To do: print a sheet borderless on the Noritsu and measure
  the cut pieces; watch the first live orders.
- **Re-crop in the app before printing** (idea): let the operator adjust a photo's crop on the ticket, e.g. to remove black bars, and
  rebuild the sheet, instead of fixing it in Photoshop.
- **Print Station mode** (idea, not built): one job at a time on screen. The To print list filtered to one printer in Print job view covers most of it.
- **Remove the daily manual report download** (see restricted roles below).
- **Phase 3 - resize, route, print (on hold until the owner says so; [brief](PHASE3_PRINT_PIPELINE.md)):** libvips (`pyvips`) to crop/resize to print size, sRGB output, effective-ppi warning (a 12 MP photo at 44x100 in is ~40 ppi), write into printer hot folders.
  - Canon PRO-4600: Direct Print Plus hot folders (confirm feature in the installed version).
  - Noritsu Green III: ask Noritsu America whether the Hot Folder option supports the Green III; fallback is DPOF order folders (semi-automatic).
- **Phase 4 - labels:** Amazon Shipping API v2 (rate, then purchase; avoid one-click purchase to keep Buy Shipping protections). Test with a sandbox call first; package type by size (flat mailer vs tube).
- **Amazon restricted roles (optional):** apply for Direct-to-Consumer Delivery (Restricted) etc. in the Solution Provider Portal developer profile; would let polling mode run without manual report downloads. Remove the v0 fallback before 2027-03-27.
- Package as `.exe` (PyInstaller) and schedule with Windows Task Scheduler; move secrets to Credential Manager.

## Open questions
- Products marked `CHECK` in `products.csv`: confirm the count when an order comes in.
- Magnets: which machine prints them? Small sizes: printed multi-up on a larger sheet?
- Data retention period allowed by Amazon's Data Protection Policy (`retention_days`).

## Handover checklist
- [ ] GitHub repo is private; new maintainer added
- [ ] Seller Central access and (if used) SP-API app credentials passed on securely - not via the repo
- [ ] Maintainer can run `--demo`, the tests, and a real `--report` import
- [ ] `products.csv` reviewed by whoever knows the catalog
