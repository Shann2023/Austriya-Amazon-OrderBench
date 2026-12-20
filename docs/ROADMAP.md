# Roadmap and open items

## Done
- Phase 1: report import, image download, job tickets, master list, product catalog, `--rebuild`, tests.

## Next
- **Start here:** Phase 3 - see [PHASE3_PRINT_PIPELINE.md](PHASE3_PRINT_PIPELINE.md) (it lists the questions to ask the owner first).
- **Phase 2 - review screen:** local page with status per order (new / checked / printed / shipped), flags for low-resolution photos, odd crops and cancelled orders.
- **Phase 3 - resize, route, print:** libvips (`pyvips`) to crop/resize to print size, sRGB output, effective-ppi warning (a 12 MP photo at 44x100 in is ~40 ppi), write into printer hot folders.
  - Canon PRO-4600: Direct Print Plus hot folders (confirm feature in the installed version).
  - Noritsu Green III: ask Noritsu America whether the Hot Folder option supports the Green III; fallback is DPOF order folders (semi-automatic).
- **Phase 4 - labels:** Amazon Shipping API v2 (rate, then purchase; avoid one-click purchase to keep Buy Shipping protections). Test with a sandbox call first; package type by size (flat mailer vs tube).
- **Amazon restricted roles (optional):** apply for Direct-to-Consumer Delivery (Restricted) etc. in the Solution Provider Portal developer profile; would let polling mode run without manual report downloads. Remove the v0 fallback before 2027-03-27.
- Package as `.exe` (PyInstaller) and schedule with Windows Task Scheduler; move secrets to Credential Manager.

## Open questions
- What is inside a real customization ZIP (file names, JSON fields)? Tune `TEMPLATE_HINTS` and the "customer's choices" filter (`KEY_RE`).
- Wallet and 2x3 mini listings: can customers change the print count? (`products.csv` `choose` vs a number.)
- Magnets: which machine prints them? Small sizes: printed multi-up on a larger sheet?
- Data retention period allowed by Amazon's Data Protection Policy (`retention_days`).

## Handover checklist
- [ ] GitHub repo is private; new maintainer added
- [ ] Seller Central access and (if used) SP-API app credentials passed on securely - not via the repo
- [ ] Maintainer can run `--demo`, the tests, and a real `--report` import
- [ ] `products.csv` reviewed by whoever knows the catalog
