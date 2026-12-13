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
| 5 | **D1** — LinkedIn-парсер: обёртка `base-search-card` + URL из `base-card__full-link` + селекторы location/time | код | ✅ live: 5 вакансий с title/company/location/country/time/url |
| 6 | **D2b** — маппинг полей LinkedIn-фильтра + стратегия work_type | решение B1/B2/B3 | ✅ маппинг в D1; формат отсутствует → Unknown→Pending; правило employment type НЕ вводится (решение 2026-12-12) |
| 7 | **D4** — WWR location пуст: исследование RSS на region; если нет — правка MD | код или правка MD | ✅ region есть в RSS → парсер берёт его (+RFC822 pubDate); правка MD не нужна |
| 12 | **CF-guard** — единый алгоритм для всех платформ: Telegram-уведомление + 2 ретрая ≤5 мин + идти дальше | код | ✅ пакет notify + shared_browser.cloudflare + обёртки на всех тулах; 8 тестов |
| 13 | **§6.4** — proposals.py + Bonsai: вспомогательная обработка (classify_client_messages + валидация + деградация) | код | ✅ живой тест: 4 категории верно, 80 с; 8 unit-тестов; IDEA.md этап 4 → ✅ |

## Блок 2 — Прогон и верификация

| # | Задача | Кто | Статус |
|---|---|---|---|
| 8 | Повторный пре-флайт всех 4 источников (контракт данных подтверждён) | код | ✅ LinkedIn/WWR/RemoteOK контракт ок; Upwork транзиторно soft-block (пустой листинг), CF-guard ловит детектируемые чалленджи |
| 9 | Полный E2E-прогон: Upwork + LinkedIn + RemoteOK + WWR → dedup → фильтры → Match → отчёт | код (фон) | ✅ scripts/run_e2e.py; прогон 16-40: отчёт записан, статусы корректны (LI pending=format unknown, RO skip=US Only, WWR 0 new=dedup) |
| 10 | Ретрай pending-очереди (59 записей из прогона B) после #4/#7: `filtering.cli retry` | код | ✅ retry выполнен; stale-записи (сохранены до D4, location пуст в самих записях) остаются pending — нужен ре-фетч; чистка очереди — решение пользователя |
| 11 | Верификация Match/Bonsai на реальных Pass-вакансиях (в прогоне B — 0 вызовов) | код | ✅ Bonsai Match на живых WWR: match% 23.8/5.0 → Skip; 1 match-unknown → Pending (retry). LM Studio перезапущен, Bonsai перезагружен (краш при первом инференсе лечится reload) |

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
- 2026-12-12: #5 (D1) — парсер LinkedIn переведён на guest-API разметку (div.base-search-card, a.base-card__full-link, slug-id в URL, span.job-search-card__location, time.job-search-card__listdate); добавлены поля country/time в контракт; 6 тестов ✅; live ✅.
- 2026-12-12: проверка B1 — гостевой API LinkedIn игнорирует фасеты f_WT и f_JT (наборы совпадают с nofacet; работают только keywords/f_TPR); карточки не содержат work format / employment type; правила Full-time/Contract в LINKEDIN.md/MATCH_FILTER.md НЕТ — premise B1 подтвердилась ошибочной, требуется новое решение по work format (см. вопрос пользователю).
- 2026-12-12: #6 (D2b) — решение пользователя: отсутствующий work format → Unknown → Pending (правка linkedin.py + тест); правило employment type НЕ вводится. 73 passed.
- 2026-12-12: #7 (D4) — в RSS WWR есть <region> («Anywhere in the World»): _parse_wwr берёт его в location (фолбэк — description); pubDate RFC822 добавлен в parse_relative_days; 6 тестов ✅; live-фид отдаёт region. Блок 1 закрыт полностью.
- 2026-12-12: #12 (CF-guard) — правило пользователя: при Cloudflare-верификации (любая платформа) → Telegram-уведомление → 2 ретрая в пределах 5 мин → идти дальше. Пакет notify (env CAREERPILOT_TG_*), shared_browser.cloudflare.with_cloudflare_retry, обёртки на search/details/list_links (upwork), search/paginated/details (linkedin), fetch (remoteok/wwr). 8 тестов guard + 3 notify. Правило в SKILLS.md §10.
- 2026-12-13: #8/#9/#10 (Блок 2) — пре-флайт подтвердил контракты LinkedIn/WWR/RemoteOK; Upwork транзиторно пуст (soft-block/CF). scripts/run_e2e.py создан и прогнан end-to-end (отчёт Jobs/2026-12-13/16-40.md, 0 pass; статусы корректны; dedup отсёк повторные WWR). filtering.cli retry прогнан: 59 stale-записей (до D4) остаются pending — ре-фетч не выполнен из них, чистка на решение пользователя. RU-заголовки CF добавлены в CLOUDFLARE_TITLES (коммит ранее).
- 2026-12-13: #11 — Match/Bonsai верифицирован на живых WWR-вакансиях (hard pass → Bonsai → match% 23.8/5.0 → Skip; 1 pending match-unknown). WWR-парсер теперь отдаёт description (HTML→текст, ≤2000 симв.) — Match перестал быть «голым»; bs4/lxml добавлены в runtime-зависимости upwork-mcp. Блок 2 закрыт.
- 2026-12-13: #13 (§6.4) — classify_client_messages в proposals.py: Bonsai chat_json + валидация контракта (enum категорий, длина, bool) + деградация в unclassified при недоступности/мусоре; lmstudio в зависимостях upwork-mcp; 8 unit-тестов + живой тест (4 сообщения, 80 с, категории и reply_needed верны). Живой тест Bonsai-клиента по схеме прогрева (вызов → 3 мин → 3 запроса 27–51 с) пройден ранее.