import logging
from datetime import timedelta
from time import perf_counter
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, tagged
from odoo.tests.common import new_test_user

from ..models.routing import CAPABILITY
from .test_routing import RoutingCase


class TestPerformance(RoutingCase):
    def metrics(self, domain, user=None):
        leads = self.leads.with_context(active_test=False)
        if user:
            leads = leads.with_user(user)
        return leads._read_group([('gt_reference', '!=', False), *domain],
                                 aggregates=['__count', 'gt_conversion:avg', 'gt_closed_rate:avg'])[0]

    def test_reconciliation(self):
        third = self.Branch.create(dict(self.vals, name='West', code='WEST'))
        fixture = [(self.branch, 70, 12, 20), (self.north, 130, 45, 23), (third, 100, 30, 20)]
        leads = self.leads.with_context(gt_capability=CAPABILITY, tracking_disable=True)
        rows = leads.create([
            dict(name='Fictional enquiry', gt_reference=f'SAMPLE-{branch.id}-{i}',
                 gt_original_id=branch.id, gt_branch_id=branch.id, gt_site_id=self.site.id,
                 company_id=self.a.id, type='opportunity', user_id=self.manager.id)
            for branch, total, _, _ in fixture for i in range(total)])
        ordinary = self.leads.create({'name': 'Unrelated CRM lead'})
        for branch, total, won, lost in fixture:
            group = rows.filtered(lambda l: l.gt_branch_id == branch)
            group[:won].action_set_won()
            group[won:won + lost].action_set_lost()
            self.assertEqual(len(group.filtered(lambda l: l.gt_outcome == 'open')), total - won - lost)
            count, conversion, closed = self.metrics([('gt_branch_id', '=', branch.id)])
            self.assertEqual(count, total)
            self.assertAlmostEqual(conversion, 100 * won / total)
            self.assertAlmostEqual(closed, 100 * won / (won + lost))
        domain = [('id', 'in', (rows | ordinary).ids)]
        self.env.flush_all()
        start, before = perf_counter(), self.env.cr.sql_log_count
        self.assertEqual(self.metrics(domain, self.manager), (300, 29, 58))
        logging.getLogger(__name__).info('300 enquiries %.1f ms, %d queries',
                                         (perf_counter() - start) * 1000, self.env.cr.sql_log_count - before)
        totals = self.leads.with_context(active_test=False)._read_group(
            domain + [('gt_reference', '!=', False)], ['gt_outcome'], ['__count'])
        self.assertEqual(dict(totals), {'open': 150, 'won': 87, 'lost': 63})

    def test_reporting_workflow(self):
        self.publish_north()
        data = self.payload()
        lead = self.accept(data)
        self.assertEqual(lead, self.accept(data))
        domain = [('gt_product_id', '=', self.product.id), ('gt_site_id', '=', self.site.id),
                  ('company_id', '=', self.a.id)]
        self.assertEqual(self.metrics(domain), (1, 0, 0))
        self.assertFalse(lead.gt_review)
        lead.gt_mail_id.write(dict(state='exception', failure_type='mail_from_invalid'))
        self.assertIn(lead, self.leads.search([('gt_notification', 'in', ['uncertain', 'failed'])]))
        change = self.service.with_user(self.manager)._manage
        change(lead, 1, retry=True)
        self.assertEqual(self.metrics(domain), (1, 0, 0))
        change(lead, 1, target=self.north, reason='Transfer', evidence='Reference')
        self.assertEqual(self.metrics(domain + [('gt_branch_id', '=', self.north.id),
                                               ('gt_original_id', '=', self.branch.id)]), (1, 0, 0))
        self.assertEqual(self.metrics(domain), (1, 0, 0))
        lead.probability = 42
        lead.action_archive()
        self.assertEqual(lead.gt_outcome, 'other')
        lead.action_unarchive()
        lead.action_set_lost()
        self.assertEqual(lead.gt_outcome, 'lost')
        lead.action_restore()
        self.assertEqual(lead.gt_outcome, 'open')
        lead.action_set_won()
        self.assertEqual(self.metrics(domain), (1, 100, 100))
        copy = lead.copy()
        self.assertFalse(copy.gt_reference or copy.gt_key or copy.gt_mail_id or copy.gt_history or copy.gt_outcome)
        office = self.accept(self.payload(dealer='', product='', category=str(self.cat.id)))
        self.assertEqual(office.gt_notification, 'internal')
        change(office, 1, target=self.branch, reason='Referral', evidence='Consent')
        self.assertEqual(self.metrics([('gt_category_id', '=', self.cat.id),
                                       ('gt_original_id', '=', False)]), (1, 0, 0))

    def test_visibility(self):
        lead = self.accept(self.payload())
        domain = [('gt_branch_id', '=', self.branch.id)]
        self.coord.group_ids = [Command.link(self.env.ref('sales_team.group_sale_salesman').id)]
        (self.coord | self.manager).write({'group_ids': [Command.link(self.env.ref('base.group_allow_export').id)]})
        self.assertEqual(self.metrics(domain, self.coord)[0], 0)
        self.assertEqual(self.metrics(domain, self.manager)[0], 1)
        self.assertEqual(self.branch.with_user(self.manager).enquiry_count, 1)
        self.assertEqual(self.branch.with_user(self.coord).enquiry_count, 0)
        action = self.branch.with_user(self.coord).action_enquiries()
        self.assertFalse(self.leads.with_user(self.coord).search(action['domain']))
        self.manager.company_ids = [Command.link(self.b.id)]
        remote = lead.with_user(self.manager).with_context(allowed_company_ids=self.b.ids)
        for restricted in (remote, lead.with_user(self.coord), lead.with_user(self.portal)):
            self.assertFalse(restricted.search_count(domain))
            self.assertFalse(restricted._read_group(domain, ['gt_branch_id'], ['__count']))
            with self.assertRaises(UserError if restricted.env.user == self.portal else AccessError):
                restricted.export_data(['contact_name', 'gt_reference'])
        self.assertIn(lead.gt_reference, str(lead.with_user(self.manager).export_data(['gt_reference'])))

    def test_two_companies(self):
        first = self.accept(self.payload())
        owner = new_test_user(self.env, login='remote_manager', company_id=self.b.id,
                              groups='gt_dealer_locator.group_manager,sales_team.group_sale_salesman')
        coord = new_test_user(self.env, login='remote_coord', company_id=self.b.id,
                              groups='gt_dealer_locator.group_coordinator')
        team = self.env['crm.team'].create(dict(name='B desk', user_id=owner.id,
                                                company_id=self.b.id, use_opportunities=True))
        self.b.email = 'remote@example.invalid'
        self.other.write(dict(gt_locator_enabled=True, gt_fallback_team_id=team.id))
        branch = self.Branch.create(dict(self.vals, company_id=self.b.id, team_id=team.id,
                                         website_ids=[Command.set(self.other.ids)], user_id=owner.id,
                                         recipient_email='second@example.invalid'))
        self.Rule.create(dict(self.line, branch_id=branch.id))
        self.Area.create(dict(branch_id=branch.id, country_id=self.country.id))
        report = self.Report.create(dict(self.line, branch_id=branch.id, status='available'))
        branch.action_publish()
        data = self.payload(dealer=str(branch.id))
        with self.assertRaises(ValidationError):
            self.accept(data)
        data['token'] = self.service._token(self.other, 'session', data)
        ref = self.service._accept(self.other, 'session', data)
        second = self.leads.search([('gt_reference', '=', ref)]).ensure_one()
        self.assertEqual(second.company_id, self.b)
        self.assertEqual(second.gt_site_id, self.other)
        self.assertEqual(second.gt_mail_id.email_to, branch.recipient_email)
        self.assertEqual(second.with_user(owner).gt_history, second.gt_history)
        self.assertEqual(report.with_user(coord).health, 'available')
        for record, user in [(first, owner), (second, self.manager), (report, self.coord),
                             (self.report, coord), (second, self.portal)]:
            with self.assertRaises(AccessError):
                record.with_user(user).read(['display_name'])
        self.manager.company_ids = [Command.link(self.b.id)]
        self.manager.group_ids = [Command.link(self.env.ref('sales_team.group_sale_salesman_all_leads').id)]
        for companies, expected in [(self.a, first), (self.b, second), (self.a | self.b, first | second)]:
            scoped = self.leads.with_user(self.manager).with_context(allowed_company_ids=companies.ids)
            self.assertEqual(scoped.search([('id', 'in', (first | second).ids)]), expected)

    def test_dispatch_lifecycle(self):
        lead = self.accept(self.payload())
        self.area.postal_code = '002'
        self.assertIn(lead, self.leads.search([('gt_review', '=', True)]))
        with patch.object(type(self.env['ir.mail_server']), 'send_email') as send:
            lead.gt_mail_id._send()
            send.assert_not_called()
        self.assertEqual(lead.gt_notification, 'cancelled')
        self.branch.action_unpublish()
        self.branch.active = False
        self.assertEqual(lead.gt_original_id, self.branch)
        self.assertEqual(lead.gt_branch_id, self.branch)
        with self.assertRaises(ValidationError):
            self.branch.partner_id = self.second
        with self.assertRaises(ValidationError):
            self.site.company_id = self.b

    def test_failed_preparation_recipient(self):
        self.a.email = False
        lead = self.accept(self.payload())
        self.a.email = 'sender@example.com'
        self.branch.recipient_email = 'changed@example.invalid'
        with self.assertRaises(ValidationError):
            self.service.with_user(self.manager)._manage(lead, 1, retry=True)
        self.assertFalse(lead.gt_mail_id)

    def test_health(self):
        self.assertIn(self.old, self.Report.search([('health', '=', 'stale')]))
        self.assertEqual(self.report.effective, 'available')
        with patch.object(fields.Datetime, 'now', return_value=self.report.verified_at + timedelta(days=7)):
            self.report.invalidate_recordset()
            self.assertIn(self.report, self.Report.search([('health', '=', 'stale')]))
            self.assertEqual(self.report.effective, 'unknown')
        self.category_rule()
        self.rule.supported = False
        self.assertEqual(self.report.health, 'unsupported')
        self.assertEqual(self.report.effective, 'unknown')


@tagged('-at_install', 'post_install')
class TestExternalIsolation(RoutingCase, HttpCase):
    def test_portal(self):
        self.publish_north()
        self.portal.partner_id.parent_id = self.partner
        lead = self.accept(self.payload())
        office = self.accept(self.payload(dealer=''))
        lead.message_subscribe(partner_ids=self.portal.partner_id.ids)
        self.assertNotIn(self.portal.partner_id, lead.message_partner_ids)
        note = lead.message_post(body='Private dealer note', subtype_xmlid='mail.mt_note')
        attachment = self.env['ir.attachment'].create(dict(
            name='private.txt', raw=b'Private dealer file', res_model='crm.lead', res_id=lead.id))
        self.authenticate(self.portal.login, self.portal.login)
        for record, field in [(note, 'body'), (attachment, 'raw'), (office, 'contact_name')]:
            with self.assertRaises(AccessError):
                record.with_user(self.portal).read([field])
        for phase in ('initial', 'transfer', 'archive'):
            if phase == 'transfer':
                self.service.with_user(self.manager)._manage(lead, 1, target=self.north,
                                                            reason='Change', evidence='Consent')
            if phase == 'archive':
                lead.action_archive()
            external = lead.with_user(self.portal).with_context(active_test=False)
            with self.assertRaises(AccessError):
                external.update_contact_details_from_portal({'phone': '555'})
            with self.assertRaises(AccessError):
                external.read(['gt_reference'])
            with self.assertRaises(AccessError):
                external.write({'gt_branch_id': self.branch.id})
            self.assertFalse(external.search_count([('id', 'in', (lead | office).ids)]))
            counts = self.make_jsonrpc_request('/my/counters', {
                'counters': {'lead_count': 'alert', 'opp_count': 'alert'}})
            self.assertEqual(counts, {'lead_count': 0, 'opp_count': 0})
            for path in (f'/my/opportunity/{lead.id}?access_token=invalid',
                         f'/my/lead/{lead.id}', f'/my/opportunity/{office.id}',
                         f'/web/content/{attachment.id}'):
                response = self.url_open(path)
                self.assertIn(response.status_code, (403, 404), path)
                self.assertNotIn('Private dealer file', response.text)
                self.assertNotIn(lead.gt_reference, response.text)
        for path in ('/my/leads', '/my/opportunities/page/1?sortby=name'):
            response = self.url_open(path)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(lead.name, response.text)
            self.assertNotIn(office.name, response.text)
