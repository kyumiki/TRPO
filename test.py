from fastapi.testclient import TestClient
from TRPOserver import app, to_roman

client = TestClient(app)


def test_to_roman_known():
    cases = {
        1: "I", 4: "IV", 9: "IX", 14: "XIV", 40: "XL",
        90: "XC", 400: "CD", 900: "CM", 1994: "MCMXCIV",
        2024: "MMXXIV", 3999: "MMMCMXCIX",
    }
    for n, expected in cases.items():
        assert to_roman(n) == expected


def test_api_ok():
    r = client.post("/api/v1/convert", json={"number": 1994})
    assert r.status_code == 200
    assert r.json() == {"number": 1994, "roman": "MCMXCIV"}


def test_api_out_of_range():
    assert client.post("/api/v1/convert", json={"number": 0}).status_code == 400
    assert client.post("/api/v1/convert", json={"number": 4000}).status_code == 400


def test_api_wrong_type():
    assert client.post("/api/v1/convert", json={"number": "abc"}).status_code == 400
    assert client.post("/api/v1/convert", json={"number": 1.5}).status_code == 400