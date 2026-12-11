# -*- coding: utf-8 -*-
"""
Migracja 19.0.2.38: środowisko przebiegów Latarni KSeF (lat_environment) dla przebiegów sprzed 2.38 (#27).

Stan KSeF liczy się z przebiegów tego samego środowiska - po zmianie środowiska konfiguracji przebieg
poprzedniego środowiska nie może potwierdzać dostępności.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
	"""2.45: monitor offline KSeF domyślnie włączony - także na instalacjach sprzed 2.45 (cron jest noupdate)."""
	if not version:
		return
	env = api.Environment(cr, SUPERUSER_ID, {})
	cron = env.ref("hfb_xmlmap_exporter.ir_cron_ksef_offline_monitor", raise_if_not_found=False)
	if cron and not cron.active:
		cron.active = True
