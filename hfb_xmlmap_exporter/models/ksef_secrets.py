# -*- coding: utf-8 -*-
#################################################################################
#
# Odoo, Open ERP Source Management Solution
# Copyright (C) 2014-2027 Hadron for Business sp. z o.o. (http://hadronforbusiness.com)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
#################################################################################
"""
Maskowanie danych wrażliwych (tokeny KSeF, certyfikaty .p12, hasła, klucze API)
przed zapisaniem ich do logu serwera, plików diagnostycznych lub pól podglądu.

Nie używać do danych, które są później odczytywane przez moduł
(np. payload_response / payload_context) - tam tokeny są potrzebne.
"""
import json
import logging
import re
import sys
import traceback

MASK = '***'

# Fragmenty nazw kluczy uznawanych za wrażliwe (porównanie bez rozróżniania wielkości liter)
_SECRET_KEY_PARTS = (
	'token', 'password', 'passwd', 'secret', 'private', 'api_key', 'apikey',
	'certificate', 'keystore', 'p12', 'pfx', 'pem', 'credential', 'authorization',
	'aes', 'ivbase64',
)
# Klucze wrażliwe porównywane w całości (zbyt krótkie na porównanie fragmentu)
_SECRET_KEYS_EXACT = ('iv',)
# Klucze zawierające powyższe fragmenty, ale opisujące metadane (daty ważności itp.)
_SAFE_KEY_PARTS = ('valid', 'until', 'expir', 'date', 'time', 'type', 'alias')

# Wzorce dla tekstu, który nie jest strukturą (np. stdout/stderr procesu Java)
_JWT_RE = re.compile(r'eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}')
_JSON_PAIR_RE = re.compile(
	r'("(?=[^"]*(?:' + '|'.join(_SECRET_KEY_PARTS) + r'))[^"]*"\s*:\s*)"[^"]*"',
	re.IGNORECASE,
)
_BEARER_RE = re.compile(r'(Bearer\s+)[A-Za-z0-9._~+/=-]+', re.IGNORECASE)
# Podpis w adresie z dostępem bez logowania (np. upoDownloadUrl – link SAS do magazynu MF, parametr `sig`)
_SIG_RE = re.compile(r'([?&](?:sig|signature|x-amz-signature)=)[^&"\s\\]+', re.IGNORECASE)


def _is_secret_key(key):
	k = str(key).lower()
	if k in _SECRET_KEYS_EXACT:
		return True
	if any(part in k for part in _SAFE_KEY_PARTS):
		return False
	return any(part in k for part in _SECRET_KEY_PARTS)


def _mask_value(value):
	if value in (None, '', False):
		return value
	return f"{MASK}({len(str(value))})"


def mask_secrets(data):
	"""Zwraca kopię struktury (dict/list) z zamaskowanymi wartościami wrażliwymi.

	Słowniki i listy są przetwarzane rekurencyjnie, więc metadane (np. validUntil)
	pozostają czytelne. Teksty są maskowane wzorcami (JWT, "token": "...", Bearer).
	"""
	if isinstance(data, dict):
		result = {}
		for key, value in data.items():
			if isinstance(value, (dict, list, tuple)):
				result[key] = mask_secrets(value)
			elif _is_secret_key(key):
				result[key] = _mask_value(value)
			else:
				result[key] = mask_secrets(value)
		return result
	if isinstance(data, (list, tuple)):
		return [mask_secrets(v) for v in data]
	if isinstance(data, str):
		return mask_text(data)
	return data


def mask_text(text):
	"""Maskuje dane wrażliwe w dowolnym tekście (JSON, stdout, komunikat błędu)."""
	if not text or not isinstance(text, str):
		return text
	text = _JSON_PAIR_RE.sub(lambda m: m.group(1) + f'"{MASK}"', text)
	text = _BEARER_RE.sub(lambda m: m.group(1) + MASK, text)
	text = _SIG_RE.sub(lambda m: m.group(1) + MASK, text)
	return _JWT_RE.sub(MASK, text)


def _preview_value(key, value):
	"""Wartość wrażliwa w podglądzie: token skrócony do początku i końca (do rozpoznania,
	który to token), pozostałe (klucz AES, IV, hasła, certyfikaty) ukryte w całości."""
	if value in (None, '', False):
		return value
	tekst = str(value)
	if 'token' in str(key).lower() and len(tekst) >= 24:
		return f"{tekst[:4]}…{tekst[-4:]} ({len(tekst)} zn.)"
	return _mask_value(value)


def token_preview(value):
	"""Token skrócony do początku i końca z długością – do rozpoznania, który to token, bez ujawniania."""
	return _preview_value("token", value)


def _preview_secrets(data):
	if isinstance(data, dict):
		result = {}
		for key, value in data.items():
			if isinstance(value, (dict, list, tuple)):
				result[key] = _preview_secrets(value)
			elif _is_secret_key(key):
				result[key] = _preview_value(key, value)
			else:
				result[key] = _preview_secrets(value)
		return result
	if isinstance(data, (list, tuple)):
		return [_preview_secrets(v) for v in data]
	if isinstance(data, str):
		return mask_text(data)
	return data


def mask_preview(text):
	"""Podgląd pola tekstowego (JSON lub zwykły tekst) bez danych wrażliwych - do formularzy.

	JSON jest formatowany z wcięciami; tokeny skrócone (początek…koniec), klucz AES, IV,
	hasła i certyfikaty ukryte, metadane (np. accessTokenValidUntil) czytelne.
	"""
	if not text or not isinstance(text, str):
		return text
	try:
		dane = json.loads(text)
	except ValueError:
		return mask_text(text)
	if not isinstance(dane, (dict, list)):
		return mask_text(text)
	return json.dumps(_preview_secrets(dane), ensure_ascii=False, indent=2, default=str)


def safe_json(data, limit=None, **kwargs):
	"""json.dumps z zamaskowanymi danymi wrażliwymi - do logów i podglądu."""
	kwargs.setdefault('ensure_ascii', False)
	kwargs.setdefault('default', str)
	text = json.dumps(mask_secrets(data), **kwargs)
	if limit and len(text) > limit:
		text = text[:limit] + '...'
	return text


def log_error(logger, msg, *args):
	"""Błąd w bloku except: ERROR z komunikatem (zamaskowanym), a gdy dla loggera
	włączony jest poziom DEBUG - także ze stack trace (zamaskowanym).

	Domyślnie log wygląda jak dotąd (jedna linia); stack trace na żądanie, np.
	--log-handler=odoo.addons.hfb_xmlmap_exporter:DEBUG. Stack trace zawiera linie
	kodu i komunikat wyjątku, bez wartości zmiennych.
	"""
	try:
		text = msg % args if args else msg
	except (TypeError, ValueError):
		text = " ".join([str(msg)] + [str(a) for a in args])
	text = mask_text(str(text))
	if logger.isEnabledFor(logging.DEBUG) and sys.exc_info()[0] is not None:
		logger.error("%s\n%s", text, mask_text(traceback.format_exc()))
	else:
		logger.error("%s", text)
