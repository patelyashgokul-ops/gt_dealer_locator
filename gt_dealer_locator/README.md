# Dealer Locator & Lead Routing

Golok Technology · 20.0.1.0.0 · Odoo 20 Community · OPL-1 · USD 89
Support via patelyash.gokul@gmail.com

## Phase 01 operations

Install gt_dealer_locator from custom_addons. Both direct dependencies, website_crm_partner_assign and website_sale, are Community modules declaring LGPL-3. This addon extends their APIs without copying vendor code. The local Community install used only LGPL-3 dependencies. See LICENSE for the addon terms.

Assign Dealer Manager or Dealer Coordinator under Sales in user access rights. Authorization covers all branches in the user's enabled companies. Coordinators read branch details and maintain reports through Product Availability. Managers also maintain coverage and territories, publish branches and configure websites. Branch deletion is disabled. Unpublish before archiving. Company and child ownership are fixed. Create another branch to move operations across companies.

1. In Dealer Locator → Configuration, choose Configure for each website. Set freshness in days, optional radius in kilometres (zero leaves it unset), head office team and optional internal fallback user. Activation requires the team. A dedicated settings dialog writes only the five policy fields after checking the manager role and website company. It grants no general website editing rights. Activation stores a preference for Phase 02.
2. Add a dealer branch and select an existing partner. A separate contact must share its commercial partner. Shared partners are allowed. Company-owned partners must match exactly, even when native parent-company rules permit broader visibility. Public display fields are a curated branch listing. Keep partner records authoritative for the underlying identity. Only expose public_email when show_email is enabled. Never return recipient_email, CRM assignments, verification users, notes or raw records to visitors.
3. Enter allowed websites, public name, street, city, country and business phone. Configure private enquiry email, internal salesperson and sales team. Add an active positive coverage rule and an active territory before publishing. Coordinates are optional. Confirm both values explicitly, including valid zeroes. The internal _coordinates() returns None until confirmed.
4. Save an availability report for a covered template. Creating, changing status or choosing Verify again records server UTC time and user. Editing notes alone preserves verification. Reports are retained when coverage is withdrawn and become ineffective. Remove dependencies before archiving a referenced product, team or partner.

**Dealer-reported availability. Contact dealer to confirm.**

## Phase 02 contract

Resolve the website and its company from the trusted request environment. Require website activation, explicit branch membership, active publication and valid current routing. Check product.active, sale_ok, shared or same company, and native website publication in the selected website context. The website.published.multi.mixin computes website_published using is_published and website scope. Backend configuration may precede public catalog publication.

- Call branch._covers(template, website) for capability. Active exact rules win. Otherwise use direct public_categ_ids membership only, filtered by website. Any matching exclusion wins ties. No matching rule means no coverage. Category membership never establishes availability.
- Use any(rule._matches(country, state, city, postal_code) for rule in branch.territory_ids). Pass country and state records. All populated parts must match within one rule. Empty sets fail. City and postal code use uppercase and collapsed whitespace, preserving leading zeros.
- Use env["gt.dealer.availability"]._effective_status(branch, template, website, now=None) after checking eligibility. The interval starts at verification and ends just before the configured age, seven days by default. Missing, excluded, future and expired reports resolve to unknown. Reports are template-level and independent of stock. No scheduled job is needed.
- Rank only confirmed coordinates. Use a field allowlist to serialize public results. Phase 02 still needs the public matching engine, distance search and visitor interface.

## Phase 03 CRM boundary

Local source inspection covered website_crm_partner_assign/models/crm_lead.py, models/res_partner.py, controllers/main.py, wizard/crm_forward_to_partner.py and security/ir.access.csv. The native reseller directory uses company and grade filters with grade publication. Partner activation is a res.partner.activation relation. Native geographic selection uses positive partner_weight, geography and declined partners. Activation alone provides no authorization. The forwarding wizard can send email and native assign_partner can change crm.lead.partner_assigned_id. Do not trigger either during discovery.

CRM permissions combine global company restrictions with salesperson, team management and unassigned-lead access. Native portal reads use partner_assigned_id child_of the user's commercial partner. Portal operations also check hierarchy and selected methods perform elevated updates. A child contact can expose a lead to other contacts under the commercial parent. Before assigning, verify the entire commercial audience, company, current reseller eligibility and intended customer disclosure. When that audience is unsafe, keep the lead internal and use the validated head office fallback. Preserve branch identity independently of partner assignment. This phase creates no leads or external notifications.

## Validation

Tests in tests/common.py and tests/test_dealer.py use Odoo TransactionCase. Run the project-root .test/dealer168/run.ps1 in Windows PowerShell with a fresh dealer168_ plus ten random hex digits as Db. Use Mode deps, then install and upgrade for the same disposable name. Use demo on a separate new database. Each mode writes a database-specific log. The suite is filtered with --test-tags=/gt_dealer_locator. P01-T01 and T30 are installation and upgrade operations. T02 through T29 and regression checks run inside Odoo.

Optional demo data uses fictitious branches A, B and C approximately 2, 5 and 8 km north of (37, -119). A reports unavailable, B and C available. Additional records cover archived, draft, stale and category-only cases. Demo data is loaded only in demo mode.
