import json
from datetime import datetime, time, timedelta

from markupsafe import Markup
from shapely.geometry import shape

from odoo import models, fields, api
from odoo.exceptions import AccessError, UserError, ValidationError

from .konflik_geo import AreaError, intersect_regions, parse_area, to_meter
from .konflik_penanganan import TINDAKAN_TERBUKA

TINGKAT = [
    ('LATEN', 'Laten'),
    ('MEMANAS', 'Memanas'),
    ('KRISIS', 'Krisis'),
    ('PASCA', 'Pascakonflik'),
]
LEVEL_PJ = [
    ('POLDA', 'Polda'),
    ('POLRES', 'Polres'),
    ('POLSEK', 'Polsek'),
]
# Isu dianggap terlantar bila sekian hari tanpa aktivitas penanganan
BATAS_TERLANTAR = {'KRISIS': 7, 'MEMANAS': 14}
# Diisi sistem; tidak boleh ditulis langsung oleh pengguna
FIELDS_JEJAK_VERIFIKASI = ('catatan_verifikasi', 'diverifikasi_oleh', 'tanggal_verifikasi')
FIELDS_SISTEM = FIELDS_JEJAK_VERIFIKASI + ('terakhir_aktivitas',)
# Perubahan isi pada data terverifikasi oleh non-verifikator membatalkan verifikasinya
FIELDS_VERIFIKASI = ('area_geojson', 'uraian')


class PotensiKonflik(models.Model):
    _name = 'petapantau.potensi_konflik'
    _description = 'Potensi Konflik'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'tanggal_identifikasi desc, id desc'
    _rec_name = 'name'

    code = fields.Char('Kode', readonly=True, copy=False, default='New')
    # Isu tidak dapat dihapus, hanya diarsipkan, agar jejaknya tidak hilang
    active = fields.Boolean('Aktif', default=True, copy=False, tracking=True)
    name = fields.Char('Judul Isu', required=True, tracking=True)
    kategori_id = fields.Many2one('petapantau.kategori_konflik', string='Kategori',
                                  required=True, tracking=True)
    tanggal_identifikasi = fields.Date('Tanggal Identifikasi', required=True,
                                       default=fields.Date.context_today, tracking=True)
    uraian = fields.Text('Uraian', tracking=True)
    pemicu = fields.Text('Pemicu', tracking=True)
    sumber_informasi = fields.Text('Sumber Informasi', tracking=True)

    tingkat = fields.Selection(TINGKAT, string='Tingkat Eskalasi', required=True,
                               default='LATEN', tracking=True, index=True)
    verifikasi = fields.Selection([
        ('BELUM', 'Belum Diverifikasi'),
        ('TERVERIFIKASI', 'Terverifikasi'),
        ('TIDAK_TERBUKTI', 'Tidak Terbukti'),
    ], string='Verifikasi', required=True, default='BELUM', copy=False, tracking=True)
    catatan_verifikasi = fields.Text('Alasan Tidak Terbukti', readonly=True, copy=False, tracking=True)
    diverifikasi_oleh = fields.Many2one('res.users', string='Diputuskan Oleh', readonly=True, copy=False)
    tanggal_verifikasi = fields.Datetime('Waktu Keputusan', readonly=True, copy=False)
    status_penanganan = fields.Selection([
        ('DIPANTAU', 'Dipantau'),
        ('DITANGANI', 'Ditangani'),
        ('SELESAI', 'Selesai'),
    ], string='Status Penanganan', required=True, default='DIPANTAU', tracking=True)

    # ── Penanggung jawab: penentu siapa yang boleh melihat dan mengubah ──────
    level_pj = fields.Selection(LEVEL_PJ, string='Tingkat Penanggung Jawab', required=True,
                                tracking=True)
    pj_polres_id = fields.Many2one('petapantau.polres', string='Polres Penanggung Jawab',
                                   index=True, tracking=True)
    pj_polsek_id = fields.Many2one('petapantau.polsek', string='Polsek Penanggung Jawab',
                                   index=True, tracking=True,
                                   domain="[('polres_id', '=', pj_polres_id)]")
    pj_label = fields.Char('Penanggung Jawab', compute='_compute_pj_label', compute_sudo=True)
    akses_info = fields.Char('Dapat Dilihat Oleh', compute='_compute_pj_label', compute_sudo=True)

    # ── Area ─────────────────────────────────────────────────────────────────
    area_geojson = fields.Text('Area Konflik', required=True)
    luas_ha = fields.Float('Perkiraan Luas (ha)', digits=(12, 2), readonly=True, copy=False)
    wilayah_ids = fields.One2many('petapantau.konflik_wilayah', 'konflik_id',
                                  string='Wilayah Terdampak', readonly=True)
    wilayah_ringkas = fields.Char('Wilayah', readonly=True, copy=False)
    wilayah_preview = fields.Html('Wilayah Terdampak (otomatis)', compute='_compute_wilayah_preview',
                                  sanitize=False)

    riwayat_ids = fields.One2many('petapantau.konflik_riwayat', 'konflik_id',
                                  string='Riwayat Tingkat', readonly=True)
    area_riwayat_ids = fields.One2many('petapantau.konflik_area_riwayat', 'konflik_id',
                                       string='Riwayat Area', readonly=True)

    # ── Penanganan ───────────────────────────────────────────────────────────
    perkembangan_ids = fields.One2many('petapantau.konflik_perkembangan', 'konflik_id',
                                       string='Perkembangan', readonly=True)
    tindakan_ids = fields.One2many('petapantau.konflik_tindakan', 'konflik_id', string='Rencana Aksi')
    terakhir_aktivitas = fields.Datetime('Aktivitas Terakhir', compute='_compute_terakhir_aktivitas',
                                         store=True, copy=False)
    hari_tanpa_aktivitas = fields.Integer('Hari Tanpa Aktivitas', compute='_compute_terlantar')
    terlantar = fields.Boolean('Terlantar', compute='_compute_terlantar', search='_search_terlantar')
    tindakan_terlambat = fields.Integer('Tindakan Terlambat', compute='_compute_tindakan_terlambat')
    ada_tindakan_terlambat = fields.Boolean('Ada Tindakan Terlambat', compute='_compute_tindakan_terlambat',
                                            search='_search_ada_tindakan_terlambat')

    # Penentu tampilan form sesuai peran pengguna
    ui_is_verifikator = fields.Boolean(compute='_compute_ui_role')
    ui_is_polres = fields.Boolean(compute='_compute_ui_role')
    ui_is_polsek = fields.Boolean(compute='_compute_ui_role')

    # ── Peran ────────────────────────────────────────────────────────────────
    @api.model
    def _is_verifikator(self):
        """Admin dan Subdit Satintel: akses seluruh data dan wewenang verifikasi."""
        return (self.env.su
                or self.env.user.has_group('petapantau.group_admin')
                or self.env.user.has_group('petapantau.group_subdit_intel'))

    @api.depends_context('uid')
    def _compute_ui_role(self):
        verifikator = self._is_verifikator()
        user = self.env.user
        for rec in self:
            rec.ui_is_verifikator = verifikator
            rec.ui_is_polres = not verifikator and user.has_group('petapantau.group_polres')
            rec.ui_is_polsek = not verifikator and user.has_group('petapantau.group_polsek')

    @api.depends('level_pj', 'pj_polres_id', 'pj_polsek_id')
    def _compute_pj_label(self):
        for rec in self:
            viewers = ['Admin', 'Subdit Satintel']
            if rec.level_pj == 'POLSEK' and rec.pj_polsek_id:
                rec.pj_label = rec.pj_polsek_id.name
                viewers += [rec.pj_polres_id.name, rec.pj_polsek_id.name]
            elif rec.level_pj == 'POLRES' and rec.pj_polres_id:
                rec.pj_label = rec.pj_polres_id.name
                viewers += [rec.pj_polres_id.name]
            else:
                rec.pj_label = 'Polda DIY' if rec.level_pj == 'POLDA' else ''
            rec.akses_info = ', '.join(v for v in viewers if v)

    @api.model
    def default_get(self, fields_list):
        defaults = super().default_get(fields_list)
        user = self.env.user
        if self._is_verifikator():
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
        """Samakan isi kolom satuan dengan tingkat penanggung jawab."""
        if level == 'POLDA':
            vals.update(pj_polres_id=False, pj_polsek_id=False)
        elif level == 'POLRES':
            vals['pj_polsek_id'] = False
        elif level == 'POLSEK' and vals.get('pj_polsek_id'):
            polsek = self.env['petapantau.polsek'].sudo().browse(vals['pj_polsek_id'])
            vals.setdefault('pj_polres_id', polsek.polres_id.id)
        return vals

    @api.constrains('level_pj', 'pj_polres_id', 'pj_polsek_id')
    def _check_penanggung_jawab(self):
        for rec in self.sudo():
            if rec.level_pj == 'POLRES' and not rec.pj_polres_id:
                raise ValidationError('Pilih Polres penanggung jawab.')
            if rec.level_pj == 'POLSEK':
                if not rec.pj_polres_id or not rec.pj_polsek_id:
                    raise ValidationError('Pilih Polres dan Polsek penanggung jawab.')
                if rec.pj_polsek_id.polres_id != rec.pj_polres_id:
                    raise ValidationError('Polsek penanggung jawab bukan bagian dari Polres yang dipilih.')
            if rec.level_pj == 'POLDA' and (rec.pj_polres_id or rec.pj_polsek_id):
                raise ValidationError('Penanggung jawab tingkat Polda tidak memakai Polres/Polsek.')
            if rec.level_pj == 'POLRES' and rec.pj_polsek_id:
                raise ValidationError('Penanggung jawab tingkat Polres tidak memakai Polsek.')

    def _check_wewenang_pj(self):
        """Polres: isu milik Polres sendiri atau Polsek di bawahnya. Polsek: milik sendiri.
        Record rule tetap menjadi pagar utama; pemeriksaan ini memberi pesan yang jelas."""
        if self._is_verifikator():
            return
        user = self.env.user
        is_polres = user.has_group('petapantau.group_polres')
        is_polsek = user.has_group('petapantau.group_polsek')
        for rec in self.sudo():
            if is_polres and user.polres_id and rec.level_pj != 'POLDA' and rec.pj_polres_id == user.polres_id:
                continue
            if is_polsek and user.polsek_id and rec.level_pj == 'POLSEK' and rec.pj_polsek_id == user.polsek_id:
                continue
            if is_polsek and not is_polres:
                raise AccessError('Akun Polsek hanya boleh memakai Polsek-nya sendiri sebagai penanggung jawab.')
            raise AccessError('Akun Polres hanya boleh memilih Polres-nya sendiri atau Polsek di bawahnya '
                              'sebagai penanggung jawab.')

    # ── Wilayah terdampak ────────────────────────────────────────────────────
    @api.model
    def _detect_wilayah(self, area_text):
        """Hitung desa yang terkena area. Dibaca dengan sudo karena area boleh melintasi
        wilayah yang tidak boleh dibaca pengguna lewat record rule."""
        area = parse_area(area_text)
        desas = self.env['petapantau.desa'].sudo().search([('geometry', '!=', False)])
        regions = []
        for desa in desas:
            try:
                regions.append((desa.id, to_meter(shape(json.loads(desa.geometry)))))
            except (ValueError, TypeError, KeyError):
                continue
        hits, inside = intersect_regions(area, regions)
        if not hits:
            raise AreaError('Area berada di luar wilayah D.I. Yogyakarta.')

        rows = []
        for hit in hits:
            desa = self.env['petapantau.desa'].sudo().browse(hit['key'])
            kecamatan = desa.kecamatan_id
            kabupaten = kecamatan.kabupaten_id
            rows.append({
                'desa_id': desa.id,
                'kecamatan_id': kecamatan.id,
                'kabupaten_id': kabupaten.id,
                'polsek_id': kecamatan.polsek_id.id,
                'polres_id': kabupaten.polres_id.id,
                'nama_desa': desa.name,
                'nama_kecamatan': kecamatan.name,
                'nama_kabupaten': kabupaten.name,
                'luas_ha': hit['luas_ha'],
                'persen_desa': hit['share_region'] * 100,
            })
        outside = max(0.0, 1 - inside / area.area) * 100
        return rows, area.area / 10000.0, outside

    @api.depends('area_geojson')
    def _compute_wilayah_preview(self):
        for rec in self:
            if not rec.area_geojson:
                rec.wilayah_preview = Markup(
                    '<p class="text-muted">Gambar area pada peta untuk melihat wilayah terdampak.</p>')
                continue
            try:
                rows, total_ha, outside = self._detect_wilayah(rec.area_geojson)
            except AreaError as error:
                rec.wilayah_preview = Markup('<div class="alert alert-danger mb-0">%s</div>') % str(error)
                continue

            body = Markup('').join(
                Markup('<tr><td>%s</td><td>%s</td><td>%s</td>'
                       '<td class="text-end">%s</td><td class="text-end">%s%%</td></tr>')
                % (row['nama_desa'], row['nama_kecamatan'], row['nama_kabupaten'],
                   '{:,.1f}'.format(row['luas_ha']), '{:.1f}'.format(row['persen_desa']))
                for row in rows)
            summary = Markup('<p class="mb-2">Perkiraan luas <strong>%s ha</strong> &#183; %d desa/kelurahan, '
                             '%d kecamatan, %d kabupaten/kota</p>') % (
                '{:,.1f}'.format(total_ha), len(rows),
                len({r['kecamatan_id'] for r in rows}), len({r['kabupaten_id'] for r in rows}))
            warning = Markup('')
            if outside >= 1:
                warning = Markup('<div class="alert alert-warning">Sekitar %s%% area berada di luar '
                                 'D.I. Yogyakarta.</div>') % round(outside)
            rec.wilayah_preview = summary + warning + Markup(
                '<table class="table table-sm mb-0"><thead><tr><th>Desa/Kelurahan</th><th>Kecamatan</th>'
                '<th>Kabupaten/Kota</th><th class="text-end">Luas terkena (ha)</th>'
                '<th class="text-end">%% luas desa</th></tr></thead><tbody>%s</tbody></table>') % body

    def _sync_wilayah(self):
        """Simpan ulang daftar wilayah terdampak dari area saat ini."""
        Line = self.env['petapantau.konflik_wilayah'].sudo()
        for rec in self:
            try:
                rows, total_ha, _outside = self._detect_wilayah(rec.area_geojson)
            except AreaError as error:
                raise ValidationError(str(error)) from error
            rec._check_area_wilkum(rows)
            rec.sudo().wilayah_ids.unlink()
            Line.create([dict(row, konflik_id=rec.id) for row in rows])
            names = list(dict.fromkeys('%s (%s)' % (r['nama_kecamatan'], r['nama_kabupaten']) for r in rows))
            super(PotensiKonflik, rec.sudo()).write({
                'luas_ha': total_ha,
                'wilayah_ringkas': ', '.join(names),
            })

    def _check_area_wilkum(self, rows):
        """Polres/Polsek: area harus mengenai wilkum penanggung jawab (boleh meluas ke luar)."""
        self.ensure_one()
        if self._is_verifikator():
            return
        record = self.sudo()
        if record.level_pj == 'POLSEK' and record.pj_polsek_id.id not in {r['polsek_id'] for r in rows}:
            raise ValidationError('Area harus mengenai wilayah hukum %s.' % record.pj_polsek_id.name)
        if record.level_pj == 'POLRES' and record.pj_polres_id.id not in {r['polres_id'] for r in rows}:
            raise ValidationError('Area harus mengenai wilayah hukum %s.' % record.pj_polres_id.name)

    # ── Aktivitas penanganan ─────────────────────────────────────────────────
    @api.depends('tanggal_identifikasi', 'perkembangan_ids.tanggal', 'riwayat_ids.tanggal',
                 'riwayat_ids.tingkat_lama', 'tindakan_ids.status', 'tindakan_ids.tanggal_selesai')
    def _compute_terakhir_aktivitas(self):
        # Yang dihitung: isu diidentifikasi, perkembangan dicatat, tingkat diubah, tindakan diselesaikan.
        # Sekadar menyunting isian atau menyusun rencana tidak dianggap penanganan.
        for rec in self:
            waktu = [datetime.combine(rec.tanggal_identifikasi, time())] if rec.tanggal_identifikasi else []
            waktu += rec.perkembangan_ids.mapped('tanggal')
            waktu += [r.tanggal for r in rec.riwayat_ids if r.tingkat_lama]
            waktu += [t.tanggal_selesai for t in rec.tindakan_ids if t.status == 'SELESAI' and t.tanggal_selesai]
            rec.terakhir_aktivitas = max(waktu) if waktu else False

    @api.depends('terakhir_aktivitas', 'tingkat', 'status_penanganan', 'verifikasi')
    def _compute_terlantar(self):
        now = fields.Datetime.now()
        for rec in self:
            selisih = now - rec.terakhir_aktivitas if rec.terakhir_aktivitas else timedelta()
            rec.hari_tanpa_aktivitas = max(0, selisih.days)
            batas = BATAS_TERLANTAR.get(rec.tingkat)
            rec.terlantar = bool(batas and rec.status_penanganan != 'SELESAI'
                                 and rec.verifikasi != 'TIDAK_TERBUKTI' and rec.hari_tanpa_aktivitas >= batas)

    def _search_terlantar(self, operator, value):
        if operator != 'in':
            return NotImplemented
        now = fields.Datetime.now()
        domain = []
        for tingkat, hari in BATAS_TERLANTAR.items():
            kriteria = [('tingkat', '=', tingkat), ('terakhir_aktivitas', '<=', now - timedelta(days=hari))]
            domain = ['|'] + domain + ['&'] + kriteria if domain else ['&'] + kriteria
        ids = self.search([('status_penanganan', '!=', 'SELESAI'),
                           ('verifikasi', '!=', 'TIDAK_TERBUKTI')] + domain).ids
        return [('id', 'in' if True in value else 'not in', ids)]

    @api.depends('tindakan_ids.status', 'tindakan_ids.tenggat')
    @api.depends_context('tz')
    def _compute_tindakan_terlambat(self):
        today = fields.Date.context_today(self)
        for rec in self:
            jumlah = len(rec.tindakan_ids.filtered(
                lambda t: t.status in TINDAKAN_TERBUKA and t.tenggat and t.tenggat < today))
            rec.tindakan_terlambat = jumlah
            rec.ada_tindakan_terlambat = bool(jumlah)

    def _search_ada_tindakan_terlambat(self, operator, value):
        if operator != 'in':
            return NotImplemented
        Tindakan = self.env['petapantau.konflik_tindakan']
        ids = Tindakan.search(Tindakan._domain_terlambat()).konflik_id.ids
        return [('id', 'in' if True in value else 'not in', ids)]

    def catat_perkembangan(self, uraian, tanggal=None, attachment_ids=()):
        """Satu-satunya jalur pengguna menambah perkembangan. Hanya bagi yang boleh mengubah isu."""
        self.ensure_one()
        self.check_access('read')
        self.check_access('write')
        if not (uraian or '').strip():
            raise UserError('Uraian perkembangan wajib diisi.')
        lampiran = self.env['ir.attachment'].sudo().browse(list(attachment_ids)).exists()
        # Hanya berkas yang baru diunggah pengguna ini: id lampiran lain tidak boleh "dipindahkan" ke sini
        sementara = (False, 'petapantau.konflik.perkembangan.wizard')
        if any(a.create_uid.id != self.env.uid or a.res_model not in sementara for a in lampiran):
            raise AccessError('Lampiran tidak valid.')
        lampiran.write({'res_model': self._name, 'res_id': self.id})
        return self.env['petapantau.konflik_perkembangan'].sudo().create({
            'konflik_id': self.id,
            'tanggal': tanggal or fields.Datetime.now(),
            'uraian': uraian.strip(),
            'user_id': self.env.uid,
            'attachment_ids': [fields.Command.set(lampiran.ids)],
        })

    def action_catat_perkembangan(self):
        self.ensure_one()
        return self._action_wizard('Catat Perkembangan', 'petapantau.konflik.perkembangan.wizard')

    def _action_wizard(self, name, model):
        return {
            'type': 'ir.actions.act_window',
            'name': name,
            'res_model': model,
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_konflik_id': self.id},
        }

    # ── Data dashboard ───────────────────────────────────────────────────────
    @api.model
    def _dashboard_domain(self, filters):
        domain = []
        if filters.get('kategori_id'):
            domain.append(('kategori_id', '=', int(filters['kategori_id'])))
        if filters.get('tingkat') in dict(TINGKAT):
            domain.append(('tingkat', '=', filters['tingkat']))
        verifikasi = filters.get('verifikasi') or 'RELEVAN'
        if verifikasi == 'RELEVAN':
            domain.append(('verifikasi', '!=', 'TIDAK_TERBUKTI'))
        elif verifikasi in ('BELUM', 'TERVERIFIKASI', 'TIDAK_TERBUKTI'):
            domain.append(('verifikasi', '=', verifikasi))
        status = filters.get('status') or 'BERJALAN'
        if status == 'BERJALAN':
            domain.append(('status_penanganan', '!=', 'SELESAI'))
        elif status in ('DIPANTAU', 'DITANGANI', 'SELESAI'):
            domain.append(('status_penanganan', '=', status))
        return domain

    @api.model
    def get_dashboard_data(self, filters=None):
        """Isu yang boleh dilihat pengguna beserta wilayah terdampaknya.

        Daftar isu disaring oleh record rule (search biasa). Baris wilayah dibaca dengan sudo,
        HANYA untuk isu yang lolos saringan itu, karena pengguna Polres/Polsek tidak boleh
        membaca data wilayah satuan lain secara langsung.
        """
        self.check_access('read')
        records = self.search(self._dashboard_domain(filters or {}))
        lines = self.env['petapantau.konflik_wilayah'].sudo().search([('konflik_id', 'in', records.ids)])
        wilayah = {}
        for line in lines:
            wilayah.setdefault(line.konflik_id.id, []).append({
                'desa_id': line.desa_id.id,
                'kecamatan_id': line.kecamatan_id.id,
                'kabupaten_id': line.kabupaten_id.id,
                'desa': line.nama_desa,
                'kecamatan': line.nama_kecamatan,
                'kabupaten': line.nama_kabupaten,
            })
        return [{
            'id': rec.id,
            'code': rec.code,
            'name': rec.name,
            'kategori': rec.kategori_id.name,
            'tingkat': rec.tingkat,
            'verifikasi': rec.verifikasi,
            'status': rec.status_penanganan,
            'penanggung_jawab': rec.pj_label,
            'wilayah_ringkas': rec.wilayah_ringkas or '',
            'tanggal': fields.Date.to_string(rec.tanggal_identifikasi),
            'luas_ha': rec.luas_ha,
            'geometry': rec.area_geojson,
            'terlantar': rec.terlantar,
            'hari_tanpa_aktivitas': rec.hari_tanpa_aktivitas,
            'tindakan_terlambat': rec.tindakan_terlambat,
            'wilayah': wilayah.get(rec.id, []),
        } for rec in records]

    # ── Create / write ───────────────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        verifikator = self._is_verifikator()
        for vals in vals_list:
            if not self.env.su and any(f in vals and vals[f] for f in FIELDS_SISTEM):
                raise AccessError('Kolom jejak diisi otomatis oleh sistem.')
            if not verifikator and not vals.get('active', True):
                raise AccessError('Hanya Admin atau Subdit Satintel yang boleh mengarsipkan isu.')
            if not verifikator and vals.get('verifikasi', 'BELUM') != 'BELUM':
                raise AccessError('Hanya Admin atau Subdit Satintel yang boleh memverifikasi.')
            level = vals.get('level_pj') or self.default_get(['level_pj']).get('level_pj')
            self._normalize_pj(vals, level)
            if not vals.get('code') or vals['code'] == 'New':
                vals['code'] = self.env['ir.sequence'].sudo().next_by_code(
                    'petapantau.potensi_konflik.sequence') or 'New'
        records = super().create(vals_list)
        records._check_wewenang_pj()
        records._sync_wilayah()
        records._log_tingkat({}, 'Pencatatan awal')
        return records

    def write(self, vals):
        verifikator = self._is_verifikator()
        if not verifikator and 'verifikasi' in vals and any(r.verifikasi != vals['verifikasi'] for r in self):
            raise AccessError('Hanya Admin atau Subdit Satintel yang boleh mengubah status verifikasi.')

        if not verifikator and 'active' in vals and any(r.active != bool(vals['active']) for r in self):
            raise AccessError('Hanya Admin atau Subdit Satintel yang boleh mengarsipkan atau memulihkan isu.')

        # Simpan keadaan area sebelum diubah, untuk riwayat area
        area_sebelum = {}
        if 'area_geojson' in vals:
            area_sebelum = {
                r.id: (r.area_geojson, r.luas_ha, r.wilayah_ringkas)
                for r in self if not self._same_area(r.area_geojson, vals['area_geojson'])
            }

        if not self.env.su and set(FIELDS_SISTEM) & vals.keys():
            raise AccessError('Kolom jejak diisi otomatis oleh sistem.')
        verifikasi_berubah = self.browse()
        alasan_verifikasi = (self.env.context.get('konflik_alasan_verifikasi') or '').strip()
        if 'verifikasi' in vals:
            verifikasi_berubah = self.filtered(lambda r: r.verifikasi != vals['verifikasi'])
            if verifikasi_berubah and vals['verifikasi'] == 'TIDAK_TERBUKTI' and not alasan_verifikasi:
                raise UserError('Gunakan tombol "Tidak Terbukti" dan isi alasannya.')

        old_tingkat = {rec.id: rec.tingkat for rec in self}
        tingkat_berubah = 'tingkat' in vals and any(t != vals['tingkat'] for t in old_tingkat.values())
        alasan = (self.env.context.get('konflik_alasan') or '').strip()
        if tingkat_berubah and not alasan:
            raise UserError('Ubah tingkat eskalasi lewat tombol "Ubah Tingkat" disertai alasannya.')

        batal_verifikasi = self.browse()
        if not verifikator:
            batal_verifikasi = self.filtered(
                lambda r: r.verifikasi == 'TERVERIFIKASI'
                and any(f in vals and (vals[f] or '') != (r[f] or '') for f in FIELDS_VERIFIKASI))

        vals = dict(vals)
        if 'level_pj' in vals:
            self._normalize_pj(vals, vals['level_pj'])
        result = super().write(vals)

        if {'level_pj', 'pj_polres_id', 'pj_polsek_id'} & vals.keys():
            # Record rule diperiksa Odoo terhadap data SEBELUM diubah. Periksa ulang sesudahnya
            # agar data tidak dapat dipindahkan ke satuan di luar kewenangan pengguna.
            self.flush_recordset()
            self._check_wewenang_pj()
            self.check_access('write')
        if {'area_geojson', 'level_pj', 'pj_polres_id', 'pj_polsek_id'} & vals.keys():
            self._sync_wilayah()
        if area_sebelum:
            self.browse(area_sebelum)._log_area(area_sebelum)
        if verifikasi_berubah:
            diputuskan = vals['verifikasi'] != 'BELUM'
            super(PotensiKonflik, verifikasi_berubah.sudo()).write({
                'catatan_verifikasi': alasan_verifikasi if vals['verifikasi'] == 'TIDAK_TERBUKTI' else False,
                'diverifikasi_oleh': self.env.uid if diputuskan else False,
                'tanggal_verifikasi': fields.Datetime.now() if diputuskan else False,
            })
        if batal_verifikasi:
            super(PotensiKonflik, batal_verifikasi).write({'verifikasi': 'BELUM'})
            super(PotensiKonflik, batal_verifikasi.sudo()).write(
                dict.fromkeys(FIELDS_JEJAK_VERIFIKASI, False))
        if tingkat_berubah:
            self._log_tingkat(old_tingkat, alasan)
        return result

    @staticmethod
    def _same_area(old, new):
        try:
            return json.loads(old or 'null') == json.loads(new or 'null')
        except ValueError:
            return old == new

    def _log_area(self, sebelum):
        # Dibuat dengan sudo: pengguna hanya punya hak baca atas riwayat
        self.env['petapantau.konflik_area_riwayat'].sudo().create([{
            'konflik_id': rec.id,
            'user_id': self.env.uid,
            'area_lama': sebelum[rec.id][0],
            'luas_lama': sebelum[rec.id][1],
            'wilayah_lama': sebelum[rec.id][2],
            'area_baru': rec.area_geojson,
            'luas_baru': rec.sudo().luas_ha,
            'wilayah_baru': rec.sudo().wilayah_ringkas,
        } for rec in self])

    @api.ondelete(at_uninstall=False)
    def _block_delete(self):
        # Pengecualian hanya untuk proses sistem (superuser), mis. membersihkan data demo lewat shell
        if not self.env.su:
            raise UserError('Isu potensi konflik tidak dapat dihapus. Gunakan Arsipkan agar riwayatnya tetap ada.')

    def _log_tingkat(self, old_tingkat, alasan):
        self.env['petapantau.konflik_riwayat'].sudo().create([{
            'konflik_id': rec.id,
            'tingkat_lama': old_tingkat.get(rec.id, False),
            'tingkat_baru': rec.tingkat,
            'alasan': alasan,
            'user_id': self.env.uid,
        } for rec in self if old_tingkat.get(rec.id) != rec.tingkat])

    # ── Aksi ─────────────────────────────────────────────────────────────────
    def _set_verifikasi(self, value):
        if not self._is_verifikator():
            raise AccessError('Hanya Admin atau Subdit Satintel yang boleh mengubah status verifikasi.')
        self.write({'verifikasi': value})

    def action_verifikasi(self):
        self._set_verifikasi('TERVERIFIKASI')

    def action_tidak_terbukti(self):
        self.ensure_one()
        if not self._is_verifikator():
            raise AccessError('Hanya Admin atau Subdit Satintel yang boleh mengubah status verifikasi.')
        return self._action_wizard('Nyatakan Tidak Terbukti', 'petapantau.konflik.verifikasi.wizard')

    def action_batal_verifikasi(self):
        self._set_verifikasi('BELUM')

    def action_ubah_tingkat(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Ubah Tingkat Eskalasi',
            'res_model': 'petapantau.konflik.tingkat.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_konflik_id': self.id},
        }

    # ── Notifikasi ───────────────────────────────────────────────────────────
    def _notify_get_recipients(self, message, msg_vals=False, **kwargs):
        """Isi pesan hanya dikirim kepada pengguna yang memang boleh membaca isu ini.
        Tanpa saringan ini, follower atau orang yang di-mention menerima isinya."""
        recipients = super()._notify_get_recipients(message, msg_vals=msg_vals, **kwargs)
        if not self:
            return recipients
        self.ensure_one()
        Users = self.env['res.users'].sudo()
        return [
            data for data in recipients
            if data.get('uid') and self.with_user(Users.browse(data['uid'])).has_access('read')
        ]


class KonflikWilayah(models.Model):
    _name = 'petapantau.konflik_wilayah'
    _description = 'Potensi Konflik: Wilayah Terdampak'
    _order = 'luas_ha desc'
    _rec_name = 'nama_desa'

    konflik_id = fields.Many2one('petapantau.potensi_konflik', required=True, ondelete='cascade', index=True)
    desa_id = fields.Many2one('petapantau.desa', string='ID Desa', index=True, ondelete='cascade')
    kecamatan_id = fields.Many2one('petapantau.kecamatan', string='ID Kecamatan', index=True,
                                   ondelete='cascade')
    kabupaten_id = fields.Many2one('petapantau.kabupaten', string='ID Kabupaten', index=True,
                                   ondelete='cascade')
    polsek_id = fields.Many2one('petapantau.polsek', string='ID Polsek')
    polres_id = fields.Many2one('petapantau.polres', string='ID Polres')
    # Nama disimpan sebagai teks: Polres/Polsek tidak boleh membaca data wilayah satuan lain
    nama_desa = fields.Char('Desa/Kelurahan')
    nama_kecamatan = fields.Char('Kecamatan')
    nama_kabupaten = fields.Char('Kabupaten/Kota')
    luas_ha = fields.Float('Luas Terkena (ha)', digits=(12, 2))
    persen_desa = fields.Float('% Luas Desa', digits=(5, 1))


class KonflikRiwayat(models.Model):
    _name = 'petapantau.konflik_riwayat'
    _description = 'Potensi Konflik: Riwayat Tingkat Eskalasi'
    _order = 'tanggal desc, id desc'
    _rec_name = 'tingkat_baru'

    konflik_id = fields.Many2one('petapantau.potensi_konflik', required=True, ondelete='cascade', index=True)
    tanggal = fields.Datetime('Waktu', required=True, default=fields.Datetime.now)
    tingkat_lama = fields.Selection(TINGKAT, string='Dari')
    tingkat_baru = fields.Selection(TINGKAT, string='Menjadi', required=True)
    alasan = fields.Text('Alasan', required=True)
    user_id = fields.Many2one('res.users', string='Oleh')


class KonflikAreaRiwayat(models.Model):
    _name = 'petapantau.konflik_area_riwayat'
    _description = 'Potensi Konflik: Riwayat Perubahan Area'
    _order = 'tanggal desc, id desc'
    _rec_name = 'tanggal'

    konflik_id = fields.Many2one('petapantau.potensi_konflik', required=True, ondelete='cascade', index=True)
    tanggal = fields.Datetime('Waktu', required=True, default=fields.Datetime.now)
    user_id = fields.Many2one('res.users', string='Diubah Oleh')
    area_lama = fields.Text('Area Sebelumnya')
    area_baru = fields.Text('Area Sesudahnya')
    luas_lama = fields.Float('Luas Sebelum (ha)', digits=(12, 2))
    luas_baru = fields.Float('Luas Sesudah (ha)', digits=(12, 2))
    wilayah_lama = fields.Char('Wilayah Sebelum')
    wilayah_baru = fields.Char('Wilayah Sesudah')


class KategoriKonflik(models.Model):
    _name = 'petapantau.kategori_konflik'
    _description = 'Kategori Potensi Konflik'
    _order = 'sequence, name'

    sequence = fields.Integer('Urutan', default=10)
    name = fields.Char('Nama', required=True)
    keterangan = fields.Text('Keterangan')
    active = fields.Boolean(default=True)
