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
"""Faktura VAT RR (FA_RR(1), #49) – dziennik VAT RR i rolnik ryczałtowy (2.209).

Fakturę VAT RR (art. 116 ustawy o VAT) wystawia nabywca produktów rolnych: w Odoo to faktura
dostawcy w dzienniku zakupów oznaczonym „Faktury VAT RR (KSeF)”. O elementach interfejsu FA_RR
decyduje dziennik; partner „Rolnik ryczałtowy” tylko podpowiada dziennik na nowej fakturze.
Dziennik VAT RR nie jest dziennikiem domyślnym zwykłych faktur dostawcy.

2.210: uprawnienie `RRInvoicing` – rolnik wskazuje nabywcę w KSeF (uprawnienie podmiotowe; nabywca wystawia
we własnym kontekście). Stan na kontrahencie (zależny od firmy), sprawdzenie w KSeF
(`POST /permissions/query/authorizations/grants`, `queryType=Received`; wymaga CredentialsRead albo
CredentialsManage – przy dzienniku VAT RR CredentialsRead nie jest nadmiarowe). Ostrzeżenia bez blokady.

2.213: przebieg wysyłki jak sprzedaż – faktura VAT RR jest wystawiana przez firmę (_ksef_wystawiana):
weryfikacja, „Zatwierdź wysłanie”, UPO, blokada edycji po zatwierdzeniu i po wysyłce; menu „Faktury VAT RR”.

2.211: dane faktury VAT RR – podatki zryczałtowanego zwrotu („7% RR”, „6,5% RR”; funkcja podatków KSeF),
klasa/jakość produktu (P_6C), data nabycia (P_4A; różne daty pozycji – P_4AA), kwota słownie (P_12_2), kontrole przed wysyłką
(rolnik: NIP, adres; firma ≠ rolnik; szablon dziennika; podatek RR i P_6C pozycji; kurs przy walucie obcej).
"""
import logging
import re

from num2words import num2words

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .communication_provider_ksef_apiservice import ProviderKsefApiService

_logger = logging.getLogger(__name__)

# rodzaje dokumentów faktury VAT RR (faktura i korekta – nota dostawcy)
VAT_RR_MOVE_TYPES = ("in_invoice", "in_refund")

UPRAWNIENIE_RR = "RRInvoicing"
# podatki zryczałtowanego zwrotu (TStawkaPodatku FA_RR(1): 7, 6.5) – nazwa, stawka
PODATKI_RR = (("7% RR", 7.0), ("6,5% RR", 6.5))
WZOR_PODATKU_RR = "vz_kraj_23"		# zakup 23% z planu l10n_pl – konta i znaczniki VAT naliczonego

STANY_UPRAWNIENIA_RR = [
	("nieznane", "Nie wiadomo"),
	("nadane", "Nadane"),
	("brak", "Brak"),
]


def kwota_slownie(kwota, waluta="PLN"):
	"""Kwota słownie po polsku (P_12_2): „tysiąc dwieście trzydzieści cztery zł 56/100”.

	Złote – „zł”, inne waluty – kod ISO (np. „EUR”); ujemna – „minus …” (korekta).
	"""
	grosze_razem = int(round(abs(kwota) * 100))
	calosc, grosze = divmod(grosze_razem, 100)
	znak = "minus " if kwota < 0 and grosze_razem else ""
	jednostka = "zł" if (waluta or "PLN") == "PLN" else waluta
	return "%s%s %s %02d/100" % (znak, num2words(calosc, lang="pl"), jednostka, grosze)


class AccountTax(models.Model):
	_inherit = "account.tax"

	ksef_zwrot_rr = fields.Boolean(
		string="Zryczałtowany zwrot podatku (VAT RR)",
		copy=False,
		help="Podatek zakupu na fakturach VAT RR (FA_RR): kwota zwrotu podatku dla rolnika ryczałtowego. "
			 "Tworzony przez „Uzupełnij podatki KSeF”, gdy firma ma dziennik VAT RR.",
	)


class ProductTemplate(models.Model):
	_inherit = "product.template"

	ksef_rr_klasa = fields.Char(
		string="Klasa/jakość (VAT RR)",
		help="Oznaczenie klasy lub jakości produktu rolnego albo usługi rolniczej (P_6C faktury VAT RR). "
			 "Podpowiadane na pozycji faktury VAT RR.",
	)


class AccountMoveLine(models.Model):
	_inherit = "account.move.line"

	ksef_rr_klasa = fields.Char(
		string="Klasa/jakość (VAT RR)",
		compute="_compute_ksef_rr_klasa", store=True, readonly=False, precompute=True,
		help="P_6C faktury VAT RR – podpowiedź z produktu, do zmiany na pozycji.",
	)

	ksef_rr_data_nabycia = fields.Date(
		string="Data nabycia (P_4AA)",
		copy=False,
		help="Data nabycia tej pozycji, gdy pozycje faktury VAT RR mają różne daty (P_4AA). "
			 "Puste – data nabycia z nagłówka faktury.",
	)

	# pola wyliczane dla szablonu FA_RR(1) (bez zapisu w bazie)
	ksef_rr_nr_wiersza = fields.Integer(string="Nr wiersza VAT RR", compute="_compute_ksef_rr_xml")
	ksef_rr_stawka = fields.Char(string="Stawka zwrotu RR (P_9)", compute="_compute_ksef_rr_xml")
	ksef_rr_p4aa = fields.Date(string="P_4AA", compute="_compute_ksef_rr_xml")

	@api.depends_context("uid")
	def _compute_ksef_rr_xml(self):
		for line in self:
			move = line.move_id
			pozycje = move._ksef_rr_pozycje() if move else line.browse()
			line.ksef_rr_nr_wiersza = move._ksef_rr_numery_wierszy().get(line.id, 0) if move else 0
			podatek = move._ksef_rr_podatek(line) if move else False
			line.ksef_rr_stawka = ("%g" % podatek.amount) if podatek else False
			line.ksef_rr_p4aa = move._ksef_rr_daty_nabycia()[1].get(line, False) if move and line.id in pozycje.ids else False

	@api.depends("product_id")
	def _compute_ksef_rr_klasa(self):
		for line in self:
			line.ksef_rr_klasa = line.product_id.product_tmpl_id.ksef_rr_klasa or line.ksef_rr_klasa or False


class AccountJournal(models.Model):
	_inherit = "account.journal"

	ksef_vat_rr = fields.Boolean(
		string="Faktury VAT RR (KSeF)",
		copy=False,
		help="Dziennik zakupów faktur VAT RR (FA_RR) wystawianych przez firmę jako nabywcę produktów "
			 "rolnych od rolnika ryczałtowego. Faktury dostawcy w tym dzienniku mają przebieg faktury "
			 "VAT RR; dziennik nie jest wybierany domyślnie dla zwykłych faktur dostawcy.",
	)
	ksef_vat_rr_template_id = fields.Many2one(
		"xml.export.template",
		string="Szablon FA_RR",
		copy=False,
		help="Szablon XET faktury VAT RR (FA_RR) przypisywany fakturom w tym dzienniku.",
	)

	@api.constrains("ksef_vat_rr", "type")
	def _check_ksef_vat_rr(self):
		for journal in self:
			if journal.ksef_vat_rr and journal.type != "purchase":
				raise ValidationError(_(
					"Dziennik %(d)s: „Faktury VAT RR (KSeF)” można ustawić tylko w dzienniku zakupów.",
					d=journal.display_name,
				))


class ResPartner(models.Model):
	_inherit = "res.partner"

	ksef_rolnik_ryczaltowy = fields.Boolean(
		string="Rolnik ryczałtowy (faktury VAT RR)",
		help="Dostawca – rolnik ryczałtowy, dla którego firma wystawia faktury VAT RR (FA_RR). "
			 "Na nowej fakturze dostawcy podpowiada dziennik VAT RR.",
	)
	ksef_rr_uprawnienie = fields.Selection(
		STANY_UPRAWNIENIA_RR,
		string="Uprawnienie do faktur VAT RR w KSeF",
		company_dependent=True,
		default="nieznane",
		help="Czy rolnik wskazał firmę w KSeF jako uprawnioną do wystawiania faktur VAT RR (RRInvoicing). "
			 "Bez wskazania wystawianie faktur VAT RR w KSeF nie jest obowiązkowe. Stan zależny od firmy; "
			 "przycisk „Sprawdź w KSeF” albo wpis ręczny.",
	)
	ksef_rr_uprawnienie_data = fields.Datetime(
		string="Uprawnienie VAT RR sprawdzone",
		company_dependent=True,
		readonly=True,
	)

	def _ksef_rr_nip(self):
		self.ensure_one()
		nip = re.sub(r"[^0-9]", "", re.sub(r"^PL", "", (self.commercial_partner_id.vat or "").upper().strip()))
		if len(nip) != 10:
			raise UserError(_("Kontrahent %s nie ma 10-cyfrowego NIP – nie można sprawdzić uprawnienia w KSeF.")
				% self.commercial_partner_id.display_name)
		return nip

	def action_ksef_rr_sprawdz_uprawnienie(self):
		"""Sprawdzenie w KSeF, czy rolnik nadał firmie uprawnienie RRInvoicing."""
		self.ensure_one()
		rolnik = self.commercial_partner_id
		nip = rolnik._ksef_rr_nip()
		company = self.env.company
		konfiguracja = self.env["communication.provider.ksef"].sudo().search(
			[("company_id", "=", company.id)], order="id desc", limit=1)
		if not konfiguracja:
			raise UserError(_("Brak konfiguracji KSeF dla firmy %s.") % company.name)
		serwis = ProviderKsefApiService.bez_logu(konfiguracja)
		access = serwis.zaloguj_tokenem() if konfiguracja.auth_type == "ksef_token" else serwis.zaloguj_certyfikatem()
		response = serwis._make_request(
			"POST", "/permissions/query/authorizations/grants", bearer=access, surowa=True,
			params={"pageOffset": 0, "pageSize": 50},
			json={
				"queryType": "Received",
				"authorizingIdentifier": {"type": "Nip", "value": nip},
				"permissionTypes": [UPRAWNIENIE_RR],
			},
		)
		if response.status_code == 403:
			raise UserError(_(
				"KSeF odmówił dostępu (HTTP 403). Sprawdzenie uprawnień rolnika wymaga uprawnienia "
				"„przeglądanie uprawnień” (CredentialsRead) tokenu KSeF albo logowania certyfikatem właściciela. "
				"Stan możesz też ustawić ręcznie."))
		if response.status_code != 200:
			raise UserError(_("KSeF: sprawdzenie uprawnienia VAT RR – HTTP %s.") % response.status_code)
		dane = response.json() or {}
		nadane = any(
			g.get("authorizationScope") == UPRAWNIENIE_RR
			and (g.get("authorizingEntityIdentifier") or {}).get("value") == nip
			for g in dane.get("authorizationGrants") or []
		)
		stan = "nadane" if nadane else "brak"
		rolnik.sudo().write({"ksef_rr_uprawnienie": stan, "ksef_rr_uprawnienie_data": fields.Datetime.now()})
		opis = dict(STANY_UPRAWNIENIA_RR)[stan]
		rolnik.message_post(body=_("Uprawnienie do faktur VAT RR w KSeF (firma %(f)s): %(s)s.",
			f=company.name, s=opis))
		return {
			"type": "ir.actions.client", "tag": "display_notification",
			"params": {
				"title": _("Uprawnienie VAT RR"),
				"message": _("%(r)s: %(s)s.", r=rolnik.display_name, s=opis),
				"type": "success" if nadane else "warning",
				"next": {"type": "ir.actions.act_window_close"},
			},
		}


class AccountMove(models.Model):
	_inherit = "account.move"

	# 2.221: TypKorekty 4 – tylko faktura VAT RR (TTypKorekty schematu FA_RR(1))
	ksef_correction_type = fields.Selection(selection_add=[
		("4", "Korekta skutkująca w dacie dokonania zwrotu całości lub części należności (VAT RR)"),
	], ondelete={"4": "set default"})

	ksef_vat_rr = fields.Boolean(
		string="Faktura VAT RR",
		compute="_compute_ksef_vat_rr",
		help="Faktura dostawcy w dzienniku „Faktury VAT RR (KSeF)” – przebieg faktury VAT RR (FA_RR).",
	)
	ksef_rr_data_nabycia = fields.Date(
		string="Data nabycia (P_4A)",
		copy=False,
		help="Faktyczna data nabycia produktów rolnych lub wykonania usługi rolniczej (zwykle dzień odbioru "
			 "albo wydania towaru), gdy jest wspólna dla wszystkich pozycji. Puste – bez P_4A.",
	)
	ksef_rr_p4a = fields.Date(string="P_4A", compute="_compute_ksef_rr_xml")
	ksef_rr_kwota_slownie = fields.Char(string="Kwota słownie (P_12_2)", compute="_compute_ksef_rr_xml")
	ksef_vat_rr_ostrzezenie = fields.Text(
		string="Ostrzeżenie: faktura VAT RR",
		compute="_compute_ksef_vat_rr_ostrzezenie",
	)

	@api.depends("move_type", "state", "journal_id.ksef_vat_rr", "partner_id", "xml_export_template_id", "ksef_number",
		"partner_id.commercial_partner_id.ksef_rolnik_ryczaltowy",
		"partner_id.commercial_partner_id.ksef_rr_uprawnienie")
	def _compute_ksef_vat_rr_ostrzezenie(self):
		for move in self:
			move.ksef_vat_rr_ostrzezenie = "\n".join(move._ksef_vat_rr_ostrzezenia()) or False

	def _ksef_szablon_fa_rr(self):
		"""2.215: szablon faktury to szablon FA_RR (nazwa albo szablon dziennika VAT RR)."""
		self.ensure_one()
		szablon = self.xml_export_template_id
		if not szablon:
			return False
		if "fa_rr" in (szablon.name or "").lower():
			return True
		return bool(self.env["account.journal"].sudo().search_count(
			[("ksef_vat_rr_template_id", "=", szablon.id)], limit=1))

	def _ksef_vat_rr_ostrzezenia(self):
		"""Ostrzeżenia VAT RR (bez blokady): dziennik a rolnik, uprawnienie RRInvoicing."""
		self.ensure_one()
		if self.move_type not in VAT_RR_MOVE_TYPES or self.state == "cancel" or not self.partner_id:
			return []
		rolnik = self.partner_id.commercial_partner_id
		if not self._ksef_vat_rr():
			if rolnik.ksef_rolnik_ryczaltowy and self.move_type == "in_invoice" and self.state == "draft":
				return [_("Dostawca %s jest rolnikiem ryczałtowym – czy to faktura VAT RR? "
					"Faktury VAT RR wystawia się w dzienniku VAT RR.") % rolnik.display_name]
			if self.state == "posted" and (rolnik.ksef_rolnik_ryczaltowy or self._ksef_szablon_fa_rr()):
				return [_("Faktura nie jest w dzienniku VAT RR, więc nie zostanie wysłana do KSeF jako faktura "
					"VAT RR (FA_RR). Faktury VAT RR wystawia się w dzienniku zakupów z zaznaczonym "
					"„Faktury VAT RR (KSeF)”; dziennika zaksięgowanej faktury nie można zmienić.")]
			return []
		ostrzezenia = []
		if self.ksef_number:  # 2.216: faktura przyjęta przez KSeF – uprawnienie było
			return ostrzezenia
		if not rolnik.ksef_rolnik_ryczaltowy:
			ostrzezenia.append(_("Dostawca %s nie jest oznaczony jako rolnik ryczałtowy, a faktura jest w dzienniku "
				"VAT RR.") % rolnik.display_name)
		stan = rolnik.with_company(self.company_id).ksef_rr_uprawnienie or "nieznane"
		if stan == "brak":
			ostrzezenia.append(_("Rolnik %s nie wskazał firmy w KSeF do wystawiania faktur VAT RR – wystawienie "
				"w KSeF nie jest obowiązkowe, a KSeF może odrzucić fakturę.") % rolnik.display_name)
		elif stan == "nieznane":
			ostrzezenia.append(_("Nie wiadomo, czy rolnik %s wskazał firmę w KSeF do wystawiania faktur VAT RR – "
				"sprawdź uprawnienie („Sprawdź w KSeF”).") % rolnik.display_name)
		return ostrzezenia

	def _ksef_wystawiana(self):
		"""Faktura VAT RR wystawia nabywca (firma) – przebieg wysyłki jak faktura sprzedaży."""
		return super()._ksef_wystawiana() or self._ksef_vat_rr()

	def _ksef_business_warnings(self):
		return super()._ksef_business_warnings() + self._ksef_vat_rr_ostrzezenia()

	def _ksef_business_errors(self):
		return super()._ksef_business_errors() + self._ksef_vat_rr_bledy()

	# ------------------------------------------------------------------
	# 2.221: korekta KOR_VAT_RR – jak korekta FA(3): nota techniczna (odwrócenie, poza KSeF)
	# i faktura korygująca w szkicu w dzienniku VAT RR, pozycje „przed” i „po”
	# ------------------------------------------------------------------
	def _ksef_korekta_warunki(self):
		self.ensure_one()
		if not self._ksef_vat_rr():
			return super()._ksef_korekta_warunki()
		if self.move_type != "in_invoice" or self.state != "posted" or not self.ksef_number:
			raise UserError(_("Korektę można utworzyć tylko dla zatwierdzonej faktury VAT RR przyjętej przez KSeF "
				"(z numerem KSeF)."))

	@api.model
	def _ksef_rr_dziennik_noty(self, company):
		"""Dziennik noty technicznej VAT RR: dziennik zakupów spoza VAT RR (nota nie bierze numeru faktury VAT RR)."""
		return self.env["account.journal"].search([
			*self.env["account.journal"]._check_company_domain(company),
			("type", "=", "purchase"),
			("ksef_vat_rr", "=", False),
		], limit=1)

	def _ksef_korekta_dzienniki(self, dziennik=None, dziennik_noty=None):
		self.ensure_one()
		if not self._ksef_vat_rr():
			return super()._ksef_korekta_dzienniki(dziennik, dziennik_noty)
		dziennik = dziennik or self.journal_id
		dziennik_noty = dziennik_noty or self._ksef_rr_dziennik_noty(self.company_id)
		if not dziennik.ksef_vat_rr:
			raise UserError(_("Faktura korygująca VAT RR musi być w dzienniku VAT RR (%s).") % dziennik.display_name)
		if not dziennik_noty or dziennik_noty.ksef_vat_rr or dziennik_noty.type != "purchase":
			raise UserError(_("Nota techniczna korekty VAT RR musi być w dzienniku zakupów spoza VAT RR "
				"(np. „Noty techniczne VAT RR”) – nie zabiera wtedy numeru z numeracji faktur VAT RR."))
		return dziennik, dziennik_noty

	def _ksef_korekta_szablon(self):
		self.ensure_one()
		if not self._ksef_vat_rr():
			return super()._ksef_korekta_szablon()
		return self.journal_id.ksef_vat_rr_template_id or self.xml_export_template_id

	def _ksef_korekta_przyczyna_w_ref(self):
		return False if self._ksef_vat_rr() else super()._ksef_korekta_przyczyna_w_ref()

	def _get_ksef_correction_type(self):
		self.ensure_one()
		if self._ksef_vat_rr():
			return "KOR_VAT_RR"
		return super()._get_ksef_correction_type()

	def action_create_ksef_correction(self, przyczyna=None, typ_korekty=None, data=None, dziennik=None,
			dziennik_noty=None):
		if typ_korekty == "4" and not self._ksef_vat_rr():
			raise UserError(_("Typ skutku korekty 4 (w dacie dokonania zwrotu) jest tylko dla faktur VAT RR."))
		akcja = super().action_create_ksef_correction(przyczyna=przyczyna, typ_korekty=typ_korekty, data=data,
			dziennik=dziennik, dziennik_noty=dziennik_noty)
		if self._ksef_vat_rr():
			korekta = self.browse(akcja["res_id"])
			# daty nabycia (P_4A / P_4AA) nie są kopiowane z faktury – w korekcie jak w fakturze korygowanej
			korekta.ksef_rr_data_nabycia = self.ksef_rr_data_nabycia
			for line in korekta.invoice_line_ids.filtered("ksef_corrected_line_id"):
				line.ksef_rr_data_nabycia = line.ksef_corrected_line_id.ksef_rr_data_nabycia
		return akcja

	@api.depends_context("uid")
	def _compute_ksef_rr_xml(self):
		for move in self:
			if move._ksef_vat_rr():
				move.ksef_rr_p4a = move._ksef_rr_daty_nabycia()[0]
				move.ksef_rr_kwota_slownie = move._ksef_rr_kwota_slownie()
			else:
				move.ksef_rr_p4a = False
				move.ksef_rr_kwota_slownie = False

	def _ksef_rr_pozycje(self):
		"""Pozycje faktury VAT RR w kolejności jak na fakturze (FakturaRRWiersz)."""
		return self.invoice_line_ids.filtered(lambda l: l.display_type == "product").sorted(
			key=lambda l: (l.sequence, l.id))

	def _ksef_rr_podatek(self, line):
		"""Podatek zwrotu RR pozycji albo pusty rekord."""
		return line.tax_ids.filtered("ksef_zwrot_rr")[:1]

	def _ksef_rr_daty_nabycia(self):
		"""Daty nabycia do XML: (P_4A albo False, {pozycja: P_4AA}).

		Wspólna data (wszystkie pozycje z tą samą datą, pozycje bez daty – z nagłówka) – P_4A, bez P_4AA.
		Różne daty – P_4AA na każdej pozycji (pozycja bez daty bierze datę z nagłówka), bez P_4A.
		"""
		self.ensure_one()
		pozycje = self._ksef_rr_pozycje()
		daty = {line: line.ksef_rr_data_nabycia or self.ksef_rr_data_nabycia for line in pozycje}
		rozne = set(daty.values())
		if len(rozne) <= 1:
			return (next(iter(rozne)) if rozne else False) or False, {}
		return False, daty

	def _ksef_rr_kwota_slownie(self):
		"""P_12_2; korekta KOR_VAT_RR – różnica należności ogółem (2.221)."""
		self.ensure_one()
		return kwota_slownie(self.amount_total - self.ksef_corrects_move_id.amount_total, self.currency_id.name)

	def _ksef_rr_numery_wierszy(self):
		"""{id pozycji: NrWierszaFa} – 1..n w kolejności z faktury; korekta KOR_VAT_RR (2.221): pozycja „po”
		dostaje numer pozycji korygowanej, pozycje dodane w korekcie – kolejne numery."""
		self.ensure_one()
		pozycje = self._ksef_rr_pozycje()
		if self.ksef_rodzaj_faktury != "KOR_VAT_RR" or not self.ksef_corrects_move_id:
			return {line.id: nr for nr, line in enumerate(pozycje, 1)}
		pierwotne = self.ksef_corrects_move_id._ksef_rr_numery_wierszy()
		numery = {line.id: pierwotne[line.ksef_corrected_line_id.id] for line in pozycje
			if line.ksef_corrected_line_id.id in pierwotne}
		nastepny = max(pierwotne.values(), default=0)
		for line in pozycje:
			if line.id not in numery:
				nastepny += 1
				numery[line.id] = nastepny
		return numery

	def _ksef_rr_korekta_pozycje(self):
		"""FakturaRRWiersz korekty KOR_VAT_RR (2.221): para [przed, po] dla pozycji korygowanej, [po] dla pozycji
		dodanej, [przed] dla pozycji usuniętej z korekty; kolejność wg NrWierszaFa."""
		self.ensure_one()
		Line = self.env["account.move.line"]
		pierwotna = self.ksef_corrects_move_id
		numery = self._ksef_rr_numery_wierszy()
		numery_pierwotne = pierwotna._ksef_rr_numery_wierszy() if pierwotna else {}
		grupy = []
		uzyte = Line
		for idx, line in enumerate(self._ksef_rr_pozycje()):
			orig = line.ksef_corrected_line_id
			if orig and orig.id in numery_pierwotne:
				uzyte |= orig
				grupy.append((numery[line.id], idx, orig | line))
			else:
				grupy.append((numery[line.id], idx, line))
		if pierwotna:
			for orig in pierwotna._ksef_rr_pozycje() - uzyte:
				grupy.append((numery_pierwotne[orig.id], -1, orig))
		wynik = Line
		for _nr, _idx, linie in sorted(grupy, key=lambda g: (g[0], g[1])):
			wynik += linie
		# szablon: wiersz spoza korekty (faktury korygowanej) = „stan przed” (StanPrzed)
		return wynik.with_context(ksef_rr_korekta_id=self.id)

	def _ksef_vat_rr_bledy(self):
		"""Błędy blokujące wysyłkę faktury VAT RR (FA_RR)."""
		self.ensure_one()
		if not self._ksef_vat_rr():
			return []
		bledy = []
		rolnik = self.partner_id.commercial_partner_id
		nip = re.sub(r"[^0-9]", "", re.sub(r"^PL", "", (rolnik.vat or "").upper().strip()))
		if len(nip) != 10:
			bledy.append(_("Rolnik %s: brak 10-cyfrowego NIP (Podmiot1 faktury VAT RR).") % rolnik.display_name)
		elif nip == re.sub(r"[^0-9]", "", re.sub(r"^PL", "", (self.company_id.vat or "").upper())):
			bledy.append(_("Rolnik %s ma ten sam NIP co firma – faktury VAT RR firma nie wystawia sobie.")
				% rolnik.display_name)
		if not (rolnik.ksef_address_line and rolnik.country_id):
			bledy.append(_("Rolnik %s: brak adresu albo kraju (Podmiot1/Adres faktury VAT RR).") % rolnik.display_name)
		if not self.journal_id.ksef_vat_rr_template_id:
			bledy.append(_("Dziennik %s nie ma szablonu FA_RR.") % self.journal_id.display_name)
		for line in self._ksef_rr_pozycje():
			opis = line.name or line.product_id.display_name or _("pozycja")
			podatki_rr = line.tax_ids.filtered("ksef_zwrot_rr")
			if len(podatki_rr) != 1 or len(line.tax_ids) != 1:
				bledy.append(_("Pozycja „%(opis)s”: wymagany dokładnie jeden podatek zryczałtowanego zwrotu "
					"(np. „7%% RR”).", opis=opis))
			if not (line.ksef_rr_klasa or "").strip():
				bledy.append(_("Pozycja „%(opis)s”: brak klasy/jakości (P_6C).", opis=opis))
		_wspolna, daty_pozycji = self._ksef_rr_daty_nabycia()
		if daty_pozycji and not all(daty_pozycji.values()):
			bledy.append(_("Pozycje mają różne daty nabycia (P_4AA) – uzupełnij datę na każdej pozycji "
				"albo datę nabycia na fakturze."))
		if self.currency_id != self.company_id.currency_id and not self.invoice_currency_rate:
			bledy.append(_("Faktura VAT RR w walucie %s: brak kursu waluty (przeliczenie na PLN wg art. 31a).")
				% self.currency_id.name)
		return bledy

	def action_ksef_rr_sprawdz_uprawnienie(self):
		self.ensure_one()
		if not self.partner_id:
			raise UserError(_("Faktura nie ma dostawcy."))
		return self.partner_id.with_company(self.company_id).action_ksef_rr_sprawdz_uprawnienie()

	@api.depends("move_type", "journal_id.ksef_vat_rr")
	def _compute_ksef_vat_rr(self):
		for move in self:
			move.ksef_vat_rr = move._ksef_vat_rr()

	def _ksef_vat_rr(self):
		"""Faktura VAT RR: faktura lub nota dostawcy w dzienniku VAT RR."""
		self.ensure_one()
		return self.move_type in VAT_RR_MOVE_TYPES and bool(self.journal_id.ksef_vat_rr)

	@api.model
	def _ksef_dziennik_vat_rr(self, company):
		return self.env["account.journal"].search([
			*self.env["account.journal"]._check_company_domain(company),
			("type", "=", "purchase"),
			("ksef_vat_rr", "=", True),
		], limit=1)

	def _search_default_journal(self):
		"""Zwykła faktura dostawcy nie dostaje domyślnie dziennika VAT RR (pierwszy wg kolejności)."""
		journal = super()._search_default_journal()
		if self.env.context.get("ksef_vat_rr_domyslny") and self.is_purchase_document(include_receipts=True) \
				and not self.env.context.get("default_journal_id"):
			# menu „Faktury VAT RR”: nowa faktura w dzienniku VAT RR
			dziennik = self._ksef_dziennik_vat_rr(self.company_id or self.env.company)
			if dziennik:
				return dziennik
		if journal.ksef_vat_rr and self.is_purchase_document(include_receipts=True) \
				and not self.env.context.get("default_journal_id"):
			company = self.company_id or self.env.company
			inny = self.env["account.journal"].search([
				*self.env["account.journal"]._check_company_domain(company),
				("type", "=", journal.type),
				("ksef_vat_rr", "=", False),
			], limit=1)
			if inny:
				return inny
		return journal

	@api.onchange("partner_id")
	def _onchange_partner_ksef_vat_rr(self):
		"""Rolnik ryczałtowy na nowej fakturze dostawcy – podpowiedź dziennika VAT RR (można zmienić)."""
		if self.state != "draft" or self.move_type != "in_invoice" or self.journal_id.ksef_vat_rr:
			return
		if not self.partner_id.commercial_partner_id.ksef_rolnik_ryczaltowy:
			return
		dziennik = self._ksef_dziennik_vat_rr(self.company_id or self.env.company)
		if dziennik:
			self.journal_id = dziennik

	@api.onchange("journal_id")
	def _onchange_journal_ksef_vat_rr(self):
		"""Dziennik VAT RR – szablon FA_RR z dziennika."""
		if self.state == "draft" and self._ksef_vat_rr() and self.journal_id.ksef_vat_rr_template_id:
			self.xml_export_template_id = self.journal_id.ksef_vat_rr_template_id

	def write(self, vals):
		wynik = super().write(vals)
		if vals.get("ksef_number"):
			self._ksef_rr_przyjeta()
		return wynik

	def _ksef_rr_przyjeta(self):
		"""2.216: faktura VAT RR przyjęta przez KSeF (numer KSeF) – rolnik nadał uprawnienie RRInvoicing."""
		for move in self.filtered(lambda m: m.ksef_number and m._ksef_vat_rr()):
			rolnik = move.partner_id.commercial_partner_id.with_company(move.company_id).sudo()
			if rolnik.ksef_rr_uprawnienie != "nadane":
				rolnik.write({"ksef_rr_uprawnienie": "nadane", "ksef_rr_uprawnienie_data": fields.Datetime.now()})
				rolnik.message_post(body=_("Uprawnienie do faktur VAT RR: Nadane – KSeF przyjął fakturę VAT RR %s.")
					% move.name)

	def _post(self, soft=True):
		"""2.216: odnośnik płatności faktury VAT RR – numer faktury (nie numer KSeF)."""
		zatwierdzone = super()._post(soft=soft)
		for move in zatwierdzone.filtered(lambda m: m._ksef_vat_rr() and not m.payment_reference):
			move.payment_reference = move.name
		return zatwierdzone

	@api.model_create_multi
	def create(self, vals_list):
		for vals in vals_list:
			if vals.get("xml_export_template_id") or not vals.get("journal_id"):
				continue
			if (vals.get("move_type") or self.env.context.get("default_move_type")) not in VAT_RR_MOVE_TYPES:
				continue
			dziennik = self.env["account.journal"].browse(vals["journal_id"])
			if dziennik.ksef_vat_rr and dziennik.ksef_vat_rr_template_id:
				vals["xml_export_template_id"] = dziennik.ksef_vat_rr_template_id.id
		return super().create(vals_list)


class CommunicationProviderKsefVatRr(models.Model):
	_inherit = "communication.provider.ksef"

	def _ksef_ma_dziennik_vat_rr(self):
		self.ensure_one()
		company = self.company_id or self.env.company
		return bool(self.env["account.journal"].sudo().search_count([
			("company_id", "=", company.id), ("ksef_vat_rr", "=", True)], limit=1))

	def _ksef_token_nadmiarowe(self):
		nadmiarowe = super()._ksef_token_nadmiarowe()
		if self._ksef_ma_dziennik_vat_rr():
			nadmiarowe = tuple(k for k in nadmiarowe if k != "CredentialsRead")
		return nadmiarowe

	def _ksef_token_uwagi_dodatkowe(self, kody):
		uwagi = super()._ksef_token_uwagi_dodatkowe(kody)
		if self._ksef_ma_dziennik_vat_rr() and not {"CredentialsRead", "CredentialsManage"} & set(kody):
			uwagi.append(_("Zalecane uprawnienie „przeglądanie uprawnień” (CredentialsRead) – potrzebne do sprawdzania "
				"w KSeF, czy rolnik wskazał firmę do wystawiania faktur VAT RR."))
		return uwagi


class ResCompanyPodatkiRr(models.Model):
	_inherit = "res.company"

	def _ksef_ma_dziennik_vat_rr(self):
		self.ensure_one()
		return bool(self.env["account.journal"].sudo().search_count([
			("company_id", "=", self.id), ("ksef_vat_rr", "=", True)], limit=1))

	def _ksef_uzupelnij_podatki(self):
		"""Funkcja podatków KSeF; gdy firma ma dziennik VAT RR – także podatki zryczałtowanego zwrotu."""
		raport = super()._ksef_uzupelnij_podatki()
		linie = [r for r in (firma._ksef_uzupelnij_podatki_rr() for firma in self) if r]
		return "\n\n".join([raport] + linie) if linie else raport

	def _ksef_grupa_podatku_rr(self, nazwa, wzor):
		"""2.216: grupa podatków „VAT RR 7%” / „VAT RR 6,5%” (kopia grupy wzoru – te same konta), bez wzoru pusta."""
		self.ensure_one()
		nazwa_grupy = "VAT RR " + nazwa.replace(" RR", "")
		Grupa = self.env["account.tax.group"].sudo()
		grupa = Grupa.search([("company_id", "=", self.id), ("name", "=", nazwa_grupy)], limit=1)
		if grupa or not wzor:
			return grupa
		grupa = wzor.sudo().copy({"name": nazwa_grupy})
		grupa.update_field_translations("name", {kod: nazwa_grupy for kod, _n in self.env["res.lang"].get_installed()})
		return grupa

	def _ksef_uzupelnij_podatki_rr(self):
		"""Podatki „7% RR” i „6,5% RR” (zakup, na wzór 23% z planu l10n_pl). Raport albo pusty tekst."""
		self.ensure_one()
		if not self._ksef_ma_dziennik_vat_rr():
			return ""
		Podatek = self.env["account.tax"].sudo().with_context(active_test=False)
		utworzone, pominiete = [], []
		for nazwa, stawka in PODATKI_RR:
			istniejacy = Podatek.search([("company_id", "=", self.id), ("type_tax_use", "=", "purchase"),
				("name", "=", nazwa)], limit=1)
			if istniejacy:
				if not istniejacy.ksef_zwrot_rr:
					istniejacy.ksef_zwrot_rr = True
				grupa = self._ksef_grupa_podatku_rr(nazwa, istniejacy.tax_group_id)
				if grupa and istniejacy.tax_group_id != grupa:
					istniejacy.tax_group_id = grupa
					utworzone.append(_("„%(n)s” – grupa podatków „%(g)s”", n=nazwa, g=grupa.name))
				continue
			wzor = self._ksef_podatek_planu(WZOR_PODATKU_RR).sudo()
			if not wzor:
				pominiete.append(_("„%s” – brak wzoru (plan kont bez l10n_pl)") % nazwa)
				continue
			nowy = wzor.copy({"name": nazwa, "amount": stawka, "active": True, "ksef_zwrot_rr": True,
				"tax_group_id": self._ksef_grupa_podatku_rr(nazwa, wzor.tax_group_id).id})
			self._ksef_ustaw_nazwe(nowy, nazwa)
			utworzone.append(_("„%(n)s” (wzór: „%(w)s” – sprawdź konta i znaczniki raportu VAT)", n=nazwa, w=wzor.name))
		if not (utworzone or pominiete):
			return ""
		linie = [_("Faktury VAT RR – firma: %s", self.name)]
		if utworzone:
			linie += [_("Utworzone:")] + ["- " + x for x in utworzone]
		if pominiete:
			linie += [_("Pominięte:")] + ["- " + x for x in pominiete]
		raport = "\n".join(linie)
		_logger.info("[KSeF] Podatki VAT RR: %s", raport)
		return raport
