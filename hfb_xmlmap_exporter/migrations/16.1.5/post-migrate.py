# -*- coding: utf-8 -*-
"""
Migracja 16.1.5: nowa nazwa i podsumowanie modułu (XET Base).

Usuwa stare wpisy nazwy i podsumowania w innych językach (np. pl_PL) - moduł
nie ma tłumaczeń nazwy, obowiązuje en_US z manifestu, odświeżone przez
update_list przed migracją.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
	if not version:
		return
	cr.execute("""
		UPDATE ir_module_module
		   SET shortdesc = jsonb_build_object('en_US', shortdesc->'en_US'),
		       summary   = CASE WHEN summary ? 'en_US'
		                        THEN jsonb_build_object('en_US', summary->'en_US')
		                        ELSE summary END
		 WHERE name = 'hfb_xmlmap_exporter'
		   AND shortdesc ? 'en_US'
	""")
	_logger.info("[KSeF] Migracja 16.1.5: nazwa i podsumowanie modułu (XET Base) - wpisów: %s", cr.rowcount)
