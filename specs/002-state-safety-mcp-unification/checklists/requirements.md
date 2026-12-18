# Specification Quality Checklist: State Safety and MCP Unification

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-16
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- Items marked incomplete require spec updates before `/speckit-clarify` or `/speckit-plan`.
- Итерация 5 (2026-12-16): Q3 закрыт решением пользователя (вариант B — безопасная замена старых MCP единым CareerPilot MCP): FR-011 финализирован (маркер удалён; паритет через единый MCP после переключения; миграционное окно — старая поверхность недоступна); FR-012 изложен как порядок из 8 обязательных условий миграции (инвентаризация; проверка совместимости с Hermes; проверенный откат; остановка старых MCP и гейт одновременности; приостановка cron; переключение после проверок; откат при провале; конфигурация Hermes — только с отдельным одобрением); FR-008 дополнен распределением ответственности (MCP Server — интерфейс; общая логика и хранилища — CareerPilot/Core/Shared Store Layer); добавлены сценарии US3-3 и US3-4; SC-008 расширен и добавлен SC-010 (полнота инвентаризации, 0 неинвентаризированных точек записи); Edge Cases и Assumptions и Status согласованы. [NEEDS CLARIFICATION] маркеров не осталось. Противоречий в рамках принятого решения Q3 не обнаружено; Trade-off варианта B (недоступность старой поверхности в миграционное окно) зафиксирован в Edge Cases как принятое решение, не разрешался самостоятельно.
- Итерация 4 (2026-12-16): противоречие Q2 по hard-skip-карантину разрешено решением пользователя — FR-005 дополнен требованием подтверждённой записи аудиторного события (URL + причины hard-skip) в существующий журнал перед удалением, запрет отдельного хранилища/копии журнала, краш-безопасность без дублей; добавлен FR-013 (техническое требование идемпотентной per-run записи: фактический ResolvedStore.add() её не обеспечивает — проверено по коду: дедуп по последнему событию status/match_percent, reason/run_dir в событие не входят); добавлены сценарии US2-7/8/9; SC-009 расширен (ровно одно событие на прогон, 0 удалений без подтверждённой записи); открытое противоречие удалено из Edge Cases; Assumptions и Status согласованы. Остался один [NEEDS CLARIFICATION] маркер (FR-011 стратегия миграции MCP).
- Итерация 3 (2026-12-16): Q2 закрыт решением пользователя — FR-005 финализирован (карантин 7 суток по timestamp имени; проверка при каждом цикле report под global lock; авто-удаление только после всех pre-delete-проверок; seen — не доказательство сохранности; аудиторное событие удаления; при провале — сохранение и перепроверка, без ручного разбора/эскалации); добавлены сценарии US2-5 и US2-6, SC-009; SC-005 уточнён (ротация KEEP и карантинное авто-удаление — разные механизмы); FR-004 и Assumptions согласованы; Status обновлён. Остался один [NEEDS CLARIFICATION] маркер (FR-011 стратегия миграции MCP). Доклад пользователю: противоречие strict-прочтения проверки (c) для карантинных прогонов только с hard-skip кандидатами (нет записей в pending/journal; seen — не доказательство) — зафиксировано в Edge Cases, самостоятельно не разрешено.
- Итерация 2 (2026-12-16): Q1 закрыт решением пользователя — FR-004 финализирован (KEEP = 7 календарных
  суток по timestamp имени каталога; ротация при каждом цикле report в sweep/report-фазе под
  существующим global lock; удаление только маркированных прогонов старше KEEP; немаркированные и
  карантинные не удаляются; жизненный цикл карантинных — политика Q2); добавлен acceptance-сценарий 4
  в User Story 2 и обновлён SC-005; решение зафиксировано также в Assumptions. Осталось два
  [NEEDS CLARIFICATION] маркера (FR-005 политика карантинных прогонов; FR-011 стратегия миграции MCP).
  Остальные пункты проверок пройдены.
- Итерация 1 (2026-12-16): единственный непрошедший пункт — наличие трёх [NEEDS CLARIFICATION]
  маркеров (FR-004 KEEP/триггер ротации; FR-005 политика карантинных прогонов; FR-011 стратегия
  миграции/отказа от старых процессов и поверхности LinkedIn HTTP). Все три — решения пользователя
  (необратимые архитектурные/эксплуатационные выборы), в аудите намеренно не выбраны; вопросы
  заданы пользователю, спецификация будет обновлена после получения ответов. Остальные пункты
  проверок пройдены: FR формулированы как проверяемые исходы; SC измеримы и не содержат
  имплементационных деталей; инварианты аудита (блокировки, маркеры) зафиксированы как принятые
  ограничения в Assumptions, а не как способы реализации.