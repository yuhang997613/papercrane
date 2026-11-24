# papercrane.unified selftest — full-stack evidence runner (PC-UNIFIED-OK)
from __future__ import annotations
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    checks = []

    def check(name, ok, detail="", unsupported=False):
        """Record one check.

        `unsupported=True` means: this capability could not be exercised in the
        current environment (an optional artifact was not built, a third-party
        library is absent), so the check is NEITHER a pass NOR a failure. It is
        printed as [UNSUPPORTED] and excluded from both the numerator and the
        denominator of the summary.

        Why this exists (2026-10-09 review, section 4-2): four checks used to
        emit `check(<name>, True, 'artifact not built here ...')` -- the SAME
        check name, with a hardcoded pass, on the artifact-missing branch.
        run_evidence.py counts `out.count('[PASS]')`, so a missing artifact was
        indistinguishable from a real byte-exact verification in the headline
        number. And because neither CI workflow builds Rust or installs
        kyber-py, those four would always take that branch on CI -- and they are
        precisely the externally-grounded checks. That is the "unsupported
        silently counted as pass" failure mode this repository names C48 and
        forbids elsewhere (acvpkat.py:129-133).
        """
        if unsupported:
            checks.append((name, None))
            print("[UNSUPPORTED] %s %s" % (name, detail))
            return
        checks.append((name, bool(ok)))
        print("[%s] %s %s" % ("PASS" if ok else "FAIL", name, detail))

    td = Path(tempfile.mkdtemp(prefix="pc_unified_"))
    from papercrane.unified.repo import Repo
    from papercrane.unified.images import ImageRegistry
    from papercrane.unified.mirror import Mirror
    from papercrane.unified.qc import MessageBus, QuantumChannel

    # 1) git-like repo + linux fs
    r = Repo(td / "repos" / "app")
    f = r.fs
    f.mkdir("src"); f.mkdir("docs")
    f.write("src/main.qs", "wave_shader demo {\n}\n")
    f.write("src/config.json", '{"k": 1}\n')
    f.write("README.md", "# hello papercrane\n")
    c1 = r.commit("first import")
    check("repo init+commit", c1 and len(r.log()) == 1, c1[:10] if c1 else "")
    f.write("src/main.qs", "wave_shader demo v2 {\n}\n")
    c2 = r.commit("v2 of main")
    check("repo second commit", c2 != c1 and len(r.log()) == 2)
    st = r.status()
    check("repo status clean", st["head"] == c2 and not st["changed"])
    r.checkout(c1)
    check("repo checkout rollback",
          r.fs.read("src/main.qs").startswith("wave_shader demo {") and
          r.head_id() == c1)
    r.checkout(c2)
    check("repo checkout forward", r.head_id() == c2)
    r.branch("dev")
    r.checkout_branch("dev")
    f.write("src/dev.qs", "let psi: wave = qq(0);\n")
    c3 = r.commit("dev work")
    check("repo branch work", c3 != c2 and r._head_branch() == "dev")

    # fs ops
    f.mkdir("a/b")
    f.touch("a/b/empty")
    f.write("a/b/note.txt", "linux-style\n")
    lst = f.ls("a/b")
    check("fs ls", "note.txt" in lst and "empty" in lst)
    check("fs find", len(f.find("*.qs", ".")) >= 1)
    f.mv("a/b/note.txt", "a/note2.txt")
    check("fs mv", f.exists("a/note2.txt") and not f.exists("a/b/note.txt"))
    f.cp("a/note2.txt", "a/b/copy.txt")
    check("fs cp", f.exists("a/b/copy.txt"))
    f.rm("a/b/copy.txt")
    check("fs rm", not f.exists("a/b/copy.txt"))

    # 2) docker-like images
    reg = ImageRegistry(td / "registry")
    img = reg.build("hello", {"cmd": "python -c \"print('PC-IMAGE-HELLO')\"" ,
                              "expect": ["PC-IMAGE-HELLO"], "timeout_s": 60})
    check("image build", img.image_id and len(img.image_id) == 64)
    run1 = reg.run("hello", workspace=str(td))
    check("image run deployed", run1["status"] == "DEPLOYED",
          "exit=%s" % run1.get("exit"))
    base = reg.build("base-app", {"cmd": "python -c \"print('PC-BASE')\"" ,
                                  "expect": ["PC-BASE"], "timeout_s": 60})
    child = reg.build("child-app", {"cmd": "python -c \"print('PC-CHILD')\"" ,
                                    "expect": ["PC-CHILD"], "base": "base-app",
                                    "timeout_s": 60})
    run2 = reg.run("child-app", workspace=str(td))
    check("image base compose run", run2["status"] == "DEPLOYED" and
          child.spec.get("base") == "base-app")
    check("image ps/logs", len(reg.ps()) >= 2 and len(reg.logs("hello")) >= 1)
    # mirror latest app manifest into images (os_app_deploy registry)
    manifest = ROOT / "os_app_deploy" / "manifest.json"
    if manifest.exists():
        n = reg.register_from_os_manifest(str(manifest))
        check("image from os manifest", n > 0, "apps=%d" % n)
    else:
        check("image from os manifest", False, "manifest missing")

    # 3) mirror push/pull
    m = Mirror(td / "mirror")
    remote = td / "remote_repo"
    hid = m.push_repo(r, remote)
    check("mirror push", hid == r.head_id())
    r2 = Repo(td / "repos" / "clone", create=True)
    hid2 = m.pull_repo(remote, r2)
    check("mirror pull head equal", hid2 == r.head_id())
    check("mirror pull files equal",
          r2.fs.read("README.md") == r.fs.read("README.md"))

    # 4) queue + quantum channel
    bus = MessageBus(td / "queues", "cmdq")
    ids = [bus.put({"op": "build", "i": i}) for i in range(3)]
    got = [bus.get(0.5) for _ in range(3)]
    check("queue fifo order", [g["i"] for g in got] == [0, 1, 2])
    check("queue stats depth0", bus.stats()["depth"] == 0 and
          bus.stats()["audited_total"] == 3)
    ch = QuantumChannel(td / "queues", "qlink")
    ch.send({"wave": 1.0, "target": "cortex"})
    ch.send({"wave": 2.0, "target": "cortex"})
    m1 = ch.recv(1.0)
    m2 = ch.recv(1.0)
    check("quantum channel crc roundtrip",
          m1 and m2 and m1["payload"]["wave"] == 1.0 and
          m2["payload"]["wave"] == 2.0)
    ch.send({"wave": 9.0})
    frame = ch.bus.get(1.0)
    corrupt = dict(frame)
    corrupt["payload"] = {"wave": 99.0}  # keep original crc
    ch.bus.put(corrupt)
    try:
        ch.recv(1.0)
        check("quantum channel corrupt detected", False)
    except QuantumChannel.Error:
        check("quantum channel corrupt detected", True)
    check("quantum channel quantum_log", ch.stats().get("quantum_log") in (True, False))

    # sections 5-10 live in selftest_extra (kept small here)
    try:
        from papercrane.unified.selftest_extra import run_extra
        run_extra(td, check)
    except Exception as e:
        import traceback
        traceback.print_exc()
        check("selftest extra runner", False, str(e)[:120])

    # `None` marks an unsupported check: excluded from numerator and denominator,
    # and it must never be able to turn the run red (an unavailable environment
    # is not a defect) nor green (it verified nothing).
    ran = [(n, o) for n, o in checks if o is not None]
    unsup = [n for n, o in checks if o is None]
    ok = all(o for _, o in ran)
    print("PC-UNIFIED checks: %d/%d OK%s" % (
        sum(1 for _, o in ran if o), len(ran),
        (" (%d unsupported)" % len(unsup)) if unsup else ""))
    print("PC-UNIFIED-OK" if ok else "PC-UNIFIED-FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
