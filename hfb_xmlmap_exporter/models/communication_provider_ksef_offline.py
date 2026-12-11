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
"""
KSeF – OFFLINE MODE HANDLER (Model A)

Plik:
	communication_provider_ksef_offline.py

Zakres:
- wejście w tryb offline (nowy communication.log)
- stan offline_pending
- automatyczne przejście offline → online (Model A)
- monitorowanie dostępności KSeF + deadline

NIE:
- generuje XML
- nie wysyła dokumentów
- nie modyfikuje istniejących providerów
#################################################################################
"""
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from datetime import datetime, timedelta
from .ksef_termin_doslania import koniec_dnia_utc, nastepny_dzien_roboczy
import base64
import hashlib
import logging

_logger = logging.getLogger(__name__)


class CommunicationLog(models.Model):
	_inherit = 'communication.log'

	state = fields.Selection(
		# 'superseded' jest już w modelu bazowym (communication_log.py)
		selection_add=[
			("offline_pending", "Offline – oczekuje na dosłanie"),
		],
	)

	# --- 2.53: kolejka i dosłanie faktur offline (#27, etap 5) -------------------------------------------
	# Log offline czeka na monitor offline (ksef_next_execution puste - kolejka go nie bierze). Błąd techniczny
	# dosłania (brak połączenia, uwierzytelnienia, sesji) - powrót do oczekiwania bez limitu prób; monitor ponawia,
	# gdy KSeF dostępny. Odrzucenie przez KSeF (błąd merytoryczny) - stan błędu, wpis i zadanie na fakturze.

	PRZED_WYSLANIEM = ("auth", "open_session", "send_invoice")

	def _ksef_log_offline(self, przed_wyslaniem=False):
		"""Log dosłania faktury offline; przed_wyslaniem - błąd przed przyjęciem faktury przez KSeF (bez ryzyka
		podwójnej wysyłki po powrocie do oczekiwania)."""
		self.ensure_one()
		if przed_wyslaniem and self.ksef_operation not in self.PRZED_WYSLANIEM:
			return False
		return (self.direction == "export" and self.provider_id.provider_type == "ksef"
			and (self.context_json or {}).get("offline_mode") in ("offline24", "offline", "awaryjny"))

	def _ksef_offline_wstrzymaj(self, blad):
		"""Błąd techniczny dosłania faktury offline: z powrotem „oczekuje na dosłanie” - ponowi monitor offline."""
		self.ensure_one()
		historia = list(self.ksef_history or [])
		historia.append({
			"operation": self.ksef_operation,
			"status": "offline_wstrzymane",
			"timestamp": datetime.now().isoformat(),
			"error": str(blad or "")[:500],
		})
		self.write({
			"state": "offline_pending",
			"status": "warning",
			"ksef_status": "pending",
			"ksef_operation": "auth",
			"ksef_next_execution": False,
			"ksef_retry_count": 0,
			"is_processing": False,
			"ksef_history": historia,
			"provider_message": _("Dosłanie wstrzymane (błąd techniczny) – monitor offline ponowi, gdy KSeF będzie "
				"dostępny: %s") % (blad or ""),
		})
		_logger.info("[KSeF OFFLINE] Log %s: błąd techniczny dosłania - z powrotem w oczekiwaniu", self.id)

	def _ksef_przez_python(self):
		"""Dosłanie i korekta techniczna faktury offline wymagają offlineMode / hashOfCorrectedInvoice w żądaniu -
		backend Java ich nie przekazuje. Oba backendy uwierzytelniają się tym samym certyfikatem AUTH (XAdES),
		więc logi offline idą zawsze przez backend Python (2.54)."""
		self.ensure_one()
		provider = self.provider_id
		if not provider or not provider.provider_model or not provider.provider_config_id:
			return False
		config = self.env[provider.provider_model].browse(provider.provider_config_id).exists()
		return bool(config) and config.api_backend == "java" and self._ksef_log_offline()

	def _process_single_ksef_step(self):
		stan_przed = self.state
		if self._ksef_przez_python():
			_logger.info("[KSeF OFFLINE] Log %s: wysyłka przez backend Python (offlineMode)", self.id)
			wynik = self._process_python_flow()
		else:
			wynik = super()._process_single_ksef_step()
		for log in self:
			log.invalidate_recordset()
			if not log._ksef_log_offline() or log.state in ("sent", "received", "done"):
				continue
			if log.state == "error":
				techniczny = (log.provider_message or "").startswith(("Max retries", "KSeF failed after"))
				if stan_przed != "error" and not techniczny:
					faktura = (self.env["account.move"].browse(log.document_id).exists()
						if log.document_model == "account.move" else None)
					if faktura:
						faktura._ksef_offline_odrzucona(log)
			elif log.ksef_status == "failed" and log._ksef_log_offline(przed_wyslaniem=True):
				log._ksef_offline_wstrzymaj(log.provider_message)
		return wynik

	def _handle_ksef_error(self, error_msg):
		# backend Java: po wyczerpaniu prób zamiast błędu (state error) - powrót do oczekiwania (2.53)
		if self._ksef_log_offline(przed_wyslaniem=True) and self.ksef_retry_count + 1 >= self.ksef_max_retries:
			return self._ksef_offline_wstrzymaj(error_msg)
		return super()._handle_ksef_error(error_msg)

class CommunicationProviderKsefOffline(models.AbstractModel):
	"""
	Warstwa logiczna OFFLINE dla KSeF.

	Celowo:
	- AbstractModel
	- bez provider_type
	- bez konfiguracji UI
	"""

	_name = "communication.provider.ksef.offline"
	_description = "KSeF Offline Logic (Overlay)"

	company_id = fields.Many2one(
		'res.company',
		string='Firma',
		required=True,  # <-- wymagane
		default=lambda self: self.env.company,
		ondelete='cascade'
	)

	# -------------------------------------------------------------------------
	# 1. WEJŚCIE W TRYB OFFLINE (DECYZJA UŻYTKOWNIKA)
	# -------------------------------------------------------------------------

	@api.model
	def issue_offline(
		self,
		invoice,
		origin_log,
		offline_mode,
		reason,
		auto_resend=True,
		zdarzenie=None,
		dane_xml=None,
	):
		"""
		Tworzy NOWY communication.log dla faktury w trybie OFFLINE.

		origin_log:
			- wcześniejsza, nieudana próba ONLINE z XML - XML jest kopiowany
			- NIE jest modyfikowana (poza zamknięciem logicznym)
		dane_xml:
			- (szablon, provider, bajty XML, nazwa pliku) z account.move._ksef_przygotuj_xml(),
			  gdy próby online nie było (2.41)

		XML w logu offline jest zamrożony - kolejka wysyła dokładnie ten plik, a hash KOD I
		jest liczony z niego i nadpisuje wartość zapamiętaną na fakturze.
		"""

		if not origin_log and not dane_xml:
			raise UserError(_("Brak logu źródłowego ONLINE."))

		# Awaria całkowita: bez obowiązku przesłania do KSeF (tryby-offline.md) - monitor nie dosyła (2.45)
		if offline_mode == "calkowita":
			auto_resend = False

		if offline_mode not in ("offline24", "offline", "awaryjny", "calkowita"):
			raise UserError(_("Nieprawidłowy tryb offline."))

		now = fields.Datetime.now()

		# Termin dosłania wg rodzaju trybu i zdarzeń Latarni (2.50, ksef_termin_doslania.py)
		termin, _opis = invoice._ksef_wylicz_termin_doslania()
		legal_deadline = koniec_dnia_utc(termin) if termin else False

		# --- XML: kopia z logu źródłowego albo wygenerowany przy wystawieniu ---
		if origin_log:
			file_data = origin_log.file_data  # kopia oryginalnego XML
			if not file_data:
				raise UserError("Brak XML w logu źródłowym — nie można wystawić faktury offline.")
			xml_bytes = invoice._ksef_log_xml_bytes(origin_log)
			provider, template, file_name = origin_log.provider_id, origin_log.template_id, origin_log.file_name
		else:
			template, provider, xml_bytes, file_name = dane_xml
			file_data = base64.b64encode(xml_bytes).decode()

		# --- HASH (KOD I) Z ZAMROŻONEGO XML ---
		xml_hash_b64 = base64.b64encode(hashlib.sha256(xml_bytes).digest()).decode()
		invoice.ksef_invoice_hash = xml_hash_b64

		# --- NOWY LOG OFFLINE ---
		offline_log = self.env["communication.log"].create({
			'company_id': invoice.company_id.id,
			"document_model": "account.move",
			"document_id": invoice.id,
			"direction": "export",

			"provider_id": provider.id,
			"template_id": template.id if template else False,
			"provider_status": ("Awaria całkowita KSeF – bez obowiązku przesłania do KSeF" if offline_mode == "calkowita"
				else "W wyniku błędu przełączono obsługę do trybu Offline" if origin_log
				else "Wystawiono w trybie Offline"),

			"state": "offline_pending",
			"status": "success",

			# KLUCZOWE
			# log eksportu nie ma operacji; 'send_invoice' nie jest wartością pola operation (2.41)
			"operation": origin_log.operation if origin_log else False,
			"file_name": file_name,
			"file_data": file_data,
			"ksef_invoice_hash": xml_hash_b64,
			# czeka na monitor offline (Latarnia + uwierzytelnienie) - kolejka nie bierze logu bez terminu (2.53)
			"ksef_next_execution": False,

			# --- OFFLINE META ---
			"context_json": {
				#**(origin_log.context_json or {}),
				"offline_mode": offline_mode,
				"offline_issued_at": now.isoformat(),
				"legal_deadline_at": legal_deadline.isoformat() if legal_deadline else False,
				"auto_resend": auto_resend,
				"origin_log_id": origin_log.id or False,
				"offline_reason": reason,
				"latarnia_zdarzenie_id": zdarzenie.id if zdarzenie else False,
			},
		})

		origin_log and origin_log.write({
			"state": "superseded",
			"status": "warning",	# 'superseded' to wartość pola state, nie status (2.39)
			"provider_status": 'W wyniku błędu przełaczono obsługę do trybu Offline',
			"context_json": {
				"offline_switched": True,
				"offline_switched_at": fields.Datetime.now().isoformat(),
				"offline_switched_reason": reason,
				"offline_new_log_id": offline_log.id,   # powiązanie z nowym logiem
			}
		})

		# 🔴 KLUCZOWE DLA UI
		invoice.write({
			"ksef_log_id": offline_log.id
		})

		invoice._ksef_aktualizuj_termin_doslania()

		_logger.info("[KSeF OFFLINE] Invoice %s issued in offline mode (%s)", invoice.id, offline_mode)

		return offline_log

	# -------------------------------------------------------------------------
	# 2. CRON – MONITOR OFFLINE (MODEL A)
	# -------------------------------------------------------------------------

	@api.model
	def cron_ksef_offline_monitor(self):
		"""
		CRON:
		- NIE wysyła
		- NIE zmienia stanu na sent
		- tylko przełącza offline_pending → queued
		"""

		# Bez filtra po company_id: ta metoda jest wołana z crona jako
		# model._name (AbstractModel), gdzie self nie reprezentuje żadnej
		# konkretnej firmy — analogicznie do _cron_process_ksef_queue,
		# przetwarzamy logi wszystkich firm w jednym przebiegu.
		logs = self.env["communication.log"].search([
			("state", "=", "offline_pending"),
			("direction", "=", "export"),
			("provider_id.provider_type", "=", "ksef"),
		])

		for log in logs:
			# termin dosłania liczony na nowo (zdarzenia Latarni mogły się zmienić); przekroczenie - wpis i zadanie (2.50)
			faktura = self.env["account.move"].browse(log.document_id).exists() if log.document_model == "account.move" else None
			if faktura:
				try:
					faktura._ksef_aktualizuj_termin_doslania()
				except Exception:
					_logger.exception("[KSeF OFFLINE] Termin dosłania faktury %s", faktura.id)

			ctx = log.context_json or {}
			auto_resend = ctx.get("auto_resend", True)

			if not auto_resend:
				continue

			if self._can_resend_now(ctx, log.company_id.id):
				_logger.info("[KSeF OFFLINE] Auto-resend enabled, enqueue log %s", log.id)
				log.queue_for_sending()
				# zwolnienie dla kolejki KSeF: wysyłka od uwierzytelnienia (2.53)
				log.write({"ksef_next_execution": fields.Datetime.now(), "ksef_status": "pending",
					"ksef_operation": "auth", "ksef_retry_count": 0})

	# -------------------------------------------------------------------------
	# 3. WARUNKI WZNOWIENIA (DWA ZEGARY)
	# -------------------------------------------------------------------------

	def _can_resend_now(self, ctx, company_id):
		"""
		Dosłanie tylko przy dostępnym KSeF. Po upływie terminu dosłania NIE wysyłamy na siłę (wysyłka przy
		niedostępnym KSeF i tak się nie uda) - faktura oznaczona jako po terminie, wpis i zadanie (2.50, decyzja 1A).
		"""
		return self._is_ksef_available(company_id)

	# -------------------------------------------------------------------------
	# 4. PING KSeF (SOFT CHECK)
	# -------------------------------------------------------------------------

	@api.model
	def _monitor_offline_aktywny(self):
		cron = self.env.ref("hfb_xmlmap_exporter.ir_cron_ksef_offline_monitor", raise_if_not_found=False)
		return bool(cron and cron.sudo().active)

	def _is_ksef_available(self, company_id):
		"""
		Dostępność KSeF do dosłania faktur offline (2.45):
		- Latarnia KSeF (wskazana w providerze KSeF) nie zgłasza trwającej niedostępności ani awarii,
		- i udaje się uwierzytelnienie (authenticate()).
		Brak aktualnych danych z Latarni - decyduje uwierzytelnienie.
		"""
		try:
			provider = self.env["communication.provider"].search(
				[
					("provider_type", "=", "ksef"),
					('company_id', '=', company_id),
				],
				order="id",
				limit=1,
			)
			if not provider:
				return False

			config = (self.env[provider.provider_model].sudo().browse(provider.provider_config_id).exists()
				if provider.provider_model and provider.provider_config_id else None)
			if config and "ksef_stan" in config._fields:
				config.invalidate_recordset(["ksef_stan", "ksef_stan_opis"])	# rejestr zdarzeń mógł się zmienić w tej transakcji
			if config and "ksef_stan" in config._fields and config.ksef_stan in ("maintenance", "failure", "total_failure"):
				_logger.info("[KSeF OFFLINE] Latarnia KSeF: %s - dosłanie wstrzymane (firma %s)", config.ksef_stan, company_id)
				return False

			# Soft check – NIE wysyłamy dokumentu
			provider.authenticate()
			return True

		except Exception:
			return False

	# -------------------------------------------------------------------------
	# 5. DEADLINE – DZIEŃ ROBOCZY
	# -------------------------------------------------------------------------

	def _compute_legal_deadline(self, base_date):
		"""Następny dzień roboczy (bez weekendów i dni ustawowo wolnych, 2.50) + 23:59:59.
		Termin dosłania faktury liczy account.move._ksef_wylicz_termin_doslania() (rodzaj trybu, zdarzenia)."""
		return datetime.combine(nastepny_dzien_roboczy(base_date or fields.Date.today()), datetime.max.time())


#EoF
