# Phase 03 · Dealer enquiries

**Final upgrade · 68 passed, 0 failed, 0 errors, 0 skipped.** The final set comprises 32 Phase 01 tests, 13 Phase 02 tests and 23 grouped Phase 03 tests. The 82 acceptance cases share fixtures, browser scenarios and independent transaction probes.

## Baseline and implementation

Reviewed the Phase 01 record at project-root .test/dealer168/REPORT.md (32 tests), PHASE_02.md (45 on upgrade), existing tests, ACLs, integrity checks, public search and Odoo 20 Community sources. Local CRM defaults depend on Leads access. CRM team allocation searches unowned records. Native reseller forwarding writes partner and owner and can generate mail. The portal rule grants commercial hierarchy access via partner_assigned_id. An explicit branch and a single detached mail are used instead. No native dealer portal access is requested.

New files are models/routing.py, views/enquiry.xml, views/routing.xml, static/src/enquiry.js, tests/test_routing.py and this report. Changes cover __manifest__.py, controller.py, models/__init__.py, models/matcher.py, models/website.py, security/ir.access.csv, tests/__init__.py, views/dealer.xml, views/locator.xml and README.md. No vendor code changes or release packaging.

- The website policy adds gt_privacy_path. Cards and profiles carry a session search key. GET /dealer-locator/enquiry shows the selected destination and service fields. POST /dealer-locator/enquiry/submit validates CSRF, form shape, lengths, a trap, contacts, acknowledgement and the session signature. GET /dealer-locator/enquiry/confirmation reads only the session's most recent receipt. The acknowledgement is separate from marketing. Requesting head office requires a separate selection.
- gt.dealer.routing.service calls the existing matcher with a single branch, or catalogue-only mode for head office. It validates publication, website, company, product/category coverage, territory and requested freshness. The owner must belong to the active team and be able to write the lead. Missing destinations fail closed. Only assigned and head_office states are needed. There is no orphan review queue.
- crm.lead holds gt_reference, website, original/current branches, product/category, original location and filter context, report status/time, acknowledgement version/time, key and digest, requirement, state, reason, version, timestamps, activity and mail references. Protected history text on the same record inherits CRM access and is restricted to dealer staff. It is not an independent log table. The manager-only gt.dealer.change wizard checks CRM rights, version, open state, new eligibility, reason and authorization reference. It replaces the tracked follow-up. Native merge is blocked for routed leads.
- Database uniqueness on gt_key serializes duplicate creation. A savepoint recovers from a conflict and a separate read-only lookup sees the winner outside the losing repeatable-read snapshot. A different digest fails. Shared locks cover existing configuration rows during routing. They do not prove exclusion of all new rule insertions. The lead and mail locks serialize manager decisions and dispatch.
- mail.mail links gt_enquiry_id and gt_revision with a unique constraint. The dedicated template renders a minimal message without a CRM URL. The standard queue runs after commit. Queued, sent, failed, cancelled and uncertain derive from retained evidence, with internal for head office. Unknown failures and missing mail block retry. Confirmed retry reuses the same mail or prepares the first mail after a preparation failure. SMTP acceptance does not guarantee receipt. See README for deployment and troubleshooting.

## Verification

Evidence is under project-root .test/dealer168. Disposable database dealer168_40a20a7976 used loopback HTTP and disabled cron. No live transport was requested. From that evidence directory run PowerShell final.ps1 with the disposable name and modes deps, install, upgrade and serve. The suite uses --test-tags=/gt_dealer_locator. Use p3shell.ps1 with script basenames on this specific fixture only. p3static.py runs from the addon with the project virtual environment.

The fresh install passed all 45 previous tests with zero failures or errors (dealer168_40a20a7976-final-install.log). The Phase 03 tests were added after that invocation. Initial focused runs had four errors in nine tests and one error in twelve. Corrections covered a shadowed translation callable, two fixture transitions and private mail access in filters. The first focused upgrade hit a registry lock during fixture setup. See the separate final upgrade log. Python, XML, manifest paths and enquiry JavaScript passed p3static.txt.

The Solar System fixture in p3seed.py reproduced available B at 5 km and C at 8 km, excluding A at 2 km. Without the filter A, B, G and C ranked by distance. p3race.py used two independent cursors and a barrier for each race. The initial race produced the same receipt twice, one accepted retry and one accepted reassignment. The losing manager calls received LockError. The old outgoing mail was cancelled. Initial duplicate SQL logging included synthetic contact fields. The subsequent implementation claims the key before writing contact fields.


## Final evidence

Run these commands from .test/dealer168 on the isolated fixture. The recorded name is for evidence lookup only. For a fresh reproduction generate a new name and adapt fixture assertions and paths.

```powershell
powershell -ExecutionPolicy Bypass -File final.ps1 dealer168_40a20a7976 deps
powershell -ExecutionPolicy Bypass -File final.ps1 dealer168_40a20a7976 install
powershell -ExecutionPolicy Bypass -File final.ps1 dealer168_40a20a7976 upgrade
powershell -ExecutionPolicy Bypass -File routing.ps1 dealer168_40a20a7976 upgrade
powershell -ExecutionPolicy Bypass -File focused.ps1 dealer168_40a20a7976 upgrade
powershell -ExecutionPolicy Bypass -File combined.ps1 dealer168_40a20a7976 upgrade
powershell -ExecutionPolicy Bypass -File coverage.ps1 dealer168_40a20a7976 upgrade
powershell -ExecutionPolicy Bypass -File acceptance.ps1 dealer168_40a20a7976 upgrade
powershell -ExecutionPolicy Bypass -File p3shell.ps1 p3race2
powershell -ExecutionPolicy Bypass -File p3shell.ps1 p3integration
```

| Run | Passed | Failures | Errors | Skipped |
| --- | ---: | ---: | ---: | ---: |
| final-install | 45 | 0 | 0 | 0 |
| final-upgrade | 60 | 0 | 0 | 0 |
| routing-upgrade | 18 | 0 | 0 | 0 |
| focused-upgrade | 20 | 0 | 0 | 0 |
| combined-upgrade | 66 | 0 | 0 | 0 |
| coverage-upgrade | 22 | 0 | 0 | 0 |
| acceptance-upgrade | 68 | 0 | 0 | 0 |

Each row uses odoo.tests.result in dealer168_40a20a7976-<run>.log. Do not sum overlapping runs. The combined upgrade includes 32 Phase 01, 13 Phase 02 and 21 Phase 03 grouped tests. The focused scripts use --test-tags=/gt_dealer_locator:TestRouting. Tests check public and commercial partner child denial, coordinator and import writes, sibling website denial, company-scoped history, native forwarding denial, status filters, missing mail, rollback, retry and reassignment. Native transport was patched at send_email for acceptance, confirmed sender failure and ambiguous failure. No live SMTP was used.

p3race2.out records two concurrent submissions returning ENQ-8B2B56465F2D8546 and one lead. One retry and one transfer succeeded, each competing request received LockError. The second SQL log no longer contains the race email. p3integration.out shows a separate commit unpublishing the branch after the first eligibility read. PostgreSQL rejected the stale submission by serialization failure. No corresponding lead remained. Publication was restored. The same public enquiry used for manager retry and transfer was exercised through customer assignment, conversion API and draft quotation, rolled back after checking. Three local ORM acceptance observations excluding commit were 210.9, 109.9 and 85.0 ms. These are not load benchmarks.

### HTTP and UI

Use p3-optimized-*.png for the final optimized website and CRM walkthrough. p3normal.log and p3-normal-*.png are diagnostic evidence from a failed cache run. Generated attachment records in the disposable database pointed to missing or empty files. p3cache.py, p3rebuild.py and p3font.py cleared affected generated test assets and used Odoo to regenerate them. p3optimized.py verified loaded styling, four widths, submissions, the CRM list, form and manager dialog. p3font.txt records the final font check (HTTP 200 and 38,244 bytes). No core changes were made.

- p3http.py and p3http.log show CSRF, dealer and team manipulation rejection, invalid email, oversized message, missing consent and territory handling, two 303 responses for one form, conflicting reuse denied, and anonymous receipt denial. While the test suite temporarily changed branch data, Odoo retried a database deadlock and completed the request. Run independent load tests separately from fixtures that update the same rows.
- Chromium p3ui3.py and p3ui4.py cover card, profile, category, general, mobile product submission and head office. p3-{375,768,1024,1440}.png show the form without horizontal overflow. See p3-{profile,category,general,confirmation,office,office-receipt}.png. An initial strict selector matched two main elements. Passing debug directly in search was rejected. An empty search exposed duplicate head office links, corrected in the final XML. The browser checks used debug assets after generated filestore cache misses. No physical mobile device was tested.
- p3invalidate.log and p3-{validation,unpublished}.png confirm mandatory consent, field recovery and unpublication after form opening with no lead. p3actions.log and p3-{list,lead,manager,failure,transfer,reassigned,workbench}.png show the simulated failed mail, UI retry, transfer B to C with authorization, preserved original, v2 queued and head office list. p3restricted.out and p3-coordinator.png show a CRM-authorized coordinator seeing history without management controls. The disposable user was disabled after the test.


### Coverage guide

The identifiers in the brief describe acceptance cases. Multiple assertions share the same transactional fixtures.

| Cases | Primary evidence |
| --- | --- |
| T01–T10 | TestEnquiryHTTP.test_web, test_route_and_replay, test_context, test_territory_and_changes, p3ui3 |
| T11–T23 | test_change_after_form, test_website_scope, test_territory_and_changes, test_context, test_unavailable_and_snapshot, TestMatching, p3invalidate |
| T24–T32 | test_web, test_token_scope, test_atomic_rollback, test_route_and_replay, p3race2, p3integration |
| T33–T37 | test_context, test_website_scope, test_cross_company_and_website_transfer, p3ui4, p3invalidate |
| T38–T50 | test_native_transport_boundary, test_native_transport_exceptions, test_delivery, test_missing_mail, test_recipient_change_blocks_transport, test_preparation_failure, test_native_forward_denied, p3race2 |
| T51–T60 | test_manager, test_access, test_ineligible_replacement, test_cross_company_and_website_transfer, p3actions, p3race2 |
| T61–T73 | test_access, test_company_history_access, test_native_forward_denied, test_no_marketing_or_customer_creation, test_web, test_token_scope, p3http, p3restricted |
| T74–T79 | test_crm, test_route_and_replay, test_manager, p3integration |
| T80–T82 | TestDealer, TestMatching, TestPublic, TestEnquiryHTTP, p3ui3, p3actions, p3integration |

The later coverage.ps1 model run passed 22 tests, zero failures, errors or skips. It explicitly enabled Leads, asserted conversion from lead to opportunity and reopening, and checked marketing contacts and cross-company transfer rejection.

## Limits and next phase

- Authorization references are manager attestations. The business must retain the matching evidence separately. No automatic legal compliance, recall or guaranteed delivery is implied. A changed recipient or unknown transport outcome requires manual resolution. Confirmation is the latest session receipt. Earlier tabs may show the latest receipt.
- The public route does not issue native reseller assignments. Phase 04 should audit the wider native portal, chatter, attachment and forwarding workflows for unrelated records before enabling any such integration. Keep the portal boundary closed.
- Shared locks cover existing rows. New exclusions inserted concurrently and many-to-many changes have not been exhaustively interleaved. Session and proxy safeguards require deployment configuration. Verify provider-specific mail failures and outgoing server policies with a controlled mail sink before rollout. There is no distributed application rate limiter.
- Only the default theme and Chromium were exercised. Repeat browser coverage with additional languages and target themes. Complete Phase 04 reporting, broader workflow combinations and full regression separately. No release archive or publication claim.

