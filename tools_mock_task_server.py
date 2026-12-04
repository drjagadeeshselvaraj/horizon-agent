"""Local stand-in for setup checks of task_level_longmemeval.py. It follows a fixed rule and is NOT a model:
it answers with the gold text only when the gold text appears in the excerpts, and judges by substring.
Run: python tools_mock_task_server.py 8766, then set HORIZON_API_BASE=http://127.0.0.1:8766/v1."""
"""Stand-in for plumbing tests only: answers with the gold text if it appears in the excerpts, judges by substring."""
import json, re, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        system, user = body["messages"][0]["content"], body["messages"][-1]["content"]
        if system.startswith("You grade"):
            gold = re.search(r"Gold answer: (.*)\n", user).group(1).strip().lower()
            pred = re.search(r"Predicted answer: (.*)\n", user).group(1).strip().lower()
            content = json.dumps({"correct": bool(gold) and gold in pred})
        else:
            gold_m = re.search(r"GOLD=(.*?)\|", user)
            ctx = user.split("Question (asked")[0].lower()
            content = "I do not know."
            if gold_m and gold_m.group(1).strip().lower() in ctx:
                content = gold_m.group(1).strip()
        out = {"choices": [{"message": {"role": "assistant", "content": content}}]}
        data = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
