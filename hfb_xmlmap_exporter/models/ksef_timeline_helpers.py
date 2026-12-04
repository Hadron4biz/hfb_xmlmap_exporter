# -*- coding: utf-8 -*-
#
# KSeF timeline (panel "Historia komunikacji" na formularzu faktury).
# Port z 18.0-20.0 dla Odoo 16.
#
# Cztery etapy: Weryfikacja -> Wysłanie do KSeF -> Przyjęcie przez KSeF -> UPO.
# Stany etapów: none / success / error (pola Char, jak w 18.0-20.0).

import logging
from odoo import api, fields, models
_logger = logging.getLogger(__name__)


TIMELINE_STATE_SELECTION = [
	("none", "Nie wykonano"),
	("success", "Zakończono poprawnie"),
	("error", "Zatrzymano z błędem"),
]


def _timeline_move(log):
	"""Faktura powiązana z logiem komunikacji (pusty recordset, gdy log nie dotyczy faktury)."""
	if log.document_model != "account.move" or not log.document_id:
		return log.env["account.move"]
	return log.env["account.move"].browse(log.document_id).exists()


#####################################################################################
class AccountMove(models.Model):
	_inherit = "account.move"

	# W 18.0-20.0 pole jest w invoice.py; w 16.0 ustawiane przy każdej zmianie xsd_validation_state.
	xsd_validation_date = fields.Datetime(
		string='Weryfikowano dnia',
		help="Data i czas ostatniej weryfikacji dokumentu",
		copy=False,
	)

	ksef_validation_date = fields.Datetime(
		string="KSeF Validation Date",
		help="Data i czas weryfikacji faktury do KSeF",
		copy=False,
	)

	ksef_validation_state = fields.Char(
		string="KSeF Validation State",
		help="Status weryfikacji faktury do KSeF",
		copy=False,
	)

	# ksef_sent_date - zdefiniowane w communication_provider_ksef_base.py

	ksef_sent_state = fields.Char(
		string="KSeF Sent State",
		help="Status wysłania faktury do KSeF",
		copy=False,
	)

	ksef_accepted_date = fields.Datetime(
		string="KSeF Accepted Date",
		help="Data i czas przyjęcia faktury do KSeF",
		copy=False,
	)

	ksef_accepted_state = fields.Char(
		string="KSeF Accepted State",
		help="Status przyjęcia faktury do KSeF",
		copy=False,
	)

	ksef_upo_date = fields.Datetime(
		string="KSeF UPO Date",
		help="Data i czas pobrania UPO",
		copy=False,
	)

	ksef_upo_state = fields.Char(
		string="KSeF UPO State",
		help="Status pobrania UPO",
		copy=False,
	)

	def write(self, vals):
		# Data weryfikacji: w 16.0 walidacja zapisuje tylko xsd_validation_state.
		if (
			vals.get("xsd_validation_state") in ("valid", "invalid")
			and "xsd_validation_date" not in vals
		):
			vals = dict(vals, xsd_validation_date=fields.Datetime.now())
		return super().write(vals)

	@api.onchange('xsd_validation_state')
	def _update_ksef_validation_state(self):
		for move in self:
			if move.xsd_validation_state == "valid":
				move.ksef_validation_state = "success"
				move.ksef_validation_date = move.xsd_validation_date

			elif move.xsd_validation_state == "invalid":
				move.ksef_validation_state = "error"
				move.ksef_validation_date = move.xsd_validation_date

			else:
				move.ksef_validation_state = "none"
				move.ksef_validation_date = False


#####################################################################################
class CommunicationLogKsefTimeline(models.Model):
	_inherit = "communication.log"

	# Krok: Pobranie UPO
	def _attach_upo_to_move(self, upo_binary):
		# w 16.0 metoda bazowa nie zwraca załącznika - tworzy go, gdy jest import_move_id
		result = super()._attach_upo_to_move(upo_binary)
		move = self.import_move_id
		if move:
			move.write({
				"ksef_upo_state": "success",
				"ksef_upo_date": fields.Datetime.now(),
			})
		return result

	def _execute_python_download_upo(self, ksef_config, input_data):
		result = super()._execute_python_download_upo(ksef_config, input_data)
		if result and (result.get('data') or {}).get('attachment_id'):
			move = _timeline_move(self)
			if move:
				move.write({
					"ksef_upo_state": "success",
					"ksef_upo_date": fields.Datetime.now(),
				})
		return result

	# Krok: Wysłanie do KSeF i Przyjęcie przez KSeF
	#   tylko backend JAVA; backend PYTHON w communication_provider_ksef_apiservice
	def _execute_ksef_java_operation(self, provider):
		operation = self.ksef_operation
		move = _timeline_move(self) if operation in ('send_invoice', 'check_status') else False

		result = super()._execute_ksef_java_operation(provider)

		if move:
			ok = bool(result and result.get("success") is True)
			now = fields.Datetime.now()
			if operation == 'send_invoice':
				move.write({"ksef_sent_state": "success" if ok else "error", "ksef_sent_date": now})
			elif operation == 'check_status':
				# udane zapytanie to nie przyjęcie - decyduje kod statusu KSeF (np. 445 = odrzucenie)
				stan = self._ksef_stan_przyjecia(result.get("data")) if ok else "error"
				if stan:
					move.write({"ksef_accepted_state": stan, "ksef_accepted_date": now})

		return result


# EoF
