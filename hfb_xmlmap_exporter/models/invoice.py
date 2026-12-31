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
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
import re
from odoo import release
import io
import uuid
from lxml import etree
from stdnum.pl import nip as stdnum_nip
import base64
from markupsafe import Markup, escape

import logging
_logger = logging.getLogger(__name__)

from urllib.parse import urlparse
class _XsdAttachmentResolver(etree.Resolver):
	"""
	Podaje schemy importowane przez XSD (import/include) z załączników szablonu
	(xsd_type_attachment_ids), bez pobierania z sieci. libxml2 >= 2.14 nie ma
	wbudowanego klienta HTTP, więc schemaLocation="http://..." nie jest pobierany.
	"""

	def __init__(self, attachments):
		super().__init__()
		self.by_name = {att.name: att for att in attachments if att.name}
		self.missing = []

	def resolve(self, url, pubid, context):
		name = urlparse(url).path.rsplit('/', 1)[-1]
		attachment = self.by_name.get(name)
		if attachment:
			return self.resolve_string(attachment.raw.content, context, base_url=url)
		self.missing.append(name)
		return None

"""
Faktura (account.move) 
	→ Szablon (xml.export.template) 
	→ generate_preview_xml() [walidacja]
	→ generate_xml() [eksport]
	→ Załącznik XML
"""
class AccountMove(models.Model):
	_inherit = "account.move"

	validation_log_ids = fields.One2many(
		"xml.validation.log",
		"move_id",
		string="Historia walidacji XML",
		readonly=True,
		copy=False,
	)

	# 🔹 Powiązanie z szablonem eksportu XML (np. KSeF / PEPPOL)
	xml_export_template_id = fields.Many2one(
		"xml.export.template",
		string="Szablon eksportu XML",
		help="Określa schemat i mapowanie eksportu XML dla tej faktury.",
		tracking=True,
		copy=False,
	)

	# 🔹 Wynik ostatniej walidacji (status)
	xsd_validation_state = fields.Selection(
		[
			("none", "Niezweryfikowano"),
			("valid", "Poprawny wg XSD"),
			("invalid", "Błędy walidacji"),
		],
		string="Stan walidacji XSD",
		default="none",
		tracking=True,
		copy=False,
	)

	# 🔹 Obsługa Logu Komunikacji
	log_ids = fields.One2many(
		"communication.log",
		compute="_compute_log_ids",
		string="Logi komunikacji",
		copy=False,
	)

	log_count = fields.Integer(
		compute="_compute_log_ids",
		string="Ilość logów",
		copy=False,
	)

	# 🔹 Szablon eksportu z konfiguracji providera
	# Rodzaje dokumentów wysyłanych do KSeF; nota korygująca (out_refund, np. RFV
	# tworzona przez Korektę KSeF) i faktury zakupu nie dostają szablonu.
	_KSEF_EXPORT_MOVE_TYPES = ("out_invoice",)

	ksef_wystawiana = fields.Boolean(
		string="Wystawia firma (KSeF)", compute="_compute_ksef_wystawiana",
		help="Dokument wystawiany i wysyłany do KSeF przez firmę: faktura sprzedaży, a także faktura VAT RR "
			 "(faktura dostawcy w dzienniku VAT RR). Weryfikacja, wysyłka, UPO i blokada jak dla sprzedaży.",
	)

	@api.depends("move_type", "journal_id")
	def _compute_ksef_wystawiana(self):
		for move in self:
			move.ksef_wystawiana = move._ksef_wystawiana()

	def _ksef_wystawiana(self):
		"""Dokument wystawiany przez firmę (przebieg wysyłki do KSeF): faktura i nota sprzedaży."""
		self.ensure_one()
		return self.move_type in ("out_invoice", "out_refund")

	@api.model
	def _ksef_provider_export_template(self, company, provider=None):
		"""Szablon eksportu ('Domyślny szablon') providera danej firmy.

		provider - konkretny provider (np. ten, przez którego wysłano fakturę);
		bez niego: aktywny provider firmy z ustawionym szablonem, KSeF przed innymi.
		"""
		if provider and provider.default_template_id:
			return provider.default_template_id
		providers = self.env["communication.provider"].sudo().search([
			("company_id", "=", company.id),
			("default_template_id", "!=", False),
		], order="id")
		providers = providers.sorted(lambda p: p.provider_type != "ksef")
		return providers[:1].default_template_id

	@api.model
	def default_get(self, fields_list):
		"""Formularz 'Nowa': szablon providera widoczny przed zapisem."""
		res = super().default_get(fields_list)
		if (
			"xml_export_template_id" in fields_list
			and not res.get("xml_export_template_id")
			and res.get("move_type", self.env.context.get("default_move_type")) in self._KSEF_EXPORT_MOVE_TYPES
		):
			company = self.env["res.company"].browse(res.get("company_id")) or self.env.company
			template = self._ksef_provider_export_template(company)
			if template:
				res["xml_export_template_id"] = template.id
		return res

	@api.model_create_multi
	def create(self, vals_list):
		for vals in vals_list:
			move_type = vals.get("move_type") or self.env.context.get("default_move_type")
			if move_type not in self._KSEF_EXPORT_MOVE_TYPES or vals.get("xml_export_template_id"):
				continue
			if self.env.context.get("default_xml_export_template_id"):
				continue
			company = self.env["res.company"].browse(vals.get("company_id")) or self.env.company
			template = self._ksef_provider_export_template(company)
			if template:
				vals["xml_export_template_id"] = template.id
		return super().create(vals_list)

	# 🔹 Obliczenie rekordów
	def _compute_log_ids(self):
		for move in self:
			logs = self.env["communication.log"].search([
				("document_model", "=", "account.move"),
				("document_id", "=", move.id)
			])
			move.log_ids = logs
			move.log_count = len(logs)

	# 🔹 Wyświetlenie listy rekordów
	def action_open_logs(self):
		self.ensure_one()
		return {
			"type": "ir.actions.act_window",
			"name": "Logi komunikacji",
			"res_model": "communication.log",
			"view_mode": "list,form",
			"domain": [
				("document_model", "=", "account.move"),
				("document_id", "=", self.id)
			],
			"context": {"default_document_model": "account.move",
						"default_document_id": self.id},
		}


	# ------------------------------------------------------------------------------------------------------
	# Metody pomocnicze dla pól podatku: P_13_x oraz P_14_x i P_15
	# ------------------------------------------------------------------------------------------------------
	def _get_ksef_tax_group_data(self, ksef_tax_name):
		self.ensure_one()

		# 1. Pobierz linię produktową, aby uzyskać bazę (netto)
		# Price_subtotal w Odoo zawsze zawiera wartość netto (bez podatku),
		# nawet jeśli podatek jest w cenie (tax_included).
		relevant_lines = self.invoice_line_ids.filtered(
			lambda l: any(ksef_tax_name == t.name for t in l.tax_ids)
		)
		if not relevant_lines:
			return None
		
		base_amount = sum(relevant_lines.mapped('price_subtotal'))

		# 2. Pobierz kwotę podatku bezpośrednio z linii podatkowych (tax_line_ids)
		# Szukamy linii, gdzie tax_line_id nie jest puste
		tax_lines = self.line_ids.filtered(
			lambda l: l.tax_line_id and ksef_tax_name == l.tax_line_id.name
		)
		
		# 'balance' w Odoo dla kredytu (zobowiązanie) jest ujemne, 
		# więc bierzemy wartość bezwzględną
		tax_amount = abs(sum(tax_lines.mapped('balance')))

		return {
			'base': base_amount,
			'tax': tax_amount
		}


	def get_ksef_p13(self, ksef_tax_name):
		res = self._get_ksef_tax_group_data(ksef_tax_name)
		return round(res['base'], 2) if res else None

	def get_ksef_p14(self, ksef_tax_name):
		res = self._get_ksef_tax_group_data(ksef_tax_name)
		return round(res['tax'], 2) if res else None

	def get_ksef_p15(self):
		"""
		Zwraca kwotę należności ogółem (P_15).
		Zgodnie z FA(3), P_15 = Suma wszystkich kwot netto + suma wszystkich kwot VAT.
		"""
		self.ensure_one()

		# Sposób 1: Najbezpieczniejszy w Odoo - bezpośrednie pole z rekordu.
		# amount_total w account.move to suma netto + podatki po wszystkich rabatach.
		if self.amount_total:
			return self.amount_total

		# Sposób 2: Rezerwowy (jeśli amount_total byłoby z jakiegoś powodu puste)
		# amount_untaxed (netto) + amount_tax (podatek)
		amount_brutto = self.amount_untaxed + self.amount_tax
		
		return amount_brutto

	########################################################################################################
	# Pomocnicze : komunikaty błędów
	#
	def _parse_xsd_errors_with_schema(self, raw_errors, schema_doc, xml_doc):
		"""
		Parsuje błędy XSD i zwraca czytelne komunikaty z mapowaniem na pola Odoo.
		"""
		error_details = []
		namespace_map = {
			'xs': 'http://www.w3.org/2001/XMLSchema',
			'xsd': 'http://www.w3.org/2001/XMLSchema'
		}

		# Pobierz template i jego node'y
		template = self.xml_export_template_id
		nodes = template.node_ids if template else self.env['xml.export.node']

		# Zbuduj mapę elementów i ich opisów z schemy XSD (fallback)
		element_docs = {}
		for elem in schema_doc.xpath('//xs:element', namespaces=namespace_map):
			elem_name = elem.get('name')
			if elem_name:
				doc = elem.xpath('xs:annotation/xs:documentation', namespaces=namespace_map)
				if doc and doc[0].text:
					element_docs[elem_name] = doc[0].text.strip()

		# Mapa pełna ścieżka -> node; nazwa elementu -> pierwszy node (gdy ścieżki brak)
		node_by_xpath = {}
		node_by_name = {}
		for node in nodes:
			if node.xpath and node.xpath not in node_by_xpath:
				node_by_xpath[node.xpath] = node
			if node.name not in node_by_name:
				node_by_name[node.name] = node

		for error in raw_errors:
			error_detail = {
				'raw_error': error,
				'element': 'Nieznany element',
				'user_message': '',
				'odoo_field': None,
				'odoo_label': None,
			}

			try:
				import re
				elem_match = re.search(r"Element '([^']+)':", error)
				if not elem_match:
					continue

				full_elem_name = elem_match.group(1)
				elem_name = full_elem_name.split('}')[-1] if '}' in full_elem_name else full_elem_name
				error_detail['element'] = elem_name

				# Node po ścieżce elementu z linii błędu (np. NIP w Podmiot1 / Podmiot2),
				# a dopiero gdy się nie uda - pierwszy node o tej nazwie
				xpath = self._xsd_error_element_xpath(xml_doc, error, elem_name)
				node = node_by_xpath.get(xpath) or node_by_name.get(elem_name)
				
				if node and node.src_rel_path:
					error_detail['odoo_field'] = node.src_rel_path
					
					# Etykieta pola z modelu, w którego kontekście działa węzeł
					# (np. pozycja faktury dla węzłów w pętli FaWiersz)
					field_name = node.src_rel_path.split('.')[-1]
					fields_map = self._xsd_error_context_model(node)._fields
					if field_name in fields_map:
						error_detail['odoo_label'] = fields_map[field_name].string
					else:
						error_detail['odoo_label'] = field_name.replace('_', ' ').title()
					
					# Określ typ błędu
					is_empty = "'' is not a valid" in error
					
					if is_empty:
						error_detail['user_message'] = _(
							"🚩 Pole '%s' (%s) w Odoo jest puste.\n"
							"👉 To pole odpowiada za element '%s' w strukturze KSeF."
						) % (error_detail['odoo_label'], error_detail['odoo_field'], elem_name)
					else:
						error_detail['user_message'] = _(
							"🚩 Pole '%s' (%s) w Odoo zawiera nieprawidłową wartość.\n"
							"👉 Błąd dotyczy elementu '%s' w strukturze KSeF."
						) % (error_detail['odoo_label'], error_detail['odoo_field'], elem_name)
					
					# Dodaj opis z XSD jeśli dostępny
					if elem_name in element_docs:
						error_detail['user_message'] += _("\n💡 Opis KSeF: %s\n") % element_docs[elem_name]
					# Oryginalny komunikat walidatora - konkretna przyczyna (wartość, długość, wzorzec)
					if not is_empty:
						error_detail['user_message'] += _("\n🔎 Walidator: %s\n") % error.strip()
						
				else:
					# Fallback – nie znaleziono node'a
					if elem_name in element_docs:
						error_detail['user_message'] = _(
							"❌ Element '%s' (%s) jest nieprawidłowy."
						) % (elem_name, element_docs[elem_name])
					else:
						error_detail['user_message'] = _(
							"❌ Element '%s' w strukturze KSeF jest nieprawidłowy."
						) % elem_name

			except Exception as e:
				_logger.warning("Błąd podczas parsowania błędu XSD: %s", e)
				error_detail['user_message'] = str(error)

			error_details.append(error_detail)

		return error_details


	@staticmethod
	def _xsd_error_element_xpath(xml_doc, error, elem_name):
		"""Ścieżka elementu z błędu XSD ("Faktura/Podmiot2/DaneIdentyfikacyjne/NIP").

		Komunikat walidatora ma postać "<string>:21:0:ERROR:...". Element szukany jest
		po numerze linii i nazwie; bez jednoznacznego trafienia zwraca None.
		"""
		import re
		line_match = re.match(r"^[^:]*:(\d+):", error)
		if not line_match or xml_doc is None:
			return None
		line = int(line_match.group(1))
		found = [
			el for el in xml_doc.iter()
			if isinstance(el.tag, str) and el.sourceline == line
			and etree.QName(el).localname == elem_name
		]
		if len(found) != 1:
			return None
		el = found[0]
		parts = [etree.QName(el).localname]
		parts.extend(etree.QName(anc).localname for anc in el.iterancestors())
		return "/".join(reversed(parts))

	def _ksef_export_file_name(self):
		"""Nazwa pliku XML eksportu: NIP sprzedawcy, rodzaj faktury, numer faktury,
		np. 3313130851_VAT_FV_2026_00003.xml. Znaki spoza [A-Za-z0-9.-] -> "_";
		faktura bez numeru -> ID rekordu."""
		self.ensure_one()
		number = self.name if self.name and self.name != "/" else str(self.id)
		parts = [
			self.company_id.vat_clean or "",
			self.ksef_rodzaj_faktury or "VAT",
			number,
		]
		safe = [re.sub(r"[^A-Za-z0-9.\-]+", "_", part).strip("_.") for part in parts]
		return "_".join(part for part in safe if part) + ".xml"

	def _xsd_error_context_model(self, node):
		"""Model rekordu, na którym węzeł odczytuje wartość.

		Przechodzi w górę drzewa do najbliższej pętli one2many/many2many
		(np. FaWiersz → invoice_line_ids → account.move.line).
		"""
		path = []
		parent = node.parent_id
		while parent:
			if parent.loop_mode in ('one2many', 'many2many') and parent.loop_rel_field_id:
				path.append(parent.loop_rel_field_id.name)
			parent = parent.parent_id
		model = self.env[self._name]
		for rel in reversed(path):
			field = model._fields.get(rel)
			if not field or not field.comodel_name:
				return self.env[self._name]
			model = self.env[field.comodel_name]
		return model

	# ########################################################################
	xsd_validation_date = fields.Datetime(
		string='Weryfikowano dnia',
		help="Data i czas ostatniej weryfikacji dokumentu"
	)

	# ------------------------------------------------------------------------------------------------------
	# Reguły biznesowe dokumentu (do czasu wprowadzenia reguł walidacyjnych w szablonie XET)
	# ------------------------------------------------------------------------------------------------------
	@staticmethod
	def _ksef_normalize_vat(vat):
		"""NIP bez separatorów i prefiksu PL - do porównań."""
		value = re.sub(r'[^0-9A-Z]', '', (vat or '').upper())
		return value[2:] if value.startswith('PL') else value

	def _ksef_business_errors(self):
		"""Lista błędów biznesowych blokujących weryfikację i eksport dokumentu.

		Sprawdzane przed generowaniem XML, niezależnie od walidacji XSD.
		"""
		self.ensure_one()
		errors = []
		if self.move_type in ('out_invoice', 'out_refund'):
			buyer = self.commercial_partner_id
			buyer_vat = self._ksef_normalize_vat(buyer.vat)
			seller_vat = self._ksef_normalize_vat(self.company_id.vat)
			if buyer_vat and seller_vat and buyer_vat == seller_vat:
				errors.append(_(
					"Nabywca %(buyer)s ma ten sam NIP co sprzedawca (%(vat)s) - faktura "
					"wystawiona samemu sobie nie dokumentuje sprzedaży (art. 106b ustawy o VAT)."
				) % {'buyer': buyer.display_name, 'vat': buyer.vat})
			# P_7 - nazwa towaru lub usługi (art. 106e ust. 1 pkt 7); Odoo 20 nie wpisuje nazwy produktu
			# do opisu pozycji, szablon źródłowy bierze wtedy nazwę produktu
			for numer, line in enumerate(self._ksef_numbered_lines(), 1):
				if not ((line.name or '').strip() or line.product_id):
					errors.append(_(
						"Pozycja %(numer)s nie ma opisu ani produktu - brak nazwy towaru lub usługi (P_7)."
					) % {'numer': numer})
		return errors

	def _ksef_business_warnings(self):
		"""Ostrzeżenia pokazywane przy weryfikacji - nie blokują dokumentu."""
		self.ensure_one()
		if self.move_type not in ('out_invoice', 'out_refund'):
			return []
		# #45: polski NIP firmy zagranicznej bez prefiksu PL trafia do XML jako numer zagraniczny (VAT UE)
		nabywca = self.partner_id
		numer = re.sub(r'[^0-9A-Z]', '', (nabywca.vat or nabywca.parent_id.vat or '').upper())
		kraj = nabywca.country_id
		if kraj and kraj.code != 'PL' and re.fullmatch(r'[0-9]{10}', numer) and stdnum_nip.is_valid(numer):
			return [_(
				"Numer %(vat)s nabywcy %(buyer)s (kraj: %(kraj)s) wygląda na polski NIP, a w XML jest numerem "
				"zagranicznym. Jeśli to polski NIP, dopisz prefiks na karcie kontrahenta: PL%(vat)s."
			) % {'vat': numer, 'buyer': nabywca.display_name, 'kraj': kraj.name}]
		return []

	def button_draft(self):
		res = super().button_draft()
		# 2.52: po cofnięciu do szkicu dane faktury mogą się zmienić - weryfikacja do powtórzenia przed wysyłką
		# online i wystawieniem offline (wcześniej „Weryfikacja Poprawna” zostawała po zmianach)
		self.filtered(lambda m: m.xsd_validation_state != "none").write({"xsd_validation_state": "none"})
		return res

	def _ksef_bledy_xsd(self, xml_bytes, template=None):
		"""Walidacja XSD gotowego XML (np. zamrażanego przy wystawieniu offline, 2.52): komunikaty błędów, pusta lista -
		XML zgodny. Szablon bez XSD - bez walidacji schemą (jak action_validate_template)."""
		self.ensure_one()
		template = template or self.xml_export_template_id
		if not template or not template.xsd_attachment_id:
			return []
		raw = template.xsd_attachment_id.raw
		resolver = _XsdAttachmentResolver(template.xsd_type_attachment_ids)
		try:
			parser = etree.XMLParser(no_network=True, resolve_entities=False)
			parser.resolvers.add(resolver)
			schema_doc = etree.XML(getattr(raw, "content", raw), parser)
			schema = etree.XMLSchema(schema_doc)
		except Exception as e:
			raise UserError(_("Nie można wczytać schemy XSD: %s") % e)
		try:
			xml_doc = etree.XML(xml_bytes)
		except etree.XMLSyntaxError as e:
			return [_("XML nie jest poprawnym dokumentem: %s") % e]
		if schema.validate(xml_doc):
			return []
		raw_errors = [str(e) for e in schema.error_log]
		szczegoly = self._parse_xsd_errors_with_schema(raw_errors, schema_doc, xml_doc)
		return [s["user_message"] for s in szczegoly[:20] if s.get("user_message")] or raw_errors[:5]

	def action_validate_template(self):
		"""
		Walidacja danych faktury względem szablonu XML.
		Jeśli szablon zawiera schemę XSD — wykonuje walidację XSD.
		W przeciwnym wypadku — walidację logicznej struktury węzłów (bez XSD).
		"""
		self.ensure_one()
		template = self.xml_export_template_id

		if not template:
			raise UserError(_("Przypisz szablon XET dla tego dokumentu."))

		# 🔹 Reguły biznesowe (przed generowaniem XML i XSD)
		business_errors = self._ksef_business_errors()
		if business_errors:
			return self._ksef_business_validation_failed(template, business_errors)

		# 🔹 Tryb 1: Walidacja logiczna (brak XSD)
		if not template.xsd_attachment_id:
			_logger.debug("Walidacja logiczna faktury %s dla szablonu %s", self.name, template.name)
			return self._validate_structure(template)

		# 🔹 Tryb 2: Walidacja względem XSD
		_logger.debug("Walidacja faktury %s względem schemy XSD z szablonu %s", self.name, template.name)

		try:
			xml_bytes = template.sudo().generate_xml(self, in_memory=True)
			if not xml_bytes:
				raise UserError(_("Nie udało się wygenerować pliku XML z szablonu."))
		except Exception as e:
			_logger.exception("Błąd podczas generacji XML")
			raise UserError(_("Błąd podczas generowania XML: %s") % str(e))

		resolver = _XsdAttachmentResolver([])
		try:
			# Pobierz zawartość XSD; importy/include z załączników szablonu (bez sieci)
			xsd_content = template.xsd_attachment_id.raw.content
			resolver = _XsdAttachmentResolver(template.xsd_type_attachment_ids)
			parser = etree.XMLParser(no_network=True, resolve_entities=False)
			parser.resolvers.add(resolver)
			schema_doc = etree.XML(xsd_content, parser)
			xml_doc = etree.XML(xml_bytes)
			schema = etree.XMLSchema(schema_doc)
		except Exception as e:
			_logger.exception("Błąd inicjalizacji schemy XSD")
			if resolver.missing:
				raise UserError(_(
					"Nie można wczytać schemy XSD - brak zależnych plików XSD w szablonie: %s. "
					"Uruchom \"Import typów XSD\" na szablonie, aby je pobrać.\n\n%s"
				) % (", ".join(sorted(set(resolver.missing))), str(e)))
			raise UserError(_("Nie można wczytać schemy XSD: %s") % str(e))

		# 🔹 Przetwarzanie błędów z użyciem informacji ze schemy
		user_messages = []
		if schema.validate(xml_doc):
			self.xsd_validation_state = "valid"
			msg = _("✅ Dokument spełnia wymagania schemy XSD.")
			color = "success"
			_logger.debug("Faktura %s poprawna wg schemy XSD.", self.name)
			state = "valid"
		else:
			self.xsd_validation_state = "invalid"
			raw_errors = [str(e) for e in schema.error_log]
			
			# 🔹 Parsuj błędy z użyciem informacji ze schemy
			error_details = self._parse_xsd_errors_with_schema(raw_errors, schema_doc, xml_doc)
			
			# 🔹 Zbierz tylko czytelne komunikaty
			for error in error_details[:20]:  # Ogranicz do 10 pierwszych błędów
				if error.get('user_message'):
					user_messages.append(error['user_message'])
			
			# 🔹 Formatuj ostateczny komunikat
			if user_messages:
				error_list = "\n".join([f"• {msg}" for msg in user_messages])
				msg = _("❌ Znaleziono błędy w danych:\n\n%s") % error_list
			else:
				# Fallback - pokaż oryginalne błędy
				error_list = "\n".join([f"• {e}" for e in raw_errors[:5]])
				msg = _("❌ Znaleziono błędy walidacji:\n\n%s") % error_list
			
			color = "danger"
			_logger.warning("Faktura %s nie spełnia wymagań XSD, błędy: %s", self.name, len(raw_errors))
			state = "invalid"

		ostrzezenia = self._ksef_business_warnings()
		if ostrzezenia:
			msg += "\n\n" + "\n".join(f"⚠️ {o}" for o in ostrzezenia)
			if state == "valid":
				color = "warning"

		if xml_bytes:
			_logger.debug("źródło XML:\n%s", xml_bytes.decode("utf-8"))

		# Zapisz log walidacji
		try:
			validation_date = fields.Datetime.now()
			self.sudo().write(
				{	
					'xsd_validation_date': validation_date,
					'xsd_validation_state': state
				}
			)
			self.env["xml.validation.log"].sudo().create({
				"move_id": self.id,
				"template_id": template.id,
				"state": state,
				"validation_date": validation_date,				
				"user_id": self.env.user.id,
				"error_log": "\n".join(user_messages[:50]) if user_messages else "",
				"xml_snapshot": base64.b64encode(xml_bytes).decode(),
				'company_id': self.company_id.id,
			})
		except Exception as e:
			_logger.warning("Nie udało się zapisać logu walidacji: %s", e)

		# Powiadomienie + odświeżenie formularza (statusy walidacji).
		# Akcja typu act_window z "tag"/"params" nie wyświetla komunikatu.
		return {
			"type": "ir.actions.client",
			"tag": "display_notification",
			"params": {
				"title": _("Weryfikacja XSD"),
				"message": msg,
				"type": color,
				"sticky": True,
				"next": {"type": "ir.actions.client", "tag": "soft_reload"},
			},
		}

	def _ksef_business_validation_failed(self, template, errors):
		"""Zapisuje negatywny wynik weryfikacji z powodu reguł biznesowych i zwraca powiadomienie."""
		self.ensure_one()
		validation_date = fields.Datetime.now()
		try:
			self.sudo().write({
				'xsd_validation_date': validation_date,
				'xsd_validation_state': 'invalid',
			})
			self.env["xml.validation.log"].sudo().create({
				"move_id": self.id,
				"template_id": template.id,
				"state": "invalid",
				"validation_date": validation_date,
				"user_id": self.env.user.id,
				"error_log": "\n".join(errors),
				'company_id': self.company_id.id,
			})
		except Exception as e:
			_logger.warning("Nie udało się zapisać logu walidacji: %s", e)
		return {
			"type": "ir.actions.client",
			"tag": "display_notification",
			"params": {
				"title": _("Weryfikacja dokumentu"),
				"message": _("❌ Dokument nie może zostać wysłany:\n\n%s") % "\n".join(f"• {e}" for e in errors),
				"type": "danger",
				"sticky": True,
				"next": {"type": "ir.actions.client", "tag": "soft_reload"},
			},
		}

	# ------------------------------------------------------------------------------------------------------
	# Wymuszenie wysyłki jeśli jest możliwe
	# ------------------------------------------------------------------------------------------------------
	def action_send_manual(self):
		self.ensure_one()
		# log, z którego liczony jest stan procesu faktury; wyszukiwanie tylko awaryjnie
		log = self.ksef_log_id.sudo()
		if not log:
			domain = [
				( 'document_id', '=', self.id),
				( 'document_model', '=', 'account.move' )
			]
			log = self.env['communication.log'].sudo().search(domain, limit=1)
		comm_status = 'none'
		result = None
		if log:
			comm_status = log.state
			result = log.action_send_manual()

		_logger.debug(
			"action_send_manual document: %s\n ksef_process_state %s \n communication.log %s\n comm_status %s\n___________________________________________________________________________________________",
			self.name,
			self.ksef_process_state,
			log,
			comm_status,
		)
		return result

	########################################################################################################

	def _validate_structure(self, template):
		"""
		Walidacja struktury szablonu XML bez użycia XSD.
		Sprawdza kompletność definicji węzłów i powiązania z polami Odoo.
		"""
		self.ensure_one()
		missing = []

		def _check_node(node):
			# Sprawdź czy node ma źródło danych jeśli nie jest stałą lub none
			if node.value_source not in ("none", "constant"):
				if not node.src_rel_path and not node.value_expr:
					missing.append(f"{node.name} — brak źródła danych (src_rel_path lub value_expr)")

			# Sprawdź konfigurację pętli
			if node.loop_mode != "none":
				if node.loop_mode in ["one2many", "many2many"] and not node.loop_rel_field_id:
					missing.append(f"{node.name} — brak loop_rel_field_id dla pętli {node.loop_mode}")
				elif node.loop_mode == "domain" and (not node.loop_model_id or not node.loop_domain):
					missing.append(f"{node.name} — brak loop_model_id lub loop_domain dla pętli domain")

			# Sprawdź dzieci
			children = template.node_ids.filtered(lambda c: c.parent_id.id == node.id)
			for child in children:
				_check_node(child)

		# Sprawdź root nodes
		root_nodes = template.node_ids.filtered(lambda n: not n.parent_id)
		if not root_nodes:
			missing.append("Brak węzła głównego (root node)")

		for root in root_nodes:
			_check_node(root)

		if missing:
			msg = _("❌ Wykryto braki w definicji szablonu XML:\n") + "\n".join(f"• {m}" for m in missing)
			color = "danger"
			state = "invalid"
			_logger.warning("Walidacja logiczna: %s braków w szablonie %s", len(missing), template.name)
		else:
			msg = _("✅ Szablon XML jest logicznie kompletny (bez XSD).")
			color = "success"
			state = "valid"
			_logger.debug("Walidacja logiczna szablonu %s zakończona pomyślnie.", template.name)

		self.xsd_validation_state = state

		# Zapisz log walidacji
		try:
			self.env["xml.validation.log"].sudo().create({
				"move_id": self.id,
				"template_id": template.id,
				"state": state,
				"validation_date": fields.Datetime.now(),
				"user_id": self.env.user.id,
				"error_log": "\n".join(missing[:50]),
				'company_id': self.company_id.id,
			})
		except Exception as e:
			_logger.warning("Nie udało się zapisać logu walidacji logicznej: %s", e)

		return {
			"type": "ir.actions.client",
			"tag": "display_notification",
			"params": {
				"title": _("Weryfikacja struktury XML"),
				"message": msg,
				"type": color,
				"sticky": True,  # Zmienione na True
			},
		}

	def _ksef_przygotuj_xml(self):
		"""Szablon, provider, XML (bajty) i nazwa pliku faktury do wysyłki - wspólne dla „Zatwierdź wysłanie”
		i „Wystaw fakturę OFFLINE” (2.41). Sprawdza szablon, providera i reguły biznesowe."""
		self.ensure_one()

		# -----------------------------------------------------------------------
		# 0. Sprawdzamy minimalne wymagania
		# -----------------------------------------------------------------------
		template = self.xml_export_template_id
		if not template:
			raise UserError(_("Nie przypisano szablonu eksportu XML."))

		if not template.provider_id:
			raise UserError(_("Wybrany szablon XML nie ma przypisanego provider'a."))

		provider = template.provider_id

		business_errors = self._ksef_business_errors()
		if business_errors:
			raise UserError("\n".join(business_errors))

		_logger.debug("Eksport faktury %s przy użyciu szablonu %s", self.name, template.name)

		# ----------------------------------------------------------------------
		# 1. Generujemy XML (in_memory=True)
		# ----------------------------------------------------------------------
		try:
			xml_bytes = template.sudo().generate_xml(self, in_memory=True)
			if not xml_bytes:
				raise UserError(_("Nie udało się wygenerować XML z szablonu."))

		except Exception as e:
			_logger.exception("Błąd podczas generowania XML do eksportu")
			raise UserError(_("Błąd podczas eksportu: %s") % str(e))

		file_name = self._ksef_export_file_name()
		return template, provider, xml_bytes, file_name

	def action_export_xml(self):
		"""
		Eksportuje bieżącą fakturę do XML na podstawie przypisanego szablonu
		`xml.export.template` oraz przekazuje wynik do systemu komunikacji
		(`communication.log`) w celu dalszego przetwarzania / wysyłki
		(np. do KSeF).

		Przebieg operacji:
		1) Weryfikacja konfiguracji:
		   - sprawdza, czy do faktury przypisany jest szablon XML,
		   - sprawdza, czy szablon ma przypisanego provider'a.

		2) Generowanie XML:
		   - wywołuje `template.generate_xml(self, in_memory=True)`,
		   - XML jest generowany w pamięci (bez zapisu do pliku tymczasowego),
		   - w przypadku błędu generowania rzucany jest `UserError`.

		3) Rejestracja komunikacji:
		   - tworzony jest rekord `communication.log` z kierunkiem `export`
			 i stanem początkowym `generated`,
		   - XML zapisywany jest w logu w postaci base64,
		   - log zawiera pełne powiązanie z dokumentem źródłowym
			 (`account.move`) oraz użytym szablonem i providerem.

		4) Kolejkowanie do wysyłki:
		   - wywoływana jest metoda `log.queue_for_sending()`,
		   - dalsze przetwarzanie (wysyłka, sesje, UPO, retry)
			 realizowane jest asynchronicznie przez mechanizmy provider'a.

		5) Informacja zwrotna dla użytkownika:
		   - wyświetlana jest notyfikacja o poprawnym wygenerowaniu XML
			 i umieszczeniu dokumentu w kolejce do wysyłki.

		Uwagi architektoniczne:
		- metoda NIE wysyła XML bezpośrednio do systemu zewnętrznego,
		- pełni rolę punktu wejścia UI → logika eksportu → kolejka komunikacji,
		- obsługa błędów zatrzymuje proces przed utworzeniem logu
		  lub przed kolejkowaniem, aby nie pozostawiać niespójnych rekordów.

		:return: akcja klienta `display_notification`
		"""
		self.ensure_one()
		template, provider, xml_bytes, file_name = self._ksef_przygotuj_xml()

		# ----------------------------------------------------------------------
		# 2. PRZYGOTOWANIE DANYCH LOGU
		# ----------------------------------------------------------------------
		log_vals = {
			'company_id': self.company_id.id,
			"direction": "export",
			"state": "generated",
			"provider_id": provider.id,
			"template_id": template.id,

			# Powiązanie z fakturą
			"document_model": self._name,
			"document_id": self.id,

			# Dane pliku
			"file_name": file_name,
			"file_data": base64.b64encode(xml_bytes).decode(),

			# Kontekst dodatkowy
			"context_json": {
				"invoice_id": self.id,
				"invoice_name": self.name,
				"template": template.name,
			}
		}

		# ----------------------------------------------------------------------
		# 3. UTWORZENIE REKORDU communication.log
		# ----------------------------------------------------------------------
		try:
			log = self.env["communication.log"].sudo().create(log_vals)
		except Exception as e:
			msg = f'❌ Błąd podczas tworzenia Communication.LOG: {e}"'
			_logger.exception( msg)
			raise UserError(_( msg))
		try:
			log.queue_for_sending()
		except Exception as e:
			msg = f"❌ Błąd podczas kolejkowania w Communication.LOG: {e}"
			_logger.exception( msg)
			raise UserError(_( msg))

		_logger.info("Utworzono log komunikacji ID=%s provider=%s, state=queued", log.id, provider.code)

		# 🔴 KLUCZOWE DLA UI
		self.write({
			"ksef_log_id": log.id
		})

		# ----------------------------------------------------------------------
		# 4. NOTYFIKACJA DLA UŻYTKOWNIKA
		# ----------------------------------------------------------------------
		return {
			"type": "ir.actions.client",
			"tag": "display_notification",
			"params": {
				"title": _("Eksport XML"),
				"message": _("Plik XML wygenerowany i umieszczony w kolejce do wysyłki."),
				"type": "success",
				"sticky": False,
				"next": {"type": "ir.actions.act_window_close"},  # Zamknij okno dialogowe jeśli istnieje
			},
		}

#EoF
