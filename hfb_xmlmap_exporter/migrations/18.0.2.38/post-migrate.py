# -*- coding: utf-8 -*-
"""
Migracja 18.0.2.38: środowisko przebiegów Latarni KSeF (lat_environment) dla przebiegów sprzed 2.38 (#27).

Stan KSeF liczy się z przebiegów tego samego środowiska - po zmianie środowiska konfiguracji przebieg
poprzedniego środowiska nie może potwierdzać dostępności.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
	if not version:
		return
	env = api.Environment(cr, SUPERUSER_ID, {})
	env["communication.log"]._lat_uzupelnij_srodowisko()
