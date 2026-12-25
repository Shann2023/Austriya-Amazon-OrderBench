#!/usr/bin/env python3
"""Austriya Amazon OrderBench v0.1 - downloads Amazon Custom orders (US) and organizes them for the print operator.

Run:  python photolab_desk.py            (keeps checking every few minutes)
      python photolab_desk.py --once     (check once and exit)
      python photolab_desk.py --demo     (no Amazon needed: builds a fake order to preview the output)
"""
import argparse, csv, html, io, json, os, re, shutil, subprocess, sys, time, webbrowser, zipfile
from datetime import datetime, timedelta, timezone
from functools import lru_cache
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
        cfg.update(json.loads(CONFIG.read_text(encoding="utf-8-sig")))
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
            "x-amz-access-token": token, "user-agent": "AustriyaOrderBench/0.1 (Language=Python)"})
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
        return demo_mini_zip() if url == "demo:mini" else demo_zip(int(url[5:]))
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
            files = [Path(z.extract(i, dest)) for i in z.infolist() if not i.is_dir()]
    elif blob.lstrip()[:1] in (b"{", b"["):
        files = [dest / "customization.json"]
        files[0].write_bytes(blob)
    elif blob[:3] == b"\xff\xd8\xff" or blob[:4] == b"\x89PNG":
        files = [dest / ("original.png" if blob[:4] == b"\x89PNG" else "original.jpg")]
        files[0].write_bytes(blob)
    else:
        raise RuntimeError("the link returned a web page, not a ZIP - it may need an Amazon login (starts: "
                           + blob[:60].decode("latin-1", "replace").strip() + ")")
    for p in sorted(files):   # only this download: files left from an earlier one would inflate the photo count
        if p.suffix.lower() in IMG_EXT:
            role = "Customer's cropped template" if any(h in p.name.lower() for h in TEMPLATE_HINTS) else "Original upload"
            images.append((str(p.relative_to(dest.parent)).replace("\\", "/"), role))
        elif p.suffix.lower() == ".json":
            try:
                details += list(flatten(json.loads(p.read_text(encoding="utf-8"))))
            except ValueError:
                pass
    return images, details


def buyer_name(order):
    return (order.get("buyer") or {}).get("buyerName") or \
           ((order.get("recipient") or {}).get("deliveryAddress") or {}).get("name") or "customer"


def process_order(cfg, order, token, root, fallback=True):
    oid = order["orderId"]
    buyer = buyer_name(order)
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
    make_sheets(items, folder)
    (folder / "job-ticket.html").write_text(ticket_html(order, items, folder, load_status(root)["orders"].get(order["orderId"], "")), encoding="utf-8")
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
figure.main img{max-height:380px;border:6px solid #e67700}figure.main b{background:#e67700;color:#fff;padding:1px 6px}.many figure:not(.main) img{max-height:150px}figcaption{font-size:12px;margin-top:3px}
.how{font-size:15px;margin:2px 0 6px}.note{background:#fff3b0;border:1px solid #d4a800;padding:6px 8px;border-radius:6px;margin-top:6px;font-weight:600}
.warn{background:#fde8e8;border:1px solid #c00;padding:8px;border-radius:6px;margin:8px 0}
details{margin-top:10px;font-size:13px}table{border-collapse:collapse;width:100%}
td{border-bottom:1px solid #eee;padding:3px 8px;vertical-align:top}td:first-child{color:var(--mut);width:35%}
table.q{font-size:15px}table.q td{border-color:var(--line);padding:5px 8px}table.q td:first-child{color:#111}
.badge.s{font-size:13px;padding:1px 8px}
a{color:#06c}.back{position:sticky;top:8px;z-index:1;display:inline-block;background:#111;color:#fff;font-weight:700;font-size:16px;text-decoration:none;padding:10px 16px;border-radius:6px;margin-bottom:12px}.back:hover{background:#444}
.sc{display:inline-block;background:#0b5cad;color:#fff;font-weight:700;font-size:15px;text-decoration:none;padding:9px 14px;border-radius:6px;white-space:nowrap}.sc:hover{background:#084a8c}
.cancel{background:#b00020;color:#fff;font-weight:800;font-size:20px;padding:8px 12px;border-radius:6px;margin:10px 0}
.cols{display:grid;grid-template-columns:1fr 220px;gap:16px;align-items:start}.shipinfo{position:sticky;top:64px;border:2px solid #111;border-radius:8px;padding:12px;margin-top:14px;display:flex;flex-direction:column;gap:8px}
.shipinfo div{font-size:15px}.shipinfo b{font-size:17px}.shipinfo .sub{font-size:13px}.shipinfo .chk{color:#b00020}.shipinfo .tip{background:#fff3b0;padding:6px;border-radius:4px}.lbl{background:#e67700;text-align:center}.lbl:hover{background:#b35c00}
@media(max-width:800px){.cols{grid-template-columns:1fr}.shipinfo{position:static}}
@media print{body{margin:8mm}.sc,.back,details{display:none}a{color:#000;text-decoration:none}}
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
    elif sku and not sku.startswith("DEMO-"):
        remember_sku(sku, title, info)
    return info


def split_images(it):
    """(previews, customer photos, sure). Amazon's JSON names each file; file-name hints are only a fallback."""
    files = [p for p, _ in it["images"]]
    named = {}
    for k, v in it["details"]:
        named.setdefault(str(v).replace("\\", "/").split("/")[-1].lower(), []).append(" > ".join(k.split(" > ")[-2:]).lower())
    where = {p: named.get(p.split("/")[-1].lower(), []) for p in files}
    prev = [p for p in files if any("snapshot" in k or "preview" in k for k in where[p])]
    if not prev and any(where.values()):
        prev = [p for p in files if not where[p]]   # every upload is named in the JSON, so the unnamed one is the preview
    if not prev:
        prev = [p for p, r in it["images"] if r.startswith("Customer")]
    if len(prev) == len(files):
        prev = [] if len(files) > 1 else prev
    return prev, [p for p in files if p not in prev], bool(prev) or len(files) < 2


def originals(it):
    return split_images(it)[1]


def options(it):
    """[(label, choice)] the customer selected from the listing's menus (never text they typed)."""
    d, out = dict(it["details"]), []
    for k, v in d.items():
        if k.endswith(" > optionSelection > label"):
            base = k[:-len(" > optionSelection > label")]
            out.append((d.get(base + " > label") or d.get(base + " > name") or "Option", str(v)))
    return out


COUNT_LABEL = re.compile(r"quantity|copies|how many|number of|\bsets?\b", re.I)


def chosen_count(it, pack):
    """(prints per unit, clear): what the customer's menu choice says, else the product's own count. Never guesses."""
    found = set()
    for label, v in options(it):
        def num(words):
            return {int(x) for x in re.findall(r"\b(\d+)\s*(?:%s)\b" % words, v, re.I)}
        prints, sets, copies = num("prints?|magnets?|pcs|pieces"), num("sets?"), num("copy|copies")
        if prints:                       # "10 prints (5 sets)"
            found |= prints
        elif sets and pack:
            found |= {n * pack for n in sets}
        elif copies:                     # "5 copies ($3.75 each)"
            found |= {n * (pack or len(originals(it))) for n in copies} if pack or split_images(it)[2] else {0}
        elif COUNT_LABEL.search(label) and re.search(r"\d", v):
            found.add(0)                 # a quantity we cannot read
    if not found:
        return pack, pack is not None
    n = found.pop()
    return (n, True) if n and not found else (None, False)


def photo_boxes(it):
    """[(photo, (x, y, width, height) or None)] - where the listing places each uploaded photo on the preview."""
    return [(p, nums(d, base, *BOX_KEYS)) for p, base, d in photo_areas(it)]


BOX_KEYS = (" > position > x", " > position > y", " > dimension > width", " > dimension > height")


def photo_areas(it):
    """[(photo, where its box starts in Amazon's data, that data)] - one per box the customer filled."""
    d, files = dict(it["details"]), {p.split("/")[-1].lower(): p for p in originals(it)}
    return [(files[str(v).lower()], k[:-len(" > image > imageName")].rpartition(" > ")[0], d) for k, v in d.items()
            if k.endswith(" > image > imageName") and str(v).lower() in files]


def nums(d, base, *keys):
    try:
        return tuple(float(d[base + k]) for k in keys)
    except (KeyError, ValueError):
        return None


def stacked(it):
    """True if photos cover each other on the preview, False if each has its own box, None if unknown."""
    boxes = [b for _, b in photo_boxes(it)]
    if len(boxes) < 2 or None in boxes:
        return None
    for i, (x, y, w, h) in enumerate(boxes):
        for X, Y, W, H in boxes[i + 1:]:
            over = max(0, min(x + w, X + W) - max(x, X)) * max(0, min(y + h, Y + H) - max(y, Y))
            if over > 0.1 * min(w * h, W * H):
                return True
    return False


def job_line(it):
    """What the operator actually prints: total count, size, printer, and how the count was worked out."""
    info = product_info(it["title"], it["sku"])
    try:
        qty = int(float(it["qty"]))
    except (TypeError, ValueError):
        qty = 1
    unit, pack, size = ("magnets" if info["magnet"] else "prints"), info["pack"], info["size"]
    photos, sure = len(originals(it)), split_images(it)[2]
    notes, copies, split = [], {}, ""
    sheet = pack
    pack, _ = chosen_count(it, pack)
    total = None
    if pack is None:
        count = "Count not found (%d ordered)" % qty
        notes.append("<b>Customer chooses how many %s</b> - check the photos and choices below" % unit)
    else:
        total = qty * pack
        count = "%d %s" % (total, unit if total != 1 else unit[:-1])
        if qty > 1 or pack > 1:
            notes.append("%d ordered &times; %d per order%s" % (qty, pack, " (customer's choice)" if pack != sheet else ""))
        if not sure:
            split = "CHECK: %d images, but the preview could not be told apart from the photos" % photos
        elif photos:
            boxes = [p for p, _ in photo_boxes(it)]   # one photo can fill several boxes
            if set(boxes) != set(originals(it)):
                boxes = originals(it)
            if total % len(boxes):
                split = "CHECK: %d photo%s for %s" % (len(boxes), "" if len(boxes) == 1 else "s", count)
            else:
                copies = {p: boxes.count(p) * total // len(boxes) for p in boxes}
                each = set(copies.values())
                split = "%d photo%s x %s" % (photos, "" if photos == 1 else "s", "different copies - see each photo") if len(each) > 1 else (
                    "%d photo%s x %d cop%s%s" % (photos, "" if photos == 1 else "s", min(each), "y" if each == {1} else "ies", " each" if photos > 1 else ""))
        if split:
            notes.append("<b>%s</b>" % split)
    if info["finish"]:
        notes.append("Finish: <b>%s</b>" % html.escape(info["finish"]))
    if photos and not split:
        notes.append("%d photo file%s uploaded" % (photos, "" if photos == 1 else "s"))
    how = " &nbsp;|&nbsp; ".join(notes)
    if info["note"]:
        how += "<div class=note>%s</div>" % html.escape(info["note"])
    return {"count": count, "sz": "%g x %g in" % size if size else "see title", "printer": info["printer"], "how": how,
            "total": total, "unit": unit, "copies": copies, "split": split}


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


MIN_PPI_SMALL, MIN_PPI_LARGE = 150, 100   # warn below this: short side up to NORITSU_MAX / larger prints, viewed from further away
HOLD_PPI_SMALL, HOLD_PPI_LARGE = 100, 60   # hold the order for checking below this (owner's choice, 2026-12-24)


@lru_cache(maxsize=None)
def pixels(path):
    """(short, long) side in pixels, or None if the file cannot be read."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            return tuple(sorted(im.size))
    except Exception:
        return None


def low_quality(it, folder, hold=False):
    """{photo: dots per inch} for photos too small for the print size (hold=True: so small the order waits for a check).
    shortcut: assumes the whole photo is used, so a customer's zoomed-in crop is really lower; read buyerPlacement when we crop for them."""
    size, (_, photos, sure) = product_info(it["title"], it["sku"])["size"], split_images(it)
    if not size or not sure:
        return {}
    short, long = sorted(size)
    found = {p: px for p in photos if (px := pixels(folder / p))}
    ppi = {p: int(min(a / short, b / long)) for p, (a, b) in found.items()}
    small, large = (HOLD_PPI_SMALL, HOLD_PPI_LARGE) if hold else (MIN_PPI_SMALL, MIN_PPI_LARGE)
    return {p: v for p, v in ppi.items() if v < (small if short <= NORITSU_MAX else large)}


def low_quality_text(low):
    return "LOW QUALITY: %s - about %d dots per inch at this size, may print blurry" % (
        "photo is small" if len(low) == 1 else "%d photos are small" % len(low), min(low.values())) if low else ""


def needs_check(it, folder):
    """True if someone should look at this item before it is printed."""
    return bool(it["warning"] or not it["images"] or job_line(it)["total"] is None or job_line(it)["split"].startswith("CHECK")
            or product_info(it["title"], it["sku"])["note"].startswith("CHECK")
            or low_quality(it, folder, hold=True)
            or any(crop is None for _, crop in mini_cells(it, folder))
            or any(re.search("enhance|restor", k, re.I) and not re.match(r"no\b", v, re.I) for k, v in options(it)))


SHEET_DPI = 300   # a 4x6 sheet is 1200x1800 dots and holds four 2x3 prints edge to edge


def is_mini(it):
    """Plain 2x3 mini prints: smaller than the Noritsu can print, so four go on one 4x6 and are cut by hand."""
    info = product_info(it["title"], it["sku"])
    return bool(info["size"]) and sorted(info["size"]) == [2, 3] and info["printer"] == "Noritsu" and "mini" in it["title"].split(" | ")[0].lower()


def buyer_crop(d, base, px):
    """How the customer framed the photo in Amazon's template: (photo's corner seen from the box's corner x, y, box width, height,
    zoom x, y, turn in degrees, photo width, height). None if the numbers are missing, do not fit the file, or look extreme."""
    v = nums(d, base, *BOX_KEYS, " > buyerPlacement > position > x", " > buyerPlacement > position > y", " > buyerPlacement > dimension > width",
             " > buyerPlacement > dimension > height", " > buyerPlacement > scale > scaleX", " > buyerPlacement > scale > scaleY")
    turn = (nums(d, base, " > buyerPlacement > angleOfRotation") or (0,))[0]
    if not v or not px or min(v[2:4]) <= 0 or min(v[8:]) <= 0 or tuple(sorted(v[6:8])) != tuple(px):
        return None
    x, y, w, h, bx, by, pw, ph, sx, sy = v
    # shortcut: small turns (a finger slip on a phone) are rebuilt and match Amazon's preview; a big turn or zoom was never
    # seen matching, so it is centred and checked. Upgrade when a real order shows how Amazon places those.
    if abs(turn) > 5 or pw * sx > 20 * w or ph * sy > 20 * h:
        return None
    return (bx - x, by - y, w, h, sx, sy, turn, int(pw), int(ph))


def mini_cells(it, folder):
    """[(photo, crop or None)], one per 2x3 print to make. Empty if this is not a mini print or its count is not known."""
    copies = job_line(it)["copies"]
    if not is_mini(it) or not copies:
        return []
    areas = photo_areas(it)
    if {p for p, _, _ in areas} != set(copies):   # Amazon's boxes do not match the photos: one centred print per copy
        return [(p, None) for p, n in copies.items() for _ in range(n)]
    per = sum(copies.values()) // len(areas)
    return [(p, buyer_crop(d, base, pixels(folder / p))) for p, base, d in areas for _ in range(per)]


def mini_cell(path, crop):
    """One 2x3 print as a picture, upright (600x900 dots); a sideways photo is turned to fit."""
    import math
    from PIL import Image, ImageOps
    w, h = SHEET_DPI * 2, SHEET_DPI * 3
    raw = Image.open(path)
    upright = ImageOps.exif_transpose(raw)   # the way a viewer shows it
    im = next((i for i in (raw, upright) if crop and i.size == crop[7:]), None)
    if im is None:   # no usable crop: keep the middle of the photo
        wide = upright.width > upright.height
        cell = ImageOps.fit(upright.convert("RGB"), (h, w) if wide else (w, h), Image.LANCZOS)
    else:
        ox, oy, bw, bh, sx, sy, turn = crop[:7]
        wide = bw > bh
        tw, th = (h, w) if wide else (w, h)
        if bw * th > bh * tw:   # Amazon's box is rarely exactly 2:3: trim evenly to fit
            n = bh * tw / th
            ox, bw = ox - (bw - n) / 2, n
        else:
            n = bw * th / tw
            oy, bh = oy - (bh - n) / 2, n
        k = tw / bw   # dots per template unit
        im = im.convert("RGB").resize((max(1, round(im.width * sx * k)), max(1, round(im.height * sy * k))), Image.LANCZOS)
        # Amazon turns the photo clockwise around its top-left corner; white shows where the customer left the box uncovered
        co, si, ox, oy = math.cos(math.radians(turn)), math.sin(math.radians(turn)), ox * k, oy * k
        cell = im.transform((tw, th), Image.AFFINE, (co, si, -ox * co - oy * si, -si, co, ox * si - oy * co), Image.BICUBIC, fillcolor="white")
    return cell.rotate(90, expand=True) if wide else cell


def mini_sheets(items, folder):
    """{file inside the order folder: (finish, [up to 4 (photo, crop)])} - the 4x6 sheets for an order's 2x3 mini prints.
    Prints of one finish share sheets, so no sheet has gaps except the last."""
    groups = {}
    for it in items:
        cells = mini_cells(it, folder)
        if cells:
            groups.setdefault(finish_of(it) or "finish - see ticket", []).extend(cells)
    return {"sheets/4x6 %s - sheet %d of %d.jpg" % (fin, i // 4 + 1, -(-len(c) // 4)): (fin, c[i:i + 4])
            for fin, c in groups.items() for i in range(0, len(c), 4)}


def make_sheets(items, folder):
    """Build the sheets that are not there yet. Borderless printing enlarges from the middle, so the cuts stay on the centre lines."""
    from PIL import Image
    for src, (_, cells) in mini_sheets(items, folder).items():
        if (folder / src).exists():
            continue
        sheet = Image.new("RGB", (SHEET_DPI * 4, SHEET_DPI * 6), "white")
        try:
            for i, (p, crop) in enumerate(cells):
                sheet.paste(mini_cell(folder / p, crop), (i % 2 * SHEET_DPI * 2, i // 2 * SHEET_DPI * 3))
            (folder / src).parent.mkdir(exist_ok=True)
            sheet.save(folder / src, quality=95, subsampling=0, dpi=(SHEET_DPI, SHEET_DPI))
        except Exception as ex:   # a photo that cannot be opened: no sheet, so nothing wrong is printed
            log(f"Could not build {src} in {folder.name}: {ex}")


def bars_tip(folder):
    """Names the prints on the order's built sheets that have a solid black or blank band along an edge (e.g. a phone screenshot).
    Only a hint: the sheet shows what the customer framed, and the operator may fix it by hand."""
    from PIL import Image
    found = []
    for path in sorted((folder / "sheets").glob("*.jpg")):
        try:
            with Image.open(path) as im:
                im = im.convert("L")
        except OSError:
            continue
        w, h, t = im.width // 2, im.height // 2, im.height // 50
        for i in range(4):
            cell = im.crop((i % 2 * w, i // 2 * h, i % 2 * w + w, i // 2 * h + h))
            if cell.getextrema()[0] >= 250:   # an empty place on the last sheet
                continue
            edges = [cell.crop(b).getextrema() for b in ((0, 0, w, t), (0, h - t, w, h), (0, 0, t, h), (w - t, 0, w, h))]
            if any(hi < 40 or lo >= 250 for lo, hi in edges):
                found.append("%s, print %d" % (path.stem.split(" - ")[-1], i + 1))
    return "Black or blank bars at the edge of %s. That is how the customer framed it - fix it by hand if you want." % "; ".join(found) if found else ""


def crop_tip(it):
    """How far the operator can trust the preview for cropping."""
    prev, photos, _ = split_images(it)
    if not prev or not photos:
        return ""
    if len(photos) > 1:
        return {False: "Crop like the preview: each photo has its own box.",
                True: "Photos are stacked in the preview, so it only shows the crop of the top one. Check the crop on each photo.",
                None: "Preview may show the photos stacked. Check the crop on each photo."}[stacked(it)]
    return "Crop like the preview."


def ship_panel(order, status="", ticket=False):
    """Right-hand shipping panel. The ticket also keeps the full address and delivery note: Seller Central hides the street address
    some time after shipping, and a lost package may need to be reprinted and sent again."""
    e, s = html.escape, order.get("shipping") or {}
    a = (order.get("recipient") or {}).get("deliveryAddress") or {}
    level = s.get("level") or s.get("service") or ""   # "Expedited" reads better than the service name "Exp US D2D Dom"
    fast = level and not re.search("standard|free economy", level, re.I)   # anything faster needs the matching label
    deliver = ship_by({"fulfillment": {"shipByWindow": {"latestDateTime": s.get("deliverBy", "")}}})[0]   # same Pacific-time date logic
    place = ", ".join(filter(None, [a.get("city"), " ".join(filter(None, [a.get("stateOrRegion"), a.get("postalCode")]))]))
    where = [a.get("name"), a.get("addressLine1"), a.get("addressLine2"), a.get("addressLine3"), place,
             a.get("countryCode") if a.get("countryCode") not in (None, "", "US") else ""] if ticket else [a.get("name"), place]
    rows = [("Ship by", ship_by(order)[0]), ("Service", level), ("Deliver by", deliver), ("Ship to", "<br>".join(e(x) for x in where if x))]
    out = "".join("<div><span class=sub>%s</span><br><b%s>%s</b></div>" % (k, " class=chk" if k == "Service" and fast else "", v if k == "Ship to" else e(v))
                  for k, v in rows if v)
    if ticket and s.get("instructions"):
        out += "<div class=tip>Delivery note: %s</div>" % e(s["instructions"])
    if status not in ("SHIPPED", "CANCELLED"):
        out += ("<a class='sc lbl' href='https://sellercentral.amazon.com/orders-v3/order/%s' target=_blank rel=noopener>Print Label &#8599;</a>"
                % quote(order["orderId"]))
    return "<aside class=shipinfo>%s</aside>" % out


def seller_central(oid):
    return "<a class=sc href='https://sellercentral.amazon.com/orders-v3/order/%s' target=_blank rel=noopener>Open in Seller Central &#8599;</a>" % quote(oid)


def ticket_html(order, items, folder, status=""):
    e = html.escape
    sb, _ = ship_by(order)
    out = ["<!doctype html><meta charset=utf-8><title>%s</title><style>%s</style>" % (e(order["orderId"]), CSS),
           # going back in history keeps the operator's place and filter; the link covers a ticket opened on its own
           "<a class=back href='../../index.html' onclick='if(history.length>1){history.back();return false}'>&#8592; Go back to orders</a>"
           "<div class=top><div><div class=oid>Order %s</div><div class=sub>Placed %s%s</div></div>%s<div class=ship>%s</div></div>%s"
           % (e(order["orderId"]), e((order.get("createdTime") or "")[:10]), " &middot; <b>%d items</b>" % len(items) if len(items) > 1 else "", seller_central(order["orderId"]),
              ("Ship by " + e(sb)) if sb else "", "<div class=cancel>CANCELLED ON AMAZON - DO NOT PRINT</div>" if status == "CANCELLED" else "") + "<div class=cols><div>"]
    for it in items:
        pi = job_line(it)
        label = "<div class=sub><b>Item %d of %d</b></div>" % (it["n"], len(items)) if len(items) > 1 else ""
        out.append("<div class=item>%s<div class=job><span class=qty>%s</span><span class=size>%s</span>"
                   "<span class=badge>%s</span></div><div class=how>%s</div><div class=title>%s<br>SKU %s</div>"
                   % (label, e(pi["count"]), e(pi["sz"]), e(pi["printer"]), pi["how"], e(it["title"]), e(it["sku"])))
        if it["warning"]:
            out.append("<div class=warn>%s</div>" % e(it["warning"]))
        low = low_quality(it, folder)
        if low:
            out.append("<div class=warn><b>%s</b></div>" % e(low_quality_text(low)))
        key, rest = clean_rows(it["details"])
        opts = options(it)
        key = opts + [r for r in key if r[1] not in {v for _, v in opts}]
        if key:
            out.append("<table class=q>" + "".join("<tr><td>%s</td><td><b>%s</b></td></tr>" % (e(k), e(v)) for k, v in key) + "</table>")
        prev, photos, sure = split_images(it)
        imgs = [(p, True) for p in prev] + [(p, False) for p in photos]
        if crop_tip(it):
            out.append("<div class=note>%s</div>" % e(crop_tip(it)))
        if imgs:
            out.append("<div class='imgs%s'>" % (" many" if len(imgs) > 4 else "") + "".join(
                "<figure%s><a href='%s'><img src='%s'></a><figcaption><b>%s</b> &middot; %s</figcaption></figure>"
                % (" class=main" if is_prev else "", e(p), e(p),
                   "PREVIEW - not a photo to print" if is_prev else "Customer photo" if sure else "Image", e(p.split("/")[-1])) for p, is_prev in imgs) + "</div>")
        if rest:
            out.append("<details><summary>All customization data (%d fields)</summary><table>%s</table></details>" % (
                len(rest), "".join("<tr><td>%s</td><td>%s</td></tr>" % (e(k), e(v)) for k, v in rest)))
        out.append("</div>")
    sheets = mini_sheets(items, folder)
    if sheets:
        out.append("<div class=item><div class=sub><b>4x6 sheets to print - cut each into four 2x3 prints</b></div>%s%s<div class='imgs many'>%s</div></div>" % (
            "<div class=warn><b>Amazon did not give a usable crop for some photos, so the middle of the photo was used. Compare with the preview.</b></div>"
            if any(crop is None for _, cells in sheets.values() for _, crop in cells) else "<div class=note>Cropped the way the customer set it. Compare with the preview.</div>",
            "<div class=note>%s</div>" % e(bars_tip(folder)) if bars_tip(folder) else "",
            "".join("<figure><a href='%s'><img src='%s'></a><figcaption>%s</figcaption></figure>" % (e(s), e(s), e(Path(s).stem)) for s in sheets if (folder / s).exists())))
    out.append("</div>%s</div>" % ship_panel(order, status, ticket=True))
    return "".join(out)


FINISH_RE = re.compile(r"pearl(?:escent)?|lust(?:er|re)|satin|gloss(?:y)?|matte?", re.I)

INDEX_CSS = """
body{margin:0;background:#f3f4f6}main{max-width:1100px;margin:0 auto;padding:0 16px 60px}
.bar{position:sticky;top:0;z-index:2;background:#fff;border-bottom:1px solid #bbb;padding:10px 16px}
.bar>div{max-width:1068px;margin:0 auto 8px;display:flex;gap:8px;flex-wrap:wrap;align-items:center}.bar>div:last-child{margin-bottom:0}
h1{font-size:22px;margin:0 auto 0 0}.left{font-size:17px}
button,select,input[type=search]{font:inherit;padding:6px 12px;border:1px solid #888;border-radius:6px;background:#fff;color:#111}
button{cursor:pointer}button.on{background:#111;color:#fff}input[type=search]{flex:1;min-width:180px}
#days a{padding:4px 12px;border:1px solid #888;border-radius:20px;color:#111;text-decoration:none;background:#fff}
#days a.late{background:#b00020;border-color:#b00020;color:#fff}#days a.today{background:#111;border-color:#111;color:#fff}
.day{scroll-margin-top:170px}.day h2{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap;font-size:22px;margin:26px 0 8px}
.day.late .when{color:#b00020}.prog{font-size:15px;font-weight:400;color:#444}
.order{background:#fff;border:1px solid #bbb;border-left:8px solid #888;border-radius:8px;margin:0 0 12px;padding:10px 14px;break-inside:avoid}
.order.part{border-left-color:#d48a00}.order.ready{border-left-color:#06c}.order.gone{border-left-color:#b00020}.order[data-gone='1'] .it{opacity:.45}.order[data-gone='1'] .it label,.order[data-shipped='1'] label{visibility:hidden}.order[data-shipped='1'] .it{opacity:.45}.order.done{border-left-color:#1a7f37;background:#eef8f0}
.when:empty{display:none}.head{display:flex;gap:12px;align-items:center;flex-wrap:wrap}.who{font-size:17px;font-weight:700}.head .st{margin-left:auto;font-weight:700}
.it{display:grid;grid-template-columns:170px 1fr auto auto;gap:14px;align-items:center;border-top:1px solid #ddd;padding:8px 0;margin-top:8px}
.split{font-size:18px;font-weight:700;color:#0b5cad}.strip{display:flex;flex-wrap:wrap;gap:8px;margin-top:6px}
.strip a{text-align:center;color:#111;text-decoration:none}.it .strip img{display:block;width:72px;height:72px}.it.ok .what{opacity:.5}.it img,.noimg{width:170px;height:150px;object-fit:contain;border:1px solid #999;background:#fff;font-size:12px}
.pic{text-decoration:none;text-align:center}.pic img{display:block}.pic.prev{border:5px solid #e67700;background:#e67700;color:#fff;border-radius:6px}
.pic.prev img{width:100%;border:0}.noimg{display:flex;align-items:center;justify-content:center;text-align:center;color:#b00020}
.n{font-size:22px;font-weight:800}.chk{color:#b00020;font-weight:700}.tip{background:#fff3b0;padding:2px 6px;border-radius:4px}
label.t{display:flex;gap:8px;align-items:center;font-weight:600;cursor:pointer;padding:8px 12px;border:1px solid #888;border-radius:6px;background:#fff}
label.t input{width:22px;height:22px;accent-color:#1a7f37}label.t:has(:disabled){opacity:.45;cursor:default}
.cols{display:grid;grid-template-columns:1fr 210px;gap:14px}.shipinfo{position:static;border:0;border-radius:0;border-left:1px solid #ddd;padding:8px 0 4px 14px;margin-top:8px;display:flex;flex-direction:column;gap:8px;font-size:15px}
.lbl{background:#e67700;text-align:center}.lbl:hover{background:#b35c00}.order[data-shipped='1'] .lbl,.order[data-gone='1'] .lbl{display:none}
.newbox{background:#fff3b0;border:2px solid #e67700;border-radius:8px;padding:10px 14px;margin:14px 0 0;font-size:16px}.newbox li{margin:6px 0}.newbox .sc{font-size:13px;padding:4px 10px}
[hidden]{display:none!important}
#none{font-size:18px;text-align:center;padding:40px}#nosave{margin:12px 0}
@media(max-width:700px){.cols{grid-template-columns:1fr}.shipinfo{border-left:0;border-top:1px solid #ddd;padding-left:0}.it{grid-template-columns:72px 1fr}.pic img,.noimg{width:72px;height:72px}.bar{position:static}}
@media print{body{background:#fff}.bar{position:static}.bar>div:not(:first-child),button{display:none}}
"""

# Ticks are kept in the browser (localStorage), keyed by order number, so re-making this page never loses them.
INDEX_JS = """
const $$=(q,r=document)=>[...r.querySelectorAll(q)], $=(q,r=document)=>r.querySelector(q);
const orders=$$('.order'), days=$$('.day'), filters=$$('#filters button');
let show='todo';
const get=k=>{try{return localStorage.getItem('photolab:'+k)==='1'}catch(e){return false}};
const set=(k,v)=>{try{v?localStorage.setItem('photolab:'+k,'1'):localStorage.removeItem('photolab:'+k)}catch(e){$('#nosave').hidden=false}};
const items=o=>$$('.it',o), box=x=>$('input',x), packed=o=>$('.packed',o);
const gone=o=>!!o.dataset.gone, shipped=o=>!!o.dataset.shipped, packKey=o=>o.dataset.id+(gone(o)?':setaside':':packed');
// Amazon saying shipped is the final word, so no ticks are needed for those.
const printed=o=>gone(o)||shipped(o)||items(o).every(i=>box(i).checked), done=o=>shipped(o)||printed(o)&&packed(o).checked;
const ymd=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
const plural=(n,w)=>n+' '+w+(n===1?'':'s');

function load(){
  orders.forEach(o=>{
    if(get(o.dataset.id+':reopen')) delete o.dataset.shipped;   // put back after Amazon said shipped, e.g. to resend a lost package
    items(o).forEach(i=>box(i).checked=get(i.dataset.key));packed(o).checked=get(packKey(o))});
}
function markOrder(o,on){
  items(o).forEach(i=>{box(i).checked=on;set(i.dataset.key,on)});
}
function refresh(){
  const now=new Date(), today=ymd(now), tomorrow=ymd(new Date(now.getFullYear(),now.getMonth(),now.getDate()+1)), left={};
  let choose=0;
  orders.forEach(o=>{
    const all=items(o), n=all.filter(i=>box(i).checked).length, p=packed(o);
    all.forEach(i=>{
      const on=box(i).checked; i.classList.toggle('ok',on);
      if(!on&&!gone(o)&&!shipped(o)){ if(i.dataset.total) left[i.dataset.printer]=(left[i.dataset.printer]||0)+ +i.dataset.total; else choose++; }
    });
    p.disabled=!printed(o);
    if(p.disabled&&p.checked){p.checked=false;set(packKey(o),false)}
    const s=done(o)?'done':gone(o)?'gone':n===all.length?'ready':n?'part':'new';
    o.className='order '+s;
    $('.st',o).textContent={done:shipped(o)?'\\u2713 Shipped on Amazon':gone(o)?'Cancelled - set aside':'\\u2713 Finished',gone:'CANCELLED',ready:'Printed - ready to pack',part:n+' of '+all.length+' items printed',new:'To print'}[s];
    $('.allp',o).hidden=gone(o)||shipped(o)||all.length<2||n===all.length;
    $('.reopen',o).hidden=!done(o);
  });
  const links=[];
  days.forEach(d=>{
    const os=$$('.order',d), fin=os.filter(done).length, rest=os.length-fin, k=d.dataset.day;
    const when=k==='9999'?'':k<today?(rest?'LATE':'Past'):k===today?'TODAY':k===tomorrow?'TOMORROW':'';
    d.classList.toggle('late',when==='LATE');
    $('.when',d).textContent=when;
    $('.prog',d).textContent=fin+' of '+plural(os.length,'order')+' finished';
    if(rest){
      const a=document.createElement('a'); a.href='#'+d.id; a.className=when.toLowerCase();
      a.textContent=(when?when+' \\u00b7 ':'')+d.dataset.label+' ('+rest+')'; links.push(a);
    }
  });
  $('#days').replaceChildren(...links);
  const parts=Object.keys(left).sort().map(k=>k+' '+left[k]);
  if(choose) parts.push(plural(choose,'item')+' with no count found');
  $('.left').textContent=parts.length?'Left to print: '+parts.join(' \\u00b7 '):'Everything is printed';
  const c={todo:orders.filter(o=>!done(o)).length,pack:orders.filter(o=>printed(o)&&!gone(o)&&!done(o)).length,
           check:orders.filter(o=>o.dataset.check&&!done(o)).length,done:orders.filter(done).length,all:orders.length};
  filters.forEach(b=>{b.textContent=b.dataset.name+' ('+c[b.dataset.f]+')';b.classList.toggle('on',b.dataset.f===show);b.setAttribute('aria-pressed',b.dataset.f===show)});
}
// Runs only when a filter changes, so an order does not jump off the screen the moment it is ticked.
function filter(){
  const words=$('#q').value.toLowerCase().split(/\\s+/).filter(Boolean), pr=$('#printer').value;
  orders.forEach(o=>{
    const st={todo:!done(o),pack:printed(o)&&!gone(o)&&!done(o),check:!!o.dataset.check&&!done(o),done:done(o),all:true}[show];
    o.hidden=!(st&&words.every(w=>o.dataset.find.includes(w))&&(!pr||items(o).some(i=>i.dataset.printer===pr)));
  });
  days.forEach(d=>d.hidden=$$('.order',d).every(o=>o.hidden));
  $('#none').hidden=orders.some(o=>!o.hidden);
  try{sessionStorage.setItem(location.pathname,JSON.stringify([show,$('#q').value,$('#printer').value]))}catch(e){}
}
document.addEventListener('change',e=>{
  const t=e.target, o=t.closest('.order');
  if(t.id==='printer') return filter();
  if(!o) return;
  set(t.classList.contains('packed')?packKey(o):t.closest('.it').dataset.key,t.checked);
  refresh();
});
document.addEventListener('click',e=>{
  const t=e.target;
  if(t.dataset.f){show=t.dataset.f;refresh();filter()}
  else if(t.classList.contains('allp')){markOrder(t.closest('.order'),true);refresh()}
  else if(t.classList.contains('reopen')){
    const o=t.closest('.order');
    if(!confirm('Put order '+o.dataset.id+' back to To do? Its Printed and Packed ticks will be cleared.')) return;
    markOrder(o,false);packed(o).checked=false;set(packKey(o),false);
    if(o.dataset.shipped){set(o.dataset.id+':reopen',true);delete o.dataset.shipped}
    refresh();
  }
  else if(t.closest('#days a')){   // the chosen day may be hidden by a filter
    show='todo';$('#q').value='';$('#printer').value='';refresh();filter();
  }
});
$('#q').addEventListener('input',filter);
addEventListener('storage',()=>{load();refresh()});   // keep two open tabs in step
addEventListener('focus',refresh);                    // "TODAY" moves on if the page stays open overnight
try{localStorage.setItem('photolab:test','1');localStorage.removeItem('photolab:test')}catch(e){$('#nosave').hidden=false}
// "Check Amazon now" asks Windows to run the check (the orderbench: link is made by Setup). A page opened
// from a file cannot see when it ends, so it reloads until the page has been rebuilt (data-at); it also reloads now and then
// to pick up the automatic checks.
function reload(){
  if(document.activeElement===$('#q'))return setTimeout(reload,60000);   // not while someone is typing a search
  sessionStorage.setItem('reload','1');location.reload();
}
let wait=JSON.parse(sessionStorage.getItem('checking')||'null');   // [the page's build time when the button was pressed, when]
if(wait&&(wait[0]!==$('#checked').dataset.at||Date.now()-wait[1]>120000)){
  if(wait[0]===$('#checked').dataset.at)$('#checkmsg').textContent='The check did not answer. Try again, or run Setup once on this computer.';
  sessionStorage.removeItem('checking');wait=null;
}
if(wait){$('#check').disabled=true;$('#check').textContent='Checking Amazon...'}
setTimeout(reload,wait?5000:300000);
$('#check').onclick=()=>{
  sessionStorage.setItem('checking',JSON.stringify([$('#checked').dataset.at,Date.now()]));
  $('#check').disabled=true;$('#check').textContent='Checking Amazon...';
  location.href='orderbench://check';setTimeout(reload,8000);
};
// Coming back from a ticket, or the page reloading itself, keeps the filter; a fresh open or F5 starts at To do so no order stays hidden by mistake.
if(performance.getEntriesByType('navigation')[0]?.type==='back_forward'||sessionStorage.getItem('reload')) try{
  sessionStorage.removeItem('reload');
  [show,$('#q').value,$('#printer').value]=JSON.parse(sessionStorage.getItem(location.pathname))}catch(e){}
load();refresh();filter();
"""


def finish_of(it):
    """Finish fixed by the product, else the customer's choice if it is unambiguous, else ''."""
    fixed = product_info(it["title"], it["sku"])["finish"]
    if fixed:
        return fixed
    found = set()
    for _, v in it["details"]:
        names = {m.lower()[:4] for m in FINISH_RE.findall(str(v))}
        if len(str(v)) <= 40 and len(names) == 1:
            found |= names
    names = {"pear": "Pearlescent", "lust": "Luster", "sati": "Satin", "glos": "Glossy", "matt": "Matte", "mat": "Matte"}
    found = {names[x] for x in found}
    return found.pop() if len(found) == 1 else ""


def index_item(oid, rel, it, folder):
    low = low_quality(it, folder)
    e = html.escape
    pi, info, finish = job_line(it), product_info(it["title"], it["sku"]), finish_of(it)
    prev, photos, sure = split_images(it)
    img = (prev + photos + [""])[0] if sure else ""
    ticket = "%s/job-ticket.html" % rel
    thumb = "<img loading=lazy src='%s/%s' alt='%s for item %d'>%s" % (
        rel, quote(img), "Preview" if prev else "Photo", it["n"], "<b>PREVIEW</b>" if prev else "") if img else (
        "<span class=noimg>%s</span>" % ("Preview not found" if photos else "No photo"))
    count, uneven = pi["count"], pi["split"].startswith("CHECK")
    split = "<div class=%s>%s</div>" % ("chk" if uneven else "split", e(pi["split"])) if pi["split"] else ""
    if pi["total"] is None:   # show what the customer picked so the operator can work it out here
        n = len(photos)
        split = "<div class=chk>%s - the number of prints was not found</div>" % (
            "%d photo%s uploaded" % (n, "" if n == 1 else "s") if sure else "%d images, preview not told apart from the photos" % n)
    split += "".join("<div>%s: <b>%s</b></div>" % (e(k), e(v)) for k, v in options(it)
                     if not re.search("finish", k, re.I) and not re.match(r"no\b", v, re.I))
    strip = "" if len(photos) < 2 else "<div class=strip>%s%s</div>" % ("".join(
        "<a href='%s/%s' target=_blank><img loading=lazy src='%s/%s' alt='Photo %d'>%s</a>" % (
            rel, quote(p), rel, quote(p), i, ("<b>x%d</b>" % pi["copies"][p] if p in pi["copies"] else "") + (" <b class=chk>%d dpi</b>" % low[p] if p in low else "")) for i, p in enumerate(photos[:24], 1)),
        "<span>+%d more on the ticket</span>" % (len(photos) - 24) if len(photos) > 24 else "")
    tips = "".join("<div><span class=tip>%s</span></div>" % e(x) for x in [info["note"]] if x)
    if crop_tip(it):
        tips = "<div><span class=tip>%s</span></div>" % e(crop_tip(it)) + tips
    if low:
        tips = "<div class=chk>%s</div>" % e(low_quality_text(low)) + tips
    if it["warning"] or not it["images"]:
        tips += "<div class=chk>CHECK: photo or details missing - open the ticket</div>"
    return ("<div class=it data-key='%s' data-printer='%s' data-total='%s'><a class='pic%s' href='%s'>%s</a>"
            "<div class=what><div class=n>%s &middot; %s</div>%s<div>Finish: <b>%s</b></div><div class=sub>%s</div>%s%s</div>"
            "<span class='badge s'>%s</span><label class=t><input type=checkbox> Printed</label></div>"
            % (e("%s:%s" % (oid, it["n"])), e(pi["printer"]), pi["total"] if pi["total"] is not None else "", " prev" if prev else "", ticket, thumb,
               e(count), e(pi["sz"]), split, e(finish or "see ticket"), e(it["title"].split(" | ")[0][:90]), strip, tips, e(pi["printer"])))


def waiting_box(waiting):
    """New Amazon orders that are not imported yet: the operator downloads a new report to get their photos."""
    if not waiting:
        return ""
    def placed(s):
        try:
            return "placed " + datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone().strftime("%b %d, %I:%M %p") + " - "
        except ValueError:
            return ""
    rows = "".join("<li><b>%s</b> - %s%s %s</li>" % (html.escape(w["orderId"]), placed(w.get("placed") or ""),
                   "ship by " + html.escape(w["shipBy"]) if w.get("shipBy") else "", seller_central(w["orderId"])) for w in waiting)
    return ("<div class=newbox><b>%d new order%s on Amazon not on this list yet.</b> Download a new order report in Seller Central and "
            "import it to get the photos.<ul>%s</ul></div>" % (len(waiting), "" if len(waiting) == 1 else "s", rows))


def build_index(out_file, order_files, title):
    """The operator's worklist: one card per order under its ship-by day, with Printed / Packed ticks."""
    e, base, days, printers = html.escape, out_file.parent, {}, set()
    amazon = load_status(order_files[0].parents[2]) if order_files else {"orders": {}}
    for f in order_files:
        d = json.loads(f.read_text(encoding="utf-8"))
        o, items = d["order"], d["items"]
        oid = o["orderId"]
        sb, key = ship_by(o)
        a = (o.get("recipient") or {}).get("deliveryAddress") or {}
        who = a.get("name") or (o.get("buyer") or {}).get("buyerName", "")
        rel = quote(f.parent.relative_to(base).as_posix())
        printers |= {job_line(it)["printer"] for it in items}
        status = amazon["orders"].get(oid, "")
        gone = status == "CANCELLED"
        check = gone or any(needs_check(it, f.parent) for it in items)
        find = " ".join([oid, who] + ["%s %s %s" % (it["sku"], it["title"], job_line(it)["sz"].replace(" ", "")) for it in items]).lower()
        card = ("<article class=order data-id='%s' data-gone='%s' data-shipped='%s' data-check='%s' data-find='%s'><div class=head><span class=who>%s</span>"
                "<a href='%s/job-ticket.html'>%s</a>%s%s<span class=st></span>%s<button class=allp>Mark all items printed</button><button class=reopen>Put back to To do</button>"
                "<label class=t><input type=checkbox class=packed> %s</label></div>%s<div class=cols><div>%s</div>%s</div></article>"
                % (e(oid), "1" if gone else "", "1" if status == "SHIPPED" else "", "1" if check else "", e(find), e(who), rel, e(oid),
                   "<span class='badge s'>%d items</span>" % len(items) if len(items) > 1 else "",
                   "", seller_central(oid),
                   "Set aside" if gone else "Packed", "<div class=cancel>CANCELLED ON AMAZON - DO NOT PRINT</div>" if gone else "",
                   "".join(index_item(oid, rel, it, f.parent) for it in items), ship_panel(o)))
        days.setdefault((key or "9999", sb or "No ship-by date"), []).append((o.get("createdTime", ""), card))
    body = ["<section class=day id='d%s' data-day='%s' data-label='%s'><h2><span class=when></span><span>%s</span>"
            "<span class=prog></span></h2>%s</section>"
            % (k, k, e(label), e(label if k == "9999" else "Ship by " + label), "".join(c for _, c in sorted(cards)))
            for (k, label), cards in sorted(days.items())]
    buttons = "".join("<button data-f=%s data-name='%s'>%s</button>" % (k, n, n) for k, n in (
        ("todo", "To do"), ("pack", "Ready to pack"), ("check", "Needs checking"), ("done", "Finished"), ("all", "All")))
    out_file.write_text(
        "<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>%s</title><style>%s%s</style>"
        "<div class=bar><div><h1>%s</h1><b class=left></b></div><div id=days></div><div id=filters>%s"
        "<select id=printer aria-label=Printer><option value=''>All printers</option>%s</select>"
        "<input type=search id=q placeholder='Search name, order number, size or SKU' aria-label=Search></div></div>"
        "<main>%s<p class=%s>%s</p><div id=nosave class=warn hidden>This browser is not saving your ticks. Open the page in Chrome or Edge, not in a private window.</div>"
        "%s<p id=none hidden>No orders here.</p></main><script>%s</script>"
        % (e(title), CSS, INDEX_CSS, e(title), buttons,
           "".join("<option>%s</option>" % e(p) for p in sorted(printers)), waiting_box(amazon.get("waiting")), "sub" if amazon.get("checked") else "warn",
           ("Amazon last checked: <b id=checked data-at=%d>%s</b>." % (time.time() * 1000, e(amazon["checked"])) if amazon.get("checked")
            else "Cancelled orders have not been checked<b id=checked data-at=%d></b>. Look in Seller Central before printing." % (time.time() * 1000))
           + " <button id=check>Check Amazon now</button> <span id=checkmsg></span>",
           "".join(body), INDEX_JS), encoding="utf-8")


def write_index(day_dir):
    build_index(day_dir / "index.html", sorted(day_dir.glob("*/order.json")), "Orders placed " + day_dir.name)
    build_index(day_dir.parent / "index.html", sorted(day_dir.parent.glob("*/*/order.json")), "Orders to print")


def print_files(order, items, folder):
    """{photo: path inside "To print"}, e.g. Noritsu/3.5x2.5 Glossy - Pat Lee - 113-.../2 copies of 3.5x2.5 Glossy - photo 2 of 4.jpg.
    Each order has its own folder (one per size and finish), so it is its own job on the Noritsu and can be checked alone."""
    jobs = [(it, job_line(it), split_images(it)[1]) for it in items]
    check = any(needs_check(it, folder) or set(photos) - set(pi["copies"]) for it, pi, photos in jobs)   # never split an order between the two places
    groups, low = {}, {}   # photos are numbered across all items that share a folder
    for it, pi, photos in jobs:
        if mini_cells(it, folder):   # printed as 4x6 sheets instead, below
            continue
        kind = "%s %s" % (pi["sz"].replace(" x ", "x").replace(" in", ""), finish_of(it) or "finish - see ticket")
        groups.setdefault((pi["printer"], kind), []).extend((src, pi["copies"].get(src)) for src in photos)
        low.update(low_quality(it, folder))
    clean = lambda x: re.sub(r'[<>:"/\\|?*]', "-", str(x)).strip(" .")
    out = {}
    for (printer, kind), photos in groups.items():
        job = "%s - %s - %s" % (kind, buyer_name(order), order["orderId"])
        for i, (src, n) in enumerate(photos, 1):
            # copies, size and finish first: the Noritsu job list reads left to right
            name = "%s of %s - photo %d of %d%s%s" % ("CHECK copies" if n is None else "1 copy" if n == 1 else "%d copies" % n,
                                                    kind, i, len(photos), " - LOW QUALITY" if src in low else "", Path(src).suffix)
            out[src] = "/".join(clean(x) for x in (["CHECK FIRST"] if check else []) + [printer, job, name])
    for src, (fin, _) in mini_sheets(items, folder).items():
        out[src] = "/".join(clean(x) for x in (["CHECK FIRST"] if check else []) + [
            "Noritsu", "2x3 %s - %s - %s" % (fin, buyer_name(order), order["orderId"]), "1 copy of %s - cut into 2x3.jpg" % Path(src).stem])
    return out


def remove_empty(folder, base):
    """Delete the folder, and those above it, if nothing is left inside."""
    while folder != base and folder.exists() and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


def fill_to_print(root):
    """Copy each photo once into "To print". A copy the operator deletes or moves after printing never comes back."""
    base, placed_f = root / "To print", root / "to_print.json"
    placed = json.loads(placed_f.read_text(encoding="utf-8")) if placed_f.exists() else {}
    status, seen = load_status(root)["orders"], set()
    for f in sorted(root.glob("*/*/order.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        oid = d["order"]["orderId"]
        seen.add(oid)
        mine = placed.setdefault(oid, {})
        gone = status.get(oid) in ("SHIPPED", "CANCELLED")
        if not gone:
            make_sheets(d["items"], f.parent)
        for src, rel in print_files(d["order"], d["items"], f.parent).items():
            old = mine.get(src)
            try:
                if gone:
                    if old:
                        (base / old).unlink(missing_ok=True)
                        remove_empty((base / old).parent, base)
                elif old is None and (f.parent / src).exists():
                    (base / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f.parent / src, base / rel)
                    mine[src] = rel
                elif old and old != rel and (base / old).exists():   # count, size or finish was corrected
                    (base / rel).parent.mkdir(parents=True, exist_ok=True)
                    (base / old).replace(base / rel)
                    remove_empty((base / old).parent, base)
                    mine[src] = rel
            except OSError as ex:   # e.g. open in the printer software; tried again next time
                log(f"Could not update the To print folder for {oid}: {ex}")
    for oid in set(placed) - seen:   # the order folder was deleted, so its customer photos must go too
        for rel in placed.pop(oid).values():
            (base / rel).unlink(missing_ok=True)
            remove_empty((base / rel).parent, base)
    placed_f.write_text(json.dumps(placed, indent=1), encoding="utf-8")


def rebuild(cfg):
    """Re-make every ticket and index from the saved order.json files (no downloading)."""
    root = Path(cfg["output_dir"])
    status = load_status(root)["orders"]
    fill_to_print(root)   # first: it builds the 2x3 sheets that the tickets show
    for f in sorted(root.glob("*/*/order.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        (f.parent / "job-ticket.html").write_text(
            ticket_html(d["order"], d["items"], f.parent, status.get(d["order"]["orderId"], "")), encoding="utf-8")
    for day in sorted(root.iterdir()):
        if day.is_dir() and any(day.glob("*/order.json")):
            write_index(day)
    log("Rebuilt all tickets and indexes.")


SAFE_WORDS = set("a an and border choose color colour copies copy count custom customer each finish gloss glossy how image in inch "
                 "inches luster lustre many matte no none number of option or original paper pearlescent per photo photos picture "
                 "pictures print prints qty quantity satin set size upload wallet with x yes".split())


def inspect(cfg, oid):
    """Show how a saved order's customization data is laid out, hiding anything the customer could have typed."""
    found = sorted(Path(cfg["output_dir"]).glob("*/%s_*/order.json" % oid))
    if not found:
        sys.exit("No saved order with that number.")
    for it in json.loads(found[-1].read_text(encoding="utf-8"))["items"]:
        print("\nItem %s  SKU %s  ordered %s" % (it["n"], it["sku"], it["qty"]))
        prev, _, sure = split_images(it)
        names = {p.split("/")[-1].lower(): i for i, (p, _) in enumerate(it["images"], 1)}
        for i, (p, _) in enumerate(it["images"], 1):
            print("  image %d: %s  (%s)" % (i, re.sub(r"[A-Za-z]+|[^\W\d_]+", lambda m: m[0] if m[0].lower() in SAFE_WORDS | set(TEMPLATE_HINTS) | {
                "jpg", "jpeg", "png", "tif", "tiff", "webp", "gif"} else "*", re.sub(r"\d{3,}", "#", p.split("/", 1)[-1])), "preview" if p in prev else "photo" if sure else "unknown"))
        for k, v in it["details"]:
            words = re.findall(r"[^\W\d_]+", v.lower())
            ok = len(v) <= 60 and set(words) <= SAFE_WORDS and not re.search(r"\d{4,}", v)
            hit = names.get(v.replace("\\", "/").split("/")[-1].lower())
            print("  %s = %s" % (k, "<image %d>" % hit if hit else v if ok else "<hidden, %d characters>" % len(v)))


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
def demo_zip(photos=1):   # 900x600 photos: fine for small prints, low quality from 8x10 up
    from PIL import Image
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, size, col in [("a0.png", (400, 500), (200, 220, 240))] + [
                ("a%d.jpg" % i, (900, 600), (60 * i % 256, 140, 90)) for i in range(1, photos + 1)]:
            b = io.BytesIO()
            Image.new("RGB", size, col).save(b, "PNG" if name.endswith("png") else "JPEG")
            z.writestr(name, b.getvalue())
        z.writestr("customization.json", json.dumps({"menu": {"label": "Quantity", "optionSelection": {"label": "1 Sets (8 prints)"}} if photos > 1 else {}, "snapshot": {"imageName": "a0.png"}, "uploads": [{"image": {"imageName": "a%d.jpg" % i}} for i in range(1, photos + 1)], "customizationInfo": {"surfaces": [{"areas": [
            {"Label": "Print Size", "optionValue": "8 x 10 in"}, {"Label": "Paper Finish", "optionValue": "Lustre"},
            {"Label": "Note", "text": "Demo data - the real file layout comes from Amazon"}]}]}}))
    return buf.getvalue()


def demo_mini_zip():
    """Six drawn photos for the 2x3 sheets. A red frame marks what the customer framed: a correct sheet shows none of it."""
    from PIL import Image, ImageDraw, ImageFont
    x, y, w, h = 100, 25, 220, 330   # the listing's box on Amazon's 400x400 template
    shots = [((1200, 1800), (0, 0, 1200, 1800), 0), ((1800, 1200), (700, 0, 1500, 1200), 0), ((2400, 3600), (1200, 300, 2400, 2100), 0),
             ((1200, 1800), (100, 150, 1100, 1650), 0.6), ((3000, 2000), (200, 100, 1400, 1900), 0), ((1500, 2250), (150, 225, 1350, 2025), 0)]
    buf, areas = io.BytesIO(), []
    with zipfile.ZipFile(buf, "w") as z:
        def add(name, im):
            b = io.BytesIO()
            im.save(b, "PNG" if name.endswith("png") else "JPEG", quality=92)
            z.writestr(name, b.getvalue())
        add("a0.png", Image.new("RGB", (400, 400), (200, 220, 240)))
        for i, (size, (l, t, r, b), turn) in enumerate(shots, 1):
            im = Image.new("RGB", size, (70, 70, 70))
            d = ImageDraw.Draw(im)
            for k in range(0, sum(size), 120):   # stripes: the part the customer cropped away
                d.line((k, 0, 0, k), fill=(110, 110, 110), width=30)
            if not turn:
                d.rectangle((l - 40, t - 40, r + 40, b + 40), fill=(230, 0, 0))
            d.rectangle((l, t, r, b), fill=(40 * i, 170, 250 - 35 * i))
            d.ellipse(((l + r) / 2 - (r - l) / 3, (t + b) / 2 - (r - l) / 3, (l + r) / 2 + (r - l) / 3, (t + b) / 2 + (r - l) / 3), fill="white")
            d.text(((l + r) / 2, (t + b) / 2), str(i), fill="black", anchor="mm", font=ImageFont.load_default((r - l) / 3))
            add("a%d.jpg" % i, im)
            s = w / (r - l)
            areas.append({"name": "Image %d" % i, "children": [{"image": {"imageName": "a%d.jpg" % i}}], "position": {"x": x, "y": y},
                          "dimension": {"width": w, "height": h},
                          "buyerPlacement": {"position": {"x": x - l * s, "y": y - t * s}, "dimension": {"width": size[0], "height": size[1]},
                                             "scale": {"scaleX": s, "scaleY": s}, "angleOfRotation": turn}})
        z.writestr("customization.json", json.dumps({"customizationData": {"children": [{"children": [{"children": areas}], "snapshot": {"imageName": "a0.png"}}]}}))
    return buf.getvalue()


def demo_orders():
    def order(n, name, days, *items):
        due = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%dT20:00:00Z")
        return {"orderId": "DEMO-%03d" % n, "createdTime": "2026-12-01T12:00:00Z", "buyer": {"buyerName": name},   # fixed date: re-running replaces the old demo
                "recipient": {"deliveryAddress": {"name": name, "addressLine1": "1 Main St", "city": "Plainfield",
                                                  "stateOrRegion": "NJ", "postalCode": "07060", "countryCode": "US"}},
                "fulfillment": {"shipByWindow": {"latestDateTime": due}},
                "shipping": {"level": "Expedited" if n == 2 else "Standard", "deliverBy": due, "instructions": "Leave at back door" if n == 2 else ""},
                "orderItems": [dict({"orderItemId": str(i), "quantityOrdered": q, "product": {"title": t, "sellerSku": "DEMO-%d-%d" % (n, i)}},
                                    **({"customizationUrl": "demo:%s" % (photo if photo == "mini" else int(photo))} if photo else {})) for i, (t, q, photo) in enumerate(items, 1)]}
    return [order(1, "Jane Sample", -1, ("Custom 8x10 Photo Print - Matte or Glossy Finish", 3, True)),
            order(2, "Sam Example", 0, ("Custom 8x20 Panoramic Photo Prints - Set of 2", 1, True), ("Austriya 16x20 Custom Photo Print", 1, True)),
            order(3, "Alex Test", 0, ("Custom 4x4 Photo Prints - Set of 20, Glossy Finish", 1, False)),
            order(4, "Pat Demo", 1, ("Custom Photo Magnets - 3.5L x 5W, Set of 4", 2, True)),
            order(5, "Chris Trial", 4, ("Custom 3.5x2.5 Wallet Photo Prints 8 Prints | choose 16, 24, 40, or 60", 1, 4)),
            order(6, "Morgan Mini", 2, ("Austriya 2x3 Mini Photo Prints - 6 Photos, 2 Copies Each - 12 Prints, Glossy", 1, "mini"))]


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


def load_status(root):
    """{"checked": "Dec 20 9:15 AM", "orders": {order number: Amazon status}} as of the last check."""
    f = root / "amazon_status.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"checked": "", "orders": {}}


def check_status(cfg, token, unshipped):
    """unshipped = {order number: order} from Amazon. Flags saved orders that were cancelled or shipped, and lists new orders
    that are not imported yet so the operator knows to download a new report."""
    root = Path(cfg["output_dir"])
    saved, failed, have = load_status(root), 0, set()
    for f in root.glob("*/*/order.json"):
        oid = json.loads(f.read_text(encoding="utf-8"))["order"]["orderId"]
        have.add(oid)
        if oid in unshipped:
            saved["orders"][oid] = "UNSHIPPED"
        elif saved["orders"].get(oid) not in ("SHIPPED", "CANCELLED"):   # those two are final
            try:
                o = api_get(f"/orders/2026-01-01/orders/{oid}", token, {"includedData": "FULFILLMENT"})["order"]
                saved["orders"][oid] = o["fulfillment"]["fulfillmentStatus"]
                if saved["orders"][oid] == "CANCELLED":
                    log(f"CANCELLED on Amazon: {oid} - do not print.")
            except Exception as ex:
                failed += 1
                log(f"Could not check order {oid} on Amazon: {ex}")
    saved["waiting"] = [{"orderId": oid, "placed": o.get("createdTime", ""), "shipBy": ship_by(o)[0]}
                        for oid, o in sorted(unshipped.items(), key=lambda x: ship_by(x[1])[1]) if oid not in have]
    if not failed:   # keep the old time if anything was missed, so the page never looks fresher than it is
        saved["checked"] = datetime.now().strftime("%b %d, %I:%M %p")
    (root / "amazon_status.json").write_text(json.dumps(saved, indent=1), encoding="utf-8")


def check_orders(cfg):
    if not cfg["refresh_token"]:
        sys.exit("Amazon credentials are missing in config.json, so cancelled orders cannot be checked.")
    token = lwa_token(cfg)
    check_status(cfg, token, {o["orderId"]: o for o in fetch_orders(cfg, token)})
    rebuild(cfg)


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
            "shipping": {"level": pick(r, "shipservicelevel"), "service": pick(r, "shipservicename"),
                         "deliverBy": pick(r, "latestdeliverydate"), "instructions": pick(r, "deliveryinstructions")},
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
            f = root / state[oid] / "order.json"   # still refresh shipping details, e.g. for orders saved before they were kept
            d = json.loads(f.read_text(encoding="utf-8"))
            if d["order"].get("shipping") != o["shipping"]:
                d["order"]["shipping"] = o["shipping"]
                f.write_text(json.dumps(d, indent=2), encoding="utf-8")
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
    if api is not None:
        check_status(cfg, token, api)
    rebuild(cfg)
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
    fill_to_print(root)
    log(f"Check complete: {new} new order(s).")
    if FLAGS["restricted"]:
        log("WARNING: this mode cannot download photos or customer details - Amazon has not approved this app for restricted data. "
            "Download an order report in Seller Central and drag it onto import_report.bat instead.")


TASK = "Austriya Amazon OrderBench - check Amazon"
# Desktop icons, the 15-minute check and the orderbench: link behind the worklist's "Check Amazon now" button. Values come in through environment variables, so paths with spaces or quotes are safe.
SETUP_PS = r"""
$sh = New-Object -ComObject WScript.Shell; $desk = [Environment]::GetFolderPath('Desktop')
foreach ($x in @(@('Austriya Amazon OrderBench - drop report here', $env:PL_DROP), @('Orders to print', $env:PL_INDEX))) {
  $l = $sh.CreateShortcut((Join-Path $desk ($x[0] + '.lnk'))); $l.TargetPath = $x[1]; $l.WorkingDirectory = $env:PL_DIR; $l.Save() }
$a = New-ScheduledTaskAction -Execute $env:PL_RUN -Argument $env:PL_ARGS -WorkingDirectory $env:PL_DIR
$t = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 15)
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName $env:PL_TASK -Action $a -Trigger $t -Settings $s -Force | Out-Null
$k = 'HKCU:\Software\Classes\orderbench'; New-Item -Force "$k\shell\open\command" | Out-Null
Set-ItemProperty $k '(default)' 'URL:Austriya Amazon OrderBench'; Set-ItemProperty $k 'URL Protocol' ''
Set-ItemProperty "$k\shell\open\command" '(default)' ('conhost.exe --headless schtasks.exe /run /tn "' + $env:PL_TASK + '"')
"""


def setup(cfg):
    """One-time setup on a computer: where orders go, desktop icons, the 15-minute Amazon check and the Check Amazon now button."""
    print("Austriya Amazon OrderBench setup\n")
    while True:
        ans = input("Where should orders be saved? Use the folder shared with the printer computers, e.g. \\\\LAB-PC\\Orders\n"
                    "Press Enter to use %s: " % cfg["output_dir"]).strip().strip('"')
        root = Path(ans or cfg["output_dir"])
        try:   # make sure this computer can really write there before saving it
            root.mkdir(parents=True, exist_ok=True)
            (root / ".photolab_test").write_text("ok")
            (root / ".photolab_test").unlink()
            break
        except OSError as ex:
            print("Cannot save orders there (%s). Check the path and that this computer may write to it.\n" % ex)
    saved = json.loads(CONFIG.read_text(encoding="utf-8-sig")) if CONFIG.exists() else dict(DEFAULTS)
    saved["output_dir"] = str(root)
    CONFIG.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    if getattr(sys, "frozen", False):   # the app: conhost --headless runs it with no window popping up
        run, args, drop = "conhost.exe", '--headless "%s" --check' % sys.executable, sys.executable
    else:
        run, args, drop = str(Path(sys.executable).with_name("pythonw.exe")), "photolab_desk.py --check", str(APP_DIR / "import_report.bat")
    env = dict(os.environ, PL_DROP=drop, PL_INDEX=str(root / "index.html"), PL_DIR=str(APP_DIR), PL_RUN=run, PL_ARGS=args, PL_TASK=TASK)
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", SETUP_PS], env=env, check=True)
    log(f"Setup done: orders go to {root}; desktop icons added; Amazon is checked every 15 minutes.")
    if not saved.get("refresh_token"):
        print("\nAmazon keys are missing: put the owner's config.json in %s. Until then new, shipped and cancelled orders are not checked." % APP_DIR)


def finish(cfg):
    """After an import by hand: show the worklist, and keep the app's window open so the operator can read it."""
    index = Path(cfg["output_dir"]) / "index.html"
    if index.exists():
        webbrowser.open(index.as_uri())
    if getattr(sys, "frozen", False):
        input("\nDone. Press Enter to close this window.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--poll", action="store_true", help="check Amazon every few minutes (cannot get photos yet)")
    ap.add_argument("--force", action="store_true", help="re-download orders already done")
    ap.add_argument("--rebuild", action="store_true", help="re-make tickets and indexes from saved orders")
    ap.add_argument("--check", action="store_true", help="ask Amazon which saved orders were cancelled or shipped")
    ap.add_argument("--report", metavar="FILE_OR_FOLDER", help="import a Seller Central order report")
    ap.add_argument("--probe", metavar="ORDER_ID", help="print the structure Amazon returns for one order")
    ap.add_argument("--inspect", metavar="ORDER_ID", help="show the layout of a saved order's choices with personal text hidden")
    ap.add_argument("--setup", action="store_true", help="one-time setup: orders folder, desktop icons, 15-minute Amazon check")
    ap.add_argument("dropped", nargs="?", help=argparse.SUPPRESS)   # a report dragged onto the app or its desktop icon
    a = ap.parse_args()
    cfg = load_config()
    if a.demo:
        cfg["output_dir"] = str(APP_DIR / "Demo_Orders")
        root = Path(cfg["output_dir"])
        root.mkdir(parents=True, exist_ok=True)
        (root / "amazon_status.json").write_text(json.dumps({"checked": "demo", "orders": {"DEMO-004": "CANCELLED"}}), encoding="utf-8")
        return run_once(cfg, demo=True, force=True)
    if a.rebuild:
        return rebuild(cfg)
    if a.check:
        try:
            return check_orders(cfg)
        except Exception as ex:   # the scheduled check runs with no window, so the log is the only place to see this
            log(f"ERROR during Amazon check: {ex}")
            raise
    if a.inspect:
        return inspect(cfg, a.inspect)
    if a.setup:
        return setup(cfg)
    if a.report or a.dropped:
        run_report(cfg, a.report or a.dropped)
        return finish(cfg)
    if a.probe:
        return probe(cfg, a.probe)
    if not (a.once or a.poll or a.force):   # default: import a downloaded order report
        ask_for_report(cfg)
        return finish(cfg)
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
