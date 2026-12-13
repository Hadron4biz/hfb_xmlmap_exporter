# Sprawdzenie faktury zakupowej przed zatwierdzeniem

Faktura pobrana z KSeF ma dane dokładnie takie, jak wystawił dostawca. Odoo przypisuje do niej konta
i podatki według swoich ustawień, więc przed zatwierdzeniem sprawdź, czy księgowanie się zgadza.

## Krok po kroku
1. Otwórz fakturę z listy faktur zakupu (stan **Wersja robocza**).
   ![Pobrana faktura zakupu w wersji roboczej: dostawca, Odnośnik rachunku, zakładki z Zaliczki KSeF i przycisk Potwierdź](img/zakupy-rachunek-roz.png)
2. Porównaj fakturę w Odoo z podglądem obok formularza albo z przyciskiem **Faktura KSeF**: dostawca i NIP, data, pozycje, kwoty netto, VAT i do zapłaty.
3. Przeczytaj wpisy w historii faktury (pod formularzem albo po prawej stronie). Odoo zapisuje tam wszystko, co dopasowało lub czego nie mogło dopasować:
   - „🧮 VAT … dopasowany do dokumentu” – Odoo poprawiło VAT o grosze, żeby był równy kwocie z faktury. To prawidłowe – odliczasz VAT wykazany na fakturze.
   - „⚠️ VAT …: w Odoo …, w dokumencie …” – różnica jest za duża na zaokrąglenie. Zwykle oznacza złą stawkę VAT na pozycji – sprawdź i popraw.
   - „⚠️ Kwota do zapłaty w Odoo … różni się od kwoty z dokumentu” – suma w Odoo nie zgadza się z fakturą. Nie zatwierdzaj, dopóki nie znajdziesz przyczyny.
4. Sprawdź konta księgowe i podatki na pozycjach (zakładka **Pozycje faktury**). Popraw, jeśli Odoo przypisało niewłaściwe.
5. Sprawdź rachunek dostawcy na białej liście: **Sprawdź na białej liście**. Przy większych kwotach Odoo pokaże nad fakturą ostrzeżenie, jeśli rachunek nie jest potwierdzony albo faktura wymaga podzielonej płatności – [Biała lista VAT i MPP](14-biala-lista-mpp.md).
6. Gdy wszystko się zgadza, kliknij **Potwierdź**.

> **Efekt:** faktura ma stan **Zaksięgowano**, kwoty w Odoo są równe kwotom z faktury w KSeF.

## Dobrze wiedzieć
- Nie zmieniaj kwot tak, żeby różniły się od faktury w KSeF. Jeśli faktura dostawcy jest błędna, poproś dostawcę o korektę – [Korekta od dostawcy](13-korekta-od-dostawcy.md).
- Faktura zaliczkowa i końcowa od dostawcy mają dodatkowe elementy – [Zaliczka i faktura końcowa od dostawcy](12-zaliczki-zakup.md).

## Jeśli coś nie działa
| Co widzisz | Co to znaczy | Co zrobić |
|---|---|---|
| Wpis „⚠️ Uwaga dotycząca partnera … Brak przypisanego kraju” | Nowy dostawca założony bez kraju. | Uzupełnij kraj i adres w karcie dostawcy. |
| VAT różni się o grosze i nie ma wpisu „🧮” | Faktura w walucie obcej albo korekta – Odoo nie dopasowuje wtedy VAT samo. | Porównaj z fakturą w KSeF; różnicę groszową popraw ręcznie lub uzgodnij z księgową. |
| Pozycje bez produktu albo na koncie domyślnym | Odoo nie rozpoznało towaru dostawcy. | Przypisz właściwe konto przed zatwierdzeniem. |
