import time
import numpy as np
from recomendai.ml.data import dump

def top10(scores,context):
    scores=np.asarray(scores).copy();scores[context]=-np.inf
    n=min(10,int(np.isfinite(scores).sum()))
    if n==0:return np.array([],dtype=int)
    threshold=np.partition(scores,len(scores)-n)[-n]
    ids=np.flatnonzero(scores>=threshold)
    return ids[np.lexsort((ids,-scores[ids]))[:n]]

def intervals(values):
    if not values:return [None,None]
    values=np.asarray(values);rng=np.random.default_rng(42)
    means=[float(values[rng.integers(len(values),size=len(values))].mean()) for _ in range(500)]
    return np.quantile(means,[.025,.975]).tolist()

def evaluate(model,data,split=1,limit=None):
    start=time.monotonic();records=[];recommended=set();se=0.;observations=0
    genres=[set(x) if isinstance(x,(list,np.ndarray)) else set() for x in data.catalog.genres]
    for user,ids,ratings,hidden,truth in data.episodes(split,limit):
        t=time.monotonic();scores=model.score(ids,ratings)
        if not np.isfinite(scores).all():raise ValueError('Non-finite ranking scores')
        rank=top10(scores,ids)
        relevant=set(hidden[truth>=4]);hit=np.isin(rank,list(relevant))
        dcg=float(np.sum(hit/np.log2(np.arange(len(rank))+2)))
        ideal=float(np.sum(1/np.log2(np.arange(min(10,len(relevant)))+2)))
        diversity=[]
        for a in range(len(rank)):
            for b in range(a):
                x,y=genres[rank[a]],genres[rank[b]]
                if x|y:diversity.append(1-len(x&y)/len(x|y))
        err=np.clip(scores[hidden],.5,5)-truth;se+=float(err@err);observations+=len(hidden)
        rec={'user':user,'ndcg':dcg/ideal if ideal else None,'recall':float(hit.sum()/len(relevant)) if relevant else None,'context':len(ids),'hidden':len(hidden),'latency_s':time.monotonic()-t,'diversity':float(np.mean(diversity)) if diversity else None}
        # Relevant-item recall includes rare/fallback items, never dropping them.
        for label,mask in [('rare',~model.eligible[hidden]),('supported',model.eligible[hidden]),('recent',data.catalog.year.to_numpy()[hidden]>=2024)]:
            rel=set(hidden[mask&(truth>=4)])
            rec[label+'_recall']=len(set(rank)&rel)/len(rel) if rel else None
        records.append(rec);recommended.update(rank.tolist())
    valid=[r for r in records if r['ndcg'] is not None]
    def avg(key,rows=records):
        vals=[r[key] for r in rows if r[key] is not None]
        return float(np.mean(vals)) if vals else None
    def group(key):return {'users':len(key),'ndcg10':avg('ndcg',key),'recall10':avg('recall',key)}
    result={'model':model.name,'split':split,'users_with_context':len(records),'users_with_relevant_queries':len(valid),'excluded_no_relevant_queries':len(records)-len(valid),'ndcg10':avg('ndcg'),'recall10':avg('recall'),'ndcg95ci':intervals([r['ndcg'] for r in valid]),'recall95ci':intervals([r['recall'] for r in valid]),'catalog_coverage':len(recommended)/len(data.catalog),'genre_diversity':avg('diversity'),'rmse':float(np.sqrt(se/observations)) if observations else None,'prediction_coverage':1.0 if observations else 0,'mean_user_latency_s':avg('latency_s'),'seconds':time.monotonic()-start,'excluded_insufficient_history':int((data.splits==split).sum())-sum(1 for _ in data.episodes(split)), 'strata':{'context_5_49':group([r for r in records if r['context']<50]),'context_50_199':group([r for r in records if 50<=r['context']<200]),'context_200_plus':group([r for r in records if r['context']>=200]),'rare_recall10':avg('rare_recall'),'supported_recall10':avg('supported_recall'),'release_2024_plus_recall10':avg('recent_recall')}}
    return result,records
