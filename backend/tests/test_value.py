import csv
import io
from datetime import date, timedelta


def make_item(api, **kw):
    kw.setdefault("name", "Widget")
    r = api.post("/api/items", json=kw)
    assert r.status_code == 201, r.text
    return r.json()


def location(api, room="Garage", zone="Wall"):
    r = api.post("/api/rooms", json={"name": room}).json()
    z = api.post("/api/zones", json={"room_id": r["id"], "name": zone}).json()
    b = api.post("/api/bins", json={"zone_id": z["id"]}).json()
    return r, z, b


def test_details_round_trip(admin):
    item = make_item(
        admin,
        name="Drill",
        qty=2,
        purchase_price="129.99",
        purchase_date="2025-03-01",
        vendor=" Home Depot ",
        manufacturer="DeWalt",
        model="DCD771",
        serial="SN-123",
        warranty_expires="2028-03-01",
        insured=True,
    )
    assert item["purchase_price"] == 129.99 and item["value"] == 259.98
    assert item["vendor"] == "Home Depot" and item["serial"] == "SN-123"
    assert item["purchase_date"] == "2025-03-01" and item["warranty_expires"] == "2028-03-01"
    assert item["insured"] is True


def test_details_default_empty(admin):
    item = make_item(admin)
    assert item["purchase_price"] is None and item["value"] is None
    assert item["manufacturer"] == "" and item["insured"] is False and item["warranty_expires"] is None


def test_price_validation(admin):
    assert admin.post("/api/items", json={"name": "x", "purchase_price": "-1"}).status_code == 422
    assert admin.post("/api/items", json={"name": "x", "purchase_price": "1.234"}).status_code == 422
    assert admin.post("/api/items", json={"name": "x", "purchase_price": "99999999999"}).status_code == 422


def test_patch_only_changes_sent_fields_and_null_clears(admin):
    item = make_item(admin, purchase_price="10", serial="A1", warranty_expires="2030-01-01")
    r = admin.patch(f"/api/items/{item['id']}", json={"qty": 3}).json()
    assert r["purchase_price"] == 10.0 and r["serial"] == "A1" and r["value"] == 30.0
    r = admin.patch(
        f"/api/items/{item['id']}", json={"purchase_price": None, "serial": None, "warranty_expires": None}
    ).json()
    assert r["purchase_price"] is None and r["serial"] == "" and r["warranty_expires"] is None
    assert r["qty"] == 3


def test_value_stats_by_location(admin):
    room, zone, b1 = location(admin)
    room2, zone2, b2 = location(admin, "Attic", "Eaves")
    make_item(admin, name="A", qty=2, purchase_price="10.50", bin_id=b1["id"], insured=True)
    make_item(admin, name="B", qty=1, purchase_price="100", bin_id=b2["id"])
    make_item(admin, name="C", bin_id=b2["id"])
    retired = make_item(admin, name="D", purchase_price="1000", bin_id=b1["id"])
    admin.post(f"/api/items/{retired['id']}/retire", json={"reason": "Lost"})

    everything = admin.get("/api/stats/value").json()
    assert everything == {
        "currency": "USD",
        "total": 121.0,
        "items": 3,
        "priced_items": 2,
        "unpriced_items": 1,
        "insured_total": 21.0,
    }
    assert admin.get("/api/stats/value", params={"room_id": room["id"]}).json()["total"] == 21.0
    assert admin.get("/api/stats/value", params={"zone_id": zone2["id"]}).json()["total"] == 100.0
    by_bin = admin.get("/api/stats/value", params={"bin_id": b2["id"]}).json()
    assert (by_bin["priced_items"], by_bin["unpriced_items"]) == (1, 1)


def test_search_and_filters(admin):
    soon = (date.today() + timedelta(days=10)).isoformat()
    later = (date.today() + timedelta(days=400)).isoformat()
    make_item(
        admin, name="Drill", serial="XK-99", manufacturer="Makita", warranty_expires=soon, purchase_price="5"
    )
    make_item(admin, name="Saw", model="CS-1", warranty_expires=later)
    names = lambda **p: [i["name"] for i in admin.get("/api/items", params=p).json()]  # noqa: E731
    assert names(q="xk-99") == ["Drill"]
    assert names(q="makita") == ["Drill"]
    assert names(q="cs-1") == ["Saw"]
    assert names(warranty_before=(date.today() + timedelta(days=30)).isoformat()) == ["Drill"]
    assert names(warranty_after=date.today().isoformat()) == ["Drill", "Saw"]
    assert names(warranty_after=(date.today() + timedelta(days=30)).isoformat()) == ["Saw"]
    assert names(has_value=True) == ["Drill"]
    assert names(has_value=False) == ["Saw"]


def test_retire_as_sold_records_price_and_restore_clears(admin):
    item = make_item(admin, purchase_price="50")
    r = admin.post(
        f"/api/items/{item['id']}/retire", json={"reason": "Sold", "sold_price": "35", "sold_to": " Sam "}
    )
    assert r.json()["sold_price"] == 35.0 and r.json()["sold_to"] == "Sam"
    history = admin.get(f"/api/items/{item['id']}/history").json()
    assert history[0]["payload"]["sold_price"] == 35.0
    r = admin.post(f"/api/items/{item['id']}/restore").json()
    assert r["sold_price"] is None and r["sold_to"] == ""


def test_features_expose_currency(anon, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "currency", "EUR")
    assert anon.get("/api/auth/features").json()["currency"] == "EUR"


def _csv(api, **params):
    r = api.get("/api/export/items.csv", params=params)
    assert r.status_code == 200
    return r, list(csv.DictReader(io.StringIO(r.text)))


def test_csv_exports(admin):
    make_item(admin, name="TV", manufacturer="=cmd()", serial="S1", purchase_price="400", qty=1, insured=True)
    r, rows = _csv(admin)
    assert "kapaat-items-" in r.headers["content-disposition"]
    assert rows[0]["serial"] == "S1" and rows[0]["value"] == "400.0" and rows[0]["manufacturer"] == "'=cmd()"
    r, rows = _csv(admin, columns="insurance")
    assert "kapaat-insurance-" in r.headers["content-disposition"]
    assert list(rows[0])[:4] == ["id", "name", "manufacturer", "model"] and rows[0]["insured"] == "True"
    assert admin.get("/api/export/items.csv", params={"columns": "nope"}).status_code == 422
