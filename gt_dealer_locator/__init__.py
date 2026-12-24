from . import models
from . import controller


def uninstall_hook(env):
    # Once the routing fields disappear the native queue cannot revalidate consent.
    env['mail.mail'].search([
        ('gt_enquiry_id', '!=', False), ('state', '=', 'outgoing'),
    ]).cancel()
