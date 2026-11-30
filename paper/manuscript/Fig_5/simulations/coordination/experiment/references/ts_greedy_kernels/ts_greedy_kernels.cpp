#include <algorithm>
#include <chrono>
#include <cmath>
#include <limits>
#include <vector>

namespace {
using Clock = std::chrono::steady_clock;

struct Link {
    double utility;
    int ue;
    int ru;
};

struct Workspace {
    int n, m, cap;
    const double* utility;
    std::vector<int> load;
    std::vector<int> assignment;
    std::vector<Link> links;

    Workspace(int ue_count, int ru_count, int capacity, const double* values)
        : n(ue_count), m(ru_count), cap(capacity), utility(values),
          load(ru_count), assignment(ue_count), links(ue_count * ru_count) {}
};

void ue_order(Workspace& w) {
    std::fill(w.load.begin(), w.load.end(), 0);
    for (int u = 0; u < w.n; ++u) {
        const double* row = w.utility + u * w.m;
        int selected = -1;
        double best = -std::numeric_limits<double>::infinity();
        for (int c = 0; c < w.m; ++c) {
            if (w.load[c] < w.cap && row[c] > best) {
                selected = c;
                best = row[c];
            }
        }
        w.assignment[u] = selected;

        ++w.load[selected];
    }
}

void link_order(Workspace& w) {
    std::fill(w.load.begin(), w.load.end(), 0);
    std::fill(w.assignment.begin(), w.assignment.end(), -1);
    for (int u = 0; u < w.n; ++u) {
        for (int c = 0; c < w.m; ++c) {
            int i = u * w.m + c;
            w.links[i] = {w.utility[i], u, c};
        }
    }
    std::sort(w.links.begin(), w.links.end(), [](const Link& a, const Link& b) {
        if (a.utility != b.utility) return a.utility > b.utility;
        if (a.ue != b.ue) return a.ue < b.ue;
        return a.ru < b.ru;
    });
    int remaining = w.n;
    for (const Link& edge : w.links) {
        if (w.assignment[edge.ue] < 0 && w.load[edge.ru] < w.cap) {
            w.assignment[edge.ue] = edge.ru;
            ++w.load[edge.ru];
            if (--remaining == 0) break;
        }
    }
}

using Solver = void(*)(Workspace&);

double elapsed_ns(Workspace& w, Solver solve, int calls) {
    auto start = Clock::now();
    for (int i = 0; i < calls; ++i) {
        solve(w);

        asm volatile("" : : "r"(w.assignment.data()) : "memory");
    }
    auto stop = Clock::now();
    return std::chrono::duration<double, std::nano>(stop-start).count();
}

int batch_size(Workspace& w, Solver solve) {
    int calls = 1;
    while (calls < 65536 && elapsed_ns(w, solve, calls) < 350000.0) {
        calls *= 2;
    }
    return calls;
}
}

extern "C" void ts_solve_once(int n, int m, int cap, const double* utility,
                               int method, int* assignment) {
    Workspace w(n, m, cap, utility);
    (method == 0 ? ue_order : link_order)(w);
    std::copy(w.assignment.begin(), w.assignment.end(), assignment);
}

extern "C" void ts_benchmark(int n, int m, int cap, const double* utility,
                              int rounds, int first, double* ns_ue, double* ns_link,
                              int* calls, int* out_ue, int* out_link) {
    Workspace w(n, m, cap, utility);
    Solver solvers[2] = {ue_order, link_order};
    double* samples[2] = {ns_ue, ns_link};
    for (int j=0; j<2; ++j) {
        int method = (first+j) % 2;
        for (int warm=0; warm<3; ++warm) solvers[method](w);
        calls[method] = batch_size(w, solvers[method]);
    }
    for (int round=0; round<rounds; ++round) {
        for (int j=0; j<2; ++j) {
            int method = (first+round+j) % 2;
            samples[method][round] = elapsed_ns(w, solvers[method], calls[method]) / calls[method];
            if (round+1 == rounds) {
                std::copy(w.assignment.begin(), w.assignment.end(), method ? out_link : out_ue);
            }
        }
    }
}
