def test_authentication_and_pairing_have_typed_openapi(app):
    schema = app.openapi()
    expected = {
        ("/v1/auth/login", "post", "200"): "TokenPair",
        ("/v1/auth/refresh", "post", "200"): "TokenPair",
        ("/v1/me", "get", "200"): "Account",
        ("/v1/pairings", "post", "201"): "PairingStarted",
        ("/v1/pairings/{pairing_id}", "get", "200"): "PairingStatus",
        ("/v1/pairings/{pairing_id}/confirm", "post", "201"): "PairedVehicle",
        ("/v1/device/rotate", "post", "200"): "DeviceCredential",
    }
    for (path, method, status), model in expected.items():
        response = schema["paths"][path][method]["responses"][status]
        assert response["content"]["application/json"]["schema"] == {
            "$ref": f"#/components/schemas/{model}"
        }
    for path, method in (
        ("/v1/me", "get"),
        ("/v1/vehicles", "get"),
        ("/v1/pairings/{pairing_id}", "get"),
        ("/v1/pairings/{pairing_id}/confirm", "post"),
        ("/v1/device/rotate", "post"),
    ):
        assert schema["paths"][path][method]["security"] == [{"HTTPBearer": []}]
