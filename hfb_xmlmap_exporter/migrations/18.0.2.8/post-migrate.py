# -*- coding: utf-8 -*-
"""
Migracja 18.0.2.8: nazwa raportu „Faktura XML-KSeF” we wszystkich językach (#2).

Wersje do 2.1 zapisywały przy podglądzie nazwę raportu „KSeF-<numer>” w języku użytkownika;
aktualizacja z XML przywracała tylko en_US.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
	if not version:
		return
	env = api.Environment(cr, SUPERUSER_ID, {})
	env["account.move"]._ksef_przywroc_nazwe_raportu()
