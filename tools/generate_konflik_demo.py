"""Membuat demo/05_konflik.xml: isu potensi konflik REKAAN beserta area poligonnya.

Sengaja hanya memakai kategori netral (tanpa agama, suku, atau politik) dan tanpa nama pihak,
agar data demo tidak menempelkan isu sensitif pada wilayah atau kelompok tertentu.

Jalankan dari folder `server`:
    ../python/python.exe odoo-bin shell -c odoo.conf -d petapantau --no-http < odoo/addons/petapantau/tools/generate_konflik_demo.py

Semua record memakai awalan external ID `demo_konflik_` dan judul berawalan `[DEMO]`.
"""
import json
import math
import os
import random

from odoo.modules.module import get_module_path
from shapely.geometry import shape

KOTA, SLEMAN, BANTUL = 'polresta_yogyakarta', 'polresta_sleman', 'polres_bantul'
TOPIK = {
    'sda': 'sengketa pemanfaatan lahan',
    'ekonomi': 'perselisihan area usaha',
    'distribusi_sda': 'pembagian air irigasi',
    'batas': 'perbedaan klaim batas wilayah',
    'lainnya': 'keberatan atas rencana kegiatan',
}

# (penanggung jawab, kategori, tingkat, verifikasi, penanganan, hari lalu, radius meter, jangkar)
# Jangkar: nama polsek (None = desa pertama Polres), atau (lintang, bujur) untuk lintas wilayah.
ISU = [
    (('POLSEK', KOTA, 'Gondokusuman'),  'ekonomi',        'MEMANAS', 'TERVERIFIKASI', 'DITANGANI', 12,  420, 'Gondokusuman'),
    (('POLSEK', KOTA, 'Gondokusuman'),  'lainnya',        'LATEN',   'BELUM',         'DIPANTAU',   5,  300, 'Gondokusuman'),
    (('POLRES', KOTA, None),            'ekonomi',        'LATEN',   'TERVERIFIKASI', 'DIPANTAU',  40,  600, (-7.8010, 110.3665)),
    (('POLRES', KOTA, None),            'sda',            'KRISIS',  'TERVERIFIKASI', 'DITANGANI', 20,  850, (-7.7680, 110.3720)),
    (('POLRES', SLEMAN, None),          'distribusi_sda', 'MEMANAS', 'BELUM',         'DIPANTAU',   8,  900, (-7.7170, 110.3550)),
    (('POLSEK', SLEMAN, '*'),           'sda',            'LATEN',   'TERVERIFIKASI', 'DIPANTAU',  75,  700, None),
    (('POLRES', BANTUL, None),          'sda',            'MEMANAS', 'TERVERIFIKASI', 'DITANGANI', 28, 1200, (-7.9550, 110.3100)),
    (('POLSEK', BANTUL, '*'),           'distribusi_sda', 'LATEN',   'BELUM',         'DIPANTAU',  15,  650, None),
    (('POLRES', BANTUL, None),          'ekonomi',        'PASCA',   'TERVERIFIKASI', 'SELESAI',  160,  500, (-7.8870, 110.3300)),
    (('POLRES', 'polres_kulon_progo', None),  'batas',    'LATEN',   'TERVERIFIKASI', 'DIPANTAU', 110, 1500, None),
    (('POLRES', 'polres_gunungkidul', None),  'distribusi_sda', 'PASCA', 'TERVERIFIKASI', 'DIPANTAU', 190, 1400, None),
    (('POLDA', None, None),             'batas',          'MEMANAS', 'TERVERIFIKASI', 'DITANGANI', 33, 1900, (-7.8240, 110.4380)),
    (('POLDA', None, None),             'sda',            'KRISIS',  'BELUM',         'DITANGANI',  3, 2200, (-7.6650, 110.4300)),
    (('POLDA', None, None),             'lainnya',        'LATEN',   'TIDAK_TERBUKTI', 'SELESAI',  90,  800, (-7.8600, 110.4000)),
]


def _polygon(lat, lon, radius, rng):
    """Poligon tak beraturan berbentuk bintang (tidak mungkin memotong dirinya sendiri)."""
    count = rng.randint(7, 10)
    coords = []
    for index in range(count):
        angle = 2 * math.pi * (index + rng.uniform(-0.25, 0.25)) / count
        distance = radius * rng.uniform(0.65, 1.25)
        coords.append([round(lon + distance * math.cos(angle) / (111320 * math.cos(math.radians(lat))), 6),
                       round(lat + distance * math.sin(angle) / 110574, 6)])
    coords.append(coords[0])
    return json.dumps({'type': 'Polygon', 'coordinates': [coords]}, separators=(',', ':'))


def _xmlid(record):
    return record.get_external_id()[record.id].split('.', 1)[1]


def main(env):
    rng = random.Random(20261129)
    lines = [
        "<?xml version='1.0' encoding='utf-8'?>",
        '<!--',
        '    DATA DEMO PETA POTENSI KONFLIK - seluruhnya rekaan, bukan kejadian nyata.',
        '    Dibuat oleh tools/generate_konflik_demo.py (jangan diedit manual).',
        '    Penanda: external ID berawalan demo_konflik_ dan judul berawalan [DEMO].',
        '-->',
        '<odoo>',
        '    <data noupdate="1">',
    ]
    for number, (pj, kategori, tingkat, verifikasi, status, days, radius, anchor) in enumerate(ISU, 1):
        level, polres_ref, polsek_name = pj
        polres = env.ref('petapantau.%s' % polres_ref) if polres_ref else env['petapantau.polres']
        polsek = env['petapantau.polsek']
        if level == 'POLSEK':
            domain = [('polres_id', '=', polres.id)]
            if polsek_name != '*':
                domain.append(('name', 'ilike', polsek_name))
            polsek = polsek.search(domain, order='id', limit=1)
            assert polsek, pj

        if isinstance(anchor, tuple):
            lat, lon = anchor
        else:
            if polsek:
                domain = [('kecamatan_id.polsek_id', '=', polsek.id)]
            else:
                domain = [('kecamatan_id.kabupaten_id.polres_id', '=', polres.id)]
            desa = env['petapantau.desa'].search(domain + [('geometry', '!=', False)], order='code', limit=1)
            point = shape(json.loads(desa.geometry)).representative_point()
            lat, lon = point.y, point.x
        area = _polygon(lat, lon, radius, rng)

        # Pastikan area benar-benar mengenai wilkum penanggung jawabnya
        rows, _ha, _outside = env['petapantau.potensi_konflik']._detect_wilayah(area)
        if level == 'POLSEK':
            assert polsek.id in {r['polsek_id'] for r in rows}, (number, pj)
        if level == 'POLRES':
            assert polres.id in {r['polres_id'] for r in rows}, (number, pj)

        lines.append('        <record id="demo_konflik_%02d" model="petapantau.potensi_konflik">' % number)
        lines.append('            <field name="name">[DEMO] Isu rekaan %02d - %s</field>' % (number, TOPIK[kategori]))
        lines.append('            <field name="kategori_id" ref="kategori_konflik_%s"/>' % kategori)
        lines.append('            <field name="tanggal_identifikasi" eval="(DateTime.today() - '
                     'relativedelta(days=%d)).strftime(\'%%Y-%%m-%%d\')"/>' % days)
        lines.append('            <field name="level_pj">%s</field>' % level)
        if level != 'POLDA':
            lines.append('            <field name="pj_polres_id" ref="%s"/>' % polres_ref)
        if polsek:
            lines.append('            <field name="pj_polsek_id" ref="%s"/>' % _xmlid(polsek))
        for field, value in [('tingkat', tingkat), ('verifikasi', verifikasi), ('status_penanganan', status),
                             ('uraian', 'Data demo - uraian rekaan untuk menguji tampilan.'),
                             ('pemicu', 'Data demo - rekaan.'),
                             ('sumber_informasi', 'Data demo - rekaan.'),
                             ('area_geojson', area)]:
            lines.append('            <field name="%s">%s</field>' % (field, value))
        lines.append('        </record>')
        print('HASIL %02d %-6s %-22s desa=%d kec=%d kab=%d' % (
            number, level, (polsek.name or polres.name or 'Polda'), len(rows),
            len({r['kecamatan_id'] for r in rows}), len({r['kabupaten_id'] for r in rows})))
    lines += ['    </data>', '</odoo>', '']

    path = os.path.join(get_module_path('petapantau'), 'demo', '05_konflik.xml')
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(lines))
    print('HASIL', len(ISU), 'isu ditulis ke', path)


main(env)
