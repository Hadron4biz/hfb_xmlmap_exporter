# -*- coding: utf-8 -*-
# vim: tabstop=4 softtabstop=0 shiftwidth=4 smarttab expandtab fileformat=unix
#################################################################################
# Kreator importu certyfikatów KSeF (2.57)
# AUTH (uwierzytelnienie, wymagany) i OFFLINE/SIGN (KOD II, opcjonalny) -> pliki .p12 w konfiguracji
#################################################################################
import base64
import logging
import subprocess
import tempfile
import os
import re

from cryptography import x509
from cryptography.hazmat.primitives.serialization import pkcs12

from odoo import fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class KsefCertificateImportWizard(models.TransientModel):
	"""
	Kreator importu certyfikatów KSeF.

	Użytkownik wgrywa pliki z Aplikacji Podatnika KSeF (certyfikat + klucz prywatny):
	- AUTH – certyfikat typu Authentication (wymagany),
	- OFFLINE (pole SIGN) – certyfikat typu Offline do KOD II (opcjonalny; ksef-docs certyfikaty-KSeF.md).
	Kreator sprawdza algorytm i typ (keyUsage), tworzy pliki .p12 z jednym hasłem i zapisuje je w konfiguracji.
	Bez plików OFFLINE dotychczasowy certyfikat offline zostaje. Backend komunikacji nie jest zmieniany.
	"""

	_name = 'ksef.certificate.import.wizard'
	_description = 'KSeF Certificate Import Wizard'

	config_id = fields.Many2one(
		'communication.provider.ksef',
		string='Konfiguracja KSeF',
		required=True,
		domain=[('auth_type', '=', 'certificate')],
		help='Konfiguracja KSeF, do której trafią certyfikaty',
	)

	# AUTH – uwierzytelnienie (wymagany)
	auth_key_file = fields.Binary(string='Klucz prywatny', attachment=False,
		help='Plik klucza prywatnego certyfikatu uwierzytelniającego (.key) z Aplikacji Podatnika KSeF')
	auth_key_filename = fields.Char(default='certyfikat-api-auth.key')
	auth_cert_file = fields.Binary(string='Certyfikat', attachment=False,
		help='Plik certyfikatu uwierzytelniającego (.crt) z Aplikacji Podatnika KSeF')
	auth_cert_filename = fields.Char(default='certyfikat-api-auth.crt')
	auth_key_password = fields.Char(string='Hasło klucza',
		help='Hasło klucza prywatnego; puste, jeśli klucz nie ma hasła')

	# OFFLINE (pole SIGN) – KOD II (opcjonalny)
	sign_key_file = fields.Binary(string='Klucz prywatny', attachment=False,
		help='Plik klucza prywatnego certyfikatu typu Offline (.key)')
	sign_key_filename = fields.Char(default='certyfikat-api-sign.key')
	sign_cert_file = fields.Binary(string='Certyfikat', attachment=False,
		help='Plik certyfikatu typu Offline (.crt) – do KOD II na fakturach offline')
	sign_cert_filename = fields.Char(default='certyfikat-api-sign.crt')
	sign_key_password = fields.Char(string='Hasło klucza',
		help='Hasło klucza prywatnego; puste, jeśli klucz nie ma hasła')

	p12_password = fields.Char(
		string='Hasło dla wygenerowanego certyfikatu .p12',
		required=True,
		help='Hasło plików .p12; zapisuje się w konfiguracji KSeF',
	)

	# =========================================================================
	# WALIDACJA
	# =========================================================================

	def _z_certyfikatem_sign(self):
		"""Czy importować także certyfikat OFFLINE (SIGN): tylko gdy podano oba pliki."""
		self.ensure_one()
		return bool(self.sign_cert_file) and bool(self.sign_key_file)

	def _validate_required_files(self):
		self.ensure_one()
		if not self.auth_key_file:
			raise UserError(_("Wgraj klucz prywatny certyfikatu AUTH."))
		if not self.auth_cert_file:
			raise UserError(_("Wgraj certyfikat AUTH."))
		if bool(self.sign_cert_file) != bool(self.sign_key_file):
			raise UserError(_(
				"Certyfikat OFFLINE jest opcjonalny, ale podany musi być kompletny: klucz prywatny i certyfikat. "
				"Wgraj brakujący plik albo usuń oba."
			))
		if len(self.p12_password or "") < 4:
			raise UserError(_("Hasło dla certyfikatu .p12 musi mieć co najmniej 4 znaki."))

	def _sprawdz_certyfikat_auth(self, p12_path):
		"""Certyfikat AUTH musi być typu Authentication (keyUsage Digital Signature) i ważny.
		Zwraca opis do chattera (nr seryjny, ważność)."""
		with open(p12_path, 'rb') as f:
			_klucz, certyfikat, _inne = pkcs12.load_key_and_certificates(f.read(), self.p12_password.encode("utf-8"))
		try:
			uzycie = certyfikat.extensions.get_extension_for_class(x509.KeyUsage).value
		except x509.ExtensionNotFound:
			uzycie = None
		if uzycie is not None and not uzycie.digital_signature:
			raise UserError(_(
				"Certyfikat AUTH nie jest certyfikatem uwierzytelniającym KSeF (keyUsage bez Digital Signature). "
				"Jeśli to certyfikat typu Offline – wgraj go w sekcji „Certyfikat OFFLINE”."
			))
		od = (getattr(certyfikat, "not_valid_before_utc", None) or certyfikat.not_valid_before).replace(tzinfo=None)
		do = (getattr(certyfikat, "not_valid_after_utc", None) or certyfikat.not_valid_after).replace(tzinfo=None)
		teraz = fields.Datetime.now()
		if teraz < od:
			raise UserError(_("Certyfikat AUTH jest ważny dopiero od %s.") % fields.Datetime.to_string(od))
		if teraz > do:
			raise UserError(_("Certyfikat AUTH wygasł %s.") % fields.Datetime.to_string(do))
		return _("nr seryjny %(nr)X, ważny do %(do)s", nr=certyfikat.serial_number, do=fields.Datetime.to_string(do))

	# =========================================================================
	# IMPORT
	# =========================================================================

	def action_import(self):
		"""Tworzy pliki .p12 (AUTH i opcjonalnie OFFLINE) i zapisuje je w konfiguracji KSeF."""
		self.ensure_one()
		self._validate_required_files()
		config = self.config_id
		temp_dir = tempfile.mkdtemp(prefix='ksef_certs_')
		try:
			files = self._save_temp_files(temp_dir)
			pary = [('auth', 'AUTH')] + ([('sign', 'OFFLINE')] if self._z_certyfikatem_sign() else [])
			p12 = {}
			for rodzaj, nazwa in pary:
				p12[rodzaj] = os.path.join(temp_dir, 'ksef-%s.p12' % rodzaj)
				try:
					algorytm = self._check_certificate_algorithm(files['%s_cert_path' % rodzaj])
					if algorytm not in ('rsaEncryption', 'id-ecPublicKey'):
						raise UserError(_(
							"Certyfikat %(nazwa)s ma algorytm „%(alg)s”. KSeF przyjmuje certyfikaty z kluczem RSA "
							"albo EC (krzywa P-256).", nazwa=nazwa, alg=algorytm))
					self._convert_to_p12(
						cert_path=files['%s_cert_path' % rodzaj],
						key_path=files['%s_key_path' % rodzaj],
						key_password=self['%s_key_password' % rodzaj],
						p12_path=p12[rodzaj],
						p12_password=self.p12_password,
						alias='ksef-%s' % rodzaj,
					)
					self._verify_p12(p12[rodzaj], self.p12_password, 'ksef-%s' % rodzaj)
				except UserError:
					raise
				except Exception as e:
					raise UserError(_("Certyfikat %(nazwa)s: %(blad)s", nazwa=nazwa, blad=e)) from e
			opis_auth = self._sprawdz_certyfikat_auth(p12['auth'])

			stare = config.auth_keystore_p12
			vals = {
				'auth_keystore_p12': self._save_p12_as_attachment(p12['auth'], 'ksef_auth_certificate.p12', config).id,
				'auth_keystore_password': self.p12_password,
			}
			if 'sign' in p12:
				stare |= config.sign_keystore_p12
				vals.update({
					'sign_keystore_p12': self._save_p12_as_attachment(p12['sign'], 'ksef_sign_certificate.p12', config).id,
					'sign_keystore_password': self.p12_password,
				})
			# zapis sprawdza certyfikat OFFLINE (typ Offline, ważność, klucz) – _check_sign_certyfikat
			config.write(vals)
			stare.sudo().unlink()
			self._update_communication_provider()
		finally:
			self._cleanup_temp_files(temp_dir)

		wiersze = [_("Zaimportowano certyfikat AUTH (%s).") % opis_auth]
		if 'sign' in p12:
			wiersze.append(_("Zaimportowano certyfikat OFFLINE do KOD II (%s).") % config.sign_certyfikat_opis)
		config.message_post(body="<br/>".join(wiersze))
		return {
			'type': 'ir.actions.client',
			'tag': 'display_notification',
			'params': {
				'title': _('Certyfikaty KSeF zaimportowane'),
				'message': " ".join(wiersze),
				'type': 'success',
				'sticky': False,
				'next': {'type': 'ir.actions.act_window_close'},
			},
		}

	def _update_communication_provider(self):
		"""Aktualizuje lub tworzy rekord communication.provider dla konfiguracji."""
		provider = self.env['communication.provider'].search([
			('company_id', '=', self.config_id.company_id.id),
			('provider_type', '=', 'ksef'),
			('provider_config_id', '=', self.config_id.id),
		], limit=1)
		provider_vals = {
			'provider_type': 'ksef',
			'provider_config_id': self.config_id.id,
			'provider_model': 'communication.provider.ksef',
			'active': self.config_id.active,
		}
		if provider:
			provider.write(provider_vals)
		else:
			provider = self.env['communication.provider'].create({
				'name': f"KSeF Provider: {self.config_id.name}",
				'code': f"KSEF_{self.config_id.code}",
				**provider_vals
			})
		return provider

	# =========================================================================
	# METODY POMOCNICZE
	# =========================================================================

	def _save_temp_files(self, temp_dir):
		"""Zapisuje wgrane pliki w katalogu tymczasowym."""
		files = {}
		for rodzaj in ('auth', 'sign'):
			for czesc, domyslna in (('cert', 'crt'), ('key', 'key')):
				dane = self['%s_%s_file' % (rodzaj, czesc)]
				if not dane:
					continue
				sciezka = os.path.join(temp_dir, '%s.%s' % (rodzaj, domyslna))
				with open(sciezka, 'wb') as f:
					f.write(base64.b64decode(dane))
				files['%s_%s_path' % (rodzaj, czesc)] = sciezka
		return files

	def _check_certificate_algorithm(self, cert_path):
		"""
		Sprawdza algorytm certyfikatu za pomocą openssl.
		
		Returns:
			str: 'rsaEncryption', 'id-ecPublicKey' lub inny
		"""
		try:
			cmd = [
				'openssl', 'x509', '-in', cert_path,
				'-text', '-noout'
			]
			result = subprocess.run(
				cmd,
				capture_output=True,
				text=True,
				timeout=10
			)
			
			if result.returncode != 0:
				raise Exception(f"OpenSSL error: {result.stderr}")
			
			output = result.stdout
			
			# Szukaj "Public Key Algorithm:"
			match = re.search(r'Public Key Algorithm:\s*(\S+)', output)
			if match:
				return match.group(1)
			
			# Fallback: sprawdź czy to PEM
			with open(cert_path, 'r') as f:
				content = f.read()
				if 'BEGIN CERTIFICATE' not in content:
					raise Exception("Nieprawidłowy format certyfikatu")
			
			return 'unknown'
			
		except subprocess.TimeoutExpired:
			raise Exception("Timeout podczas sprawdzania certyfikatu")
		except Exception as e:
			raise Exception(f"Błąd sprawdzania algorytmu: {e}")
	
	def _convert_to_p12(self, cert_path, key_path, key_password, p12_path, p12_password, alias):
		"""
		Konwertuje certyfikat i klucz na plik .p12.
		"""
		# Sprawdź czy pliki istnieją
		if not os.path.exists(cert_path):
			raise Exception(f"Plik certyfikatu nie istnieje: {cert_path}")
		if not os.path.exists(key_path):
			raise Exception(f"Plik klucza nie istnieje: {key_path}")
		
		# Buduj polecenie openssl
		cmd = [
			'openssl', 'pkcs12', '-export',
			'-inkey', key_path,
			'-in', cert_path,
			'-name', alias,
			'-out', p12_path,
			'-passout', f'pass:{p12_password}'
		]
		
		# Dodaj hasło klucza jeśli podane
		if key_password:
			cmd.extend(['-passin', f'pass:{key_password}'])
		else:
			cmd.extend(['-passin', 'pass:'])
		
		try:
			result = subprocess.run(
				cmd,
				capture_output=True,
				text=True,
				timeout=30
			)
			
			if result.returncode != 0:
				error_msg = result.stderr
				if 'Mac verify error' in error_msg or 'bad decrypt' in error_msg:
					raise Exception("Nieprawidłowe hasło klucza prywatnego")
				raise Exception(f"OpenSSL error: {error_msg}")
			
			if not os.path.exists(p12_path) or os.path.getsize(p12_path) == 0:
				raise Exception("Plik .p12 nie został utworzony lub jest pusty")
				
		except subprocess.TimeoutExpired:
			raise Exception("Timeout podczas konwersji na .p12")
		except Exception as e:
			raise Exception(f"Błąd konwersji na .p12: {e}")
	
	def _verify_p12(self, p12_path, password, expected_alias):
		"""
		Weryfikuje plik .p12 za pomocą keytool lub openssl.
		"""
		# Metoda 1: keytool (preferowana)
		try:
			cmd = [
				'keytool', '-list', '-v',
				'-storetype', 'PKCS12',
				'-keystore', p12_path,
				'-storepass', password
			]
			result = subprocess.run(
				cmd,
				capture_output=True,
				text=True,
				timeout=15
			)
			
			if result.returncode != 0:
				return self._verify_p12_openssl(p12_path, password, expected_alias)
			
			output = result.stdout
			
			# Sprawdź alias
			if expected_alias not in output:
				raise Exception(f"Alias '{expected_alias}' nie znaleziony w .p12")
			
			# Sprawdź PrivateKeyEntry
			if 'PrivateKeyEntry' not in output:
				raise Exception("Plik .p12 nie zawiera klucza prywatnego")
			
			return True
			
		except subprocess.TimeoutExpired:
			return self._verify_p12_openssl(p12_path, password, expected_alias)
		except Exception as e:
			return self._verify_p12_openssl(p12_path, password, expected_alias)
	
	def _verify_p12_openssl(self, p12_path, password, expected_alias):
		"""
		Weryfikuje plik .p12 za pomocą openssl (fallback).
		"""
		try:
			# Sprawdź czy możemy odczytać certyfikat
			cmd = [
				'openssl', 'pkcs12', '-in', p12_path,
				'-nokeys', '-passin', f'pass:{password}'
			]
			result = subprocess.run(
				cmd,
				capture_output=True,
				text=True,
				timeout=15
			)
			
			if result.returncode != 0:
				raise Exception(f"Nie można odczytać .p12: {result.stderr}")
			
			if 'BEGIN CERTIFICATE' not in result.stdout:
				raise Exception("Plik .p12 nie zawiera certyfikatu")
			
			# Sprawdź czy klucz jest obecny
			cmd_key = [
				'openssl', 'pkcs12', '-in', p12_path,
				'-nocerts', '-nodes', '-passin', f'pass:{password}'
			]
			result_key = subprocess.run(
				cmd_key,
				capture_output=True,
				text=True,
				timeout=15
			)
			
			if result_key.returncode != 0:
				raise Exception("Nie można odczytać klucza z .p12")
			
			if 'BEGIN PRIVATE KEY' not in result_key.stdout and 'BEGIN RSA PRIVATE KEY' not in result_key.stdout:
				raise Exception("Plik .p12 nie zawiera klucza prywatnego")
			
			return True
			
		except subprocess.TimeoutExpired:
			raise Exception("Timeout podczas weryfikacji .p12")
		except Exception as e:
			raise Exception(f"Weryfikacja .p12 nie powiodła się: {e}")
	
	def _save_p12_as_attachment(self, p12_path, name, config):
		"""
		Zapisuje plik .p12 jako załącznik.
		"""
		with open(p12_path, 'rb') as f:
			p12_data = f.read()
		
		# Utwórz nowy załącznik
		attachment = self.env['ir.attachment'].create({
			'name': name,
			'datas': base64.b64encode(p12_data),
			'res_model': 'communication.provider.ksef',
			'res_id': config.id,
			'type': 'binary',
			'mimetype': 'application/x-pkcs12',
		})
		
		return attachment
	
	def _cleanup_temp_files(self, temp_dir):
		"""
		Usuwa katalog tymczasowy i jego zawartość.
		"""
		try:
			import shutil
			if os.path.exists(temp_dir):
				shutil.rmtree(temp_dir)
				_logger.debug("Cleaned up temp directory: %s", temp_dir)
		except Exception as e:
			_logger.warning("Failed to cleanup temp directory %s: %s", temp_dir, e)

#EoF
