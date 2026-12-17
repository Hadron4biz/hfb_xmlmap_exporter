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
"""Okno „Odnów token” (#30, etap B; 2.100): ważność nowego tokenu KSeF, początek ważności, opis, dodatkowe
uprawnienie „obsługa identyfikatorów zbiorczych”; generowanie w KSeF po zatwierdzeniu okna."""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.communication_provider_ksef_token import DNI_TOKENU, IZ, MAKS_DNI_OD, MAKS_DNI_TOKENU


class KsefTokenOdnowWizard(models.TransientModel):
	_name = "ksef.token.odnow.wizard"
	_description = "Odnowienie tokenu KSeF"

	konfiguracja_id = fields.Many2one("communication.provider.ksef", string="Konfiguracja KSeF", required=True,
		ondelete="cascade")
	dni = fields.Integer(string="Ważność nowego tokenu (dni)", default=DNI_TOKENU, required=True,
		help="Od 1 do 365 dni od początku ważności (KSeF: validTo najpóźniej 365 dni po validFrom).")
	od_konca = fields.Boolean(string="Ważny od końca bieżącego tokenu",
		help="Nowy token zacznie obowiązywać godzinę przed końcem ważności bieżącego (najpóźniej 60 dni naprzód – "
		"wymóg KSeF); Odoo podmieni go wtedy automatycznie. Bez zaznaczenia – ważny od razu.")
	opis = fields.Char(string="Opis tokenu w KSeF", required=True,
		default=lambda self: _("Odoo – odnowienie %s") % fields.Date.to_string(fields.Date.context_today(self)))
	dodaj_iz = fields.Boolean(string="Dodaj: obsługa identyfikatorów zbiorczych",
		help="Uprawnienie tokenu do identyfikatorów zbiorczych płatności (CollectiveIdentifierManage).")
	ma_iz = fields.Boolean(compute="_compute_sposob")
	certyfikat_id = fields.Many2one("communication.provider.ksef", string="Certyfikat KSeF",
		compute="_compute_sposob")

	@api.depends("konfiguracja_id")
	def _compute_sposob(self):
		for rec in self:
			k = rec.konfiguracja_id
			rec.ma_iz = bool(k.ksef_token_collective_identifier_manage)
			rec.certyfikat_id = k._ksef_token_konfiguracja_certyfikatu() if k else False

	@api.constrains("dni")
	def _check_dni(self):
		for rec in self:
			if not 1 <= rec.dni <= MAKS_DNI_TOKENU:
				raise UserError(_("Ważność nowego tokenu: od 1 do %s dni.") % MAKS_DNI_TOKENU)

	def _poczatek(self):
		"""Początek ważności nowego tokenu: godzina przed końcem bieżącego albo None (od razu)."""
		do = self.konfiguracja_id.ksef_token_waznosc_do
		if not self.od_konca or not do:
			return None
		od = do - timedelta(hours=1)
		teraz = fields.Datetime.now()
		if od <= teraz:
			return None
		if od > teraz + timedelta(days=MAKS_DNI_OD):
			raise UserError(_("Bieżący token jest ważny jeszcze ponad %s dni – KSeF nie pozwala ustawić tak odległego "
				"początku ważności. Odznacz „Ważny od końca bieżącego tokenu” albo odnów token później.") % MAKS_DNI_OD)
		return od

	def action_odnow(self):
		self.ensure_one()
		if len(self.opis.strip()) < 5:
			raise UserError(_("Opis tokenu: co najmniej 5 znaków (wymóg KSeF)."))
		k = self.konfiguracja_id
		tresc = k._ksef_token_odnow(self.dni, self.opis.strip(), od=self._poczatek(),
			dodatkowe=(IZ,) if self.dodaj_iz else ())
		return k._ksef_powiadomienie(_("Odnów token KSeF"), tresc, "info" if k.ksef_token_nowy_ref else "success")
#EoF
