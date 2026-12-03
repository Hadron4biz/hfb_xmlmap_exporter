# Scenariusz: zwykła sprzedaż – od faktury do UPO

**Sytuacja:** sprzedałeś towar lub usługę firmie i wystawiasz fakturę.
**Kto:** fakturzystka. Administrator – tylko gdy coś nie działa.

## Przebieg
1. Utwórz fakturę w Odoo tak jak dotąd: klient, pozycje, ceny, stawki VAT.
2. Sprawdź, czy na fakturze jest panel **Historia komunikacji** – Odoo wstawia ustawienia KSeF (pole **Szablon eksportu XML** na zakładce **Szablon Eksportu**) samo. Jeśli panelu nie ma, pole jest puste: wybierz wpis wskazany przez administratora i zgłoś mu brak.
3. Zatwierdź fakturę przyciskiem **Potwierdź**. Faktura dostaje numer, ale nie jest jeszcze w KSeF.
4. Sprawdź fakturę przyciskiem **Wymaga Weryfikacji** i wyślij ją przyciskiem **Zatwierdź wysłanie** – szczegóły: [Wysyłanie faktury](02-wysylka.md).
5. Poczekaj, aż w [panelu Historia komunikacji](01-panel-historia.md) zazielenią się wszystkie cztery kroki.
6. Gdy klient prosi o potwierdzenie, podaj mu **Nr KSeF** albo prześlij UPO – [Czy faktura dotarła](03-czy-dotarla.md).

## Terminy i prawo
- Faktura jest wystawiona w dniu wysłania do KSeF (krok **Wysłanie do KSeF** w panelu), a nie w dniu zatwierdzenia w Odoo.
- Nabywca otrzymuje fakturę w dniu nadania numeru KSeF. Nie musisz wysyłać mu PDF – może pobrać fakturę z KSeF.
- Wysyłaj fakturę w dniu jej wystawienia. Zatwierdzona, ale niewysłana faktura formalnie nie istnieje.

## Gdy coś pójdzie nie tak
| Sytuacja | Co zrobić |
|---|---|
| Brak panelu **Historia komunikacji** | Uzupełnij pole **Szablon eksportu XML** (krok 2). |
| Weryfikacja wykazała błędy | [Scenariusz: faktura nie przechodzi weryfikacji](31-scenariusz-bledy-weryfikacji.md). |
| Czerwony krok po wysłaniu | [Panel Historia komunikacji](01-panel-historia.md#co-zrobić-gdy-krok-jest-czerwony). Nie wystawiaj drugiej faktury na tę samą sprzedaż. |

> **Efekt:** faktura ma **Nr KSeF**, cztery zielone kroki w panelu, a w Odoo jest zapisane UPO. Na liście faktur **Status obsługi** to **Poświadczenie Odbioru**.
