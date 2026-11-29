"""Tes hak akses dan aturan data Potensi Konflik.

Tidak bergantung pada data demo: akun uji dibuat sendiri, data wilayah memakai data modul.
Setiap tes berjalan dalam transaksi yang dibatalkan.

Jalankan dari folder `server`:
    ../python/python.exe odoo-bin -c odoo.conf -d <database> -u petapantau \
        --test-enable --test-tags /petapantau --stop-after-init --http-port=8099
"""
import json
from datetime import timedelta

from shapely.geometry import box, mapping, shape

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

from ..models.konflik_geo import AreaError

DITOLAK = (AccessError, UserError, ValidationError)
MODEL_TURUNAN = ('petapantau.konflik_wilayah', 'petapantau.konflik_riwayat', 'petapantau.konflik_area_riwayat',
                 'petapantau.konflik_perkembangan', 'petapantau.konflik_tindakan')


@tagged('post_install', '-at_install', 'petapantau')
class TestPotensiKonflik(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Konflik = cls.env['petapantau.potensi_konflik']
        cls.kategori = cls.env.ref('petapantau.kategori_konflik_ekonomi')
        cls.polres_a = cls.env.ref('petapantau.polresta_yogyakarta')
        cls.polres_b = cls.env.ref('petapantau.polresta_sleman')

        Polsek = cls.env['petapantau.polsek']
        cls.polsek_a = Polsek.search([('polres_id', '=', cls.polres_a.id), ('name', 'ilike', 'Gondokusuman')], limit=1)
        cls.polsek_a2 = Polsek.search([('polres_id', '=', cls.polres_a.id), ('id', '!=', cls.polsek_a.id)], limit=1)
        cls.polsek_b = Polsek.search([('polres_id', '=', cls.polres_b.id)], limit=1)

        Desa = cls.env['petapantau.desa']
        cls.desa_a = Desa.search([('kecamatan_id.polsek_id', '=', cls.polsek_a.id)], order='code', limit=1)
        cls.area_a = cls.desa_a.geometry
        cls.area_b = Desa.search([('kecamatan_id.polsek_id', '=', cls.polsek_b.id)], order='code', limit=1).geometry
        pusat = shape(json.loads(cls.area_a)).centroid
        cls.area_lintas = json.dumps(mapping(box(pusat.x - 0.012, pusat.y - 0.004, pusat.x + 0.012, pusat.y + 0.030)))
        cls.area_kecil = json.dumps(mapping(box(pusat.x, pusat.y, pusat.x + 0.0002, pusat.y + 0.0002)))

        def user(login, group, **values):
            return new_test_user(cls.env, login=login, groups='base.group_user,petapantau.%s' % group, **values)

        cls.admin = user('uji.admin', 'group_admin')
        cls.intel = user('uji.intel', 'group_subdit_intel')
        cls.u_polres_a = user('uji.polres.a', 'group_polres', polres_id=cls.polres_a.id)
        cls.u_polres_b = user('uji.polres.b', 'group_polres', polres_id=cls.polres_b.id)
        cls.u_polsek_a = user('uji.polsek.a', 'group_polsek', polres_id=cls.polres_a.id, polsek_id=cls.polsek_a.id)
        cls.u_polres_kosong = user('uji.polres.kosong', 'group_polres')
        cls.u_polsek_kosong = user('uji.polsek.kosong', 'group_polsek')
        cls.u_subdit = user('uji.subdit', 'group_subdit')
        cls.u_subdit_sp = user('uji.subdit.patroli', 'group_subdit_patroli')
        cls.u_viewer = user('uji.viewer', 'group_viewer')
        cls.tanpa_akses = cls.u_subdit | cls.u_subdit_sp | cls.u_viewer

    def api(self, user):
        return self.Konflik.with_user(user)

    def vals(self, area=None, **values):
        data = {'name': 'Isu uji', 'kategori_id': self.kategori.id, 'area_geojson': area or self.area_a}
        data.update(values)
        return data

    def buat_polsek(self, **values):
        return self.api(self.u_polsek_a).create(self.vals(**values))

    def assertDitolak(self, fungsi, jenis=DITOLAK):
        """`fungsi` harus gagal dengan salah satu `jenis`; perubahannya dibatalkan.
        assertRaises milik Odoo hanya menerima satu kelas, sehingga savepoint dikelola di sini."""
        self.env.flush_all()
        self.env.invalidate_all()   # cache lama dapat menyembunyikan AccessError
        try:
            with self.env.cr.savepoint():
                fungsi()
                self.env.flush_all()
        except jenis:
            self.env.invalidate_all()
            return
        self.fail('Tindakan seharusnya ditolak')

    # ── Geometri ─────────────────────────────────────────────────────────────
    def test_batas_desa_tidak_mencatat_tetangga(self):
        rows, _luas, _luar = self.Konflik._detect_wilayah(self.area_a)
        self.assertEqual([r['desa_id'] for r in rows], [self.desa_a.id])

    def test_area_lintas_dan_area_kecil(self):
        rows, luas, luar = self.Konflik._detect_wilayah(self.area_lintas)
        self.assertGreaterEqual(len({r['kabupaten_id'] for r in rows}), 2)
        self.assertLess(luar, 0.5)
        self.assertAlmostEqual(sum(r['luas_ha'] for r in rows) / luas, 1, delta=0.03)
        self.assertTrue(self.Konflik._detect_wilayah(self.area_kecil)[0])

    def test_geometri_tidak_valid_ditolak(self):
        def poligon(titik):
            return json.dumps({'type': 'Polygon', 'coordinates': [titik + [titik[0]]]})

        for area in [
            poligon([[110.36, -7.78], [110.38, -7.80], [110.38, -7.78], [110.36, -7.80]]),   # memotong diri
            poligon([[106.8, -6.2], [106.81, -6.2], [106.81, -6.21]]),                      # di luar DIY
            json.dumps({'type': 'Point', 'coordinates': [110.3, -7.8]}),
            'bukan geojson',
        ]:
            with self.assertRaises(AreaError):
                self.Konflik._detect_wilayah(area)

    # ── Input & penanggung jawab ─────────────────────────────────────────────
    def test_form_mengisi_penanggung_jawab_sesuai_peran(self):
        harapan = [
            (self.u_polsek_a, ('POLSEK', self.polres_a, self.polsek_a)),
            (self.u_polres_a, ('POLRES', self.polres_a, self.env['petapantau.polsek'])),
            (self.intel, ('POLDA', self.env['petapantau.polres'], self.env['petapantau.polsek'])),
        ]
        for user, (level, polres, polsek) in harapan:
            with Form(self.api(user)) as form:
                form.name = 'Isu uji form'
                form.kategori_id = self.kategori
                form.area_geojson = self.area_a
            isu = form.record.sudo()
            self.assertEqual((isu.level_pj, isu.pj_polres_id, isu.pj_polsek_id), (level, polres, polsek), user.login)
            self.assertTrue(isu.wilayah_ids)
            self.assertEqual(len(isu.riwayat_ids), 1)

    def test_pilihan_penanggung_jawab_dibatasi(self):
        pelanggaran = [
            (self.u_polsek_a, {'level_pj': 'POLSEK', 'pj_polsek_id': self.polsek_a2.id, 'pj_polres_id': self.polres_a.id}),
            (self.u_polsek_a, {'level_pj': 'POLRES', 'pj_polres_id': self.polres_a.id}),
            (self.u_polsek_a, {'level_pj': 'POLDA'}),
            (self.u_polres_a, {'level_pj': 'POLRES', 'pj_polres_id': self.polres_b.id}),
            (self.u_polres_a, {'level_pj': 'POLSEK', 'pj_polsek_id': self.polsek_b.id, 'pj_polres_id': self.polres_a.id}),
            (self.u_polres_a, {'level_pj': 'POLDA'}),
        ]
        for user, values in pelanggaran:
            self.assertDitolak(lambda: self.api(user).create(self.vals(**values)))
        bawahan = self.api(self.u_polres_a).create(self.vals(level_pj='POLSEK', pj_polsek_id=self.polsek_a.id))
        self.assertEqual(bawahan.sudo().pj_polsek_id, self.polsek_a)

    def test_area_wajib_mengenai_wilkum(self):
        self.assertDitolak(lambda: self.buat_polsek(area=self.area_b))
        self.assertTrue(self.buat_polsek(area=self.area_lintas), 'area boleh meluas ke luar wilkum')

    def test_role_lain_tidak_punya_akses(self):
        isu = self.buat_polsek()
        for user in self.tanpa_akses:
            self.assertDitolak(lambda: self.api(user).create(self.vals(level_pj='POLDA')), AccessError)
            self.assertDitolak(lambda: self.api(user).get_dashboard_data({}), AccessError)
            for model in (self.Konflik._name,) + MODEL_TURUNAN:
                self.assertDitolak(lambda: self.env[model].with_user(user).search([]), AccessError)
            self.assertDitolak(lambda: self.api(user).browse(isu.id).read(['name']), AccessError)

    # ── Visibilitas ──────────────────────────────────────────────────────────
    def test_visibilitas_mengikuti_penanggung_jawab(self):
        isu = {
            'polsek': self.buat_polsek(area=self.area_lintas),
            'polres': self.api(self.u_polres_a).create(self.vals()),
            'polda': self.api(self.intel).create(self.vals(self.area_lintas)),
            'sleman': self.api(self.intel).create(self.vals(self.area_b, level_pj='POLRES', pj_polres_id=self.polres_b.id)),
        }
        for record in isu.values():
            record.sudo().write({'area_geojson': record.sudo().area_geojson})
        jenis = self.env.ref('petapantau.jenis_tindakan_mediasi')
        for record in isu.values():
            record.with_user(self.intel).catat_perkembangan('perkembangan uji')
            self.env['petapantau.konflik_tindakan'].with_user(self.intel).create(
                {'konflik_id': record.id, 'jenis_id': jenis.id, 'name': 'tindakan uji', 'tenggat': fields.Date.today()})
        # satu perubahan area per isu agar ada baris riwayat area untuk diuji
        for record in isu.values():
            baru = self.area_lintas if record.sudo().area_geojson != self.area_lintas else self.area_a
            if record.sudo().level_pj == 'POLRES' and record.sudo().pj_polres_id == self.polres_b:
                baru = self.area_b if record.sudo().area_geojson != self.area_b else self.area_lintas
            record.with_user(self.intel).write({'area_geojson': baru})
        ids = [r.id for r in isu.values()]
        harapan = {
            self.admin: set(isu), self.intel: set(isu),
            self.u_polsek_a: {'polsek'},
            self.u_polres_a: {'polsek', 'polres'},
            self.u_polres_b: {'sleman'},           # area isu lain mengenai Sleman, tetapi bukan tanggung jawabnya
            self.u_polres_kosong: set(), self.u_polsek_kosong: set(),
        }
        self.env.flush_all()
        self.env.invalidate_all()
        for user, nama in harapan.items():
            wajib = {isu[n].id for n in nama}
            self.assertEqual(set(self.api(user).search([('id', 'in', ids)]).ids), wajib, user.login)
            data = self.api(user).get_dashboard_data({'verifikasi': 'SEMUA', 'status': 'SEMUA'})
            self.assertEqual({d['id'] for d in data} & set(ids), wajib, user.login)
            for model in MODEL_TURUNAN:
                terlihat = self.env[model].with_user(user).search([('konflik_id', 'in', ids)])
                self.assertEqual(set(terlihat.sudo().konflik_id.ids), wajib, '%s %s' % (user.login, model))

    def test_data_tidak_bisa_dipindah_ke_luar_kewenangan(self):
        milik_polsek = self.buat_polsek()
        self.assertDitolak(lambda: milik_polsek.write({'pj_polsek_id': self.polsek_a2.id}))
        self.assertDitolak(lambda: milik_polsek.write({'level_pj': 'POLDA'}))
        milik_polres = self.api(self.u_polres_a).create(self.vals())
        self.assertDitolak(lambda: milik_polres.write({'level_pj': 'POLRES', 'pj_polres_id': self.polres_b.id}))
        self.assertDitolak(lambda: milik_polres.write(
            {'level_pj': 'POLSEK', 'pj_polsek_id': self.polsek_b.id, 'pj_polres_id': self.polres_b.id}))
        milik_polres.write({'level_pj': 'POLSEK', 'pj_polsek_id': self.polsek_a.id, 'pj_polres_id': self.polres_a.id})
        self.assertEqual(milik_polres.sudo().pj_polsek_id, self.polsek_a)

    # ── Verifikasi & tingkat ─────────────────────────────────────────────────
    def test_verifikasi(self):
        isu = self.buat_polsek()
        self.assertDitolak(lambda: self.buat_polsek(verifikasi='TERVERIFIKASI'), AccessError)
        self.assertDitolak(isu.action_verifikasi, AccessError)
        self.assertDitolak(lambda: isu.write({'verifikasi': 'TERVERIFIKASI'}), AccessError)
        dari_intel = isu.with_user(self.intel)
        dari_intel.action_verifikasi()
        isu.write({'status_penanganan': 'DITANGANI'})
        self.assertEqual(isu.verifikasi, 'TERVERIFIKASI', 'ubah status tidak membatalkan verifikasi')
        isu.write({'uraian': 'isi baru'})
        self.assertEqual(isu.verifikasi, 'BELUM')
        dari_intel.action_verifikasi()
        isu.write({'area_geojson': self.area_kecil})
        self.assertEqual(isu.verifikasi, 'BELUM')

    def test_tingkat_hanya_dengan_alasan(self):
        isu = self.buat_polsek()
        self.assertDitolak(lambda: isu.write({'tingkat': 'KRISIS'}), UserError)
        wizard = self.env['petapantau.konflik.tingkat.wizard'].with_user(self.u_polsek_a).with_context(
            default_konflik_id=isu.id)
        with Form(wizard) as form:
            form.tingkat_baru = 'MEMANAS'
            form.alasan = 'uji eskalasi'
        form.record.action_simpan()
        terakhir = isu.sudo().riwayat_ids.sorted('id')[-1]
        self.assertEqual((terakhir.tingkat_lama, terakhir.tingkat_baru, terakhir.alasan, terakhir.user_id),
                         ('LATEN', 'MEMANAS', 'uji eskalasi', self.u_polsek_a))

    # ── Jejak data ───────────────────────────────────────────────────────────
    def test_perubahan_area_tercatat(self):
        isu = self.buat_polsek()
        self.assertFalse(isu.sudo().area_riwayat_ids)
        # menyimpan bentuk yang sama (format teks berbeda) bukan perubahan
        isu.write({'area_geojson': json.dumps(json.loads(self.area_a), indent=2)})
        self.assertFalse(isu.sudo().area_riwayat_ids)
        luas_awal = isu.sudo().luas_ha
        isu.write({'area_geojson': self.area_kecil})
        catatan = isu.sudo().area_riwayat_ids
        self.assertEqual(len(catatan), 1)
        self.assertEqual(catatan.user_id, self.u_polsek_a)
        self.assertEqual(json.loads(catatan.area_baru), json.loads(self.area_kecil))
        self.assertAlmostEqual(catatan.luas_lama, luas_awal, places=1)
        self.assertLess(catatan.luas_baru, catatan.luas_lama)
        for user in (self.u_polsek_a, self.intel, self.admin):
            baris = catatan.with_user(user)
            self.assertDitolak(lambda: baris.write({'wilayah_lama': 'x'}), AccessError)
            self.assertDitolak(baris.unlink, AccessError)

    def test_isu_tidak_bisa_dihapus_hanya_diarsipkan(self):
        isu = self.buat_polsek()
        for user in (self.u_polsek_a, self.u_polres_a, self.intel, self.admin):
            self.assertDitolak(isu.with_user(user).unlink)
        self.assertTrue(isu.exists())
        for user in (self.u_polsek_a, self.u_polres_a):
            self.assertDitolak(isu.with_user(user).action_archive, AccessError)
        isu.with_user(self.intel).action_archive()
        self.assertFalse(self.api(self.intel).search([('id', '=', isu.id)]))
        self.assertNotIn(isu.id, [d['id'] for d in self.api(self.intel).get_dashboard_data(
            {'verifikasi': 'SEMUA', 'status': 'SEMUA'})])
        self.assertTrue(isu.sudo().riwayat_ids and isu.sudo().wilayah_ids)
        isu.with_user(self.admin).action_unarchive()
        self.assertTrue(self.api(self.intel).search([('id', '=', isu.id)]))

    # ── Penanganan ───────────────────────────────────────────────────────────
    def _tindakan(self, isu, user, **values):
        data = {'konflik_id': isu.id, 'jenis_id': self.env.ref('petapantau.jenis_tindakan_mediasi').id,
                'name': 'Mediasi uji', 'tenggat': fields.Date.today()}
        data.update(values)
        return self.env['petapantau.konflik_tindakan'].with_user(user).create(data)

    def test_perkembangan_hanya_tambah(self):
        isu = self.buat_polsek()
        berkas = self.env['ir.attachment'].with_user(self.u_polsek_a).create({'name': 'a.txt', 'raw': b'isi'})
        wizard = self.env['petapantau.konflik.perkembangan.wizard'].with_user(self.u_polsek_a).create(
            {'konflik_id': isu.id, 'uraian': 'warga berkumpul', 'attachment_ids': [fields.Command.set(berkas.ids)]})
        wizard.action_simpan()
        catatan = isu.perkembangan_ids
        self.assertEqual((catatan.uraian, catatan.sudo().user_id), ('warga berkumpul', self.u_polsek_a))
        self.assertEqual((berkas.sudo().res_model, berkas.sudo().res_id), (self.Konflik._name, isu.id))
        for user in (self.u_polsek_a, self.intel, self.admin):
            self.assertDitolak(lambda: catatan.with_user(user).write({'uraian': 'x'}), AccessError)
            self.assertDitolak(catatan.with_user(user).unlink, AccessError)
            self.assertDitolak(berkas.with_user(user).unlink)
            self.assertDitolak(lambda: berkas.with_user(user).write({'raw': b'diganti'}))
        self.assertDitolak(lambda: self.env['petapantau.konflik_perkembangan'].with_user(self.u_polsek_a).create(
            {'konflik_id': isu.id, 'uraian': 'jalur langsung'}), AccessError)
        self.assertDitolak(lambda: isu.catat_perkembangan('masa depan', tanggal=fields.Datetime.now() + timedelta(days=1)))
        self.assertDitolak(lambda: isu.with_user(self.u_polres_b).catat_perkembangan('satuan lain'), AccessError)

    def test_lampiran_milik_isu_lain_tidak_bisa_dipindahkan(self):
        isu = self.buat_polsek()
        rahasia = self.api(self.intel).create(self.vals(self.area_b, level_pj='POLRES', pj_polres_id=self.polres_b.id))
        berkas = self.env['ir.attachment'].with_user(self.intel).create(
            {'name': 'r.txt', 'raw': b'rahasia', 'res_model': self.Konflik._name, 'res_id': rahasia.id})
        self.assertDitolak(lambda: isu.catat_perkembangan('curi', attachment_ids=berkas.ids), AccessError)
        self.assertEqual(berkas.sudo().res_id, rahasia.id)

    def test_rencana_aksi(self):
        isu = self.buat_polsek()
        tindakan = self._tindakan(isu, self.u_polsek_a)
        self.assertDitolak(lambda: tindakan.write({'status': 'SELESAI'}), ValidationError)
        self.assertDitolak(lambda: tindakan.write({'tanggal_selesai': fields.Datetime.now()}), AccessError)
        self.assertDitolak(tindakan.unlink, AccessError)
        self.assertDitolak(lambda: isu.write({'tindakan_ids': [fields.Command.delete(tindakan.id)]}), AccessError)
        tindakan.write({'status': 'SELESAI', 'hasil': 'disepakati'})
        self.assertTrue(tindakan.tanggal_selesai)
        self.assertDitolak(lambda: tindakan.write({'hasil': 'diubah'}), AccessError)
        tindakan.with_user(self.intel).write({'status': 'BERJALAN'})
        self.assertFalse(tindakan.sudo().tanggal_selesai)

    def test_rencana_aksi_dibatasi_satuan(self):
        isu = self.buat_polsek()
        lain = self.api(self.intel).create(self.vals(self.area_b, level_pj='POLRES', pj_polres_id=self.polres_b.id))
        self.assertDitolak(lambda: self._tindakan(lain, self.u_polsek_a), AccessError)
        tindakan = self._tindakan(isu, self.u_polsek_a)
        self.assertDitolak(lambda: tindakan.write({'konflik_id': lain.id}), AccessError)
        self.assertDitolak(lambda: tindakan.with_user(self.u_polres_b).write({'name': 'x'}), AccessError)

    def test_isu_terlantar_dan_tindakan_terlambat(self):
        lama = fields.Date.today() - timedelta(days=30)
        krisis = self.buat_polsek(tingkat='KRISIS', tanggal_identifikasi=lama)
        memanas = self.buat_polsek(tingkat='MEMANAS', tanggal_identifikasi=lama)
        laten = self.buat_polsek(tingkat='LATEN', tanggal_identifikasi=lama)
        baru = self.buat_polsek(tingkat='KRISIS')
        semua = krisis | memanas | laten | baru

        def terlantar():
            self.env.invalidate_all()
            return set(self.api(self.u_polsek_a).search([('terlantar', '=', True), ('id', 'in', semua.ids)]).ids)

        self.assertEqual(terlantar(), {krisis.id, memanas.id})
        self.assertEqual({r.id for r in semua if r.terlantar}, {krisis.id, memanas.id})
        # menyunting isian atau menyusun rencana bukan penanganan
        krisis.write({'uraian': 'disunting'})
        tindakan = self._tindakan(krisis, self.u_polsek_a, tenggat=fields.Date.today() - timedelta(days=2))
        self.assertIn(krisis.id, terlantar())
        self.assertEqual((krisis.tindakan_terlambat, tindakan.terlambat), (1, True))
        self.assertIn(krisis, self.api(self.u_polsek_a).search([('ada_tindakan_terlambat', '=', True)]))
        # ambang: Krisis 7 hari, Memanas 14 hari
        waktu = fields.Datetime.now() - timedelta(days=8)
        memanas.catat_perkembangan('8 hari lalu', tanggal=waktu)
        self.assertNotIn(memanas.id, terlantar())
        tindakan.write({'status': 'SELESAI', 'hasil': 'selesai'})
        self.assertNotIn(krisis.id, terlantar())
        self.assertFalse(krisis.tindakan_terlambat)
        data = {d['id']: d for d in self.api(self.u_polsek_a).get_dashboard_data({})}
        self.assertEqual(data[memanas.id]['hari_tanpa_aktivitas'], 8)

    def test_alasan_tidak_terbukti_dan_jejak_verifikasi(self):
        isu = self.buat_polsek()
        dari_intel = isu.with_user(self.intel)
        self.assertDitolak(lambda: dari_intel.write({'verifikasi': 'TIDAK_TERBUKTI'}), UserError)
        self.assertDitolak(isu.action_tidak_terbukti, AccessError)
        self.env['petapantau.konflik.verifikasi.wizard'].with_user(self.intel).create(
            {'konflik_id': isu.id, 'alasan': 'tidak ditemukan di lapangan'}).action_simpan()
        self.env.invalidate_all()
        self.assertEqual((isu.verifikasi, isu.catatan_verifikasi), ('TIDAK_TERBUKTI', 'tidak ditemukan di lapangan'))
        self.assertEqual(isu.sudo().diverifikasi_oleh, self.intel)
        for kolom, nilai in [('catatan_verifikasi', 'x'), ('diverifikasi_oleh', self.u_polsek_a.id),
                             ('terakhir_aktivitas', fields.Datetime.now())]:
            self.assertDitolak(lambda: isu.write({kolom: nilai}), AccessError)
        dari_intel.action_batal_verifikasi()
        self.env.invalidate_all()
        self.assertFalse(isu.sudo().diverifikasi_oleh or isu.sudo().catatan_verifikasi)
        dari_intel.action_verifikasi()
        isu.write({'uraian': 'isi baru'})
        self.assertFalse(isu.sudo().diverifikasi_oleh)

    # ── Kebocoran lewat jalur samping ────────────────────────────────────────
    def test_lampiran_dan_notifikasi_tidak_bocor(self):
        isu = self.buat_polsek()
        lampiran = self.env['ir.attachment'].with_user(self.u_polsek_a).create(
            {'name': 'uji.txt', 'raw': b'rahasia', 'res_model': self.Konflik._name, 'res_id': isu.id})
        for user in (self.u_polres_b, self.u_viewer, self.u_subdit):
            self.env.invalidate_all()
            self.assertDitolak(lambda: self.env['ir.attachment'].with_user(user).browse(lampiran.id).read(['raw']),
                               AccessError)
        tak_berhak = self.u_viewer.partner_id | self.u_polres_b.partner_id
        pesan = isu.message_post(body='isi sensitif', message_type='comment', subtype_xmlid='mail.mt_comment',
                                 partner_ids=(tak_berhak | self.intel.partner_id).ids)
        penerima = {d['id'] for d in isu._notify_get_recipients(pesan, {})}
        self.assertFalse(penerima & set(tak_berhak.ids))
        self.assertIn(self.intel.partner_id.id, penerima)
        self.assertFalse(self.env['mail.notification'].sudo().search(
            [('mail_message_id', '=', pesan.id), ('res_partner_id', 'in', tak_berhak.ids)]))

    def test_filter_dashboard_tidak_dikenal_diabaikan(self):
        self.api(self.intel).get_dashboard_data({'verifikasi': "x'; drop", 'status': '??', 'tingkat': 'zzz'})
