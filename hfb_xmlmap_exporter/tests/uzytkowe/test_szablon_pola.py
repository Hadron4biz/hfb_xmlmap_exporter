from lxml import etree

from odoo.tests import tagged

from ..common import KsefTestCommon

FA3_NS = {"fa": "http://crd.gov.pl/wzor/2025/06/25/13775/"}


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestSzablonPola(KsefTestCommon):
	"""Węzły szablonu zależne od wersji Odoo i od danych nabywcy (#15).

	Rachunek bankowy i stany płatności mają w każdej wersji Odoo inne nazwy pól/stanów
	(res.partner.bank: acc_number / account_number; account.payment: in_process / reconciled),
	dlatego każdy test sprawdza XML wygenerowany szablonem z templates/ i jego zgodność z XSD.
	"""

	def _xml(self, faktura):
		self.assertEqual(self.hfb_bledy_xsd(faktura), [])
		return etree.fromstring(self.hfb_xml(faktura))

	@staticmethod
	def _tekst(root, sciezka):
		return root.findtext(sciezka, namespaces=FA3_NS)

	def _rachunek_firmy(self):
		pola = self.env["res.partner.bank"]._fields
		wartosci = {
			"partner_id": self.env.company.partner_id.id,
			"account_number" if "account_number" in pola else "acc_number": "PL61 1090 1014 0000 0712 1981 2874",
		}
		if "allow_out_payment" in pola:  # Odoo 17+: faktura z niezaufanym rachunkiem firmy nie przejdzie action_post
			wartosci["allow_out_payment"] = True
		return self.env["res.partner.bank"].sudo().create(wartosci)

	def _zaplac(self, faktura, kwota):
		self.env["account.payment.register"].with_context(
			active_model="account.move", active_ids=faktura.ids,
		).create({"amount": kwota, "payment_date": faktura.invoice_date})._create_payments()

	def _podatek(self, nazwa):
		self.env.company._ksef_uzupelnij_podatki()
		return self.env["account.tax"].search([
			("company_id", "=", self.env.company.id), ("type_tax_use", "=", "sale"), ("name", "=", nazwa),
		], limit=1)

	# ------------------------------------------------------------------
	# Płatność
	# ------------------------------------------------------------------
	def test_rachunek_bankowy(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.partner_bank_id = self._rachunek_firmy()
		faktura.action_post()
		root = self._xml(faktura)
		self.assertIn("61109010140000071219812874",
			self._tekst(root, ".//fa:Platnosc/fa:RachunekBankowy/fa:NrRB") or "")

	def test_zaplacono_calosc(self):
		faktura = self.hfb_faktura(pozycje=((1, 100.0),))
		self._zaplac(faktura, faktura.amount_total)
		root = self._xml(faktura)
		self.assertEqual(self._tekst(root, ".//fa:Platnosc/fa:Zaplacono"), "1")
		self.assertEqual(self._tekst(root, ".//fa:Platnosc/fa:DataZaplaty"), "2026-11-02")

	def test_zaplata_czesciowa(self):
		faktura = self.hfb_faktura(pozycje=((1, 100.0),))
		self._zaplac(faktura, 50.0)
		root = self._xml(faktura)
		self.assertEqual(self._tekst(root, ".//fa:Platnosc/fa:ZnacznikZaplatyCzesciowej"), "1")
		self.assertEqual(self._tekst(root, ".//fa:Platnosc/fa:ZaplataCzesciowa/fa:KwotaZaplatyCzesciowej"), "50.00")
		self.assertIsNone(root.find(".//fa:Platnosc/fa:Zaplacono", FA3_NS))

	# ------------------------------------------------------------------
	# P_6 - data dostawy tylko, gdy różni się od daty wystawienia (objaśnienia FA(3))
	# ------------------------------------------------------------------
	def test_p6_pomijane_gdy_rowna_dacie_wystawienia(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.ksef_delivery_date = faktura.invoice_date
		faktura.action_post()
		self.assertIsNone(self._xml(faktura).find(".//fa:Fa/fa:P_6", FA3_NS))

	def test_p6_gdy_rozna_od_daty_wystawienia(self):
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.ksef_delivery_date = "2026-10-30"
		faktura.action_post()
		self.assertEqual(self._tekst(self._xml(faktura), ".//fa:Fa/fa:P_6"), "2026-10-30")

	# ------------------------------------------------------------------
	# Nabywca z UE - NIP tylko dla polskiego nabywcy
	# ------------------------------------------------------------------
	def test_nabywca_sk_z_10_cyfrowym_vat_ue(self):
		"""Słowacki IČ DPH ma 10 cyfr jak polski NIP - musi trafić do KodUE/NrVatUE, nie do NIP."""
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.partner_id = self.env["res.partner"].create({
			"name": "Odberateľ s.r.o.",
			"is_company": True,
			"vat": "SK2022000002",
			"country_id": self.env.ref("base.sk").id,
			"city": "Bratislava",
		})
		faktura.action_post()
		root = self._xml(faktura)
		self.assertIsNone(root.find("fa:Podmiot2/fa:DaneIdentyfikacyjne/fa:NIP", FA3_NS))
		self.assertEqual(self._tekst(root, "fa:Podmiot2/fa:DaneIdentyfikacyjne/fa:KodUE"), "SK")
		self.assertEqual(self._tekst(root, "fa:Podmiot2/fa:DaneIdentyfikacyjne/fa:NrVatUE"), "2022000002")

	def test_prefiks_podatnika_przy_wdt(self):
		"""Przy WDT (0 WDT) sprzedawca podaje PrefiksPodatnika PL."""
		wdt = self._podatek("0 WDT")
		self.assertTrue(wdt)
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.partner_id = self.env["res.partner"].create({
			"name": "Kunde GmbH",
			"is_company": True,
			"vat": "DE136695976",
			"country_id": self.env.ref("base.de").id,
			"city": "Berlin",
		})
		faktura.invoice_line_ids.tax_ids = wdt
		faktura.action_post()
		self.assertEqual(self._tekst(self._xml(faktura), "fa:Podmiot1/fa:PrefiksPodatnika"), "PL")

	def test_bez_prefiksu_podatnika_w_kraju(self):
		root = self._xml(self.hfb_faktura())
		self.assertIsNone(root.find("fa:Podmiot1/fa:PrefiksPodatnika", FA3_NS))
