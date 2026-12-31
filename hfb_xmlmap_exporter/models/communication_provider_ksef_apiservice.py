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
"""@version 19.0.1.12.7
   @owner  Hadron for Business Sp. z o.o.
   @author Andrzej Wiśniewski (warp3r)
   @date   2026-03-07
"""
# ============================================================
# Standard library
# ============================================================

import base64
import hashlib
import logging
import os
import time
import uuid
from datetime import datetime, timezone, timedelta
import json, ast
# ============================================================
# Third-party
# ============================================================

import requests
from urllib.parse import urlparse
from lxml import etree

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.asymmetric import padding, ec, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.serialization import pkcs12

# Tymczasowe obejście komunikatów 
import warnings
from cryptography.utils import CryptographyDeprecationWarning
warnings.filterwarnings("ignore", category=CryptographyDeprecationWarning)

# ============================================================
# Odoo
# ============================================================

from odoo import fields
from odoo.exceptions import UserError

from .ksef_secrets import mask_secrets, mask_text

# ============================================================
# Module globals
# ============================================================

class TokenExpiredException(Exception):
	"""Wyrzucany gdy token wygasł ale refresh token jest ważny"""
	pass


class KsefLimitException(UserError):
	"""Limit API KSeF (#33): HTTP 429 albo trwająca blokada po 429. Operację odłożyć do `do`
	(UTC, bez strefy), bez zwiększania licznika prób. Dziedziczy po UserError – w oknie użytkownika
	pokazuje się jako zwykły komunikat."""

	def __init__(self, message, do, przyczyna):
		super().__init__(message)
		self.do = do
		self.przyczyna = przyczyna

from .ksef_secrets import log_error
_logger = logging.getLogger(__name__)
TIMEOUT = 10
TOKEN_Z_LOGU = object()		# _make_request: domyślnie token dostępu z logu w nagłówku Authorization

def ksef_utc_iso(value):
	"""Datetime (naiwny = UTC, jak w Odoo, albo ze strefą) jako ISO 8601 w UTC z sufiksem Z."""
	if value.tzinfo is not None:
		value = value.astimezone(timezone.utc).replace(tzinfo=None)
	return value.strftime("%Y-%m-%dT%H:%M:%S") + "Z"


class ProviderKsefApiService:
	"""
	Python-native backend komunikacji z KSeF.

	Runtime:
		- communication.log
	Konfiguracja:
		- communication.provider.ksef

	Brak współdzielenia z backendem Java.
	"""

	# ============================================================
	# KONSTRUKTOR
	# ============================================================

	def __init__(self, provider, log):
		self.provider = provider  # communication.provider.ksef
		self.log = log  # communication.log
		
		# Dane z logu (nie z company!)
		self.access_token = log.ksef_access_token
		self.refresh_token = log.ksef_refresh_token
		self.session_key = log.ksef_session_key  # już Binary
		self.session_iv = log.ksef_session_iv	 # już Binary
		
		# Konfiguracja z providera
		self.api_url = self._get_config_api_url()
		self.company_nip = provider.company_nip
		self.environment = provider.environment

	# ============================================================
	# POMOCNICZE
	# ============================================================

	def _parse_ksef_date(self, date_str):
		"""
		Parsuje datę z KSeF API do formatu Odoo (datetime bez timezone).
		
		KSeF zwraca daty w formacie ISO 8601 z mikrosekundami:
		- "2026-03-03T08:46:50.7046228+00:00"
		- "2026-03-03T08:46:50.7046228Z"
		- "2026-03-03T08:46:50+00:00"
		
		Args:
			date_str (str): Data w formacie KSeF lub None
			
		Returns:
			datetime or False: Dataparsed do formatu Odoo lub False jeśli błąd
		"""
		if not date_str or not isinstance(date_str, str):
			return False
		
		original = date_str
		try:
			# Krok 1: Usuń mikrosekundy (część po kropce)
			if '.' in date_str:
				date_str = date_str.split('.')[0]
			
			# Krok 2: Usuń strefę czasową (+00:00, +01:00, Z)
			if '+' in date_str:
				date_str = date_str.split('+')[0]
			elif 'Z' in date_str:
				date_str = date_str.replace('Z', '')
			
			# Krok 3: Zamień 'T' na spację (format Odoo)
			date_str = date_str.replace('T', ' ')
			
			# Krok 4: Sprawdź czy mamy poprawny format
			# Odoo oczekuje '%Y-%m-%d %H:%M:%S'
			if len(date_str.split()) == 2:
				date_part, time_part = date_str.split()
				# Upewnij się że czas ma sekundy
				if len(time_part.split(':')) == 2:
					time_part += ':00'
				date_str = f"{date_part} {time_part}"
			
			# Krok 5: Parsuj
			result = datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S')
			
			_logger.debug("[KSeF] Parsed date: '%s' -> '%s'", original, result)
			return result
			
		except Exception as e:
			log_error(_logger, "[KSeF] Failed to parse date '%s': %s", original, e)
			return False

	# ============================================================
	# =====================  PUBLIC FLOW  ========================
	# ============================================================

	# --------------------- AUTH ---------------------

	def auth(self):
		"""
		Pełna autoryzacja - pobiera nowe tokeny i ZAPISUJE JE W LOGU.
		Zgodnie z oficjalną implementacją KSeF.
		"""
		_logger.debug("[KSeF] Starting full authentication for log %s", self.log.id)
		
		try:
			if self.provider.auth_type == 'ksef_token':
				# 1-4. Token KSeF (#30): zaszyfrowany token|timestampMs -> /auth/ksef-token
				reference_number, auth_token = self._auth_ksef_token()
			else:
				# 1-4. Certyfikat (XAdES)
				reference_number, auth_token = self._auth_xades()
			
			# 5. Sprawdź status autoryzacji (używając referenceNumber w URL i auth_token w nagłówku)
			auth_status = self._check_auth_status(reference_number, auth_token)
			
			# 6. Wymień tymczasowy token na stałe tokeny (redeem)
			tokens = self._redeem_token(auth_token)
			_logger.debug("[KSeF] Redeem response keys: %s", list(tokens.keys()))
			
			# 7. BEZPIECZNIE zapisz tokeny
			update_vals = {
				'ksef_last_auth_datetime': fields.Datetime.now(),
				# Czyść stare dane sesji przy nowej autoryzacji
				'ksef_session_token': False,
				'ksef_session_key': False,
				'ksef_session_iv': False,
				'ksef_session_valid_until': False,
			}
			
			# Funkcja pomocnicza do konwersji daty z ISO na format Odoo
			def convert_ksef_date(date_str):
				"""Konwertuje datę z KSeF (ISO z mikrosekundami) na format Odoo"""
				if not date_str:
					return False
				try:
					# Usuń mikrosekundy (część po kropce) i strefę czasową
					if '.' in date_str:
						date_str = date_str.split('.')[0]
					if '+' in date_str:
						date_str = date_str.split('+')[0]
					if 'Z' in date_str:
						date_str = date_str.replace('Z', '')
					
					# Konwertuj na datetime i zwróć w formacie Odoo
					dt = datetime.fromisoformat(date_str)
					return dt.strftime('%Y-%m-%d %H:%M:%S')
				except Exception as e:
					_logger.warning("[KSeF] Date conversion failed for %s: %s", date_str, e)
					return False


			# Obsługa access token z odpowiedzi redeem
			if 'accessToken' in tokens:
				access_token_obj = tokens['accessToken']
				if isinstance(access_token_obj, dict):
					update_vals['ksef_access_token'] = access_token_obj.get('token')
					# Konwertuj datę
					valid_until = access_token_obj.get('validUntil')
					if valid_until:
						update_vals['ksef_access_token_valid_until'] = convert_ksef_date(valid_until)
				else:
					update_vals['ksef_access_token'] = access_token_obj
					
			# Obsługa refresh token
			if 'refreshToken' in tokens:
				refresh_token_obj = tokens['refreshToken']
				if isinstance(refresh_token_obj, dict):
					update_vals['ksef_refresh_token'] = refresh_token_obj.get('token')
					# Konwertuj datę
					valid_until = refresh_token_obj.get('validUntil')
					if valid_until:
						update_vals['ksef_refresh_token_valid_until'] = convert_ksef_date(valid_until)
				else:
					update_vals['ksef_refresh_token'] = refresh_token_obj
			
			# Sprawdź czy mamy cokolwiek
			if not update_vals.get('ksef_access_token'):
				_logger.error("[KSeF] No access token found in response: %s", mask_secrets(tokens))
				return {
					"success": False,
					"error": "No access token in KSeF response",
					"response": tokens
				}
			
			if self.provider.auth_type == 'ksef_token':
				# Uprawnienia tokenu z KSeF – zapis w konfiguracji, brak wymaganego = błąd z opisem (#30)
				brak = self._token_po_zalogowaniu(update_vals['ksef_access_token'], self.log.direction)
				if brak:
					return {"success": False, "error": brak}

			self.log.write(update_vals)
			
			_logger.info("[KSeF] Auth successful, tokens saved to log %s", self.log.id)
			
			return {
				"success": True,
				"data": tokens,
				"message": "New tokens obtained and saved to log"
			}
		
		except KsefLimitException:
			raise
		except Exception as e:
			_logger.error("[KSeF] Auth failed: %s", e, exc_info=True)
			return {
				"success": False,
				"error": str(e)
			}

	# --------------------- TOKEN KSeF (#30) ---------------------

	@classmethod
	def bez_logu(cls, provider):
		"""Serwis tylko do logowania i odczytu tokenu (przycisk „Sprawdź token”) – bez communication.log."""
		serwis = cls.__new__(cls)
		serwis.provider = provider
		serwis.log = None
		serwis.access_token = serwis.refresh_token = None
		serwis.session_key = serwis.session_iv = None
		serwis.api_url = serwis._get_config_api_url()
		serwis.company_nip = provider.company_nip
		serwis.environment = provider.environment
		return serwis

	def _auth_xades(self):
		"""Kroki 1-4 logowania certyfikatem AUTH (XAdES): challenge, podpis, POST /auth/xades-signature.
		Zwraca (referenceNumber, authenticationToken). Wydzielone z auth() (#36) – bez zmiany zachowania."""
		# 1. Pobierz challenge
		challenge_data = self._get_challenge()
		challenge = challenge_data.get('challenge')
		if not challenge:
			raise UserError("No challenge received from KSeF")

		# 2. Podpisz challenge (używa certyfikatów z providera)
		signer = ProviderXadesSigner(self.provider)
		signed_xml = signer.sign_authentication_challenge(
			challenge,
			self.provider.company_nip
		)

		# 3. Wyślij podpisany challenge
		endpoint = f"{self.api_url}/auth/xades-signature"
		headers = {
			'Content-Type': 'application/xml',
			'Accept': 'application/json'
		}

		response = self._make_request(
			'POST', endpoint, bearer=None, surowa=True,
			data=signed_xml.encode('utf-8'),
			headers=headers,
			timeout=TIMEOUT
		)
		response.raise_for_status()

		# 4. Otrzymujemy referenceNumber i authenticationToken
		temp_data = response.json()
		_logger.debug("[KSeF] Auth step 1 response: %s", mask_secrets(temp_data))

		# Pobierz reference number (ID autoryzacji) i token tymczasowy
		reference_number = temp_data.get('referenceNumber')
		auth_token = temp_data.get('authenticationToken', {}).get('token')

		if not reference_number:
			raise UserError("No referenceNumber in KSeF response")
		if not auth_token:
			raise UserError("No authenticationToken in KSeF response")
		return reference_number, auth_token

	def zaloguj_certyfikatem(self):
		"""Pełne logowanie certyfikatem AUTH (#36); token dostępowy – nie zapisywany w logu."""
		reference_number, auth_token = self._auth_xades()
		self._check_auth_status(reference_number, auth_token)
		tokens = self._redeem_token(auth_token)
		access = tokens.get('accessToken')
		access = access.get('token') if isinstance(access, dict) else access
		if not access:
			raise UserError("No access token in KSeF response")
		return access

	# --------------------- certyfikaty KSeF (#36) ---------------------

	def _certyfikaty_zadanie(self, metoda, sciezka, access_token, co, **kw):
		response = self._make_request(metoda, sciezka, bearer=access_token, surowa=True,
			headers={'Content-Type': 'application/json', 'Accept': 'application/json'}, timeout=TIMEOUT, **kw)
		if response.status_code >= 400:
			raise UserError(f"KSeF: {co} – HTTP {response.status_code}: {mask_text(response.text)[:500]}")
		return response.json() if response.content else {}

	def certyfikaty_limity(self, access_token):
		"""GET /certificates/limits – {canRequest, enrollment, certificate}."""
		return self._certyfikaty_zadanie('GET', "/certificates/limits", access_token, "limity certyfikatów")

	def certyfikat_dane_wniosku(self, access_token):
		"""GET /certificates/enrollments/data – atrybuty DN do CSR (tylko po logowaniu XAdES)."""
		return self._certyfikaty_zadanie('GET', "/certificates/enrollments/data", access_token,
			"dane do wniosku certyfikacyjnego")

	def certyfikat_wniosek(self, access_token, nazwa, typ, csr_der):
		"""POST /certificates/enrollments – numer referencyjny wniosku."""
		dane = self._certyfikaty_zadanie('POST', "/certificates/enrollments", access_token, "wniosek certyfikacyjny",
			json={"certificateName": nazwa, "certificateType": typ, "csr": base64.b64encode(csr_der).decode('ascii')})
		if not dane.get('referenceNumber'):
			raise UserError("KSeF nie zwrócił numeru wniosku certyfikacyjnego.")
		return dane['referenceNumber']

	def certyfikat_status(self, access_token, ref):
		"""GET /certificates/enrollments/{ref} – {status: {code, description}, certificateSerialNumber}."""
		return self._certyfikaty_zadanie('GET', f"/certificates/enrollments/{ref}", access_token,
			"status wniosku certyfikacyjnego")

	def certyfikat_pobierz(self, access_token, numer):
		"""POST /certificates/retrieve – certyfikat (DER) o numerze seryjnym `numer`."""
		dane = self._certyfikaty_zadanie('POST', "/certificates/retrieve", access_token, "pobranie certyfikatu",
			json={"certificateSerialNumbers": [numer]})
		lista = dane.get('certificates') or []
		if not lista:
			raise UserError("KSeF nie zwrócił certyfikatu %s." % numer)
		return base64.b64decode(lista[0]['certificate'])

	def _auth_ksef_token(self, token=None):
		"""Kroki 1-4 logowania tokenem KSeF (ksef-docs uwierzytelnianie.md 2.2): challenge, szyfrowanie
		`token|timestampMs` kluczem MF KsefTokenEncryption (RSA-OAEP, SHA-256, MGF1), POST /auth/ksef-token.
		`token` – inny niż w konfiguracji (odnowienie tokenu, #30); zwraca (referenceNumber, authenticationToken)."""
		token = (token or self.provider.sudo().ksef_token or "").strip()
		if not token:
			raise UserError("Brak tokenu KSeF w konfiguracji KSeF (zakładka Token).")
		nip = (self.provider.company_nip or "").strip()
		if len(nip) != 10 or not nip.isdigit():
			raise UserError("Brak poprawnego NIP-u firmy w konfiguracji KSeF – wymagany do logowania tokenem.")
		self.provider._ksef_token_sprawdz_nip(token)

		challenge_data = self._get_challenge()
		challenge = challenge_data.get('challenge')
		timestamp_ms = challenge_data.get('timestampMs')
		if not challenge or not timestamp_ms:
			raise UserError("No challenge received from KSeF")

		klucz = serialization.load_pem_public_key(self._get_public_keys()['token'].encode())
		zaszyfrowany = klucz.encrypt(
			f"{token}|{timestamp_ms}".encode('utf-8'),
			padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
		)
		body = {
			"challenge": challenge,
			"contextIdentifier": {"type": "Nip", "value": nip},
			"encryptedToken": base64.b64encode(zaszyfrowany).decode('ascii'),
		}
		response = self._make_request('POST', "/auth/ksef-token", bearer=None, surowa=True, json=body,
			headers={'Content-Type': 'application/json', 'Accept': 'application/json'}, timeout=TIMEOUT)
		if response.status_code >= 400:
			raise UserError(f"KSeF odrzucił logowanie tokenem (HTTP {response.status_code}): {mask_text(response.text)[:500]}")
		dane = response.json()
		reference_number = dane.get('referenceNumber')
		auth_token = (dane.get('authenticationToken') or {}).get('token')
		if not reference_number or not auth_token:
			raise UserError("No referenceNumber/authenticationToken in KSeF response")
		return reference_number, auth_token

	def _odczytaj_token(self, access_token):
		"""Dane tokenu użytego do logowania: GET /tokens/rev2/{ref}, a gdy niedostępne – /tokens/{ref}."""
		from .communication_provider_ksef_token import rozbierz_token
		ref, _nip = rozbierz_token(self.provider.sudo().ksef_token)
		if not ref:
			raise UserError("Nie można odczytać numeru referencyjnego z tokenu KSeF – sprawdź, czy token jest "
				"wklejony w całości.")
		for sciezka in (f"/tokens/rev2/{ref}", f"/tokens/{ref}"):
			response = self._make_request('GET', sciezka, bearer=access_token, surowa=True,
				headers={'Accept': 'application/json'}, timeout=TIMEOUT)
			if response.status_code < 400:
				return response.json()
			_logger.info("[KSeF] %s: HTTP %s", sciezka, response.status_code)
		raise UserError(f"Nie udało się odczytać tokenu z KSeF (HTTP {response.status_code}).")

	def _token_po_zalogowaniu(self, access_token, kierunek):
		"""Zapis danych tokenu w konfiguracji; komunikat, gdy token nie pozwala na operację (None – pozwala)."""
		self.provider._ksef_token_zapisz(self._odczytaj_token(access_token))
		return self.provider._ksef_token_brak(kierunek)

	def zaloguj_tokenem(self, token=None):
		"""Pełne logowanie tokenem KSeF (z konfiguracji albo podanym); token dostępowy – nie zapisywany w logu."""
		reference_number, auth_token = self._auth_ksef_token(token)
		self._check_auth_status(reference_number, auth_token)
		tokens = self._redeem_token(auth_token)
		access = tokens.get('accessToken')
		access = access.get('token') if isinstance(access, dict) else access
		if not access:
			raise UserError("No access token in KSeF response")
		return access

	def sprawdz_token(self):
		"""Przycisk „Sprawdź token”: pełne logowanie tokenem i odczyt tokenu; tokeny dostępowe nie są zapisywane."""
		access = self.zaloguj_tokenem()
		self.provider._ksef_token_zapisz(self._odczytaj_token(access))
		return True

	def odczytaj_token(self, access_token, ref):
		"""GET /tokens/rev2/{ref} (zapasowo /tokens/{ref}) – dane tokenu o numerze `ref`."""
		for sciezka in (f"/tokens/rev2/{ref}", f"/tokens/{ref}"):
			response = self._make_request('GET', sciezka, bearer=access_token, surowa=True,
				headers={'Accept': 'application/json'}, timeout=TIMEOUT)
			if response.status_code < 400:
				return response.json()
		raise UserError(f"Nie udało się odczytać tokenu z KSeF (HTTP {response.status_code}).")

	def generuj_token(self, access_token, uprawnienia, opis, waznosc_do=None, waznosc_od=None, stary=False):
		"""Nowy token KSeF (#30). Domyślnie POST /tokens/rev2 z `validTo` (i `validFrom` – najpóźniej 60 dni naprzód);
		`stary` (2.100, sesja tokenu bez certyfikatu) – najpierw dotychczasowy POST /tokens: token aktywny bez
		zatwierdzania, ważny 90 dni (open-api.json; wycofanie 30.09.2027). Gdy wybrany endpoint niedostępny
		(404/405/410 – np. produkcja bez rev2 przed 1.01.2027) – drugi. Zwraca {token, ref, rev2}; sekret tylko
		w wyniku – nie trafia do logów. Zatwierdzenia wymaga tylko token z rev2 wygenerowany w sesji tokenu KSeF;
		w sesji certyfikatu (XAdES) token jest aktywny bez zatwierdzania."""
		body = {"permissions": list(uprawnienia), "description": opis}
		body_rev2 = dict(body)
		if waznosc_od:
			body_rev2["validFrom"] = waznosc_od
		if waznosc_do:
			body_rev2["validTo"] = waznosc_do
		naglowki = {'Content-Type': 'application/json', 'Accept': 'application/json'}
		for sciezka in (("/tokens", "/tokens/rev2") if stary else ("/tokens/rev2", "/tokens")):
			response = self._make_request('POST', sciezka, bearer=access_token, surowa=True,
				json=body_rev2 if sciezka == "/tokens/rev2" else body, headers=naglowki, timeout=TIMEOUT)
			if response.status_code not in (404, 405, 410):
				break
			_logger.info("[KSeF] %s niedostępny (HTTP %s)", sciezka, response.status_code)
		if response.status_code >= 400:
			raise UserError(f"KSeF odrzucił wygenerowanie tokenu (HTTP {response.status_code}): "
				f"{mask_text(response.text)[:500]}")
		dane = response.json()
		if not dane.get('token') or not dane.get('referenceNumber'):
			raise UserError("KSeF nie zwrócił nowego tokenu.")
		return {"token": dane['token'], "ref": dane['referenceNumber'], "rev2": sciezka == "/tokens/rev2"}

	def zatwierdz_token(self, access_token, ref):
		"""POST /tokens/{ref}/approve – token w statusie AwaitingApproval; wymaga sesji uwierzytelnionej podpisem
		XAdES (np. certyfikatem KSeF) albo Węzłem Krajowym (open-api.json)."""
		response = self._make_request('POST', f"/tokens/{ref}/approve", bearer=access_token, surowa=True,
			headers={'Accept': 'application/json'}, timeout=TIMEOUT)
		if response.status_code >= 400:
			raise UserError(f"KSeF odrzucił zatwierdzenie tokenu (HTTP {response.status_code}): "
				f"{mask_text(response.text)[:500]}")
		return True

	def uniewaznij_token(self, access_token, ref):
		"""DELETE /tokens/{ref} – nieodwracalne; token uwierzytelniony może unieważnić sam siebie."""
		response = self._make_request('DELETE', f"/tokens/{ref}", bearer=access_token, surowa=True,
			headers={'Accept': 'application/json'}, timeout=TIMEOUT)
		if response.status_code >= 400:
			raise UserError(f"KSeF odrzucił unieważnienie tokenu (HTTP {response.status_code}): "
				f"{mask_text(response.text)[:500]}")
		return True

	def _check_auth_status(self, reference_number, auth_token, max_attempts=5):
		"""
		Sprawdza status autoryzacji z mechanizmem retry.
		
		Args:
			reference_number: ID autoryzacji (do URL)
			auth_token: Tymczasowy token autoryzacji (do nagłówka)
		"""
		endpoint = f"{self.api_url}/auth/{reference_number}"

		for attempt in range(max_attempts):
			try:
				response = self._make_request(
					'GET', endpoint, bearer=auth_token, surowa=True,
					headers={'Accept': 'application/json'},
					timeout=TIMEOUT
				)
				response.raise_for_status()
				data = response.json()
				
				status_code = data.get('status', {}).get('code')
				status_desc = data.get('status', {}).get('description')
				
				_logger.debug("[KSeF] Auth status check: code=%s, desc=%s", status_code, status_desc)
				
				if status_code == 200:
					return data
				elif status_code == 100:  # W trakcie przetwarzania
					time.sleep(2)  # Poczekaj 2 sekundy przed kolejną próbą
					continue
				else:
					raise UserError(f"Authentication failed with status {status_code}: {status_desc}")
					
			except requests.exceptions.RequestException as e:
				if attempt == max_attempts - 1:
					raise UserError(f"Failed to check auth status: {e}")
				time.sleep(2)
		
		raise UserError("Authentication timeout - still processing after multiple attempts")

	def _redeem_token(self, auth_token):
		"""
		Wymienia tymczasowy token na stałe access/refresh tokeny.
		
		Args:
			auth_token: Tymczasowy token autoryzacji
		"""
		endpoint = f"{self.api_url}/auth/token/redeem"

		try:
			response = self._make_request('POST', endpoint, bearer=auth_token, surowa=True,
				headers={'Accept': 'application/json'}, timeout=TIMEOUT)
			response.raise_for_status()
			return response.json()
		except requests.exceptions.RequestException as e:
			error_text = e.response.text if e.response is not None else str(e)
			raise UserError(f"Failed to redeem token: {error_text}")


	# --------------------- REFRESH ---------------------

	def refresh_tokens(self):
		"""
		Uses refresh token from log to obtain new access token.
		Updates the log record with new tokens.
		"""
		if not self.log.ksef_refresh_token:
			_logger.warning("[KSeF] No refresh token in log %s", self.log.id)
			return {
				"success": False,
				"error": "No refresh token found",
				"requires_auth": True
			}

		endpoint = f"{self.api_url}/auth/token/refresh"
		try:
			response = self._make_request('POST', endpoint, bearer=self.log.ksef_refresh_token, surowa=True,
				headers={'Content-Type': 'application/json'}, timeout=30)
			response.raise_for_status()
			response_data = response.json()

			# Extract access token
			new_access_token = response_data.get('accessToken', {}).get('token')
			if not new_access_token:
				return {
					"success": False,
					"error": "Failed to retrieve new access token from KSeF response",
					"response": response_data
				}

			# Prepare update values
			update_vals = {
				'ksef_access_token': new_access_token,
				'ksef_access_token_valid_until':  self._parse_ksef_date( response_data.get('accessToken', {}).get('validUntil') ),
				'ksef_last_refresh_datetime': fields.Datetime.now(),
			}

			# Handle optional new refresh token
			if response_data.get('refreshToken'):
				_logger.debug("[KSeF] New refresh token received")
				update_vals.update({
					'ksef_refresh_token': response_data['refreshToken'].get('token'),
					'ksef_refresh_token_valid_until': self._parse_ksef_date( response_data['refreshToken'].get('validUntil') ),
				})

			# Update the log record
			self.log.write(update_vals)
			
			_logger.info("[KSeF] Tokens refreshed successfully for log %s", self.log.id)
			
			return {
				"success": True,
				"data": response_data,
				"message": "Access token refreshed"
			}

		except requests.exceptions.RequestException as e:
			error_text = e.response.text if e.response is not None else str(e)
			_logger.exception("[KSeF] Failed to refresh tokens for log %s: %s", self.log.id, mask_text(error_text))
			
			if e.response is not None and e.response.status_code == 401:
				return {
					"success": False,
					"error": "Refresh token expired or invalid",
					"requires_auth": True
				}
			
			return {
				"success": False,
				"error": f"Failed to refresh tokens: {error_text}"
			}


	# --------------------- VALIDATE TOKENS ---------------------

	def validate_tokens(self):
		"""
		Sprawdza ważność tokenów ZAPISANYCH W LOGU i wykonuje odpowiednie akcje.
		Wszystkie dane autoryzacyjne pochodzą WYŁĄCZNIE z communication.log.
		"""
		_logger.debug("[KSeF] Validating tokens from log %s", self.log.id)
		
		# 1. Sprawdź czy mamy access token w logu
		if not self.log.ksef_access_token:
			_logger.debug("[KSeF] No access token in log, performing full auth")
			return self.auth()  # auth() zapisze tokeny DO LOGU
		
		# 2. Sprawdź ważność access token (z buforem 5 minut)
		access_valid, access_msg = self._is_token_valid(
			self.log.ksef_access_token_valid_until,
			buffer_minutes=5
		)
		
		if access_valid:
			_logger.debug("[KSeF] Access token from log is valid: %s", access_msg)
			return {
				"success": True, 
				"action": "valid",
				"message": access_msg,
				"token_source": "log"  # explicit info
			}
		
		# 3. Access token nieważny - sprawdź refresh token w logu
		if not self.log.ksef_refresh_token:
			_logger.debug("[KSeF] No refresh token in log, performing full auth")
			return self.auth()
		
		refresh_valid, refresh_msg = self._is_token_valid(
			self.log.ksef_refresh_token_valid_until,
			buffer_minutes=60  # Większy bufor dla refresh token
		)
		
		if not refresh_valid:
			_logger.debug("[KSeF] Refresh token in log also invalid: %s", refresh_msg)
			return self.auth()
		
		# 4. Refresh token ważny - próba odświeżenia
		_logger.debug("[KSeF] Access token expired, attempting refresh using refresh token from log")
		refresh_result = self.refresh_tokens()  # refresh_tokens() użyje refresh token Z LOGU
		
		if refresh_result.get('success'):
			return {
				"success": True, 
				"action": "refreshed",
				"data": refresh_result.get('data'),
				"message": "Access token refreshed successfully"
			}
		else:
			# 5. Refresh się nie udał - pełna autoryzacja
			_logger.warning("[KSeF] Refresh failed: %s", refresh_result.get('error'))
			return self.auth()

	def _is_token_valid(self, valid_until, buffer_minutes=5):
		"""
		Sprawdza czy token jest ważny.
		"""
		if not valid_until:
			return False, "No expiry date"
		
		now = fields.Datetime.now()
		buffer = timedelta(minutes=buffer_minutes)
		
		# Konwersja jeśli valid_until to string
		if isinstance(valid_until, str):
			try:
				# Obsługa formatu ISO
				if valid_until.endswith('Z'):
					valid_until = valid_until.replace('Z', '+00:00')
				if '.' in valid_until:
					valid_until = valid_until.split('.')[0]
				if '+' in valid_until:
					valid_until = valid_until.split('+')[0]
				expiry = datetime.fromisoformat(valid_until)
			except ValueError as e:
				return False, f"Invalid date format: {e}"
		else:
			expiry = valid_until
		
		if now > expiry:
			return False, f"Token expired"
		
		if now > (expiry - buffer):
			return True, f"Token valid but expires soon"
		
		return True, f"Token valid"
	# --------------------- OPEN SESSION ---------------------

	def _nowy_klucz_symetryczny(self):
		"""Nowy klucz AES-256 (32 B) i IV (16 B); klucz zaszyfrowany kluczem publicznym MF
		(SymmetricKeyEncryption, RSA-OAEP SHA-256). Sesja interaktywna i eksport paczki (#32).

		Zwraca (klucz, iv, encryption) – `encryption` gotowe do ciała żądania KSeF.
		"""
		raw_key = os.urandom(32)
		raw_iv = os.urandom(16)
		public_keys = self._get_public_keys()
		public_key = serialization.load_pem_public_key(public_keys['symmetric'].encode('utf-8'))
		encrypted_key = public_key.encrypt(
			raw_key,
			padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
		)
		return raw_key, raw_iv, {
			"encryptedSymmetricKey": base64.b64encode(encrypted_key).decode(),
			"initializationVector": base64.b64encode(raw_iv).decode(),
		}

	# formCode sesji, gdy XML w logu nie ma pełnego nagłówka (zachowanie sprzed 2.208)
	KOD_FORMULARZA_DOMYSLNY = {"systemCode": "FA (3)", "schemaVersion": "1-0E", "value": "FA"}

	def _kod_formularza(self):
		"""formCode sesji z nagłówka XML faktury w logu (2.208, #49).

		`Naglowek/KodFormularza`: tekst → `value`, atrybuty `kodSystemowy` → `systemCode`,
		`wersjaSchemy` → `schemaVersion` – np. FA(3) i FA_RR(1). Brak XML albo niepełny
		nagłówek → `KOD_FORMULARZA_DOMYSLNY`.
		"""
		dane = self.log.file_data
		xml_bytes = getattr(dane, "content", dane) if dane else b""
		if not xml_bytes:
			return dict(self.KOD_FORMULARZA_DOMYSLNY)
		try:
			parser = etree.XMLParser(resolve_entities=False, no_network=True)
			root = etree.fromstring(xml_bytes, parser=parser)
		except (etree.XMLSyntaxError, ValueError, TypeError):
			_logger.warning("[KSeF] XML w logu %s nieczytelny – formCode domyślny", self.log.id)
			return dict(self.KOD_FORMULARZA_DOMYSLNY)
		kody = root.xpath("*[local-name()='Naglowek']/*[local-name()='KodFormularza']")
		if kody:
			kod = kody[0]
			wartosci = {
				"systemCode": (kod.get("kodSystemowy") or "").strip(),
				"schemaVersion": (kod.get("wersjaSchemy") or "").strip(),
				"value": (kod.text or "").strip(),
			}
			if all(wartosci.values()):
				return wartosci
		_logger.warning("[KSeF] Brak pełnego KodFormularza w XML logu %s – formCode domyślny", self.log.id)
		return dict(self.KOD_FORMULARZA_DOMYSLNY)

	def open_session(self):
		"""
		Otwiera sesję - używa access token Z LOGU, zapisuje klucze sesji W LOGU.
		formCode z nagłówka XML faktury w logu (`_kod_formularza`, 2.208).
		"""
		# Upewnij się, że mamy ważny access token W LOGU
		token_validation = self.validate_tokens()
		if not token_validation.get('success'):
			return token_validation
		
		try:
			# Klucz AES i IV sesji, klucz zaszyfrowany kluczem MF (metoda wspólna z paczką – #32)
			raw_key, raw_iv, encryption = self._nowy_klucz_symetryczny()

			# Wyślij request
			response = self._make_request(
				'POST', 
				'/sessions/online',
				json={
					"formCode": self._kod_formularza(),
					"encryption": encryption,
				}
			)
			
			data = response.json()
			_logger.debug("[KSeF] Open session response: %s", mask_secrets(data))
			
			# Funkcja pomocnicza do konwersji daty
			def convert_ksef_date(date_str):
				"""Konwertuje datę z KSeF (ISO z mikrosekundami) na format Odoo"""
				if not date_str:
					return False
				try:
					# Usuń mikrosekundy (część po kropce) i strefę czasową
					if '.' in date_str:
						date_str = date_str.split('.')[0]
					if '+' in date_str:
						date_str = date_str.split('+')[0]
					if 'Z' in date_str:
						date_str = date_str.replace('Z', '')
					
					# Konwertuj na datetime Odoo
					dt = datetime.fromisoformat(date_str)
					return fields.Datetime.to_string(dt)
				except Exception as e:
					_logger.warning("[KSeF] Date conversion failed for %s: %s", date_str, e)
					return date_str  # Zwróć oryginał jeśli się nie uda
			
			# ZAPISZ DANE SESJI W LOGU z konwersją daty!
			update_vals = {
				'ksef_session_token': data.get('referenceNumber'), ###data.get('sessionId') or data.get('referenceNumber'),	XXX
				'ksef_session_valid_until': convert_ksef_date(data.get('validUntil')),
				'ksef_session_key': base64.b64encode(raw_key).decode(),  # Binary!
				'ksef_session_iv': base64.b64encode(raw_iv).decode(),	 # Binary!
				###'ksef_reference_number': data.get('referenceNumber'),	XXX
			}
			
			self.log.write(update_vals)
			
			_logger.info("[KSeF] Session opened, saved to log %s", self.log.id)
			_logger.debug("[KSeF] Session valid until: %s", update_vals['ksef_session_valid_until'])
			
			return {
				"success": True,
				"data": data,
				"message": "Session opened and saved to log"
			}
			
		except KsefLimitException:
			raise
		except Exception as e:
			_logger.error("[KSeF] Open session failed: %s", e, exc_info=True)
			return {
				"success": False,
				"error": str(e)
			}

	# ---------------------- PAYLOAD INVOICE MODE -------------

	def _extend_send_invoice_payload(self, payload):
		"""
		Rozszerza payload send_invoice o pola sterujące trybem fakturowania.

		Obsługiwane przypadki:
			- ONLINE (bez dodatkowych pól)
			- OFFLINE (offlineMode: true) - każdy rodzaj trybu offline
			- korekta techniczna
		"""
		log = self.log
		move = log.env[log.document_model].browse(log.document_id).exists()
		if not move:
			return payload

		# ---------------------------
		# 1. OFFLINE MODE
		# ---------------------------

		# invoicingMode usunięte w 2.39 - pola nie ma w SendInvoiceRequest (open-api.json); tryb offline
		# zgłasza wyłącznie offlineMode.
		if move.ksef_offline_mode:
			payload["offlineMode"] = True

		# ---------------------------
		# 2. KOREKTA TECHNICZNA (2.54) - skrót pierwotnej, odrzuconej faktury offline
		# ---------------------------
		# offline/korekta-techniczna.md: offlineMode: true + hashOfCorrectedInvoice, tylko sesja interaktywna
		hash_pierwotny = (log.context_json or {}).get("hash_of_corrected_invoice")
		if hash_pierwotny:
			payload["offlineMode"] = True
			payload["hashOfCorrectedInvoice"] = hash_pierwotny

		return payload

	# ---------------------- SEND INVOICE ---------------------

	def send_invoice(self, xml_bytes):
		"""
		Wysyła fakturę używając DANYCH SESJI Z LOGU.
		"""
		# 1. Walidacja - czy mamy sesję W LOGU
		if not self.log.ksef_session_token:
			return {
				"success": False,
				"error": "No active session in log. Run open_session() first."
			}
		
		if not self.log.ksef_session_key or not self.log.ksef_session_iv:
			return {
				"success": False,
				"error": "Missing session keys in log. Run open_session() first."
			}
		
		_logger.debug("[KSeF] Sending invoice using session from log %s", self.log.id)

		# na potrzeby timeline
		log = self.log
		move = log.env[log.document_model].browse(log.document_id).exists()
		
		try:
			# 2. Pobierz klucze Z LOGU
			key = self.log.ksef_session_key.content
			iv = self.log.ksef_session_iv.content
			
			# 3. Oblicz hash oryginalnego XML
			xml_hash = hashlib.sha256(xml_bytes).digest()
			xml_hash_b64 = base64.b64encode(xml_hash).decode('utf-8')
			
			# 4. Szyfruj XML
			padder = sym_padding.PKCS7(128).padder()
			padded_data = padder.update(xml_bytes) + padder.finalize()
			
			cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
			encryptor = cipher.encryptor()
			encrypted_data = encryptor.update(padded_data) + encryptor.finalize()
			
			# 5. Hash zaszyfrowanych danych
			encrypted_hash = hashlib.sha256(encrypted_data).digest()
			encrypted_hash_b64 = base64.b64encode(encrypted_hash).decode('utf-8')
			
			# 6. Payload
			payload = {
				"invoiceHash": xml_hash_b64,
				"invoiceSize": len(xml_bytes),
				"encryptedInvoiceHash": encrypted_hash_b64,
				"encryptedInvoiceSize": len(encrypted_data),
				"encryptedInvoiceContent": base64.b64encode(encrypted_data).decode('utf-8')
			}

			payload = self._extend_send_invoice_payload(payload)
			
			# 7. Wywołaj API (używa access token Z LOGU przez _make_request)
			endpoint = f"{self.api_url}/sessions/online/{self.log.ksef_session_token}/invoices"
			response = self._make_request('POST', endpoint, json=payload)
			data = response.json()
			
			# 8. ZAPISZ WYNIK W LOGU
			update_vals = {
				'ksef_invoice_number': data.get('invoiceReferenceNumber'),
				'ksef_reference_number': data.get('referenceNumber'),
				'ksef_sent_datetime': fields.Datetime.now(),
				'ksef_processing_code': data.get('processingCode'),
				'ksef_api_status_message': data.get('processingDescription'),
				'ksef_http_status': response.status_code,
				'payload_request': json.dumps(payload, ensure_ascii=False),
				'payload_response': json.dumps(data, ensure_ascii=False),
				"ksef_invoice_hash": xml_hash_b64,
			}
			
			#if data.get('invoiceHash'):
			#	update_vals['ksef_invoice_hash'] = data['invoiceHash']

			###_logger.info("[KSeF][Python] Finale: update_vals %s", mask_secrets(update_vals))
			self.log.write(update_vals)

			# aktualizacja timeline
			move.ksef_sent_state = "success"
			move.ksef_sent_date = fields.Datetime.now()

			return {
				"success": True,
				"data": data,
				"context_updates": update_vals
			}

		except TokenExpiredException:
			# Token wygasł ale mamy refresh token - próbuj odświeżyć
			_logger.debug("[KSeF] Token expired, attempting refresh for send_invoice")
			
			refresh_result = self.refresh_tokens()  # to NIE używa _make_request!
			
			if refresh_result.get('success'):
				# Ponów operację
				return self.send_invoice(xml_bytes)
			else:
				# Refresh nie zadziałał - potrzebna autoryzacja
				self.log.write({
					'ksef_operation': 'auth',
					'ksef_next_execution': fields.Datetime.now(),
					'provider_message': 'Token refresh failed - reauthentication required',
					'ksef_status': 'pending',
				})
				return {
					'success': False,
					'error': 'Token refresh failed - reauthentication required',
					'requires_auth': True,
				}
			
		except KsefLimitException:
			raise
		except Exception as e:
			_logger.error("[KSeF] Send invoice failed: %s", e, exc_info=True)
			# aktualizacja timeline
			move.ksef_sent_state = "error"
			move.ksef_sent_date = fields.Datetime.now()
			return {
				"success": False,
				"error": str(e)
			}
	# --------------------- CHECK STATUS ---------------------

	def check_invoice_status(self):
		"""
		Sprawdza status faktury używając reference number Z LOGU.
		"""
		if not self.log.ksef_reference_number:
			return {
				"success": False,
				"error": "No reference number in log"
			}
		
		try:
			# na potrzeby timeline
			log = self.log
			move = log.env[log.document_model].browse(log.document_id).exists()

			endpoint = f"{self.api_url}/sessions/{self.log.ksef_session_token}/invoices/{self.log.ksef_reference_number}"
			response = self._make_request('GET', endpoint)
			data = response.json()
			
			# Zapisz status w logu
			self.log.write({
				'ksef_api_status_code': data.get('statusCode'),
				'ksef_api_status_message': data.get('statusDescription'),
				'ksef_processing_code': data.get('processingCode'),
				'payload_response': json.dumps(data, ensure_ascii=False)
			})

			# timeline - decyduje kod statusu faktury (np. 440 = duplikat), nie samo powodzenie zapytania
			stan = self.log._ksef_stan_przyjecia(data)
			if move and stan:
				move.ksef_accepted_state = stan
				move.ksef_accepted_date = fields.Datetime.now()
			
			return {
				"success": True,
				"data": data
			}
			
		except KsefLimitException:
			raise
		except Exception as e:
			# timeline
			move.ksef_accepted_state = "error"
			move.ksef_accepted_date = fields.Datetime.now()

			return {
				"success": False,
				"error": str(e)
			}

	# --------------------- DOWNLOAD UPO ---------------------

	def download_upo(self):
		"""
		Pobiera UPO dla faktury z LOGU.
		"""
		if not self.log.ksef_reference_number:
			return {
				"success": False,
				"error": "No reference number in log"
			}
		
		try:

			endpoint = f"{self.api_url}/sessions/{self.log.ksef_session_token}/invoices/{self.log.ksef_reference_number}/upo"

			#_logger.info( 
			#	f"\n📢 self.log.ksef_invoice_number = {self.log.ksef_invoice_number}"
			#	f"\n📢 endpoint = {endpoint}"
			#)
			response = self._make_request('GET', endpoint)
			
			# response.content to binarny XML UPO
			upo_content = response.content
			
			# Zapisz jako załącznik (metoda w logu)
			if upo_content:
				self._attach_upo(upo_content)

			return {
				"success": True,
				"data": {
					"content_size": len(upo_content),
					"content_type": response.headers.get('Content-Type')
				},
				"upo_binary": upo_content  # dla _process_python_flow
			}
			
		except KsefLimitException:
			raise
		except Exception as e:
			return {
				"success": False,
				"error": str(e)
			}

	# --------------------- CLOSE SESSION ---------------------

	def close_session(self):
		"""
		Zamyka sesję i CZYŚCI DANE SESJI Z LOGU.
		"""
		if not self.log.ksef_session_token:
			return {
				"success": False,
				"error": "No active session in log"
			}
		
		try:
			endpoint = f"{self.api_url}/sessions/online/{self.log.ksef_session_token}/close"
			response = self._make_request('POST', endpoint)
			
			# Wyczyść dane sesji Z LOGU (ale zostaw tokeny!)
			self.log.write({
				'ksef_session_token': False,
				'ksef_session_key': False,
				'ksef_session_iv': False,
				'ksef_session_valid_until': False,
			})
			
			return {
				"success": True,
				"data": response.json() if response.content else {}
			}
			
		except KsefLimitException:
			raise
		except Exception as e:
			# Nawet przy błędzie API - sesja i tak może być zamknięta
			# Wyczyść dane sesji z logu
			self.log.write({
				'ksef_session_token': False,
				'ksef_session_key': False,
				'ksef_session_iv': False,
				'ksef_session_valid_until': False,
			})
			return {
				"success": False,
				"error": str(e)
			}


	# --------------------- IMPORT INVOICE --------------------

	def get_received_invoices(self, date_from, date_to=None, page_size=100, page_offset=0,
			date_type="PermanentStorage", sort_order="Asc", subject_type="Subject2", filtry=None):
		"""
		Pobiera jedną stronę listy metadanych faktur z KSeF (subject_type: Subject1 - wystawione,
		Subject2 - otrzymane).

		POST /invoices/query/metadata: pageOffset = numer strony (0 = pierwsza), pageSize 10-250,
		sortOrder Asc/Desc. Odpowiedź: invoices, hasMore, isTruncated, permanentStorageHwmDate.
		date_from / date_to - datetime (naiwny = UTC), wysyłane w UTC z sufiksem Z.
		Dla PermanentStorage zakres kończy się na permanentStorageHwmDate - dane poniżej tej
		daty są w KSeF kompletne.
		"""
		endpoint = f"{self.api_url}/invoices/query/metadata"

		date_range = {
			"dateType": date_type,
			"from": ksef_utc_iso(date_from),
		}
		if date_to:
			date_range["to"] = ksef_utc_iso(date_to)
		if date_type == "PermanentStorage":
			date_range["restrictToPermanentStorageHwmDate"] = True

		payload = {
			"subjectType": subject_type,
			"dateRange": date_range,
			**(filtry or {}),		# dodatkowe filtry InvoiceQueryFilters (odtworzenie sprzedaży, #44)
		}

		params = {
			"pageSize": page_size,
			"pageOffset": page_offset,
			"sortOrder": sort_order,
		}
		
		try:
			response = self._make_request('POST', endpoint, json=payload, params=params)
			return {
				"success": True,
				"data": response.json(),
				"status_code": response.status_code,
			}
		except KsefLimitException:
			raise
		except Exception as e:
			return {
				"success": False,
				"error": str(e),
			}

	def zlec_paczke_faktur(self, date_from, date_to, date_type="PermanentStorage", subject_type="Subject2",
			filtry=None):
		"""
		Zlecenie przygotowania paczki faktur (#32): POST /invoices/exports – filtr jak dla listy faktur,
		paczka szyfrowana nowym kluczem AES-256 (klucz zaszyfrowany kluczem MF). KSeF przygotowuje paczkę
		asynchronicznie; stan: GET /invoices/exports/{referenceNumber}.

		Zwraca: success, data (odpowiedź KSeF z referenceNumber), status_code, payload_request (bez klucza),
		klucz, iv (bajty – do odszyfrowania części paczki) albo error.
		"""
		date_range = {
			"dateType": date_type,
			"from": ksef_utc_iso(date_from),
		}
		if date_to:
			date_range["to"] = ksef_utc_iso(date_to)
		if date_type == "PermanentStorage":
			date_range["restrictToPermanentStorageHwmDate"] = True
		filters = {
			"subjectType": subject_type,
			"dateRange": date_range,
			**(filtry or {}),		# dodatkowe filtry InvoiceQueryFilters (odtworzenie sprzedaży, #44)
		}
		try:
			klucz, iv, encryption = self._nowy_klucz_symetryczny()
			response = self._make_request('POST', f"{self.api_url}/invoices/exports",
				json={"encryption": encryption, "filters": filters})
			return {
				"success": True,
				"data": response.json(),
				"status_code": response.status_code,
				"payload_request": {"filters": filters},
				"klucz": klucz,
				"iv": iv,
			}
		except KsefLimitException:
			raise
		except Exception as e:
			return {
				"success": False,
				"error": str(e),
				"payload_request": {"filters": filters},
			}

	def status_paczki_faktur(self, numer):
		"""
		Status przygotowania paczki faktur (#32): GET /invoices/exports/{referenceNumber}.
		Odpowiedź: status (code, description), package (invoiceCount, size, parts z adresami do pobrania,
		isTruncated, lastPermanentStorageDate, permanentStorageHwmDate). Adresy części są generowane przy
		każdym odczycie statusu.
		"""
		try:
			response = self._make_request('GET', f"{self.api_url}/invoices/exports/{numer}")
			return {
				"success": True,
				"data": response.json(),
				"status_code": response.status_code,
			}
		except KsefLimitException:
			raise
		except Exception as e:
			return {
				"success": False,
				"error": str(e),
			}

	def pobierz_czesc_paczki(self, czesc, klucz, iv, plik, offset):
		"""
		Pobranie jednej części paczki (#32) z adresu ze statusu paczki – bez tokenu i poza limitami API –
		odszyfrowanie strumieniowe i dopisanie do `plik` od `offset` (ksef_paczka.dopisz_czesc: rozmiary
		i skróty SHA-256). Zwraca success i rozmiar odszyfrowanej części albo error.
		"""
		from . import ksef_paczka
		try:
			response = self._make_request(czesc.get('method') or 'GET', czesc['url'], bearer=None, surowa=True,
				poza_limitami=True, stream=True, timeout=(TIMEOUT, 600))
			try:
				if response.status_code != 200:
					return {"success": False, "status_code": response.status_code,
						"error": f"Część {czesc.get('ordinalNumber')} paczki: HTTP {response.status_code}"}
				rozmiar = ksef_paczka.dopisz_czesc(response.iter_content(ksef_paczka.BLOK), plik, offset,
					klucz, iv, czesc)
			finally:
				response.close()
			return {"success": True, "rozmiar": rozmiar, "status_code": response.status_code}
		except KsefLimitException:
			raise
		except Exception as e:
			return {"success": False, "error": str(e)}

	def get_invoice_by_number(self, ksef_number):
		"""
		Pobiera pojedynczą fakturę XML z KSeF.
		Używa GET /invoices/ksef/{ksefNumber} (zgodnie z Javą)
		"""
		endpoint = f"{self.api_url}/invoices/ksef/{ksef_number}"

		try:
			response = self._make_request('GET', endpoint, headers={'Accept': 'application/xml'})
			
			xml_bytes = response.content  # Surowe bajty XML
			xml_base64 = base64.b64encode(xml_bytes).decode('utf-8')
			
			# Oblicz hash z surowego XML (zgodnie z KSeF)
			xml_hash = hashlib.sha256(xml_bytes).digest()
			xml_hash_b64 = base64.b64encode(xml_hash).decode('utf-8')
			_logger.debug("xml_hash %s xml_hash_b64 %s", xml_hash, xml_hash_b64)
			return {
				"success": True,
				"data": {
					"ksef_number": ksef_number,
					"xml_base64": xml_base64,
					"file_size": len(xml_bytes),
					"ksef_invoice_hash": xml_hash_b64,  # ← hash zgodny z KSeF
				},
				"status_code": response.status_code,
			}
		except KsefLimitException:
			raise
		except Exception as e:
			_logger.debug("ERROR %s", e)
			return {
				"success": False,
				"error": str(e),
			}

	# ============================================================
	# METODY POMOCNICZE (niezmienione, ale używają self.log)
	# ============================================================

	def _get_config_api_url(self):
		"""
		Zwraca URL API KSeF z konfiguracji providera.
		"""
		if not self.provider.base_url:
			raise UserError("Brak skonfigurowanego base_url w providerze KSeF")
		
		# Usuń końcowy slash jeśli istnieje
		base_url = self.provider.base_url.rstrip('/')
		return base_url	
	
	# --------------------- LIMITY API (#33) ---------------------

	def _klucz_limitu(self):
		"""KSeF nalicza limity dla pary kontekst (NIP) i adres IP, osobno na każdym środowisku."""
		return (self.environment or "", (self.company_nip or "").strip())

	def _limit(self, do, przyczyna):
		"""Wyjątek „odłóż do”; czas w komunikacie w strefie użytkownika."""
		lokalnie = fields.Datetime.context_timestamp(self.provider, do)
		teraz = fields.Datetime.context_timestamp(self.provider, fields.Datetime.now())
		kiedy = lokalnie.strftime("%H:%M" if lokalnie.date() == teraz.date() else "%Y-%m-%d %H:%M")
		return KsefLimitException(f"Limit KSeF – spróbuj po {kiedy} ({przyczyna})", do, przyczyna)

	def _sprawdz_blokade(self, grupa=None):
		blokada = self.provider.env["ksef.api.blokada"]._aktywna(*self._klucz_limitu(), grupa)
		if blokada:
			raise self._limit(blokada.do, f"blokada po HTTP 429: {blokada.przyczyna or ''}".strip())

	def _czy_import(self):
		"""Wywołanie w ramach importu (udział importu w puli – #33)."""
		log = self.log
		return bool(log) and (log.direction == "import" or (log.ksef_operation or "").startswith(("import", "restore")))

	def _zarezerwuj_limit(self, method, url):
		"""Limit API (#33): blokada po 429 dla grupy endpointu, potem rezerwacja w liczniku (okna 1 s/60 s/60 min
		z zapasem); brak miejsca – wyjątek „odłóż do”. Zasoby publiczne – bez licznika. Zwraca grupę."""
		from .ksef_api_limity import klasyfikuj		# tu, nie na górze: moduł z modelami ładuje się po konfiguracji KSeF
		grupa, klucz = klasyfikuj(method, urlparse(url).path)
		self._sprawdz_blokade(grupa)		# zasób publiczny – tylko blokada całego NIP-u
		if not grupa:
			return None
		srodowisko, nip = self._klucz_limitu()
		brak = self.provider.env["ksef.api.wywolanie"]._zarezerwuj(srodowisko, nip, grupa, klucz, self._czy_import())
		if brak:
			raise self._limit(*brak)
		return grupa

	@staticmethod
	def _retry_after(response, domyslnie=60):
		"""Sekundy z nagłówka Retry-After (ksef-docs: liczba sekund); brak albo inny format – domyślnie."""
		try:
			return max(1, int(str((response.headers or {}).get("Retry-After", "")).strip()))
		except (TypeError, ValueError):
			return domyslnie

	def _obsluz_429(self, response, method, url, grupa=None):
		"""HTTP 429: blokada (środowisko, NIP, grupa endpointu) do terminu z Retry-After i wyjątek „odłóż do”."""
		if response.status_code != 429:
			return
		sekundy = self._retry_after(response)
		do = fields.Datetime.now() + timedelta(seconds=sekundy)
		przyczyna = f"HTTP 429 {method.upper()} {urlparse(url).path}"
		self.provider.env["ksef.api.blokada"]._zapisz(*self._klucz_limitu(), do, przyczyna, grupa)
		raise self._limit(do, przyczyna)

	def _make_request(self, method, endpoint, operation_context=None, bearer=TOKEN_Z_LOGU, surowa=False, poza_limitami=False,
			**kwargs):
		"""
		Wykonuje zapytanie HTTP z obsługą tokenów. Jedyne miejsce wysyłania żądań do API KSeF
		(miejsce na kontrolę limitów API, #33).

		:param method: metoda HTTP (GET, POST, etc.)
		:param endpoint: endpoint API
		:param operation_context: kontekst operacji (np. 'send_invoice') do logowania
		:param bearer: token do nagłówka Authorization – domyślnie token dostępu z logu;
			None – bez nagłówka (np. challenge, klucze publiczne)
		:param surowa: True – odpowiedź bez obsługi błędów (401, raise_for_status, UserError);
			błędy obsługuje wywołujący (logowanie, odświeżanie tokenu)
		:param poza_limitami: True – żądanie poza limitami API i bez tokenu niezależnie od hosta (część paczki, #32:
			na KSeF TE link do części bywa na hoście API – z tokenem magazyn odpowiadał HTTP 403)
		:param kwargs: dodatkowe argumenty dla requests
		:return: response object
		:raises: UserError gdy autoryzacja jest niemożliwa
		"""
		kwargs.setdefault('headers', {})
		kwargs.setdefault('timeout', TIMEOUT)

		full_url = endpoint if endpoint.startswith('http') else f"{self.api_url}{endpoint}"
		# Adres spoza API KSeF (np. część paczki w magazynie MF, #32): bez tokenu i poza limitami API
		# (ksef-docs: link do części „nie podlega limitom API i nie wymaga przesyłania tokenu”)
		poza_api = poza_limitami or urlparse(full_url).netloc != urlparse(self.api_url).netloc

		# Dodaj token do nagłówka
		if bearer is TOKEN_Z_LOGU:
			bearer = None if poza_api else self.log.ksef_access_token
		if bearer:
			kwargs['headers']['Authorization'] = f'Bearer {bearer}'

		# Limit API (#33): blokada po 429 i rezerwacja w liczniku – bez miejsca żądanie nie wychodzi
		grupa = None if poza_api else self._zarezerwuj_limit(method, full_url)

		if surowa:
			response = requests.request(method, full_url, **kwargs)
			self._obsluz_429(response, method, full_url, grupa)
			return response

		try:
			response = requests.request(method, full_url, **kwargs)
			self._obsluz_429(response, method, full_url, grupa)
			
			# Jeśli 401 - token wygasł
			if response.status_code == 401:
				_logger.warning("[KSeF] Token expired for %s", operation_context or 'unknown operation')
				
				# Sprawdź czy refresh token istnieje i jest ważny
				refresh_token = self.log.ksef_refresh_token
				refresh_valid_until = self.log.ksef_refresh_token_valid_until
				
				refresh_valid = False
				if refresh_token and refresh_valid_until:
					now = fields.Datetime.now()
					if now < refresh_valid_until:
						refresh_valid = True
				
				if refresh_valid:
					# Mamy ważny refresh token - próbujemy odświeżyć
					_logger.debug("[KSeF] Refresh token valid, attempting refresh")
					
					# Wykonaj refresh poza tą metodą (bez rekurencji!)
					# Metoda refresh_tokens() powinna być wywołana przez caller
					raise TokenExpiredException("Token expired, refresh possible")
				else:
					# Refresh token też nieważny - koniec, potrzebna nowa autoryzacja
					_logger.error("[KSeF] Refresh token also invalid - reauthentication required")
					
					# Aktualizuj log - ustaw operację na auth
					self.log.write({
						'ksef_operation': 'auth',
						'ksef_next_execution': fields.Datetime.now(),
						'provider_message': 'Token expired and refresh token invalid - reauthentication required',
						'ksef_status': 'pending',
					})
					
					raise UserError("Token expired - reauthentication scheduled")
			
			# Inne błędy HTTP
			response.raise_for_status()
			return response
			
		except requests.exceptions.RequestException as e:
			error_text = e.response.text if e.response is not None else str(e)
			_logger.exception("[KSeF] Request failed: %s", error_text)
			raise UserError(f"KSeF API Error: {error_text}")


	def _get_public_keys(self):
		"""
		Pobiera klucze publiczne MF (niezmienione, ale używa providera)
		"""
		endpoint = f"{self.api_url}/security/public-key-certificates"
		headers = {'Accept': 'application/json'}
		
		try:
			response = self._make_request('GET', endpoint, bearer=None, surowa=True, headers=headers, timeout=TIMEOUT)
			response.raise_for_status()
			certs_data = response.json()
			
			public_keys = {'symmetric': None, 'token': None}
			
			for cert_info in certs_data:
				usage = cert_info.get('usage', [])
				
				if not set(usage) & {'SymmetricKeyEncryption', 'KsefTokenEncryption'}:
					continue
				
				cert_b64 = cert_info['certificate']
				cert_der = base64.b64decode(cert_b64)
				cert = x509.load_der_x509_certificate(cert_der)
				public_key = cert.public_key()
				public_key_pem = public_key.public_bytes(
					encoding=serialization.Encoding.PEM,
					format=serialization.PublicFormat.SubjectPublicKeyInfo
				).decode('utf-8')
				
				if 'SymmetricKeyEncryption' in usage:
					public_keys['symmetric'] = public_key_pem
				if 'KsefTokenEncryption' in usage:
					public_keys['token'] = public_key_pem
			
			if not public_keys['symmetric'] or not public_keys['token']:
				raise UserError("Could not find all required KSeF public keys")
			
			return public_keys
			
		except KsefLimitException:
			raise
		except Exception as e:
			raise UserError(f"Could not fetch KSeF public keys: {e}")
	
	def _get_challenge(self):
		"""Pobiera challenge (niezmienione)"""
		endpoint = f"{self.api_url}/auth/challenge"
		try:
			response = self._make_request('POST', endpoint, bearer=None, surowa=True, timeout=TIMEOUT)
			response.raise_for_status()
			return response.json()
		except KsefLimitException:
			raise
		except Exception as e:
			raise UserError(f"Failed to get challenge: {e}")

	# ============================================================
	# =====================  ATTACHMENTS  ========================
	# ============================================================

	def _attach_upo(self, upo_binary):
		"""
		Zapisuje UPO jako załącznik do communication.log.
		"""

		filename = f"UPO_{self.log.ksef_invoice_number}.xml"

		model = self.log.document_model
		rekord = self.log.document_id

		attachment = self.log.env['ir.attachment'].create({
			'company_id': rekord.company_id.id,
			'name': filename,
			'type': 'binary',
			'raw': upo_binary,
			'res_model': model,
			'res_id': rekord,
			'mimetype': 'application/xml',
		})

		return attachment
"""
	ProviderXadesSigner
"""
class ProviderXadesSigner:
	"""
	Tworzy podpisy XAdES-BES dla autoryzacji KSeF.
	Używa certyfikatów AUTH z konfiguracji providera.
	"""
	
	def __init__(self, provider):
		"""
		Inicjalizuje signer z certyfikatami z providera KSeF.
		
		Args:
			provider: communication.provider.ksef record
		"""
		self.provider = provider
		self._load_auth_certificate()
	
	def _load_auth_certificate(self):
		"""Ładuje certyfikat AUTH z keystore p12"""
		if not self.provider.auth_keystore_p12:
			raise UserError("Brak keystore AUTH w konfiguracji providera KSeF")
		
		# Pobierz dane p12 z załącznika
		p12_bytes = self.provider.auth_keystore_p12.raw.content
		
		# Wczytaj p12
		password = self.provider.auth_keystore_password or ''
		if isinstance(password, str):
			password = password.encode('utf-8')
		
		try:
			private_key, certificate, additional_certs = pkcs12.load_key_and_certificates(
				p12_bytes,
				password
			)
		except Exception as e:
			raise UserError(f"Nie można wczytać keystore AUTH: {e}")
		
		if not private_key or not certificate:
			raise UserError("Keystore AUTH nie zawiera klucza prywatnego lub certyfikatu")
		
		self.private_key = private_key
		self.cert = certificate
		self.additional_certs = additional_certs
		
		_logger.debug("[KSeF] Loaded AUTH certificate: %s", certificate.subject.rfc4514_string())
	
	@staticmethod
	def _calculate_digest(node):
		"""Oblicza digest SHA-256 dla znormalizowanego węzła XML"""
		c14n_node = etree.tostring(node, method="c14n", exclusive=True, with_comments=False, strip_text=False)
		digest = hashes.Hash(hashes.SHA256())
		digest.update(c14n_node)
		return base64.b64encode(digest.finalize()).decode('utf-8')
	
	def _der_to_raw_ecdsa(self, signature):
		"""Konwertuje podpis ECDSA z DER do raw"""
		r, s = decode_dss_signature(signature)
		key_size = (self.private_key.curve.key_size + 7) // 8
		return r.to_bytes(key_size, 'big') + s.to_bytes(key_size, 'big')
	
	def _build_qualifying_properties(self, signature_node, sig_id, props_id):
		"""Buduje węzeł QualifyingProperties dla XAdES-BES"""
		NS_DS = "http://www.w3.org/2000/09/xmldsig#"
		NS_XADES = "http://uri.etsi.org/01903/v1.3.2#"
		
		object_node = etree.SubElement(signature_node, etree.QName(NS_DS, "Object"))
		qualifying_props_node = etree.SubElement(object_node, etree.QName(NS_XADES, "QualifyingProperties"), Target=f"#{sig_id}")
		signed_props_node = etree.SubElement(qualifying_props_node, etree.QName(NS_XADES, "SignedProperties"), Id=props_id)
		signed_sig_props_node = etree.SubElement(signed_props_node, etree.QName(NS_XADES, "SignedSignatureProperties"))
		
		# SigningTime
		now = datetime.now(timezone.utc)
		etree.SubElement(signed_sig_props_node, etree.QName(NS_XADES, "SigningTime")).text = now.strftime('%Y-%m-%dT%H:%M:%SZ')
		
		# SigningCertificate
		signing_cert_node = etree.SubElement(signed_sig_props_node, etree.QName(NS_XADES, "SigningCertificate"))
		cert_node = etree.SubElement(signing_cert_node, etree.QName(NS_XADES, "Cert"))
		cert_digest_node = etree.SubElement(cert_node, etree.QName(NS_XADES, "CertDigest"))
		etree.SubElement(cert_digest_node, etree.QName(NS_DS, "DigestMethod"), Algorithm="http://www.w3.org/2001/04/xmlenc#sha256")
		
		# DigestValue certyfikatu
		cert_digest = hashes.Hash(hashes.SHA256())
		cert_digest.update(self.cert.public_bytes(serialization.Encoding.DER))
		etree.SubElement(cert_digest_node, etree.QName(NS_DS, "DigestValue")).text = base64.b64encode(cert_digest.finalize()).decode('utf-8')
		
		# IssuerSerial
		issuer_serial_node = etree.SubElement(cert_node, etree.QName(NS_XADES, "IssuerSerial"))
		etree.SubElement(issuer_serial_node, etree.QName(NS_DS, "X509IssuerName")).text = self.cert.issuer.rfc4514_string()
		etree.SubElement(issuer_serial_node, etree.QName(NS_DS, "X509SerialNumber")).text = str(self.cert.serial_number)
		
		return self._calculate_digest(signed_props_node)
	
	def sign_authentication_challenge(self, challenge_code, nip):
		"""
		Tworzy podpisany XML dla autoryzacji XAdES.
		
		Args:
			challenge_code (str): Kod challenge z KSeF
			nip (str): NIP firmy (z konfiguracji providera)
		
		Returns:
			str: Podpisany XML jako string
		"""
		# 1. Stwórz bazowy XML
		xml_to_sign_str = f'<AuthTokenRequest xmlns="http://ksef.mf.gov.pl/auth/token/2.0"><Challenge>{challenge_code}</Challenge><ContextIdentifier><Nip>{nip}</Nip></ContextIdentifier><SubjectIdentifierType>certificateSubject</SubjectIdentifierType></AuthTokenRequest>'
		root = etree.fromstring(xml_to_sign_str)
		
		# 2. Określ algorytm podpisu
		is_rsa = isinstance(self.private_key, rsa.RSAPrivateKey)
		sig_alg_uri = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256" if is_rsa else "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256"
		
		# 3. Namespaces
		NS_DS = "http://www.w3.org/2000/09/xmldsig#"
		
		# 4. Generuj ID
		sig_id = f"signature-{uuid.uuid4()}"
		props_id = f"signedprops-{uuid.uuid4()}"
		
		# 5. Stwórz węzeł Signature
		signature_node = etree.SubElement(
			root, 
			etree.QName(NS_DS, "Signature"), 
			Id=sig_id, 
			nsmap={'ds': NS_DS, 'xades': "http://uri.etsi.org/01903/v1.3.2#"}
		)
		
		# 6. SignedInfo
		signed_info_node = etree.SubElement(signature_node, etree.QName(NS_DS, "SignedInfo"))
		etree.SubElement(signed_info_node, etree.QName(NS_DS, "CanonicalizationMethod"), Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#")
		etree.SubElement(signed_info_node, etree.QName(NS_DS, "SignatureMethod"), Algorithm=sig_alg_uri)
		
		# 7. Reference do dokumentu
		ref1 = etree.SubElement(signed_info_node, etree.QName(NS_DS, "Reference"), Id=f"reference-{uuid.uuid4()}", URI="")
		transforms = etree.SubElement(ref1, etree.QName(NS_DS, "Transforms"))
		etree.SubElement(transforms, etree.QName(NS_DS, "Transform"), Algorithm="http://www.w3.org/2000/09/xmldsig#enveloped-signature")
		etree.SubElement(ref1, etree.QName(NS_DS, "DigestMethod"), Algorithm="http://www.w3.org/2001/04/xmlenc#sha256")
		digest1_node = etree.SubElement(ref1, etree.QName(NS_DS, "DigestValue"))
		
		# 8. Reference do SignedProperties
		ref2 = etree.SubElement(signed_info_node, etree.QName(NS_DS, "Reference"), Type="http://uri.etsi.org/01903#SignedProperties", URI=f"#{props_id}")
		transforms2 = etree.SubElement(ref2, etree.QName(NS_DS, "Transforms"))
		etree.SubElement(transforms2, etree.QName(NS_DS, "Transform"), Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#")
		etree.SubElement(ref2, etree.QName(NS_DS, "DigestMethod"), Algorithm="http://www.w3.org/2001/04/xmlenc#sha256")
		digest2_node = etree.SubElement(ref2, etree.QName(NS_DS, "DigestValue"))
		
		# 9. Oblicz digesty
		temp_root = etree.fromstring(etree.tostring(root))
		temp_root.xpath("./ds:Signature", namespaces={'ds': NS_DS})[0].getparent().remove(
			temp_root.xpath("./ds:Signature", namespaces={'ds': NS_DS})[0]
		)
		digest1_node.text = self._calculate_digest(temp_root)
		digest2_node.text = self._build_qualifying_properties(signature_node, sig_id, props_id)
		
		# 10. Podpisz SignedInfo
		signed_info_c14n = etree.tostring(signed_info_node, method="c14n", exclusive=True, with_comments=False)
		
		if is_rsa:
			signature_val = self.private_key.sign(signed_info_c14n, padding.PKCS1v15(), hashes.SHA256())
		else:
			der_sig = self.private_key.sign(signed_info_c14n, ec.ECDSA(hashes.SHA256()))
			signature_val = self._der_to_raw_ecdsa(der_sig)
		
		# 11. Dodaj SignatureValue
		etree.SubElement(signature_node, etree.QName(NS_DS, "SignatureValue")).text = base64.b64encode(signature_val).decode('utf-8')
		
		# 12. Dodaj KeyInfo z certyfikatem
		key_info_node = etree.SubElement(signature_node, etree.QName(NS_DS, "KeyInfo"))
		x509_data = etree.SubElement(key_info_node, etree.QName(NS_DS, "X509Data"))
		
		# Certyfikat w formacie PEM (bez nagłówków)
		cert_pem = self.cert.public_bytes(serialization.Encoding.PEM)
		cert_lines = cert_pem.decode('utf-8').splitlines()
		cert_content = "".join(cert_lines[1:-1])  # usuń BEGIN/END
		etree.SubElement(x509_data, etree.QName(NS_DS, "X509Certificate")).text = cert_content
		
		# 13. Przenieś Object na koniec (wymagane przez XAdES)
		object_node = signature_node.xpath("./ds:Object", namespaces={'ds': NS_DS})[0]
		signature_node.append(object_node)
		
		# 14. Zwróć jako string
		return etree.tostring(root, xml_declaration=True, encoding="utf-8", standalone="no").decode('utf-8')

#EoF
