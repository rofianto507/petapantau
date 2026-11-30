"""Agenda pengamanan pariwisata dan lembar kesiapan per destinasi.

Satu lembar untuk tiap pasangan agenda-destinasi. Hak akses lembar mengikuti penanggung jawab
destinasinya. Butir disalin dari template saat lembar dibuat.
"""
from markupsafe import Markup

from odoo import models, fields, api
from odoo.exceptions import AccessError, UserError, ValidationError

JENIS_AGENDA = [
    ('LIBUR', 'Libur Nasional / Panjang'),
    ('LEBARAN', 'Operasi Lebaran'),
    ('NATARU', 'Operasi Natal dan Tahun Baru'),
    ('ACARA', 'Acara Khusus'),
    ('LAINNYA', 'Lainnya'),
]
STATUS_BUTIR = [
    ('BELUM', 'Belum'),
    ('PROSES', 'Proses'),
    ('SELESAI', 'Selesai'),
    ('TIDAK_PERLU', 'Tidak Perlu'),
]
STATUS_LEMBAR = [
    ('BELUM', 'Belum Disusun'),
    ('SEBAGIAN', 'Sebagian'),
    ('SIAP', 'Siap'),
]
# Yang boleh diubah pengguna pada butir dan lembar
KOLOM_BUTIR = {'status', 'jumlah', 'catatan'}
KOLOM_LEMBAR = {'catatan', 'item_ids'}


class TemplateKesiapan(models.Model):
    _name = 'petapantau.template_kesiapan'
    _description = 'Template Daftar Periksa Kesiapan'
    _order = 'sequence, id'

    sequence = fields.Integer('Urutan', default=10)
    name = fields.Char('Butir Periksa', required=True)
    panduan = fields.Char('Panduan Isian')
    minta_jumlah = fields.Boolean('Perlu Isian Jumlah')
    active = fields.Boolean(default=True)


class AgendaWisata(models.Model):
    _name = 'petapantau.agenda_wisata'
    _description = 'Agenda Pengamanan Pariwisata'
    _inherit = ['mail.thread']
    _order = 'tanggal_mulai desc, id desc'

    code = fields.Char('Kode', readonly=True, copy=False, default='New')
    active = fields.Boolean('Aktif', default=True, copy=False, tracking=True)
    name = fields.Char('Nama Agenda', required=True, tracking=True)
    jenis = fields.Selection(JENIS_AGENDA, string='Jenis', required=True, default='LIBUR', tracking=True)
    tanggal_mulai = fields.Date('Mulai', required=True, tracking=True)
    tanggal_selesai = fields.Date('Selesai', required=True, tracking=True)
    keterangan = fields.Text('Keterangan', tracking=True)
    waktu = fields.Selection([('AKAN', 'Akan Datang'), ('BERLANGSUNG', 'Berlangsung'), ('LEWAT', 'Sudah Lewat')],
                             string='Pelaksanaan', compute='_compute_waktu', search='_search_waktu')
    kesiapan_ids = fields.One2many('petapantau.kesiapan_wisata', 'agenda_id', string='Lembar Kesiapan')
    # Dihitung dengan hak akses pengguna: satwil hanya menghitung destinasinya sendiri
    jumlah_destinasi = fields.Integer('Destinasi', compute='_compute_rekap')
    jumlah_siap = fields.Integer('Siap', compute='_compute_rekap')
    jumlah_sebagian = fields.Integer('Sebagian', compute='_compute_rekap')
    jumlah_belum = fields.Integer('Belum Disusun', compute='_compute_rekap')
    ui_is_pengelola = fields.Boolean(compute='_compute_ui_role')

    @api.depends_context('uid')
    def _compute_ui_role(self):
        self.ui_is_pengelola = self.env['petapantau.destinasi_wisata']._is_pengelola()

    @api.depends('tanggal_mulai', 'tanggal_selesai')
    @api.depends_context('tz')
    def _compute_waktu(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if rec.tanggal_selesai and rec.tanggal_selesai < today:
                rec.waktu = 'LEWAT'
            elif rec.tanggal_mulai and rec.tanggal_mulai > today:
                rec.waktu = 'AKAN'
            else:
                rec.waktu = 'BERLANGSUNG'

    def _search_waktu(self, operator, value):
        if operator != 'in':
            return NotImplemented
        today = fields.Date.context_today(self)
        domain = {
            'LEWAT': [('tanggal_selesai', '<', today)],
            'AKAN': [('tanggal_mulai', '>', today)],
            'BERLANGSUNG': [('tanggal_mulai', '<=', today), ('tanggal_selesai', '>=', today)],
        }
        bagian = [domain[v] for v in value if v in domain]
        if not bagian:
            return [('id', '=', False)]
        hasil = []
        for item in bagian:
            kriteria = ['&'] * (len(item) - 1) + item
            hasil = ['|'] + hasil + kriteria if hasil else kriteria
        return hasil

    @api.depends('kesiapan_ids.status')
    @api.depends_context('uid')
    def _compute_rekap(self):
        Lembar = self.env['petapantau.kesiapan_wisata']
        for rec in self:
            lembar = Lembar.search([('agenda_id', 'in', rec.ids)])
            rec.jumlah_destinasi = len(lembar)
            rec.jumlah_siap = len(lembar.filtered(lambda r: r.status == 'SIAP'))
            rec.jumlah_sebagian = len(lembar.filtered(lambda r: r.status == 'SEBAGIAN'))
            rec.jumlah_belum = len(lembar.filtered(lambda r: r.status == 'BELUM'))

    @api.constrains('tanggal_mulai', 'tanggal_selesai')
    def _check_tanggal(self):
        if any(r.tanggal_selesai < r.tanggal_mulai for r in self):
            raise ValidationError('Tanggal selesai tidak boleh sebelum tanggal mulai.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('code') or vals['code'] == 'New':
                vals['code'] = self.env['ir.sequence'].sudo().next_by_code(
                    'petapantau.agenda_wisata.sequence') or 'New'
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _block_delete(self):
        if not self.env.su:
            raise AccessError('Agenda tidak dapat dihapus. Gunakan Arsipkan agar riwayat kesiapan tetap ada.')

    def tambah_destinasi(self, destinasi_ids):
        """Satu-satunya jalur membuat lembar kesiapan: hanya Admin dan Subdit Pamobvit."""
        self.ensure_one()
        if not self.env['petapantau.destinasi_wisata']._is_pengelola():
            raise AccessError('Hanya Admin atau Subdit Pamobvit yang boleh menambahkan destinasi ke agenda.')
        self.check_access('write')
        template = self.env['petapantau.template_kesiapan'].search([])
        if not template:
            raise UserError('Template daftar periksa masih kosong. Isi di menu Konfigurasi.')
        sudah = self.sudo().with_context(active_test=False).kesiapan_ids.destinasi_id.ids
        baru = self.env['petapantau.destinasi_wisata'].browse(destinasi_ids).exists().filtered(
            lambda d: d.active and d.id not in sudah)
        return self.env['petapantau.kesiapan_wisata'].sudo().create([{
            'agenda_id': self.id,
            'destinasi_id': destinasi.id,
            'item_ids': [fields.Command.create({
                'sequence': t.sequence, 'name': t.name, 'panduan': t.panduan, 'minta_jumlah': t.minta_jumlah,
            }) for t in template],
        } for destinasi in baru])

    def action_tambah_destinasi(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Tambah Destinasi ke Agenda',
            'res_model': 'petapantau.wisata.tambah.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_agenda_id': self.id},
        }


class KesiapanWisata(models.Model):
    _name = 'petapantau.kesiapan_wisata'
    _description = 'Lembar Kesiapan Pengamanan Destinasi'
    _inherit = ['mail.thread']
    _order = 'tanggal_mulai desc, destinasi_id'

    agenda_id = fields.Many2one('petapantau.agenda_wisata', string='Agenda', required=True,
                                ondelete='cascade', index=True)
    destinasi_id = fields.Many2one('petapantau.destinasi_wisata', string='Destinasi', required=True,
                                   ondelete='cascade', index=True)
    name = fields.Char('Lembar', compute='_compute_name', compute_sudo=True)
    tanggal_mulai = fields.Date(related='agenda_id.tanggal_mulai', string='Mulai', store=True)
    tanggal_selesai = fields.Date(related='agenda_id.tanggal_selesai', string='Selesai')
    waktu = fields.Selection(related='agenda_id.waktu')
    pj_label = fields.Char(related='destinasi_id.pj_label', string='Penanggung Jawab')
    item_ids = fields.One2many('petapantau.kesiapan_item', 'kesiapan_id', string='Daftar Periksa')
    status = fields.Selection(STATUS_LEMBAR, string='Kesiapan', compute='_compute_status', store=True,
                              index=True)
    progres = fields.Integer('Progres (%)', compute='_compute_status', store=True)
    ringkasan = fields.Char('Butir Selesai', compute='_compute_status', store=True)
    catatan = fields.Text('Catatan Lembar', tracking=True)
    terkunci = fields.Boolean(compute='_compute_terkunci')

    _unik_agenda_destinasi = models.Constraint(
        'unique(agenda_id, destinasi_id)', 'Destinasi ini sudah ada pada agenda tersebut.')

    @api.depends('agenda_id.name', 'destinasi_id.name')
    def _compute_name(self):
        for rec in self:
            rec.name = '%s - %s' % (rec.destinasi_id.name or '', rec.agenda_id.name or '')

    @api.depends('item_ids.status')
    def _compute_status(self):
        for rec in self:
            semua = rec.item_ids
            perlu = semua.filtered(lambda i: i.status != 'TIDAK_PERLU')
            selesai = len(perlu.filtered(lambda i: i.status == 'SELESAI'))
            if not semua or all(i.status == 'BELUM' for i in semua):
                rec.status = 'BELUM'
            elif perlu and selesai == len(perlu):
                rec.status = 'SIAP'
            else:   # termasuk bila semua ditandai Tidak Perlu: tidak dianggap siap
                rec.status = 'SEBAGIAN'
            rec.progres = round(selesai * 100 / len(perlu)) if perlu else 0
            rec.ringkasan = '%d dari %d' % (selesai, len(perlu))

    @api.depends('agenda_id.tanggal_selesai')
    @api.depends_context('uid', 'tz')
    def _compute_terkunci(self):
        pengelola = self.env['petapantau.destinasi_wisata']._is_pengelola()
        today = fields.Date.context_today(self)
        for rec in self:
            selesai = rec.agenda_id.tanggal_selesai
            rec.terkunci = bool(not pengelola and selesai and selesai < today)

    def action_buka(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_keluarkan(self):
        if not self.env['petapantau.destinasi_wisata']._is_pengelola():
            raise AccessError('Hanya Admin atau Subdit Pamobvit yang boleh mengeluarkan destinasi dari agenda.')
        self.unlink()
        return {'type': 'ir.actions.client', 'tag': 'soft_reload'}

    def _check_tidak_terkunci(self):
        if any(rec.terkunci for rec in self):
            raise AccessError('Agenda sudah lewat. Lembar kesiapan hanya dapat diubah Admin atau Subdit Pamobvit.')

    def write(self, vals):
        if not self.env.su:
            if set(vals) - KOLOM_LEMBAR:
                raise AccessError('Agenda, destinasi, dan status lembar tidak dapat diubah.')
            self.check_access('write')
            self._check_tidak_terkunci()
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _hanya_lembar_kosong(self):
        if not self.env.su and any(i.status != 'BELUM' or i.catatan or i.jumlah for i in self.item_ids):
            raise UserError('Lembar yang sudah diisi tidak dapat dikeluarkan dari agenda.')

    def _notify_get_recipients(self, message, msg_vals=False, **kwargs):
        recipients = super()._notify_get_recipients(message, msg_vals=msg_vals, **kwargs)
        if not self:
            return recipients
        self.ensure_one()
        Users = self.env['res.users'].sudo()
        return [data for data in recipients
                if data.get('uid') and self.with_user(Users.browse(data['uid'])).has_access('read')]


class KesiapanItem(models.Model):
    _name = 'petapantau.kesiapan_item'
    _description = 'Butir Daftar Periksa Kesiapan'
    _order = 'sequence, id'

    kesiapan_id = fields.Many2one('petapantau.kesiapan_wisata', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char('Butir Periksa', required=True)
    panduan = fields.Char('Panduan')
    minta_jumlah = fields.Boolean()
    status = fields.Selection(STATUS_BUTIR, string='Status', required=True, default='BELUM')
    jumlah = fields.Integer('Jumlah')
    catatan = fields.Char('Catatan / Lokasi / Alasan')
    diubah_oleh = fields.Many2one('res.users', string='Diubah Oleh', readonly=True)
    diubah_pada = fields.Datetime('Diubah Pada', readonly=True)

    @api.constrains('status', 'catatan', 'jumlah', 'minta_jumlah')
    def _check_isian(self):
        for rec in self:
            if rec.jumlah < 0:
                raise ValidationError('Jumlah tidak boleh negatif.')
            if rec.status == 'TIDAK_PERLU' and not (rec.catatan or '').strip():
                raise ValidationError('"%s": isi alasan mengapa butir ini tidak diperlukan.' % rec.name)
            if rec.status == 'SELESAI' and rec.minta_jumlah and rec.jumlah <= 0:
                raise ValidationError('"%s": isi jumlahnya sebelum ditandai Selesai.' % rec.name)

    def write(self, vals):
        if self.env.su:
            return super().write(vals)
        if set(vals) - KOLOM_BUTIR:
            raise AccessError('Hanya status, jumlah, dan catatan butir yang dapat diubah.')
        self.check_access('write')
        self.kesiapan_id._check_tidak_terkunci()
        sebelum = {r.id: (r.status, r.jumlah, r.catatan or '') for r in self}
        result = super().write(vals)
        berubah = self.filtered(lambda r: (r.status, r.jumlah, r.catatan or '') != sebelum[r.id])
        if berubah:
            super(KesiapanItem, berubah.sudo()).write(
                {'diubah_oleh': self.env.uid, 'diubah_pada': fields.Datetime.now()})
            berubah._catat_perubahan(sebelum)
        return result

    def _catat_perubahan(self, sebelum):
        """Jejak perubahan di lembar. _message_log tidak mengirim notifikasi."""
        label = dict(STATUS_BUTIR)

        def teks(status, jumlah, catatan):
            bagian = [label[status]]
            if jumlah:
                bagian.append('jumlah %d' % jumlah)
            if catatan:
                bagian.append(catatan)
            return ', '.join(bagian)

        for rec in self:
            body = Markup('<strong>%s</strong>: %s &#8594; %s') % (
                rec.name, teks(*sebelum[rec.id]), teks(rec.status, rec.jumlah, rec.catatan or ''))
            rec.kesiapan_id.sudo()._message_log(body=body, author_id=self.env.user.partner_id.id)


class DestinasiKesiapan(models.Model):
    _inherit = 'petapantau.destinasi_wisata'

    kesiapan_ids = fields.One2many('petapantau.kesiapan_wisata', 'destinasi_id', string='Kesiapan Agenda',
                                   readonly=True)
