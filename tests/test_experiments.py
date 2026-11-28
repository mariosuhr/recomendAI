import json,pickle
import numpy as np
import pytest
pytest.importorskip('pyarrow');pytest.importorskip('scipy');pytest.importorskip('threadpoolctl')
from scipy import sparse
from recomendai.ml.data import partition,Data
from recomendai.ml.models import Popularity,Neighbors
from recomendai.ml.evaluation import top10,evaluate


def test_user_partitions_are_exact_and_repeatable():
    a=partition(263100)
    assert [(a==i).sum() for i in range(3)]==[210480,26310,26310]
    assert np.array_equal(a,partition(263100))


def test_top10_excludes_context_and_has_stable_ties():
    assert top10(np.ones(20),np.array([0,1])).tolist()==list(range(2,12))
    assert top10(np.ones(2),np.array([0,1])).tolist()==[]


def test_neighbors_match_reference_formula():
    from recomendai.ml.item_item import ItemItemCF
    import pandas as pd
    rng=np.random.default_rng(42)
    ratings=rng.integers(1,6,size=(40,10)).astype('float32')
    R=sparse.csr_matrix(ratings)
    rows=[(u+1,i+1,float(ratings[u,i])) for u in range(40) for i in range(10)]
    ref=ItemItemCF(k=50,shrinkage=25,n_items=10).fit(pd.DataFrame(rows,columns=['user_id','item_id','rating']))
    model=Neighbors(R,k=10).fit(block=3)
    assert np.allclose(model.mu,ref.mu)
    assert np.allclose(model.bu,ref.bu,atol=1e-5)
    assert np.allclose(model.bi,ref.bi,atol=1e-5)
    assert np.allclose(model.graph.toarray(),ref.sim,atol=1e-5)
    ids=np.arange(5);values=ratings[0,:5]
    result=model.score(ids,values)
    assert np.isfinite(result).all()
    assert np.allclose(pickle.loads(pickle.dumps(model)).score(ids,values),result)


def test_rare_movies_share_fallback():
    R=sparse.csr_matrix(np.vstack([np.ones((30,2))*4,np.zeros((1,2))]))
    R=sparse.hstack([R,sparse.csr_matrix(([.5],([0],[0])),shape=(31,1))],format='csr')
    model=Neighbors(R).fit()
    pop=Popularity(R)
    assert not model.eligible[2]
    assert model.score(np.array([0]),np.array([4.]))[2]==pytest.approx(pop.fallback[2])


def test_foldin_and_checkpoint(tmp_path):
    torch=pytest.importorskip('torch')
    from recomendai.ml.models import Factorization
    torch.set_num_threads(2)
    R=sparse.csr_matrix(np.ones((30,4),dtype='float32')*4)
    model=Factorization(R,factors=4)
    model.step(np.arange(20),np.arange(20)%4,np.ones(20)*4)
    model.export_factors()
    scores=model.score(np.array([0,1]),np.array([.5,5]))
    assert np.isfinite(scores).all()
    p=tmp_path/'state.pt';model.checkpoint(p)
    copy=Factorization(R,factors=4);copy.resume(p);copy.export_factors()
    assert np.allclose(copy.score(np.array([0,1]),np.array([.5,5])),scores)


def test_gate_blocks_incomplete_or_excessive_benchmark():
    from recomendai.ml.experiment import gate
    row={'training_estimate_s':15000,'evaluation_estimate_s':10}
    result=gate({'popularity':row,'item':row,'cpu':row,'cuda':{'failed':True}})
    assert not result['allowed'] and any('4h' in x for x in result['reasons'])


def test_episodes_never_reveal_queries():
    data=object.__new__(Data)
    data.R=sparse.csr_matrix(np.ones((10,30),dtype='uint8')*9)
    data.splits=np.array([0]*8+[1,2])
    for user,ids,ratings,hidden,truth in data.episodes(1):
        assert user==8 and not set(ids)&set(hidden)
        assert len(ids)==24 and len(hidden)==6
        assert (ratings==4.5).all() and (truth==4.5).all()


def test_metrics_with_known_ranking():
    import pandas as pd
    class Fixture:
        splits=np.array([1])
        catalog=pd.DataFrame({'genres':[['Drama']]*10,'year':[2024]*10})
        def episodes(self,*args):
            yield 0,np.arange(5),np.ones(5)*4,np.arange(5,10),np.ones(5)*5
    class Perfect:
        name='perfect';eligible=np.ones(10,dtype=bool)
        def score(self,*args):return np.arange(10,dtype=float)/2+.5
    result,_=evaluate(Perfect(),Fixture())
    assert result['ndcg10']==pytest.approx(1)
    assert result['recall10']==pytest.approx(1)
    assert result['catalog_coverage']==.5
    assert result['users_with_relevant_queries']==1


def test_training_checkpoint_resumes_best_state(tmp_path):
    pytest.importorskip('torch')
    from recomendai.ml.models import Factorization
    R=sparse.csr_matrix(np.ones((30,4),dtype='float32')*4)
    checkpoint=str(tmp_path/'state.pt')
    first=Factorization(R,factors=4).fit(R,lambda m:1.,checkpoint,epochs=1,batch=64)
    resumed=Factorization(R,factors=4).fit(R,lambda m:0.,checkpoint,epochs=2,batch=64)
    assert np.allclose(first.Q,resumed.Q)
    assert resumed.epoch==2


def test_supervisor_enforces_wall_timeout(tmp_path):
    pytest.importorskip('psutil')
    from recomendai.ml.experiment import supervised
    result=supervised(['--action','bench','--kind','gpu_probe'],tmp_path/'timeout.json',seconds=.01)
    assert result['failed'] and result['reason']=='Wall-time budget exceeded'


def test_gate_accepts_a_complete_small_budget():
    from recomendai.ml.experiment import gate
    row={'training_estimate_s':10,'evaluation_estimate_s':10,'seconds':1}
    result=gate({'popularity':row,'item':row,'cpu':row,'cuda':{'failed':True}})
    assert result['allowed'] and result['device']=='cpu'


def test_twenty_percent_cohort_preserves_user_histories_and_splits():
    data=object.__new__(Data)
    data.R=sparse.csr_matrix(np.ones((1000,30),dtype='uint8')*9)
    data.splits=partition(1000)
    original=data.splits.copy()
    chosen=data.training_users(fraction=.2)
    assert len(chosen)==160 and (data.splits[chosen]==0).all()
    assert np.array_equal(chosen,data.training_users(fraction=.2))
    assert set(data.training_users(pilot=True,fraction=.2))<=set(chosen)
    assert data.train(fraction=.2).nnz==160*30
    assert np.array_equal(data.splits,original)
    assert data.training_summary(fraction=.2)['split_sha256']==data.training_summary()['split_sha256']
    with pytest.raises(ValueError):data.training_users(fraction=0)


def test_compact_neighbors_preserve_catalog_ids_and_resume(tmp_path):
    rng=np.random.default_rng(42)
    ratings=rng.integers(1,6,size=(40,8)).astype('float32')
    ratings[1:,1]=0;ratings[2:,5]=0
    model=Neighbors(sparse.csr_matrix(ratings),k=8)
    assert model.E.shape==(40,6)
    assert model.collaborative_ids.tolist()==[0,2,3,4,6,7]
    expected=model.block(model.collaborative_ids).toarray()
    model.fit(block=2,checkpoint=tmp_path)
    assert np.allclose(model.graph.toarray()[model.collaborative_ids],expected)
    assert model.graph[[1,5]].nnz==0 and model.graph[:,[1,5]].nnz==0
    copy=Neighbors(sparse.csr_matrix(ratings),k=8).fit(block=2,checkpoint=tmp_path)
    assert np.allclose(copy.graph.toarray(),model.graph.toarray())
    assert np.load(tmp_path/'supported_ids.npy').tolist()==[0,2,3,4,6,7]


def test_vectorized_neighbor_scoring_matches_strongest_fifty_rule():
    rng=np.random.default_rng(47)
    model=Neighbors(sparse.csr_matrix(rng.uniform(.5,5,size=(30,80)).astype('float32')))
    graph=rng.uniform(0,1,size=(80,80)).astype('float32');graph[graph<.4]=0
    model.graph=sparse.csc_matrix(graph)
    ids=np.arange(75);ratings=rng.uniform(.5,5,size=len(ids))
    bu=float(np.sum(ratings-model.mu-model.bi[ids])/(len(ids)+15))
    reference=model.mu+bu+model.bi.copy();residual=ratings-model.mu-bu-model.bi[ids]
    w=model.graph[:,ids].tocsr()
    for row in range(80):
        a,b=w.indptr[row:row+2];weights=w.data[a:b];cols=w.indices[a:b]
        top=np.argsort(-weights,kind='stable')[:50]
        reference[row]+=np.dot(weights[top],residual[cols[top]])/weights[top].sum()
    assert np.allclose(model.score(ids,ratings),reference,atol=1e-6)


def test_frozen_selection_prevents_restart_of_training(tmp_path,monkeypatch):
    from recomendai.ml import experiment
    reports=tmp_path/'reports';reports.mkdir();(reports/'selection.json').write_text('{}')
    def forbidden(*args,**kwargs):raise AssertionError('Frozen experiment must not prepare or train again')
    monkeypatch.setattr(experiment,'prepare',forbidden)
    with pytest.raises(RuntimeError,match='Selection is frozen'):experiment.run(tmp_path)
    assert list(reports.iterdir())==[reports/'selection.json']


def test_recovery_skips_finished_tests_without_retraining(tmp_path,monkeypatch):
    import importlib.util
    from pathlib import Path
    spec=importlib.util.spec_from_file_location('resume_frozen_tests',Path(__file__).resolve().parents[1]/'scripts/resume_frozen_tests.py')
    recovery=importlib.util.module_from_spec(spec);spec.loader.exec_module(recovery)
    reports=tmp_path/'reports';reports.mkdir()
    selected={'winner':'factorization','finalists':[{'model':k} for k in ['popularity','item_item','factorization']]}
    frozen=json.dumps(selected);(reports/'selection.json').write_text(frozen)
    (tmp_path/'data_reference.json').write_text(json.dumps({'path':str(tmp_path/'data')}))
    (tmp_path/'data_summary.json').write_text('{}')
    for kind in ['popularity','item','factorization']:
        folder=tmp_path/'final'/kind;folder.mkdir(parents=True);(folder/'model.pkl').write_bytes(b'unchanged-model')
        (reports/f'test_{kind}.json').write_text('{}')
        (reports/f'test_{kind}.users.json').write_text('[]')
    def forbidden(*args,**kwargs):raise AssertionError('Finished tests must not run twice')
    monkeypatch.setattr(recovery,'supervised',forbidden)
    result=recovery.resume(tmp_path)
    assert result['winner']=='factorization' and result['recovered_after_server_restart']
    assert (reports/'selection.json').read_text()==frozen
    record=json.loads((reports/'recovery.json').read_text())
    assert record['skipped_tests']==['popularity','item','factorization'] and record['new_tests']==[]
    assert recovery.resume(tmp_path)==result
