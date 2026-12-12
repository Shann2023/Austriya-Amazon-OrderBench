# Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `ModuleNotFoundError: No module named 'requests'` | Dependencies not installed in the active environment: `pip install -r requirements.txt` |
| `--report "C:\path\to\..."` finds nothing | That path was an example; use the real file path (Shift+right-click > Copy as path) |
| PowerShell won't run `.venv\Scripts\activate` | `Set-ExecutionPolicy -Scope Process Bypass`, or use Command Prompt |
| `config.json` JSON error | Use `/` or `\\` in paths, never a single `\` |
| Ticket: "Name/street not returned by Amazon" | Name/address columns blank in the report (report mode) or restricted role missing (polling mode) |
| Ticket: "restricted token ... buyerInfo" | Polling mode without approved restricted roles. Use `--report` |
| "This report row has no Customized URL value" | Column not enabled before the report was generated. Enable it, download a **new** report |
| "Could not download the customization file" | Read the reason shown. "returned a web page" = link needs an Amazon login or expired; download a fresh report |
| Ship-by date is blank | Add the **Latest ship date** column to the report, or use Amazon credentials in `config.json` |
| Printer badge `?` / size "see title" | Title has no `NxN` size. Set `size` for that SKU in `products.csv` |
| Wrong print count | Fix `prints_per_unit` in `products.csv` (number, or `choose`), then `--rebuild` |
| Changes to `products.csv` not showing | Save and close Excel, then `python photolab_desk.py --rebuild` |
| Order imported twice / stale | Delete its folder and its entry in `state.json` (in the Orders folder), re-import |
| Log file | `photolab.log` next to the script |
