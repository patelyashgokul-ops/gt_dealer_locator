# Dealer Locator & Lead Routing

Golok Technology · 20.0.4.0.0 · Odoo 20 Community · OPL-1 · USD 89
Support via patelyash.gokul@gmail.com

## Phase 01 operations

Install gt_dealer_locator from custom_addons. Both direct dependencies, website_crm_partner_assign and website_sale, are Community modules declaring LGPL-3. This addon extends their APIs without copying vendor code. The local Community install used only LGPL-3 dependencies. See LICENSE for the addon terms.

Assign Dealer Manager or Dealer Coordinator under Sales in user access rights. Authorization covers all branches in the user's enabled companies. Coordinators read branch details and maintain reports through Product Availability. Managers also maintain coverage and territories, publish branches and configure websites. Branch deletion is disabled. Unpublish before archiving. Company and child ownership are fixed. Create another branch to move operations across companies.

1. In Dealer Locator → Configuration, choose Configure for each website. Set freshness in days, optional radius in kilometres (zero leaves it unset), head office team and optional internal fallback user. Activation requires the team. A dedicated settings dialog writes only the policy fields after checking the manager role and website company. It grants no general website editing rights. Activation enables public discovery at /dealer-locator.
2. Add a dealer branch and select an existing partner. A separate contact must share its commercial partner. Shared partners are allowed. Company-owned partners must match exactly, even when native parent-company rules permit broader visibility. Public display fields are a curated branch listing. Keep partner records authoritative for the underlying identity. Only expose public_email when show_email is enabled. Never return recipient_email, CRM assignments, verification users, notes or raw records to visitors.
3. Enter allowed websites, public name, street, city, country and business phone. Configure private enquiry email, internal salesperson and sales team. Add an active positive coverage rule and an active territory before publishing. Coordinates are optional. Confirm both values explicitly, including valid zeroes. The internal _coordinates() returns None until confirmed.
4. Save an availability report for a covered template. Creating, changing status or choosing Verify again records server UTC time and user. Editing notes alone preserves verification. Reports are retained when coverage is withdrawn and become ineffective. Remove dependencies before archiving a referenced product, team or partner.

**Dealer-reported availability. Contact dealer to confirm.**

## Phase 02 discovery

Resolve the website and its company from the trusted request environment. Require website activation, explicit branch membership, active publication and valid current routing. Check product.active, sale_ok, shared or same company, and native website publication in the selected website context. The website.published.multi.mixin computes website_published using is_published and website scope. Backend configuration may precede public catalog publication.

- Call branch._covers(template, website) for capability. Active exact rules win. Otherwise use direct public_categ_ids membership only, filtered by website. Any matching exclusion wins ties. No matching rule means no coverage. Category membership never establishes availability.
- Use any(rule._matches(country, state, city, postal_code) for rule in branch.territory_ids). Pass country and state records. All populated parts must match within one rule. Empty sets fail. City and postal code use uppercase and collapsed whitespace, preserving leading zeros.
- Use env["gt.dealer.availability"]._effective_status(branch, template, website, now=None) after checking eligibility. The interval starts at verification and ends just before the configured age, seven days by default. Missing, excluded, future and expired reports resolve to unknown. Reports are template-level and independent of stock. No scheduled job is needed.

### Storefront

Link to /dealer-locator from your website menu or use Find a Dealer on published product pages. Native /partners remains independent. Enable the locator separately on each website. Empty branch website lists grant no access. Product and category searches use the anonymous shop policy even for editors. Login-only shops expose no catalogue in the locator. The product chooser shows up to 100 names plus the current selection. Narrow the list using Product name and Search dealers, then select a product. Choose a country and submit to load its regions. A location with no matching service territory never qualifies through proximity alone.

Search and profile pages use the same internal gt.dealer.matcher._match(site, params) implementation. Explicit template rules override direct category rules. Among applicable category rules any exclusion wins. Missing or inactive rules grant nothing. A category must have at least one supported public product, and available-only needs a fresh available report for at least one such product. Recommended sorts available first, then unknown, then unavailable. Distance, public name and ID break ties. Nearest skips the status preference. Name ordering uses case-folded public names and IDs. Page size defaults to 12 and caps at 24.

Distance uses Haversine with a mean Earth radius of 6371.0088 km. Browser location requires an explicit click and a secure context. Coordinates are submitted in a CSRF-protected form, never in profile URLs. The configured default radius is editable after opting in. Clear it for unrestricted proximity. No reverse geocoding is performed. Directions opens Google Maps HTTPS /maps/dir/ with api=1 and a URL-encoded dealer destination only.

### Access and deployment

Dealer models retain staff-only access. After checking the website switch, private methods elevate for explicit company, website and publication domains and recheck the existing network invariants. Public templates receive projected scalar values and lists, with no routing references. The dedicated image endpoint rechecks the branch and re-encodes only the approved 320 px thumbnail. Responses use private no-store and no-referrer. Keep these routes out of shared caches. Limit request bodies and URL lengths at the proxy, exclude form data from logs and tune per-client throttling for searches and images separately based on observed traffic. Native browser navigation handles network errors and form resubmission.

For Phase 03 call env["gt.dealer.matcher"]._validate_selection(site, branch_id, params) with the trusted current website, integer branch ID and string filters. Invalid inputs raise ValueError. The internal dictionary includes eligible, reason, branch, product, category, website, company, territory and availability. Require a matched territory for territory-based routing. Unspecified means browsing only. Never serialize this dictionary or reuse an earlier decision. Recheck on submission before any CRM action.

## Phase 03 CRM boundary

Local source inspection covered website_crm_partner_assign/models/crm_lead.py, models/res_partner.py, controllers/main.py, wizard/crm_forward_to_partner.py and security/ir.access.csv. The native reseller directory uses company and grade filters with grade publication. Partner activation is a res.partner.activation relation. Native geographic selection uses positive partner_weight, geography and declined partners. Activation alone provides no authorization. The forwarding wizard can send email and native assign_partner can change crm.lead.partner_assigned_id. Do not trigger either during discovery.

CRM permissions combine global company restrictions with salesperson, team management and unassigned-lead access. Native portal reads use partner_assigned_id child_of the user's commercial partner. Portal operations also check hierarchy and selected methods perform elevated updates. A child contact can expose a lead to other contacts under the commercial parent. Managed enquiries use email-only handoff. They keep partner_assigned_id empty. Branches may share a partner or commercial parent. The native reseller rule cannot distinguish their staff. The addon does not issue dealer portal links or grant dealers CRM rights. Keep the dealer mailbox and internal team membership under separate review. Avoid sharing attachment links or adding external recipients in CRM unless separately authorized.

### Enquiries and privacy

Enable the locator and set a company-compatible head office team. Configure a fallback salesperson or use the team's active leader. Enable opportunities on each routing team. The selected internal owner must be a team member or leader with Sales access and write access to the resulting CRM record. Lead mode additionally requires the owner's Leads group and a team accepting leads. Verify each branch mailbox and restrict manager access to staff trusted to authorize disclosure. Configure a bare company sender address and outgoing server. Test with a mail sink before enabling the standard queue.

Customers can use Send Enquiry on cards and profiles. For state-based territories choose country in search first. Enter country and sufficient service details, then explicitly acknowledge processing and dealer sharing. Unavailable reports require an extra acknowledgement. Head office requires country and internal processing consent. No enquiry automatically changes to a different dealer. Set the website's local privacy path, for example /privacy. Review translations, text, lawful basis, recipients and retention with your privacy owner. Version v1 and receipt time are stored on CRM. Change the signing scope and stored version when revising consent. No marketing subscription or precise coordinates are recorded by routing.

POST /dealer-locator/enquiry/submit accepts URL-encoded forms with CSRF, a honeypot and a one-hour session-bound signature. Search links use up to eight session contexts. A repeated identical accepted form returns its receipt even after expiry. A changed payload requires a fresh form. The latest receipt is session-bound. Keep TLS, shared session storage, proxy body limits (32 KiB for submissions) and request rate limits enabled. Start with five submissions per minute per client with a small burst and tune for shared networks. Do not log bodies or enable SQL debugging on personal data. No distributed application rate limiter is supplied.

### Operations and architecture

The controller renders GET /dealer-locator/enquiry and redirects a successful POST to GET /dealer-locator/enquiry/confirmation. The private gt.dealer.routing.service runs the common matcher for a single branch, or checks catalogue visibility and the website fallback without scanning branches. Routing writes the CRM record, receipt digest, history, follow-up and mail intent in one transaction. The separate preparation savepoint lets a missing sender or template leave a failed enquiry notification for review. Only the subject and body of dealer_notice are rendered. Recipient, sender and retention are set explicitly on a detached native queue entry. No native partner forwarding or portal grant is performed.

Dealer Enquiries opens standard CRM records. Use Unassigned Enquiries to review internal requests. Dealer roles do not grant CRM access. Managers with CRM write access can use the Dealer Enquiry tab to change destination or retry a confirmed failure. Supply a reason and a reference to documented customer authorization before changing dealer. Avoid personal details in history. Leave destination empty for head office. Reopen closed opportunities through standard CRM before changing routing. A transfer supersedes the tracked follow-up and cancels the previous unsent mail. Sent means transport acceptance only. Previously sent messages cannot be recalled.

Review queued mail in Technical → Emails and check outgoing servers and scheduled queue processing. For preparation errors repair the company sender and template first. For invalid sender or recipient failures inspect both the retained queue entry and current authorization before retry. The retry reuses an existing failed message. A missing queue record or ambiguous transport exception requires manual transport reconciliation. Never blindly resend. Archive routed leads instead of merging or deleting them. Submission keys remain for the life of archived records. CRM, mail, backups and session data need an operator-defined retention and erasure procedure. This module does not provide automated erasure or guarantee legal compliance.



## Dealer Performance

Assign CRM Sales access separately from Dealer Coordinator or Manager. Test a new configuration with a fictional customer, a controlled mailbox and a non-production outgoing server. Open a published product, choose Find a Dealer, select a service location, submit an enquiry and compare the receipt with Dealer Enquiries. Verify the branch, owner, history and queue state. Use the branch Enquiries button to see current assignments visible to your user, including closed records.

Dealer Performance opens a pivot of accepted CRM records. Count represents one surviving receipt per enquiry. The graph compares outcomes by current branch. Use the search menu to select Enquiry creation, company, website, team, owner, dealer, branch, requested product or category. Switch to list view for individual records. In the pivot, collapse Current branch at Total and expand by Original branch to switch perspectives. A blank branch (None) represents head office for that perspective. A later transfer cannot change the original destination. The report shows current CRM outcomes against the selected attribution. It does not reconstruct prior reporting dates.

- Enquiry-to-won (%) divides won opportunities by every selected enquiry, including archived records.
- Closed win rate (%) divides won opportunities by won plus lost enquiries. Both figures use the underlying records at each subtotal and return zero with no denominator. Compare counts alongside rates. Grouping by outcome also filters the denominator in each group.
- Open means active and pending. Won requires a won opportunity under CRM's won-stage rule. Lost follows CRM's inactive and zero probability rule. Remaining records appear under Archived / other. Restoring an opportunity updates its classification. Enquiry creation is independent of the closing date. A win proves neither invoicing nor dealer revenue.
- Use the pivot for rates. Exported individual rows contain win indicators. Averaging all exported rows would give the wrong closed rate. Use only won and lost rows for that calculation.

Keep the original CRM record for qualification, conversion, activities, quotations and closing. Merging is blocked to preserve receipts. A duplicate is ordinary CRM data without the routing identity, notification or history. Copies can still contain personal details. Team and owner must match the authorized destination. Use Manage to change destination. To update an existing assignment after a team change, route through head office and obtain authorization before a new handoff. A branch with current or original enquiries cannot change dealer partner. Keep its website in the original company.

## Review and troubleshooting

1. **Missing dealer.** Check active and published status, website membership and activation, company, catalog visibility, exact exclusions, service territory, radius and available-only selection. Archive only after unpublishing. Review affected open records using Routing review required in Dealer Enquiries. The filter checks current eligibility on demand and can take longer than stored status filters. Existing enquiries stay assigned until a manager intervenes.
2. **Unknown availability.** Check report time, website freshness days and coverage. Product Availability uses the shortest freshness window across applicable websites. An individual website applies its own window. Refresh the list as time passes. Unpublished dealers have a separate filter. Dealer reports describe external availability and do not represent live inventory. Distances are approximate straight-line kilometres, independent of road routes.
3. **Submission rejected.** Reload the locator to renew a one-hour form token. Review location, consent, product publication, selected branch, team opportunities setting, team membership and CRM write access. Test fallback separately with Contact Head Office. Unassigned Enquiries lists internal head-office assignments.
4. **Queued mail.** Pending dispatch is shown as Queued. Preparation happens inside the submission transaction. Inspect the native queue and outgoing server, then compare the routing version and last queue attempt. Queued does not mean delivered. Sent indicates transport acceptance only.
5. **Notification exceptions.** Filter Dealer Enquiries for failed, cancelled and uncertain outcomes. A manager may retry a confirmed failure only on the current open assignment. Repair sender or template first. A changed recipient blocks retry. Pre-upgrade preparation failures without a retained mail or recipient fingerprint require manual review. An absent message, ambiguous transport response or cancellation is never permission to resend. Reconcile with provider evidence and handle follow-up internally. Existing emails and downloads cannot be recalled.
6. **Dealer cannot open an enquiry.** This is expected in email-only mode. Confirm the current branch, company, recipient and customer authorization with the internal owner. Do not broaden portal rights. Managed enquiries restrict automatic subscriptions to internal users. Explicitly addressed CRM messages, attachments shared separately and operator-created public links remain the sender's responsibility.

## Validation

The suite uses TransactionCase and HttpCase. See tests/test_locator.py and PHASE_02.md for Phase 02 checks and measurements. Run the project-root .test/dealer168/run.ps1 in Windows PowerShell with a new Db name consisting of dealer168, an underscore and ten random hex digits. Use Mode deps, then install and upgrade for the same disposable name. Use demo on a separate new database. Each mode writes a database-specific log. The suite is filtered with --test-tags=/gt_dealer_locator. P01-T01 and T30 are installation and upgrade operations. T02 through T29 and regression checks run inside Odoo.

Optional demo data uses fictitious branches A, B and C approximately 2, 5 and 8 km north of (37, -119). A reports unavailable, B and C available. Additional records cover archived, draft, stale and category-only cases. Demo data is loaded only in demo mode.



