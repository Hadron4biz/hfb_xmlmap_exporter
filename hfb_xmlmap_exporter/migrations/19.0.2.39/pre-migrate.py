# -*- coding: utf-8 -*-
"""
Migracja 19.0.2.39: rodzaje trybu offline wg ustawy (#27, etap 1).

mf -> offline (niedostępność KSeF), taxpayer / business -> offline24 - na fakturach i w kontekście logów offline.
Faktury sprzed migracji zostają bez zdarzenia Latarni (wymagane dopiero przy nowym wystawieniu offline).
"""
MAPA = {"mf": "offline", "taxpayer": "offline24", "business": "offline24"}


def _kolumna(cr, tabela, kolumna):
	cr.execute(
		"SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = %s",
		(tabela, kolumna),
	)
	return bool(cr.fetchone())


def migrate(cr, version):
	if not version:
		return
	for stary, nowy in MAPA.items():
		if _kolumna(cr, "account_move", "ksef_offline_mode"):
			cr.execute("UPDATE account_move SET ksef_offline_mode = %s WHERE ksef_offline_mode = %s", (nowy, stary))
		if _kolumna(cr, "communication_log", "context_json"):
			cr.execute(
				"""UPDATE communication_log
				      SET context_json = jsonb_set(context_json::jsonb, '{offline_mode}', to_jsonb(%s::text))
				    WHERE context_json->>'offline_mode' = %s""",
				(nowy, stary),
			)
