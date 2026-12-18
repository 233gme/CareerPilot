# T045 — Final safety fix log (2026-12-17)

СТАТУС: **РЕАЛИЗОВАНО И ПРОВЕРЕНО**; T045 НЕ закрывается (по указанию пользователя).

## 1. Парсер argv (`scripts/proc_check.py`)
- Исследован реальный layout KERN_PROCARGS2 на живом процессе (dump байтов):
  `int32 argc` → NUL-terminated exe path → padding NUL-ы → ровно `argc` строк
  argv (argv[0] == exe path) → envp.
- Новая чистая функция `parse_procargs2(data)`: читает argc (sanity 1..4096),
  exe path, пропускает padding NUL-ы СРАЗУ ПОСЛЕ exe-пути, извлекает ровно argc
  строк; **пустые аргументы внутри argv сохраняются**; фильтрация пустых
  элементов (`split(b"\0") if f`) УДАЛЕНА; траекция/обрезка/недопустимый argc →
  `ValueError` → `argv_of`/`main` → rc 1 (fail-safe).
- `check_mcp`: argv == `[<argv0>, -m, careerpilot_mcp.server, --http, --port, PORT]`
  element-wise (длина и хвост), плюс pid слушает порт. Процесс с пустым аргументом
  (даже при совпадении остальных аргументов) идентификацию НЕ проходит.

## 2. TOCTOU при остановке (исследование)
- Проверены оба пути: `careerpilot.sh cmd_stop` и `lifecycle/opera.sh down`.
- На macOS НЕТ системного механизма атомарного «kill по проверенной идентичности»
  (нет pidfd; sysctl KERN_PROCARGS2 — read-only snapshot). Атомарная связка
  «проверка + сигнал» недоступна.
- Реализовано максимум возможного: идентичность (argv element-wise + слушание
  порта; для Opera — record pid/lstart/port/listen/argv-токен) проверяется
  НЕПОСРЕДСТВЕННО ПЕРЕД отправкой сигнала в том же цикле (порядок зафиксирован
  тестом `test_stop_rechecks_identity_before_kill`).
- **Остаточный риск (явно фиксируется)**: между проверкой и `kill` существует
  микроокно, в котором pid теоретически может быть переиспользован; повторная
  проверка НЕ устраняет гонку полностью, а только сужает окно. Полной защиты от
  TOCTOU не заявляется; архитектурные механизмы сверх этого не добавлялись.

## 3. Атомарность Opera ownership record (`scripts/ensure_opera.py`)
- `_record_instance`: запись во временный файл в том же каталоге (`mkstemp`,
  prefix `.careerpilot-opera-instance.`) → write → `fsync` → `chmod 0600` →
  `os.replace` (атомарная замена; частичное/повреждённое состояние недостижимо);
  при любой ошибке временный файл удаляется (`except BaseException: unlink; raise`).
- Параллельные запуски: в record фиксируется **фактический владелец CDP-порта**
  (`_cdp_owner_pid`, lsof), а не обязательно pid нашего Popen — concurrent
  перезапуски не затирают актуальный ownership чужим/мертвым pid; `os.replace`
  делает замену атомарной (проверено 4 потоками × 5 записей: файл всегда валиден,
  temp-файлов не остаётся).

## 4. Тесты (+10 к suite, всего 40 в файле)
- `parse_procargs2`: пустой аргумент в середине и в первой позиции argv (сохраняются);
  truncation → ValueError; argc=0 / argc без строк → ValueError.
- `argv_of` на живом процессе с пустым аргументом — пустой элемент присутствует.
- `check_mcp` (monkeypatch argv/listens): пустой хвостовой/средний аргумент → rc 1;
  канонический argv → rc 0.
- Атомарная запись record: существование, mode 0600, очистка temp; ошибка replace →
  temp удалён, record не создан; параллельные записи (4 потока) → валидный файл.
- Повторная проверка перед kill (порядок в коде обоих скриптов).
- Отказ при неподтверждённой идентичности — существующие тесты (wrong module,
  spaces, wrong order, record mismatch, PID reuse).
- Все тесты изолированы от production (tmp-порты 8945–8956, fake hermes в PATH,
  isolated record paths).

## 5. Результаты
- Targeted `scripts/test_careerpilot_sh.py`: **40 passed**.
- Regression: **316 passed, 10 skipped, 0 failed**.
- Privacy: opt-in гейт **4 passed**; `check_privacy.sh` **rc 0**.
- Production до/после: MCP :8933 LISTEN (PID 42599) не тронут; Opera running;
  cron `[paused]` (внешнее наблюдение, состояние не менялось); Hermes config не
  менялся; fetch/scoring/report не выполнялись; тестовые порты свободны.

## 6. Остаточные риски (явный перечень)
1. TOCTOU check→kill: микроокно переиспользования pid (см. §2); не устраняемо на
   macOS без атомарного kill-by-identity.
2. Неоднозначность «padding vs пустой argv[0]»: если argv[0] процесса действительно
   пуст, парсер трактует его как padding → ошибка разбора → идентификация отклоняет
   процесс (fail-safe в безопасную сторону).
3. Record пишется только при фактическом перезапуске Opera через `ensure_opera.py`;
   CDP, поднятый заранее/пользователем, record не имеет → `down` отказывает.
   Таймаут-ветка `restart_opera` record не пишет.
4. Параллельные `restart_opera` могут по-прежнему гоняться на уровне процессов Opera
   (предсуществующее поведение); record при этом всегда указывает на фактического
   владельца CDP-порта на момент записи.
5. `proc_check.py` опирается на sysctl KERN_PROCARGS2 (macOS); на других ОС rc 1 →
   остановка отклоняется.

## 7. Блокирующая проблема Opera ownership — исправление (2026-12-17, раунд 2)

### Исследованная модель запуска Opera через subprocess.Popen
- `Popen([OPERA_BIN, "--remote-debugging-port=9222"], start_new_session=True)` возвращает
  pid непосредственно порождённого процесса Opera (браузерный процесс).
- Фактический listener CDP: в нормальном случае (нет запущенного экземпляра) browser-процесс
  сам связывает CDP-порт → listener pid == Popen pid. При уже запущенном экземпляре Opera
  (single-instance модель, в т.ч. пользовательская) повторный запуск делегируется существующему
  экземпляру и завершается; CDP-порт обслуживает СУЩЕСТВУЮЩИЙ процесс → Popen pid != listener pid.
- Параллельные запуски: второй запуск делегируется/гонится с первым; listener остаётся у
  фактического владельца порта.

### Дефект и исправление
- Дефект: `_cdp_owner_pid()` брал первый pid из `lsof -ti tcp:PORT` и записывал его как
  владельца — чужой (пользовательский) Opera мог быть записан как «наш» → `down` мог остановить
  пользовательский экземпляр.
- Исправление: ownership доказывается только связкой
  `единственный listener CDP-порта == pid, вернувшийся из нашего Popen` + argv этого процесса
  == `OPERA_BIN` с токеном `--remote-debugging-port=<port>` (`_process_looks_like_cdp_opera`).
  `_cdp_owner_pid()` удалена; новые `_cdp_listener_pids()` (все pid порта) и проверка argv.
  Если связка не выполняется (чужой listener, несколько listeners, процесс не Opera-бинарь,
  Popen pid != listener) — record НЕ создаётся (печать «ownership not proven»), `down` остановку
  запрещает (отказ по отсутствию record). lsof/порт/argv/pid по отдельности доказательством не
  являются; произвольный pid из lsof в record не записывается.
- Атомарная запись (mkstemp + fsync + 0600 + os.replace + cleanup), защита от PID reuse (lstart)
  и fail-safe сохранены без изменений.

### Тесты (+6, всего 46 в файле)
- `test_record_written_when_ownership_linked` — связка доказана → record создан.
- `test_record_not_written_foreign_listener` — пользовательский Opera уже слушает CDP → чужой
  экземпляр не присваивается, record нет.
- `test_record_not_written_multiple_listeners` — несколько pid порта → record нет.
- `test_record_not_written_process_not_opera` — argv не Opera-бинарь с флагом → record нет.
- `test_record_parallel_launches_only_true_owner` — параллельные запуски: record только у
  фактического owner.
- `test_down_forbidden_when_ownership_unproven` — ownership не доказан → `down` отказывает.
- Существующие: подтверждённый экземпляр останавливается штатно; отказ без record; PID reuse;
  atomicity/perms/cleanup/parallel-запись record.

### Результаты раунда
- Targeted: **46 passed**; regression: **322 passed, 10 skipped, 0 failed**; privacy rc 0.
- Production до/после не изменён (MCP :8933 LISTEN PID 42599; Opera running; cron `[paused]`
  — внешнее наблюдение); актуальный diff: `artifacts/t045-final-audit-diff.patch` (1048 строк).

### Остаточные риски (дополнение)
- Делегирование single-instance означает: если CDP уже занят чужим экземпляром, CareerPilot не
  получает собственный CDP-экземпляр и ownership record не пишется (поведение fail-safe by
  design;  фактический CDP при этом остаётся у чужого экземпляра — вне scope этого раунда).
- Проверка argv (`argv[0] == OPERA_BIN`) опирается на способ запуска CareerPilot; запуск Opera
  из другого пути (не OPERA_BIN) с тем же портом record не получит (отказ, безопасно).

## 8. Проверка исполняемого файла и staleness (раунд 3)

### Свойства, подтверждённые реализацией
- **Стаleness при создании**: `_record_instance` проверяет связку
  (единственный listener == Popen pid) и exe+CDP-флаг НЕПОСРЕДСТВЕННО перед
  атомарной записью; окно «проверка → os.replace» минимально и зафиксировано как
  остаточный риск.
- **Завершение процесса / переход порта после создания**: `lifecycle/opera.sh down`
  перед kill заново подтверждает всю цепочку: record существует → pid жив
  (`kill -0`) → `lstart` процесса == record (защита от PID reuse) → pid слушает
  CDP-порт → argv содержит CDP-флаг. Порт, перешедший к другому экземпляру,
  означает mismatch по listen/lstart → отказ (тест
  `test_down_refuses_when_port_moved_after_record`).
- **exe-проверка (не argv[0])**: эмпирически установлено, что на macOS
  `ps -o comm=` отдаёт argv[0] (подделываем через `exec -a`/execv) — comm НЕ
  используется. Реальный исполняемый файл берётся из kernel-поля exe пути
  KERN_PROCARGS2 (первая NUL-строка буфера) через `proc_check.py exe PID`.
  `_process_looks_like_cdp_opera` сравнивает его с `OPERA_BIN` и дополнительно
  проверяет CDP-флаг в командной строке. Процесс с подделанным argv[0] отклоняется
  (тесты `test_looks_like_cdp_opera_checks_executable_not_argv0`,
  `test_record_not_written_for_spoofed_argv0`).
- `parse_procargs2` возвращает `(exe, args)`; exe-поле отдельно проверено тестом
  `test_parse_procargs2_exe_is_kernel_path_not_argv0`; режим `exe` проверен на
  живом процессе (`test_proc_check_exe_mode_real_process`).

### Тесты (+5, всего 51 в файле)
exe-is-kernel-path; exe-mode real process; spoof argv[0] → False; spoof listener →
record не создан; port moved после record → down отказывает (чужой слушатель жив).

### Результаты раунда
- Targeted: **51 passed**; regression: **327 passed, 10 skipped, 0 failed**;
  privacy: гейт **4 passed**, checker **rc 0**.
- Production до/после не изменён (MCP :8933 LISTEN PID 42599; cron `[paused]` —
  внешнее наблюдение); актуальный diff: `artifacts/t045-final-audit-diff.patch`
  (1151 строк).

### Остаточные риски (дополнение раунда 3)
- Окна «проверка → os.replace» (создание record) и «проверка → kill» (остановка)
  остаются микроокнами TOCTOU; на macOS нет атомарного kill-by-identity.
- Делегирование single-instance: чужой CDP-listener ⇒ record не создаётся (fail-safe).

## 9. Follow-up read-only аудита — минимальная доработка (раунд 4)

### Добавленные тесты (+3, всего 54 в файле)
1. `test_record_atomic_write_multiprocess` — 4 независимых subprocess одновременно
   вызывают `_record_instance` (изолированный record через CAREERPILOT_OPERA_RECORD);
   итоговый файл целостен, ровно одна запись `pid=`, temp-файлов нет.
2. `test_down_refuses_when_record_pid_alive_but_not_listening` — record указывает на
   живой процесс, не слушающий порт; порт слушает другой живой процесс → down отказывает
   («not listening»); оба процесса остаются живы (доказывает детект смены владельца).
3. `test_down_refuses_when_recipient_listens_without_cdp_flag` — record указывает на
   живой процесс, который слушает порт, но без CDP-флага → down отказывает
   («argv lacks»); процесс остаётся жив.

### Решение по усилению `argv[0] == exe` в `check_mcp` — НЕ внесено
Причина: усиление НЕ устраняет неоднозначность KERN_PROCARGS2 (пустой argv[0] vs
padding): при сдвиге разбора парсерский `args[0]` — это истинный `argv[1]`, который
нападающий контролирует и может выровнять с kernel-exe-путём; истинный пустой argv[0]
остаётся невидимым. При этом усиление добавило бы риск отказа остановке легитимных
запусков, где argv[0] != kernel-exe (симлинк/wrapper-конфигурации). Фактический запуск
через `uv run` проверен на production MCP (pid 42599): exe == argv[0] ==
`/@@@/@@@/@@@/CareerPilot/.venv/bin/python`, т.е. совместимость есть, но пользы
(закрытия ambiguity) усиление не даёт → текущая реализация оставлена без изменений.
Неоднозначность зафиксирована как остаточный риск (секция 8); для намеренной подмены
локальным процессом она не является каналом остановки чужих процессов (kill требует
pid из lsof порта + совпадения argv+listens; attacker-контроль env+argv теоретически
позволяет пройти проверку, но тогда процесс уже слушает наш порт и является
«легитимным» слушателем по смыслу проверки).

### Результаты раунда
- Targeted (3 новых): 3 passed; полный файл: **54 passed**.
- Regression: **330 passed, 10 skipped, 0 failed**.
- Privacy: гейт **4 passed**; checker **rc 0**.
- Diff раунда: только `scripts/test_careerpilot_sh.py` (+60 строк, 3 теста);
  production не затронут (MCP :8933 LISTEN PID 42599; Opera running; cron `[paused]` —
  внешнее наблюдение).

## 10. Финальное исправление process ownership (раунд 5, 4 дефекта аудита)

### Дефект 1 — глобальное завершение Opera в ensure_opera.py
- Причина: `restart_opera` вызывал `osascript ... quit`, а при неудаче `pkill -x Opera`
  — глобальное завершение всех процессов Opera, включая пользовательские экземпляры.
- Решение: `restart_opera` переписан: сначала проверка CDP (`cdp_alive`); если CDP жив —
  возврат без запуска и без воздействия; если мёртв — запуск СОБСТВЕННОГО экземпляра
  через `Popen` без quit/pkill/osascript; ownership record создаётся только при доказуемой
  связке (`_record_instance`); чужой CDP-listener не присваивается. Хелпер `_opera_running`
  (pgrep) удалён как неиспользуемый. Тесты: `test_ensure_opera_no_global_kill` (источник
  без pkill/osascript/pgrep), `test_restart_opera_no_launch_when_cdp_alive`,
  `test_restart_opera_dead_cdp_launches_own_without_record`.

### Дефект 2 — проверка TCP LISTEN
- Причина: `lsof -ti tcp:<port>` включает исходящие/установленные соединения (ESTABLISHED),
  не гарантирует состояние LISTEN.
- Решение: во всех местах владения портом применён `lsof -nP -t -iTCP:<port> -sTCP:LISTEN`:
  `proc_check.listens` (fail-safe False при rc не 0/1), `ensure_opera._cdp_listener_pids`,
  `opera.sh down` (шаг LISTEN), `careerpilot.sh cmd_stop` (список pid для проверки).
  Тест: `test_listens_ignores_established_connection` (ESTABLISHED-клиент не владелец).

### Дефект 3 — повторная проверка executable Opera перед kill
- Причина: цепочка `opera.sh down` не подтверждала kernel executable path процесса.
- Решение: добавлен шаг 5 (между LISTEN и argv-флагом): `proc_check.py exe <pid>` ==
  `OPERA_BIN`; при несоответствии — отказ без kill и без удаления record. `OPERA_BIN`
  переопределяем только через `CAREERPILOT_OPERA_BIN` для изолированных тестов
  (production default не меняется). Тесты: `test_down_refuses_wrong_exe_with_flag_and_listen`
  (PID+флаг+LISTEN верны, executable чужой → отказ, процесс жив), существующие сценарии
  PID reuse/смены владельца/отсутствия record продолжаются проходить.

### Дефект 4 — усиление идентификации MCP
- Причина: совпадения argv недостаточно для строгой идентичности.
- Решение: `check_mcp` дополнительно требует kernel executable path == Python executable
  фактической конфигурации запуска (`sys.executable` процесса proc_check под `uv run` —
  тот же интерпретатор, что и у MCP-запуска `uv run python -m ...`; проверено на production:
  exe == argv[0] == `.venv/bin/python`). argv[0] НЕ используется как признак exe.
  Тесты: `test_check_mcp_wrong_exe_rejected` (поддельный argv + чужой exe → rc 1),
  обновлён `test_check_mcp_rejects_empty_arg` (exe_of патчится).

### Результаты раунда
- Targeted: **60 passed** (+6 новых тестов); regression: **336 passed, 10 skipped, 0 failed**;
  privacy: гейт **4 passed**, checker **rc 0**; `bash -n` и `py_compile` — OK.
- Изменённые файлы: `scripts/proc_check.py`, `scripts/ensure_opera.py`,
  `scripts/lifecycle/opera.sh`, `scripts/careerpilot.sh`, `scripts/test_careerpilot_sh.py`.
- Актуальный diff: `artifacts/t045-final-audit-diff.patch` (1501 строк).
- Production не затронут: MCP :8933 LISTEN (PID 42599), Opera running, cron `[paused]` —
  внешнее наблюдение; fetch/scoring/report не выполнялись.

### Остаточные TOCTOU-риски (macOS)
- Окна check→kill и check→record-write: атомарного kill-by-identity на macOS нет
  (нет pidfd; sysctl — point-in-time); повторная проверка непосредственно перед сигналом
  минимизирует, но не устраняет гонку.
- Неоднозначность padding/пустой argv[0] в KERN_PROCARGS2 остаётся (зафиксирована в §9).
- Делегирование single-instance Opera: чужой CDP-listener не присваивается (record не
  создаётся), остановка неизвестного экземпляра запрещена.

## 11. Раунд 6: регрессионный тест смены executable после создания record

### Требование
Покрыть сценарий: record создан, когда kernel exe процесса совпадал с OPERA_BIN;
затем exe-совпадение нарушено (PID, lstart, LISTEN, CDP-аргумент прежние) →
`opera.sh down` отказывает с НЕНУЛЕВЫМ rc, процесс и record не затрагиваются.

### Изменения
- `scripts/lifecycle/opera.sh`: все шесть веток отказа при наличии record
  (pid/port mismatch, pid not alive, lstart mismatch, not LISTENING, exe mismatch,
  argv lacks) переведены с `exit 0` на `exit 1` — отказ становится наблюдаемым
  ненулевым кодом возврата; ветка «record отсутствует» остаётся idempotent
  (`exit 0`, останавливать нечего). Record при отказе не удаляется (как и ранее).
- `scripts/test_careerpilot_sh.py`:
  - новый тест `test_down_refuses_when_executable_changed_after_record`:
    предусловие `PROC_CHECK.exe_of(pid) == sys.executable` (на момент создания
    record exe совпадал с ожидаемым путём); затем controlled-подмена ожидаемого
    exe-пути (`CAREERPILOT_OPERA_BIN` = реальный путь Opera ≠ python процесса);
    проверки end-to-end через реальный `opera.sh down`: rc != 0, сообщение
    отказа на exe-шаге («executable» + «refusing to stop»), отсутствие сообщений
    более ранних шагов (отказ именно на exe-проверке, LISTEN/lstart пройдены),
    процесс жив (`poll() is None`), record не удалён.
  - обновлены 7 существующих утверждений rc: отказ при наличии record теперь
    `returncode == 1` (pid mismatch, PID reuse, port mismatch, wrong exe,
    port moved, not listening, argv lacks). Утверждения rc == 0 сохранены только
    для ветки «record отсутствует» (idempotent no-op).

### Почему тест не ложноположительный
- Отказ проверяется через реальной вызов `opera.sh down` (поведение, а не
  отдельная функция): rc, сообщение, отсутствие более ранних сообщений отказа,
  живость процесса и целостность record.
- Предусловие exe-совпадения фиксируется ДО создания record, поэтому сценарий
  действительно «смена после создания», а не «всегда несовпадало».
- Реальная смена kernel executable живого процесса недостижима изолированно
  (нужен запись в чужой адрес space / рестарт процесса), поэтому подменяется
  ОЖИДАЕМОЕ значение exe-пути — это controlled-подмена результата проверки,
  как разрешено заданием; сам путь проверки (KERN_PROCARGS2 exe) не подменяется.

### Результаты раунда
- Новый тест отдельно: **1 passed**; targeted: **61 passed**;
  regression: **337 passed, 10 skipped, 0 failed**; privacy: гейт **4 passed**,
  checker **rc 0**; `bash -n` и `py_compile` — OK.
- Production не затронут: MCP :8933 LISTEN (PID 42599), Opera running,
  cron `[paused]`; fetch/scoring/report не выполнялись; commit/push/reset/stash нет.
- Актуальный diff: `artifacts/t045-final-audit-diff.patch` =
  `t045-final-audit-diff-round6.patch` (1533 строки,
  sha256 00da42d80b55a96078b62d0efb29dde8a296cc884e60664d74892ddaf0534952).

## 12. Раунд 7: корректный regression test смены executable после создания record

### Дефект теста round 6 (по аудиту)
`test_down_refuses_when_executable_changed_after_record` в round 6 менял между
созданием record и `down` ОЖИДАЕМОЕ значение `CAREERPILOT_OPERA_BIN`, а не
определённый kernel executable; record создавался helper-ом `_write_record()`,
а не штатным `_record_instance()`. Сценарий «смена executable после создания
record» не моделировался.

### Исправление
- `scripts/proc_check.py`: изолированный тестовый backend exe-проверки —
  env `CAREERPILOT_PROC_CHECK_EXE_STATE` (state-файл). При заданной переменной
  `exe_of()` возвращает содержимое state-файла; в production переменная не
  задана → путь sysctl KERN_PROCARGS2 не изменяется. Подменяется ИСТОЧНИК
  exe-результата, а не решение `down`: `opera.sh` и `ensure_opera` вызывают
  `proc_check.py` как subprocess и наследуют env, controlled-значение доходит
  до реальной проверки внутри реального `down`.
- `scripts/ensure_opera.py`: `_record_instance(pid, port=9222)` — параметр
  port (production default не изменяется) позволяет создать record штатным
  механизмом на изолированном тестовом порту; record содержит `port=<port>`.
- `scripts/test_careerpilot_sh.py`: тест переписан в сценарий A → B → C:
  A: controlled backend отдаёт ожидаемый Opera executable; предусловия
  ownership проверены; record создан штатным `_record_instance(listener.pid,
  8953)`; содержимое record (pid/port/lstart) зафиксировано;
  B: state-файл переключён на другой путь для ТОГО ЖЕ PID; PID/lstart/LISTEN/
  CDP-аргумент и содержимое record проверены как неизменные; `OPERA_BIN` не
  переопределялся (assert до и после);
  C: настоящий `opera.sh down` → rc != 0, отказ именно на exe-шаге
  («executable» + «refusing to stop», отсутствие сообщений более ранних шагов
  и «stopped»), процесс жив, record сохранён байт-в-байт.

### Результаты раунда (фактические)
- Новый тест отдельно: 1 passed, rc 0.
- Opera ownership tests (-k "opera or record or down"): 27 passed, 34
  deselected, rc 0.
- Targeted `scripts/test_careerpilot_sh.py`: 61 passed, rc 0.
- Полный regression: 337 passed, 10 skipped, 0 failed, rc 0.
- Privacy gate: 4 passed, rc 0; checker rc 0.
- `bash -n scripts/lifecycle/opera.sh`: rc 0 (shell-файлы раунда не менялись);
  `py_compile` proc_check/ensure_opera/test: rc 0.
- Production до/после (read-only): MCP :8933 LISTEN PID 42599, Opera running,
  cron `90a786702564` [paused] — без изменений.
- commit/push/reset/stash не выполнялись; T044 не выполнялся; T045 открыта.

## 13. Раунд 8: изоляция тестового exe-backend (устранение production-риска round 7)

### Production-риск round 7
`CAREERPILOT_PROC_CHECK_EXE_STATE` в `proc_check.exe_of()` позволял подменить
kernel executable простым наличием переменной окружения — любая производственная
команда с такой переменной получала поддельную identity.

### Решение (env-backend удалён)
- `scripts/proc_check.py`: env-backend полностью удалён; `exe_of()` всегда читает
  kernel executable из sysctl KERN_PROCARGS2. Fail-closed для настоящих проверок
  сохранён (ошибка sysctl/парсинга → rc 1 → отказ остановок).
- Тест round 8 использует два изолированных controlled-источника, ни один из
  которых неактивируем production-запуском:
  1. фаза создания record (состояние A/B): controlled-подмена результата
     `proc_check exe` на границе `subprocess.run` внутри pytest-процесса
     (`_wrap_exe_lookup`); остальные команды делегируются реальному subprocess.run;
     `cell["exe"] = None` → rc 1 (fail-closed);
  2. фаза настоящего `opera.sh down` (состояние C): controlled executable-wrapper
     `uv` (`_fake_uv_wrapper`) в bin-каталоге теста, подключаемый только через
     PATH этого теста; перехватывает только `uv run python scripts/proc_check.py
     exe PID` и отдаёт содержимое state-файла; отсутствует/нечитаем файл → rc 1
     (fail-closed); остальные вызовы делегируются реальному uv.
  Проверки isolation: `test_exe_of_unset_env_uses_kernel_backend`,
  `test_exe_of_ignores_stray_state_env`, `test_fake_uv_wrapper_delegates_other_calls`,
  `test_fake_uv_wrapper_fail_closed_without_state`.
- Смысл теста round 7 сохранён: A (record штатным `_record_instance()` при
  подтверждённом ожидаемом executable) → B (controlled-источник переключён для
  того же PID; PID/lstart/LISTEN/CDP argv/OPERA_BIN/record не меняются) → C
  (настоящий `opera.sh down`: отказ именно на executable check, rc != 0, процесс
  жив, record неизменен).

### Результаты раунда (фактические)
- Round 8 test отдельно: 1 passed, rc 0.
- `scripts/test_careerpilot_sh.py`: 65 passed, rc 0.
- Полный regression: 341 passed, 10 skipped, 0 failed, rc 0.
- Privacy gate: 4 passed, rc 0; `check_privacy.sh`: rc 0.
- `bash -n scripts/lifecycle/opera.sh`: rc 0 (shell раунда не менялся);
  `py_compile` proc_check/test: rc 0.
- Isolation tests (-k "exe_of or fake_uv"): 4 passed, rc 0.
- Production (read-only до/после): MCP :8933 LISTEN PID 42599, Opera running,
  cron `90a786702564` [paused] — без изменений.
- Delta round 8: 214 строки, sha256 1d7ccf20c7680bc6518b697bf63d73591a94671b123c96ca06ef3835074cb2ae
  (проверен применением на состоянии round 7 → байт-в-байт текущие файлы).
- Cumulative bundle round 8: 1655 строк, sha256 e22cd7f1860f71a566c6304d0f55a50f923130f1e6fed84ff4e1e83d48d5ed5c.
- commit/push/reset/stash не выполнялись; T044 не выполнялся; T045 открыта.

### Остаточные риски
- Controlled-подмены действуют только внутри pytest-процесса/тестового PATH;
  производственные subprocess их не наследуют (env/PATH не экспортируются).
- Окна check→kill и check→record-write (TOCTOU на macOS) остаются как зафиксировано
  ранее; атомарного kill-by-identity нет.
- Fake-uv wrapper доверяет содержимому state-файла как значению exe; в production
  этот механизм не активен (wrapper существует только в tmp-каталоге теста).
