# -*- coding: utf-8 -*-
"""
Import faktur paczkami (#32) – krok 3: ustawienie „Tryb importu” i zlecenie paczki.

- tryb domyślny interaktywny, parametry zadania bez zmian; tryb paczek zapisany w parametrach zadania;
- etap 1 zadania `import_list` w trybie paczek: `POST /invoices/exports` (klucz AES zaszyfrowany kluczem MF,
  filtr jak dla listy), numer paczki i klucz w logu, zadanie odłożone o minutę – nie kończy się;
- błąd zlecenia: bez numeru i klucza, błąd jak przy liście.

Krok 4 – sprawdzanie przygotowania paczki (`GET /invoices/exports/{numer}`, kody statusu z ksef-docs):
100 – odłożenie z odstępem 1, 2, 4, 8, 10 min; 200 bez faktur – koniec, znacznik pobrania; 420 – koniec bez
błędu, znacznik bez zmian; 210/415/500/550 – nowe zlecenie z nowym kluczem (najwyżej 3); odpowiedź w logu bez
adresów części (podpisane linki).

Krok 5 – pobranie paczki (`TestImportPaczkiPobranie`): sprawdzenie miejsca przed pobraniem i po złożeniu
(brak – koniec bez ponawiania, komunikat, pliki i klucz usunięte, znacznik bez zmian); jedna część na wykonanie,
bez tokenu i poza limitami API, odszyfrowanie strumieniowe do jednego ZIP; skróty części; wznowienie po
przerwaniu w połowie części; kontrola archiwum (nazwy, typy, liczba, zgodność z `_metadata.json`).

Krok 6 – zlecenia z paczki i zamknięcie: zlecenia `restore_invoice` z XML porcjami, deduplikacja, postęp
w kontekście (utracony – od początku bez podwójnych zleceń), znacznik i kontynuacja przy paczce uciętej, pliki
i klucz usunięte; sprzątanie katalogów zakończonych zadań.
Wartości tokenów i kluczy – testowe.
"""
import base64
import datetime
import hashlib
import io
import json
import os
import shutil
import tempfile
import zipfile
from collections import namedtuple
from urllib.parse import urlparse
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from odoo import fields
from odoo.tests import TransactionCase, tagged

from .test_token_ksef import API
from .test_wywolania_http import AtrapaHttp, KsefHttpCommon, Odp

NUMER = "20261215-EH-1B6C9EB000-4B15D3AEB9-89"


class PaczkiCommon(KsefHttpCommon):
	"""Log zadania importu listy z ważnym tokenem; parametry z konfiguracji; wykonanie bez commitu."""

	def setUp(self):
		super().setUp()
		self.log.write({
			"direction": "import", "ksef_operation": "import_list", "ksef_status": "pending",
			"ksef_access_token": "WAZNY-ACCESS",
			"ksef_access_token_valid_until": fields.Datetime.now() + datetime.timedelta(minutes=30),
		})

	def _params(self, tryb=None):
		self.konfiguracja.write({"import_subject_type": "SUBJECT2", "import_days_back": 3,
			**({"import_mode": tryb} if tryb else {})})
		return self.log._ksef_import_params(self.konfiguracja)

	def _wykonaj(self, atrapa):
		with self._siec(atrapa), patch.object(self.env.cr, "commit", lambda: None):
			return self.log._execute_import_operation("import_list")


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestImportPaczki(PaczkiCommon):
	"""Krok 3: ustawienie „Tryb importu” i zlecenie paczki."""

	# ------------------------------------------------------------------ ustawienie i parametry

	def test_tryb_domyslny_interaktywny_parametry_bez_trybu(self):
		nowa = self.env["communication.provider.ksef"].sudo().create({"name": "Nowa", "code": "ksef_nowa"})
		self.assertEqual(nowa.import_mode, "interactive")
		params = self._params()
		self.assertNotIn("mode", params)
		self.log.ksef_import_params = params
		self.assertFalse(self.log._ksef_import_paczkami())

	def test_tryb_paczek_w_parametrach_zadania(self):
		params = self._params("package")
		self.assertEqual(params["mode"], "package")
		self.assertTrue(self.log._ksef_import_params_valid(params))
		self.log.ksef_import_params = params
		self.assertTrue(self.log._ksef_import_paczkami())
		# zmiana ustawienia po zaplanowaniu nie zmienia trybu zadania
		self.konfiguracja.import_mode = "interactive"
		self.assertTrue(self.log._ksef_import_paczkami())

	def test_tryb_interaktywny_nie_zleca_paczki(self):
		self.log.ksef_import_params = self._params()
		with patch.object(type(self.log), "_process_import_list", lambda s, serwis: {"success": True}), \
				patch.object(type(self.log), "_process_import_export",
					side_effect=AssertionError("tryb paczek w zadaniu interaktywnym")):
			self._wykonaj(AtrapaHttp())

	# ------------------------------------------------------------------ zlecenie paczki

	def test_zlecenie_paczki_i_odlozenie(self):
		self.log.ksef_import_params = self._params("package")
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/invoices/exports")] = [Odp({"referenceNumber": NUMER}, kod=201)]

		wynik = self._wykonaj(atrapa)

		self.assertEqual(wynik, {"success": True, "deferred": True})
		self.assertEqual([w["sciezka"] for w in atrapa.wywolania],
			["/security/public-key-certificates", "/invoices/exports"])
		zadanie = atrapa.wywolania[-1]
		self.assertEqual(zadanie["naglowki"].get("Authorization"), "Bearer WAZNY-ACCESS")
		cialo = zadanie["json"]
		params = self.log.ksef_import_params
		self.assertEqual(cialo["filters"], {
			"subjectType": "Subject2",
			"dateRange": {"dateType": "PermanentStorage", "from": params["date_from"], "to": params["date_to"],
				"restrictToPermanentStorageHwmDate": True},
		})
		klucz = atrapa.ksef.klucz_mf.decrypt(base64.b64decode(cialo["encryption"]["encryptedSymmetricKey"]),
			padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
		iv = base64.b64decode(cialo["encryption"]["initializationVector"])
		self.assertEqual((len(klucz), len(iv)), (32, 16))

		# log: numer paczki, klucz do odszyfrowania części; zadanie nie kończy się – czeka na kolejny etap
		self.assertEqual(self.log.ksef_reference_number, NUMER)
		self.assertEqual(base64.b64decode(self.log.ksef_session_key), klucz)
		self.assertEqual(base64.b64decode(self.log.ksef_session_iv), iv)
		self.assertEqual((self.log.ksef_operation, self.log.ksef_status, self.log.is_processing),
			("import_list", "waiting_delay", False))
		self._okolo(self.log.ksef_next_execution, 60)
		self.assertIn(NUMER, self.log.provider_message)
		self.assertIn("sprawdzenie przygotowania", self.log.provider_message)
		# żądanie w logu bez klucza
		self.assertEqual(json.loads(self.log.payload_request), {"filters": cialo["filters"]})
		self.assertNotIn(cialo["encryption"]["encryptedSymmetricKey"], self.log.payload_request or "")
		# wywołanie policzone w grupie limitów „eksport”
		wpis = self.env["ksef.api.wywolanie"].sudo().search([("grupa", "=", "eksport")])
		self.assertEqual(len(wpis), 1)

	def test_kolejka_nie_konczy_odlozonego_zadania(self):
		"""Przez kolejkę (`_process_single_ksef_step` → `_process_import_flow`), nie tylko `_execute_import_operation`:
		odłożony etap nie przestawia zadania na kolejną operację sekwencji (`completed`). Błąd z testu na KSeF TE."""
		self.log.ksef_import_params = self._params("package")
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/invoices/exports")] = [Odp({"referenceNumber": NUMER}, kod=201)]
		with self._siec(atrapa), patch.object(self.env.cr, "commit", lambda: None):
			self.log._process_single_ksef_step()
		self.assertEqual((self.log.ksef_operation, self.log.ksef_status), ("import_list", "waiting_delay"))
		self.assertEqual(self.log.ksef_reference_number, NUMER)

	def test_blad_zlecenia_bez_numeru_i_klucza(self):
		self.log.ksef_import_params = self._params("package")
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/invoices/exports")] = [Odp({"exception": "test"}, kod=400)]

		wynik = self._wykonaj(atrapa)

		self.assertFalse(wynik.get("success"))
		self.assertFalse(self.log.ksef_reference_number)
		self.assertFalse(self.log.ksef_session_key)
		self.assertEqual((self.log.state, self.log.ksef_status), ("error", "failed"))
		self.assertEqual(self.log.ksef_operation, "import_list")


URL_CZESCI = "https://magazyn.example/storage/paczka-001.zip.aes?sv=1&sig=TESTOWY-PODPIS"
HWM = "2026-12-15T09:30:00+00:00"


def _status(kod, opis="test", paczka=None):
	return Odp({"status": {"code": kod, "description": opis}, **({"package": paczka} if paczka else {})})


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestImportPaczkiStatus(PaczkiCommon):
	"""Krok 4: zadanie z numerem paczki – status przygotowania."""

	def setUp(self):
		super().setUp()
		self.log.write({
			"ksef_import_params": self._params("package"),
			"ksef_reference_number": NUMER,
			"ksef_session_key": base64.b64encode(b"k" * 32).decode(),
			"ksef_session_iv": base64.b64encode(b"i" * 16).decode(),
		})
		self.konfiguracja.write({"import_ksef_hwm_date": datetime.datetime(2026, 12, 1, 0, 0, 0),
			"import_ksef_resume_date": datetime.datetime(2026, 12, 2, 0, 0, 0)})
		self.sciezka = "/invoices/exports/" + NUMER

	def _sprawdz(self, *odpowiedzi):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", self.sciezka)] = list(odpowiedzi)
		wynik = self._wykonaj(atrapa)
		return wynik, atrapa

	def test_w_przygotowaniu_odstepy_rosnace(self):
		odstepy = []
		for _i in range(6):
			wynik, atrapa = self._sprawdz(_status(100, "Eksport faktur w toku"))
			self.assertEqual(wynik, {"success": True, "deferred": True})
			self.assertEqual(atrapa.wywolania[-1]["naglowki"].get("Authorization"), "Bearer WAZNY-ACCESS")
			odstepy.append(round((self.log.ksef_next_execution - fields.Datetime.now()).total_seconds() / 60))
		self.assertEqual(odstepy, [1, 2, 4, 8, 10, 10])
		self.assertEqual((self.log.ksef_operation, self.log.ksef_status, self.log.ksef_reference_number),
			("import_list", "waiting_delay", NUMER))
		self.assertIn("Paczka w przygotowaniu", self.log.provider_message)
		self.assertEqual(self.log.ksef_api_status_code, 100)
		wpisy = self.env["ksef.api.wywolanie"].sudo().search([("grupa", "=", "eksport_status")])
		self.assertEqual(len(wpisy), 6)

	def test_gotowa_bez_faktur_konczy_i_przesuwa_znacznik(self):
		wynik, _a = self._sprawdz(_status(200, paczka={"invoiceCount": 0, "size": 0, "parts": [],
			"isTruncated": False, "permanentStorageHwmDate": HWM, "compressionType": "Zip"}))
		self.assertEqual(wynik, {"success": True})
		self.assertEqual((self.log.ksef_operation, self.log.ksef_status), ("completed", "success"))
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime.datetime(2026, 12, 15, 9, 30, 0))
		self.assertFalse(self.konfiguracja.import_ksef_resume_date)
		self.assertTrue(self.konfiguracja.import_last_success_date)
		self.assertFalse(self.log.ksef_session_key)
		self.assertFalse(self.log.ksef_session_iv)
		self.assertEqual((self.log.ksef_discovered_count, self.log.ksef_created_jobs), (0, 0))

	def test_420_brak_nowych_danych_bez_bledu_znacznik_bez_zmian(self):
		wynik, _a = self._sprawdz(_status(420, "Zakres filtrowania wykracza poza dostępny zakres danych"))
		self.assertEqual(wynik, {"success": True})
		self.assertEqual((self.log.ksef_operation, self.log.ksef_status), ("completed", "success"))
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime.datetime(2026, 12, 1, 0, 0, 0))
		self.assertFalse(self.konfiguracja.import_ksef_resume_date)
		self.assertFalse(self.log.ksef_session_key)
		self.assertIn("420", self.log.provider_message)

	def test_nowe_zlecenie_po_wygasnieciu_najwyzej_trzy(self):
		for kod in (210, 415, 550):
			wynik, _a = self._sprawdz(_status(kod))
			self.assertEqual(wynik, {"success": True, "deferred": True}, kod)
			self.assertFalse(self.log.ksef_reference_number)
			self.assertFalse(self.log.ksef_session_key)
			self.assertEqual(self.log.ksef_operation, "import_list")
			self._okolo(self.log.ksef_next_execution, 0)
			self.assertIn("nowe zlecenie", self.log.provider_message)
			# kolejne wykonanie: nowe zlecenie z nowym kluczem
			atrapa = AtrapaHttp()
			atrapa.odpowiedzi[("POST", "/invoices/exports")] = [Odp({"referenceNumber": NUMER}, kod=201)]
			self._wykonaj(atrapa)
			self.assertEqual(self.log.ksef_reference_number, NUMER)
			self.assertTrue(self.log.ksef_session_key)
		# czwarty raz – błąd
		wynik, _a = self._sprawdz(_status(500, "Nieznany błąd"))
		self.assertFalse(wynik.get("success"))
		self.assertEqual((self.log.state, self.log.ksef_status), ("error", "failed"))
		self.assertIn("wyczerpany limit ponownych zleceń", self.log.provider_message)

	def test_nieznany_status_blad(self):
		wynik, _a = self._sprawdz(_status(999, "Coś nowego"))
		self.assertFalse(wynik.get("success"))
		self.assertIn("Nieznany status paczki", self.log.provider_message)
		self.assertEqual(self.log.ksef_reference_number, NUMER)

	def test_liczniki_w_kontekscie_bez_naruszania_innych_kluczy(self):
		self.log.payload_context = json.dumps({"inny": 1})
		self._sprawdz(_status(100))
		kontekst = json.loads(self.log.payload_context)
		self.assertEqual(kontekst, {"inny": 1, "paczka": {"sprawdzenia": 1}})


PACZKA = "odoo.addons.hfb_xmlmap_exporter.models.ksef_paczka"
KLUCZ, IV = b"k" * 32, b"i" * 16
Dysk = namedtuple("Dysk", "total used free")


class OdpStrumien:
	"""Odpowiedź strumieniowa (części paczki) – iter_content blokami po 1000 B."""

	def __init__(self, dane, kod=200):
		self.status_code = kod
		self.ok = kod < 400
		self.headers = {}
		self._dane = dane
		self.zamknieta = False

	def iter_content(self, _rozmiar):
		for i in range(0, len(self._dane), 1000):
			yield self._dane[i:i + 1000]

	def close(self):
		self.zamknieta = True


def _szyfruj(dane):
	dop = sym_padding.PKCS7(128).padder()
	jawne = dop.update(dane) + dop.finalize()
	szyfr = Cipher(algorithms.AES(KLUCZ), modes.CBC(IV)).encryptor()
	return szyfr.update(jawne) + szyfr.finalize()


def _skrot(dane):
	return base64.b64encode(hashlib.sha256(dane).digest()).decode()


def _zip(faktury, metadane=None, dodatkowe=None):
	bufor = io.BytesIO()
	with zipfile.ZipFile(bufor, "w", zipfile.ZIP_DEFLATED) as z:
		z.writestr("_metadata.json", json.dumps(metadane if metadane is not None else
			{"invoices": [{"ksefNumber": n} for n in faktury]}))
		for numer, xml in faktury.items():
			z.writestr(numer + ".xml", xml)
		for nazwa, dane in (dodatkowe or {}).items():
			z.writestr(nazwa, dane)
	return bufor.getvalue()


def _czesci(dane, ile=2, liczba=None):
	"""Paczka KSeF z ZIP `dane` w `ile` częściach: (package, {ścieżka: zaszyfrowane bajty})."""
	krok = -(-len(dane) // ile)
	czesci, pliki = [], {}
	for i in range(ile):
		jawne = dane[i * krok:(i + 1) * krok]
		zaszyfr = _szyfruj(jawne)
		sciezka = "/storage/paczka-%03d.zip.aes" % (i + 1)
		pliki[sciezka] = zaszyfr
		czesci.append({"ordinalNumber": i + 1, "partName": "paczka-%03d.zip.aes" % (i + 1), "method": "GET",
			"url": "https://magazyn.example%s?sv=1&sig=TESTOWY-PODPIS" % sciezka, "partSize": len(jawne),
			"partHash": _skrot(jawne), "encryptedPartSize": len(zaszyfr), "encryptedPartHash": _skrot(zaszyfr),
			"expirationDate": "2026-12-15T11:00:00+00:00"})
	return {"invoiceCount": liczba, "size": len(dane), "parts": czesci, "isTruncated": False,
		"permanentStorageHwmDate": HWM, "compressionType": "Zip"}, pliki


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestImportPaczkiPobranie(PaczkiCommon):
	"""Krok 5: pobranie gotowej paczki – miejsce, części, kontrola archiwum."""

	FAKTURY = {"5265877635-20261215-0100A0B0C0D0-01": b"<Faktura>1</Faktura>" * 200,
		"5265877635-20261215-0200A0B0C0D0-02": b"<Faktura>2</Faktura>" * 200}

	def setUp(self):
		super().setUp()
		self.log.write({
			"ksef_import_params": self._params("package"),
			"ksef_reference_number": NUMER,
			"ksef_session_key": base64.b64encode(KLUCZ).decode(),
			"ksef_session_iv": base64.b64encode(IV).decode(),
		})
		self.konfiguracja.write({"import_ksef_hwm_date": datetime.datetime(2026, 12, 1, 0, 0, 0)})
		self.korzen = tempfile.mkdtemp(prefix="ksef_paczki_test_")
		self.addCleanup(shutil.rmtree, self.korzen, ignore_errors=True)
		for p in (patch(PACZKA + ".katalog_glowny", return_value=self.korzen),
				patch(PACZKA + ".shutil.disk_usage", side_effect=lambda _s: Dysk(0, 0, self.wolne))):
			p.start()
			self.addCleanup(p.stop)
		self.wolne = 100 * 1024 ** 3
		self.kat = os.path.join(self.korzen, self.env.cr.dbname, str(self.log.id))
		self.dane = _zip(self.FAKTURY)
		self.paczka, self.pliki = _czesci(self.dane, 2, liczba=len(self.FAKTURY))

	def _krok(self, paczka=None, pliki=None):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/invoices/exports/" + NUMER)] = [_status(200, paczka=paczka or self.paczka)]
		for sciezka, dane in (pliki or self.pliki).items():
			atrapa.odpowiedzi[("GET", sciezka)] = [OdpStrumien(dane)]
		wynik = self._wykonaj(atrapa)
		return wynik, atrapa

	def _zip_na_dysku(self):
		with open(os.path.join(self.kat, "paczka.zip"), "rb") as f:
			return f.read()

	def test_pobranie_czesci_i_kontrola(self):
		wynik, atrapa = self._krok()
		self.assertEqual(wynik, {"success": True, "deferred": True})
		self.assertIn("pobrano część 1/2", self.log.provider_message)
		self.assertEqual((self.log.ksef_operation, self.log.ksef_status), ("import_list", "waiting_delay"))
		self._okolo(self.log.ksef_next_execution, 0)
		czesc = [w for w in atrapa.wywolania if w["sciezka"].startswith("/storage/")]
		self.assertEqual(len(czesc), 1)
		self.assertIsNone(czesc[0]["naglowki"].get("Authorization"))		# bez tokenu
		self.assertTrue(czesc[0].get("url").startswith("https://magazyn.example/storage/paczka-001"))

		wynik, _a = self._krok()
		self.assertIn("pobrano część 2/2", self.log.provider_message)
		self.assertEqual(self._zip_na_dysku(), self.dane)

		wynik, atrapa = self._krok()
		self.assertEqual(wynik, {"success": True, "deferred": True})
		self.assertIn("pobrana i sprawdzona: 2 faktur", self.log.provider_message)
		self.assertFalse([w for w in atrapa.wywolania if w["sciezka"].startswith("/storage/")])
		# limity: tylko statusy paczki, części poza limitami
		grupy = set(self.env["ksef.api.wywolanie"].sudo().search([]).mapped("grupa"))
		self.assertEqual(grupy, {"eksport_status"})
		self.assertNotIn("TESTOWY-PODPIS", self.log.payload_response or "")
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime.datetime(2026, 12, 1, 0, 0, 0))

	def test_czesc_na_hoscie_api_bez_tokenu_i_poza_limitami(self):
		"""KSeF TE (#32, 2.87): link do części na tym samym hoście co API – dotąd `_make_request` rozpoznawał
		„poza API” po hoście, doklejał token i liczył limit; magazyn odrzucał żądanie (HTTP 403). Część zawsze
		bez tokenu i poza limitami (ksef-docs: „nie wymaga przesyłania tokenu”, „nie podlega limitom API”)."""
		host_api = urlparse(API).netloc
		paczka = json.loads(json.dumps(self.paczka))
		for czesc in paczka["parts"]:
			czesc["url"] = czesc["url"].replace("magazyn.example", host_api)
		wynik, atrapa = self._krok(paczka=paczka)
		self.assertEqual(wynik, {"success": True, "deferred": True})
		self.assertIn("pobrano część 1/2", self.log.provider_message)
		czesc = [w for w in atrapa.wywolania if w["sciezka"].startswith("/storage/")]
		self.assertEqual(len(czesc), 1)
		self.assertEqual(urlparse(czesc[0]["url"]).netloc, host_api)
		self.assertIsNone(czesc[0]["naglowki"].get("Authorization"))
		grupy = set(self.env["ksef.api.wywolanie"].sudo().search([]).mapped("grupa"))
		self.assertEqual(grupy, {"eksport_status"})

	def test_brak_miejsca_przed_pobraniem_koniec_bez_ponawiania(self):
		self.wolne = 1024 * 1024
		wynik, atrapa = self._krok()
		self.assertTrue(wynik.get("zakoncz"))
		self.assertEqual((self.log.state, self.log.ksef_status, self.log.ksef_operation),
			("error", "failed", "failed"))
		self.assertIn("Za mało miejsca na import paczki", self.log.provider_message)
		self.assertIn("Zmniejsz zakres importu", self.log.provider_message)
		self.assertIn("katalog danych Odoo", self.log.provider_message)
		self.assertFalse([w for w in atrapa.wywolania if w["sciezka"].startswith("/storage/")])
		self.assertFalse(self.log.ksef_session_key)
		self.assertFalse(os.path.exists(self.kat))
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime.datetime(2026, 12, 1, 0, 0, 0))

	def test_brak_miejsca_po_zlozeniu(self):
		self._krok()
		self._krok()
		self.wolne = 1024 * 1024
		wynik, _a = self._krok()
		self.assertTrue(wynik.get("zakoncz"))
		self.assertIn("Za mało miejsca", self.log.provider_message)
		self.assertFalse(os.path.exists(self.kat))

	def test_niezgodny_skrot_czesci_ponowienie_od_tej_samej_czesci(self):
		zly = json.loads(json.dumps(self.paczka))
		zly["parts"][0]["encryptedPartHash"] = _skrot(b"inne")
		wynik, _a = self._krok(paczka=zly)
		self.assertFalse(wynik.get("success"))
		self.assertFalse(wynik.get("zakoncz"))
		self.assertEqual(self.log.ksef_operation, "import_list")		# ponowienie przez kolejkę
		self.assertIn("niezgodny skrót zaszyfrowany", self.log.provider_message)
		self.assertEqual(self._zip_na_dysku(), b"")
		self._krok()
		self.assertIn("pobrano część 1/2", self.log.provider_message)

	def test_przerwanie_w_polowie_czesci_wznowienie(self):
		self._krok()
		with open(os.path.join(self.kat, "paczka.zip"), "ab") as f:
			f.write(b"POLOWA-CZESCI")				# zapis przerwany przed aktualizacją postępu
		self._krok()
		self.assertEqual(self._zip_na_dysku(), self.dane)

	def test_nowe_zlecenie_usuwa_pliki_paczki(self):
		self._krok()
		self.assertTrue(os.path.exists(self.kat))
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/invoices/exports/" + NUMER)] = [_status(210, "wygasł")]
		self._wykonaj(atrapa)
		self.assertFalse(os.path.exists(self.kat))

	def _kontrola(self, dane, liczba):
		paczka, pliki = _czesci(dane, 1, liczba=liczba)
		self._krok(paczka, pliki)
		return self._krok(paczka, pliki)

	def test_kontrola_niedozwolona_nazwa(self):
		dane = _zip(self.FAKTURY, dodatkowe={"../x.xml": b"<x/>"})
		wynik, _a = self._kontrola(dane, len(self.FAKTURY) + 1)
		self.assertTrue(wynik.get("zakoncz"))
		self.assertIn("niedozwolona nazwa", self.log.provider_message)
		self.assertEqual(self.log.ksef_operation, "failed")
		self.assertFalse(os.path.exists(self.kat))

	def test_kontrola_niedozwolony_plik(self):
		dane = _zip(self.FAKTURY, dodatkowe={"skrypt.sh": b"echo"})
		wynik, _a = self._kontrola(dane, len(self.FAKTURY) + 1)
		self.assertTrue(wynik.get("zakoncz"))
		self.assertIn("niedozwolony plik", self.log.provider_message)

	def test_kontrola_za_duzo_plikow(self):
		wynik, _a = self._kontrola(self.dane, 1)
		self.assertTrue(wynik.get("zakoncz"))
		self.assertIn("plików w archiwum", self.log.provider_message)

	def test_kontrola_metadane_niezgodne_z_plikami(self):
		dane = _zip(self.FAKTURY, metadane={"invoices": [{"ksefNumber": "INNY"}, {"ksefNumber": "DRUGI"}]})
		wynik, _a = self._kontrola(dane, len(self.FAKTURY))
		self.assertTrue(wynik.get("zakoncz"))
		self.assertIn("niezgodny z plikami XML", self.log.provider_message)

	def test_kontrola_bomba_zip(self):
		dane = _zip({"5265877635-20261215-0100A0B0C0D0-01": b"0" * (5 * 1024 * 1024)})
		wynik, _a = self._kontrola(dane, 1)
		self.assertTrue(wynik.get("zakoncz"))
		self.assertIn("nieproporcjonalny", self.log.provider_message)

	# ------------------------------------------------------------------ krok 6: zlecenia i zamknięcie

	def _do_konca(self, paczka=None, pliki=None, limit=10):
		for _i in range(limit):
			self._krok(paczka, pliki)
			if self.log.ksef_operation in ("completed", "failed"):
				return
		self.fail("Zadanie nie zakończyło się: %s" % self.log.provider_message)

	def _zlecenia(self):
		return self.env["communication.log"].sudo().search([("parent_id", "=", self.log.id)], order="id")

	def test_zlecenia_z_paczki_i_zamkniecie(self):
		self._do_konca()
		self.assertEqual((self.log.ksef_operation, self.log.ksef_status), ("completed", "success"))
		self.assertIn("2 faktur, 2 nowych, 0 pominiętych", self.log.provider_message)
		self.assertEqual((self.log.ksef_discovered_count, self.log.ksef_created_jobs), (2, 2))
		zlecenia = self._zlecenia()
		self.assertEqual(sorted(zlecenia.mapped("ksef_invoice_number")), sorted(self.FAKTURY))
		for zlecenie in zlecenia:
			xml = self.FAKTURY[zlecenie.ksef_invoice_number]
			self.assertEqual((zlecenie.ksef_operation, zlecenie.state, zlecenie.direction, zlecenie.parent_id),
				("restore_invoice", "queued", "import", self.log))
			self.assertEqual(base64.b64decode(zlecenie.file_data), xml)		# Binary w Odoo 18/19 – base64
			self.assertEqual(zlecenie.file_name, "KSeF_%s.xml" % zlecenie.ksef_invoice_number)
			self.assertEqual(zlecenie.ksef_invoice_hash, _skrot(xml))
			self.assertFalse(zlecenie.ksef_access_token)
		# zamknięcie: znacznik, kontynuacja wyczyszczona, pliki i klucz usunięte
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime.datetime(2026, 12, 15, 9, 30, 0))
		self.assertFalse(self.konfiguracja.import_ksef_resume_date)
		self.assertFalse(os.path.exists(self.kat))
		self.assertFalse(self.log.ksef_session_key)
		self.assertFalse(self.log.ksef_session_iv)

	def test_zlecenia_porcjami(self):
		with patch(PACZKA + ".PORCJA_ZLECEN", 1):
			komunikaty = []
			for _i in range(10):
				self._krok()
				komunikaty.append(self.log.provider_message)
				if self.log.ksef_operation == "completed":
					break
		self.assertTrue(any("zlecenia 1/2 faktur" in k for k in komunikaty), komunikaty)
		self.assertTrue(any("zlecenia 2/2 faktur" in k for k in komunikaty), komunikaty)
		self.assertEqual(len(self._zlecenia()), 2)

	def test_deduplikacja_zlecenia_w_toku(self):
		numer = sorted(self.FAKTURY)[0]
		self.env["communication.log"].sudo().create({"company_id": self.env.company.id,
			"provider_id": self.provider.id, "direction": "import", "ksef_operation": "restore_invoice",
			"ksef_status": "pending", "ksef_invoice_number": numer})
		self._do_konca()
		self.assertIn("1 nowych, 1 pominiętych", self.log.provider_message)
		self.assertEqual(self._zlecenia().mapped("ksef_invoice_number"), [sorted(self.FAKTURY)[1]])

	def test_utracony_postep_bez_podwojnych_zlecen(self):
		with patch(PACZKA + ".PORCJA_ZLECEN", 1):
			for _i in range(10):
				self._krok()
				if "zlecenia 1/2" in (self.log.provider_message or ""):
					break
			self.log.payload_context = json.dumps({"tokens": {}})		# np. nadpisany przy ponownym logowaniu
			self._do_konca()
		self.assertEqual(self.log.ksef_operation, "completed")
		self.assertEqual(len(self._zlecenia()), 2)
		self.assertIn("1 pominiętych", self.log.provider_message)

	def test_paczka_ucieta_znacznik_i_kontynuacja(self):
		paczka = dict(self.paczka, isTruncated=True, lastPermanentStorageDate="2026-12-10T08:00:00+00:00")
		self._do_konca(paczka=paczka)
		self.assertEqual(self.log.ksef_operation, "completed")
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime.datetime(2026, 12, 10, 8, 0, 0))
		self.assertEqual(self.konfiguracja.import_ksef_resume_date, datetime.datetime(2026, 12, 10, 8, 0, 0))
		self.assertIn("Paczka ucięta przez KSeF", self.log.provider_message)

	def test_sprzatanie_katalogow_zakonczonych_zadan(self):
		self._krok()
		Log = self.env["communication.log"].sudo()
		zakonczony = Log.create({"company_id": self.env.company.id, "provider_id": self.provider.id,
			"direction": "import", "ksef_operation": "completed"})
		baza = os.path.join(self.korzen, self.env.cr.dbname)
		for nazwa in (str(zakonczony.id), "999999999"):
			os.makedirs(os.path.join(baza, nazwa))
		self.assertEqual(Log._ksef_paczki_sprzatnij(), 2)
		self.assertEqual(sorted(os.listdir(baza)), [str(self.log.id)])		# zadanie w toku zostaje


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestRozmiarPaczki(TransactionCase):
	"""Rozmiar w komunikatach paczki (`ksef_paczka._rozmiar`): MB / GB bez zmian; od 2.88 poniżej 1 MB – kB albo B
	(na KSeF TE część z dwiema fakturami była opisana jako „1 MB”)."""

	def test_mb_i_gb_bez_zmian(self):
		from odoo.addons.hfb_xmlmap_exporter.models import ksef_paczka
		MB, GB = ksef_paczka.MB, ksef_paczka.GB
		self.assertEqual(ksef_paczka._rozmiar(MB), "1 MB")
		self.assertEqual(ksef_paczka._rozmiar(150 * MB + 100), "150 MB")
		self.assertEqual(ksef_paczka._rozmiar(GB), "1,0 GB")
		self.assertEqual(ksef_paczka._rozmiar(5 * GB // 2), "2,5 GB")

	def test_ponizej_mb(self):
		from odoo.addons.hfb_xmlmap_exporter.models import ksef_paczka
		self.assertEqual(ksef_paczka._rozmiar(0), "0 B")
		self.assertEqual(ksef_paczka._rozmiar(512), "512 B")
		self.assertEqual(ksef_paczka._rozmiar(1024), "1 kB")
		self.assertEqual(ksef_paczka._rozmiar(4600), "4 kB")
		self.assertEqual(ksef_paczka._rozmiar(1024 * 1024 - 1), "1 MB")  # zaokrąglenie do 1024 kB


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestImportPaczkiUstawienia(TestImportPaczkiPobranie):
	"""#32, 2.98 (decyzje 2b i 4): ustawienia paczki w konfiguracji KSeF (parametry zadania) i zapamiętany status
	gotowej paczki – kolejne etapy bez odczytu statusu z KSeF i bez tokenu, dopóki link do części jest ważny."""

	def _ustaw(self, **ustawienia):
		params = dict(self.log.ksef_import_params)
		params["paczka"] = dict(params.get("paczka") or {}, **ustawienia)
		self.log.write({"ksef_import_params": params})

	def _paczka_z_linkami(self, za=datetime.timedelta(hours=1)):
		paczka = json.loads(json.dumps(self.paczka))
		termin = (datetime.datetime.now(datetime.timezone.utc) + za).isoformat()
		for czesc in paczka["parts"]:
			czesc["expirationDate"] = termin
		return paczka

	def _statusy(self, atrapa):
		return [w for w in atrapa.wywolania if w["sciezka"].startswith("/invoices/exports/")]

	# ------------------------------------------------------------------ ustawienia (2b)

	def test_ustawienia_w_parametrach_zadania(self):
		self.konfiguracja.write({"import_paczka_wspolczynnik": 4, "import_paczka_zapas_mb": 1024,
			"import_paczka_max_kompresja": 50})
		self.assertEqual(self._params("package")["paczka"],
			{"wspolczynnik": 4, "zapas_mb": 1024, "max_kompresja": 50})
		self.assertNotIn("paczka", self._params("interactive"))

	def test_ustawienia_domyslne_dla_zadan_bez_ustawien(self):
		from odoo.addons.hfb_xmlmap_exporter.models import ksef_paczka
		Log = type(self.log)
		self.assertEqual(Log._ksef_paczka_ustawienia({"mode": "package"}),
			{"wspolczynnik": 10, "zapas": 256 * ksef_paczka.MB, "max_kompresja": 200})
		self.assertEqual(Log._ksef_paczka_ustawienia({"paczka": {"zapas_mb": 0}})["zapas"], 0)

	def test_zakres_ustawien(self):
		from odoo.exceptions import ValidationError
		for pole, wartosc in (("import_odtworzenia_przebieg", 0), ("import_odtworzenia_przebieg", 201),
				("import_paczka_wspolczynnik", 0), ("import_paczka_zapas_mb", -1), ("import_paczka_max_kompresja", 5)):
			with self.subTest(pole=pole, wartosc=wartosc):
				with self.assertRaises(ValidationError):
					with self.env.cr.savepoint():
						self.konfiguracja.write({pole: wartosc})

	def test_zapas_z_ustawien(self):
		self.wolne = 2 * 1024 ** 3						# wystarcza przy domyślnym zapasie 256 MB
		self._ustaw(zapas_mb=4096)
		wynik, _a = self._krok()
		self.assertTrue(wynik.get("zakoncz"))
		self.assertIn("Za mało miejsca na import paczki", self.log.provider_message)

	def test_kompresja_z_ustawien(self):
		self._ustaw(max_kompresja=10)
		self._krok()
		self._krok()
		wynik, _a = self._krok()
		self.assertTrue(wynik.get("zakoncz"))
		self.assertIn("nieproporcjonalny", self.log.provider_message)

	# ------------------------------------------------------------------ zapamiętany status (4)

	def test_status_zapamietany_bez_odczytu_i_tokenu(self):
		paczka = self._paczka_z_linkami()
		_w, atrapa = self._krok(paczka=paczka)
		self.assertEqual(len(self._statusy(atrapa)), 1)
		self.assertIn("pobrano część 1/2", self.log.provider_message)
		# token wygasły – etapy z zapamiętanym statusem nie logują się do KSeF
		self.log.write({"ksef_access_token_valid_until": fields.Datetime.now() - datetime.timedelta(minutes=1)})
		_w, atrapa = self._krok(paczka=paczka)
		self.assertIn("pobrano część 2/2", self.log.provider_message)
		self.assertEqual([w["sciezka"] for w in atrapa.wywolania if not w["sciezka"].startswith("/storage/")], [])
		_w, atrapa = self._krok(paczka=paczka)
		self.assertIn("pobrana i sprawdzona", self.log.provider_message)
		self.assertEqual(atrapa.wywolania, [])
		wynik, atrapa = self._krok(paczka=paczka)
		self.assertEqual(atrapa.wywolania, [])
		self.assertIn("zlecenia 2/2", self.log.provider_message)
		self.assertEqual(self.log.ksef_operation, "import_list")

	def test_status_link_wygasa_odczyt_z_ksef(self):
		paczka = self._paczka_z_linkami(za=datetime.timedelta(minutes=3))	# poniżej zapasu 5 min
		self._krok(paczka=paczka)
		_w, atrapa = self._krok(paczka=paczka)
		self.assertEqual(len(self._statusy(atrapa)), 1)
		self.assertIn("pobrano część 2/2", self.log.provider_message)

	def test_blad_czesci_ponowienie_z_aktualnym_statusem(self):
		zly = self._paczka_z_linkami()
		zly["parts"][0]["encryptedPartHash"] = _skrot(b"inne")
		wynik, _a = self._krok(paczka=zly)
		self.assertFalse(wynik.get("success"))
		_w, atrapa = self._krok(paczka=self._paczka_z_linkami())
		self.assertEqual(len(self._statusy(atrapa)), 1)
		self.assertIn("pobrano część 1/2", self.log.provider_message)


for _nazwa in dir(TestImportPaczkiPobranie):		# testy klasy bazowej sprawdzane tam
	if _nazwa.startswith("test_") and callable(getattr(TestImportPaczkiPobranie, _nazwa)):
		setattr(TestImportPaczkiUstawienia, _nazwa, None)
