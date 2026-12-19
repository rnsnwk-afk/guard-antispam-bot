<p align="center">
  <a id="top"></a>
  <picture>
    <source media="(max-width: 576px) and (prefers-color-scheme: light)" srcset="docs/readme/compact-light.svg">
    <source media="(max-width: 576px)" srcset="docs/readme/compact.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/readme/cover-light.svg">
    <img src="docs/readme/cover.svg" alt="Guard — Защита чатов от спама" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://t.me/GroupGuardDemo1730bot"><img src="docs/readme/demo-blue.svg" alt="Демо" width="105"></a> &nbsp;
  <a href="#start"><img src="docs/readme/start.svg" alt="Запуск" width="112"></a> &nbsp;
  <a href="https://rnsnwk-afk.github.io/guard-antispam-bot/"><img src="docs/showcase/site.svg" alt="Обзор" width="115"></a>
</p>

<p align="center"><strong>Антиспам для Telegram-групп: капча, стоп-слова с антимаскировкой, антифлуд, предупреждения, логи.</strong></p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/actions/workflows/tests.yml"><img src="https://github.com/rnsnwk-afk/guard-antispam-bot/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/aiogram-3.x-2CA5E0?logo=telegram&logoColor=white" alt="aiogram 3">
  <img src="https://img.shields.io/badge/Telegram_Stars-F5B700?logo=telegram&logoColor=white" alt="Telegram Stars">
  <img src="https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white" alt="SQLite">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-View_and_Reference-lightgrey" alt="View and Reference License"></a>
</p>

<p align="center">
  <a href="#stats">Статистика</a> · <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/discussions">Обсуждения</a> · <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/releases">Релизы</a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/guard-antispam-bot/#flow"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/demo-light.svg"><img src="docs/showcase/demo.svg" alt="Вход в чат → Проверка → Доступ" width="100%"></picture></a>
</p>

<p align="center"><b>Попробовать:</b> <a href="https://t.me/GroupGuardDemo1730bot">@GroupGuardDemo1730bot</a>. Добавь бота админом в тестовую группу и зайди в неё со второго аккаунта: увидишь капчу.</p>

## <a><img src="docs/readme/castle.svg" width="35" alt="" align="absmiddle"></a>Как выглядит

<p align="center"><img src="docs/chat.png" width="380" alt="чат с ботом"></p>

## <a><img src="docs/readme/castle.svg" width="35" alt="" align="absmiddle"></a>Описание

Бот-модератор на **aiogram 3**. Новичков проверяет капчей, удаляет ссылки, пересылки и спам с маскировкой, гасит флуд и выдаёт предупреждения с автоматическим наказанием. Настраивается кнопками в личке, логи и жалобы приходят админам.

## <a><img src="docs/readme/star.svg" width="35" alt="" align="absmiddle"></a>Возможности

**Капча для новичков**
- Сразу после вступления новичок не может писать. Бот просит нажать нужную картинку из шести: «нажми на кота 🐱»
- Капча адресная: если на неё нажмёт кто-то другой, засчитано не будет
- Первая ошибка даёт новый вопрос, вторая удаляет из группы. Если не ответить за отведённое время (30–300 сек), тоже удаляет
- Удаление сделано киком, а не баном: живой человек может вернуться и пройти капчу заново
- Таймеры хранятся в SQLite и переживают перезапуск бота
- У админов на капче есть кнопки «Пропустить» и «Выгнать»
- После прохождения можно показать приветствие, оно удаляется само

**Фильтры**
- **Ссылки**: `http(s)`, `t.me/…`, домены вроде `site.ru`, скрытые ссылки в тексте, inline-кнопки со ссылками. Режимы «у новичков», «у всех» или «выкл»
- **Пересылки** из каналов и от других людей, с теми же режимами
- **Стоп-слова** с защитой от маскировки: `З а Р@б0т0к`, `zaрабoтoк` и `п и ш и  в  л с` приводятся к обычному тексту и ловятся
- **Антифлуд**: больше N сообщений за T секунд даёт мут. Альбом считается за одно сообщение
- **Редактирование**: если спамер написал безобидный текст, а потом дописал ссылку, сообщение тоже удаляется
- «Новичок» означает вступил меньше 24 ч назад и написал не больше 5 сообщений. Старые участники пишут ссылки свободно
- Админы, анонимные админы и автопересылки из привязанного канала не фильтруются

**Предупреждения и наказания**
- За каждое нарушение сообщение удаляется и выдаётся предупреждение (N/лимит)
- По достижении лимита (2, 3 или 5) нарушитель получает мут на 24 ч или бан, счётчик сбрасывается
- Предупреждения сохраняются, даже если выйти и зайти снова

**Команды админов** (ответом на сообщение): `/warn [причина]`, `/unwarn`, `/mute 30m|2h|1d`, `/unmute`, `/kick`, `/ban`, `/unban`, `/settings`.
Команды от обычных участников молча удаляются.
`/report` может отправить любой участник: жалоба уйдёт в личку всем админам, которые запускали бота.

**Панель в личке**
- «Мои группы»: показываются только группы, где ты админ (проверяется на каждое нажатие)
- Все переключатели кнопками, редактирование списка стоп-слов
- Если у бота нет прав, панель об этом предупредит
- Статистика за 7 дней: вступления, капча (пройдена, провалена, таймаут), удалённый спам, флуд, предупреждения, муты, баны, жалобы
- Логи нарушений приходят в личку

## <a><img src="docs/readme/shield.svg" width="35" alt="" align="absmiddle"></a>Надёжность
- Одна капча выдаётся ровно один раз, даже если Telegram прислал и `chat_member`, и служебное сообщение о входе
- Капча снимается атомарно (`pop_captcha`): кнопка, таймер и выход из чата не конфликтуют
- Список админов кэшируется на 2 минуты и сбрасывается при смене прав
- Служебные сообщения «вошёл/вышел» удаляются. Уведомления бота удаляются сами через 25 секунд, чат остаётся чистым
- Переход группы в супергруппу (`migrate_to_chat_id`) переносит настройки
- Ошибки Telegram API логируются, флуд-контроль обрабатывается повторами

<a id="start"></a>

## <a><img src="docs/readme/terminal.svg" width="35" alt="" align="absmiddle"></a>Запуск

```bash
pip install -r requirements.txt
cp .env.example .env   # BOT_TOKEN
python -m bot.main
```

Добавь бота в группу админом с правами **«Удаление сообщений»** и **«Блокировка участников»** (кнопка «Добавить в группу» в боте сразу запрашивает нужные права).

## <a><img src="docs/readme/check.svg" width="35" alt="" align="absmiddle"></a>Тесты

```bash
python -m unittest -v tests.test_guard   # 21 офлайн-тест: фильтры, капча, предупреждения, флуд
./run_e2e.sh                             # живой сценарий в настоящей супергруппе двумя аккаунтами
```

E2E проверяет весь путь: капча (чужое нажатие, ошибка, верный ответ), ссылка, замаскированные стоп-слова, ссылка через редактирование, автомут по лимиту, логи в личку, `/unmute`, `/warn`, `/mute`, неприкосновенность админа, `/ban` от обычного участника, антифлуд, `/report`, изменение настроек из лички, кик по таймауту капчи с возможностью вернуться, статистика.

## <a><img src="docs/readme/folder.svg" width="35" alt="" align="absmiddle"></a>Структура

```
bot/
  main.py             запуск, команды для админов, таймеры капчи
  filters.py          чистые функции: настройки, нормализация текста, ссылки, флуд, длительности, капча
  services/guard.py   движок: капча, проверка сообщений, предупреждения, муты, баны, логи
  handlers/group.py   события группы, кнопки капчи, команды модерации
  handlers/private.py панель настроек в личке
  db.py               SQLite: группы, участники, капчи, события
  texts.py, keyboards.py, ui.py  HTML-тексты, кнопки, премиум-эмодзи
```

---

<p align="center">
  <a href="https://t.me/cunemu"><img src="docs/readme/dm-blue.svg" alt="Написать в Telegram" width="222"></a>
</p>

<p align="center">
  <img src="docs/showcase/line.svg" alt="" width="100%">
</p>

<a id="stats"></a>

<details>
<summary><strong>Статистика проекта · языки, коммиты и календарь</strong></summary>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/stargazers"><img src="https://img.shields.io/github/stars/rnsnwk-afk/guard-antispam-bot?style=flat&amp;label=%D0%B7%D0%B2%D1%91%D0%B7%D0%B4%D1%8B&amp;labelColor=202E3D&amp;color=6ca5ff" alt="Звёзды GitHub"></a>
  <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/forks"><img src="https://img.shields.io/github/forks/rnsnwk-afk/guard-antispam-bot?style=flat&amp;label=%D1%84%D0%BE%D1%80%D0%BA%D0%B8&amp;labelColor=202E3D&amp;color=6ca5ff" alt="Форки GitHub"></a>
  <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/commits/main/"><img src="https://img.shields.io/github/last-commit/rnsnwk-afk/guard-antispam-bot/main?style=flat&amp;label=%D0%BA%D0%BE%D0%BC%D0%BC%D0%B8%D1%82&amp;labelColor=202E3D&amp;color=6ca5ff" alt="Последнее изменение в main"></a>
  <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/tree/main"><img src="https://img.shields.io/github/repo-size/rnsnwk-afk/guard-antispam-bot?style=flat&amp;label=%D1%80%D0%B0%D0%B7%D0%BC%D0%B5%D1%80&amp;labelColor=202E3D&amp;color=6ca5ff" alt="Размер репозитория"></a>
  <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/releases"><img src="https://img.shields.io/github/downloads/rnsnwk-afk/guard-antispam-bot/total?style=flat&amp;label=%D0%B7%D0%B0%D0%B3%D1%80%D1%83%D0%B7%D0%BA%D0%B8&amp;labelColor=202E3D&amp;color=6ca5ff" alt="Загрузки вложений релизов"></a>
  <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/actions"><img src="https://github.com/rnsnwk-afk/guard-antispam-bot/actions/workflows/pages/pages-build-deployment/badge.svg" alt="Публикация сайта"></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/guard-antispam-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/chart-light.svg"><img src="docs/showcase/chart.svg" alt="9 коммитов в main. Языки проекта — Python, Shell" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/guard-antispam-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/grid-light.svg"><img src="docs/showcase/grid.svg" alt="Календарь активности. Активных дней — 2, рекорд подряд — 1" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/guard-antispam-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/events-light.svg"><img src="docs/showcase/events.svg" alt="Коммиты за последние 30 дней — 9" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/tree/main"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/terminal-light.svg"><img src="docs/showcase/terminal.svg" alt="Клонировать guard-antispam-bot через Git" width="100%"></picture></a>
</p>

Данные на 19 декабря 2026 г. Учтены коммиты в [основной ветке](https://github.com/rnsnwk-afk/guard-antispam-bot/commits/main/). Доли языков рассчитаны по объёму кода в GitHub Linguist.

<p align="center">
  <a href="https://rnsnwk-afk.github.io/guard-antispam-bot/#stats">Статистика на сайте</a> · <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/activity">Активность</a> · <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/actions">Сборки</a> · <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/releases">Релизы</a>
</p>

</details>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/rnsnwk-afk/"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/chase-light.svg"><img src="docs/showcase/chase.svg" alt="Все проекты severom" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/discussions"><img src="docs/showcase/discuss.svg" alt="Обсудить" width="133"></a> &nbsp; <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/releases/tag/showcase-2026.12"><img src="docs/showcase/assets.svg" alt="Оформление" width="161"></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/rnsnwk-afk/">Портфолио</a> · <a href="https://github.com/rnsnwk-afk/guard-antispam-bot/releases">Релизы</a> · <a href="LICENSE">Лицензия</a> · <a href="docs/showcase/README.md">Об оформлении</a>
</p>

<p align="center">
  <a href="#top"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/footer-light.svg"><img src="docs/showcase/footer.svg" alt="Наверх" width="100%"></picture></a>
</p>
