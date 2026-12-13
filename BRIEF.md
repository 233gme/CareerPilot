# CareerPilot — BRIEF.md

Полный список работ по порядку. Статусы: ⬜ не начато · 🔄 в работе · ✅ готово · ⏸ ждёт решения.
Правилаexecution: план → подтверждение → реализация; фиксы — только по подтверждённому плану;
live-прогоны — по скиллу `live-e2e-runs` (пре-флайт контракта данных перед прогоном).

## Блок 1 — Дефекты данных/кода (пре-флайт + прогон B)

| # | Задача | Кто | Статус |
|---|---|---|---|
| 1 | **D7** — `get_job_details` (Upwork): `networkidle` таймаутится → `domcontentloaded` + ожидание селекторов | код | ✅ live: 6с, без ошибок |
| 2 | **D5** — Upwork-поиск без `client.*` полей: исследование разметки листинга (payment verified / hire history / location / proposals) → расширение парсера; фолбэк — догрузка деталей | код (+исследование) | ✅ live: client{payment_verified, location, hire_history} + proposals_tier в выдаче |
| 3 | **D6** — Upwork `budget`-строка `"Hourly: $10-$40"` → структурные поля (`budget_type`, `hourly_range`, `fixed_amount`) | код | ✅ |
| 4 | **D2a** — ISO 8601 в `parse_relative_days` + тесты (чинит и RemoteOK из прогона B) | код | ✅ |
| 5 | **D1** — LinkedIn-парсер: обёртка `base-search-card` + URL из `base-card__full-link` + селекторы location/time | код | ⬜ |
| 6 | **D2b** — маппинг полей LinkedIn-фильтра + стратегия work_type | решение B1/B2/B3 | ⏸ |
| 7 | **D4** — WWR location пуст: исследование RSS на region; если нет — правка MD | код или правка MD | ⏸ |

## Блок 2 — Прогон и верификация

| # | Задача | Кто | Статус |
|---|---|---|---|
| 8 | Повторный пре-флайт всех 4 источников (контракт данных подтверждён) | код | ⬜ |
| 9 | Полный E2E-прогон: Upwork + LinkedIn + RemoteOK + WWR → dedup → фильтры → Match → отчёт | код (фон) | ⬜ |
| 10 | Ретрай pending-очереди (59 записей из прогона B) после #4/#7: `filtering.cli retry` | код | ⬜ |
| 11 | Верификация Match/Bonsai на реальных Pass-вакансиях (в прогоне B — 0 вызовов) | код | ⬜ |

## Блок 3 — Автоматизация (план проекта)

| # | Задача | Кто | Статус |
|---|---|---|---|
| 12 | Cron 30 min: поиск → dedup → фильтрация → отчёт → уведомление | код + план | ⬜ |
| 13 | Telegram-уведомления: настройка отправки (вместо Apple Reminders) | код + план | ⬜ |
| 14 | proposals.py + Bonsai (этап 4 §6): вспомогательная обработка откликов | код + план | ⬜ |
| 15 | Юнит-тесты для shared-browser (пробел покрытия) | код | ⬜ |

## Решения, ожидающие пользователя

- **B1 / B2 / B3** — стратегия work_type для LinkedIn (нужно для #6):
  B1 — поиск с `work_type=remote` на уровне запроса; B2 — два поиска (remote + Belarus без WT); B3 — строго Unknown → Pending.
- **WWR** — исследовать RSS (код) или правка `Config/Filters/WE_WORK_REMOTELY.md` пользователем (нужно для #7).

## Хроника

- 2026-12-12: список составлен по итогам аудита и пре-флайта E2E (прогон B: RemoteOK+WWR, 0 pass; Upwork/LinkedIn — блокеры D1/D5/D6/D7).
- 2026-12-12: #1 (D7) — код исправлен (`domcontentloaded` + wait_for_selector); live-проверка заблокирована: сессия Upwork не залогинена (sign-in маркер на best-matches) — ждёт логина пользователя в Opera. Поиск Upwork транзиторно пустит (Cloudflare).
- 2026-12-12: #3 (D6) — `parse_budget` в upwork-поиске + `budget_type` в hard-фильтре; 7 тестов ✅.
- 2026-12-12: #4 (D2a) — ISO 8601 в `parse_relative_days`; 7 тестов ✅ (чинит RemoteOK-дат из прогона B).
- 2026-12-12: #1 (D7) — live-верификация после логина Upwork: get_job_details 6с, без ошибок ✅.
- 2026-12-12: #2 (D5) — разметка исследована (data-test: payment-verification-status, client-country, client-spendings, proposals-tier); парсер отдаёт client{payment_verified, location, hire_history} + proposals_tier; hard-фильтр поддерживает tier-диапазоны; 13 тестов ✅; live-верификация ✅.