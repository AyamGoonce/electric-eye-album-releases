import unittest

from engine.ecm_catalogue import candidate, parse_catalogue, parse_product_date


class EcmCatalogueTests(unittest.TestCase):
    card = '''
    <ul><li class="product product_cat-jazz">
      <a class="woocommerce-LoopProduct-link" href="https://ecmrecords.com/product/album/">
       <div class="cover_wrapper"><img src="https://ecm-server.de/cover.webp" alt="Album"></div>
       <div class="woocommerce-loop-product__head">
        <div class="woocommerce-loop-product__artist loop artist">Artist</div>
        <h2 class="woocommerce-loop-product__title">Album</h2>
       </div>
      </a>
      <div class="loop ecm-meta-wrapper"><span class="loop ecm_no">ECM 2999</span>
       <span class="loop ecm_release_date">January 2027</span></div>
    </li></ul>'''

    def test_future_catalogue_card_retains_month_and_metadata(self):
        from datetime import date
        item, = parse_catalogue(self.card, today=date(2026, 12, 5))
        self.assertEqual(item["release_month"], "2027-01")
        row = candidate(item, "2027-01-22")
        self.assertEqual(row["catalogue_number"], "ECM 2999")
        self.assertEqual(row["genre_evidence"][0]["label"], "jazz")
        self.assertEqual(row["artwork"][0]["usage_rights"], "link_only")

    def test_past_catalogue_card_is_excluded(self):
        from datetime import date
        self.assertEqual(parse_catalogue(self.card, today=date(2027, 2, 1)), [])

    def test_product_date_requires_one_consistent_exact_date(self):
        self.assertEqual(parse_product_date(
            '<p>Release date: 22.01.2027</p><p>Original Release Date 22.01.2027</p>'),
            "2027-01-22")
        self.assertIsNone(parse_product_date(
            '<p>Release date: 22.01.2027</p><p>Release date: 29.01.2027</p>'))


if __name__ == "__main__":
    unittest.main()
