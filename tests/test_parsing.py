"""Run from the repo folder:  python -m unittest discover tests"""
import sys, unittest
from pathlib import Path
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


if __name__ == "__main__":
    unittest.main()
