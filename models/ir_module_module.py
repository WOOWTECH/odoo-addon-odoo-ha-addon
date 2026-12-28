from odoo import models


class IrModuleModule(models.Model):
    _inherit = 'ir.module.module'

    def button_uninstall(self):
        """
        End the WebSocket connections of this process before the uninstallation
        starts. During the uninstallation this process holds the lock of the
        registry, for which the database threads of the service would wait.
        """
        result = super().button_uninstall()
        module = self.sudo().search([('name', '=', 'odoo_ha_addon')])
        if module.state == 'to remove':
            from .common.websocket_thread_manager import stop_websocket_service
            stop_websocket_service(self.env.cr.dbname)
        return result
