import time
import numpy as np
from scipy import sparse

class Popularity:
    name='popularity'
    def __init__(self,R,alpha=20):
        self.count=np.asarray((R!=0).sum(axis=0)).ravel()
        self.mu=float(R.data.mean())
        self.bi=(np.asarray(R.sum(axis=0)).ravel()-self.count*self.mu)/(self.count+alpha)
        self.popularity=self.mu+self.bi
        self.fallback=self.mu+(np.asarray(R.sum(axis=0)).ravel()-self.count*self.mu)/(self.count+20)
        self.eligible=self.count>=20
        self.alpha=alpha
    def score(self,ids,ratings):
        result=self.popularity.copy();result[~self.eligible]=self.fallback[~self.eligible]
        return result

class Neighbors(Popularity):
    name='item_item'
    def __init__(self,R,k=100):
        super().__init__(R)
        self.k=k
        self.bu=np.zeros(R.shape[0],dtype='float32')
        self.bi=np.zeros(R.shape[1],dtype='float32')
        user_count=np.diff(R.indptr)
        observed=R.copy();observed.data[:]=1
        for _ in range(10):
            self.bu=(np.asarray(R.sum(axis=1)).ravel()-user_count*self.mu-observed@self.bi)/(user_count+15)
            self.bi=(np.asarray(R.sum(axis=0)).ravel()-self.count*self.mu-observed.T@self.bu)/(self.count+10)
        self.E=R.copy().astype('float32')
        users=np.repeat(np.arange(R.shape[0]),user_count)
        self.E.data-=self.mu+self.bu[users]+self.bi[self.E.indices]
        self.M=self.E.copy();self.M.data[:]=1
        # Dense products only span supported movies, while external IDs remain stable.
        self.collaborative_ids=np.flatnonzero(self.eligible)
        self.local_ids=np.full(len(self.count),-1,dtype='int32')
        self.local_ids[self.collaborative_ids]=np.arange(len(self.collaborative_ids))
        self.M=self.M[:,self.collaborative_ids].tocsr()
        self.E=self.E[:,self.collaborative_ids].tocsr()
        self.E.eliminate_zeros() # Observation mask M remains independent of zero residuals.
        self.E2=self.E.power(2)
        # CSC selects a small target block without scanning every training rating.
        self.columns=tuple(m.tocsc() for m in (self.M,self.E,self.E2))
        self.graph=None
    def block(self,ids,k=None):
        ids=np.asarray(ids,dtype='int64');local=self.local_ids[ids]
        if (local<0).any():raise ValueError('Neighbor targets must meet training support')
        k=self.k if k is None else k
        mc,ec,e2c=self.columns
        common=(mc[:,local].T@self.M).toarray()
        numerator=(ec[:,local].T@self.E).toarray()
        a=(e2c[:,local].T@self.M).toarray()
        b=(mc[:,local].T@self.E2).toarray()
        denom=np.sqrt(np.maximum(a*b,0))
        sim=np.divide(numerator,denom,out=np.zeros_like(numerator),where=denom>1e-12)
        sim=np.clip(sim,-1,1);sim[common<3]=0
        support=np.maximum(common-1,0);sim*=support/(support+25)
        sim=np.clip(sim,0,1)
        sim[np.arange(len(ids)),local]=0
        k=min(k,sim.shape[1])
        if not k:return sparse.csr_matrix((len(ids),len(self.count)),dtype='float32')
        chosen=np.argpartition(-sim,k-1,axis=1)[:,:k]
        weights=np.take_along_axis(sim,chosen,axis=1)
        rows=np.repeat(np.arange(len(ids)),k)
        cols=self.collaborative_ids[chosen.ravel()]
        g=sparse.csr_matrix((weights.ravel(),(rows,cols)),shape=(len(ids),len(self.count)))
        g.eliminate_zeros();return g
    def fit(self,block=32,checkpoint=None):
        blocks=[]
        from pathlib import Path
        if checkpoint:
            path=Path(checkpoint);path.mkdir(parents=True,exist_ok=True)
            mapping=path/'supported_ids.npy'
            if mapping.exists() and not np.array_equal(np.load(mapping),self.collaborative_ids):
                raise ValueError('Neighbor checkpoint item mapping mismatch')
            if not mapping.exists():np.save(mapping,self.collaborative_ids)
        for start in range(0,len(self.collaborative_ids),block):
            ids=self.collaborative_ids[start:start+block]
            path=Path(checkpoint)/f'{start}.npz' if checkpoint else None
            if path and path.exists():g=sparse.load_npz(path)
            else:
                g=self.block(ids)
                if path:
                    temp=path.with_suffix('.tmp.npz');sparse.save_npz(temp,g);temp.replace(path)
            if g.shape!=(len(ids),len(self.count)):raise ValueError('Neighbor checkpoint shape mismatch')
            blocks.append(g)
            if checkpoint and start%(block*50)==0:
                print(f'Neighbor targets completed: {start+len(ids)}/{len(self.collaborative_ids)}',flush=True)
        if blocks:
            compact=sparse.vstack(blocks,format='coo')
            self.graph=sparse.csc_matrix((compact.data,(self.collaborative_ids[compact.row],compact.col)),shape=(len(self.count),len(self.count)))
        else:self.graph=sparse.csc_matrix((len(self.count),len(self.count)),dtype='float32')
        self.E=self.M=self.E2=self.columns=None
        return self
    def score(self,ids,ratings):
        bu=float(np.sum(ratings-self.mu-self.bi[ids])/(len(ids)+15))
        result=self.mu+bu+self.bi.copy()
        residual=ratings-self.mu-bu-self.bi[ids]
        w=self.graph[:,ids].tocsr();counts=np.diff(w.indptr)
        sums=np.asarray(w.sum(axis=1)).ravel()
        correction=np.divide(w@residual,sums,out=np.zeros(len(sums)),where=sums>0)
        # Most rows have at most 50 context neighbors: use sparse vector operations.
        # Preserve the original strongest-50 rule for the remaining rows.
        for row in np.flatnonzero(counts>50):
            a,b=w.indptr[row:row+2];weights=w.data[a:b];cols=w.indices[a:b]
            top=np.argsort(-weights,kind='stable')[:50]
            correction[row]=np.dot(weights[top],residual[cols[top]])/weights[top].sum()
        result+=correction
        result[~self.eligible]=self.fallback[~self.eligible]
        return result

class Factorization(Popularity):
    name='factorization'
    def __init__(self,R,factors=64,reg=.0001,device='cpu'):
        import torch
        super().__init__(R)
        self.factors=factors;self.reg=reg;self.device=device
        torch.manual_seed(42)
        self.net=torch.nn.ModuleDict({'user':torch.nn.Embedding(R.shape[0],factors),'item':torch.nn.Embedding(R.shape[1],factors),'ub':torch.nn.Embedding(R.shape[0],1),'ib':torch.nn.Embedding(R.shape[1],1)}).to(device)
        for key in ['user','item']:torch.nn.init.normal_(self.net[key].weight,std=.05)
        for key in ['ub','ib']:torch.nn.init.zeros_(self.net[key].weight)
        self.basebi=torch.tensor(self.bi,dtype=torch.float32,device=device)
        self.optimizer=torch.optim.Adam(self.net.parameters(),lr=.001)
        self.epoch=0
        self.training_state={"best":-float("inf"),"patience":0,"best_factors":None}
    def step(self,u,i,r):
        import torch
        u=torch.as_tensor(u,dtype=torch.long,device=self.device);i=torch.as_tensor(i,dtype=torch.long,device=self.device);r=torch.as_tensor(r,dtype=torch.float32,device=self.device)
        p=self.net['user'](u);q=self.net['item'](i);bu=self.net['ub'](u).squeeze(1);bi=self.net['ib'](i).squeeze(1)
        pred=self.mu+self.basebi[i]+bu+bi+(p*q).sum(1)
        loss=((pred-r)**2).mean()+self.reg*((p*p).sum(1)+(q*q).sum(1)+bu*bu+bi*bi).mean()
        if not torch.isfinite(loss):raise ValueError('Non-finite training loss')
        self.optimizer.zero_grad(set_to_none=True);loss.backward();self.optimizer.step()
        return float(loss.detach())
    def export_factors(self):
        self.Q=self.net['item'].weight.detach().cpu().numpy().copy()
        self.itembias=self.bi+self.net['ib'].weight.detach().cpu().numpy().ravel()
    def score(self,ids,ratings):
        selected=self.eligible[ids];ids=ids[selected];ratings=ratings[selected]
        out=self.fallback.copy()
        if len(ids)==0:return out
        x=np.column_stack([self.Q[ids],np.ones(len(ids),dtype='float32')])
        y=ratings-self.mu-self.itembias[ids]
        penalty=np.eye(self.factors+1,dtype='float32')*self.reg
        solution=np.linalg.solve(x.T@x+penalty,x.T@y)
        out[self.eligible]=self.mu+self.itembias[self.eligible]+self.Q[self.eligible]@solution[:-1]+solution[-1]
        return out
    def checkpoint(self,path):
        import torch
        temp=str(path)+".tmp"
        torch.save({'training_state':self.training_state,'epoch':self.epoch,'net':self.net.state_dict(),'optimizer':self.optimizer.state_dict(),'rng':torch.get_rng_state(),'gpu_rng':torch.cuda.get_rng_state_all() if self.device=='cuda' else None},temp)
        from pathlib import Path
        Path(temp).replace(path)
    def resume(self,path):
        import torch
        state=torch.load(path,map_location=self.device,weights_only=False)
        self.net.load_state_dict(state['net']);self.optimizer.load_state_dict(state['optimizer']);self.epoch=state['epoch'];self.training_state=state['training_state'];torch.set_rng_state(state['rng'].cpu())
        if self.device=='cuda' and state['gpu_rng']:torch.cuda.set_rng_state_all([s.cpu() for s in state['gpu_rng']])
    def fit(self,R,validate,checkpoint,budget=14400,batch=65536,epochs=20):
        import os
        if os.path.exists(checkpoint):self.resume(checkpoint)
        R=R.multiply(self.eligible).tocsr();R.eliminate_zeros()
        users=np.repeat(np.arange(R.shape[0],dtype='int32'),np.diff(R.indptr));items=R.indices;ratings=R.data
        start=time.monotonic();best=self.training_state["best"];patience=self.training_state["patience"];best_state=self.training_state["best_factors"]
        for epoch in range(self.epoch,epochs):
            order=np.random.default_rng(42+epoch).permutation(R.nnz)
            for pos in range(0,len(order),batch):
                if time.monotonic()-start>budget:raise TimeoutError('Factorization training budget exceeded')
                selected=order[pos:pos+batch];self.step(users[selected],items[selected],ratings[selected])
            self.epoch=epoch+1;self.export_factors()
            value=validate(self)
            print(f'Factorization epoch {self.epoch}: validation NDCG@10={value:.6f}; elapsed={time.monotonic()-start:.1f}s',flush=True)
            if value>best:
                best=value;patience=0;best_state=(self.Q.copy(),self.itembias.copy())
            else:patience+=1
            self.training_state={"best":best,"patience":patience,"best_factors":best_state}
            self.checkpoint(checkpoint)
            if patience>=3:break
        if best_state:self.Q,self.itembias=best_state
        self.net=self.optimizer=self.basebi=None
        return self
