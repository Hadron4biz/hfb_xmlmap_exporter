from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import tagged

from ...models.communication_provider_ksef_apiservice import ProviderKsefApiService
from .test_tryb_offline import TestTrybOffline


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestKorektaTechniczna(TestTrybOffline):
	"""Korekta techniczna faktury offline odrzuconej przez KSeF (#27, etap 6, 2.54; offline/korekta-techniczna.md)
	oraz wysyłka logów offline przez backend Python (offlineMode, hashOfCorrectedInvoice)."""

	def _odrzucona(self):
		faktura, log = self._offline_pending()
		faktura.xml_export_template_id.sudo().provider_id = self.provider	# korekta generuje XML z szablonu
		log.mark_error("KSeF error 330: Faktura odrzucona")
		faktura.invalidate_recordset()
		return faktura, log

	def _korekta(self, faktura, hash_odrzuconego="hash-odrzuconego-xml"):
		"""Odrzucony XML różny od obecnego (przyczyna usunięta, np. w szablonie) - korekta przez kreator."""
		faktura.ksef_log_id.ksef_invoice_hash = hash_odrzuconego
		kreator = self.env["ksef.korekta.techniczna.wizard"].create({"move_id": faktura.id, "potwierdzenie": True})
		kreator.action_confirm()
		return faktura.ksef_log_id

	def test_przycisk_tylko_po_odrzuceniu(self):
		faktura, log = self._offline_pending()
		self.assertFalse(faktura.ksef_korekta_techniczna_mozliwa, "Oczekuje na dosłanie - bez korekty")
		log.mark_error("KSeF error 330: Faktura odrzucona")
		faktura.invalidate_recordset()
		self.assertTrue(faktura.ksef_korekta_techniczna_mozliwa)
		faktura.ksef_number = "1234567890-20261102-0100A0B0C0D0-E1"
		self.assertFalse(faktura.ksef_korekta_techniczna_mozliwa, "Faktura z numerem KSeF - bez korekty")

	def test_bez_korekty_po_wyczerpaniu_prob(self):
		faktura, log = self._offline_pending()
		log.mark_error("KSeF failed after 3 retries: Brak połączenia")
		faktura.invalidate_recordset()
		self.assertFalse(faktura.ksef_korekta_techniczna_mozliwa)

	def test_bez_korekty_dla_faktury_online(self):
		faktura = self.hfb_faktura()
		log = self._proba_online(faktura, state="error")
		faktura.ksef_log_id = log
		self.assertFalse(faktura.ksef_korekta_techniczna_mozliwa)

	def test_kreator_wymaga_potwierdzenia(self):
		faktura, log = self._odrzucona()
		kreator = self.env["ksef.korekta.techniczna.wizard"].create({"move_id": faktura.id})
		self.assertIn("330", kreator.przyczyna)
		self.assertEqual(kreator.hash_pierwotny, log.ksef_invoice_hash)
		with self.assertRaises(UserError):
			kreator.action_confirm()

	def test_wymaga_weryfikacji(self):
		faktura, _log = self._odrzucona()
		faktura.xsd_validation_state = "none"
		with self.assertRaises(UserError):
			faktura.action_open_ksef_korekta_techniczna_wizard()

	def test_identyczny_xml_zatrzymany(self):
		faktura, log = self._odrzucona()
		with self.assertRaisesRegex(UserError, "identyczny"):
			faktura.action_ksef_korekta_techniczna()
		self.assertEqual(faktura.ksef_log_id, log)
		self.assertEqual(log.state, "error")

	def test_korekta_nowy_log_pod_monitorem(self):
		faktura, log = self._odrzucona()
		pierwotny = log.ksef_invoice_hash
		self.assertTrue(pierwotny)
		nowy = self._korekta(faktura)
		self.assertNotEqual(nowy, log)
		self.assertEqual(log.state, "superseded")
		self.assertEqual(nowy.state, "offline_pending")
		self.assertFalse(nowy.ksef_next_execution, "Czeka na monitor offline (2.53)")
		self.assertEqual(nowy.context_json["hash_of_corrected_invoice"], "hash-odrzuconego-xml")
		self.assertEqual(nowy.context_json["offline_mode"], "offline24")
		self.assertIn("Korekta techniczna", " ".join(faktura.message_ids.mapped("body")))
		self.assertFalse(faktura.ksef_korekta_techniczna_mozliwa, "Korekta w toku")

	def test_kolejna_korekta_wskazuje_pierwotna(self):
		faktura, _log = self._odrzucona()
		pierwsza = self._korekta(faktura)
		pierwsza.mark_error("KSeF error 330: Faktura odrzucona")
		faktura.invalidate_recordset()
		self.assertTrue(faktura.ksef_korekta_techniczna_mozliwa)
		druga = self._korekta(faktura, hash_odrzuconego="hash-pierwszej-korekty")
		self.assertEqual(druga.context_json["hash_of_corrected_invoice"], "hash-odrzuconego-xml")

	def test_payload_korekty(self):
		faktura, _log = self._odrzucona()
		nowy = self._korekta(faktura)
		serwis = object.__new__(ProviderKsefApiService)
		serwis.log = nowy
		payload = serwis._extend_send_invoice_payload({"invoiceHash": "x"})
		self.assertIs(payload.get("offlineMode"), True)
		self.assertEqual(payload.get("hashOfCorrectedInvoice"), "hash-odrzuconego-xml")

	def test_payload_doslania_bez_hashu_korekty(self):
		faktura, log = self._offline_pending()
		serwis = object.__new__(ProviderKsefApiService)
		serwis.log = log
		payload = serwis._extend_send_invoice_payload({"invoiceHash": "x"})
		self.assertIs(payload.get("offlineMode"), True)
		self.assertNotIn("hashOfCorrectedInvoice", payload)

	def test_log_offline_przez_backend_python(self):
		"""Konfiguracja z backendem Java: log offline idzie przez backend Python, zwykła wysyłka - przez Java."""
		self.assertEqual(self.konfiguracja.api_backend, "java")
		_faktura, log_offline = self._offline_pending()
		online = self._proba_online(self.hfb_faktura())
		wywolania = []
		Log = type(self.Log)
		with patch.object(Log, "_process_python_flow", lambda log: wywolania.append(("python", log.id)) or {}, create=True), \
				patch.object(Log, "_process_java_flow", lambda log: wywolania.append(("java", log.id)) or {}, create=True):
			log_offline._process_single_ksef_step()
			online._process_single_ksef_step()
		self.assertEqual(wywolania, [("python", log_offline.id), ("java", online.id)])


# Dziedziczymy przygotowanie i pomocnicze metody TestTrybOffline, ale nie jego testy (nie uruchamiać ich drugi raz)
for _nazwa in [n for n in vars(TestTrybOffline) if n.startswith("test_") and n not in vars(TestKorektaTechniczna)]:
	setattr(TestKorektaTechniczna, _nazwa, None)
