# -*- coding: utf-8 -*-
#################################################################################
# Copyright (C) 2026 Hadron for Business sp. z o.o.
# License AGPLv3 - see LICENSE file for details
#################################################################################
# UWAGA / NOTICE: Znaki towarowe i koncepcje - patrz NOTICE
#################################################################################
"""
Podatki wymagane przez KSeF (#9).

Stawkę podatku w XML (P_12, P_13_x) identyfikuje NAZWA podatku - zgodna z wartością typu
TStawkaPodatku z definicji typów szablonu (xml.xsd.type). Funkcja _ksef_uzupelnij_podatki:

- przemianowuje podatki z planu kont l10n_pl na nazwy z TStawkaPodatku (ten sam rekord:
  konta, grupa i znaczniki raportu VAT zostają),
- brakujące tworzy na wzór podatku 0% z planu kont,
- niczego nie usuwa; można ją uruchamiać wielokrotnie.

Uruchamiana przy instalacji (post_init_hook), przy aktualizacji (migracja) i z przycisku
w konfiguracji KSeF.
"""
import json
import logging

from odoo import _, models

_logger = logging.getLogger(__name__)

# Wartości TStawkaPodatku ze schemy FA(3) - gdy firma nie ma jeszcze szablonu z definicjami typów
STAWKI_FA3 = ["23", "22", "8", "7", "5", "4", "3", "0 KR", "0 WDT", "0 EX", "zw", "oo", "np I", "np II"]

# Stawki historyczne - nie tworzymy podatków (#9, do potwierdzenia przez księgową)
STAWKI_HISTORYCZNE = {"22", "7", "4", "3"}

# Stawki, których nie ma po stronie zakupu (dostawa wewnątrzwspólnotowa i eksport wystawia sprzedawca)
TYLKO_SPRZEDAZ = {"0 WDT", "0 EX"}

# Podatki planu kont l10n_pl (identyfikator szablonu) -> nazwa z TStawkaPodatku.
# np I / np II / oo - bez przypisania do czasu decyzji księgowej (#9): tworzone jako nowe.
PRZYPISANIE_L10N_PL = {
	"sale": [
		("vs_kraj_23", "23"),
		("vs_kraj_usl_23", "23"),
		("vs_kraj_8", "8"),
		("vs_kraj_5", "5"),
		("vs_kraj_0", "0 KR"),
		("vs_kraj_zw", "zw"),
		("vs_unia", "0 WDT"),
		("vs_eksp_tow", "0 EX"),
	],
	"purchase": [
		("vz_kraj_23", "23"),
		("vz_kraj_usl_23", "23"),
		("vz_kraj_8", "8"),
		("vz_kraj_5", "5"),
		("vz_kraj_0", "0 KR"),
		("vz_kraj_zw", "zw"),
	],
}

# Wzór dla tworzonych podatków (konta, grupa, znaczniki) - podatek 0% krajowy
WZOR = {"sale": "vs_kraj_0", "purchase": "vz_kraj_0"}

TYP = {"sale": "sprzedaż", "purchase": "zakup"}


class ResCompany(models.Model):
	_inherit = "res.company"

	def _ksef_stawki_podatku(self):
		"""Wartości TStawkaPodatku z definicji typów szablonu firmy; bez szablonu - schema FA(3)."""
		self.ensure_one()
		Typ = self.env["xml.xsd.type"].sudo()
		domena = [("name", "=", "TStawkaPodatku"), ("enumeration", "!=", False)]
		if "company_id" in Typ._fields:  # 16.0: definicje typów bez firmy
			domena.append(("company_id", "=", self.id))
		typ = Typ.search(domena, order="id desc", limit=1)
		if typ:
			try:
				stawki = json.loads(typ.enumeration)
				if isinstance(stawki, list) and stawki:
					return [str(s) for s in stawki]
			except (ValueError, TypeError):
				_logger.warning("[KSeF] TStawkaPodatku: nieczytelne enumeration w xml.xsd.type %s", typ.id)
		return list(STAWKI_FA3)

	def _ksef_podatek_planu(self, kod):
		"""Podatek z planu kont firmy po identyfikatorze szablonu (np. vs_kraj_zw) albo pusty rekord."""
		self.ensure_one()
		dane = self.env["ir.model.data"].sudo().search([
			("model", "=", "account.tax"),
			("name", "=", f"{self.id}_{kod}"),
		], limit=1)
		podatek = self.env["account.tax"].browse(dane.res_id) if dane else self.env["account.tax"]
		return podatek.exists().filtered(lambda t: t.company_id == self)

	def _ksef_ma_plan_pl(self):
		self.ensure_one()
		return bool(self._ksef_podatek_planu(WZOR["sale"]))

	def _ksef_ustaw_nazwe(self, podatek, nazwa):
		"""Nazwa podatku we wszystkich aktywnych językach (pole tłumaczone)."""
		jezyki = [kod for kod, _nazwa in self.env["res.lang"].get_installed()]
		podatek.update_field_translations("name", {jezyk: nazwa for jezyk in jezyki})
		podatek.name = nazwa

	def _ksef_uzupelnij_podatki(self):
		"""Przemianowuje podatki l10n_pl na nazwy TStawkaPodatku i tworzy brakujące. Zwraca raport (tekst)."""
		raporty = []
		Podatek = self.env["account.tax"].sudo().with_context(active_test=False)
		for firma in self:
			przemianowane, utworzone, pominiete = [], [], []
			stawki = [s for s in firma._ksef_stawki_podatku() if s not in STAWKI_HISTORYCZNE]

			for typ in ("sale", "purchase"):
				wymagane = [s for s in stawki if not (typ == "purchase" and s in TYLKO_SPRZEDAZ)]

				# 1. Przemianowanie podatków z planu kont
				for kod, nazwa in PRZYPISANIE_L10N_PL[typ]:
					if nazwa not in wymagane:
						continue
					podatek = firma._ksef_podatek_planu(kod).sudo()
					if not podatek or podatek.name == nazwa:
						continue
					kolizja = Podatek.search([
						("company_id", "=", firma.id), ("type_tax_use", "=", typ),
						("tax_scope", "=", podatek.tax_scope), ("name", "=", nazwa), ("id", "!=", podatek.id),
					], limit=1)
					if kolizja:
						pominiete.append(_("%(typ)s: „%(stara)s” – jest już podatek „%(nazwa)s”",
							typ=TYP[typ], stara=podatek.name, nazwa=nazwa))
						continue
					stara = podatek.name
					firma._ksef_ustaw_nazwe(podatek, nazwa)
					przemianowane.append(_("%(typ)s: „%(stara)s” → „%(nazwa)s”", typ=TYP[typ], stara=stara, nazwa=nazwa))

				# 2. Brakujące - na wzór podatku 0% z planu kont
				for nazwa in wymagane:
					if Podatek.search_count([
						("company_id", "=", firma.id), ("type_tax_use", "=", typ), ("name", "=", nazwa),
					]):
						continue
					wzor = firma._ksef_podatek_planu(WZOR[typ]).sudo()
					if not wzor:
						pominiete.append(_("%(typ)s: „%(nazwa)s” – brak wzoru (plan kont bez l10n_pl)",
							typ=TYP[typ], nazwa=nazwa))
						continue
					nowy = wzor.copy({"name": nazwa, "active": True})
					firma._ksef_ustaw_nazwe(nowy, nazwa)
					utworzone.append(_("%(typ)s: „%(nazwa)s” (wzór: „%(wzor)s” – sprawdź konta i znaczniki raportu VAT)",
						typ=TYP[typ], nazwa=nazwa, wzor=wzor.name))

			linie = [_("Firma: %s", firma.name)]
			if przemianowane:
				linie += [_("Przemianowane:")] + ["- " + x for x in przemianowane]
			if utworzone:
				linie += [_("Utworzone:")] + ["- " + x for x in utworzone]
			if pominiete:
				linie += [_("Pominięte:")] + ["- " + x for x in pominiete]
			if not (przemianowane or utworzone or pominiete):
				linie.append(_("Bez zmian – wszystkie podatki KSeF są."))
			raport = "\n".join(linie)
			_logger.info("[KSeF] Podatki KSeF: %s", raport)
			raporty.append(raport)
		return "\n\n".join(raporty)

	def _ksef_uzupelnij_podatki_firm_pl(self):
		"""Instalacja / aktualizacja: wszystkie firmy z polskim planem kont; błąd nie przerywa instalacji."""
		for firma in self.sudo().search([]):
			if not firma._ksef_ma_plan_pl():
				continue
			try:
				with self.env.cr.savepoint():
					firma._ksef_uzupelnij_podatki()
			except Exception as e:  # noqa: BLE001 - instalacja modułu nie może się wywrócić na podatkach
				_logger.warning("[KSeF] Podatki KSeF dla firmy %s nie zostały uzupełnione: %s", firma.name, e)


class CommunicationProviderKsefPodatki(models.Model):
	_inherit = "communication.provider.ksef"

	def action_ksef_uzupelnij_podatki(self):
		"""Przycisk w konfiguracji KSeF: uzupełnia podatki firmy konfiguracji."""
		self.ensure_one()
		raport = (self.company_id or self.env.company)._ksef_uzupelnij_podatki()
		return {
			"type": "ir.actions.client",
			"tag": "display_notification",
			"params": {
				"title": _("Podatki KSeF"),
				"message": raport,
				"type": "info",
				"sticky": True,
			},
		}
