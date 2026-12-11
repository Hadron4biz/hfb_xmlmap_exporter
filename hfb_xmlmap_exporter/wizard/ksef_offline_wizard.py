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
"""Kreator „Wystaw fakturę OFFLINE” (#27, 2.42).

Zbiera decyzję użytkownika (rodzaj trybu, zdarzenie KSeF z Latarni, uzasadnienie), pokazuje stan KSeF z Latarni
providera i wywołuje account.move.action_issue_ksef_offline() - kontrole pozostają w jednym miejscu.
"""
from datetime import datetime, time

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from ..models.account_move_ksef_qr import KSEF_TRYB_KATEGORIA


class KsefOfflineWizard(models.TransientModel):
	_name = "ksef.offline.wizard"
	_description = "Wystawienie faktury w trybie OFFLINE (KSeF)"

	def _selection_offline_mode(self):
		return self.env["account.move"]._fields["ksef_offline_mode"].selection

	move_id = fields.Many2one("account.move", string="Faktura", required=True, ondelete="cascade")
	ksef_offline_mode = fields.Selection(_selection_offline_mode, string="Rodzaj trybu OFFLINE (KSeF)")
	ksef_offline_reason = fields.Text(string="Uzasadnienie wystawienia w trybie OFFLINE")
	latarnia_kategoria = fields.Char(compute="_compute_filtr")
	latarnia_srodowisko = fields.Char(compute="_compute_filtr")
	data_od = fields.Datetime(compute="_compute_filtr")
	data_do = fields.Datetime(compute="_compute_filtr")
	zdarzenie_id = fields.Many2one("ksef.latarnia.zdarzenie", string="Zdarzenie KSeF (Latarnia)",
		domain="[('category', '=', latarnia_kategoria), ('environment', '=', latarnia_srodowisko), "
			"('start', '<=', data_do), '|', ('end', '=', False), ('end', '>=', data_od)]",
		help="Niedostępność lub awaria KSeF z rejestru Latarni obejmująca datę wystawienia faktury. Brak zdarzenia "
			"w rejestrze - dodaj wpis ręczny (Faktury → Konfiguracja → Komunikaty Latarni KSeF).")
	zdarzenie_start = fields.Datetime(related="zdarzenie_id.start", string="Początek zdarzenia")
	zdarzenie_end = fields.Datetime(related="zdarzenie_id.end", string="Koniec zdarzenia")
	ksef_stan = fields.Selection(related="move_id.ksef_stan_latarni")
	ksef_stan_opis = fields.Text(related="move_id.ksef_stan_latarni_opis")
	certyfikat_ok = fields.Boolean(compute="_compute_certyfikat")
	certyfikat_opis = fields.Text(compute="_compute_certyfikat")

	@api.depends("move_id")
	def _compute_certyfikat(self):
		"""Certyfikat Offline (SIGN) - bez niego faktury offline nie da się wydrukować z KOD II (2.46)."""
		for wizard in self:
			config = wizard.move_id._ksef_konfiguracja_ksef() if wizard.move_id else None
			if config and "sign_certyfikat_ok" in config._fields:
				wizard.certyfikat_ok, wizard.certyfikat_opis = config.sign_certyfikat_ok, config.sign_certyfikat_opis
			else:
				wizard.certyfikat_ok, wizard.certyfikat_opis = False, _("Brak konfiguracji KSeF.")

	@api.model
	def default_get(self, fields_list):
		vals = super().default_get(fields_list)
		move = self.env["account.move"].browse(vals.get("move_id") or self.env.context.get("active_id"))
		if move.exists():
			vals.setdefault("move_id", move.id)
			vals.setdefault("ksef_offline_mode", move.ksef_offline_mode)
			vals.setdefault("ksef_offline_reason", move.ksef_offline_reason)
			vals.setdefault("zdarzenie_id", move.ksef_latarnia_zdarzenie_id.id)
		return vals

	@api.depends("ksef_offline_mode", "move_id")
	def _compute_filtr(self):
		for wizard in self:
			wizard.latarnia_kategoria = KSEF_TRYB_KATEGORIA.get(wizard.ksef_offline_mode) or False
			wizard.latarnia_srodowisko = wizard.move_id.ksef_latarnia_srodowisko or "production"
			dzien = wizard.move_id.invoice_date or fields.Date.context_today(wizard)
			wizard.data_od = datetime.combine(dzien, time.min)
			wizard.data_do = datetime.combine(dzien, time.max).replace(microsecond=0)

	def _zdarzenia_pasujace(self):
		self.ensure_one()
		if not self.latarnia_kategoria:
			return self.env["ksef.latarnia.zdarzenie"]
		return self.env["ksef.latarnia.zdarzenie"].search([
			("category", "=", self.latarnia_kategoria), ("environment", "=", self.latarnia_srodowisko),
			("start", "<=", self.data_do), "|", ("end", "=", False), ("end", ">=", self.data_od),
		], order="start desc")

	@api.onchange("ksef_offline_mode")
	def _onchange_ksef_offline_mode(self):
		"""Podpowiada zdarzenie obejmujące datę wystawienia (najnowsze); bez trybu ze zdarzeniem - czyści."""
		pasujace = self._zdarzenia_pasujace()
		if self.zdarzenie_id not in pasujace:
			self.zdarzenie_id = pasujace[:1]

	def action_confirm(self):
		self.ensure_one()
		if not self.ksef_offline_mode:
			raise UserError(_("Wybierz rodzaj trybu OFFLINE (KSeF)."))
		if not (self.ksef_offline_reason or "").strip():
			raise UserError(_("Podaj uzasadnienie wystawienia w trybie OFFLINE."))
		self.move_id.write({
			"ksef_offline_mode": self.ksef_offline_mode,
			"ksef_offline_reason": self.ksef_offline_reason,
			"ksef_latarnia_zdarzenie_id": self.zdarzenie_id.id if self.latarnia_kategoria else False,
		})
		return self.move_id.action_issue_ksef_offline()

class KsefKorektaTechnicznaWizard(models.TransientModel):
	"""Korekta techniczna faktury offline odrzuconej przez KSeF (#27, 2.54)."""
	_name = "ksef.korekta.techniczna.wizard"
	_description = "Korekta techniczna faktury offline (KSeF)"

	move_id = fields.Many2one("account.move", string="Faktura", required=True, ondelete="cascade")
	przyczyna = fields.Text(string="Przyczyna odrzucenia przez KSeF", compute="_compute_odrzucenie")
	hash_pierwotny = fields.Char(string="Skrót faktury pierwotnej", compute="_compute_odrzucenie")
	potwierdzenie = fields.Boolean(string="Potwierdzam: treść faktury nie została zmieniona, poprawiono wyłącznie "
		"przyczynę techniczną odrzucenia")

	@api.depends("move_id")
	def _compute_odrzucenie(self):
		for wizard in self:
			log = wizard.move_id._ksef_log_odrzucony_offline() if wizard.move_id else None
			wizard.przyczyna = log.provider_message if log else False
			wizard.hash_pierwotny = ((log.context_json or {}).get("hash_of_corrected_invoice")
				or log.ksef_invoice_hash) if log else False

	def action_confirm(self):
		self.ensure_one()
		if not self.potwierdzenie:
			raise UserError(_("Potwierdź, że treść faktury nie została zmieniona – korekta techniczna nie może "
				"korygować treści faktury."))
		return self.move_id.action_ksef_korekta_techniczna()

#EoF
