from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError

from .dealer import MANAGER, check_route

POLICY = ("gt_privacy_path", "gt_locator_enabled", "gt_fresh_days", "gt_fallback_team_id", "gt_fallback_user_id", "gt_radius_km")


class Website(models.Model):
    _inherit = "website"

    gt_privacy_path = fields.Char("Privacy policy path", groups=MANAGER)
    gt_locator_enabled = fields.Boolean("Enable dealer locator", groups=MANAGER)
    gt_fresh_days = fields.Integer("Availability freshness (days)", required=True, default=7, groups=MANAGER)
    gt_fallback_team_id = fields.Many2one("crm.team", "Head office team", groups=MANAGER, ondelete="restrict")
    gt_fallback_user_id = fields.Many2one("res.users", "Fallback salesperson", groups=MANAGER, ondelete="restrict")
    gt_radius_km = fields.Float("Default radius (km)", groups=MANAGER, help="Zero leaves the radius unset.")

    @api.constrains("company_id", *POLICY)
    def _validate_policy(self):
        for site in self.sudo():
            if not 1 <= site.gt_fresh_days <= 999999999 or not 0 <= site.gt_radius_km < float("inf"):
                raise ValidationError(_("Use positive freshness days and a nonnegative radius."))
            if site.gt_privacy_path and (not site.gt_privacy_path.startswith('/') or site.gt_privacy_path.startswith('//') or '\\' in site.gt_privacy_path
                                         or any(ord(c) < 32 for c in site.gt_privacy_path)):
                raise ValidationError(_('Use a local privacy policy path.'))
            check_route(site.company_id, site.gt_fallback_team_id, site.gt_fallback_user_id)
            if site.gt_locator_enabled and not site.gt_fallback_team_id:
                raise ValidationError(_("Select a head office team before activation."))

    def _check_policy_access(self):
        if not self.env.su and (not self.env.user.has_group(MANAGER)
                                or any(w.company_id not in self.env.companies for w in self)):
            raise AccessError(_("Only dealer managers in the website company may configure the locator."))

    def write(self, vals):
        if set(POLICY).intersection(vals):
            self._check_policy_access()
        if "company_id" in vals:
            changed = self.sudo().filtered(lambda site: site.company_id.id != vals["company_id"])
            if changed and self.env["crm.lead"].sudo().with_context(active_test=False).search_count(
                    [("gt_site_id", "in", changed.ids)], limit=1):
                raise ValidationError(_("Keep websites with dealer enquiries in their original company."))
        result = super().write(vals)
        if "company_id" in vals:
            self.env["gt.dealer.branch"].sudo().with_context(active_test=False).search(
                [("website_ids", "in", self.ids)])._validate_network()
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_except_dealer_scope(self):
        if self.env["gt.dealer.branch"].sudo().with_context(active_test=False).search_count(
                [("website_ids", "in", self.ids)], limit=1):
            raise ValidationError(_("Remove this website from dealer branches first."))

    def action_gt_policy(self):
        self.ensure_one()
        self.check_access("read")
        self._check_policy_access()
        settings = self.env["gt.dealer.settings"].create({
            "website_id": self.id, **{key: self[key].id if key.endswith("_id") else self[key] for key in POLICY},
        })
        return {"type": "ir.actions.act_window", "name": _("Dealer Locator"),
                "res_model": settings._name, "res_id": settings.id, "views": [(False, "form")], "target": "new"}


class DealerSettings(models.TransientModel):
    _name = "gt.dealer.settings"
    _description = "Website Dealer Settings"

    website_id = fields.Many2one("website", required=True, readonly=True, ondelete="cascade")
    company_id = fields.Many2one(related="website_id.company_id")
    gt_privacy_path = fields.Char("Privacy policy path", groups=MANAGER)
    gt_locator_enabled = fields.Boolean("Enable dealer locator")
    gt_fresh_days = fields.Integer("Availability freshness (days)", required=True)
    gt_fallback_team_id = fields.Many2one("crm.team", "Head office team")
    gt_fallback_user_id = fields.Many2one("res.users", "Fallback salesperson")
    gt_radius_km = fields.Float("Default radius (km)", help="Zero leaves the radius unset.")

    def action_save(self):
        self.ensure_one()
        self.check_access("write")
        site = self.website_id
        site.check_access("read")
        site._check_policy_access()
        # Elevate only the fixed scalar policy fields after validating company and role.
        site.sudo().write({key: self[key].id if key.endswith("_id") else self[key] for key in POLICY})
        return {"type": "ir.actions.client", "tag": "reload"}
