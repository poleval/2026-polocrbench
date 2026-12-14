PolOCRBench, zadanie C: jak oddać formularz (doc_type "form")

Plik out_C.tsv: w każdym wierszu page_id, TAB, jeden obiekt JSON w jednej linii. doc_type strony jest w metadata.jsonl.
Faktury, umowy i pisma (invoice / contract / official_letter) mają gotowe wzorce wyjścia w data/train/synthetic/C_fields/*.json. Ten sam układ kluczy obowiązuje w teście. Formularze nie mają wzorca w train, dlatego poniżej ich opis.

1. Szablon. Kod formularza czytasz z nagłówka strony (np. KM-1). Słownik szablonu to data/test_b/p12/forms/<kod>.fields.json: w "fields" są id pól (z typem), w "checkboxes" id pól wyboru. Etykiety label służą tylko do znalezienia pola na obrazie, w wyniku ich nie używasz.

2. Układ zagnieżdżony (przykład dla KM-1, dane wymyślone):
{"doc_type": "form", "form_code": "KM-1", "form_title": "WNIOSEK O WYDANIE KARTY MIESZKAŃCA", "form_version": null, "filled_by_hand": true, "fields": {"applicant_last_name": "Kowalska", "applicant_first_names": "Anna", "address_unit_no": null, "family_children_count": 2}, "checkboxes": {"card_personal": false, "card_senior": false, "card_family": true, "statement_tax_residence": true, "consent_newsletter": false, "pickup_office": true, "pickup_post": false}, "signature_present": true, "date_signed": "2026-11-20"}
- Pola albo checkboxy wpisane płasko na najwyższym poziomie nie są oceniane: liczą się jak brak odpowiedzi.
- "doc_type": "form" jest obowiązkowe. Bez niego wszystkie pola strony liczą się jako brak odpowiedzi.

3. Checkboxy: JSON-owe true / false, bez cudzysłowów. Napis "true", "X" albo "tak" jest liczony jako zła wartość. Wypisz wszystkie checkboxy ze słownika, także niezaznaczone, jako false. Pominięty niezaznaczony checkbox liczy się jak brak odpowiedzi.

4. Pola: klucze tylko ze słownika. Pole puste na kartce to null. Każda wartość w "fields" to jeden napis, liczba albo null; pole adresu (np. ulica, miejscowość) zawiera wydrukowany tekst tej części adresu, a nie obiekt. Wartość przepisuj tak, jak jest wydrukowana; PESEL, NIP i kody pocztowe bez poprawiania, nawet gdy wyglądają na błędne (są syntetyczne). Daty, kwoty i liczby są normalizowane według typu pola ze słownika, więc wystarczy zapis z kartki albo RRRR-MM-DD.

5. Gdy nie możesz odczytać wartości pola, wpisz null: zła wartość kosztuje więcej niż brak wartości (w F1 jest jednocześnie fałszywym trafieniem i pominięciem). Checkboxy zawsze true / false.

6. Wynik C to micro F1 po wszystkich polach (sumowane po stronach). Pola nagłówka formularza (form_code, form_title, form_version, filled_by_hand, signature_present, date_signed) też są oceniane.

7. Samokontrola przed wysłaniem (z katalogu głównego repozytorium): python data/test_b/sprawdz_out_c.py out_C.tsv data/test_b sprawdza tylko format (JSON, doc_type, form_code, klucze ze słownika, wartości pól jako napis, liczba albo null, booleany i brakujące checkboxy), bez wzorców odpowiedzi.
