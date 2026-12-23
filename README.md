# zabava-clean

Очищенный от дублей плейлист проекта Zabava (Wink/Ростелеком).

- Источник: `https://raw.githubusercontent.com/CrocoUser/zabava-project/refs/heads/main/zabava-full.m3u`
- Полный очищенный плейлист (282 канала, 78 групп):
  `https://raw.githubusercontent.com/ivanovSV90/zabava-clean/main/zabava-clean.m3u`
- Облегчённый плейлист (39 каналов, одна группа «ТВ» — «Основные» + «Челябинск»):
  `https://raw.githubusercontent.com/ivanovSV90/zabava-clean/main/zabava-lite.m3u`
- Только рабочие потоки (проверка HLS-плейлиста и первого сегмента):
  - `zabava-clean-working.m3u` (270 из 282)
  - `zabava-lite-working.m3u` (39 из 39)

Правило выбора дубля: приоритет 1 — `(Челябинская ОБЛ)`, приоритет 2 — `(Челябинск)`, иначе первый попавшийся вариант.

Обновление: GitHub Actions ежедневно в 04:10 UTC запускает `clean.py` (чистка дублей), затем `check.py` (отбор только рабочих потоков) и коммитит изменившиеся плейлисты.

Для Televizo в настройках плейлиста нужно указать User-Agent `HlsWinkPlayer`.
