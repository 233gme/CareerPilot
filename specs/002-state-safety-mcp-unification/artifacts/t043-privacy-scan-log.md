# T043 — Лог финального privacy-скана (read-only, 2026-12-17)

СТАТУС: **ВЫПОЛНЕН** — все acceptance criteria подтверждены; найдены 3 предсуществующих
замечания (не регрессии T046/T042), фиксаций кода не требовалось. T043 отмечена `[X]`.

## Область и методы
- Git-tracked дерево (133 файла): `git grep -I` по категориям (секреты/токены/ключи, абсолютные
  локальные пути, персональные данные, CV-имена, хэндл бота), `git ls-files`, `git log -S` (история).
- Рабочее дерево: grep по исходникам/тестам/скриптам (небезопасное логирование, runtime-ссылки на
  legacy), запуск privacy-гейта opt-in (`CAREERPILOT_PRIVACY_GATE=1 pytest scripts/test_privacy_scan.py`)
  и `scripts/check_privacy.sh`.
- Untracked-артефакты specs/002: grep на vault-пути (предупреждение на будущее, не git-контент).
- Production state/dataless iCloud-файлы НЕ читались и не гидратировались; production MCP/cron/
  Hermes config не менялись; fetch/scoring/report не выполнялись; `_archive` не тронут.

## Проверенные категории и результаты
| Категория | Метод | Результат |
|---|---|---|
| Секреты/токены/ключи в коде/конфигурации/тестах | git grep (api_key/secret/password/token/Bearer/ghp_/sk-/AKIA/PRIVATE KEY) | Чисто: только ИМЕНА env-переменных (`CAREERPILOT_TG_BOT_TOKEN`) и документация; значений нет |
| Персональные данные / CV-имена / хэндл в текущем дереве | git grep ([REDACTED]/vadim.brk/fullstack_*/frontend_*/no_stig_hermes) | Пусто |
| Абсолютные локальные пути в tracked-файлах | git grep `/Users/` | Пусто |
| Содержимое state-файлов/Obsidian в логах/отчётах/артефактах | grep artifacts + проверка tracked-состава | В git-контенте пусто; см. замечание M1 |
| Небезопасное логирование headers/cookies/credentials | grep print/logging в коде | Чисто (см. false positives) |
| Runtime-ссылки на удалённые legacy MCP | grep imports в packages/*/src | Пусто |
| .gitignore и состав tracked-файлов | cat .gitignore + git ls-files | Корректно для текущего дерева; см. замечание L1 |
| Privacy-гейт и checker | opt-in pytest + check_privacy.sh | 4 passed; checker rc 0 (phone/handle/token matches=0) |
| Новые privacy-регрессии после T046/T042 | сравнение сканов | Нет |

## Найденные замечания (предсуществующие, не регрессии)
- **H1 (история Git)**: имена CV-файлов (`fullstack_ru/en`, `frontend_ru/en`) присутствуют в истории
  (внесены initial-коммитом `58c340f`, удалены из дерева коммитом `209fd18`); в текущем дереве и в
  более поздних коммитах отсутствуют; хэндл бота в истории отсутствует. Переписывание истории —
  отдельное разрешение пользователя (по правилу проекта); в scope T043 не выполнялось. Риск: средний
  (публичный remote содержит историю с initial-коммитом).
- **L1 (.gitignore)**: отсутствуют записи для будущих каталогов `config/ database/ filters/ profile/`
  целевой структуры миграции; в текущем репозитории этих каталогов нет и tracked-файлов state нет —
  регрессии нет; добавить записи при выполнении миграции.
- **M1 (untracked-артефакты)**: в untracked-артефактах specs/002 (напр. t039-smoke-log) встречаются
  локальные vault-пути; в git не попадают; при будущем коммите specs/002 требуется повторный
  privacy-гейт и решение о маскировке путей.

## False positives
- `adapter-upwork/browser/auth.py:60,87,126,128` — print-уведомления о сессии/профиле (локальный путь
  профиля в stdout пользователя); не печатают cookies/headers/credentials — не утечка.
- Упоминания `CAREERPILOT_TG_BOT_TOKEN` в коде/доке — имена переменных окружения, не значения.

## Непроверенные области / ограничения
- Внешние системы/устройства и remote-история за пределами локального clone (force-push-история не
  анализировалась); dataless iCloud state (не читались по ограничению); переписывание истории не
  выполнялось ( H1 требует отдельного разрешения).

## Итог по acceptance criteria
- `scripts/test_privacy_scan.py` opt-in работает, rc 0 — **подтверждено** (4 passed при
  CAREERPILOT_PRIVACY_GATE=1).
- Checker rc 0 — **подтверждено** (`check_privacy.sh`).
- Новых персональных данных в git нет — **подтверждено** (сканы текущего дерева и отсутствие новых
  совпадений после T046/T042).
- Read-only режим: файлы проекта не изменялись; единственный записанный файл — этот лог и статус
  T043 в tasks.md.