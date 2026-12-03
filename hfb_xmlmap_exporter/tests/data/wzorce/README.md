# Pliki wzorcowe XML

Test `uzytkowe/test_wzorce_xml.py` porównuje XML generowany z faktur testowych z plikami w tym katalogu.
Zmienne elementy (np. `DataWytworzeniaFa`) są przed porównaniem zastępowane stałą.

- Brak pliku wzorca: test jest pomijany z komunikatem.
- Zapisanie / odświeżenie wzorców: uruchom testy ze zmienną środowiskową `HFB_KSEF_ZAPISZ_WZORCE=1`
  (pliki trafiają do tego katalogu), przejrzyj różnice w `git diff` i zacommituj.

Zmiana wzorca = świadoma zmiana pliku wysyłanego do KSeF. W refaktoringu wzorce nie mogą się zmieniać.
