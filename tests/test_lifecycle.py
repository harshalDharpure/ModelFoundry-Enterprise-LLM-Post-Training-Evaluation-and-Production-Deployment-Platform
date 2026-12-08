import importlib.util, json, tempfile, threading, time, unittest, urllib.request, urllib.error
from pathlib import Path
spec=importlib.util.spec_from_file_location('mf',Path(__file__).resolve().parents[1]/'apps/api/main.py'); mf=importlib.util.module_from_spec(spec); spec.loader.exec_module(mf)
class Lifecycle(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory(); mf.DB=Path(cls.temp.name)/'test.db'; mf.init(); cls.server=mf.ThreadingHTTPServer(('127.0.0.1',0),mf.Handler); threading.Thread(target=cls.server.serve_forever,daemon=True).start(); cls.url='http://127.0.0.1:'+str(cls.server.server_port)
 @classmethod
 def tearDownClass(cls): cls.server.shutdown(); cls.server.server_close(); cls.temp.cleanup()
 def req(self,path,data=None,auth=True,headers=None):
  h={'Authorization':'Bearer '+mf.TOKEN} if auth else {}; h.update(headers or {}); raw=None if data is None else json.dumps(data).encode(); h['Content-Type']='application/json'; req=urllib.request.Request(self.url+path,data=raw,headers=h)
  try:
   with urllib.request.urlopen(req) as r: return r.status,json.load(r)
  except urllib.error.HTTPError as e: return e.code,json.load(e)
 def test_lifecycle(self):
  self.assertEqual(self.req('/api/v1/projects',auth=False)[0],401)
  _,p=self.req('/api/v1/projects',{'name':'test'}); pid=p['id']
  _,d=self.req('/api/v1/datasets',{'project_id':pid,'name':'corpus','license':'test','text':'abababababababab'}); did=d['id']
  status,j=self.req('/api/v1/jobs',{'project_id':pid,'dataset_id':did},headers={'Idempotency-Key':'one'}); self.assertEqual(status,202)
  status,j2=self.req('/api/v1/jobs',{'project_id':pid,'dataset_id':did},headers={'Idempotency-Key':'one'}); self.assertEqual(j['id'],j2['id'])
  def wait_model(count):
   for _ in range(100):
    models=self.req('/api/v1/models')[1]['items']
    if len(models)>=count: return models[0]['id']
    time.sleep(.02)
   self.fail('training timed out')
  m1=wait_model(1)
  self.assertEqual(self.req('/api/v1/models/'+m1+'/approve',{})[0],409)
  self.assertEqual(self.req('/api/v1/models/'+m1+'/evaluate',{'text':'ababab'})[1]['result']['accuracy'],1.0)
  self.assertEqual(self.req('/api/v1/models/'+m1+'/approve',{})[0],200)
  self.assertEqual(self.req('/api/v1/deployments',{'model_id':m1})[0],201)
  self.assertEqual(self.req('/api/v1/inference',{'project_id':pid,'prompt':'a','max_tokens':3})[1]['text'],'abab')
  self.req('/api/v1/jobs',{'project_id':pid,'dataset_id':did}); m2=wait_model(2)
  self.req('/api/v1/models/'+m2+'/evaluate',{'text':'ababab'}); self.req('/api/v1/models/'+m2+'/approve',{})
  dep=self.req('/api/v1/deployments',{'model_id':m2})[1]['id']; rolled=self.req('/api/v1/deployments/'+dep+'/rollback',{})
  self.assertEqual(rolled[1]['model_id'],m1)
  self.assertEqual(self.req('/api/v1/inference',{'project_id':pid,'prompt':'a'})[1]['model_id'],m1)
if __name__=='__main__': unittest.main()
