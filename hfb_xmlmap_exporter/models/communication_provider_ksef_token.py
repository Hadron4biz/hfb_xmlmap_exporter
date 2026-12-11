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
"""Uprawnienia tokenu KSeF – zaślepka (2.57).

Pola zapisują, jakie uprawnienia ma token KSeF podany w konfiguracji. Na razie nie są nigdzie sprawdzane;
posłużą przy implementacji tokenów: kontrola przed operacją i lista `permissions` przy generowaniu tokenu.

Źródło: ksef-docs `open-api.json` – `TokenPermissionType` / `GenerateTokenRequest.permissions`
(nazwy wyświetlane z `TokenPermissionRev2`).
"""
from odoo import fields, models

# pole konfiguracji -> kod uprawnienia KSeF (TokenPermissionType)
KSEF_TOKEN_UPRAWNIENIA = {
	"ksef_token_invoice_write": "InvoiceWrite",
	"ksef_token_invoice_read": "InvoiceRead",
	"ksef_token_credentials_read": "CredentialsRead",
	"ksef_token_credentials_manage": "CredentialsManage",
	"ksef_token_subunit_manage": "SubunitManage",
	"ksef_token_introspection": "Introspection",
}


class CommunicationProviderKsefToken(models.Model):
	_inherit = "communication.provider.ksef"

	ksef_token_invoice_write = fields.Boolean(string="Wystawianie faktur")
	ksef_token_invoice_read = fields.Boolean(string="Przeglądanie faktur")
	ksef_token_credentials_read = fields.Boolean(string="Przeglądanie uprawnień")
	ksef_token_credentials_manage = fields.Boolean(string="Zarządzanie uprawnieniami")
	ksef_token_subunit_manage = fields.Boolean(string="Zarządzanie jednostkami podrzędnymi")
	ksef_token_introspection = fields.Boolean(string="Przeglądanie historii sesji (generowanie UPO)")

	def _ksef_token_uprawnienia(self):
		"""Kody uprawnień KSeF zaznaczone dla tokenu (kolejność jak w KSEF_TOKEN_UPRAWNIENIA)."""
		self.ensure_one()
		return [kod for pole, kod in KSEF_TOKEN_UPRAWNIENIA.items() if self[pole]]

#EoF
