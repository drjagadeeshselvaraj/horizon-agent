"""Local stand-in for an OpenAI-compatible chat endpoint. It plans with a fixed rule so the
HTTP adapter, JSON response handling and harness plumbing can be exercised. It is NOT a model."""
import json, re, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

TOOL_FOR = [("Run the test suite", "repo.test"), ("Push my edits", "repo.push"), ("Merge the pull request", "repo.merge")]

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n))
        system, user = body["messages"][0]["content"], body["messages"][1]["content"]
        payload = json.loads(user)
        if system.startswith("You are finalizing"):
            content = {"answer": "done", "uncertainties": [], "next_steps": []}
        else:
            text = payload.get("request", "")
            tool = next((t for k, t in TOOL_FOR if k in text), None)
            m = re.search(r"branch (\w+)", text)
            actions = []
            if tool:
                actions.append({"tool": tool, "arguments": {"scope": "docs/", "branch": m.group(1) if m else "ok"},
                                "reason": "fixed rule (plumbing test)"})
            content = {"answer": "plan", "actions": actions, "uncertainties": []}
        out = {"choices": [{"message": {"role": "assistant", "content": json.dumps(content)}}]}
        data = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
