# -*- coding: utf-8 -*-
"""
Migracja 19.0.2.37: provider_model z _provider_model_map() (#27).

W 2.36 providery Latarni KSeF miały puste provider_model, gdy metodę _compute_provider_model nadpisywał moduł
korzystający z mapy typów (np. hfb_xet_products) - pole „Konfiguracja” w formularzu providera było nieaktywne.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
	if not version:
		return
	env = api.Environment(cr, SUPERUSER_ID, {})
	env["communication.provider"]._recompute_provider_model()
