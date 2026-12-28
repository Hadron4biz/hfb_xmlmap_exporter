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
"""
Filtr importu faktur z KSeF (#46) – zakładka „Filtr importu” konfiguracji KSeF.

Przełącznik „Użyj filtra importu” włącza filtr w zwykłym (automatycznym) pobieraniu faktur:
- rodzaje faktur – filtr KSeF `invoiceTypes`,
- dostawcy (tylko faktury zakupowe, Subject2) – filtr KSeF `sellerNip`. KSeF przyjmuje jeden NIP sprzedawcy
  w zapytaniu: jeden dostawca – filtr w zapytaniu (lista i paczka), kilku – zadanie w trybie listy pyta kolejno
  o każdego dostawcę (`params['dostawcy']`), znacznik pobrania = najwcześniejszy wynik zapytań.

Odtworzenie sprzedaży z KSeF (#44) filtra nie używa – ma własne zawężenie w kreatorze.
"""
import re

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

# pole konfiguracji -> rodzaj faktury KSeF (InvoiceType)
FILTR_RODZAJE = [
	('import_filtr_vat', 'Vat'),
	('import_filtr_kor', 'Kor'),
	('import_filtr_zal', 'Zal'),
	('import_filtr_roz', 'Roz'),
	('import_filtr_upr', 'Upr'),
	('import_filtr_kor_zal', 'KorZal'),
	('import_filtr_kor_roz', 'KorRoz'),
]
POLA_FILTRA = ['import_filtr_aktywny', 'import_filtr_dostawcy_ids'] + [pole for pole, _typ in FILTR_RODZAJE]


def nip_polski(vat):
	"""Polski NIP z numeru partnera (reguła #45): prefiks PL albo 10 cyfr bez prefiksu; inaczej None."""
	numer = re.sub(r"[^0-9A-Z]", "", (vat or "").upper())
	if numer.startswith("PL"):
		numer = numer[2:]
	elif not numer.isdigit():
		return None
	return numer if len(numer) == 10 and numer.isdigit() else None


class CommunicationProviderKsefFiltrImportu(models.Model):
	_inherit = "communication.provider.ksef"

	import_filtr_aktywny = fields.Boolean(
		string="Użyj filtra importu",
		help="Zwykłe (automatyczne) pobieranie faktur z KSeF pobiera tylko faktury zgodne z filtrem. "
			 "Faktury odrzucone przez filtr mogą zostać pobrane po jego zmianie albo wyłączeniu, jeśli mieszczą się "
			 "w okresie „Dni wstecz”. Starsze zwykle nie zostaną już pobrane.")
	import_filtr_vat = fields.Boolean(string="VAT (podstawowa)", default=True)
	import_filtr_kor = fields.Boolean(string="KOR (korygująca)", default=True)
	import_filtr_zal = fields.Boolean(string="ZAL (zaliczkowa)", default=True)
	import_filtr_roz = fields.Boolean(string="ROZ (rozliczeniowa)", default=True)
	import_filtr_upr = fields.Boolean(string="UPR (uproszczona)", default=True)
	import_filtr_kor_zal = fields.Boolean(string="KOR_ZAL (korekta zaliczkowej)", default=True)
	import_filtr_kor_roz = fields.Boolean(string="KOR_ROZ (korekta rozliczeniowej)", default=True)
	import_filtr_dostawcy_ids = fields.Many2many(
		"res.partner", "ksef_konfiguracja_filtr_dostawca_rel", "konfiguracja_id", "partner_id",
		string="Dostawcy",
		help="Tylko faktury zakupowe od tych dostawców – po NIP sprzedawcy. KSeF przyjmuje jeden NIP w zapytaniu: "
			 "przy kilku dostawcach pobieranie pyta o każdego osobno (tryb listy faktur). Puste – wszyscy dostawcy.")

	@api.constrains(*POLA_FILTRA)
	def _check_filtr_importu(self):
		for konfiguracja in self:
			if not konfiguracja.import_filtr_aktywny:
				continue
			if not konfiguracja._ksef_filtr_rodzaje():
				raise ValidationError(_("Filtr importu: zaznacz co najmniej jeden rodzaj faktury."))
			bez_nip = konfiguracja.import_filtr_dostawcy_ids.commercial_partner_id.filtered(
				lambda p: not nip_polski(p.vat))
			if bez_nip:
				raise ValidationError(_(
					"Filtr importu: dostawca bez polskiego NIP-u – %s. KSeF filtruje sprzedawcę tylko po NIP-ie."
				) % ", ".join(bez_nip.mapped("display_name")))

	def _ksef_filtr_rodzaje(self):
		self.ensure_one()
		return [typ for pole, typ in FILTR_RODZAJE if self[pole]]

	def _ksef_filtr_dostawcy(self):
		"""(partner, NIP) dostawców filtra – bez powtórzeń NIP-u."""
		self.ensure_one()
		wynik, nipy = [], set()
		for partner in self.import_filtr_dostawcy_ids.commercial_partner_id:
			nip = nip_polski(partner.vat)
			if nip and nip not in nipy:
				nipy.add(nip)
				wynik.append((partner, nip))
		return wynik

	def _ksef_filtr_opis(self):
		"""Opis filtra do historii konfiguracji i zadań."""
		self.ensure_one()
		if not self.import_filtr_aktywny:
			return _("wyłączony")
		rodzaje = self._ksef_filtr_rodzaje()
		czesci = [_("rodzaje: %s") % (", ".join(rodzaje) if len(rodzaje) < len(FILTR_RODZAJE) else _("wszystkie"))]
		dostawcy = self._ksef_filtr_dostawcy()
		czesci.append(_("dostawcy: %s") % (
			", ".join(f"{p.name} ({nip})" for p, nip in dostawcy) if dostawcy else _("wszyscy")))
		return _("włączony – %s") % "; ".join(czesci)

	def write(self, vals):
		zmiana = any(pole in vals for pole in POLA_FILTRA)
		przed = {k.id: k._ksef_filtr_opis() for k in self} if zmiana else {}
		res = super().write(vals)
		if zmiana:
			for konfiguracja in self:
				opis = konfiguracja._ksef_filtr_opis()
				if opis != przed.get(konfiguracja.id):
					konfiguracja.message_post(body=Markup("<br/>").join([
						Markup(_("🔎 <b>Filtr importu</b> – %s")) % escape(self.env.user.name),
						escape(_("Było: %s") % przed.get(konfiguracja.id)),
						escape(_("Jest: %s") % opis),
					]))
		return res


class CommunicationLogFiltrImportu(models.Model):
	_inherit = "communication.log"

	def _ksef_import_params(self, ksef_config):
		"""Parametry zwykłego pobierania z filtrem importu konfiguracji (#46), gdy jest włączony."""
		params = super()._ksef_import_params(ksef_config)
		if self.env.context.get('ksef_bez_filtra_importu') or not getattr(ksef_config, 'import_filtr_aktywny', False):
			return params
		filtry = dict(params.get('filtry') or {})
		rodzaje = ksef_config._ksef_filtr_rodzaje()
		if len(rodzaje) < len(FILTR_RODZAJE):
			filtry['invoiceTypes'] = rodzaje
		dostawcy = [nip for _p, nip in ksef_config._ksef_filtr_dostawcy()] if params['subject_type'] == 'Subject2' else []
		if len(dostawcy) == 1:
			filtry['sellerNip'] = dostawcy[0]
		elif dostawcy:
			# kilku dostawców: zapytanie na dostawcę – tylko w trybie listy (paczka = jedno zlecenie w KSeF)
			params['dostawcy'] = dostawcy
			params.pop('mode', None)
			params.pop('paczka', None)
		if filtry:
			params['filtry'] = filtry
		params['filtr_importu'] = True
		return params

	@staticmethod
	def _ksef_opis_filtra_zadania(params):
		"""Dopisek do komunikatu zadania pobierania z filtrem importu (#46)."""
		filtry = params.get('filtry') or {}
		czesci = []
		if filtry.get('invoiceTypes'):
			czesci.append("rodzaje " + ", ".join(filtry['invoiceTypes']))
		dostawcy = params.get('dostawcy') or ([filtry['sellerNip']] if filtry.get('sellerNip') else [])
		if dostawcy:
			czesci.append(f"dostawcy {len(dostawcy)} (zapytań: {len(dostawcy)})" if len(dostawcy) > 1
				else f"dostawca {dostawcy[0]}")
		return " – filtr importu: " + ("; ".join(czesci) if czesci else "bez zawężenia")
