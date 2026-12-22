from datetime import timedelta

from odoo import Command, fields
from odoo.tests.common import TransactionCase, new_test_user


class DealerCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.a = cls.env.company
        cls.b = cls.env["res.company"].create({"name": "Example B"})
        cls.site = cls.env["website"].search([("company_id", "=", cls.a.id)], limit=1)
        cls.other = cls.env["website"].create({"name": "Site B", "company_id": cls.b.id})
        cls.manager = new_test_user(cls.env, login="dealer_manager", groups="gt_dealer_locator.group_manager")
        cls.coord = new_test_user(cls.env, login="dealer_coord", groups="gt_dealer_locator.group_coordinator")
        cls.staff = new_test_user(cls.env, login="dealer_staff")
        cls.portal = new_test_user(cls.env, login="dealer_portal", groups="base.group_portal")
        cls.public = cls.env.ref("base.public_user")
        cls.team = cls.env["crm.team"].create({"name": "Dealer desk", "company_id": cls.a.id})
        cls.partner, cls.second = cls.env["res.partner"].create([{"name": "Example A", "is_company": True},
                                                                {"name": "Example B", "company_id": cls.b.id}])
        cls.cat = cls.env["product.public.category"].create({"name": "Solar"})
        cls.product = cls.env["product.template"].create({"name": "Solar kit", "company_id": False,
                                                         "public_categ_ids": [Command.link(cls.cat.id)]})
        cls.Branch = cls.env["gt.dealer.branch"]
        cls.Rule = cls.env["gt.dealer.coverage"]
        cls.Area = cls.env["gt.dealer.territory"]
        cls.Report = cls.env["gt.dealer.availability"]
        cls.country = cls.env.ref("base.us")
        cls.vals = dict(name="Central", code="SUN", partner_id=cls.partner.id, company_id=cls.a.id,
                        website_ids=[Command.set(cls.site.ids)], public_name="Central", city="Example",
                        address="1 Example Street", country_id=cls.country.id, phone="5550101",
                        recipient_email="desk@example.invalid", user_id=cls.manager.id, team_id=cls.team.id)
        cls.branch = cls.Branch.create(cls.vals)
        cls.north = cls.Branch.create(dict(cls.vals, code="NORTH"))
        cls.line = dict(branch_id=cls.branch.id, product_id=cls.product.id)
        cls.rule = cls.Rule.create(cls.line)
        cls.area = cls.Area.create(dict(branch_id=cls.branch.id, country_id=cls.country.id, postal_code=" 001 a "))
        cls.report = cls.Report.create(dict(cls.line, status="available"))
        cls.stale_time = fields.Datetime.now() + timedelta(days=8)
        cls.Rule.create(dict(cls.line, branch_id=cls.north.id))
        cls.old = cls.Report.create(dict(cls.line, branch_id=cls.north.id, status="available"))
        cls.env.cr.execute("UPDATE gt_dealer_availability SET verified_at=%s WHERE id=%s",
                           [fields.Datetime.now() - timedelta(days=8), cls.old.id])
        cls.old.invalidate_recordset(["verified_at"])
