#!/usr/bin/env python3
CAPABILITY_FIELDS = ("solver_family", "oracle_type", "formal_aa",
                     "constraint_mode", "selection_mode")

SOLVER_FAMILIES = ("weighted-aa", "threshold-aa", "gated-heuristic",
                   "legacy-two-stage")
ORACLE_TYPES = ("soft-cost", "boolean-threshold", "gated-soft", "two-stage")
CONSTRAINT_MODES = ("cap-only", "weighted-prb", "distinct-drb")
SELECTION_MODES = ("classical-best-of-candidates", "top20-rescore",
                   "good-branch-argmax", "exact-drb")

BACKEND_LABELS = {"reference": "reference-statevector",
                  "aer": "aer-statevector"}


def backend_label(token):
    return BACKEND_LABELS.get(token, token)


def normalize_constraint_mode(mode):
    if mode in ("unit-count", "cap-only"):
        return "cap-only"
    if mode == "weighted-prb":
        return "weighted-prb"
    if mode == "distinct-drb":
        return "distinct-drb"
    raise ValueError("unknown constraint_mode %r" % (mode,))


def make_capabilities(solver_family, oracle_type, formal_aa, constraint_mode,
                      selection_mode):
    constraint_mode = normalize_constraint_mode(constraint_mode)
    if solver_family not in SOLVER_FAMILIES:
        raise ValueError("unknown solver_family %r" % (solver_family,))
    if oracle_type not in ORACLE_TYPES:
        raise ValueError("unknown oracle_type %r" % (oracle_type,))
    if not isinstance(formal_aa, bool):
        raise ValueError("formal_aa must be a bool, got %r" % (formal_aa,))
    if constraint_mode not in CONSTRAINT_MODES:
        raise ValueError("unknown constraint_mode %r" % (constraint_mode,))
    if selection_mode not in SELECTION_MODES:
        raise ValueError("unknown selection_mode %r" % (selection_mode,))
    return {
        "solver_family": solver_family,
        "oracle_type": oracle_type,
        "formal_aa": formal_aa,
        "constraint_mode": constraint_mode,
        "selection_mode": selection_mode,
    }


def validate_capabilities(caps):
    if not isinstance(caps, dict):
        raise ValueError("capabilities must be a dict")
    for f in CAPABILITY_FIELDS:
        if f not in caps:
            raise ValueError("missing capability field %r" % (f,))
    make_capabilities(caps["solver_family"], caps["oracle_type"],
                      caps["formal_aa"], caps["constraint_mode"],
                      caps["selection_mode"])
    return caps


def requires(caps, required):
    if not isinstance(caps, dict):
        return False
    for k, want in required.items():
        if k not in caps or caps[k] != want:
            return False
    return True


def ts_weighted_aa_v5():
    return make_capabilities("weighted-aa", "soft-cost", True, "cap-only",
                             "classical-best-of-candidates")


def ts_threshold_aa(constraint_mode="cap-only"):
    return make_capabilities("threshold-aa", "boolean-threshold", True,
                             constraint_mode, "classical-best-of-candidates")


def ts_legacy_two_stage():
    return make_capabilities("legacy-two-stage", "two-stage", False,
                             "cap-only", "top20-rescore")


def weighted_aa_section16(constraint_mode, backend_mode):
    sel = ("good-branch-argmax" if backend_mode == "statevector"
           else "classical-best-of-candidates")
    return make_capabilities("weighted-aa", "soft-cost", True,
                             constraint_mode, sel)


def gated_heuristic_section16(constraint_mode):
    return make_capabilities("gated-heuristic", "gated-soft", False,
                             constraint_mode, "top20-rescore")


def gated_solver(constraint_mode="cap-only", selection_mode="top20-rescore"):
    return make_capabilities("gated-heuristic", "gated-soft", False,
                             constraint_mode, selection_mode)


def ts_qpu_template():
    return make_capabilities("weighted-aa", "soft-cost", True, "cap-only",
                             "classical-best-of-candidates")
