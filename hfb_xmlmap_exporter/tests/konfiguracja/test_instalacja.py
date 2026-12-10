from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestInstalacja(TransactionCase):
	"""Dane dostarczane przez moduł po instalacji.

	Uwaga: data/communication_provider_data.xml jest wykomentowany w manifeście -
	instalacja nie tworzy providerów (konfiguruje je wdrożeniowiec).
	"""

	def test_zadania_cykliczne_po_instalacji(self):
		"""Stan po instalacji: zadania KSeF wyłączone, import z katalogu włączony.

		Zmiana tego stanu to decyzja wdrożeniowa - test pilnuje, żeby nie zmieniła się przypadkiem.
		"""
		wylaczone = (
			"cron_process_ksef_queue",
			"ir_cron_ksef_schedule_import_list",
			"ir_cron_ksef_environment_check",
			"ir_cron_ksef_daily_report",
			"ir_cron_ksef_monitor_failures",
			"ir_cron_ksef_latarnia_init",
			"ir_cron_ksef_latarnia_process",
		)
		for xmlid in wylaczone:
			with self.subTest(xmlid=xmlid):
				cron = self.env.ref(f"hfb_xmlmap_exporter.{xmlid}")
				self.assertFalse(cron.active)
		self.assertTrue(self.env.ref("hfb_xmlmap_exporter.ir_cron_localdir_import").active)
		# 2.45: monitor offline domyślnie włączony - bez niego faktury offline nie są dosyłane
		self.assertTrue(self.env.ref("hfb_xmlmap_exporter.ir_cron_ksef_offline_monitor").active)
