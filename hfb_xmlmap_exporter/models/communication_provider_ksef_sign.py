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
"""Certyfikat KSeF typu Offline (pole „SIGN keystore”) i KOD II faktury offline (#25, #27, 2.46).

Źródło: ksef-docs `kody-qr.md` (KOD II – weryfikacja certyfikatu) i `certyfikaty-KSeF.md` (typ `Offline`,
keyUsage Non-Repudiation; jeden certyfikat ma jeden typ).

Link KOD II:
	{qr_base}/certificate/Nip/{NIP kontekstu}/{NIP sprzedawcy}/{nr seryjny certyfikatu}/{SHA-256 XML, Base64URL}/{podpis}
Podpisywany jest fragment bez `https://` i bez końcowego `/`:
	- RSA: RSASSA-PSS, SHA-256, MGF1-SHA256, sól 32 bajty, klucz min. 2048 bitów,
	- EC: ECDSA P-256 / SHA-256, format IEEE P1363 (R || S, po 32 bajty).
Podpis w Base64URL.
"""
import base64
from io import BytesIO

import qrcode
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.serialization import pkcs12

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


def _base64url(dane):
	return base64.urlsafe_b64encode(dane).decode().rstrip("=")


def _qr_png_base64(tekst):
	qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=6, border=3)
	qr.add_data(tekst)
	qr.make(fit=True)
	bufor = BytesIO()
	qr.make_image(fill_color="black", back_color="white").save(bufor, format="PNG")
	return base64.b64encode(bufor.getvalue()).decode()


class CommunicationProviderKsefSign(models.Model):
	_inherit = "communication.provider.ksef"

	sign_certyfikat_ok = fields.Boolean(string="Certyfikat Offline gotowy", compute="_compute_sign_certyfikat")
	sign_certyfikat_opis = fields.Text(string="Certyfikat Offline (SIGN)", compute="_compute_sign_certyfikat")

	@api.depends("sign_keystore_p12")
	def _compute_sign_certyfikat(self):
		for config in self:
			try:
				dane = config._ksef_certyfikat_sign()
			except UserError as e:
				config.sign_certyfikat_ok, config.sign_certyfikat_opis = False, str(e.args[0] if e.args else e)
				continue
			config.sign_certyfikat_ok = True
			config.sign_certyfikat_opis = _("Nr seryjny: %(nr)s, ważny do %(do)s, klucz %(klucz)s.",
				nr=dane["serial"], do=fields.Datetime.to_string(dane["waznosc_do"]), klucz=dane["klucz_opis"])

	@api.constrains("sign_keystore_p12", "sign_keystore_password")
	def _check_sign_certyfikat(self):
		for config in self:
			if config.sudo().sign_keystore_p12:
				try:
					config._ksef_certyfikat_sign()
				except UserError as e:
					raise ValidationError(e.args[0] if e.args else str(e)) from e

	def _ksef_certyfikat_sign(self):
		"""Certyfikat KSeF typu Offline z pola SIGN: klucz prywatny, certyfikat, nr seryjny, ważność.
		UserError z opisem, gdy certyfikatu nie da się użyć do KOD II."""
		self.ensure_one()
		config = self.sudo()
		if not config.sign_keystore_p12:
			raise UserError(_("Brak certyfikatu KSeF do trybu offline (SIGN keystore) w konfiguracji KSeF."))
		# bin_size=False: klient WWW Odoo 18/19 czyta formularz z bin_size=True - raw byłby rozmiarem pliku (2.59)
		surowe = config.sign_keystore_p12.with_context(bin_size=False).raw
		surowe = getattr(surowe, "content", surowe)		# Odoo 20: obiekt binarny
		haslo = (config.sign_keystore_password or "").encode("utf-8") or None
		try:
			klucz, certyfikat, _dodatkowe = pkcs12.load_key_and_certificates(surowe, haslo)
		except Exception as e:
			raise UserError(_("Nie można otworzyć certyfikatu SIGN (plik .p12 albo hasło): %s") % e) from e
		if not klucz or not certyfikat:
			raise UserError(_("Plik SIGN nie zawiera klucza prywatnego albo certyfikatu."))
		try:
			uzycie = certyfikat.extensions.get_extension_for_class(x509.KeyUsage).value
		except x509.ExtensionNotFound:
			uzycie = None
		if uzycie is not None and not uzycie.content_commitment:
			raise UserError(_("Certyfikat SIGN nie jest certyfikatem KSeF typu Offline (keyUsage bez Non-Repudiation) – "
				"certyfikatu uwierzytelniającego nie można użyć do KOD II."))
		if isinstance(klucz, rsa.RSAPrivateKey):
			if klucz.key_size < 2048:
				raise UserError(_("Klucz RSA certyfikatu SIGN jest za krótki (%s bitów, wymagane min. 2048).") % klucz.key_size)
			klucz_opis = "RSA %s" % klucz.key_size
		elif isinstance(klucz, ec.EllipticCurvePrivateKey) and klucz.curve.name == "secp256r1":
			klucz_opis = "EC P-256"
		else:
			raise UserError(_("Nieobsługiwany klucz certyfikatu SIGN (wymagany RSA min. 2048 albo EC P-256)."))
		od = getattr(certyfikat, "not_valid_before_utc", None) or certyfikat.not_valid_before
		do = getattr(certyfikat, "not_valid_after_utc", None) or certyfikat.not_valid_after
		od, do = od.replace(tzinfo=None), do.replace(tzinfo=None)
		teraz = fields.Datetime.now()
		if teraz < od:
			raise UserError(_("Certyfikat SIGN jest ważny dopiero od %s.") % fields.Datetime.to_string(od))
		if teraz > do:
			raise UserError(_("Certyfikat SIGN wygasł %s.") % fields.Datetime.to_string(do))
		serial = "%X" % certyfikat.serial_number
		serial = serial.zfill(len(serial) + len(serial) % 2)
		return {"klucz": klucz, "certyfikat": certyfikat, "serial": serial, "waznosc_do": do, "klucz_opis": klucz_opis}

	@staticmethod
	def _ksef_podpis(klucz, tekst):
		dane = tekst.encode("utf-8")
		if isinstance(klucz, rsa.RSAPrivateKey):
			return klucz.sign(dane, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())
		r, s = decode_dss_signature(klucz.sign(dane, ec.ECDSA(hashes.SHA256())))
		return r.to_bytes(32, "big") + s.to_bytes(32, "big")

	def _ksef_link_kod_ii(self, qr_base, nip_kontekstu, nip_sprzedawcy, hash_base64url):
		"""Link KOD II z podpisem kluczem certyfikatu SIGN."""
		self.ensure_one()
		dane = self._ksef_certyfikat_sign()
		baza = qr_base.rstrip("/")
		sciezka = "%s/certificate/Nip/%s/%s/%s/%s" % (baza.split("://", 1)[-1], nip_kontekstu, nip_sprzedawcy,
			dane["serial"], hash_base64url)
		return "https://%s/%s" % (sciezka, _base64url(self._ksef_podpis(dane["klucz"], sciezka)))


class AccountMoveKodII(models.Model):
	_inherit = "account.move"

	def _ksef_kod_ii(self):
		"""KOD II faktury offline: {'url', 'img'} (PNG base64). Ten sam skrót co w KOD I (z zamrożonego XML).
		UserError, gdy brak ważnego certyfikatu SIGN - wydruk faktury offline jest wtedy zatrzymany."""
		self.ensure_one()
		url_kod_i = self._build_ksef_qr_invoice_url()
		if not url_kod_i:
			raise UserError(_("Brak skrótu XML faktury offline - nie można przygotować kodów QR."))
		config = self._ksef_konfiguracja_ksef()
		if not config:
			raise UserError(_("Brak konfiguracji KSeF dla faktury offline."))
		nip = url_kod_i.split("/invoice/", 1)[1].split("/", 1)[0]
		qr_base = url_kod_i.split("/invoice/", 1)[0]
		url = config._ksef_link_kod_ii(qr_base, nip, nip, url_kod_i.rsplit("/", 1)[1])
		return {"url": url, "img": _qr_png_base64(url)}
#EoF
