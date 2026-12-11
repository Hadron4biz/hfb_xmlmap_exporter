# -*- coding: utf-8 -*-
#################################################################################
# Copyright (C) 2026 Hadron for Business sp. z o.o.
# License AGPLv3 - see LICENSE file for details
#################################################################################
# UWAGA / NOTICE: Znaki towarowe i koncepcje - patrz NOTICE
#################################################################################
"""
Korekta KSeF: nota techniczna i dzienniki (#24).

Korekta KSeF powstaje kreatorem Odoo „Odwróć i utwórz nową”: pełna nota kredytowa odwracająca
fakturę korygowaną (nota techniczna - nie idzie do KSeF) + nowa faktura (korekta KSeF).

- ksef_nota_techniczna: znacznik noty technicznej,
- Ustawienia → Fakturowanie → XET Base: ukrycie not technicznych na listach faktur i not
  kredytowych (domyślnie włączone), dziennik korekt KSeF i dziennik not technicznych (per firma).

Ukrycie dotyczy wyłącznie wyszukiwania z list faktur (kontekst akcji: default_move_type
out_invoice / out_refund / out_receipt) - księgowanie, rozrachunki, raporty i numeracja
(liczona w SQL) bez zmian. Filtr „Noty techniczne KSeF” pokazuje je mimo przełącznika.
"""
from odoo import api, fields, models

try:  # Odoo 19+: domena jako obiekt Domain
	from odoo.fields import Domain
except ImportError:  # Odoo 18: domena jako lista
	Domain = None

PARAM_POKAZ_NOTY = "hfb_xmlmap_exporter.pokaz_noty_techniczne"
RODZAJE_LIST_FAKTUR = ("out_invoice", "out_refund", "out_receipt")


def _pokaz_noty(env):
	"""Czy noty techniczne mają być widoczne na listach (parametr ustawiony = przełącznik wyłączony)."""
	param = env["ir.config_parameter"].sudo()
	if hasattr(param, "get_bool"):  # Odoo 20
		return param.get_bool(PARAM_POKAZ_NOTY)
	return bool(param.get_param(PARAM_POKAZ_NOTY))


def _ustaw_pokaz_noty(env, pokaz):
	param = env["ir.config_parameter"].sudo()
	if hasattr(param, "set_bool"):  # Odoo 20
		param.set_bool(PARAM_POKAZ_NOTY, pokaz)
	else:
		param.set_param(PARAM_POKAZ_NOTY, "True" if pokaz else False)


class ResCompany(models.Model):
	_inherit = "res.company"

	ksef_correction_journal_id = fields.Many2one(
		"account.journal", string="Dziennik korekt KSeF",
		domain="[('type', '=', 'sale'), ('company_id', '=', id)]",
		help="Dziennik faktur korygujących KSeF (osobna numeracja). Puste: dziennik faktury korygowanej.",
	)
	ksef_technical_refund_journal_id = fields.Many2one(
		"account.journal", string="Dziennik not technicznych KSeF",
		domain="[('type', '=', 'sale'), ('company_id', '=', id)]",
		help="Dziennik not kredytowych odwracających fakturę korygowaną przy korekcie KSeF. "
			 "Puste: dziennik faktury korygowanej.",
	)
	# Biała lista VAT i MPP (2.62)
	ksef_bl_auto_sprzedaz = fields.Boolean(
		string="Biała lista: automatycznie dla sprzedaży",
		help="Przy zatwierdzeniu faktury sprzedaży sprawdzany jest NIP firmy i rachunek z faktury.")
	ksef_bl_auto_zakup = fields.Boolean(
		string="Biała lista: automatycznie dla zakupów",
		help="Przy imporcie faktury z KSeF i przy zatwierdzeniu faktury zakupowej sprawdzany jest NIP "
			 "i rachunek dostawcy.")
	ksef_bl_prog = fields.Monetary(
		string="Próg ostrzeżenia – biała lista", currency_field="currency_id", default=15000.0,
		help="Faktura o kwocie brutto od tej wartości bez pozytywnego sprawdzenia rachunku na białej liście "
			 "dostaje ostrzeżenie (formularz faktury, rejestracja płatności). 0 - bez ostrzeżeń.")
	ksef_mpp_prog = fields.Monetary(
		string="Próg ostrzeżenia – MPP", currency_field="currency_id", default=15000.0,
		help="Faktura z pozycjami z zał. 15 o kwocie brutto od tej wartości bez oznaczenia MPP (P_18A) "
			 "dostaje ostrzeżenie. 0 - bez ostrzeżeń.")


class ResConfigSettings(models.TransientModel):
	_inherit = "res.config.settings"

	ksef_ukryj_noty_techniczne = fields.Boolean(
		string="Ukryj noty techniczne korekt KSeF",
		help="Noty kredytowe tworzone automatycznie przy korekcie KSeF (odwrócenie faktury "
			 "korygowanej) nie są widoczne na listach faktur i not kredytowych. Filtr "
			 "„Noty techniczne KSeF” pokazuje je mimo to.",
	)
	ksef_correction_journal_id = fields.Many2one(
		related="company_id.ksef_correction_journal_id", readonly=False)
	ksef_technical_refund_journal_id = fields.Many2one(
		related="company_id.ksef_technical_refund_journal_id", readonly=False)
	ksef_bl_auto_sprzedaz = fields.Boolean(related="company_id.ksef_bl_auto_sprzedaz", readonly=False)
	ksef_bl_auto_zakup = fields.Boolean(related="company_id.ksef_bl_auto_zakup", readonly=False)
	ksef_bl_prog = fields.Monetary(related="company_id.ksef_bl_prog", readonly=False)
	ksef_mpp_prog = fields.Monetary(related="company_id.ksef_mpp_prog", readonly=False)

	@api.model
	def get_values(self):
		res = super().get_values()
		res["ksef_ukryj_noty_techniczne"] = not _pokaz_noty(self.env)
		return res

	def set_values(self):
		super().set_values()
		_ustaw_pokaz_noty(self.env, not self.ksef_ukryj_noty_techniczne)


class AccountMove(models.Model):
	_inherit = "account.move"

	ksef_nota_techniczna = fields.Boolean(
		string="Nota techniczna KSeF", copy=False, index=True, readonly=True,
		help="Nota kredytowa odwracająca fakturę korygowaną, utworzona automatycznie przy "
			 "korekcie KSeF. Nie jest wysyłana do KSeF.",
	)

	def _ksef_ukryj_noty_w_wyszukiwaniu(self, domain):
		ctx = self.env.context
		if ctx.get("default_move_type") not in RODZAJE_LIST_FAKTUR or ctx.get("ksef_pokaz_noty_techniczne"):
			return False
		if "ksef_nota_techniczna" in str(domain):  # filtr „Noty techniczne KSeF”
			return False
		return not _pokaz_noty(self.env)

	@api.model
	def _search(self, domain, *args, **kwargs):
		if self._ksef_ukryj_noty_w_wyszukiwaniu(domain):
			warunek = [("ksef_nota_techniczna", "=", False)]
			if Domain is not None:
				domain = Domain(domain) & Domain(warunek)
			else:
				domain = warunek + list(domain or [])
		return super()._search(domain, *args, **kwargs)

	@api.model
	def _ksef_oznacz_noty_techniczne(self):
		"""Znacznik dla istniejących not: odwracają fakturę, która ma korektę KSeF (migracja 2.21)."""
		korygowane = self.sudo().search([("ksef_corrects_move_id", "!=", False)]).ksef_corrects_move_id
		noty = self.sudo().search([
			("move_type", "=", "out_refund"),
			("reversed_entry_id", "in", korygowane.ids),
			("ksef_nota_techniczna", "=", False),
		])
		noty.write({"ksef_nota_techniczna": True})
		return noty
