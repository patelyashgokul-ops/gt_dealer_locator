"""Revalidate references when the authoritative records change."""
from odoo import models


def recheck(records, domain, fallback=None):
    env = records.sudo().with_context(active_test=False).env
    env["gt.dealer.branch"].search(domain)._validate_network()
    if fallback:
        env["website"].search([(fallback, "in", records.ids)])._validate_policy()


class Partner(models.Model):
    _inherit = "res.partner"

    def write(self, vals):
        result = super().write(vals)
        if {"active", "company_id", "parent_id", "is_company"} & vals.keys():
            ids = self.sudo().with_context(active_test=False).search([("id", "child_of", self.ids)]).ids
            recheck(self, ["|", ("partner_id", "in", ids), ("contact_id", "in", ids)])
        return result


class Team(models.Model):
    _inherit = "crm.team"

    def write(self, vals):
        result = super().write(vals)
        if {"active", "company_id"} & vals.keys():
            recheck(self, [("team_id", "in", self.ids)], "gt_fallback_team_id")
        return result


class User(models.Model):
    _inherit = "res.users"

    def write(self, vals):
        result = super().write(vals)
        if {"active", "company_ids", "group_ids", "share"} & vals.keys():
            recheck(self, [("user_id", "in", self.ids)], "gt_fallback_user_id")
        return result


class Product(models.Model):
    _inherit = "product.template"

    def write(self, vals):
        result = super().write(vals)
        if {"active", "sale_ok", "company_id", "website_id"} & vals.keys():
            recheck(self, ["|", ("coverage_ids.product_id", "in", self.ids),
                           ("availability_ids.product_id", "in", self.ids)])
        return result


class Category(models.Model):
    _inherit = "product.public.category"

    def write(self, vals):
        result = super().write(vals)
        if "website_id" in vals:
            recheck(self, [("coverage_ids.category_id", "in", self.ids)])
        return result


class State(models.Model):
    _inherit = "res.country.state"

    def write(self, vals):
        result = super().write(vals)
        if "country_id" in vals:
            recheck(self, [("state_id", "in", self.ids)])
            self.env["gt.dealer.territory"].sudo().with_context(active_test=False).search(
                [("state_id", "in", self.ids)])._check_state()
        return result
