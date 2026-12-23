# Dealer Locator & Lead Routing · Phase 04

Odoo 20 Community, addon 20.0.4.0.0. Evidence references below are relative to the project directory `.test/dealer168/`. All work used synthetic data, loopback HTTP and disabled queue cron. No live delivery, store publication or release packaging.

## Baseline and implementation

The Phase 01 record in REPORT.md documents 32 foundation tests. PHASE_02.md records 45 tests after discovery. PHASE_03.md records 68 after routing. The final regression executed all three suites again, plus eight new tests. The 71 Phase 04 scenarios share test methods and manual checks.

Added views/performance.xml, tests/test_performance.py and this report. Updated __manifest__.py, models/dealer.py, models/matcher.py, models/routing.py, models/website.py, security/ir.access.csv, views/dealer.xml, views/routing.xml, tests/__init__.py and README.md. Existing public controllers, templates, assets and earlier tests remain in place. No core or dependency changes.

| Area | Classification after review | Decision and evidence |
| --- | --- | --- |
| Branches, publication, product/category precedence, territories, distance and public discovery | Implemented and verified | TestDealer, TestMatching, TestPublic and Chromium |
| Receipt, replay, fallback, assignment, history, transfer and CRM progression | Implemented and verified | TestRouting, TestEnquiryHTTP, p4actions.txt and p4racefinal.out |
| Reporting and branch counts | Implemented and verified | Added native pivot, graph, searchable list, restricted smart count and drill-down. TestPerformance and p4geo.txt |
| Exception monitoring and lifecycle | Implemented and verified | Added stored queue status, dispatch revalidation, dynamic review and report freshness. TestPerformance and TestRouting |
| Shared partner and portal denial | Implemented and verified | TestExternalIsolation, including initial, transferred and archived states |
| Positive dealer portal access | Not applicable | Email-only handoff. No external portal entitlement is issued |
| Company and website boundaries | Implemented and verified for tested cases | Two operating companies, shared product and partner, separate teams, sibling website denial, enabled-company switching and export checks |
| Operational safeguards | Partially implemented | Proxy throttling, legal authorization records, retention and provider-side delivery reconciliation remain deployment responsibilities |

## Business semantics

Only crm.lead rows carrying gt_reference enter the report. The action includes inactive records and uses the caller's native CRM access. No reporting table or elevated aggregation. The branch button applies a fixed current-branch domain. The action search provides creation-date presets. It does not imply a closing date. Original branch stays empty for an initial office request. A blank current branch represents the internal desk. Changing perspective never creates another enquiry. The history is an audit trail, not a point-in-time reporting engine.

The local crm/models/crm_lead.py computes won_status from stage, probability and active state. A won opportunity requires native won status. CRM loss requires inactive and zero probability. Open means active and pending. Remaining archived or anomalous rows are separate. Restoring updates the outcome. The pivot averages 100 for a win and zero otherwise. SQL FILTER limits the closed denominator to won and lost rows, including for totals across unequal groups. Empty eligible sets yield zero. Count includes other archived enquiries. No accounting measures were introduced.

| Fixture | Count | Won | Open | Lost | Won / all | Won / closed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 70 | 12 | 38 | 20 | 17.14% | 37.50% |
| B | 130 | 45 | 62 | 23 | 34.62% | 66.18% |
| C | 100 | 30 | 50 | 20 | 30.00% | 60.00% |
| Total | 300 | 87 | 150 | 63 | 29.00% | 58.00% |

test_reconciliation creates the fixture transactionally and uses CRM won/lost actions. test_reporting_workflow uses accepted submissions, replay, retry, reassignment, office referral, archive, restore, copy and conversion metrics. test_crm verifies qualification, customer association, conversion, draft quotation and blocked merge. CRM copies have no managed receipt or mail identity. Ordinary CRM edits cannot replace the configured owner, team, website, company or dealer. Use the manager action to change destination.

## Security and operations

Local website_crm_partner_assign/security/ir.access.csv grants portal read through partner_assigned_id child_of the commercial partner. Its controllers/main.py uses that hierarchy for counters and lists, including an elevated opportunity candidate query followed by user-scoped count and search. Detail routes bind authenticated CRM records. They do not implement a branch-specific access token. The model permits selected portal updates through _assert_portal_write_access followed by elevated contact, stage or activity operations. Its mail operation override permits assigned users to post with read access. The forwarding wizard can prepare mail before assignment. A shared commercial parent cannot express per-branch disclosure.

Option B keeps partner_assigned_id empty, blocks forwarding and protects managed leads with a global external-user restriction. Normal CRM rights still apply internally. The portal write guard checks read access before native elevation. Automatic subscriptions on managed leads are restricted to internal users and passive external recipients are filtered. Deliberately addressed messages, previously delivered email, exported copies and separately issued public attachment links remain under operator control. No claim of revoking prior disclosures. TestExternalIsolation checked counters, list pagination, forged token and direct detail URLs, private notes, attachment read and content URL, updates, history isolation through CRM denial, head office and a shared-parent contact. The HTTP log shows 403 detail responses and 404 attachment responses.

Assignment, preparation, queueing and transport acceptance are separate. No durable pre-queue pending state exists. Preparation is synchronous and the pending dispatch filter covers queued messages. The retained native mail drives stored notification status. Missing mail means uncertain. Confirmed address errors and preparation failures can be retried against the current open version. A recipient fingerprint also protects failures that never created mail. Old failures without mail or fingerprint require review. The dispatch path locks the lead and mail, checks version, recipient, company and live matcher eligibility and cancels invalid outgoing attempts. Existing-row locks do not exhaustively serialize concurrent rule insertions. No delivery or reading receipt is inferred.

The on-demand routing filter examines visible open enquiries and shares matching results for identical queries within that compute only. Archiving, unpublishing and changing coverage never transfer historical assignments. A referenced website cannot move companies, and a referenced current or original branch cannot switch partners. The availability worklist evaluates coverage and the shortest applicable website freshness period at read time. Public results use the individual site's policy. A reported quantity is never inferred. CRM retains its historical status and verification snapshot.

The public workflow stores service fields and contact details on CRM and renders the approved details in a detached notification. The form's signed scope, CSRF, length checks and explicit acknowledgement apply before routing. Confirmation uses the session receipt and a constant URL. No customer subscription, precise coordinates in routing, or marketing contact is required. Test logs were searched for the synthetic race, buyer and Zoë addresses and private-note/file markers. The checked final upgrade, race and p4check server logs had no matches. This sample does not cover proxy logs, operator-entered history or external SMTP logs.

## Execution and evidence

From the project .test/dealer168 folder, run the PowerShell scripts using powershell -ExecutionPolicy Bypass -File. Database names identify this run only. Use new disposable names and adapt fixture guards when reproducing. The test selector is --test-tags=/gt_dealer_locator.

| Invocation | Passed | Failed | Errors | Skipped | Evidence |
| --- | ---: | ---: | ---: | ---: | --- |
| p4.ps1 dealer168_40a20a7976 upgrade | 67 | 0 | 1 | 0 | p4-upgrade log, HTTP timeout under overlapping load |
| p4focus.ps1 dealer168_40a20a7976 upgrade | 5 | 0 | 1 | 0 | p4focus-upgrade log, fixture lacked export permission |
| p4model.ps1 dealer168_40a20a7976 upgrade | 29 | 0 | 0 | 0 | p4model-upgrade log, export-capable internal users |
| acceptance.ps1 dealer168_b04ce184da deps then install | 73 | 0 | 2 | 0 | acceptance-install log, HTTP timeout and model loaded before smart count edit |
| p4final.ps1 dealer168_40a20a7976 upgrade | 76 | 0 | 0 | 0 | dealer168_40a20a7976-p4final-upgrade.log (R) |

These runs overlap and must not be added. The final isolated run retained the original HTTP timeout. The optional markdown2 dependency warning was unrelated. p4static.txt records Python compilation, XML parsing and manifest/path checks.

The separate final installation used p4clean.ps1 dealer168_04f20a95da install on a new database. Odoo initialized the database, installed the addon and dependencies, loaded all 117 modules and shut down normally with no error or critical log entries. Evidence I is dealer168_04f20a95da-p4clean-install.log. This command verified installation only. The full 76-test result is from R. An earlier disposable install on dealer168_0429bfdaeb was interrupted during dependency loading and is excluded.

Before and after upgrading the Phase 03 fixture, p3shell.ps1 p4snapshot and p3shell.ps1 p4after compared selected fields and all IDs on seven branches, eight rules, seven territories, six reports, one website, nine enquiries and nine mail records. p4baseline.json and p4after.out (U) match, including original assignments, history, availability snapshots, mail versions and states. This verification preceded the additional browser submissions and synthetic examples. No data rewrite migration was required.

p3shell.ps1 p4racefinal returned ENQ-F197B4A3B20108C2 to both competing requests. Only one retry and one transfer succeeded. The competing actions received LockError. Revision one was cancelled and revision two queued. See p4racefinal.out (C). The dedicated p4demo.py fixture uses the existing seven A–G Solar System branches and created six fictional examples including an exception and a transfer. All example mail was cancelled or marked failed. See p4demo.out. These examples are opt-in test data, separate from the normal addon demo XML.

### Measurements

Local Windows project virtual environment, PostgreSQL on localhost, no cron. p3shell.ps1 p4optimized uses uncommitted synthetic SQL volume rows, invalidates ORM caches between operations, measures actual ORM calls and rolls back. The 10k CRM sample tests query cost. Business correctness uses the independent 300-row fixture. The search sample adds branches to four existing matches. Timings are individual observations under varying host load.

| Operation | Milliseconds | SQL count |
| --- | ---: | ---: |
| Product / category, 100 added | 86.38 / 113.85 | 29 / 25 |
| Product / category, 1,000 added | 567.56 / 521.64 | 25 / 25 |
| Product / category, 5,000 added | 8,777.39 / 9,287.94 | 30 / 30 |
| Single profile | 48.46 | 23 |
| Enquiry submission before commit | 658.71 | 107 |
| CRM pivot, 10,000 | 24.91 | 2 |
| Current branch count, 10,000 | 10.73 | 1 |
| Exceptions, 1,000 of 10,000 | 2.71 | 1 |
| Availability filtering, 10,000 added | 1,817.61 | 18 |

p4timing.out identified the coverage query and per-branch validation as significant costs. The matcher now resolves the positive candidate set once before applying website scope and full validation. See p4load.out and p4optimized.out. Public search at 5,000 branches remains slow. No cross-request eligibility cache was added. The general routing review filter can be expensive with many distinct selections.

### Browser evidence

Chromium with the default theme used the upgraded fixture on loopback ports 18681 and 18683. Run the project virtual environment's Python with p4ui.py, p4geo.py, p4actions.py and p4invalidate.py using the corresponding test server. These scripts depend on the original fixture IDs. The first launch preceded server readiness. A first location click preceded frontend initialization. Both were repeated after readiness.

- p4ui.txt and p4-{product-search,profile,375,768,1024,1440,confirmation,category,general,office,office-receipt}.png show the product link, list, form at four widths without horizontal overflow, mobile submission, category selection and internal desk submission.
- p4geo.txt and p4-{geo,located,results,counts,drilldown,policy}.png show controlled Chromium location, B and C only, the native pivot with 17 enquiries, 5.88% conversion and 50% closed wins, branch count and configuration. p4-graph.png shows the graph. p4-Product-Availability.png and p4-Service-Territories.png show management lists.
- p4actions.txt and p4-{failure,transfer,reassigned,workbench}.png show simulated sender failure, UI retry and transfer B to C, preserving B and leaving version two queued. p4invalidate.txt and p4-{validation,unpublished}.png verify consent, recovery and a withdrawn destination without a lead.
- p4browser2.txt and p4-portal-denied.png record a 403 for an authenticated shared-parent contact following a transferred enquiry link. The temporary user was deactivated. The subsequent creation step hit an onboarding pointer and was retried separately.
- p4create.txt and p4-{draft,coverage,territory,created}.png show keyboard activation of New and saving an unpublished branch with a product and territory. The browser script verified both child records through the ORM.

The independent p3shell.ps1 p4scope probe used a second active website with a different head office team and a 60-day freshness policy. The same report resolved to unknown on the first site and available on the second. The backend used the shorter window. Disabling the second site removed its product link. A portal child could read an ordinary CRM opportunity assigned to its parent while seeing zero managed records. p4scope.out records the results and rollback.

## Acceptance matrix

R denotes the final 76-test log. C denotes the independent-cursor race. U denotes the matched snapshot. I denotes the clean installation log. Short method references below map to tests/test_dealer.py, test_locator.py, test_routing.py and test_performance.py. A PASS applies to the stated scope.

| AC | Requirement | Implementation | Verification and evidence | Result |
| --- | --- | --- | --- | --- |
| 01 | Fresh Community installation | Manifest and data | I | PASS |
| 02 | Create dealer branch | dealer.Branch | R test_02_branch, test_inline_publication, p4create.txt | PASS |
| 03 | Shared partner branches | Branch.partner_id | R test_03_multiple | PASS |
| 04 | Product rule | dealer.Coverage | R test_08_product | PASS |
| 05 | Category rule | Coverage, Branch._covers | R test_09_category, test_scoped_category | PASS |
| 06 | Product precedence | dealer.covers | R test_07_12_23_57_precedence | PASS |
| 07 | Territory | matcher.territory | R test_24_31_territories | PASS |
| 08 | Country and postal | dealer.Territory | R test_13_postal, test_24_31_territories | PASS |
| 09 | Straight-line distance | matcher.distance | R test_32_38_distance | PASS |
| 10 | Nearest order | matcher._match | R test_39_43_ranking, p4geo.txt | PASS |
| 11 | Missing coordinates | Branch._coordinates | R test_32_38_distance | PASS |
| 12 | Available-only exclusion | matcher._match | R test_17_22_58_freshness, p4-located.png | PASS |
| 13 | Expiry | Availability._fresh | R test_health and freshness test | PASS |
| 14 | Archive exclusion | matcher._branches | R test_post_and_private_context | PASS |
| 15 | Unpublication | matcher._branches | R test_44_53_public, p4invalidate.txt | PASS |
| 16 | Website isolation | matcher._catalog and _branches | R test_website_scope, test_two_companies, p4scope.out | PASS |
| 17 | Anonymous discovery | controller.Locator | R test_44_53_public, p4ui.txt | PASS |
| 18 | Responsive enquiry | locator.scss and enquiry.xml | p4ui.txt, four Chromium widths | PASS |
| 19 | Valid submission | controller.Enquiry | R test_web, p4-confirmation.png | PASS |
| 20 | CRM creation | Routing._accept | R test_route_and_replay | PASS |
| 21 | Dealer assignment | Routing._route | R test_route_and_replay | PASS |
| 22 | Server revalidation | Routing._resolve | R test_territory_and_changes, p4invalidate.txt | PASS |
| 23 | Replay | gt_key and gt_digest | R test_web, test_reporting_workflow | PASS |
| 24 | Concurrent duplicate | _gt_submission | C, identical receipts | PASS |
| 25 | Explicit fallback | Routing._destination | R test_context, p4-office-receipt.png | PASS |
| 26 | Dealer notification | _queue and DealerMail | R test_native_transport_boundary, simulated SMTP | PASS |
| 27 | Failure handling | Lead._gt_delivery | R test_preparation_failure, test_native_transport_exceptions | PASS |
| 28 | Retry safety | Routing._manage | R test_delivery, test_missing_mail, C | PASS |
| 29 | Reassignment | Change.action_apply | R test_manager, p4actions.txt | PASS |
| 30 | History | Lead._event | R test_manager, C and U | PASS |
| 31 | Company isolation | ir.access.csv, integrity.py | R test_two_companies, test_visibility, test_47_cross_company | PASS |
| 32 | Endpoint and abuse controls | controller.py, matcher.normalize, Routing._normalize | R test_input, test_token_scope, test_web and public HTTP tests. Deployment rate limiting separate | PASS |
| 33 | Portal isolation | managed_internal, Lead and Forward | R test_portal, test_native_forward_denied, p4-portal-denied.png. Email only | PASS |
| 34 | CRM workflow | Lead and CRM native APIs | R test_crm, test_reporting_workflow | PASS |
| 35 | Install, upgrade and regression | Manifest, ORM and views | I, U, R. Recheck in Phase 05 | PASS |

### Phase 04 scenario index

| P04 tests | Verification |
| --- | --- |
| T01–09 | test_reconciliation and test_reporting_workflow, including zero closed denominator |
| T10–16 | test_reporting_workflow, test_reconciliation, test_two_companies |
| T17–19 | test_visibility, p4-counts.png, p4-drilldown.png |
| T20–25 | test_delivery, test_missing_mail, test_manager, test_dispatch_lifecycle, test_native_transport_exceptions and C |
| T26 | Not applicable to email-only mode |
| T27–36 | test_portal, test_access, test_two_companies and p4browser2.txt |
| T37–43 | test_change_after_form, test_dispatch_lifecycle, test_territory_and_changes, test_failed_preparation_recipient, test_29_import |
| T44–47 | test_health, test_17_22_58_freshness and test_unavailable_and_snapshot |
| T48–55 | test_crm, test_reporting_workflow and test_reconciliation |
| T56–60 | test_two_companies, test_website_scope, test_web, final log sample and test_no_marketing_or_customer_creation |
| T61–65 | test_reporting_workflow, TestPublic, p4ui.txt, p4geo.txt, p4actions.txt and p4invalidate.txt |
| T66–71 | p4optimized.out, I, U and R |

## Quality gates and remaining release work

| Gate | Result | Evidence |
| --- | --- | --- |
| 01 Business functionality | PASS | R, C and browser submissions, failure recovery and transfer |
| 02 Accuracy | PASS | R test_reconciliation and test_reporting_workflow, p4-results.png |
| 03 Portal security | PASS | Email-only policy, R test_portal, p4scope.out and p4-portal-denied.png |
| 04 Company isolation | PASS | R test_visibility, test_two_companies and test_company_history_access |
| 05 Website isolation | PASS | R test_website_scope, test_cross_company_and_website_transfer and p4scope.out |
| 06 Notifications | PASS | R mocked native transport, missing mail, changed recipient, C and p4actions.txt |
| 07 User experience | PASS | Default theme Chromium, four form widths, branch entry, administration, routing, pivot and graph |
| 08 Regression and upgrade | PASS | R, U and I |
| 09 Supportability | PASS | README installation, operations, metrics, privacy, limitations and six troubleshooting cases |

Phase 05 should repeat AC-35 and the security and concurrency checks on the final candidate. Recheck large-directory latency with deployment statistics, SMTP failure mapping with a controlled provider, proxy limits, privacy text, translations and target themes. No physical mobile device, real customer mailbox or separate large dependency suite was used. The tested local CRM and website_sale workflows provide dependency smoke coverage. A manager's authorization reference requires evidence retained by the operator. This report makes no publication or compliance claim.
