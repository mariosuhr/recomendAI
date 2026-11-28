"""Summarize a completed offline experiment without training or evaluating again."""
import argparse
import itertools
import json
import re
from pathlib import Path
import numpy as np


def summarize(root,output):
    root=Path(root);reports=root/'reports';output=Path(output)
    complete=json.loads((reports/'complete.json').read_text())
    selection=json.loads((reports/'selection.json').read_text())
    names={'popularity':'Popularidade','item':'Item-item (20% dos usuários de treino)','factorization':'Fatoração (treino completo)'}
    rows={k:json.loads((reports/f'final_{k}.json').read_text()) for k in names}
    hashes={r['training_data']['split_sha256'] for r in rows.values()}
    if len(hashes)!=1:raise ValueError('Different validation/test partitions')
    users={k:{r['user']:r['ndcg'] for r in json.loads((root/'final'/k/'validation_users.json').read_text())} for k in names}
    if len({tuple(sorted(u)) for u in users.values()})!=1:raise ValueError('Validation user cohorts differ')
    paired={}
    for a,b in itertools.combinations(names,2):
        if any((users[a][u] is None)!=(users[b][u] is None) for u in users[a]):raise ValueError('Different relevant-query cohorts')
        diff=np.array([users[a][u]-users[b][u] for u in sorted(users[a]) if users[a][u] is not None])
        rng=np.random.default_rng(42)
        ci=np.quantile([diff[rng.integers(len(diff),size=len(diff))].mean() for _ in range(500)],[.025,.975])
        paired[f'{a}_minus_{b}']={'users':len(diff),'mean_ndcg10_difference':float(diff.mean()),'paired_bootstrap95ci':ci.tolist()}
    tests={k:json.loads((reports/f'test_{k}.json').read_text()) for k in names}
    test_users={k:{r['user'] for r in json.loads((reports/f'test_{k}.users.json').read_text())} for k in names}
    if any(u!=test_users['item'] for u in test_users.values()):raise ValueError('Test user cohorts differ')
    if set(users['item'])&test_users['item']:raise ValueError('Validation/test user overlap')
    reference=root/'data_reference.json'
    data_path=Path(json.loads(reference.read_text())['path']) if reference.exists() else root/'data'
    splits=np.load(data_path/'splits.npy');train_users=set(np.flatnonzero(splits==0).tolist())
    if train_users&(set(users['item'])|test_users['item']):raise ValueError('Training/held-out user overlap')
    selected=np.load(root/'item_train_users.npy')
    if not set(selected.tolist())<=train_users:raise ValueError('Item subset contains held-out users')
    epochs=re.findall(r'Factorization epoch (\d+): validation NDCG@10=([0-9.]+)',(reports/'final_factorization.json.log').read_text())
    result={'status':'complete','winner_selected_on_validation':selection['winner'],
        'elapsed_seconds':complete['seconds'],'comparison_note':'Unequal training volumes; identical validation/test. Algorithm and data-volume effects are confounded.',
        'validation':rows,'paired_validation_differences':paired,'test':tests,'api_model_changed':False,
        'factorization_epochs_completed':int(epochs[-1][0]) if epochs else None,
        'factorization_best_epoch':int(max(epochs,key=lambda r:float(r[1]))[0]) if epochs else None,
        'verified_user_disjointness':True}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.with_suffix('.json').write_text(json.dumps(result,indent=2))
    text=['# Comparação offline: item-item reduzido e fatoração completa','',
        'O item-item recebeu 20% dos usuários da partição de treino, com históricos inteiros. Popularidade e fatoração receberam a partição completa. A base original foi preservada. A diferença de qualidade combina algoritmo e volume de dados; este experimento não mede isoladamente a perda causada pelo recorte.',
        '',f"Seleção congelada pela validação: **{selection['winner']}**. Tempo total decorrido aproximado: {complete['seconds']/60:.1f} minutos. A API mantém o modelo anterior.",'',
        '## Mesma validação para as três referências','',
        '| Referência | Usuários de treino | Notas no treino | Filmes com suporte | NDCG@10 | Recall@10 | Treino (min) | Avaliação (min) | Artefato (MiB) |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for k,label in names.items():
        r=rows[k];d=r['training_data']
        text.append(f"| {label} | {d['users']:,} | {d['ratings']:,} | {d['collaborative_items']:,} | {r['ndcg10']:.6f} | {r['recall10']:.6f} | {r['fit_seconds']/60:.2f} | {r['seconds']/60:.2f} | {r['artifact_bytes']/1024**2:.1f} |")
    text+=['','Os volumes de notas acima incluem todas as observações disponíveis para estatísticas do treino. A fatoração ajusta embeddings apenas nos filmes com suporte; filmes raros continuam na avaliação com fallback. O catálogo comum contém 133.231 filmes de 1965 em diante.','','A coluna Treino inclui as validações intermediárias da fatoração; Avaliação corresponde à validação completa.', '', 'Configurações selecionadas nos pilotos:','']
    for k in names:text.append(f"- {names[k]}: `{json.dumps(rows[k]['params'])}`.")
    text+=['','Intervalos pareados de 95% para a diferença de NDCG@10 na validação (500 reamostragens dos mesmos usuários):','']
    for key,r in paired.items():text.append(f"- {key}: {r['mean_ndcg10_difference']:.6f}, IC [{r['paired_bootstrap95ci'][0]:.6f}, {r['paired_bootstrap95ci'][1]:.6f}].")
    text+=['','## Validação por tamanho do histórico de contexto','','| Notas no contexto | Usuários | Popularidade: NDCG@10 | Item-item: NDCG@10 | Fatoração: NDCG@10 |','|---|---:|---:|---:|---:|']
    for key,label in [('context_5_49','5–49'),('context_50_199','50–199'),('context_200_plus','200 ou mais')]:
        group=[rows[k]['strata'][key] for k in names]
        if len({g['users'] for g in group})!=1:raise ValueError('Context strata differ')
        text.append(f"| {label} | {group[0]['users']} | {group[0]['ndcg10']:.6f} | {group[1]['ndcg10']:.6f} | {group[2]['ndcg10']:.6f} |")
    if epochs:text+=['',f"A fatoração completou {result['factorization_epochs_completed']} épocas; o melhor estado foi o da época {result['factorization_best_epoch']}, escolhido na validação intermediária."]
    text+=['','## Teste após congelar a seleção','','O teste não foi usado para retreinar ou selecionar novamente.','','| Referência | Usuários avaliados | NDCG@10 | Recall@10 | RMSE | Cobertura do catálogo |','|---|---:|---:|---:|---:|---:|']
    for k,label in names.items():
        r=tests[k];text.append(f"| {label} | {r['users_with_context']:,} | {r['ndcg10']:.6f} | {r['recall10']:.6f} | {r['rmse']:.4f} | {r['catalog_coverage']:.2%} |")
    text+=['','Diagnósticos por tamanho de histórico, raros, lançamentos, diversidade, latência e intervalos individuais estão no JSON associado e nos relatórios detalhados do experimento.']
    if complete.get('recovered_after_server_restart'):text+=['','Após uma interrupção do supervisor, o teste item-item existente foi aguardado e somente o teste faltante da fatoração foi iniciado. A seleção e os artefatos foram conferidos por SHA-256. O tempo total é aproximado a partir do timestamp da preparação, incluindo a interrupção; o pico de RAM anterior à adoção do teste item-item ficou desconhecido. Detalhes em `experiments/letterboxd-v2-item20/reports/recovery.json`.']
    output.with_suffix('.md').write_text('\n'.join(text)+'\n')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--output',required=True)
    args=p.parse_args();result=summarize(args.root,args.output)
    print(json.dumps({'winner':result['winner_selected_on_validation'],'elapsed_seconds':result['elapsed_seconds']}))
