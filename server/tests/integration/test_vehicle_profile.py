import pytest
from conftest import authorization, login, pair


@pytest.fixture
def paired_vehicle(client):
    headers = authorization(login(client)["access_token"])
    vehicle = pair(client, headers)
    return headers, f"/v1/vehicles/{vehicle['vehicle_id']}", vehicle


def test_catalog_contains_supplied_series_and_international_aliases(client):
    response = client.get("/v1/vehicle-models")
    assert response.status_code == 200
    models = response.json()
    assert {model["series"] for model in models} == {"dynasty", "ocean", "other"}
    assert len({model["id"] for model in models}) == len(models) == 50
    yuan = next(model for model in models if model["id"] == "byd_yuan_plus")
    assert yuan == {
        "id": "byd_yuan_plus",
        "brand": "BYD",
        "series": "dynasty",
        "name": "Yuan Plus",
        "name_zh": "元 PLUS",
        "aliases": ["Atto 3", "Atto 3 EVO"],
        "body_type": "suv",
        "powertrains": ["BEV"],
        "generation": None,
        "model_year": None,
        "dilink_version": None,
        "compatibility": "unknown",
    }


def test_owner_can_edit_and_clear_vehicle_profile(client, paired_vehicle):
    headers, path, vehicle = paired_vehicle
    initial = client.get(path, headers=headers).json()
    assert initial["display_name"] == "My vehicle"
    assert initial["color"] is initial["model_id"] is initial["model_year"] is None
    payload = {
        "display_name": "  Road trip car  ", "color": "#2e6F95",
        "model_id": "byd_yuan_plus", "model_year": 2024,
    }
    response = client.patch(path, headers=headers, json=payload)
    assert response.status_code == 200
    profile = response.json()
    assert profile["display_name"] == "Road trip car"
    assert profile["color"] == "#2e6f95"
    assert profile["model"]["name"] == "Yuan Plus"
    assert profile["model_id"] == "byd_yuan_plus"
    assert profile["model_year"] == 2024
    for persisted in (client.get(path, headers=headers).json(),
                      client.get("/v1/vehicles", headers=headers).json()[0]):
        assert persisted["id"] == vehicle["vehicle_id"]
        assert all(persisted[key] == value for key, value in profile.items())
    cleared = client.patch(path, headers=headers, json={"color": None, "model_id": None})
    assert cleared.status_code == 200
    assert cleared.json() == {**profile, "color": None, "model_id": None, "model": None}
    assert client.patch(path, headers=headers, json={"model_year": None}).json()["model_year"] is None


def test_profile_validation_and_owner_scope(client, paired_vehicle):
    headers, path, vehicle = paired_vehicle
    other = authorization(login(client, "other@example.org")["access_token"])
    assert client.patch(path, headers=other, json={"display_name": "Other"}).status_code == 404
    assert client.patch(path, json={"display_name": "Anonymous"}).status_code == 401
    device = authorization(vehicle["device_credential"])
    assert client.patch(path, headers=device, json={"display_name": "Device"}).status_code == 401
    for invalid in ({"display_name": None}, {"display_name": "   "}, {"display_name": "a" * 81},
                    {"color": "blue"}, {"color": "#12345678"}, {"model_id": "unknown"},
                    {"model_year": 1899}, {"model_year": 2101}, {"model_year": "2024"},
                    {"model_year": True}, {"owner_id": "other"}):
        assert client.patch(path, headers=headers, json=invalid).status_code == 422, invalid
    assert client.get(path, headers=headers).json()["display_name"] == "My vehicle"
    assert client.delete(path, headers=headers).status_code == 204
    assert client.patch(path, headers=headers, json={"display_name": "Revoked"}).status_code == 404
