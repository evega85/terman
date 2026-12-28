#!/usr/bin/env python3
"""The marks in the real OpenCode 2, with a stand-in model and a throwaway home. About 20 seconds. Exit 1 if something fails."""
import json,os,pty,re,select,shutil,sys,tempfile,threading,time,fcntl,termios,struct,signal,subprocess
from http.server import *
from pathlib import Path
class H(BaseHTTPRequestHandler):
    def log_message(s,*a):0
    def do_GET(s): s.send_response(200);s.end_headers();s.wfile.write(b'{}')
    def do_POST(s):
        b=json.loads(s.rfile.read(int(s.headers['content-length'])));t=json.dumps(b['messages'][-1:]);allm=json.dumps(b)
        s.send_response(200);s.send_header('content-type','text/event-stream');s.end_headers()
        def d(x,f=None): s.wfile.write(('data: '+json.dumps({"id":"x","object":"chat.completion.chunk","created":1,"model":"m","choices":[{"index":0,"delta":x,"finish_reason":f}]})+'\n\n').encode());s.wfile.flush()
        time.sleep(1 if 'SLOW' not in t else 20)
        if 'ASKME' in t and b.get('tools'):
            names=[x['function']['name'] for x in b['tools']]; n=next((x for x in names if x in('shell','bash')),names[0]); print('tools',names)
            d({"role":"assistant","tool_calls":[{"index":0,"id":"c1","type":"function","function":{"name":n,"arguments":json.dumps({"command":"echo hi","description":"say hi"})}}]});d({},'tool_calls')
        else: d({"role":"assistant","content":"Roof chat" });d({},'stop')
        s.wfile.write(b'data: [DONE]\n\n')
srv=ThreadingHTTPServer(('127.0.0.1',0),H);threading.Thread(target=srv.serve_forever,daemon=True).start()
marks=str(Path(__file__).resolve().parent.parent/'marks'); logs=tempfile.mkdtemp(prefix='oc-logs-')
R=Path(tempfile.mkdtemp(prefix='oc-'));c=R/'.config/opencode';(c/'plugins').mkdir(parents=True);(c/'plugins/terman-marks').symlink_to(marks+'/opencode');w=R/'proj';w.mkdir()
(c/'opencode.jsonc').write_text(json.dumps({"model":"local/m","update":"disable","providers":{"local":{"name":"L","package":"@opencode/ai/providers/openai-compatible","settings":{"baseURL":f"http://127.0.0.1:{srv.server_port}/v1","apiKey":"x"},"models":{"m":{"name":"M","modelID":"m","capabilities":{"tools":True,"input":["text"],"output":["text"]},"limit":{"context":65536,"output":8192}}}}},"agents":{"title":{"model":"local/m"}},"permissions":[{"action":"shell","resource":"*","effect":"ask"}]}))
play=R/'play';play.write_text(f'#!/bin/sh\necho "$*" >> {R}/sound\n');play.chmod(0o755)
env={k:v for k,v in os.environ.items() if not k.startswith(('TMUX','CLAUDE','XDG_','OPENCODE','WARP'))}
env|={'HOME':str(R),'TERM':'xterm-256color','TERM_PROGRAM':'WarpTerminal','OPENCODE_DISABLE_MODELS_FETCH':'1','AGENT_MARK_PLAY':str(play),'AGENT_MARK_QUIET':'0','TERMAN_STATE':str(R),'XDG_RUNTIME_DIR':str(R)}
exe=os.environ.get('OPENCODE_BIN') or next((p for p in (os.path.expanduser('~/.local/share/opencode-cli/bin/opencode'),shutil.which('opencode') or '') if os.path.exists(p)),None) or sys.exit('OpenCode is not installed')
pid,fd=pty.fork()
if pid==0:
    os.chdir(w);os.execve(exe,[exe,'--standalone'],env)
fcntl.ioctl(fd,termios.TIOCSWINSZ,struct.pack('HHHH',40,120,0,0))
buf=b'';titles=[]
def pump(t,want=None):
    global buf
    e=time.time()+t
    while time.time()<e:
        if select.select([fd],[],[],.1)[0]:
            try:x=os.read(fd,65536)
            except OSError:return False
            buf+=x
            if b'\x1b[6n' in x: os.write(fd,b'\x1b[1;1R')
            if b'\x1b[c' in x: os.write(fd,b'\x1b[?62;c')
            n=[m.decode() for m in re.findall(rb'\x1b\][02];(.*?)(?:\x07|\x1b\\)',buf)]
            for y in n[len(titles):]: titles.append(y);print(f'  {time.time()-T:5.1f} title {y!r}',flush=True)
            if want and titles and titles[-1].startswith(want): return True
    return False
T=time.time()
def say(t): os.write(fd,t.encode());pump(.5);os.write(fd,b'\r')
bad=0
def ok(c,w):
    global bad; bad+=not c; print('ok  ' if c else 'FAIL',w,flush=True)
try:
    ok(pump(20,'OpenCode'),'starts, no mark');pump(3)
    say('hello');ok(pump(10,'⏳'),'working');ok(pump(10,'✅'),'done');pump(2)
    say('ASKME');ok(pump(10,'⏳'),'working again');ok(pump(10,'🔴'),'asks permission');pump(1)
    os.write(fd,b'\r');ok(pump(10,'⏳'),'back to work after the answer');ok(pump(10,'✅'),'done');pump(1)
    n=len(open(R/'sound').readlines()) if (R/'sound').exists() else 0;ok(n==3,f'sounds: {n}')
    say('SLOW');ok(pump(10,'⏳'),'working');pump(1);os.write(fd,b'\x1b');pump(.6);os.write(fd,b'\x1b');ok(pump(6,'✅'),'Esc ends it');pump(1)
    ok(len(open(R/'sound').readlines())==n,'no sound after Esc')
finally:
    os.write(fd,b'\x03');pump(2);print('last title',titles[-1:])
    try: os.kill(pid,signal.SIGTERM)
    except OSError:0
    time.sleep(1)
    for p in Path('/proc').glob('[0-9]*'):
        try:
            if f'HOME={R}\0'.encode() in (p/'environ').read_bytes(): os.kill(int(p.name),9);print('killed leftover',p.name)
        except OSError:0
    if bad:
        (Path(logs)/'raw').write_bytes(buf); print('logs:',logs)
        for l in R.rglob('*.log'): shutil.copy(l,logs)
    shutil.rmtree(R,ignore_errors=True)
if not bad: os.rmdir(logs)
print('PASS' if not bad else f'{bad} FAILED'); sys.exit(bool(bad))
