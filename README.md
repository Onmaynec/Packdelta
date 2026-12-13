<p align="center">
  <img src=".github/assets/wordmark.svg" alt="Packdelta" width="680">
</p>

<p align="center">
  <b>Проверяйте содержимое релиза до публикации.</b>
</p>

<p align="center">
  <a href="https://github.com/Onmaynec/packdelta/actions/workflows/ci.yml"><img src="https://github.com/Onmaynec/packdelta/actions/workflows/ci.yml/badge.svg" alt="Проверки CI"></a>
  <a href="https://github.com/Onmaynec/packdelta/releases/latest"><img src="https://img.shields.io/github/v/release/Onmaynec/packdelta" alt="Последний релиз"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Onmaynec/packdelta" alt="Лицензия"></a>
</p>

Packdelta проверяет готовую сборку, которую получит пользователь, а не исходный код. Сравнивайте версии, находите причины роста размера архива и обнаруживайте файлы, которые не должны попадать в релиз.

Утилита работает локально, не распаковывает архивы и не требует ничего, кроме Python.

<p align="center">
  <img src=".github/assets/demo.svg" alt="Сравнение двух релизных архивов с помощью Packdelta" width="840">
</p>

## Установка

Ветка подготовки 1.0 имеет версию `1.0.0.dev0`; примеры установки относятся к предыдущему релизу 0.9.0 после его публикации. [Приёмка 1.0](docs/production-readiness.md).

Версия 0.9.0 добавляет команды `manifest-diff` и `validate-policy`. Готовые пакеты доступны после публикации соответствующего тега в разделе релизов. [Контракт CLI и обновление](docs/cli-contract.md).

Скачайте переносимый файл `packdelta-0.9.0.pyz` из раздела [релизов](https://github.com/Onmaynec/packdelta/releases) и запустите:

```sh
python packdelta-0.9.0.pyz --help
```

Можно также установить готовый wheel-пакет:

```sh
python -m pip install packdelta-0.9.0-py3-none-any.whl
packdelta --version
```

Требуется Python 3.10 или новее. В Windows замените `python` на `py -3`, если Python не добавлен в PATH. Для установки из локальной копии репозитория выполните `python -m pip install .`.

## Использование

Просмотр содержимого архива:

```sh
packdelta inspect dist/app.zip
```

Сравнение старой версии с новой:

```sh
packdelta diff releases/app-v1.zip dist/app-v2.zip
```

Архивы и каталоги обрабатываются одинаково. Чтобы исключить из сравнения внешний каталог, имя которого содержит номер версии, удалите первый компонент пути в каждом архиве:

```sh
packdelta diff v1.tgz v2.tgz --strip-before 1 --strip-after 1
```

Изменения содержимого обнаруживаются даже при одинаковом размере файлов. Разница в суммарном размере файлов и размере самих архивов выводится отдельно. Степень сжатия, временные метки и порядок записей не считаются изменениями содержимого. Изменение права на выполнение определяется, если оба источника содержат соответствующие метаданные.

### Переименования и перемещения

Если файл изменил путь, но сохранил содержимое, можно выделить его в отдельную категорию:

```sh
packdelta diff old.zip new.zip --detect-renames
packdelta diff old.zip new.zip --detect-renames --group-by 1 --format json
```

Сопоставляются только однозначные пары удалённых и добавленных файлов по размеру и SHA-256. Неоднозначные пары остаются отдельными добавлениями и удалениями. Без флага поведение не меняется; перемещение считается изменением при `--fail-on-change`. [Подробности об отчётах](docs/reports.md).

### Размер после сжатия

```sh
packdelta compression dist/app.zip
packdelta compression dist/app.whl --include "assets/**" --summary-only
packdelta diff old.zip new.zip --compressed --format html > report.html
```

Для ZIP-контейнеров (включая wheel, APK и JAR) Packdelta показывает объём сжатых данных отдельных файлов и отдельно остальной объём архива. С флагом `--compressed` сравниваются также размеры и методы сжатия, даже если содержимое не изменилось. [Справочник по сжатию](docs/compression.md).

### Воспроизводимость ZIP-сборок

```sh
packdelta diff old.zip new.zip --zip-metadata --compressed --fail-on-change
```

Новый режим показывает изменения временных меток, флагов, атрибутов, методов, дополнительных полей и порядка записей центрального каталога. Комментарии сравниваются без вывода их содержимого. Это диагностика причин различий, а не доказательство побайтовой воспроизводимости. [Справочник](docs/reproducibility.md).

### Сравнение без старого архива

Сохраните список файлов перед удалением предыдущей сборки:

```sh
packdelta inspect releases/app-v1.zip --format json > v1.json
packdelta diff v1.json dist/app-v2.zip
```

В JSON записываются пути, размеры, SHA-256 и доступные сведения о праве на выполнение. Оба аргумента `diff` могут быть такими списками. Для списка файлов также работает `check --baseline v1.json`. Сохраняйте его в UTF-8 с расширением `.json` и используйте только доверенные исходные данные: файл не подписан и сам по себе не доказывает происхождение сборки. Если нужен `--strip-components`, задайте его при создании списка.

### Фильтрация путей

```sh
packdelta inspect dist/app.zip --include "src/**" --exclude "**/*.map"
packdelta diff old.zip new.zip --include "**/*.js" --include "**/*.css" --fail-on-change
```

Указывайте шаблоны в кавычках, чтобы их не раскрывала оболочка. Несколько `--include` объединяются, а `--exclude` имеют приоритет. Синтаксис совпадает с [шаблонами политики](docs/policy.md). Фильтрация меняет только область отчёта: проверяются все записи архива, а результат `--fail-on-change` учитывает выбранные пути. Размер самого архива не распределяется между выбранными файлами. Отфильтрованный отчёт JSON нельзя использовать как полный список файлов для сравнения.

### Большие сборки

Чтобы узнать, какие каталоги отвечают за рост размера, не выводя тысячи путей:

```sh
packdelta diff old.zip new.zip --group-by 1
packdelta diff old.zip new.zip --group-by 2 --format markdown
packdelta diff old.zip new.zip --summary-only --fail-on-change
packdelta inspect dist/app.zip --progress --format json > inventory.json
```

Группировка показывает суммарный размер файлов до и после в каталогах, где есть изменения. `--summary-only` оставляет только общую статистику; оба режима по-прежнему обнаруживают изменения содержимого. `--progress` выводит ход чтения в stderr, не нарушая формат отчёта. [Подробнее о компактных отчётах](docs/reports.md).

### Метаданные пакетов

```sh
packdelta metadata my-package-1.0.0.tgz
packdelta metadata my_package-1.0.0-py3-none-any.whl --format json
```

Для npm доступны зависимости, лицензия и требования к среде; для wheel — имя, версия, требования Python, зависимости с маркерами и теги совместимости. Пакеты не устанавливаются, исходный код и скрипты не запускаются. Команда читает только выбранные поля манифеста. [Поля и ограничения](docs/metadata.md).

Чтобы проверить изменения зависимостей и требований между двумя релизами:

```sh
packdelta metadata-diff app-1.0.0.tgz app-1.1.0.tgz
packdelta metadata-diff old.whl new.whl --format markdown --fail-on-change
```

Различия обнаруживаются по объявленным значениям, без разрешения зависимостей или вычисления диапазонов версий. При сравнении wheel требования одного дистрибутива с разными маркерами не теряются.

### Проверка целостности wheel

```sh
packdelta verify-wheel dist/app-1.0.0-py3-none-any.whl
```

Проверяет состав файлов, их размеры и заявленные в RECORD хеши. Архив не устанавливается. Это проверка внутренней согласованности, а не подтверждение происхождения пакета. [Подробности](docs/wheel-record.md).

### Дубликаты содержимого

```sh
packdelta duplicates dist/app.zip --format markdown
packdelta duplicates inventory.json --include "assets/**" --fail-on-duplicates
```

Файлы группируются по размеру и SHA-256. Отчёт показывает количество лишних копий и их логический объём; фактическая экономия места после удаления зависит от способа упаковки. Поддерживаются фильтры и полные сохранённые списки.

### Манифест релизных файлов

```sh
packdelta manifest dist app.zip app.whl --output release.json --format json
packdelta verify-manifest dist release.json app.zip app.whl
packdelta manifest-diff old-release.json release.json --summary-only
```

Укажите корневой каталог и относительные имена готовых файлов. Манифест хранит размеры и SHA-256 каждого файла, созданный список можно передать вместе с релизом. Проверка обнаруживает отсутствующие, изменённые и лишние в заданном списке файлы. Манифест не является цифровой подписью. [Подробности и пример CI](docs/manifests.md).

## Проверки в CI

По умолчанию команда `check` обнаруживает ряд подозрительных имён файлов, в том числе `.env`, `.npmrc`, имена закрытых ключей и содержимое `.git`. Для дополнительных требований добавьте в репозиторий файл политики:

```json
{
  "max_expanded_bytes": 52428800,
  "max_file_bytes": 10485760,
  "require": ["LICENSE*", "README*"],
  "forbid": ["**/*.map", "**/test/**"]
}
```

```sh
packdelta validate-policy release-policy.json --format json
packdelta check dist/app.zip --policy release-policy.json
```

`validate-policy` проверяет конфигурацию и сообщает требования к базовой сборке и формату без сканирования артефакта.

При нарушении политики команда завершается с кодом 1. Укажите `--baseline old.zip` и параметр `max_growth_bytes` в политике, чтобы ограничить рост размера относительно предыдущей сборки.

Для npm-пакетов сначала выполните `npm pack` и передайте полученный архив `.tgz` в Packdelta. Если правила содержат пути относительно корня пакета, используйте `--strip-components 1` для удаления внешнего каталога `package/`.

С версии 0.4 можно ограничивать рост отдельных каталогов или типов файлов:

```json
{
  "path_budgets": [
    {"pattern": "assets/**", "max_expanded_bytes": 10485760, "max_growth_bytes": 1048576},
    {"pattern": "**/*.js", "max_growth_bytes": 262144}
  ],
  "deny_new_extensions": true
}
```

```sh
packdelta check dist/app.zip --baseline previous.json --policy release-policy.json
```

В отчёте о превышении видны фактическое значение, лимит и величина превышения.

Чтобы контролировать лишние копии содержимого в CI, добавьте независимые лимиты в политику:

```json
{
  "max_redundant_bytes": 1048576,
  "max_duplicate_files": 5
}
```

Первый лимит ограничивает логический объём лишних копий, второй — их количество (без первых экземпляров в каждой группе). Пустые дубликаты учитываются только в количестве.

Для ZIP можно контролировать сжатый объём и остаток размера контейнера:

```json
{
  "max_compressed_bytes": 20971520,
  "max_non_file_bytes": 1048576,
  "path_budgets": [
    {"pattern": "assets/**", "max_compressed_bytes": 5242880}
  ]
}
```

Бюджеты прироста сжатых данных требуют старый ZIP-архив, поскольку сохранённый список `inspect` не хранит сведения об упаковке. [Все правила](docs/policy.md).

После успешного прохождения политики можно сразу сохранить полный список для следующей сборки:

```sh
packdelta check dist/app.zip --policy release-policy.json --save-inventory current.json
packdelta validate-inventory current.json
```

Для сохранения полного результата `check` независимо от нарушения политики добавьте `--save-report report.json`. Новый отчёт не заменяет существующий файл.

Файл записывается атомарно, существующие файлы не заменяются. Подробности и пример передачи списка между выпусками: [сохранённые списки](docs/inventories.md). Все параметры, синтаксис шаблонов и примеры приведены в [справочнике политик](docs/policy.md).

### GitHub Actions

Добавьте шаг после сборки артефакта:

```yaml
- uses: Onmaynec/packdelta@v0.9.0
  with:
    artifact: dist/app.zip
    policy: release-policy.json
    report-output: packdelta-report.json
    annotations: "true"
```

Action скачивает zipapp указанной версии, сверяет SHA-256, проверяет сборку и добавляет отчёт в сводку задания. Нарушение политики приводит к ошибке шага; полный JSON можно сохранить и загрузить как артефакт даже при коде 1. Подробнее: [параметры Action](docs/github-action.md), [пример workflow](examples/github-actions.yml).

## Отчёты

Все команды поддерживают `--format text|json|markdown|html`.

```sh
packdelta diff old.zip new.zip --format html > report.html
packdelta check dist/app.zip --format markdown >> "$GITHUB_STEP_SUMMARY"
packdelta inspect dist/app.zip --format json > inventory.json
```

Текстовые, Markdown- и HTML-отчёты по умолчанию содержат до 50 строк на таблицу. Используйте `--limit 200`, чтобы увеличить число строк. JSON содержит полный результат выбранной области и режима отчёта, а также поле `schema_version`. При фильтрации появляется поле `selection` со сведениями о полной сборке. В обычных отчётах содержимое файлов не выводится; команды `metadata` и `metadata-diff` возвращают выбранные поля манифестов. В отчётах о целостности и дубликатах содержимое не выводится.

Для интеграций доступен [контракт JSON версии 1](docs/json-contract.md): машиночитаемая [схема](schemas/report-v1.schema.json) и [примеры результатов](schemas/examples).

## Поддерживаемые форматы

| Формат | Расширения |
| --- | --- |
| Каталог | Любой локальный каталог |
| ZIP | .zip, .whl, .jar, .war, .apk, .aab, .pyz |
| TAR | .tar, .tar.gz, .tgz, .tar.bz2, .tbz2, .tar.xz, .txz |
| Сохранённый список файлов | .json (для `diff`, `duplicates`, `validate-inventory` и `check --baseline`) |

Команды `inspect`, `diff` и `check` рассматривают сборки как контейнеры файлов. Команды `metadata` и `metadata-diff` дополнительно распознают npm и wheel. Утилита не анализирует исполняемые файлы и вложенные архивы.

## Коды завершения

| Код | Значение |
| --- | --- |
| 0 | Сканирование завершено, проверка пройдена |
| 1 | Нарушение политики или наличие различий при `diff --fail-on-change` или `metadata-diff --fail-on-change` или `manifest-diff --fail-on-change`, дубликаты при `duplicates --fail-on-duplicates`, несоответствия RECORD или манифеста; изменения упаковки при `diff --compressed --fail-on-change` |
| 2 | Ошибка использования, недоступный источник, некорректный архив или превышение лимита сканирования |
| 130 | Выполнение прервано |

## Ограничения и безопасность

Лимиты сканирования по умолчанию: 100 000 записей, 512 МиБ на файл, 2 ГиБ общего размера файлов и 2 ГиБ размера архива. Изменить их можно через `--max-entries`, `--max-member-bytes`, `--max-total-bytes` или `--max-input-bytes`. Для метаданных TAR действуют отдельные ограничения. При чтении сохранённого списка JSON действует дополнительный предел 64 МиБ. Размеры в параметрах задаются в байтах.

Записи каталогов участвуют в проверке путей, но не включаются в итоговое число файлов. Ссылки, разрежённые записи TAR, специальные файлы, некорректные и конфликтующие пути отклоняются. Дублирующиеся пути и конфликты без учёта регистра запрещены даже на файловых системах, где регистр учитывается. При сканировании каталогов учитываются скрытые файлы, а правила `.gitignore` не применяются.

Без режима анализа сжатия размер файлов означает логический объём, а не занятое место на диске. Команда `compression` и `diff --compressed` отдельно показывают сжатый объём записей ZIP. Файлы не извлекаются и не запускаются. Проверка имён не заменяет поиск секретов по содержимому: учётные данные могут находиться под произвольными именами. Проверяйте собственные или доверенные сборки, не используя утилиту в качестве изолированной среды для недоверенных архивов.

## Разработка

```sh
python -m pip install -e .
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
python examples/make_demo.py
packdelta diff demo/app-v1.zip demo/app-v2.zip --strip-before 1 --strip-after 1
python scripts/benchmark.py --files 10000 --runs 3
```

Дополнительные материалы: [участие в разработке](CONTRIBUTING.md), [безопасность](SECURITY.md), [история изменений](CHANGELOG.md), [дорожная карта](docs/roadmap.md).

Проект распространяется по лицензии MIT.
