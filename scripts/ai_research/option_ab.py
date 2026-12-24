"""AI 옵션 비교(짝 비교): p1의 옵션만 바꾸고 p2는 예전 규칙 AI. 덱 조합과 시드가 같은 판끼리 견준다.

    python scripts/ai_research/option_ab.py old,plan,netplan 482 [시작 판 번호] [덱 번호,..]

- 변형은 아래 ``V``. 옵션은 ``ai_difficulty.POWER``와 같은 이름이다. 첫 변형을 기준으로 z를 낸다.
- 작업자 수는 환경 변수 ``W``(기본 9). 결과는 ``.temp/ai-research/combo/ab_*.jsonl``에 판마다 남는다.
- PC를 비워 두려면 ``mac_games.py``로 Mac에서 돌린다.
"""
import sys,os,json,time,math,io,contextlib
from collections import defaultdict
sys.path.insert(0,'LumenGG')
from concurrent.futures import ProcessPoolExecutor
N={'enabled':True,'model':'gen21','search':False}
OFF=dict(combo_plan=False,combo_potential=False,neural=None,neural_combo=None)
V={'old':('normal',OFF),'plan':('normal',{**OFF,'combo_plan':True}),'pot':('normal',{**OFF,'combo_plan':True,'combo_potential':True}),
 'net':('normal',{**OFF,'neural':N}),'netplan':('normal',{**OFF,'neural':N,'combo_plan':True}),
 'planE':('normal',{**OFF,'combo_plan':True,'combo_potential':True}),
 **{k:('normal',{**OFF,'neural':N,'combo_plan':True,'neural_combo':c}) for k,c in {'nR05':{'ready':.5},'nR15':{'ready':1.5},'nR05G1':{'ready':.5,'get':1.}}.items()}}
def variant(name):
    """``netplan@모델``·``net@모델``은 그 신경망(neural/models/ 폴더 이름)으로 둔다."""
    base,_,model=name.partition('@'); level,options=V[base]
    return level,({**options,'neural':{**options['neural'],'model':model}} if model else options)
def init(path):
    global A,B,R
    os.environ['LUMEN_AI_NEURAL_STRICT']='1'
    for k in('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS'): os.environ[k]='1'
    with contextlib.redirect_stdout(io.StringIO()):
        # 사이트 설정(SECRET_KEYS.py)이 없는 Mac에서도 돌도록 엔진에 필요한 것만 켠다
        import django; from django.conf import settings
        settings.configure(USE_TZ=True,DEFAULT_AUTO_FIELD='django.db.models.BigAutoField',INSTALLED_APPS=['django.contrib.auth',
            'django.contrib.contenttypes','common','card','collection','deck','qna','statistic','tournament','battlelog'],
            DATABASES={'default':{'ENGINE':'django.db.backends.sqlite3','NAME':':memory:'}})
        django.setup()
    from battlelog.game import ai_audit as A
    from battlelog.ai_bundle import bundle_ruleset,read_bundle
    B=read_bundle(path); R=bundle_ruleset(B)
    from battlelog.game.ai_profile import parse_profile_text
    global D; D={f.stem.split('_')[-1]:parse_profile_text(f.read_text(encoding='utf-8')) for f in __import__('pathlib').Path('docs/characters/profiles').glob('*.toml')}
def job(a):
    v,l,g=a; t=time.time()
    def prof(k): lv,o=variant(k); return {'difficulty':{'level':lv,'strength':1.0,'options':o}}
    from battlelog.game.ai_profile import normalize_profile
    P={'p1':{**(D.get(l.split(':')[0]) or normalize_profile({})),**prof(v)},'p2':{**(D.get(l.split(':')[1]) or normalize_profile({})),**prof(os.environ.get('OPP','old'))}}
    w,r=A.run_audit_game(B['pairs'][l]['state'],R,weights=B['weights'],profiles=P,seed=f'ab-{l}-{g}',recorder=A.AuditRecorder(),ready_eval={k:{'value_net':{'get_scale':60.0}} for k in('p1','p2')})
    return v,l,g,w,r,time.time()-t
if __name__=='__main__':
    path='.temp/value-net/bundle_v3.json'; vs=sys.argv[1].split(','); n=int(sys.argv[2]); g0=int(sys.argv[3]) if len(sys.argv)>3 else 0; only=sys.argv[4].split(',') if len(sys.argv)>4 else None
    b=json.load(open(path,encoding='utf-8')); L=sorted(b['pairs']); name={l.split(':')[0]:b['pairs'][l]['state']['players']['p1']['character']['name'] for l in L}
    if only: L=[l for l in L if l.split(':')[0] in only]
    st=len(L)/min(n,len(L)); K=[(L[int(i*st)],0) for i in range(min(n,len(L)))]
    if n>len(L): K=[(l,g) for g in range(n//len(L)) for l in L]
    J=[(v,l,g+g0) for l,g in K for v in vs]; res={}; T=defaultdict(float); bad=[]
    os.makedirs('.temp/ai-research/combo',exist_ok=True)
    log=open(f'.temp/ai-research/combo/ab_{"-".join(vs)}_{"vs-"+os.environ["OPP"]+"_" if "OPP" in os.environ else ""}{n}_{g0}.jsonl','w',encoding='utf-8')
    with ProcessPoolExecutor(int(os.environ.get('W','9')),initializer=init,initargs=(path,)) as P:
        for v,l,g,w,r,t in P.map(job,J): res[v,l,g]=w; T[v]+=t; log.write(json.dumps([v,l,g,w,r,t])+'\n'); log.flush(); w or bad.append((v,l,r[:90]))
    keys=sorted({k[1:] for k in res})
    for v in vs:
        W=sum(res[(v,*k)]=='p1' for k in keys); up=sum(res[(v,*k)]=='p1'!=res[(vs[0],*k)] for k in keys); dn=sum(res[(vs[0],*k)]=='p1'!=res[(v,*k)] for k in keys)
        print(v,f'{W}/{len(keys)} = {W/len(keys):.3f}',f'z={(up-dn)/math.sqrt(up+dn or 1):+.2f}',f'판당 {T[v]/len(keys):.1f}초')
    if len(keys)>150:
        for d in name:
            q=[k for k in keys if k[0].split(':')[0]==d]
            if q: print(d,name[d],len(q),{v:round(sum(res[(v,*k)]=='p1' for k in q)/len(q),2) for v in vs})
    print('무승부·오류',bad[:5],len(bad))
