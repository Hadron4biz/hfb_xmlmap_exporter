# -*- coding: utf-8 -*-
"""
Dane wrażliwe w logu komunikacji (2.68): token dostępu w „Danych technicznych KSeF” tylko jako skrót,
podpis w linku do pobrania UPO (upoDownloadUrl – SAS, parametr `sig`) ukryty w podglądzie payloadu
i w logu serwera, tokeny usuwane z logu po zakończeniu (completed/failed). Wartości tokenów – fikcyjne.
"""
import json

from lxml import etree

from odoo.tests import tagged

from .test_wywolania_http import KsefHttpCommon

JWT = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJURVNUIn0.c2lnbmF0dXJhLWZpa2N5am5hLXRlc3Q"
SIG = "FiKcYjNyPoDpIs%2FTeSt%3D"
UPO_URL = ("https://api-test.ksef.mf.gov.pl/storage/02/upo.xml?skoid=1&sktid=2&sv=2025-01-05"
	f"&se=2026-12-16T21%3A44%3A55Z&sr=b&sp=r&sig={SIG}")


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestDaneWrazliweLogu(KsefHttpCommon):

	def test_formularz_bez_pelnego_tokenu(self):
		# definicja widoku (zakładka „Dane techniczne KSeF” jest ograniczona do grupy administratorów XET)
		arch = self.env.ref("hfb_xmlmap_exporter.view_communication_log_form").arch
		pola = [f.get("name") for f in etree.fromstring(arch.encode()).xpath("//field")]
		self.assertNotIn("ksef_access_token", pola)
		self.assertNotIn("ksef_refresh_token", pola)
		self.assertIn("ksef_access_token_podglad", pola)

	def test_skrot_tokenu_dostepu(self):
		self.log.write({"ksef_access_token": JWT})
		podglad = self.log.ksef_access_token_podglad
		self.assertTrue(podglad.startswith(JWT[:4] + "…" + JWT[-4:]), podglad)
		self.assertIn(f"({len(JWT)} zn.)", podglad)
		self.assertNotIn(JWT, podglad)
		self.log.write({"ksef_access_token": False})
		self.assertFalse(self.log.ksef_access_token_podglad)

	def test_podpis_linku_upo_ukryty(self):
		from ...models.ksef_secrets import mask_preview, mask_text
		odpowiedz = json.dumps({"ksefNumber": "3313130851-20261214-ABCDEF-01", "upoDownloadUrl": UPO_URL,
			"upoDownloadUrlExpirationDate": "2026-12-16T21:44:55+00:00"})
		self.log.write({"payload_response": odpowiedz})
		podglad = self.log.payload_response_podglad
		self.assertNotIn(SIG, podglad)
		self.assertIn("&sig=***", podglad)
		self.assertIn("skoid=1&sktid=2", podglad)				# reszta adresu czytelna
		self.assertIn("2026-12-16T21:44:55+00:00", podglad)
		self.assertNotIn(SIG, mask_text(odpowiedz))			# log serwera
		self.assertNotIn(SIG, mask_preview(json.dumps({"tekst": f"pobierz: {UPO_URL}"})))

	def _kontekst(self):
		return json.dumps({"tokens": {"accessToken": {"token": JWT}, "refreshToken": {"token": JWT}},
			"sessionReferenceNumber": "20261214-SO-1A"})

	def test_tokeny_usuwane_po_zakonczeniu(self):
		for operacja in ("completed", "failed"):
			with self.subTest(operacja=operacja):
				self.log.write({"ksef_operation": "send_invoice", "ksef_access_token": JWT,
					"ksef_refresh_token": JWT, "payload_context": self._kontekst(),
					"session_runtime": self._kontekst()})
				self.log.write({"ksef_operation": operacja})
				self.assertFalse(self.log.ksef_access_token)
				self.assertFalse(self.log.ksef_refresh_token)
				for pole in ("payload_context", "session_runtime"):
					dane = json.loads(self.log[pole])
					self.assertNotIn("tokens", dane)
					self.assertEqual(dane["sessionReferenceNumber"], "20261214-SO-1A")

	def test_tokeny_zostaja_w_trakcie(self):
		self.log.write({"ksef_operation": "send_invoice", "ksef_access_token": JWT, "payload_context": self._kontekst()})
		self.log.write({"ksef_operation": "check_status"})
		self.assertEqual(self.log.ksef_access_token, JWT)
		self.assertIn("tokens", json.loads(self.log.payload_context))

	def test_migracja_czysci_zakonczone_logi(self):
		import importlib.util
		import os
		sciezka = os.path.join(os.path.dirname(__file__), "..", "..", "migrations", "19.0.2.68", "post-migrate.py")
		spec = importlib.util.spec_from_file_location("migracja_2_73", sciezka)
		migracja = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(migracja)
		# zakończony log z tokenami sprzed 2.68 (zapis z pominięciem czyszczenia)
		self.env.cr.execute("UPDATE communication_log SET ksef_operation = 'completed', ksef_access_token = %s, "
			"payload_context = %s WHERE id = %s", [JWT, self._kontekst(), self.log.id])
		self.env.invalidate_all()
		trwajacy = self.log.copy({"ksef_operation": "check_status"})
		trwajacy.ksef_access_token = JWT
		migracja.migrate(self.env.cr, "19.0.2.67")
		self.env.invalidate_all()
		self.assertFalse(self.log.ksef_access_token)
		self.assertNotIn("tokens", json.loads(self.log.payload_context))
		self.assertEqual(trwajacy.ksef_access_token, JWT)
