import logging

import requests

from odoo import fields, models
from odoo.exceptions import AccessError, UserError

from .ai_analisis import GEMINI_BASE, ICP_KEY, ICP_KONFLIK, ICP_MODEL, MODEL_BAWAAN

_logger = logging.getLogger(__name__)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    petapantau_gemini_api_key = fields.Char(string='Gemini API Key', config_parameter=ICP_KEY)
    petapantau_gemini_model = fields.Char(string='Model Gemini', config_parameter=ICP_MODEL,
                                          default=MODEL_BAWAAN)
    petapantau_ai_sertakan_konflik = fields.Boolean(string='Izinkan analisis Potensi Konflik',
                                                    config_parameter=ICP_KONFLIK)
    petapantau_sidebar_image = fields.Image(related='company_id.petapantau_sidebar_image', readonly=False)

    def action_test_petapantau_gemini(self):
        """Memeriksa API Key dan nama model. Tidak ada data dashboard yang dikirim."""
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Hanya administrator sistem yang boleh menguji koneksi.')
        api_key = (self.petapantau_gemini_api_key or '').strip()
        if not api_key:
            raise UserError('Isi Gemini API Key terlebih dahulu.')
        model = (self.petapantau_gemini_model or MODEL_BAWAAN).strip()
        try:
            response = requests.get('%s/%s' % (GEMINI_BASE, requests.utils.quote(model, safe='')),
                                    headers={'x-goog-api-key': api_key}, timeout=15)
            response.raise_for_status()
        except requests.exceptions.RequestException as error:
            detail = str(error).replace(api_key, '***')
            _logger.warning('PetaPantau: tes Gemini gagal: %s', detail)
            raise UserError('Gagal terhubung ke Gemini. Periksa API Key dan nama model.\n\n%s' % detail) from None
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': 'Berhasil', 'message': 'API Key diterima dan model %s tersedia.' % model,
                       'type': 'success', 'sticky': False},
        }
