from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from odoo.tests import tagged

from ..common import KsefTestCommon, binarne
from ...models.communication_provider_ksef import _ksef_data_utc_odoo
from ...models.communication_provider_ksef_apiservice import ProviderKsefApiService


class SerwisKsef:
	"""Zastępuje ProviderKsefApiService: zwraca kolejne strony listy i zapamiętuje zapytania."""

	def __init__(self, strony):
		self.strony = list(strony)
		self.zapytania = []

	def get_received_invoices(self, date_from, date_to=None, page_size=100, page_offset=0,
			date_type="PermanentStorage", sort_order="Asc", subject_type="Subject2"):
		self.zapytania.append({
			"date_from": date_from, "date_to": date_to, "page_size": page_size,
			"page_offset": page_offset, "date_type": date_type, "sort_order": sort_order,
			"subject_type": subject_type,
		})
		return self.strony.pop(0)


def strona(faktury, has_more=False, truncated=False, hwm=None):
	dane = {"hasMore": has_more, "isTruncated": truncated, "invoices": faktury}
	if hwm:
		dane["permanentStorageHwmDate"] = hwm
	return {"success": True, "data": dane, "status_code": 200}


def faktura(numer, zapis):
	return {
		"ksefNumber": "1234563218-20261208-%012X-00" % numer,
		"invoiceNumber": "FV/%s/12/2026" % numer,
		"permanentStorageDate": zapis,
	}


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestImportListyKsef(KsefTestCommon):
	"""Import listy faktur z KSeF (#26): zapytanie zgodne z konfiguracją, stronicowanie, harmonogram."""

	TERAZ = datetime(2026, 12, 9, 10, 0, 18)

	def setUp(self):
		super().setUp()
		self.konfiguracja = self.env["communication.provider.ksef"].sudo().create({
			"name": "KSeF import listy",
			"code": "ksef_import_listy",
			"import_days_back": 1,
			"import_page_size": 100,
			"import_max_pages": 10,
			"import_subject_type": "SUBJECT2",
			"import_frequency_hours": 1,
		})
		self.provider = self.env["communication.provider"].sudo().create({
			"name": "KSeF import listy",
			"code": "ksef_import_listy",
			"provider_type": "ksef",
			"provider_config_id": self.konfiguracja.id,
		})
		self.Log = self.env["communication.log"].sudo()

	def _zadanie(self):
		"""Zadanie importu listy tak, jak tworzy je harmonogram (cron 22)."""
		with patch("odoo.fields.Datetime.now", return_value=self.TERAZ):
			return self.Log._create_import_list_record(self.konfiguracja, self.provider)

	def _pozycje(self, log):
		return self.Log.search([("parent_id", "=", log.id)])

	# --- zapytanie zgodne z konfiguracją -----------------------------------------------------------

	def test_zadanie_zapisuje_parametry_z_konfiguracji(self):
		"""Zadanie ma komplet parametrów z konfiguracji; pola zadania wypełnione z konfiguracji."""
		zadanie = self._zadanie()

		self.assertEqual(zadanie.ksef_import_params, {
			"date_from": "2026-12-08T10:00:18Z",
			"date_to": "2026-12-09T10:00:18Z",
			"date_type": "PermanentStorage",
			"subject_type": "Subject2",
			"page_size": 100,
			"max_pages": 10,
			"days_back": 1,
		})
		self.assertEqual(zadanie.ksef_import_page_size, 100)
		self.assertEqual(zadanie.ksef_import_days_back, 1)

	def test_wykonanie_uzywa_wylacznie_parametrow_zadania(self):
		"""Zapytanie do KSeF = parametry zadania (rozmiar strony 100, nie domyślne 50 pola zadania)."""
		zadanie = self._zadanie()
		self.konfiguracja.import_page_size = 30  # zmiana po zaplanowaniu nie zmienia wykonania
		serwis = SerwisKsef([strona([], hwm="2026-12-09T10:00:00+00:00")])

		zadanie._process_import_list(serwis)

		self.assertEqual(serwis.zapytania, [{
			"date_from": datetime(2026, 12, 8, 10, 0, 18),
			"date_to": datetime(2026, 12, 9, 10, 0, 18),
			"page_size": 100,
			"page_offset": 0,
			"date_type": "PermanentStorage",
			"sort_order": "Asc",
			"subject_type": "Subject2",
		}])

	def test_typ_podmiotu_z_konfiguracji(self):
		"""„Typ faktur do importu” trafia do zapytania (wcześniej na stałe Subject2)."""
		self.konfiguracja.import_subject_type = "SUBJECT1"
		serwis = SerwisKsef([strona([])])

		self._zadanie()._process_import_list(serwis)

		self.assertEqual(serwis.zapytania[0]["subject_type"], "Subject1")

	def test_zadanie_bez_parametrow_dostaje_je_z_konfiguracji(self):
		"""Zadanie sprzed 2.34 (stare parametry): parametry z konfiguracji, zapisane w zadaniu."""
		zadanie = self.Log.create({
			"direction": "import",
			"provider_id": self.provider.id,
			"ksef_operation": "import_list",
			"ksef_import_params": {"date_from": "2026-12-08T10:00:18", "date_type": "INVOICING", "page_size": 100},
		})
		serwis = SerwisKsef([strona([])])

		with patch("odoo.fields.Datetime.now", return_value=self.TERAZ):
			zadanie._process_import_list(serwis)

		self.assertEqual(serwis.zapytania[0]["page_size"], 100)
		self.assertEqual(serwis.zapytania[0]["date_type"], "PermanentStorage")
		self.assertEqual(zadanie.ksef_import_params["date_from"], "2026-12-08T10:00:18Z")
		self.assertEqual(zadanie.ksef_import_page_size, 100)

	# --- stronicowanie --------------------------------------------------------------------------------

	def test_pobiera_kolejne_strony_az_do_konca_listy(self):
		"""hasMore = true -> następna strona (pageOffset + 1); wszystkie faktury trafiają do importu."""
		serwis = SerwisKsef([
			strona([faktura(1, "2026-12-08T10:00:00.1+00:00"), faktura(2, "2026-12-08T11:00:00+00:00")], has_more=True),
			strona([faktura(3, "2026-12-09T08:00:00.7739+00:00")], hwm="2026-12-09T09:00:00+00:00"),
		])
		zadanie = self._zadanie()

		wynik = zadanie._process_import_list(serwis)

		self.assertTrue(wynik["success"], wynik.get("error"))
		self.assertEqual([z["page_offset"] for z in serwis.zapytania], [0, 1])
		self.assertEqual(wynik["data"]["invoice_count"], 3)
		self.assertEqual(wynik["data"]["created"], 3)
		self.assertEqual(len(self._pozycje(zadanie)), 3)
		self.assertIn("3 znaleziono (2 str.), 3 nowych", wynik["context_updates"]["provider_message"])
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime(2026, 12, 9, 9, 0, 0))

	def test_obciety_wynik_wznawia_od_daty_ostatniej_faktury(self):
		"""isTruncated = true -> nowy początek zakresu = data ostatniego rekordu, pageOffset = 0."""
		serwis = SerwisKsef([
			strona([faktura(1, "2026-12-08T10:00:00+00:00"), faktura(2, "2026-12-08T12:30:00+00:00")],
				has_more=True, truncated=True),
			strona([faktura(2, "2026-12-08T12:30:00+00:00"), faktura(3, "2026-12-08T13:00:00+00:00")],
				hwm="2026-12-08T14:00:00+00:00"),
		])
		zadanie = self._zadanie()

		wynik = zadanie._process_import_list(serwis)

		self.assertEqual(serwis.zapytania[1]["date_from"], datetime(2026, 12, 8, 12, 30, 0))
		self.assertEqual(serwis.zapytania[1]["page_offset"], 0)
		self.assertEqual(wynik["data"]["invoice_count"], 3)
		self.assertEqual(len(self._pozycje(zadanie)), 3)

	def test_limit_stron_z_konfiguracji_kontynuacja_przy_nastepnym_imporcie(self):
		"""„Maksymalna ilość stron” z konfiguracji; po limicie znacznik = data ostatniej faktury."""
		self.konfiguracja.import_max_pages = 1
		serwis = SerwisKsef([
			strona([faktura(1, "2026-12-08T10:00:00+00:00"), faktura(2, "2026-12-08T11:00:00+00:00")],
				has_more=True, hwm="2026-12-09T09:00:00+00:00"),
		])

		wynik = self._zadanie()._process_import_list(serwis)

		self.assertEqual(len(serwis.zapytania), 1)
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime(2026, 12, 8, 11, 0, 0))
		self.assertEqual(self.konfiguracja.import_ksef_resume_date, datetime(2026, 12, 8, 11, 0, 0))
		self.assertIn("Osiągnięto limit 1 stron", wynik["context_updates"]["provider_message"])

	def test_kontynuacja_po_limicie_stron_i_czyszczenie(self):
		"""Kolejny import zaczyna od miejsca przerwania; po pełnej liście kontynuacja czyszczona."""
		self.konfiguracja.import_ksef_resume_date = datetime(2026, 12, 8, 11, 0, 0)
		serwis = SerwisKsef([strona([faktura(3, "2026-12-08T12:00:00+00:00")], hwm="2026-12-09T09:00:00+00:00")])

		self._zadanie()._process_import_list(serwis)

		self.assertEqual(serwis.zapytania[0]["date_from"], datetime(2026, 12, 8, 11, 0, 0))
		self.assertFalse(self.konfiguracja.import_ksef_resume_date)
		self.assertEqual(self.konfiguracja.import_ksef_hwm_date, datetime(2026, 12, 9, 9, 0, 0))

	def test_faktura_po_nieudanym_pobraniu_wraca_na_liste(self):
		"""Znacznik za fakturą, jej pobranie w stanie błędu: bufor „Dni wstecz” ją obejmuje - nowe pobranie."""
		numer = faktura(1, "2026-12-08T12:00:00+00:00")
		self.konfiguracja.import_ksef_hwm_date = datetime(2026, 12, 9, 9, 0, 0)
		self.Log.create({
			"direction": "import",
			"provider_id": self.provider.id,
			"ksef_invoice_number": numer["ksefNumber"],
			"ksef_operation": "failed",
			"state": "error",
		})
		serwis = SerwisKsef([strona([numer], hwm="2026-12-09T10:00:00+00:00")])
		zadanie = self._zadanie()

		wynik = zadanie._process_import_list(serwis)

		self.assertEqual(serwis.zapytania[0]["date_from"], datetime(2026, 12, 8, 10, 0, 18))
		self.assertEqual(wynik["data"]["created"], 1)
		self.assertEqual(self._pozycje(zadanie).ksef_invoice_number, numer["ksefNumber"])

	def _log_importu(self, numer, **wartosci):
		vals = {"direction": "import", "provider_id": self.provider.id, "ksef_invoice_number": numer["ksefNumber"],
			"company_id": self.env.company.id}
		vals.update(wartosci)
		return self.Log.create(vals)

	def test_blad_odtworzenia_bez_nowego_zadania_przy_kolejnych_importach(self):
		"""Faktura pobrana (XML w logu), odtworzenie w Odoo z błędem (np. faktura własna): kolejne importy
		listy nie tworzą nowych wpisów – ponowienie ręcznie z logu."""
		numer = faktura(2, "2026-12-08T12:00:00+00:00")
		self._log_importu(numer, ksef_operation="failed", state="error",
			file_data=binarne(b"<Faktura/>"), file_name="KSeF.xml")
		for _i in range(2):
			serwis = SerwisKsef([strona([numer], hwm="2026-12-09T10:00:00+00:00")])
			zadanie = self._zadanie()
			wynik = zadanie._process_import_list(serwis)
			self.assertEqual(wynik["data"]["created"], 0)
			self.assertEqual(wynik["data"]["skipped"], 1)
			self.assertFalse(self._pozycje(zadanie))
			self.assertIn("błąd odtworzenia faktury", wynik["context_updates"]["provider_message"])
		self.assertEqual(self.Log.search_count([("ksef_invoice_number", "=", numer["ksefNumber"])]), 1)

	def test_faktura_wlasna_w_liscie_pominieta(self):
		"""Numer KSeF należy do faktury sprzedaży tej firmy – nie jest zakupem, bez zadania importu."""
		numer = faktura(3, "2026-12-08T12:00:00+00:00")
		partner = self.env["res.partner"].create({"name": "Nabywca testowy"})
		self.env["account.move"].create({"move_type": "out_invoice", "partner_id": partner.id,
			"ksef_number": numer["ksefNumber"]})
		serwis = SerwisKsef([strona([numer], hwm="2026-12-09T10:00:00+00:00")])
		zadanie = self._zadanie()
		wynik = zadanie._process_import_list(serwis)
		self.assertEqual((wynik["data"]["created"], wynik["data"]["skipped"]), (0, 1))
		self.assertIn("faktura własna: 1", wynik["context_updates"]["provider_message"])

	def test_import_w_toku_albo_zakonczony_pominiety(self):
		w_toku = faktura(4, "2026-12-08T12:00:00+00:00")
		zrobiona = faktura(5, "2026-12-08T12:00:01+00:00")
		self._log_importu(w_toku, ksef_operation="import_invoice", state="draft")
		partner = self.env["res.partner"].create({"name": "Dostawca testowy"})
		faktura_zakupu = self.env["account.move"].create({"move_type": "in_invoice", "partner_id": partner.id,
			"ksef_number": zrobiona["ksefNumber"]})
		self._log_importu(zrobiona, ksef_operation="completed", state="received",
			document_model="account.move", document_id=faktura_zakupu.id)
		serwis = SerwisKsef([strona([w_toku, zrobiona], hwm="2026-12-09T10:00:00+00:00")])
		zadanie = self._zadanie()
		wynik = zadanie._process_import_list(serwis)
		self.assertEqual((wynik["data"]["created"], wynik["data"]["skipped"]), (0, 2))
		self.assertIn("import w toku: 1", wynik["context_updates"]["provider_message"])
		self.assertIn("już zaimportowana: 1", wynik["context_updates"]["provider_message"])

	def test_numer_w_innej_firmie_nie_blokuje(self):
		numer = faktura(6, "2026-12-08T12:00:00+00:00")
		inna = self.env["res.company"].create({"name": "Inna firma testowa"})
		self._log_importu(numer, ksef_operation="failed", state="error", file_data=binarne(b"<Faktura/>"),
			file_name="KSeF.xml", company_id=inna.id)
		serwis = SerwisKsef([strona([numer], hwm="2026-12-09T10:00:00+00:00")])
		wynik = self._zadanie()._process_import_list(serwis)
		self.assertEqual(wynik["data"]["created"], 1)

	# --- zlecenia (logi podrzędne) – utrwalenie przed wydzieleniem pętli do metody wspólnej (#32) -------

	def _zlecenie(self, token):
		numer = faktura(7, "2026-12-08T12:00:00+00:00")
		zadanie = self._zadanie()
		if token:
			zadanie.ksef_access_token = "TOKEN-LISTY"
		serwis = SerwisKsef([strona([numer], hwm="2026-12-09T10:00:00+00:00")])
		with patch("odoo.fields.Datetime.now", return_value=self.TERAZ):
			zadanie._process_import_list(serwis)
		return zadanie, numer, self._pozycje(zadanie)

	def test_zlecenie_pola_z_tokenem_listy(self):
		zadanie, numer, zlecenie = self._zlecenie(token=True)
		self.assertEqual(len(zlecenie), 1)
		self.assertEqual(
			(zlecenie.provider_id, zlecenie.direction, zlecenie.document_model, zlecenie.state,
				zlecenie.ksef_operation, zlecenie.ksef_next_operation, zlecenie.ksef_invoice_number,
				zlecenie.ksef_status, zlecenie.parent_id, zlecenie.company_id,
				zlecenie.ksef_import_days_back, zlecenie.ksef_next_execution),
			(self.provider, "import", "account.move", "draft",
				"import_invoice", "restore_invoice", numer["ksefNumber"],
				"pending", zadanie, zadanie.company_id,
				zadanie.ksef_import_days_back, self.TERAZ))
		self.assertEqual(zlecenie.provider_message,
			"Import faktury %s (KSeF: %s)" % (numer["invoiceNumber"], numer["ksefNumber"]))
		self.assertFalse(zlecenie.file_data)
		self.assertFalse(zlecenie.ksef_access_token)		# zlecenie loguje się samo

	def test_zlecenie_bez_tokenu_listy_zaczyna_od_logowania(self):
		_zadanie, _numer, zlecenie = self._zlecenie(token=False)
		self.assertEqual((zlecenie.ksef_operation, zlecenie.ksef_next_operation), ("auth", "import_invoice"))

	def test_blad_na_kolejnej_stronie_nie_zmienia_stanu_importu(self):
		"""Błąd KSeF w trakcie stronicowania: błąd, bez pozycji, znacznik i data importu bez zmian."""
		serwis = SerwisKsef([
			strona([faktura(1, "2026-12-08T10:00:00+00:00")], has_more=True),
			{"success": False, "error": "HTTP 429 Too Many Requests"},
		])
		zadanie = self._zadanie()

		wynik = zadanie._process_import_list(serwis)

		self.assertFalse(wynik["success"])
		self.assertIn("429", wynik["error"])
		self.assertFalse(self.konfiguracja.import_ksef_hwm_date)
		self.assertFalse(self.konfiguracja.import_last_success_date)
		self.assertFalse(self._pozycje(zadanie))

	# --- zakres i harmonogram -------------------------------------------------------------------------

	def test_zakres_zawsze_dni_wstecz_albo_starszy_znacznik(self):
		"""Zakres: teraz − „Dni wstecz” × 24 h (bez obcinania do dni), także przy nowszym znaczniku;
		znacznik starszy niż bufor - od znacznika; kontynuacja po limicie stron - od niej."""
		with patch("odoo.fields.Datetime.now", return_value=self.TERAZ):
			od, do = self.Log._calculate_import_date_range(self.konfiguracja)
			self.assertEqual((od, do), (datetime(2026, 12, 8, 10, 0, 18), self.TERAZ))

			self.konfiguracja.import_ksef_hwm_date = datetime(2026, 12, 9, 9, 0, 0)
			od, _do = self.Log._calculate_import_date_range(self.konfiguracja)
			self.assertEqual(od, datetime(2026, 12, 8, 10, 0, 18))

			self.konfiguracja.import_ksef_hwm_date = datetime(2026, 12, 5, 7, 0, 0)
			od, _do = self.Log._calculate_import_date_range(self.konfiguracja)
			self.assertEqual(od, datetime(2026, 12, 5, 7, 0, 0))

			self.konfiguracja.import_ksef_resume_date = datetime(2026, 12, 9, 8, 0, 0)
			od, _do = self.Log._calculate_import_date_range(self.konfiguracja)
			self.assertEqual(od, datetime(2026, 12, 9, 8, 0, 0))

	def test_udany_import_zapisuje_date_ostatniego_importu(self):
		"""Po udanym imporcie „Data ostatniego udanego importu” = chwila zaplanowania zadania."""
		zadanie = self._zadanie()

		zadanie._process_import_list(SerwisKsef([strona([], hwm="2026-12-09T10:00:00+00:00")]))

		self.assertEqual(self.konfiguracja.import_last_success_date, zadanie.create_date)

	def test_czestotliwosc_z_konfiguracji_z_tolerancja(self):
		"""Częstotliwość 1 h: cron kilka sekund przed pełną godziną tworzy zadanie; po 30 min - nie."""
		self.konfiguracja.import_last_success_date = datetime(2026, 12, 9, 10, 0, 18)
		with patch("odoo.fields.Datetime.now", return_value=datetime(2026, 12, 9, 11, 0, 16)):
			tak, _powod = self.Log._should_create_import_list_job(self.konfiguracja, self.provider)
		with patch("odoo.fields.Datetime.now", return_value=datetime(2026, 12, 9, 10, 30, 18)):
			nie, _powod = self.Log._should_create_import_list_job(self.konfiguracja, self.provider)

		self.assertTrue(tak)
		self.assertFalse(nie)

	# --- zapytanie HTTP i daty KSeF ---------------------------------------------------------------------

	def test_zapytanie_ksef_strona_sortowanie_typ_podmiotu_i_daty_utc(self):
		"""POST /invoices/query/metadata: pageOffset, sortOrder, subjectType, PermanentStorage, daty UTC."""
		serwis = ProviderKsefApiService.__new__(ProviderKsefApiService)
		serwis.api_url = "https://ksef.example"
		odpowiedz = MagicMock(status_code=200)
		odpowiedz.json.return_value = {"hasMore": False, "isTruncated": False, "invoices": []}
		with patch.object(ProviderKsefApiService, "_make_request", return_value=odpowiedz) as zapytanie:
			wynik = serwis.get_received_invoices(
				datetime(2026, 12, 8, 0, 0, 0), datetime(2026, 12, 9, 9, 15, 30), 100,
				page_offset=2, subject_type="Subject1")

		self.assertTrue(wynik["success"])
		metoda, adres = zapytanie.call_args.args
		self.assertEqual((metoda, adres), ("POST", "https://ksef.example/invoices/query/metadata"))
		self.assertEqual(zapytanie.call_args.kwargs["params"], {"pageSize": 100, "pageOffset": 2, "sortOrder": "Asc"})
		self.assertEqual(zapytanie.call_args.kwargs["json"], {
			"subjectType": "Subject1",
			"dateRange": {
				"dateType": "PermanentStorage",
				"from": "2026-12-08T00:00:00Z",
				"to": "2026-12-09T09:15:30Z",
				"restrictToPermanentStorageHwmDate": True,
			},
		})

	def test_data_ksef_z_dowolna_liczba_cyfr_ulamka(self):
		"""KSeF podaje od 1 do 7 cyfr ułamka sekundy - Python 3.10 (Odoo 18) przyjmuje tylko 3 albo 6."""
		self.assertEqual(_ksef_data_utc_odoo("2026-12-08T09:36:27.7739+00:00"),
			datetime(2026, 12, 8, 9, 36, 27, 773900))
		self.assertEqual(_ksef_data_utc_odoo("2026-12-07T08:43:19.0336803+00:00"),
			datetime(2026, 12, 7, 8, 43, 19, 33680))
		self.assertEqual(_ksef_data_utc_odoo("2026-12-08T15:54:50Z"), datetime(2026, 12, 8, 15, 54, 50))
		self.assertIsNone(_ksef_data_utc_odoo(None))
