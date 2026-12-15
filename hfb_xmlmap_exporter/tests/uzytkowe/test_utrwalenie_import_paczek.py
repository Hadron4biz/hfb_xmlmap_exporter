# -*- coding: utf-8 -*-
"""
Testy utrwalające przed importem faktur paczkami (#32). Utrwalają OBECNE zachowanie miejsc, które #32
wydzieli albo zmieni:

- szyfrowanie klucza sesji w `open_session` (AES-256 + IV, klucz szyfrowany kluczem MF RSA-OAEP SHA-256) –
  wydzielenie do metody wspólnej (sesja i paczka) nie może zmienić żądania ani zapisu w logu;
- `restore_invoice`: do 2.79 wymaga tokenu (log bez tokenu – logowanie); od 2.80 (#32, decyzja 3) z XML bez
  logowania, bez XML – jak dotąd (zmiana wprowadzona);
- kolejka: do 2.79 według daty utworzenia, najwyżej 20 kandydatów, przebieg kończy się po 5 udanych krokach; od 2.80 (#32, sekcja 11.3) pierwszeństwo wysyłki,
  odtworzenia najwyżej 10 (zmiana wprowadzona);
- `_make_request` z pełnym adresem innego hosta: do 2.78 dokleja token dostępu i liczy wywołanie w limitach;
  od 2.79 (#32, krok 5) – bez tokenu i poza limitami (części paczki z magazynu MF; zmiana wprowadzona).

Testy oznaczone „zmiana zamierzona” zostaną przepisane razem ze zmianą (w commicie – które i dlaczego).
Wartości tokenów i kluczy – testowe.
"""
import base64
import datetime
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from odoo import fields
from odoo.tests import tagged

from ..common import binarne
from .test_wywolania_http import AtrapaHttp, KsefHttpCommon, Odp


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestUtrwalenieImportPaczek(KsefHttpCommon):

	def _wazny_token(self):
		self.log.write({"ksef_access_token": "WAZNY-ACCESS",
			"ksef_access_token_valid_until": fields.Datetime.now() + datetime.timedelta(minutes=30)})

	# ------------------------------------------------------------------ szyfrowanie klucza sesji

	def test_open_session_klucz_aes_zaszyfrowany_kluczem_mf(self):
		self._wazny_token()
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/sessions/online")] = [Odp({
			"referenceNumber": "20261215-SO-0000000001-01", "validUntil": "2026-12-15T12:00:00+00:00"})]
		with self._siec(atrapa):
			wynik = self._serwis().open_session()
		self.assertTrue(wynik["success"], wynik)
		self.assertEqual([w["sciezka"] for w in atrapa.wywolania],
			["/security/public-key-certificates", "/sessions/online"])
		zadanie = atrapa.wywolania[-1]
		self.assertEqual(zadanie["naglowki"].get("Authorization"), "Bearer WAZNY-ACCESS")
		cialo = zadanie["json"]
		self.assertEqual(cialo["formCode"], {"systemCode": "FA (3)", "schemaVersion": "1-0E", "value": "FA"})
		klucz = atrapa.ksef.klucz_mf.decrypt(base64.b64decode(cialo["encryption"]["encryptedSymmetricKey"]),
			padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
		iv = base64.b64decode(cialo["encryption"]["initializationVector"])
		self.assertEqual((len(klucz), len(iv)), (32, 16))
		# w logu ten sam klucz i IV (pole Binary – bajty jak w send_invoice), numer sesji i ważność
		self.assertEqual(self.log.ksef_session_key.content, klucz)
		self.assertEqual(self.log.ksef_session_iv.content, iv)
		self.assertEqual(self.log.ksef_session_token, "20261215-SO-0000000001-01")
		self.assertEqual(self.log.ksef_session_valid_until, datetime.datetime(2026, 12, 15, 12, 0, 0))

	def test_open_session_nowy_klucz_przy_kazdej_sesji(self):
		self._wazny_token()
		klucze = []
		for _i in range(2):
			atrapa = AtrapaHttp()
			atrapa.odpowiedzi[("POST", "/sessions/online")] = [Odp({"referenceNumber": "R", "validUntil": None})]
			with self._siec(atrapa):
				self._serwis().open_session()
			klucze.append((self.log.ksef_session_key.content, self.log.ksef_session_iv.content))
		self.assertNotEqual(klucze[0][0], klucze[1][0])
		self.assertNotEqual(klucze[0][1], klucze[1][1])

	# ------------------------------------------------------------------ restore_invoice a token

	def _restore(self, xml):
		self.log.write({"direction": "import", "ksef_operation": "restore_invoice", "ksef_status": "pending",
			"ksef_access_token": False, "ksef_refresh_token": False,
			"file_data": binarne(b"<Faktura/>") if xml else False, "file_name": "KSeF.xml" if xml else False})
		atrapa = AtrapaHttp()
		Klasa = type(self.log)
		with self._siec(atrapa), patch.object(self.env.cr, "commit", lambda: None), \
				patch.object(Klasa, "_execute_ksef_python_operation", lambda s, provider: {"success": True}):
			wynik = self.log._execute_import_operation("restore_invoice")
		return wynik, atrapa

	def test_restore_invoice_z_xml_bez_logowania(self):
		"""Zmiana zamierzona – wprowadzona w 20.0.2.80 (#32, decyzja 3): odtworzenie z pobranym już XML (lista albo
		paczka) bez logowania do KSeF. Dotąd: log bez tokenu przełączany na logowanie („auth”)."""
		wynik, atrapa = self._restore(xml=True)
		self.assertEqual(wynik, {"success": True})
		self.assertEqual((self.log.ksef_operation, self.log.ksef_status), ("completed", "success"))
		self.assertEqual(atrapa.wywolania, [])

	def test_restore_invoice_bez_xml_bez_tokenu_przechodzi_na_logowanie(self):
		"""Bez XML – jak dotąd: przełączenie na logowanie."""
		wynik, atrapa = self._restore(xml=False)
		self.assertEqual(wynik, {"success": False, "requires_auth": True})
		self.assertEqual((self.log.ksef_operation, self.log.ksef_status), ("auth", "pending"))
		self.assertEqual(atrapa.wywolania, [])

	# ------------------------------------------------------------------ kolejka

	def test_kolejka_pierwszenstwo_wysylki_odtworzenia_najwyzej_10(self):
		"""Zmiana zamierzona – wprowadzona w 20.0.2.80 (#32, sekcja 11.3): odtworzenia faktur z importu tylko na wolne
		miejsca przebiegu, najwyżej 10; pozostałe logi najpierw. Dotąd: według daty utworzenia, najwyżej 20."""
		Log = self.env["communication.log"].sudo()
		termin = fields.Datetime.now() - datetime.timedelta(minutes=1)
		wspolne = {"company_id": self.env.company.id, "provider_id": self.provider.id, "ksef_status": "pending",
			"ksef_next_execution": termin}
		odtworzenia = Log.create([dict(wspolne, direction="import", ksef_operation="restore_invoice")
			for _i in range(21)])
		wysylki = Log.create([dict(wspolne, direction="export", ksef_operation="send_invoice") for _i in range(5)])
		poczatek = fields.Datetime.now() - datetime.timedelta(hours=1)
		# odtworzenia starsze niż wysyłki – mimo to wysyłki pierwsze
		for nr, log in enumerate(odtworzenia + wysylki):
			self.env.cr.execute("UPDATE communication_log SET create_date = %s WHERE id = %s",
				[poczatek + datetime.timedelta(seconds=nr), log.id])
		self.env.invalidate_all()
		# wybór kandydatów: krok „nieudany” – pętla przechodzi przez wszystkich (udane kończą przebieg po 5)
		moje = [i for i in self._przebieg(Log, udany=False) if i in (odtworzenia + wysylki).ids]
		self.assertEqual(moje[:5], wysylki.ids)
		self.assertEqual(moje[5:], odtworzenia.ids[:10])		# od najstarszego, najwyżej 10
		# udane kroki: przebieg kończy się po 5 – same wysyłki
		self.env.invalidate_all()
		moje = [i for i in self._przebieg(Log, udany=True) if i in (odtworzenia + wysylki).ids]
		self.assertEqual(moje, wysylki.ids)

	def _przebieg(self, Log, udany):
		kolejnosc = []
		Klasa = type(Log)
		with patch.object(Klasa, "_acquire_db_lock", lambda s: True), \
				patch.object(Klasa, "_process_single_ksef_step", lambda s: kolejnosc.append(s.id) or udany), \
				patch.object(self.env.cr, "commit", lambda: None):
			Log._cron_process_ksef_queue()
		return kolejnosc

	def test_kolejka_bez_wysylek_najwyzej_10_odtworzen(self):
		Log = self.env["communication.log"].sudo()
		Log.create([{"company_id": self.env.company.id, "provider_id": self.provider.id,
			"direction": "import", "ksef_operation": "restore_invoice", "ksef_status": "pending",
			"ksef_next_execution": fields.Datetime.now() - datetime.timedelta(minutes=1)} for _i in range(21)])
		kolejnosc = self._przebieg(Log, udany=False)
		self.assertEqual(len(Log.browse(kolejnosc).filtered(lambda l: l.ksef_operation == "restore_invoice")), 10)
		self.assertEqual(len(self._przebieg(Log, udany=True)), 5)		# udane: najwyżej 5 na przebieg

	# ------------------------------------------------------------------ żądanie do innego hosta

	def test_make_request_inny_host_bez_tokenu_i_poza_limitem(self):
		"""Zmiana zamierzona – wprowadzona w 20.0.2.79 (#32, krok 5): adres spoza API KSeF (część paczki w magazynie
		MF) bez tokenu i poza limitami API (ksef-docs: link do części nie wymaga tokenu, nie podlega limitom).
		Dotąd: token dostępu w nagłówku i wywołanie w grupie „pozostale”."""
		self._wazny_token()
		adres = "https://magazyn.example/storage/paczka-1.zip.aes?sv=1&sig=TESTOWY"
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/storage/paczka-1.zip.aes")] = [Odp(None, tekst="DANE")]
		with self._siec(atrapa):
			odpowiedz = self._serwis()._make_request("GET", adres)
		self.assertEqual(odpowiedz.content, b"DANE")
		self.assertEqual(atrapa.wywolania[0]["url"], adres)
		self.assertIsNone(atrapa.wywolania[0]["naglowki"].get("Authorization"))
		self.assertFalse(self.env["ksef.api.wywolanie"].sudo().search([]))
		# adres API KSeF – jak dotąd: token i limit
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/invoices/exports/R1")] = [Odp({"status": {"code": 100}})]
		with self._siec(atrapa):
			self._serwis()._make_request("GET", "/invoices/exports/R1")
		self.assertEqual(atrapa.wywolania[0]["naglowki"].get("Authorization"), "Bearer WAZNY-ACCESS")
		self.assertEqual(self.env["ksef.api.wywolanie"].sudo().search([]).grupa, "eksport_status")
