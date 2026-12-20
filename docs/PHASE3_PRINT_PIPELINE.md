# Phase 3 brief: resize and send prints to the Noritsu and Canon

**Goal:** after the owner approves an order, produce print-ready files and put them where the right printer will pick them up,
replacing the manual Photoshop resize and manual sending. Always keep a human approval step.

## Inputs already available
`order.json` per order (`items[]`: title, sku, qty, `images[]` as `[relative path, role]`, details), `products.csv`, and
`product_info()` / `job_line()` (size in inches, prints per unit, finish, printer = Noritsu / Canon / Magnet). Customer files sit in
`<order folder>\item<N>_<SKU>\`.

## Questions to ask the owner first (do not guess)
1. Which file is the print source: the customer's **cropped template**, the **original**, or crop the original using the template as a guide? (Ask for a redacted example or a description of what each file looks like.)
2. How do jobs reach the **Noritsu** today (which Noritsu software, manual import, folders)? Is the **Hot Folder** option licensed for the Green III? Which roll widths/sizes are normally loaded? Are small sizes (3.5x2.5, 2x3, 2x2) printed multi-up on a bigger sheet? Borderless?
3. How do jobs reach the **Canon** today (Direct Print Plus, Free Layout, PosterArtist)? Paper types/presets? Is a hot folder set up?
4. Colour: what colour space do the Noritsu and Canon expect (sRGB / Adobe RGB, embedded profile)? Preferred file format (JPEG / TIFF) and quality?
5. Multi-photo products (wallet 16-60 prints, minis, packs): one print per photo? How are copies per photo chosen by the customer?
6. How should quantity be given to the printers (duplicate files, copy count in a job file, set at the printer)?
7. Magnets: which machine and process?
8. Approval: per order, or per batch? Should low-resolution images block automatically?

## Suggested design (confirm with the owner)
- New mode (e.g. `--print-prep`): for approved orders write files to a local **`Print_Queue\<date>\<printer>\`** folder first. No printer is touched in this stage. Name: `<OrderID>_item<N>_<W>x<H>_<qty>x.<ext>`.
- Second stage (`--print-send`) copies approved files into the configured hot folders (`noritsu_hotfolder`, `canon_hotfolder` in `config.json`). One folder per paper/finish if the printer software needs it.
- Resize: crop-to-fill to the print aspect ratio (flag mismatches), then resample to print pixels. Small prints ~300 ppi; large prints 100-150 ppi is normal. Compute **effective ppi** from the source and **hold** items below a threshold (e.g. <100 ppi on large prints; a 12 MP phone photo at 100 in is ~40 ppi) instead of sending them. Optional upscaling is the owner's call.
- Large images (e.g. 13,200 x 30,000 px) need streaming: use `pyvips` (ask before adding). Embed sRGB, set DPI metadata, never overwrite originals.
- Idempotent and logged; record `print_status` per item in `order.json`; show status on the ticket/index.
- Config keys with safe defaults; everything off unless configured.

## Facts to rely on / verify
- Noritsu QSS Green III: roll paper up to 12 x 55 in. Hot Folder is an optional Noritsu product driven through its NetOrder interface; its listed models did not include the Green III - ask Noritsu America. Fallback: DPOF order folders (operator must still pick the folder).
- Canon PRO-4600 ships with Direct Print Plus; its predecessor, Direct Print & Share, supported hot folders. Confirm in the installed version.

## Acceptance
Unit tests for pixel-size math, effective-ppi checks and file naming; `--demo` produces queue files end to end; existing commands behave as before; docs updated; no customer data in tests.
