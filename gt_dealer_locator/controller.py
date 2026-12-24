import secrets
from io import BytesIO
from urllib.parse import urlencode

from PIL import Image, UnidentifiedImageError

from odoo import http
from odoo.exceptions import ValidationError
from odoo.http import request

from .models.matcher import InvalidFilter, NUMBERS
from .models.routing import CONTEXT, LOCATION


def secure(response):
    response.headers.update({"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer",
                             "X-Content-Type-Options": "nosniff"})
    return response


def missing():
    return secure(request.make_response("404", status=404))


def check_input():
    data = request.httprequest
    if (NUMBERS.intersection(data.args) or len(data.query_string) > 2048
            or (data.content_length or 0) > 4096
            or any(len(data.values.getlist(k)) != 1 for k in data.values)):
        raise InvalidFilter("filters")


class Locator(http.Controller):
    @http.route("/dealer-locator", type="http", auth="public", website=True, methods=["GET", "POST"],
                csrf=True, sitemap=False)
    def directory(self, **params):
        site = request.env.website
        matcher = request.env["gt.dealer.matcher"]
        values = dict(profile=False, rows=[], q={}, pages=0, total=0, label="", options={})
        status = 200
        if not site.sudo().gt_locator_enabled:
            values["reason"] = "disabled"
            status = 404
        else:
            try:
                check_input()
                result = matcher._match(site, params)
            except InvalidFilter:
                values["reason"] = "invalid"
                status = 400
            else:
                result.pop("validation")
                values.update(result)
            values["options"] = matcher._options(site, values["q"])
            values["default_radius"] = site.sudo().gt_radius_km or ""
        links(site, values)
        return secure(request.render("gt_dealer_locator.directory", values, status=status))

    @http.route("/dealer-locator/dealer/<int:dealer>", type="http", auth="public", website=True,
                methods=["GET"], sitemap=False)
    def profile(self, dealer, **params):
        key = params.pop('search', '')
        if params.keys() - {"product", "category", "page"} or not 0 < dealer <= 2147483647:
            return missing()
        try:
            check_input()
            filters = params.copy()
            if key:
                saved = request.session.get('gt_searches', {}).get(key)
                if saved is None or any(saved.get(k) != params.get(k) for k in ('product', 'category')):
                    return missing()
                filters.update(saved)
            values = request.env["gt.dealer.matcher"]._match(request.env.website, filters, dealer)
        except InvalidFilter:
            return missing()
        if not values.pop("validation")["eligible"]:
            return missing()
        params.pop("page", None)
        values.update(profile=True, back="/dealer-locator?" + urlencode(params))
        links(request.env.website, values, key)
        return secure(request.render("gt_dealer_locator.profile", values))

    @http.route("/dealer-locator/dealer/<int:dealer>/image", type="http", auth="public", website=True,
                methods=["GET"], sitemap=False)
    def image(self, dealer, **params):
        site = request.env.website.sudo()
        if params or not site.gt_locator_enabled or not 0 < dealer <= 2147483647:
            return missing()
        branch = request.env["gt.dealer.matcher"]._branches(site, dealer)
        if not branch or not branch.thumbnail:
            return missing()
        try:
            branch._validate_network()
            with branch.thumbnail.open() as stream, Image.open(stream) as source:
                output = BytesIO()
                source.convert("RGB").save(output, "JPEG", quality=88)
        except (ValidationError, UnidentifiedImageError, OSError):
            return missing()
        return secure(request.make_response(output.getvalue(), headers=[("Content-Type", "image/jpeg")]))




BASE = '/dealer-locator/enquiry'


def links(site, values, key=''):
    q = values['q']
    searches = request.session.get('gt_searches', {})
    if not key or key not in searches:
        key = secrets.token_hex(12)
        searches = dict(list(searches.items())[-7:])
        searches[key] = {k: str(q[k]) for k in CONTEXT + LOCATION if q.get(k)}
        request.session['gt_searches'] = searches
    values['search_key'] = key
    for row in values['rows']:
        row['enquiry'] = BASE + '?' + urlencode(dict(search=key, dealer=row['dealer']))
        row['profile'] += ('&' if '?' in row['profile'] else '?') + 'search=' + key
    values['office'] = (BASE + '?search=' + key if
                        request.env['gt.dealer.routing.service']._office_enabled(site) else False)


class Enquiry(http.Controller):
    def _render(self, query, data, error='', status=200):
        site = request.env.website
        service = request.env['gt.dealer.routing.service']
        office = service._office_enabled(site)
        fallback = False
        if office and query.get('dealer'):
            key = secrets.token_hex(12)
            searches = dict(list(request.session.get('gt_searches', {}).items())[-7:])
            searches[key] = {k: v for k, v in query.items() if k not in ('dealer', 'available')}
            request.session['gt_searches'] = searches
            fallback = BASE + '?search=' + key
        try:
            selected, label, _, _ = service._resolve(site, query, submit=False)
        except (InvalidFilter, ValidationError):
            # Incomplete service area is recoverable. Rebuild only the public
            # summary without location and require a fresh match on every POST.
            try:
                if not error:
                    raise InvalidFilter('selection')
                selected, label, _, _ = service._resolve(
                    site, {k: v for k, v in query.items() if k in CONTEXT}, submit=False)
            except (InvalidFilter, ValidationError):
                return secure(request.render('gt_dealer_locator.enquiry_error', dict(office=fallback), status=409))
        branch = selected['branch']
        card = request.env['gt.dealer.matcher']._project({}, branch, None, None, None, '') if branch else {}
        values = dict(card=card, label=label, availability=selected['availability'], query=query,
                      countries=request.env['res.country'].search([], order='name'),
                      states=request.env['res.country.state'].search([], order='name'),
                      data=data, error=error, policy=site.sudo().gt_privacy_path,
                      token=data.get('token') or service._token(site, request.session.sid, query))
        return secure(request.render('gt_dealer_locator.enquiry', values, status=status))

    @http.route(BASE, type='http', auth='public', website=True, methods=['GET'], sitemap=False)
    def form(self, **params):
        if not request.env.website.sudo().gt_locator_enabled:
            return missing()
        try:
            check_input()
        except InvalidFilter:
            return missing()
        key = params.pop('search', '')
        if params.keys() - set(CONTEXT) or (key and key not in request.session.get('gt_searches', {})):
            return missing()
        query = dict(request.session.get('gt_searches', {}).get(key, {}))
        if key and params.keys() - {'dealer'}:
            return missing()
        query.update(params)
        if not query.get('dealer'):
            query.pop('available', None)
        return self._render(query, {})

    @http.route(BASE + '/submit', type='http', auth='public', website=True, methods=['POST'],
                csrf=True, sitemap=False)
    def submit(self, **params):
        site = request.env.website
        raw = request.httprequest
        if (not site.sudo().gt_locator_enabled or raw.args or raw.mimetype != 'application/x-www-form-urlencoded'
                or not 0 < (raw.content_length or 0) <= 32768 or any(len(raw.form.getlist(k)) != 1 for k in raw.form)):
            return missing()
        service = request.env['gt.dealer.routing.service']
        try:
            with request.env.cr.savepoint():
                ref = service._accept(site, request.session.sid, params)
        except InvalidFilter:
            return secure(request.render('gt_dealer_locator.enquiry_error', dict(office=False), status=400))
        except ValidationError:
            query = {k: params[k] for k in CONTEXT + LOCATION if params.get(k)}
            return self._render(query, params, True, 422)
        request.session['gt_receipt'] = [site.id, site.company_id.id, ref]
        return secure(request.redirect(BASE + '/confirmation', code=303))

    @http.route(BASE + '/confirmation', type='http', auth='public', website=True, methods=['GET'], sitemap=False)
    def confirmation(self, **params):
        site = request.env.website
        receipt = request.session.get('gt_receipt', [])
        if params or not site.sudo().gt_locator_enabled or receipt[:2] != [site.id, site.company_id.id]:
            return missing()
        lead = request.env['crm.lead'].sudo().with_context(active_test=False).search([
            ('gt_reference', '=', receipt[2]), ('gt_site_id', '=', site.id),
            ('company_id', '=', site.company_id.id)], limit=1)
        if not lead:
            return missing()
        branch = lead.gt_original_id
        destination = (branch.public_name if branch.published and branch.active and site in branch.website_ids
                       else 'Dealer team') if branch else 'Head Office'
        return secure(request.render('gt_dealer_locator.received', dict(
            reference=receipt[2], destination=destination, subject=lead.gt_product_id.name or lead.gt_category_id.name)))
