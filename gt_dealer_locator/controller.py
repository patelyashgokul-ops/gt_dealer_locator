import base64
from io import BytesIO
from urllib.parse import urlencode

from PIL import Image, UnidentifiedImageError

from odoo import http
from odoo.http import request

from odoo.exceptions import ValidationError

from .models.matcher import InvalidFilter, NUMBERS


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
        return secure(request.render("gt_dealer_locator.directory", values, status=status))

    @http.route("/dealer-locator/dealer/<int:dealer>", type="http", auth="public", website=True,
                methods=["GET"], sitemap=False)
    def profile(self, dealer, **params):
        if params.keys() - {"product", "category", "page"} or not 0 < dealer <= 2147483647:
            return missing()
        try:
            check_input()
            values = request.env["gt.dealer.matcher"]._match(request.env.website, params, dealer)
        except InvalidFilter:
            return missing()
        if not values.pop("validation")["eligible"]:
            return missing()
        params.pop("page", None)
        values.update(profile=True, back="/dealer-locator?" + urlencode(params))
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
            with Image.open(BytesIO(base64.b64decode(branch.thumbnail))) as source:
                output = BytesIO()
                source.convert("RGB").save(output, "JPEG", quality=88)
        except (ValidationError, UnidentifiedImageError, OSError):
            return missing()
        return secure(request.make_response(output.getvalue(), headers=[("Content-Type", "image/jpeg")]))

