import pandas as pd, numpy as np
g=pd.read_csv('games.csv')
g=g[(g.season>=2010)&(g.game_type=='REG')].copy()
g['gameday']=pd.to_datetime(g.gameday)
def ip(ml): return np.where(ml<0,-ml/(-ml+100),100/(ml+100))
g['ph']=ip(g.home_moneyline); g['pa']=ip(g.away_moneyline)
s=g.ph+g.pa; g['ph']/=s; g['pa']/=s
# long form per team
rows=[]
for _,r in g.iterrows():
    for side in ('home','away'):
        o='away' if side=='home' else 'home'
        rows.append(dict(game_id=r.game_id,season=r.season,week=r.week,day=r.gameday,time=r.gametime,team=r[f'{side}_team'],opp=r[f'{o}_team'],
            home=side=='home',pf=r[f'{side}_score'],pa_=r[f'{o}_score'],p=r['ph' if side=='home' else 'pa'],
            spread=(r.spread_line if side=='home' else -r.spread_line),  # + = team favored by
            rest=r[f'{side}_rest'],orest=r[f'{o}_rest'],div=r.div_game,weekday=r.weekday))
t=pd.DataFrame(rows).sort_values(['team','day'])
t['done']=t.pf.notna()
t['win']=np.where(t.done,(t.pf>t.pa_).astype(float)+0.5*(t.pf==t.pa_),np.nan)
t['margin']=t.pf-t.pa_
t['cover']=np.where(t.done,((t.margin-t.spread)>0).astype(float),np.nan); t.loc[t.margin==t.spread,'cover']=np.nan
grp=t.groupby(['team','season'])
t['prev_margin']=grp.margin.shift(1); t['prev_p']=grp.p.shift(1); t['prev_win']=grp.win.shift(1)
t['next_opp']=grp.opp.shift(-1); t['next_div']=grp.div.shift(-1); t['next_day']=grp.day.shift(-1)
t['next_wd']=grp.weekday.shift(-1); t['next_time']=grp.time.shift(-1)
t['streak']=grp.win.transform(lambda x: x.shift(1).groupby((x.shift(1)!=1).cumsum()).cumsum())
# team win pct before game
t['wins_before']=grp.win.transform(lambda x: x.shift(1).fillna(0).cumsum()); t['gp']=grp.cumcount()
t['wpct']=np.where(t.gp>0,t.wins_before/t.gp.clip(lower=1),np.nan)
op=t[['game_id','team','wpct','streak','prev_margin']].rename(columns={'team':'opp','wpct':'opp_wpct','streak':'opp_streak','prev_margin':'opp_prev_margin'})
t=t.merge(op,on=['game_id','opp'])
nx=t[['team','season','day','wpct']].rename(columns={'team':'next_opp','day':'next_day','wpct':'next_opp_wpct'})
t=t.merge(nx,on=['next_opp','season','next_day'],how='left')
west={'SEA','SF','LA','LAC','LV','OAK','SD','STL','ARI','DEN'}
t['west_early']=(~t.home)&t.team.isin(west)&(t.time<='13:05')&~t.opp.isin(west)
t['fav']=t.p>0.5
t.to_parquet('long.parquet')
F=t[t.fav].copy()
F['short_rest']=(F.rest<F.orest-2)
F['opp_bye']=(F.orest>=13)&(F.rest<13)
F['letdown']=F.prev_margin>=21
F['upset_win']=(F.prev_win==1)&(F.prev_p<0.4)
F['streak4']=F.streak>=4
F['look_div']=(F.next_div==1)&(F.next_opp_wpct>=0.6)&(F.div==0)
F['look_prime']=F.next_wd.isin(['Thursday','Monday'])|(F.next_time>='20:00')
F['tnf_fav']=F.weekday=='Thursday'
F['div_road']=(F.div==1)&(~F.home)
F['big_fav']=F.p>=0.8
F['opp_big_loss']=F.opp_prev_margin<=-21
F['opp_bad']=F.opp_wpct<=0.3
F['west_early_fav']=F.west_early
F['any_trap']=F[['short_rest','opp_bye','letdown','look_div','look_prime','west_early_fav','opp_big_loss']].any(axis=1)
F['trap2']=F[['short_rest','opp_bye','letdown','look_div','look_prime','west_early_fav','opp_big_loss']].sum(axis=1)>=2
F.to_parquet('fav.parquet')
def rep(m,lab):
    for name,sub in [('2010-17',m[(m.season<=2017)]),('2018-25',m[(m.season>=2018)&(m.season<=2025)]),('2026',m[m.season==2026])]:
        sub=sub[sub.done]
        if len(sub)==0: continue
        w=sub.win.mean(); e=sub.p.mean(); c=sub.cover.mean()
        print(f"  {name}: n={len(sub):4d} won {w:.1%} vs priced {e:.1%} ({100*(w-e):+.1f})  ATS cover {c:.1%}")
cols=['short_rest','opp_bye','letdown','upset_win','streak4','look_div','look_prime','tnf_fav','div_road','big_fav','opp_big_loss','opp_bad','west_early_fav','any_trap','trap2']
print('ALL favorites'); rep(F,'all')
for c in cols:
    print(c); rep(F[F[c]],c)
