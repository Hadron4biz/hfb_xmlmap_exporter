# -*- coding: utf-8 -*-
# vim: tabstop=4 softtabstop=0 shiftwidth=4 smarttab expandtab fileformat=unix
#################################################################################
#
# Odoo, Open ERP Source Management Solution
# Copyright (C) 2014-2027 Hadron for Business sp. z o.o. (http://hadronforbusiness.com)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
#################################################################################
# UWAGA / NOTICE:
# "XET" oraz nazwa "Hadron for Business" są zastrzeżonymi znakami towarowymi
# "XET" and "Hadron for Business" are trademarks of Hadron for Business sp. z o.o.
#
# Sam kod jest objęty licencją AGPLv3, ale koncepcje, pomysły i rozwiązania
# biznesowe w nim zawarte nie są objęte tą licencją i pozostają własnością
# autora.
# The code is licensed under AGPLv3, but the concepts, ideas and business
# solutions contained herein are not covered by this license and remain the
# property of the author.
"""Odtwarzanie sprzedaży z KSeF (#44, etap 3): faktura już w Odoo bez numeru KSeF – pomijana po numerze (P_2,
`name` albo `ref`) i nabywcy (NIP / VAT UE, a bez nich nazwa) na liście, w paczce i przy odtworzeniu."""
from lxml import etree

from odoo.tests import tagged

from ..common import KsefTestCommon, binarne
from ...models.ksef_odtworzenie_sprzedazy import POWOD_W_ODOO_BEZ_NUMERU

NUMER_KSEF = "1234563218-20261102-0000000000AA-00"


def metadane(p2, typ="Nip", wartosc="2222222222", nazwa=None, numer=NUMER_KSEF):
	return {
		"ksefNumber": numer,
		"invoiceNumber": p2,
		"issueDate": "2026-11-02",
		"invoicingDate": "2026-11-02T10:00:00+00:00",
		"acquisitionDate": "2026-11-02T10:00:42+00:00",
		"buyer": {"identifier": {"type": typ, "value": wartosc}, "name": nazwa},
	}


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_uzytkowe")
class TestOdtworzenieSprzedazyPomijanie(KsefTestCommon):

	def setUp(self):
		super().setUp()
		self.provider = self.hfb_provider_importu()
		self.Log = self.env["communication.log"].sudo()
		self.zadanie = self.Log.create({
			"direction": "import",
			"provider_id": self.provider.id,
			"ksef_import_params": {"subject_type": "Subject1"},
		})
		self.faktura = self.hfb_faktura()		# zaksięgowana, bez numeru KSeF, nabywca NIP 2222222222

	def _lista(self, *faktury, zadanie=None):
		utworzone, pominiete, powody = (zadanie or self.zadanie)._ksef_utworz_zlecenia_importu(list(faktury))
		return utworzone, pominiete, powody

	def _wpisy(self, faktura):
		return [b for b in faktura.message_ids.mapped("body") if "nie została odtworzona" in (b or "")]

	# --- lista i paczka (metadane) ----------------------------------------------------------------

	def test_pominieta_po_numerze_i_nip(self):
		p2 = "  " + self.faktura.name.lower() + " "
		utworzone, pominiete, powody = self._lista(metadane(p2, wartosc="PL 222-222-22-22"))

		self.assertEqual((utworzone, pominiete), (0, 1))
		self.assertEqual(powody, {POWOD_W_ODOO_BEZ_NUMERU: 1})
		wpisy = self._wpisy(self.faktura)
		self.assertEqual(len(wpisy), 1)
		self.assertIn(NUMER_KSEF, wpisy[0])
		self.assertFalse(self.faktura.ksef_number, "pola faktury bez zmian")

		self._lista(metadane(self.faktura.name))		# kolejne zadanie – bez drugiego wpisu
		self.assertEqual(len(self._wpisy(self.faktura)), 1)

	def test_pominieta_po_ref(self):
		self.faktura.with_context(ksef_bez_blokady=True).ref = "FV/Stary/7"
		self.assertEqual(self._lista(metadane("fv/stary/7"))[:2], (0, 1))

	def test_nie_pominieta_inny_nabywca_albo_numer(self):
		self.assertEqual(self._lista(metadane(self.faktura.name, wartosc="1111111111"))[:2], (1, 0))
		self.assertEqual(self._lista(metadane(self.faktura.name + "X", numer=NUMER_KSEF[:-2] + "01"))[:2], (1, 0))
		self.assertFalse(self._wpisy(self.faktura))

	def test_nie_pominieta_faktura_z_numerem_ksef_albo_projekt(self):
		projekt = self.hfb_faktura(zatwierdz=False)
		projekt.ref = "FV/PROJ/1"
		self.assertEqual(self._lista(metadane("FV/PROJ/1"))[:2], (1, 0))
		self.hfb_nadaj_numer_ksef(self.faktura)
		self.assertEqual(self._lista(metadane(self.faktura.name, numer=NUMER_KSEF[:-2] + "02"))[:2], (1, 0))

	def test_nabywca_bez_nip_po_nazwie(self):
		self.assertEqual(self._lista(metadane(self.faktura.name, "None", None, "  KLIENT testowy sp. z o.o."))[:2],
			(0, 1))
		self.assertEqual(self._lista(metadane(self.faktura.name, "Other", "X1", "Inny Klient",
			numer=NUMER_KSEF[:-2] + "03"))[:2], (1, 0))

	def test_vat_ue_z_prefiksem_i_bez(self):
		niemiecki = self.env["res.partner"].create({"name": "Kunde GmbH", "is_company": True,
			"country_id": self.env.ref("base.de").id, "vat": "DE136695976"})
		faktura = self.hfb_faktura(zatwierdz=False)
		faktura.partner_id = niemiecki
		faktura.action_post()
		self.assertEqual(self._lista(metadane(faktura.name, "VatUe", "DE136695976"))[:2], (0, 1))
		self.assertEqual(self._lista(metadane(faktura.name, "VatUe", "136695976",
			numer=NUMER_KSEF[:-2] + "04"))[:2], (0, 1))

	def test_anulowana_pominieta(self):
		self.faktura.button_draft()
		self.faktura.button_cancel()
		self.assertEqual(self.faktura.state, "cancel")
		self.assertEqual(self._lista(metadane(self.faktura.name))[:2], (0, 1))

	def test_zakup_bez_zmian(self):
		zakup = self.Log.create({"direction": "import", "provider_id": self.provider.id,
			"ksef_import_params": {"subject_type": "Subject2"}})
		self.assertEqual(self._lista(metadane(self.faktura.name), zadanie=zakup)[:2], (1, 0))

	# --- odtworzenie (XML) ------------------------------------------------------------------------

	def test_odtworzenie_zabezpieczenie_po_xml(self):
		"""Zlecenie powstało (np. faktura wpisana w Odoo później) – odtworzenie wiąże log z fakturą z Odoo."""
		self.hfb_nadaj_numer_ksef(self.faktura)
		xml = self.hfb_xml(self.faktura)		# P_2 = numer faktury Odoo, nabywca = klient
		self.faktura.with_context(ksef_bez_blokady=True).ksef_number = False
		przed = self.env["account.move"].search_count([("move_type", "=", "out_invoice")])
		log = self.Log.create({
			"direction": "import", "provider_id": self.provider.id, "parent_id": self.zadanie.id,
			"file_name": f"KSeF_{NUMER_KSEF}.xml", "file_data": binarne(xml),
			"ksef_invoice_number": NUMER_KSEF, "ksef_metadane_faktury": metadane(self.faktura.name),
		})

		wynik = log.action_restore_ksef_invoice()

		self.assertEqual(wynik, self.faktura)
		self.assertEqual(self.env["account.move"].search_count([("move_type", "=", "out_invoice")]), przed)
		self.assertEqual(log.import_move_id, self.faktura)
		self.assertIn("już w Odoo bez numeru KSeF", log.provider_message)
		self.assertEqual(len(self._wpisy(self.faktura)), 1)
		self.assertFalse(self.faktura.ksef_number)
		self.assertFalse(self.faktura.ksef_odtworzona)

	def test_odtworzenie_inny_nabywca_odtwarza(self):
		self.hfb_nadaj_numer_ksef(self.faktura)
		root = etree.fromstring(self.hfb_xml(self.faktura))
		root.xpath("//*[local-name()='Podmiot2']/*[local-name()='DaneIdentyfikacyjne']"
			"/*[local-name()='NIP']")[0].text = "1111111111"
		self.faktura.with_context(ksef_bez_blokady=True).ksef_number = False
		log = self.Log.create({
			"direction": "import", "provider_id": self.provider.id, "parent_id": self.zadanie.id,
			"file_name": f"KSeF_{NUMER_KSEF}.xml",
			"file_data": binarne(etree.tostring(root, xml_declaration=True, encoding="UTF-8")),
			"ksef_invoice_number": NUMER_KSEF, "ksef_metadane_faktury": metadane(self.faktura.name),
		})

		wynik = log.action_restore_ksef_invoice()

		self.assertNotEqual(wynik, self.faktura)
		self.assertTrue(wynik.ksef_odtworzona)
