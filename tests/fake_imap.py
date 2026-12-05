"""A tiny local IMAP server for the tests. It speaks just enough IMAP4rev1 for Python's imaplib and
records every command, so the tests can prove that nothing is marked, moved, deleted or sent."""
from __future__ import annotations

import re
import socketserver
import threading


class FakeImap:
    def __init__(self, messages: list[bytes], user="shop@example.com", password="secret"):
        self.messages = {i + 1: {"raw": m, "seen": False} for i, m in enumerate(messages)}
        self.user, self.password = user, password
        self.commands: list[str] = []
        self.appended: list[tuple[str, str, bytes]] = []
        server = self

        class Handler(socketserver.StreamRequestHandler):
            def send(self, s):
                self.wfile.write(s if isinstance(s, bytes) else s.encode())

            def handle(self):
                self.send("* OK fake IMAP ready\r\n")
                while True:
                    line = self.rfile.readline()
                    if not line:
                        return
                    text = line.decode().rstrip("\r\n")
                    tag, _, rest = text.partition(" ")
                    cmd = rest.split(" ", 1)[0].upper()
                    args = rest[len(cmd):].strip()
                    if cmd == "UID":
                        cmd = "UID " + args.split(" ", 1)[0].upper()
                        args = args.split(" ", 1)[1] if " " in args else ""
                    server.commands.append(cmd if cmd != "LOGIN" else "LOGIN")
                    if cmd == "CAPABILITY":
                        self.send(f"* CAPABILITY IMAP4rev1\r\n{tag} OK done\r\n")
                    elif cmd == "LOGIN":
                        parts = [p.strip('"') for p in re.findall(r'"[^"]*"|\S+', args)]
                        ok = parts == [server.user, server.password]
                        self.send(f"{tag} OK logged in\r\n" if ok else f"{tag} NO bad login\r\n")
                    elif cmd in ("SELECT", "EXAMINE"):
                        ro = "[READ-ONLY]" if cmd == "EXAMINE" else "[READ-WRITE]"
                        self.send(f"* {len(server.messages)} EXISTS\r\n* 0 RECENT\r\n{tag} OK {ro} done\r\n")
                    elif cmd == "UID SEARCH":
                        ids = " ".join(str(u) for u, m in server.messages.items() if not m["seen"])
                        self.send(f"* SEARCH {ids}\r\n{tag} OK done\r\n")
                    elif cmd == "UID FETCH":
                        uid = int(args.split(" ", 1)[0])
                        raw = server.messages[uid]["raw"]
                        if "PEEK" not in args.upper():
                            server.messages[uid]["seen"] = True
                        self.send(f"* {uid} FETCH (UID {uid} BODY[] {{{len(raw)}}}\r\n".encode() + raw + b")\r\n")
                        self.send(f"{tag} OK done\r\n")
                    elif cmd == "UID STORE":
                        for u in args.split(" ", 1)[0].split(","):
                            server.messages[int(u)]["seen"] = True
                        self.send(f"{tag} OK done\r\n")
                    elif cmd == "APPEND":
                        m = re.search(r"\{(\d+)\}$", args)
                        n = int(m.group(1))
                        self.send("+ go ahead\r\n")
                        data = self.rfile.read(n)
                        self.rfile.readline()
                        folder = args.split(" ", 1)[0].strip('"')
                        flags = re.search(r"\(([^)]*)\)", args).group(1)
                        server.appended.append((folder, flags, data))
                        self.send(f"{tag} OK appended\r\n")
                    elif cmd == "LOGOUT":
                        self.send(f"* BYE\r\n{tag} OK bye\r\n")
                        return
                    else:
                        self.send(f"{tag} BAD unknown command\r\n")

        class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
