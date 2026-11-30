from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    petapantau_sidebar_image = fields.Image(string='Gambar Sidebar Dashboard',
                                            max_width=1024, max_height=1024)
