import re
import secrets
import time

from markupsafe import Markup
from psycopg2 import IntegrityError, OperationalError, errors

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import email_normalize
from odoo.tools import SQL
from odoo.tools.misc import hmac

from .dealer import MANAGER, check_route
from .matcher import InvalidFilter

LOCATION = ('country', 'state', 'city', 'postal')
CONTEXT = ('dealer', 'product', 'category', 'available')
LIMITS = dict(customer=120, email=254, phone=50, business=150, message=3000,
              consent=1, stock=1, trap=100, token=150)
PRIVATE = 'base.group_system'
STAFF = 'gt_dealer_locator.group_coordinator'
CAPABILITY = object()


def address(raw):
    if raw and re.fullmatch(r'[^\s@,;<>:]+@[^\s@,;<>:]+\.[^\s@,;<>:]+', raw):
        return email_normalize(raw)
    return False


class Routing(models.AbstractModel):
    _name = 'gt.dealer.routing.service'
    _description = 'Dealer enquiry routing'

    def _sign(self, scope, data):
        return hmac(self.sudo().env, 'gt.enquiry.' + scope, data)

    def _token(self, site, session, query, nonce=None):
        nonce = nonce or f'{int(time.time())}.{secrets.token_hex(16)}'
        binding = (site.id, site.sudo().company_id.id, session, nonce,
                   tuple(query.get(k, '') for k in CONTEXT))
        return nonce + '.' + self._sign('v1', binding)

    def _destination(self, site, branch):
        team = branch.team_id if branch else site.gt_fallback_team_id
        owner = branch.user_id if branch else site.gt_fallback_user_id or team.user_id
        check_route(site.company_id, team, owner)
        if (not site.gt_locator_enabled or not team or not owner or
                owner not in (team.member_ids | team.user_id) or
                not owner.with_user(owner).has_group('sales_team.group_sale_salesman') or
                not team.use_opportunities or (branch and not address(branch.recipient_email))):
            raise ValidationError(_('This destination is unavailable. Please choose another destination.'))
        return team, owner

    def _office_enabled(self, site):
        try:
            self._destination(site.sudo(), None)
        except ValidationError:
            return False
        return True

    def _recipient_key(self, branch):
        return self._sign('recipient', (branch.id, branch.partner_id.id, address(branch.recipient_email)))

    def _resolve(self, site, query, submit=True, lock=True):
        site = site.sudo()
        params = query.copy()
        dealer = params.pop('dealer', '')
        if dealer and (not re.fullmatch('[1-9][0-9]{0,9}', dealer) or int(dealer) > 2147483647):
            raise InvalidFilter('dealer')
        result = self.env['gt.dealer.matcher']._match(site, params, int(dealer or 0), routing=True)
        selection = result['validation']
        if not selection['eligible'] or (submit and (not params.get('country') or
                (dealer and selection['territory'] != 'matched'))):
            raise ValidationError(_('Check the service location or select another destination.'))
        branch = selection['branch']
        team, owner = self._destination(site, branch)
        if submit and lock:
            # Shared locks allow simultaneous enquiries. A concurrent update
            # to a row read by the matcher forces a transaction retry under
            # PostgreSQL repeatable read. Newly inserted rules are not locked.
            records = []
            if branch:
                records.extend((branch, branch.partner_id, branch.territory_ids,
                                branch.coverage_ids, branch.availability_ids))
            records.extend([site, team, owner, selection['product'], selection['category']])
            for rows in records:
                if rows:
                    self.env.cr.execute(SQL('SELECT id FROM %s WHERE id IN %s ORDER BY id FOR SHARE',
                                            SQL.identifier(rows._table), tuple(rows.ids)))
        return selection, result['label'], team, owner

    def _normalize(self, data):
        if data.keys() - LIMITS.keys() - set(CONTEXT + LOCATION):
            raise InvalidFilter('fields')
        for key, value in data.items():
            if (type(value) is not str or len(value) > LIMITS.get(key, 100) or
                    any(ord(c) < 32 and not (key == 'message' and c in '\r\n\t') for c in value)):
                raise InvalidFilter('fields')
        values = {k: data.get(k, '').strip() for k in LIMITS}
        values['email'] = address(values['email'])
        if (not all(values[k] for k in ('customer', 'email', 'message')) or values['trap'] or
                values['consent'] != '1' or values['stock'] not in ('', '1') or
                not re.fullmatch(r'[\d +().#xX-]*', values['phone'])):
            raise ValidationError(_('Check your contact details, message and acknowledgement.'))
        return values

    def _accept(self, site, session, data):
        values = self._normalize(data)
        query = {k: data[k].strip() for k in CONTEXT + LOCATION if data.get(k)}
        token = values.pop('token')
        if (not re.fullmatch(r'[0-9]{10}\.[a-f0-9]{32}\.[a-f0-9]{64}', token)
                or not secrets.compare_digest(token, self._token(site, session, query, token.rsplit('.', 1)[0]))):
            raise InvalidFilter('token')
        key = self._sign('key', token)
        digest = self._sign('payload', (query, values))
        site = site.sudo()
        leads = self.env['crm.lead'].sudo().with_context(
            {}, allowed_company_ids=site.company_id.ids, active_test=False, tracking_disable=True,
            mail_activity_quick_update=True, gt_capability=CAPABILITY)

        def receipt(record):
            if not record or record.gt_digest != digest:
                raise InvalidFilter('conflict')
            return record.gt_reference

        previous = leads.search([('gt_key', '=', key)], limit=1)
        if previous:
            return receipt(previous)
        if not site.gt_locator_enabled or not 0 <= time.time() - int(token[:10]) <= 3600:
            raise InvalidFilter('expired')
        selected, label, team, owner = self._resolve(site, query)
        branch = selected['branch']
        status = selected['availability'] if label and branch else False
        if status == 'unavailable' and values['stock'] != '1':
            raise ValidationError(_('Acknowledge the unavailable report to continue.'))
        ref = 'ENQ-' + secrets.token_hex(8).upper()
        destination = branch.public_name if branch else _('Head Office')
        try:
            with self.env.cr.savepoint():
                # Odoo logs failed SQL statements. Claim the submission key
                # before including any visitor data, even in a rolled-back INSERT.
                lead = leads.create(dict(
                    name=' - '.join(filter(None, (_('Enquiry'), label, destination))),
                    type='lead' if team.use_leads and owner.with_user(owner).has_group('crm.group_use_lead') else 'opportunity',
                    company_id=site.company_id.id, user_id=owner.id, team_id=team.id,
                    gt_key=key, gt_digest=digest, gt_reference=ref, gt_site_id=site.id))
                lead.write(dict(
                    contact_name=values['customer'], partner_name=values['business'],
                    email_from=values['email'], phone=values['phone'],
                    description=Markup('<p style="white-space:pre-wrap">%s</p>') % values['message'],
                    country_id=int(query['country']), state_id=int(query.get('state') or 0) or False,
                    city=query.get('city'), zip=query.get('postal'),
                    gt_original_id=branch.id if branch else False, gt_selection=query,
                    gt_product_id=int(query.get('product') or 0) or False,
                    gt_category_id=int(query.get('category') or 0) or False,
                    gt_availability=status, gt_verified=selected.get('verified'),
                    gt_notice='v1', gt_received=fields.Datetime.now(),
                    gt_requirement=values['message']))
                self._route(lead, branch, team, owner, 'selected' if branch else 'office_requested')
                return ref
        except errors.UniqueViolation as exc:
            if exc.diag.constraint_name != 'crm_lead_gt_submission':
                raise
            # The winner committed outside this REPEATABLE READ snapshot.
            with self.env.registry.cursor() as cr:
                cr.execute('SELECT gt_reference, gt_digest FROM crm_lead WHERE gt_key=%s', [key])
                row = cr.fetchone()
                if row and row[1] == digest:
                    return row[0]
            raise InvalidFilter('conflict') from None

    def _route(self, lead, branch, team, owner, reason, evidence=''):
        version = lead.gt_version + 1
        lead.write(dict(gt_branch_id=branch.id if branch else False,
                        gt_state='assigned' if branch else 'head_office', gt_version=version,
                        gt_recipient_key=self._recipient_key(branch) if branch else False,
                        gt_reason=reason, gt_routed=fields.Datetime.now(), team_id=team.id,
                        user_id=owner.id, gt_attempt=False, gt_mail_id=False, gt_failure=False))
        if (lead.company_id != lead.gt_site_id.company_id or lead.user_id != owner or
                lead.team_id != team or lead.partner_assigned_id):
            raise ValidationError(_('Invalid CRM assignment.'))
        lead.with_user(owner).check_access('write')
        lead._event(lead.gt_state, reason, evidence)
        if lead.gt_activity_id and lead.gt_activity_id.res_model == 'crm.lead' and lead.gt_activity_id.res_id == lead.id:
            lead.gt_activity_id.unlink()
        activity = lead.activity_schedule('mail.mail_activity_data_todo', user_id=owner.id,
                                          summary=_('Follow up enquiry %s', lead.gt_reference))
        lead.gt_activity_id = activity
        if branch:
            self._queue(lead)

    def _queue(self, lead):
        lead.gt_attempt = fields.Datetime.now()
        try:
            with self.env.cr.savepoint():
                sender = address(lead.company_id.email)
                if not sender:
                    raise ValidationError(_('Configure company email.'))
                template = lead.env.ref('gt_dealer_locator.dealer_notice')
                mail = lead.env['mail.mail'].create(dict(
                    subject=template._render_field('subject', lead.ids)[lead.id],
                    body_html=template._render_field('body_html', lead.ids)[lead.id],
                    email_from=sender, email_to=address(lead.gt_branch_id.recipient_email),
                    auto_delete=False, gt_enquiry_id=lead.id, gt_revision=lead.gt_version))
                lead.write(dict(gt_mail_id=mail.id, gt_failure=False))
        except (OperationalError, IntegrityError):
            raise
        except Exception:
            lead.gt_failure = 'Check sender, template and queue configuration'
            lead._event('preparation_failed')
        else:
            lead._event('queued')


    def _manage(self, lead, version, retry=False, target=None, reason='', evidence=''):
        lead.ensure_one()
        lead.check_access('write')
        if not self.env.user.has_group(MANAGER) or lead.company_id not in self.env.companies:
            raise AccessError(_('Dealer manager access required.'))
        lead = lead.sudo().with_context({}, allowed_company_ids=lead.company_id.ids, gt_manager_action=True,
                                        gt_capability=CAPABILITY, tracking_disable=True,
                                        mail_activity_quick_update=True)
        lead.lock_for_update()
        if (not lead.gt_reference or version != lead.gt_version or not lead.active
                or lead.won_status != 'pending' or lead.company_id != lead.gt_site_id.company_id):
            raise ValidationError(_('Refresh the enquiry and check its routing version and CRM status.'))
        branch = lead.gt_branch_id if retry else target
        query = dict(lead.gt_selection, dealer=str(branch.id) if branch else '')
        selection, _label, team, owner = self._resolve(lead.gt_site_id, query)
        mail = lead.gt_mail_id
        if mail:
            mail.lock_for_update()
        status = lead.gt_notification
        if status == 'uncertain':
            raise ValidationError(_('Review transport records before changing this routing.'))
        if retry:
            if (status != 'failed' or not branch or owner != lead.user_id or team != lead.team_id
                    or (mail and not mail._gt_current())
                    or (not mail and lead.gt_recipient_key != self._recipient_key(branch))):
                raise ValidationError(_('Retry requires a confirmed failure and unchanged destination.'))
            lead._event('retry')
            if mail:
                sender = address(lead.company_id.email)
                if not sender:
                    raise ValidationError(_('Configure the company sender before retrying.'))
                mail.email_from = sender
                mail.action_retry()
                lead.gt_attempt = fields.Datetime.now()
                lead._event('queued')
            else:
                self._queue(lead)
            if lead.gt_activity_id and not lead.gt_failure:
                lead.gt_activity_id.summary = _('Follow up enquiry %s', lead.gt_reference)
            return
        if (not reason.strip() or len(reason) > 240 or len(evidence) > 120 or
                (branch and not evidence.strip()) or (branch or False) == (lead.gt_branch_id or False)):
            raise ValidationError(_('Change destination and provide a reason and dealer sharing authorization.'))
        if mail:
            lead._event('previous_' + status)
            if status in ('queued', 'failed'):
                mail.write({'state': 'cancel'})
                lead._event('cancelled')
        self._route(lead, selection['branch'], team, owner, reason, evidence)


class Lead(models.Model):
    _inherit = 'crm.lead'

    gt_reference = fields.Char('Enquiry reference', copy=False, index='btree_not_null')
    gt_site_id = fields.Many2one('website', 'Origin website', copy=False, ondelete='restrict')
    gt_original_id = fields.Many2one('gt.dealer.branch', 'Original branch', copy=False, ondelete='restrict')
    gt_branch_id = fields.Many2one('gt.dealer.branch', 'Current branch', copy=False, ondelete='restrict', index=True)
    gt_product_id = fields.Many2one('product.template', 'Requested product', copy=False, ondelete='restrict')
    gt_category_id = fields.Many2one('product.public.category', 'Requested category', copy=False, ondelete='restrict')
    gt_state = fields.Selection([('assigned', 'Assigned'), ('head_office', 'Head office')], 'Routing', copy=False)
    gt_version = fields.Integer('Routing version', copy=False)
    gt_reason = fields.Char('Routing reason', copy=False, groups=STAFF)
    gt_received = fields.Datetime('Acknowledged at', copy=False)
    gt_notice = fields.Char('Privacy notice', copy=False)
    gt_routed = fields.Datetime('Routed at', copy=False)
    gt_verified = fields.Datetime('Report verified', copy=False)
    gt_availability = fields.Char('Reported availability', copy=False)
    gt_history = fields.Text('Routing history (UTC)', copy=False, groups=STAFF)
    gt_key = fields.Char(copy=False, groups=PRIVATE)
    gt_digest = fields.Char(copy=False, groups=PRIVATE)
    gt_selection = fields.Json(copy=False, groups=PRIVATE)
    gt_requirement = fields.Text(copy=False, groups=PRIVATE)
    gt_activity_id = fields.Many2one('mail.activity', copy=False, groups=PRIVATE)
    gt_mail_id = fields.Many2one('mail.mail', copy=False, groups=PRIVATE)
    gt_failure = fields.Char('Queue issue', copy=False, groups=STAFF)
    gt_attempt = fields.Datetime('Last queue attempt', copy=False)
    gt_notification = fields.Selection([
        ('internal', 'Not required'), ('queued', 'Queued'), ('sent', 'Sent'),
        ('failed', 'Failed'), ('cancelled', 'Cancelled'), ('uncertain', 'Delivery uncertain')],
        'Notification', compute='_gt_delivery', store=True, index='btree_not_null')
    gt_dealer_id = fields.Many2one(related='gt_branch_id.partner_id', string='Current dealer', store=True)
    gt_outcome = fields.Selection([
        ('open', 'Open'), ('won', 'Won'), ('lost', 'Lost'), ('other', 'Archived / other')],
        string='Enquiry outcome', compute='_gt_metrics', store=True)
    gt_conversion = fields.Float('Enquiry-to-won (%)', compute='_gt_metrics', store=True, aggregator='avg')
    gt_closed_rate = fields.Float('Closed win rate (%)', compute='_gt_metrics', store=True, aggregator='avg')

    @api.depends('gt_reference', 'won_status', 'type', 'active')
    def _gt_metrics(self):
        for lead in self:
            outcome = False
            if lead.gt_reference:
                if lead.won_status == 'won' and lead.type == 'opportunity':
                    outcome = 'won'
                elif lead.won_status == 'lost':
                    outcome = 'lost'
                elif lead.active and lead.won_status == 'pending':
                    outcome = 'open'
                else:
                    outcome = 'other'
            lead.gt_outcome = outcome
            lead.gt_conversion = lead.gt_closed_rate = 100 if outcome == 'won' else 0

    def _read_group_select(self, table, aggregate_spec):
        # Exclude non-closed rows before averaging, including in pivot subtotals.
        expression = super()._read_group_select(table, aggregate_spec)
        if aggregate_spec in ('gt_closed_rate:avg', 'gt_conversion:avg'):
            eligible = (SQL("%s IN ('won', 'lost')", table['gt_outcome'])
                        if aggregate_spec == 'gt_closed_rate:avg'
                        else SQL("%s IS NOT NULL", table['gt_reference']))
            return SQL("COALESCE(%s FILTER (WHERE %s), 0)", expression, eligible)
        return expression

    _gt_submission = models.Constraint('UNIQUE(gt_key)', 'Enquiry already received.')

    @api.depends('gt_mail_id.state', 'gt_mail_id.failure_type', 'gt_failure', 'gt_state')
    def _gt_delivery(self):
        for lead in self:
            mail = lead.gt_mail_id
            if not lead.gt_state:
                status = False
            elif lead.gt_state != 'assigned':
                status = 'internal'
            elif lead.gt_failure:
                status = 'failed'
            elif mail.state == 'exception' and mail.failure_type in (
                    'mail_email_missing', 'mail_email_invalid', 'mail_from_missing', 'mail_from_invalid'):
                status = 'failed'
            else:
                status = {'outgoing': 'queued', 'sent': 'sent', 'cancel': 'cancelled'}.get(mail.state, 'uncertain')
            lead.gt_notification = status

    gt_recipient_key = fields.Char(copy=False, groups=PRIVATE)
    gt_review = fields.Boolean('Routing review required', compute='_compute_gt_review',
                               search='_search_gt_review', groups=STAFF)
    gt_issue = fields.Char('Notification issue', compute='_compute_gt_issue', groups=STAFF)

    @api.depends('gt_notification', 'gt_failure')
    def _compute_gt_issue(self):
        for lead in self:
            lead.gt_issue = lead.gt_failure or {
                'failed': _('Check sender and recipient addresses.'),
                'cancelled': _('Check destination and routing eligibility.'),
                'uncertain': _('Verify transport history before further contact.'),
            }.get(lead.gt_notification, False)

    def _gt_route_valid(self, lock=True, resolved=None):
        self.ensure_one()
        if not self.gt_selection or self.company_id != self.gt_site_id.company_id:
            return False
        branch = self.gt_branch_id
        service = self.env['gt.dealer.routing.service']
        query = dict(self.gt_selection, dealer=str(branch.id) if branch else '')
        # Share identical eligibility checks only within this compute batch.
        # Dispatch always takes fresh locks and never uses a cached result.
        if resolved is None:
            resolved = {}
        key = self.gt_site_id.id, tuple(sorted(query.items()))
        if key not in resolved:
            try:
                resolved[key] = service._resolve(self.gt_site_id, query, lock=lock)
            except (InvalidFilter, ValidationError, AccessError):
                resolved[key] = None
        if not resolved[key]:
            return False
        selected, _, team, owner = resolved[key]
        return (team == self.team_id and owner == self.user_id
                and (not branch or selected['branch'] == branch and (
                    self.gt_mail_id._gt_current() if self.gt_mail_id else
                    self.gt_recipient_key == service._recipient_key(branch))))

    def _compute_gt_review(self):
        resolved = {}
        for lead in self:
            lead.gt_review = lead.gt_outcome == 'open' and not lead.sudo()._gt_route_valid(
                lock=False, resolved=resolved)

    def _search_gt_review(self, operator, value):
        if operator != 'in':
            return NotImplemented
        if True in value and False in value:
            return []
        # Apply caller rules before inspecting private routing configuration.
        leads = self.search([('gt_outcome', '=', 'open')])
        return [('id', 'in' if True in value else 'not in', leads.filtered('gt_review').ids)]

    def _event(self, event, reason='', evidence=''):
        actor = self.env.uid if self.env.context.get('gt_manager_action') else '-'
        line = f'{fields.Datetime.now()}  v{self.gt_version}  {event}  destination={self.gt_branch_id.id or "office"}  user={actor}  mail={self.gt_mail_id.id or "-"}  {reason} {evidence}'
        self.gt_history = ((self.gt_history or '') + '\n' + ' '.join(line.split())).strip()

    def _gt_internal(self):
        return self.env.su and self.env.context.get('gt_capability') is CAPABILITY

    @api.ondelete(at_uninstall=False)
    def _gt_keep_receipt(self):
        if any(self.mapped('gt_reference')):
            raise ValidationError(_('Archive dealer enquiries to retain their submission receipts.'))

    @api.model_create_multi
    def create(self, vals_list):
        if not self._gt_internal() and (any(k.startswith('default_gt_') and k[8:] in Lead.__dict__
                                            for k in self.env.context) or
                any(any(k.startswith('gt_') and k in Lead.__dict__ for k in vals) for vals in vals_list)):
            raise AccessError(_('Use the enquiry service.'))
        return super().create(vals_list)

    def write(self, vals):
        if not self._gt_internal():
            if any(k.startswith('gt_') and k in Lead.__dict__ for k in vals):
                raise AccessError(_('Routing fields are protected.'))
            keys = vals.keys() & {'company_id', 'team_id', 'user_id', 'partner_assigned_id'}
            if keys:
                self.check_access('write')
            if keys and any(r.gt_reference and any(r[k].id != vals[k] for k in keys) for r in self):
                raise AccessError(_('Use Reassign Dealer for routed enquiries.'))
        return super().write(vals)

    def _assert_portal_write_access(self):
        if not self.env.su:
            self.check_access('read' if self.env.user.share else 'write')
            if any(self.mapped('gt_reference')):
                raise AccessError(_('Use the internal CRM form for dealer enquiries.'))
        return super()._assert_portal_write_access()

    def _message_subscribe(self, partner_ids=None, subtype_ids=None, customer_ids=None):
        # Keep automatic CRM updates internal, even for contacts sharing a dealer's parent.
        managed = self.filtered('gt_reference')
        if not managed:
            return super()._message_subscribe(partner_ids, subtype_ids, customer_ids)
        if ordinary := self - managed:
            super(Lead, ordinary)._message_subscribe(partner_ids, subtype_ids, customer_ids)
        internal = self.env['res.partner'].sudo().browse(partner_ids or []).filtered(
            lambda partner: not partner.partner_share)
        return super(Lead, managed)._message_subscribe(internal.ids, subtype_ids, [])

    def _notify_get_recipients(self, message, **kwargs):
        recipients = super()._notify_get_recipients(message, **kwargs)
        if self and self.gt_reference:
            # Also cover old followers. Explicit outbound correspondence remains
            # an internal salesperson decision, independent of the dealer queue.
            direct = (message.sudo().partner_ids | message.sudo().partner_cc_ids).ids
            return [r for r in recipients if not r.get('id') or r['id'] in direct
                    or (r.get('uid') and not r.get('ushare'))]
        return recipients

    def _merge_opportunity(self, *args, **kwargs):
        if any(self.mapped('gt_reference')):
            raise ValidationError(_('Keep dealer enquiries separate to preserve consent and history.'))
        return super()._merge_opportunity(*args, **kwargs)

    def assign_partner(self, partner_id=False):
        if any(self.mapped('gt_reference')):
            raise AccessError(_('Use the dealer enquiry workflow for reseller assignment.'))
        return super().assign_partner(partner_id)

    def action_gt_manage(self):
        self.ensure_one()
        self.check_access('write')
        if not self.env.user.has_group(MANAGER) or not self.gt_reference:
            raise AccessError(_('Manager access required.'))
        wizard = self.env['gt.dealer.change'].create(dict(lead_id=self.id, version=self.gt_version))
        return dict(type='ir.actions.act_window', res_model=wizard._name, res_id=wizard.id,
                    views=[(False, 'form')], target='new', name=_('Manage enquiry'))


class Forward(models.TransientModel):
    _inherit = 'crm.lead.forward.to.partner'

    def action_forward(self):
        # Native forwarding prepares mail before writing the assigned partner.
        if any(self.assignation_lines.lead_id.mapped('gt_reference')):
            raise AccessError(_('Dealer enquiries cannot be forwarded through the reseller wizard.'))
        return super().action_forward()


class Change(models.TransientModel):
    _name = 'gt.dealer.change'
    _description = 'Manage enquiry'

    lead_id = fields.Many2one('crm.lead', required=True, readonly=True)
    version = fields.Integer(required=True, readonly=True)
    previous_id = fields.Many2one(related='lead_id.gt_branch_id')
    status = fields.Selection(related='lead_id.gt_notification')
    branch_id = fields.Many2one('gt.dealer.branch', 'New dealer (empty for head office)')
    reason = fields.Char(size=240)
    evidence = fields.Char('Customer authorization reference', size=120)

    def action_apply(self):
        self.ensure_one()
        self.check_access('write')
        self.env['gt.dealer.routing.service']._manage(
            self.lead_id, self.version, target=self.branch_id, reason=self.reason or '', evidence=self.evidence or '')
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_retry(self):
        self.ensure_one()
        self.check_access('write')
        self.env['gt.dealer.routing.service']._manage(self.lead_id, self.version, retry=True)
        return {'type': 'ir.actions.client', 'tag': 'reload'}


class DealerMail(models.Model):
    _inherit = 'mail.mail'

    gt_enquiry_id = fields.Many2one('crm.lead', copy=False, ondelete='restrict', groups=PRIVATE)
    gt_revision = fields.Integer(copy=False, groups=PRIVATE)
    _gt_intent = models.Constraint('UNIQUE(gt_enquiry_id, gt_revision)', 'Notification already prepared.')

    def _gt_current(self):
        lead = self.gt_enquiry_id
        return (lead.gt_mail_id == self and lead.gt_version == self.gt_revision
                and (not lead.gt_recipient_key or lead.gt_recipient_key ==
                     self.env['gt.dealer.routing.service']._recipient_key(lead.gt_branch_id))
                and self.email_to == address(lead.gt_branch_id.recipient_email)
                and not (self.recipient_ids or self.recipient_cc_ids or self.email_cc)
                and lead.company_id == lead.gt_site_id.company_id)

    def unlink(self):
        leads = self.sudo().mapped('gt_enquiry_id').filtered(lambda l: l.gt_mail_id in self)
        result = super().unlink()
        if leads:
            leads.invalidate_recordset(['gt_mail_id'])
            leads.modified(['gt_mail_id'])
        return result

    def write(self, vals):
        if vals.get('state') == 'outgoing' and self.sudo().mapped('gt_enquiry_id') and not (
                self.env.context.get('gt_capability') is CAPABILITY):
            raise AccessError(_('Retry from the dealer enquiry.'))
        return super().write(vals)

    def _postprocess_sent_message(self, *args, **kwargs):
        result = super()._postprocess_sent_message(*args, **kwargs)
        for mail in self.sudo().exists().filtered('gt_enquiry_id'):
            lead = mail.gt_enquiry_id.with_context(gt_capability=CAPABILITY, tracking_disable=True)
            if lead.gt_mail_id == mail:
                lead._event('transport_' + lead.gt_notification)
                if lead.gt_activity_id and lead.gt_notification in ('failed', 'uncertain'):
                    lead.gt_activity_id.summary = _('Review delivery and follow up %s', lead.gt_reference)
        return result

    def _send(self, *args, **kwargs):
        # Lock one lead immediately before native delivery, including auto-commit batches.
        dealer = self.sudo().filtered('gt_enquiry_id')
        if not dealer:
            return super()._send(*args, **kwargs)
        ordinary = self - dealer
        if ordinary:
            super(DealerMail, ordinary)._send(*args, **kwargs)
        for mail in dealer:
            lead = mail.gt_enquiry_id
            lead.lock_for_update()
            mail.lock_for_update()
            if mail.state != 'outgoing':
                continue
            if not mail._gt_current() or not lead._gt_route_valid():
                mail.write({'state': 'cancel'})
                if lead.gt_mail_id == mail:
                    lead.with_context(gt_capability=CAPABILITY)._event('dispatch_cancelled')
                continue
            super(DealerMail, mail)._send(*args, **kwargs)
        return True
