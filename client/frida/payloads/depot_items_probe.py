# READ-ONLY: what the Depot > Items tab has to show (battle-item skins, flying accessories, props).
import sys, traceback
out = open(OUT, 'w')
def w(*a):
    out.write(' '.join(str(x) for x in a) + '\n')
try:
    import BigWorld
    p = BigWorld.player()
    pre = None
    for k, m in sys.modules.items():
        if m is not None and k.endswith('dts_appearance_preload'):
            pre = m
    w('preload module', pre)
    for fn in ('getAvailableBattlegroundPropAppearanceIDs', 'getAvailableFlyingAccessoryIDs'):
        try:
            r = getattr(pre, fn)()
            w(fn, type(r).__name__, len(r), repr(list(r)[:12]))
        except Exception as e:
            w(fn, 'ERR', traceback.format_exc().splitlines()[-1])
    pkg = getattr(p, 'dtsAppearancePackage', None)
    w('dtsAppearancePackage', type(pkg).__name__, [a for a in dir(pkg) if not a.startswith('_')][:25])
    try:
        items = list(pkg.iterItemList()) if hasattr(pkg, 'iterItemList') else []
        w('appearance items', len(items), repr(items[:3])[:300])
    except Exception as e:
        w('iter err', e)
    rp = getattr(p, 'repertoryPackage', None)
    w('repertoryPackage', type(rp).__name__)
    try:
        w('repertory items', len(list(rp.iterItemList())))
    except Exception as e:
        w('repertory err', e)
    w('bgprop shown', getattr(p, 'dtsShowBattlegroundPropAppearanceList', None))
except Exception:
    w('ERROR', traceback.format_exc())
out.close()
