from odoo.tools.binary import BinaryBytes
import logging
from time import perf_counter
from datetime import timedelta
from io import BytesIO

from lxml import html
from PIL import Image
from unittest.mock import patch

from odoo import Command, fields
from odoo.tests import HttpCase, tagged

from ..models.matcher import distance, normalize
from .common import DealerCase


class DiscoveryCase(DealerCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Branch.search([("published", "=", True), ("website_ids", "in", cls.site.ids)]).action_unpublish()
        cls.site.write(dict(gt_locator_enabled=True, gt_fallback_team_id=cls.team.id))
        cls.product.is_published = True
        cls.branch.action_publish()
        cls.matcher = cls.env["gt.dealer.matcher"]

    def find(self, **query):
        return self.matcher._match(self.site, {k: str(v) for k, v in query.items()})

    def select(self, **query):
        return self.matcher._validate_selection(self.site, self.branch.id,
                                                {k: str(v) for k, v in query.items()})

    def category_rule(self, **values):
        return self.Rule.create(dict(dict(branch_id=self.branch.id, category_id=self.cat.id,
                                          kind="category"), **values))

    def publish_north(self):
        self.Area.create(dict(branch_id=self.north.id, country_id=self.country.id))
        self.north.action_publish()


class TestMatching(DiscoveryCase):
    def test_01_06_scope_and_56_recheck(self):
        self.assertTrue(self.select()["eligible"])
        other = self.env["website"].create(dict(name="Sibling", company_id=self.a.id,
                                                 gt_locator_enabled=True, gt_fallback_team_id=self.team.id))
        self.assertFalse(self.matcher._match(other, {})["rows"])
        team = self.env["crm.team"].create(dict(name="Other", company_id=self.b.id))
        self.other.write(dict(gt_locator_enabled=True, gt_fallback_team_id=team.id))
        self.assertFalse(self.matcher._match(self.other, {})["rows"])
        self.branch.action_unpublish()
        self.assertFalse(self.select()["eligible"])
        self.assertFalse(self.find()["rows"])
        self.branch.active = False
        self.assertFalse(self.find()["rows"])
        self.site.gt_locator_enabled = False
        self.assertEqual(self.find()["reason"], "disabled")

    def test_07_12_23_57_precedence(self):
        query = dict(product=self.product.id)
        exclusion = self.category_rule(supported=False)
        self.assertTrue(self.select(**query)["eligible"])
        self.category_rule(category_id=self.env["product.public.category"].create({"name": "Other"}).id)
        self.rule.active = False
        self.assertFalse(self.select(**query)["eligible"])
        extra = self.env["product.public.category"].create(dict(name="Panels"))
        self.product.public_categ_ids = [Command.link(extra.id)]
        self.category_rule(category_id=extra.id)
        self.assertFalse(self.select(**query)["eligible"])
        exclusion.active = False
        self.assertTrue(self.select(**query)["eligible"])
        self.rule.write(dict(active=True, supported=False))
        self.assertFalse(self.select(**query)["eligible"])
        self.assertFalse(self.find(category=extra.id, available=1)["rows"])

    def test_13_16_visibility(self):
        self.assertTrue(self.find(category=self.cat.id, available=1)["rows"])
        self.report.status = "unavailable"
        self.assertFalse(self.find(category=self.cat.id, available=1)["rows"])
        self.product.is_published = False
        self.assertEqual(self.find(product=self.product.id)["reason"], "product_not_visible")
        self.assertFalse(self.find(category=self.cat.id)["rows"])
        other = self.env["product.template"].create(dict(name="Hidden", company_id=self.b.id, is_published=True))
        self.assertFalse(self.find(product=other.id)["rows"])
        self.site.ecommerce_access = "logged_in"
        self.product.is_published = True
        self.assertFalse(self.find(product=self.product.id)["rows"])

    def test_17_22_58_freshness(self):
        pid = self.product.id
        self.assertEqual(self.select(product=pid)["availability"], "available")
        with patch.object(fields.Datetime, "now", return_value=self.report.verified_at + timedelta(days=7)):
            self.assertEqual(self.select(product=pid)["availability"], "unknown")
            self.assertFalse(self.find(product=pid, available=1)["rows"])
        self.report.status = "unavailable"
        self.assertEqual(self.select(product=pid)["availability"], "unavailable")
        self.assertFalse(self.find(product=pid, available=1)["rows"])
        self.report.unlink()
        self.assertEqual(self.select(product=pid)["availability"], "unknown")
        self.assertFalse(self.find(product=pid, available=1)["rows"])

    def test_24_31_territories(self):
        us = self.country.id
        ca = self.env.ref("base.state_us_5")
        self.assertEqual(self.select(country=us)["territory"], "location_incomplete")
        self.assertTrue(self.select(country=us, postal=" 001   a ")["eligible"])
        self.assertFalse(self.select(country=self.env.ref("base.ca").id, postal="001 A")["eligible"])
        self.area.write(dict(state_id=ca.id, city=" Test ", postal_code=False))
        self.assertFalse(self.select(country=us, city="test")["eligible"])
        self.assertTrue(self.select(country=us, state=ca.id, city="test")["eligible"])
        self.assertFalse(self.select(country=us, state=ca.id, city="different")["eligible"])
        with self.assertRaises(ValueError):
            self.find(country=self.env.ref("base.ca").id, state=ca.id)
        self.Area.create(dict(branch_id=self.branch.id, country_id=self.env.ref("base.ca").id))
        self.area.write(dict(state_id=False, city=False))
        self.assertTrue(self.select(country=us)["eligible"])
        self.area.active = False
        self.assertFalse(self.select(country=us)["eligible"])
        self.assertEqual(self.select()["territory"], "unspecified")

    def test_32_38_distance(self):
        self.assertAlmostEqual(distance((0, 0), (0, 1)), 111.195, places=3)
        self.assertEqual(distance((-1, 0), (-1, 0)), 0)
        self.assertAlmostEqual(distance((0, 179), (0, -179)), 222.390, places=3)
        for invalid in [True, "0", None, float("nan"), float("inf"), 91, -91]:
            with self.assertRaises(ValueError):
                distance((invalid, 0), (0, 0))
        self.assertIsNone(self.find(lat=0, lon=0)["rows"][0]["km"])
        self.assertFalse(self.find(lat=0, lon=0, radius=10)["rows"])

    def test_39_43_ranking(self):
        self.publish_north()
        self.assertIn(f"/{self.branch.id}", self.find(size=1)["rows"][0]["profile"])
        self.assertIn(f"/{self.north.id}", self.find(size=1, page=2)["rows"][0]["profile"])
        self.assertEqual(self.find(size=200)["q"]["size"], 24)
        self.north.write(dict(public_name="Near", latitude=0, longitude=0, coordinates_set=True))
        q = dict(lat=0, lon=0, product=self.product.id)
        self.assertEqual(self.find(**q, sort="nearest")["rows"][0]["name"], "Near")
        self.assertEqual(self.find(**q)["rows"][0]["name"], "Central")

    def test_59_volume(self):
        batch = self.Branch.create([dict(self.vals, code=f"SCALE{i}", public_name=f"Dealer {i:03d}")
                                    for i in range(99)])
        self.Rule.create([dict(self.line, branch_id=i) for i in batch.ids])
        self.Area.create([dict(branch_id=i, country_id=self.country.id) for i in batch.ids])
        batch.action_publish()
        self.env.invalidate_all()
        start = perf_counter()
        before = self.env.cr.sql_log_count
        result = self.find(product=self.product.id)
        queries = self.env.cr.sql_log_count - before
        logging.getLogger(__name__).info("100 published branches in %.1f ms, %s SQL queries",
                                         (perf_counter() - start) * 1000, queries)
        self.assertEqual(result["total"], 100)
        self.assertEqual(len(result["rows"]), 12)
        self.assertLess(queries, 80)

    def test_input(self):
        for data in ({"company_id": "1"}, {"product": []}, {"page": "10001"}, {"city": "x"*101},
                     {"lat": "0"}, {"lon": "181", "lat": "0"}, {"lat": "nan", "lon": "inf"},
                     {"category": "-1"}, {"radius": "5"}, {"sort": "id"}, {"available": "1"}):
            with self.assertRaises(ValueError):
                normalize(data)


@tagged("-at_install", "post_install")
class TestPublic(DiscoveryCase, HttpCase):
    def test_44_53_public(self):
        base = "/dealer-locator"
        path = f"{base}/dealer/{self.branch.id}"
        stream = BytesIO()
        Image.new("RGB", (400, 200), "blue").save(stream, "PNG")
        self.branch.image = BinaryBytes(stream.getvalue())
        image = self.url_open(path + "/image")
        self.assertEqual(image.status_code, 200)
        self.assertLessEqual(Image.open(BytesIO(image.content)).width, 320)
        self.branch.description = "<script>privateTest()</script>"
        for url in (base, path, base + "?product=" + str(self.product.id)):
            response = self.url_open(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn("Central", response.text)
            if url != base:
                self.assertIn("Reported Available", response.text)
                self.assertIn("Verified", response.text)
            self.assertIn("https://www.google.com/maps/dir/", response.text)
            for secret in ("desk@example.invalid", "Dealer desk", "<script>privateTest()", "recipient_email"):
                self.assertNotIn(secret, response.text)
            self.assertIn("no-store", response.headers["Cache-Control"])
        for query in ("?product=bad", "?category=-1", "?website_id=2", "?lat=1&lon=2", "?product=9999999"):
            response = self.url_open(base + query)
            self.assertIn(response.status_code, (200, 400))
            self.assertNotIn("View Dealer", response.text)
        self.assertEqual(self.url_open(path + "/image?field=recipient_email").status_code, 404)
        self.branch.action_unpublish()
        for url in (path, path + "/image"):
            self.assertEqual(self.url_open(url).status_code, 404)
        self.site.gt_locator_enabled = False
        self.assertEqual(self.url_open(base).status_code, 404)

    def test_post_and_private_context(self):
        base = "/dealer-locator"
        form = html.fromstring(self.url_open(base).content)
        token = form.xpath("//input[@name='csrf_token']/@value")[0]
        for invalid in ({"lat": "NaN", "lon": "0"}, {"lat": "0", "lon": "inf"},
                        {"city": "x"*101}, {"company_id": "1"}, {"page": "99999999"}):
            res = self.url_open(base, data=dict(invalid, csrf_token=token))
            self.assertEqual(res.status_code, 400)
            self.assertNotIn("View Dealer", res.text)
        res = self.url_open(base, data=dict(csrf_token=token, city="<script>evil()</script>"))
        self.assertNotIn("<script>evil()", res.text)
        self.product.is_published = False
        self.assertEqual(self.url_open(f"{base}/dealer/{self.branch.id}?product={self.product.id}").status_code, 404)
        self.branch.action_unpublish()
        self.branch.active = False
        self.assertEqual(self.url_open(f"{base}/dealer/{self.branch.id}").status_code, 404)

    def test_47_cross_company(self):
        team = self.env["crm.team"].create(dict(name="Remote", company_id=self.b.id))
        self.manager.company_ids = [Command.link(self.b.id)]
        other = self.Branch.create(dict(self.vals, company_id=self.b.id, website_ids=[Command.set(self.other.ids)],
                                        team_id=team.id))
        self.Area.create(dict(branch_id=other.id, country_id=self.country.id))
        self.Rule.create(dict(self.line, branch_id=other.id))
        other.action_publish()
        self.assertEqual(self.url_open(f"/dealer-locator/dealer/{other.id}").status_code, 404)

    def test_54_55_product_page(self):
        response = self.url_open(self.product.website_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn(f"/dealer-locator?product={self.product.id}", response.text)
        self.assertIn("across all variants", response.text)



