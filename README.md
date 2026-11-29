# 🎵 Music Search — Telegram Mini App

Красивый Telegram бот с Mini App для поиска музыки через Deezer API.

## ✨ Возможности

- 🎧 **Mini App** — стильный поиск музыки с превью
- 🔍 **Inline режим** — быстрый поиск в любом чате
- 🎵 **30-сек превью** — слушай прямо в Telegram
- 📱 **Адаптивный дизайн** — идеально на любом устройстве
- 🌙 **Тёмная тема** — поддержка тем Telegram

## 🚀 Быстрый старт

### 1. Создай бота
- Открой [@BotFather](https://t.me/BotFather) в Telegram
- Отправь `/newbot` и следуй инструкциям
- Сохрани токен бота

### 2. Настрой бота
```bash
cd bot
cp .env.example .env
# Отредактируй .env — укажи BOT_TOKEN и WEBAPP_URL
```

### 3. Установи зависимости
```bash
pip install -r requirements.txt
```

### 4. Запусти
```bash
python bot.py
```

## 🌐 TMA (Mini App)

Файлы Mini App находятся в папке `docs/` и хостятся на GitHub Pages.

**URL:** `https://alwayswannacry23.github.io/dimabilain/`

## 🛠 Стек

| Компонент | Технология |
|-----------|-----------|
| Mini App  | HTML, CSS, Vanilla JS |
| Bot       | Python, aiogram 3.x |
| API       | Deezer (бесплатный) |
| Хостинг TMA | GitHub Pages |

## 📁 Структура

```
├── docs/              # TMA (GitHub Pages)
│   ├── index.html
│   ├── style.css
│   └── app.js
├── bot/               # Telegram Bot
│   ├── bot.py
│   ├── requirements.txt
│   ├── .env.example
│   └── .env           # (создай сам)
├── .gitignore
└── README.md
```

## 📄 Лицензия

MIT
