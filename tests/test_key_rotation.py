"""Access key rotation."""

from sika_x7_agent.api.key_rotation import AccessKey


def test_rotate_replaces_key_and_survives_restart(tmp_path):
    path = tmp_path / "k.json"
    ak = AccessKey("env-key", configured="env-key", path=path)
    new = ak.rotate()
    assert ak.matches(new) and not ak.matches("env-key")
    assert new not in path.read_text()
    assert path.stat().st_mode & 0o777 == 0o600
    again = AccessKey("env-key", configured="env-key", path=path)
    assert again.matches(new) and not again.matches("env-key")


def test_changing_configured_key_recovers_and_discards(tmp_path):
    path = tmp_path / "k.json"
    new = AccessKey("a", configured="a", path=path).rotate()
    changed = AccessKey("b", configured="b", path=path)
    assert changed.matches("b") and not changed.matches(new)
    assert not AccessKey("a", configured="a", path=path).matches(new)


def test_auto_generated_key_keeps_rotation_across_boots(tmp_path):
    path = tmp_path / "k.json"
    new = AccessKey("boot-1", path=path).rotate()
    assert AccessKey("boot-2", path=path).matches(new)


def test_unsaved_key_is_not_activated(tmp_path):
    ak = AccessKey("env-key", path=tmp_path / "missing" / "k.json")
    try:
        ak.rotate()
    except OSError:
        pass
    assert ak.matches("env-key")


def test_rejects_empty_and_non_ascii():
    ak = AccessKey("env-key")
    assert not ak.matches("") and not ak.matches("clé")


def test_rotate_endpoint_swaps_the_accepted_key():
    from fastapi.testclient import TestClient

    from sika_x7_agent.api.app import create_app
    from tests.test_api import API_KEY, auth_headers, build_service

    with TestClient(create_app(build_service(), api_key=API_KEY)) as c:
        assert c.post("/api/key/rotate").status_code == 401
        new = c.post("/api/key/rotate", headers=auth_headers()).json()["access_key"]
        assert c.get("/api/status", headers=auth_headers()).status_code == 401
        assert c.get("/api/status", headers={"X-API-Key": new}).status_code == 200
