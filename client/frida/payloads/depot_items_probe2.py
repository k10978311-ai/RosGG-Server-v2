# READ-ONLY: owned battle-item skins vs the Items tab categories, and the client's ownership test.
import sys, traceback
out = open(OUT, 'w')
def w(*a):
    out.write(' '.join(str(x) for x in a) + '\n')
try:
    import BigWorld
    p = BigWorld.player()
    pre = sys.modules['dts_appearance_preload']
    cats = pre.getAvailableBattlegroundPropAppearanceIDs()
    pkg = p.dtsAppearancePackage
    owned = set(i for i, _ in pkg.iterItemList())
    for k in sorted(cats):
        ids = list(cats[k])
        mine = [i for i in ids if i in owned]
        w('cat', k, 'n', len(ids), 'owned', mine[:10], 'sample', ids[:6])
    au = None
    for kk, m in sys.modules.items():
        if m is not None and kk.endswith('dts_appearance_utils'):
            au = m
    w('utils has', [n for n in dir(au) if 'wn' in n or 'Own' in n or 'Have' in n or 'has' in n.lower()][:30])
except Exception:
    w('ERROR', traceback.format_exc())
out.close()
