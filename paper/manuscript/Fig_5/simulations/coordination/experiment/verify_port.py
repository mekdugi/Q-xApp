import csv
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/'source_code'))
from pairswap_local_search import link_swap

driver = ROOT/'references/port_driver.cpp'
driver.write_text('''#define main archived_benchmark_main
#include "circuit/ts_low_complexity.cpp"
#undef main
#include <iostream>
int main() {
  int n,m,cap;
  while (std::cin >> n >> m >> cap) {
    std::vector<double> rates(n*m);
    for(auto& x: rates) std::cin >> x;
    Workspace w(n,m,cap,rates.data()); Extra x=make_extra(n,m,cap);
    link_swap(w,x);
    for(int a:w.assignment) std::cout << a << " ";
    std::cout << "\\n";
  }
}
''')
exe=ROOT/'references/port_driver'
subprocess.run(['g++','-O2','-std=c++17',str(driver),'-o',str(exe)],check=True)
rng=np.random.default_rng(20261118)
instances=[]
for k in range(300):
    n=int(rng.integers(4,41)); m=int(rng.integers(2,8)); cap=(n+m-1)//m
    a=rng.uniform(0,30,(n,m)) if k%2 else rng.integers(0,20,(n,m)).astype(float)
    instances.append((n,m,cap,a))
inp=''.join(f'{n} {m} {cap}\n'+' '.join(format(float(v),'.17g') for v in a.ravel())+'\n'
            for n,m,cap,a in instances)
out=subprocess.run([str(exe)],input=inp,text=True,check=True,capture_output=True)
for case, ((n,m,cap,a), line) in enumerate(zip(instances,out.stdout.splitlines())):
    got,_=link_swap(range(n),dict.fromkeys(range(n),1),dict(enumerate(a)),[cap]*m)
    assert tuple(got[u] for u in range(n))==tuple(map(int,line.split())), case
assert len(out.stdout.splitlines())==len(instances)
result={'source_TS_assignment_equivalence_cases':len(instances),
        'cases_with_tied_utilities':150,'all_assignments_identical':True}
(ROOT/'port_verification.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result))
