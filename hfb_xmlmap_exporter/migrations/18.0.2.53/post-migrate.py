from odoo import SUPERUSER_ID, api

TRYBY = ("offline24", "offline", "awaryjny")


def migrate(cr, version):
	"""2.53: faktury offline czekają na monitor offline; logi, które po błędach technicznych utknęły w błędzie
	(backend Java: „Max retries ... exceeded”), wracają do oczekiwania. Odrzucone przez KSeF zostają w błędzie."""
	if not version:
		return
	env = api.Environment(cr, SUPERUSER_ID, {})
	Log = env["communication.log"].with_context(active_test=False)
	logi = Log.search([("direction", "=", "export"), ("provider_id.provider_type", "=", "ksef"),
		("state", "in", ("offline_pending", "error"))])
	for log in logi.filtered(lambda l: (l.context_json or {}).get("offline_mode") in TRYBY):
		if log.state == "offline_pending":
			log.ksef_next_execution = False
		elif log.ksef_operation == "failed" and (log.provider_message or "").startswith("Max retries"):
			log._ksef_offline_wstrzymaj(log.provider_message)
