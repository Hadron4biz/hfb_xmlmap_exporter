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
#
# Odoo 18 – Account Move – KSeF QR (ONLINE / KOD I)
#
# Zakres:
# - jawny tryb wystawienia KSeF (online / offline)
# - generowanie URL QR KSeF (KOD I) na żądanie
# - generowanie obrazu QR (PNG base64) WYŁĄCZNIE w locie
#
# Wykluczenia:
# - OFFLINE / KOD II
# - zapisy obrazów QR w bazie
# - fallbacki hash
#
#################################################################################
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from markupsafe import Markup, escape
import hashlib
import base64
from io import BytesIO
import qrcode

import logging
_logger = logging.getLogger(__name__)

# ===============================================================================
# Transformacja Python Base64 → Base64URL 
# ===============================================================================
def base64_to_base64url(base64_string):
	"""
	Konwertuje standard Base64 na Base64URL.
	
	Args:
		base64_string (str): Standard Base64 string (może mieć = padding)
		
	Returns:
		str: Base64URL string (bez =, z - i _ zamiast + i /)
	"""
	# 1. Usuń padding '=' jeśli istnieje
	base64_string = base64_string.rstrip('=')
	
	# 2. Zamień znaki
	# '+' → '-'
	# '/' → '_'
	base64url_string = base64_string.replace('+', '-').replace('/', '_')
	
	return base64url_string

def base64url_to_base64(base64url_string):
	"""
	Konwertuje Base64URL na standard Base64.
	
	Args:
		base64url_string (str): Base64URL string (bez =, z - i _)
		
	Returns:
		str: Standard Base64 string (z padding = jeśli potrzebny)
	"""
	# 1. Zamień znaki z powrotem
	# '-' → '+'
	# '_' → '/'
	base64_string = base64url_string.replace('-', '+').replace('_', '/')
	
	# 2. Dodaj padding '=' aby długość była wielokrotnością 4
	padding = 4 - (len(base64_string) % 4)
	if padding != 4:
		base64_string += '=' * padding
	
	return base64_string


# Tryb offline (#27) -> rodzaj zdarzenia Latarni KSeF, od którego zależy tryb i termin
KSEF_TRYB_KATEGORIA = {
	"offline": "MAINTENANCE",
	"awaryjny": "FAILURE",
	"calkowita": "TOTAL_FAILURE",
}
KSEF_TRYBY_OFFLINE = ("offline24", "offline", "awaryjny", "calkowita")


class AccountMove(models.Model):
	_inherit = "account.move"

	# -------------------------------------------------------------------------
	# KOREKTY KSEF
	# -------------------------------------------------------------------------

	ksef_correction_ids = fields.One2many(
		'account.move',
		'ksef_corrects_move_id',
		string="Faktury korygujące",
		readonly=True,
		copy=False,
	)

	ksef_correction_count = fields.Integer(
		compute="_compute_ksef_correction_count",
		string="Liczba korekt"
	)

	def _compute_ksef_correction_count(self):
		for move in self:
			move.ksef_correction_count = len(move.ksef_correction_ids)

	def action_open_ksef_corrections(self):
		self.ensure_one()
		return {
			"type": "ir.actions.act_window",
			"name": "Faktury korygujące",
			"res_model": "account.move",
			"view_mode": "list,form",
			"domain": [("id", "in", self.ksef_correction_ids.ids)],
			"context": {
				"default_ksef_corrects_move_id": self.id
			}
		}

	# -------------------------------------------------------------------------
	# KONFIGURACJA / STAN
	# -------------------------------------------------------------------------

	ksef_issue_mode = fields.Selection(
		[
			("online", "KSeF – online"),
			("offline", "KSeF – offline"),
		],
		string="Tryb wystawienia KSeF",
		default="online",
		required=True,
		tracking=True,
		copy=False,
		help="Jawny tryb wystawienia faktury dla KSeF i kodów QR.",
	)

	# Lekkie cache (opcjonalne, techniczne)
	ksef_invoice_hash = fields.Char(
		string="Hash faktury (KSeF)",
		readonly=True,
		copy=False,
		help="SHA-256 XML faktury wysyłanej do KSeF (Base64URL).",
	)

	ksef_qr_invoice_url = fields.Char(
		string="URL QR KSeF",
		readonly=True,
		copy=False,
		help="Pełny URL KOD I dla weryfikacji faktury w KSeF.",
	)

	# -------------------------------------------------------------------------------
	# Tryb Offline
	# -------------------------------------------------------------------------------
	ksef_offline_mode = fields.Selection(
		[
			("offline24", "Offline24 – wystawienie offline (KSeF dostępny)"),
			("offline", "Niedostępność KSeF – tryb offline"),
			("awaryjny", "Awaria KSeF – tryb awaryjny"),
			("calkowita", "Awaria całkowita KSeF"),
		],
		string="Rodzaj trybu OFFLINE (KSeF)",
		help="Offline24 – dosłanie do następnego dnia roboczego po wystawieniu; niedostępność KSeF – do następnego "
			 "dnia roboczego po jej zakończeniu; awaria – 7 dni roboczych od zakończenia awarii; awaria całkowita – "
			 "bez obowiązku przesłania do KSeF. Niedostępność i awarie wymagają wskazania zdarzenia z rejestru "
			 "Latarni KSeF.",
		copy=False,
		tracking=True,
	)

	ksef_offline_reason = fields.Text(
		string="Uzasadnienie wystawienia w trybie OFFLINE",
		copy=False,
		tracking=True,
	)

	ksef_latarnia_zdarzenie_id = fields.Many2one(
		"ksef.latarnia.zdarzenie",
		string="Zdarzenie KSeF (Latarnia)",
		copy=False,
		tracking=True,
		domain="[('category', '=', ksef_latarnia_kategoria), ('environment', '=', ksef_latarnia_srodowisko)]",
		help="Niedostępność lub awaria KSeF z rejestru Latarni KSeF (albo wpis ręczny), w czasie której wystawiono "
			 "fakturę. Od jej zakończenia liczy się termin dosłania. Lista wg Latarni wskazanej w providerze KSeF.",
	)
	ksef_latarnia_kategoria = fields.Char(compute="_compute_ksef_latarnia_filtr")
	ksef_latarnia_srodowisko = fields.Char(compute="_compute_ksef_latarnia_filtr")
	ksef_latarnia_start = fields.Datetime(related="ksef_latarnia_zdarzenie_id.start", string="Początek zdarzenia")
	ksef_latarnia_end = fields.Datetime(related="ksef_latarnia_zdarzenie_id.end", string="Koniec zdarzenia")

	def _ksef_konfiguracja_ksef(self):
		"""Konfiguracja KSeF faktury: providera z logu faktury, a bez niego - pierwszego providera KSeF firmy."""
		self.ensure_one()
		provider = self.ksef_log_id.provider_id
		if provider.provider_type != "ksef":
			provider = self.env["communication.provider"].sudo().search([
				("company_id", "=", self.company_id.id), ("provider_type", "=", "ksef"),
			], order="id", limit=1)
		if provider and provider.provider_model and provider.provider_config_id:
			return self.env[provider.provider_model].sudo().browse(provider.provider_config_id).exists()
		return self.env["communication.provider.ksef"]

	@api.depends("ksef_offline_mode", "company_id", "ksef_log_id")
	def _compute_ksef_latarnia_filtr(self):
		for move in self:
			move.ksef_latarnia_kategoria = KSEF_TRYB_KATEGORIA.get(move.ksef_offline_mode) or False
			konfiguracja = move._ksef_konfiguracja_ksef() if move.company_id else False
			move.ksef_latarnia_srodowisko = (konfiguracja and konfiguracja.latarnia_config_id.environment) or "production"

	@api.onchange("ksef_offline_mode")
	def _onchange_ksef_offline_mode(self):
		"""Podpowiada trwające zdarzenie Latarni pasujące do trybu (środowisko wg Latarni providera KSeF)."""
		kategoria = KSEF_TRYB_KATEGORIA.get(self.ksef_offline_mode)
		if not kategoria:
			self.ksef_latarnia_zdarzenie_id = False
			return
		if self.ksef_latarnia_zdarzenie_id.category == kategoria:
			return
		teraz = fields.Datetime.now()
		self.ksef_latarnia_zdarzenie_id = self.env["ksef.latarnia.zdarzenie"].search([
			("category", "=", kategoria), ("environment", "=", self.ksef_latarnia_srodowisko),
			("start", "<=", teraz), "|", ("end", "=", False), ("end", ">", teraz),
		], order="start desc", limit=1)

	ksef_offline_state = fields.Char(
		string="Status OFFLINE (KSeF)",
		compute="_compute_ksef_offline_state",
		readonly=True,
		tracking=True,
		copy=False,
	)

	ksef_monitor_offline_wylaczony = fields.Boolean(compute="_compute_ksef_monitor_offline_wylaczony")

	def _compute_ksef_monitor_offline_wylaczony(self):
		"""Faktura czeka na dosłanie, a monitor offline jest wyłączony - nie zostanie dosłana automatycznie (2.45)."""
		aktywny = self.env["communication.provider.ksef.offline"]._monitor_offline_aktywny()
		for move in self:
			log = move.ksef_log_id
			move.ksef_monitor_offline_wylaczony = bool(not aktywny and log.state == "offline_pending"
				and (log.context_json or {}).get("auto_resend", True))

	def _compute_ksef_offline_state(self):
		for move in self:
			if move.ksef_issue_mode != "offline":
				move.ksef_offline_state = False
				continue

			logs = self.env["communication.log"].search(
				[
					("company_id", "=", move.company_id.id),
					("document_model", "=", "account.move"),
					("document_id", "=", move.id),
					("provider_id.provider_type", "=", "ksef"),
				],
				order="id desc",
				limit=1,
			)

			if not logs:
				move.ksef_offline_state = "Brak danych"
				continue

			if logs.state == "offline_pending" and not (logs.context_json or {}).get("auto_resend", True):
				move.ksef_offline_state = "Awaria całkowita – bez obowiązku przesłania do KSeF"
				continue

			state_map = {
				"offline_pending": "Oczekuje na dosłanie do KSeF",
				"queued": "W kolejce do wysyłki",
				"processing": "W trakcie wysyłki",
				"sent": "Wysłano do KSeF",
				"confirmed": "Przyjęto w KSeF",
				"completed": "Zakończono",
				"failed": "Błąd wysyłki",
			}

			move.ksef_offline_state = state_map.get(
				logs.state, logs.state
			)

	@api.constrains("ksef_issue_mode", "ksef_offline_mode", "ksef_offline_reason")
	def _check_ksef_offline_fields(self):
		for move in self:
			if move.ksef_issue_mode == "offline":
				if not move.ksef_offline_mode:
					raise ValidationError(
						_("Należy wskazać rodzaj trybu OFFLINE (KSeF).")
					)
				if not move.ksef_offline_reason:
					raise ValidationError(
						_("Należy podać uzasadnienie wystawienia w trybie OFFLINE.")
					)

	# -------------------------------------------------------------------------
	# ŹRÓDŁO XML (JEDYNE, BEZ ZGADYWANIA)
	# -------------------------------------------------------------------------

	def _get_ksef_invoice_xml_bytes(self):
		"""
		Zwraca BYTES dokładnie tego XML, który został użyty do wysyłki do KSeF.

		Źródło:
		- communication.log (provider_type = 'ksef')

		Brak XML => brak QR (celowo, zgodnie z MF).
		"""
		self.ensure_one()

		log = self.env["communication.log"].search(
			[
				("document_model", "=", "account.move"),
				("document_id", "=", self.id),
				("file_data", "!=", False),
				("provider_id.provider_type", "=", "ksef"),
				('company_id', '=',  self.company_id.id),
			],
			order="create_date desc",
			limit=1,
		)

		if not log or not log.file_data:
			return None

		if isinstance(log.file_data, bytes):
			return log.file_data

		return log.file_data.encode("utf-8")

	def _get_ksef_invoice_hash_from_log(self, ksef_invoice_hash=None):
		"""
		Zwraca hash faktury KSeF (Base64) zapisany podczas wysyłki.
		Jest to JEDYNE źródło prawdy dla QR ONLINE.
		"""
		self.ensure_one()

		domain = [
			("document_model", "=", "account.move"),
			("document_id", "=", self.id),
		]
		if not ksef_invoice_hash:
			domain.append( ("ksef_invoice_hash", "!=", False) )

		log = self.env["communication.log"].search( domain, order="create_date desc", limit=1,)

		seq = 1
		if not log:
			if self.log_ids:
				log = self.log_ids[0]
			else:
				return None

		if ksef_invoice_hash and log:
			#log.ksef_invoice_hash = ksef_invoice_hash
			log.sudo().write({ "ksef_invoice_hash": ksef_invoice_hash,})
		elif log and log.file_data:
			ksef_invoice_hash = self._compute_ksef_invoice_hash()
			if ksef_invoice_hash:
				#log.ksef_invoice_hash = ksef_invoice_hash
				log.sudo().write({ "ksef_invoice_hash": ksef_invoice_hash,})
			seq = 2
		else:
			seq = 9

		log_ids = self.log_ids
		result = log.ksef_invoice_hash if log else None

		_logger.debug(
			"_get_ksef_invoice_hash_from_log [%s]\nksef_invoice_hash %s\nlog.ksef_invoice_hash %s\nresult %s\nlog_ids = %s\ndocument_id = %s\ndomain = %s\nseq = %s",
			log,
			ksef_invoice_hash,
			log.ksef_invoice_hash,
			result,
			log_ids,
			self.id,
			domain,
			seq,
		)

		return result

	# -------------------------------------------------------------------------
	# HASH SHA-256 → Base64URL (BEZ FALLBACKÓW)
	# -------------------------------------------------------------------------

	def _compute_ksef_invoice_hash(self):
		"""
		Oblicza hash SHA-256 z XML faktury i koduje go jako Base64URL.

		Zapisuje wynik w polu ksef_invoice_hash (cache).
		"""
		self.ensure_one()

		if self.ksef_invoice_hash:
			_logger.debug("_compute_ksef_invoice_hash: ksef_invoice_hash EXIST !")
			return self.ksef_invoice_hash

		file_data = self._get_ksef_invoice_xml_bytes()
		if not file_data:
			_logger.debug("_compute_ksef_invoice_hash: NOT file_data")
			return None

		if isinstance(file_data, bytes):
			try:
				xml_bytes = base64.b64decode(file_data)
			except:
				xml_bytes = file_data
		else:
			xml_bytes = file_data.encode('utf-8')

		xml_hash = hashlib.sha256(xml_bytes).digest()
		xml_hash_b64 = base64.b64encode(xml_hash).decode('utf-8')

		self.ksef_invoice_hash = xml_hash_b64
		_logger.debug("_compute_ksef_invoice_hash: xml_hash_b64 = %s", xml_hash_b64)
		return xml_hash_b64

	# -------------------------------------------------------------------------
	# KONFIGURACJA QR (Z PROVIDERA)
	# -------------------------------------------------------------------------

	def _get_ksef_qr_base_url(self):
		self.ensure_one()

		provider = self.env["communication.provider.ksef"].search(
			[("company_id", "=", self.company_id.id)],
			order="id desc",   # 🔑 KLUCZOWA ZMIANA
			limit=1,
		)

		if not provider and self.move_type in ('in_invoice', 'in_refund'):
			# Faktura zakupu w firmie bez providera KSeF (np. firma zagraniczna, import z katalogu):
			# KOD I wskazuje fakturę wystawcy - środowisko QR z providera KSeF innej firmy w bazie (#10)
			provider = self.env["communication.provider.ksef"].sudo().search([], order="id desc", limit=1)
			if not provider:
				return None

		if not provider:
			raise UserError(
				_("Brak skonfigurowanego providera KSeF dla tej firmy.")
			)

		return provider.get_qr_base_url()

	# -------------------------------------------------------------------------
	# BUDOWA URL KOD I (ONLINE)
	# -------------------------------------------------------------------------

	def _build_ksef_qr_invoice_url(self):
		"""
		Buduje pełny URL KOD I dla faktury ONLINE.

		Format:
		{base_url}/invoice/{NIP}/{DD-MM-RRRR}/{SHA256_BASE64URL}
		
		Dla faktur wychodzących (out_invoice, out_refund):
			NIP = NIP firmy (wystawcy)
		Dla faktur przychodzących (in_invoice, in_refund):
			NIP = NIP partnera (wystawcy faktury)
		"""
		self.ensure_one()

		ksef_invoice_hash = None
		if self.ksef_issue_mode == "offline":
			ksef_invoice_hash = self._compute_ksef_invoice_hash()
			_logger.debug("OFFLINE MODE _build_ksef_qr_invoice_url ksef_invoice_hash = %s", ksef_invoice_hash)

		invoice_hash_b64 = self._get_ksef_invoice_hash_from_log(ksef_invoice_hash=ksef_invoice_hash)
		if not invoice_hash_b64:
			return None

		invoice_hash = base64_to_base64url(invoice_hash_b64)

		if not self.ksef_invoice_hash:
			self.ksef_invoice_hash = invoice_hash

		if not self.invoice_date:
			raise UserError(_("Brak daty wystawienia faktury (P_1)."))

		# ============================================================
		# ✅ POPRAWKA: WYBÓR NIP W ZALEŻNOŚCI OD KIERUNKU FAKTURY
		# ============================================================
		if self.move_type in ('out_invoice', 'out_refund'):
			# Faktura sprzedaży/wysłana – NIP wystawcy (firma)
			nip = (self.company_id.vat or "").replace("PL", "").replace("-", "")
			_logger.debug("[KSeF QR] Faktura wychodząca, używam NIP firmy: %s", nip)
		else:
			# Faktura zakupu/importowana – NIP wystawcy (partner)
			nip = (self.partner_id.vat or "").replace("PL", "").replace("-", "")
			_logger.debug("[KSeF QR] Faktura przychodząca, używam NIP partnera: %s", nip)
		
		if len(nip) != 10 or not nip.isdigit():
			raise UserError(_("Nieprawidłowy NIP sprzedawcy."))

		base_url = self._get_ksef_qr_base_url()
		if not base_url:
			return None
		date_str = self.invoice_date.strftime("%d-%m-%Y")

		url = f"{base_url}/invoice/{nip}/{date_str}/{invoice_hash}"

		self.ksef_qr_invoice_url = url
		return url

	# -------------------------------------------------------------------------
	# QR IMAGE (PNG BASE64) – WYŁĄCZNIE ON-DEMAND
	# -------------------------------------------------------------------------

	def _get_ksef_qr_image_base64(self):
		"""
		Generuje obraz QR (PNG base64) WYŁĄCZNIE w locie:
		- przy generowaniu PDF
		- przy manualnym podglądzie

		Nic nie zapisuje w bazie.
		"""
		self.ensure_one()

		url = self._build_ksef_qr_invoice_url()
		if not url:
			return None

		qr = qrcode.QRCode(
			version=1,
			error_correction=qrcode.constants.ERROR_CORRECT_L,
			box_size=6,
			border=3,
		)
		qr.add_data(url)
		qr.make(fit=True)

		img = qr.make_image(fill_color="black", back_color="white")
		buffer = BytesIO()
		img.save(buffer, format="PNG")

		return base64.b64encode(buffer.getvalue()).decode()

	# -------------------------------------------------------------------------
	# AKCJA UI – MANUALNE PRZYGOTOWANIE QR
	# -------------------------------------------------------------------------

	def action_generate_ksef_qr(self):
		"""
		Akcja użytkownika:
		- waliduje możliwość wygenerowania QR
		- NIE zapisuje obrazów
		- przygotowuje dane pod PDF / e-mail
		"""
		self.ensure_one()

		_logger.debug("AKCJA UI – MANUALNE PRZYGOTOWANIE QR :: action_generate_ksef_qr")

		#if self.ksef_issue_mode != "online":
		#	raise UserError(_("Kod QR dostępny jest tylko dla trybu ONLINE."))

		url = self._build_ksef_qr_invoice_url()

		if not url:
			raise UserError(
				_("Nie można wygenerować kodu QR – Nie mogę ustalić URL faktury KSeF.")
			)

		return {
			"type": "ir.actions.client",
			"tag": "display_notification",
			"params": {
				"title": _("KSeF"),
				"message": _(
					"Kod QR KSeF został przygotowany i będzie widoczny "
					"w wydruku PDF faktury."
					f"{url}"
				),
				"type": "success",
				"sticky": False,
			},
		}

	# -----------------------------------------------------------------------
	# na potrzeby wydruku faktury z QR
	# -----------------------------------------------------------------------
	def get_ksef_provider(self):
		"""Pobierz aktywnego providera KSeF dla tej faktury."""
		self.ensure_one()
		log = self.env["communication.log"].search(
			[
				("document_model", "=", "account.move"),
				("document_id", "=", self.id),
			],
			order="create_date desc",
			limit=1,
		)
		return log.provider_id if log else False

	def get_ksef_report_template(self):
		"""Pobierz szablon raportu z providera KSeF lub użyj domyślnego"""
		self.ensure_one()

		provider = self.get_ksef_provider()
		report = "account.report_invoice_document"

		if provider and provider.provider_model and provider.provider_config_id:
			# provider.provider_config_id to u Ciebie INT (id rekordu konfiguracji)
			provider_config = self.env[provider.provider_model].sudo().browse(provider.provider_config_id)
			if provider_config and provider_config.exists():
				# qr_report_template_id jest ir.ui.view -> .key to technical name widoku
				if provider_config.qr_report_template_id:
					report = provider_config.qr_report_template_id.key

		_logger.debug("[KSeF] get_ksef_report_template report = %s", report)
		return report

	def action_print_ksef_invoice(self):
		"""Akcja do drukowania faktury z QR KSeF"""
		self.ensure_one()

		self.action_generate_ksef_qr()

		if not self.ksef_qr_invoice_url:
			raise UserError(
				"Ta faktura nie ma wygenerowanego kodu QR KSeF. "
				"Najpierw wygeneruj kod QR poprzez menu KSeF."
			)

		provider = self.get_ksef_provider()
		if not provider:
			raise UserError("Nie skonfigurowano providera KSeF dla tej faktury.")

		report_template = self.get_ksef_report_template()

		report_action = self.env["ir.actions.report"].search(
			[
				("report_name", "=", report_template),
			],
			limit=1
		)
		if report_action:
			return report_action.report_action(self)

		# fallback (jeśli raportu nie znaleziono)
		return self.env.ref("account.account_invoices").report_action(self)


	# ===============================================================================
	# TRYB OFFLINE
	# ===============================================================================
	def action_zatwierdz_wyslanie(self):
		"""Przycisk „Zatwierdź wysłanie”: przy niedostępności lub awarii KSeF wg Latarni - wybór trybu offline
		albo wysyłki mimo to (2.45); w innym razie eksport jak dotąd."""
		self.ensure_one()
		if self.ksef_stan_latarni in ("maintenance", "failure", "total_failure"):
			return {
				"type": "ir.actions.act_window",
				"name": _("KSeF niedostępny"),
				"res_model": "ksef.wysylka.wizard",
				"view_mode": "form",
				"target": "new",
				"context": {"default_move_id": self.id},
			}
		return self.action_export_xml()

	def action_open_ksef_offline_wizard(self):
		"""Przycisk „Wystaw fakturę OFFLINE” - kreator z rodzajem trybu, zdarzeniem i uzasadnieniem (2.42)."""
		self.ensure_one()
		self._ksef_offline_wymagaj_weryfikacji()
		return {
			"type": "ir.actions.act_window",
			"name": _("Wystaw fakturę OFFLINE"),
			"res_model": "ksef.offline.wizard",
			"view_mode": "form",
			"target": "new",
			"context": {"default_move_id": self.id},
		}

	def _ksef_offline_zapis_decyzji(self, offline_log, stan_latarni):
		"""Wpis w chatterze przy wystawieniu offline - podstawa wystawienia w danym trybie (2.43):
		rodzaj trybu, uzasadnienie, zdarzenie KSeF z Latarni, stan KSeF wg Latarni w chwili wystawienia, hash XML."""
		self.ensure_one()
		Zdarzenie = self.env["ksef.latarnia.zdarzenie"]
		rodzaje = dict(self._fields["ksef_offline_mode"].selection)
		stany = dict(self._fields["ksef_stan_latarni"].selection)
		zdarzenie = self.ksef_latarnia_zdarzenie_id
		wiersze = [
			(_("Rodzaj trybu"), rodzaje.get(self.ksef_offline_mode, self.ksef_offline_mode)),
			(_("Uzasadnienie"), self.ksef_offline_reason),
		]
		if zdarzenie:
			zrodlo = (_("ID zdarzenia w Latarni: %s") % zdarzenie.event_id) if zdarzenie.event_id else _("wpis ręczny")
			srodowisko = dict(zdarzenie._fields["environment"].selection).get(zdarzenie.environment)
			wiersze.append((_("Zdarzenie KSeF (Latarnia)"), "%s (%s, %s)" % (
				Zdarzenie._ksef_opis_zdarzenia(zdarzenie), zrodlo, srodowisko)))
		stan, opis = stan_latarni
		if stan:
			wiersze.append((_("Stan KSeF wg Latarni w chwili wystawienia"),
				"%s – %s" % (stany.get(stan, stan), opis) if opis else stany.get(stan, stan)))
		wiersze.append((_("Hash XML (SHA-256)"), offline_log.ksef_invoice_hash))
		return Markup("<p><strong>%s</strong></p><ul>%s</ul>") % (
			_("Wystawienie faktury w trybie OFFLINE (KSeF) – zapis decyzji"),
			Markup("").join(Markup("<li>%s: %s</li>") % (etykieta, escape(wartosc or "-")) for etykieta, wartosc in wiersze),
		)

	def _ksef_offline_wymagaj_weryfikacji(self):
		"""Jak „Zatwierdź wysłanie”: wystawienie offline dopiero po poprawnej weryfikacji faktury (2.52)."""
		if self.xsd_validation_state != "valid":
			raise UserError(_(
				"Faktura nie jest zweryfikowana. Najpierw użyj przycisku „Wymaga Weryfikacji” – fakturę w trybie "
				"OFFLINE można wystawić dopiero po poprawnej weryfikacji."))

	def action_issue_ksef_offline(self):
		self.ensure_one()

		# Warunki wystawienia (2.41)
		if self.move_type not in ("out_invoice", "out_refund"):
			raise UserError(_("Tryb OFFLINE dotyczy wyłącznie faktur sprzedaży."))
		if self.state != "posted":
			raise UserError(_("Fakturę w trybie OFFLINE można wystawić dopiero po zaksięgowaniu."))
		if self.ksef_number:
			raise UserError(_("Faktura ma już numer KSeF."))
		self._ksef_offline_wymagaj_weryfikacji()

		# ---------------------------------------------------------
		# 1. Tryb wystawienia
		# ---------------------------------------------------------
		if self.ksef_issue_mode != "online":
			raise UserError(
				_("Tryb OFFLINE można zastosować tylko dla faktury w trybie ONLINE.")
			)

		# ---------------------------------------------------------
		# 2. Sprawdź, czy OFFLINE już nie istnieje
		# ---------------------------------------------------------
		existing_offline = self.env["communication.log"].search(
			[
				('company_id', '=', self.company_id.id ),
				("document_model", "=", "account.move"),
				("document_id", "=", self.id),
				("provider_id.provider_type", "=", "ksef"),
				("state", "in", ("offline_pending", "error" )),
			],
		).filtered(
			# Błąd zwykłej wysyłki online nie jest procesem offline - tylko log offline (2.39)
			lambda log: log.state == "offline_pending" or (log.context_json or {}).get("offline_mode")
		)

		if existing_offline:
			raise UserError(
				_("Dla tej faktury istnieje już aktywny proces OFFLINE.")
			)

		# ---------------------------------------------------------
		# 3. Ostatnia próba ONLINE
		# ---------------------------------------------------------
		last_online_log = self.env["communication.log"].search(
			[
				("document_model", "=", "account.move"),
				("document_id", "=", self.id),
				("provider_id.provider_type", "=", "ksef"),
			],
			order="id desc",
			limit=1,
		)

		#if not last_online_log:
		#	raise UserError(
		#		_("Brak wcześniejszej próby wysyłki do KSeF. "
		#		  "Tryb OFFLINE można zastosować wyłącznie po nieudanej próbie ONLINE.")
		#	)

		if last_online_log.state in ("sent", "received"):
			raise UserError(
				_("Faktura została już skutecznie wysłana do KSeF.")
			)

		# ---------------------------------------------------------
		# 4. Dane decyzji OFFLINE
		# ---------------------------------------------------------
		if not self.ksef_offline_mode:
			raise UserError(_("Wybierz rodzaj trybu OFFLINE (KSeF)."))

		if not self.ksef_offline_reason:
			raise UserError(_("Podaj uzasadnienie wystawienia w trybie OFFLINE."))

		kategoria = KSEF_TRYB_KATEGORIA.get(self.ksef_offline_mode)
		if kategoria and not self.ksef_latarnia_zdarzenie_id:
			raise UserError(_(
				"Wskaż zdarzenie KSeF (niedostępność lub awarię) z rejestru Latarni KSeF. Gdy go brak, dodaj wpis "
				"ręczny w Faktury → Konfiguracja → Komunikaty Latarni KSeF."))
		if kategoria and self.ksef_latarnia_zdarzenie_id.category != kategoria:
			raise UserError(_("Wskazane zdarzenie KSeF nie pasuje do rodzaju trybu OFFLINE."))

		# Bez wcześniejszej próby online (brak logu z XML): XML powstaje teraz i jest zamrażany w logu offline (2.41)
		dane_xml = None
		if not last_online_log.file_data:
			dane_xml = self._ksef_przygotuj_xml()
			last_online_log = self.env["communication.log"]

		# Zamrażany XML musi być zgodny z XSD - stan weryfikacji mógł się zdezaktualizować, a KOD I liczony jest
		# z tego XML; KSeF odrzuciłby fakturę dopiero przy dosłaniu, być może po terminie (2.52)
		if dane_xml:
			szablon, xml_zamrazany = dane_xml[0], dane_xml[2]
		else:
			szablon, xml_zamrazany = last_online_log.template_id, self._ksef_log_xml_bytes(last_online_log)
		bledy = self._ksef_bledy_xsd(xml_zamrazany, szablon or None)
		if bledy:
			raise UserError(_("XML faktury nie jest zgodny ze schemą XSD – wystawienie w trybie OFFLINE zatrzymane. "
				"Popraw fakturę i zweryfikuj ją ponownie.\n\n%s") % "\n".join("• %s" % b for b in bledy))

		# Stan KSeF wg Latarni w chwili wystawienia - do zapisu decyzji w chatterze (2.43)
		stan_latarni = (self.ksef_stan_latarni, self.ksef_stan_latarni_opis)

		# ---------------------------------------------------------
		# 5. Utrwalenie decyzji na fakturze
		# ---------------------------------------------------------
		self.write({
			"ksef_issue_mode": "offline",
		})

		# ---------------------------------------------------------
		# 6. Delegacja do procesu OFFLINE
		# ---------------------------------------------------------
		offline_log = self.env["communication.provider.ksef.offline"].issue_offline(
			invoice=self,
			origin_log=last_online_log,
			offline_mode=self.ksef_offline_mode,
			reason=self.ksef_offline_reason,
			zdarzenie=self.ksef_latarnia_zdarzenie_id,
			dane_xml=dane_xml,
		)

		# ---------------------------------------------------------
		# 7. Audyt (opcjonalny, ale polecany)
		# ---------------------------------------------------------
		self.message_post(body=self._ksef_offline_zapis_decyzji(offline_log, stan_latarni))

		# ---------------------------------------------------------
		# 8. UX – odśwież formularz
		# ---------------------------------------------------------
		return {
			"type": "ir.actions.client",
			"tag": "reload",
		}



	# --- Korekta techniczna faktury offline (#27, etap 6, 2.54; ksef-docs offline/korekta-techniczna.md) ----------
	# Faktura offline odrzucona przez KSeF z przyczyn technicznych - ponowna wysyłka poprawionego XML (ta sama treść)
	# z offlineMode: true i hashOfCorrectedInvoice = skrót pierwotnej faktury offline, w sesji interaktywnej.

	ksef_korekta_techniczna_mozliwa = fields.Boolean(
		string="Korekta techniczna KSeF możliwa", compute="_compute_ksef_korekta_techniczna_mozliwa")

	@api.depends("ksef_issue_mode", "ksef_number", "ksef_log_id.state", "ksef_log_id.context_json",
		"ksef_log_id.provider_message")
	def _compute_ksef_korekta_techniczna_mozliwa(self):
		for move in self:
			move.ksef_korekta_techniczna_mozliwa = bool(move._ksef_log_odrzucony_offline())

	def _ksef_log_odrzucony_offline(self):
		"""Log dosłania faktury offline odrzuconej przez KSeF (błąd merytoryczny, nie wyczerpanie prób) - albo pusty."""
		self.ensure_one()
		log = self.ksef_log_id.sudo()
		if (self.ksef_issue_mode != "offline" or self.ksef_number or not log or log.state != "error"
				or log.direction != "export"
				or (log.context_json or {}).get("offline_mode") not in ("offline24", "offline", "awaryjny")
				or (log.provider_message or "").startswith(("Max retries", "KSeF failed after"))):
			return self.env["communication.log"]
		return log

	def _ksef_korekta_techniczna_warunki(self):
		self.ensure_one()
		log = self._ksef_log_odrzucony_offline()
		if not log:
			raise UserError(_("Korekta techniczna dotyczy wyłącznie faktury wystawionej w trybie OFFLINE, odrzuconej "
				"przez KSeF i bez numeru KSeF."))
		if self.xsd_validation_state != "valid":
			raise UserError(_("Faktura nie jest zweryfikowana. Popraw przyczynę odrzucenia, użyj przycisku „Wymaga "
				"Weryfikacji”, a po poprawnej weryfikacji wyślij korektę techniczną."))
		return log

	def action_open_ksef_korekta_techniczna_wizard(self):
		self.ensure_one()
		self._ksef_korekta_techniczna_warunki()
		return {
			"type": "ir.actions.act_window",
			"name": _("Korekta techniczna KSeF"),
			"res_model": "ksef.korekta.techniczna.wizard",
			"view_mode": "form",
			"target": "new",
			"context": {"default_move_id": self.id},
		}

	def action_ksef_korekta_techniczna(self):
		"""Nowy XML z szablonu (zgodny z XSD, inny niż odrzucony), nowy log offline ze skrótem pierwotnej faktury;
		odrzucony log - zastąpiony. Wysyłka: monitor offline i kolejka (2.53)."""
		self.ensure_one()
		odrzucony = self._ksef_korekta_techniczna_warunki()
		kontekst = odrzucony.context_json or {}
		# skrót faktury pierwotnej (tej, którą otrzymał klient) - także przy kolejnej korekcie po odrzuceniu poprzedniej
		pierwotny = kontekst.get("hash_of_corrected_invoice") or odrzucony.ksef_invoice_hash
		if not pierwotny:
			raise UserError(_("Brak skrótu pierwotnej faktury offline w logu – korekta techniczna niemożliwa."))

		dane_xml = self._ksef_przygotuj_xml()
		szablon, xml_bytes = dane_xml[0], dane_xml[2]
		bledy = self._ksef_bledy_xsd(xml_bytes, szablon or None)
		if bledy:
			raise UserError(_("XML faktury nie jest zgodny ze schemą XSD – korekta techniczna zatrzymana.\n\n%s")
				% "\n".join("• %s" % b for b in bledy))
		nowy = base64.b64encode(hashlib.sha256(xml_bytes).digest()).decode()
		if nowy in (odrzucony.ksef_invoice_hash, pierwotny):
			raise UserError(_("XML faktury jest identyczny z odrzuconym – nic nie zostało poprawione. Usuń przyczynę "
				"odrzucenia (np. w szablonie XML), zweryfikuj fakturę i ponów korektę techniczną."))

		nowy_log = self.env["communication.provider.ksef.offline"].issue_offline(
			invoice=self,
			origin_log=self.env["communication.log"],
			offline_mode=kontekst.get("offline_mode"),
			reason=self.ksef_offline_reason or kontekst.get("offline_reason"),
			zdarzenie=self.ksef_latarnia_zdarzenie_id,
			dane_xml=dane_xml,
		)
		nowy_log.sudo().context_json = dict(nowy_log.context_json or {}, origin_log_id=odrzucony.id,
			korekta_techniczna_log_id=odrzucony.id, hash_of_corrected_invoice=pierwotny)
		odrzucony.write({"state": "superseded", "status": "warning",
			"provider_status": "Zastąpiony korektą techniczną (log %s)" % nowy_log.id})

		self.message_post(body=Markup("<p><strong>%s</strong></p><ul>%s</ul>") % (
			_("Korekta techniczna faktury offline (KSeF)"),
			Markup("").join(Markup("<li>%s: %s</li>") % (etykieta, escape(wartosc or "-")) for etykieta, wartosc in (
				(_("Przyczyna odrzucenia"), odrzucony.provider_message),
				(_("Skrót faktury pierwotnej (hashOfCorrectedInvoice)"), pierwotny),
				(_("Skrót poprawionego XML (SHA-256)"), nowy),
				(_("Wysyłka"), _("monitor offline, gdy KSeF dostępny")),
			))))
		return {"type": "ir.actions.client", "tag": "reload"}

#EoF
