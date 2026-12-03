# -*- coding: utf-8 -*-
"""
Migracja 20.0.2.0: przeliczenie zapisanego adresu KSeF (ksef_address_line).

Od 2.0 adres jest składany wyłącznie z niepustych członów (ulica, druga linia,
"kod miasto"). Pole jest przechowywane w bazie, więc istniejące rekordy trzeba
przeliczyć - inaczej zachowują stary format (przecinek na końcu, "False False").

Zapis w SQL odpowiada _compute_ksef_address_line i nie zależy od API ORM.
Adres firmy pochodzi z jej kontaktu (res.company.partner_id).
"""
import logging

_logger = logging.getLogger(__name__)

ADDRESS_SQL = """
	NULLIF(concat_ws(', ',
		NULLIF(btrim(p.street, E' \t\r\n'), ''),
		NULLIF(btrim(p.street2, E' \t\r\n'), ''),
		NULLIF(concat_ws(' ', NULLIF(btrim(p.zip, E' \t\r\n'), ''), NULLIF(btrim(p.city, E' \t\r\n'), '')), '')
	), '')
"""


def migrate(cr, version):
	if not version:
		return

	cr.execute(f"""
		UPDATE res_partner p
		   SET ksef_address_line = {ADDRESS_SQL}
		 WHERE ksef_address_line IS DISTINCT FROM {ADDRESS_SQL}
	""")
	partners = cr.rowcount

	cr.execute(f"""
		UPDATE res_company c
		   SET ksef_address_line = {ADDRESS_SQL}
		  FROM res_partner p
		 WHERE p.id = c.partner_id
		   AND c.ksef_address_line IS DISTINCT FROM {ADDRESS_SQL}
	""")
	companies = cr.rowcount

	# Nazwa i podsumowanie modułu: usunięcie starych wpisów w innych językach
	# (np. pl_PL) - moduł nie ma tłumaczeń nazwy, obowiązuje en_US z manifestu,
	# odświeżone przez update_list przed migracją.
	cr.execute("""
		UPDATE ir_module_module
		   SET shortdesc = jsonb_build_object('en_US', shortdesc->'en_US'),
		       summary   = CASE WHEN summary ? 'en_US'
		                        THEN jsonb_build_object('en_US', summary->'en_US')
		                        ELSE summary END
		 WHERE name = 'hfb_xmlmap_exporter'
		   AND shortdesc ? 'en_US'
	""")

	_logger.info(
		"[KSeF] Migracja 20.0.2.0: przeliczono adres KSeF - kontakty: %s, firmy: %s",
		partners, companies,
	)
