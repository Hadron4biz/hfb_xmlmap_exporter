# -*- coding: utf-8 -*-
"""
Migracja 18.0.2.15: komunikat KSeF na fakturach odrzuconych przed 18.0.2.15 (#20).

Do poprzedniej wersji komunikat faktury przy błędzie pokazywał dane sesji (np. „Status Sesji: 445”),
a przyczyna odrzucenia (np. duplikat faktury) była tylko w logu komunikacji.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
	if not version:
		return
	env = api.Environment(cr, SUPERUSER_ID, {})
	env["account.move"]._ksef_przelicz_komunikaty_bledow()
