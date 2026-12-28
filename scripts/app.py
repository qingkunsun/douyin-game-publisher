import os, sys, json, sqlite3, uuid, secrets, threading, subprocess, webbrowser, traceback, argparse, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime
from contextlib import closing
from functools import partial
HERE=Path(__file__).resolve().parent
BASE=Path(os.getenv('DY_PUBLISHER_HOME') or Path(os.environ['LOCALAPPDATA'])/'DouyinPublisher').resolve()
BASE.mkdir(exist_ok=True,parents=True)
DB=BASE/'projects.sqlite'
TOKEN=secrets.token_urlsafe(32)
LOCK=threading.Lock()
with closing(sqlite3.connect(DB)) as db:
    db.execute('CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, data TEXT)')
def projects():
    with closing(sqlite3.connect(DB)) as db:
        return [json.loads(row[0]) for row in db.execute('SELECT data FROM projects ORDER BY rowid DESC')]
def save(p):
    if not p.get('name','').strip(): raise ValueError('请填写游戏名称')
    if not p.get('id'):p['id']=uuid.uuid4().hex
    if uuid.UUID(p['id']).hex!=p['id']:raise ValueError('项目编号无效')
    p['updated']=datetime.now().isoformat(timespec='microseconds')
    with closing(sqlite3.connect(DB)) as db:
        db.execute('INSERT OR REPLACE INTO projects VALUES(?,?)',(p['id'],json.dumps(p,ensure_ascii=False)))
        db.commit()
    return p
def root(p):
    d=Path(p['root'])
    if not d.is_absolute() or not d.is_dir() or len(d.resolve().parts)<3 or str(d).startswith('\\\\'):raise ValueError('请选择本机的游戏项目文件夹，避免选择整个磁盘')
    d=d.resolve()
    if BASE.is_relative_to(d) or d==BASE:raise ValueError('请使用独立的游戏目录')
    return d
def generate(p):
    import pipeline,materials
    root(p)
    if not p.get('version'):raise ValueError('请填写版本')
    out=BASE/p['id']/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    out.mkdir(parents=True)
    q=dict(p)
    sources,shots,summary=pipeline.run(q,out)
    materials.generate(q,out,sources,shots)
    p.update(output=str(out),summary=summary,generated=datetime.now().isoformat(timespec='minutes'))
    return save(p)
def build(p):
    d=root(p)
    exe=Path(p['creator'])
    cfg=Path(p['config'])
    if exe.name.lower() not in ['cocoscreator.exe','cocoscreator3d.exe'] or not exe.is_absolute() or not exe.is_file():raise ValueError('请选择已安装的 CocosCreator.exe')
    if not cfg.is_file() or cfg.suffix.lower()!='.json' or ';' in str(cfg):raise ValueError('请选择从构建面板导出的 JSON')
    data=json.loads(cfg.read_text('utf-8-sig'))
    if data.get('platform')!='bytedance-mini-game':raise ValueError('构建配置的 platform 应为 bytedance-mini-game')
    target=BASE/p['id']/('build-'+uuid.uuid4().hex[:10])
    target.mkdir(parents=True)
    log=target/'build.log'
    with log.open('wb') as f:
        proc=subprocess.run([str(exe),'--project',str(d),'--build',f'configPath={cfg.resolve()};buildPath={target};outputName=bytedance-mini-game'],stdout=f,stderr=subprocess.STDOUT,timeout=1800)
    dirs=[x.parent for x in target.rglob('game.json') if (x.parent/'game.js').exists()]
    if proc.returncode not in (0,36) or len(dirs)!=1:raise ValueError('未确认构建成功，请检查 '+str(log))
    p['build']=str(dirs[0])
    return save(p)
def capture(p):
    from urllib.parse import urlsplit
    url=urlsplit(p['url'])
    if url.scheme not in ('http','https') or url.hostname not in ('127.0.0.1','localhost','::1'):raise ValueError('只支持正在运行的本机预览网址')
    target=BASE/p['id']/('shots-'+uuid.uuid4().hex[:10])
    target.mkdir(parents=True)
    dep=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node'
    r=subprocess.run([str(dep/'bin/node.exe'),str(HERE/'capture.cjs'),p['url'],str(target),p.get('actions','')],env=dict(os.environ,NODE_PATH=str(dep/'node_modules')),capture_output=True,timeout=100)
    if r.returncode:raise ValueError(r.stderr.decode('utf8','replace')[:600])
    p['shots']=str(target)
    return save(p)
def pick(field):
    import tkinter as tk
    from tkinter import filedialog
    w=tk.Tk()
    w.withdraw()
    w.attributes('-topmost',True)
    try:return (filedialog.askdirectory if field in ('root','build','shots') else filedialog.askopenfilename)(parent=w)
    finally:w.destroy()
def action(a,p):
    if a=='list':return projects()
    if a=='pick':return pick(p['field'])
    if a=='folder':
        folder=BASE/p['id']
        if not folder.resolve().is_relative_to(BASE):raise ValueError('无效目录')
        dest=Path(p.get('output') or folder)
        if not dest.resolve().is_relative_to(folder.resolve()):dest=folder
        dest.mkdir(parents=True,exist_ok=True)
        os.startfile(str(dest))
        return True
    if not LOCK.acquire(False):raise ValueError('另一项操作正在进行')
    try:
        old=next((x for x in projects() if x['id']==p.get('id')),None)
        if old and old['updated']!=p.get('updated'):raise ValueError('其他窗口已修改该项目，请刷新后重试')
        for k in 'owner date description steps tech keywords appid root shots icon build exclude creator config url actions'.split():
            p.setdefault(k,'')
        if not p.get('name','').strip():raise ValueError('请填写游戏名称')
        if not p.get('id'):p['id']=uuid.uuid4().hex
        if uuid.UUID(p['id']).hex!=p['id']:raise ValueError('项目编号无效')
        if a=='save':return save(p)
        return {'save':lambda p:p,'run':generate,'build':build,'capture':capture}[a](p)
    finally:LOCK.release()
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,data,mime='application/json',code=200):
        b=data.encode() if isinstance(data,str) else data
        self.send_response(code)
        for k,v in {'Content-Type':mime+'; charset=utf-8','Content-Length':str(len(b)),'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY','Content-Security-Policy':"default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none' "}.items():self.send_header(k,v)
        self.end_headers()
        self.wfile.write(b)
    def do_GET(self):
        if self.headers.get('Host')!=HOST or self.path!='/':return self.send_error(404)
        self.reply((HERE/'index.html').read_text('utf8'),'text/html')
    def do_POST(self):
        if self.headers.get('Host')!=HOST or self.headers.get('Origin')!='http://'+HOST or self.headers.get('X-Key')!=TOKEN:return self.send_error(403)
        try:
            n=int(self.headers['Content-Length'])
            if n>2000000:raise ValueError('输入过长')
            if self.path=='/stop':
                self.reply('true')
                threading.Thread(target=self.server.shutdown).start()
                return
            self.reply(json.dumps(action(self.path[1:],json.loads(self.rfile.read(n))),ensure_ascii=False))
        except Exception as e:
            self.reply(json.dumps({'error':str(e) or type(e).__name__}),code=400)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--headless',action='store_true')
    ap.add_argument('--list',action='store_true')
    ap.add_argument('--run',type=Path)
    args=ap.parse_args()
    if args.list:print(json.dumps(projects(),ensure_ascii=False))
    elif args.run:
        p=dict.fromkeys('name owner date description steps tech keywords appid root shots icon build exclude'.split(),'')
        p.update(version='V1.0',engine='自动识别')
        p.update(json.loads(args.run.read_text('utf-8-sig')))
        print(action('run',p)['output'])
    else:
        with ThreadingHTTPServer(('127.0.0.1',0),Handler) as srv:
            HOST='127.0.0.1:'+str(srv.server_port)
            url='http://'+HOST+'/#'+TOKEN
            if args.headless:print(url,flush=True)
            else:webbrowser.open(url)
            srv.serve_forever()
