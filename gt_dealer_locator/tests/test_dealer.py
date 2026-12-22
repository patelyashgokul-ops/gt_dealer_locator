from psycopg2 import IntegrityError

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import mute_logger

from .common import DealerCase


class TestDealer(DealerCase):
    def effective(self, now=None):
        return self.Report._effective_status(self.branch, self.product, self.site, now)

    @mute_logger("odoo.sql_db")
    def invalid(self, model, **vals):
        with self.assertRaises((IntegrityError, ValidationError)):
            model.create(vals)

    def test_02_branch(self):
        self.assertEqual(self.branch.company_id, self.a)

    def test_03_multiple(self):
        self.assertEqual(self.north.partner_id, self.branch.partner_id)

    def test_04_code(self):
        self.invalid(self.Branch, **dict(self.vals, code=" sun "))

    def test_05_company_code(self):
        self.assertTrue(self.Branch.create(dict(company_id=self.b.id, partner_id=self.second.id,
                                                name="South", code="SUN")))

    def test_06_relations(self):
        team = self.env["crm.team"].create({"name": "Other", "company_id": self.b.id})
        for vals in (dict(team_id=team.id), dict(partner_id=self.second.id),
                     dict(website_ids=[Command.set(self.other.ids)]), dict(user_id=self.portal.id)):
            with self.assertRaises(ValidationError):
                self.branch.write(vals)
        with self.assertRaises(ValidationError):
            self.other.write({"gt_fallback_team_id": self.team.id})

    @mute_logger("odoo.sql_db")
    def test_07_coordinates(self):
        self.assertIsNone(self.branch._coordinates())
        self.branch.coordinates_set = True
        self.assertEqual(self.branch._coordinates(), (0, 0))
        for vals in (dict(latitude=-91), dict(longitude=181)):
            with self.assertRaises((IntegrityError, ValidationError)):
                self.branch.write(vals)

    def test_08_product(self):
        self.assertTrue(self.branch._covers(self.product))

    def test_09_category(self):
        self.rule.unlink()
        self.assertFalse(self.branch._covers(self.product))
        self.Rule.create(dict(branch_id=self.branch.id, kind="category", category_id=self.cat.id))
        self.assertTrue(self.branch._covers(self.product))
        self.report.unlink()
        self.assertEqual(self.effective(), "unknown")

    def test_10_invalid_targets(self):
        self.invalid(self.Rule, branch_id=self.north.id, kind="category")
        self.invalid(self.Rule, branch_id=self.north.id, category_id=self.cat.id)
        for extra in (dict(company_id=self.b.id), dict(active=False)):
            product = self.env["product.template"].create(dict(name="Invalid", **extra))
            self.invalid(self.Rule, **dict(self.line, product_id=product.id))
            self.invalid(self.Report, **dict(self.line, product_id=product.id))

    def test_11_duplicate(self):
        self.invalid(self.Rule, **self.line)

    def test_12_territory(self):
        self.assertTrue(self.area._matches(self.country, postal_code="001 A"))
        self.assertFalse(self.area._matches(self.env.ref("base.ca"), postal_code="001 A"))
        self.invalid(self.Area, country_id=self.country.id, branch_id=self.branch.id, postal_code="001   a")

    def test_13_postal(self):
        self.assertEqual(self.area.postal_code, "001 A")

    def test_14_state(self):
        self.invalid(self.Area, country_id=self.env.ref("base.ca").id, branch_id=self.branch.id,
                     state_id=self.country.state_ids[0].id)

    def test_15_report(self):
        self.assertEqual(self.report.verified_by, self.env.user)

    def test_16_duplicate(self):
        self.invalid(self.Report, **self.line)

    def test_17_fresh(self):
        self.assertEqual(self.effective(), "available")
        self.assertEqual(self.effective(self.stale_time), "unknown")
        self.assertEqual(self.Report._effective_status(self.north, self.product, self.site), "unknown")

    def test_18_exclusion(self):
        self.Rule.create(dict(branch_id=self.branch.id, kind="category", category_id=self.cat.id))
        self.rule.supported = False
        self.assertEqual(self.effective(), "unknown")
        with self.assertRaises(ValidationError):
            self.report.action_verify()

    def test_19_future(self):
        with self.assertRaises(AccessError):
            self.report.verified_at = self.stale_time
        with self.assertRaises(ValidationError):
            self.old.unlink()
            self.Report.sudo().with_context(install_demo=True).create(
                dict(self.line, branch_id=self.north.id, verified_at=self.stale_time))

    def test_20_incomplete(self):
        with self.assertRaises(ValidationError):
            self.north.action_publish()

    @mute_logger("odoo.sql_db")
    def test_21_archive(self):
        self.branch.active = False
        with self.assertRaises((IntegrityError, ValidationError)):
            self.branch.action_publish()

    def test_22_coordinator(self):
        b = self.branch.with_user(self.coord)
        self.assertTrue(b.coverage_ids and b.territory_ids)
        with self.assertRaises(AccessError):
            b.action_publish()
        with self.assertRaises(AccessError):
            b.read(["recipient_email"])
        with self.assertRaises(AccessError):
            self.site.with_user(self.coord).write({"gt_fresh_days": 1})
        r = self.report.with_user(self.coord)
        r.write({"status": "unavailable"})
        self.assertEqual(r.verified_by, self.coord)
        with self.assertRaises(AccessError):
            r.with_context(install_demo=True).write({"verified_by": self.manager.id})
        with self.assertRaises(AccessError):
            r.unlink()
        self.old.unlink()
        report = self.Report.with_user(self.coord).with_context(default_verified_at=self.stale_time).create(
            dict(self.line, branch_id=self.north.id))
        self.assertLess(report.verified_at, self.stale_time)

    def test_23_manager(self):
        branch = self.branch.with_user(self.manager)
        branch.action_publish()
        self.assertTrue(branch.published)
        branch.action_unpublish()
        branch.write({"recipient_email": "new@example.invalid"})
        with self.assertRaises(AccessError):
            branch.unlink()

    def denied(self, user):
        for model in (self.Branch, self.Rule, self.Area, self.Report, self.env["gt.dealer.settings"]):
            with self.assertRaises(AccessError):
                model.with_user(user).search([])

    def test_24_staff(self):
        self.denied(self.staff)

    def test_25_public(self):
        self.denied(self.public)

    def test_26_portal(self):
        self.denied(self.portal)

    def test_27_isolation(self):
        other = self.Branch.create(dict(company_id=self.b.id, partner_id=self.second.id, name="B", code="B"))
        for user in (self.coord, self.manager):
            with self.assertRaises(AccessError):
                other.with_user(user).read(["name"])
        with self.assertRaises(AccessError):
            self.other.with_user(self.manager).action_gt_policy()

    def test_28_policy(self):
        action = self.site.with_user(self.manager).action_gt_policy()
        wizard = self.env[action["res_model"]].with_user(self.manager).browse(action["res_id"])
        wizard.gt_fresh_days = 12
        wizard.action_save()
        self.assertEqual(self.site.gt_fresh_days, 12)
        self.assertEqual(self.other.gt_fresh_days, 7)
        self.assertEqual(self.effective(self.stale_time), "available")

    def test_29_import(self):
        result = self.Area.with_user(self.manager).load(
            ["branch_id/.id", "country_id/.id", "state_id/.id"],
            [[str(self.branch.id), str(self.env.ref("base.ca").id), str(self.country.state_ids[0].id)]])
        self.assertFalse(result["ids"])
        self.assertTrue(result["messages"])
        self.branch.action_publish()
        for record in (self.area, self.rule, self.product, self.partner, self.team):
            with self.assertRaises(ValidationError):
                record.write({"active": False})

    def test_backend_views(self):
        for user in (self.manager, self.coord):
            for model in (self.Branch, self.Rule, self.Area, self.Report):
                views = model.with_user(user).get_views([(False, t) for t in ("list", "form", "search")])
                self.assertIn("form", views["views"])
                if model == self.Branch:
                    self.assertEqual("recipient_email" in views["views"]["form"]["arch"], user == self.manager)

    def test_inline_publication(self):
        branch = self.Branch.with_user(self.manager).create(dict(
            self.vals, code="INLINE", published=True,
            coverage_ids=[Command.create({"product_id": self.product.id})],
            territory_ids=[Command.create({"country_id": self.country.id})]))
        self.assertTrue(branch.published)
        self.assertEqual(branch.action_reports()["context"]["default_branch_id"], branch.id)
        with self.assertRaises(ValidationError):
            branch.territory_ids.unlink()

    def test_company_injection(self):
        with self.assertRaises(ValidationError):
            self.Area.with_user(self.manager).create(dict(
                branch_id=self.branch.id, country_id=self.country.id, company_id=self.b.id))
        area = self.Area.with_user(self.manager).with_context(default_company_id=self.b.id).create(
            dict(branch_id=self.branch.id, country_id=self.country.id))
        self.assertEqual(area.company_id, self.a)

    def test_scoped_category(self):
        extra = self.env["website"].create({"name": "Second A", "company_id": self.a.id})
        self.branch.write({"website_ids": [Command.link(extra.id)]})
        self.cat.website_id = self.site
        self.rule.unlink()
        self.Rule.create(dict(branch_id=self.branch.id, kind="category", category_id=self.cat.id))
        self.assertEqual(self.effective(), "available")
        self.assertEqual(self.Report._effective_status(self.branch, self.product, extra), "unknown")
        with self.assertRaises(ValidationError):
            self.cat.website_id = self.other
