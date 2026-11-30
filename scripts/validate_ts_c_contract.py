#!/usr/bin/env python3
import json
import os
import re
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_TS = os.path.join(_ROOT, "flexric", "xApp", "qxapp_ts_template.py")
_C = os.path.join(_ROOT, "flexric", "xApp", "qxapp_unified.c")

METHOD = "quantum-template-v2-20q-caponly-AQk1-132x-pool16"
SINR = '{"sinr":[[17.01,0,1.19],[4.55,0,2.58],[0,5.78,1.8],[1.4,0,13.77]]}'


def _run(args, stdin=SINR, timeout=180):
    p = subprocess.run([sys.executable, _TS] + args, input=stdin.encode(),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=timeout)
    return p.returncode, p.stdout.decode(), p.stderr.decode()


def _c_extract_str(buf, key):
    m = re.search(r'"%s"\s*:\s*"([^"]*)"' % re.escape(key), buf)
    return m.group(1) if m else None


def _c_extract_bool(buf, key):
    m = re.search(r'"%s"\s*:\s*(true|false)' % re.escape(key), buf)
    return (m.group(1) == "true") if m else None


def _c_extract_assignment(buf):
    m = re.search(r'"assignment"\s*:\s*\[\s*(-?\d+)\s*,\s*(-?\d+)\s*,'
                  r'\s*(-?\d+)\s*,\s*(-?\d+)', buf)
    return [int(x) for x in m.groups()] if m else None


def qiskit_available():
    try:
        subprocess.run([sys.executable, "-c", "import qiskit"], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def c_uses_args():
    with open(_C) as f:
        src = f.read()
    need = ["--qual-lambda 3.0", "--copies 6", "--shots 22",
            "--pool-size 16", "--max-per-cell", METHOD]
    missing = [n for n in need if n not in src]
    legacy = "--feas-iter=1 --qual-iter=1" in src or "--aa-mode" in src
    return {"name": "c_invocation_uses_template_args", "missing": missing,
            "legacy_present": legacy,
            "pass": not missing and not legacy}


def c_classifier_patterns():
    with open(os.path.join(_ROOT, "flexric", "xApp",
                           "qxapp_ts_classify.h")) as f:
        src = f.read()
    pats = ["is a legacy-two-stage argument", "no accepted candidate",
            "cannot be mixed", "ts_classify_run_failure", "ts_validate_result"]
    missing = [p for p in pats if p not in src]
    return {"name": "c_classifier_patterns_present", "missing": missing,
            "pass": not missing}


def c_deadline_semantics():
    with open(_C) as f:
        src = f.read()
    startup_abort = ("STARTUP REJECTED" in src
                     and "ts_quantum_requested()" in src
                     and "ts_preflight_deadline_ok()" in src)
    runtime_failclosed = ("runtime fail-closed" in src
                          and "ts_quantum_requested()" in src)
    return {"name": "c_deadline_two_semantics",
            "startup_abort_present": startup_abort,
            "runtime_failclosed_present": runtime_failclosed,
            "pass": bool(startup_abort and runtime_failclosed)}


def _find_posix_cc():
    import shutil
    for cc in ("cc", "gcc", "clang"):
        if shutil.which(cc):
            return cc
    return None


def _find_vsdevcmd():
    if os.name != "nt":
        return None
    pf86 = os.environ.get("ProgramFiles(x86)",
                          r"C:\Program Files (x86)")
    vswhere = os.path.join(pf86, "Microsoft Visual Studio", "Installer",
                           "vswhere.exe")
    if not os.path.exists(vswhere):
        return None
    import subprocess
    try:
        cp = subprocess.run(
            [vswhere, "-latest", "-products", "*", "-requires",
             "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
             "-property", "installationPath"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
        inst = cp.stdout.decode().strip().splitlines()
        for p in inst:
            bat = os.path.join(p.strip(), "Common7", "Tools", "VsDevCmd.bat")
            if os.path.exists(bat):
                return bat
    except Exception:
        return None
    return None


def compiled_c_classifier_test():
    import subprocess
    import tempfile
    test_c = os.path.join(_ROOT, "flexric", "xApp", "tests",
                          "test_ts_classify.c")
    posix = _find_posix_cc()
    try:
        if posix:
            with tempfile.TemporaryDirectory(prefix="ts_classify_") as td:
                out_bin = os.path.join(td, "test_ts_classify_bin")
                cp = subprocess.run([posix, "-std=c11", "-Wall", "-o", out_bin,
                                     test_c], stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=90, cwd=td)
                if cp.returncode != 0:
                    return {"name": "c_classifier_compiled_test",
                            "status": "FAIL", "compiler": posix,
                            "compile_error": cp.stdout.decode()[-500:],
                            "pass": False}
                run = subprocess.run([out_bin], stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, timeout=30,
                                     cwd=td)
                txt = run.stdout.decode()
                ok = run.returncode == 0 and "TS_CLASSIFY_TEST=PASS" in txt
                return {"name": "c_classifier_compiled_test", "status": "RUN",
                        "compiler": posix, "rc": run.returncode,
                        "tail": txt.strip().splitlines()[-1]
                        if txt.strip() else "", "pass": ok}
        vsdev = _find_vsdevcmd()
        if vsdev:
            with tempfile.TemporaryDirectory(prefix="ts_classify_") as td:
                out_exe = os.path.join(td, "test_ts_classify.exe")
                out_obj = os.path.join(td, "test_ts_classify.obj")
                out_pdb = os.path.join(td, "test_ts_classify.pdb")
                bat = os.path.join(td, "run_ts_classify.bat")
                with open(bat, "w") as bf:
                    bf.write("@echo off\r\n")
                    bf.write('call "%s" -arch=x64 -no_logo\r\n' % vsdev)
                    bf.write('cl /nologo /std:c11 /W4 /Fe:"%s" /Fo:"%s" '
                             '/Fd:"%s" "%s"\r\n'
                             % (out_exe, out_obj, out_pdb, test_c))
                    bf.write("if errorlevel 1 exit /b 1\r\n")
                    bf.write('"%s"\r\n' % out_exe)
                run = subprocess.run(["cmd", "/c", bat], stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, timeout=180,
                                     cwd=td)
                txt = run.stdout.decode(errors="replace")
                ok = run.returncode == 0 and "TS_CLASSIFY_TEST=PASS" in txt
                return {"name": "c_classifier_compiled_test", "status": "RUN",
                        "compiler": "msvc-cl (via VsDevCmd)",
                        "rc": run.returncode,
                        "tail": txt.strip().splitlines()[-1]
                        if txt.strip() else "",
                        "compile_tail": txt[-600:] if not ok else "",
                        "pass": ok}
    except Exception as e:
        return {"name": "c_classifier_compiled_test", "status": "ERROR",
                "error": repr(e), "pass": False}
    return {"name": "c_classifier_compiled_test", "status": "SKIP",
            "reason": "no C toolchain discoverable (cc/gcc/clang or MSVC "
                      "cl via vswhere/VsDevCmd)", "pass": True}


def main():
    report = {"suite": "ts_c_contract", "checks": []}
    report["checks"].append(c_uses_args())
    report["checks"].append(c_classifier_patterns())
    report["checks"].append(c_deadline_semantics())
    report["checks"].append(compiled_c_classifier_test())

    if not qiskit_available():
        report["status"] = "PARTIAL-SKIP"
        report["note"] = "qiskit unavailable: ran static C-source checks only"
        _emit(report)
        return 0 if all(c["pass"] for c in report["checks"]) else 1

    rc, out, err = _run(["--qual-lambda", "3.0", "--copies", "6", "--shots",
                         "22", "--pool-size", "16", "--max-per-cell", "2",
                         "--seed", "11"], timeout=600)
    method = _c_extract_str(out, "method")
    assign = _c_extract_assignment(out)
    fam = _c_extract_str(out, "solver_family")
    cmode = _c_extract_str(out, "constraint_mode")
    formal = _c_extract_bool(out, "formal_aa")
    feasible = assign is not None and all(0 <= c < 3 for c in assign) and         max(assign.count(c) for c in range(3)) <= 2
    report["checks"].append({
        "name": "c1_template_invocation_parseable", "rc": rc, "method": method,
        "assignment": assign, "feasible": feasible,
        "pass": rc == 0 and method == METHOD and assign is not None
        and feasible})
    report["checks"].append({
        "name": "c3_capabilities_satisfy_controller",
        "solver_family": fam, "constraint_mode": cmode, "formal_aa": formal,
        "pass": fam == "weighted-aa" and cmode == "cap-only" and formal is True})

    rc2, _, _ = _run(["--feas-iter=1", "--qual-iter=1"], timeout=60)
    report["checks"].append({
        "name": "c2_unknown_arguments_rejected", "rc": rc2, "pass": rc2 != 0})

    rc3, _, err3 = _run(["--max-per-cell", "2"], stdin='{"sinr": [[1, 2]]}',
                        timeout=120)
    report["checks"].append({
        "name": "c4_invalid_input_rejected", "rc": rc3,
        "stderr_head": err3.strip().splitlines()[-1] if err3.strip() else "",
        "pass": rc3 != 0})

    all_pass = all(c["pass"] for c in report["checks"])
    compiled = next((c for c in report["checks"]
                     if c["name"] == "c_classifier_compiled_test"), None)
    compiled_ran = compiled is not None and compiled.get("status") == "RUN"
    if not all_pass:
        report["status"] = "FAIL"
    elif compiled_ran:
        report["status"] = "PASS"
    else:
        report["status"] = "PARTIAL-SKIP"
        report["partial_skip_reason"] = (
            "runnable checks passed; the compiled C classifier harness was "
            "skipped (no C toolchain discoverable) — run in an env with a C "
            "compiler for a full PASS")
    _emit(report)
    return 0 if report["status"] in ("PASS", "PARTIAL-SKIP") else 1


def _emit(report):
    report_dir = os.environ.get("QXAPP_REPORT_DIR",
                                os.path.join(_ROOT, "reports"))
    os.makedirs(report_dir, exist_ok=True)
    out = os.path.join(report_dir, "ts_c_contract_report.json")
    try:
        with open(out, "w") as f:
            json.dump(report, f, indent=2)
        report["report_path"] = out
    except OSError:
        pass
    print(json.dumps(report, indent=2))
    print("TS_C_CONTRACT=%s" % report.get("status", "?"))


if __name__ == "__main__":
    sys.exit(main())
