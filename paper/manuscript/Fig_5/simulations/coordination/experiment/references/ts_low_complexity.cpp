#include "../ts_greedy_kernels/ts_greedy_kernels.cpp"

#include <cstdint>
#include <cstdio>
#include <fstream>
#include <random>
#include <string>

namespace {
constexpr int kRounds = 9;
constexpr double kInf = std::numeric_limits<double>::infinity();

struct Input {
    int n, m, cap, family, instance;
    std::vector<double> rate;
};

struct Extra {
    std::vector<int> best, second, row_match, way, column_of;
    std::vector<double> u, v, minv;
    std::vector<char> used;
};

double value(const Workspace& w, int ue, int ru) { return w.utility[ue * w.m + ru]; }

void top_two(Workspace& w, Extra& x, int ue) {
    int first = -1, next = -1;
    for (int c = 0; c < w.m; ++c) {
        if (w.load[c] >= w.cap) continue;
        if (first < 0 || value(w, ue, c) > value(w, ue, first)) {
            next = first;
            first = c;
        } else if (next < 0 || value(w, ue, c) > value(w, ue, next)) {
            next = c;
        }
    }
    x.best[ue] = first;
    x.second[ue] = next;
}

void regret(Workspace& w, Extra& x) {
    std::fill(w.load.begin(), w.load.end(), 0);
    std::fill(w.assignment.begin(), w.assignment.end(), -1);
    for (int ue = 0; ue < w.n; ++ue) top_two(w, x, ue);
    for (int step = 0; step < w.n; ++step) {
        int chosen = -1;
        double largest = -kInf;
        for (int ue = 0; ue < w.n; ++ue) {
            if (w.assignment[ue] >= 0) continue;
            double loss = x.second[ue] < 0 ? kInf : value(w, ue, x.best[ue]) - value(w, ue, x.second[ue]);
            if (loss > largest) {
                largest = loss;
                chosen = ue;
            }
        }
        int ru = x.best[chosen];
        w.assignment[chosen] = ru;
        if (++w.load[ru] == w.cap) {
            for (int ue = 0; ue < w.n; ++ue) {
                if (w.assignment[ue] < 0 && (x.best[ue] == ru || x.second[ue] == ru)) top_two(w, x, ue);
            }
        }
    }
}

void improve(Workspace& w) {
    for (int pass = 0; pass < 3; ++pass) {
        bool changed = false;
        for (int a = 0; a < w.n; ++a) {
            for (int c = 0; c < w.m; ++c) {
                int current = w.assignment[a];
                if (c != current && w.load[c] < w.cap && value(w, a, c) > value(w, a, current) + 1e-12) {
                    --w.load[current];
                    ++w.load[c];
                    w.assignment[a] = c;
                    changed = true;
                }
            }
            for (int b = a + 1; b < w.n; ++b) {
                int ca = w.assignment[a], cb = w.assignment[b];
                if (ca == cb) continue;
                if (value(w, a, cb) + value(w, b, ca) > value(w, a, ca) + value(w, b, cb) + 1e-12) {
                    w.assignment[a] = cb;
                    w.assignment[b] = ca;
                    changed = true;
                }
            }
        }
        if (!changed) break;
    }
}

void hungarian(Workspace& w, Extra& x) {
    int rows = w.n, columns = w.m * w.cap;
    std::fill(x.u.begin(), x.u.end(), 0.0);
    std::fill(x.v.begin(), x.v.end(), 0.0);
    std::fill(x.row_match.begin(), x.row_match.end(), 0);
    std::fill(x.way.begin(), x.way.end(), 0);
    for (int i = 1; i <= rows; ++i) {
        x.row_match[0] = i;
        int j0 = 0;
        std::fill(x.minv.begin(), x.minv.end(), kInf);
        std::fill(x.used.begin(), x.used.end(), 0);
        do {
            x.used[j0] = 1;
            int i0 = x.row_match[j0], j1 = 0;
            double delta = kInf;
            for (int j = 1; j <= columns; ++j) {
                if (x.used[j]) continue;
                double current = -value(w, i0 - 1, (j - 1) / w.cap) - x.u[i0] - x.v[j];
                if (current < x.minv[j]) {
                    x.minv[j] = current;
                    x.way[j] = j0;
                }
                if (x.minv[j] < delta) {
                    delta = x.minv[j];
                    j1 = j;
                }
            }
            for (int j = 0; j <= columns; ++j) {
                if (x.used[j]) {
                    x.u[x.row_match[j]] += delta;
                    x.v[j] -= delta;
                } else {
                    x.minv[j] -= delta;
                }
            }
            j0 = j1;
        } while (x.row_match[j0] != 0);
        do {
            int j1 = x.way[j0];
            x.row_match[j0] = x.row_match[j1];
            j0 = j1;
        } while (j0);
    }
    for (int j = 1; j <= columns; ++j) {
        if (x.row_match[j] > 0) w.assignment[x.row_match[j] - 1] = (j - 1) / w.cap;
    }
}

void link_swap(Workspace& w, Extra&) {
    link_order(w);
    improve(w);
}

void regret_swap(Workspace& w, Extra& x) {
    regret(w, x);
    improve(w);
}

void plain_ue(Workspace& w, Extra&) { ue_order(w); }
void plain_link(Workspace& w, Extra&) { link_order(w); }

using Method = void (*)(Workspace&, Extra&);
const Method kMethods[] = {plain_ue, plain_link, regret, link_swap, regret_swap, hungarian};
const char* kNames[] = {"ue_order", "link_order", "regret", "link_swap", "regret_swap", "exact_hungarian"};
constexpr int kCount = 6;

Extra make_extra(int n, int m, int cap) {
    int columns = m * cap;
    Extra x;
    x.best.resize(n);
    x.second.resize(n);
    x.row_match.resize(columns + 1);
    x.way.resize(columns + 1);
    x.u.resize(n + 1);
    x.v.resize(columns + 1);
    x.minv.resize(columns + 1);
    x.used.resize(columns + 1);
    return x;
}

double median(std::vector<double> values) {
    std::nth_element(values.begin(), values.begin() + values.size() / 2, values.end());
    return values[values.size() / 2];
}

double timer_overhead() {
    std::vector<double> samples(20000);
    for (double& sample : samples) {
        auto start = Clock::now();
        auto stop = Clock::now();
        sample = std::chrono::duration<double, std::nano>(stop - start).count();
    }
    return median(samples);
}
}

int main(int, char** argv) {
    std::ifstream file(argv[1], std::ios::binary);
    std::vector<Input> inputs;
    std::int32_t head[5];
    while (file.read(reinterpret_cast<char*>(head), sizeof(head))) {
        Input in{head[0], head[1], head[2], head[3], head[4], std::vector<double>(head[0] * head[1])};
        file.read(reinterpret_cast<char*>(in.rate.data()), sizeof(double) * in.rate.size());
        inputs.push_back(std::move(in));
    }
    double overhead = timer_overhead();
    std::fprintf(stderr, "timer overhead ns %.1f inputs %zu\n", overhead, inputs.size());
    std::printf("n,m,cap,family,instance,method,median_ns,assignment\n");
    std::mt19937 engine(20261110);
    std::size_t first = 0;
    while (first < inputs.size()) {
        std::size_t last = first;
        while (last < inputs.size() && inputs[last].n == inputs[first].n) ++last;
        const int n = inputs[first].n, m = inputs[first].m, cap = inputs[first].cap;
        Workspace w(n, m, cap, inputs[first].rate.data());
        Extra x = make_extra(n, m, cap);
        std::vector<int> order(last - first);
        for (std::size_t i = 0; i < order.size(); ++i) order[i] = static_cast<int>(first + i);
        std::vector<std::vector<std::vector<double>>> samples(
            kCount, std::vector<std::vector<double>>(order.size()));
        std::vector<std::vector<std::string>> results(kCount, std::vector<std::string>(order.size()));
        for (int round = 0; round < kRounds; ++round) {
            std::shuffle(order.begin(), order.end(), engine);
            for (int position : order) {
                const int slot = position - static_cast<int>(first);
                w.utility = inputs[position].rate.data();
                for (int j = 0; j < kCount; ++j) {
                    const int method = (j + round) % kCount;
                    auto start = Clock::now();
                    kMethods[method](w, x);
                    asm volatile("" : : "r"(w.assignment.data()) : "memory");
                    auto stop = Clock::now();
                    samples[method][slot].push_back(
                        std::chrono::duration<double, std::nano>(stop - start).count() - overhead);
                    if (round == kRounds - 1) {
                        std::string text;
                        for (int ue = 0; ue < n; ++ue) text += (ue ? " " : "") + std::to_string(w.assignment[ue]);
                        results[method][slot] = text;
                    }
                }
            }
        }
        for (std::size_t slot = 0; slot < order.size(); ++slot) {
            const Input& in = inputs[first + slot];
            for (int j = 0; j < kCount; ++j) {
                std::printf("%d,%d,%d,%d,%d,%s,%.1f,%s\n", in.n, in.m, in.cap, in.family, in.instance, kNames[j],
                            median(samples[j][slot]), results[j][slot].c_str());
            }
        }
        std::fflush(stdout);
        std::fprintf(stderr, "done n=%d\n", n);
        first = last;
    }
    return 0;
}
