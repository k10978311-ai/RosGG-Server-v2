# READ-ONLY: texture behind the Supreme page poster (box_adv/advanceBox/bg_sp) and the showcase
# (carousel) items of the selected box.
import sys, traceback
out = open(OUT, 'w')
def w(*a):
    out.write(' '.join(str(x) for x in a) + '\n')
try:
    import Globals
    ui = Globals.uiMgr.UIMonthlySupplyPackage
    node = ui.get_widget_by_path('dlg/box_select_panel/box_adv/advanceBox/bg_sp')
    r = node.getVirtualRenderer()
    w('renderer', type(r).__name__, [n for n in dir(r) if 'ex' in n.lower() or 'file' in n.lower() or 'sprite' in n.lower()][:30])
    for chain in (('getSprite', 'getTexture', 'getPath'), ('getTexture', 'getPath'), ('getSprite', 'getTexture', 'getDescription')):
        try:
            o = r
            for m in chain:
                o = getattr(o, m)()
            w('chain', chain, repr(o)[:200])
        except Exception as e:
            w('chain', chain, 'ERR', e)
    su = sys.modules.get('common.supplement_utils') or __import__('supplement_utils')
    sid = ui.currentSelectedSupplementID
    for fn in ('getSupplementCarouselParamList', 'getSupplementModelDisplayList'):
        try:
            w(fn, repr(getattr(su, fn)(sid))[:900])
        except Exception as e:
            w(fn, 'ERR', e)
except Exception:
    w('ERROR', traceback.format_exc())
out.close()
