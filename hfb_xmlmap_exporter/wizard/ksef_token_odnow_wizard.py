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
"""Okno „Odnów token” (#30, etap B): ważność nowego tokenu KSeF i opis; generowanie w KSeF po zatwierdzeniu."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.communication_provider_ksef_token import DNI_TOKENU, MAKS_DNI_TOKENU


class KsefTokenOdnowWizard(models.TransientModel):
	_name = "ksef.token.odnow.wizard"
	_description = "Odnowienie tokenu KSeF"

	konfiguracja_id = fields.Many2one("communication.provider.ksef", string="Konfiguracja KSeF", required=True,
		ondelete="cascade")
	dni = fields.Integer(string="Ważność nowego tokenu (dni)", default=DNI_TOKENU, required=True,
		help="Od 1 do 365 dni od dziś (KSeF: validTo najpóźniej 365 dni po rozpoczęciu ważności).")
	opis = fields.Char(string="Opis tokenu w KSeF", required=True,
		default=lambda self: _("Odoo – odnowienie %s") % fields.Date.to_string(fields.Date.context_today(self)))

	@api.constrains("dni")
	def _check_dni(self):
		for rec in self:
			if not 1 <= rec.dni <= MAKS_DNI_TOKENU:
				raise UserError(_("Ważność nowego tokenu: od 1 do %s dni.") % MAKS_DNI_TOKENU)

	def action_odnow(self):
		self.ensure_one()
		if len(self.opis.strip()) < 5:
			raise UserError(_("Opis tokenu: co najmniej 5 znaków (wymóg KSeF)."))
		tresc = self.konfiguracja_id._ksef_token_odnow(self.dni, self.opis.strip())
		return {
			"type": "ir.actions.client", "tag": "display_notification",
			"params": {"title": _("Odnów token KSeF"), "message": tresc, "type": "warning", "sticky": True,
				"next": {"type": "ir.actions.client", "tag": "soft_reload"}},
		}
#EoF
