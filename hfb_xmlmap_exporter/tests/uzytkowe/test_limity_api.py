"""
Limity API KSeF (#33): blokada po HTTP 429 i odkładanie logów kolejki (etap 2), tabela limitów, licznik
wywołań z rezerwacją i blokada grupy endpointów (etap 3).

ksef-docs `limity/limity-api.md`: limity dla pary kontekst (NIP) i adres IP, osobno na środowisku;
po przekroczeniu HTTP 429 z `Retry-After` (sekundy), powtarzane przekroczenia wydłużają blokadę.
Moduł: blokada pary (środowisko, NIP) do terminu z `Retry-After`, żądania w tym czasie nie wychodzą,
log kolejki czeka (status „Oczekuje na opóźnienie MF”, `ksef_next_execution`) bez błędu i bez licznika
prób. Atrapa sieci jak w `test_wywolania_http`.
"""
import datetime
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_wywolania_http import KsefHttpCommon, AtrapaHttp, Odp


def _odp_429(sekundy="120"):
	naglowki = {"Retry-After": sekundy} if sekundy is not None else {}
	return Odp(kod=429, tekst="Too Many Requests", naglowki=naglowki)


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestLimityApiKsef(KsefHttpCommon):

	def setUp(self):
		super().setUp()
		self.Blokada = self.env["ksef.api.blokada"].sudo()
		self.klucz = (self.konfiguracja.environment, self.konfiguracja.company_nip)

	def _blokada(self, sekundy, srodowisko=None, nip=None, przyczyna="test"):
		return self.Blokada.create({
			"srodowisko": srodowisko or self.klucz[0], "nip": nip or self.klucz[1],
			"do": fields.Datetime.now() + datetime.timedelta(seconds=sekundy), "przyczyna": przyczyna})

	def _bez_commita(self):
		"""Przebieg kolejki robi cr.commit() – w teście niedozwolone."""
		return patch.object(self.env.cr, "commit", lambda: None)

	# ------------------------------------------------------------------ blokada

	def test_429_zapisuje_blokade_nipu(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/sessions/online")] = [_odp_429("30")]
		with self._siec(atrapa):
			blad = self._wyjatek_limitu(self._serwis()._make_request, "POST", "/sessions/online", json={})
		blokada = self.Blokada.search([("srodowisko", "=", self.klucz[0]), ("nip", "=", self.klucz[1])])
		self.assertEqual(len(blokada), 1)
		self.assertEqual(blokada.do, blad.do)
		self.assertEqual(blokada.przyczyna, "HTTP 429 POST /v2/sessions/online")
		self.assertEqual(blokada.grupa, "sesja_online_otwarcie")		# etap 3: tylko grupa endpointu
		self.assertTrue(self.klucz[1], "konfiguracja testowa bez NIP-u")

	def test_trwajaca_blokada_bez_zadania(self):
		self._blokada(120, przyczyna="HTTP 429 POST /v2/sessions/online")
		atrapa = AtrapaHttp()
		with self._siec(atrapa):
			blad = self._wyjatek_limitu(self._serwis()._make_request, "GET", "/sessions/ABC")
		self.assertEqual(atrapa.wywolania, [])
		self.assertIn("blokada po HTTP 429", blad.przyczyna)
		self._okolo(blad.do, 120)

	def test_blokada_obejmuje_logowanie(self):
		self._blokada(120)
		atrapa = AtrapaHttp()
		with self._siec(atrapa):
			self._wyjatek_limitu(self._serwis().auth)
		self.assertEqual(atrapa.wywolania, [])

	def test_blokada_innego_nipu_lub_srodowiska_nie_dotyczy(self):
		self._blokada(120, nip="5260250274")
		self._blokada(120, srodowisko="production" if self.klucz[0] != "production" else "test")
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/sessions/ABC")] = [Odp({})]
		with self._siec(atrapa):
			self._serwis()._make_request("GET", "/sessions/ABC")
		self.assertEqual(len(atrapa.wywolania), 1)

	def test_wygasla_blokada_nie_dotyczy(self):
		self._blokada(-10)
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/sessions/ABC")] = [Odp({})]
		with self._siec(atrapa):
			self._serwis()._make_request("GET", "/sessions/ABC")
		self.assertEqual(len(atrapa.wywolania), 1)

	def test_retry_after_brak_albo_inny_format_60_s(self):
		for naglowek in (None, "Wed, 21 Oct 2026 07:28:00 GMT"):
			with self.subTest(naglowek=naglowek):
				self.Blokada.search([]).unlink()
				atrapa = AtrapaHttp()
				atrapa.odpowiedzi[("GET", "/sessions/ABC")] = [_odp_429(naglowek)]
				with self._siec(atrapa):
					blad = self._wyjatek_limitu(self._serwis()._make_request, "GET", "/sessions/ABC")
				self._okolo(blad.do, 60)

	def test_blokada_tylko_sie_wydluza(self):
		dluga = self._blokada(600)
		termin = dluga.do
		self.Blokada._zapisz(*self.klucz, fields.Datetime.now() + datetime.timedelta(seconds=30), "krótsza")
		self.assertEqual(self.Blokada.search([("nip", "=", self.klucz[1])]).do, termin)
		pozniej = fields.Datetime.now() + datetime.timedelta(seconds=900)
		self.Blokada._zapisz(*self.klucz, pozniej, "dłuższa")
		blokada = self.Blokada.search([("nip", "=", self.klucz[1])])
		self.assertEqual((len(blokada), blokada.do, blokada.przyczyna), (1, pozniej, "dłuższa"))

	def test_komunikat_przycisku_sprawdz_token(self):
		self._token()
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/auth/challenge")] = [_odp_429("120")]
		with self._siec(atrapa):
			blad = self._wyjatek_limitu(self.konfiguracja.action_ksef_token_sprawdz)
		self.assertIsInstance(blad, UserError)
		self.assertTrue(str(blad).startswith("Limit KSeF – spróbuj po "), str(blad))

	# ------------------------------------------------------------------ kolejka

	def test_log_wysylki_odlozony_bez_bledu(self):
		self.log.write({"ksef_operation": "auth", "ksef_status": "pending", "ksef_retry_count": 1,
			"ksef_next_execution": fields.Datetime.now()})
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/auth/challenge")] = [_odp_429("120")]
		with self._siec(atrapa), self._bez_commita():
			wynik = self.log._process_python_flow()
		self.assertTrue(wynik.get("deferred"), wynik)
		log = self.log
		self.assertEqual((log.ksef_status, log.ksef_operation, log.ksef_retry_count, log.is_processing),
			("waiting_delay", "auth", 1, False))
		self._okolo(log.ksef_next_execution, 120)
		self.assertTrue(log.provider_message.startswith("Limit KSeF – spróbuj po "), log.provider_message)
		self.assertEqual(log.ksef_history[-1]["status"], "waiting_delay")
		self.assertNotEqual(log.state, "error")

	def test_log_importu_listy_odlozony_bez_bledu(self):
		self.log.write({"direction": "import", "ksef_operation": "import_list", "ksef_status": "pending",
			"ksef_next_execution": fields.Datetime.now(), "ksef_access_token": "WAZNY-ACCESS",
			"ksef_access_token_valid_until": fields.Datetime.now() + datetime.timedelta(minutes=15)})
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/invoices/query/metadata")] = [_odp_429("300")]
		with self._siec(atrapa), self._bez_commita():
			wynik = self.log._process_python_flow()
		self.assertTrue(wynik.get("deferred"), wynik)
		self.assertEqual(atrapa.liczba("POST", "/invoices/query/metadata"), 1)
		self.assertEqual((self.log.ksef_status, self.log.ksef_operation, self.log.ksef_retry_count),
			("waiting_delay", "import_list", 0))
		self._okolo(self.log.ksef_next_execution, 300)

	def test_kolejka_bierze_odlozony_log_po_terminie(self):
		Log = type(self.env["communication.log"])
		wywolane = []
		krok = patch.object(Log, "_process_single_ksef_step", lambda log: wywolane.append(log.id) or True)
		self.log.write({"ksef_operation": "open_session", "ksef_status": "waiting_delay",
			"ksef_next_execution": fields.Datetime.now() + datetime.timedelta(minutes=5)})
		with krok, patch.object(Log, "_acquire_db_lock", lambda log: True):
			self.env["communication.log"]._cron_process_ksef_queue()
		self.assertNotIn(self.log.id, wywolane)
		self.log.write({"ksef_next_execution": fields.Datetime.now() - datetime.timedelta(seconds=1)})
		with krok, patch.object(Log, "_acquire_db_lock", lambda log: True):
			self.env["communication.log"]._cron_process_ksef_queue()
		self.assertIn(self.log.id, wywolane)

	def test_odlozenie_bazowe_bez_kolejki(self):
		"""Ogólna metoda communication.log: dostawca bez kolejki nie odkłada (False)."""
		from ...models.communication_log import CommunicationLog
		self.assertFalse(CommunicationLog._odloz(self.log, fields.Datetime.now(), "test"))


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestTabelaLimitowApi(KsefHttpCommon):
	"""Etap 3 (#33): tabela limitów MF na środowisko i zakładka „Limity API” w konfiguracji KSeF."""

	def setUp(self):
		super().setUp()
		self.Limit = self.env["ksef.api.limit"].sudo()
		from ...models.ksef_api_limity import LIMITY_MF
		self.LIMITY_MF = LIMITY_MF

	def _wiersz(self, grupa, srodowisko="test"):
		return self.Limit.search([("srodowisko", "=", srodowisko), ("grupa", "=", grupa)])

	def test_limity_mf_po_instalacji(self):
		for srodowisko in ("test", "production"):
			with self.subTest(srodowisko=srodowisko):
				wiersze = self.Limit.search([("srodowisko", "=", srodowisko)])
				self.assertEqual(wiersze.mapped("grupa"), [p[0] for p in self.LIMITY_MF])
		faktura = self._wiersz("faktura_po_numerze")
		self.assertEqual((faktura.req_s, faktura.req_min, faktura.req_h, faktura.zapas, faktura.aktywny),
			(8, 16, 64, 80, True))
		self.assertEqual((faktura.dotyczy_importu, faktura.udzial_importu), (True, 100))
		pozostale = self._wiersz("pozostale")
		self.assertEqual((pozostale.req_h, pozostale.udzial_importu), (120, 50))
		wysylka = self._wiersz("sesja_online_faktura")
		self.assertEqual((wysylka.req_h, wysylka.dotyczy_importu), (180, False))

	def test_aktualizacja_modulu_nie_nadpisuje_zmian(self):
		self._wiersz("lista_metadanych").write({"req_h": 10, "zapas": 50})
		self._wiersz("eksport").unlink()
		self.Limit._uzupelnij_limity_mf()
		self.assertEqual((self._wiersz("lista_metadanych").req_h, self._wiersz("lista_metadanych").zapas), (10, 50))
		self.assertEqual(self._wiersz("eksport").req_h, 20)

	def test_przywroc_limity_mf_tylko_srodowisko_konfiguracji(self):
		self.assertEqual(self.konfiguracja.environment, "test")
		self._wiersz("lista_metadanych").write({"req_h": 10, "zapas": 50, "aktywny": False, "udzial_importu": 30})
		self._wiersz("lista_metadanych", "production").write({"req_h": 11})
		akcja = self.konfiguracja.action_ksef_api_limity_przywroc()
		self.assertEqual(akcja["params"]["type"], "success")
		w = self._wiersz("lista_metadanych")
		self.assertEqual((w.req_h, w.zapas, w.aktywny, w.udzial_importu), (20, 80, True, 100))
		self.assertEqual(self._wiersz("lista_metadanych", "production").req_h, 11)

	def test_zakladka_pokazuje_limity_srodowiska(self):
		self.assertEqual(set(self.konfiguracja.ksef_api_limit_ids.mapped("srodowisko")), {"test"})
		self.assertEqual(len(self.konfiguracja.ksef_api_limit_ids), len(self.LIMITY_MF))
		self.konfiguracja.environment = "production"
		self.assertEqual(set(self.konfiguracja.ksef_api_limit_ids.mapped("srodowisko")), {"production"})

	def test_edycja_w_zakladce_zapisuje_limit(self):
		from odoo.fields import Command
		wiersz = self._wiersz("faktura_po_numerze")
		self.konfiguracja.write({"ksef_api_limit_ids": [Command.update(wiersz.id, {"req_h": 50, "zapas": 70})]})
		self.env.invalidate_all()
		self.assertEqual((wiersz.req_h, wiersz.zapas), (50, 70))
		self.assertEqual(len(self.konfiguracja.ksef_api_limit_ids), len(self.LIMITY_MF))

	def test_zablokowane_do_dla_nipu_konfiguracji(self):
		nip = self.konfiguracja.company_nip
		limity = self.konfiguracja.ksef_api_limit_ids.with_context(ksef_nip=nip)
		self.assertFalse(any(limity.mapped("zablokowane_do")))
		do = fields.Datetime.now() + datetime.timedelta(minutes=2)
		self.env["ksef.api.blokada"].sudo().create({"srodowisko": "test", "nip": nip, "do": do, "przyczyna": "test"})
		self.env.invalidate_all()		# formularz czyta pole przy każdym otwarciu; w teście – pamięć podręczna
		limity = self.konfiguracja.ksef_api_limit_ids.with_context(ksef_nip=nip)
		self.assertEqual(set(limity.mapped("zablokowane_do")), {do})
		self.assertFalse(any(self.konfiguracja.ksef_api_limit_ids.with_context(ksef_nip="5260250274")
			.mapped("zablokowane_do")))

	def test_wartosci_spoza_zakresu_odrzucone(self):
		from odoo.tools import mute_logger
		for wartosci in ({"zapas": 0}, {"zapas": 101}, {"req_h": 0}, {"udzial_importu": 120}):
			with self.subTest(wartosci=wartosci), mute_logger("odoo.sql_db"), self.assertRaises(Exception):
				wiersz = self._wiersz("lista_metadanych")
				wiersz.write(wartosci)
				wiersz.flush_recordset()

	def test_zakladka_w_formularzu(self):
		from lxml import etree
		arch = self.env["communication.provider.ksef"].get_view(view_type="form")["arch"]
		zakladki = [p.get("string") for p in etree.fromstring(arch).xpath("//notebook/page")]
		# #46: „Filtr importu” między „Konfiguracją importu” a „Limitami API”
		self.assertEqual(zakladki.index("Filtr importu"), zakladki.index("Konfiguracja importu") + 1)
		self.assertEqual(zakladki.index("Limity API"), zakladki.index("Filtr importu") + 1)
		self.assertEqual(zakladki.index("Opcje"), zakladki.index("Limity API") + 1)
		strona = etree.fromstring(arch).xpath("//page[@name='ksef_limity_api']")[0]
		self.assertTrue(strona.xpath(".//button[@name='action_ksef_api_limity_przywroc']"))
		self.assertEqual(strona.xpath(".//field[@name='ksef_api_limit_ids']")[0].get("context"),
			"{'ksef_nip': company_nip}")


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestLicznikLimitowApi(KsefHttpCommon):
	"""Etap 3 (#33): klasyfikacja endpointów, licznik z rezerwacją (okna 1 s / 60 s / 60 min, zapas, udział
	importu), blokada po 429 tylko dla grupy endpointu, kolumna wykorzystania."""

	def setUp(self):
		super().setUp()
		self.Limit = self.env["ksef.api.limit"].sudo()
		self.Wywolanie = self.env["ksef.api.wywolanie"].sudo()
		self.klucz = (self.konfiguracja.environment, self.konfiguracja.company_nip)
		self._token()

	def _ustaw(self, grupa, **wartosci):
		wiersz = self.Limit.search([("srodowisko", "=", self.klucz[0]), ("grupa", "=", grupa)])
		wiersz.write(wartosci)
		return wiersz

	def _lista(self, atrapa, ile):
		atrapa.odpowiedzi[("POST", "/invoices/query/metadata")] = [Odp({"invoices": []}) for _i in range(ile)]

	def test_klasyfikacja_endpointow(self):
		from ...models.ksef_api_limity import klasyfikuj
		przypadki = [
			("POST", "/v2/sessions/online", "sesja_online_otwarcie"),
			("POST", "/v2/sessions/online/20261214-SO-1A/invoices", "sesja_online_faktura"),
			("POST", "/v2/sessions/online/20261214-SO-1A/close", "sesja_online_zamkniecie"),
			("GET", "/v2/sessions/20261214-SO-1A/invoices/20261214-EE-2B", "status_faktury"),
			("GET", "/v2/sessions/20261214-SO-1A/invoices/failed", "faktury_sesji_bledne"),
			("GET", "/v2/sessions/20261214-SO-1A/invoices", "faktury_sesji"),
			("GET", "/v2/sessions/20261214-SO-1A", "sesje_pozostale"),
			("GET", "/v2/sessions/20261214-SO-1A/invoices/ksef/3313130851-20261214-ABCDEF-01/upo", "sesje_pozostale"),
			("GET", "/v2/sessions", "lista_sesji"),
			("POST", "/v2/invoices/query/metadata", "lista_metadanych"),
			("POST", "/api/v2/invoices/exports", "eksport"),
			("GET", "/v2/invoices/exports/20261214-EX-1", "eksport_status"),
			("GET", "/v2/invoices/ksef/3313130851-20261214-ABCDEF-01", "faktura_po_numerze"),
			("POST", "/v2/auth/ksef-token", "pozostale"),
		]
		for metoda, sciezka, grupa in przypadki:
			with self.subTest(sciezka=sciezka):
				self.assertEqual(klasyfikuj(metoda, sciezka)[0], grupa)
		for metoda, sciezka in (("POST", "/v2/auth/challenge"), ("GET", "/v2/security/public-key-certificates")):
			self.assertEqual(klasyfikuj(metoda, sciezka), (None, None))
		# „Pozostałe” – każdy endpoint ma własny licznik, numery referencyjne bez znaczenia
		self.assertEqual(klasyfikuj("GET", "/v2/auth/20261214-AU-1")[1], klasyfikuj("GET", "/v2/auth/20261214-AU-2")[1])
		self.assertNotEqual(klasyfikuj("POST", "/v2/auth/token/redeem")[1], klasyfikuj("POST", "/v2/auth/token/refresh")[1])

	def test_rezerwacja_w_progu_zapasu(self):
		# próg godzinowy = 5 × 40% = 2
		self._ustaw("lista_metadanych", req_s=100, req_min=100, req_h=5, zapas=40)
		atrapa = AtrapaHttp()
		self._lista(atrapa, 3)
		with self._siec(atrapa):
			for _i in range(2):
				self._serwis()._make_request("POST", "/invoices/query/metadata", json={})
			blad = self._wyjatek_limitu(self._serwis()._make_request, "POST", "/invoices/query/metadata", json={})
		self.assertEqual(len(atrapa.wywolania), 2)		# trzecie żądanie nie wyszło
		self.assertIn("„Lista metadanych faktur”: 2/godzinę", blad.przyczyna)
		self._okolo(blad.do, 3600)
		self.assertEqual(self.Wywolanie.search_count([("grupa", "=", "lista_metadanych")]), 2)

	def test_okno_sekundowe_i_minutowe(self):
		self._ustaw("faktura_po_numerze", req_s=1, req_min=100, req_h=1000, zapas=100)
		self.assertIsNone(self.Wywolanie._zarezerwuj(*self.klucz, "faktura_po_numerze", "faktura_po_numerze"))
		termin, przyczyna = self.Wywolanie._zarezerwuj(*self.klucz, "faktura_po_numerze", "faktura_po_numerze")
		self.assertIn("1/sekundę", przyczyna)
		self._okolo(termin, 1)
		self._ustaw("faktura_po_numerze", req_s=100, req_min=1)
		termin, przyczyna = self.Wywolanie._zarezerwuj(*self.klucz, "faktura_po_numerze", "faktura_po_numerze")
		self.assertIn("1/minutę", przyczyna)
		self._okolo(termin, 60)

	def test_kontrola_wylaczona_bez_limitu(self):
		self._ustaw("lista_metadanych", req_s=1, req_min=1, req_h=1, aktywny=False)
		for _i in range(3):
			self.assertIsNone(self.Wywolanie._zarezerwuj(*self.klucz, "lista_metadanych", "lista_metadanych"))

	def test_udzial_importu_w_pozostalych(self):
		# „Pozostałe”: próg 10, import najwyżej 50% = 5; reszta dla wysyłki
		self._ustaw("pozostale", req_s=100, req_min=100, req_h=10, zapas=100, udzial_importu=50)
		klucz = "POST /auth/ksef-token"
		for _i in range(5):
			self.assertIsNone(self.Wywolanie._zarezerwuj(*self.klucz, "pozostale", klucz, True))
		termin, przyczyna = self.Wywolanie._zarezerwuj(*self.klucz, "pozostale", klucz, True)
		self.assertIn("udział importu", przyczyna)
		for _i in range(5):
			self.assertIsNone(self.Wywolanie._zarezerwuj(*self.klucz, "pozostale", klucz, False))
		self.assertTrue(self.Wywolanie._zarezerwuj(*self.klucz, "pozostale", klucz, False))
		# inny endpoint w „Pozostałych” – własny licznik
		self.assertIsNone(self.Wywolanie._zarezerwuj(*self.klucz, "pozostale", "GET /auth/{ref}", False))

	def test_import_rozpoznany_z_logu(self):
		self.assertFalse(self._serwis()._czy_import())
		self.log.write({"direction": "import", "ksef_operation": "import_list"})
		self.assertTrue(self._serwis()._czy_import())

	def test_licznik_osobno_dla_nipu(self):
		self._ustaw("lista_metadanych", req_s=100, req_min=100, req_h=1, zapas=100)
		self.assertIsNone(self.Wywolanie._zarezerwuj(*self.klucz, "lista_metadanych", "lista_metadanych"))
		self.assertTrue(self.Wywolanie._zarezerwuj(*self.klucz, "lista_metadanych", "lista_metadanych"))
		self.assertIsNone(self.Wywolanie._zarezerwuj(self.klucz[0], "5260250274", "lista_metadanych", "lista_metadanych"))

	def test_zasoby_publiczne_bez_licznika(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/auth/challenge")] = [Odp({"challenge": "x"})]
		with self._siec(atrapa):
			self._serwis()._make_request("POST", "/auth/challenge", bearer=None, json={})
		self.assertEqual(self.Wywolanie.search_count([]), 0)

	def test_429_blokuje_tylko_grupe(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/invoices/query/metadata")] = [_odp_429("120")]
		atrapa.odpowiedzi[("GET", "/invoices/ksef/3313130851-20261214-ABCDEF-01")] = [Odp({})]
		with self._siec(atrapa):
			self._wyjatek_limitu(self._serwis()._make_request, "POST", "/invoices/query/metadata", json={})
			blad = self._wyjatek_limitu(self._serwis()._make_request, "POST", "/invoices/query/metadata", json={})
			self._serwis()._make_request("GET", "/invoices/ksef/3313130851-20261214-ABCDEF-01")
		self.assertIn("blokada po HTTP 429", blad.przyczyna)
		self.assertEqual(len(atrapa.wywolania), 2)		# 429 i pobranie faktury; drugie zapytanie o listę nie wyszło

	def test_wykorzystanie_i_kolory(self):
		wiersz = self._ustaw("lista_metadanych", req_h=10, zapas=50)		# próg 5
		nip = self.klucz[1]

		def stan():
			self.env.invalidate_all()
			w = wiersz.with_context(ksef_nip=nip)
			return w.wykorzystanie, w.stan_wykorzystania

		self.assertEqual(stan(), ("0 / 5", "ok"))
		teraz = fields.Datetime.now()
		self.Wywolanie.create([{"srodowisko": self.klucz[0], "nip": nip, "grupa": "lista_metadanych",
			"klucz": "lista_metadanych", "czas": teraz} for _i in range(5)])
		self.assertEqual(stan(), ("5 / 5", "zapas"))
		self.Wywolanie.create([{"srodowisko": self.klucz[0], "nip": nip, "grupa": "lista_metadanych",
			"klucz": "lista_metadanych", "czas": teraz} for _i in range(5)])
		self.assertEqual(stan(), ("10 / 5", "limit"))
		# wpisy sprzed godziny się nie liczą
		self.Wywolanie.search([]).write({"czas": teraz - datetime.timedelta(minutes=61)})
		self.assertEqual(stan(), ("0 / 5", "ok"))
		# blokada grupy – czerwone
		self.env["ksef.api.blokada"].sudo().create({"srodowisko": self.klucz[0], "nip": nip,
			"grupa": "lista_metadanych", "do": teraz + datetime.timedelta(minutes=5), "przyczyna": "test"})
		self.assertEqual(stan()[1], "limit")

	def test_stare_wpisy_usuwane_przy_rezerwacji(self):
		stary = self.Wywolanie.create({"srodowisko": self.klucz[0], "nip": self.klucz[1], "grupa": "eksport",
			"klucz": "eksport", "czas": fields.Datetime.now() - datetime.timedelta(hours=2)})
		self.Wywolanie._zarezerwuj(*self.klucz, "eksport", "eksport")
		self.assertFalse(stary.exists())
