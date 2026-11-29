"""Tes hak akses dan aturan data Potensi Konflik.

Tidak bergantung pada data demo: akun uji dibuat sendiri, data wilayah memakai data modul.
Setiap tes berjalan dalam transaksi yang dibatalkan.

Jalankan dari folder `server`:
    ../python/python.exe odoo-bin -c odoo.conf -d <database> -u petapantau \
        --test-enable --test-tags /petapantau --stop-after-init --http-port=8099
"""
import json

from shapely.geometry import box, mapping, shape

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

from ..models.konflik_geo import AreaError

DITOLAK = (AccessError, UserError, ValidationError)
MODEL_TURUNAN = ('petapantau.konflik_wilayah', 'petapantau.konflik_riwayat', 'petapantau.konflik_area_riwayat')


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
