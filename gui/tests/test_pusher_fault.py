import importlib.util
import json
import math
import os
import sys
import threading
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
GUI_ROOT = os.path.normpath(os.path.join(HERE, ".."))
PUSHER_PATH = os.path.join(GUI_ROOT, "src", "copy_sim_data_pusher.py")
FIXTURES = os.path.join(HERE, "fixtures")

if "influxdb" not in sys.modules:
    _m = types.ModuleType("influxdb")

    class _StubClient:
        def __init__(self, **kwargs):
            pass

    _m.InfluxDBClient = _StubClient
    sys.modules["influxdb"] = _m

_spec = importlib.util.spec_from_file_location("qx_pusher", PUSHER_PATH)
pusher = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pusher)

BASE = 4627448617123184740


class FakeInflux:
    def __init__(self):
        self.batches = []
        self.fail_next = 0
        self.false_next = 0
        self.partial_next = 0

    def write_points(self, points, time_precision=None):
        if self.fail_next > 0:
            self.fail_next -= 1
            raise RuntimeError("influx down (injected)")
        if self.false_next > 0:
            self.false_next -= 1
            return False
        if self.partial_next > 0:
            self.partial_next -= 1
            self.batches.append([dict(p) for p in points])
            raise RuntimeError("connection dropped after apply (injected)")
        self.batches.append([dict(p) for p in points])
        return True

    @property
    def points(self):
        return [p for b in self.batches for p in b]


def key(p):
    return (p["measurement"], tuple(sorted(p.get("tags", {}).items())),
            p.get("time"))


def source_event(p):
    return (p["measurement"], tuple(sorted(p.get("tags", {}).items())),
            p["fields"].get("src_ts", p.get("time")))


def assert_injective(client_or_points):
    points = (client_or_points.points
              if hasattr(client_or_points, "points") else client_or_points)
    fwd, rev = {}, {}
    for p in points:
        ev, idt = source_event(p), key(p)
        fwd.setdefault(ev, set()).add(idt)
        rev.setdefault(idt, set()).add(ev)
    for ev, ids in fwd.items():
        assert len(ids) == 1, f"event {ev} -> {len(ids)} identities (dup)"
    for idt, evs in rev.items():
        assert len(evs) == 1, f"identity {idt} <- {len(evs)} events (loss)"


CELL_HDR = ("timestamp,ueImsiComplete,L3 serving SINR,"
            "L3 neigh SINR 4,L3 neigh SINR 5\n")


def cell_row(delta_ms, ue="00001", srv="15.5", s4="7.7", s5="3.3"):
    return f"{BASE + delta_ms},{ue},{srv},{s4},{s5}\n"


@pytest.fixture
def env(tmp_path):
    e = types.SimpleNamespace()
    e.cell = str(tmp_path / "cu-cp-cell-2.txt")
    e.core = str(tmp_path / "ue_position.txt")
    e.cur = str(tmp_path / ".pusher_cursor.json")
    e.out = str(tmp_path / ".pusher_outbox.json")
    e.client = FakeInflux()
    e.tmp = tmp_path
    return e


def poll(e, path, cursor, pending, core_files=None):
    pusher.process_file(path, e.client, cursor, pending,
                        core_files=core_files, cursor_path=e.cur,
                        outbox_path=e.out)


def test_write_fail_once_then_success_no_loss_no_dup(env):
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR + cell_row(0))
    cursor, pending = {}, {}
    env.client.fail_next = 1
    poll(env, env.cell, cursor, pending)
    assert env.client.batches == []
    assert not os.path.exists(env.cur)
    assert env.cell in pending
    assert pusher.load_outbox(env.out)
    poll(env, env.cell, cursor, pending)
    assert len(env.client.batches) == 1
    assert os.path.exists(env.cur)
    assert pusher.load_outbox(env.out) == {}
    poll(env, env.cell, cursor, pending)
    assert len(env.client.batches) == 1
    assert_injective(env.client)
    assert len(env.client.points) == 3


def test_write_points_false_is_failure(env):
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR + cell_row(0))
    cursor, pending = {}, {}
    env.client.false_next = 1
    poll(env, env.cell, cursor, pending)
    assert env.client.batches == []
    assert not os.path.exists(env.cur)
    assert env.cell in pending
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) == 3
    assert_injective(env.client)


def test_partial_apply_then_process_death_no_loss_no_dup(env):
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR + cell_row(0) + cell_row(100))
    cursor, pending = {}, {}
    env.client.partial_next = 1
    poll(env, env.cell, cursor, pending)
    assert not os.path.exists(env.cur)
    cursor2 = pusher.load_cursor(env.cur)
    pending2 = pusher.load_outbox(env.out)
    assert env.cell in pending2
    poll(env, env.cell, cursor2, pending2)
    assert os.path.exists(env.cur)
    events = {source_event(p) for p in env.client.points}
    assert len(events) == 6
    assert_injective(env.client)


def test_restart_no_duplicate(env):
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR + cell_row(0))
    cursor, pending = {}, {}
    poll(env, env.cell, cursor, pending)
    n = len(env.client.points)
    assert n == 3
    cursor2 = pusher.load_cursor(env.cur)
    pending2 = pusher.load_outbox(env.out)
    poll(env, env.cell, cursor2, pending2)
    assert len(env.client.points) == n
    assert_injective(env.client)


def test_integer_delta_timestamps_and_continuity(env):
    cursor, pending = {}, {}
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR + cell_row(0) + cell_row(100) + cell_row(200))
    poll(env, env.cell, cursor, pending)
    with open(env.cell, "a", newline="") as f:
        f.write(cell_row(300))
    poll(env, env.cell, cursor, pending)
    times = sorted({p["time"] for p in env.client.points})
    assert [t - times[0] for t in times] == [0, 100, 200, 300]
    assert_injective(env.client)


def test_regressing_raw_timestamp_isolated(env):
    cursor, pending = {}, {}
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR + cell_row(100) + cell_row(0)
                + cell_row(200))
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) == 6
    times = sorted({p["time"] for p in env.client.points})
    assert times[1] - times[0] == 100
    assert_injective(env.client)


def test_real_du_cell_2_fixture_injective():
    with open(os.path.join(FIXTURES, "du-cell-2.txt")) as f:
        lines = [ln.strip() for ln in f if ln.strip()]
    header, rows = lines[0], lines[1:]
    raws = sorted({int(r.split(",")[0]) for r in rows})
    points, bad, base_raw, last_raw = pusher.build_points(
        "du-cell-2.txt", header, rows, wall_ms=1_000_000, epoch_ms=1_000_000)
    assert bad == 0
    assert len(points) == 368
    idents = {key(p) for p in points}
    assert len(idents) == 368
    assert_injective(points)
    times = sorted({p["time"] for p in points})
    assert len(times) == len(raws) == 8
    assert [t - times[0] for t in times] == [r - raws[0] for r in raws]
    assert base_raw == raws[0] and last_raw == raws[-1]


def test_real_cu_up_fixture_populated_values_preserved():
    with open(os.path.join(FIXTURES, "cu-up-cell-2.txt")) as f:
        lines = [ln.strip() for ln in f if ln.strip()]
    header, rows = lines[0], lines[1:]
    raw_headers = [h.strip() for h in header.split(",")]
    tgt = {
        "QosFlow.PdcpPduVolumeDL_Filter.UEID(txPdcpPduBytesNrRlc)":
            "qosflow_pdcppduvolumedl_filter_ueid(txpdcppdubytesnrrlc)",
        "DRB.PdcpPduNbrDl.Qos.UEID (txPdcpPduNrRlc)":
            "drb_pdcppdunbrdl_qos_ueid(txpdcppdunrrlc)",
    }
    expected = {}
    for raw_name, legacy in tgt.items():
        idx = raw_headers.index(raw_name)
        for r in rows:
            fs = r.split(",")
            if len(fs) > idx and fs[idx] != "":
                k = f"ue_{int(fs[1])}_{legacy}"
                expected[k] = expected.get(k, 0) + 1
    assert sum(expected.values()) == 32
    points, bad, _, _ = pusher.build_points(
        "cu-up-cell-2.txt", header, rows, wall_ms=1_000_000,
        epoch_ms=1_000_000)
    assert bad == 0
    got = {}
    for p in points:
        got[p["measurement"]] = got.get(p["measurement"], 0) + 1
    assert got == expected
    assert len(points) == 32
    assert len({key(p) for p in points}) == 32
    assert_injective(points)
    for p in points:
        assert isinstance(p["fields"]["value"], float)


def test_append_truncate_and_rotation(env):
    cursor, pending = {}, {}
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR + cell_row(0) + cell_row(100))
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) == 6
    with open(env.cell, "a", newline="") as f:
        f.write(cell_row(200))
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) == 9
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR + cell_row(30000))
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) == 12
    size_before = os.path.getsize(env.cell)
    os.unlink(env.cell)
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR + cell_row(40000))
    assert os.path.getsize(env.cell) == size_before
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) == 15
    assert_injective(env.client)


def test_inplace_rewrite_same_inode_size_header_tail64(env):
    cursor, pending = {}, {}
    rows = [cell_row(0, srv="15.5"), cell_row(100), cell_row(200)]
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR + "".join(rows))
    poll(env, env.cell, cursor, pending)
    before = len(env.client.points)
    assert before == 9
    st_before = os.stat(env.cell)
    new_first = cell_row(0, srv="25.5")
    assert len(new_first) == len(rows[0])
    with open(env.cell, "r+b") as f:
        f.seek(len(CELL_HDR))
        f.write(new_first.encode())
    st_after = os.stat(env.cell)
    assert st_after.st_ino == st_before.st_ino
    assert st_after.st_size == st_before.st_size
    with open(env.cell, "rb") as f:
        blob = f.read()
    assert blob[-64:] == (CELL_HDR + "".join(rows)).encode()[-64:]
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) - before == 9


def test_partial_final_line_held_until_complete(env):
    cursor, pending = {}, {}
    partial = f"{BASE + 100},00002,9.9,1.1,2.2"
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR + cell_row(0) + partial)
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) == 3
    with open(env.cell, "a", newline="") as f:
        f.write("\n")
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) == 6
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) == 6
    assert_injective(env.client)


def test_malformed_rows_isolated_process_survives(env):
    cursor, pending = {}, {}
    with open(env.cell, "w", newline="") as f:
        f.write(CELL_HDR
                + cell_row(0)
                + "1,2,3,4,5,6\n"
                + "1,2\n"
                + f"{BASE + 100},notanint,1.0,2.0,3.0\n"
                + cell_row(200, ue="00002"))
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) == 6
    assert_injective(env.client)
    with open(env.cell, "a", newline="") as f:
        f.write(cell_row(300))
    poll(env, env.cell, cursor, pending)
    assert len(env.client.points) == 9


def test_neigh_sinr_4_and_5_empty_become_minus999():
    points, bad, _, _ = pusher.build_points(
        "cu-cp-cell-2.txt", CELL_HDR.strip(),
        [f"{BASE},00001,15.5,,"], wall_ms=1234)
    assert bad == 0
    by_meas = {p["measurement"]: p["fields"]["value"] for p in points}
    assert by_meas["ue_1_l3 neigh sinr 4"] == -999
    assert by_meas["ue_1_l3 neigh sinr 5"] == -999
    assert by_meas["ue_1_l3 serving sinr"] == "15.5"


def test_signed_exponent_numeric_types_and_nonfinite_isolated():
    points, bad, _, _ = pusher.build_points(
        "cu-cp-cell-2.txt", CELL_HDR.strip(),
        [f"{BASE},00001,srv,-1.5,+2",
         f"{BASE + 100},00001,srv,1e3,4.5"], wall_ms=1234)
    assert bad == 0
    vals = {(p["measurement"], p["time"]): p["fields"]["value"]
            for p in points}
    got = [v for (m, _), v in vals.items() if m == "ue_1_l3 neigh sinr 4"]
    assert sorted(got) == [-1.5, 1000.0]
    assert all(isinstance(v, float) for v in got)
    points, bad, _, _ = pusher.build_points(
        "cu-cp-cell-2.txt", CELL_HDR.strip(),
        [f"{BASE + 200},00001,srv,nan,7.7",
         f"{BASE + 300},00001,srv,inf,8.8",
         f"{BASE + 400},00001,srv,1.2.3,9.9"], wall_ms=1234)
    assert bad == 3
    meas = [p["measurement"] for p in points]
    assert meas.count("ue_1_l3 neigh sinr 4") == 0
    assert meas.count("ue_1_l3 neigh sinr 5") == 3
    for p in points:
        if p["measurement"] == "ue_1_l3 neigh sinr 5":
            assert isinstance(p["fields"]["value"], float)
            assert math.isfinite(p["fields"]["value"])


def test_core_file_uses_source_timestamp(env):
    hdr = "timestamp,id,x,y\n"
    with open(env.core, "w", newline="") as f:
        f.write(hdr + "1784439833911,2,210,320\n")
    cursor, pending = {}, {}
    poll(env, env.core, cursor, pending, core_files=[env.core])
    assert len(env.client.points) == 2
    keys1 = sorted(key(p) for p in env.client.points)
    for p in env.client.points:
        assert p["time"] == 1784439833911
        assert p["tags"] == {"id": "2"}
        assert isinstance(p["fields"]["value"], float)
    client2 = FakeInflux()
    pusher.process_file(env.core, client2, {}, {}, core_files=[env.core],
                        cursor_path=str(env.tmp / "cur2.json"),
                        outbox_path=str(env.tmp / "out2.json"))
    keys2 = sorted(key(p) for p in client2.points)
    assert keys1 == keys2


def test_core_short_rows_are_processed(env):
    hdr = "timestamp,id,x,y,simid,ESstate,currEC,maxEC,totalcurrEC\n"
    with open(env.core, "w", newline="") as f:
        f.write(hdr + "1784439833911,1,250,250,1784439833911,0,30\n")
    cursor, pending = {}, {}
    poll(env, env.core, cursor, pending, core_files=[env.core])
    assert len(env.client.points) == 5
    meas = {p["measurement"] for p in env.client.points}
    assert "ue_position_x_1" in meas and "ue_position_esstate_1" in meas
    for p in env.client.points:
        assert p["time"] == 1784439833911


def test_concurrent_config_read_no_partial_document(tmp_path):
    from test_gui_contract import dc
    path = str(tmp_path / "cfg.json")
    payloads = [json.dumps({"n": i, "pad": "x" * 500}) for i in range(300)]
    errors = []

    def writer():
        for p in payloads:
            dc.atomic_write(path, p)

    t = threading.Thread(target=writer)
    t.start()
    seen = 0
    while t.is_alive() or seen == 0:
        try:
            with open(path) as f:
                doc = json.loads(f.read())
            assert set(doc) == {"n", "pad"} and len(doc["pad"]) == 500
            seen += 1
        except FileNotFoundError:
            continue
        except (ValueError, AssertionError) as e:
            errors.append(e)
            break
    t.join()
    assert not errors
    assert seen > 0
