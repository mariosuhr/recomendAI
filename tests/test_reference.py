"""Optional offline regression against the original item-item notebook."""
import os
import zipfile
import numpy as np
import pytest
from recomendai.ml.item_item import ItemItemCF

DATASET = os.getenv('MOVIELENS_ZIP')
pytestmark = pytest.mark.skipif(not DATASET,reason='Set MOVIELENS_ZIP to run reference regression')

def test_item_item_reference():
    pd = pytest.importorskip("pandas")
    columns = ['user_id', 'item_id', 'rating', 'timestamp']
    with zipfile.ZipFile(DATASET) as archive:
        with archive.open('ml-100k/u1.base') as source:
            train = pd.read_csv(source, sep='\t', names=columns)
        with archive.open('ml-100k/u1.test') as source:
            test = pd.read_csv(source, sep='\t', names=columns)
        n_items = len(archive.read('ml-100k/u.item').splitlines())
    fitted = ItemItemCF(k=50, shrinkage=25, n_items=n_items).fit(train)
    scores, _ = fitted.predict(test)
    assert np.sqrt(np.mean((test.rating.to_numpy() - scores) ** 2)) == pytest.approx(.9410394212638097, abs=1e-12)
