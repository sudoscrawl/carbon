| ![Banner](assets/bnnr.jpg) |
| -------------------------- |

# Carbon

> **Handle your discord server. Effortlessly.**

Carbon is a moderation bot for Discord. It keeps a record of every action and handles appeals, all without leaving Discord.

## ✨ Features

- **Moderation:** `/kick`, `/ban`, `/unban`, `/timeout` and `/warn`. Each one saves a case, messages the member and posts to your mod log.
- **Cases:** `/history` shows everything on someone's record. `/case` opens one case. Edit a reason or delete a case from the same card.
- **Appeals:** Ban, timeout and warning messages carry an Appeal button. You approve or decline from a card in your appeals channel.
- **Channels:** `/purge` deletes messages in bulk. `/lock` and `/unlock` stop and allow messages in a channel.
- **Settings:** `/setup` holds every setting. `/reason` saves shortcuts for reasons you type often. `/appeal-questions` changes the appeal form.

## 🚀 Getting Started

Create a bot in the [Discord Developer Portal](https://discord.com/developers/applications) and turn on its **Server Members** and **Message Content** intents.

```bash
git clone https://github.com/sudoscrawl/carbon.git
cd carbon
cp .env.example .env
```

Fill in `.env`. The password in `DB_URL` must match `POSTGRES_PASSWORD`.

### With Docker

```bash
docker compose --profile local up -d
```

This starts Carbon, PostgreSQL and Redis. To use databases you host elsewhere, set them in `.env` and leave out `--profile local`.

### Without Docker

You need Python 3.14, [uv](https://docs.astral.sh/uv/), PostgreSQL and Redis. Point `DB_URL` and `REDIS_HOST` at them, then:

```bash
uv sync
uv run pybabel compile -d locales
uv run alembic upgrade head
uv run python main.py
```

### After an update

Docker updates the database by itself. Otherwise, run `uv run alembic upgrade head` again.

### Before you remove the bot

Removing Carbon from a server deletes that server's cases, appeals and settings.

## 🧪 Tests

```bash
uv run pytest
```

Tests that need a database are skipped unless `TEST_DB_URL` points to an empty one with the migrations applied.

## 🛠️ Tech Stack

- **Language:** [Python 3.14](https://www.python.org/)
- **Library:** [discord.py](https://github.com/Rapptz/discord.py)
- **Database:** [PostgreSQL](https://www.postgresql.org/) with [SQLAlchemy](https://www.sqlalchemy.org/)
- **Caching:** [Redis](https://redis.io/)
- **Logging:** [structlog](https://www.structlog.org/)
- **i18n:** [Babel](https://babel.pocoo.org/)

## 📜 License

This project is licensed under the [GPL-3.0 License](LICENSE).
