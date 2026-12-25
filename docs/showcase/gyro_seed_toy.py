import cv2,numpy as np,time,skimage.data,os
cv2.setNumThreads(1)
d=os.path.dirname(skimage.data.__file__)
rng=np.random.default_rng(1)
W,H=752,480;K=np.array([[458.,0,376],[0,458.,240],[0,0,1]]);Ki=np.linalg.inv(K)
imgs=[]
for n in['camera','coffee','astronaut','motorcycle_left','chelsea','brick']:
    g=cv2.imread(f'{d}/{n}.png',0);s=max(1000/g.shape[1],760/g.shape[0])
    g=cv2.resize(g,None,fx=s,fy=s,interpolation=cv2.INTER_CUBIC);imgs.append(g[:760,:1000])
T=np.array([[1,0,124],[0,1,140],[0,0,1.]]) # view->big
def H_of(w,shift):
    R,_=cv2.Rodrigues(np.asarray(w,float));S=np.eye(3);S[:2,2]=shift
    return S@K@R@Ki
def ap(H,p): return cv2.perspectiveTransform(p.reshape(-1,1,2).astype(np.float64),H).reshape(-1,2)
def noise(a): return np.clip(a+rng.normal(0,2,a.shape),0,255).astype(np.uint8)
rows={}
for img in imgs:
  A0=cv2.warpPerspective(img,T,(W,H),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP)
  for px in(5,15,25,40,60):
    for t in range(6):
      ax=rng.normal(size=3);ax[2]*=.3;ax/=np.linalg.norm(ax[:2]);w=ax*px/458
      sh=rng.normal(size=2);sh*=3/np.linalg.norm(sh)      # 3 px motion gyro cannot see
      Hg=H_of(w,sh); B=cv2.warpPerspective(img,T@np.linalg.inv(Hg),(W,H),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP)
      A,Bn=noise(A0),noise(B)
      p=cv2.goodFeaturesToTrack(A,100,.01,20,blockSize=7).reshape(-1,2)
      q=ap(Hg,p);m=(q[:,0]>12)&(q[:,1]>12)&(q[:,0]<W-12)&(q[:,1]<H-12);p,q=p[m],q[m]
      wg=w*(1+rng.normal(0,.03,3))+rng.normal(0,.0005,3)  # 3% scale + 0.01 rad/s-ish bias over 50 ms
      s=ap(H_of(wg,(0,0)),p)
      for L in(1,2,3):
        for it in(3,5,10):
          for seed in(0,1):
            g=(s if seed else p).astype(np.float32).reshape(-1,1,2).copy()
            r,st,_=cv2.calcOpticalFlowPyrLK(A,Bn,p.astype(np.float32).reshape(-1,1,2),g,winSize=(15,15),maxLevel=L-1,criteria=(3,it,.01),flags=cv2.OPTFLOW_USE_INITIAL_FLOW)
            e=np.linalg.norm(r.reshape(-1,2)-q,axis=1);ok=(st.ravel()>0)&(e<1)
            rows.setdefault((L,it,seed),{}).setdefault(px,[]).append((ok.sum(),len(p)))
print('pct of points within 1px of truth; cols=rotation-induced px/frame')
print('L it seed',5,15,25,40,60,'pixel-visits/pt(max)')
for k,v in sorted(rows.items()):print(k,*[f"{100*sum(a for a,_ in x)/sum(b for _,b in x):5.1f}" for x in v.values()],k[0]*k[1]*225)
# CPU timing
A,Bn=noise(A0),noise(B);p=cv2.goodFeaturesToTrack(A,100,.01,20,blockSize=7);ts=[]
for _ in range(200):
    t=time.perf_counter();cv2.calcOpticalFlowPyrLK(A,Bn,p,None,winSize=(15,15),maxLevel=2,criteria=(3,10,.01));ts.append(time.perf_counter()-t)
print(len(p),'pts 1 thread Xeon ms median',1e3*np.median(ts),cv2.__version__)
