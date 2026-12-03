# -*- coding: utf-8 -*-
"""
Migracja 18.0.2.3: podatki KSeF o nazwach z TStawkaPodatku (#9).

Przemianowuje podatki planu kont l10n_pl na nazwy z TStawkaPodatku i tworzy brakujące
(res.company._ksef_uzupelnij_podatki) dla każdej firmy z polskim planem kont.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
	if not version:
		return
	env = api.Environment(cr, SUPERUSER_ID, {})
	env["res.company"]._ksef_uzupelnij_podatki_firm_pl()
