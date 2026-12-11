from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ...models import communication_provider_ksef_latarnia


def komunikat(event_id, category, typ, start, end=None, version=1, title="Komunikat"):
	dane = {
		"id": f"K/{event_id}/{version}", "eventId": event_id, "category": category, "type": typ,
		"title": title, "text": "Treść", "start": start, "version": version, "published": start,
	}
	if end:
		dane["end"] = end
	return dane


NIEDOSTEPNOSC = komunikat(1000, "MAINTENANCE", "MAINTENANCE_ANNOUNCEMENT", "2026-03-15T00:00:00+00:00",
	"2026-03-15T05:00:00+00:00", title="Niedostępność")
AWARIA = komunikat(1001, "FAILURE", "FAILURE_START", "2026-05-12T08:00:00Z", title="Awaria")


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestLatarniaKsef(TransactionCase):
	"""Latarnia KSeF (#27): provider `ksef_latarnia`, przebiegi w communication.log, rejestr zdarzeń."""

	def setUp(self):
		super().setUp()
		self.Config = self.env["communication.provider.ksef.latarnia"].sudo()
		self.Log = self.env["communication.log"].sudo()
		self.Zdarzenie = self.env["ksef.latarnia.zdarzenie"].sudo()
		self.config = self.Config.create({"name": "Latarnia produkcja", "code": "lat_prd", "environment": "production"})
		# Testy działają na jednym kursorze - zatwierdzanie etapów wyłączone
		commit = patch.object(type(self.Log), "_lat_commit", lambda self: None)
		commit.start()
		self.addCleanup(commit.stop)

	def _przebieg(self, messages, config=None):
		"""Tworzy przebieg i wykonuje go z podaną odpowiedzią /messages (lista albo wyjątek)."""
		config = config or self.config
		log = config._lat_create_run()
		efekt = {"side_effect": messages} if isinstance(messages, Exception) else {"return_value": messages}
		with patch.object(type(self.Config), "_lat_get", **efekt):
			self.Log._cron_lat_process(log_ids=log.ids)
		return log

	def _latarnia(self, environment="production"):
		return self.Zdarzenie.search([("source", "=", "latarnia"), ("environment", "=", environment)])

	def test_konfiguracja_tworzy_provider(self):
		"""Konfiguracja ma swój communication.provider typu ksef_latarnia."""
		provider = self.config.provider_id
		self.assertEqual(provider.provider_type, "ksef_latarnia")
		self.assertEqual(provider.provider_model, "communication.provider.ksef.latarnia")
		self.assertEqual(provider.provider_config_id, self.config.id)

	def test_przebieg_kompletny_w_communication_log(self):
		"""fetch -> apply -> finalize: odpowiedź w payload_response, zdarzenia w rejestrze, liczniki."""
		log = self._przebieg([NIEDOSTEPNOSC, AWARIA])

		self.assertEqual((log.lat_stage, log.lat_result, log.state, log.status),
			("finalize", "accepted", "received", "success"))
		self.assertEqual((log.provider_id, log.direction, log.operation), (self.config.provider_id, "import", "fetch"))
		self.assertEqual((log.lat_count_messages, log.lat_count_created, log.lat_count_updated), (2, 2, 0))
		self.assertIn("api-latarnia.ksef.mf.gov.pl/messages", log.payload_request)
		self.assertIn("Niedostępność", log.payload_response)
		niedostepnosc = self._latarnia().filtered(lambda z: z.event_id == 1000)
		awaria = self._latarnia().filtered(lambda z: z.event_id == 1001)
		self.assertEqual((niedostepnosc.category, niedostepnosc.start, niedostepnosc.end),
			("MAINTENANCE", datetime(2026, 3, 15, 0, 0), datetime(2026, 3, 15, 5, 0)))
		self.assertEqual((awaria.category, awaria.start, awaria.end), ("FAILURE", datetime(2026, 5, 12, 8, 0), False))
		self.assertTrue(awaria.trwa)
		self.assertEqual((awaria.log_id, awaria.config_id), (log, self.config))
		self.assertEqual(log.lat_event_ids, niedostepnosc | awaria)

	def test_zakonczenie_awarii_po_event_id(self):
		"""FAILURE_END z tym samym eventId uzupełnia koniec; bez duplikatu; zmiana w nowym przebiegu."""
		self._przebieg([AWARIA])
		log = self._przebieg([
			dict(AWARIA, end="2026-05-12T14:30:00Z", version=2),
			komunikat(1001, "FAILURE", "FAILURE_END", "2026-05-12T14:30:00Z", version=2, title="Koniec awarii"),
		])

		awaria = self._latarnia()
		self.assertEqual(len(awaria), 1)
		self.assertEqual((awaria.end, awaria.name, awaria.version, awaria.log_id), (datetime(2026, 5, 12, 14, 30), "Awaria", 2, log))
		self.assertEqual((log.lat_count_created, log.lat_count_updated), (0, 1))

	def test_koniec_z_komunikatu_konczacego_bez_end(self):
		self._przebieg([
			komunikat(7, "TOTAL_FAILURE", "FAILURE_START", "2026-09-01T07:30:00Z"),
			komunikat(7, "TOTAL_FAILURE", "FAILURE_END", "2026-09-02T10:00:00Z", version=2),
		])

		self.assertEqual((self._latarnia().category, self._latarnia().end), ("TOTAL_FAILURE", datetime(2026, 9, 2, 10, 0)))

	def test_ponowne_pobranie_bez_zmian(self):
		"""Te same komunikaty drugi raz: wynik „Bez zmian”, bez duplikatów."""
		self._przebieg([NIEDOSTEPNOSC])
		log = self._przebieg([NIEDOSTEPNOSC])

		self.assertEqual(log.lat_result, "nochange")
		self.assertEqual(len(self._latarnia()), 1)

	def test_srodowiska_osobno_wpisy_reczne_bez_zmian(self):
		"""To samo eventId na test i produkcji - dwa zdarzenia; wpis ręczny nie jest ruszany."""
		reczny = self.Zdarzenie.create({"name": "Ręczny", "category": "FAILURE", "start": datetime(2026, 5, 1, 8, 0)})
		test = self.Config.create({"name": "Latarnia test", "code": "lat_test", "environment": "test"})
		self._przebieg([AWARIA])
		self._przebieg([AWARIA], test)

		self.assertEqual((len(self._latarnia("production")), len(self._latarnia("test"))), (1, 1))
		self.assertEqual((reczny.source, reczny.name, reczny.end), ("manual", "Ręczny", False))

	def test_blad_latarni_ponowienie_potem_blad(self):
		"""Latarnia nie odpowiada: ponowienie z opóźnieniem; po wyczerpaniu prób - błąd przebiegu."""
		log = self._przebieg(Exception("timeout"))
		self.assertEqual((log.lat_stage, log.lat_result, log.lat_attempts), ("fetch", "pending", 1))
		self.assertTrue(log.lat_next_try_at)

		for _proba in range(2):
			log.lat_next_try_at = fields.Datetime.now() - timedelta(minutes=1)
			with patch.object(type(self.Config), "_lat_get", side_effect=Exception("timeout")):
				self.Log._cron_lat_process(log_ids=log.ids)

		self.assertEqual((log.lat_result, log.state, log.status, log.lat_attempts), ("error", "error", "error", 3))
		self.assertIn("timeout", log.lat_last_error)
		self.assertFalse(self._latarnia())

	def test_nieoczekiwana_odpowiedz_bez_ponowien(self):
		log = self._przebieg({"status": "AVAILABLE"})

		self.assertEqual((log.lat_result, log.lat_attempts), ("error", 1))

	def test_najwyzej_jeden_aktywny_przebieg(self):
		"""Trwający przebieg blokuje utworzenie kolejnego (także przez cron inicjujący)."""
		pierwszy = self.config._lat_create_run()
		self.assertTrue(pierwszy)
		self.assertFalse(self.config._lat_create_run())
		self.Config._cron_lat_init()
		self.assertEqual(self.Log.search_count([("lat_config_id", "=", self.config.id)]), 1)
		with self.assertRaises(UserError):
			self.config.action_run_now()

	def test_przebiegi_latarni_poza_kolejka_ksef(self):
		"""Crony KSeF filtrują provider_type = 'ksef' - przebieg Latarni ich nie dotyczy."""
		log = self.config._lat_create_run()
		self.assertNotIn(log, self.Log.search([("provider_id.provider_type", "=", "ksef")]))

	def test_stan_ksef_i_adres_wg_srodowiska(self):
		"""Sprawdzenie stanu: /status właściwego środowiska, zapis w konfiguracji."""
		odpowiedz = MagicMock()
		odpowiedz.json.return_value = {"status": "MAINTENANCE"}
		test = self.Config.create({"name": "Latarnia test", "code": "lat_test", "environment": "test"})
		with patch.object(communication_provider_ksef_latarnia.requests, "get", return_value=odpowiedz) as get:
			self.assertEqual(test._lat_status(), "MAINTENANCE")
			self.assertEqual(get.call_args.args[0], "https://api-latarnia-test.ksef.mf.gov.pl/status")
			self.config._lat_status()
			self.assertEqual(get.call_args.args[0], "https://api-latarnia.ksef.mf.gov.pl/status")
		self.assertEqual(test.last_status, "MAINTENANCE")

	# --- 2.37: provider_model z mapy, jeden provider na konfigurację, stan KSeF -------------------------
	def test_provider_model_z_mapy_typow(self):
		"""provider_model liczony z _provider_model_map(): każdy typ z listy ma model, a moduł rozszerzający mapę
		(np. hfb_xet_products) zmienia wynik bez nadpisywania _compute_provider_model."""
		Provider = self.env["communication.provider"].sudo()
		mapa = Provider._provider_model_map()
		for typ, _etykieta in Provider._fields["provider_type"].selection:
			with self.subTest(typ=typ):
				self.assertIn(typ, mapa)
				self.assertIn(mapa[typ], self.env)

		inna = dict(mapa, ksef_latarnia="communication.provider.ksef")
		with patch.object(type(Provider), "_provider_model_map", lambda self: inna):
			provider = Provider.create({"name": "Mapa", "code": "lat_mapa", "provider_type": "ksef_latarnia"})
			self.assertEqual(provider.provider_model, "communication.provider.ksef")

	def test_migracja_uzupelnia_provider_model(self):
		"""Migracja 2.37: puste provider_model (2.36 z modułem nadpisującym metodę) - przeliczone z mapy."""
		provider = self.config.provider_id
		self.env.flush_all()
		self.env.cr.execute("UPDATE communication_provider SET provider_model = NULL WHERE id = %s", (provider.id,))
		provider.invalidate_recordset(["provider_model"])
		self.assertFalse(provider.provider_model)

		self.env["communication.provider"]._recompute_provider_model()

		provider.invalidate_recordset(["provider_model"])
		self.assertEqual(provider.provider_model, "communication.provider.ksef.latarnia")

	def test_jedna_konfiguracja_jeden_provider(self):
		"""Drugi provider dla tej samej konfiguracji - błąd; provider bez konfiguracji - dozwolony."""
		Provider = self.env["communication.provider"].sudo()
		with self.assertRaises(ValidationError):
			Provider.create({"name": "Drugi", "code": "lat_drugi", "provider_type": "ksef_latarnia",
				"provider_config_id": self.config.id})
		wolny = Provider.create({"name": "Wolny", "code": "lat_wolny", "provider_type": "ksef_latarnia"})
		inna = self.Config.create({"name": "Latarnia 2", "code": "lat_2", "environment": "test"})
		with self.assertRaises(ValidationError):
			wolny.provider_config_id = inna.id

	def test_stan_ksef_brak_danych_dostepny_awaria(self):
		"""Baner: brak danych - „unknown”; po przebiegu bez trwających zdarzeń - dostępny; trwająca awaria -
		tryb awaryjny (także na formularzu providera KSeF tego środowiska)."""
		self.assertEqual(self.config.ksef_stan, "unknown")

		self._przebieg([NIEDOSTEPNOSC])
		self.config.invalidate_recordset(["ksef_stan", "ksef_stan_opis"])
		self.assertEqual(self.config.ksef_stan, "available")
		self.assertIn("Brak zgłoszonych", self.config.ksef_stan_opis)

		self._przebieg([NIEDOSTEPNOSC, AWARIA])
		self.config.invalidate_recordset(["ksef_stan", "ksef_stan_opis"])
		self.assertEqual(self.config.ksef_stan, "failure")
		self.assertIn("koniec nieogłoszony", self.config.ksef_stan_opis)
		self.assertIn("7 dni roboczych", self.config.ksef_stan_opis)

		ksef = self.env["communication.provider.ksef"].new({"environment": "test"})
		self.assertEqual(ksef.latarnia_config_id, self.config, "Domyślnie Latarnia produkcyjna, także dla KSeF test")
		self.assertEqual(ksef.ksef_stan, "failure")
		test = self.Config.create({"name": "Latarnia test", "code": "lat_t2", "environment": "test"})
		self.assertEqual(self.env["communication.provider.ksef"].new({"latarnia_config_id": test.id}).ksef_stan, "unknown")

	def test_stan_ksef_niedostepnosc_i_zapowiedz(self):
		"""Trwająca planowana niedostępność - tryb offline; zapowiedź w ciągu 7 dni widoczna przy stanie dostępnym."""
		self._przebieg([])
		teraz = fields.Datetime.now()
		zapowiedz = self.Zdarzenie.create({"name": "Prace serwisowe", "category": "MAINTENANCE",
			"start": teraz + timedelta(days=2), "end": teraz + timedelta(days=2, hours=3)})
		self.config.invalidate_recordset(["ksef_stan", "ksef_stan_opis"])
		self.assertEqual(self.config.ksef_stan, "available")
		self.assertIn("Zapowiedziana niedostępność", self.config.ksef_stan_opis)

		zapowiedz.write({"start": teraz - timedelta(hours=1), "end": teraz + timedelta(hours=1)})
		self.config.invalidate_recordset(["ksef_stan", "ksef_stan_opis"])
		self.assertEqual(self.config.ksef_stan, "maintenance")
		self.assertIn("tryb offline", self.config.ksef_stan_opis)

	def test_stan_ksef_nieaktualne_dane(self):
		"""Dane Latarni starsze niż godzina nie potwierdzają dostępności."""
		log = self._przebieg([])
		self.env.flush_all()
		self.env.cr.execute("UPDATE communication_log SET write_date = now() - interval '2 hours' WHERE id = %s", (log.id,))
		self.env.invalidate_all()
		self.assertEqual(self.config.ksef_stan, "unknown")
		self.assertIn("Ostatnie dane", self.config.ksef_stan_opis)

	def test_sprawdz_stan_pokazuje_komunikaty(self):
		"""„Sprawdź stan KSeF”: nazwa stanu i tytuły aktywnych komunikatów z /status."""
		with patch.object(type(self.Config), "_lat_get", return_value={"status": "FAILURE", "messages": [AWARIA]}):
			akcja = self.config.action_test_connection()
		self.assertIn("Awaria", akcja["params"]["message"])
		self.assertEqual(akcja["params"]["type"], "warning")
		self.assertEqual(self.config.last_status, "FAILURE")

	# --- 2.38: dane formularza z bieżącego środowiska, środowisko testowe ---------------------------------
	def test_zmiana_srodowiska_czysci_stan_i_zdarzenia(self):
		"""Po zmianie środowiska: zakładka pokazuje zdarzenia nowego środowiska, ostatni stan jest wyczyszczony."""
		self._przebieg([AWARIA])
		reczny_test = self.Zdarzenie.create({"name": "Test ręczny", "category": "MAINTENANCE", "environment": "test",
			"start": datetime(2026, 1, 26, 10, 0), "end": datetime(2026, 1, 26, 22, 0)})
		self.config.write({"last_status": "FAILURE", "last_status_at": fields.Datetime.now()})
		self.assertEqual(self.config.zdarzenia_srodowiska_ids, self._latarnia("production"))

		self.config.environment = "test"

		self.assertEqual((self.config.last_status, self.config.last_status_at), (False, False))
		self.assertEqual(self.config.zdarzenia_srodowiska_ids, reczny_test)
		self.assertTrue(self._latarnia("production"), "Zdarzenia produkcji zostają w rejestrze")

	def test_stan_bez_przebiegow_innego_srodowiska(self):
		"""Przebieg produkcji nie potwierdza stanu po przełączeniu konfiguracji na test."""
		self._przebieg([])
		self.assertEqual(self.config.ksef_stan, "available")

		self.config.environment = "test"
		self.config.invalidate_recordset(["ksef_stan", "ksef_stan_opis"])

		self.assertEqual(self.config.ksef_stan, "unknown")
		log = self._przebieg([])
		self.assertEqual(log.lat_environment, "test")
		self.config.invalidate_recordset(["ksef_stan", "ksef_stan_opis"])
		self.assertEqual(self.config.ksef_stan, "available")

	def test_srodowisko_testowe_z_uwaga(self):
		"""Środowisko testowe: stan jak z Latarni (także awaria) + uwaga, że to dane do testowania integracji."""
		test = self.Config.create({"name": "Latarnia test", "code": "lat_test", "environment": "test"})
		self._przebieg([AWARIA], test)

		self.assertEqual(test.ksef_stan, "failure")
		self.assertIn("testowania integracji", test.ksef_stan_opis)
		self.assertIn("testowania integracji",
			self.env["communication.provider.ksef"].new({"latarnia_config_id": test.id}).ksef_stan_opis)
		self._przebieg([])
		self.config.invalidate_recordset(["ksef_stan", "ksef_stan_opis"])
		self.assertNotIn("testowania integracji", self.config.ksef_stan_opis)

	def test_migracja_srodowisko_przebiegow(self):
		"""Migracja 2.38: środowisko przebiegu z adresu żądania (test/produkcja), bez adresu - z konfiguracji."""
		test = self.Config.create({"name": "Latarnia test", "code": "lat_test", "environment": "test"})
		log_prd = self._przebieg([])
		log_test = self._przebieg([], test)
		bez_adresu = self._przebieg(Exception("timeout"))
		self.env.flush_all()
		self.env.cr.execute("UPDATE communication_log SET lat_environment = NULL WHERE id IN %s",
			(tuple((log_prd | log_test | bez_adresu).ids),))
		self.env.invalidate_all()
		test.environment = "production"

		self.env["communication.log"]._lat_uzupelnij_srodowisko()

		self.assertEqual((log_prd.lat_environment, log_test.lat_environment, bez_adresu.lat_environment),
			("production", "test", "production"))

	# --- 2.39: Latarnia wskazana w providerze KSeF -------------------------------------------------------
	def test_provider_ksef_z_latarnia_testowa(self):
		"""Provider KSeF: stan wg wskazanej Latarni; produkcja KSeF z Latarnią testową - ostrzeżenie."""
		test = self.Config.create({"name": "Latarnia test", "code": "lat_test", "environment": "test"})
		self._przebieg([AWARIA], test)
		Ksef = self.env["communication.provider.ksef"]

		produkcja = Ksef.new({"environment": "production", "latarnia_config_id": test.id})
		self.assertTrue(produkcja.latarnia_testowa_na_produkcji)
		self.assertEqual(produkcja.ksef_stan, "failure")
		self.assertTrue(produkcja.ksef_stan_opis.startswith("UWAGA: provider produkcyjny KSeF"))

		ksef_test = Ksef.new({"environment": "test", "latarnia_config_id": test.id})
		self.assertFalse(ksef_test.latarnia_testowa_na_produkcji)
		self.assertEqual(ksef_test.ksef_stan, "failure")
		self.assertFalse(Ksef.new({"environment": "production"}).latarnia_testowa_na_produkcji)

	def test_koniec_przed_poczatkiem_niedozwolony(self):
		with self.assertRaises(ValidationError):
			self.Zdarzenie.create({"name": "Błąd", "category": "FAILURE",
				"start": datetime(2026, 5, 2, 8, 0), "end": datetime(2026, 5, 1, 8, 0)})

	def test_domyslna_latarnia_przed_utworzeniem_tabeli(self):
		"""Aktualizacja z wersji sprzed Latarni (< 2.36): wartość domyślna latarnia_config_id liczona dla istniejących
		konfiguracji KSeF, zanim powstanie tabela Latarni - pusto zamiast błędu UndefinedTable (2.49)."""
		from unittest.mock import patch
		from odoo.tools import sql
		Ksef = self.env["communication.provider.ksef"]
		with patch.object(sql, "table_exists", return_value=False):
			self.assertFalse(Ksef._default_latarnia_config())

