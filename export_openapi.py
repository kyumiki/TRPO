"""Перегенерация openapi.yaml из кода: python export_openapi.py"""
from pathlib import Path

import yaml

from TRPOserver import app

path = Path(__file__).with_name("openapi.yaml")
path.write_text(yaml.safe_dump(app.openapi(), allow_unicode=True, sort_keys=False), encoding="utf-8")
print(f"Записан {path}")
