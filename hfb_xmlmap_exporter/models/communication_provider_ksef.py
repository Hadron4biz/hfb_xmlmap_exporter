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
#################################################################################
#   Provider KSeF – kompletna obsługa Java JAR z cron i ścieżką konfiguracyjną
#################################################################################
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from datetime import datetime, timedelta, timezone
import re
import os
import json
from lxml import etree
import base64
import hashlib
import zipfile
import shutil
import subprocess
import resource
import tempfile
import logging
import uuid
import psycopg2
from pathlib import Path
import time
import signal
import requests

from .communication_provider_ksef_apiservice import ProviderKsefApiService
from .communication_provider_ksef_apiservice import KsefLimitException
from .communication_provider_ksef_apiservice import ksef_utc_iso
from .communication_provider_ksef_apiservice import ProviderXadesSigner
from .ksef_secrets import mask_secrets, mask_text, mask_preview, safe_json, token_preview
from . import ksef_paczka
from odoo.tools import config as odoo_config

from .ksef_secrets import log_error
_logger = logging.getLogger(__name__)

# Klasy główne klienta Java dla trybu „jeden JAR + klasa główna” (java -cp <JAR> <klasa>).
# Wszystkie pliki JAR klienta mają tę samą zawartość i różnią się tylko klasą główną w manifeście,
# więc gotowa paczka klienta (moduł dodatkowy) może dostarczyć jeden plik zamiast siedmiu.
def _java_bez_limitu_pamieci_odoo():
	"""
	Wywoływane w procesie potomnym tuż przed uruchomieniem Javy (subprocess preexec_fn).
	Worker Odoo ma miękki limit przestrzeni adresowej = limit_memory_hard (domyślnie 2,5 GB), który
	dziedziczyłaby Java - JVM rezerwuje przy starcie więcej (sterta, przestrzeń klas, kod) i nie startuje.
	Miękki limit jest podnoszony do twardego (bez uprawnień administratora); pamięć Javy ograniczają
	jej opcje (-Xmx, -XX:MaxMetaspaceSize). Twardy limit (np. z systemd) pozostaje bez zmian.
	Celowo minimalne: dwa wywołania systemowe, bez logowania i blokad (wykonywane po fork, przed exec).
	"""
	_miekki, twardy = resource.getrlimit(resource.RLIMIT_AS)
	resource.setrlimit(resource.RLIMIT_AS, (twardy, twardy))


KSEF_JAVA_KLASY_GLOWNE = {
	'ksef-auth.jar': 'pl.ksef.auth.Main',
	'ksef-open-session.jar': 'pl.ksef.session.Session',
	'ksef-send-invoice.jar': 'pl.ksef.invoice.Invoice',
	'ksef-close-session.jar': 'pl.ksef.session.SessionClose',
	'ksef-check-status.jar': 'pl.ksef.session.CheckSessionStatus',
	'ksef-get-received-invoices.jar': 'pl.ksef.invoice.GetReceivedInvoices',
}

# =============================================================================
# Rozszerzenie CommunicationLog dla KSeF
# =============================================================================
def _ksef_data_utc(tekst):
	"""Data z KSeF (ISO 8601, np. "2026-12-07T08:43:19.0336803+00:00" albo "...Z") jako datetime w UTC.

	KSeF podaje od 1 do 7 cyfr ułamka sekundy - Python 3.10 (Odoo 18) przyjmuje tylko 3 albo 6.
	Data bez strefy traktowana jako UTC.
	"""
	tekst = tekst.strip().replace('Z', '+00:00')
	tekst = re.sub(r'\.(\d+)', lambda m: '.' + m.group(1)[:6].ljust(6, '0'), tekst)
	data = datetime.fromisoformat(tekst)
	if data.tzinfo is None:
		data = data.replace(tzinfo=timezone.utc)
	return data.astimezone(timezone.utc)


# Zapytanie POST /invoices/query/metadata (ksef-docs/open-api.json): pageSize 10-250,
# zakres dat najwyżej 100 dni.
KSEF_IMPORT_PAGE_SIZE_MIN = 10
KSEF_IMPORT_PAGE_SIZE_MAX = 250
KSEF_IMPORT_MAX_DAYS = 99
# Typ podmiotu: wartość pola konfiguracji import_subject_type -> wartość API (InvoiceQuerySubjectType)
KSEF_IMPORT_SUBJECT_TYPES = {'SUBJECT1': 'Subject1', 'SUBJECT2': 'Subject2'}
# Typ daty zakresu -> pole daty w metadanych faktury (wznawianie po isTruncated, znacznik pobierania)
# Metadane faktury z listy / paczki zapisywane w zleceniu importu (#44, ksef_metadane_faktury)
KSEF_METADANE_ZLECENIA = ('invoiceNumber', 'issueDate', 'invoicingDate', 'acquisitionDate', 'permanentStorageDate')
KSEF_IMPORT_DATE_FIELDS = {
	'PermanentStorage': 'permanentStorageDate',
	'Invoicing': 'invoicingDate',
	'Issue': 'issueDate',
}
# Tolerancja harmonogramu: cron co godzinę startuje kilka sekund wcześniej niż godzinę po poprzednim
# zadaniu - bez tolerancji częstotliwość 1 h dawałaby import co 2 h.
KSEF_IMPORT_FREQUENCY_TOLERANCE = timedelta(minutes=5)
# Import paczkami (#32): odstępy kolejnych sprawdzeń przygotowania paczki [min] i limit ponownych zleceń
KSEF_PACZKA_ODSTEPY_MIN = (1, 2, 4, 8, 10)
# Kolejka: najwięcej logów w przebiegu i najwięcej odtworzeń faktur (#32 – pierwszeństwo wysyłki)
KSEF_KOLEJKA_LIMIT = 20
KSEF_KOLEJKA_KROKI = 5						# udane kroki z połączeniem z KSeF na przebieg kolejki
KSEF_KOLEJKA_ODTWORZENIA = 5				# domyślnie odtworzeń faktur na przebieg kolejki (ustawienie konfiguracji, 2.98)
KSEF_PACZKA_ZAPAS_LINKU = timedelta(minutes=5)	# zapamiętany link do części paczki – ważny co najmniej tyle
KSEF_PACZKA_PONOWNE_ZLECENIA = 3
# Statusy paczki, po których KSeF wymaga nowego zlecenia: wygasła, błąd klucza, nieznany błąd, anulowana
KSEF_PACZKA_KODY_NOWE_ZLECENIE = (210, 415, 500, 550)


def _ksef_data_utc_odoo(tekst):
	"""Data z KSeF jako naiwny datetime UTC (format pól Datetime w Odoo); None, gdy brak."""
	if not tekst:
		return None
	return _ksef_data_utc(tekst).replace(tzinfo=None)


class CommunicationLog(models.Model):
	_inherit = "communication.log"

	# ---------------------------------------------------------------
	# Techniczny status API
	# ---------------------------------------------------------------
	ksef_http_status = fields.Integer(
		string="HTTP Status",
		readonly=True
	)

	ksef_api_status_code = fields.Integer(
		string="KSeF API Status Code",
		readonly=True
	)

	ksef_api_status_message = fields.Text(
		string="KSeF API Status Message",
		readonly=True
	)

	# ---------------------------------------------------------------
	# Metadane odpowiedzi
	# ---------------------------------------------------------------
	ksef_sent_datetime = fields.Datetime(
		string="KSeF Sent Datetime",
		readonly=True
	)

	ksef_processing_code = fields.Char(
		string="KSeF Processing Code",
		readonly=True
	)

	# ------------------------------------------------------------------------
	# ============================================================
	# 1. TOKENY OAUTH (PYTHON BACKEND)
	# ============================================================
	ksef_access_token = fields.Char(
		string="KSeF Access Token",
		groups="base.group_system",
		copy=False,
		help="Access token używany do autoryzacji żądań API KSeF (Python backend)."
	)

	ksef_access_token_valid_until = fields.Datetime(
		string="Access Token Valid Until",
		groups="base.group_system",
		copy=False,
		help="Data i czas wygaśnięcia access token."
	)

	ksef_refresh_token = fields.Char(
		string="KSeF Refresh Token",
		groups="base.group_system",
		copy=False,
		help="Refresh token używany do odświeżania access token."
	)

	ksef_refresh_token_valid_until = fields.Datetime(
		string="Refresh Token Valid Until",
		groups="base.group_system",
		copy=False,
		help="Data i czas wygaśnięcia refresh token."
	)

	ksef_last_auth_datetime = fields.Datetime(
		string="Last Authentication",
		groups="base.group_system",
		copy=False,
		help="Data ostatniej pełnej autoryzacji (auth)."
	)

	ksef_last_refresh_datetime = fields.Datetime(
		string="Last Token Refresh",
		groups="base.group_system",
		copy=False,
		help="Data ostatniego odświeżenia tokena (refresh)."
	)

	# ============================================================
	# 2. SESJA KSeF (JEŚLI OBSŁUGIWANA W PYTHON)
	# ============================================================
	ksef_session_token = fields.Char(
		string="KSeF Session ID",
		groups="base.group_system",
		copy=False,
		help="Identyfikator bieżącej sesji KSeF."
	)

	ksef_session_valid_until = fields.Datetime(
		string="Session Valid Until",
		groups="base.group_system",
		copy=False,
		help="Data wygaśnięcia sesji KSeF."
	)

	ksef_session_key = fields.Binary(
		string="Session AES Key",
		groups="base.group_system",
		copy=False,
		help="Klucz symetryczny AES używany do szyfrowania faktur w sesji."
	)

	ksef_session_iv = fields.Binary(
		string="Session IV",
		groups="base.group_system",
		copy=False,
		help="Wektor inicjujący AES dla sesji KSeF."
	)

	# IMPORT XML DO ODOO (w tym map_invoice_type) - patrz communication_provider_ksef_addons.py

	# ✅ invoiceHash
	ksef_invoice_hash = fields.Char(
		string='KSeF Invoice Hash (SHA-256 Base64)',
		help='SHA-256 hash oryginalnego XML użyty przy wysyłce do KSeF (Base64)',
		tracking=True
	)

	invoice_hash = fields.Char(related='ksef_invoice_hash', string='KSeF Invoice Hash')

	# ============================================
	# Pełna tabela zgodna z dokumentacją KSeF 
	#	-> 💡 do uzupełnienia
	# ============================================
	KSEF_STATUS_MAPPING = {
		# Sesja interaktywna
		100: {'state': 'sent', 'method': 'mark_status_checked', 'desc': 'Sesja OTWARTA - przyjmuje faktury'},
		110: {'state': 'sent', 'method': 'mark_status_checked', 'desc': 'Sesja ZAMKNIĘTA - generowanie UPO w toku'},
		120: {'state': 'sent', 'method': 'mark_status_checked', 'desc': 'UPO gotowe do pobrania'},
		130: {'state': 'error', 'method': 'mark_error', 'desc': 'Sesja ODRZUCONA - błąd'},
		140: {'state': 'error', 'method': 'mark_error', 'desc': 'Sesja ANULOWANA'},
		200: {'state': 'sent', 'method': 'mark_status_checked', 'desc': 'Sesja przetworzona'},
		# Statusy faktur (jeśli będziemy je sprawdzać)
		300: {'state': 'sent', 'method': 'mark_status_checked', 'desc': 'Faktura przyjęta do przetwarzania'},
		310: {'state': 'sent', 'method': 'mark_status_checked', 'desc': 'Faktura przetwarzana'},
		320: {'state': 'received', 'method': 'mark_received', 'desc': 'Faktura przetworzona pomyślnie'},
		330: {'state': 'error', 'method': 'mark_error', 'desc': 'Faktura odrzucona'},
		# Kody błędu weryfikacji faktur (440-459)
		440: {'state': 'error', 'method': 'mark_error', 'desc': 'Sesja bez faktur'},
		441: {'state': 'error', 'method': 'mark_error', 'desc': 'Przekroczono limit faktur w sesji'},
		442: {'state': 'error', 'method': 'mark_error', 'desc': 'Nieprawidłowy format faktury'},
		443: {'state': 'error', 'method': 'mark_error', 'desc': 'Błąd walidacji XML'},
		444: {'state': 'error', 'method': 'mark_error', 'desc': 'Błąd podpisu cyfrowego'},
		445: {'state': 'error', 'method': 'mark_error', 'desc': 'Błąd weryfikacji, brak poprawnych faktur'},
		446: {'state': 'error', 'method': 'mark_error', 'desc': 'Niezgodność danych faktury'},
	}
		
	# ============================================
	# POLA DO STEROWANIA SEKWENCJĄ KSeF
	# ============================================
	
	ksef_operation = fields.Selection([
		('auth', 'Autoryzacja'),
		('open_session', 'Otwarcie sesji'),
		('send_invoice', 'Wysłanie faktury'),
		('check_status', 'Sprawdzenie statusu'),
		('download_upo', 'Pobranie UPO'),
		('close_session', 'Zamknięcie sesji'),
		('import_list', 'Import listy faktur'),
		('import_invoice', 'Import faktury'),
		('import_invoices', 'Import faktur'),
		('restore_invoice','Odtwarzanie Faktury'),
		('completed', 'Zakończono'),
		('failed', 'Niepowodzenie'),
		], 
		string="Bieżąca operacja", 
		tracking=True,
		default='auth')
	
	ksef_next_operation = fields.Selection([
		('auth', 'Autoryzacja'),
		('open_session', 'Otwarcie sesji'),
		('send_invoice', 'Wysłanie faktury'),
		('check_status', 'Sprawdzenie statusu'),
		('download_upo', 'Pobranie UPO'),
		('close_session', 'Zamknięcie sesji'),
		('import_list', 'Import listy faktur'),
		('import_invoice', 'Import faktury'),
		('import_invoices', 'Import faktur'),
		('restore_invoice','Odtwarzanie Faktury'),
		('completed', 'Zakończono'),
		('failed', 'Niepowodzenie'),
		('none', 'Brak następnej'),
		], 
		string="Proces Następny", 
		tracking=True,
		default='open_session')

	ksef_discovered_count = fields.Integer('ile znaleziono')
	ksef_created_jobs = fields.Integer('ile zadań utworzono')
	ksef_import_params = fields.Json(
		string="Parametry importu",
		help="JSON z parametrami importu (date_range, filters, etc.)"
	)

	# ============================================
	# POLA KONFIGURACJI IMPORTU FAKTUR
	# ============================================
	
	ksef_import_days_back = fields.Integer(
		string="Importuj z ostatnich (dni)",
		default=60,
		help="Z ilu ostatnich dni pobierać faktury"
	)
	
	ksef_import_page_size = fields.Integer(
		string="Rozmiar strony paginacji",
		default=50,
		help="Ilość faktur na stronę (KSeF: od 10 do 250)"
	)
	
	ksef_download_all = fields.Boolean(
		string="Pobierz wszystkie faktury",
		default=False,
		help="Pobierz pełne XML faktur razem z listą"
	)
	
	ksef_download_dir = fields.Char(
		string="Katalog pobierania",
		default="/tmp/ksef_invoices",
		help="Ścieżka do zapisu pobranych faktur XML"
	)

	# pola dla obsługi stanów:
	ksef_status = fields.Selection([
		('pending', 'Oczekuje na wykonanie'),
		('in_progress', 'W trakcie wykonywania'),
		('success', 'Sukces'),
		('failed', 'Błąd'),
		('waiting_delay', 'Oczekuje na opóźnienie MF'),
		], 
		string="Status operacji KSeF", 
		tracking=True,
		default='pending')
	
	# Historia wykonanych kroków (do debugowania)
	ksef_history = fields.Json(
		string="Historia kroków KSeF",
		default=[],
		help="Lista wykonanych operacji z timestampami i statusami"
	)

	# Relacja hierarchiczna
	parent_id = fields.Many2one(
		'communication.log', 
		string="Parent Log", 
		ondelete='cascade'
	)

	child_ids = fields.One2many(
		'communication.log', 
		'parent_id', 
		string="Child Operations"
	)

	# Link do utworzonego dokumentu
	import_move_id = fields.Many2one(
		'account.move', 
		string="Imported Invoice", 
		compute='_compute_import_move_id', 
		store=True
	)

	@api.depends('document_model', 'document_id')
	def _compute_import_move_id(self):
		for log in self:
			if log.document_model == 'account.move' and log.document_id:
				log.import_move_id = log.document_id
			else:
				log.import_move_id = False

	# ============================================
	# POLA DO STEROWANIA SEKWENCJĄ KSeF (ZACHOWUJEMY WSZYSTKIE!)
	# ============================================
	
	# 1. IDENTYFIKATORY KSeF (krytyczne)
	ksef_reference_number = fields.Char(string="Numer referencyjny KSeF", tracking=True)
	ksef_invoice_number = fields.Char(string="Numer faktury KSeF")
	
	# 4. RETRY LOGIC (już istniejące - zachowujemy)
	ksef_retry_count = fields.Integer(string="Liczba ponownych prób", default=0)
	ksef_max_retries = fields.Integer(string="Maksymalna liczba prób", default=3)
	
	# 5. SCHEDULING (już istniejące - zachowujemy)
	ksef_last_execution = fields.Datetime(string="Ostatnie wykonanie")
	ksef_next_execution = fields.Datetime(
		string="Następne wykonanie",
		default=lambda self: fields.Datetime.now()
	)
	
	# 6. LOCKING FIELDS (już istniejące - zachowujemy)
	is_processing = fields.Boolean(string="W trakcie przetwarzania", default=False)
	processing_lock_until = fields.Datetime(string="Blokada do")
	processing_pid = fields.Integer(string="PID procesu")
	
	# 7. RUNTIME DATA (już istniejące - zachowujemy)
	# Tokeny KSeF i klucz AES sesji - pełne dane tylko dla administratora (base.group_system);
	# moduł czyta je w procesach z uprawnieniami systemu (cron, sudo)
	session_runtime = fields.Text(string="Session Runtime JSON", groups="base.group_system")
	payload_context = fields.Text(string="Kontekst wykonania", groups="base.group_system")

	# Podgląd bez danych wrażliwych (tokeny skrócone, klucz AES i IV ukryte) - do formularza logu
	session_runtime_podglad = fields.Text(
		string="Session Runtime (podgląd)", compute="_compute_podglad_payloadu", compute_sudo=True)
	payload_context_podglad = fields.Text(
		string="Kontekst wykonania (podgląd)", compute="_compute_podglad_payloadu", compute_sudo=True)
	payload_request_podglad = fields.Text(
		string="Treść żądania (podgląd)", compute="_compute_podglad_payloadu", compute_sudo=True)
	payload_response_podglad = fields.Text(
		string="Treść odpowiedzi (podgląd)", compute="_compute_podglad_payloadu", compute_sudo=True)

	ksef_access_token_podglad = fields.Char(
		string="KSeF Access Token", compute="_compute_ksef_access_token_podglad", compute_sudo=True,
		help="Token dostępu skrócony do początku i końca (pełny token nie jest pokazywany). "
			"Po zakończeniu logu tokeny są usuwane.")

	@api.depends('ksef_access_token', 'ksef_access_token_valid_until')
	def _compute_ksef_access_token_podglad(self):
		for log in self:
			if not log.ksef_access_token:
				log.ksef_access_token_podglad = False
				continue
			podglad = token_preview(log.ksef_access_token)
			if log.ksef_access_token_valid_until:
				wazny = fields.Datetime.context_timestamp(log, log.ksef_access_token_valid_until)
				podglad += f", ważny do {wazny:%Y-%m-%d %H:%M}"
			log.ksef_access_token_podglad = podglad

	# Operacje końcowe logu – tokeny nie są już potrzebne i są usuwane (także z kontekstu wykonania)
	_KSEF_OPERACJE_KONCOWE = ('completed', 'failed')
	_KSEF_TOKENY = ('ksef_access_token', 'ksef_refresh_token')

	@staticmethod
	def _bez_tokenow_json(tekst):
		"""JSON kontekstu bez klucza `tokens`; None – nic do zmiany."""
		if not tekst:
			return None
		try:
			dane = json.loads(tekst)
		except ValueError:
			return None
		if not isinstance(dane, dict) or 'tokens' not in dane:
			return None
		dane.pop('tokens')
		return json.dumps(dane, ensure_ascii=False)

	def _ksef_usun_tokeny(self):
		"""Usuwa tokeny KSeF z zakończonych logów: pola tokenów i klucz `tokens` w kontekście i Session Runtime."""
		for log in self.sudo():
			vals = {pole: False for pole in self._KSEF_TOKENY if log[pole]}
			for pole in ('payload_context', 'session_runtime'):
				bez = self._bez_tokenow_json(log[pole])
				if bez is not None:
					vals[pole] = bez
			if vals:
				super(CommunicationLog, log).write(vals)
		return True

	def write(self, vals):
		wynik = super().write(vals)
		if vals.get('ksef_operation') in self._KSEF_OPERACJE_KONCOWE:
			self._ksef_usun_tokeny()
		return wynik

	@api.depends('session_runtime', 'payload_context', 'payload_request', 'payload_response')
	def _compute_podglad_payloadu(self):
		for log in self:
			log.session_runtime_podglad = mask_preview(log.session_runtime)
			log.payload_context_podglad = mask_preview(log.payload_context)
			log.payload_request_podglad = mask_preview(log.payload_request)
			log.payload_response_podglad = mask_preview(log.payload_response)


	# ============================================
	# METODY DO OBSŁUGI JAVA REQUEST/RESPONSE
	# ============================================
	
	def store_java_request(self, payload_request):
		"""
		Zapisuje surowe dane wejściowe przekazane do procesu Java.
		
		Args:
			payload_request (str): JSON lub inna serializacja danych wejściowych
		"""
		self.ensure_one()
		
		# Ogranicz długość zapisywanych danych (np. do 1MB)
		max_length = 1048576  # 1MB
		
		if payload_request and len(payload_request) > max_length:
			# Zapisz tylko początek + informację o przycięciu
			truncated = payload_request[:max_length]
			self.write({
				"payload_request": truncated + f"\n\n[TRUNCATED - original {len(payload_request)} chars]",
				"provider_message": (self.provider_message or "") + 
								   f"\nJava request truncated to {max_length} chars",
			})
		else:
			self.write({
				"payload_request": payload_request,
			})
		
		_logger.debug(
			"[KSeF] Stored Java request for log %s, length: %s",
			self.id,
			len(payload_request) if payload_request else 0,
		)
	
	def store_java_response(self, payload_response):
		"""
		Zapisuje surową odpowiedź zwróconą przez proces Java.
		
		Args:
			payload_response (str): Surowa odpowiedź z procesu Java
		"""
		self.ensure_one()
		
		# Ogranicz długość zapisywanych danych
		max_length = 2097152  # 2MB dla response (może być większy)
		
		if payload_response and len(payload_response) > max_length:
			# Dla response staramy się zachować więcej danych
			# Zapisujemy początek i koniec
			first_part = payload_response[:max_length//2]
			last_part = payload_response[-max_length//4:]
			truncated = first_part + f"\n\n[... TRUNCATED {len(payload_response) - len(first_part) - len(last_part)} chars ...]\n\n" + last_part
			
			self.write({
				"payload_response": truncated + f"\n\n[TRUNCATED - original {len(payload_response)} chars]",
				"provider_message": (self.provider_message or "") + 
								   f"\nJava response truncated to {len(truncated)} chars",
			})
		else:
			self.write({
				"payload_response": payload_response,
			})
		
		_logger.debug(
			"[KSeF] Stored Java response for log %s, length: %s",
			self.id,
			len(payload_response) if payload_response else 0,
		)

	def parse_java_response_to_context(self):
		"""
		Parsuje odpowiedź procesu Java.
		"""
		self.ensure_one()
		
		if not self.payload_response:
			return False
		
		try:
			data = json.loads(self.payload_response)
			
			# DEBUG - zawsze loguj co otrzymaliśmy
			_logger.debug("[KSeF] Parsing response, success: %s", data.get('success'))
			
			# Budujemy kontekst
			ctx = {}
			
			# Tylko aktualizuj jeśli nie jest None
			if data.get('runtime'):
				ctx['runtime'] = data['runtime']
			
			if data.get('context'):  # <--- SPRAWDŹ CZY NIE JEST None!
				ctx.update(data['context'])
			
			if data.get('tokens'):
				ctx['tokens'] = data['tokens']
			
			# Zapisz error jeśli wystąpił
			if not data.get('success') and data.get('error'):
				error_msg = data['error']
				ctx['error'] = error_msg
				_logger.error("[KSeF] Operation failed: %s", error_msg)
			
			# Zapisz context jeśli coś znaleźliśmy
			if ctx:
				self.write({
					"payload_context": json.dumps(ctx, ensure_ascii=False, indent=2),
				})
				return True
			else:
				return False
				
		except json.JSONDecodeError as e:
			log_error(_logger, "[KSeF] JSON parse error: %s", e)
			return False
		except Exception as e:
			_logger.error("[KSeF] Parse error: %s", e, exc_info=True)
			return False

	# =======================================================================================
	# METODY POMOCNIOCZE DLA CRON - Powiadomienia
	#	architektura cronów
	#
	#	cron_process_ksef_queue
	#			│
	#			└─ obsługa communication.log
	#
	#	cron_ksef_environment_check
	#			│
	#			└─ monitoring API KSeF
	#
	#	cron_ksef_daily_report
	#			│
	#			└─ raport operacyjny
	#
	# =======================================================================================

	def _get_notification_recipient(self, provider):
		"""
		Zwraca partnera do powiadomień - najpierw szuka alert_contact_id w konfiguracji KSeF,
		potem administratora systemu (z reguły user_root).
		"""
		# 1. Próba pobrania z konfiguracji KSeF
		ksef_config = provider._get_ksef_config()
		if ksef_config and ksef_config.alert_contact_id and ksef_config.alert_contact_id.email:
			return ksef_config.alert_contact_id
		
		# 2. Fallback - administrator systemu (użytkownik o ID 2 - admin, lub root)
		admin_partner = self.env.ref('base.user_root').partner_id
		if admin_partner and admin_partner.email:
			_logger.debug("[KSeF Notify] Using system administrator as fallback for provider %s", provider.name)
			return admin_partner
		
		# 3. Ostateczność - pierwszy aktywny użytkownik z uprawnieniami administratora
		admin_user = self.env['res.users'].search([
			('company_id', '=', self.company_id.id ),
			('share', '=', False),  # Nie portal
			('active', '=', True)
		], order='id', limit=1)
		
		if admin_user and admin_user.partner_id.email:
			return admin_user.partner_id
		
		return False

	def _notify_ksef_failure(self, provider, logs):
		"""
		Wysyła powiadomienie e-mail o problemach z komunikacją KSeF.
		"""
		recipient = self._get_notification_recipient(provider)
		if not recipient:
			_logger.error("[KSeF Notify] CANNOT SEND: No recipient found for provider %s", provider.name)
			return

		body = f"""
		<h3>Wykryto problemy w komunikacji KSeF dla providera: {provider.name}</h3>
		<p>Poniższe zadania wymagają uwagi:</p>
		<table border="1" cellpadding="5" style="border-collapse: collapse;">
			<tr>
				<th>ID Logu</th>
				<th>Operacja</th>
				<th>Stan (state)</th>
				<th>Status KSeF</th>
				<th>L. prób (retry)</th>
				<th>Dokument</th>
				<th>Komunikat</th>
			</tr>
		"""

		for log in logs[:50]:  # Limit 50 logów na mail
			body += f"""
			<tr>
				<td>{log.id}</td>
				<td>{log.ksef_operation}</td>
				<td>{log.state}</td>
				<td>{log.ksef_status}</td>
				<td>{log.ksef_retry_count}/{log.ksef_max_retries}</td>
				<td>{log.document_model}:{log.document_id}</td>
				<td>{log.provider_message or ''}</td>
			</tr>
			"""

		body += "</table>"
		if len(logs) > 50:
			body += f"<p><em>... oraz {len(logs) - 50} innych wpisów.</em></p>"
		
		# Dodaj informację o fallbacku jeśli używamy administratora
		if not provider._get_ksef_config() or not provider._get_ksef_config().alert_contact_id:
			body += """
			<p style="color: orange;">
				<strong>⚠️  Uwaga:</strong> To powiadomienie zostało wysłane na adres administratora systemu, 
				ponieważ nie skonfigurowano dedykowanego kontaktu alarmowego dla tego providera. 
				Dodaj kontakt w konfiguracji KSeF, aby otrzymywać powiadomienia na właściwy adres.
			</p>
			"""

		mail = self.env['mail.mail'].with_company(self.company_id).create({
			'subject': f'🚨 KSeF – Alert komunikacji ({provider.name})',
			'body_html': body,
			'email_to': recipient.email,
			'email_from': self.env.company.email or self.env.user.email,
		})
		mail.send()
		_logger.info("[KSeF Notify] Alert sent to %s for %s logs.", recipient.email, len(logs))


	def _send_ksef_daily_report(self, provider, stats, logs):
		"""
		Wysyła raport dzienny e-mailem.
		"""
		recipient = self._get_notification_recipient(provider)
		if not recipient:
			_logger.error("[KSeF Report] CANNOT SEND: No recipient found for provider %s", provider.name)
			return

		body = f"""
		<h3>📊 Raport dzienny komunikacji KSeF dla providera: {provider.name}</h3>
		<p>Okres: Ostatnie 24 godziny</p>

		<h4>Podsumowanie:</h4>
		<ul>
			<li><strong>Wysłane faktury (sukces):</strong> {stats['sent']}</li>
			<li><strong>Błędy wysyłki:</strong> {stats['send_errors']}</li>
			<li><strong>Zaimportowane faktury (sukces):</strong> {stats['imported']}</li>
			<li><strong>Błędy importu:</strong> {stats['import_errors']}</li>
			<li><strong>Operacje z ponownymi próbami (retry):</strong> {stats['retry']}</li>
		</ul>

		<h4>Szczegóły (pierwsze 20 logów):</h4>
		<table border="1" cellpadding="5" style="border-collapse: collapse;">
			<tr>
				<th>ID</th>
				<th>Operacja</th>
				<th>Stan</th>
				<th>Status KSeF</th>
				<th>L. prób</th>
				<th>Dokument</th>
				<th>Utworzono</th>
			</tr>
		"""

		for log in logs[:20]:
			body += f"""
			<tr>
				<td>{log.id}</td>
				<td>{log.ksef_operation}</td>
				<td>{log.state}</td>
				<td>{log.ksef_status}</td>
				<td>{log.ksef_retry_count}</td>
				<td>{log.document_model}:{log.document_id}</td>
				<td>{log.create_date}</td>
			</tr>
			"""

		body += "</table>"
		if len(logs) > 20:
			body += f"<p><em>... oraz {len(logs) - 20} innych wpisów.</em></p>"
		
		# Dodaj informację o fallbacku jeśli potrzeba
		if not provider._get_ksef_config() or not provider._get_ksef_config().alert_contact_id:
			body += """
			<p style="color: orange;">
				<strong>⚠️  Uwaga:</strong> Raport został wysłany na adres administratora systemu, 
				ponieważ nie skonfigurowano dedykowanego kontaktu dla tego providera. 
				Aby zmienić adres odbiorcy, dodaj kontakt alarmowy w konfiguracji KSeF.
			</p>
			"""

		mail = self.env['mail.mail'].with_company(self.company_id).create({
			'subject': f'📊 KSeF – Raport dzienny ({provider.name})',
			'body_html': body,
			'email_to': recipient.email,
			'email_from': self.env.company.email or self.env.user.email,
		})
		mail.send()
		_logger.info("[KSeF Report] Report sent to %s", recipient.email)


	def _notify_ksef_environment_alert(self, provider, message):
		"""
		Wysyła powiadomienie o problemie ze środowiskiem KSeF.
		"""
		recipient = self._get_notification_recipient(provider)
		if not recipient:
			_logger.error("[KSeF Env Alert] CANNOT SEND: No recipient found for provider %s", provider.name)
			return

		body = f"""
		<h3>⚠️  Problem z dostępnością środowiska KSeF</h3>
		<p><strong>Provider:</strong> {provider.name}</p>
		<p><strong>URL:</strong> {provider.base_url}</p>
		<p><strong>Szczegóły błędu:</strong></p>
		<pre style="background-color: #f8f8f8; padding: 10px; border-radius: 5px;">{message}</pre>
		<p>Sprawdź konfigurację providera i połączenie sieciowe.</p>
		"""
		
		# Dodaj informację o fallbacku jeśli potrzeba
		if not provider._get_ksef_config() or not provider._get_ksef_config().alert_contact_id:
			body += """
			<p style="color: orange;">
				<strong>⚠️  Uwaga:</strong> To powiadomienie zostało wysłane na adres administratora systemu. 
				Skonfiguruj dedykowany kontakt alarmowy w ustawieniach KSeF, 
				aby otrzymywać powiadomienia na właściwy adres.
			</p>
			"""

		mail = self.env['mail.mail'].with_company(self.company_id).create({
			'subject': f'⚠️  KSeF – Problem środowiska ({provider.name})',
			'body_html': body,
			'email_to': recipient.email,
			'email_from': self.env.company.email or self.env.user.email,
		})
		mail.send()
		_logger.info("[KSeF Env Alert] Alert sent to %s", recipient.email)
	
	# =======================================================================================
	# METODY CRON DLA KSeF - Kontrola zadań w kolejce
	# =======================================================================================

	@api.model
	def cron_ksef_monitor_failures(self):
		"""
		Monitoruje zadania KSeF, które utknęły lub wielokrotnie próbowały.
		"""
		_logger.debug("[KSeF Monitor] Starting failure monitoring")
		now = fields.Datetime.now()

		# 1. Zadania zablokowane (is_processing=True) na dłużej niż 30 minut
		stuck_logs = self.search([
			('provider_id.provider_type', '=', 'ksef'),
			('is_processing', '=', True),
			('processing_lock_until', '<', now),  # Blokada wygasła
			('write_date', '<', now - timedelta(minutes=30))  # Nieaktualizowane od 30 min
		])

		# 2. Zadania w kolejce (queued), które nie zostały podjęte przez 2 godziny
		delayed_logs = self.search([
			('provider_id.provider_type', '=', 'ksef'),
			('state', '=', 'queued'),
			('ksef_next_execution', '<', now - timedelta(hours=2)),
		])

		# 3. Zadania, które przekroczyły limit ponownych prób
		#	Używamy ksef_retry_count >= ksef_max_retries i nie są w stanie 'error'/'failed'
		retry_logs = self.search([
			('provider_id.provider_type', '=', 'ksef'),
			#('ksef_retry_count', '>=', fields.fields.Float(compute=False)), 
			('state', 'not in', ['error', 'done', 'received']),
			('ksef_status', 'not in', ['failed', 'success'])
		]).filtered(lambda l: l.ksef_retry_count >= l.ksef_max_retries)

		logs_to_notify = (stuck_logs | delayed_logs | retry_logs)
		if not logs_to_notify:
			_logger.debug("[KSeF Monitor] No failures found.")
			return

		# Grupuj po providerze, aby wysłać jedno powiadomienie na provider
		providers = logs_to_notify.mapped('provider_id')
		for provider in providers:
			provider_logs = logs_to_notify.filtered(lambda l: l.provider_id == provider)
			self._notify_ksef_failure(provider, provider_logs)

		_logger.info("[KSeF Monitor] Notifications sent for %s providers.", len(providers))


	# =======================================================================================
	# METODY CRON DLA KSeF - Raport Dzienny
	# =======================================================================================

	@api.model
	def cron_ksef_daily_report(self):
		"""
		Generuje i wysyła dzienny raport aktywności KSeF.
		"""
		_logger.debug("[KSeF Report] Generating daily report")
		now = fields.Datetime.now()
		date_from = now - timedelta(hours=24)

		logs = self.search([
			('provider_id.provider_type', '=', 'ksef'),
			('create_date', '>=', date_from)
		])

		# Grupuj po providerze
		providers = logs.mapped('provider_id')
		for provider in providers:
			provider_logs = logs.filtered(lambda l: l.provider_id == provider)

			# Pobierz konfigurację KSeF i kontakt
			ksef_config = provider._get_ksef_config()
			if not ksef_config or not ksef_config.alert_contact_id:
				_logger.warning("[KSeF Report] No alert contact for provider %s", provider.name)
				continue
	
			# Oblicz statystyki dla tego providera
			stats = {
				'sent': provider_logs.filtered(lambda l: l.ksef_operation == 'send_invoice' and l.ksef_status == 'success'),
				'send_errors': provider_logs.filtered(lambda l: l.ksef_operation == 'send_invoice' and l.ksef_status == 'failed'),
				'imported': provider_logs.filtered(lambda l: l.ksef_operation == 'import_invoice' and l.ksef_status == 'success'),
				'import_errors': provider_logs.filtered(lambda l: l.ksef_operation == 'import_invoice' and l.ksef_status == 'failed'),
				'retry': provider_logs.filtered(lambda l: l.ksef_retry_count > 0),
			}
			# Przelicz na liczby
			stats_counts = {k: len(v) for k, v in stats.items()}

			self._send_ksef_daily_report(provider, stats_counts, provider_logs)

		_logger.info("[KSeF Report] Reports sent for %s providers.", len(providers))


	# =======================================================================================
	# METODA CRON DLA KSeF - Obsługa zadań w kolejce
	# =======================================================================================

	@api.model
	def _cron_process_ksef_queue(self, log_ids=None):
		"""
		Główny cron do przetwarzania kolejki KSeF.
		Używa FOR UPDATE SKIP LOCKED dla bezpieczeństwa.
		
		Działanie:
		1. Znajduje rekordy gotowe do przetworzenia
		2. Blokuje każdy rekord (FOR UPDATE NOWAIT)
		3. Oznacza jako processing + HARD COMMIT
		4. Wykonuje operację Java (poza transakcją)
		5. Zapisuje wynik
		"""
		_logger.debug("[KSeF Cron] Starting KSeF queue processing")
		
		if log_ids:
			# Ręczne wywołanie: bez filtra terminu i statusu, ale nigdy dla sekwencji zakończonej -
			# krok 'completed'/'failed' nie istnieje i nadpisałby wynik („Unknown KSeF operation”)
			ready_domain = [
				("id", "in", log_ids),
				('ksef_operation', 'not in', ['completed', 'failed']),
			]
		else:
			# 1. Znajdź rekordy gotowe do przetworzenia (bez blokady na początku)
			ready_domain = [
				('provider_id.provider_type', '=', 'ksef'),
				('ksef_next_execution', '<=', fields.Datetime.now()),
				('ksef_operation', 'not in', ['completed', 'failed']),
				('ksef_status', 'not in', ['success']),
				('is_processing', '=', False),
			]
		
		# 1. Sortuj priorytetowo: auth > session > send > status > upo > close
		#candidate_logs = self.search(ready_domain, order='create_date', limit=20)

		# 2. Sortuj: najpierw child records, potem parent
		# Child mają parent_id ustawione, parent mają parent_id=False
		kolejnosc = 'create_date, parent_id asc, create_date asc'
		if log_ids:
			candidate_logs = self.search(ready_domain, order=kolejnosc, limit=KSEF_KOLEJKA_LIMIT)
			processed_count = self._ksef_kolejka_wykonaj(candidate_logs, KSEF_KOLEJKA_KROKI)
		else:
			# Kroki z połączeniem z KSeF najpierw – najwyżej KSEF_KOLEJKA_KROKI udanych (#32). Odtworzenia faktur
			# z pobranego XML (bez KSeF, paczka może dać tysiące) potem, osobno dla każdej konfiguracji, najwyżej
			# „Odtworzenia faktur na przebieg kolejki” z konfiguracji (2.98; dotąd razem z pozostałymi, łącznie 5).
			odtworzenia = ['&', ('direction', '=', 'import'), ('ksef_operation', '=', 'restore_invoice')]
			candidate_logs = self.search(ready_domain + ['!'] + odtworzenia, order=kolejnosc,
				limit=KSEF_KOLEJKA_LIMIT)
			processed_count = self._ksef_kolejka_wykonaj(candidate_logs, KSEF_KOLEJKA_KROKI)
			for (provider,) in self._read_group(ready_domain + odtworzenia, ['provider_id']):
				limit = provider._ksef_odtworzenia_na_przebieg()
				logi = self.search(ready_domain + odtworzenia + [('provider_id', '=', provider.id)],
					order=kolejnosc, limit=limit)
				processed_count += self._ksef_kolejka_wykonaj(logi, limit)

		_logger.log(logging.INFO if processed_count else logging.DEBUG, "[KSeF Cron] Finished. Processed %s logs", processed_count)
		return processed_count


	def _ksef_kolejka_wykonaj(self, logi, maks):
		"""Kroki kolejki dla `logi` po kolei (blokada rekordu, krok), najwyżej `maks` udanych. Zwraca liczbę udanych."""
		udane = 0
		for log in logi:
			try:
				# Spróbuj zablokować rekord (FOR UPDATE NOWAIT) – już zablokowany: następny
				if not log._acquire_db_lock():
					continue
				if log._process_single_ksef_step():
					udane += 1
				if udane >= maks:
					break
			except Exception as e:
				log_error(_logger, "[KSeF Cron] Error processing log %s: %s", log.id, e)
				log._release_db_lock()
				continue
		return udane

	# =======================================================================================
	# CRON: ENVIRONMENT CHECK
	# =======================================================================================

	@api.model
	def cron_ksef_environment_check(self):
		"""
		Cyklicznie sprawdza dostępność środowiska KSeF dla każdego providera.
		"""
		_logger.debug("[KSeF Env Check] Starting environment health check")

		providers = self.env['communication.provider'].search([
			('company_id', '=', self.company_id.id),
			('provider_type', '=', 'ksef'),
			('active', '=', True)
		])

		for provider in providers:
			try:
				# Używamy metody provider_test z return_status=True
				result = provider.provider_test(return_status=True)

				if result.get("ok"):
					_logger.debug("[KSeF Env Check] Provider %s is healthy.", provider.name)
					continue

				message = result.get("message", "Nieznany błąd")
				_logger.warning("[KSeF Env Check] Provider %s environment problem: %s", provider.name, message)
				self._notify_ksef_environment_alert(provider, message)

			except Exception as e:
				_logger.error("[KSeF Env Check] Exception for provider %s: %s", provider.name, e, exc_info=True)
				self._notify_ksef_environment_alert(provider, str(e))

		_logger.debug("[KSeF Env Check] Finished.")

	# ########################################################################################	
	def _acquire_db_lock(self):
		"""
		Blokuje rekord w DB używając FOR UPDATE NOWAIT.
		Zwraca True jeśli udało się zablokować.
		"""
		try:
			# FOR UPDATE NOWAIT - fail jeśli już zablokowany
			self.env.cr.execute("""
				SELECT id 
				FROM communication_log 
				WHERE id = %s 
				FOR UPDATE NOWAIT
			""", [self.id])
			
			# Jeśli doszliśmy tutaj - mamy blokadę
			return True
			
		except psycopg2.errors.LockNotAvailable:
			# Już zablokowany przez inny proces
			_logger.debug("[KSeF] Log %s already locked, skipping", self.id)
			return False
		except Exception as e:
			log_error(_logger, "[KSeF] DB lock error for log %s: %s", self.id, e)
			return False
	
	def _release_db_lock(self):
		"""
		Zwolnij blokadę poprzez commit lub rollback.
		W Odoo blokada FOR UPDATE jest zwalniana automatycznie
		na końcu transakcji.
		"""
		# Nic nie robimy - transakcja sama zwolni blokadę
		pass

	def _execute_ksef_operation(self, provider):
		"""Dispatcher - decyduje Python czy Java"""
		operation = self.ksef_operation
		
		# Operacje które migrujemy do Python
		python_operations = {}
		
		if operation in python_operations:
			return self._execute_ksef_python_operation(provider)
		else:
			return self._execute_ksef_java_operation(provider)

	#
	def _prepare_python_input(self, ksef_config):
		"""
		Przygotowuje input dla Python download_upo (analogicznie do Java).
		"""
		if self.ksef_operation not in ['download_upo','restore_invoice']:
			raise ValueError(f"_prepare_python_input only for download_upo, not {self.ksef_operation}")

		if self.ksef_operation == 'download_upo':
			# 1. Pobierz dane z payload_response (z check_status)
			if not self.payload_response:
				raise ValueError("Missing payload_response with UPO data")
			
			try:
				check_status_data = json.loads(self.payload_response)
			except json.JSONDecodeError as e:
				raise ValueError(f"Invalid JSON in payload_response: {e}")
			
			# 2. Wyciągnij URL UPO z check_status response
			upo_data = check_status_data.get('data', {}).get('response', {}).get('upo', {})
			pages = upo_data.get('pages', [])
			
			if not pages:
				raise ValueError("No UPO pages in check_status response")
			
			first_page = pages[0]
			download_url = first_page.get('downloadUrl')
			reference_number = first_page.get('referenceNumber')
			
			if not download_url:
				raise ValueError("Missing downloadUrl in UPO data")
			
			# 3. Zbuduj strukturę analogiczną do Java
			return {
				"operation": "download_upo",
				"config": {
					"environment": ksef_config.environment,
					"auth_type": ksef_config.auth_type,
					"company_nip": ksef_config.company_nip,
				},
				"context": {
					"upo": {
						"url": download_url,
						"referenceNumber": reference_number,
						"expirationDate": first_page.get('downloadUrlExpirationDate'),
					}
				}
			}
		elif self.ksef_operation == 'restore_invoice':
			"""
			Przygotowuje input dla restore_invoice.
			Potrzebuje: ksef_number, file_data (już pobrane w import_invoice)
			"""
			if not self.file_data:
				raise ValueError("Missing file_data for restore_invoice")
			
			if not self.ksef_invoice_number:
				raise ValueError("Missing ksef_invoice_number for restore_invoice")
			
			return {
				"operation": "restore_invoice",
				"config": {
					"environment": ksef_config.environment,
					"auth_type": ksef_config.auth_type,
					"company_nip": ksef_config.company_nip,
				},
				"context": {
					"ksef_number": self.ksef_invoice_number,
				},
				"params": {
					"ksef_number": self.ksef_invoice_number,
					"file_name": self.file_name or f"KSeF_{self.ksef_invoice_number}.xml",
				}
			}
		
		else:
			raise ValueError(f"_prepare_python_input not implemented for {self.ksef_operation}")



	def _should_use_python(self, provider):
		"""
		Decide whether to use Python or Java implementation.
		"""
		# 1. Check provider configuration
		ksef_config = provider._get_ksef_config()
		
		# Add this field to CommunicationProviderKsef:
		# use_python_http = fields.Boolean(string="Use Python HTTP", default=False)
		if hasattr(ksef_config, 'use_python_http'):
			if not ksef_config.use_python_http:
				return False
		
		# 2. Operacje wykonywane przez klienta Java, gdy use_python_http=False
		#    (Python obsługuje je równie dobrze, z podpisem XAdES włącznie - wybór backendu, nie konieczność)
		java_only_operations = {
			'auth',
			'open_session',
			'send_invoice',
			'check_status',
			'close_session',
			'import_list',
			'import_invoice',
			'import_invoices',
		}
		
		if self.ksef_operation in java_only_operations:
			return False
		
		# 3. Operations that CAN be in Python (HTTP only)
		python_capable_operations = {
			'download_upo',
			'restore_invoice',
		}
		
		return self.ksef_operation in python_capable_operations

	# Helpery dla tokens
	# Metoda sprawdzająca tokeny
	def _check_tokens_validity(self):
		"""
		Sprawdza czy tokeny w session_runtime są nadal ważne.
		Zwraca: (is_valid, needs_refresh, error_message)
		"""
		if not self.session_runtime:
			return False, False, "No session runtime"
		
		try:
			session_ctx = json.loads(self.session_runtime)
			tokens = session_ctx.get('tokens', {})
			
			if not tokens:
				return False, False, "No tokens in session"
			
			access_token = tokens.get('accessToken')
			expiry_str = tokens.get('accessTokenValidUntil')
			refresh_token = tokens.get('refreshToken')
			
			if not access_token or not expiry_str:
				return False, False, "Missing token or expiry"
			
			# Parsuj datę ważności
			try:
				# Format KSeF: "2026-12-07T08:43:19.0336803+00:00" (też "…Z"); porównanie w UTC ze strefą -
				# naiwne utcnow() z datą ze strefą dawało TypeError i logowanie przed każdym krokiem
				expiry = _ksef_data_utc(expiry_str)
				now = datetime.now(timezone.utc)
				
				# Dodaj 5-minutowy bufor
				buffer = timedelta(minutes=5)
				
				if now > expiry:
					# Token już wygasł
					if refresh_token:
						return False, True, f"Token expired at {expiry_str}, but has refresh token"
					else:
						return False, False, f"Token expired at {expiry_str}, no refresh token"
				
				elif now > (expiry - buffer):
					# Token wygasa za mniej niż 5 minut
					if refresh_token:
						return True, True, f"Token expires soon at {expiry_str}"
					else:
						return True, False, f"Token expires soon at {expiry_str}, no refresh token"
				
				else:
					# Token aktualny
					time_left = expiry - now
					return True, False, f"Token valid for {time_left}"
					
			except ValueError as e:
				return False, False, f"Invalid expiry format: {expiry_str}, error: {e}"
				
		except Exception as e:
			return False, False, f"Error checking tokens: {e}"

	#
	def _check_and_refresh_tokens_if_needed(self, ksef_config):
		"""
		Sprawdza ważność tokenów w logu i wykonuje odpowiednie akcje.
		
		Zwraca jeden ze statusów:
			'valid' - tokeny są ważne, można kontynuować
			'refreshed' - udało się odświeżyć access token
			'refresh_failed' - refresh się nie udał, ale może następna próba
			'reauth_required' - wymagana pełna autoryzacja
		"""
		_logger.debug("[KSeF] Checking tokens for log %s", self.id)
		
		# 1. Sprawdź access token
		if self.ksef_access_token:
			access_valid, access_msg = self._is_token_valid(
				self.ksef_access_token_valid_until,
				buffer_minutes=5
			)
			
			if access_valid:
				_logger.debug("[KSeF] Access token valid: %s", access_msg)
				return 'valid'
		
		# 2. Access token nieważny lub brak - sprawdź refresh token
		if not self.ksef_refresh_token:
			_logger.debug("[KSeF] No refresh token, reauth required")
			return 'reauth_required'
		
		refresh_valid, refresh_msg = self._is_token_valid(
			self.ksef_refresh_token_valid_until,
			buffer_minutes=5
		)
		
		if not refresh_valid:
			_logger.debug("[KSeF] Refresh token invalid: %s", refresh_msg)
			return 'reauth_required'
		
		# 3. Mamy ważny refresh token - próbuj odświeżyć
		_logger.debug("[KSeF] Attempting token refresh")
		
		service = ProviderKsefApiService(ksef_config, self)
		refresh_result = service.refresh_tokens()
		
		if refresh_result.get('success'):
			_logger.info("[KSeF] Tokens refreshed successfully")
			return 'refreshed'
		elif refresh_result.get('requires_auth'):
			_logger.warning("[KSeF] Refresh failed, requires auth: %s", refresh_result.get('error'))
			return 'reauth_required'
		else:
			_logger.error("[KSeF] Refresh failed: %s", refresh_result.get('error'))
			return 'refresh_failed'
	#
	def _is_token_valid(self, valid_until, buffer_minutes=5):
		"""
		Sprawdza czy token jest ważny.
		Zwraca: (is_valid: bool, message: str)
		"""
		if not valid_until:
			return False, "No expiry date"
		
		now = fields.Datetime.now()
		buffer = timedelta(minutes=buffer_minutes)
		
		# Konwersja jeśli valid_until to string (z API KSeF)
		if isinstance(valid_until, str):
			try:
				# Obsługa formatu ISO z KSeF
				if valid_until.endswith('Z'):
					valid_until = valid_until.replace('Z', '+00:00')
				if '.' in valid_until:
					valid_until = valid_until.split('.')[0]
				expiry = datetime.fromisoformat(valid_until)
				# Usuń timezone jeśli istnieje
				if expiry.tzinfo is not None:
					expiry = expiry.replace(tzinfo=None)
			except ValueError as e:
				return False, f"Invalid date format: {e}"
		else:
			expiry = valid_until
		
		if now > expiry:
			return False, f"Token expired at {expiry}"
		
		if now > (expiry - buffer):
			return True, f"Token valid but expires soon at {expiry}"
		
		time_left = expiry - now
		return True, f"Token valid for {time_left}"

	#
	def _save_tokens_from_auth_result(self, auth_result):
		"""
		Zapisuje tokeny z wyniku auth do payload_context tego rekordu.
		"""
		try:
			# Auth JAR zwraca tokeny w data.tokens lub context.tokens
			data = auth_result.get('data', {})
			context = auth_result.get('context', {})
			
			tokens = context.get('tokens', data.get('tokens', {}))
			
			if tokens:
				# Zbuduj/zaktualizuj payload_context
				current_ctx = {}
				if self.payload_context:
					current_ctx = json.loads(self.payload_context)
				
				current_ctx['tokens'] = tokens
				
				# Zapisz
				self.write({
					'payload_context': json.dumps(current_ctx, ensure_ascii=False)
				})
				
				_logger.debug("[KSeF] Saved new tokens to payload_context")
				return True
				
		except Exception as e:
			log_error(_logger, "[KSeF] Error saving tokens: %s", e)
		
		return False

	# Helper dla sesssion_close
	def _should_close_session(self):
		"""
		Decyduje czy wykonać close_session.
		Zwraca: (should_close: bool, reason: str)
		"""
		# 1. Sprawdź czy sesja już nie jest zamknięta
		if self.ksef_operation == 'completed':
			return False, "Session already completed"
		
		if self.state == 'received':
			return False, "Session already received"
		
		# 2. Sprawdź czy mamy reference_number
		if not self.ksef_reference_number and not self.external_id:
			return False, "No reference number"
		
		# 3. Sprawdź czy mamy dane sesji
		if not self.session_runtime:
			return False, "No session runtime data"
		
		# 4. Sprawdź tokeny (opcjonalne, ale zalecane)
		try:
			if self.payload_context:
				payload_ctx = json.loads(self.payload_context)
				tokens = payload_ctx.get('tokens', {})
				if not tokens.get('accessToken'):
					return False, "No access token"
		except:
			pass  # Ignore parsing errors
		
		# 5. ✅ ZAWSZE zamykaj sesję jeśli doszliśmy do tego kroku w flow
		# Sesja MUSI zostać zamknięta po wysłaniu faktury, niezależnie od tego
		# czy będziemy sprawdzać status czy nie!
		# MF wymaga zamknięcia sesji przed generowaniem UPO.
		return True, "Session must be closed after sending invoice"

	# --------------------------------------------------------------------------------
	# Nowa metoda router'a
	# --------------------------------------------------------------------------------
	def _process_single_ksef_step(self):
		"""
		Dispatcher backendu KSeF.
		"""

		self.ensure_one()

		provider = self.provider_id

		if not provider:
			return {
				"success": False,
				"error": "Missing provider configuration"
			}

		config_id = provider.provider_config_id
		config = self.env[provider.provider_model].browse([config_id])

		_logger.debug(
			"provider = %s\nmodel = %s\nconfig_id = %s\nconfig = %s",
			provider,
			provider.provider_model,
			config_id,
			config,
		)

		if not config:
			return {
				"success": False,
				"error": "Missing provider configuration"
			}

		# Token KSeF (#30) obsługuje tylko backend Python – także przy konfiguracji z backendem Java
		if config.api_backend == "java" and config.auth_type != "ksef_token":
			return self._process_java_flow()

		elif config.api_backend == "java":
			return self._process_python_flow()

		elif config.api_backend == "python":
			return self._process_python_flow()

		return {
			"success": False,
			"error": "Unsupported KSeF API client configuration"
		}

	# =============================================================================
	# Pomocniczo dla obsługi sesji
	# =============================================================================
	def _attach_upo_to_move(self, upo_binary):
		move = self.import_move_id
		if not move:
			return

		numer = move.ksef_number or self.ksef_invoice_number or self.ksef_reference_number or "brak_numeru"
		attachment = self.env["ir.attachment"].create({
			'company_id': move.company_id.id,
			"name": f"UPO_{numer}.xml",
			"type": "binary",
			"raw": upo_binary,
			"res_model": "account.move",
			"res_id": move.id,
			# jawnie - bez tego Odoo rozpoznaje text/plain i _get_ksef_upo_data nie znajdzie UPO
			"mimetype": "application/xml",
		})

		return attachment

	def _store_upo_after_status(self, data, upo_content):
		"""Po check_status z UPO: numer KSeF do faktury, potem UPO jako załącznik.

		Kolejność ma znaczenie - nazwa załącznika to UPO_<numer KSeF>.xml (wcześniej: UPO_False.xml).
		"""
		if self.document_model == 'account.move' and self.document_id:
			# KROK 2: Aktualizuj fakturę Odoo o numer KSeF
			move = self.env['account.move'].browse(self.document_id)
			ksef_number = data.get('ksefNumber')
			if move.exists() and ksef_number:
				move.write({'ksef_number': ksef_number})
				_logger.info("[KSeF] Updated move %s with ksef_number: %s", self.document_id, ksef_number)

			# KROK 3: Zapisz UPO jako załącznik do faktury
			self._attach_upo_to_move(upo_content)
			_logger.info("[KSeF] UPO attached to move %s", self.document_id)
		else:
			# Nie ma faktury - zapisz w logu
			self.write({
				'file_data': base64.b64encode(upo_content).decode(),
				'file_name': f"UPO_{self.ksef_reference_number}.xml"
			})
			_logger.warning("[KSeF] No account.move, saved UPO to file_data")

	# =============================================================================

	def _process_import_invoice(self, service):
		"""
		Pobiera pojedynczą fakturę XML z KSeF.
		"""
		_logger.debug("[KSeF] Starting import_invoice for log %s", self.id)

		# 1. Sprawdź czy mamy numer KSeF
		if not self.ksef_invoice_number:
			return {
				"success": False,
				"error": "Brak numeru KSeF faktury",
				"context_updates": {
					'provider_message': "Brak numeru KSeF faktury do pobrania"
				}
			}

		# 2. Wywołaj API
		result = service.get_invoice_by_number(self.ksef_invoice_number)

		# 3. Jeśli błąd - zapisz odpowiedź
		if not result.get('success'):
			context_updates = {
				'ksef_http_status': result.get('status_code', 0),
				'provider_message': result.get('error', 'Nieznany błąd'),
			}
			if result.get('data'):
				context_updates['payload_response'] = json.dumps(result['data'], ensure_ascii=False)
			
			return {
				"success": False,
				"error": result.get('error'),
				"context_updates": context_updates
			}

		# 4. Sukces - pobrano XML
		data = result.get('data', {})
		xml_base64 = data.get('xml_base64')
		ksef_invoice_hash = data.get('ksef_invoice_hash')  # ← pobierz hash		
		
		if not xml_base64:
			return {
				"success": False,
				"error": "Brak danych XML w odpowiedzi",
				"context_updates": {
					'ksef_http_status': result.get('status_code', 0),
					'provider_message': "Odpowiedź nie zawiera XML",
					'payload_response': json.dumps(data, ensure_ascii=False)
				}
			}

		# 5. Przygotuj aktualizację pól logu
		file_size = data.get('file_size', 0)
		
		update_vals = {
			'file_data': xml_base64,
			'file_name': f"KSeF_{self.ksef_invoice_number}.xml",
			'file_size': file_size,
			'state': 'queued',  # gotowe do restore
			'ksef_status': 'pending',
			'ksef_http_status': result.get('status_code', 200),
			'provider_message': f"Pobrano fakturę KSeF: {self.ksef_invoice_number} ({file_size} bajtów)",
			'payload_response': json.dumps(data, ensure_ascii=False),
			'ksef_invoice_hash': ksef_invoice_hash,  # ← zapisz prawidłowy hash
		}

		# ✅ Zapisz prawidłowy hash
		if ksef_invoice_hash:
			update_vals['ksef_invoice_hash'] = ksef_invoice_hash
			_logger.debug("[KSeF] Saved invoice hash: %s", ksef_invoice_hash)

		# Zapisz request (URL który był wywołany)
		update_vals['payload_request'] = json.dumps({
			'operation': 'import_invoice',
			'ksef_number': self.ksef_invoice_number
		}, ensure_ascii=False)

		_logger.info("[KSeF] Pobrano fakturę %s, %s bajtów", self.ksef_invoice_number, file_size)

		return {
			"success": True,
			"data": {
				"ksef_number": self.ksef_invoice_number,
				"file_size": file_size,
			},
			"context_updates": update_vals
		}

	# =============================================================================

	def _ksef_wartosci_zlecenia_importu(self, invoice):
		"""Wartości zlecenia (logu podrzędnego) importu jednej faktury z metadanych KSeF."""
		ksef_number = invoice.get('ksefNumber')
		child_vals = {
			'provider_id': self.provider_id.id,
			'direction': 'import',
			'document_model': 'account.move',
			'state': 'draft',
			'ksef_operation': 'import_invoice',
			'ksef_next_operation': 'restore_invoice',
			'ksef_invoice_number': ksef_number,
			'ksef_status': 'pending',
			'ksef_next_execution': fields.Datetime.now(),
			'parent_id': self.id,
			'provider_message': f"Import faktury {invoice.get('invoiceNumber', '')} (KSeF: {ksef_number})",
			# Przekaż zakres dat do childa
			'ksef_import_days_back': self.ksef_import_days_back,
			'company_id': self.company_id.id,
			# metadane z listy / paczki: daty przesłania i przyjęcia przy odtwarzaniu sprzedaży (#44)
			'ksef_metadane_faktury': {
				k: invoice[k] for k in KSEF_METADANE_ZLECENIA if invoice.get(k)
			} or False,
		}
		# Jeśli nie mamy tokenów, najpierw auth
		if not self.ksef_access_token:
			child_vals['ksef_operation'] = 'auth'
			child_vals['ksef_next_operation'] = 'import_invoice'
		return child_vals

	def _ksef_wartosci_zlecenia_z_xml(self, invoice, xml):
		"""Zlecenie z XML z paczki (#32): od razu odtworzenie (`restore_invoice`), bez pobierania i logowania –
		pola XML jak po pobraniu pojedynczej faktury (`_process_import_invoice`)."""
		ksef_number = invoice.get('ksefNumber')
		return {
			'ksef_operation': 'restore_invoice',
			'ksef_next_operation': False,
			'file_data': base64.b64encode(xml).decode(),
			'file_name': f"KSeF_{ksef_number}.xml",
			'file_size': len(xml),
			'ksef_invoice_hash': base64.b64encode(hashlib.sha256(xml).digest()).decode(),
			'state': 'queued',
			'provider_message': f"Faktura {invoice.get('invoiceNumber', '')} z paczki (KSeF: {ksef_number})",
		}

	def _ksef_utworz_zlecenia_importu(self, invoices, xml=None):
		"""Zlecenia importu (logi podrzędne) dla faktur z metadanych KSeF – lista faktur i paczka (#32).

		`xml` – funkcja numer KSeF → bajty XML (paczka): zlecenie od razu z XML (`restore_invoice`).
		Pomija numery z powodem z `_ksef_powod_pominiecia_importu`. Zwraca (utworzone, pominięte, powody).
		"""
		created_count = 0
		skipped_count = 0
		skipped_reasons = {}
		for invoice in invoices:
			ksef_number = invoice.get('ksefNumber')
			if not ksef_number:
				continue

			# Najpierw log importu tego numeru w firmie, potem faktura w Odoo:
			#  - log z odtworzoną fakturą albo w toku – pominięcie,
			#  - log z błędem odtwarzania (XML pobrany, faktura nieutworzona, np. faktura własna) – pominięcie;
			#    ponowienie ręcznie z tego logu, bez nowego wpisu przy każdym imporcie listy,
			#  - log z błędem pobrania (bez XML) – nowe zadanie pobrania,
			#  - faktura z tym numerem w firmie (dowolny typ: zakup, korekta, własna sprzedaż) – pominięcie.
			powod = self._ksef_powod_pominiecia_importu(ksef_number)
			if not powod and self._ksef_odtwarzana_sprzedaz():
				# Odtworzenie sprzedaży (#44, etap 3): faktura w Odoo bez numeru KSeF – numer (P_2) i nabywca
				faktura = self._ksef_faktura_w_odoo_z_metadanych(invoice)
				if faktura:
					self._ksef_wpis_faktura_w_odoo(faktura, ksef_number, invoice)
					powod = self.POWOD_W_ODOO_BEZ_NUMERU
			if powod:
				_logger.debug("[KSeF] Pominięto %s: %s", ksef_number, powod)
				skipped_count += 1
				skipped_reasons[powod] = skipped_reasons.get(powod, 0) + 1
				continue

			wartosci = self._ksef_wartosci_zlecenia_importu(invoice)
			if xml is not None:
				wartosci.update(self._ksef_wartosci_zlecenia_z_xml(invoice, xml(ksef_number)))
			self.env['communication.log'].with_company(self.company_id).create(wartosci)
			created_count += 1
		return created_count, skipped_count, skipped_reasons

	def _ksef_zapisz_stan_importu(self, ksef_config, date_type, new_marker, limit_reached):
		"""Stan importu w konfiguracji – lista faktur i paczka (#32):
		- data ostatniego udanego importu = chwila zaplanowania zadania (harmonogram, częstotliwość),
		- znacznik pobrania - tylko do przodu, tylko dla daty trwałego zapisu,
		- kontynuacja po limicie (stron albo paczki uciętej): miejsce przerwania; po pełnym pobraniu czyszczona.
		Zadanie odtworzenia sprzedaży (#44) nie zmienia stanu importu zakupów – po limicie / ucięciu tworzy
		następne zadanie odtworzenia od miejsca przerwania.
		"""
		if self and self._ksef_zadanie_odtworzenia():
			if limit_reached and new_marker:
				self._ksef_odtworzenie_kontynuuj(new_marker)
			return
		config_vals = {}
		if 'import_last_success_date' in ksef_config._fields:
			config_vals['import_last_success_date'] = self.create_date or fields.Datetime.now()
		if date_type == 'PermanentStorage' and 'import_ksef_hwm_date' in ksef_config._fields:
			current = ksef_config.import_ksef_hwm_date
			if new_marker and (not current or new_marker > current):
				config_vals['import_ksef_hwm_date'] = new_marker
			if 'import_ksef_resume_date' in ksef_config._fields:
				config_vals['import_ksef_resume_date'] = new_marker if limit_reached else False
		if config_vals:
			ksef_config.sudo().write(config_vals)

	def _ksef_powod_pominiecia_importu(self, ksef_number):
		"""Powód pominięcia numeru KSeF z listy importu albo None – trzeba utworzyć zadanie importu."""
		self.ensure_one()
		logi = self.env['communication.log'].sudo().search([
			('ksef_invoice_number', '=', ksef_number),
			('direction', '=', 'import'),
			('company_id', '=', self.company_id.id),
			('id', '!=', self.id),
		])
		for log in logi:
			if log.import_move_id or log.state == 'received':
				return "już zaimportowana"
			if log.state != 'error':
				return "import w toku"
			if log.file_data:
				return "błąd odtworzenia faktury (ponów z logu)"
		faktura = self.env['account.move'].sudo().search([
			('ksef_number', '=', ksef_number),
			('company_id', '=', self.company_id.id),
		], limit=1)
		if faktura:
			return "faktura własna" if faktura.move_type in ('out_invoice', 'out_refund') else "istnieje w Odoo"
		return None

	def _ksef_import_paczkami(self):
		"""Czy zadanie importu listy działa w trybie paczek (#32) – tryb zapisany w parametrach zadania."""
		params = self.ksef_import_params
		return isinstance(params, dict) and params.get('mode') == 'package'

	def _process_import_export(self, service):
		"""
		Import faktur paczkami (#32) – etapami: każde wykonanie zadania `import_list` robi jeden etap,
		między etapami zadanie jest odkładane (`_odloz`, wynik z `odloz_do`).

		- brak numeru paczki: zlecenie przygotowania paczki (`_ksef_paczka_zlec`);
		- numer paczki: status paczki w KSeF (`_ksef_paczka_sprawdz`) – etap wynika zawsze z odpowiedzi KSeF,
		  stan w logu to tylko numer, klucz i liczniki.
		"""
		params = self.ksef_import_params
		if not self._ksef_import_params_valid(params):
			return {"success": False, "error": "Niepełne parametry zadania importu paczkami"}
		if not self.ksef_reference_number:
			return self._ksef_paczka_zlec(service, params)
		return self._ksef_paczka_sprawdz(service, params)

	def _ksef_paczka_stan(self):
		"""Liczniki etapów paczki z `payload_context` (klucz `paczka`). Nadpisanie kontekstu przy ponownym
		logowaniu zeruje liczniki – bez skutków dla danych (odstęp od 1 min, ponowne zlecenia od zera)."""
		try:
			kontekst = json.loads(self.payload_context or '{}')
		except (TypeError, ValueError):
			kontekst = {}
		stan = kontekst.get('paczka') if isinstance(kontekst, dict) else None
		return dict(stan) if isinstance(stan, dict) else {}

	def _ksef_paczka_kontekst(self, stan):
		"""`payload_context` z licznikami paczki (pozostałe klucze kontekstu bez zmian)."""
		try:
			kontekst = json.loads(self.payload_context or '{}')
		except (TypeError, ValueError):
			kontekst = {}
		if not isinstance(kontekst, dict):
			kontekst = {}
		kontekst['paczka'] = stan
		return json.dumps(kontekst, ensure_ascii=False)

	@staticmethod
	def _ksef_paczka_bez_adresow(data):
		"""Odpowiedź statusu paczki do logu – bez adresów części (podpisane linki, generowane przy każdym
		odczycie statusu)."""
		kopia = json.loads(json.dumps(data or {}))
		for czesc in (kopia.get('package') or {}).get('parts') or []:
			czesc.pop('url', None)
		return kopia

	def _ksef_paczka_godzina(self, termin):
		return fields.Datetime.context_timestamp(self, termin).strftime('%H:%M')

	def _ksef_paczka_zlec(self, service, params, stan=None):
		"""Etap 1: zlecenie przygotowania paczki w KSeF; numer w `ksef_reference_number`, klucz AES i IV w polach
		klucza sesji (tylko administrator); sprawdzenie przygotowania za minutę."""
		wynik = service.zlec_paczke_faktur(
			_ksef_data_utc_odoo(params['date_from']), _ksef_data_utc_odoo(params['date_to']),
			params['date_type'], params['subject_type'],
			**({'filtry': params['filtry']} if params.get('filtry') else {}),
		)
		context_updates = {}
		if wynik.get('status_code'):
			context_updates['ksef_http_status'] = wynik['status_code']
		if wynik.get('payload_request') is not None:
			context_updates['payload_request'] = json.dumps(wynik['payload_request'], ensure_ascii=False)
		if wynik.get('data') is not None:
			context_updates['payload_response'] = json.dumps(wynik['data'], ensure_ascii=False)
		numer = (wynik.get('data') or {}).get('referenceNumber') if wynik.get('success') else None
		if not numer:
			blad = wynik.get('error') or "KSeF nie zwrócił numeru paczki"
			context_updates['provider_message'] = blad
			return {"success": False, "error": blad, "context_updates": context_updates}

		termin = fields.Datetime.now() + timedelta(minutes=1)
		stan = dict(stan or self._ksef_paczka_stan())
		stan['sprawdzenia'] = 0
		stan.pop('zlecenia', None)
		context_updates.update({
			'ksef_reference_number': numer,
			'ksef_session_key': base64.b64encode(wynik['klucz']).decode(),
			'ksef_session_iv': base64.b64encode(wynik['iv']).decode(),
			'payload_context': self._ksef_paczka_kontekst(stan),
		})
		return {
			"success": True,
			"odloz_do": termin,
			"komunikat": f"Paczka do pobrania zlecona w KSeF (nr {numer}) – sprawdzenie przygotowania "
				f"o {self._ksef_paczka_godzina(termin)}",
			"context_updates": context_updates,
		}

	def _ksef_paczka_koniec_bledem(self, komunikat, context_updates):
		"""Koniec importu paczki bez ponawiania (brak miejsca, archiwum nie do użycia): pliki i klucz usunięte,
		znacznik pobrania bez zmian – po zmniejszeniu zakresu albo zwolnieniu miejsca import od nowa."""
		ksef_paczka.usun(self.env.cr.dbname, self.id)
		context_updates.update({'ksef_session_key': False, 'ksef_session_iv': False, 'provider_message': komunikat})
		return {"success": False, "zakoncz": True, "error": komunikat, "context_updates": context_updates}

	def _ksef_paczka_pobierz(self, service, numer, paczka, context_updates, params=None):
		"""
		Etap 3: pobranie gotowej paczki (koncepcja #32, sekcja 11) – jedna część na wykonanie zadania:
		- przed pierwszą częścią: wolne miejsce (ZIP + szacunek XML) – brak: koniec z komunikatem;
		- część: bez tokenu i poza limitami API, odszyfrowanie strumieniowe do `paczka.zip` w katalogu paczek,
		  rozmiary i skróty; błąd – ponowienie od tej samej części (adresy części z bieżącego statusu);
		- po ostatniej części: kontrola archiwum i dokładne wolne miejsce na XML.
		"""
		czesci = sorted(paczka.get('parts') or [], key=lambda c: c.get('ordinalNumber') or 0)
		if not czesci:
			blad = f"Paczka (nr {numer}): KSeF nie podał części do pobrania"
			context_updates['provider_message'] = blad
			return {"success": False, "error": blad, "context_updates": context_updates}

		dbname = self.env.cr.dbname
		kat = ksef_paczka.katalog(dbname, self.id)
		plik = os.path.join(kat, ksef_paczka.PLIK_PACZKI)
		filestore = odoo_config.filestore(dbname)
		postep = ksef_paczka.wczytaj_postep(kat, numer)
		ustawienia = self._ksef_paczka_ustawienia(params)
		if postep.get('status') != paczka:
			# status gotowej paczki (z adresami części) – kolejne etapy bez odczytu statusu z KSeF (2.98)
			postep['status'] = paczka
			ksef_paczka.zapisz_postep(kat, postep)

		if not postep['czesci']:
			brak = ksef_paczka.braki_przed_pobraniem(paczka, kat, filestore, ustawienia['wspolczynnik'],
				ustawienia['zapas'])
			if brak:
				return self._ksef_paczka_koniec_bledem(brak, context_updates)

		if postep['czesci'] < len(czesci):
			czesc = czesci[postep['czesci']]
			wynik = service.pobierz_czesc_paczki(czesc, self.ksef_session_key.content, self.ksef_session_iv.content,
				plik, postep['rozmiar'])
			if not wynik.get('success'):
				# ponowienie z aktualnym statusem z KSeF (nowe linki), nie z zapamiętanym (2.98)
				postep.pop('status', None)
				ksef_paczka.zapisz_postep(kat, postep)
				blad = wynik.get('error') or "Błąd pobierania części paczki"
				context_updates['provider_message'] = blad
				return {"success": False, "error": blad, "context_updates": context_updates}
			postep['czesci'] += 1
			postep['rozmiar'] += wynik['rozmiar']
			ksef_paczka.zapisz_postep(kat, postep)
			teraz = fields.Datetime.now()
			return {
				"success": True,
				"odloz_do": teraz,
				"komunikat": (f"Paczka (nr {numer}): pobrano część {postep['czesci']}/{len(czesci)} "
					f"({ksef_paczka._rozmiar(postep['rozmiar'])}), {int(paczka.get('invoiceCount') or 0)} faktur"),
				"context_updates": context_updates,
			}

		if not postep.get('sprawdzona'):
			try:
				kontrola = ksef_paczka.kontrola_zip(plik, paczka, ustawienia['max_kompresja'])
			except ksef_paczka.PaczkaBlad as e:
				return self._ksef_paczka_koniec_bledem(str(e), context_updates)
			brak = ksef_paczka.braki_po_zlozeniu(kontrola['rozmiar_xml'], filestore, ustawienia['zapas'])
			if brak:
				return self._ksef_paczka_koniec_bledem(brak, context_updates)
			postep['sprawdzona'] = True
			ksef_paczka.zapisz_postep(kat, postep)
			return {
				"success": True,
				"odloz_do": fields.Datetime.now(),
				"komunikat": (f"Paczka (nr {numer}) pobrana i sprawdzona: {len(kontrola['faktury'])} faktur – "
					f"tworzenie zleceń"),
				"context_updates": context_updates,
			}

		return self._ksef_paczka_zlecenia(numer, paczka, plik, params, context_updates)

	def _ksef_paczka_zlecenia(self, numer, paczka, plik, params, context_updates):
		"""
		Etap 4: zlecenia odtworzenia faktur z paczki porcjami (ksef_paczka.PORCJA_ZLECEN na wykonanie), XML z archiwum
		w zleceniu (`restore_invoice`). Postęp w `payload_context` – zapisywany w tej samej transakcji co zlecenia;
		utracony postęp: porcje od początku, utworzone już zlecenia pomija deduplikacja.
		Etap 5 (po ostatniej porcji): znacznik pobrania (paczka ucięta – data ostatniej faktury i kontynuacja przy
		następnym imporcie), usunięcie plików i klucza; zadanie kończy się jak import listy.
		"""
		faktury = ksef_paczka.metadane(plik)
		stan = self._ksef_paczka_stan()
		zlecenia = stan.get('zlecenia') if isinstance(stan.get('zlecenia'), dict) else {}
		if zlecenia.get('numer') != numer:
			zlecenia = {'numer': numer, 'pozycja': 0, 'utworzone': 0, 'pominiete': 0, 'powody': {}}
		pozycja = int(zlecenia.get('pozycja') or 0)

		if pozycja < len(faktury):
			porcja = faktury[pozycja:pozycja + ksef_paczka.PORCJA_ZLECEN]
			with zipfile.ZipFile(plik) as archiwum:
				utworzone, pominiete, powody = self._ksef_utworz_zlecenia_importu(
					porcja, xml=lambda nr: ksef_paczka.czytaj_xml(archiwum, nr))
			zlecenia['pozycja'] = pozycja + len(porcja)
			zlecenia['utworzone'] = int(zlecenia.get('utworzone') or 0) + utworzone
			zlecenia['pominiete'] = int(zlecenia.get('pominiete') or 0) + pominiete
			for powod, ile in powody.items():
				zlecenia['powody'][powod] = zlecenia['powody'].get(powod, 0) + ile
			stan['zlecenia'] = zlecenia
			context_updates['payload_context'] = self._ksef_paczka_kontekst(stan)
			return {
				"success": True,
				"odloz_do": fields.Datetime.now(),
				"komunikat": (f"Paczka (nr {numer}): zlecenia {zlecenia['pozycja']}/{len(faktury)} faktur – "
					f"{zlecenia['utworzone']} nowych, {zlecenia['pominiete']} pominiętych"),
				"context_updates": context_updates,
			}

		# Zamknięcie: znacznik i kontynuacja jak przy liście faktur
		ucieta = bool(paczka.get('isTruncated'))
		if ucieta:
			# data ostatniej faktury paczki wg typu daty zakresu (Issue - odtworzenie sprzedaży, #44)
			pole_ostatniej = {'Issue': 'lastIssueDate', 'Invoicing': 'lastInvoicingDate'}.get(
				params['date_type'], 'lastPermanentStorageDate')
			znacznik = _ksef_data_utc_odoo(paczka.get(pole_ostatniej))
		else:
			znacznik = _ksef_data_utc_odoo(paczka.get('permanentStorageHwmDate'))
		self._ksef_zapisz_stan_importu(self.provider_id._get_ksef_config(), params['date_type'], znacznik, ucieta)
		ksef_paczka.usun(self.env.cr.dbname, self.id)

		komunikat = (f"Paczka (nr {numer}): {len(faktury)} faktur, {zlecenia['utworzone']} nowych, "
			f"{zlecenia['pominiete']} pominiętych")
		if zlecenia['powody']:
			komunikat += " (" + ", ".join(f"{powod}: {ile}" for powod, ile in zlecenia['powody'].items()) + ")"
		if ucieta:
			komunikat += (". Paczka ucięta przez KSeF (limit liczby faktur albo rozmiaru) – pozostałe faktury "
				"zostaną pobrane przy następnym imporcie")
		context_updates.update({
			'ksef_session_key': False,
			'ksef_session_iv': False,
			'ksef_discovered_count': len(faktury),
			'ksef_created_jobs': zlecenia['utworzone'],
			'provider_message': komunikat,
		})
		return {"success": True, "data": {"invoice_count": len(faktury), "created": zlecenia['utworzone'],
			"skipped": zlecenia['pominiete']}, "context_updates": context_updates}

	@staticmethod
	def _ksef_paczka_ustawienia(params):
		"""Ustawienia paczki z parametrów zadania (konfiguracja KSeF, 2.98); zadania bez nich – wartości domyślne."""
		u = params.get('paczka') if isinstance(params, dict) else None
		u = u if isinstance(u, dict) else {}

		def liczba(klucz, domyslna):
			try:
				return int(u[klucz])
			except (KeyError, TypeError, ValueError):
				return domyslna

		return {
			'wspolczynnik': max(liczba('wspolczynnik', ksef_paczka.WSPOLCZYNNIK_XML), 1),
			'zapas': max(liczba('zapas_mb', ksef_paczka.ZAPAS_B // ksef_paczka.MB), 0) * ksef_paczka.MB,
			'max_kompresja': max(liczba('max_kompresja', ksef_paczka.MAX_KOMPRESJA), 1),
		}

	def _ksef_paczka_zapamietana(self):
		"""Status gotowej paczki zapamiętany przy pobieraniu (postep.json w katalogu paczki) – kolejne etapy bez
		odczytu statusu z KSeF i bez logowania (2.98). None: brak, inna paczka albo link do następnej części
		wygasa w ciągu KSEF_PACZKA_ZAPAS_LINKU (wtedy status z KSeF – nowe linki)."""
		self.ensure_one()
		numer = self.ksef_reference_number
		if not numer or not self._ksef_import_paczkami():
			return None
		postep = ksef_paczka.odczytaj_postep(ksef_paczka.katalog(self.env.cr.dbname, self.id), numer)
		paczka = postep.get('status') if postep else None
		if not isinstance(paczka, dict):
			return None
		czesci = sorted(paczka.get('parts') or [], key=lambda c: c.get('ordinalNumber') or 0)
		pobrane = int(postep.get('czesci') or 0)
		if pobrane < len(czesci):
			try:
				wygasa = _ksef_data_utc_odoo(czesci[pobrane].get('expirationDate'))
			except (TypeError, ValueError):
				wygasa = None
			if not wygasa or wygasa <= fields.Datetime.now() + KSEF_PACZKA_ZAPAS_LINKU:
				return None
		return paczka

	def _ksef_paczka_sprawdz(self, service, params):
		"""
		Etap 2: status paczki (`GET /invoices/exports/{numer}`, ksef-docs):
		- 100 – w przygotowaniu: odłożenie, odstępy KSEF_PACZKA_ODSTEPY_MIN (1 → 10 min);
		- 200 – gotowa: paczka bez faktur kończy zadanie (znacznik pobrania); z fakturami – pobieranie
		  (`_ksef_paczka_pobierz`, adresy części z tego odczytu statusu);
		- 420 – początek zakresu późniejszy niż data kompletności danych KSeF: brak nowych faktur, koniec bez błędu,
		  znacznik bez zmian;
		- 210, 415, 500, 550 – nowe zlecenie z nowym kluczem, najwyżej KSEF_PACZKA_PONOWNE_ZLECENIA razy.
		"""
		numer = self.ksef_reference_number
		paczka = self._ksef_paczka_zapamietana()
		if paczka is not None:
			# paczka gotowa, link do następnej części ważny – bez odczytu statusu (2.98)
			return self._ksef_paczka_pobierz(service, numer, paczka, {}, params)
		wynik = service.status_paczki_faktur(numer)
		context_updates = {}
		if wynik.get('status_code'):
			context_updates['ksef_http_status'] = wynik['status_code']
		if not wynik.get('success'):
			blad = wynik.get('error') or "Błąd odczytu statusu paczki"
			context_updates['provider_message'] = blad
			return {"success": False, "error": blad, "context_updates": context_updates}

		data = wynik.get('data') or {}
		status = data.get('status') or {}
		kod = status.get('code')
		opis = status.get('description') or ''
		context_updates.update({
			'ksef_api_status_code': kod,
			'ksef_api_status_message': opis,
			'payload_response': json.dumps(self._ksef_paczka_bez_adresow(data), ensure_ascii=False),
		})
		stan = self._ksef_paczka_stan()
		teraz = fields.Datetime.now()
		bez_klucza = {'ksef_session_key': False, 'ksef_session_iv': False}

		if kod == 100:
			n = int(stan.get('sprawdzenia') or 0)
			termin = teraz + timedelta(minutes=KSEF_PACZKA_ODSTEPY_MIN[min(n, len(KSEF_PACZKA_ODSTEPY_MIN) - 1)])
			stan['sprawdzenia'] = n + 1
			context_updates['payload_context'] = self._ksef_paczka_kontekst(stan)
			return {
				"success": True,
				"odloz_do": termin,
				"komunikat": f"Paczka w przygotowaniu w KSeF (nr {numer}) – kolejne sprawdzenie "
					f"o {self._ksef_paczka_godzina(termin)}",
				"context_updates": context_updates,
			}

		if kod in KSEF_PACZKA_KODY_NOWE_ZLECENIE:
			n = int(stan.get('ponowne_zlecenia') or 0)
			if n >= KSEF_PACZKA_PONOWNE_ZLECENIA:
				blad = (f"Paczka nieprzygotowana w KSeF ({kod}: {opis}) – wyczerpany limit ponownych zleceń "
					f"({KSEF_PACZKA_PONOWNE_ZLECENIA})")
				context_updates['provider_message'] = blad
				return {"success": False, "error": blad, "context_updates": context_updates}
			stan.update({'ponowne_zlecenia': n + 1, 'sprawdzenia': 0})
			ksef_paczka.usun(self.env.cr.dbname, self.id)
			context_updates.update(bez_klucza)
			context_updates.update({
				'ksef_reference_number': False,
				'payload_context': self._ksef_paczka_kontekst(stan),
			})
			return {
				"success": True,
				"odloz_do": teraz,
				"komunikat": f"Paczka nieprzygotowana w KSeF ({kod}: {opis}) – nowe zlecenie "
					f"({n + 1}/{KSEF_PACZKA_PONOWNE_ZLECENIA})",
				"context_updates": context_updates,
			}

		ksef_config = self.provider_id._get_ksef_config()
		if kod == 420:
			self._ksef_zapisz_stan_importu(ksef_config, params['date_type'], None, False)
			context_updates.update(bez_klucza)
			context_updates.update({
				'ksef_discovered_count': 0,
				'ksef_created_jobs': 0,
				'provider_message': "Paczka: brak nowych faktur – początek zakresu jest późniejszy niż data "
					"kompletności danych KSeF (420)",
			})
			return {"success": True, "data": {"invoice_count": 0, "created": 0, "skipped": 0},
				"context_updates": context_updates}

		if kod == 200:
			paczka = data.get('package') or {}
			liczba = int(paczka.get('invoiceCount') or 0)
			if not liczba and not paczka.get('isTruncated'):
				znacznik = _ksef_data_utc_odoo(paczka.get('permanentStorageHwmDate'))
				self._ksef_zapisz_stan_importu(ksef_config, params['date_type'], znacznik, False)
				context_updates.update(bez_klucza)
				context_updates.update({
					'ksef_discovered_count': 0,
					'ksef_created_jobs': 0,
					'provider_message': f"Paczka (nr {numer}): 0 faktur",
				})
				return {"success": True, "data": {"invoice_count": 0, "created": 0, "skipped": 0},
					"context_updates": context_updates}
			return self._ksef_paczka_pobierz(service, numer, paczka, context_updates, params)

		blad = f"Nieznany status paczki w KSeF: {kod} {opis}".strip()
		context_updates['provider_message'] = blad
		return {"success": False, "error": blad, "context_updates": context_updates}

	def _process_import_list(self, service):
		"""
		Pobiera listę faktur z KSeF i tworzy child logi.
		"""
		_logger.debug("[KSeF] Starting import_list for log %s", self.id)

		# 1. Pobierz konfigurację providera
		provider = self.provider_id
		if not provider or provider.provider_type != 'ksef':
			return {"success": False, "error": "Invalid provider"}

		ksef_config = provider._get_ksef_config()
		if not ksef_config:
			return {"success": False, "error": "No KSeF configuration"}

		# 2. Parametry zadania - zapisane przy jego utworzeniu z konfiguracji KSeF; wykonanie używa
		#    wyłącznie ich. Zadanie bez kompletu parametrów (np. sprzed 2.34): parametry z konfiguracji
		#    teraz, zapisane w zadaniu - log pokazuje to, co wysłano do KSeF.
		params = self.ksef_import_params
		if not self._ksef_import_params_valid(params):
			params = self._ksef_import_params(ksef_config)
			self.write({
				'ksef_import_params': params,
				'ksef_import_page_size': params['page_size'],
				'ksef_import_days_back': params['days_back'],
			})
		date_from = _ksef_data_utc_odoo(params['date_from'])
		date_to = _ksef_data_utc_odoo(params['date_to'])
		page_size = params['page_size']
		max_pages = params['max_pages']
		date_type = params['date_type']
		subject_type = params['subject_type']
		date_field = KSEF_IMPORT_DATE_FIELDS[date_type]

		_logger.debug("[KSeF] Import range: %s to %s, page_size: %s, max_pages: %s",
			date_from, date_to, page_size, max_pages)

		# 3. Pobierz kolejne strony - scenariusz przyrostowy KSeF (sortowanie Asc):
		#    hasMore = false -> koniec; hasMore i nie isTruncated -> następna strona;
		#    hasMore i isTruncated -> od daty ostatniego rekordu, pageOffset = 0.
		#    Filtr importu z kilkoma dostawcami (#46): KSeF przyjmuje jeden NIP sprzedawcy – zapytanie
		#    (z własnym stronicowaniem i limitem stron) na każdego dostawcę; znacznik = najwcześniejszy wynik.
		invoices = []
		seen_numbers = set()
		pages = 0
		data = {}
		result = {}
		limit_reached = False
		znaczniki = []
		for dostawca in (params.get('dostawcy') or [None]):
			filtry = dict(params.get('filtry') or {})
			if dostawca:
				filtry['sellerNip'] = dostawca
			faktury_dostawcy = []
			strony_dostawcy = 0
			page_offset = 0
			query_from = date_from
			limit_dostawcy = False
			while True:
				result = service.get_received_invoices(
					query_from, date_to, page_size,
					page_offset=page_offset, date_type=date_type, sort_order='Asc',
					subject_type=subject_type,
					**({'filtry': filtry} if filtry else {}),
				)

				# 4. Jeśli błąd - zapisz odpowiedź i zakończ (znacznik pobierania bez zmian)
				if not result.get('success'):
					context_updates = {}
					if result.get('status_code'):
						context_updates['ksef_http_status'] = result['status_code']
					if result.get('data'):
						context_updates['payload_response'] = json.dumps(result['data'], ensure_ascii=False)
					if result.get('error'):
						context_updates['provider_message'] = result['error']

					return {
						"success": False,
						"error": result.get('error'),
						"context_updates": context_updates
					}

				data = result.get('data') or {}
				page_invoices = data.get('invoices') or []
				pages += 1
				strony_dostawcy += 1
				for invoice in page_invoices:
					number = invoice.get('ksefNumber')
					if number in seen_numbers:
						continue
					seen_numbers.add(number)
					invoices.append(invoice)
					faktury_dostawcy.append(invoice)

				if not data.get('hasMore'):
					break
				if strony_dostawcy >= max_pages:
					limit_dostawcy = True
					break
				if data.get('isTruncated'):
					last_date = _ksef_data_utc_odoo(page_invoices[-1].get(date_field)) if page_invoices else None
					if not last_date:
						limit_dostawcy = True
						break
					query_from = last_date
					page_offset = 0
				else:
					page_offset += 1

			# 5. Znacznik zapytania: do tej daty lista jest pobrana w całości
			ostatnia = _ksef_data_utc_odoo(faktury_dostawcy[-1].get(date_field)) if faktury_dostawcy else None
			if limit_dostawcy:
				znaczniki.append(ostatnia)
				limit_reached = True
			else:
				znaczniki.append(_ksef_data_utc_odoo(data.get('permanentStorageHwmDate')) or ostatnia)

		invoice_count = len(invoices)
		_logger.info("[KSeF] Found %s invoices (%s pages)", invoice_count, pages)
		znaczniki = [z for z in znaczniki if z]
		new_marker = min(znaczniki) if znaczniki else None

		# 6. Przygotuj aktualizację pól logu
		update_vals = {
			'ksef_api_status_code': data.get('processingCode'),
			'ksef_api_status_message': data.get('processingDescription'),
			'ksef_http_status': result.get('status_code', 200),
			'payload_request': json.dumps({
				'date_from': ksef_utc_iso(date_from),
				'date_to': ksef_utc_iso(date_to),
				'date_type': date_type,
				'subject_type': subject_type,
				'sort_order': 'Asc',
				'page_size': page_size,
				'max_pages': max_pages,
				'pages': pages,
				**({'filtry': params['filtry']} if params.get('filtry') else {}),
				**({'dostawcy': params['dostawcy']} if params.get('dostawcy') else {}),
			}, ensure_ascii=False),
			'payload_response': json.dumps({
				'pages': pages,
				'hasMore': data.get('hasMore'),
				'isTruncated': data.get('isTruncated'),
				'permanentStorageHwmDate': data.get('permanentStorageHwmDate'),
				'invoices': invoices,
			}, ensure_ascii=False),
		}

		# 7. Zlecenia (logi podrzędne) dla nowych faktur – metoda wspólna z importem paczkami (#32)
		created_count, skipped_count, skipped_reasons = self._ksef_utworz_zlecenia_importu(invoices)

		# 8. Dodaj statystyki do aktualizacji
		message = (f"Lista faktur: {invoice_count} znaleziono ({pages} str.), "
			f"{created_count} nowych, {skipped_count} pominiętych")
		if skipped_reasons:
			message += " (" + ", ".join(f"{powod}: {ile}" for powod, ile in skipped_reasons.items()) + ")"
		if params.get('filtr_importu'):
			message += self._ksef_opis_filtra_zadania(params)
		if limit_reached:
			message += (f". Osiągnięto limit {max_pages} stron - pozostałe faktury zostaną pobrane "
				f"przy następnym imporcie")
			_logger.warning("[KSeF] Import listy: osiągnięto limit %s stron, kontynuacja przy następnym imporcie", max_pages)
		update_vals.update({
			'ksef_discovered_count': invoice_count,
			'ksef_created_jobs': created_count,
			'provider_message': message,
		})

		# 9. Stan importu w konfiguracji – metoda wspólna z importem paczkami (#32)
		self._ksef_zapisz_stan_importu(ksef_config, date_type, new_marker, limit_reached)

		_logger.info("[KSeF] Utworzono %s child logów", created_count)

		return {
			"success": True,
			"data": {
				"invoice_count": invoice_count,
				"created": created_count,
				"skipped": skipped_count,
			},
			"context_updates": update_vals
		}

	# =============================================================================

	def _process_python_flow(self):
		_logger.debug("[KSeF] _process_python_flow - Dyspozytor dla Python flow - wzorowany na _determine_next_ksef_operations")
		
		self.ensure_one()
		
		# 1. Lock i status (jak wcześniej)
		self.write({
			'is_processing': True,
			'processing_pid': os.getpid(),
			'processing_lock_until': fields.Datetime.now() + timedelta(minutes=10),
			'ksef_status': 'in_progress',
			'ksef_last_execution': fields.Datetime.now(),
		})
		self.env.cr.commit()
		
		try:
			# 2. Wybór flow na podstawie direction i operation
			if self.direction == 'export':
				return self._execute_export_operation()
			else:  # import
				return self._process_import_flow()
				
		except KsefLimitException as e:
			# Limit API KSeF (#33): odłożenie do terminu z Retry-After, bez błędu i bez licznika prób
			self._odloz(e.do, str(e))
			self.env.cr.commit()
			return {"success": False, "deferred": True, "error": str(e)}
		except Exception as e:
			# Obsługa błędów
			self.write({
				'is_processing': False,
				'ksef_status': 'failed',
				'ksef_retry_count': self.ksef_retry_count + 1,
				'provider_message': str(e),
				'ksef_next_execution': fields.Datetime.now() + timedelta(minutes=5),
			})
			self.env.cr.commit()
			return {"success": False, "error": str(e)}

	# =============================================================================

	# ================================================================

	def _process_import_flow(self):
		_logger.debug("[KSeF] _process_import_flow - Flow importu - dynamiczna sekwencja zależna od kontekstu")
		operation = self.ksef_operation
		self.ksef_status = 'in_progress'
		
		# Określ sekwencję (jak w _determine_next_ksef_operations)
		if operation == 'auth':
			if self.ksef_invoice_number:
				sequence = ['auth', 'import_invoice', 'restore_invoice', 'completed']
			else:
				sequence = ['auth', 'import_list', 'completed']
		elif operation == 'import_list':
			sequence = ['import_list', 'completed']
		elif operation == 'import_invoice':
			sequence = ['import_invoice', 'restore_invoice', 'completed']
		elif operation == 'restore_invoice':
			sequence = ['restore_invoice', 'completed']
		else:
			sequence = ['completed']
		
		# Znajdź następną operację
		try:
			current_idx = sequence.index(operation)
			next_op = sequence[current_idx + 1] if current_idx + 1 < len(sequence) else 'completed'
		except (ValueError, IndexError):
			next_op = 'failed'
		
		# Wykonaj bieżącą operację
		result = self._execute_import_operation(operation)
		
		# Krok odłożony (etap importu paczkami, #32) – zadanie zostaje na bieżącej operacji
		if not result.get('success') or result.get('deferred'):
			return result
		
		# Ustaw następną operację
		self.write({
			'ksef_operation': next_op,
			'ksef_next_execution': fields.Datetime.now(),
			'is_processing': False,
		})
		self.env.cr.commit()
		
		return {"success": True}

	# ================================================================

	# ================================================================
	###def _process_python_flow(self):
	def _execute_export_operation(self):
		_logger.debug("[KSeF] _execute_export_operation - Python backend – kompatybilny z lifecycle communication.log.")
		self.ensure_one()
		
		provider = self.provider_id
		config_id = provider.provider_config_id
		config = self.env[provider.provider_model].browse([config_id])
		
		service = ProviderKsefApiService(config, self)
		operation = self.ksef_operation
		
		# ============================================================
		# 1. LOCK + STATUS IN_PROGRESS
		# ============================================================
		self.write({
			'is_processing': True,
			'processing_pid': os.getpid(),
			'processing_lock_until': fields.Datetime.now() + timedelta(minutes=10),
			'ksef_status': 'in_progress',
			'ksef_last_execution': fields.Datetime.now(),
		})
		self.env.cr.commit()
		next_operation = ''

		try:
			# ============================================================
			# 2. TOKEN MANAGEMENT (dla operacji wymagających autoryzacji)
			# ============================================================
			operations_requiring_tokens = [
				'open_session', 'send_invoice', 'check_status', 
				'download_upo', 'close_session'
			]
			
			if operation in operations_requiring_tokens:
				token_status = self._check_and_refresh_tokens_if_needed(config)
				
				if token_status == 'reauth_required':
					# Przełącz na auth i zakończ ten krok
					self.write({
						'ksef_operation': 'auth',
						'ksef_next_execution': fields.Datetime.now(),
						'ksef_status': 'pending',
						'is_processing': False,
						'provider_message': 'Reauthentication required - switching to auth'
					})
					self.env.cr.commit()
					return {"success": False, "requires_auth": True}
				
				elif token_status == 'refresh_failed':
					# Zaplanuj ponowną próbę
					retry_delay = self._calculate_retry_delay()
					self.write({
						'ksef_next_execution': fields.Datetime.now() + timedelta(minutes=retry_delay),
						'ksef_retry_count': self.ksef_retry_count + 1,
						'ksef_status': 'pending',
						'is_processing': False,
						'provider_message': f'Refresh failed, will retry in {retry_delay} min'
					})
					self.env.cr.commit()
					return {"success": False, "error": "Refresh failed, will retry"}
				
				# Dla 'valid' i 'refreshed' - kontynuuj
				if token_status == 'refreshed':
					_logger.debug("[KSeF] Tokens were refreshed, continuing with operation")
			
			# ============================================================
			# 3. WYWOŁANIE SERVICE
			# ============================================================
			result = None
			
			if operation == "auth":
				result = service.auth()
				
			elif operation == "open_session":
				result = service.open_session()
				
			elif operation == "send_invoice":
				if not self.file_data:
					return {"success": False, "error": "No file_data in log record"}
				
				# Przygotuj XML do wysyłki
				xml_bytes = self.file_data.content
				
				result = service.send_invoice(xml_bytes)
				
				# Jeśli sukces - wywołaj mark_sent()
				if result.get('success'):
					invoice_ref = result.get('data', {}).get('invoiceReferenceNumber')
					self.mark_sent(external_id=invoice_ref)
					
					# Zapisz hash jeśli jest
					if result.get('data', {}).get('invoiceHash'):
						self.write({
							'ksef_invoice_hash': result['data']['invoiceHash']
						})

			elif operation == "check_status":
				result = service.check_invoice_status()
				
				if result.get('success'):
					self.mark_status_checked(payload=json.dumps(result.get('data'), indent=2))
					
					# Sprawdź czy UPO jest dostępne i pobierz NATYCHMIAST
					data = result.get('data', {})
					upo_url = data.get('upoDownloadUrl')
					
					if upo_url:
						_logger.debug("[KSeF] UPO URL found, downloading immediately")
						try:
							# KROK 1: Pobierz UPO
							upo_response = requests.get(upo_url, timeout=30)
							upo_response.raise_for_status()
							upo_content = upo_response.content
							
							# KROK 2-3: numer KSeF do faktury, UPO jako załącznik
							self._store_upo_after_status(data, upo_content)
							
							# KROK 4: Aktualizuj LOG o dane z odpowiedzi
							update_fields = {
								'ksef_invoice_number': data.get('ksefNumber'),
								#'ksef_reference_number': data.get('ksefNumber'),  # numer KSeF faktury 
								'ksef_api_status_code': data.get('status', {}).get('code'),
								'ksef_api_status_message': data.get('status', {}).get('description'),
								'ksef_processing_code': data.get('processingCode'),
							}
							# Usuń None values
							update_fields = {k: v for k, v in update_fields.items() if v is not None}
							if update_fields:
								self.write(update_fields)
							
							# KROK 5: Wywołaj mark_received (ustawi state='received', receive_date)
							self.mark_received(payload=json.dumps(data, indent=2))

							# KROK 6: ZAKOŃCZ - wszystko mamy, sesją się nie przejmujemy
							self.write({
								'ksef_operation': 'completed',
								'ksef_status': 'success',  # <--- sukces, nie pending!
								'is_processing': False,
								# Nie ustawiamy next_execution - koniec
							})
							self.env.cr.commit()
							
							_logger.info("[KSeF] UPO downloaded successfully, flow completed")
							return {"success": True}  # <--- WYJŚCIE, bez przechodzenia do punktu 7							
							
						except Exception as e:
							log_error(_logger, "[KSeF] UPO download failed: %s", e)
							next_operation = None  # pójdzie do metody decyzyjnej
					else:
						# Przypadek 2: UPO NIE jest gotowe - sprawdź status
						status_code = data.get('status', {}).get('code')
						status_desc = data.get('status', {}).get('description', '')
						
						# Błędy krytyczne - faktura odrzucona (2.216: wszystkie kody kończące przetwarzanie)
						if self._ksef_status_faktury_odrzucona(status_code):
							# 440 (duplikat): sukces tylko przy ponownej wysyłce tej samej faktury (#20, wariant b)
							szczegoly_440 = data.get('status', {}).get('details', []) if status_code == 440 else []
							if status_code == 440 and self._ksef_duplikat_ponowna_wysylka(szczegoly_440):
								_logger.info("[KSeF] Invoice already exists in KSeF (code 440, resend of the same invoice)")
								
								# Zapisz komunikat na fakturze Odoo jeśli istnieje
								if self.document_model == 'account.move' and self.document_id:
									move = self.env['account.move'].browse(self.document_id)
									if move.exists():
										# Użyj description i details z odpowiedzi
										description = data.get('status', {}).get('description', '')
										details = data.get('status', {}).get('details', [])
										
										# Połącz description i details w jeden komunikat
										full_message = f"📌 {description}"
										if details:
											full_message += ": " + " ".join(details)
										
										# Dodaj wiadomość do chattera faktury
										move.message_post(
											body=full_message,
											subject="📌 KSeF - Duplikat faktury",
											message_type='notification',
											subtype_xmlid='mail.mt_note',
										)
										_logger.debug("[KSeF] Saved to move [%s]: %s", move, full_message)
								
								# Zakończ flow - faktura już jest w KSeF
								self.mark_received(payload=json.dumps(data, indent=2))
								self.write({
									'ksef_operation': 'completed',
									'ksef_status': 'success',
									'is_processing': False,
								})
								self.env.cr.commit()
								return {"success": True}
							#
							if status_code == 440:
								faktura = self._ksef_faktura_dokumentu()
								status_desc = "Duplikat faktury – numer %s jest już w KSeF. %s%s" % (
									faktura.name if faktura else '?', status_desc,
									(" (%s)" % "; ".join(str(x) for x in szczegoly_440)) if szczegoly_440 else "")
							else:
								status_desc = self._ksef_opis_odrzucenia(status_code, status_desc,
									data.get('status', {}).get('details') or [])
							self.mark_error(f"KSeF error {status_code}: {status_desc}", operation='status')
							next_operation = 'failed'
							_logger.error("[KSeF] Invoice rejected with code %s: %s", status_code, status_desc)
							
						# Przypadek 3: W trakcie przetwarzania (brak UPO, ale nie błąd)
						else:
							# Zostań w check_status z opóźnieniem
							next_operation = 'check_status'
							delay = self.provider_id._get_ksef_config().status_check_delay or 5
							self.write({
								'ksef_next_execution': fields.Datetime.now() + timedelta(minutes=delay)
							})
							_logger.info("[KSeF] UPO not ready, retry in %s minutes (status: %s)", delay, status_code)

				else:
					# Błąd - next_operation = None
					next_operation = None
				
			elif operation == "download_upo":
				result = service.download_upo()
				
				# Jeśli sukces - wywołaj mark_received()
				if result.get('success'):
					self.mark_received(payload=json.dumps(result.get('data'), indent=2))
					
					# Jeśli UPO zawiera NumerKSeFDokumentu, zapisz go
					if result.get('data', {}).get('numer_ksef_dokumentu'):
						self.write({
							'ksef_reference_number': result['data']['numer_ksef_dokumentu']
						})
				
			elif operation == "close_session":
				result = service.close_session()
				
			else:
				return {"success": False, "error": f"Unsupported Python operation: {operation}"}
			
			# ============================================================
			# 4. OBSŁUGA BŁĘDU Z OPERACJI
			# ============================================================
			if not result.get("success"):
				self.write({
					'ksef_status': 'failed',
					'ksef_retry_count': self.ksef_retry_count + 1,
					'provider_message': result.get("error"),
					'is_processing': False,
					'ksef_next_execution': fields.Datetime.now() + timedelta(minutes=5),
				})
				self.env.cr.commit()
				return result
			
			# ============================================================
			# 5. ZAPIS PAYLOADÓW
			# ============================================================
			if result.get("payload_request") is not None:
				self.store_java_request(safe_json(result["payload_request"]))
			
			if result.get("payload_response") is not None:
				self.store_java_response(json.dumps(result["payload_response"], ensure_ascii=False))
			
			# ============================================================
			# 6. AKTUALIZACJA PÓL KSeF
			# ============================================================
			context_updates = result.get("context_updates") or {}
			if context_updates:
				self.write(context_updates)
			
			# ============================================================
			# 7. DETERMINE NEXT OPERATION (na podstawie wyniku)
			# ============================================================
			next_operation = self._determine_next_operation_based_on_result(operation, result)
			
			update_vals = {
				'ksef_status': 'pending',
				'ksef_retry_count': 0,
				'ksef_next_execution': fields.Datetime.now(),
			}
			
			if next_operation:
				update_vals["ksef_operation"] = next_operation
			else:
				update_vals.update({
					"ksef_operation": "completed",
					"ksef_status": "success",
				})
			
			# ============================================================
			# 8. UNLOCK
			# ============================================================
			update_vals['is_processing'] = False
			self.write(update_vals)
			self.env.cr.commit()
			
			return {"success": True}
			
		except KsefLimitException as e:
			# Limit API KSeF (#33): odłożenie do terminu z Retry-After, bez błędu i bez licznika prób
			self._odloz(e.do, str(e))
			self.env.cr.commit()
			return {"success": False, "deferred": True, "error": str(e)}
		except Exception as e:
			self.write({
				'is_processing': False,
				'ksef_status': 'failed',
				'ksef_retry_count': self.ksef_retry_count + 1,
				'provider_message': str(e),
				'ksef_next_execution': fields.Datetime.now() + timedelta(minutes=5),
			})
			self.env.cr.commit()
			
			return {"success": False, "error": str(e)}



	# =============================================================================
	###def XXX_process_python_flow(self):
	def _execute_import_operation(self, operation):
		_logger.debug("[KSeF] _execute_import_operation - Python backend – kompatybilny z lifecycle communication.log.")
		self.ensure_one()
		
		provider = self.provider_id
		config_id = provider.provider_config_id
		config = self.env[provider.provider_model].browse([config_id])
		
		service = ProviderKsefApiService(config, self)
		operation = self.ksef_operation
		
		# ============================================================
		# 1. LOCK + STATUS IN_PROGRESS
		# ============================================================
		self.write({
			'is_processing': True,
			'processing_pid': os.getpid(),
			'processing_lock_until': fields.Datetime.now() + timedelta(minutes=10),
			'ksef_status': 'in_progress',
			'ksef_last_execution': fields.Datetime.now(),
		})
		self.env.cr.commit()
		next_operation = ''

		try:
			# ============================================================
			# 2. TOKEN MANAGEMENT (dla operacji wymagających autoryzacji)
			# ============================================================
			operations_requiring_tokens = [
				'open_session', 'send_invoice', 'check_status', 
				'download_upo', 'close_session', 'import_list',
				'import_invoice', 'restore_invoice'
			]
			
			# Odtworzenie z pobranym już XML (lista albo paczka, #32) – bez logowania do KSeF
			bez_tokenu = (operation == 'restore_invoice' and bool(self.file_data)) or (
				operation == 'import_list' and self._ksef_paczka_zapamietana() is not None)	# paczka gotowa (2.98)
			if operation in operations_requiring_tokens and not bez_tokenu:
				token_status = self._check_and_refresh_tokens_if_needed(config)
				
				if token_status == 'reauth_required':
					# Przełącz na auth i zakończ ten krok
					self.write({
						'ksef_operation': 'auth',
						'ksef_next_execution': fields.Datetime.now(),
						'ksef_status': 'pending',
						'is_processing': False,
						'provider_message': 'Reauthentication required - switching to auth'
					})
					self.env.cr.commit()
					return {"success": False, "requires_auth": True}
				
				elif token_status == 'refresh_failed':
					# Zaplanuj ponowną próbę
					retry_delay = self._calculate_retry_delay()
					self.write({
						'ksef_next_execution': fields.Datetime.now() + timedelta(minutes=retry_delay),
						'ksef_retry_count': self.ksef_retry_count + 1,
						'ksef_status': 'pending',
						'is_processing': False,
						'provider_message': f'Refresh failed, will retry in {retry_delay} min'
					})
					self.env.cr.commit()
					return {"success": False, "error": "Refresh failed, will retry"}
				
				# Dla 'valid' i 'refreshed' - kontynuuj
				if token_status == 'refreshed':
					_logger.debug("[KSeF] Tokens were refreshed, continuing with operation")
			
			# ============================================================
			# 3. WYWOŁANIE SERVICE
			# ============================================================
			result = None
			
			if operation == "auth":
				result = service.auth()
				
			elif operation == "open_session":
				result = service.open_session()
				
			# ============================================================
			# OPERACJE IMPORTU
			# ============================================================

			elif operation == "import_list":
				if self._ksef_import_paczkami():
					result = self._process_import_export(service)
					# Tryb paczek: odpowiedź KSeF i status paczki w logu także przy błędzie
					if not result.get('success') and result.get('context_updates'):
						self.write(result['context_updates'])
					# Paczka nie do użycia albo brak miejsca: koniec bez ponawiania (decyzja użytkownika)
					if result.get('zakoncz'):
						self.write({
							'state': 'error',
							'ksef_status': 'failed',
							'ksef_operation': 'failed',
							'is_processing': False,
							'provider_message': result.get('error'),
						})
						self.env.cr.commit()
						return result
				else:
					result = self._process_import_list(service)

				# Etap importu paczkami (#32): kolejny etap w późniejszym wykonaniu tego samego logu
				if result.get('odloz_do'):
					if result.get('context_updates'):
						self.write(result['context_updates'])
					self._odloz(result['odloz_do'], result.get('komunikat'))
					self.env.cr.commit()
					return {"success": True, "deferred": True}
				
				# Obsługa wyniku podobna jak dla innych operacji
				if result.get('success'):
					# Zapisz payload itp.
					next_operation = self._determine_next_operation_based_on_result(operation, result)
					self.mark_received()
				else:
					# Obsługa błędu
					next_operation = 'failed'

			elif operation == "import_invoice":
				result = self._process_import_invoice(service)
				
				if result.get('success'):
					# Po pobraniu pojedynczej faktury, przejdź do restore_invoice
					next_operation = "restore_invoice"
					self.mark_status_checked()
				else:
					next_operation = 'failed'

			elif operation == "restore_invoice":
				result = self._execute_ksef_python_operation(provider)
				if result.get('success'):
					next_operation = 'completed'
					
			else:
				return {"success": False, "error": f"Unsupported Python operation: {operation}"}
			
			# ============================================================
			# 4. OBSŁUGA BŁĘDU Z OPERACJI
			# ============================================================
			if not result.get("success"):
				self.write({
					'state': 'error',
					'ksef_status': 'failed',
					'ksef_retry_count': self.ksef_retry_count + 1,
					'provider_message': result.get("error"),
					'is_processing': False,
					'ksef_next_execution': fields.Datetime.now() + timedelta(minutes=5),
				})
				self.env.cr.commit()
				return result
			
			# ============================================================
			# 5. ZAPIS PAYLOADÓW
			# ============================================================
			if result.get("payload_request") is not None:
				self.store_java_request(safe_json(result["payload_request"]))
			
			if result.get("payload_response") is not None:
				self.store_java_response(json.dumps(result["payload_response"], ensure_ascii=False))
			
			# ============================================================
			# 6. AKTUALIZACJA PÓL KSeF
			# ============================================================
			context_updates = result.get("context_updates") or {}
			if context_updates:
				self.write(context_updates)
			
			# ============================================================
			# 7. DETERMINE NEXT OPERATION (na podstawie wyniku)
			# ============================================================
			next_operation = self._determine_next_operation_based_on_result(operation, result)
			
			update_vals = {
				'ksef_status': 'pending',
				'ksef_retry_count': 0,
				'ksef_next_execution': fields.Datetime.now(),
			}

			if next_operation == 'completed':
				update_vals["ksef_status"] = "success"

			if next_operation:
				update_vals["ksef_operation"] = next_operation
				_logger.debug("[KSeF] Operation %s completed, next: %s", operation, next_operation)
			else:
				update_vals.update({
					"ksef_operation": "completed",
					"ksef_status": "success",
				})
				_logger.debug("[KSeF] Operation %s completed, flow finished", operation)

			ksef_status = update_vals.get("ksef_status")
			_logger.debug("[KSeF] Operation %s completed\nnext: %s\nksef_status %s", operation, next_operation, ksef_status)
			
			# ============================================================
			# 8. UNLOCK
			# ============================================================
			update_vals['is_processing'] = False
			self.write(update_vals)
			self.env.cr.commit()
			
			return {"success": True}
			
		except KsefLimitException as e:
			# Limit API KSeF (#33): odłożenie do terminu z Retry-After, bez błędu i bez licznika prób
			self._odloz(e.do, str(e))
			self.env.cr.commit()
			return {"success": False, "deferred": True, "error": str(e)}
		except Exception as e:
			self.write({
				'is_processing': False,
				'ksef_status': 'failed',
				'ksef_retry_count': self.ksef_retry_count + 1,
				'provider_message': str(e),
				'ksef_next_execution': fields.Datetime.now() + timedelta(minutes=5),
			})
			self.env.cr.commit()
			
			return {"success": False, "error": str(e)}


	# =============================================================================


	# =============================================================================
	# Nowa metoda do określania następnej operacji
	# =============================================================================
	def _determine_next_operation_based_on_result(self, operation, result):
		"""
		Określa następną operację na podstawie wyniku bieżącej.
		"""
		if operation == "auth":
			if self.direction == 'import':
				# Może być: 'import_list' (dla parent) lub 'import_invoice' (dla child)
				next_op = self.ksef_next_operation
				_logger.debug("[KSeF] Auth for import, next from field: %s", next_op)
				return next_op
			else:
				return "open_session"
		
		elif operation == "open_session":
			return "send_invoice"
		
		elif operation == "send_invoice":
			# Po wysłaniu, jeśli auto_check_status włączone - sprawdzaj status
			if self.provider_id and hasattr(self.provider_id, '_get_ksef_config'):
				config = self.provider_id._get_ksef_config()
				if config and config.auto_check_status:
					return "check_status"
			return "close_session"

		elif operation == "check_status":
			data = result.get('data', {})
			status_code = data.get('status', {}).get('code')
			
			# TYLKO logika decyzyjna, ŻADNYCH zapisów
			if status_code == 200:
				if data.get('upoDownloadUrl'):
					return "download_upo"	  # mamy URL, pobierz UPO
				else:
					return "check_status"	  # nie ma URL, sprawdź ponownie
			elif self._ksef_status_faktury_odrzucona(status_code):
				return "failed"				# błąd krytyczny (2.216: 405–550)
			else:
				return "check_status"		  # inne kody - ponów
		
		elif operation == "download_upo":
			return "close_session"
		
		elif operation == "close_session":
			return "completed"

		elif operation == "import_list":
			# Po liście - koniec pracy tego rekordu (parent)
			return "completed"

		elif operation == "import_invoice":
			# Po pobraniu XML - idziemy do restore_invoice
			return "restore_invoice"

		elif operation == "restore_invoice":
			# Po odtworzeniu faktury - koniec
			return "completed"

		return None

	# =======================================================================================

	#	po zmianie z _process_single_ksef_step
	#def _process_single_ksef_step(self):
	def _process_java_flow( self):
		"""
		Przetwarza JEDEN krok KSeF dla zablokowanego rekordu.
		"""
		try:
			# 1. Oznacz jako w trakcie przetwarzania i COMMIT (hard commit)
			self.write({
				'is_processing': True,
				'processing_pid': os.getpid(),
				'processing_lock_until': fields.Datetime.now() + timedelta(minutes=10),
				'ksef_status': 'in_progress',
				'ksef_last_execution': fields.Datetime.now(),
			})
			
			# HARD COMMIT - uwalniamy blokadę FOR UPDATE
			self.env.cr.commit()
			
			# 2. Pobierz provider KSeF
			provider = self.provider_id
			if not provider or provider.provider_type != 'ksef':
				self._handle_ksef_error("Invalid provider type")
				return False

			# ============================================
			# A. SPRAWDŹ I ODSWIEŻ TOKENY PRZED OPERACJĄ
			# ============================================
			operations_requiring_tokens = [
				'open_session', 
				'send_invoice', 
				'check_status',  
				'close_session', 
				'import_list',
				'import_invoice',
				'import_invoices'
			]

			# specjalna obsługa zamykania sesji
			if self.ksef_operation == 'close_session':
				should_close, reason = self._should_close_session()
				if not should_close:
					_logger.warning("[KSeF] Cannot close session: %s", reason)
					# Jeśli nie możemy zamknąć sesji, to nie pomijajmy - oznacza to błąd
					self._handle_ksef_error(f"Cannot close session: {reason}")
					return False
				else:
					_logger.debug("[KSeF] Proceeding with close_session: %s", reason)
					# Kontynuuj normalne wykonanie close_session przez Java JAR

			if self.ksef_operation in operations_requiring_tokens:
				_logger.debug("[KSeF] Checking tokens for %s", self.ksef_operation)
				
				# Użyj istniejącej metody
				is_valid, needs_refresh, error_msg = self._check_tokens_validity()
				_logger.debug("[KSeF] Token status: valid=%s, needs_refresh=%s, msg=%s", is_valid, needs_refresh, error_msg)
				
				# Jeśli tokeny nieważne → wykonaj auth
				if not is_valid:
					_logger.warning("[KSeF] Tokens invalid (%s), running auth before %s", error_msg, self.ksef_operation)
					
					# Zapamiętaj oryginalną operację
					original_operation = self.ksef_operation
					
					try:
						# Tymczasowo ustaw auth
						self.ksef_operation = 'auth'
						
						# Wykonaj auth (używając istniejącej logiki)
						if self._should_use_python(provider):
							auth_result = self._execute_ksef_python_operation(provider)
						else:
							auth_result = self._execute_ksef_java_operation(provider)
						
						# Sprawdź wynik auth
						if not auth_result.get('success'):
							self.ksef_operation = original_operation
							self._handle_ksef_error(f"Auth failed before {original_operation}: {auth_result.get('error')}")
							return False
						
						self._save_tokens_from_auth_result(auth_result)
						_logger.info("[KSeF] Auth successful, saved new tokens")
						
					finally:
						# ZAWSZE przywróć oryginalną operację (nawet jeśli auth się nie udało)
						self.ksef_operation = original_operation
						self.env.cr.commit()  # Commit zmiany operacji

			# 3. Call appropriate implementation
			if self._should_use_python(provider):
				result = self._execute_ksef_python_operation(provider)  # Python
			else:
				result = self._execute_ksef_operation(provider)			# Java

			# 4. Obsłuż wynik
			if result.get('success'):
				self._handle_ksef_success(result)
			else:
				self._handle_ksef_error(result.get('error', 'Unknown error'))
			
			# 5. Odblokuj rekord
			self.write({'is_processing': False})
			self.env.cr.commit()
			
			return True
			
		except KsefLimitException as e:
			# Limit API KSeF (#33): odłożenie do terminu z Retry-After, bez błędu i bez licznika prób
			self._odloz(e.do, str(e))
			self.env.cr.commit()
			return False
		except Exception as e:
			log_error(_logger, "[KSeF] Error in step processing for log %s: %s", self.id, e)
			
			# W razie błędu - odblokuj i zaplanuj retry
			self.write({
				'is_processing': False,
				'ksef_status': 'failed',
				'ksef_next_execution': fields.Datetime.now() + timedelta(minutes=5),
				'provider_message': f"Processing error: {str(e)}",
			})
			self.env.cr.commit()
			return False
	
	# NEW
	def _execute_ksef_java_operation(self, provider):
		"""
		Wywołuje operację Java dla bieżącego ksef_operation.
		"""
		_logger.debug("[KSeF] Starting Java operation '%s' for log %s", self.ksef_operation, self.id)
		
		# Pobierz konfigurację KSeF
		ksef_config = provider._get_ksef_config()
		if not ksef_config:
			return {
				'success': False,
				'error': "KSeF configuration not found",
				'duration_ms': 0,
			}
		
		# Mapowanie operacji KSeF na pliki JAR
		jar_mapping = {
			'auth': 'ksef-auth.jar',
			'open_session': 'ksef-open-session.jar',
			'send_invoice': 'ksef-send-invoice.jar',
			'close_session': 'ksef-close-session.jar',
			'check_status': 'ksef-check-status.jar',
			'download_upo': 'ksef-download-upo.jar',
			'import_list': 'ksef-get-received-invoices.jar',
			'import_invoice': 'ksef-get-received-invoices.jar', 
			'import_invoices': 'ksef-get-received-invoices.jar',
		}
		
		operation = self.ksef_operation
		jar_file = jar_mapping.get(operation)
		
		if not jar_file:
			return {
				'success': False,
				'error': f"Unknown KSeF operation: {operation}",
				'duration_ms': 0,
			}

		# Zbuduj pełną ścieżkę do JAR-a (wspólny JAR z modułu dodatkowego albo JAR operacji z katalogu)
		jar_path = ksef_config._ksef_java_plik(jar_file)
		if not jar_path or not os.path.exists(jar_path):
			return {
				'success': False,
				'error': f"JAR file not found: {jar_file} at {jar_path}",
				'duration_ms': 0,
			}

		# Przygotuj dane wejściowe dla Java (POPRAWIONA METODA)
		input_data = self._prepare_java_input(ksef_config)
		
		# Zapisz request (do debugowania)
		self.store_java_request(safe_json(input_data, indent=2))
		
		# DEBUG: Loguj input przed wysłaniem
		_logger.debug("[KSeF] Sending input to Java JAR: %s", operation)
		_logger.debug("[KSeF] Input preview: %s", safe_json(input_data, limit=500))
		
		# Wywołaj Javę
		start_time = time.time()
		try:
			result = ksef_config._call_java_jar(jar_path, input_data, operacja_jar=jar_file)
			duration_ms = int((time.time() - start_time) * 1000)
			
			# Dodaj duration do wyniku
			result['duration_ms'] = duration_ms
			
			_logger.debug("[KSeF] Java call completed in %sms, success: %s", duration_ms, result.get('success', False))
			
			# Zapisz odpowiedź
			response_str = json.dumps(result, indent=2, ensure_ascii=False)
			self.store_java_response(response_str)
			
			# Parsuj kontekst
			self.parse_java_response_to_context()
			
			# Zapisz czas wykonania
			self.write({'duration_ms': duration_ms})
			
			# Dodatkowe logowanie dla debugowania
			if result.get('success'):
				_logger.debug("[KSeF] Java operation '%s' succeeded", operation)
			else:
				_logger.error("[KSeF] Java operation '%s' failed: %s", operation, result.get('error', 'Unknown error'))
			
			return result
			
		except subprocess.TimeoutExpired:
			duration_ms = int((time.time() - start_time) * 1000)
			error_msg = f"Java process timeout after {duration_ms}ms"
			
			log_error(_logger, "[KSeF] Java timeout for log %s, operation: %s", self.id, operation)
			
			return {
				'success': False,
				'error': error_msg,
				'duration_ms': duration_ms,
			}
			
		except Exception as e:
			duration_ms = int((time.time() - start_time) * 1000)
			error_msg = f"Java execution failed: {str(e)}"
			
			_logger.error("[KSeF] Java error for log %s, operation: %s: %s", self.id, operation, e, exc_info=True)
			
			return {
				'success': False,
				'error': error_msg,
				'duration_ms': duration_ms,
			}


	# ============================================
	# METODA _execute_ksef_python_operation (ZMIENIONA)
	# ============================================
	def _execute_ksef_python_operation(self, provider):
		"""
		Wywołuje operację KSeF w Python (analogicznie do Java JAR).
		Struktura IDENTYCZNA jak _execute_ksef_java_operation.
		"""
		_logger.debug("[KSeF] Starting Python operation '%s' for log %s", self.ksef_operation, self.id)
		
		# 1. Pobierz konfigurację KSeF
		ksef_config = provider._get_ksef_config()
		if not ksef_config:
			return {
				'success': False,
				'error': "KSeF configuration not found",
				'duration_ms': 0,
			}
		
		# 2. Mapowanie operacji KSeF na funkcje Python (analogicznie do JAR mapping)
		python_operation_mapping = {
			'download_upo': '_execute_python_download_upo',
			'restore_invoice': '_execute_python_restore_invoice',
		}
	
		operation = self.ksef_operation
		python_method_name = python_operation_mapping.get(operation)
		
		if not python_method_name:
			return {
				'success': False,
				'error': f"Unsupported Python operation: {operation}",
				'duration_ms': 0,
			}
		
		# 3. Przygotuj dane wejściowe dla Python (POPRAWIONA METODA)
		input_data = self._prepare_python_input(ksef_config)
		
		# Zapisz request (do debugowania) - IDENTYCZNIE jak Java
		self.store_java_request(safe_json(input_data, indent=2))
		
		# DEBUG: Loguj input przed wysłaniem
		_logger.debug("[KSeF] Sending input to Python operation: %s", operation)
		_logger.debug("[KSeF] Input preview: %s", safe_json(input_data, limit=500))
		
		# 4. Wywołaj Python metodę (analogicznie do Java)
		start_time = time.time()
		try:
			# Użyj dynamicznego wywołania metody
			python_method = getattr(self, python_method_name)
			result = python_method(ksef_config, input_data)  # <--- ZMIANA: dodano input_data
			duration_ms = int((time.time() - start_time) * 1000)
			
			# Dodaj duration do wyniku
			result['duration_ms'] = duration_ms
			
			_logger.debug("[KSeF] Python call completed in %sms, success: %s", duration_ms, result.get('success', False))
			
			# Zapisz odpowiedź IDENTYCZNIE jak Java
			try:
				response_str = json.dumps(result, indent=2, ensure_ascii=False)
			except Exception as e:
				_logger.warning("[KSeF] JSON serialization failed: %s, storing as string\n%s", e, mask_secrets(result))
				response_str = str(result)
			self.store_java_response(response_str)
			
			# Parsuj kontekst IDENTYCZNIE jak Java
			self.parse_java_response_to_context()
			
			# Zapisz czas wykonania
			self.write({'duration_ms': duration_ms})
			
			# Dodatkowe logowanie dla debugowania
			if result.get('success'):
				_logger.debug("[KSeF] Python operation '%s' succeeded", operation)
			else:
				_logger.error("[KSeF] Python operation '%s' failed: %s", operation, result.get('error', 'Unknown error'))
			
			return result
			
		except Exception as e:
			duration_ms = int((time.time() - start_time) * 1000)
			error_msg = f"Python execution failed: {str(e)}"
			
			_logger.error("[KSeF] Python error for log %s, operation: %s: %s", self.id, operation, e, exc_info=True)
			
			return {
				'success': False,
				'error': error_msg,
				'duration_ms': duration_ms,
			}


	# ============================================
	# METODA _execute_python_restore_invoice
	# ============================================
	def _execute_python_restore_invoice(self, ksef_config, input_data):
		"""
		Python implementation: odtwarza fakturę z XML w Odoo.
		Struktura IDENTYCZNA jak _execute_python_download_upo.
		"""
		try:
			# 1. Wywołaj istniejącą metodę odtwarzania
			invoice = self.action_restore_ksef_invoice()
			invoice.ksef_process_state = 'imported'
			
			# 2. Przygotuj strukturę wyniku (identyczną do innych operacji Python)
			return {
				'success': True,
				'data': {
					'move_id': invoice.id,
					'move_created': True,  # Zawsze True dla action_restore_ksef_invoice
					'move_updated': False,
					'ksef_number': self.ksef_invoice_number,
					'invoice_number': invoice.name,
					'invoice_date': invoice.invoice_date.isoformat() if invoice.invoice_date else False,
					'move_type': invoice.move_type,
					'state': invoice.state,
				},
				'context': {
					'operation': 'restore_invoice',
					'timestamp': fields.Datetime.now().isoformat(),
					'invoice_restored': True,
					'move_id': invoice.id,
				}
			}
			
		except ValidationError as e:
			# Obsługa błędów walidacji
			return {
				'success': False,
				'error': str(e),
				'data': {
					'restored': False,
					'error_type': 'validation_error',
				}
			}
		except Exception as e:
			# Obsługa innych błędów
			return {
				'success': False,
				'error': str(e),
				'data': {
					'restored': False,
					'error_type': 'unexpected_error',
				}
			}


	def _execute_python_download_upo(self, ksef_config, input_data):
		"""
		Python implementation: pobiera UPO XML, parsuje, zapisuje załącznik,
		aktualizuje account.move z NumerKSeFDokumentu.
		AKCEPTOWANE input_data zgodne z _prepare_python_input.
		"""
		import xml.etree.ElementTree as ET
		from io import BytesIO
		
		_logger.debug("[KSeF] Starting download_upo execution")
		
		try:
			# 1. Pobierz dane z input_data (z _prepare_python_input)
			upo_context = input_data.get('context', {}).get('upo', {})
			
			download_url = upo_context.get('url')
			upo_reference = upo_context.get('referenceNumber')
			
			if not download_url:
				raise ValueError("Missing download URL in input data")
			
			_logger.debug("[KSeF] Downloading UPO from: %s...", download_url[:100])
			
			# 2. Pobierz XML
			response = requests.get(
				download_url,
				timeout=30,
				headers={
					'User-Agent': 'Odoo KSeF Integration/1.0',
					'Accept': 'application/xml'
				}
			)
			
			response.raise_for_status()
			xml_content = response.content
			_logger.debug("[KSeF] UPO downloaded: %s bytes", len(xml_content))
			
			# 3. Parsuj XML żeby wyciągnąć NumerKSeFDokumentu
			numer_ksef = None
			try:
				# XML może mieć namespace
				root = ET.fromstring(xml_content)
				
				# NumerKSeFDokumentu po nazwie elementu - niezależnie od przestrzeni nazw (wersji) UPO
				for elem in root.iter():
					if elem.tag.endswith('NumerKSeFDokumentu'):
						numer_ksef = elem.text
						break
				
				# Awaryjnie: szukaj po tekście w całym XML
				if not numer_ksef:
					xml_text = xml_content.decode('utf-8', errors='ignore')
					import re
					match = re.search(r'<NumerKSeFDokumentu[^>]*>([^<]+)</NumerKSeFDokumentu>', xml_text)
					if match:
						numer_ksef = match.group(1)
				
				_logger.debug("[KSeF] Parsed UPO XML, NumerKSeFDokumentu: %s", numer_ksef)
				
			except Exception as e:
				_logger.warning("[KSeF] Error parsing UPO XML: %s", e)
				numer_ksef = None
			
			# 4. Zapisz jako załącznik do account.move
			if self.document_model != 'account.move':
				raise ValueError(f"download_upo only for account.move, not {self.document_model}")
			
			record = self.env[self.document_model].browse(self.document_id)
			if not record.exists():
				raise ValueError(f"Document {self.document_id} not found")
			
			# Utwórz załącznik
			attachment = self.env['ir.attachment'].with_company(self.company_id).create({
				'company_id': self.company_id.id,
				'name': f"UPO_{upo_reference or 'unknown'}.xml",
				'raw': xml_content,
				'res_model': self.document_model,
				'res_id': self.document_id,
				'type': 'binary',
				'mimetype': 'application/xml',
			})
			
			_logger.debug("[KSeF] Created attachment: %s", attachment.id)
			
			# 5. Aktualizuj account.move z NumerKSeFDokumentu
			invoice_updated = False
			if numer_ksef and hasattr(record, 'ksef_number'):
				record.write({
					'ksef_number': numer_ksef,
					'ksef_sent_date': fields.Datetime.now(),
				})
				invoice_updated = True
				_logger.info("[KSeF] Updated account.move %s: ksef_number=%s", record.id, numer_ksef)
			
			# 6. Przygotuj wynik (analogiczny do Java)
			return {
				'success': True,
				'data': {
					'upo_reference': upo_reference,
					'content_size': len(xml_content),
					'numer_ksef_dokumentu': numer_ksef,
					'attachment_id': attachment.id,
					'invoice_updated': invoice_updated,
					'invoice_id': record.id,
				},
				'context': {
					'operation': 'download_upo',
					'timestamp': fields.Datetime.now().isoformat(),
					'upo_downloaded': True,
					'numer_ksef': numer_ksef,
				}
			}
			
		except requests.exceptions.RequestException as e:
			log_error(_logger, "[KSeF] HTTP request failed: %s", e)
			raise ValueError(f"HTTP request failed: {e}")
		except Exception as e:
			_logger.error("[KSeF] Unexpected error in download_upo: %s", e, exc_info=True)
			raise

	# inteligentnie buduje context dla każdej operacji
	def _prepare_java_input(self, ksef_config):
		"""
		Przygotowuje JSON input dla Java JAR w poprawnym formacie dla każdej operacji.
		
		Struktury:
		- auth: config + credentials
		- open_session: runtime + context + tokens (z output auth)
		- send_invoice: runtime + context + tokens + params (invoice_xml)
		- check_status/download_upo/close_session: runtime + context + tokens + params
		- import_list: runtime + context + tokens + params
		- import_invoice: runtime + context + tokens + params
		- import_invoices: runtime + context + tokens + params
		"""
		
		# ============================================
		# 1. OPERACJA AUTH - struktura z config/credentials
		# ============================================
		if self.ksef_operation == 'auth':
			# BUDUJ CONFIG
			config = {
				"operation": "auth",
				"environment": ksef_config.environment,
				"auth_type": ksef_config.auth_type,
				"base_url": ksef_config.base_url,
			}
			
			# BUDUJ CREDENTIALS
			credentials = {}
			
			if ksef_config.auth_type == 'certificate':
				if ksef_config.auth_keystore_p12 and ksef_config.auth_keystore_p12.raw:
					data = ksef_config.auth_keystore_p12.raw.to_base64()
					
					if isinstance(data, bytes):
						data = data.decode('ascii')
					
					if data.startswith('TUlJ'):  # "TUlJ" to base64("MII")
						data = base64.b64decode(data).decode('ascii')
						_logger.warning("[KSeF] Auth cert was double-base64, decoded")
					
					credentials['auth_certificate'] = data
					credentials['auth_password'] = ksef_config.auth_keystore_password or ""
					credentials['auth_alias'] = "ksef-auth"

				if ksef_config.sign_keystore_p12 and ksef_config.sign_keystore_p12.raw:
					data = ksef_config.sign_keystore_p12.raw.to_base64()
					
					if isinstance(data, bytes):
						data = data.decode('ascii')
					
					if data.startswith('TUlJ'):
						data = base64.b64decode(data).decode('ascii')
					
					credentials['sign_certificate'] = data
					credentials['sign_password'] = ksef_config.sign_keystore_password or ""
					credentials['sign_alias'] = "ksef-sign"

				if ksef_config.mf_certificate_pem:
					credentials['mf_public_key'] = ksef_config.mf_certificate_pem

				# ✅ KLUCZOWE: NIP jest WYMAGANY dla komunikacji KSeF
				if not ksef_config.company_nip:
					raise ValidationError(
						f"Brak NIP firmy w konfiguracji KSeF! "
						f"NIP jest wymagany do autoryzacji z KSeF. "
						f"Sprawdź konfigurację providera lub VAT firmy."
					)
				
				# ✅ NIP musi mieć 10 cyfr
				nip = ksef_config.company_nip.strip()
				if len(nip) != 10 or not nip.isdigit():
					raise ValidationError(
						f"Nieprawidłowy NIP firmy: '{ksef_config.company_nip}'. "
						f"NIP musi składać się z 10 cyfr."
					)
				
				credentials['nip'] = nip
				_logger.debug("[KSeF] Using NIP: %s", nip)

					
			
			# Struktura dla auth
			return {
				"config": config,
				"credentials": credentials,
				"context": None,
				"params": None
			}

		# ============================================
		# 2. OPERACJA OPEN_SESSION - struktura z runtime/context/tokens
		# ============================================
		elif self.ksef_operation == 'open_session':
			if not self.payload_context:
				raise ValueError("Missing auth context")
			
			payload_ctx = json.loads(self.payload_context)
			
			# WALIDACJA - czy mamy wymagane pola
			runtime = payload_ctx.get('runtime', {})
			if not runtime.get('baseUrl'):
				runtime['baseUrl'] = ksef_config.base_url
				#raise ValueError("Java JAR auth didn't return baseUrl in runtime")
			
			if not payload_ctx.get('tokens', {}).get('accessToken'):
				raise ValueError("Java JAR auth didn't return accessToken")
			
			return {
				"runtime": runtime,
				"context": payload_ctx.get('context', {}),
				"tokens": payload_ctx.get('tokens', {})
			}
		
		# ============================================
		# 3. OPERACJA SEND_INVOICE
		# ============================================
		elif self.ksef_operation == 'send_invoice':
			# Pobierz session_runtime (to jest output z open_session zapisany w bazie)
			if not self.session_runtime:
				raise ValueError("Missing session runtime for send_invoice")
			
			session_ctx = json.loads(self.session_runtime)
			
			# DEBUG: Sprawdź co mamy w session_ctx
			_logger.debug("[KSeF] Session runtime keys: %s", list(session_ctx.keys()))
			
			# KLUCZOWA POPRAWKA: Usuń nested context jeśli zawiera tylko nip
			if 'context' in session_ctx:
				nested_context = session_ctx['context']
				# Sprawdź czy to tylko {"nip": "..."}
				if isinstance(nested_context, dict) and len(nested_context) == 1 and 'nip' in nested_context:
					_logger.debug("[KSeF] Removing nested context with only nip: %s", nested_context)
					del session_ctx['context']
				else:
					_logger.debug("[KSeF] Nested context has unexpected structure: %s", nested_context)
			
			# Reszta kodu bez zmian...
			config = {
				"environment": ksef_config.environment,
				"company_nip": ksef_config.company_nip,
				"auth_type": ksef_config.auth_type,
				"base_url": ksef_config.base_url,
			}
			
			invoice_xml_base64 = self.file_data.to_base64()
			
			input_data = {
				"operation": "send_invoice",
				"config": config,
				"context": session_ctx,  # ← TERAZ BEZ KLUCZA "context"
				"params": {
					"invoice_xml_base64": invoice_xml_base64,
					"file_name": self.file_name or "invoice.xml"
				}
			}
			
			return input_data

		# ============================================
		# 4. OPERACJA CHECK_STATUS
		# ============================================
		elif self.ksef_operation == 'check_status':
			"""
			Przygotowuje input dla check-status.jar.
			Struktura: context.tokens (bez dodatkowego zagnieżdżenia!)
			"""
			
			# ------------------------------------------------------------
			# 1. WYMAGANE DANE - bez if-ów, tylko walidacja
			# ------------------------------------------------------------
			
			# session_runtime jest WYMAGANY dla check_status
			if not self.session_runtime:
				raise ValueError("Missing session_runtime for check_status")
			
			# reference_number jest WYMAGANY
			if not self.ksef_reference_number and not self.external_id:
				raise ValueError("Missing reference number for check_status")
			
			# ------------------------------------------------------------
			# 2. PARSOWANIE - proste, bez if-ów
			# ------------------------------------------------------------
			
			session_ctx = json.loads(self.session_runtime)
			
			# ------------------------------------------------------------
			# 3. BUDOWANIE CONTEXT - użyj tego co jest
			# ------------------------------------------------------------
			
			# Tokeny - użyj z session_ctx lub z payload_context (najświeższe)
			tokens = {}
			
			# Najpierw sprawdź payload_context (mogą być nowsze tokeny z auth)
			if self.payload_context:
				payload_ctx = json.loads(self.payload_context)
				tokens = payload_ctx.get('tokens', {})
			
			# Jeśli nie ma w payload_context, użyj z session_ctx
			if not tokens and 'tokens' in session_ctx:
				tokens = session_ctx['tokens']
			
			# Buduj context z WYMAGANYMI polami
			context = {
				'tokens': tokens,  # WYMAGANE - nawet jeśli puste
				'runtime': session_ctx.get('runtime', {}),
				'session': session_ctx.get('session', {}),
			}
			
			# Dodaj opcjonalne pola jeśli istnieją
			if 'context' in session_ctx and isinstance(session_ctx['context'], dict):
				if 'nip' in session_ctx['context']:
					context['nip'] = session_ctx['context']['nip']
			
			if 'encryptionDebug' in session_ctx:
				context['encryptionDebug'] = session_ctx['encryptionDebug']
			
			# ------------------------------------------------------------
			# 4. PARAMS - WYMAGANY reference_number
			# ------------------------------------------------------------
			
			# Priority: ksef_reference_number > external_id
			reference_number = self.ksef_reference_number or self.external_id
			
			params = {
				'reference_number': reference_number
			}
			
			# ------------------------------------------------------------
			# 5. CREDENTIALS - tylko jeśli auth_type = certificate
			# ------------------------------------------------------------
			
			credentials = {}
			
			if ksef_config.auth_type == 'certificate':
				# AUTH certificate - WYMAGANY dla certificate auth
				if not ksef_config.auth_keystore_p12 or not ksef_config.auth_keystore_p12.raw:
					raise ValueError("Missing auth certificate for certificate auth")
				
				auth_data = ksef_config.auth_keystore_p12.raw.to_base64().encode()
				
				# Konwersja bytes → base64 string
				if isinstance(auth_data, bytes):
					auth_data = base64.b64encode(auth_data).decode('ascii')
				
				# Sprawdź czy to już base64 (po prostu użyj)
				credentials['auth_certificate'] = auth_data
				credentials['auth_password'] = ksef_config.auth_keystore_password or ""
				credentials['auth_alias'] = "ksef-auth"
				
				# SIGN certificate - opcjonalny, przekazywany, ale klient Java go nie odczytuje
				if ksef_config.sign_keystore_p12 and ksef_config.sign_keystore_p12.raw:
					sign_data = ksef_config.sign_keystore_p12.raw.to_base64().encode()
					
					if isinstance(sign_data, bytes):
						sign_data = base64.b64encode(sign_data).decode('ascii')
					
					credentials['sign_certificate'] = sign_data
					credentials['sign_password'] = ksef_config.sign_keystore_password or ""
					credentials['sign_alias'] = "ksef-sign"
				
				# NIP - WYMAGANY
				if ksef_config.company_nip:
					credentials['nip'] = ksef_config.company_nip
				else:
					raise ValueError("Missing company NIP for certificate auth")
			
			# ------------------------------------------------------------
			# 6. FINALNA STRUKTURA - WYMAGANE pola
			# ------------------------------------------------------------
			
			input_data = {
				"operation": "check_status",
				"config": {
					"environment": ksef_config.environment,
					"auth_type": ksef_config.auth_type,
					"company_nip": ksef_config.company_nip,
					"base_url": ksef_config.base_url,
				},
				"context": context,	  # BEZ dodatkowego zagnieżdżenia!
				"params": params,
			}
			
			# Dodaj credentials tylko jeśli istnieją
			if credentials:
				input_data["credentials"] = credentials
			
			# ------------------------------------------------------------
			# 7. LOGGING - tylko istotne informacje
			# ------------------------------------------------------------
			
			_logger.debug("[KSeF] Prepared check_status input:")
			_logger.debug("- Reference: %s", reference_number)
			_logger.debug("- Tokens: %s", 'Present' if tokens else 'Missing')
			_logger.debug("- Credentials: %s", 'Added' if credentials else 'Not needed')
			
			if tokens and 'accessTokenValidUntil' in tokens:
				_logger.debug("- Token expiry: %s", tokens['accessTokenValidUntil'])
			
			return input_data


		# ============================================
		# 5. OPERACJA CLOSE_SESSION
		# ============================================
		elif self.ksef_operation == 'close_session':
			"""
			Przygotowuje input dla close-session.jar.
			Wersja zaktualizowana zgodnie z nowym JAR-em.
			"""
			# 1. WYMAGANE DANE
			if not self.session_runtime:
				raise ValueError("Missing session_runtime for close_session")
			
			if not self.ksef_reference_number and not self.external_id:
				raise ValueError("Missing reference number for close_session")
			
			# 2. PARSOWANIE session_runtime
			try:
				session_ctx = json.loads(self.session_runtime)
			except json.JSONDecodeError as e:
				raise ValueError(f"Invalid JSON in session_runtime: {e}")
			
			# 3. BUDOWANIE CONTEXT
			# Pobierz tokeny z różnych możliwych źródeł
			tokens = {}
			
			# Najpierw z payload_context (najświeższe)
			if self.payload_context:
				payload_ctx = json.loads(self.payload_context)
				tokens = payload_ctx.get('tokens', {})
			
			# Jeśli nie ma, spróbuj z session_ctx
			if not tokens and 'tokens' in session_ctx:
				tokens = session_ctx['tokens']
			
			# 4. BUDOWANIE INPUT DATA - KLUCZOWA ZMIANA!
			reference_number = self.ksef_reference_number or self.external_id
			
			# Struktura wejściowa dla nowego JAR-a
			input_data = {
				"runtime": {
					"baseUrl": ksef_config.base_url,  # <-- DODAJ TUTAJ base_url z konfiguracji
				},
				"context": session_ctx.get('context', {}),
				"session": session_ctx.get('session', {}),
				"tokens": tokens,
			}
			
			# Jeśli w session_ctx już jest runtime, uaktualnij go
			if 'runtime' in session_ctx:
				input_data['runtime'].update(session_ctx['runtime'])
			
			# Dodaj reference_number jeśli nie ma w session
			if 'session' not in input_data or not input_data['session'].get('referenceNumber'):
				input_data['session'] = input_data.get('session', {})
				input_data['session']['referenceNumber'] = reference_number
			
			# DEBUG: Loguj strukturę
			_logger.debug("[KSeF] Prepared close_session input:")
			_logger.debug("- Base URL: %s", ksef_config.base_url)
			_logger.debug("- Reference: %s", reference_number)
			_logger.debug("- Token present: %s", 'Yes' if tokens else 'No')
			
			return input_data


		#
		#
		#############################################################################################################
		elif self.ksef_operation in ['download_upo']:
			# Pobierz dane sesji z session_runtime
			if not self.session_runtime:
				raise ValueError(f"Missing session runtime for {self.ksef_operation}. Run open_session first.")
			
			try:
				session_ctx = json.loads(self.session_runtime)
				
				# DEBUG: Sprawdź strukturę session
				_logger.debug("[KSeF] Session runtime keys: %s", list(session_ctx.keys()))
				
				# Podstawowa struktura
				input_data = {
					"runtime": session_ctx.get('runtime', {}),
					"context": session_ctx.get('context', {}),
					"tokens": session_ctx.get('tokens', {}),
				}
				
				# Dodaj specyficzne parametry dla każdej operacji
				params = {}
				
				if self.ksef_operation == 'send_invoice' and self.file_data:
					try:
						invoice_xml = self.file_data.decode('utf-8')
						params['invoice_xml'] = invoice_xml
						_logger.debug("[KSeF] Prepared invoice XML, length: %s chars", len(invoice_xml))
					except Exception as e:
						raise ValueError(f"Error decoding invoice XML: {e}")
				
				elif self.ksef_operation in ['check_status', 'download_upo']:
					# Użyj reference_number z logu lub z session
					ref = self.ksef_reference_number or self.external_id
					if ref:
						params['reference_number'] = ref
					elif session_ctx.get('session') and session_ctx['session'].get('referenceNumber'):
						params['reference_number'] = session_ctx['session']['referenceNumber']
					else:
						_logger.warning("[KSeF] No reference number found for %s", self.ksef_operation)
				
				elif self.ksef_operation == 'import_invoices':
					# Parametry dla importu faktur (data range, etc.)
					# Można dodać później
					pass
				
				# Dodaj params jeśli są
				if params:
					input_data["params"] = params
				
				return input_data
				
			except json.JSONDecodeError as e:
				raise ValueError(f"Invalid JSON in session_runtime: {e}")
			except Exception as e:
				raise ValueError(f"Error preparing {self.ksef_operation} input: {e}")


		# ============================================
		# 6. INPUT DLA RÓŻNYCH OPERACJI IMPORTU
		# ============================================
		elif self.ksef_operation in ['import_list', 'import_invoice', 'import_invoices']:
			# 1. Pobierz dane z payload_context (tokeny z auth)
			if not self.payload_context:
				raise ValueError(f"Missing auth context for {self.ksef_operation}")
			
			payload_ctx = json.loads(self.payload_context)
			
			# 2. Podstawowa struktura
			input_data = {
				"operation": "import_invoices",  # Java oczekuje TYLKO "import_invoices"
				"config": {
					"environment": ksef_config.environment,
					"auth_type": ksef_config.auth_type,
					"company_nip": ksef_config.company_nip,
					"base_url": ksef_config.base_url,
				},
				"context": payload_ctx,  # musi zawierać tokens
				"params": {}
			}
			
			# 3. DODAJ SPECYFICZNE PARAMETRY DLA KAŻDEJ OPERACJI
			
			# a) import_list - TYLKO lista (bez pobierania)
			if self.ksef_operation == 'import_list':
				input_data["params"] = {
					"days_back": self.ksef_import_days_back or 60,
					"page_size": self.ksef_import_page_size or 50,
					"download_all": False,  # NIE pobieraj faktur
				}
			
			# b) import_invoice - POJEDYNCZA faktura po ksef_number
			elif self.ksef_operation == 'import_invoice':
				if not self.ksef_invoice_number:
					raise ValueError("Missing ksef_invoice_number for import_invoice")
				
				# Java oczekuje operation: "import_invoices" ale z params.ksef_number
				input_data = {
					"operation": "import_invoices",
					"config": {
						"environment": ksef_config.environment,
						"auth_type": ksef_config.auth_type,
						"company_nip": ksef_config.company_nip,
						"base_url": ksef_config.base_url,
					},
					"context": payload_ctx,
					"params": {
						"ksef_number": self.ksef_invoice_number,  # <-- POJEDYNCZA FAKTURA
						#"download_dir": self.ksef_download_dir or "/tmp/ksef_invoices",
					}
				}

			# c) import_invoices - LISTA + pobranie (combo)
			elif self.ksef_operation == 'import_invoices':
				input_data["params"] = {
					"days_back": self.ksef_import_days_back or 60,
					"page_size": self.ksef_import_page_size or 50,
					"download_all": self.ksef_download_all or False,
					#"download_dir": self.ksef_download_dir or "/tmp/ksef_invoices",
				}
			
			return input_data
		
		# ============================================
		# 7. OPERACJE NIEZNANE
		# ============================================
		else:
			raise ValueError(f"Unsupported KSeF operation: {self.ksef_operation}")

	# ============================================
	# METODY DO OBSŁUGI RETRY I DELAY
	# ============================================
	
	def _calculate_retry_delay(self):
		"""
		Oblicza opóźnienie przed ponowną próbą (exponential backoff).
		
		Returns:
			int: Opóźnienie w minutach
		"""
		if self.ksef_operation == 'check_status':
			# 2, 5, 10, 15, 30, 60 minut...
			delays = [2, 5, 10, 15, 30, 60]
			retry_idx = min(self.ksef_retry_count - 1, len(delays) - 1)
			return delays[max(retry_idx, 0)]

		# Dla innych operacji: exponential backoff
		delay = 5 * (2 ** (self.ksef_retry_count - 1))
		return min(delay, 120)  # Max 2 godziny
	
	# zarządzanie sekwencją
	def _determine_next_ksef_operations(self, result):
		"""
		Określa następne operacje na podstawie wyniku - ULEPSZONA WERSJA.
		"""
		# Domyślna sekwencja dla export
		if self.direction == 'export':
			sequence = ['auth', 'open_session', 'send_invoice', 'close_session']
			
			# Dodaj check_status i download_upo jeśli włączone
			if self.provider_id and hasattr(self.provider_id, '_get_ksef_config'):
				ksef_config = self.provider_id._get_ksef_config()
				if ksef_config and ksef_config.auto_check_status:
					sequence.extend(['check_status', 'download_upo'])
			
			sequence.append('completed')
			
		elif self.direction == 'import':
			# DEBUG - bardziej szczegółowe
			_logger.debug("[KSeF] Import flow for operation: %s", self.ksef_operation)
			
			if self.ksef_operation == 'auth':
				# Dla auth zawsze idź do import_invoice jeśli mamy numer faktury
				if self.ksef_invoice_number:
					sequence = ['auth', 'import_invoice', 'completed']
					_logger.debug("[KSeF] Auth with invoice %s → import_invoice", self.ksef_invoice_number)
				else:
					sequence = ['auth', 'import_list', 'completed']
					_logger.debug("[KSeF] Auth without invoice → import_list")
			
			elif self.ksef_operation == 'import_list':
				sequence = ['import_list', 'completed']
				_logger.debug("[KSeF] import_list → completed")
			
			elif self.ksef_operation == 'import_invoice':
				sequence = ['import_invoice', 'completed']
				_logger.debug("[KSeF] import_invoice → completed")
			
			elif self.ksef_operation == 'import_invoices':
				sequence = ['import_invoices', 'completed']
				_logger.debug("[KSeF] import_invoices → completed")
			
			else:
				_logger.error("[KSeF] Unknown import operation: %s", self.ksef_operation)
				sequence = []
		
		# DEBUG: Zapisz sekwencję
		_logger.debug("[KSeF] Sequence for %s: %s", self.direction, sequence)
		_logger.debug("[KSeF] Current operation: %s", self.ksef_operation)
		
		# Znajdź bieżącą operację w sekwencji
		try:
			current_idx = sequence.index(self.ksef_operation)
			_logger.debug("[KSeF] Current index in sequence: %s", current_idx)
			
			if current_idx + 1 < len(sequence):
				next_op = sequence[current_idx + 1]
			else:
				next_op = 'completed'
				
			# Określ następną po następnej
			if next_op == 'completed':
				after_next = 'none'
			else:
				try:
					next_idx = sequence.index(next_op)
					if next_idx + 1 < len(sequence):
						after_next = sequence[next_idx + 1]
					else:
						after_next = 'completed'
				except ValueError:
					after_next = 'none'
					
		except ValueError:
			# Bieżąca operacja nie jest w sekwencji
			_logger.warning("[KSeF] Operation %s not in sequence %s", self.ksef_operation, sequence)
			next_op = 'failed'
			after_next = 'none'
		
		# Określ czas następnego wykonania
		next_execution = fields.Datetime.now()
		
		# Specyficzne opóźnienia dla operacji
		if next_op == 'check_status':
			# 2 minuty po zamknięciu sesji
			delay_minutes = 2
			if self.provider_id and hasattr(self.provider_id, '_get_ksef_config'):
				ksef_config = self.provider_id._get_ksef_config()
				if ksef_config:
					delay_minutes = ksef_config.status_check_delay
			next_execution = fields.Datetime.now() + timedelta(minutes=delay_minutes)
		
		elif next_op == 'download_upo':
			# Natychmiast po check_status
			next_execution = fields.Datetime.now()
		
		elif next_op == 'close_session':
			# 1 minuta po wysłaniu
			next_execution = fields.Datetime.now() + timedelta(minutes=1)
		
		_logger.debug("[KSeF] Next operations: current=%s, after=%s, exec=%s", next_op, after_next, next_execution)
		
		return {
			'current': next_op,
			'next': after_next,
			'next_execution': next_execution,
		}

	#	
	def _add_to_history(self, status, result):
		"""
		Dodaje wpis do historii KSeF.
		
		Args:
			status (str): 'success' lub 'failed'
			result (dict): Wynik operacji
			
		Returns:
			list: Zaktualizowana historia
		"""
		history_entry = {
			'operation': self.ksef_operation,
			'status': status,
			'timestamp': datetime.now().isoformat(),
			'duration_ms': result.get('duration_ms', 0),
			'retry_count': self.ksef_retry_count,
		}
		
		# Dodaj dodatkowe informacje w zależności od statusu
		if status == 'success':
			if 'referenceNumber' in result.get('data', {}):
				history_entry['reference_number'] = result['data']['referenceNumber']
			if 'invoiceNumber' in result.get('data', {}):
				history_entry['invoice_number'] = result['data']['invoiceNumber']
		else:
			history_entry['error'] = result.get('error', 'Unknown error')[:500]
		
		current_history = self.ksef_history or []
		current_history.append(history_entry)
		
		# Ogranicz historię do ostatnich 50 wpisów
		if len(current_history) > 50:
			current_history = current_history[-50:]
		
		return current_history

	# zapisuje tokeny i context dla następnych operacji
	# Numer KSeF: NIP-RRRRMMDD-12 znaków hex-2 znaki hex
	_KSEF_NUMER_RE = re.compile(r"\b\d{10}-\d{8}-[0-9A-F]{12}-[0-9A-F]{2}\b")

	def _ksef_faktura_dokumentu(self):
		"""Faktura (account.move) powiązana z logiem albo pusty rekord."""
		self.ensure_one()
		if self.document_model == 'account.move' and self.document_id:
			return self.env['account.move'].browse(self.document_id).exists()
		return self.env['account.move']

	def _ksef_duplikat_ponowna_wysylka(self, szczegoly):
		"""
		Czy duplikat zgłoszony przez KSeF to ponowna wysyłka tej samej faktury (#20, wariant b).

		Tak tylko wtedy, gdy faktura ma już numer KSeF z wcześniejszej wysyłki, a jeśli KSeF
		podał w szczegółach numer istniejącej faktury - jest to ten sam numer. W każdym innym
		przypadku numer faktury został użyty dla innej treści i trzeba to zgłosić jako błąd.
		"""
		faktura = self._ksef_faktura_dokumentu()
		if not faktura or not faktura.ksef_number:
			return False
		numery = self._KSEF_NUMER_RE.findall(" ".join(str(x) for x in (szczegoly or [])))
		return not numery or faktura.ksef_number in numery

	@staticmethod
	def _ksef_status_faktury_odrzucona(kod):
		"""2.216: kod statusu faktury KSeF kończący przetwarzanie bez sukcesu.

		KSeF 2.0 (InvoiceStatusInfo): 100/150 – przetwarzanie, 200 – sukces, 405, 410, 415, 430, 435,
		440, 450, 500, 550 – koniec bez przyjęcia. Także dawne kody 130/140/330. Brak kodu – czekamy.
		"""
		try:
			kod = int(kod)
		except (TypeError, ValueError):
			return False
		return kod in (130, 140, 330) or kod >= 400

	def _ksef_opis_odrzucenia(self, kod, opis, szczegoly):
		"""2.216: opis odrzucenia faktury z kodem, opisem i szczegółami KSeF; 410 przy fakturze VAT RR –
		brak uprawnienia RRInvoicing (stan uprawnienia rolnika → „Brak”)."""
		tekst = opis or ""
		if szczegoly:
			tekst += " (%s)" % "; ".join(str(x) for x in szczegoly)
		faktura = self._ksef_faktura_dokumentu()
		if kod == 410 and faktura and hasattr(faktura, "_ksef_vat_rr") and faktura._ksef_vat_rr():
			rolnik = faktura.partner_id.commercial_partner_id
			rolnik.with_company(faktura.company_id).sudo().write({"ksef_rr_uprawnienie": "brak"})
			tekst = _("Rolnik %s nie nadał firmie w KSeF uprawnienia do wystawiania faktur VAT RR "
				"(RRInvoicing) – stan uprawnienia ustawiony na „Brak”. ") % rolnik.display_name + tekst
		return tekst

	def _ksef_stan_przyjecia(self, dane):
		"""
		Stan kroku „Przyjęcie przez KSeF” na osi faktury z odpowiedzi statusu KSeF.

		dane: status sesji (backend Java: statusCode, failedInvoices) albo status faktury
		(backend Python: status.code, status.details). Zwraca 'success', 'error' albo None,
		gdy KSeF jeszcze przetwarza (kod < 200) - wtedy krok zostaje bez zmian.
		Duplikat (440) przy ponownej wysyłce tej samej faktury to przyjęcie (#20, wariant b).
		"""
		dane = dane or {}
		status = dane.get('status') if isinstance(dane.get('status'), dict) else {}
		try:
			kod = int(dane.get('statusCode') or status.get('code') or 0)
		except (TypeError, ValueError):
			return None
		if kod == 200:
			return 'success'
		if kod < 400:
			return None
		odrzucone = dane.get('failedInvoices') or []
		if odrzucone:
			kody = [str(f.get('statusCode')) for f in odrzucone]
			szczegoly = [x for f in odrzucone for x in (f.get('statusDetails') or [])]
		else:
			kody = [str(kod)]
			szczegoly = status.get('details') or []
		if all(k == '440' for k in kody) and self._ksef_duplikat_ponowna_wysylka(szczegoly):
			return 'success'
		return 'error'

	@staticmethod
	def _ksef_opis_odrzuconych(odrzucone):
		"""Tekst do komunikatu: numer faktury, kod i opis statusu KSeF, szczegóły."""
		czesci = []
		for f in odrzucone:
			tekst = "%s: %s %s" % (f.get('invoiceNumber') or f.get('referenceNumber') or '?',
								   f.get('statusCode') or '', f.get('statusDescription') or '')
			szczegoly = f.get('statusDetails') or []
			if szczegoly:
				tekst += " (%s)" % "; ".join(str(x) for x in szczegoly)
			czesci.append(tekst.strip())
		return "; ".join(czesci)

	def _handle_ksef_success(self, result):
		"""
		Obsługuje sukces operacji KSeF - ZAKTUALIZOWANA WERSJA.
		"""
		# DEBUG
		_logger.debug("[KSeF] _handle_ksef_success called for operation: %s", self.ksef_operation)
		_logger.debug("[KSeF] Current ksef_next_operation: %s", self.ksef_next_operation)
		_logger.debug("[KSeF] Result keys: %s", list(result.keys()) if isinstance(result, dict) else 'N/A')

		# ✅ KLUCZOWA POPRAWKA: Jeśli operacja to 'completed' lub 'failed' - NIE przetwarzaj dalej!
		if self.ksef_operation in ['completed', 'failed']:
			_logger.warning("[KSeF] Attempted to handle success for already %s operation %s", self.ksef_operation, self.id)
			return

		# ✅ Również sprawdź czy state już nie jest 'received'/'error'
		if self.state in ['received', 'error'] and self.ksef_operation not in ['import_list', 'auth', 'check_status']:
			_logger.warning("[KSeF] Attempted to handle success for already %s record %s", self.state, self.id)
			return

		# 1. Ustal następną operację
		next_ops = self._determine_next_ksef_operations(result)
		from_ksef_operation = f'{self.ksef_operation}'

		# 2. Przygotuj wartości do update
		update_vals = {
			# Historia i retry
			'ksef_history': self._add_to_history('success', result),
			'ksef_retry_count': 0,
			'ksef_last_execution': fields.Datetime.now(),
			
			# KLUCZOWA ZMIANA: Status zależy od tego czy to koniec sekwencji
			'ksef_status': 'success' if next_ops['current'] == 'success' else 'pending',
			'ksef_operation': next_ops['current'],
			'ksef_next_operation': next_ops['next'],
			'ksef_next_execution': next_ops['next_execution'],
		}
		
		# 2. Specyficzne dane dla operacji
		operation_data = result.get('data', {})

		# =====================================================================
		# AUTH
		# =====================================================================		
		if self.ksef_operation == 'auth':
			# KLUCZOWE: Zapisz tokeny w payload_context dla następnych operacji
			if result.get('context'):
				update_vals['payload_context'] = json.dumps(result['context'], ensure_ascii=False)
				_logger.debug("[KSeF] Auth success - saved context to payload_context")
			elif result.get('data') and isinstance(result['data'], dict):
				# Fallback: sprawdź czy tokens są w data
				if 'tokens' in result['data']:
					update_vals['payload_context'] = json.dumps({
						'tokens': result['data']['tokens']
					}, ensure_ascii=False)
				elif 'context' in result['data'] and isinstance(result['data']['context'], dict):
					update_vals['payload_context'] = json.dumps(
						result['data']['context'], 
						ensure_ascii=False
					)

		# =====================================================================
		# OPEN SESSION
		# =====================================================================					
		elif self.ksef_operation == 'open_session':
			# Zapisuj token sesji i reference number
			update_vals.update({
				'ksef_session_token': operation_data.get('sessionToken'),
				'ksef_reference_number': operation_data.get('referenceNumber'),
			})
			
			# KLUCZOWE: Zapisz pełny context sesji dla następnych operacji
			if result.get('context'):
				session_context = result['context']
				update_vals.update({
					'session_runtime': json.dumps(session_context, ensure_ascii=False),
					'payload_context': json.dumps(session_context, ensure_ascii=False),
				})
				_logger.info("[KSeF] Open session success - saved session runtime")
				
			elif result.get('data') and isinstance(result['data'], dict):
				# Fallback: może context jest w data
				if 'context' in result['data']:
					session_context = result['data']['context']
					update_vals.update({
						'session_runtime': json.dumps(session_context, ensure_ascii=False),
						'payload_context': json.dumps(session_context, ensure_ascii=False),
					})
				
		# =====================================================================
		# SEND INVOICE
		# =====================================================================
		elif self.ksef_operation == 'send_invoice':
			# Java zwraca invoiceReferenceNumber, NIE referenceNumber!
			invoice_ref = operation_data.get('invoiceReferenceNumber')
			invoice_hash = ""
			
			if not invoice_ref:
				_logger.error("[KSeF] Java response missing invoiceReferenceNumber: %s", mask_secrets(operation_data))
				# Może być w context.invoice
				if result.get('context', {}).get('invoice', {}).get('referenceNumber'):
					invoice_ref = result['context']['invoice']['referenceNumber']
			
			if not invoice_ref:
				raise ValueError(f"Java didn't return invoice reference number. Data: {operation_data}")
			
			_logger.info("[KSeF] Invoice sent, reference: %s", invoice_ref)

			invoice_hash = result.get('data', {}).get('hashSHA256')

			if not invoice_hash:
				invoice_hash = result.get('context', {}).get('invoice', {}).get('hashSHA256')

			if invoice_hash:
				_logger.debug("[KSeF] Invoice hash received: %s", invoice_hash)
				# zapisanie invoice_hash na fakturze
				document = self.env[self.document_model].browse([self.document_id])
				if document:
					document.ksef_invoice_hash = invoice_hash
			else:
				_logger.warning("[KSeF] No invoice hash in response!")
			
			update_vals.update({
				'ksef_invoice_number': invoice_ref,  # Używamy referenceNumber jako invoiceNumber
				'external_id': invoice_ref,
				'ksef_invoice_hash': invoice_hash, # ✅ Zapamiętujemy hash'a faktury
				'ksef_status': 'pending',
			})
			
			# Zapisz context jeśli jest
			if result.get('context'):
				update_vals['payload_context'] = json.dumps(result['context'], ensure_ascii=False)
			
			# Zaktualizuj workflow - UŻYJ invoice_ref!
			self.mark_sent(external_id=invoice_ref)

			# by OdooGPT:
			_logger.debug("KSEF OP: %s, DATA: %s", self.ksef_operation, mask_secrets(result))
			if self.ksef_operation == 'send_invoice' and result.get('success'):
				self.ksef_invoice_number = result['data'].get('invoiceReferenceNumber')
				self.mark_sent(external_id=result['data'].get('invoiceReferenceNumber'))

				# ✅ TUTAJ TEŻ DLA PEWNOŚCI:
				if invoice_hash:
					self.write({
						'ksef_invoice_hash': invoice_hash
					})

		# =====================================================================
		# CHECK STATUS
		# =====================================================================
		elif self.ksef_operation == 'check_status':
			"""
			Obsługa check_status z użyciem globalnego mappinga.
			"""
			_logger.debug("[KSeF] Handling check_status success")
			
			data = result.get('data', {})
			context = result.get('context', {})
			
			status_code = data.get('statusCode', 0)
			try:
				status_code = int(status_code)
			except (TypeError, ValueError):
				status_code = None

			upo_available = data.get('upoAvailable', False)
			
			# 1. POBRZ MAPPING Z GLOBALNEJ STAŁEJ
			mapping = self.KSEF_STATUS_MAPPING.get(status_code)
			
			if not mapping:
				# Domyślny mapping dla nieznanego statusu
				mapping = {
					'state': 'sent' if status_code < 400 else 'error',
					'method': 'mark_status_checked',
					'desc': f'Nieznany status: {status_code}'
				}
				_logger.warning("[KSeF] Unknown status code: %s, using default mapping", status_code)
			
			state = mapping['state']
			core_method = mapping['method']
			description = mapping['desc']
			
			_logger.debug("[KSeF] Status %s → state: %s, method: %s", status_code, state, core_method)
			
			# 2. PRZYGOTUJ WARTOŚCI DLA KSeF
			update_vals = {
				'ksef_history': self._add_to_history('success', result),
				'ksef_retry_count': 0,
				'ksef_last_execution': fields.Datetime.now(),
				'ksef_status': 'pending',
				'provider_message': f"{description} (Kod: {status_code})",
			}
			
			# 3. ZAPISZ TOKENY
			if context.get('tokens'):
				current_ctx = json.loads(self.payload_context) if self.payload_context else {}
				current_ctx['tokens'] = context['tokens']
				update_vals['payload_context'] = json.dumps(current_ctx, ensure_ascii=False)
			
			# 4. ✅ POPRAWNA LOGIKA NASTĘPNEJ OPERACJI
			
			if status_code == 200 and upo_available:
				# Sesja zakończona, UPO dostępne → pobierz UPO
				update_vals.update({
					'ksef_operation': 'download_upo',
					'ksef_next_operation': 'completed',
					'ksef_next_execution': fields.Datetime.now(),
					'state': 'queued',  # ✅ KLUCZOWE
					'ksef_status': 'pending',
				})
				
				if data.get('upo', {}).get('pages', []):
					upo = data['upo']['pages'][0]
					update_vals.update({
						'ksef_upo_reference': upo.get('referenceNumber'),
						'ksef_upo_url': upo.get('downloadUrl'),
					})
					
			elif status_code == 200 and not upo_available:
				# Sesja zakończona, UPO NIE gotowe → ponów check_status za X minut
				delay_minutes = 2  # Krótkie opóźnienie dla ponowienia
				if self.provider_id and hasattr(self.provider_id, '_get_ksef_config'):
					ksef_config = self.provider_id._get_ksef_config()
					if ksef_config and hasattr(ksef_config, 'status_check_delay'):
						delay_minutes = ksef_config.status_check_delay
				
				update_vals.update({
					'ksef_operation': 'check_status',  # ✅ PONÓW TĘ SAMĄ OPERACJĘ
					'ksef_next_operation': 'check_status',
					'ksef_next_execution': fields.Datetime.now() + timedelta(minutes=delay_minutes),
					'ksef_status': 'pending',  # ✅ NADAL PENDING (nie success!)
				})
				
				_logger.info("[KSeF] UPO not ready, retrying check_status in %s minutes", delay_minutes)
				
			elif status_code == 100:  # Sesja otwarta (nie powinno się zdarzyć po close_session)
				# To jest błąd - sesja powinna być zamknięta
				update_vals.update({
					'ksef_operation': 'failed',
					'ksef_next_operation': 'none',
					'ksef_status': 'failed',
					'provider_message': f"ERROR: Session still open (code: 100) after close_session",
				})
				
			elif status_code == 120:  # UPO gotowe (specjalny status)
				update_vals.update({
					'ksef_operation': 'download_upo',
					'ksef_next_operation': 'completed',
					'ksef_status': 'pending',
					'ksef_next_execution': fields.Datetime.now(),
				})
				
			elif status_code in [130, 140]:  # Błędy → koniec flow
				update_vals.update({
					'ksef_operation': 'failed',
					'ksef_next_operation': 'none',
					'ksef_status': 'failed',
				})
			elif status_code in range(440, 460):  # Błędy weryfikacji faktur
				error_desc = self.KSEF_STATUS_MAPPING.get(
					status_code, 
					{'desc': f'Błąd weryfikacji KSeF: {status_code}'}
				)['desc']
				
				update_vals.update({
					'ksef_operation': 'failed',
					'ksef_next_operation': 'none',
					'ksef_status': 'failed',
					'provider_message': f"KSeF error {status_code}: {error_desc}",
				})

			# 4a. ODRZUCONE FAKTURY (klient Java: data.failedInvoices z /sessions/{ref}/invoices/failed)
			odrzucone = data.get('failedInvoices') or []
			if odrzucone:
				def _kod(f):
					try:
						return int(f.get('statusCode') or 0)
					except (TypeError, ValueError):
						return 0
				szczegoly = [x for f in odrzucone for x in (f.get('statusDetails') or [])]
				if all(_kod(f) == 440 for f in odrzucone) and self._ksef_duplikat_ponowna_wysylka(szczegoly):
					# Ta sama faktura wysłana ponownie - jest już w KSeF pod tym samym numerem
					faktura = self._ksef_faktura_dokumentu()
					description = "Faktura jest już w KSeF (ponowna wysyłka), numer KSeF: %s" % faktura.ksef_number
					state, core_method = 'received', 'mark_received'
					update_vals.update({
						'ksef_operation': 'completed',
						'ksef_next_operation': 'none',
						'ksef_status': 'success',
						'provider_message': description,
					})
				else:
					if all(_kod(f) == 440 for f in odrzucone):
						numery = ", ".join(f.get('invoiceNumber') or '?' for f in odrzucone)
						description = "Duplikat faktury – numer %s jest już w KSeF. %s" % (
							numery, self._ksef_opis_odrzuconych(odrzucone))
					else:
						description = "KSeF error %s: faktury odrzucone – %s" % (
							status_code, self._ksef_opis_odrzuconych(odrzucone))
					state, core_method = 'error', 'mark_error'
					update_vals.update({
						'ksef_operation': 'failed',
						'ksef_next_operation': 'none',
						'ksef_status': 'failed',
						'provider_message': description,
					})
		
			# 5. ZAPISZ KSeF WARTOŚCI
			self.write(update_vals)
			
			# 6. WYWOŁAJ ODPOWIEDNIĄ METODĘ CORE
			method_dispatcher = {
				'mark_status_checked': lambda: self.mark_status_checked(
					payload=json.dumps(result, indent=2)
				),
				'mark_received': lambda: self.mark_received(
					payload=json.dumps(result, indent=2)
				),
				'mark_error': lambda: self.mark_error(
					description, operation='status'
				),
			}
			
			if core_method in method_dispatcher:
				method_dispatcher[core_method]()
			
			# 7. UPEWNIJ SIĘ ŻE STATE JEST PRAWIDŁOWY
			if self.state != state:
				self.write({'state': state})

		# =====================================================================
		# DOWNLOAD UPO
		# =====================================================================
		elif from_ksef_operation == 'download_upo':
			"""
			Obsługa sukcesu pobrania UPO.
			"""
			_logger.debug("[KSeF] Handling download_upo success")
			
			data = result.get('data', {})
			
			# 1. PRZYGOTUJ WARTOŚCI SPECYFICZNE DLA download_upo
			update_vals = {
				'ksef_history': self._add_to_history('success', result),
				'ksef_retry_count': 0,
				'ksef_last_execution': fields.Datetime.now(),
				'ksef_status': 'success',
				'provider_message': f"UPO pobrano: {data.get('content_size', 0)} bajtów, "
								   f"Numer KSeF: {data.get('numer_ksef_dokumentu', 'brak')}",
			}
			
			# 2. USTAW NASTĘPNĄ OPERACJĘ
			# Po pobraniu UPO → zamknij sesję
			update_vals.update({
				'ksef_operation': 'completed',
				'ksef_next_operation': 'none',
				#'ksef_next_execution': fields.Datetime.now(),
			})
			
			# 3. ZAPISZ KSeF WARTOŚCI
			self.write(update_vals)
			
			# 4. ✅ KLUCZOWE: Ustaw state przez mark_received()
			# UPO = potwierdzenie odbioru dokumentu → state='received'
			payload_for_mark = {
				'upo_reference': data.get('upo_reference'),
				'numer_ksef': data.get('numer_ksef_dokumentu'),
				'attachment_id': data.get('attachment_id'),
				'content_size': data.get('content_size'),
			}
			
			self.mark_received(payload=json.dumps(payload_for_mark, indent=2))
			
			# 5. Upewnij się że state='received'
			if self.state != 'received':
				self.write({'state': 'received'})
				_logger.debug("[KSeF] State set to: received")
			
			_logger.debug("[KSeF] download_upo completed successfully, next: close_session")

		# =====================================================================
		# CLOSE SESSION
		# =====================================================================
		elif self.ksef_operation == 'close_session':
			"""
			Obsługa sukcesu zamknięcia sesji.
			"""
			_logger.debug("[KSeF] Handling close_session success")
			
			# 1. PRZYGOTUJ WARTOŚCI
			update_vals = {
				'ksef_history': self._add_to_history('success', result),
				'ksef_retry_count': 0,
				'ksef_last_execution': fields.Datetime.now(),
				'ksef_status': 'pending',
				'provider_message': f"Sesja zamknięta: {self.ksef_reference_number}",
			}
			
			# 2. ✅ UŻYJ ksef_next_operation ZAMIAST WŁASNEJ LOGIKI!
			# self.ksef_next_operation powinno być już ustawione na 'check_status' przez _determine_next_ksef_operations
			next_op = self.ksef_next_operation
			
			if not next_op or next_op == 'none':
				# Jeśli nie ma następnej operacji, sprawdź konfigurację
				will_check_status = False
				if self.provider_id and hasattr(self.provider_id, '_get_ksef_config'):
					ksef_config = self.provider_id._get_ksef_config()
					will_check_status = ksef_config and ksef_config.auto_check_status
				
				next_op = 'check_status' if will_check_status else 'completed'
			
			# Określ operację po następnej
			if next_op == 'check_status':
				after_next = 'download_upo'
				next_execution = fields.Datetime.now() + timedelta(minutes=2)
			elif next_op == 'completed':
				after_next = 'none'
				next_execution = False
			else:
				after_next = 'none'
				next_execution = fields.Datetime.now()
			
			update_vals.update({
				'ksef_operation': next_op,
				'ksef_next_operation': after_next,
				'ksef_next_execution': next_execution,
			})
			
			# 3. ZAPISZ NOWE TOKENY JEŚLI ZWRÓCONE
			if result.get('tokens'):
				_logger.debug("[KSeF] New tokens received from close_session")
				current_ctx = json.loads(self.payload_context) if self.payload_context else {}
				current_ctx['tokens'] = result['tokens']
				update_vals['payload_context'] = json.dumps(current_ctx, ensure_ascii=False)
			
			# 4. ZAPISZ
			self.write(update_vals)
			
			# 5. ✅ KLUCZOWE: Jeśli NIE idziemy do check_status, to oznacz jako received
			if next_op == 'completed':
				self.mark_received(payload=json.dumps(result, indent=2))
				if self.state != 'received':
					self.write({'state': 'received'})
			
			_logger.info("[KSeF] close_session completed successfully, next: %s", next_op)


		# =====================================================================
		# IMPORT FAKTURY
		# =====================================================================
		elif self.ksef_operation == 'import_invoice':
			"""
			Obsługa pobrania pojedynczej faktury.
			"""
			data = result.get('data', {})
			context = result.get('context', {})

			ksef_number = data.get('ksefNumber')
			invoice_xml_base64 = data.get('invoiceXmlBase64')
			
			if not invoice_xml_base64:
				update_vals = {
					'state': 'error',
					'ksef_status': 'failed',
					'ksef_operation': 'failed',
					'provider_message': f"No XML returned for {ksef_number}",
				}
				self.write(update_vals)
				self.mark_error(f"Failed to download invoice {ksef_number}")
				return
			
			# Sukces: pobrano fakturę - ZAPISZ DO file_data
			# Zamiast od razu tworzyć account.move, zapisz XML do file_data
			update_vals = {
				# ✅ KLUCZOWE: Zapisz pobrany XML do file_data
				'file_data': invoice_xml_base64,
				'file_name': f"KSeF_{ksef_number}.xml",
				
				# ✅ State = 'queued' (kolejka do dalszego przetwarzania)
				'state': 'queued',
				'ksef_status': 'pending',
				
				# ✅ Pola KSeF
				'ksef_history': self._add_to_history('success', result),
				'ksef_retry_count': 0,
				'ksef_last_execution': fields.Datetime.now(),
				'ksef_operation': 'restore_invoice',  # lub 'ready_for_import' jeśli chcesz osobny krok
				'ksef_next_operation': 'none',
				'ksef_next_execution': fields.Datetime.now(),  # ← Natychmiast!
				
				'provider_message': f"Invoice {ksef_number} downloaded, ready for import",
			}
			
			# ✅ Zapisz tokeny jeśli odświeżone
			if context.get('tokens'):
				current_ctx = json.loads(self.payload_context) if self.payload_context else {}
				current_ctx['tokens'] = context['tokens']
				update_vals['payload_context'] = json.dumps(current_ctx, ensure_ascii=False)
			
			# ✅ ZAPISZ
			self.write(update_vals)
			
			# ✅ Wywołaj mark_received() aby ustawić standardowe pola core
			self.mark_received(payload=json.dumps({
				'ksef_number': ksef_number,
				'file_size': data.get('invoiceSize', 0),
				'status': data.get('status', 'UNKNOWN'),
			}, indent=2))
			
			# ✅ Ale ZACHOWAJ state='queued' (nie zmieniaj na 'received')
			# mark_received() może próbować ustawić state='received'
			# Jeśli tak się dzieje, po wywołaniu mark_received() przywróć 'queued':
			if self.state != 'queued':
				self.write({'state': 'queued'})
			
			_logger.info("[KSeF] Invoice %s downloaded successfully, saved to file_data", ksef_number)


		# =====================================================================
		# RESTORE INVOICE
		# =====================================================================
		elif self.ksef_operation == 'restore_invoice':
			move_id = result['data'].get('move_id')
			if not move_id and self.document_id:
				move_id = self.document_id
			
			update_vals = {
				'ksef_history': self._add_to_history('success', result),
				'ksef_retry_count': 0,
				'ksef_last_execution': fields.Datetime.now(),
				'ksef_status': 'success',
				'ksef_operation': 'completed',  # Kończymy flow
				'ksef_next_operation': 'none',
				'document_id': move_id,
				'document_model': 'account.move',
			}
			
			self.write(update_vals)
			self.mark_received(payload=json.dumps(result['data']))


		# =====================================================================
		# IMPORT LISTY FAKTUR i FAKTUR
		# =====================================================================
		elif self.ksef_operation in ['import_list', 'import_invoices']:
			_logger.debug("[KSeF] Handling %s success", self.ksef_operation)
			
			data = result.get('data', {})
			context = result.get('context', {})
			
			# 1. Zapisz tokeny jeśli odświeżone
			if context.get('tokens'):
				current_ctx = json.loads(self.payload_context) if self.payload_context else {}
				current_ctx['tokens'] = context['tokens']
				self.payload_context = json.dumps(current_ctx, ensure_ascii=False)
			
			# 2. SPECYFICZNA OBSŁUGA DLA KAŻDEJ OPERACJI
			
			# a) import_list - utwórz rekordy import_invoice dla każdej faktury
			if self.ksef_operation == 'import_list':
				invoices = data.get('invoices', [])
				invoice_count = data.get('invoiceCount', 0)
				created_child_ids = []
				_logger.debug("[KSeF] Found %s invoices, creating child records", invoice_count)
				
				# Dla każdej faktury utwórz rekord import_invoice
				for invoice in invoices:
					ksef_number = invoice.get('ksefNumber')
					if ksef_number:
						# 1. SPRAWDŹ czy faktura już istnieje w systemie
						existing_move = self.env['account.move'].search([
							('ksef_number', '=', ksef_number),
							('move_type', 'in', ('in_invoice', 'in_refund')),
							('company_id', '=', self.company_id.id),
						], limit=1)
						
						if existing_move:
							_logger.debug(
								"[KSeF] Invoice %s already exists as account.move %s, skipping",
								ksef_number,
								existing_move.id,
							)
							continue  # POMIŃ - już mamy tę fakturę
						
						# 2. Sprawdź czy nie ma już child logu dla tej faktury
						existing_child_log = self.env['communication.log'].search([
							('ksef_invoice_number', '=', ksef_number),
							('direction', '=', 'import'),
						], limit=1)
						
						if existing_child_log:
							_logger.debug("[KSeF] Child log already exists for %s, skipping", ksef_number)
							continue  # POMIŃ - już mamy child log

						_logger.debug(
							"ksef_number %s existing_move %s existing_child_log %s",
							ksef_number,
							existing_move,
							existing_child_log,
						)

						
						# 3. TYLKO jeśli nie ma ani account.move ani child logu → utwórz child
						child_log = self.env['communication.log'].create({
							'provider_id': self.provider_id.id,
							'direction': 'import',
							'document_model': 'account.move',  # Będzie utworzony później
							'document_id': False,  # Na razie brak - utworzymy po pobraniu XML
							# ✅ DEFAULT STATE
							'state': 'draft',  # w przygotowaniu

							# ✅ SEKWENCJA: auth → import_invoice → completed
							'ksef_operation': 'auth',				# <-- ZACZYNA OD AUTH
							'ksef_next_operation': 'import_invoice', # <-- POTEM IMPORT_INVOICE

							# ✅ KLUCZOWE: Numer faktury KSeF
							'ksef_invoice_number': ksef_number,  # <-- KLUCZOWE!
							'ksef_reference_number': ksef_number,

							'ksef_status': 'pending',
							'ksef_next_execution': fields.Datetime.now(),
							'parent_id': self.id,
							'ksef_import_days_back': self.ksef_import_days_back,
							#'ksef_download_dir': self.ksef_download_dir,
							'provider_message': f"Import invoice {invoice.get('invoiceNumber', '')} (KSeF: {ksef_number})",
							'company_id': self.company_id.id,
						})
						created_child_ids.append(child_log.id)
						_logger.debug("[KSeF] Created child log %s for KSeF %s", child_log.id, ksef_number)

				# ============================================
				# 2. LOGIKA DLA PUSTEJ LISTY CHILD RECORDS
				# ============================================
				if not created_child_ids:
					# NIE utworzono żadnych child records
					_logger.info("[KSeF] No new invoices to import (all %s already exist)", invoice_count)
					
					update_vals = {
						'ksef_history': self._add_to_history('success', result),
						'ksef_retry_count': 0,
						'ksef_last_execution': fields.Datetime.now(),
						'state': 'received',  # <-- Otrzymaliśmy listę (pustą)
						
						# ✅ 'completed' a nie 'failed' - to jest sukces, nie błąd
						'ksef_status': 'success',
						'ksef_operation': 'completed',
						'ksef_next_operation': 'none',
						'ksef_next_execution': False,
						
						'provider_message': f"No new invoices to import (all {invoice_count} already exist in system)",
					}
				else:
					# Utworzono child records
					_logger.info("[KSeF] Created %s child import records", len(created_child_ids))
					
					update_vals = {
						'ksef_history': self._add_to_history('success', result),
						'ksef_retry_count': 0,
						'ksef_last_execution': fields.Datetime.now(),
						'state': 'received',  # <-- Otrzymaliśmy listę (z child records)
						
						# Parent kończy pracę, child będą przetwarzane osobno
						'ksef_status': 'success',
						'ksef_operation': 'completed',
						'ksef_next_operation': 'none',
						'ksef_next_execution': False,
						
						'provider_message': f"Import list completed, created {len(created_child_ids)} child import records",
					}
			
				# ============================================
				# 3. ZAPISZ TOKENY I COMMIT
				# ============================================
				if context.get('tokens'):
					current_ctx = json.loads(self.payload_context) if self.payload_context else {}
					current_ctx['tokens'] = context['tokens']
					update_vals['payload_context'] = json.dumps(current_ctx, ensure_ascii=False)
				
				self.write(update_vals)
				self.env.cr.commit()
				
				_logger.debug(
					"[KSeF] import_list %s",
					'completed with no new invoices' if not created_child_ids else f'created {len(created_child_ids)} child records',
				)
				# Zakończ import_list
				return  # ⚠️ KLUCZOWE: ZAKOŃCZ METODĘ! ⚠️
			
			# c) import_invoices - combo (lista + ewentualne pobieranie)
			elif self.ksef_operation == 'import_invoices':
				invoice_count = data.get('invoiceCount', 0)
				download_count = data.get('downloadCount', 0)
				
				if data.get('download_all') and download_count > 0:
					# Pobrano wszystkie faktury
					update_vals = {
						'ksef_history': self._add_to_history('success', result),
						'ksef_retry_count': 0,
						'ksef_last_execution': fields.Datetime.now(),
						'ksef_status': 'success',
						'ksef_operation': 'completed',
						'ksef_next_operation': 'none',
						'provider_message': f"Downloaded {download_count} invoices",
					}
					self.mark_received(payload=json.dumps(result, indent=2))
				else:
					# Tylko lista - utwórz child records jak dla import_list
					invoices = data.get('invoices', [])
					for invoice in invoices:
						ksef_number = invoice.get('ksefNumber')
						if ksef_number:
							self.env['communication.log'].create({
								'provider_id': self.provider_id.id,
								'direction': 'import',
								'document_model': 'account.move',
								'ksef_operation': 'import_invoice',
								'ksef_invoice_number': ksef_number,
								'ksef_status': 'pending',
								'ksef_next_execution': fields.Datetime.now(),
								'parent_id': self.id,
								'company_id': self.company_id.id,
							})
					
					update_vals = {
						'ksef_history': self._add_to_history('success', result),
						'ksef_retry_count': 0,
						'ksef_last_execution': fields.Datetime.now(),
						'ksef_status': 'success',
						'ksef_operation': 'completed',
						'ksef_next_operation': 'none',
						'provider_message': f"List imported: {invoice_count} invoices",
					}
			
			self.write(update_vals)


		# =====================================================================
		# COMPLETED
		# =====================================================================
		elif from_ksef_operation == 'completed':
			pass


		# =======================================================		
		# 3. Ustal następną operację
		# =======================================================
		if from_ksef_operation not in ['close_session', 'check_status', 'download_upo', 'import_invoice', 'import_invoices', 'import_list']:
			# Tylko dla operacji które NIE mają własnej obsługi
			next_ops = self._determine_next_ksef_operations(result)
			update_vals.update({
				'ksef_operation': next_ops['current'],
				'ksef_next_operation': next_ops['next'],
				'ksef_next_execution': next_ops['next_execution'],
			})
		# =======================================================
		# 4. Zaktualizuj workflow communication.log
		# =======================================================
		if self.ksef_operation == 'send_invoice':
			self.mark_sent(external_id=operation_data.get('referenceNumber'))
		elif self.ksef_operation == 'check_status':
			self.mark_status_checked(payload=json.dumps(result, indent=2))
		
		# 5. Zapisz wszystko
		self.write(update_vals)
		
		# Log dla debugowania
		_logger.debug("[KSeF] Operation %s completed successfully, next: %s", self.ksef_operation, next_ops['current'])

	def _odloz(self, do, przyczyna):
		"""Odłożenie kroku KSeF do terminu `do` (limit API, #33): status „Oczekuje na opóźnienie MF”,
		termin w `ksef_next_execution` (cron kolejki), przyczyna w komunikacie; licznik prób bez zmian."""
		self.ensure_one()
		historia = list(self.ksef_history or [])
		historia.append({
			'operation': self.ksef_operation,
			'status': 'waiting_delay',
			'timestamp': datetime.now().isoformat(),
			'error': str(przyczyna)[:500],
			'retry_count': self.ksef_retry_count,
		})
		self.write({
			'ksef_status': 'waiting_delay',
			'ksef_next_execution': do,
			'provider_message': przyczyna,
			'is_processing': False,
			'ksef_history': historia,
		})
		_logger.info("[KSeF] Log %s odłożony do %s: %s", self.id, do, przyczyna)
		return True

	def _handle_ksef_error(self, error_msg):
		"""
		Obsługuje błąd operacji KSeF z WSZYSTKIMI polami.
		"""
		# 1. Zwiększ licznik prób
		self.ksef_retry_count += 1

		# 2. Dla check_status - większy limit prób
		max_retries = self.ksef_max_retries
		if self.ksef_operation == 'check_status':
			max_retries = 20  # Więcej prób dla check_status (może długo czekać na UPO)
		
		# 3. Dodaj do historii
		history_entry = {
			'operation': self.ksef_operation,
			'status': 'failed',
			'timestamp': datetime.now().isoformat(),
			'error': str(error_msg)[:500],
			'retry_count': self.ksef_retry_count,
		}
		
		current_history = self.ksef_history or []
		current_history.append(history_entry)
		
		# 4. Przygotuj wartości update
		update_vals = {
			'ksef_history': current_history,
			'ksef_last_execution': fields.Datetime.now(),
		}
		
		# 5. Sprawdź czy przekroczono max prób
		if self.ksef_retry_count >= self.ksef_max_retries:
			# FAIL - koniec sekwencji
			update_vals.update({
				'ksef_status': 'failed',
				'ksef_operation': 'failed',
				'ksef_next_operation': 'none',
				'ksef_next_execution': False,
				'state': 'error',
				'status': 'error',
				'provider_message': f"Max retries ({self.ksef_max_retries}) exceeded: {error_msg}",
			})
			
			# Wywołaj standardowy error handler
			self.mark_error(f"KSeF failed after {self.ksef_max_retries} retries: {error_msg}")
			
		else:
			# RETRY - zaplanuj ponowną próbę
			retry_delay = self._calculate_retry_delay()
			next_execution = fields.Datetime.now() + timedelta(minutes=retry_delay)
			
			update_vals.update({
				'ksef_status': 'pending',
				'ksef_next_execution': next_execution,
				'provider_message': f"Retry {self.ksef_retry_count}/{self.ksef_max_retries} in {retry_delay}min: {error_msg}",
			})
		
		# 6. Zapisz
		self.write(update_vals)

	
	# ====================================================================================
	# Cron główny dla importu listy
	# ====================================================================================
	@api.model
	def _ksef_paczki_sprzatnij(self):
		"""Usuwa katalogi paczek (#32) zadań zakończonych (completed/failed) albo nieistniejących. Zwraca liczbę."""
		katalogi = ksef_paczka.katalogi_logow(self.env.cr.dbname)
		if not katalogi:
			return 0
		aktywne = set(self.sudo().with_context(active_test=False).search([
			('id', 'in', list(katalogi)),
			('ksef_operation', 'not in', list(self._KSEF_OPERACJE_KONCOWE)),
		]).ids)
		usuniete = 0
		for log_id, sciezka in katalogi.items():
			if log_id not in aktywne:
				shutil.rmtree(sciezka, ignore_errors=True)
				usuniete += 1
		if usuniete:
			_logger.info("[KSeF Import] Usunięto %s katalogów paczek zakończonych zadań", usuniete)
		return usuniete

	def _cron_ksef_schedule_import_list(self):
		"""
		Cron uruchamiany co godzinę, który sprawdza czy trzeba stworzyć 
		zadanie importu listy faktur dla providerów KSeF.
		
		Działa na zasadzie:
		1. Sprawdza wszystkich aktywnych providerów KSeF
		2. Dla każdego sprawdza czy minął czas na kolejny import
		3. Jeśli tak, tworzy rekord communication.log z ksef_operation='import_list'
		4. Główny cron (_cron_process_ksef_queue) przetworzy ten rekord
		"""
		_logger.debug("[KSeF Import Cron] Starting import list scheduler")

		# Pozostałości importu paczkami (#32): katalogi paczek zakończonych albo usuniętych zadań
		try:
			self._ksef_paczki_sprzatnij()
		except Exception as e:
			_logger.warning("[KSeF Import] Sprzątanie katalogów paczek nieudane: %s", e)
		# Odtworzenie sprzedaży (#44): wyjątki od daty blokady odwoływane po zakończeniu zadań
		try:
			self.env['communication.log']._ksef_odtworzenie_odwolaj_wyjatki()
		except Exception as e:
			_logger.warning("[KSeF Import] Odwołanie wyjątków od daty blokady nieudane: %s", e)
		
		# 1. Znajdź aktywnych providerów KSeF
		ksef_providers = self.env['communication.provider'].search([
			('provider_type', '=', 'ksef'),
			('active', '=', True),
		])
		
		created_count = 0
		skipped_count = 0
		
		for provider in ksef_providers:
			try:
				# 2. Pobierz konfigurację KSeF dla tego providera
				ksef_config = provider._get_ksef_config()
				if not ksef_config:
					_logger.warning("[KSeF Import] No KSeF config for provider %s", provider.id)
					skipped_count += 1
					continue
				
				# 3. Sprawdź czy import jest włączony
				if not getattr(ksef_config, 'import_enabled', True):
					_logger.debug("[KSeF Import] Import disabled for provider %s", provider.id)
					skipped_count += 1
					continue
				
				# 4. Sprawdź czy już czas na następny import
				should_create, reason = self._should_create_import_list_job(ksef_config, provider)
				
				if not should_create:
					_logger.debug("[KSeF Import] Skipping provider %s: %s", provider.id, reason)
					skipped_count += 1
					continue
				
				# 5. Utwórz rekord import_list
				list_record = self._create_import_list_record(ksef_config, provider)
				
				if list_record:
					created_count += 1
					_logger.info("[KSeF Import] Created import list job %s for provider %s", list_record.id, provider.id)
					
					# 6. Natychmiast zaplanuj przetworzenie (opcjonalnie)
					# list_record.ksef_next_execution = fields.Datetime.now()
					# Możesz od razu wywołać _process_single_ksef_step() lub poczekać na główny cron
					
			except Exception as e:
				log_error(_logger, "[KSeF Import] Error processing provider %s: %s", provider.id, e)
				continue
		
		_logger.log(
			logging.INFO if created_count else logging.DEBUG,
			"[KSeF Import Cron] Finished. Created: %s, Skipped: %s", created_count, skipped_count,
		)
		return {
			'created': created_count,
			'skipped': skipped_count,
		}


	# pomocniczo 
	def _get_provider_tokens(self, provider):
		"""
		Pobiera cache'owane tokeny z providera.
		"""
		ksef_config = provider._get_ksef_config()
		if not ksef_config:
			return None
		
		# Jeśli provider ma pole last_tokens
		if hasattr(ksef_config, 'last_tokens') and ksef_config.last_tokens:
			return ksef_config.last_tokens
		
		# Albo szukaj ostatniego udanego auth w logach
		last_auth_log = self.env['communication.log'].search([
			('company_id', '=', provider.company_id.id),
			('provider_id', '=', provider.id),
			('ksef_operation', '=', 'auth'),
			('status', '=', 'success'),
			('payload_context', '!=', False),
		], order='create_date desc', limit=1)
		
		if last_auth_log and last_auth_log.payload_context:
			try:
				context = json.loads(last_auth_log.payload_context)
				return context.get('tokens')
			except:
				pass
		
		return None

	def _are_tokens_valid(self, tokens):
		"""
		Sprawdza czy tokeny są ważne.
		"""
		if not tokens:
			return False
		
		access_expiry = tokens.get('accessTokenValidUntil')
		if not access_expiry:
			return False
		
		try:
			expiry = _ksef_data_utc(access_expiry)
			now = datetime.now(timezone.utc)
			# 5-minutowy bufor bezpieczeństwa
			return now < (expiry - timedelta(minutes=5))
		except:
			return False

	def _should_create_import_list_job(self, ksef_config, provider):
		"""
		Decyduje czy utworzyć zadanie importu listy dla danego providera.
		
		Returns: (should_create: bool, reason: str)
		"""
		# 1. Sprawdź czy nie ma już aktywnego zadania import_list
		recent_hours = 1  # Szukaj zadań z ostatniej godziny
		cutoff_time = fields.Datetime.now() - timedelta(hours=recent_hours)
		
		existing_jobs = self.env['communication.log'].search([
			('provider_id', '=', provider.id),
			('ksef_operation', '=', 'import_list'),
			('ksef_odtworzenie', '=', False),		# odtworzenie sprzedaży (#44) nie wstrzymuje importu zakupów
			('state', 'not in', ['completed', 'failed', 'error']),
			('create_date', '>=', cutoff_time),
			('company_id', '=', provider.company_id.id)
		], limit=1)
		
		if existing_jobs:
			return False, f"Already has active import_list job {existing_jobs[0].id}"
		
		# 2. Sprawdź częstotliwość
		last_success = getattr(ksef_config, 'import_last_success_date', None)
		frequency_hours = getattr(ksef_config, 'import_frequency_hours', 12)
		
		if not last_success:
			# Nigdy nie było importu - utwórz zadanie
			return True, "First import ever"
		
		# Oblicz ile godzin minęło od ostatniego importu
		elapsed = fields.Datetime.now() - last_success
		hours_passed = elapsed.total_seconds() / 3600

		if elapsed + KSEF_IMPORT_FREQUENCY_TOLERANCE >= timedelta(hours=frequency_hours):
			return True, f"Frequency reached ({hours_passed:.1f}h >= {frequency_hours}h)"
		else:
			return False, f"Frequency not reached yet ({hours_passed:.1f}h < {frequency_hours}h)"

	def _create_import_list_record(self, ksef_config, provider):
		"""
		Tworzy rekord communication.log dla importu listy faktur.
		"""
		try:
			# 1-2. Parametry importu z konfiguracji KSeF - wykonanie użyje wyłącznie ich
			import_params = self._ksef_import_params(ksef_config)
			date_from, date_to = import_params['date_from'], import_params['date_to']
			
			# 3. Utwórz unikalny external_id
			timestamp = fields.Datetime.now().strftime('%Y%m%d_%H%M')
			external_id = f"IMPORT_LIST_{provider.code or provider.id}_{timestamp}"
			
			# 4. Utwórz rekord
			values = {
				'document_model': 'communication.provider',
				'document_id': provider.id,
				'external_id': external_id,
				'message': f"Automatic import list: {date_from} to {date_to}",
				'direction': 'import',
				'operation': 'fetch',
				'status': 'success',  # Na początek sukces, zmieni się jeśli błąd
				'state': 'draft',
				'provider_id': provider.id,
				'provider_type': 'ksef',
				
				# Pola KSeF
				'ksef_import_params': import_params,
				'ksef_import_page_size': import_params['page_size'],
				'ksef_import_days_back': import_params['days_back'],
				'ksef_status': 'pending',
				'ksef_next_execution': fields.Datetime.now(),
				
				# Statystyki (początkowe)
				'ksef_discovered_count': 0,
				'ksef_created_jobs': 0,
				
				# Wykonane przez system
				'executed_by': self.env.ref('base.user_root').id,
				'company_id': provider.company_id.id,
			}
			provider_tokens = self._get_provider_tokens(provider)
			if provider_tokens and self._are_tokens_valid(provider_tokens):
				values.update( {'ksef_operation': 'import_list', 'ksef_next_operation': 'completed', 'payload_context': json.dumps({'tokens': provider_tokens}), })
			else:
				values.update( {'ksef_operation': 'auth', 'ksef_next_operation': 'import_list', })
	
			list_record = self.env['communication.log'].create( values)
			
			# 5. Zapisz informację o utworzonym zadaniu w konfiguracji (opcjonalnie)
			# ksef_config.write({
			#	 'import_last_scheduled_date': fields.Datetime.now(),
			# })
			
			return list_record
			
		except Exception as e:
			log_error(_logger, "[KSeF Import] Error creating import list record: %s", e)
			return None

	def _ksef_import_params(self, ksef_config):
		"""
		Parametry zapytania o listę faktur z konfiguracji communication.provider.ksef - jedyne źródło.
		Zapisywane w zadaniu (ksef_import_params) przy jego utworzeniu; wykonanie używa wyłącznie ich.
		Daty w UTC (ISO 8601 z sufiksem Z).
		"""
		date_from, date_to = self._calculate_import_date_range(ksef_config)
		page_size = getattr(ksef_config, 'import_page_size', 0) or 100
		subject = getattr(ksef_config, 'import_subject_type', None) or 'SUBJECT2'
		return {
			'date_from': ksef_utc_iso(date_from),
			'date_to': ksef_utc_iso(date_to),
			'date_type': 'PermanentStorage',
			'subject_type': KSEF_IMPORT_SUBJECT_TYPES.get(subject, 'Subject2'),
			'page_size': min(max(page_size, KSEF_IMPORT_PAGE_SIZE_MIN), KSEF_IMPORT_PAGE_SIZE_MAX),
			'max_pages': max(getattr(ksef_config, 'import_max_pages', 0) or 10, 1),
			'days_back': max(getattr(ksef_config, 'import_days_back', 0) or 0, 0),
			**({'mode': 'package', 'paczka': {
				'wspolczynnik': getattr(ksef_config, 'import_paczka_wspolczynnik', 0) or ksef_paczka.WSPOLCZYNNIK_XML,
				'zapas_mb': max(getattr(ksef_config, 'import_paczka_zapas_mb', 0) or 0, 0),
				'max_kompresja': getattr(ksef_config, 'import_paczka_max_kompresja', 0) or ksef_paczka.MAX_KOMPRESJA,
			}} if getattr(ksef_config, 'import_mode', None) == 'package' else {}),
		}

	@staticmethod
	def _ksef_import_params_valid(params):
		"""Czy zadanie ma komplet parametrów w formacie _ksef_import_params."""
		if not isinstance(params, dict):
			return False
		try:
			return (
				params['date_type'] in KSEF_IMPORT_DATE_FIELDS
				and params['subject_type'] in KSEF_IMPORT_SUBJECT_TYPES.values()
				and _ksef_data_utc_odoo(params['date_from']) is not None
				and _ksef_data_utc_odoo(params['date_to']) is not None
				and KSEF_IMPORT_PAGE_SIZE_MIN <= int(params['page_size']) <= KSEF_IMPORT_PAGE_SIZE_MAX
				and int(params['max_pages']) >= 1
				and int(params['days_back']) >= 0
			)
		except (KeyError, TypeError, ValueError):
			return False

	def _calculate_import_date_range(self, ksef_config):
		"""
		Oblicza zakres dat (UTC, data trwałego zapisu w KSeF) dla importu listy.
		1. Kontynuacja po limicie stron (import_ksef_resume_date): od miejsca przerwania do teraz.
		2. W pozostałych przypadkach zawsze bufor „Dni wstecz” (import_days_back × 24 h): faktury,
		   których pobranie się nie udało, wracają na listę (istniejące są pomijane). Gdy znacznik
		   pobierania (import_ksef_hwm_date) jest starszy niż bufor - od znacznika, aby nie pominąć
		   faktur z okresu bez importu.
		KSeF przyjmuje zakres najwyżej 100 dni.
		"""
		now = fields.Datetime.now()
		date_to = now
		days_back = max(getattr(ksef_config, 'import_days_back', 2) or 0, 0)
		buffer_from = now - timedelta(days=days_back)
		marker = getattr(ksef_config, 'import_ksef_hwm_date', None)
		resume = getattr(ksef_config, 'import_ksef_resume_date', None)

		if resume:
			date_from = resume
			_logger.debug("[KSeF Import] Resuming after page limit: %s to %s", date_from, date_to)
		elif marker and marker < buffer_from:
			date_from = marker
			_logger.debug("[KSeF Import] Marker older than %s days back: %s to %s", days_back, date_from, date_to)
		else:
			date_from = buffer_from
			_logger.debug("[KSeF Import] Using %s days back: %s to %s", days_back, date_from, date_to)

		min_date = now - timedelta(days=KSEF_IMPORT_MAX_DAYS)
		if date_from < min_date:
			_logger.warning("[KSeF Import] Range start %s older than %s days, limited to %s",
				date_from, KSEF_IMPORT_MAX_DAYS, min_date)
			date_from = min_date

		# Sprawdź czy zakres nie jest zbyt mały (mniej niż 1 minuta)
		if (date_to - date_from).total_seconds() < 60:
			date_from = date_to - timedelta(minutes=5)
			_logger.warning("[KSeF Import] Date range too small, extended to 5 minutes")
		
		return date_from, date_to




	# ====================================================================================

# =============================================================================
# Klasa główna CommunicationProviderKsef z konfiguracją ścieżki JAR
# =============================================================================
class CommunicationProviderKsef(models.Model):
	_name = "communication.provider.ksef"
	_inherit = ["mail.thread", "mail.activity.mixin"]
	_description = "Provider KSeF FA(3) z JET API i obsługą Java JAR"

	company_id = fields.Many2one(
		'res.company',
		string='Firma',
		required=True,  # <-- wymagane
		default=lambda self: self.env.company,
		ondelete='cascade'
	)

	# +++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
	# ROZSZERZENIE SPOZA DOKUMENTACJI FSEF (fragment - do uzupełnienia)
	#  Użycie:
	#   uom_type = self.UN_CEFACT_UOM.get(raw.ksef_p_8a, "quantity")
	# +++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++

	UN_CEFACT_UOM = {
		"C62": "quantity",
		"HUR": "quantity",
		"DAY": "quantity",
		"KGM": "quantity",
		"LTR": "quantity",
		"P1":  "percent",
	}

	# -------------------------------------------------------------------------
	# Konfiguracja powiadomie
	# -------------------------------------------------------------------------

	alert_contact_id = fields.Many2one(
		"res.partner",
		string="Kontakt alarmowy",
		help="Osoba odpowiedzialna za monitoring komunikacji KSeF"
	)

	alert_email = fields.Char(
		related="alert_contact_id.email",
		store=False
	)

	alert_phone = fields.Char(
		# mobile nie występuje od v19
		related="alert_contact_id.phone",
		store=False
	)

	# -------------------------------------------------------------------------
	# POLA KONFIGURACYJNE
	# -------------------------------------------------------------------------

	api_backend = fields.Selection(
		[
			('java', 'Java Client'),
			('python', 'Python HTTP Client'),
		],
		string="KSeF API Backend",
		default='java',
		required=True,
	)

	name = fields.Char(string="Nazwa konfiguracji", required=True)
	code = fields.Char(string="Kod", required=True)
	active = fields.Boolean(string="Aktywny", default=True)
	description = fields.Text(string="Opis")

	import_template_id = fields.Many2one(
		'xml.export.template', 
		string="Szablon importu faktur",
		required=False,
	)

	# qr_report_template_id - zdefiniowane w communication_provider_ksef_qrcode.py

	# NEW FIELD FOR MIGRATION CONTROL
	use_python_http = fields.Boolean(
		string="Użyj Python",
		default=True,
		help="""Przy backendzie Java Client: część operacji wykonuje wbudowany klient Python
		(pobieranie UPO, odtworzenie faktury). Backend Python sam uwierzytelnia się podpisem
		XAdES certyfikatem AUTH - Java nie jest do tego potrzebna.
		"""
	)
	
	# NEW FIELD FOR GRADUAL ROLLOUT
	python_operations = fields.Selection([
		('none', 'Tylko Java'),
		('open_close', 'Open/Close Session'),
		('status_upo', 'Status + UPO'),
		('send_invoice', 'Wysyłanie faktur'),
		('all', 'Wszystkie operacje HTTP'),
	],
		string="Operacje w Python",
		default='all',
		help="Przełączanie operacji Python / Java"
	)

	# -------------------------------------------------------------------------
	# KONFIGURACJA IMPORTU FAKTUR (BAZOWE POLA)
	# -------------------------------------------------------------------------
	import_enabled = fields.Boolean(
		string="Import faktur włączony",
		default=True,
		help="Czy automatycznie importować faktury odebrane z KSeF?"
	)

	import_frequency_hours = fields.Integer(
		string="Częstotliwość importu (godziny)",
		default=12,
		help="Co ile godzin uruchamiać import listy faktur"
	)

	import_last_success_date = fields.Datetime(
		string="Data ostatniego udanego importu",
		help="Data i czas ostatniego pobrania listy faktur"
	)

	import_days_back = fields.Integer(
		string="Dni wstecz (bufor)",
		default=2,
		help="Każdy import listy obejmuje co najmniej ostatnie X dni (X × 24 h): faktury, których "
			 "pobranie się nie udało, wracają na listę, istniejące są pomijane"
	)

	import_ksef_hwm_date = fields.Datetime(
		string="Lista pobrana do",
		copy=False,
		help="Data trwałego zapisu w KSeF, do której lista faktur została pobrana w całości. "
			 "Gdy jest starsza niż „Dni wstecz” (np. po przerwie w imporcie), kolejny import "
			 "zaczyna od niej."
	)

	import_ksef_resume_date = fields.Datetime(
		string="Kontynuacja listy od",
		copy=False,
		help="Ustawiane po osiągnięciu „Maksymalnej ilości stron”: kolejny import kontynuuje listę "
			 "od tej daty. Czyszczone po pobraniu pełnej listy."
	)

	import_subject_type = fields.Selection([
		('SUBJECT1', 'Faktury sprzedażowe (wystawione)'),
		('SUBJECT2', 'Faktury zakupowe (otrzymane)'),
	], 
		string="Typ faktur do importu",
		default='SUBJECT2',
		help="Faktury zakupowe (otrzymane) – faktury, w których firma jest nabywcą (KSeF: Podmiot 2).\n"
			 "Faktury sprzedażowe (wystawione) – faktury, w których firma jest sprzedawcą (KSeF: Podmiot 1). "
			 "UWAGA: automatyczny import odtwarza je w Odoo jako zaksięgowane faktury sprzedaży (pierwszy dziennik "
			 "sprzedaży). Jednorazowe odtworzenie sprzedaży za okres – przyciskiem „Odtwórz sprzedaż z KSeF”."
	)

	import_mode = fields.Selection([
		('interactive', 'Interaktywny (lista faktur)'),
		('package', 'Paczki do pobrania'),
	],
		string="Tryb importu",
		default='interactive',
		required=True,
		help="Interaktywny – lista faktur stronami, każda faktura pobierana osobno. "
			 "Paczki do pobrania – KSeF przygotowuje paczkę z fakturami z zakresu importu (ZIP, "
			 "zaszyfrowany), moduł pobiera ją etapami i tworzy zlecenia odtworzenia faktur (#32)."
	)

	import_odtworzenia_przebieg = fields.Integer(
		string="Odtworzenia faktur na przebieg kolejki",
		default=KSEF_KOLEJKA_ODTWORZENIA,
		help="Najwięcej faktur odtwarzanych z pobranego XML w jednym przebiegu kolejki (harmonogram co minutę), "
			 "osobno dla tej konfiguracji. Odtworzenie nie łączy się z KSeF (bez limitów API). Więcej – szybszy "
			 "import dużych paczek (np. 50 → ok. 3000 faktur na godzinę), dłuższy przebieg harmonogramu. Od 1 do 200."
	)

	import_paczka_wspolczynnik = fields.Integer(
		string="Paczka: współczynnik rozmiaru XML",
		default=ksef_paczka.WSPOLCZYNNIK_XML,
		help="Szacunek miejsca na faktury przed pobraniem paczki: rozmiar paczki × współczynnik (po złożeniu "
			 "paczki – dokładnie ze spisu archiwum). Od 1 do 100."
	)

	import_paczka_zapas_mb = fields.Integer(
		string="Paczka: zapas wolnego miejsca [MB]",
		default=ksef_paczka.ZAPAS_B // ksef_paczka.MB,
		help="Wolne miejsce, które musi zostać na każdym dysku (katalog paczek, filestore) po pobraniu paczki. "
			 "Od 0 do 1048576 MB."
	)

	import_paczka_max_kompresja = fields.Integer(
		string="Paczka: maks. stopień kompresji",
		default=ksef_paczka.MAX_KOMPRESJA,
		help="Rozmiar po rozpakowaniu / rozmiar archiwum – powyżej archiwum jest odrzucane (ochrona przed "
			 "bombą ZIP). Od 10 do 10000."
	)

	@api.constrains("import_odtworzenia_przebieg", "import_paczka_wspolczynnik", "import_paczka_zapas_mb",
		"import_paczka_max_kompresja")
	def _check_import_paczka_ustawienia(self):
		zakresy = {
			"import_odtworzenia_przebieg": (1, 200),
			"import_paczka_wspolczynnik": (1, 100),
			"import_paczka_zapas_mb": (0, 1048576),
			"import_paczka_max_kompresja": (10, 10000),
		}
		for rec in self:
			for pole, (od, do) in zakresy.items():
				if not od <= rec[pole] <= do:
					raise ValidationError(_("%(pole)s: wartość od %(od)s do %(do)s.",
						pole=rec._fields[pole].string, od=od, do=do))

	import_page_size = fields.Integer(
		string="Rozmiar strony API",
		default=100,
		help="Ilość faktur na stronie (KSeF: od 10 do 250)"
	)

	import_max_pages = fields.Integer(
		string="Maksymalna ilość stron",
		default=10,
		help="Najwięcej stron w jednym imporcie listy. Po osiągnięciu limitu kolejny import "
			 "kontynuuje od miejsca przerwania. KSeF przyjmuje 20 zapytań o listę na godzinę."
	)

	# Pole pomocnicze do obliczeń
	import_next_schedule = fields.Datetime(
		string="Następny zaplanowany import",
		compute='_compute_import_next_schedule',
		store=True
	)

	@api.depends('import_last_success_date', 'import_frequency_hours')
	def _compute_import_next_schedule(self):
		"""Oblicza kiedy powinien być następny import"""
		for record in self:
			if not record.import_last_success_date:
				record.import_next_schedule = fields.Datetime.now()
			else:
				last = record.import_last_success_date
				frequency = record.import_frequency_hours or 12
				record.import_next_schedule = last + timedelta(hours=frequency)

	
	# -------------------------------------------------------------------------
	# KONFIGURACJA ŚCIEŻKI JAR (NOWE POLE)
	# -------------------------------------------------------------------------
	jar_directory = fields.Char(
		string="Ścieżka do plików JAR",
		default="/opt/ksef/client/",
		required=True,
		help="Ścieżka do katalogu z plikami .jar (ksef-auth.jar, ksef-send-invoice.jar, etc.)"
	)
	
	java_command = fields.Char(
		string="Polecenie Java",
		default="java",
		help="Program Java uruchamiający pliki JAR: „java” (z PATH serwera) albo pełna ścieżka, "
			 "np. /home/odoo/data/java/bin/java na odoo.sh (przenośne JRE 17, bez instalacji w systemie)."
	)

	# Walidacja ścieżki JAR
	@api.constrains('jar_directory')
	def _check_jar_directory(self):
		for record in self:
			if not record.jar_directory:
				raise ValidationError("Ścieżka do plików JAR jest wymagana")
			
			# Sprawdź czy katalog istnieje (tylko ostrzeżenie)
			if not os.path.isdir(record.jar_directory):
				_logger.warning("JAR directory does not exist: %s", record.jar_directory)
	
	# -------------------------------------------------------------------------
	# POZOSTAŁE POLA KONFIGURACYJNE (jak wcześniej)
	# -------------------------------------------------------------------------

	base_url = fields.Char(
		string="URL API KSeF",
		help="Pełny URL endpointu API KSeF (np. https://api-test.ksef.mf.gov.pl/api/v2)",
		default="https://api-test.ksef.mf.gov.pl/api/v2",
	)

	# qr_code_url - zdefiniowane w communication_provider_ksef_qrcode.py
	
	environment = fields.Selection([
		('test', 'Środowisko testowe API v2'),
		('production', 'Środowisko produkcyjne API v2'),
	], string="Środowisko API", default='test', required=True)
	
	auth_type = fields.Selection([
		('ksef_token', 'Token KSeF'),
		('certificate', 'Certyfikat KSeF (.p12/.pfx)'),
	], string="Typ autoryzacji", default='certificate', required=True,
		help="Token KSeF (#30, 2.67) – wygenerowany w Aplikacji Podatnika KSeF; logowanie zawsze przez backend Python. "
			"Pola tokenu: communication_provider_ksef_token.py")
	
	# Pola certyfikatu
	auth_keystore_p12 = fields.Many2one(
		'ir.attachment',
		string="AUTH keystore (.p12)",
	)

	auth_keystore_password = fields.Char(
		groups="base.group_system",
	)

	sign_keystore_p12 = fields.Many2one(
		'ir.attachment',
		string="SIGN keystore (.p12)",
		help="Wymagany do obsługi trybu Offline",
	)

	sign_keystore_password = fields.Char(
		groups="base.group_system",
	)
	
	company_nip = fields.Char(
		related="company_id.vat_clean",
		string="NIP Firmy",
		store=True
	)
	
	# mf_certificate_pem - zdefiniowane w communication_provider_ksef_mfcert.py
	
	# Opcje
	validate_before_send = fields.Boolean(
		string="Waliduj przed wysłaniem",
		default=True,
	)
	
	auto_check_status = fields.Boolean(
		string="Automatycznie sprawdzaj status",
		default=True
	)
	
	status_check_delay = fields.Integer(
		string="Opóźnienie sprawdzania statusu (min)",
		default=5
	)
	
	debug_mode = fields.Boolean(
		string="Tryb debug",
		default=False,
	)

	# -------------------------------------------------------------------------
	# METODY POMOCNICZE - JAVA
	# -------------------------------------------------------------------------
	
	def _ksef_java_srodowisko(self):
		"""
		Środowisko klienta Java: punkt zaczepienia dla modułu dodatkowego (gotowa paczka klienta Java).

		Zwraca słownik:
			java – polecenie uruchamiające Javę (pole „Polecenie Java”, domyślnie `java` z PATH),
			jar_directory – katalog z plikami JAR operacji (pole „Ścieżka do plików JAR”),
			jar_wspolny – ścieżka jednego JAR-a z klasami wszystkich operacji (tryb „jeden JAR +
				klasa główna”, KSEF_JAVA_KLASY_GLOWNE) albo None.

		Moduł dodatkowy nadpisuje tę metodę i podaje własne wartości, gdy pola providera są puste
		lub domyślne. Bez modułu dodatkowego działanie jest takie jak dotąd.
		"""
		konfiguracja = self[:1]
		return {
			'java': (konfiguracja.java_command or '').strip() or 'java',
			'jar_directory': konfiguracja.jar_directory or '',
			'jar_wspolny': None,
		}

	def _ksef_java_plik(self, jar_filename):
		"""Plik JAR do uruchomienia dla operacji: wspólny JAR (jeśli jest) albo JAR operacji z katalogu."""
		jar_wspolny = self._ksef_java_srodowisko().get('jar_wspolny')
		if jar_wspolny:
			return jar_wspolny
		return self._get_jar_path(jar_filename)

	def _get_jar_path(self, jar_filename):
		"""
		Zwraca pełną ścieżkę do pliku JAR.
		
		Args:
			jar_filename (str): Nazwa pliku .jar
			
		Returns:
			str: Pełna ścieżka lub None jeśli nie istnieje
		"""
		jar_directory = self._ksef_java_srodowisko().get('jar_directory')
		if not jar_directory:
			return None
		
		jar_path = os.path.join(jar_directory, jar_filename)
		
		# Sprawdź czy plik istnieje
		if os.path.isfile(jar_path):
			return jar_path
		
		# Próba z różnymi rozszerzeniami
		for ext in ['', '.jar', '.JAR']:
			test_path = os.path.join(jar_directory, f"{jar_filename}{ext}")
			if os.path.isfile(test_path):
				return test_path
		
		_logger.warning("JAR file not found: %s in %s", jar_filename, jar_directory)
		return None
	
	@staticmethod
	def _write_private_debug_file(path, content):
		"""Zapisuje plik diagnostyczny z uprawnieniami 0600 (tylko właściciel procesu Odoo)."""
		fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
		with os.fdopen(fd, 'w', encoding='utf-8') as f:
			f.write(content)

	def _call_java_jar(self, jar_path, input_data, timeout=300, operacja_jar=None):
		"""
		Wywołuje plik JAR z danymi JSON przez stdin.

		operacja_jar – nazwa JAR-a operacji (np. ksef-auth.jar); w trybie „jeden JAR” wybiera klasę
		główną (KSEF_JAVA_KLASY_GLOWNE). Bez niej nazwą operacji jest nazwa pliku jar_path.
		"""
		if not os.path.isfile(jar_path):
			return {
				'success': False,
				'error': f"JAR file does not exist: {jar_path}"
			}

		srodowisko = self._ksef_java_srodowisko()
		nazwa_jar = operacja_jar or os.path.basename(jar_path)
		klasa_glowna = None
		if srodowisko.get('jar_wspolny') and jar_path == srodowisko['jar_wspolny']:
			klasa_glowna = KSEF_JAVA_KLASY_GLOWNE.get(nazwa_jar)
			if not klasa_glowna:
				_logger.error("[Java] No main class for %s in single JAR %s", nazwa_jar, jar_path)
				return {
					'success': False,
					'error': f"Klient Java (jeden JAR) nie obsługuje operacji {nazwa_jar}",
				}
		
		json_input = json.dumps(input_data, ensure_ascii=False, indent=2)
		_logger.debug("[Java] Input size: %s chars", len(json_input))
		
		# DEBUG: pliki diagnostyczne tylko przy poziomie DEBUG, z zamaskowanymi
		# tokenami/certyfikatami/hasłami i dostępem wyłącznie dla właściciela (0600)
		debug_file = None
		if _logger.isEnabledFor(logging.DEBUG):
			try:
				debug_dir = os.path.join(tempfile.gettempdir(), "odoo_ksef_debug")
				os.makedirs(debug_dir, mode=0o700, exist_ok=True)
				debug_file = os.path.join(debug_dir, f"input_{int(time.time())}.json")
				self._write_private_debug_file(debug_file, safe_json(input_data, indent=2))
				_logger.debug("[Java] Input saved to: %s", debug_file)
				_logger.debug("[Java] Input preview: %s", safe_json(input_data, limit=500))
			except Exception as e:
				log_error(_logger, "[Java] Error saving debug file: %s", e)
				debug_file = None
		
		start_time = time.time()
		
		try:
			# DEBUG: Log command
			_logger.debug("[Java] Running: java -jar %s", jar_path)

			java_cmd = srodowisko.get('java') or 'java'
			java_args = [
				java_cmd,
				'-Xmx2g',						# 2GB heap memory
				'-Xms512m',						# 512MB initial heap
				'-XX:MaxMetaspaceSize=512m',	# Limit metaspace
				'-XX:+UseSerialGC',				# ← SerialGC (prostszy, stabilniejszy)
			]
			if klasa_glowna:
				java_args.extend(['-cp', jar_path, klasa_glowna])	# tryb „jeden JAR + klasa główna”
			else:
				java_args.extend(['-jar', jar_path])

			# TYLKO dla JAR-ów które nie są send-invoice
			if 'send-invoice' not in nazwa_jar:
				java_args.extend(['--json-input', '-out', 'stdout'])

			_logger.debug("[Java] Running: java_args = %s", java_args)
			
			# Wywołaj proces Java
			process = subprocess.Popen(
				java_args,
				stdin=subprocess.PIPE,
				stdout=subprocess.PIPE,
				stderr=subprocess.PIPE,
				text=True,
				encoding='utf-8',
				bufsize=-1,
				preexec_fn=_java_bez_limitu_pamieci_odoo,	# bez limitu limit_memory_hard workera Odoo
			)
			
			# Wyślij dane i poczekaj na wynik z timeout
			stdout, stderr = process.communicate(
				input=json_input,
				timeout=timeout
			)
			
			duration_ms = int((time.time() - start_time) * 1000)
			
			# DEBUG: zapis wyjścia (zamaskowany) obok pliku wejściowego
			if debug_file:
				debug_output_file = debug_file.replace('input_', 'output_')
				try:
					self._write_private_debug_file(debug_output_file, (
						f"=== STDOUT ({len(stdout)} chars) ===\n{mask_text(stdout)}"
						f"\n\n=== STDERR ({len(stderr)} chars) ===\n{mask_text(stderr)}"
						f"\n\n=== EXIT CODE: {process.returncode} ===\n"
					))
					_logger.debug("[Java] Output saved to: %s", debug_output_file)
				except Exception as e:
					log_error(_logger, "[Java] Error saving debug output file: %s", e)
			_logger.debug("[Java] Exit code: %s", process.returncode)
			_logger.debug("[Java] Stdout length: %s chars", len(stdout))
			_logger.debug("[Java] Stderr length: %s chars", len(stderr))
			
			# stderr klienta to diagnostyka (kroki, kody HTTP) - błędem jest dopiero kod wyjścia != 0
			if stderr:
				_logger.log(
					logging.ERROR if process.returncode != 0 else logging.DEBUG,
					"[Java] Stderr content: %s", mask_text(stderr[:1000]))
			
			if stdout:
				_logger.debug("[Java] Stdout preview: %s", mask_text(stdout[:500]))
			
			# Sprawdź kod wyjścia
			if process.returncode != 0:
				# JVM wypisuje część błędów startu (np. za mało pamięci przy limit_memory_hard) na stdout
				przyczyna = (stderr or stdout or '').strip()
				_logger.error("[Java] Process exited with code %s: %s", process.returncode, mask_text(przyczyna[:1000]))
				return {
					'success': False,
					'error': f"Java process error (exit {process.returncode}): {mask_text(przyczyna[:500]) if przyczyna else 'No error message'}",
					'stdout': stdout,
					'stderr': stderr,
					'duration_ms': duration_ms,
				}
			
			# Parsuj odpowiedź JSON
			try:
				result = json.loads(stdout)
				result['duration_ms'] = duration_ms
				result['success'] = result.get('success', True)
				_logger.debug("[Java] Parsed result, success: %s", result.get('success'))
				return result
				
			except json.JSONDecodeError as e:
				log_error(_logger, "[Java] JSON parse error: %s", e)
				_logger.error("[Java] Raw stdout: %s", mask_text(stdout[:1000]))
				return {
					'success': False,
					'error': f"Invalid JSON response from Java: {e}",
					'raw_output': stdout[:1000],
					'duration_ms': duration_ms,
				}
				
		except subprocess.TimeoutExpired:
			if process:
				process.kill()
				process.wait()
			
			log_error(_logger, "[Java] Timeout after %s seconds", timeout)
			return {
				'success': False,
				'error': f"Java process timeout after {timeout} seconds",
				'duration_ms': int((time.time() - start_time) * 1000),
			}
			
		except FileNotFoundError:
			_logger.error("[Java] Java not found: %s", java_cmd)
			return {
				'success': False,
				'error': f"Java not found: {java_cmd} (pole „Polecenie Java” w konfiguracji providera KSeF)",
				'duration_ms': int((time.time() - start_time) * 1000),
			}

		except Exception as e:
			_logger.error("[Java] Unexpected error: %s", e, exc_info=True)
			return {
				'success': False,
				'error': f"Java execution failed: {str(e)}",
				'duration_ms': int((time.time() - start_time) * 1000),
			}

	
	# -------------------------------------------------------------------------
	# METODY DLA COMMUNICATION.PROVIDER
	# -------------------------------------------------------------------------
	
	def _get_ksef_config(self):
		"""
		Zwraca obiekt konfiguracji KSeF dla providera.
		Używane przez communication.log do pobrania konfiguracji.
		"""
		# To jest sam obiekt konfiguracji
		return self
	
	# -------------------------------------------------------------------------
	# COMPUTE METHODS
	# -------------------------------------------------------------------------
	
	@api.depends_context('company')
	def _compute_company_nip(self):
		"""Pobiera NIP firmy z konfiguracji Odoo"""
		for record in self:
			company = self.env.company
			if hasattr(company, 'vat_clean') and company.vat_clean:
				record.company_nip = company.vat_clean
			elif company.vat:
				# Czyszczenie NIP
				nip = company.vat.replace('PL', '').replace('-', '').strip()
				if len(nip) == 10 and nip.isdigit():
					record.company_nip = nip
				else:
					record.company_nip = False
			else:
				record.company_nip = False
	
	@api.depends('name', 'code', 'environment', 'auth_type')
	def _compute_display_name(self):
		"""Kompletna wyświetlana nazwa"""
		for record in self:
			env = "TEST" if record.environment == 'test' else "PROD"
			auth = {
				'ksef_token': 'TOKEN',
				'certificate': 'CERT',
			}.get(record.auth_type, '?')
			record.display_name = f"{record.name} [{record.code}] {env}/{auth}"
	
	display_name = fields.Char(
		compute="_compute_display_name",
		store=True
	)
	
	# -------------------------------------------------------------------------
	# WALIDACJE
	# -------------------------------------------------------------------------
	@api.constrains('company_nip')
	def _check_company_nip(self):
		"""Walidacja NIP"""
		for record in self:
			if record.company_nip:
				nip = record.company_nip.strip()
				if len(nip) != 10 or not nip.isdigit():
					raise ValidationError("NIP musi mieć 10 cyfr")
	
	

	# -------------------------------------------------------------------------
	# PROVIDER TEST
	# -------------------------------------------------------------------------

	def provider_test(self, return_status=False):
		"""
		Test dostępności środowiska KSeF.

		:param return_status:
			False → zwraca akcję UI (dla użytkownika)
			True  → zwraca dict ze statusem (dla cron/system)
		"""

		_logger.info("[KSeF] Test konfiguracji: %s", self.name)

		status_ok = False
		notification_type = "warning"
		notification_msg = ""

		try:
			response = requests.get(self.base_url, timeout=10)

			if response.status_code != 200:
				notification_type = "danger"
				notification_msg = f"HTTP {response.status_code} - {response.reason}"

			else:
				data = response.json()
				received_status = data.get('status', 'BRAK_POLA_STATUS')

				if str(received_status).lower() == 'healthy':
					status_ok = True
					notification_type = "success"
					notification_msg = f"Status: {received_status} (OK)"
				else:
					notification_type = "danger"
					notification_msg = f"Oczekiwano 'Healthy', otrzymano: '{received_status}'"

		except Exception as e:
			notification_type = "danger"
			notification_msg = str(e)

		if not notification_msg:
			notification_msg = f"Test dla: {self.base_url}"

		# --------------------------------------------------
		# TRYB SYSTEMOWY (cron / monitoring)
		# --------------------------------------------------
		if return_status:
			return {
				"ok": status_ok,
				"message": notification_msg,
				"type": notification_type
			}

		# --------------------------------------------------
		# TRYB UI (manualny test użytkownika)
		# --------------------------------------------------
		return {
			'type': 'ir.actions.client',
			'tag': 'display_notification',
			'params': {
				'title': f'Test konfiguracji KSeF: {self.name}',
				'message': notification_msg,
				'type': notification_type,
				'sticky': True,
			}
		}

	# -------------------------------------------------------------------------
	# SEND DOCUMENT (najważniejsza metoda)
	# -------------------------------------------------------------------------

	def send_document(self, log):
		"""
		Minimalny adapter wymagany przez core.
		Manualne wywołanie = przetworzenie JEDNEGO rekordu
		przez centralny sterownik KSeF.
		"""
		_logger.debug("[KSeF] send_document(manual) log=%s -> _cron_process_ksef_queue", log.id)

		# WYWOŁANIE CENTRALNEGO STEROWNIKA
		CommunicationLog = self.env['communication.log']
		CommunicationLog._cron_process_ksef_queue(log_ids=[log.id])

		return True

	# -------------------------------------------------------------------------
	# STATUS CHECK (UPO / finalny status KSeF)
	# -------------------------------------------------------------------------

	def get_status(self, log):
		"""
		Pobranie statusu dokumentu z KSeF.
		Obecnie STUB.
		"""
		pass

	# -------------------------------------------------------------------------
	# FETCH DOCUMENTS (import faktur zakupowych)
	# -------------------------------------------------------------------------

	def fetch_documents(self):
		"""
		Pobieranie dokumentów (np. faktur zakupowych lub UPO).
		Obecnie STUB.
		"""
		pass

	# -------------------------------------------------------------------------
	# AUTHENTICATE
	# -------------------------------------------------------------------------
	def authenticate(self):
		"""
		Autoryzacja KSeF.
		Na razie STUB. Docelowo:
		- generowanie tokenu sesyjnego,
		- lub użycie tokenu z konfiguracji providera,
		- lub podpisywanie żądania certyfikatem.
		"""
		_logger.debug("[KSeF] authenticate")
		return True


# =============================================================================
# Rozszerzenie CommunicationProvider o metodę do pobierania konfiguracji KSeF
# =============================================================================
class CommunicationProvider(models.Model):
	_inherit = "communication.provider"
	
	def _get_ksef_config(self):
		"""
		Zwraca konfigurację KSeF powiązaną z tym providerem.
		"""
		if self.provider_type != 'ksef':
			return None
		
		# Znajdź konfigurację KSeF
		model = self.provider_model
		config_id = self.provider_config_id
		
		if model and config_id:
			try:
				return self.env[model].browse(config_id)
			except:
				pass
		
		return None

	def _ksef_odtworzenia_na_przebieg(self):
		"""Odtworzenia faktur na przebieg kolejki z konfiguracji KSeF (2.98); bez konfiguracji – domyślnie."""
		self.ensure_one()
		config = self.sudo()._get_ksef_config()
		wartosc = getattr(config, 'import_odtworzenia_przebieg', 0) if config and config.exists() else 0
		return min(max(int(wartosc or KSEF_KOLEJKA_ODTWORZENIA), 1), 200)




#################################################################################
#EoF
