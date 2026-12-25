# Handover (status as of 2026-12-20)

## What exists
Phase 1 works on the owner's PC: order report -> per-order folders with photos -> job tickets -> operator worklist.
It is **not yet installed in the lab**.
Repo: private GitHub `Shann2023/photolab-desk`, branch `main`. Owner's PC: Windows, repo at `C:\Photolab\photolab-desk-repo`,
orders written to `C:\PhotoLab\Orders` (same folder tree on Windows - the case differs only in spelling), Python 3.14, VS Code.

## Verified vs not verified
| Verified by the owner on real orders | Not verified |
|---|---|
| Report import downloads photos and shows names/addresses; finding the preview among the files | How the worklist behaves on the lab PCs |
| Ticket layout, per-order index, set-of-N counts | Noritsu Green III Hot Folder support; Canon hot-folder behaviour in the installed software |
| Ship-by dates (when the report has "Latest ship date") | Amazon Shipping API for this account (labels still bought by hand) |
| Polling mode cannot get photos (restricted API roles) | A real cancelled order (tested with demo data only) |
| Customers choose counts in listing menus (wallet, 8x10, 5x5); the Noritsu software opens PNG files (owner, 2026-12-24) | Amazon's data-retention limits for buyer data (`retention_days` is off) |

## History in one paragraph
Started as "automate download + resize + labels". Amazon's API withholds customer data and the customization link from apps
without restricted roles (not applied for), so we use the Seller Central **order report** with the Customized URL column.
Then: job-ticket redesign for the print operator, product catalog (`products.csv`) so "Set of 2/20", packs, magnets and
"customer chooses" listings show correct print counts, per-order index with ship-by day headers, and a safeguard so the program
asks for a report instead of polling Amazon by accident.

## Lab setup today (from the owner)
One lab PC downloads each order by hand from Seller Central into a folder shared on the local network. The operator opens those
files on the Noritsu PC (Windows 11, Chrome) and prints them. Plan: install Austriya Amazon OrderBench on the lab PC that downloads orders, save
orders to the shared folder, and have **one operator** use the worklist. Share only the Orders folder: the program folder holds `config.json`.

## Decisions and why
See `docs/DEVELOPER.md` (decision list) and `docs/ROADMAP.md`. Key one: keep one local Python file and plain HTML - the owner
must be able to run it and hand it on.

## Printers (from the owner)
- **Noritsu QSS Green III** - dry minilab, roll paper up to 12 in wide (max 12 x 55 in). Used for small/medium prints.
- **Canon imagePROGRAF PRO-4600** - 44-inch roll printer for large prints (sizes up to 44 x 100 in).
Routing rule in code: short side <= 12 in -> Noritsu, else Canon (`NORITSU_MAX`).

## Claude Code setup
`CLAUDE.md` (instructions) and `.claude/settings.json` (enforced permissions): edits allowed; `git commit`/`git push` ask first;
force-push and `git add -f` denied; `config.json`, the Orders folder and Downloads are not readable; reads outside the repo are blocked.
`CLAUDE.md` guides behaviour; only the settings file enforces. Check with `/permissions`. Claude Code saves approvals you grant to
`.claude/settings.local.json` (git-ignored).

## Starter prompt for the owner to paste in the first session
> Read CLAUDE.md, docs/HANDOVER.md and docs/ROADMAP.md. Tell me where things stand and what you suggest next, then wait for my OK.
