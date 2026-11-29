"""Perhitungan geometri area potensi konflik (tanpa ketergantungan pada ORM).

Koordinat GeoJSON (bujur, lintang) diskalakan ke meter dengan pendekatan equirectangular di
lintang DIY. Cukup teliti untuk wilayah seukuran provinsi; luas yang dihasilkan adalah
perkiraan dari gambar, bukan hasil ukur.
"""
import json
import math

from shapely.affinity import scale
from shapely.geometry import shape
from shapely.validation import explain_validity

METER_PER_DEGREE_LAT = 110574.0
METER_PER_DEGREE_LNG = 111320.0 * math.cos(math.radians(-7.8))
MAX_VERTICES = 5000

# Irisan desa yang sangat tipis (garis gambar menyerempet batas) tidak dicatat.
# Sebuah desa dicatat bila:
#   - memuat >= MAJOR_AREA_SHARE dari area konflik (area kecil tetap punya wilayah), atau
#   - irisannya >= MIN_OVERLAP_HA dan >= MINOR_SHARE dari area konflik atau dari luas desa.
# Desa dengan irisan terbesar selalu dicatat.
MAJOR_AREA_SHARE = 0.05
MIN_OVERLAP_HA = 0.5
MINOR_SHARE = 0.01


class AreaError(ValueError):
    """Area tidak dapat dipakai; pesannya ditampilkan kepada pengguna."""


def to_meter(geometry):
    return scale(geometry, xfact=METER_PER_DEGREE_LNG, yfact=METER_PER_DEGREE_LAT, origin=(0, 0))


def parse_area(text):
    """GeoJSON Polygon/MultiPolygon (derajat) -> geometri shapely dalam meter, tervalidasi."""
    try:
        data = json.loads(text)
        if data.get('type') not in ('Polygon', 'MultiPolygon'):
            raise AreaError('Area harus berupa poligon.')
        geometry = shape(data)
    except AreaError:
        raise
    except Exception as error:
        raise AreaError('Data area tidak dapat dibaca.') from error

    if geometry.is_empty:
        raise AreaError('Area masih kosong.')
    polygons = geometry.geoms if geometry.geom_type == 'MultiPolygon' else [geometry]
    vertices = sum(len(p.exterior.coords) + sum(len(r.coords) for r in p.interiors) for p in polygons)
    if vertices > MAX_VERTICES:
        raise AreaError('Titik sudut area terlalu banyak (maksimal %d).' % MAX_VERTICES)
    min_x, min_y, max_x, max_y = geometry.bounds
    if not (-180 <= min_x <= max_x <= 180 and -90 <= min_y <= max_y <= 90):
        raise AreaError('Koordinat area di luar jangkauan.')
    if not geometry.is_valid:
        reason = explain_validity(geometry)
        if 'Self-intersection' in reason:
            raise AreaError('Garis area saling memotong. Perbaiki bentuk areanya.')
        raise AreaError('Bentuk area tidak valid: area yang terpisah tidak boleh saling bertumpuk.')

    metric = to_meter(geometry)
    if metric.area < 1:
        raise AreaError('Area terlalu kecil.')
    return metric


def intersect_regions(area, regions):
    """Irisan area (meter) dengan daftar (kunci, geometri meter).

    Mengembalikan (hasil, luas_di_dalam_wilayah_m2). `hasil` berisi dict per wilayah yang
    lolos ambang, terurut dari irisan terbesar. Luas di dalam wilayah dihitung dari semua
    irisan, termasuk yang tidak dicatat.
    """
    found, inside = [], 0.0
    min_x, min_y, max_x, max_y = area.bounds
    for key, region in regions:
        x0, y0, x1, y1 = region.bounds
        if x1 < min_x or x0 > max_x or y1 < min_y or y0 > max_y or not area.intersects(region):
            continue
        overlap = area.intersection(region).area
        if overlap <= 1:          # sekadar bersinggungan di garis batas
            continue
        inside += overlap
        found.append({
            'key': key,
            'luas_ha': overlap / 10000.0,
            'share_area': overlap / area.area,
            'share_region': overlap / region.area,
        })

    found.sort(key=lambda item: item['luas_ha'], reverse=True)
    result = [
        item for index, item in enumerate(found)
        if index == 0
        or item['share_area'] >= MAJOR_AREA_SHARE
        or (item['luas_ha'] >= MIN_OVERLAP_HA
            and (item['share_area'] >= MINOR_SHARE or item['share_region'] >= MINOR_SHARE))
    ]
    return result, inside
