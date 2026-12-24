# Настройка закрытого кабинета автора

Панель: https://dnevniki-pamyati.github.io/admin.html

Публичная оболочка кабинета не содержит паролей и приватных данных. Доступ к данным обеспечивают серверные правила Firestore. Правила ниже надо **добавить** внутрь существующего `match /databases/{database}/documents { ... }` после проверки действующих правил (не удалять работающие ограничения для комментариев). Не включайте тестовый режим.

1. Firebase Authentication → Метод входа → Google: включить. В Authentication → Настройки → Разрешённые домены добавить `dnevniki-pamyati.github.io`. Анонимный вход оставить включённым.
2. В Firestore добавить правила ниже. Убедиться, что в проекте нет пересекающегося широкого `allow read, write: if true` или другого разрешения, позволяющего посетителям читать аналитику, изменять конфигурацию и роли, либо модерировать.
3. Войти на странице кабинета. Скопировать UID своего Google-аккаунта из панели.
4. В Firestore Console создать вручную коллекцию `admins`, документ с ID, равным этому UID, и поле `active` типа boolean со значением true. Не выдавать права другим пользователям. Правила запрещают создание или изменение ролей из клиента.
5. Обновить страницу кабинета. Проверить отдельно доступ без авторизации, с обычным/анонимным пользователем и со своим аккаунтом. До этого нельзя считать модерацию и статистику включёнными.

```javascript
function isDiaryAdmin() {
  return request.auth != null
    && request.auth.token.firebase.sign_in_provider == 'google.com'
    && exists(/databases/$(database)/documents/admins/$(request.auth.uid))
    && get(/databases/$(database)/documents/admins/$(request.auth.uid)).data.active == true;
}

match /admins/{uid} {
  allow get: if request.auth != null
    && request.auth.uid == uid
    && request.auth.token.firebase.sign_in_provider == 'google.com';
  allow list, create, update, delete: if false;
}

match /comments/{commentId} {
  allow read: if isDiaryAdmin();
  allow update: if isDiaryAdmin()
    && request.resource.data.diff(resource.data).affectedKeys().hasOnly(['approved'])
    && request.resource.data.approved is bool;
  allow delete: if isDiaryAdmin();
}

match /siteConfig/banner {
  allow get: if true;
  allow create, update: if isDiaryAdmin()
    && request.resource.data.keys().hasAll(['message', 'updatedAt'])
    && request.resource.data.keys().hasOnly(['message', 'updatedAt'])
    && request.resource.data.message is string
    && request.resource.data.message.size() <= 220
    && request.resource.data.updatedAt == request.time;
  allow list, delete: if false;
}

match /siteVisits/{visitId} {
  allow create: if request.auth != null
    && request.auth.token.firebase.sign_in_provider == 'anonymous'
    && request.resource.data.keys().hasAll(['uid', 'day', 'page', 'source', 'createdAt'])
    && request.resource.data.keys().hasOnly(['uid', 'day', 'page', 'source', 'createdAt'])
    && request.resource.data.uid == request.auth.uid
    && request.resource.data.day is string
    && request.resource.data.day.matches('^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
    && request.resource.data.page is string
    && request.resource.data.page.matches('^(home|archive|privacy|[0-9]{8}T[0-9]{2}(-[A-Za-z0-9_-]{1,40})?)$')
    && request.resource.data.source in ['direct','telegram','youtube','search','dzen','internal','other']
    && request.resource.data.createdAt == request.time
    && visitId == request.auth.uid + '_' + request.resource.data.day + '_' + request.resource.data.page;
  allow read: if isDiaryAdmin();
  allow update, delete: if false;
}
```

Статистика считает одну страницу на браузер в течение дня (UTC+5), только после согласия на сайте. Данные включают псевдонимный UID, код страницы, категорию источника и время; не сохраняются полные адреса переходов и IP-адреса в коллекции. В Firebase Spark действуют лимиты; анонимная статистика может быть неполной и подвержена накрутке. Для защиты от автоматизированных записей следует отдельно настроить Firebase App Check и проверять квоты; не предоставлять пользователям публичные права чтения.

## Дополнительные правила визуального редактора (добавить внутрь match /databases/{database}/documents)

```javascript
match /siteConfig/editor {
  allow get: if true;
  allow create, update: if isDiaryAdmin()
    && request.resource.data.keys().hasAll(['heroTitle','heroAccent','heroSubtitle','catalogTitle','catalogSubtitle','archiveTitle','archiveSubtitle','telegramTitle','telegramSubtitle','footerText','palette','showTelegram','showPlaylists','updatedAt'])
    && request.resource.data.keys().hasOnly(['heroTitle','heroAccent','heroSubtitle','catalogTitle','catalogSubtitle','archiveTitle','archiveSubtitle','telegramTitle','telegramSubtitle','footerText','palette','showTelegram','showPlaylists','updatedAt'])
    && request.resource.data.heroTitle is string && request.resource.data.heroTitle.size() <= 100
    && request.resource.data.heroAccent is string && request.resource.data.heroAccent.size() <= 100
    && request.resource.data.heroSubtitle is string && request.resource.data.heroSubtitle.size() <= 300
    && request.resource.data.catalogTitle is string && request.resource.data.catalogTitle.size() <= 100
    && request.resource.data.catalogSubtitle is string && request.resource.data.catalogSubtitle.size() <= 200
    && request.resource.data.archiveTitle is string && request.resource.data.archiveTitle.size() <= 100
    && request.resource.data.archiveSubtitle is string && request.resource.data.archiveSubtitle.size() <= 250
    && request.resource.data.telegramTitle is string && request.resource.data.telegramTitle.size() <= 100
    && request.resource.data.telegramSubtitle is string && request.resource.data.telegramSubtitle.size() <= 250
    && request.resource.data.footerText is string && request.resource.data.footerText.size() <= 180
    && request.resource.data.palette in ['gold','rose','sage','blue']
    && request.resource.data.showTelegram is bool && request.resource.data.showPlaylists is bool
    && request.resource.data.updatedAt == request.time;
  allow delete: if isDiaryAdmin();
  allow list: if false;
}
match /storyEdits/{storyId} {
  allow get: if true;
  allow list: if request.query.limit <= 100;
  allow create, update: if isDiaryAdmin()
    && storyId.matches('[0-9]{8}T[0-9]{2}(-[A-Za-z0-9_-]{1,40})?')
    && request.resource.data.keys().hasAll(['title','body','updatedAt'])
    && request.resource.data.keys().hasOnly(['title','body','updatedAt'])
    && request.resource.data.title is string && request.resource.data.title.size() >= 1 && request.resource.data.title.size() <= 180
    && request.resource.data.body is string && request.resource.data.body.size() >= 300 && request.resource.data.body.size() <= 12500
    && request.resource.data.updatedAt == request.time;
  allow delete: if isDiaryAdmin();
}
```

Изменения текста сохраняются отдельно от исходных файлов; статический HTML, RSS и Telegram не изменяются. Публичная коллекция storyEdits содержит только опубликованные правки. Архив обновляет заголовки максимум первых 100 правок; страницы рассказов всегда запрашивают свою собственную правку. Для отмены используется «Вернуть оригинал». Редактор не позволяет вставлять скрипты, HTML или менять правила безопасности.

## Настройки автоматической публикации Telegram

Добавить внутрь того же `match /databases/{database}/documents`:

```javascript
match /siteConfig/publishing {
  // Только безобидные переключатели и интервалы доступны боту для чтения.
  allow get: if true;
  allow create, update: if isDiaryAdmin()
    && request.resource.data.keys().hasAll(['enabled','stories','videos','promos','storyHours','promoHours','storyMode','storyTimes','updatedAt'])
    && request.resource.data.keys().hasOnly(['enabled','stories','videos','promos','storyHours','promoHours','storyMode','storyTimes','updatedAt'])
    && request.resource.data.enabled is bool
    && request.resource.data.stories is bool
    && request.resource.data.videos is bool
    && request.resource.data.promos is bool
    && request.resource.data.storyHours is int
    && request.resource.data.storyHours in [1,2,3,4,6,8,12,24]
    && request.resource.data.promoHours is int
    && request.resource.data.promoHours in [2,4,6,8,12,24,48]
    && request.resource.data.storyMode in ['interval','times']
    && request.resource.data.storyTimes is string
    && request.resource.data.storyTimes.size() <= 143
    && request.resource.data.storyTimes.matches('^(([01][0-9]|2[0-3]):(00|15|30|45)(,([01][0-9]|2[0-3]):(00|15|30|45))*)?$')
    && request.resource.data.updatedAt == request.time;
  allow list, delete: if false;
}
```

После публикации правил откройте кабинет, сохраните исходные параметры. До первого успешного получения настроек бот продолжает работать по прежнему расписанию. Как только документ считан, бот записывает признак подключения в своё состояние, и при дальнейшей недоступности конфигурации прекращает новые отправки, чтобы пауза не была отменена случайно. Начатая отправка обрабатывается прежним защитным механизмом; остановка не изменяет очередь и не отменяет создание рассказов. Интервалы между текстовыми историями отсчитываются по часовым слотам UTC, а рекомендации — по времени предыдущей рекомендации. Новые видео проверяются независимо от интервала историй. Изменение параметров не запускает отправку вручную, применяется при следующем успешном выполнении.
)
    && (request.resource.data.storyMode == 'interval' || request.resource.data.storyTimes.size() > 0)
    && request.resource.data.updatedAt == request.time;
  allow list, delete: if false;
}
```

После публикации правил откройте кабинет, сохраните исходные параметры. До первого успешного получения настроек бот продолжает работать по прежнему расписанию. Как только документ считан, бот записывает признак подключения в своё состояние, и при дальнейшей недоступности конфигурации прекращает новые отправки, чтобы пауза не была отменена случайно. Начатая отправка обрабатывается прежним защитным механизмом; остановка не изменяет очередь и не отменяет создание рассказов. Интервалы между текстовыми историями отсчитываются по часовым слотам UTC, а рекомендации — по времени предыдущей рекомендации. Новые видео проверяются независимо от интервала историй. Изменение параметров не запускает отправку вручную, применяется при следующем успешном выполнении.

Для режима «По времени суток» используйте время Казахстана (UTC+5), через запятую, с шагом 15 минут и максимум один момент в каждом часе. Бот проверяет такие слоты каждые 15 минут; возможны задержки GitHub Actions, пропущенный слот доступен только в течение 60 минут. Обычный режим остаётся почасовым. Анонсы новых и архивных видео идут независимо.

Полный объединённый файл для вставки в Firebase: [firestore.rules](firestore.rules). Этот файл не развёртывается автоматически; правила нужно опубликовать в консоли Firebase владельцем проекта.
)
        && request.resource.data.updatedAt == request.time;
  allow list, delete: if false;
}
```

После публикации правил откройте кабинет, сохраните исходные параметры. До первого успешного получения настроек бот продолжает работать по прежнему расписанию. Как только документ считан, бот записывает признак подключения в своё состояние, и при дальнейшей недоступности конфигурации прекращает новые отправки, чтобы пауза не была отменена случайно. Начатая отправка обрабатывается прежним защитным механизмом; остановка не изменяет очередь и не отменяет создание рассказов. Интервалы между текстовыми историями отсчитываются по часовым слотам UTC, а рекомендации — по времени предыдущей рекомендации. Новые видео проверяются независимо от интервала историй. Изменение параметров не запускает отправку вручную, применяется при следующем успешном выполнении.
)
    && (request.resource.data.storyMode == 'interval' || request.resource.data.storyTimes.size() > 0)
    && request.resource.data.updatedAt == request.time;
  allow list, delete: if false;
}
```

После публикации правил откройте кабинет, сохраните исходные параметры. До первого успешного получения настроек бот продолжает работать по прежнему расписанию. Как только документ считан, бот записывает признак подключения в своё состояние, и при дальнейшей недоступности конфигурации прекращает новые отправки, чтобы пауза не была отменена случайно. Начатая отправка обрабатывается прежним защитным механизмом; остановка не изменяет очередь и не отменяет создание рассказов. Интервалы между текстовыми историями отсчитываются по часовым слотам UTC, а рекомендации — по времени предыдущей рекомендации. Новые видео проверяются независимо от интервала историй. Изменение параметров не запускает отправку вручную, применяется при следующем успешном выполнении.

Для режима «По времени суток» используйте время Казахстана (UTC+5), через запятую, с шагом 15 минут и максимум один момент в каждом часе. Бот проверяет такие слоты каждые 15 минут; возможны задержки GitHub Actions, пропущенный слот доступен только в течение 60 минут. Обычный режим остаётся почасовым. Анонсы новых и архивных видео идут независимо.

Полный объединённый файл для вставки в Firebase: [firestore.rules](firestore.rules). Этот файл не развёртывается автоматически; правила нужно опубликовать в консоли Firebase владельцем проекта.


### Лайки и рейтинг рассказов

В конце каждого рассказа доступны один лайк и оценка от 1 до 5 звёзд на гостевой идентификатор браузера. Лайк можно отменить, оценку изменить; в каталоге показаны общие лайки и средняя оценка. Публичная коллекция `storyReactions` хранит только агрегаты; `storyReactionVotes/{uid}/stories/{storyId}` — приватные голоса. `firestore.rules` связывает изменения транзакцией и проверяет точную разницу счётчиков. Для запуска опубликуйте объединённые правила из `firestore.rules` в Firebase Console → Firestore Database → Rules. Прежние правила сохраняются; не включайте тестовый режим. Анонимный вход должен оставаться включённым. Защита ограничивает голосование одним гостевым UID, но не гарантирует защиту от создания новых гостевых аккаунтов.
