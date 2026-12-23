{
    "name": "Dealer Locator & Lead Routing",
    "summary": "Manage dealer branches, service areas, product coverage and reported availability",
    "version": "20.0.4.0.0",
    "author": "Golok Technology",
    "support": "patelyash.gokul@gmail.com",
    "category": "Sales/CRM",
    "price": 89.0,
    "currency": "USD",
    "license": "OPL-1",
    "depends": ["website_crm_partner_assign", "website_sale"],
    "data": ["security/groups.xml", "security/ir.access.csv", "views/dealer.xml", "views/locator.xml",
             "views/enquiry.xml", "views/routing.xml", "views/performance.xml"],
    "assets": {"web.assets_frontend": ["gt_dealer_locator/static/src/locator.scss",
                                       "gt_dealer_locator/static/src/locator.js", "gt_dealer_locator/static/src/enquiry.js"]},
    "demo": ["data/demo.xml"],
    "application": True,
    "installable": True,
}


