"""Run from the repo folder:  python -m unittest discover tests"""
import csv, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import photolab_desk as p


class ProductParsing(unittest.TestCase):
    def test_set_of_2_panoramic(self):
        i = p.product_info("Austriya 8x20 Custom Panoramic Photo Prints - set of 2 | panoramic photo prints")
        self.assertEqual((i["size"], i["pack"], i["printer"]), ((8.0, 20.0), 2, "Noritsu"))

    def test_wallet_customer_chooses_count(self):
        i = p.product_info("Austriya Custom 3.5x2.5 Wallet Photo Prints, Glossy/Matte 8 Prints | Upload your photos and choose 16, 24, 40, or 60 personalized")
        self.assertIsNone(i["pack"])

    def test_large_goes_to_canon(self):
        self.assertEqual(p.product_info("Austriya 16x20 Custom Photo Print")["printer"], "Canon")

    def test_magnet(self):
        i = p.product_info("Custom Photo Magnets - 3.5L x 5W Personalized Fridge Magnets, Set of 4 | x")
        self.assertEqual((i["magnet"], i["size"], i["pack"], i["printer"]), (True, (3.5, 5.0), 4, "Magnet"))

    def test_pack_and_single_finish(self):
        i = p.product_info("Glossy Photo Prints - 5 Pack - Glossy (4 x 6 in)")
        self.assertEqual((i["size"], i["pack"], i["finish"]), ((4.0, 6.0), 5, "Glossy"))

    def test_two_finishes_means_customer_chooses(self):
        self.assertEqual(p.product_info("Custom 8x10 Photo Print - Matte or Glossy Finish")["finish"], "")


class Dates(unittest.TestCase):
    def test_ship_by_is_pacific(self):
        self.assertEqual(p.ship_by({"fulfillment": {"shipByWindow": {"latestDateTime": "2026-12-15T07:59:59Z"}}})[1], "2026-12-14")


class ReportImport(unittest.TestCase):
    def test_build_orders_groups_items(self):
        rows = [{"order-id": "1", "sku": "A", "product-name": "x", "quantity-purchased": "2", "recipient-name": "Pat", "customized-url": "https://example.com/z"},
                {"order-id": "1", "sku": "B", "product-name": "y", "quantity-purchased": "1", "recipient-name": "Pat"}]
        o = p.build_orders(rows, None)
        self.assertEqual((len(o), len(o[0]["orderItems"])), (1, 2))
        self.assertIn("customizationUrl", o[0]["orderItems"][0])

    def test_duplicate_item_ids_are_ignored(self):
        row = {"order-id": "1", "order-item-id": "9", "sku": "A", "product-name": "x", "quantity-purchased": "1"}
        self.assertEqual(len(p.build_orders([row, dict(row)], None)[0]["orderItems"]), 1)


def item(n, title="Custom 8x10 Photo Print", **kw):
    return dict({"n": n, "title": title, "sku": "", "qty": 1, "images": [["item1/preview.png", "Customer's cropped template"]],
                 "details": [], "warning": ""}, **kw)


WALLET = "Custom 3.5x2.5 Wallet Photo Prints 8 Prints | choose 16, 24, 40, or 60"


def photos(n):
    return [["item1/preview.png", "Customer's cropped template"]] + [["item1/%d.jpg" % i, "Original upload"] for i in range(n)]


def menu(*choices):
    """Details the way Amazon's JSON flattens for menus the customer picked from."""
    return [x for i, (label, v) in enumerate(choices) for x in ([["c [%d] > label" % i, label], ["c [%d] > optionSelection > label" % i, v]])]


def placed(*boxes):
    """Details for photos 0.jpg, 1.jpg... at (file, x) with 100x100 boxes."""
    return [r for i, (f, x) in enumerate(boxes) for r in (
        ["b [%d] > children [1] > image > imageName" % i, f], ["b [%d] > position > x" % i, str(x)], ["b [%d] > position > y" % i, "0"],
        ["b [%d] > dimension > width" % i, "100"], ["b [%d] > dimension > height" % i, "100"])]


class Counts(unittest.TestCase):
    def total(self, title, n, *choices, **kw):
        return p.job_line(item(1, title, images=photos(n), details=menu(*choices), **kw))

    def test_wallet_choice_is_split_across_photos(self):
        j = self.total(WALLET, 4, ("Quantity (8-Pack Sets)", "1 Sets (8 prints) - Upload 1 Photo (2 Copies)"))
        self.assertEqual((j["total"], j["split"]), (8, "4 photos x 2 copies each"))

    def test_choice_overrides_the_fixed_count(self):
        self.assertEqual(self.total("5x5 Prints, Set of 2", 2, ("Option Dropdown 1", "10 prints (5 sets)"))["total"], 10)
        self.assertEqual(self.total("8x10 Photo Print", 1, ("Number of Copies", "5 copies ($3.75 each)"))["total"], 5)
        self.assertEqual(self.total("5x5 Prints, Set of 2", 2, ("Quantity", "3 sets"))["total"], 6)
        self.assertEqual(self.total("8x10 Photo Print", 1, ("Number of Copies", "5 copies"), qty=2)["total"], 10)

    def test_no_choice_uses_the_product_count(self):
        self.assertEqual(self.total("5x5 Prints, Set of 2", 2, ("Paper Finish", "Premium Matte"))["total"], 2)

    def test_unclear_choice_is_never_guessed(self):
        self.assertIsNone(self.total(WALLET, 4)["total"])
        self.assertIsNone(self.total("8x10 Photo Print", 1, ("Quantity", "Pack 3"))["total"])
        self.assertIsNone(self.total("8x10 Photo Print", 1, ("A", "8 prints"), ("B", "16 prints"))["total"])

    def test_uneven_photos_are_flagged(self):
        self.assertTrue(self.total("4x4 Prints - Set of 20", 3)["split"].startswith("CHECK"))

    def test_photo_used_in_several_boxes(self):
        j = p.job_line(item(1, "2x3 Prints - Set of 4", images=photos(2), details=placed(("0.jpg", 0), ("0.jpg", 100), ("0.jpg", 200), ("1.jpg", 300))))
        self.assertEqual(j["copies"], {"item1/0.jpg": 3, "item1/1.jpg": 1})

    def test_stacked_or_own_box(self):
        self.assertTrue(p.stacked(item(1, images=photos(2), details=placed(("0.jpg", 0), ("1.jpg", 2)))))
        self.assertFalse(p.stacked(item(1, images=photos(2), details=placed(("0.jpg", 0), ("1.jpg", 100)))))


class ProductSheet(unittest.TestCase):
    def test_every_row_is_usable(self):
        with open(p.APP_DIR / "products.csv", encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), len({r["sku"] for r in rows}), "duplicate SKU")
        for r in rows:
            with self.subTest(sku=r["sku"]):
                self.assertTrue(r["prints_per_unit"].isdigit() or r["prints_per_unit"] == "choose")
                self.assertTrue(r["printer"])
                self.assertTrue(p.size_of(r["size"]) or r["printer"] == "Drinkware")

    def test_sheet_corrects_misleading_titles(self):
        i = p.product_info("Passport Photo Prints 35 x 45 mm", "Q0-JIKB-5KT8")
        self.assertEqual((i["size"], i["pack"], i["printer"]), ((1.38, 1.77), 2, "Noritsu"))


class Preview(unittest.TestCase):
    """Five files with meaningless names: one preview and four uploads."""
    FILES = [["item1/%s.jpg" % x, "Original upload"] for x in "abcde"]
    UPLOADS = [["c [%d] > image > imageName" % i, x + ".jpg"] for i, x in enumerate("abde")]

    def test_snapshot_in_json_is_the_preview(self):
        it = item(1, WALLET, images=self.FILES, details=self.UPLOADS + [["c > snapshot > imageName", "c.jpg"]] + menu(("Copies", "2 Copies")))
        self.assertEqual(p.split_images(it)[0], ["item1/c.jpg"])
        self.assertEqual((p.job_line(it)["total"], p.job_line(it)["split"]), (8, "4 photos x 2 copies each"))

    def test_file_the_json_does_not_name_is_the_preview(self):
        self.assertEqual(p.split_images(item(1, images=self.FILES, details=self.UPLOADS))[0], ["item1/c.jpg"])

    def test_unknown_preview_never_gives_a_count_from_copies(self):
        it = item(1, WALLET, images=self.FILES, details=menu(("Copies", "2 Copies")))
        self.assertIsNone(p.job_line(it)["total"])
        self.assertTrue(p.job_line(item(1, "4x4 Prints - Set of 20", images=self.FILES))["split"].startswith("CHECK"))


class LowQuality(unittest.TestCase):
    def ppi(self, title, w, h):
        from PIL import Image
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "item1").mkdir()
            Image.new("1", (w, h)).save(Path(t) / "item1" / "0.jpg")
            return list(p.low_quality(item(1, title, images=photos(1)), Path(t)).values())

    def test_small_print(self):
        self.assertEqual(self.ppi("8x10 Photo Print", 1250, 1000), [125])   # landscape photo on a portrait size
        self.assertEqual(self.ppi("8x10 Photo Print", 1600, 2000), [])

    def test_large_print_needs_less(self):
        self.assertEqual(self.ppi("24x36 Photo Print", 2880, 4320), [])
        self.assertEqual(self.ppi("24x36 Photo Print", 1200, 1800), [50])

    def test_worklist_and_ticket_show_it(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t) / "day" / "A1"
            (folder / "item1").mkdir(parents=True)
            Image.new("1", (800, 1000)).save(folder / "item1" / "0.jpg")
            it = item(1, "8x10 Photo Print", images=photos(1))
            (folder / "order.json").write_text(json.dumps({"order": {"orderId": "A1"}, "items": [it]}))
            p.build_index(Path(t) / "index.html", [folder / "order.json"], "T")
            h = (Path(t) / "index.html").read_text(encoding="utf-8")
            self.assertIn("about 100 dots per inch", h)
            self.assertIn("data-id='A1' data-gone='' data-shipped='' data-check=''", h)   # warned, but 100 is not low enough to hold
            self.assertIn("about 100 dots per inch", p.ticket_html({"orderId": "A1"}, [it], folder))
            self.assertEqual(p.print_files({"orderId": "A1"}, [it], folder)["item1/0.jpg"],
                             "Noritsu/8x10 finish - see ticket - customer - A1/1 copy of 8x10 finish - see ticket - photo 1 of 1 - LOW QUALITY.jpg")
            Image.new("1", (790, 990)).save(folder / "item1" / "0.jpg")
            p.pixels.cache_clear()
            self.assertTrue(p.needs_check(it, folder))   # 99 dpi: held

    def test_unreadable_photo_does_not_crash(self):
        self.assertEqual(p.low_quality(item(1, images=photos(1)), Path("nowhere")), {})


class ToPrint(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.folder = self.root / "day" / "A1"
        (self.folder / "item1").mkdir(parents=True)
        for i in range(2):
            Image.new("1", (2000, 2500)).save(self.folder / "item1" / ("%d.jpg" % i))

    def files(self, n=1, qty=1, status="UNSHIPPED", details=()):
        it = item(1, "8x10 Photo Print Matte", images=photos(n), qty=qty, details=list(details))
        order = {"orderId": "A1", "buyer": {"buyerName": "Pat Lee"}, "fulfillment": {"shipByWindow": {"latestDateTime": "2026-12-22T07:59:59Z"}}}
        (self.folder / "order.json").write_text(json.dumps({"order": order, "items": [it]}))
        (self.root / "amazon_status.json").write_text(json.dumps({"checked": "", "orders": {"A1": status}}))
        p.fill_to_print(self.root)
        base = self.root / "To print"
        return sorted(f.relative_to(base).as_posix() for f in base.rglob("*") if f.is_file())

    def test_name_says_what_to_print(self):
        self.assertEqual(self.files(qty=3), ["Noritsu/8x10 Matte - Pat Lee - A1/3 copies of 8x10 Matte - photo 1 of 1.jpg"])
        self.assertTrue((self.folder / "item1" / "0.jpg").exists())

    def test_several_photos(self):
        self.assertEqual(self.files(n=2, qty=2), ["Noritsu/8x10 Matte - Pat Lee - A1/1 copy of 8x10 Matte - photo %d of 2.jpg" % i for i in (1, 2)])

    def test_unsure_or_retouch_goes_to_check_first(self):
        self.assertEqual(self.files(n=2, qty=3)[0], "CHECK FIRST/Noritsu/8x10 Matte - Pat Lee - A1/CHECK copies of 8x10 Matte - photo 1 of 2.jpg")
        self.assertTrue(self.files(n=2, qty=2, details=menu(("Enhance or Restore Photo", "Restore my photo")))[0].startswith("CHECK FIRST/"))
        self.assertFalse(self.files(n=2, qty=2, details=menu(("Enhance or Restore Photo", "No changes - print as is")))[0].startswith("CHECK"))

    def test_orders_and_sizes_never_share_a_folder(self):
        def folders(oid, *items):
            return {r.rsplit("/", 1)[0] for r in p.print_files({"orderId": oid}, list(items), self.folder).values()}
        a, b = item(1, "8x10 Photo Print Matte", images=photos(1)), item(2, "5x7 Photo Print Matte", images=[["item2/0.jpg", "Original upload"]])
        self.assertFalse(folders("A1", a) & folders("B2", a))
        self.assertEqual(len(folders("A1", a, b)), 2)

    def test_items_of_one_size_share_a_folder_and_numbering(self):
        a = item(1, "8x10 Photo Print Matte", images=photos(1))
        b = item(2, "8x10 Photo Print Matte", images=[["item2/0.jpg", "Original upload"]])
        self.assertEqual(sorted(p.print_files({"orderId": "A1"}, [a, b], self.folder).values()),
                         ["Noritsu/8x10 Matte - customer - A1/1 copy of 8x10 Matte - photo %d of 2.jpg" % i for i in (1, 2)])

    def test_one_doubtful_item_holds_the_whole_order(self):
        a = item(1, "8x10 Photo Print Matte", images=photos(1))
        b = item(2, "5x7 Photo Print Matte", images=[["item2/0.jpg", "Original upload"]], warning="problem")
        self.assertTrue(all(r.startswith("CHECK FIRST/") for r in p.print_files({"orderId": "A1"}, [a, b], self.folder).values()))

    def test_corrected_count_renames(self):
        self.files(qty=1)
        self.assertEqual(self.files(qty=2), ["Noritsu/8x10 Matte - Pat Lee - A1/2 copies of 8x10 Matte - photo 1 of 1.jpg"])

    def test_printed_file_does_not_come_back(self):
        (self.root / "To print" / self.files()[0]).unlink()
        self.assertEqual(self.files(), [])
        self.assertEqual(self.files(qty=2), [])

    def test_cancelled_shipped_or_deleted_order_is_removed(self):
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(self.files(status="CANCELLED"), [])
        self.assertEqual(list((self.root / "To print").iterdir()), [])   # no empty job left behind

    def test_deleted_order_takes_its_photos_along(self):
        self.files()
        p.shutil.rmtree(self.folder)
        p.fill_to_print(self.root)
        self.assertEqual([f for f in (self.root / "To print").rglob("*") if f.is_file()], [])


class Setup(unittest.TestCase):
    def test_asks_again_until_the_folder_can_be_written(self):
        with tempfile.TemporaryDirectory() as t:
            good = Path(t) / "Orders"
            (Path(t) / "afile").write_text("x")   # a file, so a folder cannot be made inside it
            answers = iter([str(Path(t) / "afile" / "Orders"), '"%s"' % good])
            with mock.patch.object(p, "CONFIG", Path(t) / "config.json"), mock.patch("builtins.input", lambda *_: next(answers)), \
                 mock.patch.object(p.subprocess, "run") as run, mock.patch.object(p, "log"), mock.patch("builtins.print"):
                p.setup(dict(p.DEFAULTS))
            self.assertEqual(json.loads((Path(t) / "config.json").read_text())["output_dir"], str(good))
            env = run.call_args.kwargs["env"]
            self.assertEqual((env["PL_INDEX"], env["PL_TASK"]), (str(good / "index.html"), p.TASK))
            self.assertTrue(env["PL_ARGS"].endswith("--check"))


class Config(unittest.TestCase):
    def test_config_saved_by_notepad_with_a_bom_still_loads(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "config.json"
            f.write_text('{"output_dir": "X"}', encoding="utf-8-sig")
            with mock.patch.object(p, "CONFIG", f):
                self.assertEqual(p.load_config()["output_dir"], "X")


class AmazonStatus(unittest.TestCase):
    def check(self, answer, before=None):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            for oid in ("A1", "B2"):
                (root / "day" / oid).mkdir(parents=True)
                (root / "day" / oid / "order.json").write_text(json.dumps({"order": {"orderId": oid}, "items": [item(1)]}))
            if before:
                (root / "amazon_status.json").write_text(json.dumps(before))
            with mock.patch.object(p, "api_get", side_effect=answer) as api, mock.patch.object(p, "log"):
                p.check_status({"output_dir": t}, "token", {"A1": {}, "N9": {"createdTime": "2026-12-24T22:00:00Z"}})
            p.build_index(root / "index.html", sorted(root.glob("*/*/order.json")), "T")
            return p.load_status(root), api.call_count, (root / "index.html").read_text(encoding="utf-8")

    def test_cancelled_order_is_flagged(self):
        s, calls, h = self.check(lambda *a: {"order": {"fulfillment": {"fulfillmentStatus": "CANCELLED"}}})
        self.assertEqual((s["orders"], calls), ({"A1": "UNSHIPPED", "B2": "CANCELLED"}, 1))
        self.assertIn("data-id='B2' data-gone='1' data-shipped='' data-check='1'", h)
        self.assertIn("data-id='A1' data-gone='' data-shipped='' data-check=''", h)

    def test_shipped_order_is_marked(self):
        _, _, h = self.check(lambda *a: {"order": {"fulfillment": {"fulfillmentStatus": "SHIPPED"}}})
        self.assertIn("data-id='B2' data-gone='' data-shipped='1'", h)

    def test_new_order_not_imported_is_listed(self):
        s, _, h = self.check(lambda *a: {"order": {"fulfillment": {"fulfillmentStatus": "UNSHIPPED"}}})
        self.assertEqual([w["orderId"] for w in s["waiting"]], ["N9"])
        self.assertIn("1 new order on Amazon not on this list yet", h)
        self.assertIn("orders-v3/order/N9", h)

    def test_failed_check_keeps_the_old_time(self):
        s, _, _ = self.check(RuntimeError("down"), {"checked": "old", "orders": {}})
        self.assertEqual(s["checked"], "old")


class Extract(unittest.TestCase):
    def test_leftover_files_are_not_counted(self):
        with tempfile.TemporaryDirectory() as t:
            dest = Path(t) / "item1"
            dest.mkdir()
            (dest / "old.jpg").write_bytes(b"x")
            images, _ = p.extract(p.demo_zip(4), dest)
            self.assertEqual(len(images), 5)


class Index(unittest.TestCase):
    def build(self, *orders):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            for oid, due, items in orders:
                (root / "day" / oid).mkdir(parents=True)
                (root / "day" / oid / "order.json").write_text(json.dumps({"items": items, "order": {
                    "orderId": oid, "buyer": {"buyerName": "Pat O'Test <b>"},
                    "fulfillment": {"shipByWindow": {"latestDateTime": due}}}}), encoding="utf-8")
            p.build_index(root / "index.html", sorted(root.glob("*/*/order.json")), "T")
            return (root / "index.html").read_text(encoding="utf-8")

    def test_dashboard_tiles_and_print_job_groups(self):
        page = self.build(("A1", "2026-12-15T07:59:59Z", [item(1, "8x10 Photo Print Matte"), item(2, "5x7 Photo Print Glossy")]))
        for tile in ("data-f=todo", "data-p='Noritsu'", "data-f=pack", "data-f=check", "data-f=gone", "data-f=done", "data-f=all"):
            self.assertIn("<button class=tile %s>" % tile, page)
        self.assertIn("data-due='2026-12-14' data-duel='Mon Dec 14' data-job='Noritsu - 5x7 Glossy + Noritsu - 8x10 Matte'", page)
        self.assertIn("<button data-v=job>Print job</button>", page)

    def test_warning_levels(self):
        page = self.build(("A1", "2026-12-15T07:59:59Z", [item(1, "8x10 Photo Print Matte", images=[]), item(2, WALLET)]))
        self.assertIn("<div class=blk>DO NOT PRINT YET: photo or details missing - open the ticket</div>", page)
        self.assertIn("the number of prints was not found</div>", page)
        self.assertIn("data-block='photo or details missing - open the ticket'", page)
        self.assertIn("<details class=sub><summary>Product details</summary>8x10 Photo Print Matte<br>SKU ", page)

    def test_ticket_matches_the_worklist(self):
        opt = [["a > label", "Option Dropdown 1"], ["a > optionSelection > label", "10 prints (5 sets)"], ["a > amount", "5"], ["a > name", "x"]]
        magnet = item(1, "Custom Photo Magnet 4x4", details=opt)
        self.assertEqual(p.headline(magnet), "10 magnets &middot; 4 x 4 in")          # magnets have no finish
        self.assertEqual(p.job_name(magnet), "Magnet - 4x4")
        page = self.build(("A1", "2026-12-15T07:59:59Z", [magnet]))
        self.assertNotIn("Option Dropdown 1", page)                                   # the count is already in the headline
        t = p.ticket_html({"orderId": "A1"}, [magnet, item(2, "8x10 Photo Print Matte", images=[])], Path("nowhere"))
        self.assertIn("<td>Option Dropdown 1</td><td><b>10 prints (5 sets)</b></td>", t)   # the ticket keeps the choice
        self.assertNotIn("amount", t.split("<details>")[0])   # raw Amazon fields stay in the fold
        self.assertIn("<div class=blk>DO NOT PRINT YET: No photo was found for this item.</div>", t)

    def test_open_folder_link_only_opens_order_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            order = Path(tmp) / "2026-12-15" / "A1_Some Buyer"
            order.mkdir(parents=True)
            (order / "order.json").write_text("{}")
            self.assertIn("href='orderbench://open/2026-12-15/A1_Some%20Buyer'", p.ticket_html({"orderId": "A1"}, [], order))
            with mock.patch("os.startfile", create=True) as start, mock.patch.object(p, "log"):
                p.open_link({"output_dir": tmp}, "orderbench://open/2026-12-15/A1_Some%20Buyer/")
                start.assert_called_once_with(order.resolve())
                for bad in ("orderbench://open/2026-12-15", "orderbench://open/../../Windows", "orderbench://open/C:/Windows", "orderbench://run/calc"):
                    p.open_link({"output_dir": tmp}, bad)
                start.assert_called_once()
            job = Path(tmp) / "To print" / "Noritsu" / "8x10 Matte - Some Buyer - A1"
            job.mkdir(parents=True)
            (job / "1.jpg").write_text("x")
            (order / "order.json").write_text('{"order": {"orderId": "A1"}}')
            (Path(tmp) / "to_print.json").write_text(json.dumps({"A1": {"item1/1.jpg": "Noritsu/8x10 Matte - Some Buyer - A1/1.jpg", "item1/2.jpg": "Noritsu/gone/2.jpg"}}))
            with mock.patch("os.startfile", create=True) as start:
                p.open_link({"output_dir": tmp}, "orderbench://open/2026-12-15/A1_Some%20Buyer")
                start.assert_called_once_with(job.resolve())   # the To print folder that still has files

    def test_check_button_replaces_the_bat_file(self):
        page = self.build(("A1", "2026-12-15T07:59:59Z", [item(1)]))
        self.assertIn("<button id=check>Check Amazon now</button>", page)
        self.assertIn("order-reports-and-feeds/reports?ref_=ngs_nav' target=_blank rel=noopener>Get order report", page)
        self.assertIn("<b id=checked data-at=", page)
        self.assertNotIn("check_orders.bat", page)

    def test_days_in_order_and_undated_last(self):
        h = self.build(("A1", "", [item(1)]), ("B2", "2026-12-16T20:00:00Z", [item(1)]), ("C3", "2026-12-15T20:00:00Z", [item(1)]))
        pos = [h.index("data-day='%s'" % d) for d in ("2026-12-15", "2026-12-16", "9999")]
        self.assertEqual(pos, sorted(pos))

    def test_each_item_has_its_own_tick(self):
        h = self.build(("A1", "", [item(1), item(2, qty=3)]))
        self.assertIn("data-key='A1:1' data-printer='Noritsu' data-total='1'", h)
        self.assertIn("data-key='A1:2' data-printer='Noritsu' data-total='3'", h)

    def test_ship_panel(self):
        o = {"orderId": "A1", "shipping": {"level": "Expedited", "service": "Exp US D2D Dom", "deliverBy": "", "instructions": "Leave <at> door"},
             "recipient": {"deliveryAddress": {"name": "Pat", "addressLine1": "1 Elm St", "city": "Newark", "stateOrRegion": "NJ", "postalCode": "07102"}}}
        h = p.ship_panel(o)
        self.assertIn("<b class=chk>Expedited</b>", h)
        self.assertIn("<b>Pat<br>1 Elm St<br>Newark, NJ 07102</b>", h)   # full address, to check the label against
        self.assertNotIn("door", h)   # delivery note only on the ticket
        self.assertIn("orders-v3/order/A1' target=_blank", h)
        t = p.ship_panel(o, ticket=True)
        self.assertIn("<b>Pat<br>1 Elm St<br>Newark, NJ 07102</b>", t)
        self.assertIn("Leave &lt;at&gt; door", t)
        self.assertNotIn("chk", p.ship_panel(dict(o, shipping={"level": "Standard", "service": "Std US D2D Dom"})))
        self.assertNotIn("Print Label", p.ship_panel(o, "SHIPPED"))
        self.assertIn("Print Label", p.ticket_html(o, [], Path("nowhere")))

    def test_report_keeps_shipping_details(self):
        rows = [{"order-id": "1", "sku": "A", "ship-service-level": "Expedited", "latest-delivery-date": "2026-12-30T07:59:59Z",
                 "delivery-Instructions": "Gate code 12"}]
        self.assertEqual(p.build_orders(rows, None)[0]["shipping"],
                         {"level": "Expedited", "service": "", "deliverBy": "2026-12-30T07:59:59Z", "instructions": "Gate code 12"})

    def test_missing_photo_needs_checking_and_names_are_escaped(self):
        h = self.build(("A1", "", [item(1, images=[])]))
        self.assertIn("data-check='1'", h)
        self.assertNotIn("O'Test <b>", h)

    def test_check_note_in_sheet_flags_the_order(self):
        self.assertIn("data-check='1'", self.build(("A1", "", [item(1, sku="BQ-H9BR-ZM57")])))
        self.assertIn("data-check=''", self.build(("A1", "", [item(1)])))

    def test_finish(self):
        self.assertEqual(p.finish_of(item(1, details=[["Paper Finish", "Lustre"]])), "Luster")
        self.assertEqual(p.finish_of(item(1, details=[["Finish", "Matte"], ["x", "Glossy"]])), "")
        self.assertEqual(p.finish_of(item(1, details=[["Options", "Matte or Glossy"]])), "")


class MiniSheets(unittest.TestCase):
    """2x3 mini prints are too small for the Noritsu: four go on one 4x6 sheet, cropped the way the customer set it."""
    MINI = "Austriya 2x3 Custom Mini Photo Prints - Glossy - 8 Prints"

    def setUp(self):
        from PIL import Image
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.folder = self.root / "day" / "A1"
        (self.folder / "item1").mkdir(parents=True)
        im = Image.new("RGB", (400, 600), "red")
        im.paste((0, 255, 0), (200, 0, 400, 300))   # the customer zoomed in on this green corner
        im.save(self.folder / "item1" / "0.png")
        p.pixels.cache_clear()

    def files(self, details):
        it = item(1, self.MINI, images=[["item1/preview.png", "Customer's cropped template"], ["item1/0.png", "Original upload"]], details=details)
        (self.folder / "order.json").write_text(json.dumps({"order": {"orderId": "A1", "buyer": {"buyerName": "Pat Lee"}}, "items": [it]}))
        p.fill_to_print(self.root)
        base = self.root / "To print"
        return sorted(f.relative_to(base).as_posix() for f in base.rglob("*") if f.is_file())

    BOX = [["b > c > image > imageName", "0.png"], ["b > position > x", "10"], ["b > position > y", "10"],
           ["b > dimension > width", "100"], ["b > dimension > height", "150"]]
    ZOOM = [["b > buyerPlacement > position > x", "-90"], ["b > buyerPlacement > position > y", "10"],
            ["b > buyerPlacement > dimension > width", "400"], ["b > buyerPlacement > dimension > height", "600"],
            ["b > buyerPlacement > scale > scaleX", "0.5"], ["b > buyerPlacement > scale > scaleY", "0.5"], ["b > buyerPlacement > angleOfRotation", "0"]]

    def test_only_plain_mini_prints(self):
        self.assertTrue(p.is_mini(item(1, self.MINI)))
        self.assertFalse(p.is_mini(item(1, "Austriya Custom 2x3 Retro Style Photo Prints, Set of 8 with Personalized Text (2x3)")))
        self.assertFalse(p.is_mini(item(1, "Custom 4x6 Mini Photo Prints")))

    def test_sheets_use_the_customers_crop(self):
        from PIL import Image
        names = self.files(self.BOX + self.ZOOM)
        self.assertEqual(names, ["Noritsu/2x3 Glossy - Pat Lee - A1/1 copy of 4x6 Glossy - sheet %d of 2 - cut into 2x3.jpg" % i for i in (1, 2)])
        with Image.open(self.root / "To print" / names[0]) as sheet:
            self.assertEqual(sheet.size, (1200, 1800))
            for spot in ((20, 20), (580, 880), (620, 920), (1180, 1780)):   # corners of the first and last print
                r, g, b = sheet.getpixel(spot)
                self.assertTrue(g > 200 and r < 60, spot)

    def test_black_bars_are_flagged_but_still_printed(self):
        from PIL import Image
        im = Image.new("RGB", (400, 600), "black")   # like a phone screenshot: bars above and below the picture
        im.paste((0, 255, 0), (0, 150, 400, 450))
        im.save(self.folder / "item1" / "0.png")
        full = self.BOX + [[k, {"-90": "10", "0.5": "0.25"}.get(v, v)] for k, v in self.ZOOM]
        self.assertFalse(self.files(full)[0].startswith("CHECK"))
        self.assertIn("Black or blank bars at the edge of sheet 1 of 2, print 1;", p.bars_tip(self.folder))

    def test_clean_photos_have_no_bars_flag(self):
        self.files(self.BOX + self.ZOOM)
        self.assertEqual(p.bars_tip(self.folder), "")

    def test_no_crop_from_amazon_is_centred_and_checked(self):
        self.assertTrue(all(n.startswith("CHECK FIRST/Noritsu/2x3 Glossy") for n in self.files(self.BOX)))
        self.assertIn("middle of the photo was used", (p.ticket_html({"orderId": "A1"}, json.loads(
            (self.folder / "order.json").read_text())["items"], self.folder)))


if __name__ == "__main__":
    unittest.main()
