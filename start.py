"""Запуск на хостинге одной командой: подготовить базу (если пустая) и поднять сервер."""
import os

import uvicorn

from db.init_db import main as init_db

if __name__ == "__main__":
    init_db(if_empty=True)
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
