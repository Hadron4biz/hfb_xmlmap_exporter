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
"""Kreator „Korekta KSeF” (2.60): ustawienia korekty zbierane przed utworzeniem dokumentów.

Nic się nie dzieje do „Utwórz korektę”: wtedy powstaje nota techniczna odwracająca fakturę i faktura korygująca
w szkicu (`account.move.action_create_ksef_correction`) z przyczyną, typem skutku, datą i dziennikami z kreatora.
Typy skutku korekty – schemat FA(3), `TTypKorekty`.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

TYPY_KOREKTY = [
	("1", "1 – w dacie ujęcia faktury pierwotnej"),
	("2", "2 – w dacie wystawienia faktury korygującej"),
	("3", "3 – w innej dacie (także gdy daty różnią się dla pozycji)"),
]
# 2.221: faktura VAT RR (schemat FA_RR(1)) – dodatkowo typ 4
TYPY_KOREKTY_RR = TYPY_KOREKTY + [
	("4", "4 – w dacie dokonania zwrotu całości lub części należności (tylko VAT RR)"),
]


class KsefKorektaWizard(models.TransientModel):
	_name = "ksef.korekta.wizard"
	_description = "Korekta KSeF – ustawienia korekty"

	move_id = fields.Many2one("account.move", string="Faktura korygowana", required=True, ondelete="cascade")
	company_id = fields.Many2one(related="move_id.company_id")
	numer = fields.Char(related="move_id.name", string="Numer faktury")
	data_faktury = fields.Date(related="move_id.invoice_date", string="Data wystawienia")
	numer_ksef = fields.Char(related="move_id.ksef_number", string="Numer KSeF")
	rodzaj_korekty = fields.Char(string="Rodzaj korekty", compute="_compute_rodzaj_korekty")

	przyczyna = fields.Char(string="Przyczyna korekty", required=True,
		help="PrzyczynaKorekty w XML faktury korygującej, np. „Rabat po sprzedaży”, „Zwrot towaru”")
	typ_korekty = fields.Selection(TYPY_KOREKTY_RR, string="Typ skutku korekty", required=True,
		help="TypKorekty – skutek korekty w ewidencji VAT (schemat FA(3) / FA_RR(1), TTypKorekty); "
			 "typ 4 – tylko faktura VAT RR")
	vat_rr = fields.Boolean(string="Faktura VAT RR", compute="_compute_vat_rr")
	typ_dziennika = fields.Char(compute="_compute_vat_rr")
	data = fields.Date(string="Data faktury korygującej", required=True, default=fields.Date.context_today)
	dziennik_id = fields.Many2one("account.journal", string="Dziennik korekt KSeF", required=True,
		domain="[('type', '=', typ_dziennika), ('company_id', '=', company_id)]")
	dziennik_noty_id = fields.Many2one("account.journal", string="Dziennik not technicznych", required=True,
		domain="[('type', '=', typ_dziennika), ('company_id', '=', company_id)]")

	@api.model
	def default_get(self, fields_list):
		wartosci = super().default_get(fields_list)
		faktura = self.env["account.move"].browse(wartosci.get("move_id") or self.env.context.get("default_move_id"))
		if faktura:
			if faktura.ksef_vat_rr:
				# 2.221: korekta w dzienniku VAT RR, nota techniczna w dzienniku zakupów spoza VAT RR
				wartosci.setdefault("dziennik_id", faktura.journal_id.id)
				wartosci.setdefault("dziennik_noty_id", faktura._ksef_rr_dziennik_noty(faktura.company_id).id or False)
			else:
				firma = faktura.company_id
				wartosci.setdefault("dziennik_id", (firma.ksef_correction_journal_id or faktura.journal_id).id)
				wartosci.setdefault("dziennik_noty_id", (firma.ksef_technical_refund_journal_id or faktura.journal_id).id)
		return wartosci

	@api.depends("move_id")
	def _compute_vat_rr(self):
		for wizard in self:
			wizard.vat_rr = bool(wizard.move_id.ksef_vat_rr)
			wizard.typ_dziennika = "purchase" if wizard.vat_rr else "sale"

	@api.depends("move_id")
	def _compute_rodzaj_korekty(self):
		for wizard in self:
			wizard.rodzaj_korekty = wizard.move_id._get_ksef_correction_type() if wizard.move_id else False

	def action_confirm(self):
		self.ensure_one()
		if self.typ_korekty == "4" and not self.vat_rr:
			raise UserError(_("Typ skutku korekty 4 (w dacie dokonania zwrotu) jest tylko dla faktur VAT RR."))
		return self.move_id.action_create_ksef_correction(
			przyczyna=self.przyczyna,
			typ_korekty=self.typ_korekty,
			data=self.data,
			dziennik=self.dziennik_id,
			dziennik_noty=self.dziennik_noty_id,
		)

#EoF
