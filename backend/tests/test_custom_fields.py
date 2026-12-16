import csv
import io


def field(api, name, type_="text"):
    r = api.post("/api/fields", json={"name": name, "type": type_})
    assert r.status_code == 201, r.text
    return r.json()


def test_admin_manages_fields_members_can_read(admin, member):
    f = field(admin, "Voltage", "number")
    assert member.post("/api/fields", json={"name": "X"}).status_code == 403
    assert member.patch(f"/api/fields/{f['id']}", json={"name": "Y"}).status_code == 403
    assert [x["name"] for x in member.get("/api/fields").json()] == ["Voltage"]
    assert admin.post("/api/fields", json={"name": "Voltage"}).status_code == 409
    assert admin.post("/api/fields", json={"name": "Bad", "type": "color"}).status_code == 422


def test_values_validated_by_type(admin):
    num, day, yes, link, txt = (
        field(admin, "Watts", "number"),
        field(admin, "Serviced", "date"),
        field(admin, "Fragile", "yes_no"),
        field(admin, "Manual", "link"),
        field(admin, "Color", "text"),
    )
    ok = {
        str(num["id"]): "1500",
        str(day["id"]): "2026-05-01",
        str(yes["id"]): True,
        str(link["id"]): "https://example.com/manual",
        str(txt["id"]): " red ",
    }
    r = admin.post("/api/items", json={"name": "Heater", "custom_fields": ok})
    assert r.status_code == 201, r.text
    assert r.json()["custom_fields"] == {
        str(num["id"]): 1500,
        str(day["id"]): "2026-05-01",
        str(yes["id"]): True,
        str(link["id"]): "https://example.com/manual",
        str(txt["id"]): "red",
    }
    for bad in (
        {str(num["id"]): "lots"},
        {str(num["id"]): "nan"},
        {str(day["id"]): "May 1st"},
        {str(yes["id"]): "yes"},
        {str(link["id"]): "javascript:alert(1)"},
        {str(txt["id"]): "x" * 501},
        {"999": "x"},
        {"abc": "x"},
    ):
        assert admin.post("/api/items", json={"name": "x", "custom_fields": bad}).status_code == 422, bad


def test_patch_merges_and_null_clears(admin):
    a, b = field(admin, "A"), field(admin, "B")
    i = admin.post(
        "/api/items", json={"name": "x", "custom_fields": {str(a["id"]): "1", str(b["id"]): "2"}}
    ).json()
    r = admin.patch(f"/api/items/{i['id']}", json={"custom_fields": {str(a["id"]): None}}).json()
    assert r["custom_fields"] == {str(b["id"]): "2"}
    r = admin.patch(f"/api/items/{i['id']}", json={"name": "y"}).json()
    assert r["custom_fields"] == {str(b["id"]): "2"}


def test_archived_field_keeps_values_but_refuses_new_ones(admin):
    f = field(admin, "Old")
    i = admin.post("/api/items", json={"name": "x", "custom_fields": {str(f["id"]): "kept"}}).json()
    assert admin.patch(f"/api/fields/{f['id']}", json={"archived": True}).json()["archived"] is True
    assert admin.get(f"/api/items/{i['id']}").json()["custom_fields"] == {str(f["id"]): "kept"}
    r = admin.patch(f"/api/items/{i['id']}", json={"custom_fields": {str(f["id"]): "new"}})
    assert r.status_code == 422
    # Clearing is still allowed.
    r = admin.patch(f"/api/items/{i['id']}", json={"custom_fields": {str(f["id"]): None}})
    assert r.json()["custom_fields"] == {}


def test_search_matches_custom_values_not_field_ids(admin):
    f = field(admin, "Room code")
    admin.post("/api/items", json={"name": "Lamp", "custom_fields": {str(f["id"]): "ZX-7"}})
    admin.post("/api/items", json={"name": "Chair"})
    names = lambda q: [i["name"] for i in admin.get("/api/items", params={"q": q}).json()]  # noqa: E731
    assert names("zx-7") == ["Lamp"]
    assert names(str(f["id"])) == []


def test_export_and_webhook_use_field_names(admin):
    f = field(admin, "Voltage", "number")
    admin.post("/api/items", json={"name": "Drill", "custom_fields": {str(f["id"]): 18}})
    rows = list(csv.DictReader(io.StringIO(admin.get("/api/export/items.csv").text)))
    assert rows[0]["field: Voltage"] == "18"
    history = admin.get(f"/api/items/{rows[0]['id']}/history").json()
    assert history[0]["payload"]["custom"] == {"Voltage": 18}


def test_rename_and_reorder(admin):
    a = field(admin, "A")
    field(admin, "B")
    admin.patch(f"/api/fields/{a['id']}", json={"position": 99, "name": "Alpha"})
    assert [x["name"] for x in admin.get("/api/fields").json()] == ["B", "Alpha"]
    assert admin.patch(f"/api/fields/{a['id']}", json={"name": "B"}).status_code == 409
