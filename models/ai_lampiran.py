"""Menyusun lampiran grafik dan tabel untuk PDF Analisis AI.

Jenis grafik dipilih menurut bentuk data: komposisi sedikit bagian = donat, perbandingan = batang
tegak, tren bulanan = garis, banyak ukuran per wilayah = batang berkelompok, daftar panjang bernama
panjang = batang mendatar. Gambarnya dibuat di ai_grafik.py.

Sumbernya HANYA rekap yang tersimpan bersama analisis (data yang dikirim ke AI), sehingga angkanya
sama dengan yang dianalisis, bukan data terkini, dan tidak berasal dari jawaban AI. Fungsi di sini
murni (tanpa akses database). Hasilnya daftar blok: 'angka', 'donat', 'tegak', 'kelompok', 'garis',
'batang', atau 'tabel'.
Semua teks ditampilkan template lewat t-out (di-escape).
"""

from . import ai_grafik

WARNA_UTAMA = '#8A6410'
MAKS_DONAT = 7       # lebih banyak bagian dari ini sulit dibaca sebagai donat
MAKS_TEGAK = 10      # lebih banyak kategori dari ini: batang mendatar
MAKS_KELOMPOK = 8
KARTU_PER_BARIS = 3
# Warna mengikuti legenda dashboard
WARNA_LABEL = {
    'PROSES': '#F26A00', 'Proses': '#F26A00', 'AKTIF': '#2E7D32', 'NON AKTIF': '#78909C',
    'Belum': '#B00020', 'Tidak Perlu': '#78909C', '(tidak diisi)': '#BDB5A8',
    'Siap': '#2E7D32', 'Sudah Dibina': '#2E7D32', 'Selesai': '#2E7D32', 'SELESAI': '#2E7D32',
    'Sebagian': '#F26A00', 'Perlu Diulang': '#F26A00', 'Memanas': '#F26A00',
    'Belum Disusun': '#B00020', 'Belum Pernah': '#B00020', 'Krisis': '#B00020',
    'Laten': '#F2B200', 'Pascakonflik': '#607D8B', 'Tidak Terlibat': '#78909C',
}
BULAN = ('Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des')


def _angka(nilai):
    return nilai if isinstance(nilai, (int, float)) and not isinstance(nilai, bool) else 0


def _daftar(nilai):
    return [x for x in nilai if isinstance(x, dict)] if isinstance(nilai, list) else []


def _teks(nilai):
    return '-' if nilai in (None, '', [], {}) else str(nilai)


def kartu(judul, pasangan):
    isi = [{'label': label, 'nilai': _teks(nilai)} for label, nilai in pasangan if nilai is not None]
    if not isi:
        return None
    # baris berisi tiga kotak; baris terakhir dilengkapi sel kosong agar lebarnya tetap sama
    grup = [isi[i:i + KARTU_PER_BARIS] for i in range(0, len(isi), KARTU_PER_BARIS)]
    grup[-1] = grup[-1] + [None] * (KARTU_PER_BARIS - len(grup[-1]))
    return {'jenis': 'angka', 'judul': judul, 'isi': isi, 'grup': grup}


def _pasangan(rows, label='nama', nilai='jumlah'):
    return [(_teks(r.get(label)), _angka(r.get(nilai))) for r in _daftar(rows)]


def _blok(jenis, judul, isi, **lain):
    return {'jenis': jenis, 'judul': judul, 'isi': [{'label': l, 'nilai': n} for l, n in isi], **lain}


def batang(judul, rows, label='nama', nilai='jumlah'):
    """Batang mendatar (HTML): untuk daftar panjang dengan nama panjang."""
    isi = _pasangan(rows, label, nilai)
    tertinggi = max((n for _l, n in isi), default=0)
    if not tertinggi:
        return None
    return {'jenis': 'batang', 'judul': judul, 'isi': [{
        'label': teks, 'nilai': n, 'warna': WARNA_LABEL.get(teks, WARNA_UTAMA),
        'persen': max(round(n * 100 / tertinggi, 1), 1) if n else 0,
    } for teks, n in isi]}


def donat(judul, rows):
    isi = [(l, n) for l, n in _pasangan(rows) if n > 0]
    if not isi:
        return None
    if len(isi) > MAKS_DONAT:
        return batang(judul, rows)
    sisa = list(ai_grafik.PALET)
    potongan = []
    for nama, n in isi:
        warna = WARNA_LABEL.get(nama)
        if not warna:
            warna = sisa.pop(0) if sisa else '#BDB5A8'
        potongan.append((nama, n, warna))
    return _blok('donat', judul, isi, gambar=ai_grafik.donat(potongan))


def tegak(judul, rows):
    isi = _pasangan(rows)
    if not any(n for _l, n in isi):
        return None
    if len(isi) > MAKS_TEGAK:
        return batang(judul, rows)
    return _blok('tegak', judul, isi, gambar=ai_grafik.batang_tegak(
        [l for l, _n in isi], [('', WARNA_UTAMA, [n for _l, n in isi])],
        warna_satuan=[WARNA_LABEL.get(l, WARNA_UTAMA) for l, _n in isi]))


def kelompok(judul, kategori, seri):
    """seri: [(nama, [nilai sejajar kategori])]. Tanpa gambar bila terlalu banyak (tabelnya tetap ada)."""
    if not kategori or len(kategori) > MAKS_KELOMPOK or not any(n for _nm, nilai in seri for n in nilai):
        return None
    berwarna = [(nama, ai_grafik.PALET[i % len(ai_grafik.PALET)], nilai) for i, (nama, nilai) in enumerate(seri)]
    return {'jenis': 'kelompok', 'judul': judul,
            'isi': [{'label': k, 'nilai': [nilai[i] for _nm, nilai in seri]} for i, k in enumerate(kategori)],
            'gambar': ai_grafik.batang_tegak([_teks(k) for k in kategori], berwarna)}


def _runtun(judul, isi):
    """isi: [(label pendek, nilai)] berurutan waktu. Garis butuh minimal tiga titik."""
    if not any(n for _l, n in isi):
        return None
    if len(isi) < 3:
        return _blok('tegak', judul, isi, gambar=ai_grafik.batang_tegak(
            [l for l, _n in isi], [('', WARNA_UTAMA, [n for _l, n in isi])]))
    return _blok('garis', judul, isi, gambar=ai_grafik.garis([l for l, _n in isi], [n for _l, n in isi]))


def per_bulan(judul, rows):
    """Bulan tanpa data di tengah rentang tetap digambar (0), agar tren tidak tampak berkelanjutan."""
    jumlah = {}
    for r in _daftar(rows):
        bagian = str(r.get('bulan', '')).split('-')
        if len(bagian) == 2 and all(b.isdigit() for b in bagian) and len(bagian[0]) == 4 \
                and 1 <= int(bagian[1]) <= 12:
            jumlah[int(bagian[0]) * 12 + int(bagian[1]) - 1] = _angka(r.get('jumlah'))
    if not jumlah:
        return None
    awal = max(min(jumlah), max(jumlah) - 23)    # paling banyak 24 bulan terakhir
    return _runtun(judul, [('%s %02d' % (BULAN[n % 12], (n // 12) % 100), jumlah.get(n, 0))
                           for n in range(awal, max(jumlah) + 1)])


def _jam(rows):
    # '00.00-03.59' -> '00-03'
    return [('-'.join(p[:2] for p in str(r.get('jam', '')).split('-')), _angka(r.get('jumlah')))
            for r in _daftar(rows)]


def per_jam(judul, rows):
    isi = _jam(rows)
    if not any(n for _l, n in isi):
        return None
    return _blok('tegak', judul, isi, gambar=ai_grafik.batang_tegak(
        [l for l, _n in isi], [('', WARNA_UTAMA, [n for _l, n in isi])]))


def tabel(judul, kepala, baris, kiri=1):
    """kiri: banyak kolom pertama yang rata kiri; sisanya di tengah."""
    if not baris:
        return None
    return {'jenis': 'tabel', 'judul': judul, 'kepala': kepala, 'kiri': kiri,
            'baris': [[_teks(sel) for sel in satu] for satu in baris]}


def tabel_silang(judul, nama_kolom, rows, kunci_nama, kunci_rincian, urutan=()):
    """Baris wilayah/butir dengan rincian {status: jumlah} dijadikan kolom."""
    rows = _daftar(rows)
    ada = []
    for r in rows:
        ada += [k for k in (r.get(kunci_rincian) or {}) if k not in ada]
    kolom_status = [k for k in urutan if k in ada] + [k for k in ada if k not in urutan]
    baris = [[r.get(kunci_nama)] + [(r.get(kunci_rincian) or {}).get(k, 0) for k in kolom_status]
             + [sum(_angka(v) for v in (r.get(kunci_rincian) or {}).values())] for r in rows]
    return tabel(judul, [nama_kolom] + kolom_status + ['Total'], baris)


# ── Per peta ─────────────────────────────────────────────────────────────────
def _wilayah(data):
    return str(data.get('tingkat_wilayah') or 'wilayah').capitalize()


def _kriminal(data, nama):
    return [
        kartu('Angka Utama', [('Total kasus', data.get('total_kasus'))]),
        donat('Status perkara', data.get('per_status')),
        donat('Kategori', data.get('per_kategori')),
        batang('Sub kategori', data.get('per_sub_kategori')),
        donat('Jenis TKP', data.get('per_jenis_tkp')),
        tegak('Per %s' % _wilayah(data), data.get('per_wilayah')),
        per_bulan('Tren per bulan', data.get('per_bulan')),
        per_jam('Menurut jam kejadian (WIB)', data.get('per_rentang_jam_wib')),
    ]


def _kejadian(data, nama):    # bencana dan lalu lintas
    return [
        kartu('Angka Utama', [('Total kejadian', data.get('total_kejadian'))]),
        donat('Status', data.get('per_status')),
        donat('Kategori', data.get('per_kategori')),
        donat('Jenis jalan', data.get('per_jenis_jalan')),
        tegak('Per %s' % _wilayah(data), data.get('per_wilayah')),
        per_bulan('Tren per bulan', data.get('per_bulan')),
        per_jam('Menurut jam kejadian (WIB)', data.get('per_rentang_jam_wib')),
    ]


def _patroli(data, nama):
    pembanding = data.get('pembanding_kriminalitas_periode_sama') or {}
    patroli_wilayah = {r.get('nama'): _angka(r.get('jumlah')) for r in _daftar(data.get('patroli_per_wilayah'))}
    krim_wilayah = {r.get('nama'): _angka(r.get('jumlah')) for r in _daftar(pembanding.get('per_wilayah'))}
    gabung = sorted(set(patroli_wilayah) | set(krim_wilayah),
                    key=lambda n: (-krim_wilayah.get(n, 0), str(n)))
    return [
        kartu('Angka Utama', [('Kegiatan patroli', data.get('total_kegiatan_patroli')),
                              ('Titik lokasi', data.get('total_titik_lokasi')),
                              ('Keterlibatan personel', data.get('total_keterlibatan_personel')),
                              ('Kasus kriminal periode sama', pembanding.get('total_kasus'))]),
        donat('Status patroli', data.get('per_status')),
        donat('Per Polres', data.get('per_polres')),
        tegak('Patroli per %s' % _wilayah(data), data.get('patroli_per_wilayah')),
        kelompok('Patroli dibanding kriminalitas', gabung,
                 [('Patroli', [patroli_wilayah.get(n, 0) for n in gabung]),
                  ('Kasus kriminal', [krim_wilayah.get(n, 0) for n in gabung])]) if pembanding else None,
        tabel('Patroli dibanding kriminalitas', [_wilayah(data), 'Patroli', 'Kasus kriminal'],
              [[n, patroli_wilayah.get(n, 0), krim_wilayah.get(n, 0)] for n in gabung]) if pembanding else None,
        per_bulan('Tren patroli per bulan', data.get('per_bulan')),
        _banding_jam(data.get('per_rentang_jam_wib'), pembanding.get('per_rentang_jam_wib')),
    ]


def _banding_jam(patroli, kriminal):
    patroli, kriminal = _jam(patroli), _jam(kriminal)
    if not kriminal:
        return _blok('tegak', 'Patroli menurut jam mulai (WIB)', patroli, gambar=ai_grafik.batang_tegak(
            [l for l, _n in patroli], [('', WARNA_UTAMA, [n for _l, n in patroli])])) \
            if any(n for _l, n in patroli) else None
    jam_krim = dict(kriminal)
    return kelompok('Patroli dan kriminalitas menurut jam (WIB)', [l for l, _n in patroli],
                    [('Patroli (jam mulai)', [n for _l, n in patroli]),
                     ('Kasus kriminal', [jam_krim.get(l, 0) for l, _n in patroli])])


def _lokasi(data, nama):
    return [
        kartu('Angka Utama', [('Total lokasi', data.get('total_lokasi'))]),
        donat('Kategori', data.get('per_kategori')),
        donat('Status', data.get('per_status')),
        tegak('Per %s' % _wilayah(data), data.get('per_wilayah')),
    ]


def _umum(data, nama):
    modul = [(label, data.get(kunci)) for kunci, label in [
        ('kriminalitas', 'Kriminalitas'), ('bencana', 'Bencana'), ('lalu_lintas', 'Lalu Lintas'),
        ('patroli_30_hari_terakhir', 'Patroli (30 hari)')] if isinstance(data.get(kunci), dict)]
    per_modul = [{r.get('nama'): _angka(r.get('jumlah')) for r in _daftar(isi.get('per_kabupaten'))}
                 for _l, isi in modul]
    kabupaten = sorted(set().union(*per_modul), key=str) if per_modul else []
    return [
        kartu('Angka Utama (tahun data %s)' % _teks(data.get('tahun_data')),
              [(label, isi.get('total')) for label, isi in modul]),
        tabel('Rekap per wilayah', ['Wilayah'] + [label for label, _i in modul],
              [[k] + [m.get(k, 0) for m in per_modul] for k in kabupaten]),
        kelompok('Perbandingan antarwilayah', kabupaten,
                 [(label, [m.get(k, 0) for k in kabupaten]) for (label, _i), m in zip(modul, per_modul)]),
    ] + [donat('Sebaran %s' % label.lower(), isi.get('per_kabupaten')) for label, isi in modul]


def _konflik(data, nama):
    return [
        kartu('Angka Utama', [('Total isu', data.get('total_isu')), ('Isu terlantar', data.get('isu_terlantar')),
                              ('Isu dengan tindakan lewat tenggat', data.get('isu_dengan_tindakan_lewat_tenggat'))]),
        donat('Tingkat eskalasi', data.get('per_tingkat_eskalasi')),
        donat('Status verifikasi', data.get('per_verifikasi')),
        donat('Status penanganan', data.get('per_status_penanganan')),
        batang('Kategori', data.get('per_kategori')),
        tabel_silang('Isu per %s dan tingkat' % _wilayah(data), _wilayah(data), data.get('per_wilayah'),
                     'nama', 'per_tingkat', ('Krisis', 'Memanas', 'Laten', 'Pascakonflik')),
        tabel('Rencana aksi', ['Jenis tindakan', 'Status', 'Jumlah'],
              [[r.get('jenis'), r.get('status'), r.get('jumlah')]
               for r in _daftar(data.get('rencana_aksi_per_jenis_dan_status'))]),
    ]


def _wisata(data, nama):
    agenda = data.get('agenda') if isinstance(data.get('agenda'), dict) else {}
    baris = []
    for r in _daftar(data.get('rincian_destinasi')):
        sekitar = r.get('sekitar') or {}
        baris.append([nama(r.get('kode')), r.get('jenis'), r.get('penanggung_jawab'), r.get('kesiapan'),
                      r.get('butir_selesai'), sekitar.get('kriminalitas'), sekitar.get('kecelakaan_lalu_lintas'),
                      sekitar.get('bencana'), sekitar.get('titik_patroli')])
    return [
        kartu('Angka Utama', [('Destinasi', data.get('total_destinasi')),
                              ('Kejadian di sekitar', data.get('total_kejadian_unik_di_sekitar')),
                              ('Jenis agenda', agenda.get('jenis')),
                              ('Pelaksanaan agenda', '%s s/d %s' % (agenda['mulai'], agenda['selesai'])
                               if agenda.get('mulai') else None),
                              ('Hari menuju agenda', agenda.get('hari_menuju_mulai'))]),
        donat('Kesiapan destinasi', data.get('per_kesiapan')),
        donat('Per jenis destinasi', data.get('per_jenis_destinasi')),
        tegak('Per penanggung jawab', data.get('per_penanggung_jawab')),
        tabel_silang('Daftar periksa kesiapan (jumlah destinasi)', 'Butir periksa', data.get('daftar_periksa'),
                     'butir', 'per_status', ('Selesai', 'Proses', 'Belum', 'Tidak Perlu')),
        tabel('Rincian per destinasi',
              ['Destinasi', 'Jenis', 'Penanggung jawab', 'Kesiapan', 'Butir selesai', 'Kriminal', 'Lalin',
               'Bencana', 'Titik patroli'], baris, kiri=3),
    ]


def _pendidikan(data, nama):
    kegiatan = data.get('kegiatan_12_bulan') or {}
    baris = []
    for r in _daftar(data.get('rincian_sekolah')):
        sekitar = r.get('kejadian_sekitar') if isinstance(r.get('kejadian_sekitar'), dict) else {}
        baris.append([nama(r.get('kode')), r.get('jenis'), r.get('kecamatan'), r.get('status'),
                      r.get('hari_sejak_kegiatan_terakhir'), r.get('topik_terakhir'),
                      (sekitar.get('kriminalitas') or {}).get('jumlah'),
                      (sekitar.get('lalu_lintas') or {}).get('jumlah')])
    return [
        kartu('Angka Utama', [('Sekolah dan kampus', data.get('total_sekolah_dan_kampus')),
                              ('Kegiatan 12 bulan', kegiatan.get('total')),
                              ('Peserta 12 bulan', kegiatan.get('total_peserta'))]),
        donat('Status pembinaan', data.get('per_status')),
        donat('Kegiatan per topik (12 bulan)', kegiatan.get('per_topik')),
        batang('Kegiatan per satuan pelaksana (12 bulan)', kegiatan.get('per_satuan_pelaksana')),
        per_bulan('Kegiatan per bulan', kegiatan.get('per_bulan')),
        tabel_silang('Sekolah dan kampus per %s' % _wilayah(data), _wilayah(data), data.get('per_wilayah'),
                     'nama', 'per_status', ('Belum Pernah', 'Perlu Diulang', 'Sudah Dibina')),
        tabel('Rincian per sekolah dan kampus',
              ['Sekolah / Kampus', 'Jenis', 'Kecamatan', 'Status', 'Hari sejak terakhir', 'Topik terakhir',
               'Kriminal sekitar', 'Lalin sekitar'], baris, kiri=3),
    ]


PENYUSUN = {
    'umum': _umum, 'kriminal': _kriminal, 'bencana': _kejadian, 'lalin': _kejadian, 'patroli': _patroli,
    'lokasi': _lokasi, 'konflik': _konflik, 'wisata': _wisata, 'pendidikan': _pendidikan,
}


def susun_lampiran(mode, data, alias=None):
    """Daftar blok lampiran. `alias` memetakan kode (DTW-01/SKL-01) ke nama; tanpa itu kode dipakai."""
    alias = alias or {}
    penyusun = PENYUSUN.get(mode)
    if not penyusun or not isinstance(data, dict):
        return []
    return [blok for blok in penyusun(data, lambda kode: alias.get(kode, kode)) if blok]


def susun_baris(blok_blok):
    """Untuk template: donat yang berurutan disandingkan (dua per baris), blok lain sendiri."""
    baris, i = [], 0
    while i < len(blok_blok):
        if blok_blok[i]['jenis'] == 'donat':
            pasangan = blok_blok[i:i + 2]
            if len(pasangan) == 2 and pasangan[1]['jenis'] != 'donat':
                pasangan = pasangan[:1]
            baris.append({'donat': pasangan + [None] * (2 - len(pasangan))})
            i += len(pasangan)
        else:
            baris.append({'blok': blok_blok[i]})
            i += 1
    return baris
