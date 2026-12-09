"""Serving policy filters outputs, while full-catalog ratings still personalize."""
import hashlib
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from recomendai.api import create_app
from recomendai.recommendation.catalog import Film
from recomendai.recommendation.factorization import FactorizationModel, catalog_digest


@pytest.fixture
def enriched(tmp_path):
    rows=[('history',10,100,False),('short',20,100000,False),
          ('rare',100,9999,False),('concert',110,100000,True),
          ('first',60,10000,False),('second',100,20000,False),
          ('watched',100,30000,False)]
    movies=[{'id':slug,'title':slug.title(),'year':2000,'runtime_minutes':runtime,
             'letterboxd_rating_count':count,'genres':[], 'is_concert':concert,
             'content_kind':'concert' if concert else 'film'}
            for slug,runtime,count,concert in rows]
    np.savez(tmp_path/'model.npz',Q=np.arange(14,dtype='float32').reshape(7,2)/10,
             itembias=np.zeros(7,dtype='float32'),fallback=np.ones(7,dtype='float32')*3,
             count=np.ones(7,dtype=int)*30,mu=3.)
    meta={'format':2,'algorithm':'matrix_factorization','version':'mainstream-test','factors':2,
          'reg':.1,'min_train_support':20,'movies':movies,'catalog_sha256':catalog_digest(movies),
          'weights_sha256':hashlib.sha256((tmp_path/'model.npz').read_bytes()).hexdigest()}
    (tmp_path/'metadata.json').write_text(json.dumps(meta))
    return tmp_path


def film(slug,rating=None):
    return Film('https://letterboxd.com/film/'+slug+'/',slug.title(),2000,rating)


def upload(client,**options):
    return client.post('/api/v1/recommendations',data=options,files={
        'ratings_file':('ratings.csv',b'Name,Year,Rating\nHistory,2000,4.5\n'),
        'watched_file':('watched.csv',b'Name,Year\nWatched,2000\n')})


def test_filters_before_topk_keep_excluded_history_and_deterministic_ties(enriched,monkeypatch):
    model=FactorizationModel(enriched)
    seen=[]
    def score(ids,ratings):
        seen.append((ids.copy(),ratings.copy()))
        return np.array([10.,9.,8.,7.,1.,1.,6.])
    monkeypatch.setattr(model,'score',score)
    with TestClient(create_app(model)) as client:
        result=upload(client,limit='2')
    assert result.status_code==200
    data=result.json()
    assert [m['id'] for m in data['recommendations']]==['first','second']
    assert seen[0][0].tolist()==[0] and seen[0][1].tolist()==[4.5]
    assert data['diagnostics']['ratings_used']==1
    assert len(model.catalog.movies)==7
    filters=data['filters']
    assert filters['profile']=='mainstream'
    assert (filters['min_runtime_minutes'],filters['min_letterboxd_ratings'],filters['exclude_concerts'])==(60,10000,True)
    assert (filters['candidate_total'],filters['candidate_eligible'],filters['candidate_unseen'],filters['candidate_watched'])==(7,3,2,1)


def test_unrestricted_uses_original_scores_and_overrides_are_effective(enriched):
    model=FactorizationModel(enriched)
    films=[film('history',4.5),film('watched')]
    scores=model.score(np.array([0]),np.array([4.5],dtype='float32'))
    expected=sorted(range(1,6),key=lambda i:(-scores[i],i))
    result=model.recommend(films,10,profile='unrestricted')
    assert [m['id'] for m in result['recommendations']]==[model.catalog.movies[i]['id'] for i in expected]
    assert [m['score'] for m in result['recommendations']]==[float(scores[i]) for i in expected]
    with TestClient(create_app(model)) as client:
        data=upload(client,min_runtime_minutes='0',min_letterboxd_ratings='0',exclude_concerts='false').json()
    assert data['filters']['candidate_eligible']==7
    assert len(data['recommendations'])==5


@pytest.mark.parametrize('profile', ['mainstream', 'unrestricted'])
def test_audited_titles_stay_excluded_with_filters_disabled(enriched, profile):
    path = enriched / 'metadata.json'
    metadata = json.loads(path.read_text())
    slugs = (
        'harry-styles-one-night-in-manchester',
        'descendants-2015',
        'one-crazy-summer-a-look-back-at-gravity-falls',
    )
    for index, slug in zip((1, 2, 3), slugs):
        metadata['movies'][index]['id'] = slug
    metadata['catalog_sha256'] = catalog_digest(metadata['movies'])
    path.write_text(json.dumps(metadata))

    with TestClient(create_app(FactorizationModel(enriched))) as client:
        response = upload(client, profile=profile, min_runtime_minutes='0',
                          min_letterboxd_ratings='0', exclude_concerts='false',
                          exclude_extras='false', limit='1', pages='5')

    assert response.status_code == 200
    data = response.json()
    assert {film['id'] for film in data['recommendations']} == {'first', 'second'}
    filters = data['filters']
    assert filters['excluded_by_reason']['audited_exclusion'] == 3
    assert filters['candidate_excluded'] == 3
    assert filters['candidate_eligible'] == 4
    assert filters['candidate_watched'] == 2


def test_empty_candidates_have_counts_and_never_relax(enriched):
    with TestClient(create_app(FactorizationModel(enriched))) as client:
        result=upload(client,min_letterboxd_ratings='1000000000')
    assert result.status_code==200
    data=result.json()
    assert data['recommendations']==[]
    assert data['filters']['candidate_eligible']==data['filters']['candidate_unseen']==0
    assert data['filters']['candidate_excluded']==7
    assert data['filters']['excluded_by_reason']
    assert any('não foram relaxados' in warning for warning in data['warnings'])


def test_mainstream_diversifies_the_rank_before_pagination(enriched, monkeypatch):
    path = enriched / 'metadata.json'
    metadata = json.loads(path.read_text())
    template = dict(metadata['movies'][4])
    star_wars = ['star-wars', 'the-empire-strikes-back', 'return-of-the-jedi']
    collection = ['collection-one', 'collection-two', 'collection-three']
    independent = [f'independent-{number}' for number in range(6)]
    raw_ranking = star_wars + collection + independent
    movies = [metadata['movies'][0]] + [
        dict(template, id=slug, title=slug, genres=['Science Fiction'] if slug in star_wars else [])
        for slug in raw_ranking
    ]
    for movie in movies[4:7]:
        movie['tmdb_collection_id'] = 123
    weights = enriched / 'model.npz'
    size = len(movies)
    np.savez(weights, Q=np.zeros((size, 2)), itembias=np.zeros(size),
             fallback=np.full(size, 3.), count=np.full(size, 30), mu=3.)
    metadata.update(movies=movies, catalog_sha256=catalog_digest(movies),
                    weights_sha256=hashlib.sha256(weights.read_bytes()).hexdigest())
    path.write_text(json.dumps(metadata))
    model = FactorizationModel(enriched)
    scores = np.linspace(4.9, 3., size)
    monkeypatch.setattr(model, 'score', lambda ids, ratings: scores)

    with TestClient(create_app(model)) as client:
        request = {'limit': '3', 'pages': '4'}
        mainstream = upload(client, **request).json()
        unrestricted = upload(client, profile='unrestricted', **request).json()
        narrow = upload(client, genres='Science Fiction', **request).json()

    expected = [star_wars[0], collection[0], independent[0], star_wars[1], collection[1],
                *independent[1:], star_wars[2], collection[2]]
    assert [movie['id'] for movie in mainstream['recommendations']] == expected
    assert [movie['score'] for movie in mainstream['recommendations']] == [
        scores[model.positions[slug]] for slug in expected
    ]
    assert [movie['id'] for movie in unrestricted['recommendations']] == raw_ranking
    assert [movie['id'] for movie in narrow['recommendations']] == star_wars[:1]
    assert any('mesma franquia' in warning for warning in narrow['warnings'])


@pytest.mark.parametrize('options',[{'profile':'unknown'},{'min_runtime_minutes':'-1'},
    {'min_runtime_minutes':'601'},{'min_runtime_minutes':'1.5'},
    {'min_letterboxd_ratings':'1000000001'},{'min_letterboxd_ratings':'-1'},
    {'exclude_concerts':'sometimes'}])
def test_invalid_filter_forms_rejected(enriched,options):
    with TestClient(create_app(FactorizationModel(enriched))) as client:
        assert upload(client,**options).status_code==422


def test_missing_metadata_fails_closed_but_unrestricted_works(enriched):
    path=enriched/'metadata.json';meta=json.loads(path.read_text())
    meta['movies']=[{key:m[key] for key in ('id','title','year')} for m in meta['movies']]
    meta['catalog_sha256']=catalog_digest(meta['movies']);path.write_text(json.dumps(meta))
    model=FactorizationModel(enriched)
    result=model.recommend([film('history',4.5)],10)
    assert result['recommendations']==[]
    assert result['filters']['candidate_eligible']==0
    assert any('Metadados necessários aos filtros' in warning for warning in result['warnings'])
    assert len(model.recommend([film('history',4.5)],10,profile='unrestricted')['recommendations'])==6


def test_fold_in_regularization_is_independent_and_validated(enriched):
    before=FactorizationModel(enriched)
    ids=np.array([0]);ratings=np.array([4.5],dtype='float32')
    path=enriched/'metadata.json';meta=json.loads(path.read_text());meta['fold_in_reg']=100
    path.write_text(json.dumps(meta));after=FactorizationModel(enriched)
    assert after.reg==before.reg==.1 and after.fold_in_reg==100
    assert not np.allclose(before.score(ids,ratings),after.score(ids,ratings))
    meta['fold_in_reg']=0;path.write_text(json.dumps(meta))
    with pytest.raises(ValueError,match='parameters'):FactorizationModel(enriched)


def test_api_rejects_movielens_100k_artifacts(tmp_path, monkeypatch):
    movies=[{'id':1,'title':'History','year':2000},{'id':2,'title':'First','year':2000}]
    (tmp_path/'metadata.json').write_text(json.dumps({'format':1,'version':'legacy','k':1,'reg_user':15,'movies':movies}))
    np.savez(tmp_path/'model.npz',sim=np.array([[0,.5],[.5,0]]),bi=np.zeros(2),mu=3.)
    monkeypatch.setenv('MODEL_DIR', str(tmp_path))
    with pytest.raises(RuntimeError, match='recomendai-export-factorization') as error:
        with TestClient(create_app()):
            pass
    assert isinstance(error.value.__cause__, ValueError)
    assert 'Unsupported factorization artifact' in str(error.value.__cause__)


def test_prediction_clipping_counts_only_unseen_eligible_candidates(enriched,monkeypatch):
    model=FactorizationModel(enriched)
    # Out-of-scale history, filtered candidates and watched movies must not inflate counts.
    monkeypatch.setattr(model,'score',lambda ids,ratings:np.array([99.,99.,99.,99.,6.,.25,99.]))
    with TestClient(create_app(model)) as client:
        data=upload(client,limit='1').json()
    assert [movie['id'] for movie in data['recommendations']]==['first']
    assert data['recommendations'][0]['score']==6.
    assert data['recommendations'][0]['estimated_rating']==5.
    assert data['diagnostics']['raw_scores_outside_scale']==2
    assert data['diagnostics']['estimated_ratings_clipped']==1
    assert any('não representa confiança' in warning for warning in data['warnings'])
    monkeypatch.setattr(model,'score',lambda ids,ratings:np.array([99.,99.,99.,99.,4.,.25,99.]))
    with TestClient(create_app(model)) as client:
        data=upload(client,limit='1').json()
    assert data['diagnostics']['raw_scores_outside_scale']==1
    assert data['diagnostics']['estimated_ratings_clipped']==0
    assert not any('não representa confiança' in warning for warning in data['warnings'])


def test_export_cli_keeps_original_base_output(monkeypatch,capsys):
    from recomendai.ml import export as export_factorization
    outputs=[]
    monkeypatch.setattr(export_factorization,'export_factorization',lambda root,output:outputs.append(output) or {})
    monkeypatch.setattr('sys.argv',['recomendai-export-factorization'])
    export_factorization.main()
    assert outputs==['artifacts/letterboxd-factorization']
    assert capsys.readouterr().out.strip()=='{}'


@pytest.fixture
def packaging_study(enriched,tmp_path):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    from recomendai.ml.enrich_catalog import candidate_movie_attributes,file_sha256,CLASSIFIER_VERSION
    from recomendai.recommendation.candidate_policy import CandidatePolicy
    meta=json.loads((enriched/'metadata.json').read_text())
    rows=[{'film_slug':m['id'],'title':m['title'],'runtime_minutes':m['runtime_minutes'],
           'letterboxd_rating_count':m['letterboxd_rating_count'],'genres':['Music'] if m['is_concert'] else [],'nanogenres':[]}
          for m in meta['movies']]
    catalog=tmp_path/'catalog.parquet';pq.write_table(pa.Table.from_pylist(rows),catalog)
    movies=candidate_movie_attributes(meta['movies'],rows)
    mask,diagnostics=CandidatePolicy().evaluate(movies)
    mask_path=tmp_path/'mask.npy';np.save(mask_path,mask)
    config={'split':1,'test_split_evaluated':False,'seed':42,'episode_order_seed':43,'protocol':'fixed-test-protocol',
            'phase':'selection','skipped_selection_episodes':0,'fixed_confirmation_lambda':None,
            'artifact_weights_sha256':meta['weights_sha256'],'training_lambda':meta['reg'],'lambdas':[meta['reg'],1.],
            'candidate_mask_sha256':file_sha256(mask_path),'candidate_count':int(mask.sum()),
            'evaluator_code_sha256':file_sha256('scripts/evaluate_foldin.py'),
            'candidate_provenance':{'input_artifact_catalog_sha256':meta['catalog_sha256'],
                'catalog_parquet_sha256':file_sha256(catalog),'overrides':None,'mask_recomputed_equal':True,
                'enrichment_code_sha256':file_sha256('recomendai/ml/enrich_catalog.py'),
                'candidate_policy_code_sha256':file_sha256('recomendai/recommendation/candidate_policy.py'),
                'enriched_catalog_sha256':catalog_digest(movies),'policy':diagnostics,'classifier_version':CLASSIFIER_VERSION}}
    paths=[]
    for name in ('pilot','confirmation'):
        current=json.loads(json.dumps(config))
        if name=='confirmation':current.update(phase='confirmation',skipped_selection_episodes=2,fixed_confirmation_lambda=1.)
        report={'config':current,'chosen_lambda':1.,'runtime':{'completed_episodes':2,'stopped_by_budget':False},
                'results':{'1.0':{'eligible_ndcg_paired_delta_95ci':[.1,.2],'eligible_recall_paired_delta_95ci':[.1,.2]}}}
        path=tmp_path/(name+'.json');path.write_text(json.dumps(report));paths.append(path)
        path.with_name(name+'_config.json').write_text(json.dumps(current))
    return {'source':enriched,'catalog':catalog,'pilot':paths[0],'confirmation':paths[1],
            'mask':mask_path,'output':tmp_path/'new-bundle'}


def test_validated_packaging_succeeds_atomically_without_changing_source(packaging_study):
    from recomendai.ml.build_mainstream import build_mainstream
    from recomendai.ml.enrich_catalog import file_sha256
    args=packaging_study;before=file_sha256(args['source']/'metadata.json')
    result=build_mainstream(**args)
    fitted=FactorizationModel(args['output'])
    assert fitted.fold_in_reg==1. and fitted.reg==.1
    assert result['model_version']=='mainstream-test-mainstream-r1-v2'
    assert file_sha256(args['source']/'metadata.json')==before
    assert file_sha256(args['source']/'model.npz')==file_sha256(args['output']/'model.npz')
    assert fitted.metadata['inference_validation']['test_split_evaluated'] is False
    with pytest.raises(ValueError,match='already exists'):build_mainstream(**args)


@pytest.mark.parametrize('corruption',['phase','split','prefix','fixed_lambda','guardrail','weights','code','sidecar','mask_values','confirmation_grid'])
def test_validated_packaging_rejects_unverified_evidence(packaging_study,corruption):
    from recomendai.ml.build_mainstream import build_mainstream
    from recomendai.ml.enrich_catalog import file_sha256
    args=packaging_study;path=args['confirmation'];report=json.loads(path.read_text())
    if corruption=='phase':report['config']['phase']='selection'
    elif corruption=='split':report['config']['split']=2
    elif corruption=='prefix':report['config']['skipped_selection_episodes']=1
    elif corruption=='fixed_lambda':report['config']['fixed_confirmation_lambda']=10.
    elif corruption=='confirmation_grid':report['config']['lambdas']=[.1,10.]
    elif corruption=='guardrail':report['results']['1.0']['eligible_recall_paired_delta_95ci'][0]=-.1
    elif corruption=='weights':report['config']['artifact_weights_sha256']='tampered'
    elif corruption=='code':report['config']['candidate_provenance']['enrichment_code_sha256']='tampered'
    elif corruption=='mask_values':
        actual=np.load(args['mask']);np.save(args['mask'],~actual)
        report['config']['candidate_mask_sha256']=file_sha256(args['mask'])
        pilot=json.loads(args['pilot'].read_text());pilot['config']['candidate_mask_sha256']=file_sha256(args['mask'])
        args['pilot'].write_text(json.dumps(pilot));args['pilot'].with_name('pilot_config.json').write_text(json.dumps(pilot['config']))
    path.write_text(json.dumps(report))
    if corruption!='sidecar':path.with_name('confirmation_config.json').write_text(json.dumps(report['config']))
    else:path.with_name('confirmation_config.json').write_text('{}')
    with pytest.raises(ValueError):build_mainstream(**args)
    assert not args['output'].exists()


def revision_study(args):
    from recomendai.ml.enrich_catalog import file_sha256
    path=args['confirmation'];report=json.loads(path.read_text())
    pilot=args['pilot'];pilot_config=pilot.with_name('pilot_config.json')
    # The selection is historical; its policy, evaluator and mask may differ.
    selection=json.loads(pilot.read_text())
    selection['config']['candidate_provenance']['enrichment_code_sha256']='historic-code'
    selection['config']['candidate_mask_sha256']='historic-mask'
    selection['config']['evaluator_code_sha256']='historic-evaluator'
    pilot.write_text(json.dumps(selection));pilot_config.write_text(json.dumps(selection['config']))
    report['config']['selection_origin']={
        'report':{'path':str(pilot),'sha256':file_sha256(pilot)},
        'config':{'path':str(pilot_config),'sha256':file_sha256(pilot_config)},
        'reason':'bounded candidate policy correction; fixed original lambda', 'chosen_lambda':1.}
    path.write_text(json.dumps(report));path.with_name('confirmation_config.json').write_text(json.dumps(report['config']))
    return args


def test_policy_revision_binds_historical_selection_and_current_confirmation(packaging_study):
    from recomendai.ml.build_mainstream import build_mainstream
    args=revision_study(packaging_study)
    with pytest.raises(ValueError,match='Explicit policy revision'):
        build_mainstream(**args)
    result=build_mainstream(**args,allow_policy_revision=True)
    assert result['model_version']=='mainstream-test-mainstream-r1-v3'
    assert FactorizationModel(args['output']).metadata['inference_validation']['policy_revision'] is True


@pytest.mark.parametrize('corruption', ['report_hash','config_hash','origin_path','origin_lambda','reason','current_code','current_evaluator','current_mask','seed','protocol','weights'])
def test_policy_revision_rejects_tampering(packaging_study,corruption):
    from recomendai.ml.build_mainstream import build_mainstream
    args=revision_study(packaging_study)
    path=args['confirmation'];report=json.loads(path.read_text());config=report['config'];origin=config['selection_origin']
    if corruption=='report_hash':origin['report']['sha256']='tampered'
    elif corruption=='config_hash':origin['config']['sha256']='tampered'
    elif corruption=='origin_path':origin['report']['path']='another-pilot.json'
    elif corruption=='origin_lambda':origin['chosen_lambda']=10.
    elif corruption=='reason':origin['reason']=' '
    elif corruption=='current_code':config['candidate_provenance']['enrichment_code_sha256']='historic-code'
    elif corruption=='current_evaluator':config['evaluator_code_sha256']='historic-evaluator'
    elif corruption=='current_mask':config['candidate_mask_sha256']='historic-mask'
    elif corruption=='seed':config['seed']=99
    elif corruption=='protocol':config['protocol']='different'
    elif corruption=='weights':config['artifact_weights_sha256']='different'
    path.write_text(json.dumps(report));path.with_name('confirmation_config.json').write_text(json.dumps(config))
    with pytest.raises(ValueError):build_mainstream(**args,allow_policy_revision=True)
    assert not args['output'].exists()


def test_discovery_filters_before_topk_and_genre_options(enriched, monkeypatch):
    model = FactorizationModel(enriched)
    model.catalog.by_id['history']['genres'] = ['Drama']
    model.catalog.by_id['first']['genres'] = ['Drama']
    model.catalog.by_id['second']['genres'] = ['Comedy']
    contexts = []
    def score(ids, ratings):
        contexts.append(ids.tolist())
        return np.array([10., 9., 8., 7., 1., 2., 6.])
    monkeypatch.setattr(model, 'score', score)
    with TestClient(create_app(model)) as client:
        assert client.get('/api/v1/genres').json() == ['Comedy', 'Drama']
        result = upload(client, max_letterboxd_ratings='20000', genres=['Drama'])
        assert result.status_code == 200
        data = result.json()
        assert [m['id'] for m in data['recommendations']] == ['first']
        assert contexts == [[0]]
        assert data['filters']['max_letterboxd_ratings'] == 20000
        assert data['filters']['genres'] == ['Drama']
        multiple = upload(client, genres=['Drama', 'Comedy'], max_letterboxd_ratings='20000')
        assert multiple.status_code == 200
        assert [m['id'] for m in multiple.json()['recommendations']] == ['second', 'first']
        assert multiple.json()['filters']['genres'] == ['Drama', 'Comedy']
        assert upload(client, max_letterboxd_ratings='9999').status_code == 422
        assert upload(client, profile='unrestricted', max_letterboxd_ratings='0').status_code == 200
        assert upload(client, min_letterboxd_ratings='0', max_letterboxd_ratings='0').status_code == 200
        assert upload(client, genres=['not-a-genre']).status_code == 422
        assert upload(client, max_letterboxd_ratings='-1').status_code == 422


def test_prepared_pages_keep_ranking_and_validate_page_limit(enriched):
    with TestClient(create_app(FactorizationModel(enriched))) as client:
        original = upload(client, limit='2').json()
        prepared = upload(client, limit='1', pages='2')
        assert prepared.status_code == 200
        assert prepared.json() == original
        assert len(upload(client, limit='1').json()['recommendations']) == 1
        assert upload(client, pages='0').status_code == 422
        assert upload(client, pages='6').status_code == 422
        assert upload(client, limit='51', pages='5').status_code == 422
