#!/usr/bin/env python3
"""PhotoLab Desk v0.1 - downloads Amazon Custom orders (US) and organizes them for the print operator.

Run:  python photolab_desk.py            (keeps checking every few minutes)
      python photolab_desk.py --once     (check once and exit)
      python photolab_desk.py --demo     (no Amazon needed: builds a fake order to preview the output)
"""
import argparse, csv, html, io, json, re, shutil, sys, time, zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
import requests

APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
CONFIG = APP_DIR / "config.json"
DEFAULTS = {
    "client_id": "", "client_secret": "", "refresh_token": "",
    "marketplace_id": "ATVPDKIKX0DER",              # amazon.com
    "output_dir": r"C:\PhotoLab\Orders" if sys.platform == "win32" else str(APP_DIR / "Orders"),
    "lookback_days": 7, "poll_minutes": 5,
    "retention_days": 0,                             # 0 = never delete; set per Amazon's data policy
}
API = "https://sellingpartnerapi-na.amazon.com"
IMG_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".gif"}
FLAGS = {"restricted": False}
TEMPLATE_HINTS = ("preview", "crop", "template", "design", "render", "surface")


def log(msg):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    print(line, flush=True)
    try:
        with open(APP_DIR / "photolab.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_config():
    cfg = dict(DEFAULTS)
    if CONFIG.exists():
        cfg.update(json.loads(CONFIG.read_text(encoding="utf-8")))
    else:
        CONFIG.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
        log(f"Created {CONFIG} - fill in your SP-API credentials, then run again.")
    return cfg


def safe(text, limit=40):
    return re.sub(r"[^\w\-]+", "_", str(text), flags=re.U).strip("_")[:limit] or "x"


# ---------- Amazon SP-API ----------
def lwa_token(cfg):
    r = requests.post("https://api.amazon.com/auth/o2/token", timeout=30, data={
        "grant_type": "refresh_token", "refresh_token": cfg["refresh_token"],
        "client_id": cfg["client_id"], "client_secret": cfg["client_secret"]})
    r.raise_for_status()
    return r.json()["access_token"]


def api_get(path, token, params=None):
    for attempt in range(5):
        r = requests.get(API + path, params=params, timeout=60, headers={
            "x-amz-access-token": token, "user-agent": "PhotoLabDesk/0.1 (Language=Python)"})
        if r.status_code in (429, 500, 502, 503):
            time.sleep(2 ** attempt)
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"HTTP {r.status_code} for {path}: {r.text[:400]}")
        return r.json()
    raise RuntimeError(f"HTTP {r.status_code} for {path} after retries")


def buyer_info_v0(oid, token):
    """Fallback: Orders v0 getOrderItemsBuyerInfo (needs a Restricted Data Token). v0 is removed 2027-03-27."""
    path = f"/orders/v0/orders/{oid}/orderItems/buyerInfo"
    r = requests.post(API + "/tokens/2021-03-01/restrictedDataToken", timeout=30, headers={"x-amz-access-token": token},
                      json={"restrictedResources": [{"method": "GET", "path": path, "dataElements": ["buyerInfo"]}]})
    if r.status_code >= 400:
        raise RuntimeError(f"HTTP {r.status_code} getting restricted token: {r.text[:300]}")
    return api_get(path, r.json()["restrictedDataToken"])


def shape(node, path=""):
    """Key paths and types only - no values, so the output is safe to share."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield from shape(v, f"{path}.{k}" if path else k)
    elif isinstance(node, list):
        for v in node[:1]:
            yield from shape(v, path + "[]")
    else:
        yield f"{path}: {type(node).__name__}"


def probe(cfg, oid):
    token = lwa_token(cfg)
    for name, call in (
        ("v2026 getOrder", lambda: api_get(f"/orders/2026-01-01/orders/{oid}", token, {"includedData": "BUYER,RECIPIENT,FULFILLMENT,PACKAGES"})),
        ("v0 getOrderItems", lambda: api_get(f"/orders/v0/orders/{oid}/orderItems", token)),
        ("v0 buyerInfo (restricted token)", lambda: buyer_info_v0(oid, token))):
        try:
            print(f"\n== {name}\n  " + "\n  ".join(shape(call())))
        except Exception as ex:
            print(f"\n== {name}\n  FAILED: {ex}")


def fetch_orders(cfg, token):
    """Unshipped orders from Orders API v2026-01-01 (v0 is removed on 2027-03-27)."""
    since = (datetime.now(timezone.utc) - timedelta(days=cfg["lookback_days"])).strftime("%Y-%m-%dT%H:%M:%SZ")
    params = {"marketplaceIds": cfg["marketplace_id"], "fulfillmentStatuses": "UNSHIPPED",
              "createdAfter": since, "includedData": "BUYER,RECIPIENT,FULFILLMENT", "maxResultsPerPage": 100}
    orders = []
    while True:
        data = api_get("/orders/2026-01-01/orders", token, params)
        orders += data.get("orders", [])
        nxt = (data.get("pagination") or {}).get("nextToken")
        if not nxt:
            return orders
        params = {"paginationToken": nxt, "includedData": params["includedData"]}


def find_urls(node):
    """Find customization download links wherever Amazon puts them (any key containing 'customiz')."""
    found = []
    if isinstance(node, dict):
        for k, v in node.items():
            if "customiz" in k.lower() and isinstance(v, str) and v.startswith(("http", "demo:")):
                found.append(v)
            else:
                found += find_urls(v)
    elif isinstance(node, list):
        for v in node:
            found += find_urls(v)
    return found


def download(url, token):
    if url.startswith("demo:"):
        return demo_zip()
    r = requests.get(url, timeout=120)
    if r.status_code in (401, 403) and token:   # some links need the access token
        r = requests.get(url, timeout=120, headers={"x-amz-access-token": token})
    r.raise_for_status()
    return r.content


# ---------- organize ----------
def flatten(node, path=""):
    if isinstance(node, dict):
        low = {k.lower(): k for k in node}
        lab, val = low.get("label") or low.get("name"), next((low[k] for k in ("optionvalue", "text", "value") if k in low), None)
        if lab and val and isinstance(node[lab], str) and not isinstance(node[val], (dict, list)):
            yield node[lab], str(node[val])      # e.g. "Print Size" -> "8 x 10 in"
            return
        for k, v in node.items():
            yield from flatten(v, f"{path} > {k}" if path else k)
    elif isinstance(node, list):
        for i, v in enumerate(node, 1):
            yield from flatten(v, f"{path} [{i}]")
    elif node not in (None, "") and len(str(node)) < 300:
        yield path, str(node)


def extract(blob, dest):
    dest.mkdir(parents=True, exist_ok=True)
    images, details = [], []
    if blob[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            z.extractall(dest)
    elif blob.lstrip()[:1] in (b"{", b"["):
        (dest / "customization.json").write_bytes(blob)
    elif blob[:3] == b"\xff\xd8\xff" or blob[:4] == b"\x89PNG":
        (dest / ("original.png" if blob[:4] == b"\x89PNG" else "original.jpg")).write_bytes(blob)
    else:
        raise RuntimeError("the link returned a web page, not a ZIP - it may need an Amazon login (starts: "
                           + blob[:60].decode("latin-1", "replace").strip() + ")")
    for p in sorted(dest.rglob("*")):
        if p.suffix.lower() in IMG_EXT:
            role = "Customer's cropped template" if any(h in p.name.lower() for h in TEMPLATE_HINTS) else "Original upload"
            images.append((str(p.relative_to(dest.parent)).replace("\\", "/"), role))
        elif p.suffix.lower() == ".json":
            try:
                details += list(flatten(json.loads(p.read_text(encoding="utf-8"))))
            except ValueError:
                pass
    return images, details


def process_order(cfg, order, token, root, fallback=True):
    oid = order["orderId"]
    buyer = (order.get("buyer") or {}).get("buyerName") or \
            ((order.get("recipient") or {}).get("deliveryAddress") or {}).get("name") or "customer"
    day = (order.get("createdTime") or "")[:10] or datetime.now().strftime("%Y-%m-%d")
    folder = root / day / f"{oid}_{safe(buyer)}"
    folder.mkdir(parents=True, exist_ok=True)
    items, v0, why = [], None, ""
    for n, it in enumerate(order.get("orderItems", []), 1):
        prod = it.get("product") or {}
        rec = {"n": n, "title": prod.get("title", ""), "sku": prod.get("sellerSku", ""), "asin": prod.get("asin", ""),
               "qty": it.get("quantityOrdered", 1), "images": [], "details": [], "warning": ""}
        for k, v in it.get("reportInfo", []):   # customization text that came in the report itself
            try:
                rec["details"] += list(flatten(json.loads(v)))
            except ValueError:
                rec["details"].append((k, v))
        urls = find_urls(it)
        if not urls and token and fallback:   # the new API may not carry the link; fall back to the older buyer-info call
            if v0 is None:
                try:
                    v0 = {i.get("OrderItemId"): find_urls(i) for i in (buyer_info_v0(oid, token).get("payload") or {}).get("OrderItems", [])}
                except Exception as ex:
                    v0, why = {}, str(ex)
                    FLAGS["restricted"] = True
            urls = v0.get(it.get("orderItemId"), [])
        if not urls:
            rec["warning"] = "No customization data found on this item. " + (("Polling mode cannot download photos (Amazon has not approved restricted access) - use import_report.bat with a downloaded order report instead. Detail: " + why[:150]) if why else ("Check the order in Seller Central." if fallback else
                 "This report row has no Customized URL value - enable that column in Seller Central > Order Reports, then download a new report."))
        for u in urls:
            try:
                imgs, det = extract(download(u, token), folder / f"item{n}_{safe(rec['sku'])}")
                rec["images"] += imgs
                rec["details"] += det
            except Exception as ex:
                rec["warning"] = f"Could not download the customization file: {ex}"
        items.append(rec)
    (folder / "order.json").write_text(json.dumps({"order": order, "items": items}, indent=2), encoding="utf-8")
    (folder / "job-ticket.html").write_text(ticket_html(order, items, buyer), encoding="utf-8")
    log(f"Saved {oid} -> {folder}")
    return folder, all(not i["warning"] for i in items)


# ---------- HTML ----------
NORITSU_MAX = 12   # inches: short side this size or smaller -> Noritsu, larger -> Canon
SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[LWHlwh]?\s*[x×]\s*(\d+(?:\.\d+)?)", re.I)
CAT_COLS = ["sku", "product", "size", "prints_per_unit", "finish", "printer", "note"]
_CAT = None
KEY_RE = re.compile(r"size|finish|paper|matte|glossy|border|text|note|message|copies|quantity|option|frame|colou?r|crop|print", re.I)
CSS = """
:root{--mut:#666;--line:#ccc}*{box-sizing:border-box}
body{font:15px/1.4 Segoe UI,Arial,sans-serif;margin:20px;color:#111;background:#fff}
.top{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid #111;padding-bottom:8px}
.oid,.ship{font-size:22px;font-weight:700}.sub{color:var(--mut);font-size:13px}
.item{border:2px solid #111;border-radius:8px;padding:14px;margin:14px 0;page-break-inside:avoid}
.job{display:flex;gap:18px;align-items:baseline;flex-wrap:wrap}.qty,.size{font-size:40px;font-weight:800}
.badge{font-size:18px;font-weight:700;padding:3px 12px;border-radius:20px;background:#111;color:#fff}
.title{color:var(--mut);font-size:13px;margin:4px 0 10px}
.imgs{display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start;margin-top:8px}
figure{margin:0}figure img{display:block;max-height:340px;max-width:100%;border:1px solid #999}
figure.main img{max-height:380px;border:3px solid #111}.many figure img{max-height:150px}figcaption{font-size:12px;margin-top:3px}
.how{font-size:15px;margin:2px 0 6px}.note{background:#fff3b0;border:1px solid #d4a800;padding:6px 8px;border-radius:6px;margin-top:6px;font-weight:600}
.warn{background:#fde8e8;border:1px solid #c00;padding:8px;border-radius:6px;margin:8px 0}
.ship-to{font-size:12px;color:var(--mut);border-top:1px dashed var(--line);margin-top:12px;padding-top:6px}
details{margin-top:10px;font-size:13px}table{border-collapse:collapse;width:100%}
td{border-bottom:1px solid #eee;padding:3px 8px;vertical-align:top}td:first-child{color:var(--mut);width:35%}
table.q{font-size:15px}table.q td{border-color:var(--line);padding:5px 8px}table.q td:first-child{color:#111}
table.list td{vertical-align:middle;border-color:var(--line);padding:6px 8px;width:auto}.big{font-size:20px;font-weight:700}
tr.day td{background:#111;color:#fff;font-weight:700;font-size:16px;padding:6px 10px}
.thumbs img{margin:0 4px 4px 0;border:1px solid #999;vertical-align:middle}.badge.s{font-size:13px;padding:1px 8px}
.summary{font-size:20px;margin:8px 0 14px}a{color:#06c}.screen{font-size:12px}@media print{body{margin:8mm}.screen,details{display:none}a{color:#000;text-decoration:none}}
"""


def size_of(title):
    m = SIZE_RE.search(title or "")
    return (float(m.group(1)), float(m.group(2))) if m else None


def printer_for(size):
    return "?" if not size else ("Noritsu" if min(size) <= NORITSU_MAX else "Canon")


def catalog():
    """products.csv (next to this script): one row per SKU. Anything filled in there overrides the automatic guess."""
    global _CAT
    if _CAT is None:
        _CAT = {}
        f = APP_DIR / "products.csv"
        if f.exists():
            with open(f, encoding="utf-8-sig", newline="") as fh:
                for r in csv.DictReader(fh):
                    if (r.get("sku") or "").strip():
                        _CAT[r["sku"].strip()] = r
    return _CAT


def remember_sku(sku, title, info):
    """Add a SKU we haven't seen to products.csv (with our best guess) so you can review it."""
    f = APP_DIR / "products.csv"
    new = not f.exists()
    try:
        with open(f, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(CAT_COLS)
            w.writerow([sku, (title or "").split(" | ")[0][:90], "%gx%g" % info["size"] if info["size"] else "",
                        "choose" if info["pack"] is None else info["pack"], info["finish"], info["printer"], ""])
        catalog()[sku] = {"sku": sku}
        log(f"New SKU {sku} added to products.csv - please check its row.")
    except OSError:
        pass


def product_info(title, sku=""):
    head = (title or "").split(" | ")[0]
    m = (re.search(r"set of (\d+)", head, re.I) or re.search(r"(\d+)\s*[- ]?pack\b", head, re.I)
         or re.search(r"(\d+)\s*prints?\b", head, re.I))
    chosen = bool(re.search(r"choose \d+\s*,\s*(?:\d+\s*,\s*)*(?:or\s+)?\d+", (title or "").lower()))
    fin = {f for f in ("pearlescent", "luster", "lustre", "satin", "glossy", "matte") if f in head.lower()}
    size = size_of(head) or size_of(title)
    magnet = "magnet" in head.lower()
    info = {"size": size, "pack": None if chosen else (int(m.group(1)) if m else 1), "magnet": magnet, "note": "",
            "finish": fin.pop().capitalize() if len(fin) == 1 else "",
            "printer": "Magnet" if magnet else printer_for(size)}
    row = catalog().get(sku)
    if row:
        if size_of(row.get("size") or ""):
            info["size"] = size_of(row["size"])
        pk = (row.get("prints_per_unit") or "").strip().lower()
        if pk.isdigit():
            info["pack"] = int(pk)
        elif pk.startswith("choos"):
            info["pack"] = None
        if (row.get("finish") or "").strip():
            info["finish"] = row["finish"].strip()
        info["note"] = (row.get("note") or "").strip()
        info["printer"] = (row.get("printer") or "").strip() or ("Magnet" if magnet else printer_for(info["size"]))
    elif sku:
        remember_sku(sku, title, info)
    return info


def job_line(it):
    """What the operator actually prints: total count, size, printer, and how the count was worked out."""
    info = product_info(it["title"], it["sku"])
    try:
        qty = int(float(it["qty"]))
    except (TypeError, ValueError):
        qty = 1
    unit, pack, size = ("magnets" if info["magnet"] else "prints"), info["pack"], info["size"]
    photos = sum(1 for p, r in it["images"] if not r.startswith("Customer"))
    notes = []
    total = None
    if pack is None:
        count = "%d ordered" % qty
        notes.append("<b>Customer chooses how many %s</b> - check the photos and choices below" % unit)
    else:
        total = qty * pack
        count = "%d %s" % (total, unit if total != 1 else unit[:-1])
        if qty > 1 or pack > 1:
            notes.append("%d ordered &times; %d per order" % (qty, pack))
    if info["finish"]:
        notes.append("Finish: <b>%s</b>" % html.escape(info["finish"]))
    if photos:
        notes.append("%d photo file%s uploaded" % (photos, "" if photos == 1 else "s"))
    how = " &nbsp;|&nbsp; ".join(notes)
    if info["note"]:
        how += "<div class=note>%s</div>" % html.escape(info["note"])
    return {"count": count, "sz": "%g x %g in" % size if size else "see title", "printer": info["printer"], "how": how,
            "total": total, "unit": unit}


def ship_by(order):
    """('Mon Dec 14', '2026-12-14') in Pacific time, which is how Amazon sets the deadline."""
    s = ((order.get("fulfillment") or {}).get("shipByWindow") or {}).get("latestDateTime", "")
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return "", ""
    try:
        from zoneinfo import ZoneInfo
        dt = dt.astimezone(ZoneInfo("America/Los_Angeles"))
    except Exception:
        dt = dt.astimezone(timezone(timedelta(hours=-8)))
    return dt.strftime("%a %b %d").replace(" 0", " "), dt.strftime("%Y-%m-%d")


def clean_rows(details):
    """Split customization details into the few choices an operator needs and everything else."""
    seen, key, rest = set(), [], []
    for k, v in details:
        label = k.split(" > ")[-1]
        if (label, v) in seen:
            continue
        seen.add((label, v))
        ok = len(v) <= 80 and "http" not in v and KEY_RE.search(k) and len(key) < 8
        (key if ok else rest).append((label, v))
    return key, rest


def addr_line(order):
    a = (order.get("recipient") or {}).get("deliveryAddress") or {}
    parts = [a.get("name"), a.get("addressLine1"), a.get("addressLine2"), a.get("addressLine3"),
             " ".join(filter(None, [a.get("city"), a.get("stateOrRegion"), a.get("postalCode")]))]
    return " &middot; ".join(html.escape(str(x)) for x in parts if x) or "(not available)"


def ticket_html(order, items, buyer=""):
    e = html.escape
    sb, _ = ship_by(order)
    out = ["<!doctype html><meta charset=utf-8><title>%s</title><style>%s</style>" % (e(order["orderId"]), CSS),
           "<div class=top><div><div class=oid>Order %s</div><div class=sub>Placed %s%s</div></div><div class=ship>%s</div></div>"
           % (e(order["orderId"]), e((order.get("createdTime") or "")[:10]), " &middot; <b>%d items</b>" % len(items) if len(items) > 1 else "", ("Ship by " + e(sb)) if sb else "")]
    for it in items:
        pi = job_line(it)
        label = "<div class=sub><b>Item %d of %d</b></div>" % (it["n"], len(items)) if len(items) > 1 else ""
        out.append("<div class=item>%s<div class=job><span class=qty>%s</span><span class=size>%s</span>"
                   "<span class=badge>%s</span></div><div class=how>%s</div><div class=title>%s<br>SKU %s</div>"
                   % (label, e(pi["count"]), e(pi["sz"]), e(pi["printer"]), pi["how"], e(it["title"]), e(it["sku"])))
        if it["warning"]:
            out.append("<div class=warn>%s</div>" % e(it["warning"]))
        key, rest = clean_rows(it["details"])
        if key:
            out.append("<table class=q>" + "".join("<tr><td>%s</td><td><b>%s</b></td></tr>" % (e(k), e(v)) for k, v in key) + "</table>")
        imgs = sorted(it["images"], key=lambda x: not x[1].startswith("Customer"))
        if imgs:
            out.append("<div class='imgs%s'>" % (" many" if len(imgs) > 4 else "") + "".join(
                "<figure%s><a href='%s'><img src='%s'></a><figcaption><b>%s</b> &middot; %s</figcaption></figure>"
                % (" class=main" if r.startswith("Customer") else "", e(p), e(p),
                   "Cropped template" if r.startswith("Customer") else "Original", e(p.split("/")[-1])) for p, r in imgs) + "</div>")
        if rest:
            out.append("<details><summary>All customization data (%d fields)</summary><table>%s</table></details>" % (
                len(rest), "".join("<tr><td>%s</td><td>%s</td></tr>" % (e(k), e(v)) for k, v in rest)))
        out.append("</div>")
    out.append("<div class=ship-to>Ship to: %s</div><div class=screen><a href='https://sellercentral.amazon.com/orders-v3/order/%s'>"
               "Open in Seller Central</a></div>" % (addr_line(order), e(order["orderId"])))
    return "".join(out)


def build_index(out_file, order_files, title):
    """One row per ORDER, grouped under ship-by day headers; items of the same kind are added together."""
    e, base, orders, ptot = html.escape, out_file.parent, [], {}
    for f in order_files:
        d = json.loads(f.read_text(encoding="utf-8"))
        o = d["order"]
        sb, key = ship_by(o)
        a = (o.get("recipient") or {}).get("deliveryAddress") or {}
        who = a.get("name") or (o.get("buyer") or {}).get("buyerName", "")
        rel = quote(f.parent.relative_to(base).as_posix())
        groups, thumbs, flag = {}, [], False
        for it in d["items"]:
            pi = job_line(it)
            g = groups.setdefault((pi["sz"], pi["printer"], pi["unit"]), {"n": 0, "total": 0, "choose": False})
            g["n"] += 1
            if pi["total"] is None:
                g["choose"] = True
            else:
                g["total"] += pi["total"]
                ptot[pi["printer"]] = ptot.get(pi["printer"], 0) + pi["total"]
            flag = flag or bool(it["warning"])
            img = next((p for p, r in it["images"] if r.startswith("Customer")), it["images"][0][0] if it["images"] else "")
            if img:
                thumbs.append("<img src='%s/%s' height=56 title='Item %d'>" % (rel, quote(img), it["n"]))
        lines = []
        for (sz, pr, unit), g in groups.items():
            what = "<b>%d &times; customer-chosen count</b>" % g["n"] if g["choose"] else "<b>%d %s</b>" % (g["total"], unit)
            lines.append("%s &middot; %s <span class='badge s'>%s</span>%s" % (
                what, e(sz), e(pr), " <span class=sub>(%d items)</span>" % g["n"] if g["n"] > 1 else ""))
        n = len(d["items"])
        row = ("<tr><td><a href='%s/job-ticket.html'><b>%s</b></a>%s<br><span class=sub>%s</span></td><td>%s</td><td class=thumbs>%s%s</td><td>%s</td></tr>"
               % (rel, e(o["orderId"]), " <span class='badge s'>%d items</span>" % n if n > 1 else "", e(who), "<br>".join(lines),
                  "".join(thumbs[:12]), " +%d more" % (len(thumbs) - 12) if len(thumbs) > 12 else "",
                  "<b style='color:#c00'>CHECK - missing data</b>" if flag else ""))
        orders.append((key or "9999", o.get("createdTime", ""), sb or "No ship-by date", row))
    orders.sort(key=lambda x: (x[0], x[1]))
    body, last = [], None
    for k, c, label, row in orders:
        if label != last:
            cnt = sum(1 for x in orders if x[2] == label)
            body.append("<tr class=day><td colspan=4>%s &mdash; %d order%s</td></tr>" % (e(label), cnt, "" if cnt == 1 else "s"))
            last = label
        body.append(row)
    summary = " &middot; ".join("%s <b>%d</b>" % (e(k), v) for k, v in sorted(ptot.items()))
    out_file.write_text(
        "<!doctype html><meta charset=utf-8><title>%s</title><style>%s</style><h1>%s</h1>"
        "<div class=summary>%d orders%s</div><table class=list><tr><td><b>Order</b></td><td><b>What to print</b></td>"
        "<td><b>Photos (cropped template of each item)</b></td><td><b>Check</b></td></tr>%s</table>"
        % (e(title), CSS, e(title), len(orders), (" &middot; To print: " + summary) if summary else "", "".join(body)),
        encoding="utf-8")


def write_index(day_dir):
    build_index(day_dir / "index.html", sorted(day_dir.glob("*/order.json")), "Orders " + day_dir.name)
    build_index(day_dir.parent / "index.html", sorted(day_dir.parent.glob("*/*/order.json")), "All orders - by ship-by date")


def rebuild(cfg):
    """Re-make every ticket and index from the saved order.json files (no downloading)."""
    root = Path(cfg["output_dir"])
    for f in sorted(root.glob("*/*/order.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        (f.parent / "job-ticket.html").write_text(ticket_html(d["order"], d["items"]), encoding="utf-8")
    for day in sorted(root.iterdir()):
        if day.is_dir() and any(day.glob("*/order.json")):
            write_index(day)
    log("Rebuilt all tickets and indexes.")


def purge(cfg, root):
    if cfg["retention_days"] <= 0:
        return
    cutoff = datetime.now() - timedelta(days=cfg["retention_days"])
    for d in root.iterdir():
        try:
            if d.is_dir() and datetime.strptime(d.name, "%Y-%m-%d") < cutoff:
                shutil.rmtree(d)
                log(f"Deleted old orders folder {d.name}")
        except ValueError:
            pass


# ---------- demo ----------
def demo_zip():
    from PIL import Image
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, size, col in (("preview_cropped.png", (400, 500), (200, 220, 240)), ("original_upload.jpg", (900, 600), (90, 140, 90))):
            b = io.BytesIO()
            Image.new("RGB", size, col).save(b, "PNG" if name.endswith("png") else "JPEG")
            z.writestr(name, b.getvalue())
        z.writestr("customization.json", json.dumps({"customizationInfo": {"surfaces": [{"areas": [
            {"Label": "Print Size", "optionValue": "8 x 10 in"}, {"Label": "Paper Finish", "optionValue": "Lustre"},
            {"Label": "Note", "text": "Demo data - the real file layout comes from Amazon"}]}]}}))
    return buf.getvalue()


def demo_orders():
    return [{"orderId": "DEMO-111-2222222-3333333", "createdTime": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "buyer": {"buyerName": "Jane Sample"},
             "recipient": {"deliveryAddress": {"name": "Jane Sample", "addressLine1": "1 Main St", "city": "Plainfield",
                                               "stateOrRegion": "NJ", "postalCode": "07060", "countryCode": "US"}},
             "fulfillment": {"shipByWindow": {"latestDateTime": "2026-12-14T23:59:00Z"}},
             "orderItems": [{"orderItemId": "1", "quantityOrdered": 3, "product": {"title": "Custom Photo Print", "sellerSku": "PRINT-8X10", "asin": "B0DEMO0001"},
                             "customizationUrl": "demo:zip"}]}]


# ---------- Seller Central order report (no restricted API roles needed) ----------
def norm(k):
    return re.sub(r"[^a-z0-9]", "", k.lower())


def pick(row, *names):
    cells = {norm(k): v for k, v in row.items()}
    for n in names:   # first name in the list wins
        if (cells.get(n) or "").strip():
            return cells[n].strip()
    return ""


def read_report(path):
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    delim = "\t" if "\t" in text.splitlines()[0] else ","
    return list(csv.DictReader(io.StringIO(text), delimiter=delim))


def build_orders(rows, api):
    orders = {}
    for r in rows:
        oid = pick(r, "orderid")
        if not oid:
            continue
        base = (api or {}).get(oid) or {}
        o = orders.setdefault(oid, {
            "orderId": oid, "createdTime": base.get("createdTime") or pick(r, "purchasedate"),
            "fulfillment": base.get("fulfillment") or ({"shipByWindow": {"latestDateTime": pick(r, "latestshipdate")}} if pick(r, "latestshipdate") else {}),
            "orderItems": [],
            "buyer": {"buyerName": pick(r, "recipientname", "buyername")},
            "recipient": {"deliveryAddress": {
                "name": pick(r, "recipientname", "buyername"), "addressLine1": pick(r, "shipaddress1"),
                "addressLine2": pick(r, "shipaddress2"), "addressLine3": pick(r, "shipaddress3"),
                "city": pick(r, "shipcity"), "stateOrRegion": pick(r, "shipstate"),
                "postalCode": pick(r, "shippostalcode", "shipzip"), "countryCode": pick(r, "shipcountry"),
                "phone": pick(r, "shipphonenumber", "buyerphonenumber")}}})
        item = {"orderItemId": pick(r, "orderitemid"), "quantityOrdered": pick(r, "quantitypurchased", "quantity") or 1,
                "product": {"title": pick(r, "productname", "title"), "sellerSku": pick(r, "sku", "sellersku"), "asin": ""}}
        links = [(norm(k), v.strip()) for k, v in r.items() if "customiz" in norm(k) and v and v.strip().startswith(("http", "demo:"))]
        url = next((v for n, v in links if n == "customizedurl"), links[0][1] if links else "")
        if url:
            item["customizationUrl"] = url
        item["reportInfo"] = [(k, v.strip()) for k, v in r.items() if v and v.strip()
                              and norm(k) in ("customizationinfo", "itemextensionsdata", "custompage", "customizedpage")]
        iid = item["orderItemId"]
        if iid and any(x["orderItemId"] == iid for x in o["orderItems"]):
            continue   # same line item listed twice
        o["orderItems"].append(item)
    return list(orders.values())


def run_report(cfg, target):
    """Import a downloaded Seller Central order report (file or folder) and build the same folders and tickets."""
    root = Path(cfg["output_dir"])
    root.mkdir(parents=True, exist_ok=True)
    t = Path(target.strip('"'))
    files = [t] if t.is_file() else sorted(f for f in t.iterdir() if f.suffix.lower() in (".txt", ".csv", ".tsv"))
    rows = [r for f in files for r in read_report(f)]
    log(("Report columns (rows with a value / total): " + ", ".join(
        f"{k} {sum(1 for r in rows if (r.get(k) or '').strip())}/{len(rows)}" for k in rows[0])) if rows else "The report had no rows.")
    api, token = None, ""
    if cfg["refresh_token"]:   # optional: skip orders that are already shipped or cancelled
        try:
            token = lwa_token(cfg)
            api = {o["orderId"]: o for o in fetch_orders(cfg, token)}
        except Exception as ex:
            log(f"Could not check Amazon for unshipped orders ({ex}); importing every order in the report.")
            token = ""
    state_f = root / "state.json"
    state = json.loads(state_f.read_text()) if state_f.exists() else {}
    new = 0
    for o in build_orders(rows, api):
        oid = o["orderId"]
        if api is not None and oid not in api:
            log(f"Skipped {oid}: not unshipped on Amazon (shipped or cancelled).")
            continue
        if oid in state and (root / state[oid]).exists():
            continue
        try:
            folder, ok = process_order(cfg, o, token, root, fallback=False)
            if ok:
                state[oid] = str(folder.relative_to(root))
            write_index(folder.parent)
            new += 1
        except Exception as ex:
            log(f"ERROR on order {oid}: {ex}")
    state_f.write_text(json.dumps(state, indent=1))
    log(f"Report import complete: {new} order(s) from {len(files)} file(s).")


def latest_report():
    """Newest Seller Central order report in the Downloads folder (a .txt whose first line has 'order-id')."""
    files = sorted((Path.home() / "Downloads").glob("*.txt"), key=lambda f: f.stat().st_mtime, reverse=True)[:15]
    for f in files:
        try:
            with open(f, encoding="utf-8-sig", errors="replace") as fh:
                if "order-id" in fh.readline().lower():
                    return f
        except OSError:
            pass
    return None


def ask_for_report(cfg):
    f = latest_report()
    if f:
        when = datetime.fromtimestamp(f.stat().st_mtime).strftime("%b %d %H:%M")
        prompt = f"Newest order report in Downloads: {f.name} ({when})\nPress Enter to import it, or paste/drag another report here: "
    else:
        prompt = "Paste or drag your downloaded order report here, then press Enter: "
    path = input(prompt).strip().strip('"')
    if not path and f:
        path = str(f)
    if not path:
        sys.exit("No report given. (To poll Amazon directly instead, run with --poll.)")
    run_report(cfg, path)


# ---------- main ----------
def run_once(cfg, demo=False, force=False):
    root = Path(cfg["output_dir"])
    root.mkdir(parents=True, exist_ok=True)
    state_f = root / "state.json"
    state = json.loads(state_f.read_text()) if state_f.exists() else {}
    token = "" if demo else lwa_token(cfg)
    new = 0
    for o in (demo_orders() if demo else fetch_orders(cfg, token)):
        oid = o["orderId"]
        if oid in state and (root / state[oid]).exists() and not force:
            continue
        try:
            folder, ok = process_order(cfg, o, token, root)
            if ok:   # incomplete orders are retried on the next check
                state[oid] = str(folder.relative_to(root))
            write_index(folder.parent)
            new += 1
        except Exception as ex:   # one bad order must not stop the others
            log(f"ERROR on order {oid}: {ex}")
    state_f.write_text(json.dumps(state, indent=1))
    purge(cfg, root)
    log(f"Check complete: {new} new order(s).")
    if FLAGS["restricted"]:
        log("WARNING: this mode cannot download photos or customer details - Amazon has not approved this app for restricted data. "
            "Download an order report in Seller Central and drag it onto import_report.bat instead.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--poll", action="store_true", help="check Amazon every few minutes (cannot get photos yet)")
    ap.add_argument("--force", action="store_true", help="re-download orders already done")
    ap.add_argument("--rebuild", action="store_true", help="re-make tickets and indexes from saved orders")
    ap.add_argument("--report", metavar="FILE_OR_FOLDER", help="import a Seller Central order report")
    ap.add_argument("--probe", metavar="ORDER_ID", help="print the structure Amazon returns for one order")
    a = ap.parse_args()
    cfg = load_config()
    if a.demo:
        cfg["output_dir"] = str(APP_DIR / "Demo_Orders")
        return run_once(cfg, demo=True)
    if a.rebuild:
        return rebuild(cfg)
    if a.report:
        return run_report(cfg, a.report)
    if a.probe:
        return probe(cfg, a.probe)
    if not (a.once or a.poll or a.force):   # default: import a downloaded order report
        return ask_for_report(cfg)
    if not cfg["refresh_token"]:
        sys.exit("Fill in client_id, client_secret and refresh_token in config.json first.")
    while True:
        try:
            run_once(cfg, force=a.force)
            a.force = False
        except Exception as ex:
            log(f"ERROR during check: {ex}")
        if a.once:
            return
        time.sleep(cfg["poll_minutes"] * 60)


if __name__ == "__main__":
    main()
