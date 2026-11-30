#define main archived_benchmark_main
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
    std::cout << "\n";
  }
}
