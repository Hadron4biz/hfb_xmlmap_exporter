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
"""Kreator „Odtwórz sprzedaż z KSeF” (#44, etap 2): okres dat wystawienia, dziennik sprzedaży, kontrola dat
blokady (twarda – bez zadań, miękka – czasowy wyjątek od daty blokady), zadania odtworzenia w oknach ≤ 99 dni."""
import re
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.ksef_odtworzenie_sprzedazy import BLOKADY_MIEKKIE, blokady_firmy, granice_utc, okna_dat

# Rodzaje faktur FA w kreatorze: pole -> wartość InvoiceType w KSeF
RODZAJE = [
	('rodzaj_vat', 'Vat'),
	('rodzaj_kor', 'Kor'),
	('rodzaj_zal', 'Zal'),
	('rodzaj_roz', 'Roz'),
	('rodzaj_upr', 'Upr'),
	('rodzaj_kor_zal', 'KorZal'),
	('rodzaj_kor_roz', 'KorRoz'),
]

NAZWY_BLOKAD = {
	'fiscalyear_lock_date': "globalna data blokady",
	'tax_lock_date': "data blokady deklaracji VAT",
	'sale_lock_date': "data blokady sprzedaży",
	'hard_lock_date': "twarda data blokady",
}


class KsefOdtworzenieSprzedazyWizard(models.TransientModel):
	_name = "ksef.odtworzenie.sprzedazy.wizard"
	_description = "Odtworzenie faktur sprzedaży z KSeF"

	konfiguracja_id = fields.Many2one("communication.provider.ksef", string="Konfiguracja KSeF", required=True,
		ondelete="cascade")
	firma_id = fields.Many2one("res.company", related="konfiguracja_id.company_id", string="Firma")
	data_od = fields.Date(string="Data wystawienia od", required=True)
	data_do = fields.Date(string="Data wystawienia do", required=True,
		default=lambda self: fields.Date.context_today(self))
	dziennik_id = fields.Many2one("account.journal", string="Dziennik sprzedaży", required=True,
		domain="[('type', '=', 'sale'), ('company_id', '=', firma_id)]",
		default=lambda self: self._domyslny_dziennik())
	blokady_opis = fields.Text(string="Daty blokady", compute="_compute_blokady")
	wymaga_wyjatku = fields.Boolean(compute="_compute_blokady")
	twarda_blokada = fields.Boolean(compute="_compute_blokady")
	# Zawęź (filtry KSeF)
	rodzaj_vat = fields.Boolean(string="VAT (podstawowa)", default=True)
	rodzaj_kor = fields.Boolean(string="KOR (korygująca)", default=True)
	rodzaj_zal = fields.Boolean(string="ZAL (zaliczkowa)", default=True)
	rodzaj_roz = fields.Boolean(string="ROZ (rozliczeniowa)", default=True)
	rodzaj_upr = fields.Boolean(string="UPR (uproszczona)", default=True)
	rodzaj_kor_zal = fields.Boolean(string="KOR_ZAL (korekta zaliczkowej)", default=True)
	rodzaj_kor_roz = fields.Boolean(string="KOR_ROZ (korekta rozliczeniowej)", default=True)
	nabywca_ids = fields.Many2many("res.partner", "ksef_odtworzenie_wizard_nabywca_rel", "wizard_id", "partner_id",
		string="Nabywcy",
		help="Tylko faktury tych nabywców – po NIP albo numerze VAT UE. KSeF filtruje jednego nabywcę w zapytaniu, "
			 "więc dla każdego nabywcy powstaje osobne zadanie (#46).")
	numer_faktury = fields.Char(string="Numer faktury",
		help="Tylko faktura o tym numerze nadanym przez wystawcę (P_2) – dokładnie taki sam zapis.")
	numer_ksef = fields.Char(string="Numer KSeF", help="Tylko faktura o tym numerze KSeF.")
	utworz_wyjatek = fields.Boolean(string="Utwórz czasowy wyjątek od daty blokady",
		help="Wyjątek dla wszystkich użytkowników (odtwarza harmonogram), z datą blokady na dzień przed „Data "
		"wystawienia od”; odwoływany po zakończeniu zadań, najpóźniej wygasa po ważności.")
	waznosc_godz = fields.Integer(string="Ważność wyjątku (godz.)", default=24)

	@api.model
	def _domyslny_dziennik(self):
		konfiguracja = self.env["communication.provider.ksef"].browse(self.env.context.get("default_konfiguracja_id"))
		firma = konfiguracja.company_id or self.env.company
		return self.env["account.journal"].search([("type", "=", "sale"), ("company_id", "=", firma.id)], limit=1)

	@api.depends("data_od", "data_do", "firma_id")
	def _compute_blokady(self):
		for w in self:
			blokady = blokady_firmy(w.firma_id, w.data_od) if w.firma_id and w.data_od else {}
			w.twarda_blokada = "hard_lock_date" in blokady
			w.wymaga_wyjatku = any(p in blokady for p in BLOKADY_MIEKKIE)
			w.blokady_opis = "\n".join(
				f"{NAZWY_BLOKAD[p]}: {fields.Date.to_string(d)}" for p, d in blokady.items()) or False

	def _provider(self):
		provider = self.env["communication.provider"].sudo().search([
			("provider_type", "=", "ksef"), ("provider_config_id", "=", self.konfiguracja_id.id),
		], limit=1)
		if not provider:
			raise UserError(_("Konfiguracja KSeF %s nie ma providera KSeF.") % self.konfiguracja_id.display_name)
		return provider

	def _sprawdz(self):
		self.ensure_one()
		dzis = fields.Date.context_today(self)
		if self.data_od > self.data_do:
			raise UserError(_("„Data wystawienia od” jest późniejsza niż „Data wystawienia do”."))
		if self.data_do > dzis:
			raise UserError(_("„Data wystawienia do” nie może być późniejsza niż dziś."))
		if self.dziennik_id.type != "sale" or self.dziennik_id.company_id != self.firma_id:
			raise UserError(_("Wybierz dziennik sprzedaży firmy %s.") % self.firma_id.name)
		blokady = blokady_firmy(self.firma_id, self.data_od)
		if "hard_lock_date" in blokady:
			raise UserError(_(
				"Okres jest zamknięty twardą datą blokady (%s) – Odoo nie dopuszcza w nim księgowania ani wyjątków. "
				"Wybierz okres po tej dacie."
			) % fields.Date.to_string(blokady["hard_lock_date"]))
		miekkie = {p: d for p, d in blokady.items() if p in BLOKADY_MIEKKIE}
		if miekkie and not self.utworz_wyjatek:
			raise UserError(_(
				"Okres jest zamknięty: %(blokady)s. Faktury nie zostałyby zaksięgowane z datą wystawienia. "
				"Zaznacz „Utwórz czasowy wyjątek od daty blokady” albo odblokuj okres."
			) % {"blokady": ", ".join(f"{NAZWY_BLOKAD[p]} {fields.Date.to_string(d)}" for p, d in miekkie.items())})
		if miekkie and self.waznosc_godz < 1:
			raise UserError(_("Ważność wyjątku musi wynosić co najmniej 1 godzinę."))
		return miekkie

	def _filtry(self):
		"""Filtry KSeF (InvoiceQueryFilters) z sekcji „Zawęź”; formType dokłada zadanie."""
		self.ensure_one()
		filtry = {}
		rodzaje = [typ for pole, typ in RODZAJE if self[pole]]
		if not rodzaje:
			raise UserError(_("Zaznacz co najmniej jeden rodzaj faktury."))
		if len(rodzaje) < len(RODZAJE):
			filtry["invoiceTypes"] = rodzaje
		if self.numer_faktury and self.numer_ksef:
			raise UserError(_("Podaj numer faktury albo numer KSeF – nie oba."))
		if self.numer_faktury and self.numer_faktury.strip():
			filtry["invoiceNumber"] = self.numer_faktury.strip()
		if self.numer_ksef and self.numer_ksef.strip():
			filtry["ksefNumber"] = self.numer_ksef.strip()
		return filtry

	def _nabywcy(self):
		"""Nabywcy z sekcji „Zawęź” jako lista (partner, buyerIdentifier); bez nabywców – [(None, None)]:
		jedno zadanie na okno bez filtra nabywcy (#46)."""
		self.ensure_one()
		partnerzy = self.nabywca_ids.commercial_partner_id
		return [(p, self._identyfikator_nabywcy(p)) for p in partnerzy] or [(None, None)]

	@api.model
	def _identyfikator_nabywcy(self, partner):
		"""Identyfikator nabywcy KSeF z partnera: NIP albo VAT UE (z kodem kraju).

		NIP (#45): numer z prefiksem PL albo 10 cyfr bez prefiksu – niezależnie od kraju adresu
		(firma zagraniczna zarejestrowana do VAT w Polsce). Numer z prefiksem innego kraju – VAT UE.
		"""
		vat = re.sub(r"[^0-9A-Z]", "", (partner.vat or "").upper())
		if not vat:
			raise UserError(_(
				"Nabywca %s nie ma NIP-u ani numeru VAT UE – KSeF filtruje nabywcę tylko po identyfikatorze. "
				"Uzupełnij NIP partnera albo usuń nabywcę z filtra.") % partner.display_name)
		kraj = partner.country_id.code
		if vat.startswith("PL") or (vat.isdigit() and (len(vat) == 10 or not kraj or kraj == "PL")):
			nip = vat[2:] if vat.startswith("PL") else vat
			return {"type": "Nip", "value": nip}
		if vat[:2].isalpha():
			return {"type": "VatUe", "value": vat}
		return {"type": "VatUe", "value": (kraj or "") + vat}

	def _utworz_wyjatki(self, miekkie):
		Wyjatek = self.env["account.lock_exception"].sudo()
		wyjatki = Wyjatek
		powod = _("Odtworzenie sprzedaży z KSeF – %(od)s – %(do)s, %(kto)s") % {
			"od": fields.Date.to_string(self.data_od), "do": fields.Date.to_string(self.data_do),
			"kto": self.env.user.name}
		koniec = fields.Datetime.now() + timedelta(hours=self.waznosc_godz)
		for pole in miekkie:
			wyjatki |= Wyjatek.create({
				"company_id": self.firma_id.id,
				"user_id": False,
				pole: self.data_od - timedelta(days=1),
				"reason": powod,
				"end_datetime": koniec,
			})
		return wyjatki

	def _opis_filtrow(self, filtry, nabywcy=()):
		czesci = []
		if filtry.get("invoiceTypes"):
			czesci.append(_("rodzaje %s") % ", ".join(filtry["invoiceTypes"]))
		nabywcy = [(p, i) for p, i in nabywcy if p]
		if nabywcy:
			czesci.append((_("nabywca %s") if len(nabywcy) == 1 else _("nabywcy %s")) % ", ".join(
				f"{p.name} ({i['value']})" for p, i in nabywcy))
		if filtry.get("invoiceNumber"):
			czesci.append(_("numer faktury %s") % filtry["invoiceNumber"])
		if filtry.get("ksefNumber"):
			czesci.append(_("numer KSeF %s") % filtry["ksefNumber"])
		return "; ".join(czesci)

	def action_utworz_zadania(self):
		self.ensure_one()
		if not self.env.user.has_group("account.group_account_manager"):
			raise UserError(_("Odtwarzanie sprzedaży z KSeF wymaga uprawnienia Księgowość – Administrator."))
		miekkie = self._sprawdz()
		filtry = self._filtry()
		nabywcy = self._nabywcy()
		provider = self._provider()
		wyjatki = self._utworz_wyjatki(miekkie) if miekkie else self.env["account.lock_exception"]
		Log = self.env["communication.log"].sudo()
		teraz = fields.Datetime.now()
		zadania = Log
		for od, do in okna_dat(self.data_od, self.data_do):
			od_utc, do_utc = granice_utc(od, do, teraz)
			for _partner, identyfikator in nabywcy:
				filtry_zadania = dict(filtry, buyerIdentifier=identyfikator) if identyfikator else filtry
				zadania |= Log._ksef_odtworzenie_utworz_zadanie(
					self.konfiguracja_id, provider, od_utc, do_utc, self.dziennik_id, wyjatki, filtry_zadania)
		wiersze = [
			_("📥 <b>Odtworzenie sprzedaży z KSeF</b> – %s") % escape(self.env.user.name),
			_("Daty wystawienia: %(od)s – %(do)s") % {
				"od": fields.Date.to_string(self.data_od), "do": fields.Date.to_string(self.data_do)},
			_("Dziennik: %s") % escape(self.dziennik_id.display_name),
			_("Zadania: %s") % len(zadania),
		]
		opis = self._opis_filtrow(filtry, nabywcy)
		if opis:
			wiersze.append(_("Zawężenie: %s") % escape(opis))
		if wyjatki:
			wiersze.append(_("Wyjątki od daty blokady (do zakończenia zadań, najpóźniej %(h)s h): %(ile)s") % {
				"h": self.waznosc_godz, "ile": len(wyjatki)})
		self.konfiguracja_id.message_post(body=Markup("<br/>").join(Markup(w) for w in wiersze))
		return {
			"type": "ir.actions.act_window",
			"name": _("Odtworzenie sprzedaży z KSeF"),
			"res_model": "communication.log",
			"view_mode": "list,form",
			"domain": [("id", "in", zadania.ids)],
			"target": "current",
		}
