import http.server, sys, os, functools
ROOT=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","..","core/static/core/cut")
HERE=os.path.dirname(os.path.abspath(__file__))
class H(http.server.SimpleHTTPRequestHandler):
    extensions_map={**http.server.SimpleHTTPRequestHandler.extensions_map,".js":"text/javascript",".mjs":"text/javascript",".wasm":"application/wasm",".woff2":"font/woff2",".flac":"audio/flac"}
    def translate_path(self,p):
        p=p.split("?")[0].split("#")[0]
        if p.startswith("/static/core/cut/"): return os.path.join(ROOT,p[len("/static/core/cut/"):])
        return os.path.join(HERE,p.lstrip("/"))
    def log_message(self,*a): pass
    def do_POST(self):
        n=int(self.headers["Content-Length"]); d=self.rfile.read(n); name=os.path.basename(self.path); open(os.path.join(HERE,"out",name),"wb").write(d); self.send_response(200); self.end_headers()
http.server.ThreadingHTTPServer(("127.0.0.1",int(sys.argv[1])),H).serve_forever()
