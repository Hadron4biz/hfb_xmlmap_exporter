"""
Migracja 18.0.2.68: usunięcie tokenów KSeF z zakończonych logów komunikacji.

Od 2.68 tokeny dostępu i odświeżania są usuwane z logu po zakończeniu (operacja completed albo failed),
także klucz `tokens` z kontekstu wykonania i Session Runtime. Migracja robi to samo dla istniejących logów.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
	if not version:
		return
	env = api.Environment(cr, SUPERUSER_ID, {})
	logi = env["communication.log"].search([("ksef_operation", "in", ("completed", "failed"))])
	logi._ksef_usun_tokeny()
