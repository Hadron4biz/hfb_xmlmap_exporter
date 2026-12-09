# -*- coding: utf-8 -*-
"""20.0.2.30: podpis aplikacji w XML FA(3) (Naglowek/SystemInfo) – „Odoo XET Base” zamiast „Aplikacja Podatnika Odoo"."""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
	env = api.Environment(cr, SUPERUSER_ID, {})
	wezly = env["xml.export.node"]._xet_aktualizuj_podpis_systeminfo()
	_logger.info("[XET] Podpis SystemInfo zmieniony na „Odoo XET Base” w węzłach szablonów: %s", len(wezly))
