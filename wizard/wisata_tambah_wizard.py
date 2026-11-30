from odoo import models, fields, api
from odoo.exceptions import UserError


class WisataTambahWizard(models.TransientModel):
    _name = 'petapantau.wisata.tambah.wizard'
    _description = 'Tambah Destinasi ke Agenda'

    agenda_id = fields.Many2one('petapantau.agenda_wisata', string='Agenda', required=True, readonly=True)
    terpasang_ids = fields.Many2many('petapantau.destinasi_wisata', compute='_compute_terpasang')
    destinasi_ids = fields.Many2many('petapantau.destinasi_wisata', string='Destinasi')

    @api.depends('agenda_id')
    def _compute_terpasang(self):
        for rec in self:
            rec.terpasang_ids = rec.agenda_id.kesiapan_ids.destinasi_id

    def action_simpan(self):
        self.ensure_one()
        if not self.destinasi_ids:
            raise UserError('Pilih minimal satu destinasi.')
        self.agenda_id.tambah_destinasi(self.destinasi_ids.ids)
        return {'type': 'ir.actions.act_window_close'}
