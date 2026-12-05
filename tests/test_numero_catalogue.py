from datetime import date
import unittest

from engine.numero_catalogue import parse_catalogue


class NumeroCatalogueTests(unittest.TestCase):
    fixture = '''
    <section id="HeroCarousel-test">
      <wm-main><div class="swiper-wrapper">
        <div class="swiper-slide" data-btn-url="/products/future">
          <img src="//numerogroup.com/cover.png" alt="cover">
        </div>
        <div class="swiper-slide" data-btn-url="/products/single">
          <img src="//numerogroup.com/single.png" alt="cover">
        </div>
      </div></wm-main>
      <wm-aside><div class="swiper-wrapper">
        <div class="swiper-slide" data-btn-url="/products/future" data-btn-label="Pre-Order">
          <span class="hero-eyebrow">Pre-Order &middot; Release Date: Jan 22, 2027</span>
          <h2>Various Artists<br><span>Future Album</span></h2>
          <span class="cat-number">NUM123</span><div class="product-tags">LP / DIGITAL</div>
        </div>
        <div class="swiper-slide" data-btn-url="/products/single" data-btn-label="Pre-Order">
          <span class="hero-eyebrow">Pre-Order &middot; Release Date: Jan 23, 2027</span>
          <h2>Artist<br><span>Single</span></h2>
          <span class="cat-number">NUM45</span><div class="product-tags">45</div>
        </div>
      </div></wm-aside>
    </section>'''

    def test_dated_album_preorders_retain_catalogue_and_artwork(self):
        row, = parse_catalogue(self.fixture, today=date(2026, 12, 5))
        self.assertEqual(row["artist"], "Various Artists")
        self.assertEqual(row["title"], "Future Album")
        self.assertEqual(row["date"], "2027-01-22")
        self.assertEqual(row["catalogue_number"], "NUM123")
        self.assertEqual(row["artwork"][0]["url"],
                         "https://numerogroup.com/cover.png")

    def test_past_and_non_album_formats_are_excluded(self):
        self.assertEqual(parse_catalogue(self.fixture, today=date(2027, 2, 1)), [])

    def test_explicit_anniversary_edition_is_preserved_as_reissue(self):
        html = self.fixture.replace("Future Album",
                                    "Future Album (50th Anniversary Edition)")
        row, = parse_catalogue(html, today=date(2026, 12, 5))
        self.assertEqual(row["edition"], "reissue")


if __name__ == "__main__":
    unittest.main()
