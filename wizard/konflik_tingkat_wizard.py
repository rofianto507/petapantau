from odoo import models, fields, api
from odoo.exceptions import UserError

from ..models.potensi_konflik import TINGKAT


class KonflikTingkatWizard(models.TransientModel):
    _name = 'petapantau.konflik.tingkat.wizard'
    _description = 'Ubah Tingkat Eskalasi Potensi Konflik'

    konflik_id = fields.Many2one('petapantau.potensi_konflik', string='Isu', required=True, readonly=True)
    tingkat_saat_ini = fields.Selection(related='konflik_id.tingkat', string='Tingkat Saat Ini')
    tingkat_baru = fields.Selection(TINGKAT, string='Tingkat Baru', required=True)
    alasan = fields.Text('Alasan Perubahan', required=True)

    @api.model
    def default_get(self, fields_list):
        defaults = super().default_get(fields_list)
        konflik = self.env['petapantau.potensi_konflik'].browse(defaults.get('konflik_id'))
        if konflik.exists():
            defaults.setdefault('tingkat_baru', konflik.tingkat)
        return defaults

    def action_simpan(self):
        self.ensure_one()
        if self.tingkat_baru == self.konflik_id.tingkat:
            raise UserError('Pilih tingkat yang berbeda dari tingkat saat ini.')
        if not (self.alasan or '').strip():
            raise UserError('Alasan perubahan wajib diisi.')
        self.konflik_id.with_context(konflik_alasan=self.alasan).write({'tingkat': self.tingkat_baru})
        return {'type': 'ir.actions.act_window_close'}
