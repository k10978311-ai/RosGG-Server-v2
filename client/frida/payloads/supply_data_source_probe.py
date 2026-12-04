# READ-ONLY: where the client's supplement table (legacyProperties.getSupplementData) comes from.
import sys, traceback
out = open(OUT, 'w')
def w(*a):
    out.write(' '.join(str(x) for x in a) + '\n')
try:
    su = sys.modules.get('common.supplement_utils') or sys.modules.get('supplement_utils')
    lp = su.legacyProperties
    w('legacyProperties', lp, getattr(lp, '__file__', None), type(lp))
    row = lp.getSupplementData(9782)
    w('row type', type(row), type(row).__module__)
    w('row attrs', [a for a in dir(row) if a.isupper()][:80])
    w('UI_IMG', repr(row.UI_IMG), 'UI_POSTER_IMG', repr(row.UI_POSTER_IMG), 'COVER_IMG', repr(getattr(row, 'COVER_IMG', None)))
    f = lp.getSupplementData
    co = getattr(f, 'func_code', None)
    w('getSupplementData', co and co.co_filename, co and co.co_names, getattr(f, '__module__', None))
    for k, m in sys.modules.items():
        if m is not None and ('properties' in k.lower()) and hasattr(m, '__file__'):
            w('mod', k, m.__file__)
except Exception:
    w('ERROR', traceback.format_exc())
out.close()
