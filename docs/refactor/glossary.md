# Глоссарий VEZDOM: RU / EN / ME

Статус: предлагаемый текст для согласования, не подключён к приложению.
Это терминологический источник будущего структурированного словаря.
Не выполнять поиск-замену пользовательских заявок, истории, ID, URL и payload.
В дальнейшем один ключ обновляет все производные тексты при сборке; формы
склонения/согласования хранятся явно, а не склеиваются из отдельных слов.

| Ключ | RU | EN | ME |
| --- | --- | --- | --- |
| customer | Заказчик | Customer | Naručilac |
| provider | Исполнитель | Service provider | Izvođač |
| request | Заявка | Request | Zahtjev |
| request.submit | Оставить заявку | Submit a request | Pošaljite zahtjev |
| request.new | Новая заявка | New request | Novi zahtjev |
| request.received | Заявка принята | Request received | Zahtjev je primljen |
| provider.become | Стать исполнителем | Become a service provider | Postanite izvođač |
| provider.profile | Профиль исполнителя | Provider profile | Profil izvođača |
| provider.profile.edit | Редактировать профиль | Edit profile | Uredite profil |
| profile.pending | Профиль на проверке | Profile under review | Profil je na provjeri |
| profile.approved | Профиль одобрен | Profile approved | Profil je odobren |
| profile.suspended | Доступ исполнителя приостановлен | Provider access suspended | Pristup izvođača je obustavljen |
| account | Личный кабинет | My account | Moj nalog |
| account.customer | Кабинет заказчика | Customer account | Nalog naručioca |
| account.provider | Кабинет исполнителя | Provider dashboard | Panel izvođača |
| account.requests | Мои заявки | My requests | Moji zahtjevi |
| account.work | Мои работы | My jobs | Moji poslovi |
| account.data | Мои данные и напоминания | My details and reminders | Moji podaci i podsjetnici |
| auth.sign_in | Войти | Sign in | Prijavite se |
| auth.register | Зарегистрироваться | Register | Registrujte se |
| auth.sign_out | Выйти | Sign out | Odjavite se |
| auth.telegram | Продолжить с Telegram | Continue with Telegram | Nastavite putem Telegrama |
| auth.email | Продолжить по email | Continue with email | Nastavite putem emaila |
| auth.send_code | Получить код | Send code | Pošaljite kod |
| auth.existing | Если аккаунт уже есть, вы просто войдёте | If you already have an account, you will sign in | Ako već imate nalog, samo ćete se prijaviti |
| manager | Менеджер | Manager | Menadžer |
| manager.contact | Написать менеджеру | Contact a manager | Pišite menadžeru |
| request.publish | Опубликовать | Publish | Objavite |
| request.summary | Краткая суть для исполнителей | Summary for service providers | Sažetak za izvođače |
| response | Отклик | Response | Prijava za posao |
| response.submit | Откликнуться | Respond | Prijavite se za posao |
| response.record | Отметить отклик | Record a response | Evidentirajte prijavu |
| proposal | Предложение | Proposal | Ponuda |
| proposal.approve | Согласовать предложение | Approve proposal | Prihvatite ponudu |
| chat.to_customer | Написать заказчику | Message customer | Pišite naručiocu |
| chat.to_provider | Написать исполнителю | Message service provider | Pišite izvođaču |
| audience.customers | Заказчикам | For customers | Za naručioce |
| audience.providers | Исполнителям | For service providers | Za izvođače |
| home | Главная | Home | Početna |
| services | Услуги | Services | Usluge |
| how | Как это работает | How it works | Kako funkcioniše |
| privacy | Конфиденциальность | Privacy | Privatnost |
| privacy.summary | Как мы используем данные | How we use your data | Kako koristimo vaše podatke |
| cookie.settings | Настройки cookie | Cookie settings | Podešavanja kolačića |
| cookie.accept | Принять | Accept | Prihvatite |
| cookie.necessary | Только необходимые | Necessary only | Samo neophodni |
| rental | Прокат авто | Car rental | Iznajmljivanje automobila |
| rental.company | Кабинет компании | Company dashboard | Panel kompanije |
| request.cancel | Отменить заявку | Cancel request | Otkažite zahtjev |
| loading.submit | Отправляем… | Sending… | Slanje… |
| status.updated | Статус обновлён | Status updated | Status je ažuriran |
| profile.submitted | Профиль отправлен на проверку | Profile submitted for review | Profil je poslat na provjeru |

## Правила применения

- «Мои заявки» — список в кабинете, не название кнопки входа.
- «Партнёр» не используется как второе название исполнителя в интерфейсе;
  `/partners`, `partner`, `provider` в URL/внутренних схемах не переименовываются.
- «Задача» допустима в обычном описании сути работы, но название сущности и
  главного действия едино — «Заявка» / «Оставить заявку».
- Английский `Request` и `Job` различаются: заявка заказчика и назначенная работа
  исполнителя; это осмысленное различие, не конкурирующие названия одной кнопки.
- Администратор — техническая роль доступа; в клиентском процессе используется
  «Менеджер». Системное сообщение о подключении должно отражать реальную роль.
- Нельзя автоматически заменять «Партнёрство» в оригинальных сообщениях прошлого:
  это исторические данные. Меняются подписи и новые уведомления.
- В уведомлениях хранить ключ/тип события и язык получателя; никогда не переводить
  свободный пользовательский текст механической заменой терминов.
- ME тексты — редакционный черновик; перед выпуском проверить естественность
  терминов в полных фразах. Не смешивать `Naručilac` и `Klijent` случайно.

## Страны и языки — разные сущности

Внутренние существующие коды локалей: `ru`, `en`, `me`. Полные подписи:
`Русский`, `English`, `Crnogorski`; флаги не заменяют название языка.
Страна обслуживания — `ME`. URL остаются `/me`, не `/ME` и не `/cnr`.

| Форма | RU | EN | ME |
| --- | --- | --- | --- |
| country.name | Черногория | Montenegro | Crna Gora |
| country.in | в Черногории | in Montenegro | u Crnoj Gori |
| country.cities_example | Например, Будва, Бечичи | For example, Budva, Bečići | Na primjer, Budva, Bečići |
| country.address | 4. Proleterske bb, Будва | 4. Proleterske bb, Budva | 4. Proleterske bb, Budva |

Это предлагаемые отображаемые формы подтверждённого адреса. Название улицы
сохраняется в исходной латинице, служебное непонятное «К.О.» убирается из
маркетингового футера; юридические реквизиты при необходимости уточняются отдельно.
Title, description и OG-alt используют целые локализованные фразы с именованными
местами для формы страны, а не соединение предлога и существительного кодом.
