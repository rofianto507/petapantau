from odoo import models, fields
from odoo.exceptions import UserError


class KonflikPerkembanganWizard(models.TransientModel):
    _name = 'petapantau.konflik.perkembangan.wizard'
    _description = 'Catat Perkembangan Potensi Konflik'

    konflik_id = fields.Many2one('petapantau.potensi_konflik', string='Isu', required=True, readonly=True)
    tanggal = fields.Datetime('Waktu Kejadian', required=True, default=fields.Datetime.now)
    uraian = fields.Text('Perkembangan', required=True)
    attachment_ids = fields.Many2many('ir.attachment', string='Lampiran')

    def action_simpan(self):
        self.ensure_one()
        self.konflik_id.catat_perkembangan(self.uraian, tanggal=self.tanggal, attachment_ids=self.attachment_ids.ids)
        return {'type': 'ir.actions.act_window_close'}


class KonflikVerifikasiWizard(models.TransientModel):
    _name = 'petapantau.konflik.verifikasi.wizard'
    _description = 'Nyatakan Potensi Konflik Tidak Terbukti'

    konflik_id = fields.Many2one('petapantau.potensi_konflik', string='Isu', required=True, readonly=True)
    alasan = fields.Text('Alasan', required=True)

    def action_simpan(self):
        self.ensure_one()
        if not (self.alasan or '').strip():
            raise UserError('Alasan wajib diisi.')
        self.konflik_id.with_context(konflik_alasan_verifikasi=self.alasan.strip()).write(
            {'verifikasi': 'TIDAK_TERBUKTI'})
        return {'type': 'ir.actions.act_window_close'}
