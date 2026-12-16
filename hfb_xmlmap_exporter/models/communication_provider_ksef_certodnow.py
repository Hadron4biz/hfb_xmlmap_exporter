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
"""Certyfikat KSeF: przypomnienie o końcu ważności i wniosek o nowy certyfikat z Odoo (#36).
Decyzje użytkownika (2026-12-16): A – przypomnienie z harmonogramu, B – „Wnioskuj o nowy certyfikat” (AUTH i OFFLINE
osobno), poprzedni certyfikat zostaje (bez unieważniania), zapis jako .p12 z hasłem bieżącego pliku; bez automatu.
ksef-docs `certyfikaty-KSeF.md`: wniosek tylko po logowaniu XAdES (test KSeF TE 2026-12-16: także certyfikatem KSeF);
klucz EC P-256 (zalecany), CSR z danych `GET /certificates/enrollments/data`, certyfikat ważny 2 lata.
"""
import logging
import re
import time

from markupsafe import Markup
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID, ObjectIdentifier

from odoo import fields, models, _
from odoo.exceptions import UserError

from .communication_provider_ksef_certinfo import ksef_dane_certyfikatu

_logger = logging.getLogger(__name__)

RODZAJE = {"auth": ("AUTH", "Authentication"), "sign": ("OFFLINE", "Offline")}		# rodzaj -> (etykieta, typ KSeF)
ZADANIE_CERT = {"wygasa": "Certyfikat KSeF %s wygasa", "blad": "Certyfikat KSeF %s nieważny"}
OIDY_DN = {"commonName": NameOID.COMMON_NAME, "countryName": NameOID.COUNTRY_NAME, "givenName": NameOID.GIVEN_NAME,
	"surname": NameOID.SURNAME, "serialNumber": NameOID.SERIAL_NUMBER, "uniqueIdentifier": NameOID.X500_UNIQUE_IDENTIFIER,
	"organizationName": NameOID.ORGANIZATION_NAME, "organizationIdentifier": ObjectIdentifier("2.5.4.97"),
	"organizationalUnitName": NameOID.ORGANIZATIONAL_UNIT_NAME}
PROBY_STATUSU = 10		# status wniosku co 3 s, najwyżej 30 s; dalej – „Sprawdź wniosek”
STATUS_W_TOKU, STATUS_WYDANY = 100, 200


def _tytuly(etykieta):
	return {stan: tytul % etykieta for stan, tytul in ZADANIE_CERT.items()}


class CommunicationProviderKsefCertOdnow(models.Model):
	_inherit = "communication.provider.ksef"

	ksef_cert_wniosek_ref = fields.Char(string="Wniosek certyfikacyjny w toku", readonly=True, copy=False)
	ksef_cert_wniosek_rodzaj = fields.Selection([("auth", "AUTH"), ("sign", "OFFLINE")], string="Rodzaj wniosku",
		readonly=True, copy=False)
	ksef_cert_wniosek_klucz = fields.Char(string="Klucz prywatny wniosku", groups="base.group_system", copy=False,
		help="Klucz do certyfikatu z wniosku w toku – po pobraniu certyfikatu zapisany w pliku .p12 i usunięty stąd.")
	ksef_cert_wniosek_utworzono = fields.Datetime(string="Wniosek złożony", readonly=True, copy=False)

	# ------------------------------------------------------------------ A: przypomnienie

	def _ksef_cert_dane(self, rodzaj):
		"""Dane certyfikatu z pola AUTH / SIGN (ksef_dane_certyfikatu) albo None, gdy brak pliku."""
		wpis = self.sudo()
		zalacznik = wpis["%s_keystore_p12" % rodzaj]
		if not zalacznik:
			return None
		return ksef_dane_certyfikatu(zalacznik.with_context(bin_size=False).raw, wpis["%s_keystore_password" % rodzaj],
			RODZAJE[rodzaj][1])

	def cron_ksef_certyfikat_waznosc(self):
		"""Raz dziennie, bez połączenia z KSeF: certyfikat AUTH (konfiguracje z logowaniem certyfikatem) albo OFFLINE
		wygasa w ciągu 30 dni albo nieważny – jedno zadanie na rodzaj certyfikatu dla administratora (treść
		aktualizowana); certyfikat ważny albo usunięty – zadanie zamknięte."""
		for rec in self.sudo().with_context(active_test=False).search([]):
			for rodzaj, (etykieta, _typ) in RODZAJE.items():
				tytuly = _tytuly(etykieta)
				otwarte = rec.activity_ids.filtered(lambda a: a.summary in tytuly.values())
				dane = rec._ksef_cert_dane(rodzaj) if (rodzaj == "sign" or rec.auth_type == "certificate") else None
				stan = dane["stan"] if dane else "brak"
				if stan in ("ok", "brak"):
					otwarte.action_feedback(feedback=_("Certyfikat KSeF %s ważny albo usunięty z konfiguracji.") % etykieta)
					continue
				if stan == "wygasa":
					opis = _("Certyfikat KSeF %(e)s (nr %(nr)s) wygasa %(do)s – za %(dni)s dni.", e=etykieta,
						nr=dane["serial"], do=fields.Datetime.to_string(dane["do"]), dni=dane["dni"])
				else:
					opis = _("Certyfikat KSeF %(e)s: %(b)s", e=etykieta, b=dane["blad"])
				nota = Markup("<p>%s</p><p>%s</p>") % (opis, _(
					"Konfiguracja: %(k)s. Nowy certyfikat: przycisk „Wnioskuj o nowy certyfikat” w zakładce certyfikatu "
					"(wymaga ważnego certyfikatu AUTH) albo wniosek w Aplikacji Podatnika KSeF i wgranie pliku .p12.",
					k=rec.name))
				if otwarte:
					otwarte[:1].write({"summary": tytuly[stan], "note": nota})
					otwarte[1:].unlink()
				else:
					rec.activity_schedule("mail.mail_activity_data_todo", summary=tytuly[stan], note=nota,
						user_id=rec._ksef_token_odpowiedzialny().id)

	# ------------------------------------------------------------------ B: wniosek o nowy certyfikat

	def action_ksef_certyfikat_wnioskuj_auth(self):
		return self._ksef_cert_powiadomienie(*self._ksef_cert_wnioskuj("auth"))

	def action_ksef_certyfikat_wnioskuj_sign(self):
		return self._ksef_cert_powiadomienie(*self._ksef_cert_wnioskuj("sign"))

	def action_ksef_certyfikat_wniosek_sprawdz(self):
		return self._ksef_cert_powiadomienie(*self._ksef_cert_wniosek_sprawdz())

	def _ksef_cert_powiadomienie(self, stan, tresc):
		typ = {"wydany": "success", "w_toku": "warning"}.get(stan, "danger")
		return {
			"type": "ir.actions.client", "tag": "display_notification",
			"params": {"title": _("Certyfikat KSeF"), "message": tresc, "type": typ, "sticky": typ != "success",
				"next": {"type": "ir.actions.client", "tag": "soft_reload"}},
		}

	def _ksef_cert_serwis_zalogowany(self):
		"""Logowanie bieżącym certyfikatem AUTH (XAdES) – wniosek o certyfikat nie jest możliwy po logowaniu tokenem."""
		if self.auth_type != "certificate":
			raise UserError(_("Wniosek o certyfikat KSeF wymaga logowania certyfikatem (typ autoryzacji „Certyfikat KSeF”) – "
				"po logowaniu tokenem KSeF nie przyjmuje wniosków. Złóż wniosek w Aplikacji Podatnika KSeF."))
		dane = self._ksef_cert_dane("auth")
		if not dane or dane["stan"] not in ("ok", "wygasa"):
			raise UserError(_("Do wniosku potrzebny jest ważny certyfikat AUTH (logowanie do KSeF). %s")
				% ((dane or {}).get("blad") or _("Brak certyfikatu AUTH.")))
		from .communication_provider_ksef_apiservice import ProviderKsefApiService
		serwis = ProviderKsefApiService.bez_logu(self)
		return serwis, serwis.zaloguj_certyfikatem()

	@staticmethod
	def _ksef_cert_nazwa(tekst):
		"""Nazwa certyfikatu w KSeF: 5–100 znaków, litery (także polskie), cyfry, spacja, _ i -."""
		nazwa = re.sub(r"[^a-zA-Z0-9_\- ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]", " ", tekst)
		nazwa = re.sub(r" +", " ", nazwa).strip()[:100]
		return nazwa if len(nazwa) >= 5 else (nazwa + " KSeF").strip()

	def _ksef_cert_wnioskuj(self, rodzaj):
		"""Wniosek o nowy certyfikat KSeF (#36, etap B): logowanie certyfikatem AUTH, limity, dane do CSR, klucz
		EC P-256, CSR, POST /certificates/enrollments; status – do 30 s, dalej „Sprawdź wniosek”. Poprzedni certyfikat
		zostaje ważny (decyzja użytkownika). Zwraca (stan, komunikat): wydany / w_toku / odrzucony."""
		self.ensure_one()
		etykieta, typ = RODZAJE[rodzaj]
		if self.ksef_cert_wniosek_ref:
			raise UserError(_("Wniosek %s jest już w toku – kliknij „Sprawdź wniosek”.") % self.ksef_cert_wniosek_ref)
		if rodzaj == "sign" and not (self.sudo().sign_keystore_password or self.sudo().auth_keystore_password):
			raise UserError(_("Ustaw hasło certyfikatu OFFLINE – nowy plik .p12 zostanie nim zabezpieczony."))
		serwis, access = self._ksef_cert_serwis_zalogowany()
		limity = serwis.certyfikaty_limity(access)
		if not limity.get("canRequest", True):
			raise UserError(_("KSeF nie przyjmie teraz wniosku o certyfikat (limit: wnioski %(w)s, certyfikaty %(c)s).",
				w=(limity.get("enrollment") or {}).get("remaining"), c=(limity.get("certificate") or {}).get("remaining")))
		dane = serwis.certyfikat_dane_wniosku(access)
		klucz = ec.generate_private_key(ec.SECP256R1())
		dn = x509.Name([x509.NameAttribute(OIDY_DN[pole], wartosc) for pole, wartosc in dane.items()
			if wartosc and pole in OIDY_DN])
		csr = x509.CertificateSigningRequestBuilder().subject_name(dn).sign(klucz, hashes.SHA256())
		nazwa = self._ksef_cert_nazwa("Odoo %s %s %s" % (self.name or "", etykieta, fields.Date.today()))
		ref = serwis.certyfikat_wniosek(access, nazwa, typ, csr.public_bytes(serialization.Encoding.DER))
		self.sudo().write({
			"ksef_cert_wniosek_ref": ref, "ksef_cert_wniosek_rodzaj": rodzaj,
			"ksef_cert_wniosek_utworzono": fields.Datetime.now(),
			"ksef_cert_wniosek_klucz": klucz.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
				serialization.NoEncryption()).decode(),
		})
		self.message_post(body=_("Złożono w KSeF wniosek o nowy certyfikat %(e)s (%(r)s).", e=etykieta, r=ref))
		try:		# wniosek już w KSeF – błąd odczytu nie może wycofać zapisu klucza (transakcja)
			return self._ksef_cert_wniosek_dokoncz(serwis, access)
		except UserError as e:
			_logger.warning("[KSeF] Wniosek certyfikacyjny %s: %s", ref, e)
			return "w_toku", _("Wniosek %(r)s złożony, ale nie udało się odczytać jego wyniku (%(e)s) – kliknij "
				"„Sprawdź wniosek”.", r=ref, e=str(e)[:300])

	def _ksef_cert_wniosek_sprawdz(self):
		"""Przycisk „Sprawdź wniosek” – status wniosku w toku i pobranie certyfikatu."""
		self.ensure_one()
		if not self.ksef_cert_wniosek_ref:
			return "brak", _("Brak wniosku o certyfikat w toku.")
		serwis, access = self._ksef_cert_serwis_zalogowany()
		return self._ksef_cert_wniosek_dokoncz(serwis, access, proby=1)

	def _ksef_cert_wniosek_dokoncz(self, serwis, access, proby=None):
		proby = proby or PROBY_STATUSU		# co 3 s – mieści się w limicie API „pozostałe” (30/min)
		ref, rodzaj = self.ksef_cert_wniosek_ref, self.ksef_cert_wniosek_rodzaj
		etykieta = RODZAJE[rodzaj][0]
		for proba in range(proby):
			status = serwis.certyfikat_status(access, ref)
			kod = (status.get("status") or {}).get("code")
			if kod != STATUS_W_TOKU:
				break
			if proba < proby - 1:
				time.sleep(3)
		if kod == STATUS_W_TOKU:
			return "w_toku", _("Wniosek %s przyjęty – KSeF jeszcze wystawia certyfikat. Kliknij „Sprawdź wniosek” za "
				"chwilę.") % ref
		if kod != STATUS_WYDANY:
			opis = (status.get("status") or {}).get("description") or ""
			szczegoly = ", ".join((status.get("status") or {}).get("details") or [])
			self._ksef_cert_wniosek_wyczysc()
			tresc = _("KSeF odrzucił wniosek %(r)s (status %(k)s: %(o)s %(s)s). Bieżący certyfikat %(e)s bez zmian.",
				r=ref, k=kod, o=opis, s=szczegoly, e=etykieta)
			self.message_post(body=tresc)
			return "odrzucony", tresc
		return "wydany", self._ksef_cert_zapisz(serwis.certyfikat_pobierz(access, status["certificateSerialNumber"]))

	def _ksef_cert_wniosek_wyczysc(self):
		self.sudo().write({"ksef_cert_wniosek_ref": False, "ksef_cert_wniosek_rodzaj": False,
			"ksef_cert_wniosek_klucz": False, "ksef_cert_wniosek_utworzono": False})

	def _ksef_cert_zapisz(self, der):
		"""Nowy certyfikat + klucz z wniosku → plik .p12 (hasło bieżącego pliku; OFFLINE bez hasła – hasło AUTH)
		w polu AUTH / SIGN. Poprzedni plik zostaje w załącznikach (certyfikat w KSeF ważny do końca)."""
		wpis = self.sudo()
		rodzaj = wpis.ksef_cert_wniosek_rodzaj
		etykieta = RODZAJE[rodzaj][0]
		klucz = serialization.load_pem_private_key(wpis.ksef_cert_wniosek_klucz.encode(), None)
		certyfikat = x509.load_der_x509_certificate(der)
		if certyfikat.public_key().public_numbers() != klucz.public_key().public_numbers():
			raise UserError(_("Certyfikat pobrany z KSeF nie pasuje do klucza wniosku %s.") % wpis.ksef_cert_wniosek_ref)
		haslo = wpis["%s_keystore_password" % rodzaj] or wpis.auth_keystore_password or ""
		szyfr = serialization.BestAvailableEncryption(haslo.encode()) if haslo else serialization.NoEncryption()
		serial = "%X" % certyfikat.serial_number
		serial = serial.zfill(len(serial) + len(serial) % 2)
		p12 = pkcs12.serialize_key_and_certificates(("KSeF %s %s" % (etykieta, serial)).encode(), klucz, certyfikat,
			None, szyfr)
		poprzedni = wpis["%s_keystore_p12" % rodzaj]
		zalacznik = self.env["ir.attachment"].sudo().create({"name": "KSeF %s %s.p12" % (etykieta, serial), "raw": p12})
		wpis.write({"%s_keystore_p12" % rodzaj: zalacznik.id, "%s_keystore_password" % rodzaj: haslo})
		self._ksef_cert_wniosek_wyczysc()
		do = (getattr(certyfikat, "not_valid_after_utc", None) or certyfikat.not_valid_after).replace(tzinfo=None)
		tresc = _("Nowy certyfikat KSeF %(e)s (nr %(nr)s, ważny do %(do)s) zapisany w konfiguracji.", e=etykieta,
			nr=serial, do=fields.Datetime.to_string(do))
		if poprzedni:		# pierwszy certyfikat (np. OFFLINE) – bez zdania o poprzednim (2.95)
			tresc += " " + _("Poprzedni plik (%s) pozostaje w załącznikach, a poprzedni certyfikat – ważny w KSeF do końca "
				"swojej ważności.") % poprzedni.name
		self.message_post(body=tresc)
		return tresc

#EoF
