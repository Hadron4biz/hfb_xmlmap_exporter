# -*- coding: utf-8 -*-
"""2.21: znacznik „Nota techniczna KSeF” dla not utworzonych przy wcześniejszych korektach KSeF (#24)."""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
	env = api.Environment(cr, SUPERUSER_ID, {})
	noty = env["account.move"]._ksef_oznacz_noty_techniczne()
	_logger.info("[KSeF] Oznaczono noty techniczne korekt KSeF: %s", len(noty))
