# Przygotowanie pól Node dla podatków w szablonie XET

## Nazwy podatków = stawki KSeF

Szablon identyfikuje stawkę VAT po **nazwie podatku** Odoo. Nazwa musi być wartością typu
`TStawkaPodatku` z definicji typów szablonu (schema FA(3)):

`23`, `22`, `8`, `7`, `5`, `4`, `3`, `0 KR`, `0 WDT`, `0 EX`, `zw`, `oo`, `np I`, `np II`

| Nazwa podatku | Pola podsumowania | Znaczenie |
|---|---|---|
| `23` (`22`) | `P_13_1` / `P_14_1` | stawka podstawowa |
| `8` (`7`) | `P_13_2` / `P_14_2` | pierwsza obniżona |
| `5` | `P_13_3` / `P_14_3` | druga obniżona |
| `4` (`3`) | `P_13_4` / `P_14_4` | ryczałt dla taksówek osobowych |
| `0 KR` | `P_13_6_1` | 0% – dostawa krajowa |
| `0 WDT` | `P_13_6_2` | 0% – wewnątrzwspólnotowa dostawa towarów |
| `0 EX` | `P_13_6_3` | 0% – eksport towarów |
| `zw` | `P_13_7` | zwolnione |
| `np I` | `P_13_8` | niepodlegające – poza terytorium kraju (bez `np II`) |
| `np II` | `P_13_9` | niepodlegające – usługi z art. 100 ust. 1 pkt 4 |
| `oo` | `P_13_10` | odwrotne obciążenie |

Takie nazwy nadaje moduł (przy instalacji, aktualizacji i przyciskiem **Uzupełnij podatki KSeF**
w konfiguracji providera KSeF): przemianowuje podatki planu kont `l10n_pl` i tworzy brakujące.
Opis i tabela przemianowań: [USER_GUIDE.md, 5.7. Podatki KSeF](../USER_GUIDE.md#57-podatki-ksef).

Metody `get_ksef_p13(nazwa)` / `get_ksef_p14(nazwa)` poniżej też porównują **nazwę** podatku –
działają z podatkami o nazwach KSeF. Szablon dostarczany z modułem (`templates/`) rozpoznaje stawki
procentowe po wysokości (`amount`), a pozostałe po nazwie.

## Węzły podsumowania w szablonie własnym

## Stawka 23% (P_13_1 / P_14_1)
	{
		"tag": "P_13_1",
		"condition_expr": "record.get_ksef_p13('23') is not None",
		"value_expr": "record.get_ksef_p13('23')"
	},
	{
		"tag": "P_14_1",
		"condition_expr": "record.get_ksef_p14('23') is not None",
		"value_expr": "record.get_ksef_p14('23')"
	}

## Stawka 8% (P_13_2 / P_14_2)
	{
		"tag": "P_13_2",
		"condition_expr": "record.get_ksef_p13('8') is not None",
		"value_expr": "record.get_ksef_p13('8')"
	},
	{
		"tag": "P_14_2",
		"condition_expr": "record.get_ksef_p14('8') is not None",
		"value_expr": "record.get_ksef_p14('8')"
	}

### Stawka 5% (P_13_3 / P_14_3)
	{
		"tag": "P_13_3",
		"condition_expr": "record.get_ksef_p13('5') is not None",
		"value_expr": "record.get_ksef_p13('5')"
	},
	{
		"tag": "P_14_3",
		"condition_expr": "record.get_ksef_p14('5') is not None",
		"value_expr": "record.get_ksef_p14('5')"
	}

## Stawka 0% (P_13_6_x)

### 0% Krajowe / Pozostałe (P_13_6_1):
	{
		"tag": "P_13_6_1",
		"condition_expr": "record.get_ksef_p13('0 KR') is not None",
		"value_expr": "record.get_ksef_p13('0 KR')"
	}

### Wewnątrzwspólnotowa Dostawa Towarów (P_13_6_2):
	{
		"tag": "P_13_6_2",
		"condition_expr": "record.get_ksef_p13('0 WDT') is not None",
		"value_expr": "record.get_ksef_p13('0 WDT')"
	}

### Eksport Towarów (P_13_6_3):
	{
		"tag": "P_13_6_3",
		"condition_expr": "record.get_ksef_p13('0 EX') is not None",
		"value_expr": "record.get_ksef_p13('0 EX')"
	}

## Zwolnione (zw) i Nie podlegające (np)

### Zwolnione (P_13_7):
	{
		"tag": "P_13_7",
		"condition_expr": "record.get_ksef_p13('zw') is not None",
		"value_expr": "record.get_ksef_p13('zw')"
	}

### Poza terytorium kraju (P_13_8 i P_13_9):
	{
		"tag": "P_13_8",
		"condition_expr": "record.get_ksef_p13('np I') is not None",
		"value_expr": "record.get_ksef_p13('np I')"
	},
	{
		"tag": "P_13_9",
		"condition_expr": "record.get_ksef_p13('np II') is not None",
		"value_expr": "record.get_ksef_p13('np II')"
	}	



## SUMA
	{
		"tag": "P_15",
		"value_expr": "record.get_ksef_p15()"
	}



## Jeśli faktura jest w PLN, nie dodawaj pól z literą W na końcu. Jeśli jednak planujesz faktury w EUR, dla każdej stawki musisz dodać bliźniaczy tag:
	{
		"tag": "P_14_1W",
		"condition_expr": "record.currency_id.name != 'PLN' and record.get_ksef_p14('23') is not None",
		"value_expr": "record.get_ksef_p14('23')"
	}
	
### W KSeF przy walucie obcej:
	P_14_1 = kwota VAT przeliczona na PLN (musielibyśmy dopisać metodę get_ksef_p14_pln).

	P_14_1W = kwota VAT w walucie faktury (np. EUR).


