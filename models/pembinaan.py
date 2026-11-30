"""Pembinaan di sekolah dan kampus (penyuluhan oleh kepolisian).

Daftar sekolah/kampus diambil dari Lokasi Penting yang kategorinya bertanda "Kategori Pendidikan".
HAK LIHAT mengikuti wilayah sekolahnya; HAK UBAH mengikuti satuan pelaksana. Dengan begitu semua
peran yang boleh melihat sebuah sekolah mendapat status pembinaan yang sama.

PRIVASI: tidak menyimpan data pribadi pelajar; peserta hanya berupa jumlah.
"""
import json
from collections import Counter
from datetime import datetime, time, timedelta

from dateutil.relativedelta import relativedelta
from shapely.geometry import Point, shape

from odoo import models, fields, api
from odoo.exceptions import AccessError, ValidationError

from .konflik_geo import to_meter

LEVEL_PELAKSANA = [('POLDA', 'Polda'), ('POLRES', 'Polres'), ('POLSEK', 'Polsek')]
FIELDS_PELAKSANA = {'level_pj', 'pj_polres_id', 'pj_polsek_id', 'lokasi_id'}
BATAS_BULAN = 6              # lebih lama dari ini: perlu diulang
RADIUS_SEKITAR_M = 500
TOLERANSI_WILAYAH_M = 500    # titik harus berada di/dekat kecamatan yang tercatat pada lokasinya
MAKS_KATEGORI = 5
BATAS_TITIK = {'patroli': 3000, 'titik': 3000, 'heat': 20000}    # sama dengan batas di browser
STATUS_PEMBINAAN = ('BELUM', 'ULANG', 'SUDAH')    # urutan: yang paling perlu didatangi lebih dulu


def _int(value):
    try:
        return int(value) or False
    except (TypeError, ValueError):
        return False


def _tanggal(value):
    try:
        return fields.Date.to_date(value) if value else False
    except (TypeError, ValueError):
        return False


class TopikPembinaan(models.Model):
    _name = 'petapantau.topik_pembinaan'
    _description = 'Topik Pembinaan'
    _order = 'sequence, name'

    sequence = fields.Integer('Urutan', default=10)
    name = fields.Char('Topik', required=True)
    active = fields.Boolean(default=True)


class KegiatanPembinaan(models.Model):
    _name = 'petapantau.kegiatan_pembinaan'
    _description = 'Kegiatan Pembinaan Sekolah dan Kampus'
    _inherit = ['mail.thread']
    _order = 'tanggal desc, id desc'
    _rec_name = 'code'

    code = fields.Char('Kode', readonly=True, copy=False, default='New')
    active = fields.Boolean('Aktif', default=True, copy=False, tracking=True)
    lokasi_id = fields.Many2one('petapantau.lokasi_penting', string='Sekolah / Kampus', required=True,
                                ondelete='restrict', index=True, tracking=True)
    nama_lokasi = fields.Char(related='lokasi_id.nama_lokasi', string='Nama Sekolah / Kampus')
    kecamatan_id = fields.Many2one(related='lokasi_id.kecamatan_id', string='Kecamatan')
    tanggal = fields.Date('Tanggal Kegiatan', required=True, default=fields.Date.context_today, tracking=True)
    topik_id = fields.Many2one('petapantau.topik_pembinaan', string='Topik', required=True, tracking=True)
    jumlah_peserta = fields.Integer('Jumlah Peserta', tracking=True)
    catatan = fields.Text('Catatan Singkat', tracking=True)

    # ── Satuan pelaksana ─────────────────────────────────────────────────────
    level_pj = fields.Selection(LEVEL_PELAKSANA, string='Tingkat Pelaksana', required=True, tracking=True)
    pj_polres_id = fields.Many2one('petapantau.polres', string='Polres Pelaksana', index=True, tracking=True)
    pj_polsek_id = fields.Many2one('petapantau.polsek', string='Polsek Pelaksana', index=True, tracking=True,
                                   domain="[('polres_id', '=', pj_polres_id)]")
    pelaksana = fields.Char('Satuan Pelaksana', compute='_compute_pelaksana', compute_sudo=True)

    ui_is_polres = fields.Boolean(compute='_compute_ui_role')
    ui_is_polsek = fields.Boolean(compute='_compute_ui_role')
    ui_bisa_diubah = fields.Boolean(compute='_compute_ui_bisa_diubah')

    # ── Peran ────────────────────────────────────────────────────────────────
    @api.model
    def _is_pengelola(self):
        """Admin dan Subdit Binmas: mengelola seluruh kegiatan se-DIY."""
        return (self.env.su
                or self.env.user.has_group('petapantau.group_admin')
                or self.env.user.has_group('petapantau.group_subdit_binmas'))

    @api.depends_context('uid')
    def _compute_ui_role(self):
        pengelola = self._is_pengelola()
        user = self.env.user
        for rec in self:
            rec.ui_is_polres = not pengelola and user.has_group('petapantau.group_polres')
            rec.ui_is_polsek = not pengelola and user.has_group('petapantau.group_polsek')

    @api.depends_context('uid')
    def _compute_ui_bisa_diubah(self):
        for rec in self:
            rec.ui_bisa_diubah = not rec._origin.id or rec._origin.has_access('write')

    @api.depends('level_pj', 'pj_polres_id', 'pj_polsek_id')
    def _compute_pelaksana(self):
        for rec in self:
            if rec.level_pj == 'POLSEK' and rec.pj_polsek_id:
                rec.pelaksana = rec.pj_polsek_id.name
            elif rec.level_pj == 'POLRES' and rec.pj_polres_id:
                rec.pelaksana = rec.pj_polres_id.name
            else:
                rec.pelaksana = 'Polda DIY' if rec.level_pj == 'POLDA' else ''

    @api.model
    def default_get(self, fields_list):
        defaults = super().default_get(fields_list)
        user = self.env.user
        if self._is_pengelola():
            defaults.setdefault('level_pj', 'POLDA')
        elif user.has_group('petapantau.group_polsek'):
            defaults.update(level_pj='POLSEK', pj_polres_id=user.polsek_id.sudo().polres_id.id,
                            pj_polsek_id=user.polsek_id.id)
        elif user.has_group('petapantau.group_polres'):
            defaults.update(level_pj='POLRES', pj_polres_id=user.polres_id.id)
        return defaults

    @api.onchange('level_pj')
    def _onchange_level_pj(self):
        if self.level_pj == 'POLDA':
            self.pj_polres_id = False
        if self.level_pj != 'POLSEK':
            self.pj_polsek_id = False

    @api.onchange('pj_polres_id')
    def _onchange_pj_polres_id(self):
        if self.pj_polsek_id and self.pj_polsek_id.sudo().polres_id != self.pj_polres_id:
            self.pj_polsek_id = False

    @api.model
    def _normalize_pj(self, vals, level):
        if level == 'POLDA':
            vals.update(pj_polres_id=False, pj_polsek_id=False)
        elif level == 'POLRES':
            vals['pj_polsek_id'] = False
        elif level == 'POLSEK' and vals.get('pj_polsek_id'):
            polsek = self.env['petapantau.polsek'].sudo().browse(vals['pj_polsek_id'])
            vals.setdefault('pj_polres_id', polsek.polres_id.id)
        return vals

    # ── Aturan isian ─────────────────────────────────────────────────────────
    @api.constrains('level_pj', 'pj_polres_id', 'pj_polsek_id')
    def _check_pelaksana(self):
        for rec in self.sudo():
            if rec.level_pj == 'POLDA' and (rec.pj_polres_id or rec.pj_polsek_id):
                raise ValidationError('Pelaksana tingkat Polda tidak memakai Polres/Polsek.')
            if rec.level_pj == 'POLRES' and (not rec.pj_polres_id or rec.pj_polsek_id):
                raise ValidationError('Tingkat Polres: pilih Polres saja.')
            if rec.level_pj == 'POLSEK':
                if not rec.pj_polres_id or not rec.pj_polsek_id:
                    raise ValidationError('Pilih Polres dan Polsek pelaksana.')
                if rec.pj_polsek_id.polres_id != rec.pj_polres_id:
                    raise ValidationError('Polsek pelaksana bukan bagian dari Polres yang dipilih.')

    @api.constrains('lokasi_id')
    def _check_lokasi_pendidikan(self):
        for rec in self.sudo():
            if not rec.lokasi_id.kategori_id.untuk_pendidikan:
                raise ValidationError('"%s" bukan sekolah atau kampus. Pilih lokasi yang kategorinya bertanda '
                                      'Kategori Pendidikan.' % rec.lokasi_id.nama_lokasi)

    @api.constrains('tanggal')
    def _check_tanggal(self):
        today = fields.Date.context_today(self)
        if any(rec.tanggal > today for rec in self):
            raise ValidationError('Catat kegiatan setelah dilaksanakan: tanggal tidak boleh di masa depan.')

    @api.constrains('jumlah_peserta')
    def _check_peserta(self):
        if any(rec.jumlah_peserta < 0 for rec in self):
            raise ValidationError('Jumlah peserta tidak boleh negatif.')

    # ── Create / write / delete ──────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            level = vals.get('level_pj') or self.default_get(['level_pj']).get('level_pj')
            self._normalize_pj(vals, level)
            if not vals.get('code') or vals['code'] == 'New':
                vals['code'] = self.env['ir.sequence'].sudo().next_by_code(
                    'petapantau.kegiatan_pembinaan.sequence') or 'New'
        # Record rule (wilayah sekolah + satuan pelaksana) diperiksa Odoo saat create
        return super().create(vals_list)

    def write(self, vals):
        vals = dict(vals)
        if 'level_pj' in vals:
            self._normalize_pj(vals, vals['level_pj'])
        result = super().write(vals)
        if FIELDS_PELAKSANA & vals.keys():
            # Record rule diperiksa terhadap data sebelum diubah; periksa ulang agar tidak bisa dipindahkan
            self.flush_recordset()
            self.check_access('write')
        return result

    @api.ondelete(at_uninstall=False)
    def _block_delete(self):
        if not self.env.su:
            raise AccessError('Kegiatan tidak dapat dihapus. Gunakan Arsipkan bila salah catat.')

    def _notify_get_recipients(self, message, msg_vals=False, **kwargs):
        recipients = super()._notify_get_recipients(message, msg_vals=msg_vals, **kwargs)
        if not self:
            return recipients
        self.ensure_one()
        Users = self.env['res.users'].sudo()
        return [data for data in recipients
                if data.get('uid') and self.with_user(Users.browse(data['uid'])).has_access('read')]

    # ── Dashboard ────────────────────────────────────────────────────────────
    @api.model
    def _status(self, terakhir, today):
        if not terakhir:
            return 'BELUM'
        return 'SUDAH' if terakhir >= today - relativedelta(months=BATAS_BULAN) else 'ULANG'

    @api.model
    def get_dashboard_data(self, filters=None):
        """Sekolah/kampus yang boleh dibaca pengguna beserta status pembinaannya (tanpa sudo)."""
        self.check_access('read')
        filters = filters or {}
        today = fields.Date.context_today(self)
        Lokasi = self.env['petapantau.lokasi_penting']
        domain = [('kategori_id.untuk_pendidikan', '=', True), ('state', '=', 'AKTIF')]
        if _int(filters.get('kategori_id')):
            domain.append(('kategori_id', '=', _int(filters['kategori_id'])))
        if _int(filters.get('polres_id')):
            domain.append(('kabupaten_id.polres_id', '=', _int(filters['polres_id'])))
        lokasi = Lokasi.search(domain)

        per_lokasi = {}
        for kegiatan in self.search([('lokasi_id', 'in', lokasi.ids)], order='tanggal desc, id desc'):
            per_lokasi.setdefault(kegiatan.lokasi_id.id, []).append(kegiatan)

        status_filter = filters.get('status') if filters.get('status') in STATUS_PEMBINAAN else ''
        boleh_catat = self.has_access('create')
        items = []
        for rec in lokasi:
            daftar = per_lokasi.get(rec.id, [])
            terakhir = daftar[0] if daftar else None
            status = self._status(terakhir and terakhir.tanggal, today)
            if status_filter and status != status_filter:
                continue
            # Nama wilayah dibaca sudo hanya untuk lokasi yang lolos record rule
            wilayah = rec.sudo()
            items.append({
                'id': rec.id,
                'name': rec.nama_lokasi,
                'kategori': wilayah.kategori_id.name,
                'lat': rec.latitude,
                'lng': rec.longitude,
                'kabupaten_id': wilayah.kabupaten_id.id,
                'kecamatan_id': wilayah.kecamatan_id.id,
                'desa_id': wilayah.desa_id.id,
                'kecamatan': wilayah.kecamatan_id.name,
                'kabupaten': wilayah.kabupaten_id.name,
                'status': status,
                'terakhir': fields.Date.to_string(terakhir.tanggal) if terakhir else '',
                'topik_terakhir': terakhir.topik_id.name if terakhir else '',
                'jumlah_kegiatan': len(daftar),
                'riwayat': [{'tanggal': fields.Date.to_string(k.tanggal), 'topik': k.topik_id.name,
                             'pelaksana': k.pelaksana, 'peserta': k.jumlah_peserta} for k in daftar[:3]],
                'boleh_catat': boleh_catat,
            })
        # Belum pernah lebih dulu, lalu yang paling lama tidak didatangi
        items.sort(key=lambda i: (STATUS_PEMBINAAN.index(i['status']), i['terakhir'], i['name'] or ''))

        sejak = today - relativedelta(months=12)
        topik = Counter(k.topik_id.name for item in items for k in per_lokasi.get(item['id'], [])
                        if k.tanggal >= sejak)
        return {
            'items': items,
            'per_topik': [{'nama': n, 'jumlah': j} for n, j in topik.most_common()],
            'batas_bulan': BATAS_BULAN,
        }

    @api.model
    def get_lapisan(self, filters=None):
        """Titik lapisan peta untuk Subdit Binmas, yang tidak berhak membaca data kriminalitas/patroli.

        Hak aksesnya TIDAK ditambah: data dibaca sudo di sini saja dan hanya mengembalikan posisi, jenis
        kejadian, dan waktu (patroli: posisi dan waktu). Tanpa id, No. LP, korban, uraian, personel,
        atau catatan. Peran lain memakai hak aksesnya sendiri, jadi metode ini menolaknya.
        Domain disusun di server; dari pengguna hanya diterima tanggal dan id wilayah/Polres.
        """
        self.check_access('read')
        if not self.env.user.has_group('petapantau.group_subdit_binmas'):
            raise AccessError('Lapisan ini khusus Subdit Binmas.')
        filters = filters or {}
        dari, sampai = _tanggal(filters.get('date_from')), _tanggal(filters.get('date_to'))
        minta = [nama for nama in BATAS_TITIK if nama in (filters.get('lapisan') or [])]
        wib = timedelta(hours=7)

        def periode(field):
            domain = [('latitude', '!=', 0), ('longitude', '!=', 0)]
            if dari:
                domain.append((field, '>=', datetime.combine(dari, time()) - wib))
            if sampai:
                domain.append((field, '<=', datetime.combine(sampai, time(23, 59, 59)) - wib))
            return domain

        krim = periode('tanggal_kejadian')
        if _int(filters.get('polres_id')):
            krim.append(('polres_id', '=', _int(filters['polres_id'])))
        for kunci in ('kecamatan_id', 'kabupaten_id'):
            if _int(filters.get(kunci)):
                krim.append((kunci, '=', _int(filters[kunci])))
                break
        patroli = periode('tanggal')
        if _int(filters.get('polres_id')):
            patroli.append(('patroli_id.polres_id', '=', _int(filters['polres_id'])))

        hasil = {}
        for nama in minta:
            model, domain, waktu, kolom = ('petapantau.lokasi_patroli', patroli, 'tanggal', []) \
                if nama == 'patroli' else \
                ('petapantau.kriminalitas', krim, 'tanggal_kejadian',
                 ['kategori_id', 'sub_kategori_id'] if nama == 'titik' else [])
            Model = self.env[model].sudo()
            rows = Model.search_read(domain, ['latitude', 'longitude', waktu] + kolom,
                                     limit=BATAS_TITIK[nama], order=waktu + ' desc')
            records = []
            for row in rows:
                item = {'latitude': row['latitude'], 'longitude': row['longitude']}
                if nama != 'heat':    # heatmap cukup posisi
                    item[waktu] = fields.Datetime.to_string(row[waktu]) if row[waktu] else False
                if nama == 'titik':
                    jenis = row['sub_kategori_id'] or row['kategori_id']
                    item['jenis'] = jenis[1] if jenis else ''
                records.append(item)
            hasil[nama] = {'total': Model.search_count(domain), 'records': records}
        return hasil

    @api.model
    def get_sekitar(self, lokasi_id):
        """Jumlah kejadian di sekitar satu sekolah/kampus, sebagai bahan memilih topik.

        Dihitung dengan sudo agar sama untuk semua peran, sehingga hanya mengembalikan ANGKA dan nama
        kategori, hanya untuk lokasi pendidikan yang boleh dibaca pengguna, dan hanya bila titiknya
        memang berada di (atau dekat) kecamatan yang tercatat. Syarat terakhir mencegah orang membuat
        lokasi di wilayahnya dengan koordinat di tempat lain untuk mengintip rekapnya.
        """
        self.check_access('read')
        lokasi = self.env['petapantau.lokasi_penting'].browse(_int(lokasi_id)).exists()
        if not lokasi:
            return False
        lokasi.check_access('read')
        data = lokasi.sudo()
        kecamatan = data.kecamatan_id
        if not (data.kategori_id.untuk_pendidikan and data.latitude and data.longitude and kecamatan.geometry):
            return False
        titik = to_meter(Point(data.longitude, data.latitude))
        if to_meter(shape(json.loads(kecamatan.geometry))).distance(titik) > TOLERANSI_WILAYAH_M:
            return False

        Destinasi = self.env['petapantau.destinasi_wisata']
        zona = titik.buffer(RADIUS_SEKITAR_M, quad_segs=12)
        sampai = fields.Date.context_today(self)
        dari = sampai - relativedelta(months=12)
        periode = [('tanggal_kejadian', '>=', datetime.combine(dari, time()) - timedelta(hours=7))]
        hasil = {'radius_m': RADIUS_SEKITAR_M, 'bulan': 12}
        for kunci, model, kolom in [
            ('kriminalitas', 'petapantau.kriminalitas', ['kategori_id', 'sub_kategori_id']),
            ('lalu_lintas', 'petapantau.lalu_lintas', ['kategori_id']),
        ]:
            rows = Destinasi._titik_dalam(model, zona, periode, kolom)
            # sub kategori (mis. Klitih) lebih berguna untuk memilih topik
            nama = Counter((row.get('sub_kategori_id') or row['kategori_id'] or (0, '(tidak diisi)'))[1]
                           for row in rows)
            hasil[kunci] = {'jumlah': len(rows),
                            'kategori': [{'nama': n, 'jumlah': j} for n, j in nama.most_common(MAKS_KATEGORI)]}
        return hasil
