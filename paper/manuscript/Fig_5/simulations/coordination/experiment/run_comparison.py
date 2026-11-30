import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys
import time
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ.setdefault(key,'1')
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'source_code'))
import evaluation as ev
import minimal_repair_hungarian as hg
import pairswap_local_search as ls
from ue_id_order import ue_order_greedy
from hungarian_neighborhood import neighbourhood_from_base
mod,fin=ev.mod,ev.fin
METHODS=('hungarian_minimal_repair','ue_order_id','pairswap_local_search')

@contextmanager
def no_oracle():
    names=('pack_items','enumerate_feasible','optimal_local_action','centralized_optimum',
           'centralized_optimum_configuration_milp')
    saved={name:getattr(mod,name) for name in names}
    def blocked(*a,**kw): raise AssertionError('Exact oracle reached by generator')
    for name in names: setattr(mod,name,blocked)
    try: yield
    finally:
        for name,value in saved.items(): setattr(mod,name,value)

def relabel(p,rank):
    return replace(p,item_ids=tuple(sorted(rank[u] for u in p.item_ids)),
                   boundary_ids=frozenset(rank[u] for u in p.boundary_ids),
                   weights={rank[u]:w for u,w in p.weights.items()},
                   values={rank[u]:v for u,v in p.values.items()})

def one_network(args):
    seed,reps=args
    net=mod.generate_network(seed)
    old_h={int(r['permutation_index']):r for r in ev.read_csv(ROOT/'references/previous_hungarian_raw.csv') if int(r['seed'])==seed}
    old_other={(r['method'],int(r['permutation_index'])):r for r in ev.read_csv(ROOT/'references/previous_comparison_raw.csv') if int(r['seed'])==seed}
    optimum=float(old_h[-1]['centralized_utility'])
    local_opt={x:float(max(mod.enumerate_feasible(p)[1])) for x,p in net.xapps.items()}
    ids=tuple(sorted(net.memberships)); rows=[]; local=[]; evidence=[]; checked=0
    for rep in [-1]+list(range(reps)):
        order=ids if rep<0 else tuple(int(u) for u in mod.stable_rng(seed,1701,rep).permutation(ids))
        rank={u:i for i,u in enumerate(order)}; reverse=dict(enumerate(order))
        problems={x:p if rep<0 else relabel(p,rank) for x,p in net.xapps.items()}
        for method in METHODS:
            pools={}; bases={}; local_rows=[]
            for x,p in problems.items():
                with no_oracle():
                    meta={}
                    if method==METHODS[0]: base,meta=hg.minimal_repair_hungarian_action(mod,p)
                    elif method==METHODS[1]:
                        a,_=ue_order_greedy(p.item_ids,p.weights,p.values,p.ru_capacities)
                        base=mod.LocalAction(frozenset(a),tuple(sorted(a.items())))
                    else: base,meta=ls.action(mod,p)
                    raw,nh=neighbourhood_from_base(p.item_ids,p.weights,p.values,p.ru_capacities,base.assignment,16)
                fin.validate_action(p,base)
                pool=[mod.Candidate(frozenset(u for u,_ in a),v,0,a) for v,a in raw]
                bc=mod.Candidate(base.items,p.utility(base.items),0,base.assignment)
                for c in pool:
                    assert len(c.items ^ base.items)<=2
                    assert all(dict(base.assignment)[u]==ru for u,ru in c.assignment if u in base.items)
                    checked+=1
                bases[x]=[bc] if rep<0 else ev.restore([bc],reverse)
                pools[x]=pool if rep<0 else ev.restore(pool,reverse)
                lr={'seed':seed,'permutation_index':rep,'domain':x,'method':method,
                    'base_local_percent':100*bc.utility/local_opt[x],
                    'pool_best_local_percent':100*pool[0].utility/local_opt[x],
                    'pool_size':len(pool),'base_assignment':json.dumps(base.assignment),
                    'local_search_passes':meta.get('passes',0),
                    'local_search_additions':meta.get('additions',0),
                    'local_search_relocations':meta.get('relocations',0),
                    'local_search_admission_swaps':meta.get('admission_swaps',0),
                    'local_search_assigned_swaps':meta.get('assigned_swaps',0),
                    'local_search_improvement':meta.get('improvement',0),
                    'candidates_generated':nh['candidates_generated']}
                local.append(lr);local_rows.append(lr)
                if rep<0 and method==METHODS[2]:
                    evidence.append({'seed':seed,'domain':x,'local_search':meta,'base':base.assignment,'pool':raw})
            metrics=ev.evaluate(net,pools,optimum,local_opt)
            safe,_,_=mod.safe_core_and_priority(net,bases)
            row={'seed':seed,'permutation_index':rep,
                 'condition':'original_ids' if rep<0 else 'uniform_global_permutation',
                 'method':method,'pool_cap':16,'centralized_utility':optimum,
                 'base_local_percent':statistics.fmean(r['base_local_percent'] for r in local_rows),
                 'base_initial_percent':100*mod.plan_utility(net,safe)/optimum,
                 **metrics}
            if method != METHODS[1]:
                reference=old_h[rep] if method==METHODS[0] else old_other[('original_link_utility',rep)]
                for key in ('base_local_percent','initial_percent','local_top1_percent_of_exact','coordinated_percent'):
                    assert abs(row[key]-float(reference[key]))<1e-9,(method,seed,rep,key,row[key],reference[key])
            rows.append(row)
    return rows,local,evidence,checked

def main():
    assert ue_order_greedy([0,1],{0:2,1:2},{0:1,1:100},[2])[0] == {0:0}
    ap=argparse.ArgumentParser();ap.add_argument('--networks',type=int,default=100)
    ap.add_argument('--orders',type=int,default=20);ap.add_argument('--workers',type=int,default=4)
    ap.add_argument('--out',type=Path,default=ROOT/'output');args=ap.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    assert not (args.out/'raw.csv').exists()
    start=time.perf_counter();rows=[];local=[];checked=0
    with ProcessPoolExecutor(max_workers=args.workers) as pool,(args.out/'original_ls_pools.jsonl').open('w') as ef:
        for i,(rr,ll,ee,cc) in enumerate(pool.map(one_network,[(s,args.orders) for s in range(args.networks)]),1):
            rows.extend(rr);local.extend(ll);checked+=cc
            for e in ee:ef.write(json.dumps(e,separators=(',',':'))+'\n')
            if i%10==0 or i==args.networks: print(f'{i}/{args.networks} networks; {time.perf_counter()-start:.1f}s',flush=True)
    ev.write_csv(args.out/'raw.csv',rows);ev.write_csv(args.out/'local.csv',local)
    summary=[]
    metrics=['base_local_percent','base_initial_percent','local_top1_percent_of_exact',
             'initial_percent','coordinated_percent','mean_pool_size','stored_only_resolved_percent']
    for cond in ('original_ids','uniform_global_permutation'):
        for method in METHODS:
            rr=[r for r in rows if r['condition']==cond and r['method']==method]
            summary.append({'condition':cond,'method':method,'network_order_cases':len(rr),
                            **{k:statistics.fmean(r[k] for r in rr) for k in metrics}})
    ev.write_csv(args.out/'summary.csv',summary)
    differences=[]
    for method in METHODS[:2]:
        for metric in ('base_local_percent','local_top1_percent_of_exact','coordinated_percent'):
            a={(r['seed'],r['permutation_index']):r[metric] for r in rows if r['method']==METHODS[2] and r['permutation_index']>=0}
            b={(r['seed'],r['permutation_index']):r[metric] for r in rows if r['method']==method and r['permutation_index']>=0}
            delta=[a[k]-b[k] for k in a]
            differences.append({'comparison':'local_search_minus_'+method,'metric':metric,
                                'mean_difference_pp':statistics.fmean(delta),
                                'wins':sum(d>1e-9 for d in delta),'ties':sum(abs(d)<=1e-9 for d in delta),
                                'losses':sum(d< -1e-9 for d in delta)})
    ev.write_csv(args.out/'paired_differences.csv',differences)
    lsrows=[r for r in local if r['method']==METHODS[2]]
    meta={'networks':args.networks,'random_orders_per_network':args.orders,
          'includes_original_order':True,'local_constructions':len(local),'validated_pool_candidates':checked,
          'local_search_cases':len(lsrows),
          'local_search_changed_cases':sum(r['local_search_improvement']>1e-12 for r in lsrows),
          'local_search_accepted_actions':sum(r[k] for r in lsrows for k in ('local_search_additions','local_search_relocations','local_search_admission_swaps','local_search_assigned_swaps')),
          'unchanged_hungarian_and_local_search_match_archived_metrics':True,
          'ue_order_rule':'original UE ID order; no utility or density sorting; best feasible O-RU with lowest-index tie',
          'pool_size_range':[min(r['pool_size'] for r in local),max(r['pool_size'] for r in local)],
          'exact_oracle_blocked_during_generation':True,
          'coordinator':'unchanged gap coordination including conflict-UE deletion completion',
          'elapsed_seconds':time.perf_counter()-start,
          'source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'source_code').glob('*.py')}}
    (args.out/'metadata.json').write_text(json.dumps(meta,indent=2)+'\n')
    print(json.dumps({'summary':summary,'metadata':meta},indent=2))

if __name__=='__main__':main()
