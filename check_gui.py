# -*- coding: utf-8 -*-
"""GUI 端到端自检 v1.0.1（offscreen）：四页各跑「生成 → 导出」，验证线程、两段流程、命名与价格。"""
import importlib.util
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "ui"))

from PySide6.QtCore import QPoint, Qt                                  # noqa: E402
from PySide6.QtTest import QTest                                        # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication,
                               QComboBox, QLineEdit, QTabWidget, QWidget)  # noqa: E402

import theme                                          # noqa: E402

spec = importlib.util.spec_from_file_location("main_app", os.path.join(HERE, "app.py"))
main_app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main_app)

OUT = os.path.join(HERE, "_guitest")


def wait(app, page, timeout=900):
    t0 = time.time()
    while page._worker is not None and page._worker.isRunning():
        app.processEvents()
        time.sleep(0.05)
        if time.time() - t0 > timeout:
            raise TimeoutError("worker 超时")
    app.processEvents()
    page._sync_export_hint()


def run_case(app, page, outdir, prefix, tag, report):
    os.makedirs(outdir, exist_ok=True)
    page.out_edit.setText(outdir)
    page.prefix_edit.setText(prefix)
    page.on_generate()
    wait(app, page)
    n_gen = len(page._gen_files)
    page.on_export()
    app.processEvents()
    # 不变量（比“数量相等”更强）：每个生成件都要有一个**内容一致**的导出副本；
    # 目标被占用时允许落到「xxx (2).pdf」这类编号名上，但不能丢件。
    import hashlib

    def _h(p):
        with open(p, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()

    out_files = [os.path.join(outdir, f) for f in os.listdir(outdir)
                 if os.path.isfile(os.path.join(outdir, f))]
    out_hashes = {}
    for p in out_files:
        try:
            out_hashes.setdefault(_h(p), []).append(os.path.basename(p))
        except OSError:
            pass
    missing = [os.path.basename(g) for g in page._gen_files if _h(g) not in out_hashes]
    err = page.busy.status.text()
    ok = n_gen > 0 and not missing and "失败" not in err
    detail = err[:44] if ok else (f"缺件 {missing[:2]}" if missing else err[:44])
    report.append((tag, n_gen, len(out_files), detail, ok, len(missing)))
    return n_gen, len(out_files)


def focus_visibility_checks(app, window, checks):
    window.setMinimumSize(980, 620)
    window.resize(1000, 640)
    window.show()
    QTest.qWait(30)
    app.processEvents()
    focus_types = (QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit)
    page_ok = []
    for index, page in enumerate(window.pages):
        window.stack.setCurrentIndex(index)
        app.processEvents()
        area = page.form_scroll
        content = area.widget()
        bar = area.verticalScrollBar()
        bar.setValue(0)
        app.processEvents()
        candidates = [widget for widget in content.findChildren(QWidget)
                      if isinstance(widget, focus_types) and widget.isEnabled()
                      and widget.isVisible() and widget.focusPolicy() != Qt.NoFocus]
        if not candidates:
            checks.append(False)
            page_ok.append(False)
            print(f"焦点滚动 页{index + 1}: FAIL — 左侧未找到可聚焦输入控件")
            continue
        target = max(candidates,
                     key=lambda widget: widget.mapTo(content, QPoint(0, 0)).y()
                     + widget.height())
        target.setFocus(Qt.OtherFocusReason)
        QTest.qWait(30)
        app.processEvents()
        pos = target.mapTo(area.viewport(), QPoint(0, 0))
        viewport = area.viewport().rect()
        visible = (pos.x() >= 0 and pos.y() >= 0
                   and pos.x() + target.width() <= viewport.width()
                   and pos.y() + target.height() <= viewport.height())
        page_ok.append(visible)
        checks.append(visible)
        print(f"焦点滚动 页{index + 1}: {'PASS' if visible else 'FAIL'} "
              f"target={type(target).__name__} rect={pos.x()},{pos.y()} "
              f"viewport={viewport.width()}x{viewport.height()}")

    page = window.pages[-1]
    window.stack.setCurrentWidget(page)
    app.processEvents()
    bar = page.form_scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    app.processEvents()
    before = bar.value()
    page.table.setFocus(Qt.OtherFocusReason)
    QTest.qWait(30)
    app.processEvents()
    unchanged = bar.value() == before
    checks.append(unchanged)
    print(f"焦点滚动 右侧结果表不驱动左滚动: {'PASS' if unchanged else 'FAIL'} "
          f"before={before} after={bar.value()}")
    window.stack.setCurrentIndex(0)
    app.processEvents()
    return page_ok, unchanged


# -*- guard -*-
def _iso_guard(base_dir):
    """离线测试护栏：把 Settings 指到临时 INI，禁止写用户真实注册表设置。"""
    import os as _os
    from PySide6.QtCore import QSettings as _QS
    import settings as _st
    ini = _os.path.join(base_dir, "_settings.ini")

    def _init(self):
        self.q = _QS(ini, _QS.IniFormat)
        for k, v in _st.DEFAULTS.items():
            setattr(self, k, self.q.value(k, v))
        self.open_after = str(self.open_after).lower() in ("true", "1")

    _st.Settings.__init__ = _init


def main():
    _iso_guard(os.path.dirname(os.path.abspath(__file__)))   # 护栏：不碰用户真实设置
    app = QApplication([])
    app.setStyleSheet(theme.qss())
    w = main_app.MainWindow()
    os.makedirs(OUT, exist_ok=True)
    report = []
    control_checks = []

    focus_page_checks, focus_table_check = focus_visibility_checks(app, w, control_checks)
    # 1) 片材
    pg = w.pages[0]
    pg.f_L.widget.setValue(400); pg.f_W.widget.setValue(300); pg.f_H.widget.setValue(15)
    pg.f_mat.widget.setText("EPE")
    pg.refresh()
    run_case(app, pg, os.path.join(OUT, "sheet"), "立板", "片材", report)

    # 2) 仿形垫块（指定左侧边距 20）
    pg = w.pages[1]
    pg.f_L.widget.setValue(1000); pg.f_W.widget.setValue(100); pg.f_H.widget.setValue(100)
    pg.f_sl.widget.setValue(50); pg.f_sw.widget.setValue(70); pg.f_sh.widget.setValue(50)
    pg.f_gap.widget.setValue(40)
    pg.f_mm.seg.set_value("left"); pg._touched()
    pg.f_ml.widget.setValue(20); pg.refresh()
    print("block 左端边距可用:", pg.f_ml.widget.isEnabled())
    run_case(app, pg, os.path.join(OUT, "block"), "垫块", "仿形垫块", report)

    # 3) 网格刀卡（V1+V2；含报价）
    pg = w.pages[2]
    pg.f_L.widget.setValue(580); pg.f_W.widget.setValue(380); pg.f_H.widget.setValue(380)
    pg.f_pl.widget.setValue(65); pg.f_pw.widget.setValue(38); pg.f_ph.widget.setValue(85)
    pg.f_t.widget.setValue(5); pg.f_slot.widget.setValue(7); pg.f_sep.widget.setValue(5)
    pg.f_mat.flute.set_value("BC-K"); pg.refresh()
    pairs = [(pg.table.item(i, 0).text() if pg.table.item(i, 0) else "",
              pg.table.item(i, 1).text() if pg.table.item(i, 1) else "")
             for i in range(pg.table.rowCount())]
    print("grid 报价行:", [r for r in pairs if "每套" in r[0]][:2])
    print("grid 内衬高/每格高控件存在:", hasattr(pg, "f_H"), hasattr(pg, "f_ph"),
          "| 值:", pg.f_H.widget.value(), pg.f_ph.widget.value())
    pg.f_slot.widget.setValue(3); pg.refresh()
    blocked = not pg.btn_gen.isEnabled()
    pg.f_slot.widget.setValue(7); pg.refresh()
    print("grid 开槽宽<板厚 阻断:", blocked, "| 恢复后按钮:", pg.btn_gen.isEnabled())
    run_case(app, pg, os.path.join(OUT, "grid"), "网格", "网格刀卡 V1+V2", report)

    # 4) 纸箱：0201 / 0310(三楞) / 0312(内尺寸 + 手动比例)
    pg = w.pages[3]
    for box, tag in (("0201", "0201"), ("0310", "0310"), ("0312", "0312")):
        pg.f_box.seg.set_value(box); pg.on_box_changed()
        if box == "0310":
            # v1.0.15：①围框与两盖混搭楞型不得再报「接舌宽超出标准区间」
            #          ②盖高两口径（固定 100 / 整体一半）都要能算，太高时给可行动的报错
            pg.f_L.widget.setValue(400.0); pg.f_W.widget.setValue(300.0)
            pg.f_H.widget.setValue(400.0)                      # 围框高 393 → 两盖各 100 放得下
            pg.f_link.widget.setChecked(False); pg.on_flute_changed()
            pg.flute_rows["sleeve"].flute.set_value("BC")      # 围框双瓦（接舌 45–50）
            pg.flute_rows["cap_top"].flute.set_value("B")      # 上盖单瓦（接舌 35–40）→ 混搭
            pg.on_flute_changed()
            pg.flute_rows["cap_bottom"].flute.set_value("C")   # 下盖单瓦
            pg.refresh()
            print("  0310 混搭楞型(围框BC/上盖B/下盖C) + 固定盖高100:",
                  "可生成" if pg.btn_gen.isEnabled() else "被阻断: " + pg.busy.status.text()[:70],
                  "| 接舌宽", pg.p_rows["glue_w"].widget.value())
            pg.f_cap_mode.seg.set_value("half"); pg.on_cap_mode()
            print("  0310 盖高=整体一半:", "可生成" if pg.btn_gen.isEnabled() else "被阻断")
            pg.f_cap_mode.seg.set_value("fixed"); pg.on_cap_mode()
            pg.f_H.widget.setValue(200.0); pg._touched()       # 太矮 → 必须拦下并说明怎么改
            print("  0310 盖高超围框高时拦下:", not pg.btn_gen.isEnabled(),
                  "|", pg.busy.status.text()[:74])
            pg.f_H.widget.setValue(400.0); pg._touched()
        if box == "0312":
            # v1.0.16：底箱与天盖**混搭楞型**必须能算（接舌/摇盖归底箱 → 区间按底箱取）
            pg.f_mode.seg.set_value("outer"); pg._touched()
            pg.f_L.widget.setValue(1140.0); pg.f_W.widget.setValue(740.0); pg.f_H.widget.setValue(670.0)
            pg.flute_rows["base"].flute.set_value("BC"); pg.on_flute_changed()
            pg.flute_rows["lid"].flute.set_value("C"); pg.refresh()
            print("  0312 混搭楞型（底箱BC/天盖C）:",
                  "可生成" if pg.btn_gen.isEnabled() else "被阻断: " + pg.busy.status.text()[:70],
                  "| 接舌宽", pg.p_rows["glue_w"].widget.value(),
                  "| 区间下限", pg.p_rows["glue_w"].widget.minimum())
            pg.flute_rows["base"].flute.set_value("C"); pg.on_flute_changed()
            pg.flute_rows["lid"].flute.set_value("AAA"); pg.refresh()
            print("  0312 反向混搭（底箱C/天盖AAA）:",
                  "可生成" if pg.btn_gen.isEnabled() else "被阻断: " + pg.busy.status.text()[:70],
                  "| 接舌宽", pg.p_rows["glue_w"].widget.value())
            pg.flute_rows["base"].flute.set_value("BC"); pg.on_flute_changed()
            pg.flute_rows["lid"].flute.set_value("BC"); pg.refresh()
            pg.f_mode.seg.set_value("inner"); pg._touched()
            pg.f_L.widget.setValue(380); pg.f_W.widget.setValue(280); pg.f_H.widget.setValue(180)
            pg.f_scale.chk_auto.setChecked(False); pg.f_scale.sp.setValue(8.0)
            pg.refresh()
        print(f"{tag} 摘要行数:", pg.table.rowCount(), "| 生成按钮:", pg.btn_gen.isEnabled())
        if not pg.btn_gen.isEnabled():
            report.append((tag, 0, 0, "被阻断: " + pg.busy.status.text()[:40], False, 0))
            continue
        run_case(app, pg, os.path.join(OUT, tag), tag, tag, report)

    # 5) 托盘（v1.0.17 新增页）：五类材料 × 结构 × 进叉；含「四向不达标」的可行动拦阻
    pg = w.pages[4]
    print("\n=== 托盘页（v1.0.17）===")
    pg.f_size.seg.set_value("1200x800"); pg._size_pick()
    preset_size_ok = (pg.f_size.seg.value() == "1200x800"
                      and pg.f_L.widget.value() == 1200.0
                      and pg.f_W.widget.value() == 800.0)
    control_checks.append(preset_size_ok)
    print("托盘快捷规格 1200×800 填值:", preset_size_ok)
    pg.f_H.widget.setValue(137.5)
    pg.f_size.seg.set_value("1200x1000"); pg._size_pick()
    preset_keeps_height = (pg.f_L.widget.value() == 1200.0
                           and pg.f_W.widget.value() == 1000.0
                           and pg.f_H.widget.value() == 137.5)
    control_checks.append(preset_keeps_height)
    print("托盘平面预设不改 H:", preset_keeps_height)
    pg.f_L.widget.setValue(1234.5)
    pg.f_W.widget.setValue(987.5)
    custom_dims = (1234.5, 987.5, 137.5)
    custom_selected = (pg.f_size.seg.value() == "custom"
                       and pg._args()["dims"] == custom_dims)
    control_checks.append(custom_selected)
    print("托盘手改 L/W 切换自定义:", custom_selected)
    pg.f_fam.seg.set_value("solidwood")
    pg.f_struct.seg.set_value("jiujiao")
    pg.refresh()
    custom_persisted = pg.f_size.seg.value() == "custom" and pg._args()["dims"] == custom_dims
    control_checks.append(custom_persisted)
    print("托盘切材料/结构并刷新保留自定义尺寸:", custom_persisted)
    pg.f_size.seg.set_value("1200x800"); pg._size_pick()
    preset_keeps_manual_height = pg.f_H.widget.value() == 137.5
    control_checks.append(preset_keeps_manual_height)
    print("托盘恢复平面预设仍保留手动 H:", preset_keeps_manual_height)
    pg.f_H.widget.setValue(126.0)
    pg.f_fam.seg.set_value("plywood"); pg.f_struct.seg.set_value("chuanzi")
    pg.f_entry.seg.set_value("four"); pg.refresh()
    _rows = [(pg.table.item(i, 0).text() if pg.table.item(i, 0) else "",
              pg.table.item(i, 1).text() if pg.table.item(i, 1) else "")
             for i in range(pg.table.rowCount())]
    print("托盘 进叉校核行:", [r for r in _rows if "进叉" in r[0]][:3])
    print("托盘 生成按钮:", pg.btn_gen.isEnabled(), "|", pg.busy.status.text()[:60])
    pg.f_fam.seg.set_value("plastic"); pg.refresh()
    plastic_controls_disabled = (not pg.f_deck.seg.isEnabled()
                                 and not pg.f_b.widget.isEnabled()
                                 and not pg.f_g.widget.isEnabled())
    control_checks.append(plastic_controls_disabled)
    print("塑料一体件禁用木板参数:", plastic_controls_disabled)
    pg.f_fam.seg.set_value("plywood"); pg.f_struct.seg.set_value("jiujiao"); pg.refresh()
    ninefoot_gap_enabled = pg.f_g.widget.isEnabled()
    control_checks.append(ninefoot_gap_enabled)
    print("九脚横铺板间距可按目标编辑:", ninefoot_gap_enabled)
    pg.f_struct.seg.set_value("chuanzi"); pg.refresh()
    regular_gap_enabled = pg.f_g.widget.isEnabled()
    control_checks.append(regular_gap_enabled)
    print("连续纵梁板条间距可编辑:", regular_gap_enabled)

    # 实木 + 九脚：校验 IPPC 编号缺失会被提示
    pg.f_fam.seg.set_value("solidwood"); pg.f_struct.seg.set_value("jiujiao")
    pg.f_size.seg.set_value("1200x1000"); pg._size_pick()
    pg.f_H.widget.setValue(150.0); pg.refresh()
    pg.f_deck.seg.set_value("boards"); pg.f_tbot.widget.setValue(0.0); pg.refresh()
    def _pallet_table_text():
        return " ".join(
            (pg.table.item(i, 0).text() if pg.table.item(i, 0) else "") + " "
            + (pg.table.item(i, 1).text() if pg.table.item(i, 1) else "")
            for i in range(pg.table.rowCount()))
    _single_rows = _pallet_table_text()
    single_board_ready = (pg.btn_gen.isEnabled()
                          and "上部纵向承载条" in _single_rows
                          and "横向顶铺板" in _single_rows
                          and "8 条" in _single_rows
                          and "实际净间距 34.2857" in _single_rows)
    control_checks.append(single_board_ready)
    print("九脚单面含3条承载条+8条横板/实际间距且可生成:", single_board_ready)
    pg.f_tbot.widget.setValue(15.0); pg.refresh()
    _pallet_rows = _pallet_table_text()
    double_board_ready = (pg.btn_gen.isEnabled()
                          and "底部横向拉结板" in _pallet_rows
                          and "上部纵向承载条" in _pallet_rows
                          and "横向顶铺板" in _pallet_rows
                          and "8 条" in _pallet_rows)
    control_checks.append(double_board_ready)
    print("九脚双面含上下连接层/8条横板且可生成:", double_board_ready)
    print("实木无编号提示:",
          any("处理机构编号" in (pg.table.item(i, 0).text() or "")
              or "处理机构编号" in (pg.table.item(i, 1).text() or "")
              for i in range(pg.table.rowCount())))
    pg.f_ipcc.widget.setText("CN-3100"); pg.refresh()
    run_case(app, pg, os.path.join(OUT, "pallet"), "托盘", "托盘 实木九脚四向", report)

    # 结构×进叉的边界：田字 + 很宽的横撑 → 只一向可用时给出可行动提示
    pg.f_fam.seg.set_value("plywood"); pg.f_struct.seg.set_value("rizi")
    pg.f_entry.seg.set_value("four"); pg.f_size.seg.set_value("1200x800"); pg._size_pick()
    pg.f_H.widget.setValue(150.0); pg.f_cw.widget.setValue(300.0); pg.refresh()
    _txt = " ".join((pg.table.item(i, 0).text() or "") + (pg.table.item(i, 1).text() or "")
                    for i in range(pg.table.rowCount()))
    print("托盘 只一向达标时的提示:", "达标" in _txt, "|", pg.busy.status.text()[:70])
    pg.f_cw.widget.setValue(80.0); pg.refresh()

    # 6) 对话框冒烟（v1.0.14 新增）：设置/关于 + 图框字段这两处此前**零自动化覆盖**，
    #    所以「容器 QWidget 被循环变量顶掉 → 连坐 QFormLayout 被析构 → already deleted」
    #    从 v1.0.0 存活到 v1.0.13。以后构造不成功 / 返回错对象 / 保存不回写，这里直接红。
    print("\n=== 对话框冒烟（设置/关于 + 图框字段）===")
    import dialogs as dl

    dlg_checks = []

    def _ck(name, ok, detail=""):
        dlg_checks.append(bool(ok))
        print(f"  {'✓' if ok else '✗'} {name}" + (f"  {detail}" if detail else ""))
        return bool(ok)

    keep = (w.settings.outdir, w.settings.prefix, w.settings.dwg_no, w.settings.proofed)
    try:
        sd = dl.SettingsDialog(w.settings, w)
        _ck("SettingsDialog 构造", True)
    except Exception as e:                      # 历史故障：RuntimeError QFormLayout already deleted
        sd = None
        _ck("SettingsDialog 构造", False, f"{type(e).__name__}: {e}")
    if sd is not None:
        page = sd._settings_page
        _ck("设置页是 QWidget（不是被循环变量顶掉的行编辑框）",
            isinstance(page, QWidget) and not isinstance(page, QLineEdit), type(page).__name__)
        need = ("out", "prefix", "company", "author", "dwg_name", "dwg_no", "dwg_version",
                "dwg_material", "designed", "drawn", "proofed", "checked", "process",
                "standard", "approved", "date")
        have = [k for k in need if isinstance(getattr(sd, "e_" + k, None), QLineEdit)]
        _ck("设置页字段齐（16 项输入框，与 on_save 的 key 一致）",
            len(have) == len(need), f"{len(have)}/{len(need)}")
        tabs = sd.findChild(QTabWidget)
        ok_tab = False
        if tabs is not None and tabs.count() == 2:
            try:
                for i in (0, 1):
                    tabs.setCurrentIndex(i)
                    app.processEvents()
                ok_tab = True
            except Exception as e:
                ok_tab = False
                _ck("设置/关于 两个 tab 切换", False, f"{type(e).__name__}: {e}")
        else:
            _ck("设置/关于 两个 tab 存在", False, f"count={getattr(tabs, 'count', lambda: None)()}")
        _ck("设置/关于 两个 tab 切换", ok_tab)
        _ck("设置 tab 内容 = _settings_tab 的容器（不是被顶掉的行编辑框）",
            tabs is not None and tabs.count() == 2 and tabs.widget(0) is sd._settings_page,
            type(tabs.widget(0)).__name__ if (tabs is not None and tabs.count()) else "n/a")
        sd.e_out.setText(os.path.join(OUT, "outdir_smoke"))
        sd.e_prefix.setText("SMOKE")
        sd.e_dwg_no.setText("SMOKE-1")
        sd.on_save()
        _ck("保存写回设置（含图样栏字段）",
            w.settings.prefix == "SMOKE" and w.settings.dwg_no == "SMOKE-1",
            f"prefix={w.settings.prefix!r} dwg_no={w.settings.dwg_no!r}")
        sd.e_out.setText(keep[0])
        sd.e_prefix.setText(keep[1])
        sd.e_dwg_no.setText(keep[2])
        sd.on_save()                            # 收尾复原，别污染后续

    try:
        fd = dl.FrameDialog(w.settings)
        _ck("FrameDialog 构造 + 字段齐（14 项）",
            len(fd.edits) == 14 and all(k in fd.edits for k, _ in dl.FrameDialog.FIELDS))
        fd.edits["proofed"].setText("校对人")
        fd.on_save()
        _ck("FrameDialog 保存生效", w.settings.proofed == "校对人")
        fd.edits["proofed"].setText(keep[3])
        fd.on_save()
    except Exception as e:
        _ck("FrameDialog 构造/保存", False, f"{type(e).__name__}: {e}")

    bad_dlg = sum(1 for ok in dlg_checks if not ok)
    print(f"  对话框冒烟：{len(dlg_checks) - bad_dlg}/{len(dlg_checks)} 通过")

    print("\n=== GUI 端到端（生成 → 导出）===")
    bad_ui = sum(1 for ok in control_checks if not ok)
    print(f"  托盘参数适用性：{len(control_checks)-bad_ui}/{len(control_checks)} 通过")
    bad = bad_ui
    for tag, n_gen, n_out, msg, ok, _miss in report:
        bad += 0 if ok else 1
        print(f"  {'✓' if ok else '✗'} {tag:14s} 生成 {n_gen:3d} → 导出 {n_out:3d}  {msg}")
    # v1.0.17：GUI 链路上出的 DXF 也要过体检 —— 否则「界面点得动、DXF 是乱码」
    # 这种事又会像 v1.0.0~v1.0.16 那样一路发出去（门禁只看图纸与几何）。
    print("\n=== DXF 体检（GUI 产出目录）===")
    import dxf_check as _dc
    _files = []
    for _r in (OUT,):
        for _root, _dirs, _fns in os.walk(_r):
            _files += [os.path.join(_root, _f) for _f in _fns if _f.lower().endswith(".dxf")]
    _bad_dxf = []
    for _f in _files:
        _probs, _st = _dc.check_file(_f)
        if _probs:
            _bad_dxf.append((os.path.basename(_f), _probs[:2]))
    print(f"  文件 {len(_files)} 个 · 问题 {len(_bad_dxf)} 个")
    for _n, _p in _bad_dxf[:5]:
        print(f"    ✗ {_n}: {_p}")
    print("RESULT:", "PASS" if not bad and not bad_dlg and not _bad_dxf
          else f"FAIL {bad + bad_dlg + len(_bad_dxf)}")
    return 1 if (bad or bad_dlg or _bad_dxf) else 0


if __name__ == "__main__":
    sys.exit(main())
