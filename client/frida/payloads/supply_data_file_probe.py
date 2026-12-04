# READ-ONLY: where legacyProperties.getSupplementData reads its rows from.
import sys, traceback
out = open(OUT, 'w')
def w(*a):
    out.write(' '.join(str(x) for x in a) + '\n')
try:
    props = sys.modules['shared.lib.gametoolslib.properties']
    w('DataPath', repr(getattr(props, 'DataPath', None))[:300])
    w('RootSection', repr(getattr(props, 'RootSection', None))[:300])
    f = props.getSupplementData
    w('func', f, type(f))
    cl = getattr(f, 'func_closure', None) or ()
    for c in cl:
        v = c.cell_contents
        w(' cell', type(v).__name__, repr(v)[:200], getattr(v, '__file__', None), getattr(v, '__name__', None))
        for attr in ('data', 'namespace'):
            if hasattr(v, attr):
                dv = getattr(v, attr)
                w('   .%s' % attr, type(dv).__name__, (len(dv) if hasattr(dv, '__len__') else ''), getattr(dv, '__file__', None))
    for k in sorted(sys.modules):
        m = sys.modules[k]
        if m is not None and k.startswith('data_') or (m is not None and '.data_' in k):
            w('MOD', k, getattr(m, '__file__', None))
except Exception:
    w('ERROR', traceback.format_exc())
out.close()
