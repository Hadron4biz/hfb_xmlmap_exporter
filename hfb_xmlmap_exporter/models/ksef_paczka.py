# -*- coding: utf-8 -*-
"""
Import faktur paczkami (#32) – pliki paczki na dysku, bez modeli Odoo.

Paczka KSeF: zaszyfrowane części (AES-256-CBC, PKCS#7, każda część osobno tym samym kluczem i IV), po
odszyfrowaniu łączone w jedno archiwum ZIP z plikami XML faktur i `_metadata.json` (ksef-docs,
pobieranie-faktur/przyrostowe-pobieranie-faktur.md).

Zasady (koncepcja #32, sekcja 11):
- jedna część na wykonanie zadania, odszyfrowanie strumieniowe blokami – stała ilość pamięci;
- części dopisywane do jednego pliku `paczka.zip`; postęp w `postep.json` (liczba części, rozmiar pliku) – przed
  dopisaniem plik jest przycinany do zapisanego rozmiaru, więc przerwanie w połowie części nie psuje paczki;
- przed pobraniem i po złożeniu sprawdzenie wolnego miejsca – brak miejsca kończy import z komunikatem, bez
  dzielenia paczki za użytkownika;
- kontrola archiwum przed użyciem: nazwy, typy plików, liczba, stopień kompresji, zgodność z `_metadata.json`.
"""
import base64
import hashlib
import json
import os
import shutil
import zipfile

from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from odoo.tools import config

MB = 1024 * 1024
GB = 1024 * MB
BLOK = MB								# blok pobierania i odszyfrowania
# Wartości domyślne ustawień konfiguracji KSeF (#32, 2.98) – zadania bez ustawień w parametrach używają tych
WSPOLCZYNNIK_XML = 10					# szacunek: rozmiar XML ≈ rozmiar paczki × współczynnik (wniosek)
ZAPAS_B = 256 * MB						# zapas wolnego miejsca na każdym dysku
MAX_KOMPRESJA = 200						# rozpakowane / spakowane – powyżej: archiwum odrzucone (bomba ZIP)
PORCJA_ZLECEN = 200						# zlecenia odtworzenia tworzone w jednym wykonaniu zadania
PLIK_PACZKI = "paczka.zip"
PLIK_POSTEPU = "postep.json"
METADANE = "_metadata.json"


class PaczkaBlad(Exception):
	"""Paczka nie do użycia (kontrola archiwum, brak miejsca) – import kończy się bez ponawiania."""


def katalog_glowny():
	return os.path.join(config['data_dir'], 'ksef_paczki')


def katalog(dbname, log_id):
	return os.path.join(katalog_glowny(), dbname, str(int(log_id)))


def usun(dbname, log_id):
	shutil.rmtree(katalog(dbname, log_id), ignore_errors=True)


def odczytaj_postep(kat, numer):
	"""Postęp paczki `numer` bez zmian na dysku – brak pliku albo inna paczka: None."""
	try:
		with open(os.path.join(kat, PLIK_POSTEPU), encoding='utf-8') as f:
			postep = json.load(f)
	except (OSError, ValueError):
		return None
	return postep if isinstance(postep, dict) and postep.get('numer') == numer else None


def wczytaj_postep(kat, numer):
	"""Postęp pobierania paczki `numer`; inna paczka w katalogu (np. po nowym zleceniu) – katalog od nowa."""
	try:
		with open(os.path.join(kat, PLIK_POSTEPU), encoding='utf-8') as f:
			postep = json.load(f)
		if isinstance(postep, dict) and postep.get('numer') == numer:
			return postep
	except (OSError, ValueError):
		pass
	shutil.rmtree(kat, ignore_errors=True)
	os.makedirs(kat, exist_ok=True)
	postep = {'numer': numer, 'czesci': 0, 'rozmiar': 0}
	zapisz_postep(kat, postep)
	return postep


def zapisz_postep(kat, postep):
	tymczasowy = os.path.join(kat, PLIK_POSTEPU + '.tmp')
	with open(tymczasowy, 'w', encoding='utf-8') as f:
		json.dump(postep, f)
	os.replace(tymczasowy, os.path.join(kat, PLIK_POSTEPU))


# ---------------------------------------------------------------------------------------------- miejsce

def _istniejacy(sciezka):
	while sciezka and not os.path.exists(sciezka):
		rodzic = os.path.dirname(sciezka)
		if rodzic == sciezka:
			break
		sciezka = rodzic
	return sciezka


def _rozmiar(bajty):
	"""Rozmiar do komunikatu: GB z jednym miejscem po przecinku, MB, poniżej 1 MB – kB, poniżej 1 kB – B."""
	if bajty >= GB:
		return ("%.1f GB" % (bajty / GB)).replace('.', ',')
	if bajty >= MB:
		return "%.0f MB" % (bajty / MB)
	if bajty >= 1024:
		kb = round(bajty / 1024)
		return "1 MB" if kb >= 1024 else "%d kB" % kb
	return "%d B" % bajty


def braki_miejsca(potrzeby, zapas=ZAPAS_B):
	"""potrzeby: [(ścieżka, opis, bajty)] – zsumowane per dysk, do każdego dysku `zapas` bajtów.
	Zwraca komunikat o braku miejsca albo None."""
	dyski = {}
	for sciezka, opis, bajty in potrzeby:
		sciezka = _istniejacy(sciezka)
		dysk = os.stat(sciezka).st_dev
		wpis = dyski.setdefault(dysk, {'sciezka': sciezka, 'opisy': [], 'bajty': max(int(zapas or 0), 0)})
		if opis not in wpis['opisy']:
			wpis['opisy'].append(opis)
		wpis['bajty'] += max(int(bajty or 0), 0)
	braki = []
	for wpis in dyski.values():
		wolne = shutil.disk_usage(wpis['sciezka']).free
		if wolne < wpis['bajty']:
			opis = "katalog danych Odoo" if len(dyski) == 1 else ", ".join(wpis['opisy'])
			braki.append("potrzeba ok. %s, dostępne %s (%s)" % (_rozmiar(wpis['bajty']), _rozmiar(wolne), opis))
	if not braki:
		return None
	return ("Za mało miejsca na import paczki: %s. Zmniejsz zakres importu (data początkowa / dni wstecz) "
		"albo zwolnij miejsce i uruchom import ponownie." % "; ".join(braki))


def braki_przed_pobraniem(paczka, kat, filestore, wspolczynnik=WSPOLCZYNNIK_XML, zapas=ZAPAS_B):
	"""Szacunek przed pobraniem: ZIP (suma partSize) w katalogu paczek, XML w filestore (rozmiar × współczynnik)."""
	czesci = paczka.get('parts') or []
	zip_b = sum(int(c.get('partSize') or 0) for c in czesci) or int(paczka.get('size') or 0)
	return braki_miejsca([
		(kat, "katalog paczek", zip_b),
		(filestore, "filestore", int(paczka.get('size') or zip_b) * wspolczynnik),
	], zapas)


def braki_po_zlozeniu(rozmiar_xml, filestore, zapas=ZAPAS_B):
	"""Dokładnie po złożeniu ZIP: suma rozmiarów XML ze spisu archiwum w filestore."""
	return braki_miejsca([(filestore, "filestore", rozmiar_xml)], zapas)


# ---------------------------------------------------------------------------------------------- części

def _b64_sha256(h):
	return base64.b64encode(h.digest()).decode()


def dopisz_czesc(bloki, plik, offset, klucz, iv, czesc):
	"""Odszyfrowanie części strumieniowo i dopisanie do `plik` od `offset` (plik przycinany do `offset`).
	Sprawdza rozmiary i skróty SHA-256 części zaszyfrowanej i odszyfrowanej (encryptedPartHash, partHash).
	Błąd – plik przycięty z powrotem do `offset`, wyjątek ValueError. Zwraca rozmiar odszyfrowanej części."""
	tryb = 'r+b' if os.path.exists(plik) else 'w+b'
	with open(plik, tryb) as f:
		f.truncate(offset)
		f.seek(offset)
		try:
			deszyfrator = Cipher(algorithms.AES(klucz), modes.CBC(iv)).decryptor()
			dopelnienie = sym_padding.PKCS7(128).unpadder()
			skrot_zaszyfr, skrot = hashlib.sha256(), hashlib.sha256()
			rozmiar_zaszyfr = rozmiar = 0

			def zapisz(dane):
				nonlocal rozmiar
				if dane:
					f.write(dane)
					skrot.update(dane)
					rozmiar += len(dane)

			for blok in bloki:
				if not blok:
					continue
				rozmiar_zaszyfr += len(blok)
				skrot_zaszyfr.update(blok)
				zapisz(dopelnienie.update(deszyfrator.update(blok)))
			zapisz(dopelnienie.update(deszyfrator.finalize()))
			zapisz(dopelnienie.finalize())

			oczekiwane = (czesc.get('encryptedPartSize'), czesc.get('encryptedPartHash'),
				czesc.get('partSize'), czesc.get('partHash'))
			faktyczne = (rozmiar_zaszyfr, _b64_sha256(skrot_zaszyfr), rozmiar, _b64_sha256(skrot))
			for nazwa, ocz, fakt in zip(("rozmiar zaszyfrowany", "skrót zaszyfrowany", "rozmiar", "skrót"),
					oczekiwane, faktyczne):
				if ocz is not None and ocz != fakt:
					raise ValueError("Część %s paczki: niezgodny %s" % (czesc.get('ordinalNumber'), nazwa))
			f.flush()
			os.fsync(f.fileno())
			return rozmiar
		except Exception:
			f.truncate(offset)
			raise


# ---------------------------------------------------------------------------------------------- kontrola ZIP

def kontrola_zip(plik, paczka, max_kompresja=MAX_KOMPRESJA):
	"""Kontrola złożonego archiwum przed użyciem. Zwraca {'faktury': metadane z _metadata.json,
	'rozmiar_xml': suma rozmiarów XML}; archiwum nie do użycia – PaczkaBlad."""
	try:
		archiwum = zipfile.ZipFile(plik)
	except (OSError, zipfile.BadZipFile) as e:
		raise PaczkaBlad("Paczka: uszkodzone archiwum ZIP (%s)" % e)
	with archiwum:
		wpisy = archiwum.infolist()
		liczba = int(paczka.get('invoiceCount') or 0)
		if len(wpisy) > liczba + 1:
			raise PaczkaBlad("Paczka: %s plików w archiwum, oczekiwano najwyżej %s" % (len(wpisy), liczba + 1))
		xml = {}
		rozpakowane = 0
		for wpis in wpisy:
			nazwa = wpis.filename
			if (not nazwa or '/' in nazwa or '\\' in nazwa or nazwa.startswith('.') or '..' in nazwa
					or wpis.is_dir()):
				raise PaczkaBlad("Paczka: niedozwolona nazwa pliku w archiwum: %r" % nazwa)
			if nazwa != METADANE and not nazwa.lower().endswith('.xml'):
				raise PaczkaBlad("Paczka: niedozwolony plik w archiwum: %r" % nazwa)
			rozpakowane += wpis.file_size
			if nazwa != METADANE:
				xml[nazwa[:-4]] = wpis.file_size
		spakowane = max(os.path.getsize(plik), 1)
		if rozpakowane > spakowane * max_kompresja:
			raise PaczkaBlad("Paczka: rozmiar po rozpakowaniu (%s) nieproporcjonalny do archiwum (%s)"
				% (_rozmiar(rozpakowane), _rozmiar(spakowane)))
		if METADANE not in archiwum.namelist():
			raise PaczkaBlad("Paczka: brak pliku %s" % METADANE)
		info = archiwum.getinfo(METADANE)
		if info.file_size > 64 * MB:
			raise PaczkaBlad("Paczka: plik %s za duży" % METADANE)
		try:
			metadane = json.loads(archiwum.read(METADANE).decode('utf-8'))
		except (ValueError, UnicodeDecodeError) as e:
			raise PaczkaBlad("Paczka: nieczytelny %s (%s)" % (METADANE, e))
		faktury = metadane.get('invoices') if isinstance(metadane, dict) else None
		if not isinstance(faktury, list):
			raise PaczkaBlad("Paczka: %s bez listy faktur" % METADANE)
		numery = {f.get('ksefNumber') for f in faktury if isinstance(f, dict)}
		if numery != set(xml):
			brak_xml = len(numery - set(xml))
			nadmiar = len(set(xml) - numery)
			raise PaczkaBlad("Paczka: %s niezgodny z plikami XML (bez pliku: %s, bez metadanych: %s)"
				% (METADANE, brak_xml, nadmiar))
		if liczba and len(faktury) != liczba:
			raise PaczkaBlad("Paczka: %s faktur w %s, KSeF podał %s" % (len(faktury), METADANE, liczba))
		return {'faktury': faktury, 'rozmiar_xml': sum(xml.values())}


def metadane(plik):
	"""Lista faktur z `_metadata.json` archiwum sprawdzonego przez kontrola_zip."""
	with zipfile.ZipFile(plik) as archiwum:
		return json.loads(archiwum.read(METADANE).decode('utf-8'))['invoices']


def czytaj_xml(archiwum, numer):
	"""XML faktury `numer` z otwartego archiwum (pliki `{numer}.xml`)."""
	return archiwum.read(numer + '.xml')


def katalogi_logow(dbname):
	"""{id logu: ścieżka} katalogów paczek bazy."""
	baza = os.path.join(katalog_glowny(), dbname)
	try:
		nazwy = os.listdir(baza)
	except OSError:
		return {}
	return {int(n): os.path.join(baza, n) for n in nazwy if n.isdigit()}
