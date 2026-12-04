# -*- coding: utf-8 -*-
# vim: tabstop=4 softtabstop=0 shiftwidth=4 smarttab expandtab fileformat=unix
#################################################################################
#
# Odoo, Open ERP Source Management Solution
# Copyright (C) 2017-2027 Hadron for Business sp. z o.o. (http://hadronforbusiness.com)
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
#   Provider LocalDir – zapis/odczyt plików XML/JSON na lokalnym dysku
#   W pełni zgodny z bazowym modelem communication.provider
#################################################################################
import os
import base64
import json
import logging
import uuid
from datetime import datetime
import fnmatch
import re
import errno
import shutil
from functools import partial

from lxml import etree

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .ksef_secrets import log_error
_logger = logging.getLogger(__name__)

# rozbudowa
# W communication_log.py - rozszerzamy model o nowe metody
class CommunicationLog(models.Model):
	_inherit = "communication.log"
	
	# -------------------------------------------------------------------------
	# AKCJE SPECJALNE DLA LOCALDIR
	# -------------------------------------------------------------------------
	
	def action_send_localdir(self):
		"""Zgodność przy aktualizacji modułu: widok w bazie może jeszcze zawierać
		dawny przycisk "Wyślij do LocalDir" (usunięty w 2.1) i jest walidowany przed
		przeładowaniem pliku widoku. Wysyłka jak "Wyślij teraz"."""
		return self.action_send_manual()

	def action_check_localdir_status(self):
		"""Sprawdza status dokumentu w LocalDir"""
		self.ensure_one()
		
		# Walidacja
		if not self.provider_id:
			raise UserError("Log nie ma przypisanego providera")
		
		if self.provider_id.provider_type != 'localdir':
			raise UserError("Ta akcja jest tylko dla providerów typu 'localdir'")
		
		# Sprawdź status przez providera
		try:
			success = self.provider_id.get_status(self)
			
			if success and self.payload_response:
				# Parsuj odpowiedź
				import json
				try:
					status_info = json.loads(self.payload_response)
					message = f"Status: {status_info.get('status', 'unknown')}"
					
					if status_info.get('file_exists'):
						message += f"\nPlik istnieje: {status_info.get('file_path')}"
						message += f"\nRozmiar: {status_info.get('file_size', 0)} bajtów"
				except:
					message = "Status sprawdzony"
				
				return {
					'type': 'ir.actions.client',
					'tag': 'display_notification',
					'params': {
						'title': 'Status LocalDir',
						'message': message,
						'type': 'info',
						'sticky': True,
					}
				}
			else:
				raise UserError("Nie udało się sprawdzić statusu")
				
		except Exception as e:
			log_error(_logger, "Błąd sprawdzania statusu LocalDir dla logu %s: %s", self.id, e)
			raise UserError(f"Błąd sprawdzania statusu: {str(e)}")
	
# communication_provider_localdir.py
class CommunicationProviderLocalDir(models.Model):
	_name = "communication.provider.localdir"
	_description = "Local Directory Provider"

	company_id = fields.Many2one(
		'res.company',
		string='Firma',
		required=True,  # <-- wymagane
		default=lambda self: self.env.company,
		ondelete='cascade'
	)
	
	# -------------------------------------------------------------------------
	# IDENTYFIKACJA
	# -------------------------------------------------------------------------
	name = fields.Char(string="Nazwa konfiguracji", required=True)
	code = fields.Char(string="Kod", required=True)
	active = fields.Boolean(string="Aktywny", default=True)
	
	# -------------------------------------------------------------------------
	# KONFIGURACJA ŚCIEŻEK
	# -------------------------------------------------------------------------
	output_path = fields.Char(
		string="Ścieżka wyjściowa",
		required=True,
		help="Katalog, do którego zapisywane będą dokumenty eksportowane"
	)
	
	input_path = fields.Char(
		string="Ścieżka wejściowa",
		help="Katalog, z którego importowane będą dokumenty. "
			 "Puste = tylko eksport."
	)
	
	# -------------------------------------------------------------------------
	# OPCJE ZAPISU
	# -------------------------------------------------------------------------
	file_naming = fields.Selection([
		('original', 'Oryginalna nazwa z logu'),
		('timestamp', 'Znacznik czasowy'),
		('uuid', 'Unikalny UUID'),
		('document_id', 'ID dokumentu'),
	],
		string="Nazewnictwo plików",
		default='original',
		help="Jak nazywać zapisywane pliki"
	)
	
	subdirectory_format = fields.Char(
		string="Format podkatalogów",
		default="%Y/%m/%d",
		help="Format podkatalogów np. %Y/%m/%d → 2023/12/08"
	)
	
	overwrite_existing = fields.Boolean(
		string="Nadpisuj istniejące",
		default=False,
		help="Nadpisz plik jeśli już istnieje"
	)
	
	auto_create_dirs = fields.Boolean(
		string="Twórz katalogi automatycznie",
		default=True
	)
	
	# -------------------------------------------------------------------------
	# OPCJE IMPORTU
	# -------------------------------------------------------------------------
	import_pattern = fields.Char(
		string="Wzorzec importu",
		default="*.xml",
		help="Wzorzec plików do importu, np. *.xml lub faktura_*.xml"
	)
	
	delete_after_import = fields.Boolean(
		string="Usuń po imporcie",
		default=False,
		help="Usuń plik po pomyślnym zaimportowaniu zamiast przenosić go do katalogu przetworzonych"
	)

	import_enabled = fields.Boolean(
		string="Import automatyczny",
		default=False,
		help="Zadanie CRON regularnie sprawdza katalog wejściowy i importuje nowe faktury XML KSeF"
	)

	import_template_id = fields.Many2one(
		'xml.export.template',
		string="Szablon importu faktur",
		help="Szablon importu faktur KSeF (FA(3)) - ten sam mechanizm co przy pobieraniu faktur z KSeF"
	)

	processed_subdir = fields.Char(
		string="Katalog przetworzonych",
		default="processed",
		help="Podkatalog katalogu wejściowego, do którego trafiają pliki po imporcie (także duplikaty)"
	)

	error_subdir = fields.Char(
		string="Katalog błędów",
		default="error",
		help="Podkatalog katalogu wejściowego, do którego trafiają pliki, których nie udało się zaimportować"
	)

	tmp_path_warning = fields.Boolean(
		string="Katalog w /tmp",
		compute="_compute_tmp_path_warning",
		help="Ścieżka wyjściowa lub wejściowa leży w /tmp albo /var/tmp",
	)

	# -------------------------------------------------------------------------
	# KATALOGI TYMCZASOWE (/tmp, /var/tmp)
	# -------------------------------------------------------------------------
	TMP_ROOTS = ('/tmp', '/var/tmp')

	@api.depends('output_path', 'input_path')
	def _compute_tmp_path_warning(self):
		for rec in self:
			rec.tmp_path_warning = any(
				rec._tmp_root(path) for path in (rec.output_path, rec.input_path)
			)

	@classmethod
	def _tmp_root(cls, path):
		"""Zwraca /tmp lub /var/tmp, jeśli ścieżka leży w takim katalogu."""
		if not path:
			return None
		norm = os.path.normpath(path)
		for root in cls.TMP_ROOTS:
			if norm == root or norm.startswith(root + '/'):
				return root
		return None

	@staticmethod
	def _tmp_mount_info(mount_point):
		"""Stan montowania katalogu w przestrzeni nazw procesu Odoo.

		Odczyt z /proc/self/mountinfo: czy systemd podstawił prywatny katalog
		(PrivateTmp) i czy to tmpfs (pamięć RAM). Brak danych -> pusty słownik.
		"""
		info = {}
		try:
			with open('/proc/self/mountinfo', encoding='utf-8') as f:
				for line in f:
					left, _sep, right = line.partition(' - ')
					fields_left = left.split()
					if len(fields_left) < 5 or fields_left[4] != mount_point:
						continue
					# ostatni wpis dla punktu montowania jest aktywny
					info = {
						'private': 'systemd-private-' in fields_left[3],
						'tmpfs': right.split()[0] == 'tmpfs' if right else False,
					}
		except OSError:
			return {}
		return info

	def _tmp_path_warnings(self):
		"""Lista ostrzeżeń (nazwa, opis) dla ścieżek w /tmp lub /var/tmp."""
		self.ensure_one()
		warnings = []
		for label, path in (("Ścieżka wyjściowa", self.output_path), ("Ścieżka wejściowa", self.input_path)):
			root = self._tmp_root(path)
			if not root:
				continue
			mount = self._tmp_mount_info(root)
			if mount.get('private'):
				warnings.append((label, _(
					"%s: usługa Odoo ma prywatny %s (PrivateTmp) - katalog nie jest widoczny "
					"poza Odoo i znika przy restarcie usługi"
				) % (path, root)))
				continue
			details = [_(
				"pliki nieużywane dłużej niż kilka dni mogą być usuwane przez "
				"systemd-tmpfiles; katalog jest widoczny dla innych użytkowników serwera"
			)]
			if mount.get('tmpfs'):
				details.append(_("%s jest w pamięci RAM (tmpfs) i znika przy restarcie serwera") % root)
			warnings.append((label, "%s: %s" % (path, "; ".join(details))))
		return warnings
	
	# -------------------------------------------------------------------------
	# METODY PLUGINU (WYMAGANE!)
	# -------------------------------------------------------------------------
	
	def send_document(self, log):
		"""
		Wysyła dokument (zapisuje do katalogu).
		
		Args:
			log: communication.log z danymi do wysłania
			
		Returns:
			bool: True jeśli sukces, False jeśli błąd
		"""
		_logger.debug("[LocalDir] Wysyłka logu %s do %s", log.id, self.output_path)
		
		try:
			# 1. Sprawdź czy są dane do wysłania
			if not log.file_data:
				_logger.error("[LocalDir] Log %s nie ma danych pliku", log.id)
				self._mark_localdir_failed(log, "Brak danych pliku do wysłania")
				return False
			
			# 2. Przygotuj ścieżkę
			file_path = self._prepare_file_path(log)
			
			# 3. Zapis pliku
			saved_path = self._save_file(log.file_data, file_path)
			
			if saved_path:
				# 4. Aktualizuj log - zapis do katalogu kończy operację
				self._mark_localdir_completed(log, saved_path)
				_logger.info("[LocalDir] Zapisano plik: %s", saved_path)
				return True
			else:
				self._mark_localdir_failed(log, f"Błąd zapisu do {file_path}")
				return False
				
		except Exception as e:
			log_error(_logger, "[LocalDir] Błąd wysyłki logu %s: %s", log.id, e)
			self._mark_localdir_failed(log, f"Błąd wysyłki LocalDir: {str(e)}")
			return False

	@staticmethod
	def _mark_localdir_completed(log, file_path):
		"""Zapis pliku jest jedynym krokiem wysyłki LocalDir - brak potwierdzenia
		z zewnątrz, więc po zapisie log jest od razu zakończony. Pola ksef_operation
		i ksef_status są wspólne dla logów (przycisk "Wyślij teraz", kolumna statusu
		na liście, stan procesu na fakturze)."""
		log.mark_sent(external_id=file_path)
		log.write({
			# faktyczna nazwa w katalogu (nazewnictwo providera, sufiks _1 przy kolizji)
			"file_name": os.path.basename(file_path),
			"ksef_operation": "completed",
			"ksef_next_operation": "none",
			"ksef_status": "success",
			"payload_response": f"Zapisano do: {file_path}",
			"provider_message": False,
		})
		CommunicationProviderLocalDir._mark_move_sent(log, "success")

	@staticmethod
	def _mark_localdir_failed(log, msg):
		log.mark_error(msg, operation="send")
		log.write({
			"ksef_operation": "failed",
			"ksef_status": "failed",
		})
		CommunicationProviderLocalDir._mark_move_sent(log, "error")

	@staticmethod
	def _mark_move_sent(log, state):
		"""Krok "Wysłanie" na osi czasu faktury (ksef_sent_state / ksef_sent_date).
		Kroki przyjęcia i UPO nie dotyczą LocalDir - brak odpowiedzi z zewnątrz."""
		if log.direction != "export" or log.document_model != "account.move" or not log.document_id:
			return
		move = log.env["account.move"].sudo().browse(log.document_id).exists()
		if move:
			move.write({
				"ksef_sent_state": state,
				"ksef_sent_date": fields.Datetime.now(),
			})
	
	def authenticate(self, **kwargs):
		"""
		LocalDir nie wymaga autoryzacji.
		Zwraca zawsze True.
		"""
		_logger.debug("[LocalDir] authenticate (brak autoryzacji)")
		return True
	
	def get_status(self, log):
		"""
		Sprawdza status dokumentu w LocalDir.
		Weryfikuje czy plik istnieje w systemie plików.
		"""
		_logger.debug("[LocalDir] Sprawdzanie statusu dla logu %s", log.id)
		
		try:
			if not log.external_id:
				# Brak ścieżki - dokument nie został wysłany
				status_info = {
					'status': 'not_sent',
					'message': 'Dokument nie został wysłany',
					'timestamp': fields.Datetime.now().isoformat(),
				}
			else:
				# Sprawdź czy plik istnieje
				file_path = log.external_id
				file_exists = os.path.exists(file_path)
				
				status_info = {
					'status': 'exists' if file_exists else 'missing',
					'file_path': file_path,
					'file_exists': file_exists,
					'timestamp': fields.Datetime.now().isoformat(),
				}
				
				if file_exists:
					# Dodaj informacje o pliku
					stat_info = os.stat(file_path)
					status_info.update({
						'file_size': stat_info.st_size,
						'modified_date': datetime.fromtimestamp(stat_info.st_mtime).isoformat(),
					})
			
			# Aktualizuj log
			log.mark_status_checked(json.dumps(status_info))
			return True
			
		except Exception as e:
			log_error(_logger, "[LocalDir] Błąd sprawdzania statusu: %s", e)
			log.mark_error(f"Błąd sprawdzania statusu: {str(e)}", operation="status")
			return False
	
	# Numer KSeF w nazwie pliku, np. 7491003186-20251222-010040BD5D51-78
	KSEF_NUMBER_RE = re.compile(r'\d{10}-\d{8}-[0-9A-F]{12}-[0-9A-F]{2}', re.IGNORECASE)

	def fetch_documents(self, channel):
		"""
		Importuje faktury XML KSeF z katalogu wejściowego.

		Każdy plik jest przetwarzany osobno (savepoint): błąd jednego pliku nie
		przerywa importu pozostałych. Pliki są przenoszone do katalogu przetworzonych
		lub błędów dopiero po zatwierdzeniu transakcji (postcommit) - wycofanie
		transakcji pozostawia pliki do ponownego importu.

		Returns:
			list: utworzone rekordy communication.log
		"""
		logs, _stats = self._import_directory()
		return logs

	def _import_directory(self):
		"""Import katalogu wejściowego. Zwraca (lista logów, statystyki)."""
		self.ensure_one()
		stats = {'imported': 0, 'duplicate': 0, 'error': 0}
		if not self.input_path:
			_logger.debug("[LocalDir] Brak input_path - pomijam import")
			return [], stats

		if not os.path.isdir(self.input_path):
			_logger.warning("[LocalDir] Katalog nie istnieje: %s", self.input_path)
			return [], stats

		# Bez prawa zapisu do katalogu pliku nie da się przenieść ani usunąć -
		# byłby importowany (jako duplikat) przy każdym uruchomieniu.
		if not os.access(self.input_path, os.R_OK | os.W_OK | os.X_OK):
			_logger.error(
				"[LocalDir] Brak prawa odczytu/zapisu do katalogu %s dla użytkownika systemowego Odoo - import pominięty",
				self.input_path,
			)
			return [], stats

		provider = self._get_communication_provider()
		if not provider:
			_logger.error("[LocalDir] Brak providera komunikacji powiązanego z konfiguracją %s", self.name)
			return [], stats

		pattern = self.import_pattern or '*.xml'
		filenames = sorted(
			f for f in fnmatch.filter(os.listdir(self.input_path), pattern)
			if os.path.isfile(os.path.join(self.input_path, f))
		)

		imported_logs = []
		for filename in filenames:
			log, result = self._import_file(os.path.join(self.input_path, filename), provider)
			stats[result] += 1
			if log:
				imported_logs.append(log)

		if filenames:
			_logger.info(
				"[LocalDir] Import z %s: zaimportowano %s, duplikaty %s, błędy %s",
				self.input_path, stats['imported'], stats['duplicate'], stats['error'],
			)
		return imported_logs, stats

	def _get_communication_provider(self):
		"""Rekord communication.provider wskazujący na tę konfigurację LocalDir."""
		self.ensure_one()
		return self.env['communication.provider'].search([
			('provider_type', '=', 'localdir'),
			('provider_config_id', '=', self.id),
		], limit=1)

	def _import_file(self, file_path, provider):
		"""
		Importuje pojedynczy plik XML KSeF jako fakturę.

		Returns:
			tuple: (communication.log lub None, 'imported' | 'duplicate' | 'error')
		"""
		filename = os.path.basename(file_path)
		log = None
		try:
			with open(file_path, 'rb') as f:
				file_content = f.read()

			match = self.KSEF_NUMBER_RE.search(filename)
			with self.env.cr.savepoint():
				log = self.env['communication.log'].create({
					'direction': 'import',
					'operation': 'fetch',
					'state': 'draft',
					'status': 'success',
					'provider_id': provider.id,
					'company_id': self.company_id.id,
					'file_name': filename,
					'file_data': base64.b64encode(file_content).decode(),
					'ksef_invoice_number': match.group(0).upper() if match else False,
					'message': _("Import z katalogu lokalnego: %s") % file_path,
				})

			with self.env.cr.savepoint():
				firma = self._ksef_firma_importu(file_content)
				if firma != self.company_id:
					log.write({
						'company_id': firma.id,
						'message': _("Import z katalogu lokalnego: %(path)s - faktura dla firmy %(firma)s (NIP nabywcy)") % {
							'path': file_path, 'firma': firma.name},
					})
				self._check_not_own_sales_invoice(file_content, firma)
				existed_before = log._find_existing_imported_move(log._ksef_xml_hash(file_content))
				invoice = log.with_company(firma).action_restore_ksef_invoice()

			if existed_before:
				log.write({
					'receive_date': fields.Datetime.now(),
					'message': _("Faktura już istnieje (%s) - plik pominięty: %s") % (existed_before.display_name, file_path),
				})
				result = 'duplicate'
			else:
				log.write({'receive_date': fields.Datetime.now()})
				_logger.info("[LocalDir] Zaimportowano %s jako fakturę %s w firmie %s (log %s)", filename, invoice.display_name, invoice.company_id.name, log.id)
				result = 'imported'
			self._move_after_commit(file_path, self.processed_subdir, delete=self.delete_after_import)
			return log, result

		except Exception as e:
			message = str(e.args[0]) if getattr(e, 'args', None) else str(e)
			_logger.warning("[LocalDir] Nie zaimportowano pliku %s: %s", file_path, message)
			if log:
				try:
					with self.env.cr.savepoint():
						log.mark_error(_("Import z katalogu nie powiódł się (%s): %s") % (filename, message), operation='fetch')
				except Exception as mark_exc:
					log_error(_logger, "[LocalDir] Nie udało się zapisać błędu w logu %s: %s", log.id, mark_exc)
			self._move_after_commit(file_path, self.error_subdir)
			return log, 'error'

	def _ksef_firma_importu(self, xml_bytes):
		"""Firma, do której trafi faktura: ta, na którą ją wystawiono (NIP nabywcy).

		Katalog może zawierać faktury kilku firm. Firma konfiguracji ma pierwszeństwo, gdy jej NIP
		pasuje; bez NIP-u nabywcy w XML - firma konfiguracji (kontrola w action_restore_ksef_invoice).
		"""
		try:
			root = etree.fromstring(xml_bytes)
		except etree.XMLSyntaxError as e:
			raise UserError(_("Nieprawidłowy XML: %s") % e)
		Log = self.env['communication.log']
		if not Log._ksef_nip_nabywcow(root):
			return self.company_id
		firma = Log._ksef_firma_nabywcy(root, preferowana=self.company_id)
		if not firma:
			raise UserError(_(
				"Nabywca w fakturze (NIP / VAT UE %s) nie jest żadną firmą w Odoo - plik pominięty."
			) % ", ".join(Log._ksef_nip_nabywcow(root)))
		if firma != self.company_id and not self.env.su and firma not in self.env.user.company_ids:
			raise UserError(_(
				"Faktura jest wystawiona na firmę %(firma)s, do której użytkownik %(user)s nie ma dostępu."
			) % {'firma': firma.name, 'user': self.env.user.name})
		return firma

	def _check_not_own_sales_invoice(self, xml_bytes, company=None):
		"""Odrzuca plik, w którym sprzedawcą (Podmiot1) jest firma, do której trafia faktura."""
		company = company or self.company_id
		try:
			root = etree.fromstring(xml_bytes)
		except etree.XMLSyntaxError as e:
			raise UserError(_("Nieprawidłowy XML: %s") % e)
		seller_nip = root.xpath(
			"string(//*[local-name()='Podmiot1']/*[local-name()='DaneIdentyfikacyjne']/*[local-name()='NIP'])"
		)
		company_nip = re.sub(r'\D', '', company.vat or '')
		if seller_nip and company_nip and re.sub(r'\D', '', seller_nip) == company_nip:
			raise UserError(_(
				"Sprzedawcą w pliku jest firma %s (NIP %s) - to faktura sprzedaży, nie zakupu."
			) % (company.name, seller_nip))

	def _move_after_commit(self, file_path, subdir, delete=False):
		"""Przenosi (lub usuwa) plik po zatwierdzeniu transakcji."""
		if delete:
			self.env.cr.postcommit.add(partial(self._safe_remove, file_path))
			return
		target_dir = os.path.join(os.path.dirname(file_path), subdir or 'processed')
		self.env.cr.postcommit.add(partial(self._safe_move, file_path, target_dir))

	@staticmethod
	def _safe_move(file_path, target_dir):
		try:
			os.makedirs(target_dir, exist_ok=True)
			target = os.path.join(target_dir, os.path.basename(file_path))
			base, ext = os.path.splitext(target)
			counter = 1
			while os.path.exists(target):
				target = f"{base}_{counter}{ext}"
				counter += 1
			try:
				os.rename(file_path, target)
			except OSError as e:
				if e.errno != errno.EXDEV:
					raise
				# Inny system plików: kopia, a kopię usuń, jeśli oryginału nie da się usunąć
				shutil.copy2(file_path, target)
				try:
					os.remove(file_path)
				except OSError:
					os.remove(target)
					raise
		except Exception as e:
			log_error(_logger, "[LocalDir] Nie udało się przenieść pliku %s do %s: %s", file_path, target_dir, e)

	@staticmethod
	def _safe_remove(file_path):
		try:
			os.remove(file_path)
		except Exception as e:
			log_error(_logger, "[LocalDir] Nie udało się usunąć pliku %s: %s", file_path, e)

	def action_import_now(self):
		"""Przycisk: natychmiastowy import z katalogu wejściowego."""
		self.ensure_one()
		if not self.input_path:
			raise UserError(_("Ustaw katalog wejściowy (Ścieżka wejściowa)."))
		if not os.path.isdir(self.input_path):
			raise UserError(_("Katalog wejściowy nie istnieje: %s") % self.input_path)
		if not os.access(self.input_path, os.R_OK | os.W_OK | os.X_OK):
			raise UserError(_(
				"Użytkownik systemowy Odoo nie ma prawa odczytu/zapisu do katalogu %s "
				"(potrzebne do przenoszenia plików do katalogu przetworzonych/błędów)."
			) % self.input_path)
		if not self.import_template_id:
			raise UserError(_("Wybierz szablon importu faktur."))
		if not self._get_communication_provider():
			raise UserError(_(
				"Brak providera komunikacji dla konfiguracji %s. Utwórz go w "
				"Konfiguracja → Dostawcy Usług (typ LocalDir) i wskaż tę konfigurację."
			) % self.name)
		_logs, stats = self.with_company(self.company_id)._import_directory()
		return {
			'type': 'ir.actions.client',
			'tag': 'display_notification',
			'params': {
				'title': _("Import z katalogu"),
				'message': (
					_("Zaimportowano: %(imported)s, duplikaty: %(duplicate)s, błędy: %(error)s") % stats
					if any(stats.values()) else
					_("Brak plików pasujących do wzorca %(pattern)s w katalogu %(path)s (tak, jak widzi go proces Odoo).") % {
						'pattern': self.import_pattern or '*.xml', 'path': self.input_path,
					}
				),
				'type': 'warning' if stats['error'] else 'success',
				'sticky': bool(stats['error']),
			},
		}

	@api.model
	def _cron_import_from_directories(self):
		"""CRON: import faktur XML KSeF ze wszystkich aktywnych konfiguracji LocalDir."""
		configs = self.search([
			('import_enabled', '=', True),
			('input_path', '!=', False),
			('import_template_id', '!=', False),
		])
		for config in configs:
			try:
				config.with_company(config.company_id).fetch_documents(channel=None)
				self.env.cr.commit()
			except Exception as e:
				self.env.cr.rollback()
				log_error(_logger, "[LocalDir] Błąd importu dla konfiguracji %s: %s", config.name, e)

	def provider_test(self):
		"""Testuje konfigurację LocalDir"""
		_logger.debug("[LocalDir] Test konfiguracji: %s", self.name)
		
		test_results = []
		
		# 1. Test ścieżki wyjściowej
		if self.output_path:
			if os.path.isdir(self.output_path):
				test_results.append(("Ścieżka wyjściowa", "OK", self.output_path))
			elif self.auto_create_dirs:
				try:
					os.makedirs(self.output_path, exist_ok=True)
					test_results.append(("Ścieżka wyjściowa", "Utworzona", self.output_path))
				except OSError as e:
					test_results.append(("Ścieżka wyjściowa", "BŁĄD - nie można utworzyć", f"{self.output_path}: {e.strerror}"))
			else:
				test_results.append(("Ścieżka wyjściowa", "BŁĄD - nie istnieje", self.output_path))
		
		# 2. Test ścieżki wejściowej
		if self.input_path:
			if not os.path.isdir(self.input_path) and self.auto_create_dirs:
				try:
					os.makedirs(self.input_path, exist_ok=True)
					test_results.append(("Ścieżka wejściowa", "Utworzona", self.input_path))
				except OSError as e:
					test_results.append(("Ścieżka wejściowa", "BŁĄD - nie można utworzyć", f"{self.input_path}: {e.strerror}"))
			if not os.path.isdir(self.input_path):
				if not any(r[0] == "Ścieżka wejściowa" for r in test_results):
					test_results.append(("Ścieżka wejściowa", "BŁĄD - nie istnieje", self.input_path))
			elif not os.access(self.input_path, os.R_OK | os.W_OK | os.X_OK):
				test_results.append(("Ścieżka wejściowa", "BŁĄD - brak prawa odczytu/zapisu", self.input_path))
			else:
				if not any(r[0] == "Ścieżka wejściowa" for r in test_results):
					test_results.append(("Ścieżka wejściowa", "OK", self.input_path))
				pattern = self.import_pattern or '*.xml'
				count = len(fnmatch.filter(os.listdir(self.input_path), pattern))
				test_results.append(("Pliki do importu", "OK", f"{count} ({pattern})"))
			test_results.append((
				"Szablon importu", "OK" if self.import_template_id else "BŁĄD - nie wybrano",
				self.import_template_id.display_name if self.import_template_id else "-",
			))
			test_results.append((
				"Provider komunikacji", "OK" if self._get_communication_provider() else "BŁĄD - brak powiązania",
				"Konfiguracja → Dostawcy Usług (typ LocalDir)",
			))
		
		# Ostrzeżenia dla katalogów w /tmp i /var/tmp
		for label, message in self._tmp_path_warnings():
			test_results.append((label, "OSTRZEŻENIE", message))

		# 3. Test zapisu tymczasowego pliku
		try:
			test_content = b"Test LocalDir plugin"
			test_path = os.path.join(self.output_path or "/tmp", f"test_{uuid.uuid4().hex[:8]}.txt")
			
			with open(test_path, 'wb') as f:
				f.write(test_content)
			
			if os.path.exists(test_path):
				os.remove(test_path)
				test_results.append(("Zapis pliku", "OK", "Możliwość zapisu"))
			else:
				test_results.append(("Zapis pliku", "BŁĄD", "Nie można zapisać"))
				
		except Exception as e:
			test_results.append(("Zapis pliku", "BŁĄD", str(e)))
		
		# Formatuj wynik
		result_text = "\n".join([f"• {name}: {status} ({info})" for name, status, info in test_results])
		
		return {
			'type': 'ir.actions.client',
			'tag': 'display_notification',
			'params': {
				'title': f'Test LocalDir: {self.name}',
				'message': result_text,
				'type': 'warning' if any(t[1].startswith(('BŁĄD', 'OSTRZEŻENIE')) for t in test_results) else 'success',
				'sticky': True,
			}
		}
	
	# -------------------------------------------------------------------------
	# METODY POMOCNICZE (PRYWATNE)
	# -------------------------------------------------------------------------
	
	def _prepare_file_path(self, log):
		"""Przygotowuje pełną ścieżkę do pliku"""
		# 1. Ustal nazwę pliku
		if self.file_naming == 'original' and log.file_name:
			# bez katalogów i znaków niebezpiecznych w nazwie pliku
			filename = re.sub(r"[^\w.\-]+", "_", os.path.basename(log.file_name)).strip("_") or f"document_{log.id}.xml"
		elif self.file_naming == 'timestamp':
			timestamp = fields.Datetime.now().strftime('%Y%m%d_%H%M%S')
			filename = f"{timestamp}_{log.id}.xml"
		elif self.file_naming == 'uuid':
			filename = f"{uuid.uuid4()}.xml"
		elif self.file_naming == 'document_id':
			filename = f"doc_{log.document_id or log.id}.xml"
		else:
			filename = f"document_{log.id}.xml"
		
		# 2. Ustal podkatalogi
		base_path = self.output_path
		if self.subdirectory_format:
			subdir = fields.Datetime.now().strftime(self.subdirectory_format)
			base_path = os.path.join(base_path, subdir)
		
		# 3. Pełna ścieżka
		full_path = os.path.join(base_path, filename)
		
		# 4. Utwórz katalogi jeśli trzeba
		if self.auto_create_dirs:
			os.makedirs(os.path.dirname(full_path), exist_ok=True)
		
		return full_path
	
	def _save_file(self, file_data, file_path):
		"""Zapisuje dane do pliku. Zwraca faktyczną ścieżkę zapisu (przy kolizji
		nazw z sufiksem _1, _2, ...) albo None przy błędzie."""
		try:
			# Sprawdź czy plik już istnieje
			if os.path.exists(file_path) and not self.overwrite_existing:
				_logger.warning("[LocalDir] Plik już istnieje: %s", file_path)
				# Możesz rzucić wyjątek lub nadać inną nazwę
				counter = 1
				base, ext = os.path.splitext(file_path)
				while os.path.exists(file_path):
					file_path = f"{base}_{counter}{ext}"
					counter += 1
			
			# Zapis danych
			with open(file_path, 'wb') as f:
				f.write(base64.b64decode(file_data))
			
			return file_path
			
		except Exception as e:
			log_error(_logger, "[LocalDir] Błąd zapisu pliku %s: %s", file_path, e)
			return None
	
#EoF
