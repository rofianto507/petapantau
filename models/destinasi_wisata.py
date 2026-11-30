"""Destinasi wisata untuk pengamanan pariwisata.

Akses ditentukan PENANGGUNG JAWAB (pola Potensi Konflik). Lokasi destinasi berupa area
(poligon) atau titik; titik dapat mengambil posisi dari Lokasi Penting.
"""
import json
import logging

from markupsafe import Markup
from shapely.geometry import Point, shape
from shapely.ops import unary_union

from odoo import models, fields, api
from odoo.exceptions import AccessError, ValidationError

from .konflik_geo import AreaError, parse_area, to_meter

_logger = logging.getLogger(__name__)

LEVEL_PJ = [('POLDA', 'Polda'), ('POLRES', 'Polres'), ('POLSEK', 'Polsek')]
RADIUS_MIN, RADIUS_BAWAAN, RADIUS_MAKS = 50, 500, 5000
# Satwil: dashboard menghitung "kejadian di sekitar" tanpa record rule, jadi jangkauannya dibatasi.
RADIUS_MAKS_SATWIL = 2000
JANGKAUAN_LUAR_WILKUM_M = 2000
FIELDS_LOKASI = {'area_geojson', 'latitude', 'longitude', 'lokasi_utama_id', 'radius_m'}
FIELDS_PJ = {'level_pj', 'pj_polres_id', 'pj_polsek_id'}
FIELDS_TITIK = ('titik_lat', 'titik_lng')    # diteruskan ke Lokasi Penting titik utama


def titik_wakil_area(area_geojson):
    """(lintang, bujur) sebuah titik yang pasti berada di dalam area; None bila tidak terbaca."""
    try:
        point = shape(json.loads(area_geojson)).representative_point()
        return round(point.y, 6), round(point.x, 6)
    except Exception:    # GeoJSON rusak ditolak oleh pemeriksaan area, bukan di sini
        return None


class JenisDestinasi(models.Model):
    _name = 'petapantau.jenis_destinasi'
    _description = 'Jenis Destinasi Wisata'
    _order = 'sequence, name'

    sequence = fields.Integer('Urutan', default=10)
    name = fields.Char('Nama', required=True)
    active = fields.Boolean(default=True)


class DestinasiWisata(models.Model):
    _name = 'petapantau.destinasi_wisata'
    _description = 'Destinasi Wisata'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name'
    _rec_name = 'name'

    code = fields.Char('Kode', readonly=True, copy=False, default='New')
    active = fields.Boolean('Aktif', default=True, copy=False, tracking=True)
    name = fields.Char('Nama Destinasi', required=True, tracking=True)
    jenis_id = fields.Many2one('petapantau.jenis_destinasi', string='Jenis', required=True, tracking=True)

    # ── Penanggung jawab ─────────────────────────────────────────────────────
    level_pj = fields.Selection(LEVEL_PJ, string='Tingkat Penanggung Jawab', required=True, tracking=True)
    pj_polres_id = fields.Many2one('petapantau.polres', string='Polres Penanggung Jawab',
                                   index=True, tracking=True)
    pj_polsek_id = fields.Many2one('petapantau.polsek', string='Polsek Penanggung Jawab', index=True,
                                   tracking=True, domain="[('polres_id', '=', pj_polres_id)]")
    pj_label = fields.Char('Penanggung Jawab', compute='_compute_pj_label', compute_sudo=True)
    akses_info = fields.Char('Dapat Dilihat Oleh', compute='_compute_pj_label', compute_sudo=True)

    # ── Sambungan Lokasi Penting (opsional) ──────────────────────────────────
    lokasi_utama_id = fields.Many2one('petapantau.lokasi_penting', string='Titik Utama (Lokasi Penting)',
                                      ondelete='restrict', index=True, tracking=True, copy=False)
    lokasi_lain_ids = fields.Many2many('petapantau.lokasi_penting', 'petapantau_destinasi_lokasi_rel',
                                       'destinasi_id', 'lokasi_id', string='Titik Lain', copy=False)
    semua_kategori_lokasi = fields.Boolean('Tampilkan semua kategori lokasi', store=False)

    # Posisi titik utama yang dapat digeser dari form destinasi; perubahan disimpan ke Lokasi Penting
    titik_lat = fields.Float('Latitude Titik Utama', digits=(10, 6), compute='_compute_titik_utama',
                             readonly=False)
    titik_lng = fields.Float('Longitude Titik Utama', digits=(10, 6), compute='_compute_titik_utama',
                             readonly=False)
    titik_bisa_diubah = fields.Boolean(compute='_compute_titik_bisa_diubah')

    # ── Lokasi ───────────────────────────────────────────────────────────────
    latitude = fields.Float('Latitude', digits=(10, 6), tracking=True, aggregator=False)
    longitude = fields.Float('Longitude', digits=(10, 6), tracking=True, aggregator=False)
    posisi_lat = fields.Float('Posisi Lintang', digits=(10, 6), compute='_compute_posisi', store=True,
                              aggregator=False)
    posisi_lng = fields.Float('Posisi Bujur', digits=(10, 6), compute='_compute_posisi', store=True,
                              aggregator=False)
    area_geojson = fields.Text('Area Kawasan')
    radius_m = fields.Integer('Radius Sekitar (meter)', required=True, default=RADIUS_BAWAAN, tracking=True)
    bentuk = fields.Selection([('AREA', 'Area'), ('TITIK', 'Titik')], string='Bentuk Lokasi',
                              compute='_compute_bentuk', store=True)
    luas_ha = fields.Float('Perkiraan Luas (ha)', digits=(12, 2), readonly=True, copy=False)
    wilayah_ids = fields.One2many('petapantau.destinasi_wilayah', 'destinasi_id',
                                  string='Wilayah', readonly=True)
    wilayah_ringkas = fields.Char('Wilayah', readonly=True, copy=False)
    wilayah_preview = fields.Html('Wilayah (otomatis)', compute='_compute_wilayah_preview', sanitize=False)

    # ── Operasional ──────────────────────────────────────────────────────────
    waktu_ramai = fields.Text('Waktu Ramai', tracking=True)
    akses_masuk = fields.Text('Akses Masuk', tracking=True)
    pos_pengamanan = fields.Text('Pos Pengamanan', tracking=True)
    keterangan = fields.Text('Keterangan', tracking=True)

    ui_is_polres = fields.Boolean(compute='_compute_ui_role')
    ui_is_polsek = fields.Boolean(compute='_compute_ui_role')

    # ── Peran ────────────────────────────────────────────────────────────────
    @api.model
    def _is_pengelola(self):
        """Admin dan Subdit Pamobvit: mengelola seluruh destinasi se-DIY."""
        return (self.env.su
                or self.env.user.has_group('petapantau.group_admin')
                or self.env.user.has_group('petapantau.group_subdit_pamobvit'))

    @api.depends_context('uid')
    def _compute_ui_role(self):
        pengelola = self._is_pengelola()
        user = self.env.user
        for rec in self:
            rec.ui_is_polres = not pengelola and user.has_group('petapantau.group_polres')
            rec.ui_is_polsek = not pengelola and user.has_group('petapantau.group_polsek')

    @api.depends('level_pj', 'pj_polres_id', 'pj_polsek_id')
    def _compute_pj_label(self):
        for rec in self:
            viewers = ['Admin', 'Subdit Pamobvit']
            if rec.level_pj == 'POLSEK' and rec.pj_polsek_id:
                rec.pj_label = rec.pj_polsek_id.name
                viewers += [rec.pj_polres_id.name, rec.pj_polsek_id.name]
            elif rec.level_pj == 'POLRES' and rec.pj_polres_id:
                rec.pj_label = rec.pj_polres_id.name
                viewers += [rec.pj_polres_id.name]
            else:
                rec.pj_label = 'Polda DIY' if rec.level_pj == 'POLDA' else ''
            rec.akses_info = ', '.join([v for v in viewers if v] + ['Dashboard Viewer (hanya lihat)'])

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

    @api.onchange('lokasi_utama_id')
    def _onchange_lokasi_utama(self):
        if self.lokasi_utama_id and not self.name:
            self.name = self.lokasi_utama_id.sudo().nama_lokasi

    @api.onchange('area_geojson')
    def _onchange_area_geojson(self):
        titik = self.area_geojson and titik_wakil_area(self.area_geojson)
        if titik:
            self.latitude, self.longitude = titik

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

    @api.constrains('level_pj', 'pj_polres_id', 'pj_polsek_id')
    def _check_penanggung_jawab(self):
        for rec in self.sudo():
            if rec.level_pj == 'POLDA' and (rec.pj_polres_id or rec.pj_polsek_id):
                raise ValidationError('Penanggung jawab tingkat Polda tidak memakai Polres/Polsek.')
            if rec.level_pj == 'POLRES' and (not rec.pj_polres_id or rec.pj_polsek_id):
                raise ValidationError('Tingkat Polres: pilih Polres saja.')
            if rec.level_pj == 'POLSEK':
                if not rec.pj_polres_id or not rec.pj_polsek_id:
                    raise ValidationError('Pilih Polres dan Polsek penanggung jawab.')
                if rec.pj_polsek_id.polres_id != rec.pj_polres_id:
                    raise ValidationError('Polsek penanggung jawab bukan bagian dari Polres yang dipilih.')

    def _check_wewenang_pj(self):
        """Pesan yang jelas; record rule tetap menjadi pagar utama."""
        if self._is_pengelola():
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

    # ── Posisi & wilayah ─────────────────────────────────────────────────────
    @api.depends('lokasi_utama_id', 'lokasi_utama_id.latitude', 'lokasi_utama_id.longitude',
                 'latitude', 'longitude')
    def _compute_posisi(self):
        for rec in self:
            sumber = rec.lokasi_utama_id.sudo() if rec.lokasi_utama_id else rec
            rec.posisi_lat = sumber.latitude
            rec.posisi_lng = sumber.longitude

    @api.depends('lokasi_utama_id', 'lokasi_utama_id.latitude', 'lokasi_utama_id.longitude')
    def _compute_titik_utama(self):
        for rec in self:
            lokasi = rec.lokasi_utama_id.sudo()
            rec.titik_lat = lokasi.latitude
            rec.titik_lng = lokasi.longitude

    @api.model
    def _boleh_geser_lewat_destinasi(self):
        """Subdit Pamobvit boleh memindahkan POSISI lokasi yang tersambung ke destinasi, walau hanya
        berhak membaca Lokasi Penting. Hak ini tidak berlaku di luar _ubah_titik_utama."""
        return self.env.user.has_group('petapantau.group_subdit_pamobvit')

    @api.depends('lokasi_utama_id')
    @api.depends_context('uid')
    def _compute_titik_bisa_diubah(self):
        # Hak akses Lokasi Penting milik pengguna sendiri, atau hak khusus Pamobvit
        pamobvit = self._boleh_geser_lewat_destinasi()
        Lokasi = self.env['petapantau.lokasi_penting']
        for rec in self:
            lokasi_id = rec.lokasi_utama_id._origin.id
            rec.titik_bisa_diubah = bool(lokasi_id) and (
                pamobvit or Lokasi.browse(lokasi_id).has_access('write'))

    def _ubah_titik_utama(self, titik):
        """Pindahkan titik Lokasi Penting yang menjadi titik utama, beserta desa/kecamatan/kabupatennya.

        Memakai hak akses Lokasi Penting milik pengguna. Pengecualian: Subdit Pamobvit, yang ditulis
        dengan sudo HANYA untuk posisi dan wilayah hasil hitungan server, pada lokasi yang menjadi
        titik utama destinasi yang boleh diubahnya. Pemanggil sudah memeriksa hak ubah destinasi.
        Nilai yang tidak berubah diabaikan, karena form juga mengirim titik saat pengguna hanya
        mengganti pilihan titik utama.
        """
        self.ensure_one()
        lokasi_id = self.sudo().lokasi_utama_id.id
        if not lokasi_id:
            return
        lokasi = self.env['petapantau.lokasi_penting'].browse(lokasi_id)
        lama = (lokasi.sudo().latitude, lokasi.sudo().longitude)
        baru = (round(titik.get('titik_lat', lama[0]), 6), round(titik.get('titik_lng', lama[1]), 6))
        if all(abs(a - b) < 1e-6 for a, b in zip(lama, baru)):
            return
        hak_sendiri = lokasi.has_access('write')
        if not hak_sendiri and not self._boleh_geser_lewat_destinasi():
            raise AccessError('Anda tidak berhak mengubah titik Lokasi Penting ini. '
                              'Minta Admin atau satuan pemilik lokasinya.')
        try:
            rows = self._detect_lokasi(False, *baru)[0]
        except AreaError as error:
            raise ValidationError(str(error)) from error
        # Daftar kolom ini sengaja tetap: jangan diisi dari kiriman pengguna
        (lokasi if hak_sendiri else lokasi.sudo()).write({
            'latitude': baru[0], 'longitude': baru[1], 'kabupaten_id': rows[0]['kabupaten_id'],
            'kecamatan_id': rows[0]['kecamatan_id'], 'desa_id': rows[0]['desa_id'],
        })
        if hak_sendiri:
            # Record rule diperiksa terhadap data lama; periksa ulang agar tidak bisa dipindah ke luar wilayah
            lokasi.flush_recordset()
            if not lokasi.has_access('write'):
                raise AccessError('Titik tidak boleh dipindahkan ke luar wilayah hukum Anda.')
        if not self.sudo().area_geojson:
            self._sync_wilayah()    # bentuk titik: wilkum penanggung jawab tetap diperiksa
        self.sudo()._message_log(
            body=Markup('Titik Lokasi Penting <strong>%s</strong> dipindahkan: %s, %s &#8594; %s, %s') % (
                lokasi.sudo().nama_lokasi, '%.6f' % lama[0], '%.6f' % lama[1],
                '%.6f' % baru[0], '%.6f' % baru[1]),
            author_id=self.env.user.partner_id.id)

    @api.depends('area_geojson')
    def _compute_bentuk(self):
        for rec in self:
            rec.bentuk = 'AREA' if rec.area_geojson else 'TITIK'

    @api.constrains('radius_m')
    def _check_radius(self):
        if any(not RADIUS_MIN <= r.radius_m <= RADIUS_MAKS for r in self):
            raise ValidationError('Radius sekitar harus antara %d dan %d meter.' % (RADIUS_MIN, RADIUS_MAKS))

    @api.model
    def _detect_lokasi(self, area, lat, lng):
        """(daftar baris wilayah, luas ha, persen di luar DIY). Area didahulukan dari titik."""
        if area:
            rows, luas, luar = self.env['petapantau.potensi_konflik']._detect_wilayah(area)
            kolom = ('desa_id', 'kecamatan_id', 'kabupaten_id', 'polsek_id', 'polres_id',
                     'nama_desa', 'nama_kecamatan', 'nama_kabupaten')
            return [{k: row[k] for k in kolom} for row in rows], luas, luar
        if not lat or not lng:
            raise AreaError('Isi lokasi: gambar area, pilih titik utama dari Lokasi Penting, '
                            'atau tentukan titik pada peta.')
        point = to_meter(Point(lng, lat))
        for desa in self.env['petapantau.desa'].sudo().search([('geometry', '!=', False)]):
            try:
                region = to_meter(shape(json.loads(desa.geometry)))
            except (ValueError, TypeError, KeyError):
                continue
            min_x, min_y, max_x, max_y = region.bounds
            if min_x <= point.x <= max_x and min_y <= point.y <= max_y and region.intersects(point):
                kecamatan = desa.kecamatan_id
                kabupaten = kecamatan.kabupaten_id
                return [{
                    'desa_id': desa.id, 'kecamatan_id': kecamatan.id, 'kabupaten_id': kabupaten.id,
                    'polsek_id': kecamatan.polsek_id.id, 'polres_id': kabupaten.polres_id.id,
                    'nama_desa': desa.name, 'nama_kecamatan': kecamatan.name,
                    'nama_kabupaten': kabupaten.name,
                }], 0.0, 0.0
        raise AreaError('Titik berada di luar wilayah D.I. Yogyakarta.')

    @api.depends('area_geojson', 'latitude', 'longitude', 'lokasi_utama_id')
    def _compute_wilayah_preview(self):
        for rec in self:
            sumber = rec.lokasi_utama_id.sudo() if rec.lokasi_utama_id else rec
            if not rec.area_geojson and not (sumber.latitude and sumber.longitude):
                rec.wilayah_preview = Markup(
                    '<p class="text-muted">Tentukan lokasi untuk melihat wilayahnya.</p>')
                continue
            try:
                rows, luas, luar = self._detect_lokasi(rec.area_geojson, sumber.latitude, sumber.longitude)
            except AreaError as error:
                rec.wilayah_preview = Markup('<div class="alert alert-danger mb-0">%s</div>') % str(error)
                continue
            ringkas = 'Bentuk area, perkiraan luas %s ha' % '{:,.1f}'.format(luas) if rec.area_geojson \
                else 'Bentuk titik'
            body = Markup('').join(
                Markup('<tr><td>%s</td><td>%s</td><td>%s</td></tr>')
                % (r['nama_desa'], r['nama_kecamatan'], r['nama_kabupaten']) for r in rows)
            warning = Markup('')
            if luar >= 1:
                warning = Markup('<div class="alert alert-warning">Sekitar %s%% area berada di luar '
                                 'D.I. Yogyakarta.</div>') % round(luar)
            rec.wilayah_preview = Markup('<p class="mb-2">%s</p>') % ringkas + warning + Markup(
                '<table class="table table-sm mb-0"><thead><tr><th>Desa/Kelurahan</th><th>Kecamatan</th>'
                '<th>Kabupaten/Kota</th></tr></thead><tbody>%s</tbody></table>') % body

    def _sync_wilayah(self, check_wilkum=True):
        Line = self.env['petapantau.destinasi_wilayah'].sudo()
        for rec in self:
            data = rec.sudo()
            try:
                rows, luas, _luar = self._detect_lokasi(data.area_geojson, data.posisi_lat, data.posisi_lng)
            except AreaError as error:
                raise ValidationError(str(error)) from error
            if check_wilkum:
                rec._check_lokasi_wilkum(rows)
            data.wilayah_ids.unlink()
            Line.create([dict(row, destinasi_id=rec.id) for row in rows])
            names = list(dict.fromkeys('%s (%s)' % (r['nama_kecamatan'], r['nama_kabupaten']) for r in rows))
            vals = {'luas_ha': luas, 'wilayah_ringkas': ', '.join(names)}
            # Destinasi berbentuk area: latitude/longitude selalu diturunkan dari areanya
            titik = data.area_geojson and titik_wakil_area(data.area_geojson)
            if titik:
                vals.update(latitude=titik[0], longitude=titik[1])
            super(DestinasiWisata, data).write(vals)

    def _check_lokasi_wilkum(self, rows):
        """Satwil: lokasi harus berada di atau mengenai wilkum penanggung jawab (boleh meluas)."""
        self.ensure_one()
        if self._is_pengelola():
            return
        record = self.sudo()
        if record.radius_m > RADIUS_MAKS_SATWIL:
            raise ValidationError('Radius sekitar untuk Polres/Polsek maksimal %d meter.' % RADIUS_MAKS_SATWIL)
        record._check_jangkauan_area()
        if record.level_pj == 'POLSEK' and record.pj_polsek_id.id not in {r['polsek_id'] for r in rows}:
            raise ValidationError('Lokasi destinasi harus berada di atau mengenai wilayah hukum %s.'
                                  % record.pj_polsek_id.name)
        if record.level_pj == 'POLRES' and record.pj_polres_id.id not in {r['polres_id'] for r in rows}:
            raise ValidationError('Lokasi destinasi harus berada di atau mengenai wilayah hukum %s.'
                                  % record.pj_polres_id.name)

    def _check_jangkauan_area(self):
        """Seluruh bagian area satwil harus dekat wilkumnya. Tanpa batas ini, satwil dapat menambah
        bidang kecil di lokasi mana pun lalu membaca rekap kejadiannya di dashboard."""
        self.ensure_one()
        if not self.area_geojson:
            return    # bentuk titik: titiknya sendiri wajib berada di wilkum
        if self.level_pj == 'POLSEK':
            regions = self.env['petapantau.kecamatan'].sudo().search([('polsek_id', '=', self.pj_polsek_id.id)])
        else:
            regions = self.env['petapantau.kabupaten'].sudo().search([('polres_id', '=', self.pj_polres_id.id)])
        shapes = [to_meter(shape(json.loads(r.geometry))) for r in regions if r.geometry]
        if not shapes:
            return
        try:
            area = parse_area(self.area_geojson)
        except AreaError as error:
            raise ValidationError(str(error)) from error
        boundary = unary_union(shapes).buffer(JANGKAUAN_LUAR_WILKUM_M)
        if area.difference(boundary).area > 100:     # toleransi 100 m2
            raise ValidationError(
                'Area milik Polres/Polsek hanya boleh meluas paling jauh %d meter dari batas wilayah hukumnya. '
                'Untuk kawasan yang lebih luas, minta Subdit Pamobvit atau Admin yang menginput.'
                % JANGKAUAN_LUAR_WILKUM_M)

    # ── Sambungan Lokasi Penting ─────────────────────────────────────────────
    def _lokasi_terpilih(self):
        self.ensure_one()
        data = self.sudo().with_context(active_test=False)
        return data.lokasi_utama_id | data.lokasi_lain_ids

    def _check_akses_lokasi(self, sebelum):
        """Odoo tidak memeriksa hak baca saat menautkan relasi. Tanpa pemeriksaan ini, pengguna dapat
        menautkan titik di luar wewenangnya lalu membaca koordinatnya lewat data destinasi."""
        if self._is_pengelola():
            return
        for rec in self:
            baru = rec._lokasi_terpilih() - sebelum.get(rec.id, self.env['petapantau.lokasi_penting'])
            if baru:
                self.env['petapantau.lokasi_penting'].browse(baru.ids).check_access('read')

    @api.constrains('lokasi_utama_id', 'lokasi_lain_ids')
    def _check_lokasi_unik(self):
        Semua = self.sudo().with_context(active_test=False)
        for rec in self.sudo():
            if rec.lokasi_utama_id and rec.lokasi_utama_id in rec.lokasi_lain_ids:
                raise ValidationError('Titik utama tidak perlu dipilih lagi di Titik Lain.')
            terpilih = rec._lokasi_terpilih()
            if not terpilih:
                continue
            lain = Semua.search([('id', '!=', rec.id), '|', ('lokasi_utama_id', 'in', terpilih.ids),
                                 ('lokasi_lain_ids', 'in', terpilih.ids)])
            if lain:
                dipakai = terpilih & (lain.mapped('lokasi_utama_id') | lain.mapped('lokasi_lain_ids'))
                # Nama destinasi lain sengaja tidak disebut: bisa milik satuan lain
                raise ValidationError('Lokasi "%s" sudah terhubung ke destinasi lain.'
                                      % ', '.join(dipakai.mapped('nama_lokasi')))

    # ── Create / write / delete ──────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [dict(vals) for vals in vals_list]
        titik_list = [{k: vals.pop(k) for k in FIELDS_TITIK if k in vals} for vals in vals_list]
        for vals in vals_list:
            level = vals.get('level_pj') or self.default_get(['level_pj']).get('level_pj')
            self._normalize_pj(vals, level)
            if not vals.get('code') or vals['code'] == 'New':
                vals['code'] = self.env['ir.sequence'].sudo().next_by_code(
                    'petapantau.destinasi_wisata.sequence') or 'New'
        records = super().create(vals_list)
        records._check_wewenang_pj()
        records._check_akses_lokasi({})
        records._sync_wilayah()
        for record, titik in zip(records, titik_list):
            if titik:
                record._ubah_titik_utama(titik)
        return records

    def write(self, vals):
        sebelum = {}
        if {'lokasi_utama_id', 'lokasi_lain_ids'} & vals.keys():
            sebelum = {rec.id: rec._lokasi_terpilih() for rec in self}
        vals = dict(vals)
        titik = {k: vals.pop(k) for k in FIELDS_TITIK if k in vals}
        if titik:
            self.ensure_one()
            self.check_access('write')    # vals bisa menjadi kosong sehingga tidak diperiksa Odoo
        if 'level_pj' in vals:
            self._normalize_pj(vals, vals['level_pj'])
        result = super().write(vals)
        if FIELDS_PJ & vals.keys():
            # Record rule diperiksa terhadap data sebelum diubah; periksa ulang agar tidak bisa dipindahkan
            self.flush_recordset()
            self._check_wewenang_pj()
            self.check_access('write')
        if sebelum:
            self._check_akses_lokasi(sebelum)
        if (FIELDS_LOKASI | FIELDS_PJ) & vals.keys():
            self._sync_wilayah()
        if titik:
            self._ubah_titik_utama(titik)
        return result

    @api.ondelete(at_uninstall=False)
    def _block_delete(self):
        if not self.env.su:
            raise AccessError('Destinasi tidak dapat dihapus. Gunakan Arsipkan agar riwayatnya tetap ada.')

    def _notify_get_recipients(self, message, msg_vals=False, **kwargs):
        """Isi pesan hanya dikirim kepada pengguna yang boleh membaca destinasi ini."""
        recipients = super()._notify_get_recipients(message, msg_vals=msg_vals, **kwargs)
        if not self:
            return recipients
        self.ensure_one()
        Users = self.env['res.users'].sudo()
        return [data for data in recipients
                if data.get('uid') and self.with_user(Users.browse(data['uid'])).has_access('read')]


class DestinasiWilayah(models.Model):
    _name = 'petapantau.destinasi_wilayah'
    _description = 'Destinasi Wisata: Wilayah'
    _order = 'id'
    _rec_name = 'nama_desa'

    destinasi_id = fields.Many2one('petapantau.destinasi_wisata', required=True, ondelete='cascade', index=True)
    desa_id = fields.Many2one('petapantau.desa', string='ID Desa', index=True, ondelete='cascade')
    kecamatan_id = fields.Many2one('petapantau.kecamatan', string='ID Kecamatan', index=True, ondelete='cascade')
    kabupaten_id = fields.Many2one('petapantau.kabupaten', string='ID Kabupaten', index=True, ondelete='cascade')
    polsek_id = fields.Many2one('petapantau.polsek', string='ID Polsek')
    polres_id = fields.Many2one('petapantau.polres', string='ID Polres')
    # Nama disimpan sebagai teks: satwil tidak boleh membaca data wilayah satuan lain
    nama_desa = fields.Char('Desa/Kelurahan')
    nama_kecamatan = fields.Char('Kecamatan')
    nama_kabupaten = fields.Char('Kabupaten/Kota')


class LokasiPentingWisata(models.Model):
    _inherit = 'petapantau.lokasi_penting'

    @api.depends('code', 'nama_lokasi')
    @api.depends_context('tampilkan_nama_lokasi')
    def _compute_display_name(self):
        if not self.env.context.get('tampilkan_nama_lokasi'):
            return super()._compute_display_name()
        for rec in self:
            rec.display_name = '%s (%s)' % (rec.nama_lokasi or '-', rec.code or '-')

    @api.model
    def _search_display_name(self, operator, value):
        if not self.env.context.get('tampilkan_nama_lokasi'):
            return super()._search_display_name(operator, value)
        negatif = operator in ('not ilike', 'not like', '!=', 'not in')
        positif = {'not ilike': 'ilike', 'not like': 'like', '!=': '=', 'not in': 'in'}.get(operator, operator)
        domain = ['|', ('nama_lokasi', positif, value), ('code', positif, value)]
        return ['!'] + domain if negatif else domain

    def write(self, vals):
        result = super().write(vals)
        if {'latitude', 'longitude'} & vals.keys():
            # Posisi destinasi mengikuti titik utama. Kegagalan tidak boleh menghalangi
            # koreksi data Lokasi Penting.
            Destinasi = self.env['petapantau.destinasi_wisata'].sudo().with_context(active_test=False)
            for destinasi in Destinasi.search([('lokasi_utama_id', 'in', self.ids), ('area_geojson', '=', False)]):
                try:
                    with self.env.cr.savepoint():
                        destinasi._sync_wilayah(check_wilkum=False)
                except ValidationError as error:
                    _logger.warning('Wilayah destinasi %s tidak diperbarui: %s', destinasi.code, error)
        return result
