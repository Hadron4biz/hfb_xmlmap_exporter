# Testy hfb_xmlmap_exporter - grupy (tagi Odoo):
#   hfb_ksef_konfiguracja - instalacja, dane modułu, szablony, provider
#   hfb_ksef_uzytkowe     - przepływy z instrukcji użytkownika (wysyłka, korekta, offline, zaliczki, zakupy)
#   hfb_ksef_logika       - czyste funkcje (terminy, mapowania, formatowanie)
# Uruchamianie grupy: --test-tags /hfb_xmlmap_exporter:hfb_ksef_konfiguracja
# Wszystkie testy modułu:  --test-tags hfb_ksef
#
# Odoo wykrywa testy tylko jako moduły test_* bezpośrednio w pakiecie tests,
# dlatego moduły z podkatalogów grup są tu importowane pod własnymi nazwami.
from .konfiguracja import test_instalacja, test_szablony, test_provider, test_podatki_ksef, test_pomoc_i_listy, test_opis_modulu, test_import_xsd, test_kreator_xsd
from .uzytkowe import test_wzorce_xml, test_korekta, test_zaliczki, test_zakupy_import, test_upo_i_podglad, test_import_wiele_firm, test_komunikacja_ksef, test_import_listy_ksef, test_szablon_pola, test_latarnia_ksef, test_tryb_offline, test_kod_ii, test_termin_doslania, test_kolejka_offline, test_korekta_techniczna, test_biala_lista, test_token_ksef, test_wywolania_http, test_limity_api, test_dane_wrazliwe_logu, test_utrwalenie_import_paczek, test_import_paczki, test_podmiot3, test_odnowienie_tokenu, test_auto_odnowienie_tokenu, test_certyfikat_odnowienie, test_blokada_faktury, test_utrwalenie_odtworzenie_sprzedazy, test_odtworzenie_sprzedazy, test_odtworzenie_sprzedazy_kreator, test_odtworzenie_sprzedazy_pomijanie, test_upo_reczne, test_filtr_importu, test_polski_nip_zagraniczny, test_utrwalenie_fa_rr, test_fa_rr, test_szablon_fa_rr, test_wydruk_fa_rr, test_utrwalenie_kor_vat_rr, test_kor_vat_rr
from .logika import test_terminy, test_rodzaj_korekty, test_formatowanie_xsd
