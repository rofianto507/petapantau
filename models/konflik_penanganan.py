"""Penanganan potensi konflik: catatan perkembangan dan rencana aksi."""
from datetime import timedelta

from odoo import models, fields, api
from odoo.exceptions import AccessError, UserError, ValidationError

STATUS_TINDAKAN = [
    ('RENCANA', 'Direncanakan'),
    ('BERJALAN', 'Berjalan'),
    ('SELESAI', 'Selesai'),
    ('BATAL', 'Dibatalkan'),
]
TINDAKAN_TERBUKA = ('RENCANA', 'BERJALAN')
TINDAKAN_TERTUTUP = ('SELESAI', 'BATAL')


class JenisTindakan(models.Model):
    _name = 'petapantau.jenis_tindakan'
    _description = 'Jenis Tindakan Penanganan Konflik'
    _order = 'sequence, name'

    sequence = fields.Integer('Urutan', default=10)
    name = fields.Char('Nama', required=True)
    active = fields.Boolean(default=True)


class KonflikPerkembangan(models.Model):
    """Catatan perkembangan bersifat tambah-saja: tidak dapat diubah atau dihapus pengguna."""
    _name = 'petapantau.konflik_perkembangan'
    _description = 'Potensi Konflik: Catatan Perkembangan'
    _order = 'tanggal desc, id desc'
    _rec_name = 'tanggal'

    konflik_id = fields.Many2one('petapantau.potensi_konflik', required=True, ondelete='cascade', index=True)
    tanggal = fields.Datetime('Waktu Kejadian', required=True, default=fields.Datetime.now)
    uraian = fields.Text('Perkembangan', required=True)
    user_id = fields.Many2one('res.users', string='Dicatat Oleh', default=lambda self: self.env.uid)
    attachment_ids = fields.Many2many('ir.attachment', string='Lampiran')

    @api.constrains('tanggal')
    def _check_tanggal(self):
        batas = fields.Datetime.now() + timedelta(minutes=5)
        if any(rec.tanggal > batas for rec in self):
            raise ValidationError('Waktu perkembangan tidak boleh di masa depan.')


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    def _dipakai_perkembangan(self):
        return bool(self.ids) and bool(self.env['petapantau.konflik_perkembangan'].sudo().search_count(
            [('attachment_ids', 'in', self.ids)], limit=1))

    def write(self, vals):
        # Lampiran perkembangan adalah bagian dari jejak: isi dan tautannya tidak boleh diganti
        if not self.env.su and {'datas', 'raw', 'res_model', 'res_id'} & vals.keys() and self._dipakai_perkembangan():
            raise UserError('Lampiran catatan perkembangan konflik tidak dapat diubah.')
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _block_delete_lampiran_konflik(self):
        if not self.env.su and self._dipakai_perkembangan():
            raise UserError('Lampiran catatan perkembangan konflik tidak dapat dihapus.')


class KonflikTindakan(models.Model):
    _name = 'petapantau.konflik_tindakan'
    _description = 'Potensi Konflik: Rencana Aksi'
    _order = 'tenggat, id'

    konflik_id = fields.Many2one('petapantau.potensi_konflik', required=True, ondelete='cascade', index=True)
    jenis_id = fields.Many2one('petapantau.jenis_tindakan', string='Jenis', required=True)
    name = fields.Char('Rencana Tindakan', required=True)
    pelaksana = fields.Char('Pelaksana')
    tenggat = fields.Date('Tenggat', required=True, index=True)
    status = fields.Selection(STATUS_TINDAKAN, string='Status', required=True, default='RENCANA')
    hasil = fields.Text('Hasil / Alasan Batal')
    tanggal_selesai = fields.Datetime('Diselesaikan', readonly=True, copy=False)
    terlambat = fields.Boolean('Terlambat', compute='_compute_terlambat', search='_search_terlambat')

    @api.depends('status', 'tenggat')
    @api.depends_context('tz')
    def _compute_terlambat(self):
        today = fields.Date.context_today(self)
        for rec in self:
            rec.terlambat = bool(rec.status in TINDAKAN_TERBUKA and rec.tenggat and rec.tenggat < today)

    def _domain_terlambat(self):
        return [('status', 'in', TINDAKAN_TERBUKA), ('tenggat', '<', fields.Date.context_today(self))]

    def _search_terlambat(self, operator, value):
        if operator != 'in':
            return NotImplemented
        ids = self.search(self._domain_terlambat()).ids
        return [('id', 'in' if True in value else 'not in', ids)]

    @api.constrains('status', 'hasil')
    def _check_hasil(self):
        for rec in self:
            if rec.status in TINDAKAN_TERTUTUP and not (rec.hasil or '').strip():
                raise ValidationError('Isi hasil (atau alasan batal) sebelum menutup tindakan "%s".' % rec.name)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not self.env.su:
                vals.pop('tanggal_selesai', None)
            if vals.get('status') == 'SELESAI' and not vals.get('tanggal_selesai'):
                vals['tanggal_selesai'] = fields.Datetime.now()
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if 'tanggal_selesai' in vals:
                raise AccessError('Waktu penyelesaian diisi otomatis.')
            if 'konflik_id' in vals and any(r.konflik_id.id != vals['konflik_id'] for r in self):
                raise AccessError('Tindakan tidak dapat dipindahkan ke isu lain.')
            if (not self.env['petapantau.potensi_konflik']._is_verifikator()
                    and any(r.status in TINDAKAN_TERTUTUP for r in self)):
                raise AccessError('Tindakan yang sudah ditutup hanya dapat diubah Admin atau Subdit Satintel.')
        if 'status' not in vals:
            return super().write(vals)
        baru_selesai = self.filtered(lambda r: r.status != 'SELESAI') if vals['status'] == 'SELESAI' else self.browse()
        result = super().write(vals)
        if baru_selesai:
            super(KonflikTindakan, baru_selesai.sudo()).write({'tanggal_selesai': fields.Datetime.now()})
        if vals['status'] != 'SELESAI':
            super(KonflikTindakan, self.sudo()).write({'tanggal_selesai': False})
        return result
