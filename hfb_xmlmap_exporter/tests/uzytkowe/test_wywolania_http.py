"""
Wywołania HTTP do API KSeF (#33, etap 1) – testy utrwalające obecne zachowanie przed przeniesieniem
logowania na wspólną metodę `_make_request` (kontrola limitów API).

Atrapa podstawiona pod `requests.Session.request` – przez nią przechodzi każde wywołanie
(`requests.get`, `requests.post`, `requests.request`), więc testy nie zależą od tego, którą funkcją
biblioteki `requests` moduł wysyła żądanie. Utrwalane: kolejność żądań, metoda, ścieżka, nagłówek
`Authorization` (który token), `Content-Type`, limit czasu, ponowienia `GET /auth/{ref}` i obsługa
błędów HTTP. Odpowiedź 429 – zachowanie z etapu 2 (#33): bez ponowień, wyjątek „odłóż do”.
Wartości tokenów i haseł są testowe.
"""
import datetime
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import urlparse

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs12

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from ..common import KsefTestCommon
from .test_token_ksef import API, REF_TOKENU, TOKEN, AtrapaKsef, _cert

SERWIS = "odoo.addons.hfb_xmlmap_exporter.models.communication_provider_ksef_apiservice"


class Odp:
	"""Odpowiedź HTTP atrapy (podzbiór `requests.Response`)."""

	def __init__(self, dane=None, kod=200, tekst=None, naglowki=None):
		self.status_code = kod
		self._dane = dane
		self.ok = kod < 400
		self.text = tekst if tekst is not None else str(dane)
		self.content = self.text.encode()
		self.headers = naglowki or {}

	def json(self):
		return self._dane

	def raise_for_status(self):
		if not self.ok:
			import requests
			raise requests.exceptions.HTTPError("HTTP %s" % self.status_code, response=self)


def _status(kod, opis="test"):
	return Odp({"status": {"code": kod, "description": opis}})


class AtrapaHttp:
	"""Rejestr wywołań. Odpowiedź z `odpowiedzi[(METODA, ścieżka)]` (lista; ostatnia się powtarza),
	a gdy brak – z AtrapaKsef (logowanie certyfikatem i tokenem)."""

	def __init__(self, ksef=None):
		self.ksef = ksef or AtrapaKsef()
		self.odpowiedzi = {}
		self.wywolania = []

	def __call__(self, method, url, **kw):
		metoda = method.upper()
		sciezka = urlparse(url).path.replace("/v2", "", 1)
		naglowki = dict(kw.get("headers") or {})
		self.wywolania.append({"metoda": metoda, "url": url, "sciezka": sciezka, "naglowki": naglowki,
			"timeout": kw.get("timeout"), "json": kw.get("json"), "data": kw.get("data")})
		kolejka = self.odpowiedzi.get((metoda, sciezka))
		if kolejka:
			return kolejka.pop(0) if len(kolejka) > 1 else kolejka[0]
		if metoda == "POST":
			return self.ksef.post(url, data=kw.get("data"), json=kw.get("json"), headers=naglowki,
				timeout=kw.get("timeout"))
		return self.ksef.get(url, headers=naglowki, timeout=kw.get("timeout"))

	def przebieg(self):
		"""[(metoda, ścieżka, Authorization)]"""
		return [(w["metoda"], w["sciezka"], w["naglowki"].get("Authorization")) for w in self.wywolania]

	def liczba(self, metoda, sciezka):
		return sum(1 for w in self.wywolania if (w["metoda"], w["sciezka"]) == (metoda, sciezka))


class KsefHttpCommon(KsefTestCommon):
	"""Konfiguracja KSeF z certyfikatem testowym, provider i log z tokenami z poprzedniego logowania."""

	HASLO = "test-haslo-p12"		# wartość testowa

	def setUp(self):
		super().setUp()
		from ...models import communication_provider_ksef_apiservice as serwis
		self.modul = serwis
		klucz = ec.generate_private_key(ec.SECP256R1())
		p12 = pkcs12.serialize_key_and_certificates(b"ksef", klucz, _cert(klucz, "Test Auth"), None,
			serialization.BestAvailableEncryption(self.HASLO.encode()))
		zalacznik = self.env["ir.attachment"].sudo().create({"name": "auth.p12", "raw": p12})
		self.konfiguracja = self.env["communication.provider.ksef"].sudo().create({
			"name": "KSeF HTTP", "code": "ksef_http", "auth_type": "certificate", "api_backend": "python",
			"base_url": API, "auth_keystore_p12": zalacznik.id, "auth_keystore_password": self.HASLO,
		})
		self.provider = self.env["communication.provider"].sudo().create({
			"name": "KSeF HTTP", "code": "ksef_http", "provider_type": "ksef",
			"provider_config_id": self.konfiguracja.id,
		})
		# Log z tokenami z poprzedniego logowania – logowanie i odświeżanie nie mogą ich wysyłać
		self.log = self.env["communication.log"].sudo().create({
			"company_id": self.env.company.id, "provider_id": self.provider.id, "direction": "export",
			"ksef_access_token": "STARY-ACCESS", "ksef_refresh_token": "STARY-REFRESH"})

	def _serwis(self):
		return self.modul.ProviderKsefApiService(self.konfiguracja, self.log)

	@contextmanager
	def _siec(self, atrapa):
		with patch("requests.sessions.Session.request", new=lambda _sesja, *a, **k: atrapa(*a, **k)), \
			patch(SERWIS + ".time.sleep") as sen:
			yield sen

	def _token(self):
		self.konfiguracja.write({"auth_type": "ksef_token", "ksef_token": TOKEN})

	def _wyjatek_limitu(self, funkcja, *args, **kwargs):
		"""KsefLimitException bez assertRaises – ten w Odoo wycofuje savepoint, a z nim zapis blokady."""
		try:
			funkcja(*args, **kwargs)
		except self.modul.KsefLimitException as e:
			return e
		self.fail("Oczekiwany KsefLimitException")

	def _okolo(self, kiedy, sekundy):
		"""Termin ≈ teraz + sekundy (tolerancja 5 s)."""
		oczekiwany = fields.Datetime.now() + datetime.timedelta(seconds=sekundy)
		self.assertLess(abs((kiedy - oczekiwany).total_seconds()), 5, (kiedy, oczekiwany))


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestWywolaniaHttpKsef(KsefHttpCommon):

	# ------------------------------------------------------------------ logowanie

	def test_logowanie_certyfikatem_tokeny_w_naglowkach(self):
		atrapa = AtrapaHttp()
		with self._siec(atrapa):
			wynik = self._serwis().auth()
		self.assertTrue(wynik["success"], wynik)
		self.assertEqual(atrapa.przebieg(), [
			("POST", "/auth/challenge", None),
			("POST", "/auth/xades-signature", None),
			("GET", "/auth/REF-AUTH", "Bearer AUTH-TMP"),
			("POST", "/auth/token/redeem", "Bearer AUTH-TMP")])
		self.assertEqual(atrapa.wywolania[1]["naglowki"].get("Content-Type"), "application/xml")
		self.assertEqual({w["timeout"] for w in atrapa.wywolania}, {self.modul.TIMEOUT})
		self.assertEqual((self.log.ksef_access_token, self.log.ksef_refresh_token), ("ACCESS-TEST", "REFRESH-TEST"))

	def test_logowanie_tokenem_tokeny_w_naglowkach(self):
		self._token()
		atrapa = AtrapaHttp()
		with self._siec(atrapa):
			wynik = self._serwis().auth()
		self.assertTrue(wynik["success"], wynik)
		self.assertEqual(atrapa.przebieg(), [
			("POST", "/auth/challenge", None),
			("GET", "/security/public-key-certificates", None),
			("POST", "/auth/ksef-token", None),
			("GET", "/auth/REF-AUTH", "Bearer AUTH-TMP"),
			("POST", "/auth/token/redeem", "Bearer AUTH-TMP"),
			("GET", "/tokens/rev2/" + REF_TOKENU, "Bearer ACCESS-TEST")])
		self.assertEqual(atrapa.wywolania[2]["naglowki"].get("Content-Type"), "application/json")
		self.assertEqual({w["timeout"] for w in atrapa.wywolania}, {self.modul.TIMEOUT})

	def test_status_logowania_ponawiany_co_2_s(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/auth/REF-AUTH")] = [_status(100), _status(100), _status(200)]
		with self._siec(atrapa) as sen:
			wynik = self._serwis().auth()
		self.assertTrue(wynik["success"], wynik)
		self.assertEqual(atrapa.liczba("GET", "/auth/REF-AUTH"), 3)
		self.assertEqual([c.args for c in sen.call_args_list], [(2,), (2,)])

	def test_status_logowania_najwyzej_5_prob(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/auth/REF-AUTH")] = [_status(100)]
		with self._siec(atrapa) as sen:
			wynik = self._serwis().auth()
		self.assertFalse(wynik["success"])
		self.assertIn("Authentication timeout", wynik["error"])
		self.assertEqual(atrapa.liczba("GET", "/auth/REF-AUTH"), 5)
		self.assertEqual(sen.call_count, 5)
		self.assertEqual(atrapa.liczba("POST", "/auth/token/redeem"), 0)
		self.assertEqual(self.log.ksef_access_token, "STARY-ACCESS")

	def test_status_logowania_blad_http_ponawiany(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/auth/REF-AUTH")] = [Odp(kod=500, tekst="awaria")]
		with self._siec(atrapa) as sen:
			wynik = self._serwis().auth()
		self.assertFalse(wynik["success"])
		self.assertIn("Failed to check auth status", wynik["error"])
		self.assertEqual(atrapa.liczba("GET", "/auth/REF-AUTH"), 5)
		self.assertEqual(sen.call_count, 4)

	def test_status_logowania_429_bez_ponowien(self):
		"""Etap 2 (#33): 429 przy statusie logowania – bez ponowień co 2 s, wyjątek „odłóż do” z Retry-After."""
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/auth/REF-AUTH")] = [Odp(kod=429, tekst="Too Many Requests",
			naglowki={"Retry-After": "30"})]
		with self._siec(atrapa) as sen:
			blad = self._wyjatek_limitu(self._serwis().auth)
		self._okolo(blad.do, 30)
		self.assertEqual(atrapa.liczba("GET", "/auth/REF-AUTH"), 1)
		self.assertEqual(sen.call_count, 0)
		self.assertEqual(atrapa.liczba("POST", "/auth/token/redeem"), 0)
		self.assertEqual(self.log.ksef_access_token, "STARY-ACCESS")

	def test_status_logowania_odrzucone(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/auth/REF-AUTH")] = [_status(450, "Błąd weryfikacji")]
		with self._siec(atrapa) as sen:
			wynik = self._serwis().auth()
		self.assertFalse(wynik["success"])
		self.assertIn("Authentication failed with status 450", wynik["error"])
		self.assertEqual(atrapa.liczba("GET", "/auth/REF-AUTH"), 1)
		self.assertEqual(sen.call_count, 0)
		self.assertEqual(atrapa.liczba("POST", "/auth/token/redeem"), 0)

	def test_challenge_blad(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/auth/challenge")] = [Odp(kod=503, tekst="niedostępny")]
		with self._siec(atrapa):
			wynik = self._serwis().auth()
		self.assertFalse(wynik["success"])
		self.assertTrue(wynik["error"].startswith("Failed to get challenge"), wynik["error"])
		self.assertEqual(len(atrapa.wywolania), 1)

	def test_redeem_blad(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/auth/token/redeem")] = [Odp(kod=400, tekst="zły token")]
		with self._siec(atrapa):
			wynik = self._serwis().auth()
		self.assertFalse(wynik["success"])
		self.assertEqual(wynik["error"], "Failed to redeem token: zły token")
		self.assertEqual(self.log.ksef_access_token, "STARY-ACCESS")

	def test_logowanie_tokenem_odrzucone(self):
		self._token()
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/auth/ksef-token")] = [Odp(kod=400, tekst='{"exception": "odrzucony"}')]
		with self._siec(atrapa):
			wynik = self._serwis().auth()
		self.assertFalse(wynik["success"])
		self.assertTrue(wynik["error"].startswith("KSeF odrzucił logowanie tokenem (HTTP 400)"), wynik["error"])
		self.assertEqual(atrapa.liczba("GET", "/auth/REF-AUTH"), 0)

	def test_odczyt_tokenu_rev2_potem_v1(self):
		self._token()
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/tokens/rev2/" + REF_TOKENU)] = [Odp(kod=404, tekst="brak")]
		atrapa.odpowiedzi[("GET", "/tokens/" + REF_TOKENU)] = [Odp({"referenceNumber": REF_TOKENU})]
		with self._siec(atrapa):
			dane = self._serwis()._odczytaj_token("ACCESS-X")
		self.assertEqual(dane, {"referenceNumber": REF_TOKENU})
		self.assertEqual(atrapa.przebieg(), [
			("GET", "/tokens/rev2/" + REF_TOKENU, "Bearer ACCESS-X"),
			("GET", "/tokens/" + REF_TOKENU, "Bearer ACCESS-X")])

	def test_odczyt_tokenu_niedostepny(self):
		self._token()
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/tokens/rev2/" + REF_TOKENU)] = [Odp(kod=404, tekst="brak")]
		atrapa.odpowiedzi[("GET", "/tokens/" + REF_TOKENU)] = [Odp(kod=404, tekst="brak")]
		with self._siec(atrapa), self.assertRaises(UserError) as blad:
			self._serwis()._odczytaj_token("ACCESS-X")
		self.assertIn("Nie udało się odczytać tokenu z KSeF (HTTP 404)", str(blad.exception))

	def test_klucze_publiczne_bez_autoryzacji(self):
		atrapa = AtrapaHttp()
		with self._siec(atrapa):
			klucze = self._serwis()._get_public_keys()
		self.assertTrue(klucze["symmetric"] and klucze["token"])
		self.assertEqual(atrapa.przebieg(), [("GET", "/security/public-key-certificates", None)])

	# ------------------------------------------------------------------ odświeżanie tokenu

	def test_odswiezenie_tokenu_refresh_w_naglowku(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/auth/token/refresh")] = [Odp({"accessToken": {
			"token": "NOWY-ACCESS", "validUntil": "2099-01-01T10:00:00.0000000+00:00"}})]
		with self._siec(atrapa):
			wynik = self._serwis().refresh_tokens()
		self.assertTrue(wynik["success"], wynik)
		self.assertEqual(atrapa.przebieg(), [("POST", "/auth/token/refresh", "Bearer STARY-REFRESH")])
		self.assertEqual(atrapa.wywolania[0]["naglowki"].get("Content-Type"), "application/json")
		self.assertEqual(atrapa.wywolania[0]["timeout"], 30)
		self.assertEqual(self.log.ksef_access_token, "NOWY-ACCESS")
		self.assertEqual(str(self.log.ksef_access_token_valid_until), "2099-01-01 10:00:00")
		self.assertEqual(self.log.ksef_refresh_token, "STARY-REFRESH")

	def test_odswiezenie_401_wymaga_logowania(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/auth/token/refresh")] = [Odp(kod=401, tekst="unauthorized")]
		with self._siec(atrapa):
			wynik = self._serwis().refresh_tokens()
		self.assertEqual(wynik, {"success": False, "error": "Refresh token expired or invalid", "requires_auth": True})

	def test_odswiezenie_blad_http(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/auth/token/refresh")] = [Odp(kod=500, tekst="awaria")]
		with self._siec(atrapa):
			wynik = self._serwis().refresh_tokens()
		self.assertFalse(wynik["success"])
		self.assertNotIn("requires_auth", wynik)
		self.assertEqual(wynik["error"], "Failed to refresh tokens: awaria")

	# ------------------------------------------------------------------ _make_request

	def test_make_request_token_z_logu_adres_i_limit_czasu(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/sessions/ABC")] = [Odp({"ok": True})]
		with self._siec(atrapa):
			odp = self._serwis()._make_request("GET", "/sessions/ABC", headers={"Accept": "application/xml"})
		self.assertEqual(odp.json(), {"ok": True})
		w = atrapa.wywolania[0]
		self.assertEqual(w["url"], API + "/sessions/ABC")
		self.assertEqual(w["naglowki"], {"Accept": "application/xml", "Authorization": "Bearer STARY-ACCESS"})
		self.assertEqual(w["timeout"], self.modul.TIMEOUT)

	def test_make_request_bez_tokenu_w_logu(self):
		self.log.write({"ksef_access_token": False})
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/sessions/ABC")] = [Odp({})]
		with self._siec(atrapa):
			self._serwis()._make_request("GET", "/sessions/ABC")
		self.assertNotIn("Authorization", atrapa.wywolania[0]["naglowki"])

	def test_make_request_pelny_adres(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/sessions/ABC")] = [Odp({})]
		with self._siec(atrapa):
			self._serwis()._make_request("GET", API + "/sessions/ABC")
		self.assertEqual(atrapa.wywolania[0]["url"], API + "/sessions/ABC")

	def test_make_request_401_z_waznym_refresh(self):
		self.log.write({"ksef_refresh_token_valid_until": fields.Datetime.now() + datetime.timedelta(days=1)})
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/sessions/ABC")] = [Odp(kod=401, tekst="expired")]
		with self._siec(atrapa), self.assertRaises(self.modul.TokenExpiredException):
			self._serwis()._make_request("GET", "/sessions/ABC")
		self.assertEqual(len(atrapa.wywolania), 1)

	def test_make_request_401_bez_refresh_planuje_logowanie(self):
		self.log.write({"ksef_refresh_token_valid_until": False, "ksef_operation": "check_status",
			"ksef_status": "in_progress"})
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("GET", "/sessions/ABC")] = [Odp(kod=401, tekst="expired")]
		# assertRaises w Odoo wycofuje savepoint – zapis w logu sprawdzany bez niego
		blad = None
		with self._siec(atrapa):
			try:
				self._serwis()._make_request("GET", "/sessions/ABC")
			except UserError as e:
				blad = e
		self.assertIn("Token expired - reauthentication scheduled", str(blad))
		self.assertEqual((self.log.ksef_operation, self.log.ksef_status), ("auth", "pending"))
		self.assertTrue(self.log.ksef_next_execution)

	def test_make_request_blad_http(self):
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/sessions/online")] = [Odp(kod=500, tekst="awaria")]
		with self._siec(atrapa), self.assertRaises(UserError) as blad:
			self._serwis()._make_request("POST", "/sessions/online", json={})
		self.assertEqual(str(blad.exception), "KSeF API Error: awaria")
		self.assertEqual(len(atrapa.wywolania), 1)

	def test_make_request_429_odklada(self):
		"""Etap 2 (#33): 429 – bez ponowienia, wyjątek „odłóż do” (termin z Retry-After) i blokada NIP-u."""
		atrapa = AtrapaHttp()
		atrapa.odpowiedzi[("POST", "/sessions/online")] = [Odp(kod=429, tekst="Too Many Requests",
			naglowki={"Retry-After": "30"})]
		with self._siec(atrapa) as sen:
			blad = self._wyjatek_limitu(self._serwis()._make_request, "POST", "/sessions/online", json={})
		self.assertIsInstance(blad, UserError)
		self.assertTrue(str(blad).startswith("Limit KSeF – spróbuj po "), str(blad))
		self.assertEqual(blad.przyczyna, "HTTP 429 POST /v2/sessions/online")
		self._okolo(blad.do, 30)
		self.assertEqual(len(atrapa.wywolania), 1)
		self.assertEqual(sen.call_count, 0)
