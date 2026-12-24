import math
import re
from urllib.parse import urlencode

from odoo import fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain

from .dealer import normalized, covers


RANK = {"available": 0, "unknown": 1, "unavailable": 2}
IDS = {"product", "category", "country", "state", "page", "size"}
NUMBERS = {"lat", "lon", "radius"}


class InvalidFilter(ValueError):
    """Malformed public search parameter."""


def coordinates(lat, lon):
    for value, bound in ((lat, 90), (lon, 180)):
        if type(value) not in (int, float) or not -bound <= value <= bound:
            raise InvalidFilter("coordinates")
    return lat, lon


def distance(origin, destination):
    """Great-circle kilometres using the IUGG mean Earth radius."""
    a, b = map(math.radians, coordinates(*origin))
    c, d = map(math.radians, coordinates(*destination))
    h = math.sin((c-a)/2)**2 + math.cos(a)*math.cos(c)*math.sin((d-b)/2)**2
    return 12742.0176 * math.asin(math.sqrt(max(0, min(1, h))))


def normalize(params):
    if not isinstance(params, dict) or params.keys() - IDS - NUMBERS - {
        "city", "postal", "available", "sort", "keyword"
    }:
        raise InvalidFilter("filters")
    q = {"page": 1, "size": 12, "sort": "recommended"}
    for key, raw in params.items():
        if type(raw) is not str or len(raw) > 100 or any(ord(c) < 32 for c in raw):
            raise InvalidFilter("filters")
        if raw == "":
            continue
        value = raw.strip()
        if key in IDS:
            if not re.fullmatch("[1-9][0-9]{0,9}", value) or int(value) > 2147483647:
                raise InvalidFilter("identifier")
            value = int(value)
        elif key in NUMBERS:
            if not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?", value):
                raise InvalidFilter("location")
            value = float(value)
        elif key == "available" and value != "1":
            raise InvalidFilter("filters")
        q[key] = value
    if q["sort"] not in ("nearest", "name", "recommended") or q["page"] > 10000:
        raise InvalidFilter("filters")
    q["size"] = min(q["size"], 24)
    if NUMBERS.intersection(q):
        q["origin"] = coordinates(q.get("lat"), q.get("lon"))
        if not 0 < q.get("radius", 1) <= 20100:
            raise InvalidFilter("radius")
    if q.get("available") and not ("product" in q or "category" in q):
        raise InvalidFilter("selection")
    return q


def territory(branch, country, state, q):
    city, postal = normalized(q.get("city")), normalized(q.get("postal"))
    if not (country or state or city or postal):
        return "unspecified"
    incomplete = False
    for area in branch.territory_ids:
        if not area.active:
            continue
        if area._matches(country, state, city, postal):
            return "matched"
        if all(not expected or not actual or expected == actual for expected, actual in (
            (area.country_id, country), (area.state_id, state), (area.city, city),
            (area.postal_code, postal)
        )):
            incomplete = True
    return "location_incomplete" if incomplete else "territory_not_matched"


class Matcher(models.AbstractModel):
    _name = "gt.dealer.matcher"
    _description = "Dealer discovery and selection validation"

    def _catalog(self, site):
        # Always apply the anonymous shop policy, even in editor previews.
        public = site.with_user(site.sudo().user_id).with_context(
            website_id=site.id, allowed_company_ids=[site.company_id.id], active_test=True)
        products = public.env["product.template"]
        categories = public.env["product.public.category"]
        if not public.has_ecommerce_access():
            return products, categories, Domain.FALSE, Domain.FALSE
        return (products, categories, Domain(public.sale_product_domain()) & Domain("active", "=", True),
                Domain(public.website_domain()) & Domain("not_in_shop", "=", False))

    def _link(self, site, product):
        if not site.sudo().gt_locator_enabled:
            return False
        products, _, domain, _ = self._catalog(site)
        return products.search_count(domain & Domain("id", "=", product.id), limit=1)

    def _options(self, site, q):
        products, categories, pd, cd = self._catalog(site)
        visible = pd
        if q.get("keyword"):
            pd &= Domain("name", "ilike", q["keyword"])
        choices = products.search(pd, order="name, id", limit=100)
        if q.get("product"):
            choices |= products.search(visible & Domain("id", "=", q["product"]))
        cats = categories.search(cd & Domain("product_tmpl_ids", "any", visible),
                                 order="name, id", limit=200)
        if q.get("category"):
            cats |= categories.search(cd & Domain("id", "=", q["category"])
                                      & Domain("product_tmpl_ids", "any", visible))
        countries = self.env["res.country"].search([], order="name")
        states = self.env["res.country.state"].search([("country_id", "=", q.get("country") or False)])
        return {key: [(x.id, x.name) for x in records] for key, records in (
            ("product", choices), ("category", cats), ("country", countries), ("state", states))}

    def _branches(self, site, branch_id=None, candidates=None):
        domain = [("company_id", "=", site.company_id.id), ("website_ids", "in", site.ids),
                  ("published", "=", True), ("active", "=", True)]
        if branch_id is not None:
            domain.append(("id", "=", branch_id))
        if candidates is not None:
            # Resolve the positive shortlist once. A correlated coverage
            # predicate can repeatedly scan rules on newly populated sites.
            rules = self.env["gt.dealer.coverage"].sudo().search_fetch([
                ("company_id", "=", site.company_id.id), ("active", "=", True),
                ("supported", "=", True), "|",
                ("product_id", "in", candidates[0]), ("category_id", "in", candidates[1]),
            ], ["branch_id"], order="id")
            domain.append(("id", "in", rules.branch_id.ids))
        return self.env["gt.dealer.branch"].sudo().with_context(active_test=False).search(domain, order="id")

    def _validate_selection(self, site, branch_id, params):
        """Internal only. Re-run on submission, never accept a previous outcome."""
        if type(branch_id) is not int or not 0 < branch_id <= 2147483647:
            raise InvalidFilter("identifier")
        return self._match(site, params, branch_id)["validation"]

    def _match(self, site, params, branch_id=None, routing=False):
        q = normalize(params)
        site = site.sudo()
        result = dict(rows=[], total=0, q=q, label="", items=[], pages=0)
        validation = dict(eligible=False, branch=None, product=None, category=None, website=site,
                          company=site.company_id, territory="unspecified", availability="unknown")
        result["validation"] = validation

        def finish(reason):
            validation.update(reason=reason, eligible=reason == "eligible")
            result["reason"] = reason
            return result

        if not site.gt_locator_enabled:
            return finish("disabled")
        products, cats, pd, cd = self._catalog(site)
        if "category" in q:
            category = cats.search(cd & Domain("id", "=", q["category"]))
            if not category:
                return finish("product_not_visible")
            validation["category"] = category
            pd &= Domain("public_categ_ids", "in", category.ids)
            result["label"] = category.name
        if "product" in q:
            pd &= Domain("id", "=", q["product"])
        focused = "product" in q or "category" in q
        targets = products.search(pd, order="name, id") if focused or (branch_id and not routing) else products
        if focused and not targets:
            return finish("product_not_visible")
        if "product" in q:
            validation["product"] = targets
            result["label"] = targets.name
        country = self.env["res.country"].browse(q.get("country", [])).exists()
        state = self.env["res.country.state"].browse(q.get("state", [])).exists()
        if ("country" in q and not country) or ("state" in q and (not state or state.country_id != country)):
            raise InvalidFilter("location")
        if routing and branch_id == 0:
            return finish('eligible')
        allowed = set(cats.search(cd & Domain("id", "in", targets.public_categ_ids.ids)).ids)
        memberships = {p.id: allowed.intersection(p.public_categ_ids.ids) for p in targets}
        candidates = (targets.ids, list(allowed)) if focused and not branch_id else None
        branches = self._branches(site, branch_id, candidates)
        if not branches:
            if candidates:
                return finish("product_not_supported" if "product" in q else "category_not_supported")
            return finish("dealer_unavailable")
        now = fields.Datetime.now()
        rows = []
        stages = set()
        # Prefetch the related lines in bounded batches on large directories.
        for branch in self._iter_branches(branches):
            try:
                branch._validate_network()
            except ValidationError:
                continue
            stages.add("valid")
            area = territory(branch, country, state, q)
            validation["territory"] = area
            if area in ("location_incomplete", "territory_not_matched"):
                stages.add(area)
                continue
            stages.add("served")
            status, date = "unknown", None
            if targets:
                exact, groups = {}, {}
                for rule in branch.coverage_ids:
                    if rule.active:
                        if rule.product_id:
                            exact[rule.product_id.id] = rule.supported
                        else:
                            groups[rule.category_id.id] = rule.supported
                reports = {r.product_id.id: r for r in branch.availability_ids}
                matches = []
                for pid, categories in memberships.items():
                    if not covers(exact, groups, pid, categories):
                        continue
                    report = reports.get(pid)
                    effective = report._fresh_status(site, now) if report else "unknown"
                    verified = report.verified_at.date().isoformat() if effective != "unknown" else None
                    matches.append((pid, effective, verified))
                    if not branch_id and effective == "available":
                        break
                if focused and not matches:
                    continue
                if focused:
                    best, status, date = min(matches, key=lambda m: RANK[m[1]])
                    if date:
                        validation['verified'] = reports[best].verified_at
                if branch_id:
                    start = (q["page"]-1)*q["size"]
                    result["item_count"] = len(matches)
                    result["items"] = [(products.browse(pid).name, s, v)
                                       for pid, s, v in matches[start:start+q["size"]]]
            stages.add("supported")
            validation["availability"] = status
            if q.get("available") and status != "available":
                continue
            stages.add("availability")
            dest = branch._coordinates()
            km = distance(q["origin"], dest) if q.get("origin") and dest else None
            if "radius" in q and (km is None or km > q["radius"]):
                continue
            key = (branch.public_name.casefold(), branch.id)
            if q["sort"] != "name":
                key = (km if km is not None else math.inf, *key)
            if q["sort"] == "recommended":
                key = (RANK[status], *key)
            rows.append((key, branch, km, status, date, area))
        if not rows:
            if "valid" not in stages:
                return finish("routing_configuration_invalid")
            if "served" not in stages:
                return finish("location_incomplete" if "location_incomplete" in stages else "territory_not_matched")
            if "supported" not in stages:
                return finish("product_not_supported" if "product" in q else "category_not_supported")
            return finish("radius" if "availability" in stages else "availability_not_confirmed")
        rows.sort(key=lambda r: r[0])
        result["total"] = len(rows)
        result["pages"] = math.ceil(result.get("item_count", len(rows))/q["size"])
        start = 0 if branch_id else (q["page"]-1)*q["size"]
        if branch_id:
            validation["branch"] = rows[0][1]
        result["rows"] = [self._project(q, *row[1:]) for row in rows[start:start+q["size"]]]
        return finish("eligible")

    def _iter_branches(self, branches):
        for offset in range(0, len(branches), 1000):
            yield from branches.browse(branches.ids[offset:offset + 1000])

    def _project(self, q, branch, km, status, date, area):
        address = ", ".join(filter(None, (branch.address, branch.city, branch.state_id.name,
                                          branch.postal_code, branch.country_id.name)))
        dest = branch._coordinates()
        query = urlencode({"api": 1, "destination": "%s,%s" % dest if dest else address})
        context = urlencode({k: q[k] for k in ("product", "category") if k in q})
        path = f"/dealer-locator/dealer/{branch.id}"
        return dict(dealer=branch.id, name=branch.public_name, address=address, phone=branch.phone, hours=branch.hours,
                    email=branch.public_email if branch.show_email else False, description=branch.description,
                    directions="https://www.google.com/maps/dir/?" + query, status=status, date=date,
                    km=None if km is None else f"{km:.1f}", matched=area == "matched",
                    profile=path + ("?" + context if context else ""), image=path + "/image"
                    if branch.with_context(bin_size=True).thumbnail else False)
