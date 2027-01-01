"""Small standard-library CDP client for isolated Chromium acceptance."""
import base64
import json
import os
import socket
import struct
from urllib.parse import urlparse


class CDP:
    def __init__(self, url):
        u = urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=40)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.netloc}\r\n"
                           "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        response = b""
        while not response.endswith(b"\r\n\r\n"):
            response += self.sock.recv(1)
        assert b" 101 " in response
        self.seq = 0

    def read(self, n):
        data = b""
        while len(data) < n:
            part = self.sock.recv(n-len(data))
            if not part:
                raise RuntimeError("CDP closed")
            data += part
        return data

    def send(self, payload, opcode=1):
        n = len(payload)
        head = bytes([128 | opcode, 128 | min(n, 126)])
        if n >= 65536:
            head = bytes([128 | opcode, 255]) + struct.pack(">Q", n)
        elif n >= 126:
            head += struct.pack(">H", n)
        mask = os.urandom(4)
        self.sock.sendall(head+mask+bytes(c ^ mask[i % 4] for i, c in enumerate(payload)))

    def receive(self):
        while True:
            first, second = self.read(2)
            n = second & 127
            if n == 126:
                n = struct.unpack(">H", self.read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self.read(8))[0]
            data = self.read(n)
            if first & 15 == 9:
                self.send(data, 10)
                continue
            if first & 15 == 8:
                raise RuntimeError("CDP closed")
            return json.loads(data)

    def call(self, method, **params):
        self.seq += 1
        self.send(json.dumps(dict(id=self.seq, method=method, params=params)).encode())
        while True:
            out = self.receive()
            if out.get("id") == self.seq:
                if "error" in out:
                    raise RuntimeError(out["error"])
                return out.get("result", {})

    def js(self, expression):
        out = self.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True, userGesture=True)
        if out.get("exceptionDetails"):
            raise RuntimeError(out["exceptionDetails"])
        return out["result"].get("value")

    def wait(self, expression):
        return self.js(f"""(async()=>{{const end=Date.now()+20000;
        while(Date.now()<end){{if({expression})return true;await new Promise(r=>setTimeout(r,100));}}
        throw Error('UI timeout');}})()""")
