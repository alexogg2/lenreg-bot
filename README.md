# Авто-запись к врачу (Ленобласть, clinic 309)

Цель: ГБУЗ ЛО «Токсовская КМБ» Детская поликлиника, Мурино, б-р Воронцовский 21.
Врач: 50597000 Непомнящих Елена Анатольевна. Соседние клиники НЕ опрашиваются.

## Деплой на Bot-Hosting.net (бесплатно, 24/7)

1. Открыть https://bot-hosting.net/login — войти через GitHub.
2. New deployment → Application → GitHub → выбрать `alexogg2/lenreg-bot` (ветка `main`, включить «Pull automatically at every restart»).
3. Runtime: **Python** (3.11+). Entry: `bot.py`, Start command: `python bot.py`.
4. Вкладка Environment → добавить переменные из `.env.example`:
   - `BOT_TOKEN` (от @BotFather), `ADMIN_CHAT_ID` (ваш chat id) — обязательно;
   - `PATIENTS_JSON` — массив пациентов (ФИО строго как в МИС, birthday в ISO `...Z`).
5. Launch. Через минуту написать боту `/status`.

Бесплатный тариф: 256 MB RAM, без сна, автоперезапуск. Продлевать раз в 4 дня кнопкой «Продлить» в панели.

## Переход в «бой»

В Environment заменить `DRY_RUN=true` на `false` и перезапустить деплой.
Сначала проверить `/status` и уведомления в DRY RUN.

## Безопасность

Токен бота и ПИФ пациентов хранятся только в Environment, не в Git.
Проверить/отменить тестовую запись patient_id=1 через 122 при необходимости.

## Стоимость

Бесплатно; при росте — Starter от $2.29/мес.
