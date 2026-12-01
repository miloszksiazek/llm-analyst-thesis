# Changelog

Zmiany w `prompts/` i `config/` po zamrożeniu (30.11.2026) — każda z datą, opisem i powodem.

| Data | Co zmieniono | Dlaczego |
| --- | --- | --- |
| 2026-12-01 | `config/settings.yaml`: dodano `test_end: 2027-06-13` (ostatnie test run_date). | Test ma 28 tygodni startując 2026-12-06 → ostatnie run_date 2027-06-13 (entry Mon 2027-06-14, exit Mon 2027-06-21). Dla `run_date > test_end` pipeline automatycznie przełącza się w tryb `snapshot_only` (archiwum cen tylko), `monday_orders` i `check_missing_orders` ignorują takie tygodnie, a ledger/IC wykluczają entry_date po ostatnim tygodniu testu. Closeout snapshot: automatyczne niedzielne uruchomienie 2027-06-27 (jego okno 15 sesji sięga wstecz do 2027-06-05 i obejmuje 2027-06-21). |
