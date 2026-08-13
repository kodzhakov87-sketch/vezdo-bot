from __future__ import annotations

from collections.abc import Mapping
from typing import Any

TEXTS: dict[str, dict[str, str]] = {
    "ru": {
        "welcome": "Добро пожаловать в <b>VEZDO</b>\n\nНайдите проверенного человека для любой законной задачи — от сборки мебели до помощи с переездом.",
        "consent": "Продолжая, вы соглашаетесь с правилами сервиса и обработкой данных, необходимых для выполнения заявки. Точные условия будут доступны в разделе «Безопасность».",
        "main": "Как VEZDO может помочь вам? Здесь можно найти исполнителя практически для любой законной задачи.",
        "client_category": "Выберите направление. Если не знаете, что подходит, нажмите «Не знаю категорию» или «Другой специалист».",
        "service_catalog": (
            "<b>Какие услуги можно заказать в VEZDO</b>\n\n"
            "🅿️ <b>Оплата парковки</b> — бесплатная инструкция через официальное приложение или срочная помощь VEZDO для туристов без местной SIM-карты и подходящей карты.\n\n"
            "🚙 <b>Проверить эвакуацию авто</b> — бесплатно проверим, забрала ли машину официальная Pauk služba в Будве или Бечичах, и пришлём подтверждённый адрес.\n\n"
            "🚗 <b>Трансфер и поездки</b> — встреча в аэропорту или порту, поездка по городу и между городами. Только проверенные перевозчики с необходимыми документами.\n\n"
            "🏠 <b>Помощь с жильём</b> — поиск вариантов аренды, просмотр квартиры, проверка района, помощь при заселении.\n\n"
            "💐 <b>Цветы и сюрпризы</b> — исполнитель купит или заберёт готовый букет, добавит открытку и лично вручит его к празднику или просто без повода.\n\n"
            "💬 <b>Консультация специалиста</b> — опишите, что хотите уточнить, и предложите желаемый бюджет. Специалисты пришлют свою цену за консультацию.\n\n"
            "🔧 <b>Мелкий ремонт</b> — сантехника, электрика, крепления, замена и установка.\n\n"
            "💻 <b>Техника и транспорт</b> — ноутбук, телефон, велосипед, электросамокат и бытовая техника.\n\n"
            "🪑 <b>Мебель</b> — сборка, разборка, установка и перенос.\n\n"
            "📦 <b>Переезд и груз</b> — перенос вещей, грузовое авто и помощь при переезде.\n\n"
            "🧹 <b>Уборка</b> — квартира, дом, офис и уборка после ремонта.\n\n"
            "🛒 <b>Доставка и поручения</b> — купить, забрать, привезти, постоять в очереди.\n\n"
            "🌿 <b>Дом и участок</b> — сад, двор и хозяйственные работы.\n\n"
            "📸 <b>Фото и проверка</b> — показать объект, товар, квартиру или район.\n\n"
            "🧑‍🔧 <b>Другой специалист</b> — опишите любую другую законную задачу, а мы подберём человека."
        ),
        "client_description": "Расскажите, что нужно сделать. Можно написать сообщение или отправить голосовое.",
        "client_description_passenger_transport": "Опишите маршрут: откуда и куда ехать, дату/время, сколько пассажиров и багажа, нужно ли детское кресло. Если чего-то не знаете — просто пропустите эту деталь.",
        "client_description_housing_help": "Опишите, какое жильё ищете: район, срок аренды, бюджет, количество комнат и чем именно помочь — найти варианты, посмотреть квартиру или проверить район.",
        "client_description_flowers": "Расскажите, кому и по какому поводу хотите сделать сюрприз. Что нужно купить: букет, цветочную композицию или небольшой подарок? Укажите пожелания, бюджет именно на покупку и текст для открытки. Можно попросить исполнителя помочь с выбором. Точный адрес и телефон получателя пока не отправляйте.",
        "client_description_consultation": "Напишите, какой специалист нужен и что хотите уточнить. Укажите желаемый результат и формат: онлайн, по телефону или лично. Не отправляйте пароли, банковские коды и полные медицинские документы.",
        "client_description_technology": "Что нужно починить: ноутбук, телефон, велосипед, самокат или другую технику? Напишите модель и проблему, если знаете. Можно добавить фото позже.",
        "client_media": "Добавьте фотографии или видео — так исполнителю будет проще оценить работу. Можно добавить несколько файлов.",
        "client_area": "Где нужна услуга или откуда начинается маршрут? Точный адрес пока не указывайте.",
        "client_area_flowers": "В каком районе нужно вручить цветы или подарок? Точный адрес получателя пока не указывайте.",
        "client_custom_area": "Напишите район или ориентир.",
        "client_date": "Когда нужна помощь?",
        "client_time": "В какое время?",
        "client_budget": "Какой бюджет вы предполагаете? Это только ориентир: каждый исполнитель сможет предложить собственную цену.",
        "client_budget_flowers": "Какой бюджет предполагаете на работу исполнителя: покупку/получение заказа, доставку и вручение? Стоимость цветов или подарка указывается отдельно в описании и комиссией не облагается.",
        "client_budget_amount": "Введите бюджет в евро, например: 30 или 27,50",
        "client_budget_amount_flowers": "Введите предполагаемый бюджет на услугу исполнителя без стоимости цветов или подарка, например: 15",
        "client_materials": "Что с материалами?",
        "client_gift_purchase": "Как должен помочь исполнитель? Покупка цветов или подарка выполняется только после предоплаты согласованной суммы.",
        "client_payment": "Как планируете оплатить исполнителю?",
        "client_gift_payment": "Как вам удобно заранее оплатить покупку и согласованную услугу? Получатель сюрприза ничего не оплачивает.",
        "client_contact": "Поделитесь номером телефона или напишите его вручную. Можно выбрать связь только через Telegram.",
        "client_submitted": "✅ Заявка <b>{public_id}</b> принята. Сначала её проверит администратор. Мы уведомим вас, когда появятся предложения.",
        "parking_intro": (
            "<b>🅿️ Парковка в Будве и Бечичах</b>\n\n"
            "Если у вас есть подходящая банковская карта, проще заплатить через официальное "
            "приложение Parking Servis Budva. Если нет местной SIM-карты или рабочей карты, "
            "VEZDO может оплатить зональную парковку за вас. Услуга не подходит для частных "
            "паркингов, гаражей и стоянок со шлагбаумом."
        ),
        "parking_self_guide": (
            "<b>Как оплатить самостоятельно</b>\n\n"
            "1. Сфотографируйте знак и проверьте цвет зоны.\n"
            "2. В официальном приложении выберите зону, введите номер автомобиля и оплатите.\n"
            "3. Либо отправьте номер автомобиля без пробелов на SMS-номер со знака с местной SIM-карты.\n"
            "4. Парковка оплачена только после официального подтверждения.\n\n"
            "Не используйте случайный SMS-номер из интернета: тариф зависит от зоны и сезона."
        ),
        "parking_sign_prompt": (
            "Пришлите <b>свежую фотографию парковочного знака</b>, чтобы были видны зона и "
            "инструкция по оплате. Без фотографии мы не активируем парковку: ошибка зоны может "
            "привести к штрафу."
        ),
        "parking_plate_prompt": (
            "Введите государственный номер автомобиля. Пример: <code>BDAB123</code>. "
            "Бот удалит пробелы и дефисы; внимательно проверьте каждую букву и цифру."
        ),
        "parking_invalid_plate": "Номер не распознан. Введите от 3 до 16 букв и цифр.",
        "parking_hours_prompt": "На сколько часов нужно оплатить парковку? Ограничение конкретной зоны проверит администратор.",
        "parking_custom_hours_prompt": "Введите целое количество часов.",
        "parking_invalid_hours": "Введите допустимое целое количество часов.",
        "parking_submitted": (
            "✅ Запрос <b>{public_id}</b> отправлен. Администратор проверит знак, зону, лимит "
            "времени и официальную стоимость. Не уходите далеко от автомобиля до подтверждения."
        ),
        "parking_payment_choose": "Выберите способ предоплаты. Данные банковской карты и коды из SMS в Telegram отправлять нельзя.",
        "parking_proof_prompt": (
            "{instructions}\n\nПосле перевода пришлите фотографию или файл подтверждения. "
            "VEZDO активирует парковку только после проверки оплаты администратором."
        ),
        "parking_admin_payment_details": "💳 Точные реквизиты по запросу {public_id}:\n\n{details}\n\nПосле перевода пришлите фотографию или файл подтверждения.",
        "parking_proof_received": "✅ Подтверждение оплаты отправлено. Ожидайте проверки администратора.",
        "parking_proof_required": "Пришлите фотографию или файл подтверждения платежа.",
        "parking_payment_rejected": "⚠️ Оплата по запросу {public_id} не подтверждена. Проверьте сумму и способ платежа или обратитесь в поддержку.",
        "parking_payment_confirmed": "✅ Оплата по запросу {public_id} подтверждена. Администратор отправляет SMS. Парковка ещё не активна — дождитесь отдельного сообщения.",
        "parking_reminder": "⏱ Парковка {public_id} скоро закончится — в {expires}. Если автомобиль остаётся на месте, запросите продление заранее.",
        "parking_refund_required": "⚠️ Парковку {public_id} активировать не удалось. Оплата будет возвращена тем же согласованным способом. Администратор подтвердит возврат отдельным сообщением.",
        "parking_refunded": "✅ Возврат по парковке {public_id} отмечен администратором. Если деньги не поступили в ожидаемый срок, обратитесь в поддержку.",
        "parking_unavailable": "Эта парковочная заявка уже недоступна для выбранного действия.",
        "tow_check_intro": (
            "<b>🚙 Проверить эвакуацию автомобиля</b>\n\n"
            "Если вы вернулись к месту парковки, а автомобиля нет, VEZDO бесплатно проверит, "
            "перемещала ли его официальная Pauk služba в Будве или Бечичах. Если эвакуация "
            "подтвердится, мы отправим полученные адрес, контакт и порядок действий.\n\n"
            "⚠️ Это не розыск автомобиля и не экстренная служба. Если есть разбитое стекло, "
            "следы угона, документы остались в машине или официальная эвакуация не подтверждена — "
            "не ждите VEZDO и звоните в полицию: <b>122</b>."
        ),
        "tow_check_disabled": "Проверка эвакуации сейчас временно недоступна. При возможном угоне сразу звоните в полицию: 122.",
        "tow_check_plate_prompt": "Введите государственный номер автомобиля. Пример: <code>BDAB123</code>. Проверьте каждую букву и цифру.",
        "tow_check_vehicle_prompt": "Укажите марку, модель и цвет автомобиля, если знаете. Например: <code>белый Renault Clio</code>. Этот шаг можно пропустить.",
        "tow_check_location_prompt": "Где именно вы оставили автомобиль? Напишите улицу и ориентир или отправьте геолокацию Telegram.",
        "tow_check_time_prompt": "Когда вы последний раз видели автомобиль? Напишите дату и примерное время, например: <code>сегодня около 14:30</code>.",
        "tow_check_submitted": "✅ Запрос <b>{public_id}</b> принят. Проверка бесплатна. Мы сообщим только подтверждённый результат. Если есть подозрение на угон, не ждите ответа и звоните 122.",
        "tow_check_clarification": "❓ Для проверки <b>{public_id}</b> нужно уточнение:\n\n{question}",
        "tow_check_reply_prompt": "Напишите уточнение по запросу {public_id} одним сообщением.",
        "tow_check_reply_sent": "✅ Ответ передан оператору VEZDO. Проверка продолжена.",
        "tow_check_not_confirmed": (
            "⚠️ <b>Официальная эвакуация {public_id} не подтверждена.</b>\n\n"
            "Это не означает, что автомобиль угнан, но ждать дальнейшего ответа VEZDO нельзя. "
            "Позвоните в полицию Черногории по бесплатному круглосуточному номеру <b>122</b>. "
            "Если автомобиль арендованный — одновременно свяжитесь с rent-a-car."
        ),
        "tow_check_cancelled": "Проверку {public_id} выполнить не удалось. При возможном угоне сразу звоните 122.",
        "tow_check_unavailable": "Этот запрос проверки уже недоступен для выбранного действия.",
        "provider_intro": "Регистрация исполнителя VEZDO бесплатна. После выполненного заказа комиссия составляет 10% от стоимости работы, без материалов. Для допуска к заявкам потребуется ручная проверка личности.",
        "provider_name": "Введите имя и фамилию.",
        "provider_phone": "Поделитесь номером телефона или напишите его вручную.",
        "provider_categories": "Выберите категории, в которых готовы работать. Можно выбрать несколько. Для перевозки людей администратор отдельно проверит документы перевозчика и автомобиля.",
        "provider_experience": "Расскажите об опыте. Можно кратко или голосовым сообщением.",
        "provider_payment": "Какие способы оплаты принимаете? Можно выбрать несколько.",
        "provider_verification": "Как вам удобно пройти проверку личности? Документ в боте сохранять не будем.",
        "provider_submitted": "✅ Анкета отправлена. Администратор свяжется с вами для проверки личности.",
        "offer_blocked": "Вы временно не можете откликаться: задолженность {debt}, неоплаченных заказов — {orders}. Оплатите комиссию или свяжитесь с администратором.",
        "offer_price_type": "Как вы оцениваете работу?",
        "offer_price_type_flowers": "Предложите стоимость своей услуги: покупка или получение заказа, доставка и вручение. Стоимость цветов или подарка сюда не включайте.",
        "offer_amount": "Введите сумму в евро.",
        "offer_amount_flowers": "Введите стоимость вашей услуги в евро без стоимости цветов или подарка.",
        "offer_time": "Когда сможете приехать?",
        "offer_time_flowers": "Когда сможете купить или забрать заказ и вручить его получателю?",
        "offer_materials": "Входят ли материалы в указанную цену?",
        "offer_comment": "Добавьте комментарий клиенту или нажмите «Пропустить».",
        "offer_submitted": "✅ Предложение отправлено администратору.",
        "exact_address": "Исполнитель выбран. Теперь отправьте точный адрес выполнения работы.",
        "exact_address_flowers": "Исполнитель выбран. Одним сообщением отправьте имя получателя, его телефон и точный адрес вручения. Можно добавить этаж, код домофона и указание, должен ли подарок остаться сюрпризом.",
        "invalid_amount": "Не удалось распознать сумму. Введите число, например 30 или 27,50.",
        "cancelled": "Действие отменено.",
        "not_available": "Эта функция пока недоступна или для неё нет активных данных.",
    },
    "me": {
        "welcome": "Dobro došli u <b>VEZDO</b>\n\nPronađite provjerenu osobu za svaki zakonit zadatak — od montaže namještaja do pomoći pri selidbi.",
        "consent": "Nastavkom prihvatate pravila servisa i obradu podataka potrebnih za izvršenje zahtjeva. Uslovi će biti dostupni u odjeljku „Bezbjednost“.",
        "main": "Kako VEZDO može da vam pomogne? Ovdje možete pronaći izvršioca za skoro svaki zakonit zadatak.",
        "client_category": "Izaberite oblast. Ako nijeste sigurni, izaberite „Ne znam kategoriju” ili „Drugi stručnjak”.",
        "service_catalog": (
            "<b>Koje usluge možete naručiti preko VEZDO</b>\n\n"
            "🅿️ <b>Plaćanje parkinga</b> — besplatno uputstvo za zvaničnu aplikaciju ili hitna pomoć VEZDO za goste bez lokalne SIM kartice i odgovarajuće kartice.\n\n"
            "🚙 <b>Provjera odvoženja vozila</b> — besplatno provjeravamo da li je vozilo uklonila zvanična Pauk služba u Budvi ili Bečićima i šaljemo potvrđenu lokaciju.\n\n"
            "🚗 <b>Transfer i prevoz</b> — aerodrom, luka, grad i međugradske vožnje. Samo provjereni prevoznici sa potrebnom dokumentacijom.\n\n"
            "🏠 <b>Pomoć oko smještaja</b> — traženje najma, obilazak stana, provjera naselja i pomoć pri useljenju.\n\n"
            "💐 <b>Cvijeće i iznenađenja</b> — izvršilac kupuje ili preuzima spreman buket, dodaje poruku i lično ga uručuje za poseban dan ili bez posebnog povoda.\n\n"
            "💬 <b>Konsultacija stručnjaka</b> — opišite šta želite da saznate i navedite željeni budžet. Stručnjaci šalju svoju cijenu konsultacije.\n\n"
            "🔧 <b>Sitne popravke</b> — vodoinstalater, električar, zamjena i montaža.\n\n"
            "💻 <b>Tehnika i prevozna sredstva</b> — laptop, telefon, bicikl, električni trotinet i kućni aparati.\n\n"
            "🪑 <b>Namještaj</b> — montaža, demontaža, ugradnja i prenošenje.\n\n"
            "📦 <b>Selidba i teret</b> — prenošenje, teretno vozilo i pomoć pri selidbi.\n\n"
            "🧹 <b>Čišćenje</b> — stan, kuća, kancelarija i čišćenje poslije radova.\n\n"
            "🛒 <b>Dostava i obaveze</b> — kupiti, preuzeti, donijeti ili sačekati u redu.\n\n"
            "🌿 <b>Dom i dvorište</b> — bašta, dvorište i kućni poslovi.\n\n"
            "📸 <b>Foto i provjera</b> — provjera objekta, robe, stana ili naselja.\n\n"
            "🧑‍🔧 <b>Drugi stručnjak</b> — opišite drugi zakonit zadatak, a mi ćemo pokušati da pronađemo osobu."
        ),
        "client_description": "Opišite zadatak. Možete napisati poruku ili poslati glasovnu poruku.",
        "client_description_passenger_transport": "Opišite relaciju: odakle i dokle, datum/vrijeme, broj putnika i prtljaga i da li je potrebno dječje sjedište. Nepoznate detalje možete preskočiti.",
        "client_description_housing_help": "Opišite kakav smještaj tražite: naselje, period najma, budžet, broj soba i da li treba pronaći opcije, obići stan ili provjeriti naselje.",
        "client_description_flowers": "Napišite kome i kojim povodom želite da priredite iznenađenje. Da li treba kupiti buket, cvjetni aranžman ili mali poklon? Navedite želje, budžet samo za kupovinu i tekst poruke. Izvršilac može pomoći pri izboru. Još ne šaljite tačnu adresu ni telefon primaoca.",
        "client_description_consultation": "Napišite koji stručnjak vam je potreban i šta želite da razjasnite. Izaberite format: onlajn, telefonom ili lično. Ne šaljite lozinke, bankovne kodove ni kompletnu medicinsku dokumentaciju.",
        "client_description_technology": "Šta treba popraviti: laptop, telefon, bicikl, trotinet ili drugi uređaj? Navedite model i problem ako ih znate.",
        "client_media": "Dodajte fotografije ili video kako bi izvršilac lakše procijenio posao. Možete dodati više fajlova.",
        "client_area": "Gdje je potrebna usluga ili odakle počinje vožnja? Još ne navodite tačnu adresu.",
        "client_area_flowers": "U kojem naselju treba uručiti cvijeće ili poklon? Još ne navodite tačnu adresu primaoca.",
        "client_custom_area": "Napišite naselje ili orijentir.",
        "client_date": "Kada vam je potrebna pomoć?",
        "client_time": "U koje vrijeme?",
        "client_budget": "Koji budžet očekujete? To je samo orijentir: svaki izvršilac može ponuditi svoju cijenu.",
        "client_budget_flowers": "Koji budžet očekujete za uslugu izvršioca: kupovinu ili preuzimanje, dostavu i uručenje? Cvijeće ili poklon plaćaju se odvojeno i na taj iznos nema provizije.",
        "client_budget_amount": "Unesite budžet u eurima, na primjer 30 ili 27,50.",
        "client_budget_amount_flowers": "Unesite budžet za uslugu bez cijene cvijeća ili poklona, na primjer 15.",
        "client_materials": "Šta je sa materijalom?",
        "client_gift_purchase": "Kako izvršilac treba da pomogne? Cvijeće ili poklon kupuju se tek poslije uplate dogovorenog iznosa.",
        "client_payment": "Kako planirate da platite izvršiocu?",
        "client_gift_payment": "Kako želite unaprijed da platite kupovinu i dogovorenu uslugu? Primalac iznenađenja ne plaća ništa.",
        "client_contact": "Podijelite broj telefona ili ga unesite ručno. Možete izabrati kontakt samo preko Telegrama.",
        "client_submitted": "✅ Zahtjev <b>{public_id}</b> je primljen. Prvo će ga provjeriti administrator.",
        "parking_intro": (
            "<b>🅿️ Parking u Budvi i Bečićima</b>\n\n"
            "Ako imate odgovarajuću platnu karticu, najlakše je koristiti zvaničnu aplikaciju "
            "Parking Servis Budva. Ako nemate crnogorsku SIM karticu ili kartica ne radi, VEZDO "
            "može platiti zonski parking za vas. Usluga ne važi za privatne parkinge, garaže i rampe."
        ),
        "parking_self_guide": (
            "<b>Kako da platite sami</b>\n\n"
            "1. Fotografišite znak i provjerite boju zone.\n"
            "2. U zvaničnoj aplikaciji izaberite zonu, unesite registraciju i platite.\n"
            "3. Ili sa crnogorskog broja pošaljite registraciju bez razmaka na SMS broj sa znaka.\n"
            "4. Parking je plaćen tek kada stigne zvanična potvrda."
        ),
        "parking_sign_prompt": "Pošaljite <b>novu fotografiju parking znaka</b> na kojoj se vide zona i uputstvo za plaćanje. Bez fotografije ne aktiviramo parking.",
        "parking_plate_prompt": "Unesite registarsku oznaku, na primjer <code>BDAB123</code>. Pažljivo provjerite svako slovo i broj.",
        "parking_invalid_plate": "Registracija nije prepoznata. Unesite od 3 do 16 slova i brojeva.",
        "parking_hours_prompt": "Za koliko sati treba platiti parking? Administrator će provjeriti ograničenje zone.",
        "parking_custom_hours_prompt": "Unesite cijeli broj sati.",
        "parking_invalid_hours": "Unesite dozvoljen cijeli broj sati.",
        "parking_submitted": "✅ Zahtjev <b>{public_id}</b> je poslat. Administrator provjerava znak, zonu, vremensko ograničenje i zvaničnu cijenu.",
        "parking_payment_choose": "Izaberite način plaćanja unaprijed. Ne šaljite podatke kartice ni SMS kodove preko Telegrama.",
        "parking_proof_prompt": "{instructions}\n\nPoslije uplate pošaljite fotografiju ili dokument potvrde. Parking se aktivira tek nakon provjere administratora.",
        "parking_admin_payment_details": "💳 Tačni podaci za uplatu za {public_id}:\n\n{details}\n\nPoslije uplate pošaljite fotografiju ili dokument potvrde.",
        "parking_proof_received": "✅ Potvrda uplate je poslata administratoru.",
        "parking_proof_required": "Pošaljite fotografiju ili dokument potvrde plaćanja.",
        "parking_payment_rejected": "⚠️ Uplata za {public_id} nije potvrđena. Provjerite iznos i način plaćanja.",
        "parking_payment_confirmed": "✅ Uplata za {public_id} je potvrđena. Administrator šalje SMS. Parking još nije aktivan — sačekajte novu poruku.",
        "parking_reminder": "⏱ Parking {public_id} uskoro ističe — u {expires}. Zatražite produženje unaprijed ako vozilo ostaje.",
        "parking_refund_required": "⚠️ Parking {public_id} nije aktiviran. Uplata će biti vraćena dogovorenim načinom.",
        "parking_refunded": "✅ Povraćaj za parking {public_id} je označen kao izvršen.",
        "parking_unavailable": "Ovaj parking zahtjev više nije dostupan za izabranu radnju.",
        "tow_check_intro": (
            "<b>🚙 Provjerite da li je vozilo odvezeno</b>\n\n"
            "Ako se vratite na parking, a vozila nema, VEZDO će besplatno provjeriti da li ga je "
            "uklonila zvanična Pauk služba u Budvi ili Bečićima. Ako je uklanjanje potvrđeno, "
            "poslaćemo dobijenu adresu, kontakt i uputstvo.\n\n"
            "⚠️ Ovo nije potraga za vozilom niti hitna služba. Ako postoje tragovi krađe, "
            "dokumenta su ostala u vozilu ili uklanjanje nije potvrđeno, ne čekajte VEZDO — "
            "pozovite policiju na <b>122</b>."
        ),
        "tow_check_disabled": "Provjera uklanjanja je trenutno nedostupna. Ako sumnjate na krađu, odmah pozovite policiju na 122.",
        "tow_check_plate_prompt": "Unesite registarsku oznaku vozila, na primjer <code>BDAB123</code>. Provjerite svako slovo i broj.",
        "tow_check_vehicle_prompt": "Ako znate, navedite marku, model i boju vozila, na primjer <code>bijeli Renault Clio</code>. Ovaj korak možete preskočiti.",
        "tow_check_location_prompt": "Gdje ste tačno ostavili vozilo? Napišite ulicu i orijentir ili pošaljite Telegram lokaciju.",
        "tow_check_time_prompt": "Kada ste posljednji put vidjeli vozilo? Napišite datum i približno vrijeme, na primjer <code>danas oko 14:30</code>.",
        "tow_check_submitted": "✅ Zahtjev <b>{public_id}</b> je primljen. Provjera je besplatna. Poslaćemo samo potvrđen rezultat. Ako sumnjate na krađu, ne čekajte odgovor — pozovite 122.",
        "tow_check_clarification": "❓ Za provjeru <b>{public_id}</b> potrebno je pojašnjenje:\n\n{question}",
        "tow_check_reply_prompt": "Pošaljite pojašnjenje za zahtjev {public_id} u jednoj poruci.",
        "tow_check_reply_sent": "✅ Odgovor je poslat VEZDO operateru. Provjera se nastavlja.",
        "tow_check_not_confirmed": (
            "⚠️ <b>Zvanično uklanjanje vozila za {public_id} nije potvrđeno.</b>\n\n"
            "To ne znači da je vozilo ukradeno, ali nemojte čekati dodatni odgovor VEZDO. "
            "Pozovite policiju Crne Gore na besplatni broj <b>122</b>, dostupan 24/7. "
            "Ako je vozilo iznajmljeno, odmah kontaktirajte i rent-a-car agenciju."
        ),
        "tow_check_cancelled": "Provjeru {public_id} nije bilo moguće izvršiti. Ako sumnjate na krađu, odmah pozovite 122.",
        "tow_check_unavailable": "Ovaj zahtjev više nije dostupan za izabranu radnju.",
        "provider_intro": "Registracija izvršioca je besplatna. Poslije završenog posla provizija iznosi 10% cijene rada, bez materijala. Potrebna je ručna provjera identiteta.",
        "provider_name": "Unesite ime i prezime.",
        "provider_phone": "Podijelite broj telefona ili ga unesite ručno.",
        "provider_categories": "Izaberite kategorije u kojima želite da radite. Za prevoz putnika administrator posebno provjerava dokumentaciju prevoznika i vozila.",
        "provider_experience": "Opišite svoje iskustvo. Možete poslati i glasovnu poruku.",
        "provider_payment": "Koje načine plaćanja prihvatate? Možete izabrati više.",
        "provider_verification": "Kako želite da obavite provjeru identiteta? Dokument ne čuvamo u botu.",
        "provider_submitted": "✅ Prijava je poslata. Administrator će vas kontaktirati radi provjere.",
        "offer_blocked": "Privremeno ne možete slati ponude: dug {debt}, neplaćenih poslova — {orders}.",
        "offer_price_type": "Kako procjenjujete posao?",
        "offer_price_type_flowers": "Ponudite cijenu svoje usluge: kupovina ili preuzimanje, dostava i uručenje. Ne uključujte cijenu cvijeća ili poklona.",
        "offer_amount": "Unesite iznos u eurima.",
        "offer_amount_flowers": "Unesite cijenu usluge bez cijene cvijeća ili poklona.",
        "offer_time": "Kada možete doći?",
        "offer_time_flowers": "Kada možete kupiti ili preuzeti narudžbu i uručiti je primaocu?",
        "offer_materials": "Da li je materijal uključen u cijenu?",
        "offer_comment": "Dodajte komentar klijentu ili pritisnite „Preskoči“.",
        "offer_submitted": "✅ Ponuda je poslata administratoru.",
        "exact_address": "Izvršilac je izabran. Pošaljite tačnu adresu.",
        "exact_address_flowers": "Izvršilac je izabran. U jednoj poruci pošaljite ime primaoca, telefon i tačnu adresu uručenja. Možete dodati sprat, kod ulaza i napomenu da li poklon treba da ostane iznenađenje.",
        "invalid_amount": "Iznos nije prepoznat. Unesite, na primjer, 30 ili 27,50.",
        "cancelled": "Radnja je otkazana.",
        "not_available": "Ova funkcija još nije dostupna ili nema aktivnih podataka.",
    },
    "en": {
        "welcome": "Welcome to <b>VEZDO</b>\n\nFind a verified person for any lawful task — from furniture assembly to moving help.",
        "consent": "By continuing, you accept the service rules and processing of the data required to fulfil a request. The terms will be available under “Safety”.",
        "main": "How can VEZDO help? Find a provider for almost any lawful local task.",
        "client_category": "Choose a service area. If you are unsure, choose “Not sure” or “Other specialist”.",
        "service_catalog": (
            "<b>Services you can request through VEZDO</b>\n\n"
            "🅿️ <b>Parking payment</b> — free official-app guidance or urgent VEZDO help for visitors without a local SIM or supported card.\n\n"
            "🚙 <b>Check whether my car was towed</b> — we check official towing in Budva or Bečići free of charge and send the confirmed vehicle location.\n\n"
            "🚗 <b>Transfers and rides</b> — airport, port, city and intercity trips. Verified carriers with the required documents only.\n\n"
            "🏠 <b>Housing help</b> — finding rental options, apartment viewing, area checks and move-in help.\n\n"
            "💐 <b>Flowers and surprises</b> — a provider buys or collects a prepared bouquet, adds a card and personally delivers it for a special occasion or just because.\n\n"
            "💬 <b>Specialist consultation</b> — describe what you want to clarify and suggest a budget. Specialists will send their own consultation price.\n\n"
            "🔧 <b>Minor repairs</b> — plumbing, electrical work, replacement and installation.\n\n"
            "💻 <b>Devices and personal transport</b> — laptops, phones, bicycles, e-scooters and appliances.\n\n"
            "🪑 <b>Furniture</b> — assembly, disassembly, installation and lifting.\n\n"
            "📦 <b>Moving and cargo</b> — lifting, cargo vehicles and moving help.\n\n"
            "🧹 <b>Cleaning</b> — apartments, homes, offices and post-renovation cleaning.\n\n"
            "🛒 <b>Delivery and errands</b> — buy, collect, deliver or wait in line.\n\n"
            "🌿 <b>Home and garden</b> — garden, yard and household work.\n\n"
            "📸 <b>Photo and inspection</b> — check a property, product, apartment or area.\n\n"
            "🧑‍🔧 <b>Other specialist</b> — describe another lawful task and we will try to find the right person."
        ),
        "client_description": "Describe the task. You can type or send a voice message.",
        "client_description_passenger_transport": "Describe the route: pickup and destination, date/time, number of passengers and bags, and whether a child seat is needed. Skip any detail you do not know.",
        "client_description_housing_help": "Describe the housing you need: area, rental period, budget, rooms, and whether you need options found, an apartment viewed or an area checked.",
        "client_description_flowers": "Tell us who the surprise is for and the occasion. Should the provider buy a bouquet, floral arrangement or small gift? Add your preferences, the purchase-only budget and card message. You may ask the provider to help choose. Do not send the recipient's exact address or phone number yet.",
        "client_description_consultation": "Say what kind of specialist you need and what you want clarified. Choose a format: online, phone or in person. Do not send passwords, banking codes or complete medical records.",
        "client_description_technology": "What needs repair: a laptop, phone, bicycle, e-scooter or another device? Add the model and problem if known.",
        "client_media": "Add photos or a video so providers can estimate the work. You can add several files.",
        "client_area": "Where is the service needed or where does the trip start? Do not enter the exact address yet.",
        "client_area_flowers": "Which area should the flowers or gift be delivered to? Do not enter the recipient's exact address yet.",
        "client_custom_area": "Enter the area or a nearby landmark.",
        "client_date": "When do you need help?",
        "client_time": "What time works for you?",
        "client_budget": "What budget do you expect? It is only a guide: each provider can offer their own price.",
        "client_budget_flowers": "What is your budget for the provider's service: buying or collecting, delivery and handover? Flowers or gifts are paid separately and are not part of the commission base.",
        "client_budget_amount": "Enter your budget in euros, for example 30 or 27.50.",
        "client_budget_amount_flowers": "Enter the service budget without the cost of flowers or gifts, for example 15.",
        "client_materials": "What about materials?",
        "client_gift_purchase": "How should the provider help? Flowers or gifts are purchased only after the agreed amount has been prepaid.",
        "client_payment": "How do you plan to pay the provider?",
        "client_gift_payment": "How would you like to prepay the purchase and agreed service? The surprise recipient pays nothing.",
        "client_contact": "Share your phone number or enter it manually. You can choose Telegram-only contact.",
        "client_submitted": "✅ Request <b>{public_id}</b> was received. An administrator will review it first.",
        "parking_intro": (
            "<b>🅿️ Parking in Budva and Bečići</b>\n\n"
            "If you have a supported bank card, the official Parking Servis Budva app is the "
            "simplest option. If you have no Montenegrin SIM or working card, VEZDO can pay "
            "zoned street parking for you. This does not cover private car parks, garages or barriers."
        ),
        "parking_self_guide": (
            "<b>How to pay yourself</b>\n\n"
            "1. Photograph the sign and check the zone colour.\n"
            "2. Choose the zone in the official app, enter the plate and pay.\n"
            "3. Or text the plate without spaces to the number on the sign from a local SIM.\n"
            "4. Parking is paid only after an official confirmation arrives."
        ),
        "parking_sign_prompt": "Send a <b>new photo of the parking sign</b> showing the zone and payment instructions. We will not activate parking without it.",
        "parking_plate_prompt": "Enter the vehicle plate, for example <code>BDAB123</code>. Check every letter and digit carefully.",
        "parking_invalid_plate": "The plate was not recognized. Enter 3 to 16 letters and digits.",
        "parking_hours_prompt": "How many hours do you need? The administrator will check the zone limit.",
        "parking_custom_hours_prompt": "Enter a whole number of hours.",
        "parking_invalid_hours": "Enter a valid whole number of hours.",
        "parking_submitted": "✅ Request <b>{public_id}</b> was sent. An administrator will verify the sign, zone, time limit and official price.",
        "parking_payment_choose": "Choose a prepayment method. Never send card details or SMS codes through Telegram.",
        "parking_proof_prompt": "{instructions}\n\nAfter paying, send a photo or document as proof. Parking is activated only after administrator verification.",
        "parking_admin_payment_details": "💳 Exact payment details for {public_id}:\n\n{details}\n\nAfter paying, send a photo or document as proof.",
        "parking_proof_received": "✅ Payment proof was sent to the administrator.",
        "parking_proof_required": "Send a photo or document showing payment confirmation.",
        "parking_payment_rejected": "⚠️ Payment for {public_id} was not confirmed. Check the amount and payment method.",
        "parking_payment_confirmed": "✅ Payment for {public_id} was confirmed. The administrator is sending the SMS. Parking is not active yet — wait for a separate message.",
        "parking_reminder": "⏱ Parking {public_id} expires soon — at {expires}. Request an extension early if the vehicle is staying.",
        "parking_refund_required": "⚠️ Parking {public_id} could not be activated. Your payment will be returned by the agreed method.",
        "parking_refunded": "✅ The refund for parking {public_id} was marked complete.",
        "parking_unavailable": "This parking request is no longer available for that action.",
        "tow_check_intro": (
            "<b>🚙 Check whether your vehicle was towed</b>\n\n"
            "If you return to the parking place and your vehicle is gone, VEZDO will check free "
            "of charge whether the official tow service removed it in Budva or Bečići. If confirmed, "
            "we will send the location, contact and instructions provided to us.\n\n"
            "⚠️ This is not a vehicle search or an emergency service. If there are signs of theft, "
            "documents were left in the vehicle, or official towing is not confirmed, do not wait "
            "for VEZDO—call the police on <b>122</b>."
        ),
        "tow_check_disabled": "The towing check is temporarily unavailable. If theft is possible, call the police on 122 immediately.",
        "tow_check_plate_prompt": "Enter the vehicle plate, for example <code>BDAB123</code>. Check every letter and digit.",
        "tow_check_vehicle_prompt": "If known, enter the make, model and colour, for example <code>white Renault Clio</code>. You may skip this step.",
        "tow_check_location_prompt": "Where exactly did you leave the vehicle? Enter the street and a landmark or send a Telegram location.",
        "tow_check_time_prompt": "When did you last see the vehicle? Enter the date and approximate time, for example <code>today at about 14:30</code>.",
        "tow_check_submitted": "✅ Request <b>{public_id}</b> was received. The check is free. We will send only a confirmed result. If theft is possible, do not wait—call 122.",
        "tow_check_clarification": "❓ We need more information for <b>{public_id}</b>:\n\n{question}",
        "tow_check_reply_prompt": "Send the additional information for {public_id} in one message.",
        "tow_check_reply_sent": "✅ Your reply was sent to the VEZDO operator. Checking has resumed.",
        "tow_check_not_confirmed": (
            "⚠️ <b>Official towing was not confirmed for {public_id}.</b>\n\n"
            "This does not prove theft, but you must not wait for another VEZDO response. Call the "
            "Montenegro police on the free 24/7 number <b>122</b>. If it is a rental car, contact "
            "the rental company at the same time."
        ),
        "tow_check_cancelled": "We could not complete check {public_id}. If theft is possible, call 122 immediately.",
        "tow_check_unavailable": "This towing-check request is no longer available for that action.",
        "provider_intro": "Provider registration is free. After a completed job, the commission is 10% of labor only. Manual identity verification is required.",
        "provider_name": "Enter your first and last name.",
        "provider_phone": "Share your phone number or enter it manually.",
        "provider_categories": "Choose the categories you can work in. Passenger transport requires a separate administrator check of carrier and vehicle documents.",
        "provider_experience": "Tell us about your experience. A voice message is also accepted.",
        "provider_payment": "Which payment methods do you accept? You may select several.",
        "provider_verification": "How would you like to verify your identity? We will not store your document in the bot.",
        "provider_submitted": "✅ Application submitted. An administrator will contact you for verification.",
        "offer_blocked": "You cannot respond temporarily: debt {debt}, unpaid jobs — {orders}.",
        "offer_price_type": "How do you price this job?",
        "offer_price_type_flowers": "Quote your service fee for buying or collecting, delivery and handover. Do not include the cost of flowers or the gift.",
        "offer_amount": "Enter the amount in euros.",
        "offer_amount_flowers": "Enter your service fee without the cost of flowers or the gift.",
        "offer_time": "When can you arrive?",
        "offer_time_flowers": "When can you buy or collect the order and deliver it to the recipient?",
        "offer_materials": "Are materials included in the price?",
        "offer_comment": "Add a comment for the client or tap Skip.",
        "offer_submitted": "✅ Offer sent to the administrator.",
        "exact_address": "The provider has been selected. Send the exact work address now.",
        "exact_address_flowers": "The provider was selected. In one message, send the recipient's name, phone number and exact delivery address. You may add the floor, entry code and whether the gift must remain a surprise.",
        "invalid_amount": "The amount was not recognized. Enter a number such as 30 or 27.50.",
        "cancelled": "Action cancelled.",
        "not_available": "This function is not available yet or has no active data.",
    },
}


def tr(language: str, key: str, **values: Any) -> str:
    catalog: Mapping[str, str] = TEXTS.get(language, TEXTS["ru"])
    template = catalog.get(key, TEXTS["ru"].get(key, key))
    return template.format(**values)


BUTTONS: dict[str, dict[str, str]] = {
    "ru": {
        "need_help": "🔍 Нужна помощь",
        "parking": "🅿️ Оплатить парковку",
        "tow_check": "🚙 Проверить эвакуацию авто",
        "services": "📋 Какие услуги есть",
        "be_provider": "🧰 Хочу выполнять заказы",
        "my_orders": "📋 Мои заявки",
        "profile": "👤 Мой профиль",
        "safety": "🛡 Безопасность",
        "support": "❓ Помощь",
        "continue": "✅ Продолжить",
        "cancel": "❌ Отменить",
        "skip": "Пропустить",
        "done": "Готово",
        "submit": "✅ Отправить заявку",
        "edit": "✏️ Начать заново",
    },
    "me": {
        "need_help": "🔍 Potrebna mi je pomoć",
        "parking": "🅿️ Plati parking",
        "tow_check": "🚙 Provjeri Pauk službu",
        "services": "📋 Dostupne usluge",
        "be_provider": "🧰 Želim da radim",
        "my_orders": "📋 Moji zahtjevi",
        "profile": "👤 Moj profil",
        "safety": "🛡 Bezbjednost",
        "support": "❓ Pomoć",
        "continue": "✅ Nastavi",
        "cancel": "❌ Otkaži",
        "skip": "Preskoči",
        "done": "Gotovo",
        "submit": "✅ Pošalji zahtjev",
        "edit": "✏️ Počni ponovo",
    },
    "en": {
        "need_help": "🔍 I need help",
        "parking": "🅿️ Pay for parking",
        "tow_check": "🚙 Check if my car was towed",
        "services": "📋 Available services",
        "be_provider": "🧰 I want to work",
        "my_orders": "📋 My requests",
        "profile": "👤 My profile",
        "safety": "🛡 Safety",
        "support": "❓ Help",
        "continue": "✅ Continue",
        "cancel": "❌ Cancel",
        "skip": "Skip",
        "done": "Done",
        "submit": "✅ Submit request",
        "edit": "✏️ Start over",
    },
}


def button(language: str, key: str) -> str:
    return BUTTONS.get(language, BUTTONS["ru"]).get(key, key)
