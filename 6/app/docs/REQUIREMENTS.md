# Матрица требований

Статус относится к поставленному базовому сценарию. Числовые остатки каждого запуска хранятся в `output/Ground_Truth.csv` и в Harness. Визуальное подтверждение принадлежит конкретным хэшам в `output/run_manifest.json`.

| Требование, источник | Реализация | Проверка | Артефакт | Полный / доклад | Статус |
|---|---|---|---|---|---|
| Входы и периметр, с. 1–4 | Loader, validate_input, frozen models | missing field, R, source hashes | data_quality.json | §1 / титульная страница и §1 | PASS |
| Масса, M, cm, с. 4–5, сл. 8–10 | CVPCalculator | product balance, Decimal | material_balance.csv, metrics.json | §2 / §1 | PASS |
| Три BE, NPV и четыре рычага, с. 4–5, сл. 10, 15 | CVPCalculator и сценарии премии | независимые потоки и корни, r=0, t=1 | thresholds.csv, cvp_curve.csv, cash_flows.csv, рис. 1 | §2–2.1 / §1 | PASS |
| Два пула и три метода, с. 5–6, сл. 16–19 | AllocationCalculator | сохранение пула и прибыли, нулевая масса | allocation.csv, cobalt_curve.csv, рис. 2–3 | §3–3.1 / §2 | PASS |
| Сбор, оптимум, ККТ и λ, с. 6–7, сл. 20–25 | LogisticsCalculator | независимый максимум, ККТ, конечная разность и бремя | regulatory.csv, logistics_curve.csv, рис. 4 | §4–4.1 / §3 | PASS |
| Вторая граница и извлечение, с. 3, 7, сл. 15, 25 | LogisticsCalculator | проверка объёма, 2027/2030/2031, N/A ККТ при пустой области | regulatory.csv | §4.1 / §3 | PASS |
| 10 000 OU, три схемы и корреляция, с. 7–8, сл. 12–13 | simulate | seed, immutable buffer, R, число сценариев | mc_scenarios.csv, metrics.json | §5–5.1 / §4 | PASS |
| VaR/CVaR, погрешность, толлинг и NPV, с. 7–8, сл. 13 | risk_stats, simulate | повторная агрегация CSV и дисконтирование | risk.csv, risk_histogram.csv, рис. 5–6 | §5–5.1 / §4 | PASS |
| TC-01 Цена ×0,4 и хедж, с. 8 | calculate_stresses | test_tc01, мост цены и payables | stress.csv | §6 / §5 | PASS |
| TC-02 LFP и РОП, с. 8 | calculate_stresses | test_tc02, N/A по Co/Ni | stress.csv | §6 / §5 | PASS |
| TC-03 c₀ ×2,5 и огибающая, с. 8–9 | calculate_stresses | test_tc03, знак и сумма | stress.csv | §6 / §5 | PASS |
| TC-04 нулевые входы, с. 9 | calculate_stresses, LogPriceUnavailable | test_tc04, test_all_zero_mass, guard q=1 | stress.csv, Harness | §6 / §5 | PASS |
| Прогон, лог, эталон, с. 8–9 | VerificationService, Harness, Orchestrator | JUnit, SHA-256 источников, тесты артефактов | Ground_Truth.csv, test_results.json, logs, manifest | §7 / §5 | PASS |
| Два отчёта и графики, промт I–K | PlotBuilder, ReportBuilder, ArtifactAudit | значения, источники серий, открытие и страницы, визуальная проверка | PNG, DOCX/PDF, plot_validation.json, report_validation.json | §2–7 / §1–5 | PASS по хэшам запуска 20261125T110809_d06ab758 |
