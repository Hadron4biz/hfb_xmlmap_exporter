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
"""Wybór przy „Zatwierdź wysłanie”, gdy Latarnia KSeF zgłasza niedostępność lub awarię (#27, 2.45)."""
from odoo import fields, models


class KsefWysylkaWizard(models.TransientModel):
	_name = "ksef.wysylka.wizard"
	_description = "Wysyłka do KSeF w czasie niedostępności lub awarii"

	move_id = fields.Many2one("account.move", string="Faktura", required=True, ondelete="cascade")
	ksef_stan = fields.Selection(related="move_id.ksef_stan_latarni")
	ksef_stan_opis = fields.Text(related="move_id.ksef_stan_latarni_opis")

	def action_offline(self):
		self.ensure_one()
		return self.move_id.action_open_ksef_offline_wizard()

	def action_wyslij(self):
		self.ensure_one()
		return self.move_id.action_export_xml()
#EoF
