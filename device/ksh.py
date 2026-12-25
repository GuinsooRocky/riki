#!/usr/bin/env python3
"""在 Kindle 上跑命令：ksh.py '命令' [超时秒]；命令走 USB 网口的 telnet。"""
import re, socket, sys, time

def run(cmd, timeout=30, host='192.168.15.244', port=2323):
    s = socket.create_connection((host, port), 4)
    s.settimeout(1)
    # 标记拆开写，避免把终端回显当成结果
    s.sendall(f"stty -echo; PS1=; echo KP_'BEGIN'; {{ {cmd}\n}} 2>&1; echo KP_'END'$?\n".encode())
    buf, end = b'', time.time() + timeout
    while time.time() < end:
        try:
            d = s.recv(65536)
        except socket.timeout:
            continue
        if not d:
            break
        buf += re.sub(rb'\xff[\xfb-\xfe].', b'', d, flags=re.S)
        m = re.search(rb'KP_BEGIN\r?\n(.*?)KP_END(\d+)', buf, re.S)
        if m:
            return int(m[2]), m[1].decode('utf8', 'replace').replace('\r', '')
    raise TimeoutError(buf.decode('utf8', 'replace'))

if __name__ == '__main__':
    rc, out = run(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 30)
    sys.stdout.write(out)
    sys.exit(rc)
