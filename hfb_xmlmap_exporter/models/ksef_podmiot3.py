# -*- coding: utf-8 -*-
#################################################################################
# Copyright (C) 2026 Hadron for Business sp. z o.o.
# License AGPLv3 - see LICENSE file for details
#################################################################################
# UWAGA / NOTICE: Znaki towarowe i koncepcje - patrz NOTICE
#################################################################################
"""
Podmiot3 – podmioty trzecie na fakturze FA(3), do 100 wierszy (#35).

- account.move.ksef.podmiot3: wiersz Podmiot3 (partner, rola albo rola inna z opisem, udział, nr klienta,
  ID nabywcy, linia adresu).
- account.move: ksef_podmiot3_ids; dotychczasowe pola ksef_podmiot3_partner_id / _role / _address_line
  wyliczane z pierwszego wiersza (zgodność z szablonami mapującymi jeden Podmiot3), zapis tworzy
  lub zmienia pierwszy wiersz.
"""
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

PODMIOT3_MAX = 100

ROLE_PODMIOTU3 = [
	('1', '1 - Faktor'),
	('2', '2 - Odbiorca (jednostka wewnętrzna)'),
	('3', '3 - Podmiot pierwotny'),
	('4', '4 - Dodatkowy nabywca'),
	('5', '5 - Wystawca faktury'),
	('6', '6 - Dokonujący płatności'),
	('7', '7 - JST wystawca'),
	('8', '8 - JST odbiorca'),
	('9', '9 - Członek grupy VAT wystawca'),
	('10', '10 - Członek grupy VAT odbiorca'),
	('11', '11 - Pracownik'),
]
ROLA_INNA = 'inna'


def linia_adresu(partner):
	"""Linia adresu Podmiot3 z partnera: ulica, ulica 2, kod i miasto."""
	if not partner:
		return False
	czesci = filter(None, [partner.street, partner.street2, f"{partner.zip or ''} {partner.city or ''}".strip()])
	return ", ".join(czesci) or False


class AccountMoveKsefPodmiot3(models.Model):
	_name = "account.move.ksef.podmiot3"
	_description = "Podmiot3 faktury KSeF (podmiot trzeci)"
	_order = "sequence, id"

	move_id = fields.Many2one("account.move", string="Faktura", required=True, ondelete="cascade", index=True)
	company_id = fields.Many2one(related="move_id.company_id", store=True)
	sequence = fields.Integer(string="Kolejność", default=10)
	partner_id = fields.Many2one(
		"res.partner", string="Podmiot", required=True,
		help="Podmiot trzeci (Podmiot3) – dane identyfikacyjne i adres z partnera.",
	)
	role = fields.Selection(
		ROLE_PODMIOTU3 + [(ROLA_INNA, 'Inny podmiot (rola inna)')],
		string="Rola", required=True, default='2',
		help="Rola Podmiot3 (FA(3): Rola 1–11) albo inny podmiot z opisem roli (RolaInna + OpisRoli).",
	)
	role_description = fields.Char(string="Opis roli", help="OpisRoli – wymagany dla roli innej.")
	share = fields.Float(
		string="Udział (%)", digits=(9, 6),
		help="Udzial – procentowy udział dodatkowego nabywcy (rola 4). Reszta do 100% to udział nabywcy z Podmiot2.",
	)
	customer_number = fields.Char(string="Nr klienta", help="NrKlienta – numer klienta podmiotu w umowie lub zamówieniu.")
	buyer_id = fields.Char(
		string="ID nabywcy", size=32,
		help="IDNabywcy – klucz powiązania danych nabywcy na fakturach korygujących.",
	)
	address_line = fields.Char(
		string="Linia adresu", compute="_compute_address_line", store=True, readonly=False,
		help="Adres podmiotu – domyślnie z partnera.",
	)

	@api.depends("partner_id")
	def _compute_address_line(self):
		for wiersz in self:
			wiersz.address_line = linia_adresu(wiersz.partner_id)

	@api.constrains("role", "role_description")
	def _check_role_description(self):
		for wiersz in self:
			if wiersz.role == ROLA_INNA and not (wiersz.role_description or "").strip():
				raise ValidationError(_("Podmiot3 %s: dla roli innej podaj opis roli.") % wiersz.partner_id.display_name)

	@api.constrains("share")
	def _check_share(self):
		for wiersz in self:
			if not 0 <= wiersz.share <= 100:
				raise ValidationError(_("Podmiot3 %s: udział musi mieścić się w przedziale 0–100%%.") % wiersz.partner_id.display_name)


class AccountMove(models.Model):
	_inherit = "account.move"

	ksef_podmiot3_ids = fields.One2many(
		"account.move.ksef.podmiot3", "move_id", string="Podmioty trzecie (Podmiot3)", copy=False,
		help="Podmiot3 w FA(3) – podmioty trzecie inne niż sprzedawca i nabywca, najwyżej 100.",
	)

	@api.constrains("ksef_podmiot3_ids")
	def _check_ksef_podmiot3(self):
		for move in self:
			wiersze = move.ksef_podmiot3_ids
			if len(wiersze) > PODMIOT3_MAX:
				raise ValidationError(_("Faktura może mieć najwyżej %s podmiotów trzecich (Podmiot3).") % PODMIOT3_MAX)
			if sum(wiersze.mapped("share")) > 100:
				raise ValidationError(_("Suma udziałów podmiotów trzecich (Podmiot3) przekracza 100%."))
