from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _get_translation_frontend_modules_name(cls):
        """Load this module's web translations on portal pages too.

        The portal components (static/src/portal) have English source texts;
        without this the frontend dictionary does not hold their translations.
        """
        mods = super()._get_translation_frontend_modules_name()
        return mods + ['odoo_ha_addon']
