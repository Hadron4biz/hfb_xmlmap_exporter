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
#   Rozszerzenie CommunicationLog dla importu faktur KSeF z XML do Odoo 18
#   Pełna obsługa typów faktur: VAT, ZAL, ROZ, KOR, KOR_ZAL, KOR_ROZ, UPR
#################################################################################

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from datetime import datetime, timedelta
import re
import os
import json
from lxml import etree
import base64
import subprocess
import tempfile
import logging
import uuid
import psycopg2
from pathlib import Path
import time
import signal
from markupsafe import Markup, escape
import hashlib
from .ksef_secrets import log_error
from .ksef_podmiot3 import ROLA_INNA, ROLE_PODMIOTU3
_logger = logging.getLogger(__name__)


class CommunicationLog(models.Model):
	_inherit = "communication.log"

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

	# +++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
	# TYLKO NA CZAS ROZWOJU - DO USUNIĘCIA PO IMPLEMENTACJI W NODE'ach
	# +++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
	def _process_kor_zal_correction_lines(self, xml_root, ns=None):
		"""
		Przetwarza wiersze korekty faktury zaliczkowej (KOR_ZAL)
		ze strukturą ZamowienieWiersz
		
		Nie korzysta z namespace - używa local-name().
		
		Returns:
			list: [(0, 0, line_vals), ...] dla invoice_line_ids
		"""
		lines_values = []
		
		# Znajdź WSZYSTKIE ZamowienieWiersz - bez namespace, tylko local-name
		try:
			zam_wiersze = xml_root.xpath("//*[local-name()='ZamowienieWiersz']")
		except Exception as e:
			log_error(_logger, "Error finding ZamowienieWiersz for KOR_ZAL: %s", e)
			zam_wiersze = []
		
		if not zam_wiersze:
			_logger.warning("KOR_ZAL: No ZamowienieWiersz found!")
			return lines_values
		
		_logger.debug("KOR_ZAL: Processing %d ZamowienieWiersz", len(zam_wiersze))
		
		# Grupuj wiersze po NrWierszaZam
		wiersze_by_nr = {}
		for zam_wiersz in zam_wiersze:
			nr_wiersza = self._get_xml_value(zam_wiersz, 'NrWierszaZam', ns) or "0"
			stan_przed_z = self._get_xml_value(zam_wiersz, 'StanPrzedZ', ns)
			
			wiersze_by_nr.setdefault(nr_wiersza, [])
			wiersze_by_nr[nr_wiersza].append({
				'element': zam_wiersz,
				'stan_przed_z': stan_przed_z,
				'is_before': stan_przed_z == '1',
				'is_after': stan_przed_z != '1'
			})
		
		# Przetwarzaj każdą grupę
		for nr_wiersza, wiersze_list in sorted(wiersze_by_nr.items(), key=lambda x: int(x[0])):
			if len(wiersze_list) != 2:
				_logger.warning("KOR_ZAL position %s: expected 2 elements, got %d", nr_wiersza, len(wiersze_list))
			
			# Sortuj: stan przed (1), potem stan po
			wiersze_list.sort(key=lambda x: 0 if x['is_before'] else 1)
			
			base_sequence = int(nr_wiersza) * 10
			
			# 1. Wiersz-note "ZALICZKA - STAN PRZED"
			lines_values.append((0, 0, {
				'name': f"### ZALICZKA - STAN PRZED korektą (poz. {nr_wiersza}) ###",
				'quantity': 0,
				'price_unit': 0,
				'display_type': 'line_note',
				'sequence': base_sequence - 5,
			}))
			
			# 2. Wiersze STAN PRZED (ujemne!)
			for wiersz_data in [w for w in wiersze_list if w['is_before']]:
				line_vals = self._create_kor_zal_line_from_element(
					wiersz_data['element'], ns, nr_wiersza, is_before=True
				)
				if line_vals:
					line_vals['sequence'] = base_sequence
					lines_values.append((0, 0, line_vals))
			
			# 3. Wiersz-note "ZALICZKA - STAN PO"
			lines_values.append((0, 0, {
				'name': f"### ZALICZKA - STAN PO korekcie (poz. {nr_wiersza}) ###",
				'quantity': 0,
				'price_unit': 0,
				'display_type': 'line_note',
				'sequence': base_sequence + 95,
			}))
			
			# 4. Wiersze STAN PO (dodatnie)
			for wiersz_data in [w for w in wiersze_list if w['is_after']]:
				line_vals = self._create_kor_zal_line_from_element(
					wiersz_data['element'], ns, nr_wiersza, is_before=False
				)
				if line_vals:
					line_vals['sequence'] = base_sequence + 100
					lines_values.append((0, 0, line_vals))
		
		# Sortuj według sequence
		lines_values.sort(key=lambda x: x[2].get('sequence', 0))
		
		_logger.debug("KOR_ZAL: Created %d total lines", len(lines_values))
		return lines_values

		
	def _create_kor_zal_line_from_element(self, element, ns, nr_wiersza, is_before=False):
		"""
		Tworzy wiersz faktury dla KOR_ZAL z elementu ZamowienieWiersz
		Obsługuje suffix Z we wszystkich polach
		"""
		# Pobierz wartości (używając suffixu Z!)
		p7z = self._get_xml_value(element, 'P_7Z', ns) or f"Zaliczka {nr_wiersza}"
		p8az = self._get_xml_value(element, 'P_8AZ', ns)
		p8bz = self._get_xml_value(element, 'P_8BZ', ns)
		p9az = self._get_xml_value(element, 'P_9AZ', ns)
		p11nettoz = self._get_xml_value(element, 'P_11NettoZ', ns)
		p12z = self._get_xml_value(element, 'P_12Z', ns)
		
		# Przygotuj wiersz
		line_vals = {
			'name': p7z,
			'ksef_line_no': int(nr_wiersza),
			#'ksef_is_advance_line': True,  # Flaga wiersza zaliczkowego
		}
		
		# ILOŚĆ - dla zaliczek zwykle 1, ale obsługujemy różne wartości
		quantity = 1.0
		if p8bz:
			try:
				quantity = float(p8bz.replace(',', '.'))
			except (ValueError, TypeError):
				quantity = 1.0
		
		# Dla korekt: stan przed = ujemny, stan po = dodatni
		if is_before:
			line_vals['quantity'] = -abs(quantity)
			line_vals['name'] = f"[ZAL-PRZED] {p7z}"
		else:
			line_vals['quantity'] = abs(quantity)
			line_vals['name'] = f"[ZAL-PO] {p7z}"
		
		# CENA JEDNOSTKOWA - preferuj P_9AZ
		price_unit = 0.0
		if p9az:
			try:
				price_unit = float(p9az.replace(',', '.'))
			except (ValueError, TypeError):
				pass
		
		# Fallback: oblicz z netto/ilość
		if price_unit == 0.0 and p11nettoz:
			try:
				netto = float(p11nettoz.replace(',', '.'))
				if quantity != 0:
					price_unit = abs(netto / quantity)
			except (ValueError, TypeError):
				pass
		
		line_vals['price_unit'] = price_unit
		
		# PODATEK - P_12Z (23, 8, zw, np, etc.)
		if p12z:
			tax_ids = self._find_tax_ids_by_name(p12z)
			if tax_ids:
				line_vals['tax_ids'] = [(6, 0, tax_ids)]
			else:
				_logger.warning("KOR_ZAL: Tax not found for %s", p12z)
		
		# JEDNOSTKA MIARY - P_8AZ
		if p8az:
			uom = self._find_uom_by_name(p8az)
			if uom:
				line_vals['product_uom_id'] = uom.id
		
		# Dodatkowe info dla debugowania
		if p11nettoz:
			try:
				netto_val = float(p11nettoz.replace(',', '.'))
				line_vals['ksef_correction_info'] = f"Netto: {netto_val}"
			except:
				pass
		
		_logger.debug(
			"KOR_ZAL line %s: %s, qty=%s, price=%s",
			"PRZED" if is_before else "PO",
			line_vals['name'],
			line_vals['quantity'],
			line_vals['price_unit'],
		)
		
		return line_vals	
		
	def _get_xml_value(self, container, field_name, ns=None):
		"""
		Pobiera wartość tekstową z elementu XML.
		Nie korzysta z namespace - używa local-name().
		Obsługuje suffixy Z dla faktur zaliczkowych.
		
		Args:
			container: element XML (lxml object)
			field_name: nazwa pola do znalezienia (np. 'P_7', 'P_7Z')
			ns: ignorowany (pozostawiony dla kompatybilności)
		
		Returns:
			string or None
		"""
		# Lista wariantów do wypróbowania (dla suffixów Z)
		versions_to_try = [field_name]
		
		# Jeśli pole kończy się na Z, spróbuj też bez Z
		if field_name.endswith('Z'):
			versions_to_try.append(field_name[:-1])
		
		# Jeśli pole nie kończy się na Z i zaczyna się od P_, spróbuj też z Z
		elif not field_name.endswith('Z') and field_name.startswith('P_'):
			versions_to_try.append(f"{field_name}Z")
		
		# Próba dla każdego wariantu
		for version in versions_to_try:
			try:
				# Użyj local-name() - działa niezależnie od namespace
				elements = container.xpath(f".//*[local-name()='{version}']")
				
				if elements and elements[0] is not None and elements[0].text:
					return elements[0].text.strip()
					
			except Exception as e:
				_logger.debug("Error getting XML value for %s (tried %s): %s", field_name, version, e)
				continue
		
		return None

	# ++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
	def _create_correction_line_from_element(self, element, ns, nr_wiersza, is_before=False):
		"""
		Tworzy wiersz faktury z elementu FaWiersz z uwzględnieniem:
		- is_before=True: ilość ujemna (StanPrzed=1)
		- is_before=False: normalna ilość
		"""
		# Pobierz wartości
		p7 = self._get_xml_value(element, 'P_7', ns) or f"Pozycja {nr_wiersza}"
		p8a = self._get_xml_value(element, 'P_8A', ns)
		p8b = self._get_xml_value(element, 'P_8B', ns)
		p9a = self._get_xml_value(element, 'P_9A', ns)
		p11 = self._get_xml_value(element, 'P_11', ns)
		p12 = self._get_xml_value(element, 'P_12', ns)
		p9b = self._get_xml_value(element, 'P_9B', ns)
		p11a = self._get_xml_value(element, 'P_11A', ns)
		p10 = self._get_xml_value(element, 'P_10', ns)
		
		# Przygotuj wiersz
		line_vals = {
			'name': p7,
			'sequence': int(nr_wiersza) * 10,  # Zachowujemy oryginalny numer
		}
		
		# ILOŚĆ - kluczowa logika!
		if p8b:
			try:
				quantity = float(p8b.replace(',', '.'))
				if is_before:
					# Stan przed: ilość UJEMNA
					line_vals['quantity'] = -abs(quantity)
					line_vals['name'] = f"[PRZED] {p7}"
				else:
					# Stan po: ilość normalna
					line_vals['quantity'] = abs(quantity)
					line_vals['name'] = f"[PO] {p7}"
			except:
				line_vals['quantity'] = -1.0 if is_before else 1.0
		else:
			line_vals['quantity'] = -1.0 if is_before else 1.0
		
		# CENA JEDNOSTKOWA
		price_set = False
		is_gross_variant = False

		if p9a:
			try:
				line_vals['price_unit'] = float(p9a.replace(',', '.'))
				price_set = True
			except:
				pass
		
		if not price_set and p11 and p8b:
			try:
				netto = float(p11.replace(',', '.'))
				ilosc = float(p8b.replace(',', '.'))
				if ilosc != 0:
					line_vals['price_unit'] = abs(netto / ilosc)
					price_set = True
			except:
				pass

		# Wariant brutto (P_9B/P_11A, art. 106e ust. 7) - przelicz na netto stawką P_12
		if not price_set and (p9b or p11a):
			is_gross_variant = True
			try:
				rate = float(p12.replace(',', '.')) if p12 else 0.0
			except:
				rate = 0.0
			divisor = (1 + rate / 100) if rate else 1.0

			if p9b:
				try:
					line_vals['price_unit'] = float(p9b.replace(',', '.')) / divisor
					price_set = True
				except:
					pass

			if not price_set and p11a and p8b:
				try:
					netto = float(p11a.replace(',', '.')) / divisor
					ilosc = float(p8b.replace(',', '.'))
					if ilosc != 0:
						line_vals['price_unit'] = abs(netto / ilosc)
						price_set = True
				except:
					pass
		
		if not price_set:
			line_vals['price_unit'] = 0.0

		# OPUST (P_10) - w domenie zgodnej z wariantem ceny (netto albo,
		# dla art. 106e ust. 7, brutto - wtedy sprowadzamy do netto tym
		# samym dzielnikiem co price_unit).
		if p10:
			try:
				discount_amount = float(p10.replace(',', '.'))
				if is_gross_variant:
					discount_amount = discount_amount / divisor
				base = line_vals['price_unit'] * abs(line_vals.get('quantity') or 0)
				if base:
					line_vals['discount'] = (discount_amount / base) * 100
			except:
				pass
		
		# PODATEK
		if p12:
			tax_ids = self._find_tax_ids_by_name(p12)
			if tax_ids:
				line_vals['tax_ids'] = [(6, 0, tax_ids)]
		
		# JEDNOSTKA MIARY
		if p8a:
			uom = self._find_uom_by_name(p8a)
			if uom:
				line_vals['product_uom_id'] = uom.id
		
		# DODATKOWE INFORMACJE
		if is_before:
			line_vals['ksef_is_before_correction'] = True

		# Wzbogacenie o UU_ID, Indeks, GTIN, CN, PKWiU, GTU, KursWaluty,
		# P_12_Zal_15 oraz surowe pola ksef_p_* (communication_provider_ksef_line_import.py)
		self._enrich_line_vals_ksef_extra(line_vals, element, ns)
		
		_logger.debug(
			"Correction line: %s (before=%s), qty=%s, price=%s",
			line_vals['name'],
			is_before,
			line_vals['quantity'],
			line_vals['price_unit'],
		)
		
		return line_vals

	def _process_ksef_correction_invoice(self, xml_root, template):
		"""
		Specjalna metoda do przetwarzania faktur korekt KSeF (KOR, KOR_ZAL, KOR_ROZ)
		z bezpośrednim parsowaniem XML (niezależnie od template node'ów)
		"""
		values = {}
		ns_uri = xml_root.nsmap.get(None)
		ns = {'ns': ns_uri} if ns_uri else {}
		
		_logger.debug("Processing KSeF correction with direct XML parsing")
		
		# 1. Ustal typ faktury
		rodzaj = self._extract_direct_value(xml_root, './/RodzajFaktury')
		if not rodzaj:
			rodzaj = 'KOR'  # domyślnie
		
		values['ksef_rodzaj_faktury'] = rodzaj
		values['move_type'] = self._ksef_typy_dokumentu(korekta=True)[0]
		# kontrahent: zakup - sprzedawca (Podmiot1), sprzedaż (#44) - nabywca (Podmiot2)
		strona = 'Podmiot2' if self._ksef_odtwarzana_sprzedaz() else 'Podmiot1'
		
		# 2. Znajdź partnera (Podmiot1) - BEZPOŚREDNIO z XML
		partner_nip = None
		for xpath in [
			f'.//{strona}//NIP',
			f'.//{{http://crd.gov.pl/wzor/2025/06/25/13775/}}{strona}//{{http://crd.gov.pl/wzor/2025/06/25/13775/}}NIP',
		]:
			partner_nip = self._extract_direct_value(xml_root, xpath)
			if partner_nip:
				break
		
		if partner_nip:
			partner = self._find_partner_by_nip(partner_nip)
			if partner:
				values['partner_id'] = partner.id
				_logger.debug("Found partner by NIP: %s (%s)", partner_nip, partner.name)
			else:
				_logger.warning("Partner not found for NIP: %s", partner_nip)
				values['requires_reversed_entry'] = True
				values['state'] = 'draft'
		
		# 3. Znajdź numer KSeF faktury korygowanej
		corrected_ksef_number = None
		for xpath in [
			'.//NrKSeFFaKorygowanej',
			f'.//{{http://crd.gov.pl/wzor/2025/06/25/13775/}}NrKSeFFaKorygowanej',
		]:
			corrected_ksef_number = self._extract_direct_value(xml_root, xpath)
			if corrected_ksef_number:
				break
		
		if corrected_ksef_number:
			values['ksef_corrected_ref'] = corrected_ksef_number
			values['ksef_numer_korygowanej'] = corrected_ksef_number
			
			# Szukaj faktury do skorygowania
			domena = [
				('ksef_number', '=', corrected_ksef_number),
				('company_id', '=', self.company_id.id),
			]
			if self._ksef_odtwarzana_sprzedaz():		# #44: korekta sprzedaży - faktura sprzedaży
				domena.append(('move_type', '=', 'out_invoice'))
			corrected_invoice = self.env['account.move'].search(domena, limit=1)
			
			if corrected_invoice:
				values['reversed_entry_id'] = corrected_invoice.id
				values['requires_reversed_entry'] = False
				_logger.debug("Found corrected invoice: %s (ID: %d)", corrected_invoice.name, corrected_invoice.id)
			else:
				values['requires_reversed_entry'] = True
				values['state'] = 'draft'
				_logger.warning("Corrected invoice not found: %s", corrected_ksef_number)
		
		# 4. Pobierz inne kluczowe pola (P_1, P_2, P_6)
		p1 = self._extract_direct_value(xml_root, './/P_1')  # Data wystawienia
		p2 = self._extract_direct_value(xml_root, './/P_2')  # Numer faktury
		p6 = self._extract_direct_value(xml_root, './/P_6')  # Data sprzedaży

		# 4.B NUMER KSeF (zawsze)
		if self.ksef_invoice_number:
			values['ksef_number'] = self.ksef_invoice_number

		if p1:
			values['invoice_date'] = self._parse_date(p1)
		if p2:
			values['ref'] = p2
			values['invoice_origin'] = p2
		if p6:
			values['date'] = self._parse_date(p6)
		
		# 5. Typ i przyczyna korekty, P_15ZK (KOR_ZAL)
		typ_korekty = self._extract_direct_value(xml_root, './/TypKorekty')
		if typ_korekty:
			values['ksef_correction_type_code'] = typ_korekty
			if typ_korekty in ('1', '2', '3'):
				values['ksef_correction_type'] = typ_korekty

		przyczyna = self._extract_direct_value(xml_root, './/PrzyczynaKorekty')
		if przyczyna:
			values['ksef_przyczyna_korekty'] = przyczyna

		p15zk = self._extract_direct_value(xml_root, './/P_15ZK')
		if p15zk:
			try:
				values['ksef_p15zk'] = float(p15zk)
			except ValueError:
				_logger.warning("Nieprawidłowa wartość P_15ZK: %s", p15zk)
		
		# 6. SPECJALNE PRZETWARZANIE WIERSZY KOREKTY
		if rodzaj == 'KOR_ZAL':
			lines_values = self._process_kor_zal_correction_lines(xml_root, ns)
		else:  # KOR, KOR_ROZ
			lines_values = self._process_correction_lines_with_notes(xml_root, ns)

		if lines_values:
			values['invoice_line_ids'] = lines_values
			_logger.debug("Added %d correction lines (with notes)", len(lines_values))
		# Kierunek korekty (2.106): zmniejszenie - korekta (refund) z kwotą dodatnią, zwiększenie - faktura
		self._ksef_ustaw_kierunek_korekty(values)
		
		# 7. Domyślne wartości
		if 'company_id' not in values:
			values['company_id'] = self.env.company.id
		
		if 'journal_id' not in values:
			journal = self._ksef_dziennik_odtworzenia()
			if journal:
				values['journal_id'] = journal.id
		
		_logger.debug(
			"Correction invoice prepared: %d fields, %d lines",
			len(values),
			len(lines_values) if 'invoice_line_ids' in values else 0,
		)
		
		_logger.debug("Correction processing complete:")
		_logger.debug("- Type: %s", rodzaj)
		_logger.debug("- Partner: %s", values.get('partner_id', 'Not found'))
		_logger.debug("- Corrected invoice: %s", values.get('reversed_entry_id', 'Not found'))
		_logger.debug("- Lines: %s", len(lines_values) if 'invoice_line_ids' in values else 0)
		_logger.debug("- Special fields: %s", [k for k in values.keys() if 'ksef' in k])

		return values

	def _ksef_ustaw_kierunek_korekty(self, values):
		"""Typ dokumentu i znaki pozycji korekty wg zmiany wartości (2.106).

		Pozycje korekty powstają w konwencji faktury: „stan przed” ujemny, „stan po” dodatni, więc suma
		pozycji = zmiana netto. Korekta zmniejszająca (zmiana ≤ 0) w Odoo jest korektą (in_refund /
		out_refund), w której kwoty są dodatnie – znaki pozycji są odwracane („przed” dodatnie, „po”
		ujemne). Korekta zwiększająca (zmiana > 0) jest fakturą (in_invoice / out_invoice) z rodzajem
		KOR, bez odwrócenia znaków i bez reversed_entry_id (powiązanie z fakturą korygowaną zostaje
		w numerze faktury korygowanej).
		"""
		pozycje = [
			v for _c, _i, v in values.get('invoice_line_ids') or []
			if isinstance(v, dict) and v.get('display_type') not in ('line_note', 'line_section')
		]
		zmiana = sum(
			(v.get('quantity') or 0.0) * (v.get('price_unit') or 0.0) * (1 - (v.get('discount') or 0.0) / 100)
			for v in pozycje
		)
		if round(zmiana, 2) > 0:
			values['move_type'] = self._ksef_typy_dokumentu(korekta=False)[0]
			values.pop('reversed_entry_id', None)
			_logger.debug("Korekta zwiększająca (%.2f) - faktura %s", zmiana, values['move_type'])
			return
		values['move_type'] = self._ksef_typy_dokumentu(korekta=True)[0]
		for v in pozycje:
			if v.get('quantity'):
				v['quantity'] = -v['quantity']

	def _process_correction_lines_with_notes(self, xml_root, ns=None):
		"""
		Przetwarza wiersze korekty zgodnie z wymaganiami:
		1. NrWierszaFa zachowujemy (nie zwiększamy)
		2. Dla StanPrzed=1: ilość ujemna
		3. Dodajemy wiersze-note "stan przed" i "stan po"
		
		Nie korzysta z namespace - używa local-name().
		
		Returns:
			list: [(0, 0, line_vals), ...] dla invoice_line_ids
		"""
		lines_values = []
		
		# Znajdź wszystkie FaWiersz - bez namespace, tylko local-name
		try:
			fa_wiersze = xml_root.xpath("//*[local-name()='FaWiersz']")
		except Exception as e:
			log_error(_logger, "Error finding FaWiersz for correction: %s", e)
			fa_wiersze = []
		
		_logger.debug("Found %d FaWiersz elements for correction processing", len(fa_wiersze))
		
		# Grupuj wiersze po numerze
		wiersze_by_nr = {}
		for fa_wiersz in fa_wiersze:
			nr_wiersza = self._get_xml_value(fa_wiersz, 'NrWierszaFa', ns) or "0"
			stan_przed = self._get_xml_value(fa_wiersz, 'StanPrzed', ns)
			
			wiersze_by_nr.setdefault(nr_wiersza, [])
			wiersze_by_nr[nr_wiersza].append({
				'element': fa_wiersz,
				'stan_przed': stan_przed,
				'is_before': stan_przed == '1',
				'is_after': stan_przed != '1'
			})
		
		# Przetwarzaj każdą grupę wierszy
		for nr_wiersza, wiersze_list in sorted(wiersze_by_nr.items(), key=lambda x: int(x[0])):
			_logger.debug("Processing correction group for position %s: %d elements", nr_wiersza, len(wiersze_list))
			
			# Sortuj: najpierw stan przed (1), potem stan po (None/0)
			wiersze_list.sort(key=lambda x: 0 if x['is_before'] else 1)
			
			base_sequence = int(nr_wiersza) * 10
			
			# 1. Dodaj wiersz-note "stan przed"
			lines_values.append((0, 0, {
				'name': f"### STAN PRZED korektą (pozycja {nr_wiersza}) ###",
				'quantity': 0,
				'price_unit': 0,
				'display_type': 'line_note',
				'sequence': base_sequence - 5,
			}))
			
			# 2. Przetwórz wiersze STAN PRZED
			for wiersz_data in [w for w in wiersze_list if w['is_before']]:
				line_vals = self._create_correction_line_from_element(
					wiersz_data['element'], ns, nr_wiersza, is_before=True
				)
				if line_vals:
					line_vals['sequence'] = base_sequence
					lines_values.append((0, 0, line_vals))
			
			# 3. Dodaj wiersz-note "stan po"
			lines_values.append((0, 0, {
				'name': f"### STAN PO korekcie (pozycja {nr_wiersza}) ###",
				'quantity': 0,
				'price_unit': 0,
				'display_type': 'line_note',
				'sequence': base_sequence + 95,
			}))
			
			# 4. Przetwórz wiersze STAN PO
			for wiersz_data in [w for w in wiersze_list if w['is_after']]:
				line_vals = self._create_correction_line_from_element(
					wiersz_data['element'], ns, nr_wiersza, is_before=False
				)
				if line_vals:
					line_vals['sequence'] = base_sequence + 100
					lines_values.append((0, 0, line_vals))
		
		# Sortuj według sequence
		lines_values.sort(key=lambda x: x[2].get('sequence', 0))
		
		_logger.debug("Correction lines with notes: created %d total lines", len(lines_values))
		return lines_values

	def _extract_direct_value(self, xml_root, xpath):
		"""
		Wyciąga wartość bezpośrednio z XML (niezależnie od template).
		Nie korzysta z namespace - używa local-name().
		
		Args:
			xml_root: root element XML
			xpath: ścieżka w formacie .//NazwaElementu lub //NazwaElementu
		
		Returns:
			string or None
		"""
		try:
			# Wyciągnij nazwę elementu z xpath
			# Obsługa formatów: .//Element, //Element, Element
			if xpath.startswith('.//'):
				element_name = xpath[3:]
			elif xpath.startswith('//'):
				element_name = xpath[2:]
			else:
				element_name = xpath
			
			# Użyj local-name() - działa niezależnie od namespace
			elements = xml_root.xpath(f"//*[local-name()='{element_name}']")
			
			if elements and elements[0] is not None and elements[0].text:
				return elements[0].text.strip()
				
		except Exception as e:
			_logger.debug("Direct extraction error for %s: %s", xpath, e)
		
		return None

	# =========================================================================
	# GŁÓWNA METODA IMPORTU ZAL
	# =========================================================================
	def _process_invoice_lines_zal(self, xml_root, line_nodes, ns=None):
		"""
		Pozycje faktury zaliczkowej (ZAL) przy imporcie.

		Kwoty faktury = kwota zaliczki z podsumowania P_13_x / P_14_x (ew. P_15) -
		tak jak na dokumencie, niezależnie od procentu zaliczki. ZamowienieWiersz
		opisują całe zamówienie (FA(3): dane informacyjne, nie pozycje sprzedaży),
		więc trafiają na fakturę jako notatki, bez wpływu na kwoty.
		Nie korzysta z namespace - używa local-name().

		Returns:
			list: [(0, 0, line_vals), ...] dla invoice_line_ids
		"""
		lines_values = self._build_zal_lines_from_summary(xml_root)

		try:
			order_rows = xml_root.xpath("//*[local-name()='ZamowienieWiersz']")
		except Exception as e:
			log_error(_logger, "Error finding ZamowienieWiersz: %s", e)
			order_rows = []

		if order_rows:
			sequence = (len(lines_values) + 1) * 10
			lines_values.append((0, 0, {
				'display_type': 'line_note',
				'sequence': sequence,
				'name': _("Przedmiot zamówienia (ZamowienieWiersz, informacyjnie - kwoty faktury wg zaliczki):"),
			}))
			for index, row in enumerate(order_rows, start=1):
				sequence += 1
				lines_values.append((0, 0, {
					'display_type': 'line_note',
					'sequence': sequence,
					'name': self._zal_order_row_text(row, index, ns),
				}))
			_logger.debug("ZAL: %d pozycji z podsumowania, %d wierszy zamówienia jako notatki",
				len(lines_values) - len(order_rows) - 1, len(order_rows))

		return lines_values

	def _zal_order_row_text(self, row, index, ns=None):
		"""Opis wiersza zamówienia: "1. Nazwa - 2 szt × 100,00 = 200,00 netto, VAT 23"."""
		def value(tag):
			return (self._get_xml_value(row, tag, ns) or '').strip()

		nr = value('NrWierszaZam') or str(index)
		parts = [f"{nr}. {value('P_7Z') or _('Pozycja zamówienia')}"]
		qty, uom, price, net = value('P_8BZ'), value('P_8AZ'), value('P_9AZ'), value('P_11NettoZ')
		amount = ""
		if qty:
			amount = f"{qty} {uom}".strip()
			if price:
				amount += f" × {price}"
		if net:
			amount = f"{amount} = {net} netto" if amount else f"{net} netto"
		if amount:
			parts.append(amount)
		rate = value('P_12Z')
		if rate:
			parts.append(f"VAT {rate}")
		return " – ".join(parts)

	# Kwota VAT wg stawki w podsumowaniu FA(3): (pole, stawka %)
	KSEF_TAX_SUMMARY_FIELDS = [
		('P_14_1', 23.0),
		('P_14_2', 8.0),
		('P_14_3', 5.0),
		('P_14_4', 4.0),
	]
	# Maksymalna różnica (na stawkę) traktowana jako różnica z zaokrąglenia
	KSEF_TAX_ROUNDING_TOLERANCE = 0.05

	def _ksef_align_imported_taxes(self, invoice, xml_root, rodzaj):
		"""Ustawia kwoty VAT zaimportowanej faktury zakupu na kwoty z dokumentu (P_14_x).

		Nabywca odlicza VAT wykazany w fakturze (art. 86 ust. 2 pkt 1 lit. a ustawy
		o VAT); dla faktury zaliczkowej VAT liczony jest "w stu" od brutto
		(art. 106f ust. 1 pkt 3), więc VAT wyliczony przez Odoo od netto może różnić
		się o grosze. Różnica do KSEF_TAX_ROUNDING_TOLERANCE na stawkę jest
		poprawiana na linii podatku (zobowiązanie przelicza Odoo); większa - tylko
		informacja w historii (raczej błędna stawka niż zaokrąglenie).

		Faktury VAT, ZAL i ROZ w walucie firmy (ROZ po dodaniu linii rozliczenia
		zaliczek - _ksef_add_roz_settlement_lines); w korektach P_14_x to różnica
		i nie odpowiada wprost liniom podatku.

		Returns:
			list: komunikaty do historii faktury
		"""
		messages = []
		if rodzaj not in ('VAT', 'ZAL', 'ROZ') or invoice.state != 'draft' \
				or invoice.move_type not in ('in_invoice', 'in_refund', 'out_invoice', 'out_refund'):
			return messages
		if invoice.currency_id != invoice.company_id.currency_id:
			return messages

		def fa_amount(tag):
			found = xml_root.xpath(f"//*[local-name()='Fa']/*[local-name()='{tag}']")
			if not found or not (found[0].text or '').strip():
				return None
			try:
				return float(found[0].text.strip().replace(',', '.'))
			except ValueError:
				return None

		currency = invoice.currency_id
		# znak linii podatku: zakup / korekta sprzedaży - Wn (+), sprzedaż / korekta zakupu - Ma (-)
		sign = 1 if invoice.move_type in ('in_invoice', 'out_refund') else -1
		for tag, rate in self.KSEF_TAX_SUMMARY_FIELDS:
			document_vat = fa_amount(tag)
			if document_vat is None:
				continue
			tax_lines = invoice.line_ids.filtered(
				lambda l: l.display_type == 'tax' and l.tax_line_id
				and l.tax_line_id.amount_type == 'percent'
				and currency.compare_amounts(l.tax_line_id.amount, rate) == 0
			)
			if not tax_lines:
				continue
			current_vat = sign * sum(tax_lines.mapped('amount_currency'))
			difference = currency.round(document_vat - current_vat)
			if currency.is_zero(difference):
				continue
			if len(tax_lines) > 1:
				messages.append(_(
					"⚠️ VAT %(rate)s%%: w Odoo %(odoo).2f, w dokumencie (%(tag)s) %(doc).2f - "
					"kilka linii podatku dla stawki, kwota nie została zmieniona."
				) % {'rate': int(rate), 'odoo': current_vat, 'tag': tag, 'doc': document_vat})
				continue
			if abs(difference) > self.KSEF_TAX_ROUNDING_TOLERANCE:
				messages.append(_(
					"⚠️ VAT %(rate)s%%: w Odoo %(odoo).2f, w dokumencie (%(tag)s) %(doc).2f - "
					"różnica %(diff).2f większa niż zaokrąglenie, sprawdź stawki pozycji."
				) % {'rate': int(rate), 'odoo': current_vat, 'tag': tag, 'doc': document_vat, 'diff': difference})
				continue
			amount = sign * document_vat
			tax_lines.write({'amount_currency': amount, 'balance': amount})
			messages.append(_(
				"🧮 VAT %(rate)s%% dopasowany do dokumentu (%(tag)s): %(odoo).2f → %(doc).2f "
				"(różnica z zaokrąglenia)."
			) % {'rate': int(rate), 'odoo': current_vat, 'tag': tag, 'doc': document_vat})
			_logger.info("Import KSeF %s: VAT %s%% %.2f -> %.2f (%s)",
				invoice.ref or invoice.id, int(rate), current_vat, document_vat, tag)
		return messages

	# Podstawa opodatkowania wg stawki w podsumowaniu FA(3): (pole, stawka %)
	KSEF_NET_SUMMARY_FIELDS = [
		('P_13_1', 23.0),
		('P_13_2', 8.0),
		('P_13_3', 5.0),
		('P_13_4', 4.0),
	]

	def _ksef_add_roz_settlement_lines(self, invoice, xml_root, rodzaj, zal_numbers=None):
		"""Faktura rozliczeniowa (ROZ): linie rozliczenia zaliczek.

		W ROZ pozycje (FaWiersz) obejmują całą dostawę (art. 106f ust. 3 ustawy o VAT),
		a podsumowanie P_13_x / P_14_x / P_15 - tylko pozostałą kwotę po odjęciu
		zaliczek. Bez korekty Odoo zaksięgowałoby pełną wartość, a VAT z zaliczek
		zostałby odliczony drugi raz.

		Dla każdej stawki: rozliczenie = netto pozycji w Odoo - P_13_x z dokumentu
		(brak P_13_x = 0, czyli stawka w całości rozliczona zaliczką). Linia ujemna
		z tym samym podatkiem; konto z pozycji powiązanej faktury ZAL (zakupu),
		gdy jej brak - domyślne konto (ostrzeżenie w historii). VAT do P_14_x
		dopasowuje potem _ksef_align_imported_taxes.

		Returns:
			list: komunikaty do historii faktury
		"""
		messages = []
		if rodzaj != 'ROZ' or invoice.state != 'draft' or invoice.move_type not in ('in_invoice', 'out_invoice'):
			return messages

		def fa_amount(tag):
			found = xml_root.xpath(f"//*[local-name()='Fa']/*[local-name()='{tag}']")
			if not found or not (found[0].text or '').strip():
				return None
			try:
				return float(found[0].text.strip().replace(',', '.'))
			except ValueError:
				return None

		document_nets = {tag: fa_amount(tag) for tag, _rate in self.KSEF_NET_SUMMARY_FIELDS}
		if all(v is None for v in document_nets.values()) and fa_amount('P_15') is None:
			messages.append(_("⚠️ Faktura rozliczeniowa bez podsumowania (P_13_x, P_15) - "
				"zaliczki nie zostały odjęte, sprawdź kwoty."))
			return messages

		currency = invoice.currency_id
		zal_moves = invoice.ksef_related_zal_ids.filtered(
			lambda m: m.move_type == invoice.move_type and m.company_id == invoice.company_id)
		zal_label = ', '.join(zal_numbers or zal_moves.mapped('ksef_number')) or _('brak numeru')

		def has_rate(line, rate):
			return any(
				t.amount_type == 'percent' and currency.compare_amounts(t.amount, rate) == 0
				for t in line.tax_ids
			)

		new_lines = []
		for tag, rate in self.KSEF_NET_SUMMARY_FIELDS:
			lines = invoice.invoice_line_ids.filtered(
				lambda l: l.display_type == 'product' and has_rate(l, rate))
			if not lines:
				continue
			odoo_net = sum(lines.mapped('price_subtotal'))
			document_net = document_nets.get(tag) or 0.0
			settlement = currency.round(odoo_net - document_net)
			if currency.is_zero(settlement):
				continue
			if settlement < 0:
				messages.append(_(
					"⚠️ Stawka %(rate)s%%: netto pozycji %(odoo).2f mniejsze niż %(tag)s %(doc).2f - "
					"rozliczenie zaliczki nie zostało dodane, sprawdź kwoty."
				) % {'rate': int(rate), 'odoo': odoo_net, 'tag': tag, 'doc': document_net})
				continue

			zal_lines = zal_moves.invoice_line_ids.filtered(
				lambda l: l.display_type == 'product' and has_rate(l, rate))
			vals = {
				'name': _("Rozliczenie zaliczki – stawka %(rate)s%% (KSeF: %(zal)s)") % {
					'rate': int(rate), 'zal': zal_label},
				'quantity': 1.0,
				'price_unit': -settlement,
				'tax_ids': [(6, 0, lines[0].tax_ids.ids)],
				'sequence': max(invoice.invoice_line_ids.mapped('sequence') or [0]) + 10 + len(new_lines),
			}
			if zal_lines:
				vals['account_id'] = zal_lines[0].account_id.id
			else:
				messages.append(_(
					"⚠️ Stawka %(rate)s%%: brak zaimportowanej faktury zaliczkowej - linia rozliczenia "
					"na koncie domyślnym, sprawdź konto."
				) % {'rate': int(rate)})
			new_lines.append((0, 0, vals))
			messages.append(_(
				"➖ Rozliczenie zaliczki %(rate)s%%: netto %(amount).2f (pozycje %(odoo).2f - %(tag)s %(doc).2f)."
			) % {'rate': int(rate), 'amount': settlement, 'odoo': odoo_net, 'tag': tag, 'doc': document_net})

		if new_lines:
			invoice.write({'invoice_line_ids': new_lines})
			_logger.info("Import KSeF %s: ROZ - %d linii rozliczenia zaliczek",
				invoice.ref or invoice.id, len(new_lines))
		return messages

	def _ksef_check_imported_total(self, invoice, xml_root, rodzaj):
		"""Ostrzeżenie, gdy kwota do zapłaty w Odoo różni się od P_15 dokumentu."""
		if rodzaj not in ('VAT', 'ZAL', 'ROZ') or invoice.move_type not in ('in_invoice', 'out_invoice'):
			return []
		found = xml_root.xpath("//*[local-name()='Fa']/*[local-name()='P_15']")
		try:
			p15 = float(found[0].text.strip().replace(',', '.')) if found and found[0].text else None
		except ValueError:
			p15 = None
		if p15 is None or invoice.currency_id.compare_amounts(invoice.amount_total, p15) == 0:
			return []
		return [_(
			"⚠️ Kwota do zapłaty w Odoo %(odoo).2f różni się od kwoty z dokumentu (P_15) %(doc).2f."
		) % {'odoo': invoice.amount_total, 'doc': p15}]

	# Pola podsumowania FA(3) dla zaliczki: (netto, VAT, etykieta, klucz dla _find_tax_ids_by_name)
	# Spójne z VAT_SUMMARY_FIELDS w reports/invoice_report.py (fallback PDF dla ZAL).
	ZAL_SUMMARY_FIELDS = [
		('P_13_1', 'P_14_1', '23%', '23'),
		('P_13_2', 'P_14_2', '8%', '8'),
		('P_13_3', 'P_14_3', '5%', '5'),
		('P_13_4', 'P_14_4', 'ryczałt TAXI', None),
		('P_13_5', 'P_14_5', 'procedura szczególna', None),
		('P_13_6_1', None, '0%', '0'),
		('P_13_6_2', None, '0% WDT', '0 wdt'),
		('P_13_6_3', None, '0% EX', '0 ex'),
		('P_13_7', None, 'zw', 'zw'),
		('P_13_8', None, 'np', 'np'),
		('P_13_9', None, 'np UE', 'np'),
		('P_13_10', None, 'oo', 'oo'),
		('P_13_11', None, 'marża', None),
	]

	def _build_zal_lines_from_summary(self, xml_root):
		"""
		Kwota zaliczki jako jawne pozycje faktury ZAL (z podsumowania dokumentu).

		- jedna pozycja na każdą niezerową podstawę P_13_x (qty=1, cena = netto),
		  z podatkiem dobranym wg stawki,
		- gdy brak P_13_x, a jest P_15 - jedna pozycja brutto bez podatku,
		- rozbieżność VAT wyliczonego vs P_14_x / suma vs P_15 jest tylko logowana
		  (pozycje są zawsze tworzone z kwot z XML).

		Returns:
			list: [(0, 0, line_vals), ...]
		"""
		def fa_value(tag):
			try:
				el = xml_root.xpath(
					f"//*[local-name()='Fa']/*[local-name()='{tag}']")
			except Exception:
				return None
			if el and el[0].text and el[0].text.strip():
				return el[0].text.strip()
			return None

		def to_float(val):
			if val in (None, ''):
				return None
			try:
				return float(val.replace(',', '.').replace(' ', ''))
			except (ValueError, AttributeError):
				return None

		lines_values = []
		sum_net = sum_vat = 0.0

		for net_tag, vat_tag, label, tax_key in self.ZAL_SUMMARY_FIELDS:
			net = to_float(fa_value(net_tag))
			if not net:
				continue
			vat = to_float(fa_value(vat_tag)) if vat_tag else None
			sum_net += net
			sum_vat += vat or 0.0

			line_vals = {
				'sequence': (len(lines_values) + 1) * 10,
				'name': f"Zaliczka – stawka {label}",
				'quantity': 1.0,
				'price_unit': net,
			}
			tax_ids = self._find_tax_ids_by_name(tax_key) if tax_key else []
			line_vals['tax_ids'] = [(6, 0, tax_ids)]
			if tax_key and not tax_ids:
				_logger.warning("ZAL %s: brak podatku dla stawki %s - pozycja bez VAT", net_tag, label)
			if tax_ids and vat is not None:
				tax = self.env['account.tax'].browse(tax_ids[0])
				calc_vat = round(net * tax.amount / 100.0, 2) if tax.amount_type == 'percent' else None
				if calc_vat is not None and abs(calc_vat - vat) > 0.01:
					_logger.warning("ZAL %s: VAT wyliczony %.2f różni się od %s=%.2f", net_tag, calc_vat, vat_tag, vat)
			lines_values.append((0, 0, line_vals))

		p15 = to_float(fa_value('P_15'))

		if not lines_values and p15:
			lines_values.append((0, 0, {
				'sequence': 10,
				'name': "Zaliczka (kwota brutto P_15)",
				'quantity': 1.0,
				'price_unit': p15,
				'tax_ids': [(6, 0, [])],
			}))
			_logger.info("ZAL bez P_13_x: pozycja z P_15=%.2f", p15)
		elif lines_values:
			if p15 is not None and abs((sum_net + sum_vat) - p15) > 0.01:
				_logger.warning("ZAL: suma netto+VAT z P_13/P_14 (%.2f) różni się od P_15 (%.2f)", sum_net + sum_vat, p15)
			_logger.info("ZAL: %d pozycji z P_13_x (netto %.2f)", len(lines_values), sum_net)
		else:
			_logger.warning("ZAL bez P_13_x i P_15 - brak pozycji")

		return lines_values


	# +++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
	# metoda pomocnicza dla głwnej metody odtwarzania faktury przychodzącej
	# +++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
	def _create_or_get_partner_from_xml(self, xml_root, party_type='Podmiot1', kontener=None):
		"""
		Znajduje lub tworzy partnera na podstawie danych z XML.
		Jeśli partner istnieje - zwraca go.
		Jeśli nie istnieje - tworzy z danymi z XML.
		Nie korzysta z namespace - używa local-name().
		
		Returns:
			res.partner or None
		"""
		try:
			# Helper do znajdowania wartości
			def find_value(element_name, parent=None):
				target = parent if parent is not None else xml_root
				try:
					elements = target.xpath(f".//*[local-name()='{element_name}']")
					if elements and elements[0].text:
						return elements[0].text.strip()
				except Exception:
					pass
				return None
			
			# Helper do znajdowania elementu
			def find_element(element_name, parent=None):
				target = parent if parent is not None else xml_root
				try:
					elements = target.xpath(f".//*[local-name()='{element_name}']")
					if elements:
						return elements[0]
				except Exception:
					pass
				return None
			
			# 1. Znajdź kontener party_type (Podmiot1 lub Podmiot2); kontener podany – konkretne wystąpienie
			#    elementu (np. jeden z wielu Podmiot3, #35)
			party_container = kontener if kontener is not None else find_element(party_type)
			if party_container is None:
				# Import nie może zostać zablokowany - partner zastępczy
				_logger.warning("Brak elementu %s w XML - tworzę partnera zastępczego", party_type)
				return self._ksef_create_partner_safe(
					{'name': f"Kontrahent KSeF {self.ksef_invoice_number or ''}".strip()},
					f"Brak elementu {party_type} w XML faktury KSeF {self.ksef_invoice_number}.",
				)
			
			# 2. Identyfikator podatkowy: NIP, a dla podmiotów zagranicznych
			#    KodUE + NrVatUE albo NrID (BrakID - brak identyfikatora)
			nip = find_value('NIP', party_container)
			vat_value = nip
			id_label = 'NIP'
			if not nip:
				kod_ue = find_value('KodUE', party_container)
				nr_vat_ue = find_value('NrVatUE', party_container)
				nr_id = find_value('NrID', party_container)
				if nr_vat_ue:
					vat_value = f"{kod_ue or ''}{nr_vat_ue}"
					id_label = 'NrVatUE'
				elif nr_id:
					vat_value = nr_id
					id_label = 'NrID'
				else:
					vat_value = None
					id_label = 'brak identyfikatora'
			
			# Pobierz nazwę
			nazwa = find_value('Nazwa', party_container)
			if not nazwa:
				nazwa = f"Partner {vat_value or self.ksef_invoice_number or ''}".strip()
			
			# 3. Najpierw spróbuj znaleźć istniejącego partnera
			existing_partner = None
			if nip:
				existing_partner = self._find_partner_by_nip(nip)
			elif vat_value:
				existing_partner = self.env['res.partner'].search([
					('vat', '=ilike', vat_value),
					('company_id', 'in', (self.company_id.id, False)),
				], limit=1)
			# Bez identyfikatora (BrakID) – zawsze nowy partner, bez wyszukiwania po nazwie (#35):
			# po samej nazwie trafiał przypadkowy kontakt (np. użytkownik o tej samej nazwie)
			if existing_partner:
				_logger.debug("Found existing partner: %s (%s: %s)", existing_partner.name, id_label, vat_value)
				return existing_partner
			
			# 4. Jeśli nie ma partnera, utwórz go z danymi z XML
			_logger.debug("Creating new partner from XML data (%s: %s)", id_label, vat_value)
			
			# Przygotuj wartości dla partnera
			partner_vals = {
				'name': nazwa,
				'is_company': True,
			}
			if vat_value:
				partner_vals['vat'] = vat_value  # NIP bez PL
			
			# 5. REGON (jeśli istnieje)
			regon = find_value('REGON', party_container)
			if regon:
				partner_vals['company_registry'] = regon
			
			# 6. Adres
			adres_container = find_element('Adres', party_container)
			if adres_container is not None:
				# Zbierz wszystkie linie adresu
				street_parts = []
				for i in range(1, 5):
					adresl = find_value(f'AdresL{i}', adres_container)
					if adresl:
						street_parts.append(adresl)
				
				if street_parts:
					# Wszystkie linie łączymy w jedno pole street
					# Użytkownik sam poprawi adres ręcznie
					partner_vals['street'] = ', '.join(street_parts)
				
				# KodKraju -> mapowanie na country_id
				kod_kraju = find_value('KodKraju', adres_container)
				if kod_kraju:
					country = self.env['res.country'].search([
						('code', '=', kod_kraju)
					], limit=1)
					if country:
						partner_vals['country_id'] = country.id
						# Polski NIP firmy z siedzibą za granicą (#45): z prefiksem PL - bez niego Odoo może
						# uznać 10 cyfr za numer krajowy (DE), a eksport dałby VAT UE zamiast NIP
						if nip and country.code != 'PL' and nip.isdigit():
							partner_vals['vat'] = f"PL{nip}"
						_logger.debug("Mapped country code %s to %s", kod_kraju, country.name)
					else:
						_logger.warning("Country not found for code: %s", kod_kraju)
						# Zapisz kod kraju w komentarzu do ręcznej korekty
						partner_vals.setdefault('comment', '')
						partner_vals['comment'] += f"\nKod kraju z KSeF: {kod_kraju}"
			
			# 7. Adres korespondencyjny (AdresKoresp) - tylko do komentarza
			adres_koresp = find_element('AdresKoresp', party_container)
			if adres_koresp is not None:
				comment_parts = ["Adres korespondencyjny:"]
				for i in range(1, 5):
					adresl = find_value(f'AdresL{i}', adres_koresp)
					if adresl:
						comment_parts.append(adresl)
				
				if len(comment_parts) > 1:
					existing_comment = partner_vals.get('comment', '')
					if existing_comment:
						partner_vals['comment'] = f"{existing_comment}\n{' '.join(comment_parts)}"
					else:
						partner_vals['comment'] = ' '.join(comment_parts)
			
			# 8. Dane kontaktowe (Email, Telefon)
			dane_kontaktowe = find_element('DaneKontaktowe', party_container)
			if dane_kontaktowe is not None:
				email = find_value('Email', dane_kontaktowe)
				if email:
					partner_vals['email'] = email
				
				telefon = find_value('Telefon', dane_kontaktowe)
				if telefon:
					partner_vals['phone'] = telefon
			
			# 9. NrEORI
			nreori = find_value('NrEORI', party_container)
			if nreori:
				partner_vals['ksef_nreori'] = nreori
			
			# 10. PrefiksPodatnika
			prefiks = find_value('PrefiksPodatnika', party_container)
			if prefiks:
				partner_vals['ksef_prefiks'] = prefiks
			
			# 11. Dodaj informację o imporcie z KSeF (w tym surowy NIP)
			ksef_info = []
			ksef_info.append(f"Importowany z KSeF: {self.ksef_invoice_number}")
			ksef_info.append(f"Data importu: {fields.Date.today()}")
			ksef_info.append(f"{id_label} oryginalny: {vat_value or '-'}")
			ksef_info.append("⚠️ UWAGA: Prosimy zweryfikować i uzupełnić dane adresowe!")
			
			existing_comment = partner_vals.get('comment', '')
			if existing_comment:
				partner_vals['comment'] = f"{existing_comment}\n\n{' | '.join(ksef_info)}"
			else:
				partner_vals['comment'] = ' | '.join(ksef_info)
			
			# 12. Utwórz partnera - zawsze kończy się partnerem (bez blokowania importu)
			partner = self._ksef_create_partner_safe(
				partner_vals,
				f"Utworzony automatycznie z KSeF. {id_label}: {vat_value or '-'}. Prosimy uzupełnić dane.",
			)
			if partner:
				# Dodaj dodatkową informację o źródle
				source_info = f"\n\n--- Import z KSeF ---\nFaktura: {self.ksef_invoice_number}\nData: {fields.Datetime.now()}"
				partner.write({'comment': (partner.comment or '') + source_info})
				_logger.info("Created new partner: %s (%s: %s, ID: %d)", partner.name, id_label, vat_value, partner.id)
				
				# Jeśli brak kraju, dodaj notatkę w chatter logu
				if not partner.country_id and hasattr(self, 'id') and self.id:
					self.message_post(
						body=Markup(f"""
						<b>⚠️ Uwaga dotycząca partnera {partner.name}</b><br/>
						Brak przypisanego kraju. Kod kraju z KSeF: {kod_kraju if 'kod_kraju' in dir() else 'nieznany'}<br/>
						Prosimy ręcznie uzupełnić dane adresowe i kraj w karcie partnera.
						"""),
						message_type='notification'
					)
			return partner
						
		except Exception as e:
			_logger.error("Error in _create_or_get_partner_from_xml: %s", e, exc_info=True)
			return None


	#####################################################################################
	# Główna metoda odtwarzania faktury przychodzącej
	#####################################################################################
	def action_restore_ksef_invoice(self):
		"""
		Importuje fakturę KSeF z XML do Odoo 18.
		"""
		def _extract_zal_numbers( xml_root, ns):
			ns_uri = ns.get('ns') if ns else None

			if ns_uri:
				nodes = xml_root.findall(
					f'.//{{{ns_uri}}}FakturaZaliczkowa/'
					f'{{{ns_uri}}}NrKSeFFaZaliczkowej'
				)
			else:
				nodes = xml_root.findall(
					'.//FakturaZaliczkowa/NrKSeFFaZaliczkowej'
				)

			return [n.text for n in nodes if n.text]

		for log in self:
			if not log.file_data:
				raise ValidationError(_("Brak pliku XML z fakturą w polu 'file_data'."))
			
			try:
				decoded_data = log.file_data.content
				xml_root = etree.fromstring(decoded_data)
			except Exception as e:
				raise ValidationError(_("Nieprawidłowy XML: %s") % str(e))
			
			# Pobierz szablon importu (z konfiguracji providera: KSeF lub LocalDir)
			template = log._get_import_template()
			if not template:
				raise ValidationError(_("Brak przypisanego szablonu importu (import_template_id)"))
			
			_logger.debug("Importing invoice %s with template %s", log.ksef_invoice_number or log.file_name, template.name)
			
			sprzedaz = log._ksef_odtwarzana_sprzedaz()
			if sprzedaz:
				# Odtwarzanie sprzedaży (#44): sprzedawcą firma logu, nabywcą inny podmiot
				log._ksef_sprawdz_strony_sprzedazy(xml_root)
			else:
				# Faktura, w której sprzedawcą jest firma importująca, nie jest zakupem
				log._check_seller_is_not_company(xml_root)
				# ... ani faktura wystawiona na inną firmę (nabywca: Podmiot2 / Podmiot3)
				log._check_buyer_is_company(xml_root)

			# Sprawdź czy faktura już istnieje (numer KSeF albo hash pliku XML)
			xml_hash = log._ksef_xml_hash(decoded_data)
			existing = log._find_existing_imported_move(xml_hash)
			
			pominieta_w_odoo = False
			if not existing and sprzedaz:
				# #44, etap 3: faktura sprzedaży już w Odoo bez numeru KSeF (P_2 i nabywca z XML)
				existing = log._ksef_faktura_w_odoo_z_xml(xml_root)
				if existing:
					pominieta_w_odoo = True
					log._ksef_wpis_faktura_w_odoo(existing, log.ksef_invoice_number, log.ksef_metadane_faktury)

			if existing:
				_logger.info("Invoice KSeF %s already exists as %s", log.ksef_invoice_number or log.file_name, existing.id)

				# AKTUALIZUJ COMMUNICATION.LOG
				log.write({
					'document_model': 'account.move',
					'document_id': existing.id,
					'import_move_id': existing.id,
					'state': 'received',
					'ksef_status': 'success',
					'ksef_operation': 'completed',
					**({'provider_message': _("Pominięta – faktura %s już w Odoo bez numeru KSeF") % existing.name}
						if pominieta_w_odoo else {}),
				})
				return existing
			
			# Przetwórz XML według szablonu
			# na czas rozwoju - do pełnej implementacji w node
			# invoice_values = log._process_import_template(xml_root, template)

			# Sprawdź czy to korekta
			###rodzaj = log._extract_direct_value(xml_root, './/RodzajFaktury')
			rodzaj = log._extract_invoice_type_from_xml(xml_root)
			# WYBIERZ ODPOWIEDNIĄ METODĘ PRZETWARZANIA
			_logger.debug("Invoice type: %s", rodzaj)

			if rodzaj in ['KOR', 'KOR_ZAL', 'KOR_ROZ']:
				# KOREKTY - specjalny parser
				_logger.debug("Using correction parser")
				invoice_values = log._process_ksef_correction_invoice(xml_root, template)
				
				# Upewnij się że metoda rozróżnia typy
				if rodzaj == 'KOR_ZAL' and '_process_kor_zal_correction_lines' not in dir(log):
					_logger.error("KOR_ZAL processing not implemented!")
					
			elif rodzaj == 'ZAL':
				# FAKTURA ZALICZKOWA - standardowy parser z specjalnymi liniami
				_logger.debug("Processing advance invoice (ZAL)")
				invoice_values = log._process_import_template(xml_root, template)
				# Metoda _process_import_template powinna wewnętrznie wywołać _process_invoice_lines_zal
				
			else:
				# WSZYSTKIE INNE - standardowy parser
				_logger.debug("Using standard template parser")
				invoice_values = log._process_import_template(xml_root, template)
			
			# WALIDACJA I UZUPEŁNIENIE DANYCH
			
			# 1. Sprzedaż (#44): kontrahent z Podmiot2 - także gdy szablon podał partnera (Podmiot1 = firma)
			if sprzedaz:
				partner = log._create_or_get_partner_from_xml(xml_root, party_type='Podmiot2')
				if partner:
					invoice_values['partner_id'] = partner.id
				invoice_values.update(log._ksef_wartosci_sprzedazy())
				# data księgowania = data wystawienia (P_1), nie data sprzedaży ani dzień odtworzenia
				if invoice_values.get('invoice_date'):
					invoice_values['date'] = invoice_values['invoice_date']

			# 1. Dla faktur zakupowych - partner
			if invoice_values.get('move_type') in ('in_invoice', 'in_refund'):
				if 'partner_id' not in invoice_values:
					# Jedna metoda - jeśli nie znajdzie partnera, tworzy go z pełnymi danymi z XML
					partner = log._create_or_get_partner_from_xml(xml_root)
					if partner:
						invoice_values['partner_id'] = partner.id
						_logger.debug("Partner assigned: %s (ID: %d)", partner.name, partner.id)
					else:
						invoice_values['state'] = 'draft'
						_logger.warning("Nie można utworzyć partnera - faktura jako draft")

			
			# 2. Dla korekt - sprawdź reversed_entry_id
			if invoice_values.get('move_type') == 'in_refund':
				if 'reversed_entry_id' not in invoice_values:
					invoice_values['state'] = 'draft'
					_logger.warning("Korekta bez faktury źródłowej - utworzona jako draft")
			
			# 3. Domyślna firma i journal
			if 'company_id' not in invoice_values:
				invoice_values['company_id'] = self.env.company.id
			
			if 'journal_id' not in invoice_values or sprzedaz:
				journal = log._ksef_dziennik_odtworzenia()
				if journal:
					invoice_values['journal_id'] = journal.id

			# 4. Obsługa waluty (fail-safe)
			chatter = []
			msg = ""
			try:
				ns = {'ns': xml_root.nsmap.get(None)} if None in xml_root.nsmap else {}
				kod_waluty = xml_root.xpath( "//*[local-name()='KodWaluty']/text()" )

				company_currency = self.env.company.currency_id
				currency = None

				_logger.debug("kod_waluty = %s  company_currency = %s", kod_waluty, company_currency)

				if kod_waluty:
					currency = self.env['res.currency'].search([
						('name', 'in', kod_waluty),
					], limit=1)

				if not currency:
					msg = "⚠️ Nie znaleziono waluty %s w systemie – ustawiono %s" % (kod_waluty, company_currency.name)
					_logger.warning( msg)
					chatter.append( msg)
					invoice_values['currency_id'] = company_currency.id
					currency = company_currency
				else:
					invoice_values['currency_id'] = currency.id

					# jeśli waluta obca
					if currency != company_currency:
						kurs_xml = xml_root.xpath( "//*[local-name()='KursWaluty']/text()" )
						if kurs_xml:
							try:
								kurs = float(str(kurs_xml[0]).replace(',', '.'))
								invoice_values['ksef_kurswaluty'] = kurs
								msg = f"💲 Ustawiona waluta {kod_waluty} z kursem {kurs}"
							except Exception:
								msg = f"⚠️ Niepoprawny KursWaluty {kurs_xml} – ustawiono PLN"
								_logger.warning(msg)
								invoice_values['currency_id'] = company_currency.id
						else:
							msg = f"⚠️ Brak KursWaluty dla waluty {currency.name} – ustawiono PLN"
							_logger.warning(msg)
							invoice_values['currency_id'] = company_currency.id
			except Exception as e:
				msg = f"⚠️ Błąd obsługi waluty {str(e)} – ustawiono PLN"
				_logger.warning(msg)
				invoice_values['currency_id'] = self.env.company.currency_id.id
			chatter.append( msg)

			# UTWÓRZ FAKTURĘ
			try:
				_logger.debug("UTWÓRZ FAKTURĘ %s", invoice_values)
				invoice = self.env['account.move'].with_context(
					default_currency_id=currency.id,
					force_price_include=False,
				).create(invoice_values)
				
				_logger.info(
					"Created invoice %s (ID: %d) from KSeF %s",
					invoice.name if invoice.name and invoice.name != '/' else 'wersja robocza',
					invoice.id, log.ksef_invoice_number or log.file_name,
				)

				# ROZ: powiązanie z fakturami zaliczkowymi i linie rozliczenia zaliczek
				zal_numbers = _extract_zal_numbers(xml_root, ns) if rodzaj == 'ROZ' else []
				if zal_numbers:
					invoice._link_imported_zal(zal_numbers)
				chatter += log._ksef_add_roz_settlement_lines(invoice, xml_root, rodzaj, zal_numbers)

				# VAT zgodny z dokumentem (P_14_x) - różnice z zaokrągleń
				chatter += log._ksef_align_imported_taxes(invoice, xml_root, rodzaj)
				chatter += log._ksef_check_imported_total(invoice, xml_root, rodzaj)
				# Rachunek dostawcy z XML (NrRB) i biała lista VAT (2.62) - błąd nie przerywa importu
				try:
					chatter += invoice._ksef_bl_po_imporcie(xml_root)
				except Exception as e:
					_logger.warning("Biała lista VAT / rachunek z importu: %s", e)
					chatter.append("⚠️ Nie przypisano rachunku dostawcy z faktury KSeF: %s" % escape(str(e)))

				if chatter != []:
					invoice.message_post(
						body=Markup("<br/>".join(chatter))
					)

				if zal_numbers:
					zal_chatter = [f"🧩 Przekazono informacje o fakturach zaliczkach:"]
					for zal_number in zal_numbers:
						zal_chatter.append(f"👉 <b>{escape(zal_number)}</b>")
					invoice.message_post(body=Markup("<br/>".join(zal_chatter)))
				
				# Dla korekt - automatyczne powiązanie linii
				if invoice.move_type == 'in_refund' and invoice.reversed_entry_id:
					log._auto_match_refund_lines(invoice, invoice.reversed_entry_id)
				
				#_logger.info(f"#👉 ZAPISZ XML JAKO ZAŁĄCZNIK KSeF_{log.ksef_invoice_number}.xml log.ksef_status = {log.ksef_status}")
				xml_file_name = f"KSeF_{log.ksef_invoice_number}.xml" if log.ksef_invoice_number else (log.file_name or f"KSeF_{invoice.id}.xml")
				attachment = self.env['ir.attachment'].with_company( invoice.company_id).create({
					'company_id': invoice.company_id.id,
					'name': xml_file_name,
					'res_model': 'account.move',
					'res_id': invoice.id,
					'type': 'binary',
					'mimetype': 'application/xml',
					'raw': log.file_data.content,
					'description': f"Faktura KSeF {log.ksef_invoice_number or xml_file_name} zaimportowana {fields.Datetime.now()}",
				})
				
				#_logger.info(f"#👉 # AKTUALIZUJ COMMUNICATION.LOG attachment = {attachment} log.ksef_status = {log.ksef_status}")
				log.write({
					'document_model': 'account.move',
					'document_id': invoice.id,
					'import_move_id': invoice.id,
					'state': 'received',
					'ksef_status': 'success',
					'ksef_operation': 'completed',
					'file_name': xml_file_name,
				})

				# Status obsługi liczony z logu importu (KSeF i LocalDir) - bez powiązania
				# _compute_ksef_ui_state zerował stan do 'Brak procesu'
				invoice.ksef_log_id = log
				if not invoice.ksef_invoice_hash:
					invoice.ksef_invoice_hash = xml_hash

				# Sprzedaż (#44): zaksięgowanie (numer z sekwencji dziennika) i wpis w historii
				if sprzedaz:
					ostrzezenie = log._ksef_zaksieguj_odtworzona(invoice)
					log._ksef_wpis_odtworzenia(invoice, invoice.ref, ostrzezenie)

				_logger.debug(
					"## ZAPISANA invoice %s\nlog.ksef_status = %s\ninvoice.ksef_process_state = %s",
					invoice,
					log.ksef_status,
					invoice.ksef_process_state,
				)
				return invoice
				
			except Exception as e:
				_logger.error("Error creating invoice: %s", e, exc_info=True)
				raise ValidationError(_("Błąd tworzenia faktury: %s") % str(e))

	# =========================================================================
	# PRZETWARZANIE XML ZGODNIE Z SZABLONEM
	# =========================================================================
	def _process_import_template(self, xml_root, template):
		"""
		Przetwarza XML faktury KSeF według szablonu importu.
		Nie korzysta z namespace - używa local-name() we wszystkich zależnych metodach.
		
		Returns:
			dict: wartości do utworzenia faktury
		"""
		_logger.debug("Start processing XML with template ID: %s", template.id)
		
		values = {}
		
		# 1. ROZPOZNAJ TYP FAKTURY (używa local-name wewnętrznie)
		rodzaj = self._extract_invoice_type_from_xml(xml_root)
		type_info = self.map_invoice_type(rodzaj, xml_root)
		
		# Ustaw podstawowe pola
		values['move_type'] = type_info['move_type']
		
		# 2. DODAJ SPECJALNE POLA Z type_info
		for key, value in type_info['special_fields'].items():
			if value:
				values[key] = value
		
		# 3. NUMER KSeF (zawsze)
		if self.ksef_invoice_number:
			values['ksef_number'] = self.ksef_invoice_number
		
		# 4. P_2 - numer faktury (użyj _extract_value_by_path z local-name)
		p2_value = self._extract_value_by_path(xml_root, './/P_2')
		if p2_value:
			values['ref'] = p2_value
			values['invoice_origin'] = p2_value
			_logger.debug("Extracted ref: %s", p2_value)
		
		# 5. Podział node'ów na nagłówek i wiersze
		header_nodes = []
		line_field_nodes = []
		
		for node in template.node_ids:
			if node.src_rel_path and 'invoice_line_ids' in node.src_rel_path:
				line_field_nodes.append(node)
			else:
				header_nodes.append(node)
		
		# Pola już przetworzone (pomijamy)
		# Podmiot3 (#35) – wiersze z _ksef_podmioty3_z_xml, nie z węzłów nagłówka
		skip_fields = {'move_type', 'ksef_number', 'state', 'ref',
			'ksef_podmiot3_partner_id', 'ksef_podmiot3_role', 'ksef_podmiot3_address_line'}
		move_fields = self.env['account.move']._fields
		
		# 6. Przetwarzanie nagłówka (używa _extract_value_from_xml_node które działa z local-name)
		for node in header_nodes:
			if not node.src_rel_path or node.src_rel_path in skip_fields:
				continue
			# zabezpieczenie przed nieaktualnym szablonem (pole usunięte / spoza account.move)
			if node.src_rel_path not in move_fields:
				# Ścieżki relacyjne (partner_id.vat) i pola pozycji wewnątrz pętli
				# obsługuje kod importu, a nie szablon - to nie jest błąd szablonu.
				in_loop = False
				parent = node.parent_id
				while parent and not in_loop:
					in_loop = bool(parent.loop_mode in ('one2many', 'many2many') and parent.loop_rel_field_id)
					parent = parent.parent_id
				log = _logger.debug if ('.' in node.src_rel_path or '[' in node.src_rel_path or in_loop) else _logger.warning
				log(
					"Import: pole '%s' (węzeł %s) nie istnieje na account.move - pominięto",
					node.src_rel_path,
					node.name,
				)
				continue

			value = self._extract_value_from_xml_node(xml_root, node, {})  # puste ns
			if value is not None:
				# Specjalna obsługa dla partner_id
				if node.src_rel_path == 'partner_id':
					partner = self._find_partner_by_nip(value)
					if partner:
						values['partner_id'] = partner.id
				
				# Specjalna obsługa dla dat
				elif node.src_rel_path.endswith('_date'):
					date_value = self._parse_date(value)
					if date_value:
						values[node.src_rel_path] = date_value
				
				# Normalne pole
				else:
					values[node.src_rel_path] = value
		
		# 7. PRZETWÓRZ WIERSZE FAKTURY
		lines_values = []
		
		if rodzaj in ['ZAL', 'KOR_ZAL']:
			# Faktury zaliczkowe - ZamowienieWiersz
			lines_values = self._process_invoice_lines_zal(xml_root, line_field_nodes, ns=None)
		else:
			# Pozostałe typy - FaWiersz
			lines_values = self._process_invoice_lines_fawiersz(xml_root, line_field_nodes, ns=None)

		if lines_values:
			values['invoice_line_ids'] = lines_values
			_logger.debug("Added %d invoice lines", len(lines_values))
		
		# 8. DODAJ POLA SPECJALNE Z FAKTURY
		self._add_invoice_specific_fields(values, xml_root, rodzaj)
		values['ksef_rodzaj_faktury'] = rodzaj
		podmioty3 = self._ksef_podmioty3_z_xml(xml_root)
		if podmioty3:
			values['ksef_podmiot3_ids'] = podmioty3
		
		# 9. WALIDACJA DLA KOREKT
		if rodzaj in ['KOR', 'KOR_ZAL', 'KOR_ROZ']:
			if 'reversed_entry_id' not in values:
				values['state'] = 'draft'
				_logger.warning("Korekta bez reversed_entry_id - utworzona jako draft")
			
			if 'reversed_entry_id' in values and values['reversed_entry_id']:
				corrected_invoice = self.env['account.move'].browse(values['reversed_entry_id'])
				if corrected_invoice and 'date' in values:
					corr_date = fields.Date.from_string(values['date'])
					orig_date = corrected_invoice.invoice_date or corrected_invoice.date
					if orig_date and corr_date < orig_date:
						_logger.warning("Data korekty wcześniejsza niż data faktury korygowanej")
		
		_logger.debug(
			"Processed invoice %s: move_type=%s, %d fields, %d lines",
			rodzaj,
			values.get('move_type'),
			len(values),
			len(lines_values) if 'invoice_line_ids' in values else 0,
		)
		
		return values


	# =========================================================================
	# NOWE METODY DLA STRUKTURY FAWIERSZ
	# =========================================================================
	def _extract_invoice_type_from_xml(self, xml_root):
		"""
		Wyciąga rodzaj faktury z RodzajFaktury (nowa struktura KSeF FA(3)).
		"""
		# 1. RodzajFaktury - po local-name(), niezależnie od prefiksu przestrzeni
		#    nazw (domyślna xmlns albo np. <tns:Faktura xmlns:tns="...">)
		found = xml_root.xpath("//*[local-name()='Fa']/*[local-name()='RodzajFaktury']/text()")
		if found and found[0].strip():
			rodzaj = found[0].strip().upper()
			_logger.debug("Found RodzajFaktury: %s", rodzaj)
			return rodzaj
		
		# 2. Fallback: rozpoznanie po strukturze FA(3).
		# RodzajFaktury jest w FA(3) obowiązkowy - ten wariant dotyczy tylko
		# dokumentów niekompletnych. NIE używamy znaczników P_16/P_17/P_18A:
		# to adnotacje (metoda kasowa, samofakturowanie, MPP), a nie rodzaj faktury.
		_logger.warning("RodzajFaktury not found, using structural fallback detection")

		def has(tag):
			try:
				return bool(xml_root.xpath(f"//*[local-name()='{tag}']"))
			except Exception:
				return False

		is_correction = has('DaneFaKorygowanej')
		is_advance = has('Zamowienie')
		is_settlement = has('FakturaZaliczkowa')

		if is_correction:
			if is_advance:
				return 'KOR_ZAL'
			if is_settlement:
				return 'KOR_ROZ'
			return 'KOR'
		if is_advance:
			return 'ZAL'
		if is_settlement:
			return 'ROZ'
		return 'VAT'

	# XXX
	def _process_invoice_lines_fawiersz(self, xml_root, line_nodes, ns=None):
		"""
		Przetwarza wiersze faktury z FaWiersz (KSeF FA(3)).
		Nie korzysta z namespace - używa local-name().
		
		Returns:
			list: [(0, 0, line_vals), ...] dla invoice_line_ids
		"""
		def _to_float(val):
			if not val:
				return None
			try:
				return float(val.replace(',', '.'))
			except Exception:
				return None

		lines_values = []
		
		# Znajdź wszystkie FaWiersz - bez namespace, tylko local-name
		try:
			line_containers = xml_root.xpath("//*[local-name()='FaWiersz']")
			
			# Fallback: stara struktura Pozycje/P_2A
			if not line_containers:
				line_containers = xml_root.xpath("//*[local-name()='Pozycje']//*[local-name()='P_2A']")
		except Exception as e:
			log_error(_logger, "Error finding FaWiersz: %s", e)
			line_containers = []
		
		_logger.debug("Found %d invoice lines (FaWiersz)", len(line_containers))
		
		# Przetwarzanie wierszy
		for line_index, line_container in enumerate(line_containers):
			line_vals = {
				'sequence': (line_index + 1) * 10,
				'discount': 0.0,
			}
			
			# Pobierz wartości - używając _get_xml_value (która już używa local-name)
			p7 = self._get_xml_value(line_container, 'P_7', ns)
			p8a = self._get_xml_value(line_container, 'P_8A', ns)
			p8b = self._get_xml_value(line_container, 'P_8B', ns)

			p9a = self._get_xml_value(line_container, 'P_9A', ns)
			p11 = self._get_xml_value(line_container, 'P_11', ns)
			p9b = self._get_xml_value(line_container, 'P_9B', ns)
			p11a = self._get_xml_value(line_container, 'P_11A', ns)
			p12 = self._get_xml_value(line_container, 'P_12', ns)
			p10 = self._get_xml_value(line_container, 'P_10', ns)
			
			# Konwersje
			qty = _to_float(p8b)
			unit_price = _to_float(p9a)
			net_value = _to_float(p11)
			discount_amount = _to_float(p10)

			# Wariant ceny wg schemy FA(3): P_10 dzieli domenę (netto/brutto)
			# z P_9A/P_11 albo P_9B/P_11A (art. 106e ust. 7) - stąd normalizacja
			# wszystkich trzech wielkości w jednym miejscu, pod jednym warunkiem.
			is_gross_variant = unit_price is None and net_value is None

			if is_gross_variant:
				rate = _to_float(p12)
				divisor = (1 + rate / 100) if rate else 1.0

				gross_unit_price = _to_float(p9b)
				gross_net_value = _to_float(p11a)

				if gross_unit_price is not None:
					unit_price = gross_unit_price / divisor
				if gross_net_value is not None:
					net_value = gross_net_value / divisor
				if discount_amount:
					discount_amount = discount_amount / divisor

			# Nazwa pozycji
			line_vals['name'] = p7 or f"Pozycja {line_index + 1}"
			
			# Jednostka miary (do określenia typu)
			uom_type = self.UN_CEFACT_UOM.get(p8a, "quantity")
			
			# Reguły semantyczne FA(3)
			if net_value is not None and net_value < 0:
				# Rabat / korekta kwotowa
				line_vals['quantity'] = 1.0
				line_vals['price_unit'] = net_value
			elif uom_type == "percent":
				# Jednostka procentowa - linia kwotowa
				line_vals['quantity'] = 1.0
				line_vals['price_unit'] = net_value or 0.0
			else:
				# Standardowa pozycja
				line_vals['quantity'] = qty if qty not in (None, 0) else 1.0
				line_vals['price_unit'] = unit_price or 0.0

				if discount_amount:
					base = line_vals['price_unit'] * line_vals['quantity']
					if base:
						line_vals['discount'] = (discount_amount / base) * 100
			
			# Podatek
			if p12:
				tax_ids = self._find_tax_ids_by_name(p12)
				if tax_ids:
					line_vals['tax_ids'] = [(6, 0, tax_ids)]
				else:
					_logger.warning("Tax not found for value: %s", p12)
			
			# Jednostka miary (jeśli istnieje w Odoo)
			if p8a:
				uom = self._find_uom_by_name(p8a)
				if uom:
					line_vals['product_uom_id'] = uom.id
			
			# Numer wiersza (jeśli obecny w XML)
			nr_wiersza = self._get_xml_value(line_container, 'NrWierszaFa', ns)
			if nr_wiersza:
				try:
					line_vals['sequence'] = int(nr_wiersza) * 10
				except Exception:
					pass

			# Wzbogacenie o UU_ID, Indeks, GTIN, CN, PKWiU, GTU, KursWaluty,
			# P_12_Zal_15 oraz surowe pola ksef_p_* (communication_provider_ksef_line_import.py)
			self._enrich_line_vals_ksef_extra(line_vals, line_container, ns)
			
			lines_values.append((0, 0, line_vals))
			
			_logger.debug(
				"Line %d: %s | qty=%s | price=%s",
				line_index + 1,
				line_vals['name'][:40],
				line_vals['quantity'],
				line_vals['price_unit'],
			)
		
		return lines_values

	def _find_uom_by_name(self, uom_name):
		"""
		Znajduje jednostkę miary po nazwie.
		"""
		if not uom_name:
			return None
		
		# Popularne mapowania PL → EN
		uom_mapping = {
			'szt': 'Units',
			'szt.': 'Units',
			'sztuka': 'Units',
			'kpl': 'Units',
			'usł': 'Units',
			'usługa': 'Units',
			'm2': 'Square Meter',
			'm²': 'Square Meter',
			'm3': 'Cubic Meter',
			'm³': 'Cubic Meter',
			'kg': 'kg',
			't': 'Ton',
			'l': 'Liter',
			'h': 'Hour',
			'godz': 'Hour',
			'godz.': 'Hour',
			'dzień': 'Day',
			'dni': 'Day',
			'mb': 'Meter',
			'm': 'Meter',
			'km': 'km',
		}
		
		# 1. Szukaj dokładnie
		uom = self.env['uom.uom'].search([
			('name', '=', uom_name),
		], limit=1)
		
		# 2. Szukaj przez mapowanie
		if not uom and uom_name.lower() in uom_mapping:
			mapped_name = uom_mapping[uom_name.lower()]
			uom = self.env['uom.uom'].search([
				('name', 'ilike', mapped_name),
			], limit=1)
		
		# 3. Szukaj podobnie
		if not uom:
			uom = self.env['uom.uom'].search([
				('name', 'ilike', uom_name),
			], limit=1)
		
		if not uom:
			_logger.debug("UoM not found: %s", uom_name)
		
		return uom

	# =========================================================================
	# MAPOWANIE TYPÓW FAKTUR (ZAKTUALIZOWANE)
	# =========================================================================

	def map_invoice_type(self, rodzaj, xml_root=None):
		"""
		Mapuje rodzaj faktury KSeF na typ Odoo - ROZSZERZONA WERSJA.
		"""
		# Normalizacja
		rodzaj_norm = rodzaj.strip().upper() if rodzaj else 'VAT'
		
		# ROZSZERZONE mappingi dla wszystkich typów KSeF
		mapping = {
			# Standardowe typy FA(3)
			"VAT": {
				'move_type': 'in_invoice',
				'name_field': 'ref',
				'is_refund': False,
			},
			"ZAL": {
				'move_type': 'in_invoice',
				'name_field': 'ref',
				'is_refund': False,
				'is_advance': True,
			},
			"ROZ": {
				'move_type': 'in_invoice',
				'name_field': 'ref',
				'is_refund': False,
				'is_settlement': True,
			},
			"UPR": {
				'move_type': 'in_invoice',
				'name_field': 'ref',
				'is_refund': False,
				'is_upr': True,
			},
			"KOR": {
				'move_type': 'in_refund',
				'name_field': 'name',
				'is_refund': True,
				'correction_type': 'standard',
				'requires_reversed_entry': True,
			},
			"KOR_ZAL": {
				'move_type': 'in_refund',
				'name_field': 'name',
				'is_refund': True,
				'is_advance': True,
				'correction_type': 'advance',
				'requires_reversed_entry': True,
			},
			"KOR_ROZ": {
				'move_type': 'in_refund',
				'name_field': 'name',
				'is_refund': True,
				'is_settlement': True,
				'correction_type': 'settlement',
				'requires_reversed_entry': True,
			},
			
			# Dodatkowe typy (dla kompletności)
			"EE": {
				'move_type': 'in_invoice',
				'name_field': 'ref',
				'is_refund': False,
			},
			"PRO_FORMA": {
				'move_type': 'in_invoice',
				'name_field': 'ref',
				'is_refund': False,
			},
			"VAT_MARZA": {
				'move_type': 'in_invoice',
				'name_field': 'ref',
				'is_refund': False,
			},
		}
		
		base_info = mapping.get(rodzaj_norm, mapping["VAT"])  # Domyślnie VAT
		
		move_type = base_info['move_type']
		if self._ksef_odtwarzana_sprzedaz():		# #44: sprzedaż - out_invoice / out_refund
			move_type = move_type.replace('in_', 'out_', 1)
		result = {
			'move_type': move_type,
			'name_field': base_info['name_field'],
			'special_fields': {
				'ksef_is_advance': base_info.get('is_advance', False),
				'ksef_is_settlement': base_info.get('is_settlement', False),
				'ksef_is_upr': base_info.get('is_upr', False),
				'ksef_correction_type': base_info.get('correction_type', False),
				'requires_reversed_entry': base_info.get('requires_reversed_entry', False),
			}
		}
		
		if xml_root is not None:
			result['special_fields'].update(
				self._extract_invoice_special_fields(xml_root, rodzaj_norm)
			)
		
		_logger.debug("Mapped invoice type %s → %s", rodzaj_norm, result['move_type'])
		return result

	def _extract_invoice_special_fields(self, xml_root, rodzaj):
		"""
		Wyciąga specjalne pola faktury z XML.
		"""
		fields = {}
		
		# 1. Numer faktury korygowanej (dla KOR)
		if rodzaj in ['KOR', 'KOR_ZAL', 'KOR_ROZ']:
			corrected_number = self._extract_value_by_path(xml_root, './/NrKSeFFaKorygowanej')
			if corrected_number:
				domena = [
					'|',
					('ref', '=', corrected_number),
					('ksef_number', '=', corrected_number),
					('move_type', '=', 'in_invoice'),
				]
				if self._ksef_odtwarzana_sprzedaz():		# #44: faktura sprzedaży tej firmy
					domena = [
						('ksef_number', '=', corrected_number),
						('move_type', '=', 'out_invoice'),
						('company_id', '=', self.company_id.id),
					]
				corrected_invoice = self.env['account.move'].search(domena, limit=1)
				
				if corrected_invoice:
					fields['reversed_entry_id'] = corrected_invoice.id
				else:
					fields['ksef_corrected_ref'] = corrected_number
		
		# 2. Data wystawienia
		invoice_date = self._extract_value_by_path(xml_root, './/P_1')
		if invoice_date:
			date_value = self._parse_date(invoice_date)
			if date_value:
				fields['invoice_date'] = date_value
		
		# 3. Data sprzedaży/dostawy
		sale_date = self._extract_value_by_path(xml_root, './/P_6')
		if sale_date:
			date_value = self._parse_date(sale_date)
			if date_value:
				fields['date'] = date_value
		
		# 4. Dodatkowe flagi
		fields.update(self._check_additional_flags(xml_root))
		
		return fields

	# =========================================================================
	# METODY POMOCNICZE (istniejące - zaktualizowane)
	# =========================================================================

	def _extract_value_from_xml_node(self, xml_root, node, ns):
		"""
		Wyciąga wartość z XML na podstawie node'a szablonu.
		"""
		if not node.xpath or not node.name:
			return None
			
		try:
			containers = xml_root.xpath(node.xpath, namespaces=ns)
			if not containers:
				return None
				
			container = containers[0]
			
			element = None
			if ns.get('ns'):
				element = container.find(f"{{{ns['ns']}}}{node.name}")
			else:
				element = container.find(node.name)
				
			if element is not None and element.text:
				return element.text.strip()
				
		except Exception as e:
			_logger.debug("Error extracting value for node %s: %s", node.name, e)
		
		return None

	def _extract_value_by_path(self, xml_root, xpath):
		"""
		Pobiera wartość tekstową po XPath.
		Nie korzysta z namespace - używa local-name().
		
		Args:
			xml_root: root element XML
			xpath: ścieżka w formacie .//Element1//Element2
		
		Returns:
			string or None
		"""
		try:
			# Jeśli xpath zawiera //, rozbijamy na segmenty
			if '//' in xpath:
				# Przykład: ".//Podmiot1//NIP" -> ["Podmiot1", "NIP"]
				segments = [s for s in xpath.replace('.//', '').split('//') if s]
				
				current_elements = [xml_root]
				
				for segment in segments:
					next_elements = []
					for elem in current_elements:
						# Znajdź wszystkie elementy o danej nazwie (local-name)
						found = elem.xpath(f".//*[local-name()='{segment}']")
						next_elements.extend(found)
					current_elements = next_elements
					if not current_elements:
						break
				
				# Zwróć tekst z pierwszego znalezionego elementu
				if current_elements and current_elements[0].text:
					return current_elements[0].text.strip()
			
			else:
				# Prosty xpath - tylko nazwa elementu
				element_name = xpath.replace('.//', '').replace('//', '')
				elements = xml_root.xpath(f"//*[local-name()='{element_name}']")
				if elements and elements[0].text:
					return elements[0].text.strip()
					
		except Exception as e:
			_logger.debug("Error extracting value by path %s: %s", xpath, e)
		
		return None

	def _parse_date(self, date_str):
		"""
		Parsuje datę z różnych formatów.
		"""
		if not date_str:
			return None
		
		date_str = date_str.split('T')[0]  # Usuń czas
		
		formats = [
			'%Y-%m-%d',	# 2024-01-15
			'%d.%m.%Y',	# 15.01.2024
			'%d/%m/%Y',	# 15/01/2024
			'%Y%m%d',	  # 20240115
		]
		
		for fmt in formats:
			try:
				return datetime.strptime(date_str, fmt).date().isoformat()
			except:
				continue
		
		return date_str

	def _ksef_podmioty3_z_xml(self, xml_root):
		"""Wiersze Podmiot3 z XML (#35) – wszystkie wystąpienia, w kolejności z faktury.

		Partner wyszukiwany po NIP / VAT UE / NrID, a gdy go nie ma – odtwarzany z danych XML
		(nazwa, identyfikator, adres) jak sprzedawca. Wystąpienie bez partnera (utworzenie się nie powiodło)
		jest pomijane z ostrzeżeniem – import faktury nie jest blokowany.
		"""
		def tekst(el, nazwa):
			return (el.xpath(f"string(*[local-name()='{nazwa}'])") or "").strip()

		wiersze = []
		for nr, el in enumerate(xml_root.xpath("//*[local-name()='Podmiot3']"), start=1):
			partner = self._create_or_get_partner_from_xml(xml_root, party_type='Podmiot3', kontener=el)
			if not partner:
				_logger.warning("Podmiot3 nr %s: nie udało się ustalić partnera - pominięty", nr)
				continue
			wartosci = {'sequence': nr, 'partner_id': partner.id}
			rola = tekst(el, 'Rola')
			if rola in dict(ROLE_PODMIOTU3):
				wartosci['role'] = rola
			elif tekst(el, 'RolaInna') == '1':
				wartosci['role'] = ROLA_INNA
				wartosci['role_description'] = tekst(el, 'OpisRoli') or _("Inny podmiot")
			udzial = tekst(el, 'Udzial')
			if udzial:
				try:
					wartosci['share'] = float(udzial)
				except ValueError:
					_logger.warning("Podmiot3 nr %s: nieprawidłowy udział %r - pominięty", nr, udzial)
			for pole, nazwa in (('customer_number', 'NrKlienta'), ('buyer_id', 'IDNabywcy')):
				wartosc = tekst(el, nazwa)
				if wartosc:
					wartosci[pole] = wartosc
			adres = el.xpath("*[local-name()='Adres']")
			if adres:
				linie = [tekst(adres[0], f'AdresL{i}') for i in (1, 2)]
				if any(linie):
					wartosci['address_line'] = ", ".join(filter(None, linie))
			wiersze.append((0, 0, wartosci))
		return wiersze

	def _add_invoice_specific_fields(self, values, xml_root, rodzaj):
		"""
		Dodaje specyficzne pola dla różnych typów faktur.
		"""
		# Dla faktur rozliczeniowych - data dostawy
		if rodzaj in ['ROZ', 'KOR_ROZ']:
			delivery_date = self._extract_value_by_path(xml_root, './/P_6')
			if delivery_date:
				values['ksef_delivery_date'] = self._parse_date(delivery_date)
		
		# Dla faktur zaliczkowych - wartość zamówienia
		if rodzaj in ['ZAL', 'KOR_ZAL']:
			# 1. # order_value = self._extract_value_by_path(xml_root, './/P_13_1')
			order_value = self._extract_value_by_path(xml_root, './/WartoscZamowienia')
			if order_value:
				try:
					values['ksef_order_value'] = float(order_value.replace(',', '.'))
				except:
					pass

			# 2. Fallback: P_13_1 (jeśli nie ma WartoscZamowienia)
			if 'ksef_order_value' not in values or not values['ksef_order_value']:
				order_value = self._extract_value_by_path(xml_root, './/P_13_1')
				if order_value:
					try:
						values['ksef_order_value'] = float(order_value.replace(',', '.'))
					except:
						pass
		
		# Dla faktur rozliczeniowych - numery faktur zaliczkowych
		if rodzaj in ['ROZ', 'KOR_ROZ']:
			advance_refs = self._extract_advance_references(xml_root)
			if advance_refs:
				values['ksef_advance_refs'] = ','.join(advance_refs)

	def _extract_advance_references(self, xml_root):
		"""
		Wyciąga numery faktur zaliczkowych dla faktur rozliczeniowych.
		Nie korzysta z namespace - używa local-name().
		
		Returns:
			list: list of strings with advance invoice references
		"""
		refs = []
		
		try:
			# Znajdź element P_6A niezależnie od namespace
			elements = xml_root.xpath("//*[local-name()='P_6A']")
			
			if elements and elements[0] is not None and elements[0].text:
				text = elements[0].text.strip()
				
				# Podziel na osobne referencje (separatory: przecinek, średnik, pipe, slash)
				for separator in [',', ';', '|', '/']:
					if separator in text:
						refs.extend([ref.strip() for ref in text.split(separator) if ref.strip()])
						break
				else:
					# Brak separatora - cały tekst to jedna referencja
					if text:
						refs.append(text)
						
		except Exception as e:
			_logger.debug("Error extracting advance references: %s", e)
		
		return refs


	def _check_additional_flags(self, xml_root):
		"""
		Sprawdza dodatkowe flagi z XML.
		Nie korzysta z namespace - używa local-name().
		
		Returns:
			dict: flagi z wartościami
		"""
		flags = {}
		
		# Helper do znajdowania wartości
		def find_flag(flag_name):
			try:
				elements = xml_root.xpath(f"//*[local-name()='{flag_name}']")
				if elements and elements[0].text:
					return elements[0].text.strip()
			except Exception as e:
				_logger.debug("Error finding flag %s: %s", flag_name, e)
			return None
		
		# Adnotacje FA(3) - wartości 1/2 przepisywane 1:1 do pól ksef_p*.
		# UWAGA: te znaczniki NIE określają rodzaju faktury (ZAL/ROZ/KOR) -
		# rodzaj wynika wyłącznie z RodzajFaktury (patrz map_invoice_type).

		# P_16: metoda kasowa
		p16 = find_flag('P_16')
		if p16:
			flags['ksef_p16'] = p16

		# P_17: samofakturowanie
		p17 = find_flag('P_17')
		if p17:
			flags['ksef_p17'] = p17

		# P_18: odwrotne obciążenie
		p18 = find_flag('P_18')
		if p18:
			flags['ksef_p18'] = p18

		# P_18A: mechanizm podzielonej płatności (MPP)
		p18a = find_flag('P_18A')
		if p18a:
			flags['ksef_p18a'] = p18a

		# P_19N: brak dostaw zwolnionych od podatku
		p19n = find_flag('P_19N')
		if p19n:
			flags['ksef_p19n'] = p19n

		# P_22N: brak wewnątrzwspólnotowej dostawy nowych środków transportu
		p22n = find_flag('P_22N')
		if p22n:
			flags['ksef_p22n'] = p22n

		# P_23: procedura uproszczona (transakcja trójstronna)
		p23 = find_flag('P_23')
		if p23:
			flags['ksef_p23'] = p23

		# PMarzy/P_PMarzy = 1: procedura marży
		if find_flag('P_PMarzy') == '1':
			flags['ksef_pmarzyn'] = True

		return flags

	# =========================================================================
	# ZNAJDOWANIE REKORDÓW W ODOO
	# =========================================================================

	def _find_tax_ids_by_name(self, tax_name):
		"""
		Znajduje ID podatku po nazwie/stawce z XML.
		"""
		if not tax_name:
			return []

		# 0. Nazwa podatku zgodna z TStawkaPodatku (np. "23", "zw", "np I") - #9
		tax = self.env['account.tax'].search([
			('name', '=', tax_name),
			('type_tax_use', 'in', [self._ksef_typ_podatkow(), 'all']),
			('company_id', '=', self.company_id.id),
			('active', '=', True),
		], limit=1)
		if tax:
			return [tax.id]

		# 1. Próba parsowania jako liczba (stawka procentowa)
		try:
			tax_rate = float(tax_name.replace(',', '.'))
			
			tax = self.env['account.tax'].search([
				('amount', '=', tax_rate),
				('type_tax_use', 'in', [self._ksef_typ_podatkow(), 'all']),
				('company_id', '=', self.company_id.id),
				('active', '=', True),
			], limit=1)
			
			if tax:
				return [tax.id]
		except (ValueError, TypeError):
			pass
		
		# 2. Szukaj po nazwie
		search_terms = [
			tax_name,
			f"{tax_name}%",
			tax_name.upper(),
			tax_name.lower(),
		]
		
		for term in search_terms:
			tax = self.env['account.tax'].search([
				('name', 'ilike', term),
				('type_tax_use', 'in', [self._ksef_typ_podatkow(), 'all']),
				('company_id', '=', self.company_id.id),
				('active', '=', True),
			], limit=1)
			
			if tax:
				return [tax.id]
		
		# 3. Mapowanie specjalnych przypadków
		special_mapping = {
			'zw': ['zw.', 'zwolniony', 'zwolnione'],
			'np': ['nie podl.', 'nie podlega', 'np'],
			'oo': ['odwrotne obciążenie', 'oo'],
			'0': ['0%', '0'],
			'0 kr': ['0% kr', '0 kr'],
			'0 wdt': ['0% wdt', '0 wdt'],
			'0 ex': ['0% ex', '0 ex'],
		}
		
		for xml_key, odoo_names in special_mapping.items():
			if xml_key in tax_name.lower():
				for odoo_name in odoo_names:
					tax = self.env['account.tax'].search([
						('name', 'ilike', odoo_name),
						('type_tax_use', 'in', [self._ksef_typ_podatkow(), 'all']),
						('company_id', '=', self.company_id.id),
						('active', '=', True),
					], limit=1)
					
					if tax:
						return [tax.id]
		
		_logger.warning("Tax not found for XML value: %s", tax_name)
		return []

	def _ksef_create_partner_safe(self, partner_vals, fallback_comment):
		"""
		Tworzy partnera tak, aby import faktury nigdy nie został zablokowany.
		Kolejne próby (każda w savepoint):
		  1. pełne dane z XML,
		  2. dane minimalne (nazwa, identyfikator, is_company),
		  3. bez pola vat (np. gdy walidacja NIP/VAT odrzuca wartość) -
		     identyfikator trafia do ref i komentarza,
		  4. sama nazwa.
		"""
		Partner = self.env['res.partner'].with_company(self.company_id)
		vat_value = partner_vals.get('vat')
		name = partner_vals.get('name') or f"Kontrahent KSeF {self.ksef_invoice_number or ''}".strip()
		attempts = [
			('pełne dane', dict(partner_vals)),
			('dane minimalne', {
				'name': name,
				'vat': vat_value,
				'is_company': True,
				'comment': fallback_comment,
			}),
			('bez vat', {
				'name': name,
				'ref': vat_value or False,
				'is_company': True,
				'comment': f"{fallback_comment} Identyfikator z KSeF nie został zapisany w polu NIP: {vat_value or '-'}.",
			}),
			('sama nazwa', {'name': name, 'comment': fallback_comment}),
		]
		for label, vals in attempts:
			if not vals.get('vat'):
				vals.pop('vat', None)
			try:
				with self.env.cr.savepoint():
					partner = Partner.create(vals)
				if label != 'pełne dane':
					_logger.warning("Partner KSeF utworzony w trybie '%s': %s (ID: %d)", label, partner.name, partner.id)
				return partner
			except Exception as create_error:
				log_error(_logger, 
					"Tworzenie partnera KSeF (%s) nie powiodło się: %s",
					label,
					create_error,
					exc_info=label == 'pełne dane',
				)
		return None

	def _find_partner_by_nip(self, nip):
		"""
		Znajduje partnera po NIP.
		"""
		if not nip or len(nip) < 10:
			return None
		
		clean_nip = nip.replace('PL', '').replace('-', '').replace(' ', '').strip()
		
		partner = self.env['res.partner'].search([
			('vat', 'ilike', clean_nip),
			('company_id', 'in', (self.company_id.id, False)),
		], limit=1)
		
		return partner

	# =========================================================================
	# METODY DLA KOREKT (opcjonalne)
	# =========================================================================

	def _auto_match_refund_lines(self, refund_invoice, original_invoice):
		"""
		Automatyczne powiązanie linii korekty z oryginalną fakturą.
		"""
		try:
			for refund_line in refund_invoice.invoice_line_ids:
				for original_line in original_invoice.invoice_line_ids:
					if (refund_line.product_id == original_line.product_id and
						refund_line.name == original_line.name):
						
						if hasattr(refund_line, 'reversed_entry_line_id'):
							refund_line.reversed_entry_line_id = original_line.id
						break
						
			_logger.debug("Auto-matched lines for refund %s", refund_invoice.name)
			
		except Exception as e:
			_logger.warning("Error auto-matching refund lines: %s", e)


	# ADDONS
	# =========================================================================
	# IMPORT - METODY POMOCNICZE (wspólne dla KSeF API i LocalDir)
	# =========================================================================
	def _get_import_template(self):
		"""Szablon importu z konfiguracji providera logu (KSeF lub LocalDir)."""
		self.ensure_one()
		if not self.provider_id or not self.provider_id.provider_config_id:
			raise ValidationError(_("Brak konfiguracji providera dla logu %s.") % self.id)
		plugin = self.provider_id._get_plugin_record()
		return getattr(plugin, 'import_template_id', False) if plugin else False

	@staticmethod
	def _ksef_xml_hash(xml_bytes):
		"""SHA-256 pliku XML w Base64 - ten sam skrót, którego używa KSeF."""
		if isinstance(xml_bytes, str):
			xml_bytes = xml_bytes.encode('utf-8')
		return base64.b64encode(hashlib.sha256(xml_bytes).digest()).decode('ascii')

	def _check_seller_is_not_company(self, xml_root):
		"""Odrzuca import, gdy sprzedawcą (Podmiot1) jest firma logu.

		Dotyczy też faktury wystawionej samemu sobie (nabywca = sprzedawca), która
		nie dokumentuje sprzedaży i nie może być ujęta jako zakup.
		"""
		self.ensure_one()
		seller_vat = self.env['account.move']._ksef_normalize_vat(xml_root.xpath(
			"string(//*[local-name()='Podmiot1']/*[local-name()='DaneIdentyfikacyjne']/*[local-name()='NIP'])"
		))
		company_vat = self.env['account.move']._ksef_normalize_vat(self.company_id.vat)
		if seller_vat and company_vat and seller_vat == company_vat:
			raise ValidationError(_(
				"Sprzedawcą w fakturze jest firma %(company)s (NIP %(vat)s) - to faktura sprzedaży, "
				"nie zakupu. Faktura wystawiona samemu sobie nie jest importowana."
			) % {'company': self.company_id.name, 'vat': seller_vat})

	def _ksef_nip_nabywcow(self, xml_root):
		"""Identyfikatory nabywcy z XML: Podmiot2 oraz Podmiot3 (np. jednostka JST, członek grupy VAT).

		NIP (nabywca polski) albo KodUE + NrVatUE (nabywca z innego kraju UE, np. CZ09445030),
		znormalizowane jak NIP firmy (_ksef_normalize_vat).
		"""
		norm = self.env['account.move']._ksef_normalize_vat
		ids = []
		for dane in xml_root.xpath(
			"//*[local-name()='Podmiot2' or local-name()='Podmiot3']/*[local-name()='DaneIdentyfikacyjne']"
		):
			nip = dane.xpath("string(*[local-name()='NIP'])")
			nr_ue = dane.xpath("string(*[local-name()='NrVatUE'])")
			if nip:
				ids.append(norm(nip))
			elif nr_ue:
				ids.append(norm(dane.xpath("string(*[local-name()='KodUE'])") + nr_ue))
		return [x for x in dict.fromkeys(ids) if x]

	@api.model
	def _ksef_id_firmy(self, firma):
		"""Identyfikatory firmy do porównania z nabywcą: NIP oraz NIP z kodem kraju firmy (VAT UE)."""
		norm = self.env['account.move']._ksef_normalize_vat
		vat = norm(firma.vat)
		if not vat:
			return set()
		ids = {vat}
		kraj = (firma.country_id.code or '').upper()
		if kraj and not vat[:2].isalpha():
			ids.add(norm(kraj + vat))
		return ids

	@api.model
	def _ksef_firma_nabywcy(self, xml_root, preferowana=None):
		"""Firma Odoo, na którą wystawiono fakturę (NIP / VAT UE nabywcy); preferowana, gdy pasuje.

		Pusty rekord, gdy XML nie ma identyfikatora nabywcy albo żadna firma go nie ma.
		"""
		ids = self._ksef_nip_nabywcow(xml_root)
		if preferowana and self._ksef_id_firmy(preferowana) & set(ids):
			return preferowana
		firmy = self.env['res.company'].sudo().search([])
		for nr in ids:
			for firma in firmy:
				if nr in self._ksef_id_firmy(firma):
					return firma
		return self.env['res.company']

	def _check_buyer_is_company(self, xml_root):
		"""Odrzuca import faktury wystawionej na inną firmę niż firma logu (Podmiot2 / Podmiot3).

		Bez NIP-u nabywcy w XML albo NIP-u firmy - bez kontroli (jak przy sprzedawcy).
		"""
		self.ensure_one()
		nipy = self._ksef_nip_nabywcow(xml_root)
		firma_ids = self._ksef_id_firmy(self.company_id)
		if not nipy or not firma_ids or firma_ids & set(nipy):
			return
		inna = self._ksef_firma_nabywcy(xml_root)
		if inna:
			raise ValidationError(_(
				"Faktura jest wystawiona na firmę %(inna)s (NIP / VAT UE %(nip)s), nie na %(firma)s - "
				"zaimportuj ją w firmie %(inna)s."
			) % {'inna': inna.name, 'nip': nipy[0], 'firma': self.company_id.name})
		raise ValidationError(_(
			"Nabywca w fakturze (NIP / VAT UE %(nip)s) nie jest firmą %(firma)s ani żadną inną firmą w Odoo."
		) % {'nip': ", ".join(nipy), 'firma': self.company_id.name})

	def _find_existing_imported_move(self, xml_hash=None):
		"""Szuka faktury już zaimportowanej z tego samego dokumentu.

		Numer KSeF ma pierwszeństwo; bez numeru (np. plik z katalogu lokalnego)
		porównywany jest hash pliku XML. Nigdy nie szuka po pustym numerze KSeF.
		Szukane są wyłącznie dokumenty zakupu tej samej firmy - faktura sprzedaży
		z tym samym numerem KSeF (strona wystawcy) nie jest duplikatem importu.
		"""
		self.ensure_one()
		Move = self.env['account.move']
		domain = [
			('move_type', 'in', self._ksef_typy_dokumentu()),
			('company_id', '=', self.company_id.id),
		]
		if self.ksef_invoice_number:
			return Move.search(domain + [('ksef_number', '=', self.ksef_invoice_number)], limit=1)
		if xml_hash:
			return Move.search(domain + [('ksef_invoice_hash', '=', xml_hash)], limit=1)
		return Move

	def restore_xml_ksef_invoice(self):
		_logger.debug("ADDON restore_xml_ksef_invoice ")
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

			_logger.debug("ADDON restore_xml_ksef_invoice w/provider %s ", provider)
	
			# 3. Call appropriate implementation
			if self._should_use_python(provider):
				result = self._execute_ksef_python_operation(provider)  # Python
			else:
				result = self._execute_ksef_operation(provider)		 # Java

			# 4. Obsłuż wynik
			if result.get('success'):
				self._handle_ksef_success(result)
			else:
				self._handle_ksef_error(result.get('error', 'Unknown error'))

			# 5. Odblokuj rekord
			self.write({'is_processing': False})
			self.env.cr.commit()
			return True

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


#################################################################################
#EoF
