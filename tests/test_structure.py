"""Compatibility checks for the responsibility-based package layout."""
from io import BytesIO
import pytest
from recomendai.ml.serialization import load_trained_model


@pytest.mark.parametrize('module,name', [
    ('recomendai.ml_models', 'Popularity'),
    ('recomendai.ml_models', 'Neighbors'),
    ('recomendai.ml_models', 'Factorization'),
    ('recomendai.cf', 'ItemItemCF'),
])
def test_legacy_pickle_class_references(module, name):
    if module == 'recomendai.ml_models':
        pytest.importorskip("scipy")
    # Protocol 0 GLOBAL records encode the module path used by existing artifacts.
    payload = f'c{module}\n{name}\n.'.encode()
    cls = load_trained_model(BytesIO(payload))
    assert cls.__name__ == name
    assert cls.__module__.startswith('recomendai.ml.')
