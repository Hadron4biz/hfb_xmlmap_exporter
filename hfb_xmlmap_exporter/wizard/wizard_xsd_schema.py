"""@version 20.0.2.204
   @owner  Hadron for Business Sp. z o.o.
   @author Andrzej Wiśniewski (warp3r)
   @date   2026-12-29

Kreator „Import schematu XSD”: plik XSD → szablon XET w jednym kroku.

Pliki zależne (import/include/redefine) dobierane kolejno:
1. wczytane w kreatorze („Brakujące pliki”),
2. już w bazie (załącznik XSD szablonu o tej samej nazwie),
3. pobierane z adresu bezwzględnego albo – dla ścieżek względnych – z adresu
   z katalogu znanych źródeł (_XSD_SOURCE_CATALOG),
4. pozostałe – „brak”.
"""
import ipaddress
import posixpath
import re
import socket
from urllib.parse import urljoin, urlparse

import requests
from lxml import etree
from markupsafe import Markup

from odoo import api, fields, models, _
from odoo.exceptions import UserError

try:  # Odoo 20+: pola Binary przyjmują BinaryValue
	from odoo.tools.binary import BinaryBytes
except ImportError:  # starsze wersje: base64
	BinaryBytes = None


def _binary(raw):
	if BinaryBytes is not None:
		return BinaryBytes(raw)
	import base64
	return base64.b64encode(raw)

XSD_NS = "http://www.w3.org/2001/XMLSchema"

# Katalog znanych źródeł: targetNamespace głównego XSD → adres katalogu,
# względem którego liczone są ścieżki względne (schemaLocation="./...").
XSD_SOURCE_CATALOG = {
	# PEF(3) – UBL 2.1 Invoice, schematy MF w CIRFMF/ksef-api
	"urn:oasis:names:specification:ubl:schema:xsd:Invoice-2":
		"https://raw.githubusercontent.com/CIRFMF/ksef-api/main/faktury/schemy/PEF/",
}

# 2.205: ustawienia węzła przenoszone przy aktualizacji szablonu (ta sama ścieżka).
# Pola wynikające z XSD (nazwa, rodzaj, typ, krotność, przestrzeń nazw,
# kolejność) pochodzą z nowego schematu.
NODE_MAPPING_FIELDS = (
	"value_source", "value_fixed", "value_sequence_name", "value_attachment_field",
	"value_literal", "value_constant", "value_expr", "context_key",
	"src_rel_path", "src_model_id", "src_field_id", "src_field_type", "src_model_field_id",
	"loop_mode", "loop_model_id", "loop_rel_field_id", "loop_domain", "loop_order", "loop_limit",
	"condition_expr", "required_flag", "emit_empty", "zero_policy", "as_cdata",
	"fmt_date", "fmt_datetime", "fmt_bool_true", "fmt_bool_false", "fmt_decimal_precision",
	"fmt_strip", "fmt_upper", "fmt_lower", "fmt_pad_left", "fmt_pad_char", "notes",
)

_NAME_FROM_FILE = re.compile(r"(?:schemat_)?([a-z][a-z_]*?)\((\d+)\)", re.IGNORECASE)


class XmlXsdSchemaWizard(models.TransientModel):
	_name = "xml.xsd.schema.wizard"
	_description = "Kreator: import schematu XSD do szablonu XET"

	_MAX_XSD_SIZE = 10 * 1024 * 1024
	_MAX_REDIRECTS = 3
	_XSD_NAMESPACE = XSD_NS

	_MAX_DEPENDENCY_FILES = 64

	state = fields.Selection(
		[("draft", "Plik"), ("ready", "Szablon")],
		default="draft",
		required=True,
	)
	xsd_file = fields.Binary(string="Plik XSD", attachment=False)
	xsd_filename = fields.Char(string="Nazwa pliku")
	extra_file_ids = fields.Many2many(
		"ir.attachment",
		"xml_xsd_schema_wizard_extra_rel",
		"wizard_id",
		"attachment_id",
		string="Brakujące pliki XSD",
		help="Pliki zależne, których kreator nie znalazł ani nie pobrał – można wczytać kilka naraz.",
	)

	target_namespace = fields.Char(string="Przestrzeń nazw", readonly=True)
	root_options = fields.Char(string="Elementy główne w XSD", readonly=True)
	root_tag = fields.Char(string="Element główny")
	estimated_nodes = fields.Char(string="Struktura", readonly=True)
	line_ids = fields.One2many(
		"xml.xsd.schema.wizard.line",
		"wizard_id",
		string="Pliki zależne",
		readonly=True,
	)
	missing_count = fields.Integer(compute="_compute_missing_count")

	template_id = fields.Many2one(
		"xml.export.template",
		string="Aktualizuj szablon",
		help="Puste – nowy szablon. Wybrany – nowa wersja schematu w tym szablonie; "
		     "ustawienia węzłów o tej samej ścieżce zostają.",
	)
	name = fields.Char(string="Nazwa szablonu")
	doc_direction = fields.Selection(
		selection=lambda self: self.env["xml.export.template"]._fields["doc_direction"].selection,
		string="Kierunek dokumentu",
		default="out_invoice",
	)
	model_id = fields.Many2one(
		"ir.model",
		string="Model źródłowy",
		default=lambda self: self.env["ir.model"]._get("account.move"),
		ondelete="cascade",
	)

	@api.depends("line_ids.state")
	def _compute_missing_count(self):
		for wizard in self:
			wizard.missing_count = len(wizard.line_ids.filtered(lambda l: l.state == "missing"))

	# ------------------------------------------------------------------
	# Pomocnicze
	# ------------------------------------------------------------------
	@staticmethod
	def _raw(value):
		return getattr(value, "content", value) or b""

	def _parse_xsd(self, content, source):
		return self._parse_xsd_content(content, source)

	def _download(self, url):
		"""Pobranie z zabezpieczeniami: tylko sieci publiczne http(s), limit przekierowań i 10 MB."""
		content, unused_url, root = self._download_xsd(url)
		return content, root

	# ------------------------------------------------------------------
	# Pobieranie i odczyt XSD (2.214: przeniesione z usuniętego kreatora pobierania XSD, bez zmian)
	# ------------------------------------------------------------------
	def _validate_public_url(self, url):
		"""Dopuszcza wyłącznie publiczne adresy HTTP(S)."""
		parsed = urlparse(url)
		if parsed.scheme not in ("http", "https"):
			raise UserError(
				_("Schema XSD musi używać adresu http:// lub https://: %s", url)
			)
		if not parsed.hostname:
			raise UserError(_("Nieprawidłowy adres schemy XSD: %s", url))
		if parsed.username or parsed.password:
			raise UserError(
				_("Adres schemy XSD nie może zawierać danych logowania.")
			)

		try:
			addresses = socket.getaddrinfo(
				parsed.hostname,
				parsed.port or (443 if parsed.scheme == "https" else 80),
				type=socket.SOCK_STREAM,
			)
		except OSError as error:
			raise UserError(
				_(
					"Nie można rozwiązać adresu %(host)s: %(error)s",
					host=parsed.hostname,
					error=error,
				)
			) from error

		for address in addresses:
			ip = ipaddress.ip_address(address[4][0])
			if (
				ip.is_private
				or ip.is_loopback
				or ip.is_link_local
				or ip.is_multicast
				or ip.is_reserved
				or ip.is_unspecified
			):
				raise UserError(
					_("Adres schemy XSD prowadzi do niedozwolonej sieci: %s", ip)
				)
		return url

	def _parse_xsd_content(self, content, source):
		"""Waliduje XML i zwraca element xs:schema."""
		parser = etree.XMLParser(
			resolve_entities=False,
			no_network=True,
			recover=False,
		)
		try:
			root = etree.fromstring(content, parser=parser)
		except Exception as error:
			raise UserError(
				_(
					"Plik „%(source)s” nie jest poprawnym XML: %(error)s",
					source=source,
					error=error,
				)
			) from error

		if etree.QName(root).namespace != self._XSD_NAMESPACE:
			raise UserError(
				_("Plik „%s” nie posiada elementu głównego xs:schema.", source)
			)
		return root

	def _download_xsd(self, initial_url):
		"""Pobiera pojedynczy XSD z limitami rozmiaru i przekierowań."""
		current_url = initial_url
		for redirect_number in range(self._MAX_REDIRECTS + 1):
			self._validate_public_url(current_url)
			response = requests.get(
				current_url,
				timeout=(5, 20),
				allow_redirects=False,
				stream=True,
			)
			try:
				if 300 <= response.status_code < 400:
					location = response.headers.get("Location")
					if not location:
						raise UserError(
							_("Przekierowanie bez nagłówka Location: %s", current_url)
						)
					if redirect_number >= self._MAX_REDIRECTS:
						raise UserError(
							_("Przekroczono limit przekierowań dla %s", initial_url)
						)
					current_url = urljoin(current_url, location)
					continue

				if not response.ok:
					raise UserError(
						_(
							"Nie udało się pobrać %(url)s: HTTP %(status)s",
							url=current_url,
							status=response.status_code,
						)
					)

				content_length = response.headers.get("Content-Length")
				if content_length:
					try:
						if int(content_length) > self._MAX_XSD_SIZE:
							raise UserError(
								_("Plik XSD przekracza limit 10 MB: %s", current_url)
							)
					except ValueError:
						pass

				chunks = []
				total_size = 0
				for chunk in response.iter_content(chunk_size=64 * 1024):
					if not chunk:
						continue
					total_size += len(chunk)
					if total_size > self._MAX_XSD_SIZE:
						raise UserError(
							_("Plik XSD przekracza limit 10 MB: %s", current_url)
						)
					chunks.append(chunk)
				content = b"".join(chunks)
			finally:
				response.close()

			root = self._parse_xsd_content(content, current_url)
			return content, current_url, root

		raise UserError(_("Nie udało się pobrać XSD: %s", initial_url))

	@staticmethod
	def _dependency_locations(root):
		locations = []
		for tag_name in ("import", "include", "redefine"):
			for dependency in root.findall(f".//{{{XSD_NS}}}{tag_name}"):
				location = (dependency.get("schemaLocation") or "").strip()
				if location:
					locations.append(location)
		return locations

	@staticmethod
	def _file_name(location):
		return posixpath.basename(urlparse(location).path) or location

	def _find_in_database(self, file_name):
		"""Plik XSD o tej nazwie dołączony do istniejącego szablonu."""
		attachments = self.env["ir.attachment"].sudo().search([
			("name", "=", file_name),
			("res_model", "=", "xml.export.template"),
		], order="id desc", limit=5)
		for attachment in attachments:
			content = self._raw(attachment.raw)
			try:
				root = self._parse_xsd(content, file_name)
			except UserError:
				continue
			return content, root
		return None

	def _main_schema(self):
		self.ensure_one()
		if not self.xsd_file:
			raise UserError(_("Wskaż plik XSD."))
		content = self._raw(self.xsd_file)
		return content, self._parse_xsd(content, self.xsd_filename or "schema.xsd")

	def _resolve_dependencies(self, main_root):
		"""Lista plików zależnych: [{name, location, url, state, content, namespace}]."""
		uploaded = {}
		for attachment in self.extra_file_ids:
			content = self._raw(attachment.raw)
			try:
				uploaded[attachment.name] = (content, self._parse_xsd(content, attachment.name))
			except UserError:
				continue

		catalog_base = XSD_SOURCE_CATALOG.get(main_root.get("targetNamespace") or "")
		main_name = self.xsd_filename or "schema.xsd"
		main_url = urljoin(catalog_base, main_name) if catalog_base else None

		result = []
		seen = {main_name}
		queue = [(location, main_url) for location in self._dependency_locations(main_root)]
		while queue and len(result) < self._MAX_DEPENDENCY_FILES:
			location, base_url = queue.pop(0)
			name = self._file_name(location)
			if name in seen:
				continue
			seen.add(name)

			parsed = urlparse(location)
			if parsed.scheme in ("http", "https"):
				url = location
			elif base_url:
				url = urljoin(base_url, location)
			else:
				url = None

			item = {"name": name, "location": location, "url": url, "content": None, "root": None}
			found = uploaded.get(name)
			if found:
				item["state"] = "uploaded"
			else:
				found = self._find_in_database(name)
				item["state"] = "database" if found else None
			if not found and url:
				try:
					found = self._download(url)
					item["state"] = "downloaded"
				except UserError as error:
					item["error"] = str(error)
			if found:
				item["content"], item["root"] = found
				for child_location in self._dependency_locations(item["root"]):
					queue.append((child_location, url))
			else:
				item["state"] = "missing"
			result.append(item)
		return result

	def _guess_name(self, main_root):
		"""Nazwa szablonu: odoo-<wersja>-<system>-<wersja systemu>-<dokument>-1.0.0."""
		Template = self.env["xml.export.template"]
		probe = Template.new({
			"namespace": main_root.get("targetNamespace") or "",
			"doc_direction": self.doc_direction or "out_invoice",
		})
		system, system_ver = probe._guess_system_from_xsd()
		# schematy MF: atrybut kodSystemowy="FA (3)" / "FA_RR (1)"; inaczej nazwa pliku
		candidates = [
			attribute.get("fixed") or ""
			for attribute in main_root.iter(f"{{{XSD_NS}}}attribute")
			if attribute.get("name") == "kodSystemowy"
		]
		candidates.append(self.xsd_filename or "")
		for candidate in candidates:
			match = _NAME_FROM_FILE.search(candidate.replace(" ", ""))
			if match:
				system, system_ver = match.group(1).lower(), match.group(2)
				break
		return "odoo-%s-%s-%s-%s-%s" % (
			probe._get_odoo_version_token(),
			system,
			system_ver,
			probe._map_direction_to_doc_type(),
			probe._default_tpl_semver(),
		)

	def _reopen(self):
		return {
			"type": "ir.actions.act_window",
			"res_model": self._name,
			"res_id": self.id,
			"view_mode": "form",
			"target": "new",
		}

	# ------------------------------------------------------------------
	# Akcje
	# ------------------------------------------------------------------
	def action_analyze(self):
		"""Krok 1: analiza pliku XSD i dobór plików zależnych."""
		self.ensure_one()
		unused_content, main_root = self._main_schema()
		roots = [
			el.get("name")
			for el in main_root.findall(f"{{{XSD_NS}}}element")
			if el.get("name")
		]
		if not roots:
			raise UserError(_("Plik XSD nie zawiera elementu głównego (globalnego xs:element)."))

		dependencies = self._resolve_dependencies(main_root)
		self.line_ids.unlink()
		self.write({
			"state": "ready",
			"target_namespace": main_root.get("targetNamespace") or "",
			"root_options": ", ".join(roots),
			"root_tag": self.root_tag if self.root_tag in roots else roots[0],
			"line_ids": [(0, 0, {
				"name": item["name"],
				"location": item["location"],
				"url": item["url"] or False,
				"state": item["state"],
				"note": item.get("error") or False,
				"content": _binary(item["content"]) if item["content"] else False,
			}) for item in dependencies],
		})
		if self.template_id:
			template = self.template_id
			if not self.name:
				self.name = template.name
			if template.doc_direction:
				self.doc_direction = template.doc_direction
			if template.model_id and not self.model_id:
				self.model_id = template.model_id
			if template.root_tag in roots:
				self.root_tag = template.root_tag
		if not self.name:
			self.name = self._guess_name(main_root)
		self.estimated_nodes = self._estimate_structure(dependencies)
		return self._reopen()

	def _new_template(self, dependencies, main_content):
		Attachment = self.env["ir.attachment"]
		Template = self.env["xml.export.template"]
		template = Template.create({
			"name": self.name or "schema",
			"doc_direction": self.doc_direction,
			"model_id": self.model_id.id or False,
			"root_tag": self.root_tag,
			"namespace": self.target_namespace or False,
		})

		def attach(name, content):
			return Attachment.create({
				"name": name,
				"raw": content,
				"res_model": "xml.export.template",
				"res_id": template.id,
				"mimetype": "application/xml",
				"company_id": template.company_id.id,
			})

		template.write({
			"xsd_attachment_id": attach(self.xsd_filename or "schema.xsd", main_content).id,
			"xsd_type_attachment_ids": [(6, 0, [
				attach(item["name"], item["content"]).id
				for item in dependencies if item["content"]
			])],
		})
		return template

	def _estimate_structure(self, dependencies):
		"""Opis wielkości struktury (liczenie bez zapisu, w punkcie zapisu wycofywanym)."""

		class _Rollback(Exception):
			pass

		main_content, unused_root = self._main_schema()
		self.env.flush_all()
		try:
			return self._estimate_in_savepoint(dependencies, main_content, _Rollback)
		finally:
			# rekordy z wycofanego punktu zapisu nie mogą zostać w pamięci podręcznej
			self.env.invalidate_all()

	def _estimate_in_savepoint(self, dependencies, main_content, _Rollback):
		Template = self.env["xml.export.template"]
		from odoo.addons.hfb_xmlmap_exporter.models.xml_template import _XsdNodeLimit
		count = None
		try:
			with self.env.cr.savepoint():
				template = self._new_template(dependencies, main_content)
				count = template._import_structure_from_schema(
					count_limit=Template._XSD_IMPORT_FULL_MAX_NODES,
				)
				raise _Rollback()
		except _Rollback:
			return _("%s węzłów – import pełny", count)
		except _XsdNodeLimit:
			return _(
				"ponad %(limit)s węzłów – import do %(levels)s poziomów, dalsze gałęzie przyciskiem „Rozwiń”",
				limit=Template._XSD_IMPORT_FULL_MAX_NODES,
				levels=Template._XSD_IMPORT_LIMITED_LEVELS,
			)
		except UserError as error:
			return _("nie można oszacować: %s", error)

	def action_create_template(self):
		"""Krok 2: szablon z plikami, typami i strukturą – w jednej transakcji."""
		self.ensure_one()
		if not self.name:
			raise UserError(_("Podaj nazwę szablonu."))
		if self.state != "ready":
			raise UserError(_("Najpierw przeanalizuj plik XSD."))
		main_content, unused_root = self._main_schema()
		# pliki zależne z analizy (bez ponownego pobierania)
		dependencies = [{
			"name": line.name,
			"state": line.state,
			"content": self._raw(line.content) if line.content else None,
		} for line in self.line_ids]

		if self.template_id:
			return self._update_template(dependencies, main_content)

		template = self._new_template(dependencies, main_content)
		template._import_xsd_types_from_attachments()
		template.action_import_from_schema()

		labels = dict(self.env["xml.xsd.schema.wizard.line"]._fields["state"].selection)
		items = Markup("").join(
			Markup("<li>%s – %s</li>") % (item["name"], labels.get(item["state"], item["state"]))
			for item in dependencies
		)
		template.message_post(
			body=Markup("%s<br/>%s<ul>%s</ul>") % (
				_("Szablon utworzony kreatorem „Import schematu XSD” z pliku %s.", self.xsd_filename),
				_("Węzłów: %(nodes)s, typów XSD: %(types)s. Pliki zależne:",
				  nodes=len(template.node_ids), types=len(template.xsd_type_ids)),
				items or Markup("<li>%s</li>") % _("brak"),
			),
			message_type="comment",
			subtype_xmlid="mail.mt_note",
		)
		return {
			"type": "ir.actions.act_window",
			"res_model": "xml.export.template",
			"res_id": template.id,
			"view_mode": "form",
			"target": "current",
		}

	# ------------------------------------------------------------------
	# 2.205: aktualizacja istniejącego szablonu
	# ------------------------------------------------------------------
	@staticmethod
	def _has_mapping(node):
		return bool(
			(node.value_source and node.value_source != "none")
			or node.condition_expr
			or (node.loop_mode and node.loop_mode != "none")
		)

	def _attach_schema(self, template, dependencies, main_content):
		"""Nowe pliki schematu w szablonie; poprzednie usuwane, jeśli nie używa ich inny szablon."""
		Attachment = self.env["ir.attachment"]
		Template = self.env["xml.export.template"].with_context(active_test=False)
		old = template.xsd_attachment_id | template.xsd_type_attachment_ids

		def attach(name, content):
			return Attachment.create({
				"name": name,
				"raw": content,
				"res_model": "xml.export.template",
				"res_id": template.id,
				"mimetype": "application/xml",
				"company_id": template.company_id.id,
			})

		template.write({
			"xsd_attachment_id": attach(self.xsd_filename or "schema.xsd", main_content).id,
			"xsd_type_attachment_ids": [(6, 0, [
				attach(item["name"], item["content"]).id
				for item in dependencies if item["content"]
			])],
		})
		for attachment in old:
			used = Template.search_count([
				("id", "!=", template.id),
				"|",
				("xsd_attachment_id", "=", attachment.id),
				("xsd_type_attachment_ids", "in", attachment.ids),
			])
			if not used:
				attachment.unlink()

	def _update_template(self, dependencies, main_content):
		template = self.template_id
		Node = self.env["xml.export.node"]
		fields_to_copy = [name for name in NODE_MAPPING_FIELDS if name in Node._fields]

		# Stan przed aktualizacją: ustawienia węzłów wg ścieżki
		previous = {}
		for node in template.node_ids:
			previous[node.xpath] = {
				"mapped": self._has_mapping(node),
				"source": node.value_source or "",
				"values": node._convert_to_write({name: node[name] for name in fields_to_copy}),
			}

		template.write({
			"name": self.name or template.name,
			"doc_direction": self.doc_direction,
			"model_id": self.model_id.id or template.model_id.id,
			"root_tag": self.root_tag,
			"namespace": self.target_namespace or template.namespace,
		})
		self._attach_schema(template, dependencies, main_content)
		template._import_xsd_types_from_attachments()
		template.action_import_from_schema()

		# Import ograniczony: rozwinięcie gałęzi, które były w szablonie
		current = {node.xpath: node for node in template.node_ids}
		for xpath in sorted(previous, key=lambda path: path.count("/")):
			if xpath in current:
				continue
			parts = xpath.split("/")
			for depth in range(len(parts) - 1, 0, -1):
				ancestor = current.get("/".join(parts[:depth]))
				if ancestor:
					if ancestor.xsd_expandable:
						try:
							ancestor.action_expand_xsd_node()
						except UserError:
							pass
						current = {node.xpath: node for node in template.node_ids}
					break

		moved = 0
		current = {node.xpath: node for node in template.node_ids}
		for xpath, data in previous.items():
			node = current.get(xpath)
			if node and data["values"]:
				node.write(data["values"])
				moved += data["mapped"]
		removed = sorted(
			(xpath, data["source"])
			for xpath, data in previous.items()
			if xpath not in current and data["mapped"]
		)
		removed_total = sum(1 for xpath in previous if xpath not in current)

		body = Markup("%s<br/>%s") % (
			_("Szablon zaktualizowany kreatorem „Import schematu XSD” z pliku %s.", self.xsd_filename),
			_(
				"Węzłów: %(nodes)s, typów XSD: %(types)s. Przeniesione mapowania: %(moved)s. "
				"Usunięte węzły spoza nowego schematu: %(removed)s, w tym z mapowaniem: %(mapped)s.",
				nodes=len(template.node_ids),
				types=len(template.xsd_type_ids),
				moved=moved,
				removed=removed_total,
				mapped=len(removed),
			),
		)
		if removed:
			body += Markup("<ul>%s</ul>") % Markup("").join(
				Markup("<li>%s – %s</li>") % (xpath, source or "-") for xpath, source in removed
			)
		template.message_post(body=body, message_type="comment", subtype_xmlid="mail.mt_note")
		return {
			"type": "ir.actions.act_window",
			"res_model": "xml.export.template",
			"res_id": template.id,
			"view_mode": "form",
			"target": "current",
		}

	def action_back(self):
		self.ensure_one()
		self.state = "draft"
		return self._reopen()


class XmlXsdSchemaWizardLine(models.TransientModel):
	_name = "xml.xsd.schema.wizard.line"
	_description = "Kreator importu schematu XSD – plik zależny"

	wizard_id = fields.Many2one("xml.xsd.schema.wizard", required=True, ondelete="cascade")
	name = fields.Char(string="Plik", required=True)
	location = fields.Char(string="schemaLocation")
	url = fields.Char(string="Adres")
	state = fields.Selection([
		("uploaded", "wczytany"),
		("database", "w bazie"),
		("downloaded", "pobrany"),
		("missing", "brak"),
	], string="Stan", required=True)
	note = fields.Char(string="Uwagi")
	content = fields.Binary(string="Treść", attachment=False)

#EoF
