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
"""Odtwarzanie faktur sprzedaży z KSeF (#44).

Kierunek odtworzenia wynika z typu podmiotu zadania importu (`ksef_import_params['subject_type']`
zadania nadrzędnego): `Subject1` (faktury wystawione) – sprzedaż, w pozostałych przypadkach
(w tym katalog lokalny i import ręczny) – zakup, jak dotąd.

Faktura sprzedaży odtworzona z KSeF jest zaksięgowana (numer z sekwencji dziennika, numer
z dokumentu w `ref`) i oznaczona jako wysłana: numer KSeF, data przesłania (`invoicingDate`)
i przyjęcia (`acquisitionDate`) z metadanych KSeF.
"""
import logging
import re
from datetime import datetime, time, timedelta, timezone

import pytz

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .communication_provider_ksef import _ksef_data_utc_odoo
from .communication_provider_ksef_apiservice import ksef_utc_iso

_logger = logging.getLogger(__name__)

ZADANIE_DO_WYJASNIENIA = "Odtworzenie z KSeF – do wyjaśnienia"

# Okno zakresu dat jednego zadania odtworzenia (KSeF: zakres najwyżej 100 dni)
ODTWORZENIE_DNI_OKNA = 99
STREFA_PL = pytz.timezone('Europe/Warsaw')
# Miękkie daty blokady obejmujące fakturę sprzedaży (wyjątek możliwy); twarda – bez wyjątku
BLOKADY_MIEKKIE = ('fiscalyear_lock_date', 'tax_lock_date', 'sale_lock_date')

KIERUNEK_ZAKUP = 'zakup'
KIERUNEK_SPRZEDAZ = 'sprzedaz'


def _data_utc(wartosc):
	"""Data i czas z metadanych KSeF (ISO 8601, z przesunięciem) → naiwny datetime UTC albo None."""
	if not wartosc or not isinstance(wartosc, str):
		return None
	tekst = wartosc.strip().replace('Z', '+00:00')
	# KSeF zwraca do 7 cyfr ułamka sekundy – fromisoformat przyjmuje najwyżej 6
	if '.' in tekst:
		glowna, reszta = tekst.split('.', 1)
		cyfry = ''.join(c for c in reszta if c.isdigit())
		strefa = reszta[len(cyfry):]
		tekst = f"{glowna}.{cyfry[:6]}{strefa}"
	try:
		data = datetime.fromisoformat(tekst)
	except ValueError:
		return None
	if data.tzinfo is not None:
		data = data.astimezone(timezone.utc).replace(tzinfo=None)
	return data.replace(microsecond=0)


class AccountMoveOdtworzenie(models.Model):
	_inherit = 'account.move'

	ksef_odtworzona = fields.Boolean(
		string="Odtworzona z KSeF",
		copy=False,
		readonly=True,
		help="Faktura sprzedaży odtworzona z KSeF (wystawiona wcześniej poza tą bazą).",
	)


POWOD_W_ODOO_BEZ_NUMERU = "istnieje w Odoo bez numeru KSeF"
SPRZEDAZ_TYPY = ('out_invoice', 'out_refund')


def numer_porownawczy(numer):
	"""Numer faktury do porównań: bez spacji na brzegach i powtórzonych w środku, bez wielkości liter."""
	return ' '.join((numer or '').split()).casefold()


def identyfikator_porownawczy(wartosc):
	"""Identyfikator podatkowy do porównań: same litery i cyfry, wielkie litery."""
	return re.sub(r'[^0-9A-Z]', '', (wartosc or '').upper())


def ten_sam_identyfikator(a, b):
	"""NIP / VAT UE – równe wprost albo po pominięciu dwuliterowego prefiksu kraju po jednej ze stron."""
	a, b = identyfikator_porownawczy(a), identyfikator_porownawczy(b)
	if not a or not b:
		return False
	if a == b:
		return True
	bez = lambda v: v[2:] if len(v) > 2 and v[:2].isalpha() else v
	return bez(a) == bez(b)


def okna_dat(od, do, dni=ODTWORZENIE_DNI_OKNA):
	"""Dzieli zakres dat [od, do] (włącznie) na kolejne okna po najwyżej `dni` dni: [(od, do), ...]."""
	okna = []
	poczatek = od
	while poczatek <= do:
		koniec = min(poczatek + timedelta(days=dni - 1), do)
		okna.append((poczatek, koniec))
		poczatek = koniec + timedelta(days=1)
	return okna


def granice_utc(od, do, teraz=None):
	"""Granice dni w czasie polskim jako naiwne datetime UTC: od 00:00 dnia `od` do końca dnia `do`
	(najpóźniej `teraz`)."""
	poczatek = STREFA_PL.localize(datetime.combine(od, time.min)).astimezone(pytz.utc).replace(tzinfo=None)
	koniec = STREFA_PL.localize(datetime.combine(do, time.max)).astimezone(pytz.utc).replace(tzinfo=None, microsecond=0)
	if teraz and koniec > teraz:
		koniec = teraz
	return poczatek, koniec


def blokady_firmy(firma, od):
	"""Daty blokady firmy obejmujące dzień `od` (data blokady ≥ od): {pole: data}; twarda pod 'hard_lock_date'."""
	wynik = {}
	for pole in BLOKADY_MIEKKIE + ('hard_lock_date',):
		data = firma[pole] if pole in firma._fields else None
		if data and data >= od:
			wynik[pole] = data
	return wynik


class CommunicationLogOdtworzenie(models.Model):
	_inherit = 'communication.log'

	POWOD_W_ODOO_BEZ_NUMERU = POWOD_W_ODOO_BEZ_NUMERU

	ksef_metadane_faktury = fields.Json(
		string="Metadane faktury KSeF",
		copy=False,
		help="Metadane faktury z listy albo paczki KSeF (numer, daty przesłania i przyjęcia).",
	)
	ksef_odtworzenie = fields.Boolean(
		string="Odtworzenie sprzedaży",
		copy=False,
		readonly=True,
		help="Zadanie odtworzenia faktur sprzedaży z KSeF (kreator „Odtwórz sprzedaż z KSeF”) – nie zmienia "
			 "stanu importu zakupów.",
	)
	ksef_wyjatek_blokady_ids = fields.Many2many(
		'account.lock_exception',
		'communication_log_ksef_wyjatek_blokady_rel', 'log_id', 'wyjatek_id',
		string="Wyjątki od daty blokady",
		copy=False,
		readonly=True,
		help="Czasowe wyjątki od daty blokady utworzone na czas odtwarzania; odwoływane po zakończeniu zadań.",
	)

	# ------------------------------------------------------------------
	# Zadania odtworzenia (kreator, etap 2)
	# ------------------------------------------------------------------
	def _ksef_zadanie_odtworzenia(self):
		"""Czy to zadanie odtworzenia sprzedaży (pole albo parametr zadania)."""
		self.ensure_one()
		params = self.ksef_import_params
		return bool(self.ksef_odtworzenie or (isinstance(params, dict) and params.get('odtworzenie')))

	@api.model
	def _ksef_odtworzenie_utworz_zadanie(self, ksef_config, provider, od_utc, do_utc, dziennik, wyjatki=None,
			filtry=None):
		"""Zadanie import_list odtworzenia: parametry z konfiguracji, nadpisane Subject1 / Issue / zakres / dziennik;
		filtry KSeF (InvoiceQueryFilters) zawsze z formType = FA (szablony modułu – FA(3))."""
		# filtr importu zakupów (#46) nie dotyczy odtworzenia – zawężenie z kreatora
		zadanie = self.with_context(ksef_bez_filtra_importu=True)._create_import_list_record(ksef_config, provider)
		if not zadanie:
			raise UserError(_("Nie udało się utworzyć zadania odtworzenia – szczegóły w logu serwera."))
		params = dict(zadanie.ksef_import_params or {})
		params.update({
			'subject_type': 'Subject1',
			'date_type': 'Issue',
			'date_from': ksef_utc_iso(od_utc),
			'date_to': ksef_utc_iso(do_utc),
			'journal_id': dziennik.id,
			'odtworzenie': True,
			'filtry': {'formType': 'FA', **(filtry or {})},
		})
		zadanie.write({
			'ksef_import_params': params,
			'ksef_odtworzenie': True,
			'ksef_wyjatek_blokady_ids': [(6, 0, (wyjatki or self.env['account.lock_exception']).ids)],
			'message': f"Odtworzenie sprzedaży z KSeF: {params['date_from']} – {params['date_to']}",
		})
		return zadanie

	def _ksef_odtworzenie_kontynuuj(self, od_utc):
		"""Limit stron / paczka ucięta: następne zadanie odtworzenia od miejsca przerwania (te same parametry).

		Data wystawienia w KSeF to dzień (issueDate) – kontynuacja od początku tego dnia w czasie polskim
		(faktury tego dnia już odtworzone lub zlecone są pomijane). Gdy to nie przesuwa początku zakresu
		(jeden dzień przekracza limit stron albo paczki), kontynuacji nie ma – opis w zadaniu."""
		self.ensure_one()
		params = self.ksef_import_params or {}
		od_zadania = _ksef_data_utc_odoo(params.get('date_from'))
		do_utc = _ksef_data_utc_odoo(params.get('date_to'))
		if params.get('date_type') == 'Issue':
			od_utc, _koniec = granice_utc(od_utc.date(), od_utc.date())
		if not od_utc or (od_zadania and od_utc <= od_zadania) or (do_utc and od_utc > do_utc):
			komunikat = _("Odtworzenie sprzedaży: bez kontynuacji – limit stron albo paczki osiągnięty w obrębie "
				"jednego dnia wystawienia (%s). Zwiększ limit stron albo pobierz ten dzień trybem paczek.") % (
				fields.Date.to_string(od_utc.date()) if od_utc else '-')
			_logger.warning("[KSeF] %s (zadanie %s)", komunikat, self.id)
			self.message = ((self.message or '') + '\n' + komunikat).strip()
			return self.browse()
		ksef_config = self.provider_id._get_ksef_config()
		dziennik = self.env['account.journal'].browse(params.get('journal_id')).exists()
		nastepne = self._ksef_odtworzenie_utworz_zadanie(
			ksef_config, self.provider_id, od_utc, do_utc, dziennik, self.ksef_wyjatek_blokady_ids,
			params.get('filtry'))
		_logger.info("[KSeF] Odtworzenie sprzedaży: kontynuacja zadania %s w zadaniu %s od %s",
			self.id, nastepne.id, od_utc)
		return nastepne

	@api.model
	def _ksef_odtworzenie_odwolaj_wyjatki(self):
		"""Odwołuje wyjątki od daty blokady, gdy wszystkie zadania odtworzenia z nimi i ich zlecenia są zakończone."""
		Wyjatek = self.env['account.lock_exception'].sudo()
		zadania = self.sudo().search([('ksef_odtworzenie', '=', True), ('ksef_wyjatek_blokady_ids', '!=', False)])
		aktywne = zadania.ksef_wyjatek_blokady_ids.filtered(lambda w: w.state == 'active')
		for wyjatek in aktywne:
			jego = zadania.filtered(lambda z: wyjatek in z.ksef_wyjatek_blokady_ids)
			wszystkie = jego | self.sudo().search([('parent_id', 'in', jego.ids)])
			if all(log._ksef_odtworzenie_zakonczony() for log in wszystkie):
				Wyjatek.browse(wyjatek.id).action_revoke()
				_logger.info("[KSeF] Odtworzenie sprzedaży zakończone – odwołany wyjątek od daty blokady %s", wyjatek.id)

	def _ksef_odtworzenie_zakonczony(self):
		self.ensure_one()
		return self.ksef_operation in ('completed', 'failed') or self.state in ('received', 'error', 'completed', 'failed')

	# ------------------------------------------------------------------
	# Kierunek
	# ------------------------------------------------------------------
	def _ksef_kierunek_odtworzenia(self):
		"""'sprzedaz' dla zlecenia z zadania importu faktur wystawionych (Subject1), inaczej 'zakup'."""
		if len(self) != 1:
			return KIERUNEK_ZAKUP
		for log in (self, self.parent_id):
			params = log.ksef_import_params if log else None
			if isinstance(params, dict) and params.get('subject_type') == 'Subject1':
				return KIERUNEK_SPRZEDAZ
		return KIERUNEK_ZAKUP

	def _ksef_odtwarzana_sprzedaz(self):
		return self._ksef_kierunek_odtworzenia() == KIERUNEK_SPRZEDAZ

	def _ksef_typ_podatkow(self):
		"""Rodzaj podatków przy odtwarzaniu pozycji (account.tax.type_tax_use)."""
		return 'sale' if self._ksef_odtwarzana_sprzedaz() else 'purchase'

	def _ksef_typy_dokumentu(self, korekta=None):
		"""Typy account.move kierunku: korekta None – oba, True – korekta, False – faktura."""
		if self._ksef_odtwarzana_sprzedaz():
			typy = ('out_invoice', 'out_refund')
		else:
			typy = ('in_invoice', 'in_refund')
		if korekta is None:
			return typy
		return (typy[1],) if korekta else (typy[0],)

	def _ksef_parametry_zadania(self):
		self.ensure_one()
		for log in (self, self.parent_id):
			params = log.ksef_import_params if log else None
			if isinstance(params, dict):
				return params
		return {}

	def _ksef_dziennik_odtworzenia(self):
		"""Dziennik faktury: sprzedaż – wskazany w zadaniu (kreator) albo pierwszy dziennik sprzedaży firmy;
		zakup – pierwszy dziennik zakupów (jak dotąd)."""
		self.ensure_one()
		Journal = self.env['account.journal']
		if self._ksef_odtwarzana_sprzedaz():
			journal_id = self._ksef_parametry_zadania().get('journal_id')
			if journal_id:
				journal = Journal.browse(journal_id).exists()
				if journal and journal.type == 'sale' and journal.company_id == self.company_id:
					return journal
			return Journal.search([('type', '=', 'sale'), ('company_id', '=', self.company_id.id)], limit=1)
		return Journal.search([('type', '=', 'purchase'), ('company_id', '=', self.company_id.id)], limit=1)

	# ------------------------------------------------------------------
	# Kontrole stron faktury sprzedaży
	# ------------------------------------------------------------------
	def _ksef_sprawdz_strony_sprzedazy(self, xml_root):
		"""Sprzedaż: sprzedawcą (Podmiot1) musi być firma logu, nabywcą (Podmiot2) – nie ona."""
		self.ensure_one()
		norm = self.env['account.move']._ksef_normalize_vat
		sprzedawca = norm(xml_root.xpath(
			"string(//*[local-name()='Podmiot1']/*[local-name()='DaneIdentyfikacyjne']/*[local-name()='NIP'])"
		))
		firma = norm(self.company_id.vat)
		if not firma:
			raise ValidationError(_("Firma %s nie ma NIP-u – nie można sprawdzić, czy jest sprzedawcą faktury.")
				% self.company_id.name)
		if sprzedawca != firma:
			raise ValidationError(_(
				"Sprzedawcą w fakturze jest NIP %(nip)s, nie firma %(firma)s (NIP %(vat)s) – "
				"faktura nie jest sprzedażą tej firmy."
			) % {'nip': sprzedawca or _('(brak)'), 'firma': self.company_id.name, 'vat': firma})
		nabywca = xml_root.xpath(
			"//*[local-name()='Podmiot2']/*[local-name()='DaneIdentyfikacyjne']/*[local-name()='NIP']/text()"
		)
		if nabywca and norm(nabywca[0]) == firma:
			raise ValidationError(_(
				"Nabywcą w fakturze jest firma %(firma)s (NIP %(vat)s) – faktura wystawiona samemu sobie "
				"nie jest odtwarzana."
			) % {'firma': self.company_id.name, 'vat': firma})

	# ------------------------------------------------------------------
	# Faktura już w Odoo bez numeru KSeF (etap 3)
	# ------------------------------------------------------------------
	def _ksef_faktura_w_odoo_bez_numeru(self, numer, typ_id, wartosc_id, nazwa):
		"""Faktura sprzedaży firmy logu bez numeru KSeF, zaksięgowana albo anulowana, o numerze (`name` albo
		`ref`) = `numer` i kontrahencie = nabywca: NIP / VAT UE partnera = identyfikator, a gdy nabywca nie ma
		NIP ani VAT UE – nazwa partnera = nazwa nabywcy. Zwraca fakturę albo pusty zbiór."""
		self.ensure_one()
		Move = self.env['account.move'].sudo()
		szukany = numer_porownawczy(numer)
		if not szukany:
			return Move
		fraza = (numer or '').strip()
		kandydaci = Move.search([
			('company_id', '=', self.company_id.id),
			('move_type', 'in', SPRZEDAZ_TYPY),
			('state', 'in', ('posted', 'cancel')),
			('ksef_number', 'in', (False, '')),
			'|', ('name', 'ilike', fraza), ('ref', 'ilike', fraza),
		], order='id')
		po_identyfikatorze = typ_id in ('Nip', 'VatUe') and identyfikator_porownawczy(wartosc_id)
		nazwa_n = numer_porownawczy(nazwa)
		for faktura in kandydaci:
			if szukany not in (numer_porownawczy(faktura.name), numer_porownawczy(faktura.ref)):
				continue
			partner = faktura.commercial_partner_id
			if po_identyfikatorze:
				if ten_sam_identyfikator(partner.vat, wartosc_id):
					return faktura
			elif nazwa_n and nazwa_n == numer_porownawczy(partner.name):
				return faktura
		return Move

	def _ksef_faktura_w_odoo_z_metadanych(self, metadane):
		"""Jak `_ksef_faktura_w_odoo_bez_numeru` – dane z metadanych listy / paczki KSeF."""
		nabywca = metadane.get('buyer') or {}
		identyfikator = nabywca.get('identifier') or {}
		return self._ksef_faktura_w_odoo_bez_numeru(metadane.get('invoiceNumber'),
			identyfikator.get('type'), identyfikator.get('value'), nabywca.get('name'))

	def _ksef_faktura_w_odoo_z_xml(self, xml_root):
		"""Jak `_ksef_faktura_w_odoo_bez_numeru` – dane z XML faktury (P_2, Podmiot2)."""
		def tekst(sciezka):
			return xml_root.xpath("string(%s)" % sciezka).strip()
		dane = "//*[local-name()='Podmiot2']/*[local-name()='DaneIdentyfikacyjne']/*[local-name()='%s']"
		nip, kod_ue, vat_ue = tekst(dane % 'NIP'), tekst(dane % 'KodUE'), tekst(dane % 'NrVatUE')
		if nip:
			typ, wartosc = 'Nip', nip
		elif vat_ue:
			typ, wartosc = 'VatUe', kod_ue + vat_ue
		else:
			typ, wartosc = 'Other' if tekst(dane % 'NrID') else 'None', ''
		return self._ksef_faktura_w_odoo_bez_numeru(tekst("//*[local-name()='Fa']/*[local-name()='P_2']"),
			typ, wartosc, tekst(dane % 'Nazwa'))

	def _ksef_wpis_faktura_w_odoo(self, faktura, ksef_number, metadane=None):
		"""Wpis w historii faktury z Odoo: w KSeF jest faktura o tym numerze – nie odtworzona (raz na numer KSeF)."""
		self.ensure_one()
		if not ksef_number or self.env['mail.message'].sudo().search_count([
				('model', '=', 'account.move'), ('res_id', '=', faktura.id),
				('body', 'ilike', ksef_number)], limit=1):
			return
		meta = metadane if isinstance(metadane, dict) else {}
		przyjecie = _data_utc(meta.get('acquisitionDate'))
		zadanie = self.parent_id or self
		wiersze = [
			_("ℹ️ <b>W KSeF jest faktura o tym numerze – nie została odtworzona</b>"),
			_("Faktura jest już w Odoo bez numeru KSeF (numer i kontrahent zgodne) – odtworzenie ją pominęło, "
			  "pola faktury bez zmian."),
			_("Numer KSeF: %s") % escape(ksef_number),
			_("Data przyjęcia w KSeF: %s") % (
				escape(fields.Datetime.to_string(fields.Datetime.context_timestamp(faktura, przyjecie)))
				if przyjecie else '-'),
			_("Zadanie importu: %s") % escape(zadanie.display_name),
		]
		faktura.with_context(ksef_bez_blokady=True).message_post(
			body=Markup("<br/>").join(Markup(w) for w in wiersze))

	# ------------------------------------------------------------------
	# Stan po odtworzeniu
	# ------------------------------------------------------------------
	def _ksef_wartosci_sprzedazy(self):
		"""Pola faktury sprzedaży przed utworzeniem: oznaczenie wysyłki i odtworzenia."""
		self.ensure_one()
		meta = self.ksef_metadane_faktury if isinstance(self.ksef_metadane_faktury, dict) else {}
		wartosci = {
			'ksef_odtworzona': True,
			'ksef_sent_state': 'success',
			'ksef_accepted_state': 'success',
		}
		przeslanie = _data_utc(meta.get('invoicingDate'))
		przyjecie = _data_utc(meta.get('acquisitionDate'))
		if przeslanie:
			wartosci['ksef_sent_date'] = przeslanie
		if przyjecie:
			wartosci['ksef_accepted_date'] = przyjecie
		return wartosci

	def _ksef_zaksieguj_odtworzona(self, invoice):
		"""Zaksięgowanie odtworzonej faktury sprzedaży z datą księgowania = datą wystawienia (P_1).

		Nie księguje, gdy data wystawienia jest w okresie zamkniętym datą blokady (Odoo przesunąłby datę
		księgowania na pierwszy otwarty okres) ani gdy Odoo zmieniłby datę z innego powodu. Każdy
		problem: faktura pozostaje projektem, opis w historii i zadanie „do wyjaśnienia”.
		Zwraca komunikat problemu (do historii) albo None.
		"""
		self.ensure_one()
		data = invoice.invoice_date
		if data and invoice.date != data:
			invoice.date = data
		problem = None
		if not data:
			problem = _("brak daty wystawienia (P_1)")
		else:
			blokady = invoice._get_violated_lock_dates(data, bool(invoice.line_ids.tax_ids))
			if blokady:
				problem = _(
					"data wystawienia %(data)s jest w okresie zamkniętym (data blokady %(blokada)s) – Odoo "
					"zaksięgowałby fakturę z inną datą. Odblokuj okres (np. wyjątek od daty blokady) i zaksięguj "
					"fakturę z datą wystawienia."
				) % {
					'data': fields.Date.to_string(data),
					'blokada': ", ".join(fields.Date.to_string(d) for d, _nazwa in blokady),
				}
		if not problem:
			try:
				with self.env.cr.savepoint():
					invoice.action_post()
					if invoice.date != data:
						raise ValidationError(_("Odoo zmienił datę księgowania na %s") % invoice.date)
			except Exception as e:
				invoice.invalidate_recordset()
				problem = str(e)
		if not problem:
			return None
		_logger.warning("Odtworzenie sprzedaży KSeF %s: faktura nie została zaksięgowana: %s",
			self.ksef_invoice_number, problem)
		invoice.sudo().activity_schedule(
			"mail.mail_activity_data_todo",
			summary=ZADANIE_DO_WYJASNIENIA,
			note=_("Faktura odtworzona z KSeF nie została zaksięgowana: %s") % problem,
			user_id=self._ksef_odpowiedzialny_odtworzenia().id,
		)
		return _("⚠️ <b>Faktura nie została zaksięgowana</b> i pozostaje projektem do wyjaśnienia: %s") % escape(problem)

	def _ksef_odpowiedzialny_odtworzenia(self):
		"""Odpowiedzialny za zadanie: autor zadania importu, gdy to zwykły użytkownik, inaczej administrator."""
		autor = (self.parent_id or self).create_uid
		if autor and not autor._is_superuser() and not autor.share and autor.active:
			return autor
		return self.env.ref('base.user_admin', raise_if_not_found=False) or self.env.user

	def _ksef_wpis_odtworzenia(self, invoice, p2, ostrzezenie=None):
		"""Wpis w historii faktury: numer KSeF, data przyjęcia, numer z dokumentu, zadanie importu."""
		self.ensure_one()
		data = invoice.ksef_accepted_date
		wiersze = [
			_("📥 <b>Faktura odtworzona z KSeF</b>"),
			_("Numer KSeF: %s") % escape(self.ksef_invoice_number or '-'),
			_("Data przyjęcia w KSeF: %s") % (
				escape(fields.Datetime.to_string(fields.Datetime.context_timestamp(invoice, data))) if data else '-'),
			_("Numer na dokumencie (P_2): %s") % escape(p2 or '-'),
			_("Zadanie importu: %s") % escape(self.parent_id.display_name or self.display_name),
		]
		if ostrzezenie:
			wiersze.append(ostrzezenie)
		invoice.message_post(body=Markup("<br/>").join(Markup(w) for w in wiersze))


class CommunicationProviderKsefOdtworzenie(models.Model):
	_inherit = 'communication.provider.ksef'

	def action_ksef_odtworz_sprzedaz(self):
		"""Kreator „Odtwórz sprzedaż z KSeF” (#44, etap 2) – Księgowość – Administrator."""
		self.ensure_one()
		if not self.env.user.has_group('account.group_account_manager'):
			raise UserError(_("Odtwarzanie sprzedaży z KSeF wymaga uprawnienia Księgowość – Administrator."))
		return {
			"type": "ir.actions.act_window", "res_model": "ksef.odtworzenie.sprzedazy.wizard", "view_mode": "form",
			"target": "new", "name": _("Odtwórz sprzedaż z KSeF"), "context": {"default_konfiguracja_id": self.id},
		}
