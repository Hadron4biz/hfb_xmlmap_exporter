# Odtworzenie faktur sprzedaży z KSeF

Gdy firma zaczyna pracę w nowej bazie Odoo, faktury sprzedaży wysłane wcześniej do KSeF (z innego systemu
albo z poprzedniej bazy) możesz pobrać z KSeF i odtworzyć w Odoo. Odoo zapisze je jako zaksięgowane
faktury sprzedaży z datami z dokumentu i oznaczy jako wysłane do KSeF. Niczego nie wysyła ponownie.

To zadanie dla administratora, który ma dwa uprawnienia: administratora Odoo (**Ustawienia**) oraz
**Księgowość – Administrator**. Wykonujesz je raz, dla wybranego okresu.

## Zanim zaczniesz
- Masz oba uprawnienia: administratora Odoo (**Ustawienia**) – bez niego nie zobaczysz menu
  **XET Base** → **🦺 Konfiguracja** – oraz **Księgowość – Administrator** – bez niego nie zobaczysz przycisku
  **Odtwórz sprzedaż z KSeF**.
- Połączenie z KSeF dla firmy działa – ten sam token albo certyfikat, którym firma pobiera faktury zakupowe.
- Klienci z wysłanych faktur nie muszą być w Odoo. Odoo utworzy brakujących z danych nabywcy na fakturze.
- Jeśli okres jest zamknięty datą blokady, zdecyduj, czy Odoo ma na czas odtwarzania utworzyć wyjątek od tej daty
  (krok 5).

## Krok po kroku
1. Otwórz **XET Base** → **🦺 Konfiguracja** → **Konfiguracja Dostawców** → **Provider KSeF** i kliknij konfigurację firmy.
2. Przejdź na zakładkę **Konfiguracja importu** i kliknij **Odtwórz sprzedaż z KSeF** (sekcja **Odtworzenie sprzedaży z KSeF**).
   ![Zakładka Konfiguracja importu – sekcja Odtworzenie sprzedaży z KSeF z przyciskiem Odtwórz sprzedaż z KSeF](img/08-odtworzenie-przycisk.png)
   > **Efekt:** otwiera się okno **Odtwórz sprzedaż z KSeF**.

   ![Okno Odtwórz sprzedaż z KSeF: daty wystawienia, dziennik sprzedaży, rodzaje faktur i pole Nabywcy z jednym klientem](img/08-odtworzenie-kreator.png)
3. Wpisz **Data wystawienia od** i **Data wystawienia do**. Odoo pobierze faktury wystawione w tych dniach.
   **Data wystawienia do** nie może być późniejsza niż dziś.
4. W polu **Dziennik sprzedaży** wybierz dziennik, w którym mają się znaleźć faktury. Numery faktur nada Odoo
   z tego dziennika; numer z dokumentu trafi do pola **Odnośnik**.
5. Jeśli w oknie widać sekcję **Daty blokady**, okres jest zamknięty:
   - zaznacz **Utwórz czasowy wyjątek od daty blokady**, żeby Odoo mogło zaksięgować faktury z datami z dokumentu,
   - w polu **Ważność wyjątku (godz.)** zostaw 24 albo wpisz inną liczbę godzin.
   Wyjątek jest odwoływany sam po zakończeniu odtwarzania. Gdy okres zamyka twarda data blokady, odtworzenie
   nie jest możliwe – wybierz okres po tej dacie.
6. Opcjonalnie zawęź pobieranie w sekcji **Zawęź**:
   - **Rodzaje faktur** – odznacz rodzaje, których nie chcesz odtwarzać (domyślnie wszystkie),
   - **Nabywcy** – tylko faktury wybranych klientów; możesz wskazać kilku (każdy musi mieć NIP albo numer
     VAT UE). Dla każdego nabywcy Odoo tworzy osobne zadanie,
   - **Numer faktury** albo **Numer KSeF** – jedna konkretna faktura (wpisz tylko jedno z tych pól).
7. Kliknij **Utwórz zadania**.
   > **Efekt:** okno się zamyka, a w historii konfiguracji pojawia się wpis „Odtworzenie sprzedaży z KSeF”
   > z okresem, dziennikiem, liczbą zadań i zawężeniem. Faktury pobiera i odtwarza w tle zadanie zaplanowane
   > **🚩 Provider KSeF: Communication Queue** – musi być włączone (**Ustawienia** → **Techniczne** →
   > **Zaplanowane akcje**). Przy wielu fakturach odtwarzanie może potrwać.

## Jak sprawdzić, że się udało
1. Otwórz **Księgowość** → **Klienci** → **Faktury KSeF**.
2. W wyszukiwarce wybierz filtr **Odtworzone z KSeF**.
   > **Efekt:** lista pokazuje odtworzone faktury. Każda jest zaksięgowana, ma **Nr KSeF**, datę faktury
   > i datę księgowania z dokumentu, a w historii faktury wpis „Faktura odtworzona z KSeF” z numerem KSeF
   > i numerem z dokumentu.
3. Sprawdź filtr **Odtworzone z KSeF – niezaksięgowane**. Faktury na tej liście wymagają wyjaśnienia (zob. niżej).

Korekty odtwarzają się jako korekty: korekta zmniejszająca – jako korekta faktury w Odoo, zwiększająca –
jako faktura z rodzajem **KOR**. Jeśli faktura korygowana jest już w Odoo z numerem KSeF, korekta jest z nią powiązana.

## Faktury, których Odoo nie odtwarza
- Faktura jest już w Odoo z tym numerem KSeF – pomijana.
- Faktura jest już w Odoo bez numeru KSeF (ten sam numer faktury i ten sam nabywca) – pomijana; jej pola
  zostają bez zmian, a w historii faktury pojawia się wpis „W KSeF jest faktura o tym numerze – nie została
  odtworzona” z numerem KSeF.
- Faktury zakupowe – odtwarzanie dotyczy tylko faktur wystawionych przez firmę. Pobieranie zakupów działa jak dotąd.

## UPO odtworzonych faktur
Odtworzenie nie pobiera UPO. W panelu **Historia komunikacji** odtworzonej faktury w miejscu
**Potwierdzenie Odbioru** jest przycisk **Pobierz UPO** – kliknij go, gdy potrzebujesz potwierdzenia
([Jak sprawdzić, że faktura dotarła do KSeF](03-czy-dotarla.md)). UPO da się pobrać, gdy fakturę wysłała
do KSeF Twoja firma tym samym połączeniem z KSeF; dla faktur wysłanych z innego systemu UPO jest w tamtym systemie.

## Jeśli coś nie działa
| Co widzisz | Co zrobić |
|---|---|
| Nie ma menu **🦺 Konfiguracja** w **XET Base** | Menu widzi tylko administrator Odoo (**Ustawienia**). Poproś administratora o uprawnienie albo o wykonanie odtworzenia. |
| Jest formularz **Provider KSeF**, ale nie ma przycisku **Odtwórz sprzedaż z KSeF** | Przycisk widzi tylko użytkownik z uprawnieniem **Księgowość – Administrator**. Poproś administratora o uprawnienie. |
| „Okres jest zamknięty: … Zaznacz „Utwórz czasowy wyjątek od daty blokady” albo odblokuj okres.” | Zaznacz **Utwórz czasowy wyjątek od daty blokady** (krok 5). |
| „Okres jest zamknięty twardą datą blokady (…)” | Wybierz okres po tej dacie. Twardej daty blokady nie da się obejść. |
| „Nabywca … nie ma NIP-u ani numeru VAT UE …” | Uzupełnij NIP klienta albo usuń go z pola **Nabywcy**. |
| „Podaj numer faktury albo numer KSeF – nie oba.” | Zostaw wypełnione tylko jedno z tych pól. |
| „Zaznacz co najmniej jeden rodzaj faktury.” | Zaznacz w **Rodzaje faktur** przynajmniej jeden rodzaj. |
| Faktura na liście **Odtworzone z KSeF – niezaksięgowane** z zadaniem „Odtworzenie z KSeF – do wyjaśnienia” | Odoo nie zaksięgowało faktury – przyczyna jest w opisie zadania i w historii faktury. Usuń przyczynę (np. odblokuj okres) i zaksięguj fakturę albo zgłoś administratorowi. |
