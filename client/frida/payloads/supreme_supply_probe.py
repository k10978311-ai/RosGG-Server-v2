# READ-ONLY: Supreme Supply (KIND 7) boxes as the client sees them: title, poster/cover image paths,
# sale dates and flags, plus what an open supply page has selected. Calls no server method.
import traceback

out = open(OUT, 'w')


def w(*a):
    out.write(' '.join(str(x) for x in a) + '\n')


try:
    import BigWorld
    import sys
    su = sys.modules.get("common.supplement_utils") or __import__("supplement_utils")
    p = BigWorld.player()
    import Globals
    _ui = getattr(Globals.uiMgr, 'UIMonthlySupplyPackage', None)
    avail = getattr(p, 'availSupplement', None) or getattr(_ui, 'availSupplement', None) or {}
    w('availSupplement count', len(avail))
    try:
        import legacyProperties as lp
        rows = dict(lp.iterSupplementData()) if hasattr(lp, 'iterSupplementData') else {}
    except Exception:
        rows = {}
        w('legacy err', traceback.format_exc().splitlines()[-1])
    w('legacy rows', len(rows))
    for sid in sorted(avail):
        info = avail[sid]
        if info.get('KIND') != 7:
            continue
        row = rows.get(sid) or {}
        def g(fn):
            try:
                return getattr(su, fn)(sid)
            except Exception as e:
                return 'ERR %s' % e
        w(sid, 'title=%r' % g('getSupplementDisplayTitle'), 'poster=%r' % g('getSupplementPosterImagePath'),
          'cover=%r' % g('getSupplementCoverImagePath'), 'img=%r' % g('getSupplementImagePath'),
          'thisweek=%s prev=%s sale=%s sort=%s' % (info.get('IS_THIS_WEEK'), info.get('IS_PREVIOUS_BOX'),
                                                   info.get('IS_IN_SALE'), info.get('SORT_KEY')),
          'row_keys=%s' % sorted(k for k in row if 'TIME' in str(k) or 'SEASON' in str(k) or 'NAME' in str(k)),
          'times=%s' % dict((k, row[k]) for k in row if 'TIME' in str(k)))
    for fn in ('getCurrentMonthSupplementID', 'getThisWeekSupplementID', 'getCurrentSeasonSupplementID'):
        if hasattr(su, fn):
            try:
                w(fn, getattr(su, fn)())
            except Exception as e:
                w(fn, 'ERR', e)
    import Globals
    for name in ('UIMonthlySupplyPackage', 'UIAdvanceSupplyPackage', 'UISupplyPackage'):
        ui = getattr(Globals.uiMgr, name, None)
        if ui is not None:
            w('UI', name, 'selected', getattr(ui, 'currentSelectedSupplementID', None),
              'previous', getattr(ui, 'previousBoxIDList', None))
    w('supplement_utils funcs', [n for n in dir(su) if 'Month' in n or 'Season' in n or 'ThisWeek' in n or 'Poster' in n])
except Exception:
    w('ERROR', traceback.format_exc())
out.close()
