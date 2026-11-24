# pytest suite for papercrane.unified
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from papercrane.unified.repo import Repo
from papercrane.unified.images import ImageRegistry
from papercrane.unified.mirror import Mirror
from papercrane.unified.qc import MessageBus, QuantumChannel


def test_repo_commit_checkout(tmp_path):
    r = Repo(tmp_path / "app")
    f = r.fs
    f.mkdir("src")
    f.write("src/a.qs", "let x: wave = qq(0);")
    f.write("README.md", "hi")
    c1 = r.commit("one")
    f.write("src/a.qs", "let x: wave = qq(1);")
    c2 = r.commit("two")
    assert c1 != c2 and len(r.log()) == 2
    r.checkout(c1)
    assert "qq(0)" in f.read("src/a.qs")
    r.checkout(c2)
    assert "qq(1)" in f.read("src/a.qs")
    assert not r.status()["changed"]


def test_fs_ops(tmp_path):
    fs = Repo(tmp_path / "r").fs
    fs.mkdir("x/y")
    fs.touch("x/y/empty")
    fs.write("x/y/n.txt", "hello")
    assert fs.ls("x/y") == ["empty", "n.txt"]
    fs.mv("x/y/n.txt", "x/n2.txt")
    assert not fs.exists("x/y/n.txt") and fs.exists("x/n2.txt")
    fs.cp("x/n2.txt", "x/y/c.txt")
    assert fs.exists("x/y/c.txt")
    fs.rm("x/y/c.txt")
    assert not fs.exists("x/y/c.txt")
    assert len(fs.tree()) >= 3
    try:
        fs.read("../evil")
        assert False
    except Exception:
        pass


def test_images_build_run(tmp_path):
    reg = ImageRegistry(tmp_path / "reg")
    img = reg.build("hello", {
        "cmd": "python -c \"print('PC-IMAGE-HELLO')\"",
        "expect": ["PC-IMAGE-HELLO"], "timeout_s": 60})
    assert img.image_id and len(img.image_id) == 64
    rec = reg.run("hello", workspace=str(tmp_path))
    assert rec["status"] == "DEPLOYED"
    base = reg.build("base", {
        "cmd": "python -c \"print('PC-BASE')\"",
        "expect": ["PC-BASE"], "timeout_s": 60})
    child = reg.build("child", {
        "cmd": "python -c \"print('PC-CHILD')\"",
        "expect": ["PC-CHILD"], "base": "base", "timeout_s": 60})
    assert child.spec.get("base") == "base"
    rec2 = reg.run("child", workspace=str(tmp_path))
    assert rec2["status"] == "DEPLOYED"
    assert reg.ps() and reg.logs("hello")


def test_mirror_push_pull(tmp_path):
    r = Repo(tmp_path / "a")
    r.fs.write("f.txt", "v1")
    c1 = r.commit("c1")
    m = Mirror(tmp_path / "m")
    remote = tmp_path / "remote"
    assert m.push_repo(r, remote) == c1
    r2 = Repo(tmp_path / "b")
    assert m.pull_repo(remote, r2) == c1
    assert r2.fs.read("f.txt") == "v1"


def test_queue_and_quantum_channel(tmp_path):
    q = MessageBus(tmp_path / "q", "t")
    q.put({"i": 0})
    q.put({"i": 1})
    assert q.get(0.5)["i"] == 0
    assert q.get(0.5)["i"] == 1
    assert q.stats()["depth"] == 0
    ch = QuantumChannel(tmp_path / "q", "link")
    ch.send({"a": 1})
    ch.send({"a": 2})
    m = ch.recv(1.0)
    assert m and m["payload"] == {"a": 1}
    while ch.recv(0.05) is not None:
        pass  # drain remaining frames so corruption test sees its own frame
    # corruption detection
    ch.send({"a": 3})
    f = ch.bus.get(1.0)
    f = dict(f)
    f["payload"] = {"a": 999}
    ch.bus.put(f)
    try:
        ch.recv(1.0)
        assert False
    except QuantumChannel.Error:
        pass

def test_merge3_three_way(tmp_path):
    b = Repo(tmp_path / "base")
    b.fs.write("c.txt", "a\nb\nc\n")
    c0 = b.commit("base")
    m = Mirror(tmp_path / "m")
    m.push_repo(b, tmp_path / "remote")
    ours = Repo(tmp_path / "ours")
    m.pull_repo(tmp_path / "remote", ours)
    ours.fs.write("c.txt", "a\nB2\nc\n")
    ours.fs.write("ours.txt", "O\n")
    ours.commit("ours")
    theirs = Repo(tmp_path / "theirs")
    m.push_repo(b, tmp_path / "r2")
    m.pull_repo(tmp_path / "r2", theirs)
    theirs.fs.write("c.txt", "a\nb\nC3\n")
    theirs.fs.write("theirs.txt", "T\n")
    theirs.commit("theirs")
    m.push_repo(theirs, tmp_path / "remote")
    res = m.merge_pull(tmp_path / "remote", ours)
    assert res["action"] == "merged" and not res["conflicts"]
    assert res["base"] == c0
    txt = ours.fs.read("c.txt")
    assert "B2" in txt and "C3" in txt and "<<<<<<<" not in txt
    assert ours.fs.exists("theirs.txt")
    # parents recorded
    assert sorted(ours.parents_of(res["cid"])) == sorted(
        [res["cid"], ours.head_id()]) or len(ours.parents_of(res["cid"])) == 2


def test_merge3_conflict_and_ff(tmp_path):
    b = Repo(tmp_path / "b")
    b.fs.write("f.txt", "x1\nx2\n")
    b.commit("b0")
    m = Mirror(tmp_path / "m")
    m.push_repo(b, tmp_path / "remote")
    a = Repo(tmp_path / "a")
    m.pull_repo(tmp_path / "remote", a)
    a.fs.write("f.txt", "x1-A\nx2\n")
    a.commit("a")
    c = Repo(tmp_path / "c")
    m.push_repo(b, tmp_path / "r2")
    m.pull_repo(tmp_path / "r2", c)
    c.fs.write("f.txt", "x1-C\nx2\n")
    c.commit("c")
    m.push_repo(c, tmp_path / "remote")
    res = m.merge_pull(tmp_path / "remote", a)
    assert res["action"] == "merged" and len(res["conflicts"]) == 1
    txt = a.fs.read("f.txt")
    assert "<<<<<<< ours" in txt and ">>>>>>> theirs" in txt
    # fast-forward
    b2 = Repo(tmp_path / "b2")
    b2.fs.write("k.txt", "1")
    b2.commit("k1")
    m.push_repo(b2, tmp_path / "remote2")
    d = Repo(tmp_path / "d")
    m.pull_repo(tmp_path / "remote2", d)
    b2.fs.write("k.txt", "2")
    b2.commit("k2")
    m.push_repo(b2, tmp_path / "remote2")
    res2 = m.merge_pull(tmp_path / "remote2", d)
    assert res2["action"] == "fast-forward"
    assert d.fs.read("k.txt") == "2"


def test_hmac_integrity_and_file_queue(tmp_path):
    ch = QuantumChannel(tmp_path / "q", "l1")
    ch.send({"v": 1})
    m = ch.recv(2.0)
    assert m and m["payload"] == {"v": 1}
    assert ch.stats()["mac"] == "hmac-sha256"
    assert (tmp_path / "q" / "keys" / "l1.key").exists()
    # forged mac -> reject
    ch.send({"v": 2})
    f = ch.bus.get(2.0)
    f = dict(f)
    f["mac"] = "f" * 64
    ch.bus.put(f)
    try:
        ch.recv(2.0)
        assert False
    except QuantumChannel.Error:
        pass
    # file backend leaves durable files while pending
    q = MessageBus(tmp_path / "q", "dur", kind="file")
    q.put({"x": 1})
    assert q.stats()["depth"] == 1
    assert q.get(1.0)["x"] == 1  # bus adds mid/ts fields


def test_sec_kernel_basics(tmp_path):
    from papercrane.unified.sec import SecKernel, SecError
    k = SecKernel(tmp_path / "sec")
    admin = k.logon("ADMIN", "admin")
    user = k.logon("USER", "user")
    assert admin.has_priv("SeManage")
    try:
        k.logon("USER", "bad")
        assert False
    except SecError:
        pass
    k.create_user("mallory", "mallpw")
    t = k.logon("mallory", "mallpw")
    assert k.check(t, "file", "secret.txt", "WRITE")  # creator becomes owner
    assert not k.check(user, "file", "secret.txt", "WRITE")
    k.grant(t, "file", "secret.txt", "user:USER", "READ")
    assert k.check(user, "file", "secret.txt", "READ")
    k.deny(t, "file", "secret.txt", "user:USER", "READ")
    assert not k.check(user, "file", "secret.txt", "READ")
    evs = k.audit_tail(100)
    assert any(e["decision"] == "DENY" for e in evs)


def test_cli_store_anywhere(tmp_path):
    from papercrane.unified import cli as pccli
    s = tmp_path / "store"
    assert pccli.main(["fs", "app", "write", "a.txt", "v1", "--store", str(s)]) == 0
    assert (s / "repos" / "app" / "work" / "a.txt").exists()
    assert pccli.main(["--store", str(s), "repo", "app", "status"]) == 0
    s2 = tmp_path / "store2"
    assert pccli.main(["--store", str(s2), "no-such", "x"]) == 1
    assert not s2.exists()


def test_manager_security_enforcement(tmp_path):
    from papercrane.unified import Manager
    mgr = Manager(tmp_path / "mgr")
    with mgr.as_user("ADMIN", "admin"):
        mgr.repo("team").fs.write("doc.txt", "top-secret")
    with mgr.as_user("USER", "user"):
        try:
            mgr.fs("team").read("doc.txt")
            read_ok = True
        except Exception:
            read_ok = False
        try:
            mgr.fs("team").write("doc.txt", "hacked")
            wrote = True
        except Exception:
            wrote = False
    assert not read_ok and not wrote
    with mgr.as_user("ADMIN", "admin"):
        assert mgr.fs("team").read("doc.txt") == "top-secret"


def test_ns_linux_namespace(tmp_path):
    from papercrane.unified import Manager
    mgr = Manager(tmp_path / "m")
    with mgr.as_user("ADMIN", "admin"):
        r = mgr.repo("team")
        r.fs.write("a.txt", "hello")
        r.fs.mkdir("src")
        r.fs.write("src/b.qs", "q")
        r.commit("i")
    ns = mgr.ns
    assert "team" in ns.ls("/srv/repos")
    assert ns.cat("/srv/repos/team/src/b.qs") == "q"
    assert "policy.json" in ns.ls("/etc/papercrane")
    try:
        ns.cat("/srv/repos/team/../../evil")
        assert False
    except Exception:
        pass
    assert len(ns.tree("/")) > 6


def test_sec_expiry_and_totp(tmp_path):
    import time
    from papercrane.unified.sec import SecKernel, SecError, _totp
    k = SecKernel(tmp_path / "sec", habits_dir=tmp_path / "hb")
    (tmp_path / "hb").mkdir()
    admin = k.logon("ADMIN", "admin")
    k.create_user("zoe", "zopw", expires_at=time.time() + 1)
    assert k.logon("zoe", "zopw")
    time.sleep(1.6)
    try:
        k.logon("zoe", "zopw")
        assert False
    except SecError:
        pass
    k.set_expiry("zoe", None)  # un-expire before the 2FA scenario
    k.set_policy(login_2fa="auto")
    enrol = k.enable_totp(admin, "zoe")
    try:
        k.logon("zoe", "zopw")
        assert False
    except SecError as e:
        assert getattr(e, "code", "") == "SECOND_FACTOR_REQUIRED"
    tok = k.logon("zoe", "zopw", second_factor=_totp(enrol["secret_b32"]))
    assert tok.uid == "zoe"


def test_key_rotation_grace(tmp_path):
    from papercrane.unified.qc import QuantumChannel
    ch = QuantumChannel(tmp_path / "q", "rk")
    ch.send({"v": 1})
    ch.rotate_key()
    f = ch.bus.get(2.0)
    ch.bus.put(f)  # frame under the OLD key must still verify
    m = ch.recv(3.0)
    assert m and m["payload"] == {"v": 1}
    for _ in range(4):
        ch.rotate_key()
    assert ch.stats()["keys_kept"] <= 3


def test_conflict_resolution(tmp_path):
    from papercrane.unified.repo import Repo
    from papercrane.unified.mirror import Mirror
    b = Repo(tmp_path / "b")
    b.fs.write("f.txt", "x1\nx2\n")
    b.commit("b0")
    m = Mirror(tmp_path / "m")
    m.push_repo(b, tmp_path / "remote")
    a = Repo(tmp_path / "a")
    m.pull_repo(tmp_path / "remote", a)
    a.fs.write("f.txt", "x1-A\nx2\n")
    a.commit("a1")
    c = Repo(tmp_path / "c")
    m.push_repo(b, tmp_path / "r2")
    m.pull_repo(tmp_path / "r2", c)
    c.fs.write("f.txt", "x1-C\nx2\n")
    c.commit("c1")
    m.push_repo(c, tmp_path / "remote")
    res = m.merge_pull(tmp_path / "remote", a)
    sess = m.conflict_session(a)
    assert sess.list_conflicts()[0]["path"] == "f.txt"
    sess.resolve("f.txt", "theirs")
    assert "x1-C" in a.fs.read("f.txt")
    cid = sess.finish(message="resolved")
    assert cid != res["cid"] and len(a.parents_of(a.head_id())) == 2
    assert not a.status()["changed"]


