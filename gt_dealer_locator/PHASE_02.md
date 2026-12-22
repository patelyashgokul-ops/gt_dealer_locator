# Phase 02 delivery and verification

Odoo 20 Community · gt_dealer_locator 20.0.2.0.0 · Golok Technology

## Baseline and changes

Reviewed Phase 01 models, ACLs, integrity hooks, fixtures, README and project-root .test/dealer168/REPORT.md. Both recorded baseline operations passed 32 tests. Local website_sale uses sale_product_domain, has_ecommerce_access, public category publication based on published products and website_sale.product. The native reseller controller and templates own /partners. No core or third-party changes were needed.

- Added models/matcher.py, controller.py, views/locator.xml, static/src/locator.js, static/src/locator.scss, tests/test_locator.py and this report.
- Updated the addon, models and tests initialization files, manifest, models/dealer.py and README.md. Phase 01 coverage and effective availability now share their decision functions with the matcher. Added product and category lookup indexes and a stored resized branch image. The staff access matrix is unchanged.

## Discovery and security

GET and CSRF-protected POST /dealer-locator render a filter form, result summary, cards, empty states and pagination. GET /dealer-locator/dealer/<id> shows a checked profile with bounded products. Its /image subroute revalidates access and serves a re-encoded JPEG. The product details inheritance adds Find a Dealer with the validated template ID. Directions use only public dealer destinations.

The matcher applies a server-selected website and company, active publication and explicit website membership, then checks current network validity. Dealer data requires elevated reads. The controller strips internal validation references before rendering. Product access uses the anonymous shop domain even in editor sessions. A product/category pair requires exact membership. Active product overrides take priority, then category exclusions beat inclusions and missing coverage fails. Category results require a visible covered product. A fresh available report for one such product satisfies available-only without promising category stock.

Territories combine active alternatives with AND inside each record. Missing details cannot confirm more specific areas. Normalization retains leading zeroes. Browser coordinates supply proximity only, via POST. Haversine uses 6371.0088 km, floating point clamping and unrounded ranking. Unknown distances sort last and cannot pass a radius. Freshness is evaluated at search time with the website interval and UTC verification date. Missing, stale and future reports are unknown. README covers sorting, deployment limits and the internal contract.

## Evidence

All filenames below are relative to the project-root .test/dealer168 directory. The disposable database is dealer168_91a2d6e7bc. Only addon tests ran. Counts use odoo.tests.result, excluding fixture operations.

| Run | Passed | Failed | Errors | Skipped | Evidence |
| --- | ---: | ---: | ---: | ---: | --- |
| Fresh dependencies and install | 43 | 0 | 0 | 0 | dealer168_91a2d6e7bc-deps.log and -install.log |
| First upgrade with expanded tests | 44 | 0 | 1 | 0 | dealer168_91a2d6e7bc-upgrade.log |
| Final upgrade | 45 | 0 | 0 | 0 | dealer168_91a2d6e7bc-final-upgrade.log |

The first upgrade exposed the Odoo 20 binary field API. The final version uses BinaryBytes and thumbnail.open(). Browser inspection also exposed missing QWeb status values and blank icon fonts. Explicit template variables, an inline storefront SVG and new assertions resolved both. The final upgrade ran 32 Phase 01 tests and 13 grouped Phase 02 tests. The fresh install preceded these fixes and the two additional tests. Multi-company, sibling website, anonymous HTTP, image denial, tampered filters, publication changes, coverage changes, escaping and private field checks passed. Python, XML, manifest paths and Node syntax passed in p02-static.txt. Odoo generated frontend bundles and rendered QWeb during HTTP and browser runs.

Chromium on the installed default theme passed width and overflow checks at 375, 768, 1024 and 1440 px. See website.py, p02-ui.log, extra.py, extra.log, p02-375.png, p02-768.png, p02-1024.png, p02-1440.png and p02-{directory,profile,product,variant,all,denied,empty}.png. Checks included keyboard Tab, selectors, territory, availability, pagination, nearest and recommended order, radius, denial, fallback SVG, HTTPS directions target and profile context. Switching Graphite to Silver changed the cart variant while preserving the locator template link. No purchase or external map request was needed.

### Solar System

scenario.py and scenario.out use Sample City, US and synthetic coordinates (37, -119). Available-only returned B at 5 km and C at 8 km. Nearest without that filter returned A at 2 km unavailable, B available, G at 6 km unknown and C available. D was excluded, E unpublished and F outside the territory. Recommended returned B, C, G, A. The browser opened B with product context. No enquiry was submitted.

### Measurements

volume.py and volume.out used ORM-created datasets rolled back after measurement. The query specified a product, country, city and coordinates. Each size includes the seven scenario records. Cold means ORM cache invalidated, warm means repeated in the same transaction. Measurements cover matcher execution including projection of 12 results, excluding HTTP and rendering.

| Branches | Eligible | Cold ms | Cold SQL | Warm ms | Warm SQL |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 97 | 216.98 | 23 | 98.71 | 4 |
| 1,000 | 997 | 914.93 | 23 | 930.83 | 4 |
| 5,000 | 4,997 | 4130.37 | 23 | 3204.69 | 4 |

### Limits and next phase

These are single local observations with shared partner and routing records. Broad searches still validate and rank candidates in memory. Profile and category matching can inspect many templates. Profile these workloads before large deployments. The picker lists 100 product choices with keyword narrowing and 200 categories plus current selections. Country changes require a search to load regions. Only the installed default theme and Chromium were exercised. No third-party theme, physical GPS, live network outage, screen reader or production load test was performed.

Phase 03 should call gt.dealer.matcher._validate_selection again at submission, enforce the required territory outcome and validate the CRM audience before assignment. No lead creation, notifications, release archive or publication work is included.
