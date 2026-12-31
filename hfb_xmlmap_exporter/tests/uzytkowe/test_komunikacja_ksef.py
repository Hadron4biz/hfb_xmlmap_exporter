import ast
import json
import os
from unittest.mock import patch

from odoo.tests import tagged

from ..common import KsefTestCommon, binarne


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestKomunikacjaKsef(KsefTestCommon):
	"""Obsługa wyników operacji KSeF w logu komunikacji (#20)."""

	def test_restore_invoice_wynik_zapisywalny_jako_json(self):
		"""Wynik restore_invoice trafia do payload_response jako JSON - bez obiektów date."""
		sprzedaz = self.hfb_faktura()
		xml = self.hfb_xml(sprzedaz)
		provider = self.hfb_provider_importu()
		self.hfb_jako_nabywca()
		log = self.env["communication.log"].sudo().create({
			"direction": "import",
			"provider_id": provider.id,
			"file_name": "faktura.xml",
			"file_data": binarne(xml),
		})

		wynik = log._execute_python_restore_invoice(None, {})

		self.assertTrue(wynik.get("success"), wynik.get("error"))
		odczyt = json.loads(json.dumps(wynik))
		zakup = self.env["account.move"].browse(odczyt["data"]["move_id"])
		self.assertEqual(odczyt["data"]["invoice_date"], zakup.invoice_date.isoformat())

	def test_mark_error_tylko_dozwolone_operacje(self):
		"""Każde mark_error(..., operation='X') w kodzie modułu używa wartości pola operation.

		Wartość spoza listy kończy przetwarzanie błędem „Wrong value for
		communication.log.operation” i gubi właściwy komunikat (np. odrzucenie faktury przez KSeF).
		"""
		dozwolone = {
			wartosc for wartosc, _etykieta in
			self.env["communication.log"]._fields["operation"].selection
		}
		katalog = os.path.join(os.path.dirname(__file__), "..", "..", "models")
		bledne = []
		for nazwa in sorted(os.listdir(katalog)):
			if not nazwa.endswith(".py"):
				continue
			sciezka = os.path.join(katalog, nazwa)
			with open(sciezka, encoding="utf-8") as plik:
				drzewo = ast.parse(plik.read(), filename=nazwa)
			for wezel in ast.walk(drzewo):
				if not (isinstance(wezel, ast.Call) and isinstance(wezel.func, ast.Attribute)
						and wezel.func.attr == "mark_error"):
					continue
				for argument in wezel.keywords:
					if (argument.arg == "operation" and isinstance(argument.value, ast.Constant)
							and argument.value.value not in dozwolone):
						bledne.append("%s:%s operation=%r" % (nazwa, wezel.lineno, argument.value.value))
		self.assertFalse(bledne, "Wartości spoza %s: %s" % (sorted(dozwolone), ", ".join(bledne)))

	# --- check_status: odrzucenie faktury i duplikat (#20, wariant b) -------------------------

	NUMER_KSEF = "1234563218-20261204-0A1B2C3D4E5F-7A"

	def _log_check_status(self, faktura):
		provider = self.hfb_provider_importu()
		return self.env["communication.log"].sudo().create({
			"direction": "export",
			"provider_id": provider.id,
			"document_model": "account.move",
			"document_id": faktura.id,
			"ksef_operation": "check_status",
			"state": "sent",
		})

	def _wynik_445(self, odrzucone=None):
		dane = {
			"httpStatus": 200, "statusCode": 445,
			"statusDescription": "Błąd weryfikacji, brak poprawnych faktur",
			"hasUPO": False, "upoAvailable": False,
			"response": {"status": {"code": 445, "description": "Błąd weryfikacji, brak poprawnych faktur"},
			             "invoiceCount": 1, "failedInvoiceCount": 1},
		}
		if odrzucone is not None:
			dane["failedInvoices"] = odrzucone
		return {"success": True, "data": dane, "context": {"operation": "check_status"}}

	def _duplikat(self, faktura):
		return [{
			"ordinalNumber": 1, "invoiceNumber": faktura.name,
			"referenceNumber": "20261204-EE-0000000000-0000000000-00",
			"statusCode": 440, "statusDescription": "Duplikat faktury",
			"statusDetails": ["Duplikat faktury o numerze KSeF: %s" % self.NUMER_KSEF],
		}]

	def test_check_status_445_bez_listy_faktur(self):
		"""Odrzucona sesja bez szczegółów (stary klient Java) - błąd z kodem KSeF."""
		faktura = self.hfb_faktura()
		log = self._log_check_status(faktura)

		log._handle_ksef_success(self._wynik_445())

		self.assertEqual(log.ksef_operation, "failed")
		self.assertEqual(log.state, "error")
		self.assertIn("KSeF error 445", log.provider_message)

	def test_check_status_duplikat_nowej_faktury_to_blad(self):
		"""Numer faktury użyty już w KSeF dla innej faktury - błąd z numerem i opisem KSeF."""
		faktura = self.hfb_faktura()
		log = self._log_check_status(faktura)

		log._handle_ksef_success(self._wynik_445(self._duplikat(faktura)))

		self.assertEqual(log.ksef_operation, "failed")
		self.assertEqual(log.state, "error")
		self.assertIn("Duplikat faktury", log.provider_message)
		self.assertIn(faktura.name, log.provider_message)
		self.assertIn(self.NUMER_KSEF, log.provider_message)
		self.assertFalse(faktura.ksef_number)

	def test_check_status_duplikat_ponownej_wysylki_to_sukces(self):
		"""Ta sama faktura wysłana ponownie (ma już ten numer KSeF) - koniec bez błędu."""
		faktura = self.hfb_faktura()
		faktura.ksef_number = self.NUMER_KSEF
		log = self._log_check_status(faktura)

		log._handle_ksef_success(self._wynik_445(self._duplikat(faktura)))

		self.assertEqual(log.ksef_operation, "completed")
		self.assertNotEqual(log.state, "error")
		self.assertIn(self.NUMER_KSEF, log.provider_message)

	def test_check_status_duplikat_inny_numer_ksef_to_blad(self):
		"""Faktura ma numer KSeF, ale duplikat wskazuje inny - to nie ponowna wysyłka."""
		faktura = self.hfb_faktura()
		faktura.ksef_number = "1234563218-20261101-FFFFFFFFFFFF-01"
		log = self._log_check_status(faktura)

		log._handle_ksef_success(self._wynik_445(self._duplikat(faktura)))

		self.assertEqual(log.ksef_operation, "failed")
		self.assertEqual(log.state, "error")
		self.assertIn("Duplikat faktury", log.provider_message)

	def test_reczna_wysylka_zakonczonego_logu_nic_nie_robi(self):
		"""Ponowne „Wyślij” na logu zakończonym błędem nie uruchamia kroku KSeF.

		Bez tego krok z ksef_operation='failed' kończy się „Unknown KSeF operation: failed”,
		nadpisuje komunikat (np. o duplikacie) i planuje ponowienia.
		"""
		faktura = self.hfb_faktura()
		log = self._log_check_status(faktura)
		log._handle_ksef_success(self._wynik_445(self._duplikat(faktura)))
		komunikat = log.provider_message
		Log = type(self.env["communication.log"])

		with patch.object(Log, "_process_single_ksef_step", autospec=True) as krok:
			self.env["communication.log"]._cron_process_ksef_queue(log_ids=[log.id])

		krok.assert_not_called()
		self.assertEqual(log.ksef_operation, "failed")
		self.assertEqual(log.provider_message, komunikat)

	# --- oś faktury: krok „Przyjęcie przez KSeF” wg kodu statusu, nie wg powodzenia zapytania ---

	def _os_po_check_status(self, faktura, wynik):
		"""Krok check_status backendu Java z podstawionym wynikiem klienta."""
		from ...models.communication_provider_ksef import CommunicationLog
		log = self._log_check_status(faktura)
		with patch.object(CommunicationLog, "_execute_ksef_java_operation", return_value=wynik):
			log._execute_ksef_java_operation(log.provider_id)
		return faktura.ksef_accepted_state

	def test_os_duplikat_nowej_faktury_to_blad_przyjecia(self):
		faktura = self.hfb_faktura()
		self.assertEqual(self._os_po_check_status(faktura, self._wynik_445(self._duplikat(faktura))), "error")

	def test_os_sesja_445_bez_listy_to_blad_przyjecia(self):
		faktura = self.hfb_faktura()
		self.assertEqual(self._os_po_check_status(faktura, self._wynik_445()), "error")

	def test_os_ponowna_wysylka_to_przyjecie(self):
		faktura = self.hfb_faktura()
		faktura.ksef_number = self.NUMER_KSEF
		self.assertEqual(self._os_po_check_status(faktura, self._wynik_445(self._duplikat(faktura))), "success")

	def test_os_sesja_200_to_przyjecie(self):
		faktura = self.hfb_faktura()
		wynik = {"success": True, "data": {"statusCode": 200, "statusDescription": "Sesja przetworzona"}}
		self.assertEqual(self._os_po_check_status(faktura, wynik), "success")

	def test_os_sesja_w_toku_bez_zmiany(self):
		faktura = self.hfb_faktura()
		wynik = {"success": True, "data": {"statusCode": 170, "statusDescription": "Sesja zamknięta, przetwarzanie"}}
		self.assertFalse(self._os_po_check_status(faktura, wynik))

	def test_os_status_faktury_440_backend_python(self):
		"""Backend Python: status faktury (nie sesji) 440 z numerem KSeF w szczegółach."""
		faktura = self.hfb_faktura()
		log = self._log_check_status(faktura)
		dane = {"status": {"code": 440, "description": "Duplikat faktury",
		                   "details": ["Duplikat faktury o numerze KSeF: %s" % self.NUMER_KSEF]}}
		self.assertEqual(log._ksef_stan_przyjecia(dane), "error")
		faktura.ksef_number = self.NUMER_KSEF
		self.assertEqual(log._ksef_stan_przyjecia(dane), "success")

	# --- formularz faktury: przyczyna odrzucenia widoczna dla użytkownika ---

	def test_komunikat_faktury_przy_duplikacie(self):
		"""Komunikat na fakturze (ksef_process_message) podaje przyczynę - duplikat, numer faktury i numer KSeF."""
		faktura = self.hfb_faktura()
		log = self._log_check_status(faktura)
		faktura.ksef_log_id = log

		log._handle_ksef_success(self._wynik_445(self._duplikat(faktura)))

		self.assertEqual(faktura.ksef_process_state, "error")
		self.assertIn("Duplikat faktury", faktura.ksef_process_message)
		self.assertIn(faktura.name, faktura.ksef_process_message)
		self.assertIn(self.NUMER_KSEF, faktura.ksef_process_message)

	def test_komunikat_faktury_bez_komunikatu_logu(self):
		"""Log bez komunikatu - na fakturze jak dotąd dane sesji z odpowiedzi KSeF."""
		faktura = self.hfb_faktura()
		log = self._log_check_status(faktura)
		faktura.ksef_log_id = log
		log.write({
			"ksef_status": "failed",
			"ksef_operation": "failed",
			"provider_message": False,
			"payload_response": json.dumps(self._wynik_445()),
		})

		self.assertIn("Status Sesji: 445", faktura.ksef_process_message)

	def test_migracja_przelicza_komunikat_odrzuconych_faktur(self):
		"""Migracja 2.15: faktury odrzucone przed zmianą dostają komunikat z logu zamiast danych sesji."""
		faktura = self.hfb_faktura()
		log = self._log_check_status(faktura)
		faktura.ksef_log_id = log
		log._handle_ksef_success(self._wynik_445(self._duplikat(faktura)))
		self.env.flush_all()
		# stan sprzed 2.15 - zapisany ogólny komunikat
		self.env.cr.execute("UPDATE account_move SET ksef_process_message = %s WHERE id = %s",
							("Operacja zakończona błędem", faktura.id))
		self.env.invalidate_all()

		self.env["account.move"]._ksef_przelicz_komunikaty_bledow()

		self.assertIn("Duplikat faktury", faktura.ksef_process_message)
		self.assertIn(self.NUMER_KSEF, faktura.ksef_process_message)

	# --- ważność tokenów KSeF: bez zbędnego logowania przed każdym krokiem ---

	def _log_z_tokenami(self, waznosc):
		from datetime import datetime, timezone
		log = self._log_check_status(self.hfb_faktura())
		log.session_runtime = json.dumps({"tokens": {
			"accessToken": "a", "refreshToken": "r",
			"accessTokenValidUntil": waznosc(datetime.now(timezone.utc)),
		}})
		return log

	def test_tokeny_wazne_format_ksef(self):
		"""Data ważności jak z KSeF (7 cyfr ułamka, +00:00) - token ważny, bez ponownego logowania."""
		from datetime import timedelta
		log = self._log_z_tokenami(lambda teraz: (teraz + timedelta(minutes=14)).strftime("%Y-%m-%dT%H:%M:%S.%f") + "1+00:00")
		wazny, odswiez, opis = log._check_tokens_validity()
		self.assertTrue(wazny, opis)
		self.assertFalse(odswiez, opis)

	def test_tokeny_wazne_format_z(self):
		from datetime import timedelta
		log = self._log_z_tokenami(lambda teraz: (teraz + timedelta(minutes=14)).strftime("%Y-%m-%dT%H:%M:%SZ"))
		wazny, _odswiez, opis = log._check_tokens_validity()
		self.assertTrue(wazny, opis)

	def test_tokeny_wygasle(self):
		from datetime import timedelta
		log = self._log_z_tokenami(lambda teraz: (teraz - timedelta(minutes=1)).isoformat())
		wazny, odswiez, opis = log._check_tokens_validity()
		self.assertFalse(wazny, opis)
		self.assertTrue(odswiez, opis)

	def test_tokeny_providera_wazne_format_ksef(self):
		"""Planowanie importu listy: ważne tokeny providera (format KSeF) używane ponownie, bez logowania."""
		from datetime import datetime, timedelta, timezone
		teraz = datetime.now(timezone.utc)
		Log = self.env["communication.log"]
		wazne = {"accessTokenValidUntil": (teraz + timedelta(minutes=14)).strftime("%Y-%m-%dT%H:%M:%S.%f") + "1+00:00"}
		wygasle = {"accessTokenValidUntil": (teraz + timedelta(minutes=2)).isoformat()}
		self.assertTrue(Log._are_tokens_valid(wazne))
		self.assertFalse(Log._are_tokens_valid(wygasle))   # bufor 5 minut

	# --- wywołanie klienta Java: poziom logu i komunikat błędu ---

	LOGGER_KSEF = "odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef"

	def _java(self, kod, stdout, stderr):
		"""_call_java_jar z podstawionym procesem Javy."""
		import tempfile
		from unittest.mock import MagicMock
		proces = MagicMock(returncode=kod)
		proces.communicate.return_value = (stdout, stderr)
		with tempfile.NamedTemporaryFile(suffix=".jar") as jar, \
				patch("odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef.subprocess.Popen",
					  return_value=proces):
			return self.env["communication.provider.ksef"]._call_java_jar(jar.name, {"operation": "test"})

	def test_java_diagnostyka_bez_bledu_w_logu(self):
		"""Udane wywołanie: komunikaty klienta (stderr) to diagnostyka - nie ERROR w logu serwera."""
		with self.assertNoLogs(self.LOGGER_KSEF, level="WARNING"):
			wynik = self._java(0, '{"success": true, "data": {}}', "Open session: HTTP 201\n")
		self.assertTrue(wynik["success"])

	def test_java_blad_z_przyczyna_na_stdout(self):
		"""Błąd JVM wypisany na stdout (np. za mało pamięci) - przyczyna w komunikacie, nie „No error message”."""
		with self.assertLogs(self.LOGGER_KSEF, level="ERROR"):
			wynik = self._java(1, "Error occurred during initialization of VM\nCould not reserve enough space\n", "")
		self.assertFalse(wynik["success"])
		self.assertIn("Could not reserve enough space", wynik["error"])

	# --- dane wrażliwe w logu komunikacji: podgląd zamaskowany, pełne dane tylko dla administratora (#20 p. 3) ---

	TOKEN_DOSTEPU = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ0ZXN0LXRva2VuLWRvc3RlcHUifQ.QUJDREVGR0hJSktMTU5PUFFSUw9kQ"
	TOKEN_ODSWIEZANIA = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ0ZXN0LXRva2VuLW9kc3dpZXphbmlhIn0.WllYV1ZVVFNSUVBPTk1MS0pJSA7mZ"
	KLUCZ_AES = "c2VrcmV0bnkta2x1Y3otYWVzLTI1Ni10ZXN0b3d5LTAxMjM="
	WEKTOR_IV = "d2VrdG9yLWl2LXRlc3Rvd3k="

	def _log_z_sekretami(self):
		log = self._log_check_status(self.hfb_faktura())
		kontekst = json.dumps({
			"tokens": {
				"accessToken": self.TOKEN_DOSTEPU,
				"refreshToken": self.TOKEN_ODSWIEZANIA,
				"accessTokenValidUntil": "2026-12-07T10:15:00.1234567+00:00",
			},
			"encryptionDebug": {"aesKeyBase64": self.KLUCZ_AES, "ivBase64": self.WEKTOR_IV},
			"referenceNumber": "20261207-SO-0000000000-0000000000-00",
		})
		log.write({
			"session_runtime": kontekst,
			"payload_context": kontekst,
			"payload_request": "Authorization: Bearer %s" % self.TOKEN_DOSTEPU,
			"payload_response": json.dumps({"accessToken": {"token": self.TOKEN_DOSTEPU}}),
		})
		return log

	def _sekrety(self):
		return (self.TOKEN_DOSTEPU, self.TOKEN_ODSWIEZANIA, self.KLUCZ_AES, self.WEKTOR_IV)

	def test_podglad_logu_bez_tokenow_i_klucza_aes(self):
		"""Pola podglądu: tokeny skrócone (początek…koniec), klucz AES i IV ukryte; metadane czytelne."""
		log = self._log_z_sekretami()
		podglady = {
			"session_runtime": log.session_runtime_podglad,
			"payload_context": log.payload_context_podglad,
			"payload_request": log.payload_request_podglad,
			"payload_response": log.payload_response_podglad,
		}
		for pole, tekst in podglady.items():
			self.assertTrue(tekst, pole)
			for sekret in self._sekrety():
				self.assertNotIn(sekret, tekst, pole)
		runtime = log.session_runtime_podglad
		self.assertIn(self.TOKEN_DOSTEPU[:4] + "…" + self.TOKEN_DOSTEPU[-4:], runtime)
		self.assertIn("2026-12-07T10:15:00.1234567+00:00", runtime)        # ważność tokenu
		self.assertIn("20261207-SO-0000000000-0000000000-00", runtime)     # numer referencyjny
		self.assertNotIn(self.KLUCZ_AES[:4], runtime)                      # klucz AES bez fragmentów
		# moduł nadal ma pełne dane do kolejnych kroków
		self.assertIn(self.TOKEN_DOSTEPU, log.session_runtime)

	def test_pelne_dane_logu_tylko_dla_administratora(self):
		"""Użytkownik „Wysyłka faktur do KSeF” czyta log faktury, ale bez surowych pól z tokenami."""
		from odoo.exceptions import AccessError
		log = self._log_z_sekretami()
		grupy = "group_ids" if "group_ids" in self.env["res.users"]._fields else "groups_id"  # do 18: groups_id
		ksiegowa = self.env["res.users"].create({
			"name": "Księgowa – log KSeF",
			"login": "ksiegowa_log_ksef",
			"company_id": self.env.company.id,
			"company_ids": [(6, 0, self.env.company.ids)],
			grupy: [(6, 0, [
				self.env.ref("account.group_account_manager").id,
				self.env.ref("hfb_xmlmap_exporter.group_communication_log_reader").id,
				self.env.ref("hfb_xmlmap_exporter.group_xml_export_admin").id,
			])],
		})
		self.assertFalse(ksiegowa.has_group("base.group_system"))
		log_k = log.with_user(ksiegowa)
		self.assertEqual(log_k.ksef_operation, "check_status")
		for pole in ("session_runtime", "payload_context", "payload_request", "payload_response"):
			with self.assertRaises(AccessError, msg=pole):
				log_k.invalidate_recordset()
				log_k.read([pole])
		podglad = log_k.session_runtime_podglad
		self.assertIn(self.TOKEN_DOSTEPU[:4] + "…", podglad)
		for sekret in self._sekrety():
			self.assertNotIn(sekret, podglad)
		# formularz logu otwiera się bez błędu dostępu
		log_k.get_views([(False, "form")])

	# --- polecenie Java z konfiguracji providera (np. odoo.sh: JRE w ~/data/java, bez Javy w PATH) ---

	def _java_z_poleceniem(self, polecenie, **popen):
		import tempfile
		from unittest.mock import MagicMock
		proces = MagicMock(returncode=0)
		proces.communicate.return_value = ('{"success": true, "data": {}}', "")
		konfiguracja = self.env["communication.provider.ksef"].new({"java_command": polecenie})
		with tempfile.NamedTemporaryFile(suffix=".jar") as jar, \
				patch("odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef.subprocess.Popen",
					  return_value=proces, **popen) as popen_mock:
			wynik = konfiguracja._call_java_jar(jar.name, {"operation": "test"})
		return wynik, popen_mock

	def test_java_polecenie_z_providera(self):
		"""Provider wskazuje Javę spoza PATH - moduł uruchamia właśnie ją."""
		wynik, popen = self._java_z_poleceniem(" /home/odoo/data/java/bin/java ")
		self.assertTrue(wynik["success"])
		self.assertEqual(popen.call_args[0][0][0], "/home/odoo/data/java/bin/java")
		self.assertIn("-Xmx2g", popen.call_args[0][0])

	def test_java_polecenie_domyslne(self):
		self.assertEqual(self.env["communication.provider.ksef"].new({}).java_command, "java")
		_wynik, popen = self._java_z_poleceniem(False)
		self.assertEqual(popen.call_args[0][0][0], "java")

	def test_java_brak_polecenia_czytelny_blad(self):
		"""Brak Javy pod wskazaną ścieżką - komunikat wskazuje pole i ścieżkę."""
		with self.assertLogs(self.LOGGER_KSEF, level="ERROR"):
			wynik, _popen = self._java_z_poleceniem("/brak/java/bin/java", side_effect=FileNotFoundError(2, "No such file"))
		self.assertFalse(wynik["success"])
		self.assertIn("/brak/java/bin/java", wynik["error"])
		self.assertIn("Polecenie Java", wynik["error"])

	# --- środowisko Java z punktu zaczepienia: moduł dodatkowy (paczka klienta Java) podaje Javę i JAR ---

	MODEL_KSEF = "odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef.CommunicationProviderKsef"

	def _srodowisko(self, **zmiany):
		srodowisko = {"java": "/paczka/java/bin/java", "jar_directory": "", "jar_wspolny": None}
		srodowisko.update(zmiany)
		return patch(f"{self.MODEL_KSEF}._ksef_java_srodowisko", autospec=True, return_value=srodowisko)

	def _java_jeden_jar(self, jar_operacji, stdout='{"success": true, "data": {}}', **popen):
		"""_call_java_jar w trybie „jeden JAR + klasa główna” z podstawionym procesem Javy."""
		import tempfile
		from unittest.mock import MagicMock
		proces = MagicMock(returncode=0)
		proces.communicate.return_value = (stdout, "")
		with tempfile.NamedTemporaryFile(suffix=".jar") as jar, self._srodowisko(jar_wspolny=jar.name), \
				patch("odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef.subprocess.Popen",
					  return_value=proces, **popen) as popen_mock:
			konfiguracja = self.env["communication.provider.ksef"].new({})
			wynik = konfiguracja._call_java_jar(jar.name, {"operation": "test"}, operacja_jar=jar_operacji)
			return wynik, popen_mock, jar.name

	def test_java_srodowisko_domyslne_z_pol_providera(self):
		"""Bez modułu dodatkowego środowisko Java pochodzi z pól providera - jak dotąd."""
		konfiguracja = self.env["communication.provider.ksef"].new(
			{"java_command": " /opt/java/bin/java ", "jar_directory": "/opt/ksef/client/"})
		self.assertEqual(konfiguracja._ksef_java_srodowisko(), {
			"java": "/opt/java/bin/java", "jar_directory": "/opt/ksef/client/", "jar_wspolny": None})
		self.assertEqual(self.env["communication.provider.ksef"].new({"java_command": False})
			._ksef_java_srodowisko()["java"], "java")

	def test_java_polecenie_ze_srodowiska(self):
		"""Polecenie Java bierze się ze środowiska (punkt zaczepienia), nie wprost z pola."""
		import tempfile
		from unittest.mock import MagicMock
		proces = MagicMock(returncode=0)
		proces.communicate.return_value = ('{"success": true, "data": {}}', "")
		with tempfile.NamedTemporaryFile(suffix=".jar") as jar, self._srodowisko(), \
				patch("odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef.subprocess.Popen",
					  return_value=proces) as popen:
			self.env["communication.provider.ksef"].new({})._call_java_jar(jar.name, {"operation": "test"})
		argumenty = popen.call_args[0][0]
		self.assertEqual(argumenty[0], "/paczka/java/bin/java")
		self.assertEqual(argumenty[argumenty.index("-jar") + 1], jar.name)

	def test_java_jeden_jar_klasa_glowna(self):
		"""Tryb „jeden JAR”: -cp <wspólny JAR> <klasa główna operacji> i argumenty JSON jak dotąd."""
		wynik, popen, jar = self._java_jeden_jar("ksef-auth.jar")
		self.assertTrue(wynik["success"])
		argumenty = popen.call_args[0][0]
		self.assertEqual(argumenty[0], "/paczka/java/bin/java")
		self.assertNotIn("-jar", argumenty)
		self.assertEqual(argumenty[argumenty.index("-cp") + 1:argumenty.index("-cp") + 3],
			[jar, "pl.ksef.auth.Main"])
		self.assertEqual(argumenty[-3:], ["--json-input", "-out", "stdout"])
		self.assertIn("-Xmx2g", argumenty)

	def test_java_jeden_jar_wysylka_bez_argumentow_json(self):
		"""Wysyłka faktury w trybie „jeden JAR” - jak ksef-send-invoice.jar: bez --json-input."""
		_wynik, popen, _jar = self._java_jeden_jar("ksef-send-invoice.jar")
		argumenty = popen.call_args[0][0]
		self.assertEqual(argumenty[-1], "pl.ksef.invoice.Invoice")
		self.assertNotIn("--json-input", argumenty)

	def test_java_jeden_jar_klasy_wszystkich_operacji(self):
		"""Każdy JAR używany przez moduł ma klasę główną w trybie „jeden JAR”."""
		from odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef import KSEF_JAVA_KLASY_GLOWNE
		self.assertEqual(KSEF_JAVA_KLASY_GLOWNE, {
			"ksef-auth.jar": "pl.ksef.auth.Main",
			"ksef-open-session.jar": "pl.ksef.session.Session",
			"ksef-send-invoice.jar": "pl.ksef.invoice.Invoice",
			"ksef-close-session.jar": "pl.ksef.session.SessionClose",
			"ksef-check-status.jar": "pl.ksef.session.CheckSessionStatus",
			"ksef-get-received-invoices.jar": "pl.ksef.invoice.GetReceivedInvoices",
		})

	def test_java_jeden_jar_operacja_bez_klasy_czytelny_blad(self):
		"""Operacja bez klasy w trybie „jeden JAR” (np. download_upo) - błąd bez uruchamiania Javy."""
		wynik, popen, _jar = self._java_jeden_jar("ksef-download-upo.jar")
		self.assertFalse(wynik["success"])
		self.assertIn("ksef-download-upo.jar", wynik["error"])
		popen.assert_not_called()

	def test_java_plik_operacji_ze_srodowiska(self):
		"""Plik do uruchomienia: wspólny JAR, a bez niego JAR operacji z katalogu ze środowiska."""
		import os
		import tempfile
		konfiguracja = self.env["communication.provider.ksef"].new({})
		with tempfile.TemporaryDirectory() as katalog:
			sciezka = os.path.join(katalog, "ksef-auth.jar")
			open(sciezka, "wb").close()
			with self._srodowisko(jar_directory=katalog):
				self.assertEqual(konfiguracja._ksef_java_plik("ksef-auth.jar"), sciezka)
				self.assertFalse(konfiguracja._ksef_java_plik("ksef-check-status.jar"))
			with self._srodowisko(jar_directory=katalog, jar_wspolny=sciezka):
				self.assertEqual(konfiguracja._ksef_java_plik("ksef-check-status.jar"), sciezka)

	# --- limit pamięci workerów Odoo (limit_memory_hard → RLIMIT_AS) nie obejmuje procesu Javy ---

	def test_java_bez_limitu_przestrzeni_adresowej_odoo(self):
		"""
		Java nie dziedziczy miękkiego limitu przestrzeni adresowej workera Odoo (limit_memory_hard):
		JVM rezerwuje przy starcie więcej niż domyślne 2,5 GB. Prawdziwy proces (udawana Java w sh)
		wypisuje swoje limity - miękki musi być równy twardemu.
		"""
		import resource
		import stat
		import tempfile
		miekki, twardy = resource.getrlimit(resource.RLIMIT_AS)
		if miekki == twardy:  # bez limitu Odoo w procesie testów - ustaw miękki jak worker Odoo
			nowy = 64 * 1024 ** 3 if twardy == resource.RLIM_INFINITY else twardy - 1
			resource.setrlimit(resource.RLIMIT_AS, (nowy, twardy))
			self.addCleanup(resource.setrlimit, resource.RLIMIT_AS, (miekki, twardy))
		with tempfile.TemporaryDirectory() as katalog, tempfile.NamedTemporaryFile(suffix=".jar") as jar:
			java = os.path.join(katalog, "java")
			with open(java, "w") as f:
				f.write('#!/bin/sh\ncat >/dev/null\n'
						'echo "{\\"success\\": true, \\"data\\": {\\"miekki\\": \\"$(ulimit -S -v)\\", '
						'\\"twardy\\": \\"$(ulimit -H -v)\\"}}"\n')
			os.chmod(java, os.stat(java).st_mode | stat.S_IXUSR)
			with self._srodowisko(java=java):
				wynik = self.env["communication.provider.ksef"].new({})._call_java_jar(
					jar.name, {"operation": "test"})
		self.assertTrue(wynik.get("success"), wynik)
		self.assertEqual(wynik["data"]["miekki"], wynik["data"]["twardy"])

	def test_java_limit_podnoszony_do_twardego(self):
		"""Podnoszony jest tylko miękki limit, do twardego - twardego (np. z systemd) nie da się przekroczyć."""
		from odoo.addons.hfb_xmlmap_exporter.models import communication_provider_ksef as modul
		with patch.object(modul.resource, "getrlimit", return_value=(2560 * 1024 ** 2, 8 * 1024 ** 3)), \
				patch.object(modul.resource, "setrlimit") as setrlimit:
			modul._java_bez_limitu_pamieci_odoo()
		setrlimit.assert_called_once_with(modul.resource.RLIMIT_AS, (8 * 1024 ** 3, 8 * 1024 ** 3))
		_wynik, popen = self._java_z_poleceniem("java")
		self.assertIs(popen.call_args.kwargs.get("preexec_fn"), modul._java_bez_limitu_pamieci_odoo)


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestStatusFakturyKsef(KsefTestCommon):
	"""2.216: status faktury KSeF 2.0 (backend Python) – kody 100/150 czekają, 200 sukces,
	405–550 kończą przetwarzanie błędem (open-api: InvoiceStatusInfo)."""

	def _log(self, faktura):
		return self.env["communication.log"].sudo().create({
			"direction": "export", "provider_id": self.hfb_provider_importu().id,
			"document_model": "account.move", "document_id": faktura.id,
			"ksef_operation": "check_status", "state": "sent",
		})

	@staticmethod
	def _wynik(kod, opis="", szczegoly=None, upo=None):
		dane = {"status": {"code": kod, "description": opis, "details": szczegoly or []}}
		if upo:
			dane["upoDownloadUrl"] = upo
		return {"success": True, "data": dane}

	def test_nastepna_operacja_utrwalenie(self):
		log = self._log(self.hfb_faktura())
		nastepna = log._determine_next_operation_based_on_result
		self.assertEqual(nastepna("check_status", self._wynik(200, upo="https://example.test/upo")), "download_upo")
		self.assertEqual(nastepna("check_status", self._wynik(200)), "check_status")
		self.assertEqual(nastepna("check_status", self._wynik(150)), "check_status")
		self.assertEqual(nastepna("check_status", self._wynik(100)), "check_status")
		self.assertEqual(nastepna("check_status", self._wynik(440)), "failed")

	def test_kody_konczace_przetwarzanie(self):
		log = self._log(self.hfb_faktura())
		nastepna = log._determine_next_operation_based_on_result
		for kod in (405, 410, 415, 430, 435, 450, 500, 550):
			self.assertEqual(nastepna("check_status", self._wynik(kod)), "failed", kod)
			self.assertTrue(log._ksef_status_faktury_odrzucona(kod), kod)
		for kod in (None, "", 0, 100, 150, 200, "abc"):
			self.assertFalse(log._ksef_status_faktury_odrzucona(kod), kod)
		# oś faktury: te same kody to błąd przyjęcia
		self.assertEqual(log._ksef_stan_przyjecia(self._wynik(410)["data"]), "error")

	def test_opis_odrzucenia_ze_szczegolami(self):
		faktura = self.hfb_faktura()
		log = self._log(faktura)
		opis = log._ksef_opis_odrzucenia(450, "Błąd weryfikacji semantyki dokumentu faktury", ["Pole P_1 nieprawidłowe"])
		self.assertEqual(opis, "Błąd weryfikacji semantyki dokumentu faktury (Pole P_1 nieprawidłowe)")
		# 410 przy zwykłej fakturze sprzedaży – bez komunikatu VAT RR
		opis = log._ksef_opis_odrzucenia(410, "Nieprawidłowy zakres uprawnień", [])
		self.assertEqual(opis, "Nieprawidłowy zakres uprawnień")
