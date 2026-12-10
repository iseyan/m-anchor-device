"""E11: repeated plaintext under fresh independent ideal candidate lists."""
import argparse, csv, hashlib, json, math, platform
from pathlib import Path
import numpy as np

FILES = {
    'D4': ('adfb743f2e8f8614e3f88c0510c643aa0e17202cc54fb5a5316cdb1615f8c401', 625),
    'D4u': ('0946752388eca3f1f239d695cff3fa767995601a4ea944eef5117b652fbacdb6', 625),
    'D6': ('644d50d118c72c7964b30b04e9171e558fbc916563ce57578bcb3be2a9fb58da', 15625),
}

def load(root, name):
    expected, size = FILES[name]
    for path in sorted(root.rglob(name + '.csv')):
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            continue
        rows = list(csv.DictReader(raw.decode('utf-8-sig').splitlines()))
        p = np.array([float(row['probability']) for row in rows])
        if len(p) != size or not np.all(np.isfinite(p) & (p > 0)) or abs(p.sum()-1) > 1e-12:
            raise ValueError('Invalid probability table')
        return p / p.sum(), expected
    raise FileNotFoundError(f'{name}: no CSV matching frozen E10 SHA-256')

def posterior(logw):
    w = np.exp(logw - np.max(logw, axis=1, keepdims=True))
    return w / w.sum(axis=1, keepdims=True)

def self_test():
    p = np.array([.8,.2])
    a = np.array([[2,1],[0,3]])
    b = np.array([[1,2],[0,3]])
    with np.errstate(divide='ignore'):
        assert np.allclose(posterior(np.log(a)), a/3)
        q = posterior(np.log(a)+np.log(b)-np.log(p))
    assert np.allclose(q, [[.2,.8],[0,1]])
    assert np.allclose(posterior(np.log(np.array([[1.,1.]]))), [[.5,.5]])

def simulate(p, k, trials, seed, reps):
    rng = np.random.default_rng(seed)
    N = 2**k
    stats = {r: {'hits': 0, 'total': 0., 'sq': 0., 'unique': 0,
                 'delta': 0., 'delta_sq': 0.} for r in reps}
    for start in range(0, trials, 64):
        n = min(64, trials-start)
        true = rng.choice(len(p), size=n, p=p)
        logw = np.broadcast_to(np.log(p), (n,len(p))).copy()
        base = None
        for r in range(1,max(reps)+1):
            counts = rng.multinomial(N-1,p,size=n)
            counts[np.arange(n),true] += 1
            with np.errstate(divide='ignore'):
                logw += np.log(counts)-np.log(p)
            if r not in stats:
                continue
            post = posterior(logw)
            assert np.all(np.isfinite(post)) and np.all(post[np.arange(n),true]>0)
            best = post.argmax(axis=1)
            conf = post.max(axis=1)
            if r == 1:
                base = conf.copy()
                assert np.allclose(post,counts/N)
            diff = conf-base
            s = stats[r]
            s['hits'] += int(np.sum(best==true))
            s['total'] += float(conf.sum()); s['sq'] += float(conf@conf)
            s['unique'] += int(np.sum(np.count_nonzero(np.isfinite(logw),axis=1)==1))
            s['delta'] += float(diff.sum()); s['delta_sq'] += float(diff@diff)
    def mean_se(total,sq):
        mean = total/trials
        return mean, math.sqrt(max(0.,(sq-total*mean)/(trials-1)/trials))
    rows=[]
    for r,s in stats.items():
        m,se = mean_se(s['total'],s['sq'])
        d,dse = mean_se(s['delta'],s['delta_sq'])
        rows.append(dict(key_bits=k, repeats=r, trials=trials, hits=s['hits'],
                         observed_rate=s['hits']/trials, mean_MAP=m, MC_SE=se,
                         unique_intersection=s['unique'], delta_vs_one=d, delta_MC_SE=dse))
    return rows

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--e10-root',type=Path)
    ap.add_argument('--uniform-pilot',action='store_true')
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--trials',type=int,default=2000)
    ap.add_argument('--distributions',nargs='+',choices=list(FILES),default=['D4','D4u','D6'])
    ap.add_argument('--seed',type=int,default=20261211)
    args=ap.parse_args()
    if args.trials<2 or (args.uniform_pilot == (args.e10_root is not None)):
        ap.error('Use exactly one of --uniform-pilot or --e10-root; trials >= 2')
    self_test()
    args.out.mkdir(parents=True,exist_ok=False)
    names=['D4u'] if args.uniform_pilot else args.distributions
    result={'model':'same plaintext, fresh independent decoys and hidden positions',
            'control':'independent plaintexts: only first list informs first target',
            'seed':args.seed,'python':platform.python_version(),'numpy':np.__version__,
            'trials_per_key':args.trials,'uniform_pilot':args.uniform_pilot,
            'results':{}}
    for name in names:
        p,sha=(np.full(625,1/625),None) if args.uniform_pilot else load(args.e10_root,name)
        rows=[]
        for k in [4,8,12,16]:
            rows.extend(simulate(p,k,args.trials,np.random.SeedSequence([args.seed,list(FILES).index(name),k]),[1,2,4,8]))
            print(name,k,'completed',flush=True)
        result['results'][name]={'source_sha256':sha,'p_max':float(p.max()),'rows':rows}
    (args.out/'summary.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print('Completed:',args.out,flush=True)

if __name__=='__main__':
    main()
