# -*- coding: utf-8 -*-
#################################################################################
# Copyright (C) 2026 Hadron for Business sp. z o.o.
# License AGPLv3 - see LICENSE file for details
#################################################################################
# UWAGA / NOTICE: Znaki towarowe i koncepcje - patrz NOTICE
#################################################################################
"""Latarnia KSeF (#27) - przebiegi w communication.log.

communication.log pozostaje centralnym logiem: jeden rekord = jedno pobranie komunikatów Latarni.
Moduł dodaje pola `lat_*`, nie zmieniając znaczenia bazowych `state`, `status` i `operation`.

Etapy:  fetch (GET /messages -> payload_response) -> apply (rejestr zdarzeń) -> finalize

WYŁĄCZNOŚĆ (wzorzec hfb_xet_products)
	1. Dyspozytor bierze wyłącznie logi z `lat_config_id`; crony KSeF filtrują provider_type = 'ksef'.
	2. Najwyżej jeden aktywny przebieg (pending/running) na konfigurację - unikalny indeks częściowy.
	3. Atomowe przejście pending -> running (UPDATE ... WHERE) z zapisem lat_lock_at.
	4. Etap 'running' dłużej niż limit konfiguracji - przerwany, ponawiany do max_attempts, potem 'error'.
Etap wykonuje się w punkcie zapisu (savepoint): błąd wycofuje tylko zmiany etapu.
"""
import json
import logging
import time
import traceback
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import _, api, fields, models

from .communication_provider_ksef import _ksef_data_utc_odoo

_logger = logging.getLogger(__name__)

LAT_STAGES = ['fetch', 'apply', 'finalize']
LAT_DEFAULT_BUDGET_SECONDS = 120
# Komunikat otwierający zdarzenie (tytuł, treść, początek)
LAT_TYPY_POCZATKU = ('MAINTENANCE_ANNOUNCEMENT', 'FAILURE_START')
LAT_KATEGORIE = ('MAINTENANCE', 'FAILURE', 'TOTAL_FAILURE')


class LatarniaFatalError(Exception):
	"""Błąd, którego ponowienie nic nie zmieni (np. nieoczekiwana odpowiedź)."""


class CommunicationLog(models.Model):
	_inherit = 'communication.log'

	lat_config_id = fields.Many2one('communication.provider.ksef.latarnia', string='Konfiguracja Latarni',
		index=True, ondelete='restrict', readonly=True)
	lat_stage = fields.Selection([
		('fetch', '1 - pobranie komunikatów'),
		('apply', '2 - zapis zdarzeń'),
		('finalize', 'Zakończenie'),
	], string='Etap Latarni', index=True, tracking=True, readonly=True)
	lat_result = fields.Selection([
		('pending', 'Oczekuje'),
		('running', 'W trakcie'),
		('accepted', 'Zakończony'),
		('nochange', 'Bez zmian'),
		('error', 'Błąd'),
	], string='Wynik Latarni', index=True, tracking=True, readonly=True)
	lat_lock_at = fields.Datetime(string='Start etapu', readonly=True)
	lat_attempts = fields.Integer(string='Próby etapu', readonly=True)
	lat_next_try_at = fields.Datetime(string='Następna próba', readonly=True)
	lat_last_error = fields.Text(string='Ostatni błąd', readonly=True)
	lat_environment = fields.Selection([
		('test', 'Środowisko testowe'),
		('production', 'Środowisko produkcyjne'),
	], string='Środowisko Latarni', readonly=True, index=True,
		help='Środowisko konfiguracji w chwili utworzenia przebiegu.')
	lat_count_messages = fields.Integer(string='Komunikaty', readonly=True)
	lat_count_created = fields.Integer(string='Nowe zdarzenia', readonly=True)
	lat_count_updated = fields.Integer(string='Zmienione zdarzenia', readonly=True)
	lat_event_ids = fields.One2many('ksef.latarnia.zdarzenie', 'log_id', string='Zdarzenia Latarni')

	def init(self):
		super().init()
		self.env.cr.execute("""
			CREATE UNIQUE INDEX IF NOT EXISTS communication_log_lat_one_active_run
			    ON communication_log (lat_config_id)
			 WHERE lat_config_id IS NOT NULL AND lat_result IN ('pending', 'running')
		""")

	@api.model
	def _lat_uzupelnij_srodowisko(self):
		"""Migracja 2.38: środowisko przebiegów sprzed 2.38 - z adresu żądania, a bez niego z konfiguracji."""
		self.env.flush_all()
		self.env.cr.execute("""
			UPDATE communication_log l
			   SET lat_environment = CASE
			           WHEN l.payload_request LIKE '%%api-latarnia-test.%%' THEN 'test'
			           WHEN l.payload_request LIKE '%%api-latarnia.%%' THEN 'production'
			           ELSE c.environment END
			  FROM communication_provider_ksef_latarnia c
			 WHERE l.lat_config_id = c.id AND l.lat_environment IS NULL
		""")
		self.env.invalidate_all()
		return self.env.cr.rowcount

	# -------------------------------------------------------------------------------------------------
	# Pomocnicze
	# -------------------------------------------------------------------------------------------------
	def _lat_commit(self):
		"""Zatwierdza etap (wyłączność widoczna dla innych workerów); testy podmieniają ten haczyk."""
		self.env.cr.commit()

	def _lat_try_acquire(self):
		"""pending -> running atomowo. True = ten proces wykonuje etap."""
		self.ensure_one()
		self.env.cr.execute("""
			UPDATE communication_log
			   SET lat_result = 'running', lat_lock_at = now() AT TIME ZONE 'UTC',
			       state = CASE WHEN state = 'draft' THEN 'queued' ELSE state END
			 WHERE id = %s AND lat_result = 'pending'
		""", (self.id,))
		acquired = self.env.cr.rowcount == 1
		self._lat_commit()
		self.invalidate_recordset()
		return acquired

	def _lat_post(self, text, error=False):
		body = escape(text).replace("\n", Markup("<br/>"))
		if error:
			body = Markup("<b>⚠️</b> ") + body
		self.message_post(body=body)

	# -------------------------------------------------------------------------------------------------
	# Wykonanie jednego etapu
	# -------------------------------------------------------------------------------------------------
	def _lat_run_step(self):
		"""Wykonuje bieżący etap. Zwraca True, gdy przebieg może być kontynuowany od razu."""
		self.ensure_one()
		if not self._lat_try_acquire():
			return False
		stage = self.lat_stage
		started = time.monotonic()
		try:
			with self.env.cr.savepoint():
				getattr(self, f"_lat_stage_{stage}")()
		except Exception as exc:  # noqa: BLE001 - każdy błąd etapu kończy krok
			self.invalidate_recordset()
			_logger.warning("[KSeF Latarnia] log_id=%s: etap %s - błąd: %s", self.id, stage, exc)
			self._lat_fail_step(exc, traceback.format_exc(), fatal=isinstance(exc, LatarniaFatalError))
			return False

		vals = {'lat_attempts': 0, 'lat_next_try_at': False,
			'duration_ms': (self.duration_ms or 0) + int((time.monotonic() - started) * 1000)}
		if stage != 'finalize':
			vals.update({'lat_stage': LAT_STAGES[LAT_STAGES.index(stage) + 1], 'lat_result': 'pending'})
		self.write(vals)
		self._lat_commit()
		return self.lat_result == 'pending'

	def _lat_fail_step(self, exc, tb=None, fatal=False):
		config = self.lat_config_id
		attempts = self.lat_attempts + 1
		message = f"Etap {self.lat_stage}: {exc}"
		if fatal or attempts >= max(config.max_attempts, 1):
			self.write({
				'lat_attempts': attempts,
				'lat_result': 'error',
				'lat_last_error': tb or message,
				'state': 'error',
				'status': 'error',
				'message': message,
			})
			self._lat_post(f"{message}\nPrzebieg przerwany (próby: {attempts}).", error=True)
		else:
			delay = timedelta(minutes=max(config.retry_delay_minutes, 0))
			self.write({
				'lat_attempts': attempts,
				'lat_result': 'pending',
				'lat_next_try_at': fields.Datetime.now() + delay,
				'lat_last_error': tb or message,
			})
			self._lat_post(f"{message}\nPonowienie {attempts + 1}/{config.max_attempts} po {delay}.", error=True)
		self._lat_commit()

	# -------------------------------------------------------------------------------------------------
	# Etapy
	# -------------------------------------------------------------------------------------------------
	def _lat_stage_fetch(self):
		"""GET /messages - odpowiedź zapisana w payload_response (log pokazuje, co przyszło z Latarni)."""
		config = self.lat_config_id
		messages = config._lat_get('messages')
		if not isinstance(messages, list):
			raise LatarniaFatalError(_('Nieoczekiwana odpowiedź /messages: %s') % type(messages).__name__)
		self.sudo().write({
			'payload_request': json.dumps({'method': 'GET', 'url': config._lat_url('messages')}, ensure_ascii=False),
			'payload_response': json.dumps(messages, ensure_ascii=False),
			'lat_count_messages': len(messages),
		})

	def _lat_stage_apply(self):
		"""Zdarzenia z komunikatów (wg eventId) do rejestru ksef.latarnia.zdarzenie."""
		config = self.lat_config_id
		messages = json.loads(self.sudo().payload_response or '[]')
		grupy = {}
		for message in messages:
			if isinstance(message, dict) and message.get('eventId') is not None:
				grupy.setdefault(message['eventId'], []).append(message)

		Zdarzenie = self.env['ksef.latarnia.zdarzenie'].sudo()
		created = updated = 0
		for event_id, grupa in grupy.items():
			vals = self._lat_event_vals(grupa)
			if not vals:
				_logger.warning("[KSeF Latarnia] log_id=%s: zdarzenie %s pominięte (brak początku lub rodzaju).",
					self.id, event_id)
				continue
			rec = Zdarzenie.search([('source', '=', 'latarnia'), ('environment', '=', config.environment),
				('event_id', '=', event_id)], limit=1)
			if rec:
				if any(rec[k] != v for k, v in vals.items() if k != 'message_data'):
					rec.write(dict(vals, config_id=config.id, log_id=self.id))
					updated += 1
			else:
				Zdarzenie.create(dict(vals, source='latarnia', environment=config.environment,
					event_id=event_id, config_id=config.id, log_id=self.id))
				created += 1
		self.write({'lat_count_created': created, 'lat_count_updated': updated})

	@staticmethod
	def _lat_event_vals(grupa):
		"""Wartości zdarzenia z komunikatów jednego eventId (ogłoszenie/początek + ewentualnie koniec)."""
		grupa = sorted(grupa, key=lambda m: (m.get('version') or 0, m.get('published') or ''))
		poczatek = [m for m in grupa if m.get('type') in LAT_TYPY_POCZATKU]
		glowny = (poczatek or grupa)[-1]
		start = _ksef_data_utc_odoo(glowny.get('start'))
		if not start or glowny.get('category') not in LAT_KATEGORIE:
			return None
		# Koniec: `end` komunikatu otwierającego (po FAILURE_END Latarnia je uzupełnia) albo komunikatu
		# kończącego; FAILURE_END bez `end` - jego początek.
		koniec = None
		for m in grupa:
			kandydat = _ksef_data_utc_odoo(m.get('end'))
			if not kandydat and m.get('type') == 'FAILURE_END':
				kandydat = _ksef_data_utc_odoo(m.get('start'))
			if kandydat and (not koniec or kandydat > koniec):
				koniec = kandydat
		return {
			'name': (glowny.get('title') or glowny.get('id') or 'Komunikat Latarni')[:80],
			'text': glowny.get('text') or False,
			'category': glowny['category'],
			'start': start,
			'end': koniec or False,
			'version': max(m.get('version') or 0 for m in grupa),
			'published': _ksef_data_utc_odoo(grupa[-1].get('published')) or False,
			'message_data': json.dumps(grupa, ensure_ascii=False),
		}

	def _lat_stage_finalize(self):
		zmiany = self.lat_count_created + self.lat_count_updated
		message = _('Latarnia KSeF: %(m)s komunikatów, %(c)s nowych zdarzeń, %(u)s zmienionych.',
			m=self.lat_count_messages, c=self.lat_count_created, u=self.lat_count_updated)
		self.write({
			'lat_result': 'accepted' if zmiany else 'nochange',
			'state': 'received',
			'status': 'success',
			'message': message,
		})
		if zmiany:
			self._lat_post(message)
		self._lat_uruchom_monitor_offline()

	def _lat_uruchom_monitor_offline(self):
		"""Po przebiegu: gdy Latarnia nie zgłasza trwającej niedostępności ani awarii w tym środowisku, monitor offline
		rusza od razu - faktury offline nie czekają na jego cykl (2.45). Błąd monitora nie przerywa przebiegu."""
		stan, _opis = self.env['ksef.latarnia.zdarzenie']._ksef_stan_srodowiska(self.lat_environment or 'production')
		if stan in ('maintenance', 'failure', 'total_failure'):
			return
		Monitor = self.env['communication.provider.ksef.offline']
		if not Monitor._monitor_offline_aktywny():
			return
		try:
			with self.env.cr.savepoint():
				Monitor.cron_ksef_offline_monitor()
		except Exception as e:
			_logger.warning("[KSeF Latarnia] Monitor offline po przebiegu %s: %s", self.id, e)

	# -------------------------------------------------------------------------------------------------
	# Odzyskiwanie przerwanych etapów i dyspozytor
	# -------------------------------------------------------------------------------------------------
	def _lat_recover_stale(self):
		now = fields.Datetime.now()
		for log in self.search([('lat_config_id', '!=', False), ('lat_result', '=', 'running')]):
			timeout = timedelta(minutes=max(log.lat_config_id.lock_timeout_minutes, 1))
			if log.lat_lock_at and log.lat_lock_at + timeout < now:
				_logger.warning("[KSeF Latarnia] log_id=%s: etap %s przerwany (blokada od %s).",
					log.id, log.lat_stage, log.lat_lock_at)
				log._lat_fail_step(Exception(f"etap przerwany - blokada od {log.lat_lock_at} przekroczyła {timeout}"))

	def _cron_lat_process(self, log_ids=None, budget_seconds=LAT_DEFAULT_BUDGET_SECONDS):
		"""Dyspozytor przebiegów Latarni KSeF (jeden worker)."""
		deadline = time.monotonic() + budget_seconds
		self._lat_recover_stale()
		domain = [
			('lat_config_id', '!=', False),
			('lat_result', '=', 'pending'),
			'|', ('lat_next_try_at', '=', False), ('lat_next_try_at', '<=', fields.Datetime.now()),
		]
		if log_ids:
			domain.append(('id', 'in', list(log_ids)))
		for log in self.search(domain, order='id'):
			while time.monotonic() < deadline:
				log.invalidate_recordset()
				if log.lat_result != 'pending':
					break
				if log.lat_next_try_at and log.lat_next_try_at > fields.Datetime.now():
					break
				if not log._lat_run_step():
					break
			if time.monotonic() >= deadline:
				_logger.info("[KSeF Latarnia] Budżet czasu dyspozytora wyczerpany - kontynuacja w kolejnym wywołaniu.")
				break
		return True

#EoF
