"""ModelFoundry local control plane. Standard-library reference implementation."""
import hashlib, json, os, secrets, sqlite3, threading, time, uuid
from collections import Counter, defaultdict
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
DB = Path(os.environ.get('MF_DB', ROOT / 'modelfoundry.db'))
TOKEN = os.environ.get('MF_TOKEN', 'local-development-token')
LOCK = threading.Lock()
MAX_BODY = 1_000_000

@contextmanager
def db():
    c = sqlite3.connect(DB, timeout=30); c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    try:
        with c: yield c
    finally:
        c.close()

def init():
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS datasets(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), name TEXT NOT NULL, text TEXT NOT NULL, sha256 TEXT NOT NULL, license TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), dataset_id TEXT NOT NULL REFERENCES datasets(id), state TEXT NOT NULL, idempotency_key TEXT UNIQUE, error TEXT, created REAL NOT NULL, updated REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, state TEXT NOT NULL, at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS models(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, job_id TEXT NOT NULL UNIQUE, dataset_id TEXT NOT NULL, artifact TEXT NOT NULL, sha256 TEXT NOT NULL, state TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS evaluations(id TEXT PRIMARY KEY, model_id TEXT NOT NULL REFERENCES models(id), result TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS deployments(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, model_id TEXT NOT NULL REFERENCES models(id), previous_model_id TEXT, active INTEGER NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, resource TEXT NOT NULL, at REAL NOT NULL);
        ''')
        # A process crash cannot leave a running job permanently active.
        rows = c.execute("SELECT id FROM jobs WHERE state IN ('QUEUED','VALIDATING','STARTING','RUNNING','CHECKPOINTING','EVALUATING')").fetchall()
        for row in rows:
            c.execute("UPDATE jobs SET state='FAILED',error='Worker interrupted; submit a new job',updated=? WHERE id=?", (time.time(), row['id']))
            c.execute("INSERT INTO events(job_id,state,at) VALUES(?,?,?)", (row['id'],'FAILED',time.time()))

def ident(): return uuid.uuid4().hex

def audit(c, action, resource): c.execute('INSERT INTO audit(action,resource,at) VALUES(?,?,?)',(action,resource,time.time()))

def transition(c, job, expected, new):
    cur = c.execute('UPDATE jobs SET state=?,updated=? WHERE id=? AND state=?',(new,time.time(),job,expected))
    if cur.rowcount != 1: raise RuntimeError('job cancelled or invalid transition')
    c.execute('INSERT INTO events(job_id,state,at) VALUES(?,?,?)',(job,new,time.time())); audit(c,'job.'+new.lower(),job)

def train(job):
    try:
        with db() as c:
            row=c.execute('SELECT * FROM jobs WHERE id=?',(job,)).fetchone()
            transition(c,job,'QUEUED','VALIDATING')
            dataset=c.execute('SELECT * FROM datasets WHERE id=?',(row['dataset_id'],)).fetchone()
            if hashlib.sha256(dataset['text'].encode()).hexdigest()!=dataset['sha256']: raise ValueError('Dataset integrity check failed')
            transition(c,job,'VALIDATING','STARTING'); transition(c,job,'STARTING','RUNNING')
        # Actual maximum-likelihood character bigram training, intentionally CPU-sized.
        counts=defaultdict(Counter)
        for a,b in zip(dataset['text'],dataset['text'][1:]): counts[a][b]+=1
        artifact=json.dumps(dict(counts),sort_keys=True,separators=(',',':'))
        checksum=hashlib.sha256(artifact.encode()).hexdigest(); model=ident()
        with db() as c:
            transition(c,job,'RUNNING','CHECKPOINTING')
            c.execute('INSERT INTO models VALUES(?,?,?,?,?,?,?,?)',(model,row['project_id'],job,row['dataset_id'],artifact,checksum,'DEVELOPMENT',time.time()))
            transition(c,job,'CHECKPOINTING','SUCCEEDED'); audit(c,'model.register',model)
    except Exception as exc:
        with db() as c:
            current=c.execute('SELECT state FROM jobs WHERE id=?',(job,)).fetchone()
            if current and current['state'] not in ('CANCELLED','SUCCEEDED','FAILED'):
                c.execute('UPDATE jobs SET state=?,error=?,updated=? WHERE id=?',('FAILED',str(exc),time.time(),job))
                c.execute('INSERT INTO events(job_id,state,at) VALUES(?,?,?)',(job,'FAILED',time.time()))

def evaluate(artifact, text):
    counts=json.loads(artifact); total=correct=0
    for a,b in zip(text,text[1:]):
        if a in counts and counts[a]:
            guess=max(sorted(counts[a]),key=lambda x:counts[a][x]); correct+=guess==b
        total+=1
    return {'metric':'next_character_accuracy','correct':correct,'total':total,'accuracy':correct/total if total else 0.0, 'note':'Reference bigram metric; not an LLM benchmark.'}

def generate(artifact,prompt,n):
    counts=json.loads(artifact); out=prompt
    for _ in range(n):
        options=counts.get(out[-1:] if out else '')
        if not options: break
        out+=max(sorted(options),key=lambda x: options[x])
    return out

class Handler(BaseHTTPRequestHandler):
    server_version='ModelFoundry/0.1'
    def log_message(self, format, *args): pass # Never log prompts or bearer credentials.
    def respond(self,status,body,content_type='application/json; charset=utf-8'):
        raw=body if isinstance(body,bytes) else json.dumps(body).encode()
        self.send_response(status); self.send_header('Content-Type',content_type); self.send_header('Content-Length',str(len(raw))); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(raw)
    def error_json(self,status,msg): self.respond(status,{'error':{'message':msg},'request_id':self.request_id})
    def authorize(self):
        token=self.headers.get('Authorization','').removeprefix('Bearer ')
        return bool(token) and secrets.compare_digest(token,TOKEN)
    def do_GET(self): self.handle_request('GET')
    def do_POST(self): self.handle_request('POST')
    def handle_request(self,method):
        self.request_id=ident(); path=urlparse(self.path).path
        try:
            if method=='GET' and path=='/': return self.respond(200,(ROOT/'apps/web/index.html').read_bytes(),'text/html; charset=utf-8')
            if method=='GET' and path=='/health': return self.respond(200,{'status':'ok'})
            if not self.authorize(): return self.error_json(401,'Authentication required')
            if method=='POST':
                length=int(self.headers.get('Content-Length','0'))
                if length<1 or length>MAX_BODY: return self.error_json(413,'Invalid request size')
                payload=json.loads(self.rfile.read(length))
                if not isinstance(payload,dict): raise ValueError('JSON object required')
            else: payload={}
            parts=path.strip('/').split('/')
            if parts[:2]!=['api','v1']: return self.error_json(404,'Not found')
            p=parts[2:]
            with LOCK:
                with db() as c:
                    result,status=self.route(c,method,p,payload)
            self.respond(status,result)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e: self.error_json(400,str(e))
        except sqlite3.IntegrityError: self.error_json(409,'Conflict or referenced resource does not exist')
        except Exception: self.error_json(500,'Internal error')
    def route(self,c,method,p,x):
        now=time.time()
        if method=='GET' and len(p)==1:
            tables={'projects':'projects','datasets':'datasets','jobs':'jobs','models':'models','evaluations':'evaluations','deployments':'deployments','audit':'audit','events':'events'}
            if p[0] in tables:
                rows=[dict(r) for r in c.execute('SELECT * FROM '+tables[p[0]]+' ORDER BY rowid DESC LIMIT 200')]
                for r in rows: r.pop('artifact',None); r.pop('text',None)
                return {'items':rows,'limit':200},200
        if method=='POST' and p==['projects']:
            name=str(x['name']).strip()
            if not name or len(name)>100: raise ValueError('name must be 1–100 characters')
            i=ident(); c.execute('INSERT INTO projects VALUES(?,?,?)',(i,name,now)); audit(c,'project.create',i); return {'id':i},201
        if method=='POST' and p==['datasets']:
            text=x['text']; name=x['name']; license=x['license']; project=x['project_id']
            if not all(isinstance(v,str) and v.strip() for v in [text,name,license,project]) or len(text)<2: raise ValueError('project_id, name, license and text (at least 2 characters) required')
            i=ident(); h=hashlib.sha256(text.encode()).hexdigest(); c.execute('INSERT INTO datasets VALUES(?,?,?,?,?,?,?)',(i,project,name,text,h,license,now)); audit(c,'dataset.register',i); return {'id':i,'sha256':h},201
        if method=='POST' and p==['jobs']:
            project=x['project_id']; dataset=x['dataset_id']; key=self.headers.get('Idempotency-Key')
            if key:
                prior=c.execute('SELECT * FROM jobs WHERE idempotency_key=?',(key,)).fetchone()
                if prior:
                    if prior['project_id']!=project or prior['dataset_id']!=dataset: return {'error':{'message':'Idempotency key reused with different request'}},409
                    return {'id':prior['id'],'state':prior['state']},200
            if not c.execute('SELECT 1 FROM datasets WHERE id=? AND project_id=?',(dataset,project)).fetchone(): raise ValueError('Dataset must belong to project')
            i=ident(); c.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)',(i,project,dataset,'QUEUED',key,None,now,now)); c.execute('INSERT INTO events(job_id,state,at) VALUES(?,?,?)',(i,'QUEUED',now)); audit(c,'job.submit',i)
            c.commit(); threading.Thread(target=train,args=(i,),daemon=True).start(); return {'id':i,'state':'QUEUED'},202
        if method=='POST' and len(p)==3 and p[0]=='jobs' and p[2]=='cancel':
            row=c.execute('SELECT state FROM jobs WHERE id=?',(p[1],)).fetchone()
            if not row: return {'error':{'message':'Not found'}},404
            if row['state'] not in ('QUEUED','VALIDATING','STARTING','RUNNING'): return {'error':{'message':'Job cannot be cancelled'}},409
            transition(c,p[1],row['state'],'CANCELLED'); return {'state':'CANCELLED'},200
        if method=='POST' and len(p)==3 and p[0]=='models' and p[2]=='evaluate':
            row=c.execute('SELECT * FROM models WHERE id=?',(p[1],)).fetchone()
            if not row: return {'error':{'message':'Not found'}},404
            text=x['text']
            if not isinstance(text,str) or len(text)<2: raise ValueError('Evaluation text must be at least 2 characters')
            result=evaluate(row['artifact'],text); i=ident(); c.execute('INSERT INTO evaluations VALUES(?,?,?,?)',(i,p[1],json.dumps(result),now)); audit(c,'model.evaluate',p[1]); return {'id':i,'result':result},201
        if method=='POST' and len(p)==3 and p[0]=='models' and p[2]=='approve':
            model=c.execute('SELECT * FROM models WHERE id=?',(p[1],)).fetchone()
            if not model: return {'error':{'message':'Not found'}},404
            evaluation=c.execute('SELECT result FROM evaluations WHERE model_id=? ORDER BY created DESC LIMIT 1',(p[1],)).fetchone()
            if not evaluation or json.loads(evaluation['result'])['accuracy']<0.1: return {'error':{'message':'Release gate requires evaluation accuracy >= 0.10'}},409
            if hashlib.sha256(model['artifact'].encode()).hexdigest()!=model['sha256']: return {'error':{'message':'Artifact integrity check failed'}},409
            c.execute("UPDATE models SET state='APPROVED' WHERE id=?",(p[1],)); audit(c,'model.approve',p[1]); return {'state':'APPROVED'},200
        if method=='POST' and p==['deployments']:
            model=c.execute('SELECT * FROM models WHERE id=?',(x['model_id'],)).fetchone()
            if not model or model['state']!='APPROVED': return {'error':{'message':'Approved model required'}},409
            prev=c.execute('SELECT model_id FROM deployments WHERE project_id=? AND active=1',(model['project_id'],)).fetchone()
            c.execute('UPDATE deployments SET active=0 WHERE project_id=?',(model['project_id'],)); i=ident(); c.execute('INSERT INTO deployments VALUES(?,?,?,?,?,?)',(i,model['project_id'],model['id'],prev['model_id'] if prev else None,1,now)); audit(c,'deployment.create',i); return {'id':i},201
        if method=='POST' and len(p)==3 and p[0]=='deployments' and p[2]=='rollback':
            dep=c.execute('SELECT * FROM deployments WHERE id=? AND active=1',(p[1],)).fetchone()
            if not dep or not dep['previous_model_id']: return {'error':{'message':'No previous active model'}},409
            c.execute('UPDATE deployments SET active=0 WHERE project_id=?',(dep['project_id'],)); i=ident(); c.execute('INSERT INTO deployments VALUES(?,?,?,?,?,?)',(i,dep['project_id'],dep['previous_model_id'],dep['model_id'],1,now)); audit(c,'deployment.rollback',i); return {'id':i,'model_id':dep['previous_model_id']},201
        if method=='POST' and p==['inference']:
            row=c.execute('SELECT m.* FROM deployments d JOIN models m ON m.id=d.model_id WHERE d.project_id=? AND d.active=1',(x['project_id'],)).fetchone()
            if not row: return {'error':{'message':'No active deployment'}},404
            prompt=x['prompt']; n=x.get('max_tokens',50)
            if not isinstance(prompt,str) or len(prompt)>2048 or not isinstance(n,int) or not 1<=n<=256: raise ValueError('Invalid prompt or max_tokens')
            if hashlib.sha256(row['artifact'].encode()).hexdigest()!=row['sha256']: return {'error':{'message':'Artifact integrity check failed'}},409
            return {'model_id':row['id'],'text':generate(row['artifact'],prompt,n)},200
        return {'error':{'message':'Not found'}},404

def main():
    init(); host=os.environ.get('MF_HOST','127.0.0.1'); port=int(os.environ.get('MF_PORT','8000'))
    print(f'ModelFoundry local reference: http://{host}:{port}',flush=True)
    ThreadingHTTPServer((host,port),Handler).serve_forever()
if __name__=='__main__': main()

