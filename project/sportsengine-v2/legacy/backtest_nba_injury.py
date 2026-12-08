"""ORACLE BACKTEST (deprecated, kept for reproduction only). It uses who actually sat out, which is
known only at tip-off, so its result is an UPPER BOUND, never evidence for promotion.
Run from the engine folder: python3 legacy/backtest_nba_injury.py

Backtest of the NBA injury adjustment: fit on 2023-24 and 2024-25, test on 2025-26 and 2026-27.
Needs data_cache/nba/player_box_YYYY.csv (sportsdataverse espn_nba_player_boxscores)."""
import sys, math, json; sys.path.insert(0,'.')
import warnings; warnings.simplefilter('ignore', DeprecationWarning)
from datetime import datetime
from db import connect
import nba, nfl_model as M
import legacy_injury as I
from metrics import brier, log_loss, paired_brier_ci
c=connect('engine.db')
games=nba.load_nba(c)
rows=nba.build_features([dict(g) for g in games])
oos={g['id']:p for g,p,_ in nba.walk_forward_predict(rows,2024)}
bp,bg=I.load_boxes([f'data_cache/nba/player_box_{y}.csv' for y in (2024,2025,2026,2027)])
gr=[(g['id'].split(':')[1], datetime.fromisoformat(g['date']), g['home_abbr'], g['away_abbr']) for g in games if g['season']>=2024]
feat=I.historical_feature(bp,bg,gr)
print('games with feature', len(feat))
by={g['id']:g for g in games}
def data(seasons):
    X,Y,P=[],[],[]
    for i,p in oos.items():
        g=by[i]; f=feat.get(i.split(':')[1])
        if g['season'] in seasons and f is not None:
            z=math.log(p/(1-p)); X.append([1.0,z,f]); Y.append(g['home_won']); P.append(p)
    return X,Y,P
Xtr,Ytr,_=data({2024,2025})
w=M.fit_logistic(Xtr,Ytr,l2=0.1); print('weights',w)
for s in (2026,2027):
    X,Y,P=data({s})
    Q=[M.sigmoid(w[0]+w[1]*x[1]+w[2]*x[2]) for x in X]
    d,ci=paired_brier_ci(Q,P,Y)
    print(s,len(Y),'brier base',round(brier(P,Y),4),'with injuries',round(brier(Q,Y),4),'diff',round(d,5),[round(x,5) for x in ci],'acc',round(sum((p>.5)==y for p,y in zip(P,Y))/len(Y),4),round(sum((q>.5)==y for q,y in zip(Q,Y))/len(Y),4))
json.dump(w,open('nba_injury_weights.json','w'))
