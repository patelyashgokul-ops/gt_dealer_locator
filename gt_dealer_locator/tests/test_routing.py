import time
from unittest.mock import patch

from lxml import html
from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, tagged

from ..models.matcher import InvalidFilter
from ..models.routing import CAPABILITY
from .test_locator import DiscoveryCase


class RoutingCase(DiscoveryCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager.group_ids = [Command.link(cls.env.ref('sales_team.group_sale_salesman').id)]
        cls.team.write(dict(user_id=cls.manager.id, use_opportunities=True))
        cls.a.email = 'brand@example.com'
        cls.service = cls.env['gt.dealer.routing.service']
        cls.leads = cls.env['crm.lead']

    def payload(self, **overrides):
        data = dict(dealer=str(self.branch.id), product=str(self.product.id), country=str(self.country.id),
                    postal='001 A', customer='Zoë', email='zoe@example.com',
                    message='<script>injection()</script>', consent='1')
        data.update(overrides)
        data['token'] = self.service._token(self.site, 'session', data)
        return data

    def accept(self, data):
        ref = self.service._accept(self.site, 'session', data)
        return self.leads.search([('gt_reference', '=', ref)]).ensure_one()


class TestRouting(RoutingCase):
    def test_uninstall_stops_only_dealer_queue(self):
        from .. import uninstall_hook

        lead = self.accept(self.payload())
        ordinary = self.env['mail.mail'].create(dict(subject='Ordinary', body_html='<p>Example</p>'))
        uninstall_hook(self.env)
        self.assertEqual(lead.gt_mail_id.state, 'cancel')
        self.assertEqual(ordinary.state, 'outgoing')

    def test_managed_lead_rejects_reseller_updates(self):
        lead = self.accept(self.payload())
        with self.assertRaises(AccessError):
            lead.with_user(self.manager).update_contact_details_from_portal({'phone': '555'})

    def test_route_and_replay(self):
        data = self.payload(available='1')
        lead = self.accept(data)
        self.assertEqual(lead, self.accept(data))
        self.assertEqual(lead.gt_branch_id, self.branch)
        self.assertEqual(lead.gt_product_id, self.product)
        self.assertEqual(lead.gt_site_id, self.site)
        self.assertEqual(lead.company_id, self.a)
        self.assertEqual(lead.user_id, self.manager)
        self.assertEqual(lead.team_id, self.team)
        self.assertEqual(lead.gt_verified, self.report.verified_at)
        self.assertFalse(lead.partner_assigned_id)
        self.assertNotIn('<script>', lead.description)
        self.assertEqual(lead.gt_notification, 'queued')
        self.assertIn(lead, self.leads.with_user(self.manager).search([('gt_notification', '=', 'queued')]))
        self.assertEqual(lead.gt_mail_id.email_to, self.branch.recipient_email)
        self.assertIn('Zoë', lead.gt_mail_id.body_html)
        self.assertNotIn('<script>', lead.gt_mail_id.body_html)
        self.assertNotIn('/odoo', lead.gt_mail_id.body_html)
        self.assertEqual(len(lead.activity_ids), 1)
        self.assertEqual(self.env['mail.mail'].search_count([('gt_enquiry_id', '=', lead.id)]), 1)
        with self.assertRaises(InvalidFilter):
            self.accept(dict(data, customer='Different'))
        self.assertNotEqual(self.accept(self.payload()), lead)

    def test_territory_and_changes(self):
        data = self.payload()
        for changes in [dict(postal=''), dict(postal='2'), dict(country=''), dict(consent=''),
                        dict(email='a@example.com\nBcc:test'), dict(customer=''), dict(message=''),
                        dict(message='a'*3001), dict(recipient_email='x@example.com'), dict(trap='bot'),
                        dict(dealer=str(self.north.id)), dict(company_id='1')]:
            with self.assertRaises((InvalidFilter, ValidationError)):
                self.accept(data | changes)
        self.category_rule()
        self.rule.supported = False
        with self.assertRaises(ValidationError):
            self.accept(data)
        self.rule.supported = True
        self.product.is_published = False
        with self.assertRaises(ValidationError):
            self.accept(data)
        self.branch.action_unpublish()
        with self.assertRaises(ValidationError):
            self.accept(self.payload(product=''))
        self.assertFalse(self.leads.search([('gt_original_id', '=', self.branch.id)]))

    def test_context(self):
        self.publish_north()
        for data in [self.payload(dealer=str(self.north.id), available='1'),
                     self.payload(product='', category=str(self.cat.id), dealer=str(self.north.id), available='1')]:
            with self.assertRaises(ValidationError):
                self.accept(data)
        self.assertEqual(self.accept(self.payload(dealer=str(self.north.id))).gt_availability, 'unknown')
        self.assertEqual(self.accept(self.payload(product='', category=str(self.cat.id))).gt_category_id, self.cat)
        general = self.accept(self.payload(product=''))
        self.assertFalse(general.gt_product_id or general.gt_availability)
        office = self.accept(self.payload(dealer='', postal=''))
        self.assertEqual(office.gt_state, 'head_office')
        self.assertFalse(office.gt_mail_id or office.gt_branch_id)
        self.team.user_id = False
        with self.assertRaises(ValidationError):
            self.accept(self.payload(dealer=''))

    def test_token_scope(self):
        data = self.payload()
        with self.assertRaises(InvalidFilter):
            self.service._accept(self.site, 'other', data)
        with self.assertRaises(InvalidFilter):
            self.service._accept(self.other, 'session', data)
        with patch('time.time', return_value=time.time() + 7200), self.assertRaises(InvalidFilter):
            self.accept(data)

    def test_manager(self):
        self.publish_north()
        lead = self.accept(self.payload())
        mail = lead.gt_mail_id
        change = self.service.with_user(self.manager)._manage
        for reason, proof in [('', 'OK'), ('change', '')]:
            with self.assertRaises(ValidationError):
                change(lead.with_user(self.manager), 1, target=self.north, reason=reason, evidence=proof)
        change(lead.with_user(self.manager), 1, target=self.north, reason='Transfer', evidence='Ticket 123')
        self.assertEqual(mail.state, 'cancel')
        self.assertEqual(lead.gt_original_id, self.branch)
        self.assertEqual(lead.gt_branch_id, self.north)
        self.assertEqual(lead.gt_version, 2)
        self.assertIn('Transfer', lead.gt_history)
        self.assertEqual(len(lead.activity_ids), 1)
        with self.assertRaises(ValidationError):
            change(lead, 1, reason='Stale request')

    def test_delivery(self):
        lead = self.accept(self.payload())
        retry = self.service.with_user(self.manager)._manage
        mail = lead.gt_mail_id
        for state, expected in [('outgoing', 'queued'), ('sent', 'sent'), ('exception', 'uncertain')]:
            mail.sudo().with_context(gt_capability=CAPABILITY).write(dict(state=state))
            self.assertEqual(lead.gt_notification, expected)
            with self.assertRaises(ValidationError):
                retry(lead, 1, retry=True)
        mail.write(dict(state='exception', failure_type='mail_from_invalid'))
        self.assertEqual(lead.gt_notification, 'failed')
        retry(lead, 1, retry=True)
        self.assertEqual(lead.gt_mail_id, mail)
        self.assertEqual(lead.gt_notification, 'queued')

    def test_preparation_failure(self):
        self.a.email = False
        lead = self.accept(self.payload())
        self.assertEqual(lead.gt_notification, 'failed')
        self.a.email = 'sender@example.com'
        self.service.with_user(self.manager)._manage(lead, 1, retry=True)
        self.assertEqual(lead.gt_notification, 'queued')

    def test_native_transport_boundary(self):
        lead = self.accept(self.payload())
        server = type(self.env['ir.mail_server'])
        with patch.object(server, 'send_email', return_value='<test@example.com>') as send, \
                patch.object(server, '_disable_send', return_value=False):
            lead.gt_mail_id._send(raise_exception=True)
            send.assert_called_once()
            self.assertEqual(lead.gt_notification, 'sent')
            self.assertIn('transport_sent', lead.gt_history)
            lead.gt_mail_id._send()
            send.assert_called_once()

    def test_recipient_change_blocks_transport(self):
        lead = self.accept(self.payload())
        self.branch.recipient_email = 'another@example.com'
        with patch.object(type(self.env['ir.mail_server']), 'send_email') as send:
            lead.gt_mail_id._send()
            send.assert_not_called()
        self.assertEqual(lead.gt_notification, 'cancelled')

    def test_native_transport_exceptions(self):
        server = self.env['ir.mail_server']
        for error, expected in [(AssertionError(server.NO_VALID_FROM), 'failed'),
                                (RuntimeError('Transport outcome unknown'), 'uncertain')]:
            lead = self.accept(self.payload())
            with patch.object(type(server), 'send_email', side_effect=error) as send, \
                    patch.object(type(server), '_disable_send', return_value=False), \
                    self.assertLogs('odoo.addons.mail.models.mail_mail', level='ERROR'):
                lead.gt_mail_id._send()
                send.assert_called_once()
            self.assertEqual(lead.gt_notification, expected)
            self.assertIn('transport_' + expected, lead.gt_history)
            self.assertNotIn('Transport outcome unknown', lead.gt_history)

    def test_company_history_access(self):
        lead = self.accept(self.payload())
        self.manager.company_ids = [Command.link(self.b.id)]
        remote = lead.with_user(self.manager).with_context(allowed_company_ids=self.b.ids)
        with self.assertRaises(AccessError):
            remote.read(['gt_history'])
        with self.assertRaises(AccessError):
            remote.action_gt_manage()

    def test_access(self):
        lead = self.accept(self.payload())
        self.portal.partner_id.parent_id = self.partner
        for user in [self.public, self.portal]:
            with self.assertRaises(AccessError):
                lead.with_user(user).read(['contact_name'])
        for user in [self.public, self.portal, self.coord]:
            with self.assertRaises(AccessError):
                lead.with_user(user).action_gt_manage()
            with self.assertRaises(AccessError):
                self.service.with_user(user)._manage(lead.with_user(user), 1, retry=True)
        for field in ['gt_history', 'gt_state', 'gt_reference', 'partner_assigned_id', 'user_id']:
            with self.assertRaises(AccessError):
                lead.with_user(self.manager).write({field: self.partner.id if field.endswith('_id') else 'x'})
        with self.assertRaises(AccessError):
            self.leads.with_context(import_file=True).create(dict(name='Fake', gt_reference='x'))
        with self.assertRaises(AccessError):
            self.leads.with_context(default_gt_reference='x').create(dict(name='Fake'))

    def test_native_forward_denied(self):
        lead = self.accept(self.payload())
        wizard = self.env['crm.lead.forward.to.partner'].create({
            'partner_id': self.partner.id,
            'assignation_lines': [Command.create({'lead_id': lead.id})]})
        with self.assertRaises(AccessError):
            wizard.action_forward()
        with self.assertRaises(AccessError):
            lead.assign_partner(self.partner.id)
        self.assertFalse(lead.partner_assigned_id)

    def test_cross_company_and_website_transfer(self):
        lead = self.accept(self.payload())
        change = self.service.with_user(self.manager)._manage
        team = self.env['crm.team'].create(dict(company_id=self.b.id, name='Remote'))
        self.other.write(dict(gt_locator_enabled=True, gt_fallback_team_id=team.id))
        query = self.payload()
        query['token'] = self.service._token(self.other, 'session', query)
        with self.assertRaises(ValidationError):
            self.service._accept(self.other, 'session', query)
        sibling = self.env['website'].create(dict(name='Sibling site', company_id=self.a.id))
        self.north.website_ids = [Command.set(sibling.ids)]
        self.publish_north()
        with self.assertRaises(ValidationError):
            change(lead, 1, target=self.north, reason='Change', evidence='Ticket')
        change(lead, 1, reason='Internal review')
        self.assertEqual(lead.gt_state, 'head_office')
        self.assertFalse(lead.gt_branch_id or lead.gt_mail_id)

    def test_change_after_form(self):
        data = self.payload()
        self.branch.action_unpublish()
        self.branch.active = False
        with self.assertRaises(ValidationError):
            self.accept(data)
        self.assertFalse(self.leads.search([('gt_original_id', '=', self.branch.id)]))

    def test_missing_mail(self):
        lead = self.accept(self.payload())
        lead.gt_mail_id.unlink()
        lead.invalidate_recordset()
        self.assertEqual(lead.gt_notification, 'uncertain')
        with self.assertRaises(ValidationError):
            self.service.with_user(self.manager)._manage(lead, 1, retry=True)

    def test_crm(self):
        self.manager.group_ids = [Command.link(self.env.ref('crm.group_use_lead').id)]
        self.team.use_leads = True
        lead = self.accept(self.payload())
        self.assertEqual(lead.type, 'lead')
        other = self.leads.create(dict(name='Unrelated'))
        with self.assertRaises(ValidationError):
            (lead | other).merge_opportunity()
        lead.convert_opportunity(self.partner, user_ids=self.manager.ids, team_id=self.team.id)
        self.assertEqual(lead.type, 'opportunity')
        self.assertEqual(lead.gt_branch_id, self.branch)
        quote = self.env['sale.order'].with_context(**lead.action_new_quotation()['context']).create({
            'partner_id': self.partner.id})
        self.assertEqual(quote.opportunity_id, lead)
        self.assertEqual(quote.state, 'draft')
        stage = lead.stage_id
        lead.action_set_won()
        self.assertEqual(lead.won_status, 'won')
        lead.stage_id = stage
        lead.action_set_lost()
        self.assertFalse(lead.active)
        lead.action_restore()
        self.assertTrue(lead.active)
        self.assertFalse(other.gt_reference)

    def test_no_marketing_or_customer_creation(self):
        self.assertNotIn('zoe@example.com', self.env['res.partner'].search(
            [('email', '=', 'zoe@example.com')]).mapped('email'))
        self.accept(self.payload())
        for model in ('res.partner', 'mailing.contact'):
            if model in self.env:
                self.assertFalse(self.env[model].search_count([('email', '=', 'zoe@example.com')]))

    def test_ineligible_replacement(self):
        lead = self.accept(self.payload())
        remote = self.Branch.create(dict(name='Remote', code='REMOTE', partner_id=self.partner.id,
            company_id=self.b.id, website_ids=[Command.set(self.other.ids)]))
        with self.assertRaises(ValidationError):
            self.service.with_user(self.manager)._manage(lead, 1, target=remote, reason='Change', evidence='OK')
        self.assertEqual(lead.gt_branch_id, self.branch)
        self.assertEqual(lead.gt_notification, 'queued')

    def test_atomic_rollback(self):
        data = self.payload()
        with self.assertRaises(RuntimeError), self.env.cr.savepoint():
            lead = self.accept(data)
            mail = lead.gt_mail_id
            raise RuntimeError('simulate lost transaction')
        self.assertFalse(lead.exists() or mail.exists())
        self.assertTrue(self.accept(data))

    def test_unavailable_and_snapshot(self):
        self.report.status = 'unavailable'
        data = self.payload()
        with self.assertRaises(ValidationError):
            self.accept(data)
        lead = self.accept(dict(data, stock='1'))
        self.report.status = 'available'
        self.assertEqual(lead.gt_availability, 'unavailable')

    def test_website_scope(self):
        sibling = self.env['website'].create(dict(name='Sibling', company_id=self.a.id,
            gt_locator_enabled=True, gt_fallback_team_id=self.team.id))
        data = self.payload()
        data['token'] = self.service._token(sibling, 'session', data)
        with self.assertRaises(ValidationError):
            self.service._accept(sibling, 'session', data)
        with self.assertRaises(ValidationError):
            self.other.gt_fallback_team_id = self.team


@tagged('-at_install', 'post_install')
class TestEnquiryHTTP(RoutingCase, HttpCase):
    def test_profile_keeps_selection(self):
        base = '/dealer-locator'
        page = html.fromstring(self.url_open(f'{base}?product={self.product.id}&available=1').content)
        url = page.xpath("//a[normalize-space()='View Dealer']/@href")[0]
        self.assertEqual(self.url_open(url).status_code, 200)
        self.assertEqual(self.url_open(url.replace(f'product={self.product.id}&', '')).status_code, 404)
        self.report.status = 'unavailable'
        self.assertEqual(self.url_open(url).status_code, 404)
        direct = self.url_open(f'{base}/enquiry?dealer={self.branch.id}&product={self.product.id}')
        self.assertIn('Reported Unavailable', direct.text)
        self.assertIn('Dealer-reported availability. Contact dealer to confirm.', direct.text)

    def test_web(self):
        base = '/dealer-locator/enquiry'
        self.assertEqual(self.url_open(base + '/confirmation').status_code, 404)
        page = html.fromstring(self.url_open('/dealer-locator?product=%s' % self.product.id).content)
        url = page.xpath("//a[normalize-space()='Send Enquiry']/@href")[0]
        form = html.fromstring(self.url_open(url).content)
        data = self.payload()
        data.update({item.get('name'): item.get('value') for item in
                     form.xpath("//form[contains(@class,'gt_enquiry')]//input[@type='hidden']")})
        self.assertIn('csrf_token', data)
        self.assertEqual(self.url_open(base + '/submit', data=dict(data, csrf_token='bad')).status_code, 400)
        for _ in range(2):
            res = self.url_open(base + '/submit', data=data)
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.url.endswith('/confirmation'))
            self.assertIn('Thank you for your enquiry', res.text)
            self.assertNotIn(data['email'], res.text)
        self.assertEqual(self.leads.search_count([('gt_original_id', '=', self.branch.id)]), 1)
