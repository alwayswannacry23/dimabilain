# Дима Билайн — Поиск музыки (Telegram Bot + TMA)

Telegram-бот (**@dimaiblan_bot**) со встроенным Mini App для поиска и прослушивания музыки через Deezer API.

## Возможности

- **Mini App (TMA)** — поиск по каталогу Deezer, живой чарт на стартовом экране, 30-секундные аудиопревью со скраббером, тёмная и светлая темы, отправка трека в чат и шеринг в группы
- **Личные чаты** — можно писать название трека обычным текстом, использовать `/search`, `/chart` или открыть Mini App кнопкой меню
- **Групповые чаты** — работает в группах через `/search название`, `/m название`, `/chart` или упоминание `@dimaiblan_bot название`
- **Inline режим** — быстрая отправка треков в любом чате через `@dimaiblan_bot запрос` (после включения `/setinline` в `@BotFather`)
- **Авто-прокси на Windows** — автоматически подхватывает включённый системный прокси Windows, если прямой доступ к `api.telegram.org` ограничен

## Mini App (GitHub Pages)

- **URL:** https://alwayswannacry23.github.io/dimabilain/

## Запуск бота

### 1. Настройка `.env`
```bash
cd bot
cp .env.example .env
```
Укажите `BOT_TOKEN` и `WEBAPP_URL` (и при необходимости `PROXY_URL`).

### 2. Запуск
На Windows запустите [`bot/start_bot.bat`](bot/start_bot.bat) или вручную:
```bash
cd bot
pip install -r requirements.txt
python bot.py
```

## Стек

| Компонент | Технология |
|---|---|
| Mini App | HTML, CSS, Vanilla JS (GitHub Pages) |
| Бот | Python, aiogram 3.x, aiohttp, aiohttp-socks |
| Каталог | Deezer API |
