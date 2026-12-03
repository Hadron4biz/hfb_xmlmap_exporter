# -*- coding: utf-8 -*-
"""
Migracja 20.0.2.9: nazwa pliku przy Drukuj (print_report_name) we wszystkich językach (#14).

Do 2.8 print_report_name był tekstem „Faktura KSeF-XML” (błąd przy Drukuj); XML poprawia tylko en_US.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
	if not version:
		return
	env = api.Environment(cr, SUPERUSER_ID, {})
	env["account.move"]._ksef_przywroc_nazwe_raportu()
