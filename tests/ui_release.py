"""Standalone visual regression replay on synthetic data. Run from root after builds."""
import tempfile, sys, os, textwrap, traceback, time, hashlib, json, re
from datetime import datetime, timezone
from pathlib import Path
LIB=Path(__file__).resolve().parent/'ui'
assert __debug__ and Path.cwd()==LIB.parents[1]
E=Path(tempfile.mkdtemp(prefix='mechdex-views-'))
os.environ['F04_EVIDENCE']=os.environ['F03_EVIDENCE']=str(E)
print(E,flush=True)
def read(f):return Path(f).read_text('utf-8-sig')
def write(f,s):Path(f).write_text(s,'utf8')
def log(s):print(datetime.now(timezone.utc).isoformat(),s,flush=True)

s=read("tests/f04.py")
lines=s.splitlines()
def frag(i,j):return textwrap.dedent('\n'.join(lines[i-1:j]))
exec(s[:s.index("def run(")])

with cluster() as (url,control,folder), sync_playwright() as pw:
 target=url('f01_test')
 p=port()
 build=ROOT/'.venv/release-final'
 assert (build/'index.html').is_file() and p not in [5174,8001,8000]
 with server(create_app('protected',target),p),vite(p,build,False) as devbase,vite(p,build,True) as compiled:
  base=devbase
  dev=True
  browser=pw.chromium.launch(executable_path=os.environ['MECHDEX_CHROMIUM'],args=['--use-gl=angle','--use-angle=swiftshader'])
  log(f'capture PG16 verified temporary directory. API {p}, dev {base}, compiled {compiled}, Chrome {browser.version}')
  ctx=globals().copy()
  code=frag(16,322).replace('Valve <script>alert(1)</script> & pump','Hydraulics installation and service access review').replace('"f04_" + uuid4().hex','"audit_" + str(len(ids)+1)')
  exec(code,ctx)
  log("disposable owner engineer reviewer signed in")

  for module in ['setup', 'selection', 'journey', 'measure', 'extra2', 'interact', 'drop', 'revokeOnly', 'forms', 'equalView', 'selected', 'check3', 'zoom', 'motionProof', 'accessibility2', 'resized', 'focused', 'keyboard', 'additional', 'newUI', 'longValues', 'mesh']:
   log('Starting '+module)
   ctx['base']=compiled
   fn=LIB/(module+'.py')
   exec(compile(read(fn),str(fn),'exec'),ctx)
   log('Passed '+module)
  for group,n in dict(focused=31,checks=12,roundtrip=8,long=9,picks=20,interactions=39,r2=72,r2Frames=100,rolesR2=2,extra2=18,switches=10,frames=21,zoom=4).items():
   data=ctx['items'](group)
   assert len(data)==n,(group,len(data),n)
   log(f'{group} {n} verified')
  browser.close()
  log('Visual replay complete')
