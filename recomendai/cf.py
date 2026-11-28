# Adaptado do notebook acadêmico de Mário Henrique Suhr; fórmulas preservadas.
import numpy as np

class ItemItemCF:
    """Vizinhança item-item, baseline regularizado e Pearson-baseline com shrinkage."""
    def __init__(self, k=20, shrinkage=25, min_common=3,
                 reg_user=15.0, reg_item=10.0, n_epochs=10, n_items=None):
        self.n_items = n_items
        self.k, self.shrinkage, self.min_common = k, shrinkage, min_common
        self.reg_user, self.reg_item, self.n_epochs = reg_user, reg_item, n_epochs

    def fit(self, df):
        N_USERS = int(df.user_id.max())
        N_ITEMS = self.n_items or int(df.item_id.max())
        u = df.user_id.to_numpy(dtype=int) - 1
        i = df.item_id.to_numpy(dtype=int) - 1
        r = df.rating.to_numpy(dtype=float)
        self.mu = float(r.mean())
        self.R = np.zeros((N_USERS, N_ITEMS), dtype=np.float64)
        self.R[u, i] = r
        self.mask = self.R > 0
        self.user_count = self.mask.sum(axis=1)
        self.item_count = self.mask.sum(axis=0)
        self.bu, self.bi = np.zeros(N_USERS), np.zeros(N_ITEMS)
        for _ in range(self.n_epochs):
            self.bu = np.bincount(u, weights=r-self.mu-self.bi[i], minlength=N_USERS) / (self.user_count+self.reg_user)
            self.bi = np.bincount(i, weights=r-self.mu-self.bu[u], minlength=N_ITEMS) / (self.item_count+self.reg_item)
        baseline = self.mu + self.bu[:, None] + self.bi[None, :]
        self.E = np.where(self.mask, self.R-baseline, 0.0)
        M = self.mask.astype(float)
        self.common = np.rint(M.T @ M).astype(np.int32)
        numerador = self.E.T @ self.E
        # norma2[i,j] = soma dos resíduos de i ao quadrado nos usuários que também avaliaram j
        norma2 = (self.E*self.E).T @ M
        denominador = np.sqrt(np.maximum(norma2*norma2.T, 0))
        self.raw_sim = np.divide(numerador, denominador,
                                 out=np.zeros_like(numerador), where=denominador > 1e-12)
        self.raw_sim[self.common < self.min_common] = 0
        self.raw_sim = np.clip(self.raw_sim, -1, 1)
        np.fill_diagonal(self.raw_sim, 0)
        self.n_items = N_ITEMS
        return self.set_shrinkage(self.shrinkage)

    def set_shrinkage(self, shrinkage):
        self.shrinkage = shrinkage
        suporte = np.maximum(self.common-1, 0)
        fator = np.divide(suporte, suporte+shrinkage,
                          out=np.zeros_like(suporte, dtype=float), where=suporte+shrinkage > 0)
        self.sim = np.maximum(self.raw_sim*fator, 0.0)
        np.fill_diagonal(self.sim, 0)
        return self

    def score_user(self, u, targets=None, k=None):
        """u e targets são índices a partir de zero. Retorna escore bruto e nº de vizinhos."""
        targets = np.arange(self.n_items) if targets is None else np.asarray(targets, dtype=int)
        base = self.mu+self.bu[u]+self.bi[targets]
        vistos = np.flatnonzero(self.mask[u])
        kk = min(self.k if k is None else k, len(vistos))
        if kk == 0:
            return base, np.zeros(len(targets), dtype=int)
        W = self.sim[np.ix_(targets, vistos)]
        # Seleciono os k maiores em cada alvo; pesos zero não contam como vizinhos.
        ordem = np.argpartition(-W, kth=kk-1, axis=1)[:, :kk]
        pesos = np.take_along_axis(W, ordem, axis=1)
        desvios = self.E[u, vistos][ordem]
        soma = pesos.sum(axis=1)
        correcao = np.divide((pesos*desvios).sum(axis=1), soma,
                             out=np.zeros(len(targets)), where=soma > 0)
        return base+correcao, (pesos > 0).sum(axis=1)

    def predict(self, df):
        pred, n_vizinhos = np.empty(len(df)), np.empty(len(df), dtype=int)
        u = df.user_id.to_numpy(dtype=int)-1
        i = df.item_id.to_numpy(dtype=int)-1
        for usuario in np.unique(u):
            pos = np.flatnonzero(u == usuario)
            pred[pos], n_vizinhos[pos] = self.score_user(usuario, i[pos])
        return np.clip(pred, 1, 5), n_vizinhos

