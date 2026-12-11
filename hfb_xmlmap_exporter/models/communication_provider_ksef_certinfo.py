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
"""Dane wgranych certyfikatów KSeF – informacyjnie, tylko do odczytu (2.58).

Z pliku .p12 (AUTH – zakładka Certyfikat Podstawowy, SIGN/OFFLINE – zakładka Tryb Offline): typ wg keyUsage
(ksef-docs `certyfikaty-KSeF.md`: Authentication – Digital Signature, Offline – Non-Repudiation), właściciel,
wystawca, numer seryjny, ważność, klucz. Identyfikator właściciela (PESEL/NIP – atrybuty serialNumber
i organizationIdentifier) w osobnym polu tylko dla administratora.
"""
import base64

from markupsafe import Markup

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID, ObjectIdentifier

from odoo import api, fields, models, _

DNI_OSTRZEZENIA = 30
OID_ORGANIZATION_IDENTIFIER = ObjectIdentifier("2.5.4.97")
STANY = [("brak", "Brak"), ("ok", "Ważny"), ("wygasa", "Wkrótce wygasa"), ("blad", "Błąd")]


def _atrybut(nazwa, oid):
	wartosci = nazwa.get_attributes_for_oid(oid)
	return wartosci[0].value if wartosci else ""


def ksef_dane_certyfikatu(surowe, haslo, oczekiwany_typ):
	"""Słownik z danymi certyfikatu z pliku .p12 i stanem: ok / wygasa / blad (z opisem błędu)."""
	surowe = getattr(surowe, "content", surowe) or b""		# Odoo 20: obiekt binarny
	if surowe[:3] == b"MII":		# plik zapisany podwójnie w base64 (obsługiwane też przy wysyłce)
		try:
			surowe = base64.b64decode(surowe)
		except ValueError:
			pass
	if surowe[:1] != b"\x30":		# DER (SEQUENCE) - każdy plik .p12 zaczyna się od 0x30
		return {"stan": "blad", "blad": _("Wgrany plik nie jest plikiem .p12 – wgraj certyfikat ponownie.")}
	try:
		klucz, certyfikat, _inne = pkcs12.load_key_and_certificates(surowe, (haslo or "").encode("utf-8") or None)
	except Exception:
		return {"stan": "blad", "blad": _("Nie można otworzyć pliku .p12 – złe hasło albo uszkodzony plik.")}
	if not certyfikat:
		return {"stan": "blad", "blad": _("Plik .p12 nie zawiera certyfikatu.")}
	try:
		uzycie = certyfikat.extensions.get_extension_for_class(x509.KeyUsage).value
	except x509.ExtensionNotFound:
		uzycie = None
	if uzycie is None:
		typ = _("nieokreślony (brak keyUsage)")
	elif uzycie.content_commitment:
		typ = "Offline"
	elif uzycie.digital_signature:
		typ = "Authentication"
	else:
		typ = _("inny")
	klucz_pub = certyfikat.public_key()
	if isinstance(klucz_pub, rsa.RSAPublicKey):
		klucz_opis = "RSA %s" % klucz_pub.key_size
	elif isinstance(klucz_pub, ec.EllipticCurvePublicKey):
		klucz_opis = "EC %s" % ("P-256" if klucz_pub.curve.name == "secp256r1" else klucz_pub.curve.name)
	else:
		klucz_opis = _("inny")
	od = (getattr(certyfikat, "not_valid_before_utc", None) or certyfikat.not_valid_before).replace(tzinfo=None)
	do = (getattr(certyfikat, "not_valid_after_utc", None) or certyfikat.not_valid_after).replace(tzinfo=None)
	teraz = fields.Datetime.now()
	serial = "%X" % certyfikat.serial_number
	dane = {
		"typ": typ,
		"wlasciciel": _atrybut(certyfikat.subject, NameOID.COMMON_NAME),
		"identyfikator": _atrybut(certyfikat.subject, NameOID.SERIAL_NUMBER)
			or _atrybut(certyfikat.subject, OID_ORGANIZATION_IDENTIFIER),
		"wystawca": _atrybut(certyfikat.issuer, NameOID.COMMON_NAME),
		"serial": serial.zfill(len(serial) + len(serial) % 2),
		"od": od, "do": do, "dni": (do - teraz).days,
		"klucz": klucz_opis, "z_kluczem": bool(klucz),
	}
	if uzycie is not None and typ != oczekiwany_typ:
		dane.update(stan="blad", blad=_("Certyfikat jest typu %(typ)s – tutaj potrzebny jest typ %(ocz)s.",
			typ=typ, ocz=oczekiwany_typ))
	elif not klucz:
		dane.update(stan="blad", blad=_("Plik .p12 nie zawiera klucza prywatnego."))
	elif teraz < od:
		dane.update(stan="blad", blad=_("Certyfikat jest ważny dopiero od %s.") % fields.Datetime.to_string(od))
	elif teraz > do:
		dane.update(stan="blad", blad=_("Certyfikat wygasł %s.") % fields.Datetime.to_string(do))
	elif dane["dni"] <= DNI_OSTRZEZENIA:
		dane.update(stan="wygasa")
	else:
		dane.update(stan="ok")
	return dane


def ksef_html_certyfikatu(dane):
	"""Ramka z danymi certyfikatu: zielona – ważny, żółta – wygasa w ciągu 30 dni, czerwona – błąd."""
	klasa = {"ok": "alert-success", "wygasa": "alert-warning", "blad": "alert-danger"}[dane["stan"]]
	wiersze = []
	if dane.get("blad"):
		wiersze.append(Markup("<p class='mb-1'><strong>%s</strong></p>") % dane["blad"])
	elif dane["stan"] == "wygasa":
		komunikat = _("Certyfikat wygasa za %s dni – wygeneruj nowy w Aplikacji Podatnika KSeF.") % dane["dni"]
		wiersze.append(Markup("<p class='mb-1'><strong>%s</strong></p>") % komunikat)
	if dane.get("serial"):
		pozycje = [
			(_("Typ"), dane["typ"]),
			(_("Właściciel"), dane["wlasciciel"] or "–"),
			(_("Wystawca"), dane["wystawca"] or "–"),
			(_("Numer seryjny"), dane["serial"]),
			(_("Ważny od – do"), "%s – %s" % (fields.Date.to_string(dane["od"].date()), fields.Date.to_string(dane["do"].date()))),
			(_("Klucz"), dane["klucz"]),
		]
		wiersze.append(Markup("<table class='table table-sm table-borderless mb-0'>%s</table>") % Markup("").join(
			Markup("<tr><td class='text-nowrap pe-3'>%s</td><td><strong>%s</strong></td></tr>") % (etykieta, wartosc)
			for etykieta, wartosc in pozycje))
	return Markup("<div class='alert %s mb-0' role='status'>%s</div>") % (klasa, Markup("").join(wiersze))


class CommunicationProviderKsefCertInfo(models.Model):
	_inherit = "communication.provider.ksef"

	auth_certyfikat_stan = fields.Selection(STANY, string="Stan certyfikatu AUTH", compute="_compute_certyfikaty_info")
	auth_certyfikat_info = fields.Html(string="Certyfikat AUTH", compute="_compute_certyfikaty_info", sanitize=False)
	auth_certyfikat_identyfikator = fields.Char(string="Identyfikator właściciela (AUTH)",
		compute="_compute_certyfikaty_info", groups="base.group_system",
		help="PESEL albo NIP z certyfikatu (atrybut serialNumber albo organizationIdentifier)")
	sign_certyfikat_stan = fields.Selection(STANY, string="Stan certyfikatu OFFLINE", compute="_compute_certyfikaty_info")
	sign_certyfikat_info = fields.Html(string="Certyfikat OFFLINE", compute="_compute_certyfikaty_info", sanitize=False)
	sign_certyfikat_identyfikator = fields.Char(string="Identyfikator właściciela (OFFLINE)",
		compute="_compute_certyfikaty_info", groups="base.group_system",
		help="PESEL albo NIP z certyfikatu (atrybut serialNumber albo organizationIdentifier)")

	@api.depends("auth_keystore_p12", "auth_keystore_password", "sign_keystore_p12", "sign_keystore_password")
	def _compute_certyfikaty_info(self):
		for config in self:
			wpis = config.sudo()
			for rodzaj, oczekiwany in (("auth", "Authentication"), ("sign", "Offline")):
				zalacznik = wpis["%s_keystore_p12" % rodzaj]
				if not zalacznik:
					dane = None
				else:
					# bin_size=False: klient WWW Odoo 18/19 czyta formularz z bin_size=True - raw byłby rozmiarem pliku
					surowe = zalacznik.with_context(bin_size=False).raw
					dane = ksef_dane_certyfikatu(surowe, wpis["%s_keystore_password" % rodzaj], oczekiwany)
				config["%s_certyfikat_stan" % rodzaj] = dane["stan"] if dane else "brak"
				config["%s_certyfikat_info" % rodzaj] = ksef_html_certyfikatu(dane) if dane else (
					Markup("<p class='text-muted mb-0'>%s</p>") % _("Brak wgranego certyfikatu."))
				config["%s_certyfikat_identyfikator" % rodzaj] = (dane or {}).get("identyfikator") or False

#EoF
