# 🎵 Music Search — Telegram Mini App & Bot

Красивый Telegram-бот (**@dimaiblan_bot**) с встроенным **Mini App (TMA)** для поиска музыки через Deezer API.

## ✨ Возможности

- 🎧 **Mini App (TMA)** — стильный поиск с 30-секундными превью, живым поиском, тегами и отправкой трека в чат
- 💬 **Поиск прямо в чате** — просто напиши название трека или артиста (или `/search <запрос>`) и выбери нужный трек кнопкой
- 🔍 **Inline режим** — быстрый поиск в любом чате (`@dimaiblan_bot запрос`, после включения `/setinline` в `@BotFather`)
- 🌐 **Авто-определение прокси** — на Windows автоматически подхватывает системный прокси (если `api.telegram.org` заблокирован напрямую), либо использует `PROXY_URL` из `.env`
- 🌙 **Адаптивный дизайн** — автоматическая поддержка тем Telegram + haptic feedback

## 🌐 Mini App (GitHub Pages)

- **URL:** https://alwayswannacry23.github.io/dimabilain/

## 🚀 Быстрый запуск

### 1. Настройка `.env`
```bash
cd bot
cp .env.example .env
# Укажи BOT_TOKEN (и при необходимости PROXY_URL)
```

### 2. Установка зависимостей и запуск
На Windows можно просто запустить двойным кликом [`bot/start_bot.bat`](bot/start_bot.bat), либо вручную:
```bash
cd bot
pip install -r requirements.txt
python bot.py
```

## 🛠 Стек

| Компонент | Технология |
|-----------|-----------|
| Mini App  | HTML, CSS, Vanilla JS (GitHub Pages) |
| Bot       | Python, aiogram 3.x, aiohttp, aiohttp-socks |
| API       | Deezer API |

## 📁 Структура

```
├── docs/              # TMA (GitHub Pages)
│   ├── index.html
│   ├── style.css
│   └── app.js
├── bot/               # Telegram Bot
│   ├── bot.py
│   ├── start_bot.bat  # Быстрый запуск с автоперезапуском
│   ├── requirements.txt
│   ├── .env.example
│   └── .env           # Локальные секреты (не в git)
├── .gitignore
└── README.md
```
