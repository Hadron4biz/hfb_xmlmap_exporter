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
"""@version 18.1.7
   @owner  Hadron for Business Sp. z o.o.
   @author Andrzej Wiśniewski (warp3r)
   @date   2026-03-07
"""
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from datetime import datetime, timedelta, date
import os
import json
import base64
import subprocess
import logging
from markupsafe import Markup, escape
from lxml import etree

from .ksef_podmiot3 import ROLA_INNA, ROLE_PODMIOTU3, linia_adresu

_logger = logging.getLogger(__name__)


# -------------------------------------------------------------------------------
# Rozbudowa do obsługi ZAL / ROZ
# -------------------------------------------------------------------------------
class SaleAdvancePaymentInv(models.TransientModel):
	_inherit = 'sale.advance.payment.inv'

	def _create_invoices(self, sale_orders):
		invoices = super()._create_invoices(sale_orders)

		_logger.debug("SaleAdvancePaymentInv _create_invoices: sale_orders %s invoices %s ", sale_orders, invoices)

		# Jeżeli to zaliczka
		if self.advance_payment_method in ('percentage', 'fixed'):
			for invoice in invoices:
				invoice.ksef_rodzaj_faktury = 'ZAL'
				invoice.order_id = sale_orders.id

				valid_lines = sale_orders.order_line.filtered(
					lambda l: not l.display_type and l.product_id
				)

				invoice.write({
					'sale_order_line_ids': [(6, 0, valid_lines.ids)]
				})

				##invoice.write({ 'sale_order_line_ids': [(6, 0, sale_orders.order_line.ids)] })
				_logger.debug("AFTER WRITE: %s", invoice.sale_order_line_ids.ids)

		return invoices


class SaleOrderLine(models.Model):
	_inherit = "sale.order.line"

	ksef_line_no = fields.Integer(
		store=True,
		copy=False,
	)

class SaleOrder(models.Model):
	_inherit = 'sale.order'

	def _create_invoices(self, grouped=False, final=False):
		moves = super()._create_invoices(grouped=grouped, final=final)

		for order in self:
			_logger.debug("SaleOrder _create_invoices: %s moves %s ", order.name, moves)
			related_moves = moves.filtered(lambda m: m.invoice_origin == order.name)

			# sprawdzamy czy istnieją ZAL
			zal_exists = self.env['account.move'].search_count([
				('order_id', '=', order.id),
				('ksef_rodzaj_faktury', '=', 'ZAL'),
				('state', '!=', 'cancel'),
				('company_id', '=', order.company_id.id),
			]) > 0

			for move in related_moves:
				move.order_id = order.id
				move.write({ 'sale_order_line_ids': [(6, 0, order.order_line.ids)] })
				_logger.debug("AFTER WRITE: %s", move.sale_order_line_ids.ids)

				if zal_exists:
					move.ksef_rodzaj_faktury = 'ROZ'
					move._link_zal_from_order()
				else:
					move.ksef_rodzaj_faktury = 'VAT'

		return moves

#################################################################################
# Dodatek roboczy - tymczasowy
#################################################################################
class AccountMoveLineKsef(models.Model):
	_inherit = "account.move.line"

	ksef_is_before_correction = fields.Boolean(
		string="Stan przed korektą",
		help="Czy wiersz reprezentuje stan przed korektą (StanPrzed=1)",
		default=False,
		copy=False,
	)

	ksef_correction_info = fields.Char(
		string="Info korekty",
		help="Dodatkowe informacje o korekcie",
		copy=False,
	)

	ksef_line_correction_type = fields.Selection([
		('before', 'Stan przed korektą'),
		('after', 'Stan po korekcie'),
		('note', 'Wiersz informacyjny'),
	], string="Typ wiersza korekty",
		copy=False,
	)

	# --- KSeF / FA(3) RAW fields ---
	ksef_p_6a = fields.Date(string="P_6A Data")
	ksef_p_6_date = fields.Date(
		string="Data dostawy/wykonania (P_6)",
		copy=False,
		help="""
		Pole odpowiada elementowi P_6 w strukturze faktury FA(3) KSeF.
		
		Data dokonania lub zakończenia dostawy towarów lub wykonania usługi lub data otrzymania zapłaty,
		o której mowa w art. 106b ust. 1 pkt 4 ustawy, o ile taka data jest określona i różni się od
		daty wystawienia faktury. Pole wypełnia się w przypadku, gdy dla wszystkich pozycji faktury
		data jest wspólna.
		"""
	)

	ksef_p_6_from_date = fields.Date(
		string="Okres od (P_6_Od)",
		copy=False,
		help="""
		Pole odpowiada elementowi P_6_Od w strukturze faktury FA(3) KSeF.
		
		Data początkowa okresu, którego dotyczy faktura - w przypadkach, o których mowa w art. 19a
		ust. 3 zdanie pierwsze i ust. 4 oraz ust. 5 pkt 4 ustawy.
		"""
	)

	ksef_p_6_to_date = fields.Date(
		string="Okres do (P_6_Do)",
		copy=False,
		help="""
		Pole odpowiada elementowi P_6_Do w strukturze faktury FA(3) KSeF.
		
		Data końcowa okresu, którego dotyczy faktura - data dokonania lub zakończenia dostawy towarów
		lub wykonania usługi.
		"""
	)

	ksef_p_7 = fields.Char(string="P_7 Opis pozycji")

	ksef_p_8a = fields.Char(string="P_8A Jednostka miary")
	ksef_p_8b = fields.Float(string="P_8B Ilość pomocnicza")

	ksef_p_9a = fields.Monetary(string="P_9A Cena jednostkowa netto")
	ksef_p_10 = fields.Float(string="P_10 Kwota opustów/obniżek")
	ksef_p_11 = fields.Monetary(string="P_11 Wartość netto")
	ksef_p_12 = fields.Float(string="P_12 Stawka VAT")

	ksef_nr_wiersza_fa = fields.Char(string="NrWierszaFa")

	def _ksef_fill_sent_line_number(self):
		"""Pozycja faktury wysłanej przed numeracją: ksef_nr_wiersza_fa puste, a do KSeF
		poszło ID pozycji (szablony: "... else record.id"). Uzupełnia pole tym ID, żeby
		szablon KOR czytający samo ksef_nr_wiersza_fa dostał numer zgodny z KSeF."""
		for line in self:
			if not line.ksef_nr_wiersza_fa:
				line.ksef_nr_wiersza_fa = str(line.ksef_line_no or line.id)

	# NrWierszaFa: kolejny numer pozycji (1..n), nadawany przez
	# account.move._ksef_assign_line_numbers(); puste = faktura wysłana przed
	# wprowadzeniem numeracji (szablon używa wtedy ID pozycji)
	ksef_line_no = fields.Integer(string="Lp. KSeF", store=True, copy=False,)
	ksef_tax_percent = fields.Float(compute="_compute_ksef_tax_percent", store=True, copy=False,)
	ksef_uom_code = fields.Char(compute="_compute_ksef_uom_code", store=True, copy=False,)

	@api.depends("tax_ids", "tax_ids.amount")
	def _compute_ksef_tax_percent(self):
		for line in self:
			if line.tax_ids:
				line.ksef_tax_percent = line.tax_ids[0].amount
			else:
				line.ksef_tax_percent = 0

	@api.depends("product_uom_id")
	def _compute_ksef_uom_code(self):
		for line in self:
			line.ksef_uom_code = line.product_uom_id.name or False


	ksef_corrected_line_id = fields.Many2one(
		'account.move.line',
		string='Korygowany wiersz',
		ondelete='restrict',
		copy=False,
		index=True,
		help=(
			"Wskazuje wiersz dokumentu KSeF, który jest korygowany. "
			"Używane do wyznaczenia stanu przed korektą oraz do kolejnych korekt."
		),
	)

	ksef_corrects_move_id = fields.Many2one(
		'account.move',
		string='Korygowany dokument',
		ondelete='restrict',
		copy=False,
		index=True,
	)


#################################################################################
# AccountMoveKsef – pełna wersja z compute
#################################################################################
class AccountMoveKsef(models.Model):
	_inherit = "account.move"

	# ---------------------------------------------------------------------------
	# Numeracja pozycji (NrWierszaFa / NrWierszaZam)
	# ---------------------------------------------------------------------------
	def action_post(self):
		self._ksef_assign_line_numbers()
		return super().action_post()

	def _ksef_numbered_lines(self):
		"""Pozycje, które trafiają do FaWiersz - ten sam filtr co w generatorze XML
		(bez sekcji, notatek i pozycji zaliczek), w kolejności z faktury."""
		self.ensure_one()
		return self.invoice_line_ids.filtered(
			lambda l: l.display_type not in ('line_section', 'line_note') and not l.is_downpayment
		).sorted(key=lambda l: (l.sequence, l.id))

	def _ksef_line_numbers_locked(self):
		"""Numery wysłane do KSeF (lub zapisane w katalogu) nie mogą się zmienić."""
		self.ensure_one()
		return bool(self.ksef_number) or self.ksef_log_id.state in ('sent', 'received')

	# ---------------------------------------------------------------------------
	# Faktury wysłane przed numeracją: numery odczytane z wysłanego XML
	# ---------------------------------------------------------------------------
	@staticmethod
	def _ksef_log_xml_bytes(log):
		value = log.file_data
		if not value:
			return None
		if hasattr(value, 'content'):		# Odoo 20: obiekt binarny
			return value.content
		try:								# Odoo 19: base64
			return base64.b64decode(value)
		except Exception:
			return None

	def _ksef_sent_xml(self):
		"""(log, bajty XML) pliku faktury wysłanego do KSeF / zapisanego w katalogu:
		najpierw log z numerem KSeF tej faktury, potem log wysłany, potem ksef_log_id."""
		self.ensure_one()
		logs = self.env['communication.log'].sudo().search([
			('document_model', '=', 'account.move'),
			('document_id', '=', self.id),
			('direction', '=', 'export'),
		], order='id desc')

		def rank(log):
			if self.ksef_number and log.ksef_invoice_number == self.ksef_number:
				return 0
			if log.state in ('sent', 'received'):
				return 1
			if log == self.ksef_log_id:
				return 2
			return 3

		for log in sorted(logs, key=rank):
			if rank(log) == 3:
				break
			data = self._ksef_log_xml_bytes(log)
			if not data:
				continue
			try:
				root = etree.fromstring(data)
			except Exception:
				continue
			if etree.QName(root).localname == 'Faktura':
				return log, root
		return None, None

	@staticmethod
	def _ksef_sent_rows(root):
		"""Wiersze FaWiersz pliku (bez StanPrzed - te dotyczą faktury wcześniejszej)."""
		def child_text(el, name):
			for child in el:
				if isinstance(child.tag, str) and etree.QName(child).localname == name:
					return (child.text or '').strip()
			return ''

		rows = []
		for el in root.iter():
			if not isinstance(el.tag, str) or etree.QName(el).localname != 'FaWiersz':
				continue
			if child_text(el, 'StanPrzed'):
				continue
			nr = child_text(el, 'NrWierszaFa')
			if not nr.isdigit():
				continue
			def num(value):
				try:
					return round(float(value), 2)
				except ValueError:
					return None
			rows.append({
				'nr': int(nr),
				'p7': ' '.join(child_text(el, 'P_7').split()).lower(),
				'qty': num(child_text(el, 'P_8B')),
				'p11': num(child_text(el, 'P_11')),
			})
		return rows

	def _ksef_restore_sent_line_numbers(self):
		"""Numery wierszy faktury wysłanej = numery z wysłanego pliku XML.

		Plik jest źródłem prawdy niezależnie od szablonu, którym powstał (ID pozycji,
		kolejność na liście, przesunięcie dla korekt itd.) i od wartości w bazie -
		także faktury sprzed numeracji (puste ksef_line_no). Dopasowanie pozycji do
		FaWiersz: opis + ilość + wartość netto, potem ilość + wartość, potem kolejność.
		Bez pliku zostają numery z bazy. Zwraca True, gdy każda pozycja ma numer."""
		self.ensure_one()
		lines = self._ksef_numbered_lines()
		if not lines:
			return True
		all_numbered = all(lines.mapped('ksef_line_no'))
		log, root = self._ksef_sent_xml()
		if root is None:
			return all_numbered
		rows = self._ksef_sent_rows(root)
		if len(rows) != len(lines):
			_logger.warning(
				"[KSeF] %s: wysłany XML (log %s) ma %s wierszy FaWiersz, faktura %s pozycji - "
				"numery wierszy nie zostały odczytane z pliku", self.name, log.id, len(rows), len(lines))
			return all_numbered

		def key_full(line):
			return (' '.join((line.name or '').split()).lower(), round(line.quantity, 2), round(line.price_subtotal, 2))

		def key_amounts(line):
			return (round(line.quantity, 2), round(line.price_subtotal, 2))

		free = list(rows)
		matched = {}
		for key_fn, row_key in (
			(key_full, lambda r: (r['p7'], r['qty'], r['p11'])),
			(key_amounts, lambda r: (r['qty'], r['p11'])),
		):
			for line in lines.sorted('id'):
				if line.id in matched:
					continue
				for row in free:
					if row_key(row) == key_fn(line):
						matched[line.id] = row['nr']
						free.remove(row)
						break
		# reszta: kolejność w pliku = kolejność ID (dawny generator)
		rest = [l for l in lines.sorted('id') if l.id not in matched]
		for line, row in zip(rest, free):
			matched[line.id] = row['nr']

		changed = False
		for line in lines:
			nr = matched.get(line.id)
			if nr and (line.ksef_line_no != nr or line.ksef_nr_wiersza_fa != str(nr)):
				line.write({'ksef_line_no': nr, 'ksef_nr_wiersza_fa': str(nr)})
				changed = True
		if changed:
			self.message_post(body=_(
				"Numery wierszy (NrWierszaFa) odczytane z wysłanego pliku XML (log %s) - "
				"korekta użyje numerów zgodnych z dokumentem w KSeF."
			) % log.id)
		return all(lines.mapped('ksef_line_no'))

	def _ksef_assign_line_numbers(self):
		"""Nadaje ksef_line_no = 1..n według kolejności pozycji.

		- faktura wysłana: bez zmian (także faktury sprzed numeracji - puste numery,
		  szablon używa ID, zgodnie z tym, co jest w KSeF),
		- korekta: pozycja "po" dostaje numer pozycji korygowanej (lub jej ID, gdy
		  pierwotna nie ma numeru), pozycje dodane w korekcie - kolejne numery,
		- pozycje zamówienia (ZamowienieWiersz) - numer w obrębie zamówienia,
		  nadany raz.
		"""
		for move in self:
			if move.move_type not in ('out_invoice', 'out_refund'):
				continue
			if move._ksef_line_numbers_locked():
				continue

			lines = move._ksef_numbered_lines()
			# {line.id: (ksef_line_no, ksef_nr_wiersza_fa)} - oba pola z tym samym
			# numerem: szablony czytają jedno albo drugie (dostarczone: ksef_nr_wiersza_fa)
			numbers = {}
			if move.ksef_corrects_move_id:
				orig_move = move.ksef_corrects_move_id
				first_time = any(not l.ksef_line_no for l in lines)
				# faktura korygowana wysłana przed numeracją: numery z wysłanego XML;
				# bez pliku - ID pozycji (jak dotąd) i ostrzeżenie na korekcie (raz)
				if not orig_move._ksef_restore_sent_line_numbers() and first_time:
					move.message_post(body=_(
						"Nie udało się odczytać numerów wierszy z pliku XML faktury %s "
						"wysłanego do KSeF. Wiersze \"stan przed\" dostaną ID pozycji - sprawdź "
						"zgodność NrWierszaFa z fakturą w KSeF przed wysłaniem korekty."
					) % orig_move.name)
				# wszystkie pozycje korygowanej (także usunięte z korekty - wiersz
				# "stan przed") z numerem w ksef_nr_wiersza_fa
				orig_move._ksef_numbered_lines()._ksef_fill_sent_line_number()
				for line in lines:
					orig = line.ksef_corrected_line_id
					if orig:
						# para "przed/po": numer, z którym pozycja poszła w fakturze
						# korygowanej (faktury sprzed numeracji - ID pozycji)
						numbers[line.id] = (orig.ksef_line_no or orig.id, orig.ksef_nr_wiersza_fa)
				next_no = max((no for no, _nr in numbers.values()), default=0)
				for line in lines:
					if line.id not in numbers:
						next_no += 1
						numbers[line.id] = (next_no, str(next_no))
			else:
				numbers = {line.id: (no, str(no)) for no, line in enumerate(lines, start=1)}

			for line in lines:
				no, nr = numbers[line.id]
				if line.ksef_line_no != no or line.ksef_nr_wiersza_fa != nr:
					line.write({'ksef_line_no': no, 'ksef_nr_wiersza_fa': nr})
			# sekcje, notatki, zaliczki nie mają numeru
			(move.invoice_line_ids - lines).filtered(
				lambda l: l.ksef_line_no or l.ksef_nr_wiersza_fa
			).write({'ksef_line_no': 0, 'ksef_nr_wiersza_fa': False})

			move._ksef_assign_order_line_numbers()

	def _ksef_assign_order_line_numbers(self):
		"""NrWierszaZam: numer pozycji w obrębie zamówienia; nadany raz nie zmienia
		się (kolejne faktury ZAL/ROZ tego zamówienia), nowe pozycje - kolejne numery."""
		self.ensure_one()
		if 'sale_order_line_ids' not in self._fields or not self.sale_order_line_ids:
			return
		for order in self.sale_order_line_ids.order_id:
			order_lines = order.order_line.filtered(
				lambda l: not l.display_type and not l.is_downpayment
			).sorted(key=lambda l: (l.sequence, l.id))
			next_no = max(order_lines.mapped('ksef_line_no'), default=0)
			for line in order_lines.filtered(lambda l: not l.ksef_line_no):
				next_no += 1
				line.ksef_line_no = next_no

	sale_order_line_ids = fields.Many2many(
		'sale.order.line',
		string='KSeF Order Lines',
		
	)

	ksef_log_id = fields.Many2one(
		"communication.log",
		string="Proces Komunikacji",
		help="Ostatnio używany proces obsługi wysyłki KSeF",
		copy=False,
		readonly=True,
		index=True,
	)

	ksef_process_state = fields.Selection([
		('none', 'Brak procesu'),
		('queued', 'W kolejce'),
		('processing', 'W trakcie wysyłki'),
		('waiting', 'Oczekiwanie na MF'),
		('completed', 'Poświadczenie Odbioru'),
		('imported', 'Zaimportowany'),
		('error', 'Błąd'),
		('offline', 'Offline'),
		], 
		compute="_compute_ksef_ui_state", 
		store=True,
		string="Status obsługi",
	)

	ksef_process_message = fields.Char(
		compute="_compute_ksef_ui_state",
		store=True,
		string="Komunikat",
	)

	ksef_ui_status = fields.Selection([
		('pending', 'Pending'),
		('in_progress', 'In Progress'),
		('confirmed', 'Confirmed'),
		('error', 'Error'),
	], compute="_compute_ksef_ui_status", store=True)

	@api.depends('ksef_process_state')
	def _compute_ksef_ui_status(self):
		for rec in self:
			state = rec.ksef_process_state

			if state in ['none', 'queued']:
				rec.ksef_ui_status = 'pending'

			elif state in ['processing', 'waiting']:
				rec.ksef_ui_status = 'in_progress'

			elif state in ['completed', 'imported']:
				rec.ksef_ui_status = 'confirmed'

			elif state in ['error', 'offline']:
				rec.ksef_ui_status = 'error'

			else:
				rec.ksef_ui_status = 'pending'

	@api.model
	def _ksef_przelicz_komunikaty_bledow(self):
		"""Przelicza stan i komunikat KSeF faktur z błędem (migracja 2.15 / 16.1.21).

		Komunikat faktury jest polem zapisanym w bazie; zmiana sposobu wyliczania nie zmienia go dla
		faktur odrzuconych wcześniej - bez przeliczenia widać tam nadal ogólne dane sesji.
		"""
		moves = self.sudo().with_context(active_test=False).search([
			('ksef_log_id', '!=', False),
			('ksef_process_state', '=', 'error'),
		])
		if moves:
			self.env.add_to_compute(self._fields['ksef_process_state'], moves)
			self.env.add_to_compute(self._fields['ksef_process_message'], moves)
			moves.flush_recordset(['ksef_process_state', 'ksef_process_message'])
		return moves

	# -------------------------------------------------------- User UI
	def get_ksef_user_message(self):
		self.ensure_one()

		log = self.ksef_log_id
		if not log:
			return "Brak operacji KSeF"

		# Interesuje nas tylko stan błędu
		if log.ksef_status != "failed":
			return log.provider_message or "Operacja w toku"

		# Przyczyna błędu ustalona przez moduł (np. „Duplikat faktury – numer … jest już w KSeF”)
		# jest w komunikacie logu - ważniejsza niż ogólne dane sesji
		if log.provider_message:
			return log.provider_message

		payload = log.payload_response
		if not payload:
			return "Operacja zakończona błędem"

		try:
			result = json.loads(payload)
		except Exception:
			return "Operacja zakończona błędem (nieczytelna odpowiedź KSeF)"

		data = result.get("data") or {}
		response = data.get("response") or {}
		status = response.get("status") or {}

		status_code = data.get("statusCode")
		description = status.get("description") or data.get("statusDescription")
		invoice_count = response.get("invoiceCount")
		failed_count = response.get("failedInvoiceCount")
		has_upo = data.get("hasUPO")

		lines = []

		if status_code:
			lines.append(f"Status Sesji: {status_code}")

		if description:
			lines.append(description)

		if invoice_count is not None:
			lines.append(f"Liczba faktur w sesji: {invoice_count}")

		if failed_count:
			lines.append(f"Odrzucone: {failed_count}")

		if has_upo is False:
			lines.append("Brak UPO")

		return "\n".join(lines) if lines else "Operacja zakończona błędem"

	@api.depends('ksef_log_id.ksef_status', 'ksef_log_id.provider_message', 'ksef_odtworzona')
	def _compute_ksef_ui_state(self):
		for move in self:
			log = move.ksef_log_id

			move.ksef_process_state = 'none'
			move.ksef_process_message = False

			if not log:
				continue

			# 1. BŁĄD – najwyższy priorytet
			if log.ksef_status == 'failed' or log.ksef_operation == 'failed':
				move.ksef_process_state = 'error'
				move.ksef_process_message = move.get_ksef_user_message()
				continue

			# 2. Oczekiwanie MF / retry
			if log.ksef_status == 'waiting_delay':
				move.ksef_process_state = 'waiting'
				move.ksef_process_message = "Oczekiwanie na odpowiedź MF"
				continue

			# 3. Aktualnie przetwarzane
			if log.is_processing:
				move.ksef_process_state = 'processing'
				move.ksef_process_message = "Trwa komunikacja z KSeF"
				continue

			# 4. Sukces Export
			if log.ksef_operation == 'completed' and log.ksef_status == 'success' and log.direction == 'export':
				move.ksef_process_state = 'completed'
				if log.provider_type == 'localdir':
					move.ksef_process_message = "Faktura zapisana w katalogu LocalDir"
				else:
					move.ksef_process_message = "Faktura zarejestrowana w KSeF"
				continue

			# 4. Sukces Import
			if log.ksef_operation == 'completed' and log.direction == 'import':
				move.ksef_process_state = 'imported'
				if move.ksef_odtworzona:
					move.ksef_process_message = "Faktura odtworzona z KSeF"
				elif log.provider_type == 'localdir':
					move.ksef_process_message = "Faktura zaimportowana z katalogu LocalDir"
				else:
					move.ksef_process_message = "Faktura zaimportowana z KSeF"
				continue

			# 5. Wysłane – czekamy
			if log.state == 'sent' and log.ksef_operation in ('check_status','download_upo'):
				move.ksef_process_state = 'waiting'
				move.ksef_process_message = "Oczekiwanie na przetworzenie przez MF"
				continue

			# 6. W kolejce
			if log.state == 'queued':
				move.ksef_process_state = 'queued'
				move.ksef_process_message = "W kolejce do wysyłki"
				continue

			# 7. Kroki techniczne
			move.ksef_process_state = 'processing'
			move.ksef_process_message = "Przetwarzanie operacji KSeF"

			_logger.debug(
				"log.state = %s\nlog.ksef_operation = %s\nmove.ksef_process_state = %s\nmove.ksef_process_message = %s\n======================================================================================",
				log.state,
				log.ksef_operation,
				move.ksef_process_state,
				move.ksef_process_message,
			)


	# ---------------------------------- sekcja Płatności
	ksef_payment_form = fields.Selection([
		('1', 'Gotówka'),
		('2', 'Karta'),
		('3', 'Bon'),
		('4', 'Czek'),
		('5', 'Kredyt'),
		('6', 'Przelew'),
		('7', 'Mobilna'),
		('other', 'Inna'),
	], string="Forma płatności")

	ksef_payment_other_desc = fields.Char(
		string="Opis innej formy płatności",
		copy=False,
	)

	# Użycie dla: loop_expr: record.ksef_reconciled_payments
	ksef_reconciled_payments = fields.Many2many(
		'account.payment',
		string='Powiązane płatności (KSEF)',
		compute='_compute_ksef_payments',
		store=True
	)

	@api.onchange('payment_state', 'state')
	@api.depends('payment_state', 'state')
	def _compute_ksef_payments(self):
		for move in self:
			# Wyszukaj płatności powiązane z tą fakturą poprzez pole invoice_ids
			# ToDo: poza Odoo 18 może być to poważnym problemem
			payments = self.env['account.payment'].search([('invoice_ids', 'in', move.id)])	###XXX
			move.ksef_reconciled_payments = payments 										###XXX

	# --------------------------------------------------------------- Kursy walut
	ksef_kurswaluty = fields.Float(
		string="Kurs waluty",
		digits=(12, 6),
		copy=False,
		tracking=True,
		default=1.0,
		help=(
			"Historyczny kurs waluty względem PLN "
			"z dnia poprzedzającego wystawienie faktury. "
			"Wykorzystywany do generowania XML FA(3) oraz "
			"zapisywany przy imporcie z KSeF."
		),
	)

	@api.onchange("currency_id", "invoice_date")
	def _onchange_set_ksef_rate(self):
		if self.currency_id and self.currency_id.name != "PLN":
			date = self.invoice_date or fields.Date.context_today(self)
			rate = self.currency_id._get_rates(
				self.company_id,
				date
			).get(self.currency_id.id)
			self.ksef_kurswaluty = rate
		else:
			self.ksef_kurswaluty = 1.0

	# na potrzeby identyfikowania zamówienia z fakturą
	order_id = fields.Many2one(
		'sale.order', 
		string='Order', 
		copy=False, 
		index=True,
		store=True,
		readonly=False
	)

	@api.model_create_multi
	def create(self, vals_list):
		# kompatybilność wsteczna
		if isinstance(vals_list, dict):
			vals_list = [vals_list]

		SaleOrder = self.env['sale.order']

		for vals in vals_list:
			if vals.get('origin') and not vals.get('order_id'):
				company_id = vals.get('company_id') or self.env.company.id

				order = SaleOrder.search(
					[
						('name', '=', vals['origin']),
						('company_id', '=', company_id),
					],
					limit=1
				)

				if order:
					vals['order_id'] = order.id

		return super().create(vals_list)

	def write(self, values):
		values = dict(values)

		if len(self) == 1 and self.move_type == "out_invoice":
			is_upr = values.get("ksef_is_upr", self.ksef_is_upr)
			rodzaj = values.get(
				"ksef_rodzaj_faktury",
				self.ksef_rodzaj_faktury,
			)

			if is_upr and rodzaj in (False, "VAT", "UPR"):
				values["ksef_rodzaj_faktury"] = "UPR"

			elif not is_upr and rodzaj == "UPR":
				values["ksef_rodzaj_faktury"] = "VAT"

		if values.get("origin"):
			origin = values["origin"]
			order = self.env["sale.order"].search(
				[
					("name", "=", origin),
					("company_id", "=", self.company_id.id),
				],
				limit=1,
			)
			if order:
				values["order_id"] = order.id

		return super().write(values)

	ksef_number = fields.Char('Nr KSeF', store=True, copy=False, tracking=True, )
	ksef_sent_date = fields.Datetime('Data przesłania', store=True, copy=False, help="Data i czas wysłania faktury do KSeF")

	ksef_rodzaj_faktury = fields.Char(
		string="Rodzaj faktury",
		help='Wartość pola RodzajFaktury ["VAT", "KOR", "ZAL", "ROZ", "UPR", "KOR_ZAL", "KOR_ROZ"]',
		copy=False,
		default="VAT",
		tracking=True,
	)

	ksef_numer_korygowanej = fields.Char(
		string="Nr Faktury Korygowanej",
		copy=False,
		help="NrKSeFFaKorygowanej",
		tracking=True,
	)

	ksef_creation_datetime = fields.Datetime( copy=False,)
	ksef_system_info = fields.Char( copy=False,)
	invoice_city = fields.Char(
		copy=False,
		compute='_compute_invoice_city',
		store=True,
		readonly=False,
		help="Miasto wystawienia faktury. Uzupełniane automatycznie na podstawie danych firmy.",
	)


	# --- Podstawowe oznaczenia (sekcja Adnotacje) ---
	ksef_p16 = fields.Selection(
		[
			('1', '1 – TAK (metoda kasowa)'),
			('2', '2 – NIE (brak metody kasowej)')
		],
		string="Metoda kasowa (P_16)",
		default='2',
		copy=False,
		help="Wartość '1' oznacza stosowanie metody kasowej (art. 21 ust. 1). Standardowo '2'."
	)

	ksef_p17 = fields.Selection(
		[
			('1', '1 – TAK (samofakturowanie)'),
			('2', '2 – NIE (brak samofakturowania)')
		],
		string="Samofakturowanie (P_17)",
		default='2',
		copy=False,
		help="Wartość '1' oznacza, że fakturę wystawia nabywca. Standardowo '2'."
	)

	ksef_p18 = fields.Selection(
		[
			('1', '1 – TAK (odwrotne obciążenie)'),
			('2', '2 – NIE (brak odwrotnego obciążenia)')
		],
		string="Odwrotne obciążenie (P_18)",
		default='2',
		copy=False,
		help="Wartość '1' oznacza Reverse Charge. Wymaga stawki 'np' w liniach. Standardowo '2'."
	)

	ksef_p18a = fields.Selection(
		[
			('1', '1 – TAK (mechanizm podzielonej płatności)'),
			('2', '2 – NIE (brak MPP)')
		],
		string="Mechanizm podzielonej płatności (P_18A)",
		default='2',
		copy=False,
		help="Wartość '1' dla MPP (obowiązkowy powyżej 15 tys. PLN dla zał. 15). Standardowo '2'."
	)

	ksef_p19n = fields.Selection(
		[
			('1', '1 – TAK (brak dostaw zwolnionych)'),
			('0', '––– NIE (występują dostawy zwolnione)')
		],
		string="Brak zwolnień (P_19N)",
		default='1', # DLA FAKTUR VAT TO MUSI BYĆ 1
		copy=False
	)

	ksef_p22n = fields.Selection(
		[
			('1', '1 – TAK (brak nowych środków transportu)'),
			('0', '––– NIE (występują nowe środki transportu)')
		],
		string="Brak nowych środków transportu (P_22N)",
		default='1', # DLA ZWYKŁYCH FAKTUR TO MUSI BYĆ 1
		copy=False
	)

	ksef_p23 = fields.Selection(
		[
			('1', '1 – TAK (procedura uproszczona - trójstronna)'),
			('2', '2 – NIE (brak procedury uproszczonej)')
		],
		string="Procedura uproszczona (P_23)",
		default='2',
		copy=False,
		help="Dotyczy transakcji trójstronnych (drugi w kolejności podatnik). Standardowo '2'."
	)

	ksef_pmarzyn = fields.Boolean(
		string="Procedura marży (PMarzyN)",
		copy=False,
		help="Zaznaczenie (True) przesyła informację o procedurze marży. Wymaga braku stawek VAT w sekcji P_13/P_14."
	)
	###################################################################################################################
	ksef_is_jst = fields.Boolean(
		string="Jednostka samorządu terytorialnego (JST)",
		copy=False,
		help="""
		Pole odpowiada oznaczeniu JST w strukturze faktury FA(3) KSeF.

		Wskazuje czy sprzedawca jest jednostką samorządu terytorialnego
		(np. gmina, powiat, województwo) lub jednostką organizacyjną JST
		działającą w ramach centralizacji rozliczeń VAT.

		Wartości:
		• zaznaczone – faktura wystawiona przez jednostkę samorządu terytorialnego (JST)
		• niezaznaczone – sprzedawca nie jest jednostką samorządu terytorialnego

		Oznaczenie to stosowane jest w przypadku podmiotów objętych
		szczególnymi zasadami rozliczeń VAT JST.
		Wartość pola jest przenoszona do struktury XML przekazywanej do KSeF.
		"""
	)

	########################################################################################################
	ksef_is_vat_group = fields.Boolean(
		string="Grupa VAT (GV)",
		copy=False,
		help="""
		Pole odpowiada oznaczeniu GV w strukturze faktury FA(3) KSeF.

		Wskazuje czy sprzedawca jest członkiem grupy VAT,
		o której mowa w art. 15a ustawy o podatku od towarów i usług.

		Wartości:
		• zaznaczone – faktura wystawiona przez podatnika działającego w ramach grupy VAT
		• niezaznaczone – sprzedawca nie jest członkiem grupy VAT

		Oznaczenie stosowane jest w przypadku podmiotów rozliczających VAT
		jako jedna grupa podatkowa. Informacja ta jest przekazywana w strukturze
		XML przesyłanej do KSeF.
		"""
	)

	ksef_facontrol = fields.Integer(
		string="Numer kontrolny FA (FaCtrl)",
		copy=False,
		help="""
		Pole odpowiada elementowi FaCtrl w strukturze faktury FA(3) KSeF.

		Jest to liczba kontrolna obliczana dla struktury Fa w celu zapewnienia
		integralności danych przekazywanych do KSeF. Wartość ta jest generowana
		automatycznie na podstawie zawartości dokumentu XML.

		Wartości:
		• liczba całkowita – numer kontrolny obliczony dla sekcji Fa dokumentu

		Pole ma charakter techniczny i jest wykorzystywane w procesie weryfikacji
		poprawności struktury XML faktury przesyłanej do KSeF.
		"""
	)

	# Podmiot3 (#35): pierwszy wiersz ksef_podmiot3_ids – zgodność z szablonami mapującymi jeden Podmiot3;
	# zapis tworzy albo zmienia pierwszy wiersz (models/ksef_podmiot3.py)
	ksef_podmiot3_partner_id = fields.Many2one(
		'res.partner',
		string="Podmiot trzeci (Podmiot3)",
		compute="_compute_ksef_podmiot3_pierwszy",
		inverse="_inverse_ksef_podmiot3_pierwszy",
		help="Pierwszy podmiot trzeci (Podmiot3) faktury – pełna lista w polu Podmioty trzecie.",
	)

	ksef_podmiot3_role = fields.Selection(
		ROLE_PODMIOTU3, string='Rola Podmiotu3',
		compute="_compute_ksef_podmiot3_pierwszy",
		inverse="_inverse_ksef_podmiot3_pierwszy",
		help="Rola pierwszego podmiotu trzeciego (Podmiot3).",
	)

	ksef_podmiot3_address_line = fields.Char(
		string="Podmiot trzeci – adres (linia adresowa)",
		compute="_compute_ksef_podmiot3_pierwszy",
		inverse="_inverse_ksef_podmiot3_pierwszy",
		help="Linia adresu pierwszego podmiotu trzeciego (Podmiot3).",
	)

	# 🔧 NOWE POLA 
	ksef_delivery_date = fields.Date(
		string="Data dostawy (P_6)",
		copy=False,
		help="""
		Pole odpowiada elementowi P_6 w strukturze faktury FA(3) KSeF.

		Określa datę dokonania lub zakończenia dostawy towarów albo wykonania usługi,
		jeżeli jest ona określona i różni się od daty wystawienia faktury.

		Wartości:
		• data – dzień dokonania dostawy towarów lub wykonania usługi

		Zgodnie z przepisami VAT pole to stosuje się w przypadku, gdy moment dostawy
		lub wykonania usługi jest znany i powinien zostać wykazany na fakturze.
		Wartość pola jest przenoszona do struktury XML przekazywanej do KSeF.
		"""
	)

	ksef_is_advance = fields.Boolean(
		string="Faktura zaliczkowa (ZAL)",
		copy=False,
		help="""
		Pole wskazuje czy dokument jest fakturą zaliczkową w rozumieniu struktury
		FA(3) KSeF.

		W przypadku zaznaczenia pole wpływa na ustawienie rodzaju faktury
		„ZAL” (zaliczkowa) w elemencie RodzajFaktury dokumentu XML.

		Wartości:
		• zaznaczone – faktura dokumentuje otrzymanie zaliczki lub przedpłaty
		• niezaznaczone – faktura nie jest fakturą zaliczkową

		Oznaczenie stosuje się w przypadku otrzymania części lub całości zapłaty
		przed dokonaniem dostawy towarów lub wykonaniem usługi. Informacja ta
		wpływa na sposób generowania struktury XML faktury przekazywanej do KSeF.
		"""
	)

	ksef_is_settlement = fields.Boolean(
		string="Faktura rozliczeniowa (ROZ)",
		copy=False,
		help="""
		Pole wskazuje czy dokument jest fakturą rozliczeniową w rozumieniu
		struktury FA(3) KSeF.

		W przypadku zaznaczenia pole wpływa na ustawienie rodzaju faktury
		„ROZ” (rozliczeniowa) w elemencie RodzajFaktury dokumentu XML.

		Wartości:
		• zaznaczone – faktura rozlicza wcześniej otrzymane zaliczki
		• niezaznaczone – dokument nie jest fakturą rozliczeniową

		Faktura rozliczeniowa wystawiana jest po dokonaniu dostawy towarów
		lub wykonaniu usługi, gdy wcześniej wystawiono jedną lub więcej
		faktur zaliczkowych. Informacja ta wpływa na sposób generowania
		struktury XML faktury przekazywanej do KSeF.
		"""
	)

	ksef_is_upr = fields.Boolean(
		string="Faktura uproszczona (UPR)",
		copy=False,
		help="""
		Pole wskazuje czy dokument jest fakturą uproszczoną w rozumieniu
		struktury FA(3) KSeF.

		W przypadku zaznaczenia pole wpływa na ustawienie rodzaju faktury
		„UPR” (faktura uproszczona) w elemencie RodzajFaktury dokumentu XML.

		Wartości:
		• zaznaczone – dokument jest fakturą uproszczoną
		• niezaznaczone – dokument jest standardową fakturą VAT

		Faktura uproszczona może być wystawiona w przypadku sprzedaży,
		której wartość brutto nie przekracza 450 PLN lub 100 EUR,
		a dokument zawiera ograniczony zakres danych wymaganych
		przepisami VAT. Informacja ta wpływa na sposób generowania
		struktury XML faktury przekazywanej do KSeF.
		"""
	)

	@api.onchange("ksef_is_upr")
	def _onchange_ksef_is_upr(self):
		for move in self:
			if move.move_type != "out_invoice":
				continue

			if move.ksef_is_upr:
				if move.ksef_rodzaj_faktury in (False, "VAT", "UPR"):
					move.ksef_rodzaj_faktury = "UPR"
			elif move.ksef_rodzaj_faktury == "UPR":
				move.ksef_rodzaj_faktury = "VAT"

	ksef_correction_type = fields.Selection([
		('0', 'To nie jest korekta'),
		('1', 'Korekta skutkująca w dacie ujęcia faktury pierwotnej'),
		('2', 'Korekta skutkująca w dacie wystawienia faktury korygującej'),
		('3', 'Korekta skutkująca w dacie innej, w tym gdy dla różnych pozycji faktury korygującej daty te są różne')
		],
		default='0'
	)
	ksef_advance_refs = fields.Char('Numery faktur zaliczkowych')  # dla ROZ
	ksef_order_value = fields.Float('Wartość zamówienia ZAL')  # dla ZAL

	# pole techniczne
	ksef_corrected_ref = fields.Char(
		copy=False,
		tracking=True,
		default=False,
	)

	ksef_corrects_move_id = fields.Many2one(
		'account.move',
		string='Korygowany dokument',
		ondelete='restrict',
		copy=False,
		index=True,
	)

	requires_reversed_entry = fields.Boolean(
		string="Wymaga powiązania z fakturą korygowaną",
		help="Flaga wskazująca, że faktura korekta wymaga ręcznego powiązania z fakturą źródłową",
		copy=False,
		tracking=True,
		default=False,
	)

	# 1. Kod typu korekty (1-9)
	ksef_correction_type_code = fields.Char(
		string="Typ korekty",
		help="Typ korekty z XML (1-9): 1=wartość, 2=dane podmiotów, 3=dane pozycji, ...",
		copy=False,
		tracking=True,
	)

	# Pola wierszy korekty (ksef_is_before_correction, ksef_correction_info,
	# ksef_line_correction_type) są zdefiniowane na account.move.line (AccountMoveLineKsef).

	ksef_przyczyna_korekty = fields.Char(
		string="Przyczyna korekty",
		help="PrzyczynaKorekty z faktury korygującej KSeF (uzupełniana przy imporcie)",
		copy=False,
		tracking=True,
	)

	# Specjalne pola dla korekt zaliczkowych
	ksef_p15zk = fields.Float(
		string="P_15ZK - Wartość przed korektą",
		help="Dla faktur KOR_ZAL - kwota zapłaty przed korektą",
		copy=False,
	)

	# Wartość zamówienia (WartoscZamowienia) przechowuje ksef_order_value.

	@api.depends("company_id")
	def _compute_invoice_city(self):
		for move in self:
			if not move.invoice_city and move.company_id and move.company_id.city:
				move.invoice_city = move.company_id.city

	@api.onchange("ksef_podmiot3_partner_id")
	def _onchange_podmiot3_address(self):
		p = self.ksef_podmiot3_partner_id
		if p:
			self.ksef_podmiot3_address_line = linia_adresu(p)

	@api.depends("ksef_podmiot3_ids.partner_id", "ksef_podmiot3_ids.role", "ksef_podmiot3_ids.address_line",
		"ksef_podmiot3_ids.sequence")
	def _compute_ksef_podmiot3_pierwszy(self):
		for move in self:
			pierwszy = move._ksef_podmiot3_pierwszy()
			move.ksef_podmiot3_partner_id = pierwszy.partner_id
			move.ksef_podmiot3_role = pierwszy.role if pierwszy.role != ROLA_INNA else False
			move.ksef_podmiot3_address_line = pierwszy.address_line

	def _inverse_ksef_podmiot3_pierwszy(self):
		"""Zapis starych pól (szablony, import, inne moduły) – pierwszy wiersz Podmiot3."""
		for move in self:
			pierwszy = move._ksef_podmiot3_pierwszy()
			if not move.ksef_podmiot3_partner_id:
				pierwszy.unlink()
				continue
			wartosci = {
				"partner_id": move.ksef_podmiot3_partner_id.id,
				"role": move.ksef_podmiot3_role or pierwszy.role or '2',
			}
			# linia adresu tylko zmieniona – inaczej wyliczana z (nowego) partnera
			if move.ksef_podmiot3_address_line and move.ksef_podmiot3_address_line != pierwszy.address_line:
				wartosci["address_line"] = move.ksef_podmiot3_address_line
			if pierwszy:
				pierwszy.write(wartosci)
			else:
				move.ksef_podmiot3_ids = [(0, 0, wartosci)]
		# wartości z zapisu w pamięci podręcznej – odczyt ponownie z wierszy (np. adres z nowego partnera)
		self.invalidate_recordset(["ksef_podmiot3_partner_id", "ksef_podmiot3_role", "ksef_podmiot3_address_line"])

	def _ksef_podmiot3_pierwszy(self):
		self.ensure_one()
		return self.ksef_podmiot3_ids.sorted(lambda w: (w.sequence, w.id or 0))[:1]


	# ---------------------------------------------------------------------------
	# Obsługa faktury ROZ dla sekcji: FakturaZaliczkowa / NrKSeFFaZaliczkowej
	# ---------------------------------------------------------------------------
	ksef_related_zal_ids = fields.Many2many(
		'account.move',
		'ksef_roz_zal_rel',
		'roz_id',
		'zal_id',
		string='Rozliczane faktury zaliczkowe',
		domain="[('ksef_rodzaj_faktury','=','ZAL')]",
		copy=False
	)

	ksef_import_zal_numbers = fields.Json(
		string='Numery ZAL z importu (tymczasowe)',
		copy=False
	)

	def _link_zal_from_order(self):
		for move in self:
			if move.ksef_rodzaj_faktury != 'ROZ':
				continue

			if not move.order_id:
				continue

			zal_moves = self.env['account.move'].search([
				('company_id', '=', move.company_id.id),
				('order_id', '=', move.order_id.id),
				('ksef_rodzaj_faktury', '=', 'ZAL'),
				('state', '!=', 'cancel')
			])

			move.ksef_related_zal_ids = [(6, 0, zal_moves.ids)]

	def _link_imported_zal(self, zal_numbers):
		self.ensure_one()

		_logger.debug("zal_numbers = %s", zal_numbers)

		if self.ksef_rodzaj_faktury != 'ROZ':
			return

		if not zal_numbers:
			return

		# ta sama strona obrotu: ROZ zakupu -> ZAL zakupu (w jednej bazie może być też
		# ZAL sprzedaży z tym samym numerem KSeF, np. faktura między firmami/test)
		move_types = ['in_invoice'] if self.is_purchase_document() else ['out_invoice']
		zal_moves = self.env['account.move'].search([
			('company_id', '=', self.company_id.id),
			('move_type', 'in', move_types),
			('ksef_number', 'in', zal_numbers),
			('ksef_rodzaj_faktury', '=', 'ZAL'),
			('state', '!=', 'cancel'),
		])

		found = set(zal_moves.mapped('ksef_number'))
		missing = set(zal_numbers) - found

		if missing:
			self.message_post(
				body=(
					"Nie znaleziono w systemie faktur ZAL o numerach:<br/>"
					f"<b>{', '.join(missing)}</b>"
				)
			)

		if zal_moves:
			self.ksef_related_zal_ids = [(6, 0, zal_moves.ids)]

		_logger.debug("zal_moves = %s", zal_moves)


	# ---------------------------------------------------------------------------
	# Obsługa Korekty KSeF
	# ---------------------------------------------------------------------------
	def _prepare_ksef_correction_lines(self):
		"""
		Zwraca recordset linii faktury: [źródłowa, bieżąca], [źródłowa, bieżąca], ...
		Wyłącznie dla faktur korekt typu KOR, typ 1/2/3.
		"""
		self.ensure_one()
		if (
			self.ksef_rodzaj_faktury != 'KOR'
			or self.move_type != 'out_invoice'
			or self.ksef_correction_type not in ['1', '2', '3']
		):
			return self.invoice_line_ids

		Line = self.env['account.move.line']
		# grupy (numer wiersza, kolejność, linie): [przed, po], [po] dla pozycji
		# dodanej w korekcie, [przed] dla pozycji usuniętej z korekty
		groups = []
		corrected = Line
		lines = self.invoice_line_ids.sorted(key=lambda l: (l.sequence, l.id))
		for idx, line in enumerate(lines):
			orig = line.ksef_corrected_line_id
			if orig and line.ksef_line_correction_type:
				corrected |= orig
				groups.append((orig.ksef_line_no or orig.id, idx, orig | line))
			else:
				groups.append((line.ksef_line_no or line.id, idx, line))

		# Pozycja faktury korygowanej usunięta z korekty: sam wiersz "stan przed"
		# (StanPrzed) - w stanie po korekcie pozycji nie ma; kwoty P_13/P_15
		# szablon liczy jako różnicę, więc ją uwzględniają
		if self.ksef_corrects_move_id:
			removed = self.ksef_corrects_move_id._ksef_numbered_lines() - corrected
			for orig in removed.filtered(lambda l: l.ksef_line_correction_type == 'before'):
				groups.append((orig.ksef_line_no or orig.id, len(lines), orig))

		result = Line
		for _no, _idx, group_lines in sorted(groups, key=lambda g: (g[0], g[1])):
			result += group_lines
		return result

	def _ksef_korekta_warunki(self):
		self.ensure_one()
		if self.move_type != 'out_invoice' or self.state != 'posted' or not self.ksef_number:
			raise UserError(_(
				"Korektę można utworzyć tylko dla zakończonej "
				"faktury sprzedażowej wysłanej do KSeF."
			))

	def action_open_ksef_korekta_wizard(self):
		"""Przycisk „Korekta KSeF”: kreator z ustawieniami korekty – dokumenty powstają dopiero po potwierdzeniu (2.60)."""
		self._ksef_korekta_warunki()
		return {
			'type': 'ir.actions.act_window',
			'name': _('Korekta KSeF'),
			'res_model': 'ksef.korekta.wizard',
			'view_mode': 'form',
			'target': 'new',
			'context': {'default_move_id': self.id},
		}

	def action_create_ksef_correction(self, przyczyna=None, typ_korekty=None, data=None, dziennik=None,
			dziennik_noty=None):
		"""Nota techniczna odwracająca fakturę i faktura korygująca w szkicu.
		Parametry z kreatora „Korekta KSeF” (2.60); bez nich – dzisiejsza data i dzienniki z ustawień (#24)."""
		self.ensure_one()
		# ---------------------------------------------------------------------
		# 0. WALIDACJA
		# ---------------------------------------------------------------------
		self._ksef_korekta_warunki()

		# ---------------------------------------------------------------------
		# 1. Wywołanie standardowego wizardu Odoo (identycznie jak z UI)
		# ---------------------------------------------------------------------
		# Nota techniczna (pełne odwrócenie faktury) - w dzienniku not technicznych z ustawień (#24)
		data = data or fields.Date.context_today(self)
		dziennik, dziennik_noty = self._ksef_korekta_dzienniki(dziennik, dziennik_noty)
		wizard = self.env['account.move.reversal'].with_context(
			active_ids=[self.id],
			active_model='account.move',
		).create({
			'date': data,
			'journal_id': dziennik_noty.id,
			'reason': _('Korekta KSeF: %s') % self.name,
		})

		wizard.modify_moves()

		# W trybie „Odwróć i utwórz nową” new_move_ids zawiera tylko nową fakturę - notę
		# odwracającą szukamy po reversed_entry_id
		# 2.221: faktura sprzedaży (FA(3)) albo faktura VAT RR (in_invoice) – nota techniczna to odwrócenie
		typ_noty = {'out_invoice': 'out_refund', 'in_invoice': 'in_refund'}[self.move_type]
		correction = wizard.new_move_ids.filtered(lambda m: m.move_type == self.move_type)[:1]
		refund = self.reversal_move_ids.filtered(lambda m: m.move_type == typ_noty).sorted('id')[-1:]

		if not correction:
			raise UserError(_("Nie udało się utworzyć faktury korekty."))

		if refund:
			refund.ksef_nota_techniczna = True
		# Korekta KSeF w dzienniku korekt z ustawień (osobna numeracja); szkic bez numeru
		if dziennik and correction.journal_id != dziennik:
			correction.journal_id = dziennik

		# ---------------------------------------------------------------------
		# 2. OKREŚLENIE TYPU KOREKTY
		# ---------------------------------------------------------------------
		correction_type = self._get_ksef_correction_type()

		# ---------------------------------------------------------------------
		# 3. METADANE KSeF
		# ---------------------------------------------------------------------
		# Szablon eksportu: providera, przez którego wysłano fakturę korygowaną;
		# bez niego - providera firmy; w ostateczności szablon faktury korygowanej
		template = self._ksef_korekta_szablon()
		correction.write({
			'ksef_rodzaj_faktury': correction_type,
			'ksef_corrects_move_id': self.id,
			'ksef_numer_korygowanej': self.ksef_number,
			'ksef_creation_datetime': fields.Datetime.now(),
			'xml_export_template_id': template.id,
		})
		# Ustawienia z kreatora (2.60): PrzyczynaKorekty (szablon czyta pole ref), TypKorekty, data korekty
		if przyczyna:
			wartosci = {'ksef_przyczyna_korekty': przyczyna}
			if self._ksef_korekta_przyczyna_w_ref():
				wartosci['ref'] = przyczyna
			correction.write(wartosci)
		if typ_korekty:
			correction.ksef_correction_type = typ_korekty
		correction.invoice_date = data

		# ---------------------------------------------------------------------
		# 4. POWIĄZANIE LINII (GENERYCZNE)
		# ---------------------------------------------------------------------
		self._link_correction_lines(correction)

		# ---------------------------------------------------------------------
		# 5. HOOK SPECJALNY (ZAL / ROZ)
		# ---------------------------------------------------------------------
		self._apply_ksef_correction_strategy(correction)

		# ---------------------------------------------------------------------
		# 7. UI
		# ---------------------------------------------------------------------
		return {
			'type': 'ir.actions.act_window',
			'res_model': 'account.move',
			'res_id': correction.id,
			'view_mode': 'form',
			'target': 'current',
		}

	def _ksef_korekta_dzienniki(self, dziennik=None, dziennik_noty=None):
		"""(dziennik korekty, dziennik noty technicznej): z kreatora, z ustawień firmy (#24) albo dziennik faktury.
		Faktura VAT RR – nadpisane w ksef_vat_rr (2.221)."""
		self.ensure_one()
		company = self.company_id
		return (dziennik or company.ksef_correction_journal_id,
			dziennik_noty or company.ksef_technical_refund_journal_id or self.journal_id)

	def _ksef_korekta_szablon(self):
		"""Szablon eksportu korekty: providera, przez którego wysłano fakturę korygowaną; bez niego – providera
		firmy; w ostateczności szablon faktury korygowanej. Faktura VAT RR – nadpisane (szablon FA_RR)."""
		self.ensure_one()
		return (
			self._ksef_provider_export_template(self.company_id, self.ksef_log_id.provider_id)
			or self.xml_export_template_id
		)

	def _ksef_korekta_przyczyna_w_ref(self):
		"""FA(3): szablon czyta PrzyczynaKorekty z pola ref. Faktura VAT RR – nie (ref = numer dostawcy)."""
		return True

	###  'KOR_ZAL': 'KOR_ZAL',
	def _get_ksef_correction_type(self):
		self.ensure_one()

		mapping = {
			'VAT': 'KOR',
			'ZAL': 'KOR_ZAL',
			'ROZ': 'KOR_ROZ',
			'KOR': 'KOR',
			'KOR_ZAL': 'KOR_ZAL',
			'KOR_ROZ': 'KOR_ROZ',
		}

		return mapping.get(self.ksef_rodzaj_faktury, 'KOR')

	### 2. Linkowanie linii (wydzielone)
	def _link_correction_lines(self, correction):
		orig_lines = self.invoice_line_ids.sorted('sequence')
		corr_lines = correction.invoice_line_ids.sorted('sequence')

		for corr_line, orig_line in zip(corr_lines, orig_lines):
			corr_line.write({
				'ksef_corrected_line_id': orig_line.id,
				'ksef_corrects_move_id': self.id,
				'ksef_line_correction_type': 'after',
				'ksef_is_before_correction': False,
			})

			# znacznik na pozycji faktury pierwotnej (zatwierdzonej) - zapis systemowy poza blokadą edycji (#37)
			orig_line.with_context(ksef_bez_blokady=True).write({
				'ksef_line_correction_type': 'before',
				'ksef_is_before_correction': True,
			})

		# NrWierszaFa pary "przed/po" = numer pozycji korygowanej
		correction._ksef_assign_line_numbers()

	###	3. Strategia (najważniejsze)
	def _apply_ksef_correction_strategy(self, correction):
		self.ensure_one()

		if self.ksef_rodzaj_faktury == 'ZAL':
			self._apply_kor_zal_logic(correction)

		elif self.ksef_rodzaj_faktury == 'ROZ':
			self._apply_kor_roz_logic(correction)

	### 4. KOR_ZAL (minimalny działający wariant)
	def _apply_kor_zal_logic(self, correction):
		"""
		Minimalna wersja produkcyjna:
		- zachowuje powiązania z zamówieniem
		- przygotowuje dane pod XML
		"""
		if self.order_id:
			correction.order_id = self.order_id.id

		# opcjonalnie: kopiuj sale lines
		if hasattr(self, 'sale_order_line_ids'):
			correction.sale_order_line_ids = [(6, 0, self.sale_order_line_ids.ids)]

		# miejsce na przyszłe pola:
		# correction.ksef_order_value = ...
		# correction.ksef_p15zk = ...

	### 5. KOR_ROZ
	def _apply_kor_roz_logic(self, correction):
		"""
		ROZ = rozliczenie zaliczek
		"""
		if self.order_id:
			correction.order_id = self.order_id.id

		# zachowaj powiązania z ZAL
		if hasattr(self, 'sale_order_line_ids'):
			correction.sale_order_line_ids = [(6, 0, self.sale_order_line_ids.ids)]


#################################################################################
# ResPartnerKsef – pełna wersja z compute
#################################################################################
class ResPartnerKsef(models.Model):
	_inherit = "res.partner"

	ksef_address_line = fields.Char(string="Adres w KSeF", compute="_compute_ksef_address_line", store=True, copy=False,)
	ksef_is_foreign = fields.Boolean(string="Podmiot zagraniczny", compute="_compute_ksef_is_foreign", store=True, copy=False,)

	@api.depends("street", "street2", "zip", "city")
	def _compute_ksef_address_line(self):
		for rec in self:
			city_line = " ".join(filter(None, [(rec.zip or "").strip(), (rec.city or "").strip()]))
			parts = [(rec.street or "").strip(), (rec.street2 or "").strip(), city_line]
			rec.ksef_address_line = ", ".join(p for p in parts if p)

	@api.depends("country_id", "vat")
	def _compute_ksef_is_foreign(self):
		for rec in self:
			if rec.country_id and rec.country_id.code != "PL":
				rec.ksef_is_foreign = True
			else:
				rec.ksef_is_foreign = False


#################################################################################
# ResCompanyKsef – pełna wersja z compute
#################################################################################
class ResCompanyKsef(models.Model):
	_inherit = "res.company"

	vat_clean = fields.Char(string="NIP bez prefiksu", compute="_compute_vat_clean", store=True, copy=False,)
	ksef_address_line = fields.Char(string="Adres w KSeF", compute="_compute_ksef_address_line", store=True, copy=False,)

	@api.depends("vat")
	def _compute_vat_clean(self):
		for rec in self:
			if rec.vat:
				rec.vat_clean = rec.vat.replace("PL", "").replace("-", "").replace(" ", "")
			else:
				rec.vat_clean = False

	@api.depends("street", "street2", "zip", "city")
	def _compute_ksef_address_line(self):
		for rec in self:
			city_line = " ".join(filter(None, [(rec.zip or "").strip(), (rec.city or "").strip()]))
			parts = [(rec.street or "").strip(), (rec.street2 or "").strip(), city_line]
			rec.ksef_address_line = ", ".join(p for p in parts if p)

#################################################################################
#EoF
