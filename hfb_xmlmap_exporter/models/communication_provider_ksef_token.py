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
"""Token KSeF (#30, 2.67): uwierzytelnianie tokenem z Aplikacji Podatnika KSeF i sprawdzanie jego uprawnień.

Token KSeF ma niezmienny zestaw uprawnień nadany przy generowaniu (ksef-docs `tokeny-ksef.md`). Po każdym
zalogowaniu tokenem moduł odczytuje token z KSeF (`GET /tokens/rev2/{ref}`, bez CredentialsRead – changelog 2.10.1)
i zapisuje status, ważność i uprawnienia w konfiguracji. Wymagane: wysyłka faktur (InvoiceWrite) i odbiór faktur
(InvoiceRead) – wg OpenAPI sesja/wysyłka/UPO wymagają InvoiceWrite, import InvoiceRead. Introspection zalecane,
uprawnienia administracyjne – ostrzeżenie. Logowanie: ProviderKsefApiService._auth_ksef_token().

Budowa tokenu (obserwacja na KSeF TE 2026-12-13, nie z dokumentacji): `numer-referencyjny|nip-NNNNNNNNNN|…|sekret`.
"""
import logging
import re
from datetime import datetime, timedelta, timezone

from markupsafe import Markup

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

from .communication_provider_ksef_certinfo import DNI_OSTRZEZENIA

_logger = logging.getLogger(__name__)

# pole konfiguracji -> kod uprawnienia KSeF (TokenPermissionType); etykiety jak w Aplikacji Podatnika KSeF
KSEF_TOKEN_UPRAWNIENIA = {
	"ksef_token_invoice_write": "InvoiceWrite",
	"ksef_token_invoice_read": "InvoiceRead",
	"ksef_token_credentials_read": "CredentialsRead",
	"ksef_token_credentials_manage": "CredentialsManage",
	"ksef_token_subunit_manage": "SubunitManage",
	"ksef_token_introspection": "Introspection",
}
NAZWY_UPRAWNIEN = {
	"InvoiceWrite": "wystawianie faktur",
	"InvoiceRead": "przeglądanie faktur",
	"CredentialsRead": "przeglądanie uprawnień",
	"CredentialsManage": "zarządzanie uprawnieniami",
	"SubunitManage": "zarządzanie jednostkami podrzędnymi",
	"Introspection": "przeglądanie historii sesji (generowanie UPO)",
}
WYMAGANE = {"export": "InvoiceWrite", "import": "InvoiceRead"}		# kierunek logu -> uprawnienie
ZALECANE = ("Introspection",)
NADMIAROWE = ("CredentialsRead", "CredentialsManage", "SubunitManage")
STATUS_AKTYWNY = "Active"
STATUSY_TOKENU = {		# TokenStatusRev2Code (open-api.json) -> opis
	"Active": "aktywny", "Pending": "w trakcie aktywacji", "Revoking": "w trakcie unieważniania",
	"Revoked": "unieważniony", "Failed": "nieudana aktywacja", "NotYetActive": "jeszcze nieaktywny",
	"AwaitingApproval": "oczekuje na zatwierdzenie", "ApprovalExpired": "minął termin zatwierdzenia",
	"Expired": "wygasły",
	"FutureValue": "nieznany (status spoza słownika KSeF)",
}
MAKS_DNI_TOKENU = 365		# POST /tokens/rev2: validTo najpóźniej 365 dni po validFrom
DNI_TOKENU = 90			# domyślna ważność (jak bez validTo)
GODZINY_ZATWIERDZENIA = 24		# AwaitingApproval -> ApprovalExpired
STATUS_NIEZNANY = "FutureValue"		# open-api.json: rzeczywisty kod w `rawCode`
ZADANIE_TOKEN = {"wygasa": "Token KSeF wygasa", "blad": "Token KSeF nieważny"}		# stan -> tytuł zadania (#30)
ZADANIE_ZATWIERDZ = "Zatwierdź nowy token KSeF"		# automatyczne odnowienie (#30, etap C)
AUTO_DNI = 30			# domyślnie: odnowienie 30 dni przed końcem ważności (jak próg ostrzeżenia)
AUTO_MAKS_PROB = 3		# najwyżej 3 automatyczne próby na jedno odnowienie (limit 100 tokenów na kontekst)


def rozbierz_token(token):
	"""(numer referencyjny, NIP) z tokenu KSeF albo (None, None), gdy budowa inna niż obserwowana."""
	czesci = (token or "").strip().split("|")
	if len(czesci) < 3 or not czesci[1].startswith("nip-"):
		return None, None
	return czesci[0], czesci[1][4:]


class CommunicationProviderKsefToken(models.Model):
	_inherit = "communication.provider.ksef"

	ksef_token = fields.Char(string="Token KSeF", groups="base.group_system", copy=False,
		help="Token wygenerowany w Aplikacji Podatnika KSeF (Tokeny → Generuj token) dla NIP-u firmy.")
	ksef_token_ref = fields.Char(string="Numer referencyjny tokenu", readonly=True, copy=False)
	ksef_token_opis = fields.Char(string="Opis tokenu", readonly=True, copy=False)
	ksef_token_status = fields.Char(string="Status tokenu", readonly=True, copy=False)
	ksef_token_waznosc_od = fields.Datetime(string="Ważny od", readonly=True, copy=False)
	ksef_token_waznosc_do = fields.Datetime(string="Ważny do", readonly=True, copy=False)
	ksef_token_sprawdzono = fields.Datetime(string="Sprawdzono w KSeF", readonly=True, copy=False)

	# uprawnienia odczytane z KSeF (dawniej zaznaczane ręcznie – 2.57)
	ksef_token_invoice_write = fields.Boolean(string="Wystawianie faktur", readonly=True, copy=False)
	ksef_token_invoice_read = fields.Boolean(string="Przeglądanie faktur", readonly=True, copy=False)
	ksef_token_credentials_read = fields.Boolean(string="Przeglądanie uprawnień", readonly=True, copy=False)
	ksef_token_credentials_manage = fields.Boolean(string="Zarządzanie uprawnieniami", readonly=True, copy=False)
	ksef_token_subunit_manage = fields.Boolean(string="Zarządzanie jednostkami podrzędnymi", readonly=True, copy=False)
	ksef_token_introspection = fields.Boolean(string="Przeglądanie historii sesji (generowanie UPO)", readonly=True,
		copy=False)

	# odnowienie tokenu (#30, etap B): nowy token do zatwierdzenia, poprzedni do unieważnienia
	ksef_token_nowy = fields.Char(string="Nowy token KSeF", groups="base.group_system", copy=False)
	ksef_token_nowy_ref = fields.Char(string="Numer referencyjny nowego tokenu", readonly=True, copy=False)
	ksef_token_nowy_utworzono = fields.Datetime(string="Nowy token wygenerowany", readonly=True, copy=False)
	ksef_token_nowy_zatwierdzenie = fields.Boolean(string="Nowy token wymaga zatwierdzenia", readonly=True,
		copy=False, help="Token wygenerowany po logowaniu tokenem (POST /tokens/rev2) – zatwierdzenie w Aplikacji "
		"Podatnika KSeF w ciągu 24 godzin.")
	ksef_token_poprzedni = fields.Char(string="Poprzedni token KSeF", groups="base.group_system", copy=False)
	ksef_token_poprzedni_ref = fields.Char(string="Numer referencyjny poprzedniego tokenu", readonly=True, copy=False)

	# automatyczne odnowienie (#30, etap C): harmonogram generuje nowy token, administrator zatwierdza
	ksef_token_auto = fields.Boolean(string="Odnawiaj automatycznie", copy=False,
		help="Harmonogram „ważność tokenu KSeF” generuje nowy token z tymi samymi uprawnieniami, gdy do końca "
		"ważności zostanie podana liczba dni. Token trzeba zatwierdzić w Aplikacji Podatnika KSeF w ciągu 24 godzin "
		"(zadanie dla administratora); po zatwierdzeniu moduł podmienia token i unieważnia poprzedni.")
	ksef_token_auto_dni = fields.Integer(string="Dni przed końcem ważności", default=AUTO_DNI, copy=False)
	ksef_token_auto_waznosc = fields.Integer(string="Ważność nowego tokenu (dni)", default=DNI_TOKENU, copy=False,
		help="Od 1 do 365 dni.")
	ksef_token_auto_proby = fields.Integer(string="Automatyczne próby odnowienia", readonly=True, copy=False,
		help="Próby w bieżącym odnowieniu (token niezatwierdzony w 24 godziny – kolejna próba następnego dnia, "
		"najwyżej 3). Zerowane po podmianie tokenu.")

	ksef_token_stan = fields.Selection([("brak", "Nie sprawdzono"), ("ok", "Ważny"), ("wygasa", "Wygasa"),
		("blad", "Nieważny")], string="Stan tokenu", compute="_compute_ksef_token_info")
	ksef_token_info = fields.Html(string="Dane tokenu", compute="_compute_ksef_token_info", sanitize=False)
	ksef_token_bledy = fields.Text(string="Braki tokenu", compute="_compute_ksef_token_uwagi")
	ksef_token_uwagi = fields.Text(string="Uwagi do tokenu", compute="_compute_ksef_token_uwagi")

	def _ksef_token_uprawnienia(self):
		"""Kody uprawnień KSeF tokenu (kolejność jak w KSEF_TOKEN_UPRAWNIENIA)."""
		self.ensure_one()
		return [kod for pole, kod in KSEF_TOKEN_UPRAWNIENIA.items() if self[pole]]

	def _ksef_token_waznosc(self, teraz=None):
		"""(stan, komunikat) ważności sprawdzonego tokenu: ok / wygasa (≤ 30 dni) / blad (nieaktywny, po terminie)."""
		self.ensure_one()
		teraz = teraz or fields.Datetime.now()
		do = self.ksef_token_waznosc_do
		if self.ksef_token_status and self.ksef_token_status != STATUS_AKTYWNY:
			return "blad", _("Token nie jest aktywny (%s) – wygeneruj nowy token w Aplikacji Podatnika KSeF.") \
				% STATUSY_TOKENU.get(self.ksef_token_status, self.ksef_token_status)
		if do and do < teraz:
			return "blad", _("Token wygasł %s – wygeneruj nowy token w Aplikacji Podatnika KSeF.") \
				% fields.Date.to_string(do.date())
		if do and (do - teraz).days <= DNI_OSTRZEZENIA:
			return "wygasa", _("Token wygasa za %s dni – wygeneruj nowy w Aplikacji Podatnika KSeF.") % (do - teraz).days
		return "ok", None

	@api.depends("ksef_token_sprawdzono", "ksef_token_status", "ksef_token_waznosc_od", "ksef_token_waznosc_do",
		"ksef_token_opis", "ksef_token_ref")
	def _compute_ksef_token_info(self):
		"""Ramka jak przy certyfikatach (2.58): zielona – ważny, żółta – wygasa w ciągu 30 dni, czerwona –
		nieaktywny albo po terminie ważności."""
		teraz = fields.Datetime.now()
		for rec in self:
			if not rec.ksef_token_sprawdzono:
				rec.ksef_token_stan = "brak"
				rec.ksef_token_info = Markup("<p class='text-muted mb-0'>%s</p>") % _(
					"Token nie był jeszcze sprawdzony w KSeF – kliknij „Sprawdź token”.")
				continue
			stan, komunikat = rec._ksef_token_waznosc(teraz)
			do, od = rec.ksef_token_waznosc_do, rec.ksef_token_waznosc_od
			pozycje = [
				(_("Status"), STATUSY_TOKENU.get(rec.ksef_token_status, rec.ksef_token_status or "–")),
				(_("Opis"), rec.ksef_token_opis or "–"),
				(_("Numer referencyjny"), rec.ksef_token_ref or "–"),
				(_("Ważny od – do"), "%s – %s" % (fields.Date.to_string(od.date()) if od else "–",
					fields.Date.to_string(do.date()) if do else _("bez terminu"))),
				(_("Sprawdzono w KSeF"), fields.Datetime.to_string(rec.ksef_token_sprawdzono)),
			]
			wiersze = []
			if komunikat:
				wiersze.append(Markup("<p class='mb-1'><strong>%s</strong></p>") % komunikat)
			wiersze.append(Markup("<table class='table table-sm table-borderless mb-0'>%s</table>") % Markup("").join(
				Markup("<tr><td class='text-nowrap pe-3'>%s</td><td><strong>%s</strong></td></tr>") % (e, w)
				for e, w in pozycje))
			klasa = {"ok": "alert-success", "wygasa": "alert-warning", "blad": "alert-danger"}[stan]
			rec.ksef_token_stan = stan
			rec.ksef_token_info = Markup("<div class='alert %s mb-0' role='status'>%s</div>") % (
				klasa, Markup("").join(wiersze))

	@api.depends("ksef_token_sprawdzono", "ksef_token_status", *KSEF_TOKEN_UPRAWNIENIA)
	def _compute_ksef_token_uwagi(self):
		for rec in self:
			bledy, uwagi = [], []
			if rec.auth_type == "ksef_token" and rec.ksef_token_sprawdzono:
				kody = rec._ksef_token_uprawnienia()
				for kod in WYMAGANE.values():
					if kod not in kody:
						bledy.append(_("Brak uprawnienia „%s” – wymagane do %s.") % (NAZWY_UPRAWNIEN[kod],
							_("wysyłki faktur") if kod == "InvoiceWrite" else _("odbioru faktur zakupu")))
				for kod in ZALECANE:
					if kod not in kody:
						uwagi.append(_("Zalecane uprawnienie „%s” – nie jest konieczne (UPO pobierane w ramach "
							"wystawiania faktur).") % NAZWY_UPRAWNIEN[kod])
				nadmiar = [NAZWY_UPRAWNIEN[k] for k in NADMIAROWE if k in kody]
				if nadmiar:
					uwagi.append(_("Token ma uprawnienia, których moduł nie używa: %s – rozważ wygenerowanie tokenu "
						"tylko z potrzebnymi uprawnieniami.") % ", ".join(nadmiar))
			rec.ksef_token_bledy = "\n".join(bledy) or False
			rec.ksef_token_uwagi = "\n".join(uwagi) or False

	# ------------------------------------------------------------------
	# Zapis danych tokenu i kontrola przed operacją
	# ------------------------------------------------------------------
	def _ksef_token_sprawdz_nip(self, token):
		"""Błąd, gdy token wskazuje inny NIP niż firma (zanim połączymy się z KSeF)."""
		self.ensure_one()
		_ref, nip = rozbierz_token(token)
		if nip and self.company_nip and nip != self.company_nip:
			raise UserError(_("Token KSeF został wygenerowany dla innego NIP-u niż NIP firmy w konfiguracji (%s). "
				"Wygeneruj token w Aplikacji Podatnika KSeF w kontekście NIP-u firmy.") % self.company_nip)

	@staticmethod
	def _ksef_data(wartosc):
		"""Data z KSeF (ISO, ułamek sekundy do 7 cyfr, strefa) -> UTC bez strefy (format Odoo)."""
		if not wartosc:
			return False
		try:
			dt = datetime.fromisoformat(re.sub(r"\.\d+", "", wartosc).replace("Z", "+00:00"))
			return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt
		except ValueError:		# data w innym formacie – bez ważności
			_logger.warning("[KSeF] Nieczytelna data tokenu: %s", wartosc)
			return False

	def _ksef_token_zapisz(self, dane):
		"""Zapis odpowiedzi GET /tokens/rev2/{ref} (albo /tokens/{ref}) – bez sekretu tokenu."""
		self.ensure_one()
		status = dane.get("status")
		if isinstance(status, dict):		# rev2: {code, rawCode, displayName}; FutureValue – kod w rawCode
			status = status.get("rawCode") if status.get("code") == STATUS_NIEZNANY and status.get("rawCode") \
				else status.get("code")
		kody = [p.get("code") if isinstance(p, dict) else p for p in dane.get("requestedPermissions") or []]
		vals = {
			"ksef_token_ref": dane.get("referenceNumber") or False,
			"ksef_token_opis": dane.get("description") or False,
			"ksef_token_status": status or False,
			"ksef_token_waznosc_od": self._ksef_data(dane.get("validFrom")),
			"ksef_token_waznosc_do": self._ksef_data(dane.get("validTo")),
			"ksef_token_sprawdzono": fields.Datetime.now(),
		}
		vals.update({pole: kod in kody for pole, kod in KSEF_TOKEN_UPRAWNIENIA.items()})
		self.sudo().write(vals)

	# ------------------------------------------------------------------ harmonogram ważności (#30, etap A)

	@api.model
	def cron_ksef_token_waznosc(self):
		"""Raz dziennie, bez połączenia z KSeF (dane z ostatniego logowania / „Sprawdź token”): token wygasa
		w ciągu 30 dni albo nieważny – jedno zadanie na konfiguracji dla administratora (treść aktualizowana);
		token znów ważny – zadanie zamknięte.
		Token wygasa, a nowy czeka na zatwierdzenie – zadanie „Token KSeF wygasa” wstrzymane (zamknięte; wraca,
		gdy nowy token zostanie odrzucony). Token nieważny – zadanie bez wstrzymania."""
		teraz = fields.Datetime.now()
		konfiguracje = self.sudo().with_context(active_test=False).search([("auth_type", "=", "ksef_token")])
		for rec in konfiguracje.filtered(lambda k: k.ksef_token_nowy_ref or k.ksef_token_poprzedni_ref):
			try:		# odnowienie w toku (#30, etap B): zatwierdzony nowy token / nieunieważniony poprzedni
				rec._ksef_token_nowy_sprawdz()
			except Exception:
				_logger.exception("[KSeF] Sprawdzenie nowego tokenu (konfiguracja %s)", rec.id)
		for rec in konfiguracje.filtered("ksef_token_auto"):
			try:		# automatyczne odnowienie (#30, etap C)
				rec._ksef_token_auto_odnow(teraz)
			except Exception:
				_logger.exception("[KSeF] Automatyczne odnowienie tokenu (konfiguracja %s)", rec.id)
		for rec in konfiguracje.filtered(lambda k: not k.ksef_token_nowy_ref):		# nic do zatwierdzenia
			rec.activity_ids.filtered(lambda a: a.summary == ZADANIE_ZATWIERDZ).action_feedback(
				feedback=_("Nowy token podmieniony albo odrzucony (niezatwierdzony w 24 godziny)."))
		for rec in konfiguracje.filtered("ksef_token_sprawdzono"):
			stan, komunikat = rec._ksef_token_waznosc(teraz)
			otwarte = rec.activity_ids.filtered(lambda a: a.summary in ZADANIE_TOKEN.values())
			if stan == "ok":
				otwarte.action_feedback(feedback=_("Token KSeF ważny."))
				continue
			if stan == "wygasa" and rec.ksef_token_nowy_ref:		# nowy token czeka na zatwierdzenie (#30, 2.93)
				otwarte.action_feedback(feedback=_("Nowy token %s czeka na zatwierdzenie w Aplikacji Podatnika KSeF – "
					"zadanie wstrzymane do podmiany albo odrzucenia nowego tokenu.") % rec.ksef_token_nowy_ref)
				continue
			tytul = ZADANIE_TOKEN[stan]
			nota = Markup("<p>%s</p><p>%s</p>") % (komunikat, _(
				"Konfiguracja: %(k)s. Po wygenerowaniu nowego tokenu wpisz go w zakładce „Token” i kliknij "
				"„Sprawdź token”.", k=rec.name))
			if rec.ksef_token_auto and rec.ksef_token_auto_proby >= AUTO_MAKS_PROB and not rec.ksef_token_nowy_ref:
				nota += Markup("<p>%s</p>") % _("Automatyczne odnowienie: %s próby bez zatwierdzenia nowego tokenu "
					"w 24 godziny – harmonogram nie generuje kolejnych. Odnów token ręcznie („Odnów token”).") \
					% AUTO_MAKS_PROB
			if otwarte:
				otwarte[:1].write({"summary": tytul, "note": nota})
				otwarte[1:].unlink()
			else:
				rec.activity_schedule("mail.mail_activity_data_todo", summary=tytul, note=nota,
					user_id=rec._ksef_token_odpowiedzialny().id)

	def _ksef_token_odpowiedzialny(self):
		"""Administrator do zadania o tokenie: autor konfiguracji, gdy aktywny administrator; inaczej użytkownik admin."""
		self.ensure_one()
		autor = self.create_uid
		if autor and autor.active and not autor.share and autor.has_group("base.group_system"):
			return autor
		return self.env.ref("base.user_admin")

	def _ksef_token_brak(self, kierunek):
		"""Komunikat, gdy token nie pozwala na operację w danym kierunku logu (export/import); None – można."""
		self.ensure_one()
		if self.ksef_token_status and self.ksef_token_status != STATUS_AKTYWNY:
			return _("Token KSeF nie jest aktywny (status: %s) – wygeneruj nowy token w Aplikacji Podatnika KSeF.") \
				% self.ksef_token_status
		kod = WYMAGANE.get(kierunek)
		if kod and kod not in self._ksef_token_uprawnienia():
			return _("Token KSeF nie ma uprawnienia „%s” – wygeneruj w Aplikacji Podatnika KSeF nowy token z "
				"uprawnieniami „wystawianie faktur” i „przeglądanie faktur” i wpisz go w konfiguracji KSeF.") \
				% NAZWY_UPRAWNIEN[kod]
		return None

	# ------------------------------------------------------------------ odnowienie tokenu (#30, etap B)

	def action_ksef_token_odnow(self):
		"""Okno „Odnów token” – ważność nowego tokenu (domyślnie 90 dni, najwyżej 365)."""
		self.ensure_one()
		if self.auth_type != "ksef_token":
			raise UserError(_("Typ autoryzacji konfiguracji to nie token KSeF."))
		if self.ksef_token_nowy_ref:
			raise UserError(_("Nowy token (%s) czeka już na zatwierdzenie – kliknij „Sprawdź nowy token”.")
				% self.ksef_token_nowy_ref)
		return {
			"type": "ir.actions.act_window", "res_model": "ksef.token.odnow.wizard", "view_mode": "form",
			"target": "new", "name": _("Odnów token KSeF"), "context": {"default_konfiguracja_id": self.id},
		}

	def _ksef_token_odnow(self, dni, opis):
		"""Logowanie bieżącym tokenem i wygenerowanie nowego z tymi samymi uprawnieniami, ważnego `dni` dni.
		Nowy token czeka w osobnym polu do pierwszego udanego logowania („Sprawdź nowy token”)."""
		self.ensure_one()
		if not 1 <= dni <= MAKS_DNI_TOKENU:
			raise UserError(_("Ważność nowego tokenu: od 1 do %s dni.") % MAKS_DNI_TOKENU)
		from .communication_provider_ksef_apiservice import ProviderKsefApiService
		serwis = ProviderKsefApiService.bez_logu(self)
		access = serwis.zaloguj_tokenem()
		self._ksef_token_zapisz(serwis._odczytaj_token(access))
		uprawnienia = self._ksef_token_uprawnienia()
		if not uprawnienia:
			raise UserError(_("Nie odczytano uprawnień bieżącego tokenu z KSeF – nie można odnowić tokenu."))
		do = fields.Datetime.now() + timedelta(days=dni)
		wynik = serwis.generuj_token(access, uprawnienia, opis, do.strftime("%Y-%m-%dT%H:%M:%S.000Z"))
		self.sudo().write({
			"ksef_token_nowy": wynik["token"], "ksef_token_nowy_ref": wynik["ref"],
			"ksef_token_nowy_utworzono": fields.Datetime.now(), "ksef_token_nowy_zatwierdzenie": wynik["rev2"],
		})
		if wynik["rev2"]:
			tresc = _("Wygenerowano nowy token KSeF (%(r)s, ważny %(d)s dni). Zatwierdź go w Aplikacji Podatnika "
				"KSeF (Tokeny) w ciągu 24 godzin – po zalogowaniu podpisem albo profilem zaufanym, nie tokenem – "
				"a potem kliknij „Sprawdź nowy token”.", r=wynik["ref"], d=dni)
		else:
			tresc = _("Wygenerowano nowy token KSeF (%(r)s, ważny 90 dni – KSeF nie obsługuje jeszcze wyboru "
				"ważności). Kliknij „Sprawdź nowy token”, gdy będzie aktywny.", r=wynik["ref"])
		self.message_post(body=tresc)
		return tresc

	def action_ksef_token_nowy_sprawdz(self):
		"""Przycisk „Sprawdź nowy token”."""
		self.ensure_one()
		stan, tresc = self._ksef_token_nowy_sprawdz()
		typ = {"podmieniony": "success", "oczekuje": "warning"}.get(stan, "danger")
		return {
			"type": "ir.actions.client", "tag": "display_notification",
			"params": {"title": _("Nowy token KSeF"), "message": tresc, "type": typ, "sticky": typ != "success",
				"next": {"type": "ir.actions.client", "tag": "soft_reload"}},
		}

	@api.constrains("ksef_token_auto", "ksef_token_auto_dni", "ksef_token_auto_waznosc")
	def _check_ksef_token_auto(self):
		for rec in self.filtered("ksef_token_auto"):
			if not 1 <= rec.ksef_token_auto_waznosc <= MAKS_DNI_TOKENU:
				raise ValidationError(_("Ważność nowego tokenu: od 1 do %s dni.") % MAKS_DNI_TOKENU)
			if not 1 <= rec.ksef_token_auto_dni < rec.ksef_token_auto_waznosc:
				raise ValidationError(_("Liczba dni przed końcem ważności: od 1 do mniej niż ważność nowego tokenu "
					"(inaczej nowy token od razu kwalifikowałby się do odnowienia)."))

	def _ksef_token_auto_odnow(self, teraz):
		"""Automatyczne odnowienie (#30, etap C) – z harmonogramu. Warunki: włączone, nic w toku, token aktywny
		i ważny jeszcze najwyżej `ksef_token_auto_dni` dni, mniej niż 3 próby. Token z `rev2` – zadanie
		„Zatwierdź nowy token KSeF”; ze starego `POST /tokens` (aktywny od razu) – od razu podmiana.
		Zwraca stan: pominiete / odnowione / podmieniony / limit / blad."""
		self.ensure_one()
		do = self.ksef_token_waznosc_do
		if not self.ksef_token_auto or self.ksef_token_nowy_ref or self.ksef_token_poprzedni_ref \
				or self.ksef_token_status != STATUS_AKTYWNY or not do or do <= teraz \
				or (do - teraz).days > self.ksef_token_auto_dni:
			return "pominiete"
		if self.ksef_token_auto_proby >= AUTO_MAKS_PROB:
			return "limit"
		self.sudo().ksef_token_auto_proby += 1
		opis = _("Odoo – automatyczne odnowienie %s") % fields.Date.to_string(teraz)
		try:
			self._ksef_token_odnow(self.ksef_token_auto_waznosc, opis)
		except UserError as e:
			self.message_post(body=_("Automatyczne odnowienie tokenu KSeF nie powiodło się (próba %(n)s z %(m)s): "
				"%(e)s", n=self.ksef_token_auto_proby, m=AUTO_MAKS_PROB, e=str(e)[:300]))
			return "blad"
		if not self.ksef_token_nowy_zatwierdzenie:		# stary endpoint – token aktywny od razu
			stan, _tresc = self._ksef_token_nowy_sprawdz()
			return stan
		termin = self.ksef_token_nowy_utworzono + timedelta(hours=GODZINY_ZATWIERDZENIA)
		self.activity_schedule("mail.mail_activity_data_todo", summary=ZADANIE_ZATWIERDZ,
			date_deadline=fields.Date.to_date(termin), user_id=self._ksef_token_odpowiedzialny().id,
			note=Markup("<p>%s</p>") % _(
				"Harmonogram wygenerował nowy token KSeF %(r)s (konfiguracja: %(k)s). Zatwierdź go w Aplikacji "
				"Podatnika KSeF (Tokeny) do %(t)s UTC – po zalogowaniu podpisem albo profilem zaufanym, nie tokenem. "
				"Podmiana tokenu i unieważnienie poprzedniego – automatycznie przy kolejnym uruchomieniu harmonogramu "
				"(albo od razu: „Sprawdź nowy token” w zakładce „Token”).",
				r=self.ksef_token_nowy_ref, k=self.name, t=fields.Datetime.to_string(termin)))
		return "odnowione"

	def _ksef_token_nowy_sprawdz(self):
		"""Logowanie nowym tokenem: udane – nowy token w konfiguracji, poprzedni unieważniony (decyzja #30: po
		pierwszym udanym logowaniu nowym); nieudane – oczekuje na zatwierdzenie, po 24 h – odrzucony.
		Zwraca (stan, komunikat): podmieniony / oczekuje / wygasl."""
		self.ensure_one()
		from .communication_provider_ksef_apiservice import ProviderKsefApiService
		if not self.ksef_token_nowy_ref:
			return self._ksef_token_poprzedni_uniewaznij() if self.ksef_token_poprzedni_ref else \
				("brak", _("Brak nowego tokenu do sprawdzenia."))
		nowy = self.sudo().ksef_token_nowy
		serwis = ProviderKsefApiService.bez_logu(self)
		try:
			access = serwis.zaloguj_tokenem(nowy)
		except UserError as e:
			minelo = fields.Datetime.now() - self.ksef_token_nowy_utworzono
			if self.ksef_token_nowy_zatwierdzenie and minelo > timedelta(hours=GODZINY_ZATWIERDZENIA):
				ref = self.ksef_token_nowy_ref
				self.sudo().write({"ksef_token_nowy": False, "ksef_token_nowy_ref": False,
					"ksef_token_nowy_utworzono": False, "ksef_token_nowy_zatwierdzenie": False})
				tresc = _("Nowy token %s nie został zatwierdzony w ciągu 24 godzin – KSeF go odrzucił. Bieżący "
					"token działa dalej; aby odnowić, kliknij ponownie „Odnów token”.") % ref
				self.message_post(body=tresc)
				return "wygasl", tresc
			return "oczekuje", _("Nowy token %(r)s jeszcze nie działa (zatwierdź go w Aplikacji Podatnika KSeF). "
				"KSeF: %(e)s", r=self.ksef_token_nowy_ref, e=str(e)[:300])
		dane = serwis.odczytaj_token(access, self.ksef_token_nowy_ref)
		stary, stary_ref = self.sudo().ksef_token, self.ksef_token_ref
		self.sudo().write({"ksef_token": nowy, "ksef_token_poprzedni": stary, "ksef_token_poprzedni_ref": stary_ref,
			"ksef_token_nowy": False, "ksef_token_nowy_ref": False, "ksef_token_nowy_utworzono": False,
			"ksef_token_nowy_zatwierdzenie": False})
		self._ksef_token_zapisz(dane)
		self.message_post(body=_("Nowy token KSeF %s działa – zapisany w konfiguracji.") % self.ksef_token_ref)
		stan, tresc = self._ksef_token_poprzedni_uniewaznij()
		return ("podmieniony" if stan == "podmieniony" else stan), _("Nowy token działa i jest w konfiguracji. %s") % tresc

	def _ksef_token_poprzedni_uniewaznij(self):
		"""Unieważnienie poprzedniego tokenu w sesji zalogowanej nim samym (bez CredentialsManage token może
		unieważnić tylko siebie – open-api.json, DELETE /tokens/{ref}). Nieudane – ponowienie przy kolejnym
		sprawdzeniu (przycisk albo harmonogram)."""
		self.ensure_one()
		from .communication_provider_ksef_apiservice import ProviderKsefApiService
		ref = self.ksef_token_poprzedni_ref
		if not self.sudo().ksef_token_poprzedni or not ref:
			self.sudo().write({"ksef_token_poprzedni": False, "ksef_token_poprzedni_ref": False})
			return "podmieniony", ""
		serwis = ProviderKsefApiService.bez_logu(self)
		try:
			access = serwis.zaloguj_tokenem(self.sudo().ksef_token_poprzedni)
			serwis.uniewaznij_token(access, ref)
		except UserError as e:
			tresc = _("Nie udało się unieważnić poprzedniego tokenu %(r)s (%(e)s) – ponowienie przy kolejnym "
				"sprawdzeniu; można też unieważnić go w Aplikacji Podatnika KSeF.", r=ref, e=str(e)[:300])
			self.message_post(body=tresc)
			return "uniewaznienie_blad", tresc
		self.sudo().write({"ksef_token_poprzedni": False, "ksef_token_poprzedni_ref": False})
		tresc = _("Poprzedni token %s unieważniony w KSeF.") % ref
		self.message_post(body=tresc)
		return "podmieniony", tresc

	def write(self, vals):
		if "ksef_token" in vals:		# nowy token – dane poprzedniego nieaktualne
			vals = dict(vals, ksef_token_ref=False, ksef_token_opis=False, ksef_token_status=False,
				ksef_token_waznosc_od=False, ksef_token_waznosc_do=False, ksef_token_sprawdzono=False,
				ksef_token_auto_proby=0, **{pole: False for pole in KSEF_TOKEN_UPRAWNIENIA})
		return super().write(vals)

	# ------------------------------------------------------------------
	# Przycisk „Sprawdź token”
	# ------------------------------------------------------------------
	def action_ksef_token_sprawdz(self):
		"""Logowanie tokenem i odczyt tokenu z KSeF; wynik w konfiguracji."""
		self.ensure_one()
		if self.auth_type != "ksef_token":
			raise UserError(_("Typ autoryzacji konfiguracji to nie token KSeF."))
		from .communication_provider_ksef_apiservice import ProviderKsefApiService
		ProviderKsefApiService.bez_logu(self).sprawdz_token()
		self.invalidate_recordset()
		stan, waznosc = self._ksef_token_waznosc()
		bledy = [t for t in (waznosc if stan == "blad" else None, self.ksef_token_bledy) if t]
		uwagi = [t for t in (waznosc if stan == "wygasa" else None, self.ksef_token_uwagi) if t]
		if bledy:
			typ, tresc = "danger", "\n".join(bledy)
		elif uwagi:
			typ, tresc = "warning", "\n".join(uwagi)
		else:
			typ, tresc = "success", _("Token aktywny, uprawnienia wystarczające do wysyłki i odbioru faktur.")
		return {
			"type": "ir.actions.client", "tag": "display_notification",
			"params": {"title": _("Token KSeF"), "message": tresc, "type": typ, "sticky": typ != "success",
				"next": {"type": "ir.actions.client", "tag": "soft_reload"}},
		}

#EoF
