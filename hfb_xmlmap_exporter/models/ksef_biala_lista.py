# -*- coding: utf-8 -*-
#################################################################################
# Copyright (C) 2026 Hadron for Business sp. z o.o.
# License AGPLv3 - see LICENSE file for details
#################################################################################
# UWAGA / NOTICE: Znaki towarowe i koncepcje - patrz NOTICE
#################################################################################
"""
Biała lista VAT (Wykaz podatników VAT, API MF) i ostrzeżenia MPP (2.62).

- ksef.biala.lista: rejestr sprawdzeń (NIP + rachunek na dzień) z identyfikatorem zapytania MF
  (requestId) - dowód sprawdzenia; użytkownicy tylko czytają, zapis wyłącznie przez moduł.
- Sprawdzenie: przycisk na fakturze albo automatycznie (przełączniki per firma: sprzedaż - przy
  zatwierdzeniu, własny rachunek firmy; zakupy - przy imporcie z KSeF i przy zatwierdzeniu,
  rachunek dostawcy). Błąd sieci / MF nie blokuje importu ani zatwierdzenia.
- Ostrzeżenia (bez blokad) na fakturze i w oknie płatności: kwota brutto >= próg białej listy
  bez pozytywnego sprawdzenia; kwota >= próg MPP, pozycje z zał. 15, brak P_18A = 1.

API (https://wl-api.mf.gov.pl, „API Rejestr WL” 1.6.2): GET /api/check/nip/{nip}/bank-account/{rachunek}?date=RRRR-MM-DD;
200 -> {"result": {"accountAssigned": "TAK"|"NIE", "requestDateTime", "requestId"}},
400 -> {"code": "WL-1xx", "message": ...}.
Faktura bez rachunku (2.64): GET /api/search/nip/{nip}?date= -> {"result": {"subject": {"statusVat":
"Czynny"|"Zwolniony"|"Niezarejestrowany", ...} | null, "requestDateTime", "requestId"}} - status VAT podmiotu.
"""
import logging
import re

import requests

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

WL_API_URL = "https://wl-api.mf.gov.pl"
WL_API_TIMEOUT = 15
STANY = [
	("brak", "Nie sprawdzono"),
	("correct", "Rachunek na białej liście"),
	("incorrect", "Rachunku nie ma na białej liście"),
	("error", "Błąd sprawdzenia"),
]
RODZAJE_SPRZEDAZ = ("out_invoice", "out_refund")
RODZAJE_ZAKUP = ("in_invoice", "in_refund")


def normalizuj_nip(nip):
	"""NIP bez separatorów i prefiksu PL; numer z prefiksem innego kraju zachowuje litery (#45) - to nie polski NIP."""
	nip = re.sub(r"[^0-9A-Z]", "", (nip or "").upper())
	return nip[2:] if nip.startswith("PL") else nip


def normalizuj_rachunek(rachunek):
	"""Numer rachunku: bez spacji i myślników, bez prefiksu PL; polski NRB ma 26 cyfr."""
	rachunek = re.sub(r"[\s-]", "", (rachunek or "")).upper()
	if rachunek.startswith("PL"):
		rachunek = rachunek[2:]
	return rachunek


def pole_numeru_rachunku(env):
	"""Odoo 20: res.partner.bank.account_number; Odoo 18/19: acc_number."""
	return "account_number" if "account_number" in env["res.partner.bank"]._fields else "acc_number"


class KsefBialaLista(models.Model):
	_name = "ksef.biala.lista"
	_description = "Sprawdzenie na białej liście VAT"
	_order = "create_date desc, id desc"
	_rec_name = "request_id"

	move_id = fields.Many2one("account.move", string="Faktura", index=True, ondelete="cascade", readonly=True)
	company_id = fields.Many2one("res.company", string="Firma", readonly=True, default=lambda self: self.env.company)
	data_sprawdzenia = fields.Date("Dzień, na który sprawdzono", readonly=True)
	nip = fields.Char("NIP", readonly=True)
	rachunek = fields.Char("Rachunek", readonly=True, help="Puste - sprawdzono sam NIP (status VAT), faktura bez rachunku.")
	status_vat = fields.Char("Status VAT (MF)", readonly=True)
	status = fields.Selection(STANY[1:], string="Wynik", readonly=True, index=True)
	konto_przypisane = fields.Char("Odpowiedź MF (TAK/NIE)", readonly=True)
	request_id = fields.Char("Identyfikator zapytania MF", readonly=True,
		help="requestId z odpowiedzi MF - potwierdza wykonanie zapytania (dowód sprawdzenia).")
	czas_odpowiedzi = fields.Char("Czas odpowiedzi MF", readonly=True)
	komunikat = fields.Char("Komunikat", readonly=True)
	odpowiedz = fields.Text("Pełna odpowiedź MF", readonly=True)

	@api.model
	def _ksef_zapytanie_mf(self, nip, rachunek, dzien):
		"""Zapytanie do API MF. Zwraca słownik wartości rekordu (bez move_id). Bez wyjątków - błąd = status error."""
		wynik = {"data_sprawdzenia": dzien, "nip": nip, "rachunek": rachunek}
		if not re.fullmatch(r"[0-9]{10}", nip):
			return dict(wynik, status="error", komunikat=_("Niepoprawny NIP (%s) - sprawdzenie niemożliwe.") % (nip or "brak"))
		if not rachunek:
			return self._ksef_zapytanie_mf_nip(nip, dzien, wynik)
		if not re.fullmatch(r"\d{26}", rachunek or ""):
			return dict(wynik, status="error",
				komunikat=_("Rachunek %s nie jest polskim numerem NRB (26 cyfr) - sprawdzenie niemożliwe.") % (rachunek or "brak"))
		url = "%s/api/check/nip/%s/bank-account/%s" % (WL_API_URL, nip, rachunek)
		try:
			odp = requests.get(url, params={"date": fields.Date.to_string(dzien)},
				headers={"Accept": "application/json"}, timeout=WL_API_TIMEOUT)
		except requests.RequestException as e:
			_logger.warning("Biała lista VAT: brak połączenia z API MF: %s", e)
			return dict(wynik, status="error", komunikat=_("Brak połączenia z API MF: %s") % e)
		wynik["odpowiedz"] = (odp.text or "")[:4000]
		try:
			dane = odp.json()
		except ValueError:
			dane = {}
		if odp.status_code == 200 and isinstance(dane.get("result"), dict):
			res = dane["result"]
			przypisane = (res.get("accountAssigned") or "").upper()
			return dict(wynik,
				status="correct" if przypisane == "TAK" else "incorrect",
				konto_przypisane=przypisane,
				request_id=res.get("requestId"),
				czas_odpowiedzi=res.get("requestDateTime"),
				komunikat=_("Rachunek przypisany do czynnego podatnika VAT.") if przypisane == "TAK"
					else _("Rachunek nie jest przypisany do tego podatnika na dzień %s.") % dzien)
		komunikat = dane.get("message") if isinstance(dane, dict) else None
		kod = dane.get("code") if isinstance(dane, dict) else None
		return dict(wynik, status="error",
			komunikat=_("API MF: HTTP %s%s%s") % (odp.status_code, " %s" % kod if kod else "", " - %s" % komunikat if komunikat else ""))


	@api.model
	def _ksef_zapytanie_mf_nip(self, nip, dzien, wynik):
		"""Sam NIP (faktura bez rachunku): status VAT podmiotu na dzień - czynny = correct."""
		url = "%s/api/search/nip/%s" % (WL_API_URL, nip)
		try:
			odp = requests.get(url, params={"date": fields.Date.to_string(dzien)},
				headers={"Accept": "application/json"}, timeout=WL_API_TIMEOUT)
		except requests.RequestException as e:
			_logger.warning("Biała lista VAT: brak połączenia z API MF: %s", e)
			return dict(wynik, status="error", komunikat=_("Brak połączenia z API MF: %s") % e)
		wynik["odpowiedz"] = (odp.text or "")[:4000]
		try:
			dane = odp.json()
		except ValueError:
			dane = {}
		if odp.status_code == 200 and isinstance(dane.get("result"), dict):
			res = dane["result"]
			podmiot = res.get("subject") or {}
			status_vat = podmiot.get("statusVat") or _("brak w wykazie")
			czynny = status_vat == "Czynny"
			return dict(wynik,
				status="correct" if czynny else "incorrect",
				status_vat=status_vat,
				request_id=res.get("requestId"),
				czas_odpowiedzi=res.get("requestDateTime"),
				komunikat=_("Sprawdzono sam NIP (faktura bez rachunku): podatnik VAT %s.") % status_vat if podmiot
					else _("Sprawdzono sam NIP (faktura bez rachunku): podmiotu nie ma w wykazie podatników VAT na dzień %s.") % dzien)
		komunikat = dane.get("message") if isinstance(dane, dict) else None
		kod = dane.get("code") if isinstance(dane, dict) else None
		return dict(wynik, status="error",
			komunikat=_("API MF: HTTP %s%s%s") % (odp.status_code, " %s" % kod if kod else "", " - %s" % komunikat if komunikat else ""))


class ProductTemplateZal15(models.Model):
	_inherit = "product.template"

	ksef_zal_15 = fields.Boolean(
		string="Zał. 15 (MPP)",
		help="Towar lub usługa z załącznika nr 15 do ustawy o VAT. Faktura z takim produktem powyżej progu MPP "
			 "dostaje ostrzeżenie z sugestią oznaczenia pozycji i włączenia MPP (P_18A).")


class AccountMoveBialaLista(models.Model):
	_inherit = "account.move"

	ksef_bl_ids = fields.One2many("ksef.biala.lista", "move_id", string="Sprawdzenia na białej liście", readonly=True)
	ksef_bl_stan = fields.Selection(STANY, string="Biała lista VAT", compute="_compute_ksef_bl_stan", store=True,
		help="Wynik ostatniego sprawdzenia bieżącego NIP i rachunku z faktury na białej liście VAT.")
	ksef_mpp_zal15 = fields.Boolean("Pozycje z zał. 15", compute="_compute_ksef_mpp_zal15", store=True)
	ksef_bl_ostrzezenie = fields.Text("Ostrzeżenie: biała lista", compute="_compute_ksef_ostrzezenia")
	ksef_mpp_ostrzezenie = fields.Text("Ostrzeżenie: MPP", compute="_compute_ksef_ostrzezenia")

	# ------------------------------------------------------------------
	# Dane do sprawdzenia
	# ------------------------------------------------------------------
	def _ksef_bl_dane(self):
		"""(nip, rachunek) do sprawdzenia: sprzedaż - firma i jej rachunek, zakup - dostawca i jego rachunek."""
		self.ensure_one()
		pole = pole_numeru_rachunku(self.env)
		rachunek = normalizuj_rachunek(self.partner_bank_id[pole] if self.partner_bank_id else "")
		if self.move_type in RODZAJE_SPRZEDAZ:
			nip = self.company_id.vat
		else:
			nip = self.commercial_partner_id.vat
		return normalizuj_nip(nip), rachunek

	@api.depends("ksef_bl_ids.status", "partner_bank_id", "partner_id", "company_id", "move_type")
	def _compute_ksef_bl_stan(self):
		for move in self:
			stan = "brak"
			if move.move_type in RODZAJE_SPRZEDAZ + RODZAJE_ZAKUP and move.ksef_bl_ids:
				nip, rachunek = move._ksef_bl_dane()
				for spr in move.ksef_bl_ids.sorted(lambda s: s.id, reverse=True):
					if spr.nip == nip and spr.rachunek == rachunek:
						stan = spr.status
						break
			move.ksef_bl_stan = stan

	@api.depends("invoice_line_ids.ksef_p_12_zal_15", "invoice_line_ids.product_id.ksef_zal_15")
	def _compute_ksef_mpp_zal15(self):
		for move in self:
			move.ksef_mpp_zal15 = any(l.ksef_p_12_zal_15 or l.product_id.ksef_zal_15 for l in move.invoice_line_ids)

	def _ksef_pozycje_zal15_nieoznaczone(self):
		"""Pozycje z produktem z zał. 15 bez znacznika „Zał. 15 (MPP)” na pozycji."""
		self.ensure_one()
		return self.invoice_line_ids.filtered(lambda l: l.product_id.ksef_zal_15 and not l.ksef_p_12_zal_15)

	@api.depends("ksef_bl_stan", "ksef_mpp_zal15", "ksef_p18a", "amount_total_signed", "move_type", "partner_bank_id",
		"invoice_line_ids.ksef_p_12_zal_15",
		"company_id.ksef_bl_prog", "company_id.ksef_mpp_prog")
	def _compute_ksef_ostrzezenia(self):
		for move in self:
			bl = mpp = False
			kwota = abs(move.amount_total_signed)
			firma = move.company_id
			if move.move_type in ("out_invoice", "in_invoice") and move.state != "cancel":
				if firma.ksef_bl_prog and kwota >= firma.ksef_bl_prog and not move.partner_bank_id:
					bl = _("Kwota faktury (%(kwota).2f %(waluta)s) przekracza próg %(prog).2f, a faktura nie ma rachunku "
						"bankowego – nie da się potwierdzić rachunku na białej liście VAT. Wybierz rachunek na fakturze "
						"(sprzedaż: rachunek firmy, zakup: rachunek dostawcy) i użyj „Sprawdź na białej liście”.",
						kwota=kwota, waluta=firma.currency_id.name, prog=firma.ksef_bl_prog)
				elif firma.ksef_bl_prog and kwota >= firma.ksef_bl_prog and move.ksef_bl_stan != "correct":
					bl = _("Kwota faktury (%(kwota).2f %(waluta)s) przekracza próg %(prog).2f, a rachunek z faktury "
						"nie ma pozytywnego sprawdzenia na białej liście VAT (%(stan)s). Użyj „Sprawdź na białej liście”; "
						"przy wyniku negatywnym sprawdź rachunek z kontrahentem przed płatnością.",
						kwota=kwota, waluta=firma.currency_id.name, prog=firma.ksef_bl_prog,
						stan=dict(STANY)[move.ksef_bl_stan or "brak"])
				if firma.ksef_mpp_prog and kwota >= firma.ksef_mpp_prog and move.ksef_mpp_zal15 and move.ksef_p18a != "1":
					mpp = _("Faktura zawiera pozycje z zał. 15, kwota (%(kwota).2f %(waluta)s) przekracza próg MPP "
						"%(prog).2f, a nie ma oznaczenia „Mechanizm podzielonej płatności” (P_18A = 1).",
						kwota=kwota, waluta=firma.currency_id.name, prog=firma.ksef_mpp_prog)
					if move.move_type == "out_invoice":
						mpp += " " + _("Ustaw „Mechanizm podzielonej płatności (MPP)” = 1 – TAK na zakładce KSeF faktury.")
					else:
						mpp += " " + _("Zapłać fakturę w mechanizmie podzielonej płatności (komunikat przelewu VAT).")
					nieoznaczone = move._ksef_pozycje_zal15_nieoznaczone()
					if nieoznaczone:
						mpp += " " + _("Zaznacz „Zał. 15 (MPP)” na pozycjach: %s.") % ", ".join(
							nieoznaczone.mapped(lambda l: l.product_id.display_name or l.name or "-"))
			move.ksef_bl_ostrzezenie = bl
			move.ksef_mpp_ostrzezenie = mpp

	# ------------------------------------------------------------------
	# Sprawdzenie
	# ------------------------------------------------------------------
	def _ksef_bl_sprawdz(self, cicho=False):
		"""Sprawdza NIP i rachunek z każdej faktury; zapis w rejestrze + wpis w historii faktury.
		cicho=True (tryb automatyczny): bez wyjątków przy braku danych."""
		rejestr = self.env["ksef.biala.lista"].sudo()
		dzisiaj = fields.Date.context_today(self)
		utworzone = rejestr
		for move in self:
			if move.move_type not in RODZAJE_SPRZEDAZ + RODZAJE_ZAKUP:
				continue
			nip, rachunek = move._ksef_bl_dane()
			dzien = min(move.invoice_date or dzisiaj, dzisiaj)
			wartosci = rejestr._ksef_zapytanie_mf(nip, rachunek, dzien)
			wartosci.update(move_id=move.id, company_id=move.company_id.id)
			spr = rejestr.create(wartosci)
			utworzone |= spr
			move.message_post(body=Markup("🏦 <b>%s</b>: %s<br/>%s") % (
				_("Biała lista VAT"), escape(dict(STANY)[spr.status]),
				escape("NIP %s, rachunek %s, na dzień %s%s – %s" % (
					spr.nip or "-", spr.rachunek or "-", spr.data_sprawdzenia,
					", requestId %s" % spr.request_id if spr.request_id else "", spr.komunikat or "")),
			))
		return utworzone

	def action_ksef_bl_sprawdz(self):
		utworzone = self._ksef_bl_sprawdz()
		stany = set(utworzone.mapped("status"))
		typ = "success" if stany == {"correct"} else ("danger" if "incorrect" in stany else "warning")
		return {
			"type": "ir.actions.client",
			"tag": "display_notification",
			"params": {
				"title": _("Biała lista VAT"),
				"message": "; ".join("%s: %s" % (s.move_id.display_name, dict(STANY)[s.status]) for s in utworzone)
					or _("Brak faktur do sprawdzenia."),
				"type": typ,
				"sticky": typ != "success",
				"next": {"type": "ir.actions.client", "tag": "soft_reload"},
			},
		}

	def _ksef_bl_auto(self):
		"""Tryb automatyczny wg przełączników firmy; pomija faktury już sprawdzone dla bieżących danych."""
		for move in self:
			firma = move.company_id
			wlaczone = (move.move_type in RODZAJE_SPRZEDAZ and firma.ksef_bl_auto_sprzedaz) or \
				(move.move_type in RODZAJE_ZAKUP and firma.ksef_bl_auto_zakup)
			if not wlaczone or move.ksef_bl_stan != "brak":
				continue
			try:
				move._ksef_bl_sprawdz(cicho=True)
			except Exception as e:  # sprawdzenie nie może zablokować zatwierdzenia ani importu
				_logger.warning("Biała lista VAT: automatyczne sprawdzenie %s nieudane: %s", move.display_name, e)

	def _post(self, soft=True):
		posted = super()._post(soft=soft)
		posted._ksef_bl_auto()
		return posted

	# ------------------------------------------------------------------
	# Import z KSeF: rachunek sprzedawcy (Platnosc/RachunekBankowy/NrRB)
	# ------------------------------------------------------------------
	def _ksef_bl_po_imporcie(self, xml_root):
		"""Przypisuje rachunek dostawcy z XML (pierwszy Platnosc/RachunekBankowy/NrRB - nie rachunek faktora),
		zakłada go u dostawcy, gdy brak; potem sprawdzenie automatyczne. Zwraca linie do historii faktury."""
		self.ensure_one()
		wiersze = []
		numery = xml_root.xpath("//*[local-name()='Platnosc']/*[local-name()='RachunekBankowy']/*[local-name()='NrRB']/text()")
		if not numery or not self.commercial_partner_id:
			return wiersze
		numer = normalizuj_rachunek(numery[0])
		if not numer:
			return wiersze
		pole = pole_numeru_rachunku(self.env)
		Bank = self.env["res.partner.bank"].sudo()
		rachunek = Bank.search([("partner_id", "=", self.commercial_partner_id.id)]).filtered(
			lambda b: normalizuj_rachunek(b[pole]) == numer)[:1]
		if not rachunek:
			rachunek = Bank.create({"partner_id": self.commercial_partner_id.id, pole: numer})
			wiersze.append("🏦 Dodano rachunek dostawcy z faktury KSeF: %s" % numer)
		if self.partner_bank_id != rachunek:
			self.partner_bank_id = rachunek
		if len(numery) > 1:
			wiersze.append("🏦 Faktura zawiera %d rachunki - przypisano pierwszy: %s" % (len(numery), numer))
		self._ksef_bl_auto()
		return wiersze


class AccountPaymentRegisterBialaLista(models.TransientModel):
	_inherit = "account.payment.register"

	ksef_ostrzezenia = fields.Text("Ostrzeżenia KSeF", compute="_compute_ksef_ostrzezenia")

	@api.depends("line_ids")
	def _compute_ksef_ostrzezenia(self):
		for wizard in self:
			teksty = []
			for move in wizard.line_ids.move_id.filtered(lambda m: m.move_type == "in_invoice"):
				if move.ksef_bl_ostrzezenie:
					teksty.append("%s: %s" % (move.display_name, move.ksef_bl_ostrzezenie))
				if move.ksef_mpp_ostrzezenie:
					teksty.append(_("%s: %s Sprawdź, czy płatność powinna być w mechanizmie podzielonej płatności.")
						% (move.display_name, move.ksef_mpp_ostrzezenie))
			wizard.ksef_ostrzezenia = "\n".join(teksty) or False
