# -*- coding: utf-8 -*-
"""
Migracja 20.0.2.67: token KSeF (#30).

Typ autoryzacji „Token JET API” (jet_token) był zaślepką – zastępuje go „Token KSeF” (ksef_token). Kolumny dawnych
pól jet_api_key / jet_api_token zostają w bazie bez użycia (Odoo nie usuwa kolumn); token trzeba wpisać na nowo.
"""


def migrate(cr, version):
	if not version:
		return
	cr.execute("UPDATE communication_provider_ksef SET auth_type = 'ksef_token' WHERE auth_type = 'jet_token'")
