"""Regressions for current structures and a freshly installed project."""
import json

import pytest
import trimesh
from fastapi.testclient import TestClient

from tests import smoke_test


def install_smoke_responses(monkeypatch, scans, model=None):
    def response(url, **kwargs):
        if url.endswith('/health'):
            return {'status': 'ok'}
        if url.endswith('/library'):
            return {'scans': scans}
        if '/model/' in url:
            return model
        raise AssertionError(url)
    monkeypatch.setattr(smoke_test, 'json_from', response)
    monkeypatch.setattr(smoke_test, 'fetch', lambda *a, **k: (b'glTF', 'model/gltf-binary'))


def test_fresh_install_smoke_checks_services_without_requiring_private_scans(monkeypatch):
    install_smoke_responses(monkeypatch, [])
    assert smoke_test.check_backend('http://local', None, False) is None
    with pytest.raises(RuntimeError, match='completed model is required'):
        smoke_test.check_backend('http://local', None, False, require_model=True)


def test_smoke_rejects_malformed_library_instead_of_treating_it_as_empty(monkeypatch):
    monkeypatch.setattr(smoke_test, 'json_from', lambda url: {'status': 'ok'} if url.endswith('/health') else {})
    with pytest.raises(RuntimeError, match='invalid scan list'):
        smoke_test.check_backend('http://local', None, False)


def test_defined_structure_does_not_require_photogrammetry_camera_counts(monkeypatch):
    model = {'format': 'glb', 'url': '/models/room/model.glb',
             'capture_evidence': {'analysis_recommended': False, 'guidance': 'Fitted structure'}}
    install_smoke_responses(monkeypatch, [{'id': 'room', 'has_scene_analysis': False}], model)
    assert smoke_test.check_backend('http://local', 'room', False) == 'room'
    with pytest.raises(RuntimeError, match='persisted scene analysis'):
        smoke_test.check_backend('http://local', 'room', True)


def test_camera_capture_with_partial_counts_is_still_rejected(monkeypatch):
    model = {'format': 'glb', 'url': '/models/room/model.glb',
             'capture_evidence': {'registered_views': 12, 'registration_ratio': .8}}
    install_smoke_responses(monkeypatch, [{'id': 'room'}], model)
    with pytest.raises(RuntimeError, match='camera-view counts'):
        smoke_test.check_backend('http://local', 'room', False)


def test_library_distinguishes_structures_and_does_not_link_missing_versions(tmp_path, monkeypatch):
    from backend.app import main
    monkeypatch.setenv('SPATIALMIND_AUTH_REQUIRED', '0')
    monkeypatch.setattr(main, 'MODEL_DIR', tmp_path)
    for name, metadata, layout in [
        ('capture', {'structural_model_id': 'structure'}, False),
        ('structure', {'quality': 'automatic-structure-v4'}, True),
        ('orphan', {'structural_model_id': 'missing'}, False),
        ('unsafe', {'structural_model_id': '../outside'}, False),
    ]:
        folder = tmp_path/name
        folder.mkdir()
        trimesh.creation.box().export(folder/'model.glb')
        (folder/'reconstruction.json').write_text(json.dumps(metadata))
        if layout:
            (folder/'room-layout.json').write_text('{}')
    with TestClient(main.app) as client:
        result = client.get('/library')
        assert result.status_code == 200
        scans = {item['id']: item for item in result.json()['scans']}
        assert scans['capture']['structural_model_id'] == 'structure'
        assert scans['structure']['has_structure'] is True
        assert 'Defined room structure' in scans['structure']['summary']
        assert scans['orphan']['structural_model_id'] is None
        assert scans['unsafe']['structural_model_id'] is None
