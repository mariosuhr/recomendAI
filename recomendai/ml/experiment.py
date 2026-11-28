"""Offline experiment supervisor. A failed resource gate prevents full training."""
import argparse,itertools,json,os,pickle,subprocess,sys,time
from pathlib import Path
import numpy as np
from scipy import sparse
from .serialization import load_trained_model
from threadpoolctl import threadpool_limits
from recomendai.ml.data import Data,prepare,dump
from recomendai.ml.models import Popularity,Neighbors,Factorization
from recomendai.ml.evaluation import evaluate,top10

ROOT=Path('experiments/letterboxd-v1')

def save_model(path,model):
    with open(path,'wb') as f:pickle.dump(model,f,pickle.HIGHEST_PROTOCOL)

def gpu_probe():
    import torch
    torch.set_num_threads(8)
    report={'torch':torch.__version__,'hip':torch.version.hip,'available':torch.cuda.is_available()}
    if report['available']:
        torch.cuda.set_per_process_memory_fraction(.75)
        net=torch.nn.Embedding(1000,64,device='cuda');opt=torch.optim.Adam(net.parameters())
        for _ in range(3):opt.zero_grad();loss=net(torch.arange(100,device='cuda')).square().mean();loss.backward();opt.step()
        torch.cuda.synchronize()
        report.update(device=torch.cuda.get_device_name(),functional=True)
    else:report['functional']=False
    return report

def benchmark(kind,data,out,item_fraction=1.):
    import resource
    start=time.monotonic();fraction=item_fraction if kind=='item' else 1.
    R=data.train(fraction=fraction);report={'kind':kind,'train_rows':R.nnz,'users':R.shape[0],'items':R.shape[1],
        'training_data':data.training_summary(fraction=fraction,matrix=R)}
    if kind=='gpu_probe':return gpu_probe()
    if kind=='item':
        print('Computing regularized biases and sparse residuals',flush=True)
        model=Neighbors(R)
        print('Biases ready; measuring similarity blocks',flush=True)
        eligible=np.flatnonzero(model.eligible);order=eligible[np.argsort(model.count[eligible])]
        blocks=[];graphs=[]
        for group in np.array_split(order,3):
            ids=group[np.linspace(0,len(group)-1,min(32,len(group)),dtype=int)]
            t=time.monotonic();graphs.append(model.block(ids,k=200));blocks.append({'items':len(ids),'seconds':time.monotonic()-t,'stratum_items':len(group)})
            print('Block measured:',blocks[-1],flush=True)
            if out:dump(str(out)+'.progress.json',{'blocks':blocks,'elapsed_s':time.monotonic()-start})
        estimate=sum(b['seconds']/b['items']*b['stratum_items'] for b in blocks)
        # Timing-only replicated graph: preserves measured neighbor sparsity and
        # tests full-size scoring. These scores MUST NOT be reported as accuracy.
        sample=sparse.vstack(graphs,format='csr')
        print('Measuring scoring with a timing-only replicated graph',flush=True)
        compact=sparse.vstack([sample]*(len(eligible)//sample.shape[0]+1),format='csr')[:len(eligible)].tocoo()
        model.graph=sparse.csc_matrix((compact.data,(eligible[compact.row],compact.col)),shape=(len(model.count),len(model.count)))
        ev,_=evaluate(model,data,limit=500)
        report['evaluation_estimate_s']=ev['seconds']/max(1,ev['users_with_context'])*int((data.splits==1).sum())*2
        report['evaluation_timing_method']='Replicated stratified sample graph; timing only, no quality claim; x2 margin'
        report.update(blocks=blocks,training_estimate_s=estimate*1.5,uncertainty='stratified block extrapolation x1.5; not a training result')
    elif kind in ['cpu','cuda']:
        import torch
        torch.set_num_threads(8)
        if kind=='cuda':
            if not torch.cuda.is_available():raise RuntimeError('GPU unavailable')
            torch.cuda.set_per_process_memory_fraction(.75)
        profiles=[]
        for factors in [64,128]:
            model=Factorization(R,device=kind,factors=factors)
            rng=np.random.default_rng(42);positions=rng.integers(R.nnz,size=min(2_000_000,R.nnz))
            u=np.searchsorted(R.indptr,positions,side='right')-1;i=R.indices[positions];r=R.data[positions]
            batch=min(65536,len(u));steps=0;processed=0
            for _ in range(3):model.step(u[:batch],i[:batch],r[:batch])
            if kind=='cuda':torch.cuda.synchronize();torch.cuda.reset_peak_memory_stats()
            t=time.monotonic()
            while time.monotonic()-t<30:
                pos=(steps*batch)%len(u);end=min(pos+batch,len(u));model.step(u[pos:end],i[pos:end],r[pos:end]);processed+=end-pos;steps+=1
                if kind=='cuda':torch.cuda.synchronize()
            duration=time.monotonic()-t
            model.export_factors();ev,_=evaluate(model,data,limit=500)
            rate=processed/duration
            profiles.append({'factors':factors,'ratings_per_second':rate,'batch':batch,
                'training_estimate_s':R.nnz*20/rate*1.5,
                'evaluation_estimate_s':ev['seconds']/max(1,ev['users_with_context'])*int((data.splits==1).sum())*1.5,
                'peak_vram_bytes':torch.cuda.max_memory_allocated() if kind=='cuda' else 0,
                'evaluation_purpose':'Timing only; partial benchmark training, no model quality claim'})
            del model
            if kind=='cuda':torch.cuda.empty_cache()
        report.update(profiles=profiles,training_estimate_s=max(p['training_estimate_s'] for p in profiles),
                      evaluation_estimate_s=max(p['evaluation_estimate_s'] for p in profiles),
                      peak_vram_bytes=max(p['peak_vram_bytes'] for p in profiles))
    elif kind=='popularity':
        model=Popularity(R);fit=time.monotonic()-start;ev,_=evaluate(model,data,limit=500)
        report.update(training_estimate_s=fit,evaluation_estimate_s=ev['seconds']/max(1,ev['users_with_context'])*int((data.splits==1).sum())*1.5,evaluation_sample=ev)
    report['peak_rss_bytes']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    report['seconds']=time.monotonic()-start
    return report

def train_one(data,kind,params,device,folder,pilot=False,item_fraction=1.):
    import torch
    torch.set_num_threads(8)
    if kind=='factorization' and device=='cuda':torch.cuda.set_per_process_memory_fraction(.75)
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    fraction=item_fraction if kind=='item' else 1.
    R=data.train(pilot,fraction=fraction);started=time.monotonic()
    training_data=data.training_summary(pilot,fraction,R)
    config={'kind':kind,'params':params,'pilot':pilot,'source':data.manifest['source'],'shape':R.shape,'training_data':training_data}
    config=json.loads(json.dumps(config))
    configpath=folder/'configuration.json'
    if configpath.exists() and json.loads(configpath.read_text())!=config:raise ValueError('Checkpoint configuration mismatch')
    dump(configpath,config)
    if kind=='popularity':model=Popularity(R,**params)
    elif kind=='item':model=Neighbors(R,**params).fit(checkpoint=folder/'blocks')
    else:
        model=Factorization(R,device=device,**params)
        def val(m):return evaluate(m,data,limit=2000)[0]['ndcg10'] or 0
        model.fit(R,val,str(folder/'checkpoint.pt'))
    fit_seconds=time.monotonic()-started
    modelpath=folder/'model.pkl';save_model(modelpath,model)
    ev,records=evaluate(model,data,limit=2000 if pilot else None)
    ev.update(params=params,fit_seconds=fit_seconds,artifact_bytes=modelpath.stat().st_size,training_data=training_data)
    dump(folder/'validation.json',ev);dump(folder/'validation_users.json',records)
    return ev

def supervised(arguments,report,seconds=14400):
    import psutil
    report=Path(report);report.parent.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();peak=0;reason=None
    with open(str(report)+'.log','w') as log:
        p=subprocess.Popen([sys.executable,'-m','recomendai.ml.experiment','worker',*arguments,'--report',str(report)],stdout=log,stderr=log,start_new_session=True)
        try:
            while p.poll() is None:
                try:
                    proc=psutil.Process(p.pid);rss=proc.memory_info().rss+sum(c.memory_info().rss for c in proc.children(recursive=True))
                    peak=max(peak,rss)
                    if rss>20*1024**3:reason='RAM limit exceeded'
                except psutil.Error:pass
                if time.monotonic()-started>seconds:reason='Wall-time budget exceeded'
                if reason:
                    import signal
                    os.killpg(p.pid,signal.SIGTERM)
                    try:p.wait(timeout=5)
                    except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
                    break
                time.sleep(.5)
        finally:
            if p.poll() is None:p.terminate();p.wait()
    if reason or p.returncode:
        result={'failed':True,'reason':reason or 'Worker failed; inspect log','exitcode':p.returncode}
    elif report.exists():result=json.loads(report.read_text())
    else:result={'failed':True,'reason':'Worker produced no report'}
    result.update(supervisor_seconds=time.monotonic()-started,supervisor_peak_rss_bytes=peak)
    dump(report,result)
    return result

def gate(bench):
    errors=[k for k in ['popularity','item','cpu'] if bench[k].get('failed')]
    choices=[(bench[x].get('training_estimate_s',float('inf'))+bench[x].get('evaluation_estimate_s',0),x) for x in ['cpu','cuda'] if not bench[x].get('failed')]
    device=min(choices)[1] if choices else 'cpu'
    mf=bench[device];pop=bench['popularity'];item=bench['item']
    # Include the cost of up to 20 early-stopping validation rounds.
    epoch_validation=max((20*p['evaluation_estimate_s']*2000/26310 for p in mf.get('profiles',[])),default=0)
    stages={k:v.get('training_estimate_s',float('inf'))+2*v.get('evaluation_estimate_s',0) for k,v in [('popularity',pop),('item',item),('factorization',mf)]}
    stages['factorization']+=epoch_validation
    total=sum(stages.values())*1.5+sum(b.get('seconds',0) for b in bench.values())
    reasons=errors+[f'{k} exceeds 4h' for k,t in stages.items() if t>14400]
    if total>43200:reasons.append('Comparison exceeds 12h conservative estimate')
    if 'evaluation_estimate_s' not in item:reasons.append('Item-item evaluation cost unavailable')
    return {'allowed':not reasons,'device':device,'conservative_stage_seconds':stages,'conservative_total_seconds':total,'reasons':reasons,'revision_options':['Use 64 factors and early stopping, retaining the fixed test cohort.','Benchmark an approximate-neighbor alternative if exact item-item exceeds budget.','Evaluate a smaller training-user cohort only after an explicit revised plan.']}

def run(root,data_path=None,item_fraction=1.):
    root=Path(root)
    if (root/"reports/complete.json").exists():raise RuntimeError("Experiment already completed; use a new root")
    if (root/"reports/selection.json").exists():raise RuntimeError("Selection is frozen; use scripts/resume_frozen_tests.py to resume only missing tests")
    start=time.monotonic()
    data_path=Path(data_path).resolve() if data_path else root/'data'
    manifest=prepare('.data/letterboxd2026',data_path);dump(root/'data_summary.json',manifest)
    dump(root/'data_reference.json',{'path':str(data_path.resolve())})
    data=Data(data_path);users=data.training_users(fraction=item_fraction)
    root.mkdir(parents=True,exist_ok=True)
    cohort=root/'item_train_users.npy'
    if cohort.exists() and not np.array_equal(np.load(cohort),users):raise ValueError('Existing training cohort differs')
    if not cohort.exists():np.save(cohort,users)
    summary=data.training_summary(fraction=item_fraction)
    summary.update(selection='Random whole training users without replacement; validation/test unchanged',
        comparison='Item-item subset versus full-training popularity and factorization; unequal training volumes')
    dump(root/'item_cohort.json',summary);del data
    reports=root/'reports';bench={}
    common=['--data',str(data_path),'--item-fraction',str(item_fraction)]
    for kind in ['gpu_probe','popularity','item','cpu']:
        print('Benchmark:',kind,flush=True)
        bench[kind]=supervised([*common,'--action','bench','--kind',kind],reports/f'bench_{kind}.json',600 if kind!='gpu_probe' else 60)
    if bench['gpu_probe'].get('functional'):
        bench['cuda']=supervised([*common,'--action','bench','--kind','cuda'],reports/'bench_cuda.json',600)
    else:bench['cuda']={'failed':True,'reason':'GPU smoke test failed'}
    decision=gate(bench);dump(reports/'gate.json',decision)
    if not decision['allowed']:
        print('STOPPED: benchmark requires plan revision',flush=True);return
    # Pilot comparisons use identical held-out users, never test data.
    configs={'popularity':[{'alpha':20},{'alpha':100}],'item':[{'k':100},{'k':200}],'factorization':[{'factors':k,'reg':r} for k,r in itertools.product([64,128],[.0001,.001])]}
    finalists=[]
    for kind,options in configs.items():
        results=[]
        for number,params in enumerate(options):
            remaining=43200-(time.monotonic()-start)
            if remaining<=0:raise TimeoutError('Total experiment budget exceeded')
            folder=root/'pilot'/f'{kind}_{number}'
            ev=supervised([*common,'--action','train','--kind',kind,'--params',json.dumps(params),'--device',decision['device'],'--folder',str(folder),'--pilot'],reports/f'pilot_{kind}_{number}.json',min(14400,remaining))
            if not ev.get('failed'):results.append((ev.get('ndcg10') or 0,params))
        if not results:raise RuntimeError(f'No successful pilot for {kind}')
        params=max(results,key=lambda x:x[0])[1];folder=root/'final'/kind
        ev=supervised([*common,'--action','train','--kind',kind,'--params',json.dumps(params),'--device',decision['device'],'--folder',str(folder)],reports/f'final_{kind}.json',min(14400,43200-(time.monotonic()-start)))
        if ev.get('failed'):raise RuntimeError(f'Finalist failed: {kind}')
        finalists.append(ev)
    best=max(x['ndcg10'] or 0 for x in finalists)
    tied=[x for x in finalists if (x['ndcg10'] or 0)>=best*.99]
    winner=min(tied,key=lambda x:(x['mean_user_latency_s'],x['artifact_bytes']))['model']
    names={'popularity':'popularity','item_item':'item','factorization':'factorization'}
    dump(reports/'selection.json',{'winner':winner,'selected_using':'validation','finalists':finalists})
    # Freeze selection before unlocking the test partition.
    for ev in finalists:
        kind=names[ev['model']]
        if (reports/f'test_{kind}.json').exists():raise RuntimeError('Test already consumed; do not reselect using it')
        result=supervised([*common,'--action','test','--folder',str(root/'final'/kind)],reports/f'test_{kind}.json',min(14400,43200-(time.monotonic()-start)))
        if result.get('failed'):raise RuntimeError('Test incomplete; selection remains frozen')
    dump(reports/'complete.json',{'winner':winner,'seconds':time.monotonic()-start})

def csv_demo(root,ratings,watched=None):
    from recomendai.importers.csv import import_history
    from recomendai.recommendation.catalog import normalize
    root=Path(root);selection=json.loads((root/'reports/selection.json').read_text())
    name={'item_item':'item'}.get(selection['winner'],selection['winner'])
    with open(root/'final'/name/'model.pkl','rb') as f:model=load_trained_model(f)
    reference=root/'data_reference.json'
    data=Data(json.loads(reference.read_text())['path'] if reference.exists() else root/'data');films=import_history(Path(ratings).read_bytes(),Path(watched).read_bytes() if watched else None)
    index={}
    for i,row in data.catalog.iterrows():
        title=row.title.rsplit(' (',1)[0];index.setdefault((normalize(title),int(row.year)),[]).append(i)
    ids=[];values=[];seen=[];unmatched=[]
    for film in films:
        found=index.get((normalize(film.title),film.year),[])
        if len(found)!=1:unmatched.append(film.title);continue
        seen.append(found[0])
        if film.rating is not None:ids.append(found[0]);values.append(film.rating)
    if not ids:raise ValueError('No CSV ratings matched')
    rank=top10(model.score(np.array(ids),np.array(values)),np.array(seen))
    return {'model':selection['winner'],'matched_ratings':len(ids),'unmatched':unmatched,'recommendations':data.catalog.iloc[rank][['film_slug','title','year']].to_dict('records')}

def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['prepare','run','worker','csv'])
    p.add_argument('--item-fraction',type=float,default=1.);p.add_argument('--root',default=str(ROOT));p.add_argument('--data');p.add_argument('--action');p.add_argument('--kind');p.add_argument('--params',default='{}');p.add_argument('--device',default='cpu');p.add_argument('--folder');p.add_argument('--report');p.add_argument('--pilot',action='store_true');p.add_argument('--ratings');p.add_argument('--watched')
    args=p.parse_args()
    with threadpool_limits(limits=8):
        if args.command=='prepare':print(prepare('.data/letterboxd2026',Path(args.root)/'data'))
        elif args.command=='run':run(args.root,args.data,args.item_fraction)
        elif args.command=='csv':print(json.dumps(csv_demo(args.root,args.ratings,args.watched),indent=2))
        else:
            if args.action=='bench' and args.kind=='gpu_probe':value=gpu_probe()
            else:
                data=Data(args.data)
                if args.action=='bench':value=benchmark(args.kind,data,args.report,args.item_fraction)
                elif args.action=='train':value=train_one(data,args.kind,json.loads(args.params),args.device,args.folder,args.pilot,args.item_fraction)
                else:
                    with open(Path(args.folder)/'model.pkl','rb') as f:model=load_trained_model(f)
                    value,records=evaluate(model,data,split=2)
                    dump(Path(args.report).with_suffix('.users.json'),records)
            dump(args.report,value)

if __name__=='__main__':main()
