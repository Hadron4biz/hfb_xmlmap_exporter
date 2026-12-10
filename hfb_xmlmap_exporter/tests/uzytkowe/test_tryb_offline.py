import base64
import hashlib
import importlib.util
import re
from datetime import timedelta
from unittest.mock import patch

from lxml import etree

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tools.misc import file_path

from ..common import MODULE, KsefTestCommon, binarne
from ...models.communication_provider_ksef_apiservice import ProviderKsefApiService


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestTrybOffline(KsefTestCommon):
	"""Wystawienie faktury w trybie offline (#27, etap 1).

	Przed zmianą (2.38) test utrwalił zachowanie i wykrył dwa błędy: zapis nieistniejącego statusu `superseded`
	przy zamykaniu logu źródłowego oraz blokadę „Wystaw offline” po nieudanej wysyłce online (stan error).
	"""

	MIGRACJA = "20.0.2.39"

	def setUp(self):
		super().setUp()
		self.latarnia = self.env["communication.provider.ksef.latarnia"].sudo().create({
			"name": "Latarnia produkcja", "code": "lat_prd", "environment": "production"})
		self.konfiguracja = self.env["communication.provider.ksef"].sudo().create({
			"name": "KSeF offline", "code": "ksef_offline", "jet_api_key": "test", "jet_api_token": "test",
		})
		self.provider = self.env["communication.provider"].sudo().create({
			"name": "KSeF offline", "code": "ksef_offline", "provider_type": "ksef",
			"provider_config_id": self.konfiguracja.id,
		})
		self.Log = self.env["communication.log"].sudo()
		self.Zdarzenie = self.env["ksef.latarnia.zdarzenie"].sudo()
		teraz = fields.Datetime.now()
		self.awaria = self.Zdarzenie.create({"name": "Awaria", "category": "FAILURE", "environment": "production",
			"start": teraz - timedelta(hours=2)})
		self.niedostepnosc = self.Zdarzenie.create({"name": "Prace", "category": "MAINTENANCE",
			"environment": "production", "start": teraz - timedelta(days=3), "end": teraz - timedelta(days=3, hours=-2)})

	def hfb_faktura(self, *args, **kwargs):
		"""Zaksięgowana faktura jest od razu zweryfikowana (jak przed „Zatwierdź wysłanie”) - bez tego tryb offline
		jest zablokowany (2.52)."""
		faktura = super().hfb_faktura(*args, **kwargs)
		if faktura.state == "posted":
			self.assertEqual(self.hfb_bledy_xsd(faktura), [])
		return faktura

	def _proba_online(self, faktura, state="generated", xml=None):
		"""Log wysyłki online z XML (niewysłany albo z błędem) - log źródłowy dla trybu offline.
		Jak log z „Zatwierdź wysłanie”: bez operacji. XML - z szablonu faktury (zgodny z XSD)."""
		if xml is None:
			xml = faktura.xml_export_template_id.sudo().generate_xml(faktura, in_memory=True)
		return self.Log.create({
			"company_id": faktura.company_id.id, "provider_id": self.provider.id,
			"document_model": "account.move", "document_id": faktura.id,
			"direction": "export", "state": state,
			"status": "error" if state == "error" else "success",
			"file_name": "faktura.xml", "file_data": binarne(xml),
		})

	def _payload(self, faktura):
		serwis = object.__new__(ProviderKsefApiService)
		serwis.log = self.Log.create({
			"company_id": faktura.company_id.id, "provider_id": self.provider.id,
			"document_model": "account.move", "document_id": faktura.id, "direction": "export",
		})
		return serwis._extend_send_invoice_payload({"invoiceHash": "x"})

	# --- zachowanie utrwalone przed zmianą (wartości trybu wg 2.39) ------------------------------------
	def test_wymagany_rodzaj_i_uzasadnienie(self):
		faktura = self.hfb_faktura()
		with self.assertRaises(ValidationError):
			faktura.write({"ksef_issue_mode": "offline", "ksef_offline_reason": "Brak dostępu"})
		with self.assertRaises(ValidationError):
			faktura.write({"ksef_issue_mode": "offline", "ksef_offline_mode": "offline24"})

	def test_wystawienie_offline_po_probie_online(self):
		faktura = self.hfb_faktura()
		zrodlo = self._proba_online(faktura)
		faktura.write({"ksef_offline_mode": "offline24", "ksef_offline_reason": "Brak dostępu do sieci"})

		faktura.action_issue_ksef_offline()

		log = faktura.ksef_log_id
		self.assertNotEqual(log, zrodlo)
		self.assertEqual((faktura.ksef_issue_mode, log.state), ("offline", "offline_pending"))
		self.assertEqual((zrodlo.state, zrodlo.status), ("superseded", "warning"))
		self.assertEqual(log.context_json["offline_mode"], "offline24")
		self.assertEqual(log.context_json["origin_log_id"], zrodlo.id)

	def test_wystawienie_offline_po_bledzie_online(self):
		"""Nieudana wysyłka online (stan error) nie jest „aktywnym procesem OFFLINE”."""
		faktura = self.hfb_faktura()
		self._proba_online(faktura, state="error")
		faktura.write({"ksef_offline_mode": "offline24", "ksef_offline_reason": "KSeF nie odpowiada"})

		faktura.action_issue_ksef_offline()

		self.assertEqual(faktura.ksef_log_id.state, "offline_pending")
		with self.assertRaises(UserError):
			faktura.write({"ksef_issue_mode": "online"})
			faktura.action_issue_ksef_offline()

	@staticmethod
	def _hash(xml_bytes):
		return base64.b64encode(hashlib.sha256(xml_bytes).digest()).decode()

	def test_wystawienie_offline_bez_proby_online(self):
		"""#27 etap 2: bez wcześniejszego logu XML powstaje przy wystawieniu i jest zamrożony w logu offline."""
		faktura = self.hfb_faktura()
		faktura.xml_export_template_id.sudo().provider_id = self.provider
		faktura.write({"ksef_offline_mode": "offline24", "ksef_offline_reason": "Brak dostępu"})

		faktura.action_issue_ksef_offline()

		log = faktura.ksef_log_id
		xml = faktura._ksef_log_xml_bytes(log)
		self.assertEqual((faktura.ksef_issue_mode, log.state), ("offline", "offline_pending"))
		self.assertEqual(xml, self.hfb_xml(faktura))
		self.assertEqual((log.provider_id, log.template_id), (self.provider, faktura.xml_export_template_id))
		self.assertEqual(log.file_name, faktura._ksef_export_file_name())
		self.assertFalse(log.context_json["origin_log_id"])
		self.assertEqual((log.ksef_invoice_hash, faktura.ksef_invoice_hash), (self._hash(xml), self._hash(xml)))

	def test_hash_z_zamrozonego_xml(self):
		"""Hash KOD I liczony z XML logu offline - nadpisuje wcześniej zapamiętaną wartość."""
		faktura = self.hfb_faktura()
		zrodlo = self._proba_online(faktura)
		xml = faktura._ksef_log_xml_bytes(zrodlo)
		faktura.ksef_invoice_hash = "STARY"
		faktura.write({"ksef_offline_mode": "offline24", "ksef_offline_reason": "Brak dostępu"})

		faktura.action_issue_ksef_offline()

		self.assertEqual(faktura.ksef_invoice_hash, self._hash(xml))
		self.assertEqual(faktura.ksef_log_id.ksef_invoice_hash, self._hash(xml))

	# --- 2.52: tylko faktura zweryfikowana, zamrażany XML zgodny z XSD ---------------------------------
	def test_offline_wymaga_weryfikacji(self):
		faktura = self.hfb_faktura()
		faktura.xsd_validation_state = "none"
		faktura.write({"ksef_offline_mode": "offline24", "ksef_offline_reason": "Brak dostępu"})
		for akcja in (faktura.action_open_ksef_offline_wizard, faktura.action_issue_ksef_offline):
			with self.assertRaisesRegex(UserError, "nie jest zweryfikowana"):
				akcja()
		widok = etree.fromstring(self.env["account.move"].get_view(view_type="form")["arch"])
		przycisk = widok.xpath("//button[@name='action_open_ksef_offline_wizard']")[0]
		self.assertIn("xsd_validation_state != 'valid'", przycisk.get("invisible"))

	def test_offline_xml_z_proby_online_niezgodny_z_xsd(self):
		faktura = self.hfb_faktura()
		self._proba_online(faktura, state="error", xml=b"<Faktura/>")
		faktura.write({"ksef_offline_mode": "offline24", "ksef_offline_reason": "Brak dostępu"})
		with self.assertRaisesRegex(UserError, "XSD"):
			faktura.action_issue_ksef_offline()
		self.assertEqual(faktura.ksef_issue_mode, "online")

	def test_offline_bez_proby_online_xml_niezgodny_z_xsd(self):
		faktura = self.hfb_faktura()
		faktura.xml_export_template_id.sudo().provider_id = self.provider
		faktura.write({"ksef_offline_mode": "offline24", "ksef_offline_reason": "Brak dostępu"})
		Szablon = type(self.env["xml.export.template"])
		with patch.object(Szablon, "generate_xml", lambda szablon, rekord, in_memory=False: b"<Faktura/>"):
			with self.assertRaisesRegex(UserError, "XSD"):
				faktura.action_issue_ksef_offline()

	def test_cofniecie_do_szkicu_kasuje_weryfikacje(self):
		faktura = self.hfb_faktura()
		self.assertEqual(faktura.xsd_validation_state, "valid")
		faktura.button_draft()
		self.assertEqual(faktura.xsd_validation_state, "none")

	def test_warunki_wystawienia_offline(self):
		"""Odmowa: faktura niezaksięgowana, z numerem KSeF, wysłana; błędy biznesowe przed generowaniem XML."""
		szkic = self.hfb_faktura(zatwierdz=False)
		z_numerem = self.hfb_faktura()
		z_numerem.ksef_number = "1111111111-20261110-ABCDEF-01"
		wyslana = self.hfb_faktura()
		self._proba_online(wyslana, state="sent")
		samemu_sobie = self.hfb_faktura(zatwierdz=False)
		samemu_sobie.partner_id = self.env.company.partner_id
		samemu_sobie.action_post()
		samemu_sobie.xml_export_template_id.sudo().provider_id = self.provider
		for faktura in (szkic, z_numerem, wyslana, samemu_sobie):
			faktura.write({"ksef_offline_mode": "offline24", "ksef_offline_reason": "Brak dostępu"})
			with self.subTest(faktura=faktura.id), self.assertRaises(UserError):
				faktura.action_issue_ksef_offline()
			self.assertEqual(faktura.ksef_issue_mode, "online")

	def test_zapytanie_bez_invoicing_mode(self):
		"""invoicingMode nie istnieje w SendInvoiceRequest - offline zgłasza tylko offlineMode."""
		faktura = self.hfb_faktura()
		self.assertEqual(self._payload(faktura), {"invoiceHash": "x"})
		for tryb in ("offline24", "offline", "awaryjny", "calkowita"):
			with self.subTest(tryb=tryb):
				faktura.ksef_offline_mode = tryb
				self.assertEqual(self._payload(faktura), {"invoiceHash": "x", "offlineMode": True})

	# --- 2.39: zdarzenie Latarni ------------------------------------------------------------------------
	def test_tryb_awaryjny_wymaga_zdarzenia(self):
		faktura = self.hfb_faktura()
		self._proba_online(faktura, state="error")
		faktura.write({"ksef_offline_mode": "awaryjny", "ksef_offline_reason": "Awaria KSeF"})
		with self.assertRaises(UserError):
			faktura.action_issue_ksef_offline()
		faktura.ksef_latarnia_zdarzenie_id = self.niedostepnosc
		with self.assertRaises(UserError):
			faktura.action_issue_ksef_offline()

		faktura.ksef_latarnia_zdarzenie_id = self.awaria
		faktura.action_issue_ksef_offline()

		self.assertEqual(faktura.ksef_log_id.context_json["latarnia_zdarzenie_id"], self.awaria.id)
		self.assertEqual((faktura.ksef_latarnia_start, faktura.ksef_latarnia_end), (self.awaria.start, False))

	def test_offline24_bez_zdarzenia(self):
		faktura = self.hfb_faktura()
		faktura.write({"ksef_offline_mode": "offline24"})
		self.assertFalse(faktura.ksef_latarnia_kategoria)
		faktura.ksef_latarnia_zdarzenie_id = self.awaria
		faktura._onchange_ksef_offline_mode()
		self.assertFalse(faktura.ksef_latarnia_zdarzenie_id)

	def test_podpowiedz_zdarzenia_wg_latarni_providera(self):
		"""Trwająca awaria podpowiada się z Latarni wskazanej w providerze KSeF (domyślnie produkcyjnej);
		po wskazaniu Latarni testowej - zdarzenia środowiska testowego."""
		awaria_test = self.Zdarzenie.create({"name": "Awaria testowa", "category": "FAILURE", "environment": "test",
			"start": fields.Datetime.now() - timedelta(days=30)})
		faktura = self.hfb_faktura()
		self.assertEqual(self.konfiguracja.latarnia_config_id, self.latarnia)

		faktura.ksef_offline_mode = "awaryjny"
		faktura._onchange_ksef_offline_mode()
		self.assertEqual((faktura.ksef_latarnia_kategoria, faktura.ksef_latarnia_srodowisko), ("FAILURE", "production"))
		self.assertEqual(faktura.ksef_latarnia_zdarzenie_id, self.awaria)

		self.latarnia.environment = "test"
		faktura.invalidate_recordset(["ksef_latarnia_srodowisko"])
		faktura.ksef_latarnia_zdarzenie_id = False
		faktura._onchange_ksef_offline_mode()
		self.assertEqual(faktura.ksef_latarnia_srodowisko, "test")
		self.assertEqual(faktura.ksef_latarnia_zdarzenie_id, awaria_test)

		faktura.ksef_offline_mode = "offline"
		faktura._onchange_ksef_offline_mode()
		self.assertFalse(faktura.ksef_latarnia_zdarzenie_id, "Brak trwającej niedostępności - bez podpowiedzi")

	# --- 2.42: kreator i stan KSeF na fakturze ---------------------------------------------------------
	def _kreator(self, faktura, **vals):
		return self.env["ksef.offline.wizard"].with_context(active_id=faktura.id).create(vals)

	def test_przycisk_otwiera_kreator(self):
		faktura = self.hfb_faktura()
		akcja = faktura.action_open_ksef_offline_wizard()
		self.assertEqual((akcja["res_model"], akcja["target"]), ("ksef.offline.wizard", "new"))
		self.assertEqual(self.env["ksef.offline.wizard"].with_context(**akcja["context"]).create({}).move_id, faktura)

	def test_kreator_wystawia_offline(self):
		faktura = self.hfb_faktura()
		self._proba_online(faktura, state="error")
		kreator = self._kreator(faktura, ksef_offline_mode="offline24", ksef_offline_reason="Brak dostępu do sieci")

		kreator.action_confirm()

		self.assertEqual((faktura.ksef_issue_mode, faktura.ksef_log_id.state), ("offline", "offline_pending"))
		self.assertEqual((faktura.ksef_offline_mode, faktura.ksef_offline_reason), ("offline24", "Brak dostępu do sieci"))

	def test_kreator_wymaga_rodzaju_i_uzasadnienia(self):
		faktura = self.hfb_faktura()
		self._proba_online(faktura)
		for vals in ({"ksef_offline_reason": "Brak dostępu"}, {"ksef_offline_mode": "offline24", "ksef_offline_reason": " "}):
			with self.subTest(vals=vals), self.assertRaises(UserError):
				self._kreator(faktura, **vals).action_confirm()
		self.assertEqual(faktura.ksef_issue_mode, "online")

	def test_kreator_zdarzenie_obejmujace_date_wystawienia(self):
		"""Podpowiedź i lista: zdarzenie rodzaju trybu obejmujące datę wystawienia faktury."""
		faktura = self.hfb_faktura(data=fields.Date.to_string(fields.Date.context_today(self.env.user)))
		self._proba_online(faktura)
		kreator = self._kreator(faktura, ksef_offline_reason="Awaria KSeF")

		kreator.ksef_offline_mode = "awaryjny"
		kreator._onchange_ksef_offline_mode()
		self.assertEqual(kreator.zdarzenie_id, self.awaria)

		kreator.ksef_offline_mode = "offline"
		kreator._onchange_ksef_offline_mode()
		self.assertFalse(kreator.zdarzenie_id, "Niedostępność sprzed 3 dni nie obejmuje daty wystawienia")
		self.assertNotIn(self.niedostepnosc, kreator._zdarzenia_pasujace())

		kreator.ksef_offline_mode = "awaryjny"
		kreator._onchange_ksef_offline_mode()
		kreator.action_confirm()
		self.assertEqual(faktura.ksef_log_id.context_json["latarnia_zdarzenie_id"], self.awaria.id)

	def test_stan_ksef_na_fakturze(self):
		"""Baner na fakturze: stan KSeF z Latarni providera KSeF (trwająca awaria w rejestrze)."""
		faktura = self.hfb_faktura()
		self.assertEqual(faktura.ksef_stan_latarni, "failure")
		self.assertIn("Awaria", faktura.ksef_stan_latarni_opis)
		self.assertEqual(self._kreator(faktura).ksef_stan, "failure")

	def test_tryb_wystawienia_tylko_do_odczytu(self):
		"""Tryb wystawienia zmienia tylko „Wystaw fakturę OFFLINE” - w zakładce KSeF pole tylko do odczytu."""
		arch = etree.fromstring(self.env["account.move"].get_view(self.env.ref("account.view_move_form").id)["arch"])
		pola = arch.xpath("//page[@name='xml_export_ksef_tab']//field[@name='ksef_issue_mode']")
		self.assertTrue(pola)
		self.assertTrue(all(pole.get("readonly") in ("1", "True", "true") for pole in pola))

	# --- 2.43: zapis decyzji w chatterze, stan KSeF nad Historią komunikacji ----------------------------
	def test_chatter_zapis_decyzji(self):
		"""Wpis w chatterze: rodzaj trybu, uzasadnienie, zdarzenie, stan KSeF wg Latarni, hash XML."""
		self.awaria.event_id = 1002
		faktura = self.hfb_faktura()
		self._proba_online(faktura, state="error")
		faktura.write({"ksef_offline_mode": "awaryjny", "ksef_offline_reason": "Awaria KSeF od rana",
			"ksef_latarnia_zdarzenie_id": self.awaria.id})

		faktura.action_issue_ksef_offline()

		wpis = faktura.message_ids.filtered(lambda m: "zapis decyzji" in (m.body or ""))
		self.assertEqual(len(wpis), 1)
		for tekst in ("Awaria KSeF – tryb awaryjny", "Awaria KSeF od rana", "Awaria", "1002",
				"Awaria KSeF – tryb awaryjny", faktura.ksef_log_id.ksef_invoice_hash):
			self.assertIn(tekst, wpis.body)
		self.assertIn("Stan KSeF wg Latarni w chwili wystawienia", wpis.body)

	def test_stan_ksef_nad_historia_komunikacji(self):
		arch = etree.fromstring(self.env["account.move"].get_view(self.env.ref("account.view_move_form").id)["arch"])
		self.assertTrue(arch.xpath("//div[contains(@class, 'o_ksef_right')]//div[contains(@class, 'o_ksef_latarnia')]"
			"//field[@name='ksef_stan_latarni_opis']"))

	def test_okienko_stanu_ksef_nieprzezroczyste(self):
		"""2.44: SCSS okienka kompiluje się w pakietach jasnym i ciemnym, tło nieprzezroczyste."""
		for pakiet in ("web.assets_backend", "web.assets_web_dark"):
			with self.subTest(pakiet=pakiet):
				bundle = self.env["ir.qweb"]._get_asset_bundle(pakiet, css=True, js=False)
				css = "".join(getattr(a.raw, "content", a.raw).decode() for a in bundle.css())	# Odoo 20: BinaryValue
				reguly = [r for r in re.findall(r"\.o_ksef_latarnia-opis\s*\{([^}]*)\}", css) if "background-color" in r]
				self.assertEqual(len(reguly), 1, css[css.find("o_ksef_latarnia-opis") - 50:][:400])
				regula = reguly[0]
				self.assertNotIn("transparent", regula)
				self.assertNotIn("$", regula)

	# --- 2.45: dosłanie ---------------------------------------------------------------------------------
	def _offline_pending(self, tryb="offline24", **vals):
		"""Faktura z dziś (termin dosłania jeszcze nie minął) wystawiona offline po nieudanej próbie online."""
		faktura = self.hfb_faktura(data=fields.Date.to_string(fields.Date.context_today(self.env.user)))
		self._proba_online(faktura, state="error")
		faktura.write(dict({"ksef_offline_mode": tryb, "ksef_offline_reason": "Brak dostępu"}, **vals))
		faktura.action_issue_ksef_offline()
		return faktura, faktura.ksef_log_id

	def _autoryzacja(self, wynik=True):
		def authenticate(provider):
			if not wynik:
				raise Exception("KSeF nie odpowiada")
			return True
		return patch.object(type(self.env["communication.provider"]), "authenticate", authenticate, create=True)

	def test_doslanie_wstrzymane_przy_awarii_w_latarni(self):
		"""Latarnia zgłasza trwającą awarię - mimo udanego uwierzytelnienia monitor nie dosyła."""
		_faktura, log = self._offline_pending()
		Monitor = self.env["communication.provider.ksef.offline"]
		with self._autoryzacja():
			self.assertFalse(Monitor._is_ksef_available(self.env.company.id))
			Monitor.cron_ksef_offline_monitor()
		self.assertEqual(log.state, "offline_pending")

	def test_doslanie_po_zakonczeniu_awarii(self):
		_faktura, log = self._offline_pending()
		self.awaria.end = fields.Datetime.now() - timedelta(minutes=5)
		Monitor = self.env["communication.provider.ksef.offline"]
		with self._autoryzacja(False):
			self.assertFalse(Monitor._is_ksef_available(self.env.company.id), "Bez uwierzytelnienia - bez dosłania")
		with self._autoryzacja():
			self.assertTrue(Monitor._is_ksef_available(self.env.company.id))
			Monitor.cron_ksef_offline_monitor()
		self.assertEqual(log.state, "queued")

	def test_po_terminie_bez_wysylki_na_sile(self):
		"""Termin dosłania minął, a Latarnia zgłasza awarię - monitor NIE wysyła na siłę (2.50, decyzja 1A):
		faktura oznaczona, wpis w chatterze, zadanie dla odpowiedzialnego; termin w logu w isoformat()."""
		faktura = self.hfb_faktura()		# 2026-11-02 - termin 2026-11-03 dawno minął
		self._proba_online(faktura, state="error")
		faktura.write({"ksef_offline_mode": "offline24", "ksef_offline_reason": "Brak dostępu"})
		faktura.action_issue_ksef_offline()
		self.assertIn("T", faktura.ksef_log_id.context_json["legal_deadline_at"])
		with self._autoryzacja():
			self.env["communication.provider.ksef.offline"].cron_ksef_offline_monitor()
		self.assertEqual(faktura.ksef_log_id.state, "offline_pending")
		self.assertTrue(faktura.ksef_termin_przekroczony)
		self.assertTrue(faktura.activity_ids.filtered(lambda a: "przekroczony" in (a.summary or "")))
		self.assertIn("minął", " ".join(faktura.message_ids.mapped("body")))

	def test_awaria_calkowita_bez_doslania(self):
		calkowita = self.Zdarzenie.create({"name": "Awaria całkowita", "category": "TOTAL_FAILURE",
			"environment": "production", "start": fields.Datetime.now() - timedelta(hours=1),
			"end": fields.Datetime.now() - timedelta(minutes=5)})
		self.awaria.end = fields.Datetime.now() - timedelta(minutes=5)
		faktura, log = self._offline_pending("calkowita", ksef_latarnia_zdarzenie_id=calkowita.id)
		self.assertFalse(log.context_json["auto_resend"])
		with self._autoryzacja():
			self.env["communication.provider.ksef.offline"].cron_ksef_offline_monitor()
		self.assertEqual(log.state, "offline_pending")
		faktura.invalidate_recordset(["ksef_offline_state"])
		self.assertIn("bez obowiązku", faktura.ksef_offline_state)

	def test_przebieg_latarni_uruchamia_monitor(self):
		"""Przebieg Latarni bez trwającej niedostępności/awarii uruchamia monitor offline od razu."""
		Monitor = type(self.env["communication.provider.ksef.offline"])
		log = self.Log.create({"company_id": self.env.company.id, "provider_id": self.provider.id,
			"direction": "import", "lat_environment": "production"})
		with patch.object(Monitor, "cron_ksef_offline_monitor") as monitor:
			log._lat_uruchom_monitor_offline()
			monitor.assert_not_called()		# trwa awaria
			self.awaria.end = fields.Datetime.now() - timedelta(minutes=5)
			log._lat_uruchom_monitor_offline()
			monitor.assert_called_once()

	def test_zatwierdz_wyslanie_przy_awarii(self):
		faktura = self.hfb_faktura()
		akcja = faktura.action_zatwierdz_wyslanie()
		self.assertEqual(akcja["res_model"], "ksef.wysylka.wizard")
		kreator = self.env["ksef.wysylka.wizard"].with_context(**akcja["context"]).create({})
		self.assertEqual(kreator.action_offline()["res_model"], "ksef.offline.wizard")
		with patch.object(type(faktura), "action_export_xml", return_value="EKSPORT") as eksport:
			self.assertEqual(kreator.action_wyslij(), "EKSPORT")
			self.awaria.end = fields.Datetime.now() - timedelta(minutes=5)
			faktura.invalidate_recordset(["ksef_stan_latarni"])
			self.assertEqual(faktura.action_zatwierdz_wyslanie(), "EKSPORT")
			self.assertEqual(eksport.call_count, 2)

	def test_monitor_offline_domyslnie_wlaczony(self):
		cron = self.env.ref("hfb_xmlmap_exporter.ir_cron_ksef_offline_monitor")
		self.assertTrue(cron.active)
		faktura, _log = self._offline_pending()
		self.assertFalse(faktura.ksef_monitor_offline_wylaczony)
		cron.sudo().active = False
		faktura.invalidate_recordset(["ksef_monitor_offline_wylaczony"])
		self.assertTrue(faktura.ksef_monitor_offline_wylaczony)

		sciezka = file_path(f"{MODULE}/migrations/{self.MIGRACJA.replace('2.39', '2.45')}/post-migrate.py")
		spec = importlib.util.spec_from_file_location("hfb_migracja_245", sciezka)
		migracja = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(migracja)
		migracja.migrate(self.env.cr, "2.44")
		self.assertTrue(cron.active)

	def test_migracja_rodzajow_trybu(self):
		"""Migracja 2.39: mf -> offline, taxpayer/business -> offline24 (faktury i kontekst logów offline)."""
		faktury = [self.hfb_faktura() for _i in range(3)]
		log = self._proba_online(faktury[0])
		self.env.flush_all()
		for faktura, stary in zip(faktury, ("mf", "taxpayer", "business")):
			self.env.cr.execute("UPDATE account_move SET ksef_offline_mode = %s WHERE id = %s", (stary, faktura.id))
		self.env.cr.execute("""UPDATE communication_log SET context_json = '{"offline_mode": "mf", "x": 1}'::jsonb
			WHERE id = %s""", (log.id,))

		sciezka = file_path(f"{MODULE}/migrations/{self.MIGRACJA}/pre-migrate.py")
		spec = importlib.util.spec_from_file_location("hfb_migracja_239", sciezka)
		migracja = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(migracja)
		migracja.migrate(self.env.cr, "2.38")
		self.env.invalidate_all()

		self.assertEqual([f.ksef_offline_mode for f in faktury], ["offline", "offline24", "offline24"])
		self.assertEqual(log.context_json, {"offline_mode": "offline", "x": 1})
