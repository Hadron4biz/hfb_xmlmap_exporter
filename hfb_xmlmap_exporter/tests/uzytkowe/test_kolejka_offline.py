import importlib.util
from datetime import datetime, timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import fields
from odoo.tests import tagged
from odoo.tools.misc import file_path

from ..common import MODULE
from .test_tryb_offline import TestTrybOffline


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestKolejkaOffline(TestTrybOffline):
	"""Kolejka i dosłanie faktur offline (#27, etap 5, 2.53): log offline czeka na monitor; błąd techniczny - powrót
	do oczekiwania bez limitu prób; odrzucenie przez KSeF - błąd, wpis i zadanie; ostrzeżenie w dniu terminu."""

	def _krok(self, zapis):
		"""Podmiana kroku backendu wysyłki - zapis wyniku do logu. Logi offline idą zawsze przez backend Python (2.54)."""
		wywolania = []

		def krok(log):
			wywolania.append(log.id)
			zapis(log)
			return {"success": False}
		return patch.object(type(self.Log), "_process_python_flow", krok, create=True), wywolania

	def _zwolniony(self):
		faktura, log = self._offline_pending()
		self.awaria.end = fields.Datetime.now() - timedelta(minutes=5)
		with self._autoryzacja():
			self.env["communication.provider.ksef.offline"].cron_ksef_offline_monitor()
		self.assertEqual(log.state, "queued")
		return faktura, log

	def test_kolejka_pomija_log_czekajacy_na_monitor(self):
		_faktura, log = self._offline_pending()
		self.assertFalse(log.ksef_next_execution)
		podmiana, wywolania = self._krok(lambda log: None)
		# inne logi testu (np. próba online) - przez backend Java, bez wysyłki
		with podmiana, patch.object(type(self.Log), "_process_java_flow", lambda log: {}, create=True):
			self.Log._cron_process_ksef_queue()
		self.assertNotIn(log.id, wywolania)
		self.assertEqual(log.state, "offline_pending")

	def test_monitor_zwalnia_log_dla_kolejki(self):
		_faktura, log = self._zwolniony()
		self.assertTrue(log.ksef_next_execution and log.ksef_next_execution <= fields.Datetime.now())
		self.assertEqual((log.ksef_operation, log.ksef_status), ("auth", "pending"))

	def test_blad_techniczny_powrot_do_oczekiwania(self):
		_faktura, log = self._zwolniony()
		podmiana, wywolania = self._krok(lambda log: log.write({"ksef_status": "failed", "provider_message": "Timeout"}))
		with podmiana:
			self.Log._cron_process_ksef_queue(log_ids=[log.id])
		self.assertEqual(wywolania, [log.id])
		self.assertEqual(log.state, "offline_pending")
		self.assertFalse(log.ksef_next_execution)
		self.assertIn("Timeout", log.provider_message)
		self.assertEqual(log.ksef_history[-1]["status"], "offline_wstrzymane")

	def test_backend_java_bez_limitu_prob(self):
		_faktura, log = self._zwolniony()
		log.ksef_retry_count = log.ksef_max_retries - 1
		log._handle_ksef_error("Brak połączenia")
		self.assertEqual(log.state, "offline_pending")
		self.assertEqual(log.ksef_retry_count, 0)

	def test_wysylka_online_bez_zmian(self):
		"""Log bez trybu offline - po wyczerpaniu prób nadal błąd."""
		faktura = self.hfb_faktura()
		log = self._proba_online(faktura)
		log.ksef_retry_count = log.ksef_max_retries - 1
		log._handle_ksef_error("Brak połączenia")
		self.assertEqual(log.state, "error")

	def test_odrzucenie_przez_ksef(self):
		faktura, log = self._zwolniony()
		podmiana, _wywolania = self._krok(lambda log: log.mark_error("KSeF error 330: Faktura odrzucona"))
		with podmiana:
			self.Log._cron_process_ksef_queue(log_ids=[log.id])
		self.assertEqual(log.state, "error")
		self.assertTrue(faktura.activity_ids.filtered(lambda a: "odrzucona" in (a.summary or "")))
		self.assertIn("odrzucona przez KSeF", " ".join(faktura.message_ids.mapped("body")))

	def test_ostrzezenie_w_dniu_terminu(self):
		self.awaria.unlink()
		faktura = self.hfb_faktura(data="2026-11-02")
		self._proba_online(faktura, state="error")
		faktura.write({"ksef_offline_mode": "offline24", "ksef_offline_reason": "Brak dostępu"})
		with freeze_time("2026-11-03 09:00:00"):
			faktura.action_issue_ksef_offline()
			faktura._ksef_aktualizuj_termin_doslania()
			faktura._ksef_aktualizuj_termin_doslania()		# drugi przebieg - bez drugiego zadania
		zadania = faktura.activity_ids.filtered(lambda a: "mija dziś" in (a.summary or ""))
		self.assertEqual(len(zadania), 1)
		self.assertFalse(faktura.ksef_termin_przekroczony)

	def test_migracja_logow_w_bledzie(self):
		_faktura, log = self._offline_pending()
		log.write({"state": "error", "ksef_operation": "failed", "ksef_next_execution": fields.Datetime.now(),
			"provider_message": "Max retries (3) exceeded: Brak połączenia"})
		_faktura2, czeka = self._offline_pending()
		czeka.ksef_next_execution = fields.Datetime.now()		# log sprzed 2.53 - wysyłany od razu przez kolejkę
		sciezka = file_path(f"{MODULE}/migrations/{self.MIGRACJA.rsplit('.', 2)[0]}.2.53/post-migrate.py")
		spec = importlib.util.spec_from_file_location("hfb_migracja_253", sciezka)
		migracja = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(migracja)
		migracja.migrate(self.env.cr, "2.52")
		self.assertEqual(log.state, "offline_pending")
		self.assertFalse(czeka.ksef_next_execution)


# Dziedziczymy przygotowanie i pomocnicze metody TestTrybOffline, ale nie jego testy (nie uruchamiać ich drugi raz)
for _nazwa in [n for n in vars(TestTrybOffline) if n.startswith("test_") and n not in vars(TestKolejkaOffline)]:
	setattr(TestKolejkaOffline, _nazwa, None)
