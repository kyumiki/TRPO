# -*- coding: cp1251 -*-

import sys
import requests

SERVER_URL = "http://localhost:8000/api/v1/convert"


def main():
    if len(sys.argv) > 1:
        raw = sys.argv[1]
    else:
        raw = input("Введите целое число [1, 3999]: ").strip()

    try:
        number = int(raw)
    except ValueError:
        print("Ошибка: введите целое число.")
        sys.exit(1)

    if not (1 <= number <= 3999):
        print("Ошибка: число должно быть в диапазоне [1, 3999].")
        sys.exit(1)

    try:
        resp = requests.post(SERVER_URL, json={"number": number}, timeout=5)
    except requests.RequestException as e:
        print("Ошибка соединения с сервером: {}".format(e))
        sys.exit(1)

    if resp.status_code == 200:
        data = resp.json()
        print("{} -> {}".format(data["number"], data["roman"]))
    else:
        err = resp.json().get("error", {})
        print("Ошибка сервера ({}): {}".format(resp.status_code, err.get("message", resp.text)))


if __name__ == "__main__":
    main()