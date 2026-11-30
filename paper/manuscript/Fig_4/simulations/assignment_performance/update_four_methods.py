from pathlib import Path
import csv, hashlib, itertools, json, sys, platform
import numpy as np
from scipy.optimize import linear_sum_assignment
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/'source'))
from pairswap_local_search import link_swap
from run_benchmarks import checked_score, make_row, write_csv
METHODS = ['UE-order','Local search','Q-xApp','Hungarian']

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    out=ROOT/'results'
    inputs=json.loads((out/'benchmark_inputs.json').read_text())
    old={(r['use_case'],r['case'],r['method']):r for r in csv.DictReader((out/'local_utility_per_input.csv').open())}
    ref={(r['use_case'],r['case'],r['method']):r for r in csv.DictReader((ROOT/'source/fig4_classical_reference.csv').open())}
    cache={}; rows=[]; traces=[]
    aliases={'UE-order':'ue_order_id','Local search':'pairswap_local_search','Hungarian':'hungarian'}
    for rec in inputs:
        uc,key=rec['use_case'],rec['case']; a=np.asarray(rec['matrix'],dtype=float); cap=rec['capacity']; n,m=a.shape
        digest=hashlib.sha256(a.astype('<f8').tobytes()).hexdigest()
        assert digest==rec['input_sha256']
        geom=(n,m,tuple(cap))
        if geom not in cache:
            cache[geom]=np.asarray([x for x in itertools.product(range(m),repeat=n) if all(x.count(c)<=cap[c] for c in range(m))])
        feasible=cache[geom]; feasible_scores=a[np.arange(n),feasible].sum(axis=1); optimum=float(feasible_scores.max())
        left=list(cap); ue=[]
        for u in range(n):
            c=max((c for c in range(m) if left[c]>0),key=lambda c:float(a[u,c]))
            ue.append(c);left[c]-=1
        slots=np.repeat(np.arange(m),cap); rr,cc=linear_sum_assignment(a[:,slots],maximize=True)
        hung=np.empty(n,dtype=int);hung[rr]=slots[cc]
        assigned,meta=link_swap(range(n),dict.fromkeys(range(n),1),dict(enumerate(a)),cap)
        ls=[assigned[u] for u in range(n)]
        assert tuple(ls)==tuple(json.loads(ref[uc,key,'pairswap_local_search']['assignment']))
        assignments={'UE-order':ue,'Local search':ls,'Hungarian':hung.tolist()}
        for method in METHODS:
            if method=='Q-xApp':
                source=old[uc,key,'Proposed'];assert source['input_sha256']==digest
                assert abs(float(source['local_optimum'])-optimum)<1e-9
                score=float(source['utility'])
                assert np.min(np.abs(feasible_scores-score))<1e-9
                row=dict(source);row['method']='Q-xApp';rows.append(row)
            else:
                x=assignments[method];score=checked_score(a,x,cap)
                reference=ref[uc,key,aliases[method]]
                assert reference['input_sha256']==digest
                assert abs(score-float(reference['utility']))<1e-9
                if method in ['UE-order','Hungarian']:
                    assert abs(score-float(old[uc,key,method]['utility']))<1e-9
                if method=='Hungarian':assert abs(score-optimum)<1e-9
                rows.append(make_row(uc,key,rec['family'],method,score,optimum,x,digest,'20261118_classical_reexecution'))
        traces.append({'use_case':uc,'case':key,**meta})
    summary=[]
    for uc in ['TS','QoS','NES']:
        for method in METHODS:
            selected=[r for r in rows if r['use_case']==uc and r['method']==method]
            vals=np.array([float(r['normalized_percent']) for r in selected])
            summary.append({'use_case':uc,'method':method,'n_inputs':len(vals),'mean_percent':float(vals.mean()),
                            'min_percent':float(vals.min()),'std_percent':float(vals.std(ddof=1)),
                            'optimum_hit_percent':100.*np.mean([int(r['optimum_hit']) for r in selected]),
                            'mean_raw_utility':float(np.mean([float(r['utility']) for r in selected]))})
    write_csv(out/'assignment_performance_per_input.csv',rows)
    write_csv(out/'assignment_performance_summary.csv',summary)
    (out/'local_search_trace.json').write_text(json.dumps(traces,separators=(',',':'))+'\n')
    meta={'date':'2026-11-18','inputs':len(inputs),'classical_assignments_reexecuted':len(inputs)*3,
          'python':platform.python_version(),'numpy':np.__version__,
          'ue_order':'UE ID order, no utility/density sorting; choose highest-utility available target; lowest target ID ties',
          'local_search':'unchanged link_swap: utility link-order start; up to 3 first-improvement relocation/swap passes; no restarts, neutral moves, or repair',
          'hungarian':'exact capacity-slot matching for unit-demand Fig.4; no Fig.5 PRB repair',
          'q_xapp':'Original Fig.4 Proposed results reused and relabelled; no new quantum execution in this update. See metadata.json for original run provenance.',
          'local_search_source_sha256':sha(ROOT/'source/pairswap_local_search.py'),
          'input_file_sha256':sha(out/'benchmark_inputs.json'),'original_results_sha256':sha(out/'local_utility_per_input.csv'),
          'normalization':'mean of per-input 100 * utility / exact feasible optimum; 0/0 = 100',
          'checks':{'every_input_hash_matches':True,'all_classical_assignments_feasible':True,
                    'original_ue_order_and_hungarian_scores_reproduced':True,'reference_classical_scores_reproduced':True,
                    'reference_local_search_assignments_reproduced':True,'hungarian_equals_exhaustive_optimum':True,
                    'q_xapp_scores_unchanged':True}}
    (out/'four_method_metadata.json').write_text(json.dumps(meta,indent=2)+'\n')
    for r in summary:print(f"{r['use_case']:3s} {r['method']:12s} {r['mean_percent']:.9f}% (n={r['n_inputs']})")
    print('Verified all 23,781 classical assignments and retained 7,927 Q-xApp records.')
if __name__=='__main__':main()
