import time
from unittest.mock import patch

from lxml import html
from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, tagged

from ..models.matcher import InvalidFilter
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
        self.assertFalse(self.leads.search([('gt_reference', '!=', False)]))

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
        for state, expected in [('sent', 'sent'), ('exception', 'uncertain'), ('outgoing', 'queued')]:
            mail.sudo().with_context(gt_capability=__import__('odoo.addons.gt_dealer_locator.models.routing',
                fromlist=['CAPABILITY']).CAPABILITY).write(dict(state=state))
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

    def test_access(self):
        lead = self.accept(self.payload())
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

    def test_crm(self):
        lead = self.accept(self.payload())
        other = self.leads.create(dict(name='Unrelated'))
        with self.assertRaises(ValidationError):
            (lead | other).merge_opportunity()
        lead.convert_opportunity(self.partner, user_ids=self.manager.ids, team_id=self.team.id)
        self.assertEqual(lead.gt_branch_id, self.branch)
        lead.action_set_won()
        self.assertEqual(lead.won_status, 'won')
        lead.action_set_lost()
        self.assertFalse(lead.active)
        self.assertFalse(other.gt_reference)


@tagged('-at_install', 'post_install')
class TestEnquiryHTTP(RoutingCase, HttpCase):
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
        self.assertEqual(self.leads.search_count([('gt_reference', '!=', False)]), 1)

