# -*- coding: utf-8 -*-
# vim: tabstop=4 softtabstop=0 shiftwidth=4 smarttab expandtab fileformat=unix
#################################################################################
#
# Odoo, Open ERP Source Management Solution
# Copyright (C) 2014-2027 Hadron for Business sp. z o.o. (http://hadronforbusiness.com)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
#################################################################################
# UWAGA / NOTICE:
# "XET" oraz nazwa "Hadron for Business" są zastrzeżonymi znakami towarowymi
# "XET" and "Hadron for Business" are trademarks of Hadron for Business sp. z o.o.
#
# Sam kod jest objęty licencją AGPLv3, ale koncepcje, pomysły i rozwiązania
# biznesowe w nim zawarte nie są objęte tą licencją i pozostają własnością
# autora.
# The code is licensed under AGPLv3, but the concepts, ideas and business
# solutions contained herein are not covered by this license and remain the
# property of the author.
#################################################################################
{
    "name": "XET Base – KSeF 2.0, XML i EDI dla Odoo 18",
    "summary": "KSeF 2.0 dla Odoo 18: wysyłka i import FA(3), UPO, kody QR OFFLINE i CERTYFIKAT, tryby offline24, offline, awaryjny i awaria całkowita z Latarnią KSeF.",
    "version": "18.0.2.119",
    "license": "AGPL-3",
    "author": "Hadron for Business, Andrzej Wiśniewski",
    'category': 'Accounting/Invoicing',
    "website": "https://ksef.odoo.com",
	"depends": [
		"base",
		"mail",
		"sale",
		"account",
	],
	"data": [
		# --- security zawsze pierwsze ---
		"security/security.xml",
		"security/ir.model.access.csv",

		# --- widoki modeli, które tworzą modele ---
		"views/xml_node_views.xml",
		"views/xml_template_views.xml",
		"views/actions.xml",

		# --- modyfikacja formularza faktury
		"views/account_move_view.xml",

        # --- Timeline na fakturze
        "views/ksef_timeline.xml",

		# --- Wizard's ---
		"wizard/template_name_wizard_views.xml",
		"wizard/wizard_xsd_upload_views.xml",
		"wizard/wizard_template_import_json.xml",

		# --- dane, które odwołują się do modeli ---
		"views/xml_types_views.xml",

		# --- a po nich widoki modeli ---
		"views/communication_log_views.xml",
		"views/communication_provider_views.xml",
		"views/communication_provider_localdir_views.xml",
		"views/communication_provider_ksef_views.xml",
		"views/ksef_korekta_ustawienia_views.xml",
		'views/xml_xsd_import_wizard_views.xml',

		# --- menu dla wszystkich operacji ---
		"views/menu.xml",
        "views/communication_provider_localdir_menu.xml",
        "views/communication_provider_ksef_menu.xml",
		"views/communication_provider_ksef_latarnia_views.xml",
		"views/ksef_dzien_wolny_views.xml",
		"wizard/wizard_template_import_json_menu.xml",

		# --- addons
		"views/upo_pdf_templates.xml",
		"views/report_invoice_ksef_qr.xml",
		"views/cron.xml",
		"wizard/ksef_certificate_import_wizard_view.xml",
		"wizard/ksef_offline_wizard_view.xml",
		"wizard/ksef_wysylka_wizard_view.xml",
		"wizard/ksef_token_odnow_wizard_view.xml",
		"wizard/ksef_korekta_wizard_view.xml",
		"wizard/ksef_odtworzenie_sprzedazy_wizard_view.xml",
		"views/ksef_faktury_views.xml",
		"views/ksef_biala_lista_views.xml",
		"views/ksef_gtu_views.xml",

		# --- Wygląd faktury na podstawie XML z KSeF
		"reports/ksef_invoice_report.xml",

		# --- przykładowa konfiguracja ---		
		#"data/communication_provider_data.xml",
		"views/ksef_gtu_data.xml",
		"data/ksef_api_limity_data.xml",

	],
	'assets': {
        'web.assets_backend': [
            'hfb_xmlmap_exporter/static/src/css/ksef_timeline.css',
            'hfb_xmlmap_exporter/static/src/scss/ksef_latarnia.scss',
            'hfb_xmlmap_exporter/static/src/scss/hfb_pomoc.scss',
        ],
	},
	'images': [
		'static/description/Banner.png',
		'hfb_xmlmap_exporter/static/description/icon.png',
	],
	'icon': '/hfb_xmlmap_exporter/static/description/icon.png',
	"application": True,
	"installable": True,
	"post_init_hook": "post_init_hook",
}
#EoF
