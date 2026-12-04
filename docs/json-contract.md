# Контракт JSON-отчётов

Все команды с `--format json` возвращают один JSON-объект в stdout при завершении с кодом 0 или 1. Ошибки ввода, превышения лимитов сканирования и прерывания не обязаны возвращать JSON; диагностика идёт в stderr. Не пытайтесь сначала разбирать stdout, не проверив код завершения.

Схема: [report-v1.schema.json](../schemas/report-v1.schema.json), JSON Schema Draft 2020-12. Она описывает структуру результатов текущей ветки разработки (включая команды версии 0.8.0), в том числе необязательные поля и варианты отчётов. Схема самодостаточна: все ссылки локальные, сеть для проверки не нужна.

## Команды и примеры

| Команда | Примеры JSON |
| --- | --- |
| `inspect` | [Полный](../schemas/examples/inspect.json), [с фильтром](../schemas/examples/inspect-filtered.json) |
| `diff` | [Обычный](../schemas/examples/diff.json), [с переименованиями](../schemas/examples/diff-renames.json), [группы](../schemas/examples/diff-groups.json), [краткий с фильтром](../schemas/examples/diff-summary.json) |
| `check` | [Успех](../schemas/examples/check-pass.json), [нарушения](../schemas/examples/check-fail.json) |
| `metadata` | [npm](../schemas/examples/metadata-npm.json), [wheel](../schemas/examples/metadata-wheel.json) |
| `metadata-diff` | [npm](../schemas/examples/metadata-diff-npm.json), [wheel](../schemas/examples/metadata-diff-wheel.json) |
| `verify-wheel` | [Успех](../schemas/examples/verify-wheel.json), [несоответствие RECORD](../schemas/examples/verify-wheel-fail.json) |
| `duplicates` | [Полный](../schemas/examples/duplicates.json), [с фильтром](../schemas/examples/duplicates-filtered.json) |
| `validate-policy` (ветка разработки) | [Требования политики](../schemas/examples/validate-policy.json) |
| `validate-inventory` | [Успех](../schemas/examples/validate-inventory.json) |
| `compression` | [Полный](../schemas/examples/compression.json), [краткий с фильтром](../schemas/examples/compression-summary.json) |
| `diff --zip-metadata` | [Подробный](../schemas/examples/diff-zip-metadata.json), [группы и сжатие](../schemas/examples/diff-zip-metadata-groups.json), [краткий](../schemas/examples/diff-zip-metadata-summary.json) |
| `check` с бюджетами ZIP | [Нарушения](../schemas/examples/check-compressed-fail.json) |
| `diff --compressed` | [Подробный](../schemas/examples/diff-compressed.json), [группы](../schemas/examples/diff-compressed-groups.json), [краткий](../schemas/examples/diff-compressed-summary.json) |
| `manifest` | [Манифест](../schemas/examples/manifest.json) |
| `manifest-diff` (ветка разработки) | [Полный](../schemas/examples/manifest-diff.json), [краткий](../schemas/examples/manifest-diff-summary.json) |
| `verify-manifest` | [Успех](../schemas/examples/verify-manifest.json), [нарушения](../schemas/examples/verify-manifest-fail.json) |

Примеры получены запуском CLI на небольших воспроизводимых тестовых архивах. Набор тестов пересоздаёт эти архивы и сравнивает фактические результаты с примерами, а также проверяет их настоящим валидатором JSON Schema.

## Чтение отчёта

- `schema_version` — целочисленная версия формата отчёта, не версия программы. Сейчас значение 1.
- `command` определяет набор полей. Для `diff` дополнительно учитывайте `detail`: отсутствие означает отдельные изменения файлов, `summary` — только итог, `groups` — группы каталогов.
- Все величины размеров — целые байты. Дельта может быть отрицательной; `archive_bytes` и `archive_delta_bytes` могут быть `null`, если показатель недоступен.
- `selection.full` содержит размеры и количество файлов до применения фильтров. Основные показатели относятся к выбранным файлам.
- `executable: null` означает отсутствие сведений о праве на выполнение, а не запрет выполнения.
- Для нарушений политики используйте `rule` и структурированные поля. `message` предназначен для человека и не должен разбираться как протокол.
- Отсутствие необязательного поля отличается от нуля, пустого массива или `null`. Например, отсутствие `counts.renamed` означает, что режим переименований не включён.
- Объект `zip_metadata` в `diff` присутствует только с `--zip-metadata`; порядок, поля и структура описаны в [справочнике](reproducibility.md).
- Объект `compression` в `diff` добавляется только с флагом `--compressed`. Структура изменений, коэффициент и ограничения описаны в [справочнике](compression.md).
- Манифест проверяется отдельно по правилам [входного формата](manifests.md); `verify-manifest` возвращает число проверенных файлов и нарушения.
- `--limit` не сокращает JSON; выбранный режим сравнения и фильтры могут менять его состав.

## Проверка структуры

Из корня репозитория (сторонняя зависимость нужна только для проверки схемы, а не для запуска Packdelta):

```sh
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

В собственном приложении можно использовать любой валидатор Draft 2020-12. Схема проверяет типы и состав полей, но не доказывает корректность арифметики, соответствие хешей содержимому архива или безопасность путей. Для полной проверки сохранённого списка используйте `packdelta validate-inventory`. Для проверки файлов нужен исходный доверенный артефакт.

## Совместимость

В пределах схемы 1 допускается добавление новых полей и команд без удаления или изменения смысла существующих полей. Потребителю следует игнорировать незнакомые поля, проверять `command` и `schema_version`, а незнакомые значения перечислений обрабатывать явно. Схема описывает текущую версию CLI; для новых команд и вариантов может потребоваться более свежая редакция схемы 1. При несовместимом изменении структуры номер схемы будет увеличен.

Сохранённый полный `inspect` — отдельный входной формат с более строгими требованиями. Для использования в качестве базовой сборки не добавляйте поля в `artifact` и записи `files`, не применяйте фильтры и не изменяйте пути или хеши. Отчёт версии 0.2.1 хранится в [тестовых данных](../tests/fixtures/inspect-v0.2.1.json) и проверяется текущей командой `validate-inventory` и сравнением с исходным архивом. Список не подписан и не удостоверяет происхождение релиза.
