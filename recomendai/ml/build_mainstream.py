"""Package a validation-confirmed inference policy without changing trained weights."""
import argparse
import json
from pathlib import Path
import tempfile
import numpy as np
from recomendai.recommendation.candidate_policy import CandidatePolicy
from recomendai.ml.enrich_catalog import enrich_bundle, file_sha256
from recomendai.recommendation.factorization import FactorizationModel, catalog_digest


def require(condition, message):
    if not condition:
        raise ValueError(message)


def report_pair(path):
    path=Path(path)
    config_path=path.with_name(path.stem+'_config.json')
    report=json.loads(path.read_text(encoding='utf8'))
    require(report['config']==json.loads(config_path.read_text(encoding='utf8')), 'Report/config mismatch')
    return report,config_path


def build_mainstream(source='artifacts/letterboxd-factorization',
                     catalog='experiments/letterboxd-v1/data/catalog.parquet',
                     pilot='reports/mainstream/foldin_pilot_v2.json',
                     confirmation='reports/mainstream/foldin_confirmation_v3.json',
                     mask='reports/mainstream/foldin_candidate_mask_v3.npy',
                     output='artifacts/letterboxd-factorization-mainstream-v3',
                     allow_policy_revision=False):
    source,catalog,pilot,confirmation,mask,output=map(Path,(source,catalog,pilot,confirmation,mask,output))
    require(not output.exists(), 'Output already exists; choose a new bundle directory')
    selection,selection_config=report_pair(pilot)
    confirmed,confirmed_config=report_pair(confirmation)
    pc,cc=selection['config'],confirmed['config']
    chosen=float(selection['chosen_lambda'])
    require(np.isfinite(chosen) and chosen>0, 'Invalid selected regularization')
    require(pc['phase']=='selection' and cc['phase']=='confirmation', 'Expected selection and confirmation phases')
    require(pc['split']==cc['split']==1 and not pc['test_split_evaluated'] and not cc['test_split_evaluated'], 'Validation split only')
    require(pc['skipped_selection_episodes']==0 and cc['skipped_selection_episodes']==selection['runtime']['completed_episodes'], 'Confirmation must skip exactly the selection prefix')
    require(cc['fixed_confirmation_lambda']==chosen==confirmed['chosen_lambda'], 'Confirmation must use the fixed selected lambda')
    require(not selection['runtime']['stopped_by_budget'] and not confirmed['runtime']['stopped_by_budget'] and confirmed['runtime']['completed_episodes']>0, 'Incomplete validation run')
    require(pc['seed']==cc['seed'] and pc['episode_order_seed']==cc['episode_order_seed'] and pc['protocol']==cc['protocol'], 'Episode protocol mismatch')
    origin=cc.get('selection_origin')
    if allow_policy_revision:
        require(isinstance(origin,dict) and bool(origin.get('reason','').strip()), 'Policy revision requires recorded selection origin and reason')
        for key,path in (('report',pilot),('config',selection_config)):
            require(origin.get(key)=={'path':str(path),'sha256':file_sha256(path)}, 'Selection origin path/checksum mismatch')
        require(origin.get('chosen_lambda')==chosen, 'Selection origin lambda mismatch')
    else:
        require(origin is None, 'Explicit policy revision permission required')
        require(pc['candidate_provenance']==cc['candidate_provenance'], 'Candidate provenance mismatch')
    result=confirmed['results'][str(chosen)]
    require(result['eligible_ndcg_paired_delta_95ci'][0]>0 and result['eligible_recall_paired_delta_95ci'][0]>0, 'Confirmation ranking guardrail failed')
    base=json.loads((source/'metadata.json').read_text(encoding='utf8'))
    require(chosen in pc['lambdas'] and cc['lambdas']==[base['reg'],chosen], 'Confirmation must evaluate only the training baseline and selected lambda')
    require(cc['training_lambda']==pc['training_lambda'], 'Training baseline mismatch')
    weights_sha=file_sha256(source/'model.npz')
    mask_sha=file_sha256(mask)
    project=Path(__file__).resolve().parents[2]
    # Historical pilot bytes are bound above. Only current confirmation must
    # match the revised classifier/mask/evaluator; selection protocol stays fixed.
    for config in (pc,cc):
        require(weights_sha==config['artifact_weights_sha256']==base['weights_sha256'], 'Weights checksum mismatch')
        require(base['reg']==config['training_lambda'], 'Training regularization mismatch')
    for config in ((cc,) if allow_policy_revision else (pc,cc)):
        provenance=config['candidate_provenance']
        require(mask_sha==config['candidate_mask_sha256'], 'Candidate mask checksum mismatch')
        require(base['catalog_sha256']==provenance['input_artifact_catalog_sha256'], 'Source catalog checksum mismatch')
        require(file_sha256(catalog)==provenance['catalog_parquet_sha256'], 'Catalog snapshot checksum mismatch')
        require(provenance['overrides'] is None and provenance['mask_recomputed_equal'], 'Unsupported candidate provenance')
        for filename,key in (('recomendai/ml/enrich_catalog.py','enrichment_code_sha256'),('recomendai/recommendation/candidate_policy.py','candidate_policy_code_sha256')):
            require(file_sha256(project/filename)==provenance[key], 'Candidate code checksum mismatch')
        require(file_sha256(project/'scripts/evaluate_foldin.py')==config['evaluator_code_sha256'], 'Evaluator checksum mismatch')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent,prefix='.mainstream-build-') as folder:
        stage=Path(folder)/'bundle'
        enrich_bundle(source=source,catalog=catalog,output=stage)
        path=stage/'metadata.json';meta=json.loads(path.read_text(encoding='utf8'))
        actual,diagnostics=CandidatePolicy().evaluate(meta['movies'])
        expected=np.load(mask,allow_pickle=False)
        require(expected.dtype==np.bool_ and np.array_equal(actual,expected), 'Candidate mask values mismatch')
        require(catalog_digest(meta['movies'])==cc['candidate_provenance']['enriched_catalog_sha256'], 'Enriched catalog checksum mismatch')
        require(int(actual.sum())==cc['candidate_count'] and (allow_policy_revision or pc['candidate_count']==cc['candidate_count']), 'Candidate count mismatch')
        require(diagnostics==cc['candidate_provenance']['policy'], 'Candidate diagnostics mismatch')
        require(meta['catalog_enrichment']['classifier_version']==cc['candidate_provenance']['classifier_version'], 'Classifier version mismatch')
        revision=3 if allow_policy_revision else 2
        meta.update(fold_in_reg=chosen,version=base['version']+f'-mainstream-r{chosen:g}-v{revision}',serve_revision=revision)
        meta['inference_validation']={
            'pilot_report':{'path':str(pilot),'sha256':file_sha256(pilot)},
            'pilot_config':{'path':str(selection_config),'sha256':file_sha256(selection_config)},
            'confirmation_report':{'path':str(confirmation),'sha256':file_sha256(confirmation)},
            'confirmation_config':{'path':str(confirmed_config),'sha256':file_sha256(confirmed_config)},
            'candidate_mask_sha256':mask_sha,'enriched_catalog_sha256':catalog_digest(meta['movies']),
            'chosen_by':'validation','test_split_evaluated':False,
            'policy_revision':allow_policy_revision,'selection_origin':origin}
        path.write_text(json.dumps(meta,ensure_ascii=False,separators=(',',':')),encoding='utf8')
        fitted=FactorizationModel(stage)
        require(fitted.fold_in_reg==chosen and fitted.reg==base['reg'], 'Serving regularization mismatch')
        require(file_sha256(stage/'model.npz')==file_sha256(source/'model.npz')==weights_sha, 'Copied weights checksum mismatch')
        require(not output.exists(), 'Output already exists; choose a new bundle directory')
        stage.rename(output)
    return {'output':str(output),'model_version':meta['version'],'fold_in_reg':chosen,
            'weights_sha256':weights_sha,'catalog_sha256':meta['catalog_sha256'],**diagnostics}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name,default in (('source','artifacts/letterboxd-factorization'),('catalog','experiments/letterboxd-v1/data/catalog.parquet'),
                         ('pilot','reports/mainstream/foldin_pilot_v2.json'),('confirmation','reports/mainstream/foldin_confirmation_v3.json'),
                         ('mask','reports/mainstream/foldin_candidate_mask_v3.npy'),('output','artifacts/letterboxd-factorization-mainstream-v3')):
        parser.add_argument('--'+name,default=default)
    parser.add_argument('--allow-policy-revision',action='store_true',help='Permit a candidate-policy revision bound to the recorded original selection hashes')
    print(json.dumps(build_mainstream(**vars(parser.parse_args())),indent=2))


if __name__=='__main__':
    main()
