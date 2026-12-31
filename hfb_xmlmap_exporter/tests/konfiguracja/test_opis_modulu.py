import os
import re

from odoo.tests import tagged
from odoo.tests.common import TransactionCase

KATALOG = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _czytaj(*sciezka):
	with open(os.path.join(KATALOG, *sciezka), encoding="utf-8") as plik:
		return plik.read()


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestOpisModulu(TransactionCase):
	"""Opis modułu (static/description/index.html) – numer wydania na początku strony.

	Portal Odoo Apps pokazuje tylko gałąź (np. 20.0); pełny numer wydania jest w linii „Wydanie …”.
	Przy podnoszeniu wersji: manifest, changelog i ta linia.
	"""

	def test_wydanie_zgodne_z_manifestem_i_changelogiem(self):
		strona = _czytaj("static", "description", "index.html")
		numer = re.search(r'class="xet-wydanie-numer">([^<]+)<', strona)
		data = re.search(r'class="xet-wydanie-data">([^<]+)<', strona)
		self.assertTrue(numer and data, "Brak linii „Wydanie …” w opisie modułu")
		wersja = re.search(r'"version":\s*"([^"]+)"', _czytaj("__manifest__.py")).group(1)
		self.assertEqual(numer.group(1), wersja, "Numer wydania w index.html różni się od __manifest__.py")
		wpis = re.search(r"^## \[([0-9.]+)\] – (\d{4})-(\d{2})-(\d{2})", _czytaj("docs", "changelog.md"), re.M)
		self.assertTrue(wersja.endswith("." + wpis.group(1)), "Najnowszy wpis changelogu nie dotyczy wersji z manifestu")
		self.assertEqual(data.group(1), "%s.%s.%s" % (wpis.group(4), wpis.group(3), wpis.group(2)),
			"Data wydania w index.html różni się od najnowszego wpisu changelogu")


@tagged("post_install", "-at_install", "hfb_ksef", "hfb_ksef_konfiguracja")
class TestDokumentacjaOdooApps(TransactionCase):
	"""18.0.2.122: zakładka „Documentation” w Odoo Apps – plik doc/index.rst, poprawny, czysty reStructuredText."""

	def test_doc_index_rst(self):
		import io
		from docutils.core import publish_doctree
		tresc = _czytaj("doc", "index.rst")
		bledy = io.StringIO()
		publish_doctree(tresc, settings_overrides={
			"report_level": 2, "halt_level": 5, "warning_stream": bledy,
			"raw_enabled": False, "file_insertion_enabled": False})
		self.assertEqual(bledy.getvalue(), "", "doc/index.rst – ostrzeżenia docutils")
		self.assertIn("Odoo 18", tresc.splitlines()[1])
		self.assertNotRegex(tresc, r"/hfb_xmlmap_exporter/static|\.\. raw::|\.\. include::")

