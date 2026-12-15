"""
Migracja 19.0.2.69: Podmiot3 jako wiersze (#35).

Do 2.68 faktura miała jeden Podmiot3 w kolumnach account_move (ksef_podmiot3_partner_id, ksef_podmiot3_role,
ksef_podmiot3_address_line). Od 2.69 te pola są wyliczane z wierszy account.move.ksef.podmiot3 – faktury
z wypełnionym partnerem Podmiot3 dostają jeden wiersz. Kolumny zostają w bazie (bez usuwania danych).
"""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)

KOLUMNY = ("ksef_podmiot3_partner_id", "ksef_podmiot3_role", "ksef_podmiot3_address_line")


def migrate(cr, version):
	if not version:
		return
	cr.execute(
		"SELECT column_name FROM information_schema.columns WHERE table_name = 'account_move' AND column_name IN %s",
		(KOLUMNY,),
	)
	kolumny = {r[0] for r in cr.fetchall()}
	if "ksef_podmiot3_partner_id" not in kolumny:
		return
	rola = "m.ksef_podmiot3_role" if "ksef_podmiot3_role" in kolumny else "NULL"
	adres = "m.ksef_podmiot3_address_line" if "ksef_podmiot3_address_line" in kolumny else "NULL"
	cr.execute(f"""
		SELECT m.id, m.ksef_podmiot3_partner_id, {rola}, {adres}
		  FROM account_move m
		  JOIN res_partner p ON p.id = m.ksef_podmiot3_partner_id
		 WHERE NOT EXISTS (SELECT 1 FROM account_move_ksef_podmiot3 w WHERE w.move_id = m.id)
	""")
	wiersze = cr.fetchall()
	if not wiersze:
		return
	env = api.Environment(cr, SUPERUSER_ID, {})
	env["account.move.ksef.podmiot3"].create([
		{
			"move_id": move_id,
			"sequence": 10,
			"partner_id": partner_id,
			"role": role or "2",
			**({"address_line": address_line} if address_line else {}),
		}
		for move_id, partner_id, role, address_line in wiersze
	])
	_logger.info("Migracja 2.69: Podmiot3 jako wiersze - %s faktur", len(wiersze))
