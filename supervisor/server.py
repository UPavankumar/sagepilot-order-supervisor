"""Optional real HTTP entry: POST /webhooks/courier with a JSON event. Same handler the replay uses.
Run: python -m supervisor.server  (port 8765)"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from .replay import build


class H(BaseHTTPRequestHandler):
    sup = build()

    def do_POST(self):
        if self.path != "/webhooks/courier":
            self.send_response(404); self.end_headers(); return
        ev = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.sup.clock.advance_to(ev["ts"])
        result = self.sup.handle_courier_event(ev)
        body = json.dumps({"result": result}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8765), H).serve_forever()
