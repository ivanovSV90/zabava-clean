# zabava-clean

Очищенный от дублей плейлист проекта Zabava (Wink/Ростелеком).

- Источник: `https://raw.githubusercontent.com/CrocoUser/zabava-project/refs/heads/main/zabava-full.m3u`
- Очищенный плейлист: `https://raw.githubusercontent.com/ivanovSV90/zabava-clean/main/zabava-clean.m3u`

Правило выбора дубля: приоритет 1 — `(Челябинская ОБЛ)`, приоритет 2 — `(Челябинск)`, иначе первый попавшийся вариант.

Обновление: GitHub Actions ежедневно в 04:10 UTC запускает `clean.py`, который скачивает исходник, удаляет дубли и коммитит `zabava-clean.m3u`, если он изменился.
