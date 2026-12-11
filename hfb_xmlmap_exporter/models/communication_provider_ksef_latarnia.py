# -*- coding: utf-8 -*-
#################################################################################
# Copyright (C) 2026 Hadron for Business sp. z o.o.
# License AGPLv3 - see LICENSE file for details
#################################################################################
# UWAGA / NOTICE: Znaki towarowe i koncepcje - patrz NOTICE
#################################################################################
"""Latarnia KSeF (#27) - provider XET Base typu `ksef_latarnia`.

Latarnia KSeF (CIRFMF/ksef-latarnia) publikuje komunikaty o planowanej niedostępności i awariach KSeF
(art. 106ne ustawy o VAT). Publiczne API bez autoryzacji:
	GET /status   - bieżący stan: AVAILABLE / MAINTENANCE / FAILURE / TOTAL_FAILURE,
	GET /messages - komunikaty bieżące i zakończone (do 30 dni po zakończeniu).

communication.provider.ksef.latarnia - konfiguracja kanału (jedna na firmę i środowisko); każda ma swój
rekord communication.provider. Każde pobranie komunikatów to jeden przebieg w communication.log
(communication_log_latarnia.py). Zdarzenia trafiają do trwałego rejestru ksef.latarnia.zdarzenie - od ich
zakończenia liczy się termin dosłania faktur offline.

Kontrakt providera (communication.provider w XET Base):
	authenticate(**kwargs), send_document(log), fetch_documents(log), get_status(log), provider_test()

Wzorzec: hfb_xet_products (konfiguracja kanału, przebieg w communication.log, etapy, wyłączność).
"""
import logging
from datetime import timedelta

import requests

from odoo import _, api, fields, models
from odoo.tools import sql
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

LATARNIA_URLS = {
	'test': 'https://api-latarnia-test.ksef.mf.gov.pl/',
	'production': 'https://api-latarnia.ksef.mf.gov.pl/',
}
LATARNIA_ACTIVE_RESULTS = ('pending', 'running')
LATARNIA_STATUS = {
	'AVAILABLE': 'KSeF dostępny',
	'MAINTENANCE': 'Planowana niedostępność',
	'FAILURE': 'Awaria',
	'TOTAL_FAILURE': 'Awaria całkowita',
}
# Stan KSeF na banerze (konfiguracja Latarni, provider KSeF)
KSEF_STAN = [
	('available', 'KSeF dostępny'),
	('maintenance', 'Planowana niedostępność KSeF – tryb offline'),
	('failure', 'Awaria KSeF – tryb awaryjny'),
	('total_failure', 'Awaria całkowita KSeF'),
	('unknown', 'Brak aktualnych danych z Latarni KSeF'),
]
KSEF_STAN_Z_KATEGORII = {'MAINTENANCE': 'maintenance', 'FAILURE': 'failure', 'TOTAL_FAILURE': 'total_failure'}
KSEF_STAN_Z_STATUSU = {'AVAILABLE': 'available', 'MAINTENANCE': 'maintenance', 'FAILURE': 'failure',
	'TOTAL_FAILURE': 'total_failure'}
KSEF_TRYB_OPIS = {
	'MAINTENANCE': 'tryb offline – faktury wystawione w tym czasie dosłać do KSeF najpóźniej następnego dnia '
		'roboczego po zakończeniu niedostępności',
	'FAILURE': 'tryb awaryjny – faktury wystawione w tym czasie dosłać do KSeF w ciągu 7 dni roboczych od '
		'zakończenia awarii',
	'TOTAL_FAILURE': 'awaria całkowita – faktur wystawionych w tym czasie nie trzeba przesyłać do KSeF',
}
# Dane Latarni starsze niż ten limit nie potwierdzają dostępności KSeF
LATARNIA_DANE_WAZNE_MINUT = 60


class CommunicationProviderKsefLatarnia(models.Model):
	_name = 'communication.provider.ksef.latarnia'
	_description = 'Latarnia KSeF - konfiguracja'
	_inherit = ['mail.thread']
	_order = 'environment desc, name'

	name = fields.Char(string='Nazwa', required=True, tracking=True)
	code = fields.Char(string='Kod', required=True, tracking=True)
	active = fields.Boolean(default=True, tracking=True)
	company_id = fields.Many2one('res.company', string='Firma', required=True,
		default=lambda self: self.env.company, ondelete='cascade')
	environment = fields.Selection([
		('test', 'Środowisko testowe'),
		('production', 'Środowisko produkcyjne'),
	], string='Środowisko KSeF', required=True, default='production', tracking=True,
		help='Adres API Latarni: test - api-latarnia-test.ksef.mf.gov.pl, produkcja - api-latarnia.ksef.mf.gov.pl. '
			 'Środowisko testowe Latarni służy do testowania integracji - jego komunikaty nie muszą odpowiadać '
			 'dostępności KSeF test. Zmiana środowiska czyści ostatni stan KSeF.')
	provider_id = fields.Many2one('communication.provider', string='Provider XET', compute='_compute_provider_id')

	timeout = fields.Integer(string='Timeout [s]', default=10)
	max_attempts = fields.Integer(string='Maks. liczba prób etapu', default=3)
	retry_delay_minutes = fields.Integer(string='Odstęp ponowienia [min]', default=5)
	lock_timeout_minutes = fields.Integer(string='Limit blokady etapu [min]', default=10,
		help='Etap w stanie „W trakcie” dłużej niż limit uznaje się za przerwany i ponawia.')

	last_status = fields.Selection([(k, v) for k, v in LATARNIA_STATUS.items()],
		string='Ostatni stan KSeF', readonly=True)
	last_status_at = fields.Datetime(string='Stan z dnia', readonly=True)

	ksef_stan = fields.Selection(KSEF_STAN, string='Stan KSeF', compute='_compute_ksef_stan',
		help='Stan KSeF w chwili otwarcia formularza wg rejestru komunikatów Latarni i ostatniego sprawdzenia stanu.')
	ksef_stan_opis = fields.Text(string='Opis stanu KSeF', compute='_compute_ksef_stan')

	log_ids = fields.One2many('communication.log', 'lat_config_id', string='Przebiegi')
	log_count = fields.Integer(compute='_compute_log_count')
	event_ids = fields.One2many('ksef.latarnia.zdarzenie', 'config_id', string='Zdarzenia')
	zdarzenia_srodowiska_ids = fields.Many2many('ksef.latarnia.zdarzenie', string='Zdarzenia środowiska',
		compute='_compute_zdarzenia_srodowiska',
		help='Zdarzenia z rejestru dla bieżącego środowiska (z Latarni i wpisy ręczne).')

	@api.constrains('code', 'company_id')
	def _check_code_unique(self):
		for config in self:
			if self.with_context(active_test=False).search_count([
					('code', '=', config.code), ('company_id', '=', config.company_id.id)]) > 1:
				raise ValidationError(_('Kod konfiguracji Latarni musi być unikalny w firmie.'))

	def _compute_provider_id(self):
		Provider = self.env['communication.provider'].with_context(active_test=False)
		for config in self:
			config.provider_id = Provider.search([
				('provider_type', '=', 'ksef_latarnia'),
				('provider_config_id', '=', config.id),
			], limit=1) if config.id else False

	def _compute_log_count(self):
		for config in self:
			config.log_count = len(config.log_ids)

	def _compute_ksef_stan(self):
		Zdarzenie = self.env['ksef.latarnia.zdarzenie']
		for config in self:
			config.ksef_stan, config.ksef_stan_opis = Zdarzenie._ksef_stan(config.environment)

	@api.depends('environment')
	def _compute_zdarzenia_srodowiska(self):
		Zdarzenie = self.env['ksef.latarnia.zdarzenie']
		for config in self:
			config.zdarzenia_srodowiska_ids = Zdarzenie.search([('environment', '=', config.environment)]) \
				if config.environment else Zdarzenie

	@api.model_create_multi
	def create(self, vals_list):
		configs = super().create(vals_list)
		configs._lat_ensure_provider()
		return configs

	@api.onchange('environment')
	def _onchange_environment(self):
		"""Stan KSeF dotyczy środowiska - po zmianie nie może zostać stan poprzedniego."""
		if self._origin.id and self._origin.environment != self.environment:
			self.last_status = False
			self.last_status_at = False

	def write(self, vals):
		if 'environment' in vals:
			zmienione = self.filtered(lambda c: c.environment != vals['environment'])
			if zmienione:
				super(CommunicationProviderKsefLatarnia, zmienione).write({'last_status': False, 'last_status_at': False})
		return super().write(vals)

	def _lat_ensure_provider(self):
		"""Każda konfiguracja ma swój rekord communication.provider."""
		Provider = self.env['communication.provider'].sudo()
		for config in self:
			if config.provider_id:
				continue
			Provider.create({
				'name': config.name,
				'code': f"ksef_latarnia_{config.code}",
				'company_id': config.company_id.id,
				'provider_type': 'ksef_latarnia',
				'provider_config_id': config.id,
				'trigger_type': 'cron_scheduled',
			})
		# provider_id jest obliczany bez zapisu - bufor z odczytu przed utworzeniem trzeba odświeżyć
		self.invalidate_recordset(['provider_id'])

	# -------------------------------------------------------------------------------------------------
	# API Latarni
	# -------------------------------------------------------------------------------------------------
	def _lat_url(self, path):
		self.ensure_one()
		return LATARNIA_URLS[self.environment] + path

	def _lat_get(self, path):
		"""GET do publicznego API Latarni (bez autoryzacji); zwraca zdekodowany JSON."""
		self.ensure_one()
		response = requests.get(self._lat_url(path), timeout=max(self.timeout, 1),
			headers={'Accept': 'application/json'})
		response.raise_for_status()
		return response.json()

	def _lat_status(self):
		"""Bieżący stan KSeF wg Latarni (zapisany w konfiguracji); None - brak odpowiedzi."""
		self.ensure_one()
		try:
			status = (self._lat_get('status') or {}).get('status')
		except Exception as e:
			_logger.warning("[KSeF Latarnia] %s: status niedostępny: %s", self.code, e)
			return None
		if status in LATARNIA_STATUS:
			self.sudo().write({'last_status': status, 'last_status_at': fields.Datetime.now()})
		return status

	# -------------------------------------------------------------------------------------------------
	# Przebiegi
	# -------------------------------------------------------------------------------------------------
	def _lat_active_run(self):
		self.ensure_one()
		return self.env['communication.log'].search([
			('lat_config_id', '=', self.id),
			('lat_result', 'in', LATARNIA_ACTIVE_RESULTS),
		], limit=1)

	def _lat_create_run(self):
		"""Tworzy communication.log nowego przebiegu albo zwraca pusty recordset, gdy przebieg tej
		konfiguracji już trwa (wyłączność)."""
		self.ensure_one()
		Log = self.env['communication.log']
		if self._lat_active_run():
			return Log
		self._lat_ensure_provider()
		try:
			with self.env.cr.savepoint():
				log = Log.sudo().create({
					'provider_id': self.provider_id.id,
					'company_id': self.company_id.id,
					'direction': 'import',
					'operation': 'fetch',
					'state': 'draft',
					'external_id': f"LATARNIA_{self.code}_{fields.Datetime.now().strftime('%Y%m%d_%H%M%S')}",
					'message': _('Latarnia KSeF: pobranie komunikatów (%s)') % dict(
						self._fields['environment'].selection)[self.environment],
					'lat_config_id': self.id,
					'lat_environment': self.environment,
					'lat_stage': 'fetch',
					'lat_result': 'pending',
				})
		except Exception as exc:  # unikalny indeks: równoległe utworzenie
			_logger.info("[KSeF Latarnia] Przebieg dla konfiguracji %s nie utworzony: %s", self.id, exc)
			return Log
		_logger.info("[KSeF Latarnia] Utworzono przebieg log_id=%s (konfiguracja %s).", log.id, self.code)
		return log

	@api.model
	def _cron_lat_init(self):
		"""Cron inicjujący: zakłada przebieg dla każdej aktywnej konfiguracji bez trwającego przebiegu."""
		for config in self.search([('active', '=', True)]):
			if config.provider_id and not config.provider_id.active:
				continue
			config._lat_create_run()
		return True

	# -------------------------------------------------------------------------------------------------
	# Akcje
	# -------------------------------------------------------------------------------------------------
	def action_test_connection(self):
		"""GET /status: stan KSeF i aktywne komunikaty (bez zapisu do rejestru - to robi przebieg)."""
		self.ensure_one()
		try:
			dane = self._lat_get('status') or {}
		except Exception as e:
			raise UserError(_('Latarnia KSeF nie odpowiedziała (%(url)s): %(err)s', url=self._lat_url('status'), err=e)) from e
		status = dane.get('status')
		if status in LATARNIA_STATUS:
			self.sudo().write({'last_status': status, 'last_status_at': fields.Datetime.now()})
		linie = [_('Stan KSeF: %s') % LATARNIA_STATUS.get(status, status or '?')]
		for message in dane.get('messages') or []:
			if isinstance(message, dict) and message.get('title'):
				linie.append('• %s' % message['title'])
		if status and status != 'AVAILABLE':
			linie.append(_('Pobierz komunikaty, aby zapisać je w rejestrze.'))
		return {
			'type': 'ir.actions.client',
			'tag': 'display_notification',
			'params': {
				'title': _('Latarnia KSeF'),
				'message': '\n'.join(linie),
				'sticky': status not in (None, 'AVAILABLE'),
				'type': 'success' if status == 'AVAILABLE' else 'warning',
			},
		}

	def action_run_now(self):
		"""Tworzy przebieg i od razu go wykonuje."""
		self.ensure_one()
		log = self._lat_create_run()
		if not log:
			raise UserError(_('Dla tej konfiguracji trwa już przebieg.'))
		log._lat_commit()
		self.env['communication.log']._cron_lat_process(log_ids=log.ids)
		return self.action_open_logs()

	def action_open_logs(self):
		self.ensure_one()
		return {
			'type': 'ir.actions.act_window',
			'name': _('Przebiegi: %s') % self.name,
			'res_model': 'communication.log',
			'view_mode': 'list,form',
			'domain': [('lat_config_id', '=', self.id)],
		}

	# -------------------------------------------------------------------------------------------------
	# Kontrakt providera XET
	# -------------------------------------------------------------------------------------------------
	def authenticate(self, **kwargs):
		"""Latarnia nie wymaga autoryzacji - sprawdza tylko dostępność API."""
		self.ensure_one()
		return bool(self._lat_status())

	def provider_test(self):
		return self.action_test_connection()

	def send_document(self, log):
		"""Ręczne „Wyślij” z formularza logu - deleguje do dyspozytora."""
		self.env['communication.log']._cron_lat_process(log_ids=log.ids)
		return True

	def fetch_documents(self, log=None):
		self.ensure_one()
		return self._lat_create_run()

	def get_status(self, log):
		return log.state


class KsefLatarniaZdarzenie(models.Model):
	_name = 'ksef.latarnia.zdarzenie'
	_description = 'Latarnia KSeF - zdarzenie (niedostępność, awaria)'
	_order = 'start desc, id desc'

	name = fields.Char(string='Tytuł', required=True)
	text = fields.Text(string='Treść')
	category = fields.Selection([
		('MAINTENANCE', 'Planowana niedostępność'),
		('FAILURE', 'Awaria'),
		('TOTAL_FAILURE', 'Awaria całkowita'),
	], string='Rodzaj', required=True,
		help='Planowana niedostępność - tryb offline (dosłanie do następnego dnia roboczego po zakończeniu); '
			 'awaria - tryb awaryjny (7 dni roboczych od zakończenia); awaria całkowita - bez obowiązku '
			 'przesłania faktur do KSeF.')
	start = fields.Datetime(string='Początek', required=True)
	end = fields.Datetime(string='Koniec', help='Puste - zdarzenie trwa (koniec nie został ogłoszony).')
	environment = fields.Selection([
		('test', 'Środowisko testowe'),
		('production', 'Środowisko produkcyjne'),
	], string='Środowisko KSeF', required=True, default='production')
	source = fields.Selection([
		('latarnia', 'Latarnia KSeF'),
		('manual', 'Wpis ręczny'),
	], string='Źródło', required=True, default='manual')
	config_id = fields.Many2one('communication.provider.ksef.latarnia', string='Konfiguracja Latarni',
		ondelete='set null', readonly=True)
	log_id = fields.Many2one('communication.log', string='Przebieg (ostatnia zmiana)',
		ondelete='set null', readonly=True)
	event_id = fields.Integer(string='ID zdarzenia (Latarnia)', readonly=True, index=True)
	version = fields.Integer(string='Wersja komunikatu', readonly=True)
	published = fields.Datetime(string='Opublikowano', readonly=True)
	message_data = fields.Text(string='Komunikaty Latarni (JSON)', readonly=True)
	trwa = fields.Boolean(string='Trwa', compute='_compute_trwa')

	@api.depends('start', 'end')
	def _compute_trwa(self):
		now = fields.Datetime.now()
		for rec in self:
			rec.trwa = bool(rec.start and rec.start <= now and (not rec.end or rec.end > now))

	@api.constrains('start', 'end')
	def _check_daty(self):
		for rec in self:
			if rec.start and rec.end and rec.end < rec.start:
				raise ValidationError(_('Koniec zdarzenia nie może być wcześniejszy niż początek.'))

	# -------------------------------------------------------------------------------------------------
	# Stan KSeF (baner)
	# -------------------------------------------------------------------------------------------------
	def _ksef_data(self, dt):
		return fields.Datetime.context_timestamp(self, dt).strftime('%d.%m.%Y %H:%M') if dt else ''

	def _ksef_opis_zdarzenia(self, zdarzenie):
		koniec = (_('do %s') % self._ksef_data(zdarzenie.end)) if zdarzenie.end else _('koniec nieogłoszony')
		return _('%(rodzaj)s od %(od)s, %(koniec)s: %(tytul)s – %(tryb)s.',
			rodzaj=dict(self._fields['category'].selection)[zdarzenie.category],
			od=self._ksef_data(zdarzenie.start), koniec=koniec, tytul=zdarzenie.name,
			tryb=KSEF_TRYB_OPIS[zdarzenie.category])

	@api.model
	def _ksef_stan(self, environment):
		"""Stan KSeF teraz dla środowiska (stan, opis); dla środowiska testowego z uwagą o charakterze danych."""
		stan, opis = self._ksef_stan_srodowiska(environment)
		if environment == 'test':
			opis = '\n'.join([opis, _('Uwaga: środowisko testowe Latarni służy do testowania integracji – jego '
				'komunikaty nie muszą odpowiadać dostępności KSeF test.')])
		return stan, opis

	@api.model
	def _ksef_stan_srodowiska(self, environment):
		"""Stan KSeF teraz dla środowiska: (stan, opis) - na banery konfiguracji Latarni i providera KSeF.

		Trwające zdarzenie z rejestru (najpoważniejsze: awaria całkowita > awaria > niedostępność); bez zdarzeń -
		stan z ostatniego sprawdzenia /status lub z ostatniego przebiegu, o ile dane są świeże (LATARNIA_DANE_WAZNE_MINUT).
		"""
		now = fields.Datetime.now()
		zdarzenia = self.sudo().search([
			('environment', '=', environment), ('start', '<=', now),
			'|', ('end', '=', False), ('end', '>', now),
		])
		if zdarzenia:
			waga = {'TOTAL_FAILURE': 3, 'FAILURE': 2, 'MAINTENANCE': 1}
			glowne = max(zdarzenia, key=lambda z: (waga[z.category], z.start))
			opis = '\n'.join(self._ksef_opis_zdarzenia(z) for z in zdarzenia.sorted('start'))
			return KSEF_STAN_Z_KATEGORII[glowne.category], opis

		configs = self.env['communication.provider.ksef.latarnia'].sudo().search([('environment', '=', environment)])
		if not configs:
			return 'unknown', _('Brak konfiguracji Latarni KSeF dla tego środowiska – utwórz ją w XET Base → '
				'Konfiguracja → Konfiguracja Dostawców → Latarnia KSeF i włącz zadania Latarni.')
		ostatni = self.env['communication.log'].sudo().search([
			('lat_config_id', 'in', configs.ids), ('lat_environment', '=', environment),
			('lat_result', 'in', ('accepted', 'nochange')),
		], order='write_date desc', limit=1)
		sprawdzenia = [d for d in [ostatni.write_date] + configs.mapped('last_status_at') if d]
		if not sprawdzenia:
			return 'unknown', _('Latarnia KSeF nie była jeszcze sprawdzana – włącz zadania Latarni albo użyj '
				'„Pobierz komunikaty teraz”.')
		dane_z = max(sprawdzenia)
		if dane_z < now - timedelta(minutes=LATARNIA_DANE_WAZNE_MINUT):
			return 'unknown', _('Ostatnie dane z Latarni KSeF: %s – sprawdź, czy zadania Latarni są włączone.') % (
				self._ksef_data(dane_z))

		stan_status = configs.filtered(lambda c: c.last_status_at and c.last_status_at >= dane_z - timedelta(seconds=1))[:1]
		if stan_status and stan_status.last_status != 'AVAILABLE':
			return KSEF_STAN_Z_STATUSU[stan_status.last_status], _(
				'Latarnia zgłasza stan „%(stan)s” (%(kiedy)s), komunikat nie jest jeszcze w rejestrze – pobierz komunikaty.',
				stan=LATARNIA_STATUS[stan_status.last_status], kiedy=self._ksef_data(dane_z))
		opis = [_('Brak zgłoszonych niedostępności i awarii KSeF (dane Latarni z %s).') % self._ksef_data(dane_z)]
		zapowiedzi = self.sudo().search([
			('environment', '=', environment), ('category', '=', 'MAINTENANCE'),
			('start', '>', now), ('start', '<=', now + timedelta(days=7)),
		], order='start')
		for z in zapowiedzi:
			opis.append(_('Zapowiedziana niedostępność od %(od)s do %(do)s: %(tytul)s.',
				od=self._ksef_data(z.start), do=self._ksef_data(z.end) or '?', tytul=z.name))
		return 'available', '\n'.join(opis)

	@api.constrains('source', 'environment', 'event_id')
	def _check_unikalne_zdarzenie(self):
		for rec in self.filtered(lambda r: r.source == 'latarnia'):
			if self.search_count([('source', '=', 'latarnia'), ('environment', '=', rec.environment),
					('event_id', '=', rec.event_id)]) > 1:
				raise ValidationError(_('Zdarzenie Latarni %s jest już w rejestrze.') % rec.event_id)


class CommunicationProvider(models.Model):
	_inherit = 'communication.provider'

	@api.constrains('provider_type', 'provider_config_id')
	def _check_latarnia_jeden_provider(self):
		"""Konfiguracja Latarni ma jeden provider (tworzony automatycznie) - przebiegi używają właśnie jego."""
		for rec in self.filtered(lambda r: r.provider_type == 'ksef_latarnia' and r.provider_config_id):
			inne = self.with_context(active_test=False).search([
				('provider_type', '=', 'ksef_latarnia'),
				('provider_config_id', '=', rec.provider_config_id),
				('id', '!=', rec.id),
			], limit=1)
			if inne:
				raise ValidationError(_(
					'Konfiguracja Latarni KSeF ma już provider „%(provider)s”. Jedna konfiguracja = jeden provider '
					'(tworzony automatycznie z konfiguracją).', provider=inne.display_name))


class CommunicationProviderKsef(models.Model):
	_inherit = 'communication.provider.ksef'

	def _default_latarnia_config(self):
		# 2.49: przy aktualizacji z wersji sprzed Latarni (< 2.36) Odoo wypełnia nową kolumnę istniejących konfiguracji
		# KSeF wartością domyślną, zanim powstanie tabela Latarni - wtedy pusto (= Latarnia produkcyjna, jak w opisie pola)
		Latarnia = self.env['communication.provider.ksef.latarnia']
		if not sql.table_exists(self.env.cr, Latarnia._table):
			return Latarnia
		return Latarnia.search([
			('environment', '=', 'production'), ('company_id', '=', self.env.company.id),
		], limit=1)

	latarnia_config_id = fields.Many2one('communication.provider.ksef.latarnia', string='Latarnia KSeF',
		default=_default_latarnia_config, ondelete='set null', tracking=True,
		help='Konfiguracja Latarni KSeF, z której pochodzi stan KSeF i zdarzenia dla faktur offline. Domyślnie '
			 'Latarnia produkcyjna - także dla środowiska testowego KSeF. Do testu trybów offline wskaż (albo '
			 'przełącz) Latarnię testową, która zgłasza awarie testowe. Puste - Latarnia produkcyjna.')
	latarnia_testowa_na_produkcji = fields.Boolean(compute='_compute_ksef_stan')
	ksef_stan = fields.Selection(KSEF_STAN, string='Stan KSeF (Latarnia)', compute='_compute_ksef_stan',
		help='Stan KSeF w chwili otwarcia formularza wg komunikatów wskazanej Latarni KSeF.')
	ksef_stan_opis = fields.Text(string='Opis stanu KSeF', compute='_compute_ksef_stan')

	@api.depends('environment', 'latarnia_config_id', 'latarnia_config_id.environment')
	def _compute_ksef_stan(self):
		Zdarzenie = self.env['ksef.latarnia.zdarzenie']
		for config in self:
			srodowisko = config.latarnia_config_id.environment or 'production'
			stan, opis = Zdarzenie._ksef_stan(srodowisko)
			config.latarnia_testowa_na_produkcji = config.environment == 'production' and srodowisko == 'test'
			if config.latarnia_testowa_na_produkcji:
				opis = '\n'.join([_('UWAGA: provider produkcyjny KSeF korzysta z Latarni testowej – stan KSeF i '
					'zdarzenia dla faktur offline pochodzą z danych testowych.'), opis])
			config.ksef_stan, config.ksef_stan_opis = stan, opis


class AccountMoveLatarnia(models.Model):
	"""Stan KSeF z Latarni providera KSeF faktury - baner na fakturze sprzedaży przed wysyłką (2.42)."""
	_inherit = 'account.move'

	ksef_stan_latarni = fields.Selection(KSEF_STAN, string='Stan KSeF (Latarnia)', compute='_compute_ksef_stan_latarni')
	ksef_stan_latarni_opis = fields.Text(string='Opis stanu KSeF', compute='_compute_ksef_stan_latarni')

	def _compute_ksef_stan_latarni(self):
		for move in self:
			config = move._ksef_konfiguracja_ksef() if move.move_type in ('out_invoice', 'out_refund') else None
			if config and 'ksef_stan' in config._fields:
				config.invalidate_recordset(['ksef_stan', 'ksef_stan_opis'])
				move.ksef_stan_latarni, move.ksef_stan_latarni_opis = config.ksef_stan, config.ksef_stan_opis
			else:
				move.ksef_stan_latarni = move.ksef_stan_latarni_opis = False

#EoF
