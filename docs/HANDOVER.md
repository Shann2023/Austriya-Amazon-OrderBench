# Handover (status as of 2026-12-19)

## What exists
Phase 1 works and is used by the owner: order report -> per-order folders with photos -> job tickets -> master index.
Repo: private GitHub `Shann2023/photolab-desk`, branch `main`. Owner's PC: Windows, repo at `C:\Photolab\photolab-desk-repo`,
orders written to `C:\PhotoLab\Orders` (same folder tree on Windows - the case differs only in spelling), Python 3.14, VS Code.

## Verified vs not verified
| Verified by the owner on real orders | Not verified |
|---|---|
| Report import downloads photos and shows names/addresses | Real file names inside the customization ZIP; whether "cropped template" is what should be printed |
| Ticket layout, per-order index, set-of-N counts | Noritsu Green III Hot Folder support; Canon hot-folder behaviour in the installed software |
| Ship-by dates (when the report has "Latest ship date") | Amazon Shipping API for this account (labels still bought by hand) |
| Polling mode cannot get photos (restricted API roles) | Whether wallet / 2x3 mini listings let customers change the print count |
| | Amazon's data-retention limits for buyer data (`retention_days` is off) |

## History in one paragraph
Started as "automate download + resize + labels". Amazon's API withholds customer data and the customization link from apps
without restricted roles (not applied for), so we use the Seller Central **order report** with the Customized URL column.
Then: job-ticket redesign for the print operator, product catalog (`products.csv`) so "Set of 2/20", packs, magnets and
"customer chooses" listings show correct print counts, per-order index with ship-by day headers, and a safeguard so the program
asks for a report instead of polling Amazon by accident.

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
> Read CLAUDE.md, docs/HANDOVER.md and docs/PHASE3_PRINT_PIPELINE.md. Then ask me the questions listed in the Phase 3 brief,
> one or two at a time, before you write any code. Propose a plan and wait for my OK.
