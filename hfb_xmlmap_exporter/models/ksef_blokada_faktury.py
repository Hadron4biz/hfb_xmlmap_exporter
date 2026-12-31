# -*- coding: utf-8 -*-
#################################################################################
# Copyright (C) 2026 Hadron for Business sp. z o.o.
# License AGPLv3 - see LICENSE file for details
#################################################################################
# UWAGA / NOTICE: Znaki towarowe i koncepcje - patrz NOTICE
#################################################################################
"""
Blokada edycji zatwierdzonej faktury (#37, 2.96).

Faktura sprzedaży (out_invoice, out_refund) firmy z krajem podatkowym PL – od zatwierdzenia:
- nagłówek: zmiana tylko pól dozwolonych (płatności i rozliczenia, sprzedawca/zespół, załączniki, wiadomości,
  pola procesu KSeF zapisywane przez moduł); pozostałe pola Odoo (account) i modułu – odrzucane po stronie
  serwera i tylko do odczytu w formularzu (lista dozwolonych, nie zabronionych – nowe pola nie są otwarte);
- numer KSeF: nadanie dozwolone, zmiana nadanego – nie;
- pozycje: pola danych faktury (opis, produkt, ilość, cena, rabat, jednostka, VAT, kolejność, pola KSeF pozycji)
  odrzucane; dekretacja (konto, analityka) i rozliczenia – dozwolone;
- Podmiot3: dodanie, zmiana, usunięcie – odrzucane;
- przed wysłaniem: „Przywróć do projektu” dozwolone (wpis w historii), poprawka, ponowne zatwierdzenie;
- po wysłaniu (numer KSeF, wystawienie offline) i w trakcie wysyłki: przywrócenie do projektu i anulowanie
  zablokowane – zmiana tylko korektą.

Faktura zakupu (in_invoice, in_refund) z numerem KSeF (import z KSeF) – od zatwierdzenia dane z XML jak wyżej;
dekretacja (konto, analityka, produkt, odliczenie), tytuł płatności i przywrócenie do projektu – dozwolone.

Zapis systemowy poza blokadą: kontekst ksef_bez_blokady=True.
Pola innych modułów (np. l10n_pl, utm, mail) – bez zmian (blokada dotyczy pól account i tego modułu).
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

MODUL = "hfb_xmlmap_exporter"
BEZ_BLOKADY = "ksef_bez_blokady"
SPRZEDAZ = ("out_invoice", "out_refund")
ZAKUP = ("in_invoice", "in_refund")
POZYCJE = ("product", "line_section", "line_subsection", "line_note")
W_TRAKCIE_WYSYLKI = ("queued", "processing", "waiting")

# Pola nagłówka dozwolone po zatwierdzeniu (pola account i modułu; pozostałe moduły – bez blokady)
DOZWOLONE = frozenset({
	# stan, numeracja i pola, których pilnuje standard Odoo (UserError Odoo po zatwierdzeniu)
	"state", "name", "date", "journal_id", "company_id", "currency_id", "partner_id", "invoice_date",
	"fiscal_position_id", "invoice_payment_term_id", "invoice_cash_rounding_id", "line_ids", "invoice_line_ids",
	"posted_before", "made_sequence_gap", "auto_post", "auto_post_until", "always_tax_exigible",
	"quick_edit_total_amount",
	# płatności, rozliczenia, wyciągi, odwrócenia, różnice kursowe, metoda kasowa
	"payment_ids", "matched_payment_ids", "origin_payment_id", "preferred_payment_method_line_id",
	"statement_line_id", "statement_line_ids", "reversal_move_ids", "exchange_diff_partial_ids",
	"tax_cash_basis_created_move_ids", "tax_cash_basis_rec_id", "adjusting_entries_move_ids",
	"adjusting_entry_origin_move_ids", "inventory_closing",
	# wewnętrzne: sprzedawca, zespół, przegląd, załączniki, wysyłka e-mail / PDF, ślad audytowy
	"invoice_user_id", "team_id", "review_state", "checked", "attachment_ids", "audit_trail_message_ids",
	"sending_data", "invoice_pdf_report_file", "import_source_attachment_id", "invoice_source_email",
	"is_manually_modified",
	# proces KSeF zapisywany przez moduł (stany, daty, walidacja, tryb wystawienia, zamówienie, zaliczki)
	"ksef_accepted_date", "ksef_accepted_state", "ksef_creation_datetime", "ksef_sent_date", "ksef_sent_state",
	"ksef_system_info", "ksef_upo_date", "ksef_upo_state", "ksef_validation_date", "ksef_validation_state",
	"xsd_validation_date", "xsd_validation_state", "ksef_issue_mode", "ksef_offline_mode", "ksef_offline_reason",
	"ksef_latarnia_zdarzenie_id", "xml_export_template_id", "order_id", "sale_order_line_ids",
	"ksef_related_zal_ids", "ksef_import_zal_numbers", "requires_reversed_entry",
	# numer KSeF – osobna reguła (nadanie tak, zmiana nie)
	"ksef_number",
})
# Pola tylko do odczytu w Odoo (bez edycji w formularzu), zablokowane także przy zapisie bezpośrednim (2.97)
ZAWSZE_BLOKOWANE = frozenset({"invoice_origin"})
# Faktura zakupu z KSeF: dodatkowo tytuł płatności (dane do przelewu, nie z faktury)
DOZWOLONE_ZAKUP = frozenset({"payment_reference"})

# Pola pozycji (account) zablokowane po zatwierdzeniu; pola KSeF pozycji (moduł) – wszystkie poza technicznymi
POZYCJA_BLOKADA = frozenset({
	"name", "product_id", "quantity", "price_unit", "discount", "product_uom_id", "tax_ids", "sequence",
	"display_type", "currency_id", "is_downpayment", "collapse_composition", "collapse_prices",
	"deductible_percentage",
})
POZYCJA_TECHNICZNE = frozenset({"ksef_line_no", "ksef_nr_wiersza_fa"})
POZYCJA_ZAKUP_DOZWOLONE = frozenset({"product_id", "deductible_percentage"})


def _pole_zapisywalne(pole):
	return bool(pole.store and not pole.readonly)


def _pole_blokowane_modul(pole):
	"""Pole zdefiniowane w account albo w tym module (pola innych modułów - bez blokady)."""
	moduly = set(getattr(pole, "_modules", None) or ()) or {getattr(pole, "_module", None)}
	return bool(moduly & {"account", MODUL})


class AccountMove(models.Model):
	_inherit = "account.move"

	ksef_blokada_edycji = fields.Boolean(
		string="Dane faktury zablokowane", compute="_compute_ksef_blokada_edycji",
		help="Faktura zatwierdzona – dane faktury tylko do odczytu; zmiana: przed wysłaniem do KSeF „Przywróć do "
			"projektu”, po wysłaniu – faktura korygująca.",
	)
	ksef_po_wysylce = fields.Boolean(string="Faktura w KSeF", compute="_compute_ksef_blokada_edycji")

	@api.depends("state", "move_type", "ksef_number", "ksef_issue_mode", "company_id")
	def _compute_ksef_blokada_edycji(self):
		for move in self:
			move.ksef_blokada_edycji = move._ksef_blokada()
			move.ksef_po_wysylce = move._ksef_po_wysylce()

	# ------------------------------------------------------------------
	# Reguły
	# ------------------------------------------------------------------
	def _ksef_blokada(self):
		"""Dane faktury zablokowane: zatwierdzona faktura wystawiana przez firmę z PL (sprzedaż, VAT RR)
		albo zakupu z numerem KSeF."""
		self.ensure_one()
		if self.state != "posted":
			return False
		if self._ksef_wystawiana():
			return self.company_id.account_fiscal_country_id.code == "PL"
		if self.move_type in ZAKUP:
			return bool(self.ksef_number)
		return False

	def _ksef_po_wysylce(self):
		"""Faktura wystawiana przez firmę w KSeF (numer), wystawiona offline albo w trakcie wysyłki – tylko korekta."""
		self.ensure_one()
		if not self._ksef_wystawiana():
			return False
		return bool(self.ksef_number) or self.ksef_issue_mode == "offline" \
			or self.ksef_process_state in W_TRAKCIE_WYSYLKI

	@api.model
	def _ksef_pola_blokady(self):
		"""Pola nagłówka zablokowane po zatwierdzeniu: zapisywalne pola account i modułu spoza DOZWOLONE."""
		return frozenset(
			nazwa for nazwa, pole in self._fields.items()
			if nazwa not in DOZWOLONE and _pole_zapisywalne(pole) and _pole_blokowane_modul(pole)
		) | (ZAWSZE_BLOKOWANE & set(self._fields))

	def _ksef_komunikat_blokady(self, pola, rekord=None):
		"""Komunikat blokady; etykiety pól z rekordu (domyślnie faktura, dla pozycji - pozycja)."""
		self.ensure_one()
		rekord = rekord if rekord is not None else self
		etykiety = ", ".join(sorted(rekord._fields[p]._description_string(self.env) for p in pola))
		if self.move_type in ZAKUP and not self._ksef_wystawiana():
			return _("Faktura zakupu %(f)s z KSeF (nr %(nr)s) jest zatwierdzona – dane z faktury nie mogą się "
				"zmienić: %(pola)s. Dekretacja (konta, analityka) pozostaje edytowalna.",
				f=self.name, nr=self.ksef_number, pola=etykiety)
		if self._ksef_po_wysylce():
			return _("Faktura %(f)s jest w KSeF – nie można zmienić: %(pola)s. Zmiana tylko fakturą korygującą "
				"(Korekta KSeF).", f=self.name, pola=etykiety)
		return _("Faktura %(f)s jest zatwierdzona – nie można zmienić: %(pola)s. Przed wysłaniem do KSeF: "
			"Przywróć do projektu, popraw i zatwierdź ponownie.", f=self.name, pola=etykiety)

	def _ksef_komunikat_po_wysylce(self):
		self.ensure_one()
		if self.ksef_number:
			return _("Faktura %(f)s jest w KSeF (nr %(nr)s) – nie można jej przywrócić do projektu ani anulować. "
				"Zmiana tylko fakturą korygującą (Korekta KSeF).", f=self.name, nr=self.ksef_number)
		if self.ksef_issue_mode == "offline":
			return _("Faktura %s została wystawiona w trybie offline – nie można jej przywrócić do projektu ani "
				"anulować. Zmiana tylko fakturą korygującą (Korekta KSeF).") % self.name
		return _("Faktura %s jest w trakcie wysyłki do KSeF – poczekaj na wynik wysyłki.") % self.name

	def _ksef_zmienione(self, vals, nazwy):
		self.ensure_one()
		return [n for n in nazwy if n in vals and self._field_will_change(self, vals, n)]

	def _ksef_sprawdz_blokade(self, vals):
		if self.env.context.get(BEZ_BLOKADY) or ("state" in vals and vals["state"] != "posted"):
			return
		blokowane = self._ksef_pola_blokady() & set(vals)
		for move in self:
			if not move._ksef_blokada():
				continue
			pola = move._ksef_zmienione(vals, blokowane - (DOZWOLONE_ZAKUP if move.move_type in ZAKUP else set()))
			if "ksef_number" in vals and move.ksef_number and (vals["ksef_number"] or False) != move.ksef_number:
				pola.append("ksef_number")
			if pola:
				raise UserError(move._ksef_komunikat_blokady(pola))

	def _ksef_wymagaj_edycji(self, pole):
		"""Zmiana danych powiązanych (np. wierszy Podmiot3) – tylko na fakturze niezablokowanej."""
		if self.env.context.get(BEZ_BLOKADY):
			return
		for move in self:
			if move._ksef_blokada():
				raise UserError(move._ksef_komunikat_blokady([pole]))

	# ------------------------------------------------------------------
	# ORM i przyciski
	# ------------------------------------------------------------------
	def write(self, vals):
		if vals:
			self._ksef_sprawdz_blokade(vals)
		return super().write(vals)

	def _compute_show_reset_to_draft_button(self):
		super()._compute_show_reset_to_draft_button()
		for move in self:
			if move.show_reset_to_draft_button and move._ksef_po_wysylce():
				move.show_reset_to_draft_button = False

	def button_draft(self):
		if not self.env.context.get(BEZ_BLOKADY):
			for move in self:
				if move._ksef_po_wysylce():
					raise UserError(move._ksef_komunikat_po_wysylce())
		do_historii = self.filtered(lambda m: m._ksef_wystawiana() and m._ksef_blokada())
		res = super().button_draft()
		for move in do_historii:
			move.message_post(body=_("Faktura przywrócona do projektu przed wysłaniem do KSeF – dane faktury można "
				"zmienić; po ponownym zatwierdzeniu znów są zablokowane."))
		return res

	@api.model
	def _get_view(self, view_id=None, view_type="form", **options):
		"""Formularz: pola zablokowane po zatwierdzeniu – tylko do odczytu (ten sam zbiór co w write)."""
		arch, view = super()._get_view(view_id, view_type, **options)
		if view_type != "form":
			return arch, view
		blokowane = self._ksef_pola_blokady()
		wezly = arch.xpath("//field[not(ancestor::field)]")
		if not wezly:
			return arch, view
		for wezel in wezly:
			nazwa = wezel.get("name")
			if nazwa not in blokowane:
				continue
			warunek = "ksef_blokada_edycji"
			if nazwa in DOZWOLONE_ZAKUP:
				warunek = "(ksef_blokada_edycji and move_type in ('out_invoice', 'out_refund'))"
			dotychczas = (wezel.get("readonly") or "").strip()
			if dotychczas in ("1", "True", "true"):
				continue
			if dotychczas and dotychczas not in ("0", "False", "false"):
				warunek = "(%s) or %s" % (dotychczas, warunek)
			wezel.set("readonly", warunek)
		if not arch.xpath("//field[@name='ksef_blokada_edycji'][not(ancestor::field)]"):
			rodzic = wezly[0].getparent()
			for pole in ("ksef_blokada_edycji", "ksef_po_wysylce"):
				nowy = arch.makeelement("field", {"name": pole, "invisible": "1"})
				rodzic.append(nowy)
		return arch, view


class AccountMoveLine(models.Model):
	_inherit = "account.move.line"

	@api.model
	def _ksef_pola_blokady_pozycji(self, zakup=False):
		pola = set(POZYCJA_BLOKADA)
		for nazwa, pole in self._fields.items():
			if nazwa.startswith("ksef_") and nazwa not in POZYCJA_TECHNICZNE and _pole_zapisywalne(pole) \
					and _pole_blokowane_modul(pole):
				pola.add(nazwa)
		if zakup:
			pola -= POZYCJA_ZAKUP_DOZWOLONE
		return pola & set(self._fields)

	def write(self, vals):
		if vals and not self.env.context.get(BEZ_BLOKADY):
			Move = self.env["account.move"]
			for line in self:
				move = line.move_id
				if line.display_type not in POZYCJE or not move._ksef_blokada():
					continue
				zakup = move.move_type in ZAKUP and not move._ksef_wystawiana()
				pola = self._ksef_pola_blokady_pozycji(zakup=zakup) & set(vals)
				zmienione = [p for p in pola if Move._field_will_change(line, vals, p)]
				if zmienione:
					raise UserError(_("Pozycja „%(poz)s”: %(komunikat)s",
						poz=line.name or line.product_id.display_name or "",
						komunikat=move._ksef_komunikat_blokady(zmienione, line)))
		return super().write(vals)


class AccountMoveKsefPodmiot3(models.Model):
	_inherit = "account.move.ksef.podmiot3"

	@api.model_create_multi
	def create(self, vals_list):
		ids = {v.get("move_id") for v in vals_list if v.get("move_id")}
		self.env["account.move"].browse(list(ids))._ksef_wymagaj_edycji("ksef_podmiot3_ids")
		return super().create(vals_list)

	def write(self, vals):
		self.move_id._ksef_wymagaj_edycji("ksef_podmiot3_ids")
		if vals.get("move_id"):
			self.env["account.move"].browse(vals["move_id"])._ksef_wymagaj_edycji("ksef_podmiot3_ids")
		return super().write(vals)

	def unlink(self):
		self.move_id._ksef_wymagaj_edycji("ksef_podmiot3_ids")
		return super().unlink()
