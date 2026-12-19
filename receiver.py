"""Separate write-only receiver behind private Tailscale HTTPS Serve."""
import http.server,json,os,re,sqlite3
import fleet,device_health,enrollment,ssh_support,maintenance_requests,guided_ssh
MODE=os.environ.get('JOBBI_FLEET_RECEIVER_MODE','private')
if MODE not in ('private','agent-only'):raise ValueError('Invalid receiver mode')

class Receiver(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def setup(self):
        super().setup();self.connection.settimeout(5)
    def reply(self,code,payload=None):
        data=json.dumps(payload,separators=(',',':')).encode() if payload is not None else b'{"ok":true}' if code==200 else b'{"ok":false}'
        self.send_response(code);self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
    def do_GET(self):self.reply(404)
    def do_POST(self):
        if self.path not in (("/v1/enroll","/v1/agent/health","/v1/agent/revoke","/v1/agent/ssh-support","/v1/agent/maintenance","/v1/agent/ssh-setup") if MODE=="agent-only" else ("/v1/health",)) or self.headers.get("Origin") or self.headers.get("Transfer-Encoding") or self.headers.get_all("Content-Type")!=["application/json"]:self.reply(403);return
        auth=self.headers.get_all("Authorization",[]);sizes=self.headers.get_all("Content-Length",[])
        if len(auth)!=1 or not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}",auth[0]):self.reply(401);return
        try:
            if len(sizes)!=1 or not 0<int(sizes[0])<=4096:raise ValueError()
            report=json.loads(self.rfile.read(int(sizes[0])))
            payload=None
            with fleet.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                t=auth[0][7:]
                if self.path=="/v1/enroll":enrollment.enroll(db,t,report,fleet.SERVICES)
                elif self.path=="/v1/agent/health":enrollment.accept(db,t,report)
                elif self.path=="/v1/agent/ssh-setup":payload=guided_ssh.accept(db,t,report)
                elif self.path=="/v1/agent/maintenance":payload=maintenance_requests.accept(db,t,report)
                elif self.path=="/v1/agent/ssh-support":ssh_support.accept(db,t,report)
                elif self.path=="/v1/agent/revoke":
                    if not isinstance(report,dict) or set(report)!={"id"}:raise ValueError("Invalid request")
                    enrollment.withdraw(db,t,report["id"])
                else:device_health.accept(db,report,t)
        except (ValueError,KeyError,TypeError,OverflowError,sqlite3.Error,OSError):self.reply(403);return
        self.reply(200,payload)
if __name__=="__main__":
    os.umask(0o077)
    if not fleet.ROOT.is_dir() or fleet.ROOT.is_symlink() or fleet.ROOT.stat().st_mode&0o077:raise SystemExit("Private data directory required")
    http.server.HTTPServer(("0.0.0.0",8796),Receiver).serve_forever()

