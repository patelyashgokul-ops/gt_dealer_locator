from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import email_normalize

MANAGER = "gt_dealer_locator.group_manager"


def check_route(company, team, user):
    if team and (not team.active or (team.company_id and team.company_id != company)):
        raise ValidationError(company.env._("Select an active team serving this company."))
    if user and (user.share or not user.active or company not in user.company_ids):
        raise ValidationError(company.env._("Select an active internal user of this company."))


def normalized(value):
    return " ".join((value or "").upper().split()) or False


def covers(exact, groups, product_id, categories):
    if product_id in exact:
        return exact[product_id]
    applicable = categories.intersection(groups)
    return bool(applicable) and all(groups[c] for c in applicable)


class Branch(models.Model):
    _name = "gt.dealer.branch"
    _description = "Dealer Branch"
    _order = "name, id"

    name = fields.Char(required=True)
    code = fields.Char(required=True, copy=False)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    partner_id = fields.Many2one("res.partner", "Dealer", required=True, ondelete="restrict")
    contact_id = fields.Many2one("res.partner", "Branch contact", ondelete="restrict")
    website_ids = fields.Many2many("website", string="Allowed websites", help="Empty scope disables publication.")
    active = fields.Boolean(default=True)
    published = fields.Boolean(copy=False)
    public_name = fields.Char("Public display name")
    address = fields.Char("Public street address")
    country_id = fields.Many2one("res.country", ondelete="restrict")
    state_id = fields.Many2one("res.country.state", ondelete="restrict")
    city = fields.Char()
    postal_code = fields.Char()
    phone = fields.Char("Public business phone")
    show_email = fields.Boolean("Display business email")
    public_email = fields.Char("Public business email")
    recipient_email = fields.Char("Private enquiry recipient", groups=MANAGER)
    user_id = fields.Many2one("res.users", "Salesperson", groups=MANAGER, ondelete="restrict")
    team_id = fields.Many2one("crm.team", "Sales team", groups=MANAGER, ondelete="restrict")
    coordinates_set = fields.Boolean("Coordinates configured", help="Enable only after confirming both coordinates, including zero.")
    latitude = fields.Float(digits=(10, 6))
    longitude = fields.Float(digits=(10, 6))
    hours = fields.Char("Business hours")
    description = fields.Text("Public description")
    image = fields.Image(max_width=1024, max_height=1024)
    thumbnail = fields.Image("Public thumbnail", related="image", max_width=320, max_height=320, store=True)
    coverage_ids = fields.One2many("gt.dealer.coverage", "branch_id")
    territory_ids = fields.One2many("gt.dealer.territory", "branch_id")
    availability_ids = fields.One2many("gt.dealer.availability", "branch_id")
    report_count = fields.Integer(compute="_compute_report_count")
    enquiry_count = fields.Integer(compute="_compute_enquiry_count", groups="sales_team.group_sale_salesman")
    _code = models.Constraint("UNIQUE(company_id, code)", "Branch code already exists in this company.")
    _geo = models.Constraint("CHECK(latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)",
                             "Invalid coordinates.")
    _live = models.Constraint("CHECK(NOT published OR active IS TRUE)", "Unpublish before archiving.")

    @api.depends("availability_ids")
    def _compute_report_count(self):
        for branch in self:
            branch.report_count = len(branch.availability_ids)

    @api.depends_context('uid', 'company')
    def _compute_enquiry_count(self):
        counts = dict(self.env['crm.lead'].with_context(active_test=False)._read_group(
            [('gt_reference', '!=', False), ('gt_branch_id', 'in', self.ids)],
            ['gt_branch_id'], ['__count']))
        for branch in self:
            branch.enquiry_count = counts.get(branch, 0)

    def action_enquiries(self):
        self.ensure_one()
        self.check_access('read')
        self.env['crm.lead'].check_access('read')
        action = self.env['ir.actions.actions']._for_xml_id('gt_dealer_locator.enquiries_0')
        return dict(action, domain=[('gt_reference', '!=', False), ('gt_branch_id', '=', self.id)])

    def action_reports(self):
        self.ensure_one()
        self.check_access("read")
        action = self.env["ir.actions.actions"]._for_xml_id("gt_dealer_locator.action_availability")
        return dict(action, domain=[("branch_id", "=", self.id)], context={"default_branch_id": self.id})

    def _coordinates(self):
        self.ensure_one()
        return (self.latitude, self.longitude) if self.coordinates_set else None

    def _covers(self, product, website=None):
        self.ensure_one()
        rules = self.coverage_ids.filtered("active")
        exact = {r.product_id.id: r.supported for r in rules if r.product_id}
        groups = {r.category_id.id: r.supported for r in rules if r.category_id and (
            not r.category_id.website_id or r.category_id.website_id == website
            or (not website and (not product.website_id or product.website_id == r.category_id.website_id)))}
        return product.active and product.sale_ok and covers(exact, groups, product.id, set(product.public_categ_ids.ids))

    def _validate_network(self):
        for b in self.sudo().with_context(active_test=False):
            if not (b.name or "").strip() or not b.code:
                raise ValidationError(_("Enter a branch name and code."))
            if b.state_id and b.state_id.country_id != b.country_id:
                raise ValidationError(_("Check the branch state and country."))
            for p in b.partner_id | b.contact_id:
                if not p.active or (p.company_id and p.company_id != b.company_id):
                    raise ValidationError(_("Use active contacts shared or owned by the branch company."))
            if b.contact_id and b.contact_id.commercial_partner_id != b.partner_id.commercial_partner_id:
                raise ValidationError(_("The contact must belong to this dealer."))
            if any(w.company_id != b.company_id for w in b.website_ids):
                raise ValidationError(_("Website and branch companies must match."))
            check_route(b.company_id, b.team_id, b.user_id)
            if b.show_email and not email_normalize(b.public_email or ""):
                raise ValidationError(_("Enter a valid public email or disable its display."))
            if b.recipient_email and not email_normalize(b.recipient_email):
                raise ValidationError(_("Enter one valid enquiry email."))
            for rule in b.coverage_ids:
                b._check_target(rule.product_id or rule.category_id)
            for report in b.availability_ids:
                b._check_target(report.product_id)
            if b.published and not all((b.active, b.website_ids, b.public_name, b.address,
                                       b.country_id, b.city, b.phone, b.recipient_email, b.team_id,
                                       b.user_id, b.territory_ids.filtered("active"),
                                       b.coverage_ids.filtered(lambda r: r.active and r.supported))):
                raise ValidationError(_("Complete public contact, websites, routing, coverage and territories before publishing."))

    def _check_target(self, target):
        if target._name == "product.template":
            if not target.active or not target.sale_ok or (target.company_id and target.company_id != self.company_id):
                raise ValidationError(_("Choose an active sale product valid for this company."))
        if target.website_id and target.website_id not in self.website_ids:
            raise ValidationError(_("Target website must be in the branch scope."))

    @api.model_create_multi
    def create(self, vals_list):
        # Wait for all nested detail commands before checking publication.
        defaults = self.default_get(["code", "published"])
        records = super().create([dict(v, code=normalized(v.get("code", defaults.get("code"))), published=False)
                                  for v in vals_list])
        records._validate_network()
        publish = self.browse([b.id for b, v in zip(records, vals_list)
                               if v.get("published", defaults.get("published"))])
        if publish:
            publish.action_publish()
        return records

    def write(self, vals):
        if vals.get("published") and len(vals) > 1:
            self.write({k: v for k, v in vals.items() if k != "published"})
            return self.write({"published": True})
        if "code" in vals:
            vals = dict(vals, code=normalized(vals["code"]))
        if "company_id" in vals and any(b.company_id.id != vals["company_id"] for b in self):
            raise ValidationError(_("Archive and recreate a branch to change its company."))
        if "partner_id" in vals:
            changed = self.sudo().filtered(lambda b: b.partner_id.id != vals["partner_id"])
            if changed and self.env["crm.lead"].sudo().with_context(active_test=False).search_count(
                    ["|", ("gt_branch_id", "in", changed.ids), ("gt_original_id", "in", changed.ids)], limit=1):
                raise ValidationError(_("Create a new branch to preserve historical dealer attribution."))
        result = super().write(vals)
        self._validate_network()
        return result

    def action_publish(self):
        self.write({"published": True})

    def action_unpublish(self):
        self.write({"published": False})


class BranchLine(models.AbstractModel):
    _name = "gt.dealer.line"
    _description = "Dealer Branch Detail"

    branch_id = fields.Many2one("gt.dealer.branch", required=True, index=True, ondelete="restrict")
    company_id = fields.Many2one(related="branch_id.company_id", store=True, index=True)

    def _validate_lines(self):
        self.branch_id._validate_network()

    @api.model_create_multi
    def create(self, vals_list):
        if any("company_id" in vals for vals in vals_list):
            raise ValidationError(_("Company is determined by the branch."))
        lines = super(BranchLine, self.with_context(
            {k: v for k, v in self.env.context.items() if k != "default_company_id"}
        )).create(vals_list).with_env(self.env)
        lines._validate_lines()
        return lines

    def write(self, vals):
        if "branch_id" in vals and any(line.branch_id.id != vals["branch_id"] for line in self):
            raise ValidationError(_("Branch details cannot be transferred."))
        if "company_id" in vals:
            raise ValidationError(_("Company is determined by the branch."))
        result = super().write(vals)
        self._validate_lines()
        return result

    def unlink(self):
        branches = self.branch_id
        result = super().unlink()
        branches._validate_network()
        return result


class Coverage(models.Model):
    _name = "gt.dealer.coverage"
    _inherit = "gt.dealer.line"
    _description = "Dealer Coverage"
    _rec_name = "branch_id"

    kind = fields.Selection([("product", "Product"), ("category", "Website category")], required=True, default="product")
    product_id = fields.Many2one("product.template", index=True, ondelete="restrict")
    category_id = fields.Many2one("product.public.category", index=True, ondelete="restrict")
    supported = fields.Boolean(default=True, help="Clear to explicitly exclude the target.")
    active = fields.Boolean(default=True)
    _product = models.Constraint("UNIQUE(branch_id, product_id)", "Duplicate product rule.")
    _category = models.Constraint("UNIQUE(branch_id, category_id)", "Duplicate category rule.")
    _target = models.Constraint("""CHECK((kind = 'product' AND product_id IS NOT NULL AND category_id IS NULL)
        OR (kind = 'category' AND category_id IS NOT NULL AND product_id IS NULL))""",
                                "Select exactly one matching coverage target.")

    @api.onchange("kind")
    def _clear_other_target(self):
        if self.kind == "product":
            self.category_id = False
        else:
            self.product_id = False


class Territory(models.Model):
    _name = "gt.dealer.territory"
    _inherit = "gt.dealer.line"
    _description = "Service Territory"
    _rec_name = "country_id"

    country_id = fields.Many2one("res.country", required=True, ondelete="restrict")
    state_id = fields.Many2one("res.country.state", ondelete="restrict")
    city = fields.Char()
    postal_code = fields.Char()
    active = fields.Boolean(default=True)
    _area = models.Constraint("UNIQUE NULLS NOT DISTINCT(branch_id, country_id, state_id, city, postal_code)",
                              "Duplicate service territory.")

    @api.constrains("country_id", "state_id")
    def _check_state(self):
        for line in self:
            if line.state_id and line.state_id.country_id != line.country_id:
                raise ValidationError(_("State must belong to the territory country."))

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([dict(v, **{k: normalized(v.get(k, self.env.context.get("default_" + k)))
                                          for k in ("city", "postal_code")}) for v in vals_list])

    def write(self, vals):
        return super().write({k: normalized(v) if k in ("city", "postal_code") else v for k, v in vals.items()})

    def _matches(self, country, state=None, city=None, postal_code=None):
        self.ensure_one()
        return (self.active and self.country_id == country and (not self.state_id or self.state_id == state)
                and (not self.city or self.city == normalized(city))
                and (not self.postal_code or self.postal_code == normalized(postal_code)))


class Availability(models.Model):
    _name = "gt.dealer.availability"
    _inherit = "gt.dealer.line"
    _description = "Dealer-reported Availability"
    _rec_name = "product_id"

    product_id = fields.Many2one("product.template", required=True, ondelete="restrict")
    status = fields.Selection([("available", "Available"), ("unavailable", "Unavailable"), ("unknown", "Unknown")],
                              required=True, default="unknown", help="Dealer-reported availability. Contact dealer to confirm.")
    verified_at = fields.Datetime(readonly=True, required=True, copy=False)
    verified_by = fields.Many2one("res.users", readonly=True, required=True, copy=False, ondelete="restrict")
    notes = fields.Text("Internal notes")
    _unique = models.Constraint("UNIQUE(branch_id, product_id)", "This product already has a report.")

    def _validate_lines(self):
        super()._validate_lines()
        for report in self:
            if not report.branch_id._covers(report.product_id):
                raise ValidationError(_("Report only products covered by this branch."))

    def _stamp(self, vals):
        if self.env.su and self.env.context.get("install_demo") and "verified_at" in vals:
            return dict(vals, verified_by=self.env.uid)
        if {"verified_at", "verified_by"} & vals.keys():
            raise AccessError(_("Verification is recorded automatically."))
        return dict(vals, verified_at=fields.Datetime.now(), verified_by=self.env.uid)

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._stamp(v) for v in vals_list])

    def write(self, vals):
        if {"verified_at", "verified_by", "product_id"} & vals.keys():
            raise AccessError(_("Report product and verification fields are protected."))
        return super().write(self._stamp(vals) if "status" in vals else vals)

    def action_verify(self):
        for report in self:
            report.write({"status": report.status})

    @api.constrains("verified_at")
    def _check_time(self):
        if any(r.verified_at > fields.Datetime.now() for r in self):
            raise ValidationError(_("Verification cannot be in the future."))

    @api.model
    def _effective_status(self, branch, product, website, now=None):
        now = now or fields.Datetime.now()
        if (not branch.active or website not in branch.website_ids or website.company_id != branch.company_id
                or (product.website_id and product.website_id != website) or not branch._covers(product, website)):
            return "unknown"
        report = self.search([("branch_id", "=", branch.id), ("product_id", "=", product.id)], limit=1)
        return report._fresh_status(website, now)

    def _fresh_status(self, website, now):
        report = self
        return report.status if report._fresh(website, now) else "unknown"

    def _fresh(self, website, now):
        return bool(self and self.verified_at and
                    timedelta(0) <= now - self.verified_at < timedelta(days=website.sudo().gt_fresh_days))


    health = fields.Selection([
        ('available', 'Fresh available'), ('unavailable', 'Fresh unavailable'),
        ('unknown', 'Unknown'), ('stale', 'Stale'), ('unsupported', 'Unsupported'),
        ('missing', 'Missing verification'), ('inactive', 'Inactive branch')],
        string='Report review', compute='_compute_health', search='_search_health',
        help='Uses the shortest freshness window among covered websites.')
    effective = fields.Selection(selection=[
        ('available', 'Available'), ('unavailable', 'Unavailable'), ('unknown', 'Unknown')],
        string='Effective status', compute='_compute_health')

    @api.depends('status', 'verified_at', 'branch_id.active', 'branch_id.website_ids.gt_fresh_days',
                 'branch_id.coverage_ids.active', 'branch_id.coverage_ids.supported',
                 'product_id.public_categ_ids')
    def _compute_health(self):
        now = fields.Datetime.now()
        for report in self:
            branch, product = report.branch_id, report.product_id
            sites = branch.website_ids.sudo().filtered(
                lambda w: (not product.website_id or w == product.website_id) and branch._covers(product, w))
            if not branch.active:
                health = 'inactive'
            elif not sites:
                health = 'unsupported'
            elif not report.verified_at:
                health = 'missing'
            elif not report._fresh(min(sites, key=lambda w: w.gt_fresh_days), now):
                health = 'stale'
            else:
                health = report.status
            report.health = health
            report.effective = health if health in ('available', 'unavailable') else 'unknown'

    def _search_health(self, operator, value):
        if operator != 'in':
            return NotImplemented
        return [('id', 'in', self.search([]).filtered(lambda r: r.health in value).ids)]
