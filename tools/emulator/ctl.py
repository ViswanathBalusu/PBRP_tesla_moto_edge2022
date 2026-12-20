#!/usr/bin/env python3
"""Drive a running run.py machine.

    ctl.py <work-dir> sh '<command>' [timeout]     run in the recovery shell
    ctl.py <work-dir> shot <file.png>              screenshot
    ctl.py <work-dir> tap X Y | swipe X1 Y1 X2 Y2  touch, in 1080x2400 pixels
    ctl.py <work-dir> mon '<qemu monitor command>'
"""
import json, os, re, socket, subprocess, sys, time
W, H = 1080, 2400


def conn(p):
    s = socket.socket(socket.AF_UNIX); s.connect(p); s.settimeout(0.3); return s


def read(s, t, stop=None):
    out, end = b"", time.time() + t
    while time.time() < end:
        try:
            d = s.recv(65536)
            if not d: break
            out += d
        except socket.timeout:
            pass
        if stop and re.search(stop, out): break
    return out.decode("utf8", "replace")


def mon(w, *cmds):
    s = conn(w + "/mon"); read(s, 1, rb"\(qemu\) ")
    r = ""
    for c in cmds:
        s.sendall(c.encode() + b"\n"); r += read(s, 10, rb"\(qemu\) $")
    return r


def sh(w, cmd, t=20):
    s = conn(w + "/ser"); tag = "E%d" % (time.time_ns() % 10**9)
    s.sendall(f"\n{{ {cmd}\n}} 2>&1; echo {tag}=$?_\n".encode())
    r = read(s, t, (tag + r"=\d+_").encode())
    return r.replace("\r", "")


if __name__ == "__main__":
    w, op, *a = sys.argv[1:]
    if op == "mon": print(mon(w, *a))
    elif op == "sh": print(sh(w, a[0], float(a[1]) if len(a) > 1 else 20))
    elif op == "shot":
        mon(w, f"screendump /run-{os.path.basename(os.path.abspath(w))}/w/shot.ppm"); time.sleep(0.5)
        subprocess.run(f"convert {w}/shot.ppm -resize 40% {a[0]}", shell=True, check=True)
    elif op in ("tap", "swipe"):
        p = list(map(int, a)); p = p if op == "swipe" else p * 2; n = 12 if op == "swipe" else 2
        q = conn(w + "/qmp"); read(q, 1, rb"\n")
        def ev(kind, x=None, y=None):
            e = [{"type": "mtt", "data": {"type": kind, "slot": 0, "tracking-id": 1 if kind != "end" else -1, "axis": "x", "value": 0}}]
            if x is not None:
                e += [{"type": "mtt", "data": {"type": "data", "slot": 0, "tracking-id": 1, "axis": k, "value": v}}
                      for k, v in (("x", x * 32767 // W), ("y", y * 32767 // H))]
            q.sendall(json.dumps({"execute": "input-send-event", "arguments": {"events": e}}).encode() + b"\n")
            r = read(q, 1, rb"\n")
            if "error" in r: sys.exit(r)
            time.sleep(0.04)
        q.sendall(b'{"execute":"qmp_capabilities"}\n'); read(q, 1, rb"\n")
        for i in range(n):
            ev("begin" if i == 0 else "update", p[0] + (p[2] - p[0]) * i // (n - 1), p[1] + (p[3] - p[1]) * i // (n - 1))
        ev("end")
