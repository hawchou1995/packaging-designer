# -*- coding: utf-8 -*-
"""pages.py — 四个模块页（片材 / 仿形垫块 / 网格刀卡 / 瓦楞纸箱）· v1.0.1

版式：参数表格化（标签左、控件右、每行 2 个）· 选择项分段按钮（无下拉）· 楞型紧凑按钮组；
流程：**先生成**（出图到临时目录 + 预览）**再导出**（按「前缀_属性后缀」写到你选的目录）；
比例：默认「自动」（按图幅可用区选最大可容纳档），可切「手动 1:x」。
"""
import os
import shutil
import tempfile
import time
import traceback

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QFileDialog, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSplitter, QVBoxLayout, QWidget)
import shiboken6

import backend
import price_lib
from widgets import (BusyBar, Card, CompareTable, FileList, GroupTable, PreviewPane, RowGrid,
                     ScaleField, check_field, flute_field, has_assoc, num_field, open_path,
                     open_path_ex, seg_field, text_field)

TMP_ROOT = os.path.join(tempfile.gettempdir(), "PackagingDesigner")

def _clean_dir(raw):
    """把用户填/粘的输出目录清洗成可用绝对路径。

    处理：首尾空白、成对引号（粘路径常见）、环境变量、~、Windows 路径分隔符。
    """
    s = (raw or "").strip().strip('"').strip("'").strip()
    s = os.path.expandvars(os.path.expanduser(s))
    if not s:
        return ""
    return os.path.abspath(s)


def _writable(d):
    """目录是否可写（不存在则尝试建）。→ (ok, 原因)"""
    try:
        os.makedirs(d, exist_ok=True)
    except OSError as e:
        return False, f"无法创建目录：{e}"
    probe = os.path.join(d, ".pd_write_test.tmp")
    try:
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
    except OSError as e:
        return False, f"目录不可写：{e}"
    return True, ""




class GenWorker(QThread):
    done = Signal(object)
    fail = Signal(str)
    progress = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.stage = "正在生成…"

    def say(self, msg):
        self.stage = msg
        self.progress.emit(msg)

    def run(self):
        self.progress.emit(self.stage)
        try:
            self.done.emit(self.fn())
        except (Exception, SystemExit) as e:
            self.fail.emit(str(e) or e.__class__.__name__)


def flute_options():
    from flute_lib import FLUTES
    return [(c, f["t"]) for c, f in FLUTES.items()]


class BasePage(QWidget):
    title = ""
    subtitle = ""
    preview_name = None
    temp_key = "page"

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._worker = None
        self._gen_files = []
        self._gen_prefix = ""
        self._gen_sig = None
        self._export_files = []          # 上次导出成功的**目标目录文件**（「打开图纸」优先用）
        self._outdir = settings.outdir

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 10)
        root.setSpacing(8)

        head = QVBoxLayout()
        head.setSpacing(1)
        t = QLabel(self.title)
        t.setObjectName("PageTitle")
        s = QLabel(self.subtitle)
        s.setObjectName("PageSub")
        s.setWordWrap(True)
        head.addWidget(t)
        head.addWidget(s)
        root.addLayout(head)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        left = QScrollArea()
        left.setWidgetResizable(True)
        lw = QWidget()
        self.form = QVBoxLayout(lw)
        self.form.setContentsMargins(0, 0, 8, 0)
        self.form.setSpacing(8)
        left.setWidget(lw)
        self.form_scroll = left
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._ensure_left_focus_visible)
        left.setMinimumWidth(560)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(8)
        self.res_card = Card("计算摘要")
        self.table = GroupTable()
        self.cmp_table = CompareTable(["指标", "V1 长对长", "V2 长对宽"])
        self.cmp_table.setVisible(False)
        self.cmp_table.setMaximumHeight(230)
        self.res_card.add(self.cmp_table)
        self.res_card.add(self.table)
        rv.addWidget(self.res_card, 3)
        self.prev_card = Card("图纸预览")
        self.preview = PreviewPane()
        self.prev_card.add(self.preview)
        rv.addWidget(self.prev_card, 2)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 6)
        split.setSizes([620, 560])
        root.addWidget(split, 1)

        exp = Card("生成 / 导出")
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(5)
        self.out_edit = QLineEdit(settings.outdir)
        self.out_edit.setPlaceholderText(r"例：D:\Packaging\输出（可直接粘贴路径）")
        self.out_edit.textChanged.connect(self._on_outdir_changed)
        browse = QPushButton("浏览…")
        browse.setFixedWidth(64)
        browse.clicked.connect(self.on_browse)
        self.prefix_edit = QLineEdit(settings.prefix)
        self.prefix_edit.setPlaceholderText("例：XG盖板")
        self.prefix_edit.setFixedWidth(170)
        g.addWidget(self._lab("输出目录"), 0, 0)
        g.addWidget(self.out_edit, 0, 1)
        g.addWidget(browse, 0, 2)
        g.addWidget(self._lab("文件名前缀"), 0, 3)
        g.addWidget(self.prefix_edit, 0, 4)
        self.btn_gen = QPushButton("① 生成")
        self.btn_gen.setObjectName("Primary")
        self.btn_gen.setFixedWidth(120)
        self.btn_gen.clicked.connect(self.on_generate)
        self.btn_exp = QPushButton("② 导出")
        self.btn_exp.setFixedWidth(120)
        self.btn_exp.clicked.connect(self.on_export)
        self.btn_exp.setEnabled(False)
        g.addWidget(self.btn_gen, 1, 0)
        g.addWidget(self.btn_exp, 1, 1)
        self.f_full = seg_field("导出内容", [("full", "全部（含三维）"), ("draw", "只要图纸")],
                                "full", on_change=self._touched, label_w=64)
        g.addWidget(self.f_full, 2, 0)
        self.busy = BusyBar()
        g.addWidget(self.busy, 2, 1, 1, 4)
        self.file_list = FileList()
        self.file_list.setFixedHeight(66)
        g.addWidget(self.file_list, 3, 0, 1, 4)
        b3 = QPushButton("图框字段…")
        b3.setToolTip("填写图纸右下角图框：单位名称 / 设计 / 制图 / 校对 / 审核 / 工艺 / 标准化 / 批准 / 日期")
        b3.clicked.connect(self.on_frame_fields)
        b1 = QPushButton("打开图纸")
        b1.clicked.connect(self.on_open_main)
        b2 = QPushButton("打开目录")
        b2.clicked.connect(self.on_open_dir)
        side = QVBoxLayout()
        side.setSpacing(4)
        side.addWidget(b3)
        side.addWidget(b1)
        side.addWidget(b2)
        g.addLayout(side, 3, 4)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(2, 0)
        exp.body().addLayout(g)
        root.addWidget(exp, 0)

        self.build_form()
        self.refresh()
        self._sync_export_hint()

    def _on_outdir_changed(self, text):
        # R1：输入框改了就立即生效，「打开目录」与导出都读同一处
        self._outdir = _clean_dir(text)

    def cur_outdir(self):
        """当前输出目录（清洗后）——「打开目录」与导出共用的唯一来源。"""
        return _clean_dir(self.out_edit.text())

    # ---------------- 基础 ----------------
    @staticmethod
    def _lab(text):
        lab = QLabel(text)
        lab.setObjectName("FieldLabel")
        return lab

    def card(self, title):
        c = Card(title)
        self.form.addWidget(c)
        return c

    def scale_field(self, on_change=None):
        self.f_scale = ScaleField(on_change=on_change or self._touched)
        return self.f_scale

    def _touched(self, *_):
        self.refresh()
        self._sync_export_hint()

    def _ensure_left_focus_visible(self, _previous, current):
        area = self.form_scroll
        content = area.widget()
        app = QApplication.instance()
        if app is None or current is None or not self.isVisible():
            return
        if (content is None or not shiboken6.isValid(current)
                or not shiboken6.isValid(area) or not shiboken6.isValid(content)):
            return
        if not content.isAncestorOf(current):
            return
        QTimer.singleShot(
            0, lambda: self._scroll_left_focus_into_view(area, content, current))

    def _scroll_left_focus_into_view(self, area, content, current):
        app = QApplication.instance()
        if (app is None or not self.isVisible() or app.focusWidget() is not current
                or not shiboken6.isValid(area) or not shiboken6.isValid(content)
                or not shiboken6.isValid(current) or area.widget() is not content):
            return
        if content.isAncestorOf(current):
            area.ensureWidgetVisible(current, 8, 8)

    def build_form(self):
        raise NotImplementedError

    def refresh(self):
        raise NotImplementedError

    def sig(self):
        raise NotImplementedError

    def generate(self, outdir, prefix, worker=None):
        raise NotImplementedError

    def _pg(self, worker):
        """把后端阶段回调接到 worker 的 progress 信号。"""
        if worker is None:
            return None

        def f(msg):
            worker.say(msg)
        return f

    # ---------------- 导出流程 ----------------
    def _tmpdir(self):
        d = os.path.join(TMP_ROOT, self.temp_key)
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d, exist_ok=True)
        return d

    def on_browse(self):
        d = QFileDialog.getExistingDirectory(self, "选择输出目录",
                                             self.out_edit.text() or os.path.expanduser("~"))
        if d:
            self.out_edit.setText(d)

    def on_frame_fields(self):
        from dialogs import FrameDialog
        from PySide6.QtWidgets import QDialog
        d = FrameDialog(self.settings, self)
        if d.exec() == QDialog.DialogCode.Accepted:
            self._touched()                 # 图框字段变了 → 导出按钮按签名规则失效
            self.busy.ok("图框字段已保存：重新「① 生成」后写进图纸")

    def on_open_dir(self):
        """R1：永远打开**当前输入框里的目录**，不是建页时的旧值。"""
        d = self.cur_outdir()
        if not d:
            self.busy.err("请先在「输出目录」里填写或选择目录")
            return
        ok, why = _writable(d)
        if not ok:
            self.busy.err(f"{why}：{d}")
            return
        self._outdir = d
        ok, why = open_path_ex(d)
        if not ok:
            self.busy.err(why)
        elif why:
            self.busy.info(why)

    def on_open_main(self):
        # R2：导出之后「打开图纸」要开导出副本；没导出时才回到临时件
        files = self._export_files or self._gen_files
        if not files:
            self.busy.info("尚未生成文件")
            return
        pick = None
        for f in files:
            if f.endswith(".pdf") and (self.preview_name is None or self.preview_name in f):
                pick = f
                break
        if pick is None:
            pick = next((f for f in files if f.endswith(".pdf")), None) or files[0]
        # 本机实测 .pdf 可能没有默认程序 → 这时改开同名 PNG（能看见图），并说明原因
        note = ""
        if pick.endswith(".pdf") and not has_assoc(pick):
            same = os.path.splitext(pick)[0] + ".png"
            if os.path.exists(same) and has_assoc(same):
                note = ("本机 .pdf 没有默认打开程序 → 已打开同图 PNG 预览；"
                        "PDF 仍在原处，装个 PDF 阅读器即可打开")
                pick = same
        ok, why = open_path_ex(pick)
        if ok and (note or why):
            self.busy.info(note or why)  # 兜底成功也要说清为什么开的不是 PDF
        elif not ok:
            self.busy.err(why)

    def on_generate(self):
        if self._worker is not None and self._worker.isRunning():
            return
        self.btn_gen.setEnabled(False)
        self.btn_exp.setEnabled(False)
        self.btn_gen.setText("生成中…")
        self._t_gen = time.time()
        self.busy.busy("正在生成图纸与模型…（含三维建模；网格/纸箱首次约 10–30 秒）")
        tmp = self._tmpdir()
        sig = self.sig()
        prefix = "gen"
        self._worker = GenWorker(lambda: self.generate(tmp, prefix, self._worker), self)
        self._worker.done.connect(lambda r, s=sig, p=prefix: self._on_generated(r, s, p))
        self._worker.fail.connect(self.on_fail)
        self._worker.progress.connect(self._on_progress)
        self._worker.start()

    def _on_progress(self, msg):
        self.busy.busy(f"{msg}（已 {time.time() - getattr(self, '_t_gen', time.time()):.0f}s）")

    def _on_generated(self, result, sig, prefix):
        self.btn_gen.setEnabled(True)
        self.btn_gen.setText("① 生成")
        el = time.time() - getattr(self, "_t_gen", time.time())
        self._gen_files = list(result.files)
        self._export_files = []             # 新一批生成 → 旧的导出清单作废
        self._gen_prefix = prefix
        self._gen_sig = sig
        self.file_list.set_files(self._gen_files)
        self.busy.ok(f"生成完成（{el:.1f}s）：{len(self._gen_files)} 个文件在临时目录，"
                     f"点「② 导出」写入目标目录")
        if getattr(result, "rows", None):
            self._render_rows(result.rows)
        png = None
        for f in self._gen_files:
            if f.endswith(".png") and (self.preview_name is None or self.preview_name in f):
                png = f
                break
        if png is None:
            png = next((f for f in self._gen_files if f.endswith(".png")), None)
        self.preview.show_image(png)
        self._sync_export_hint()

    def _sync_export_hint(self):
        if self._gen_sig is None:
            self.btn_exp.setEnabled(False)
            return
        if self._gen_sig != self.sig():
            self.btn_exp.setEnabled(False)
            self.busy.info("参数已修改：请重新「① 生成」后再导出")
        else:
            self.btn_exp.setEnabled(True)

    def on_export(self):
        if not self._gen_files:
            self.busy.err("请先「① 生成」")
            return
        outdir = self.cur_outdir()          # R3：清洗引号/空格/~，转绝对路径
        if not outdir:
            self.busy.err("请先选择输出目录")
            return
        ok, why = _writable(outdir)
        if not ok:                          # R3：写前预检，一次说清原因
            self.busy.err(f"{why}（{outdir}）")
            return
        self._outdir = outdir
        if outdir != self.out_edit.text().strip():
            self.out_edit.setText(outdir)   # 把清洗后的规范路径回填，用户看得见生效了
        prefix = self.prefix_edit.text().strip()
        pre = (prefix + "_") if prefix else ""
        gpre = self._gen_prefix or ""
        done, errs = [], []
        for f in self._gen_files:
            base = os.path.basename(f)
            # 生成期前缀归一：gen-V1_xxx → 用户前缀-V1_xxx；gen_xxx → 用户前缀_xxx
            if gpre and base.startswith(gpre + "-"):
                tail = base[len(gpre) + 1:]
                ver, _, rest = tail.partition("_")
                base = f"{prefix}-{ver}_{rest}" if prefix else f"{ver}_{rest}"
            elif gpre and base.startswith(gpre + "_"):
                base = pre + base[len(gpre) + 1:]
            else:
                base = pre + base
            dst = os.path.join(outdir, base)
            try:
                shutil.copy2(f, dst)
                done.append(dst)
            except PermissionError:
                # 目标被占用（常见：PDF 正开着）→ 换个名字也要把文件交出去，别让用户少图
                stem, ext = os.path.splitext(base)
                alt = None
                for k in range(2, 10):
                    cand = os.path.join(outdir, f"{stem} ({k}){ext}")
                    try:
                        shutil.copy2(f, cand)
                        alt = cand
                        break
                    except PermissionError:
                        continue
                    except OSError as e:
                        errs.append(f"{base}: {e}")
                        break
                if alt:
                    done.append(alt)
                elif not any(e.startswith(base + ":") for e in errs):
                    errs.append(f"{base}: 目标文件被占用，已试到 “{stem} (9){ext}” 仍不可写")
            except OSError as e:
                errs.append(f"{base}: {e}")
        self._outdir = outdir
        # R2：记住导出副本清单，「打开图纸」此后开的就是它
        self._export_files = list(done)
        self.file_list.set_files(done)
        # R3：导出后复查每个文件真的落地且大小一致
        missing = [d for d in done
                   if not (os.path.isfile(d) and os.path.getsize(d) > 0)]
        if errs:
            self.busy.err(f"导出 {len(done)} 个，失败 {len(errs)} 个：{errs[0]}")
        elif missing:
            self.busy.err(f"有 {len(missing)} 个文件没有落地：{os.path.basename(missing[0])}")
        else:
            self.busy.ok(f"已导出 {len(done)} 个文件到 {outdir}")
        # 用户填过的目录 = 下次默认（不然「改了默认目录也不听」还会再犯）
        try:
            if self.settings.outdir != outdir:
                self.settings.outdir = outdir
                self.settings.save()
        except OSError:
            pass
        if self.settings.open_after:
            ok, why = open_path_ex(outdir)
            if not ok:
                self.busy.err(f"已导出 {len(done)} 个文件，但打不开目录：{why}")

    def on_fail(self, msg):
        self.btn_gen.setEnabled(True)
        self.btn_gen.setText("① 生成")
        self.btn_exp.setEnabled(False)
        self.busy.err(f"生成失败：{msg}")
        traceback.print_exc()

    def full(self):
        try:
            return self.f_full.seg.value() == "full"
        except AttributeError:
            return True

    def frame(self):
        return self.settings.frame()

    def _render_rows(self, rows):
        self.table.set_rows(rows)
        if not isinstance(self, GridPage):
            self.cmp_table.setVisible(False)


# ================================================================ 片材
class SheetPage(BasePage):
    title = "片材"
    subtitle = "输入长 / 宽 / 厚 → 第一角三视图 + 等轴测图 + 1:1 DXF 轮廓 + STEP/STL 数模 + 参数表（A3 图框）。"
    preview_name = "图纸-三视图+轴测图_A3"
    temp_key = "sheet"

    def build_form(self):
        c = self.card("尺寸")
        g = RowGrid(2)
        self.f_name = text_field("名称", "片材", on_change=self._touched)
        self.f_mat = text_field("材料", "", placeholder="EPE / EVA / 蜂窝纸板", on_change=self._touched)
        g.add(self.f_name)
        g.add(self.f_mat)
        self.f_L = num_field("长 L（mm）", 400.0, 1, 20000, 10, 1, on_change=self._touched)
        self.f_W = num_field("宽 W（mm）", 300.0, 1, 20000, 10, 1, on_change=self._touched)
        self.f_H = num_field("厚 T（mm）", 15.0, 0.5, 500, 1, 1, on_change=self._touched)
        g.add(self.f_L)
        g.add(self.f_W)
        g.add(self.f_H)
        c.add(g)
        c2 = self.card("图纸比例")
        g2 = RowGrid(1)
        g2.add(self.scale_field())
        c2.add(g2)
        hint = QLabel("自动 = 按图幅可用区选最大可容纳档（含放大档 2:1 / 5:1）；手动填的数画不下时只提示不阻断。")
        hint.setObjectName("FieldHint")
        hint.setWordWrap(True)
        c2.add(hint)
        self.form.addStretch(1)

    def _p(self):
        from sheet_core import Params
        return Params(L=self.f_L.widget.value(), W=self.f_W.widget.value(),
                      H=self.f_H.widget.value(), name=self.f_name.widget.text() or "片材",
                      material=self.f_mat.widget.text())

    def refresh(self):
        try:
            from sheet_core import report
            p = self._p()
            errs, rows = report(p)
            self.table.set_groups([("尺寸与用量", rows)])
            self.btn_gen.setEnabled(not errs)
            self.busy.info("；".join(errs) if errs else "参数就绪")
        except (Exception, SystemExit) as e:
            self.table.set_rows([("参数错误", str(e))])
            self.btn_gen.setEnabled(False)

    def sig(self):
        p = self._p()
        return (p.L, p.W, p.H, p.name, p.material, self.f_scale.value(), self.full())

    def generate(self, outdir, prefix, worker=None):
        p = self._p()
        return backend.run_sheet(p.L, p.W, p.H, outdir, prefix=prefix, name=p.name,
                                 material=p.material, frame=self.frame(),
                                 scale=self.f_scale.value(), progress=self._pg(worker),
                                 full=self.full())


# ================================================================ 仿形垫块
class BlockPage(BasePage):
    title = "仿形垫块"
    subtitle = "垫块外形 + 槽 + 间距；边距可均分或指定一侧（另一侧自动）→ 三视图 + 轴测图 + DXF + STEP/STL + 参数表。"
    preview_name = "图纸-三视图+轴测图_A3"
    temp_key = "block"

    def build_form(self):
        c = self.card("垫块与开槽")
        g = RowGrid(2)
        self.f_L = num_field("垫块长 L（mm）", 1000.0, 10, 20000, 10, 1, on_change=self._touched)
        self.f_W = num_field("垫块宽 W（mm）", 100.0, 5, 5000, 5, 1, on_change=self._touched)
        self.f_H = num_field("垫块高 H（mm）", 100.0, 5, 2000, 5, 1, on_change=self._touched)
        self.f_gap = num_field("槽间距（mm）", 40.0, 0, 2000, 5, 1, on_change=self._touched)
        self.f_sl = num_field("槽长（mm）", 50.0, 1, 20000, 5, 1, on_change=self._touched)
        self.f_sw = num_field("槽宽（mm）", 70.0, 1, 5000, 5, 1, on_change=self._touched)
        self.f_sh = num_field("槽深（mm）", 50.0, 1, 2000, 5, 1, on_change=self._touched)
        for r in (self.f_L, self.f_W, self.f_H, self.f_gap, self.f_sl, self.f_sw, self.f_sh):
            g.add(r)
        c.add(g)

        c2 = self.card("边距与开口")
        g2 = RowGrid(2)
        self.f_mm = seg_field("边距方式", [("even", "两端均分"), ("left", "指定左侧")],
                              "even", on_change=self._touched)
        self.f_ml = num_field("左端边距（mm）", 20.0, 0, 5000, 5, 1, on_change=self._touched,
                              hint="仅「指定左侧」时生效")
        self.f_side = seg_field("单边贯穿开口", [("front", "前侧"), ("back", "后侧")],
                                "front", on_change=self._touched)
        g2.add(self.f_mm)
        g2.add(self.f_ml)
        g2.add(self.f_side)
        c2.add(g2)
        c3 = self.card("标识")
        g3 = RowGrid(2)
        self.f_name = text_field("名称", "仿形块", on_change=self._touched)
        self.f_mat = text_field("材料", "", placeholder="EPE / EVA", on_change=self._touched)
        g3.add(self.f_name)
        g3.add(self.f_mat)
        c3.add(g3)
        c4 = self.card("图纸比例")
        g4 = RowGrid(1)
        g4.add(self.scale_field())
        c4.add(g4)
        self.form.addStretch(1)

    def _p(self):
        from block_core import Params
        mode = self.f_mm.seg.value()
        return Params(L=self.f_L.widget.value(), W=self.f_W.widget.value(),
                      H=self.f_H.widget.value(), sl=self.f_sl.widget.value(),
                      sw=self.f_sw.widget.value(), sh=self.f_sh.widget.value(),
                      gap=self.f_gap.widget.value(),
                      margin_left=(self.f_ml.widget.value() if mode == "left" else None),
                      open_side=self.f_side.seg.value(),
                      name=self.f_name.widget.text() or "仿形块",
                      material=self.f_mat.widget.text())

    def _touched(self, *_):
        self.f_ml.widget.setEnabled(self.f_mm.seg.value() == "left")
        super()._touched()

    def refresh(self):
        try:
            from block_core import report
            p = self._p()
            errs, rows, d = report(p)
            self.table.set_groups([("开槽与边距", rows)])
            self.btn_gen.setEnabled(not errs)
            self.busy.info("；".join(errs) if errs else "参数就绪")
        except (Exception, SystemExit) as e:
            self.table.set_rows([("参数错误", str(e))])
            self.btn_gen.setEnabled(False)

    def sig(self):
        p = self._p()
        return (p.L, p.W, p.H, p.sl, p.sw, p.sh, p.gap, p.margin_left, p.open_side,
                p.name, p.material, self.f_scale.value(), self.full())

    def generate(self, outdir, prefix, worker=None):
        p = self._p()
        return backend.run_block(p.L, p.W, p.H, p.sl, p.sw, p.sh, p.gap, outdir,
                                 prefix=prefix, margin_left=p.margin_left,
                                 open_side=p.open_side, name=p.name, material=p.material,
                                 frame=self.frame(), scale=self.f_scale.value(),
                                 progress=self._pg(worker), full=self.full())


# ================================================================ 网格刀卡
class GridPage(BasePage):
    title = "网格刀卡"
    subtitle = ("内衬外尺寸（= 容器内尺寸）+ 每格尺寸 + 纸板 → 自动对比 V1 长对长 / V2 长对宽"
                "（格数·层数·收容数·刀卡片数）→ 图纸 + 1:1 DXF + STEP/STL + 参数表 + 报价。")
    preview_name = "图纸-网格俯视+刀卡侧视+轴测图_A3"
    temp_key = "grid"

    def build_form(self):
        c = self.card("容器与格子")
        g = RowGrid(2)
        self.f_L = num_field("内衬外长（mm）", 580.0, 20, 20000, 10, 1, on_change=self._touched)
        self.f_W = num_field("内衬外宽（mm）", 380.0, 20, 20000, 10, 1, on_change=self._touched)
        self.f_H = num_field("内衬高（mm）", 380.0, 20, 20000, 10, 1, on_change=self._touched)
        self.f_pl = num_field("每格长（mm）", 65.0, 1, 5000, 1, 1, on_change=self._touched)
        self.f_pw = num_field("每格宽（mm）", 38.0, 1, 5000, 1, 1, on_change=self._touched)
        self.f_ph = num_field("每格高（mm）", 85.0, 1, 5000, 5, 1, on_change=self._touched)
        for r in (self.f_L, self.f_W, self.f_H):
            g.add(r)
        g.next_row()
        for r in (self.f_pl, self.f_pw, self.f_ph):
            g.add(r)
        c.add(g)

        c2 = self.card("纸板与隔板")
        g2 = RowGrid(2)
        self.f_t = num_field("刀卡厚（mm）", 5.0, 1, 20, 0.5, 1, on_change=self._touched)
        self.f_slot = num_field("开槽宽（mm）", 7.0, 1, 30, 0.5, 1, on_change=self._touched)
        self.f_sep = num_field("隔板厚（mm）", 5.0, 1, 30, 0.5, 1, on_change=self._touched)
        self.f_pads = seg_field("顶/底隔板", [("both", "底+顶"), ("bottom", "仅底"),
                                             ("top", "仅顶"), ("none", "无")], "both",
                                on_change=self._touched)
        g2.add(self.f_t)
        g2.add(self.f_slot)
        g2.add(self.f_sep)
        g2.add(self.f_pads)
        c2.add(g2)

        c3 = self.card("做法与报价")
        g3 = RowGrid(2)
        self.f_ver = seg_field("导出方案", [("1", "V1 长对长"), ("2", "V2 长对宽"), ("12", "两个都要")],
                               "12", on_change=self._touched, label_w=84)
        self.f_mat = flute_field("纸板材料", flute_options(), "BC", on_change=self._touched)
        self.f_allow = num_field("边料余量 A（mm）", 15.0, 0, 100, 1, 1, on_change=self._touched,
                                 hint="飞书口径：面积 =(长+A)(宽+A)×张数")
        self.f_labor = num_field("人工费/套（元）", 0.29, 0, 9999, 0.1, 2,
                                 on_change=self._touched)
        self.f_qty = num_field("套数（套）", 1.0, 1, 100000, 1, 0, on_change=self._touched)
        g3.add(self.f_ver, span=True)
        g3.add(self.f_mat, span=True)
        for r in (self.f_allow, self.f_labor, self.f_qty):
            g3.add(r)
        c3.add(g3)

        c5 = self.card("两端折边（缓冲 / 加工）")
        g5 = RowGrid(2)
        self.f_foldon = check_field("自动折边（边距 ≤ 阈值时触发）", True, on_change=self._touched)
        self.f_foldthr = num_field("触发阈值（mm）", 20.0, 0.0, 200.0, 1.0,
                                   on_change=self._touched, hint="边距 ≤ 此值即折边")
        self.f_foldlen = num_field("每端折边长（mm）", 30.0, 5.0, 120.0, 1.0,
                                   on_change=self._touched, hint="折弯线距卡端 = 此值")
        g5.add(self.f_foldon, span=True)
        g5.add(self.f_foldthr)
        g5.add(self.f_foldlen)
        c5.add(g5)
        c4 = self.card("图纸比例")
        g4 = RowGrid(1)
        g4.add(self.scale_field())
        c4.add(g4)
        self.form.addStretch(1)

    def _args(self):
        return dict(container=(self.f_L.widget.value(), self.f_W.widget.value(), self.f_H.widget.value()),
                    cell=(self.f_pl.widget.value(), self.f_pw.widget.value(), self.f_ph.widget.value()),
                    t=self.f_t.widget.value(), slot_w=self.f_slot.widget.value(),
                    sep_t=self.f_sep.widget.value(), pads=self.f_pads.seg.value(),
                    fold_on=self.f_foldon.widget.isChecked(),
                    fold_thr=self.f_foldthr.widget.value(),
                    fold_len=self.f_foldlen.widget.value())

    def _price(self):
        return dict(code=self.f_mat.flute.value(), allow=self.f_allow.widget.value(),
                    labor=self.f_labor.widget.value(), qty=self.f_qty.widget.value())

    def refresh(self):
        a = self._args()
        t = a["t"]
        ok_slot = a["slot_w"] >= t - 1e-9
        plans = {}
        for v in (1, 2):
            try:
                p, rows, d = backend.grid_plan(**a, version=v, price=self._price())
                plans[v] = (p, rows, d, None)
            except (Exception, SystemExit) as e:
                plans[v] = (None, None, None, str(e))
        # 横向对比表（V1 | V2 两列并排）
        d1, d2 = plans[1][2], plans[2][2]
        cmp = [("格数（长×短）",
                f"{d1['n_l']} × {d1['n_w']}" if d1 else "—",
                f"{d2['n_l']} × {d2['n_w']}" if d2 else "—"),
               ("层数", d1["layers"] if d1 else "—", d2["layers"] if d2 else "—"),
               ("收容数", d1["capacity"] if d1 else "—", d2["capacity"] if d2 else "—"),
               ("长刀卡（总）", d1["cards_long_total"] if d1 else "—",
                d2["cards_long_total"] if d2 else "—"),
               ("短刀卡（总）", d1["cards_short_total"] if d1 else "—",
                d2["cards_short_total"] if d2 else "—"),
               ("边距 长/短", f"{d1['margin_l']:g} / {d1['margin_w']:g}" if d1 else "—",
                f"{d2['margin_l']:g} / {d2['margin_w']:g}" if d2 else "—"),
               ("两端折边（长/短）",
                ("×".join(t for t, ok in (("有", d1["fold_l"]), ("无", not d1["fold_l"])) if ok and t == "有")
                 or "无") + " / " + ("有" if d1 and d1.get("fold_w") else "无") if d1 else "—",
                ("有" if d2 and d2.get("fold_l") else "无") + " / "
                + ("有" if d2 and d2.get("fold_w") else "无") if d2 else "—"),
               ("展开长 长/短（含折边）",
                f"{d1['blank_L']:g} / {d1['blank_W']:g}" if d1 else "—",
                f"{d2['blank_L']:g} / {d2['blank_W']:g}" if d2 else "—"),
               ("堆叠 ≤ 内高", f"{d1['H_stack']:g} ≤ {a['container'][2]:g}" if d1 else "—",
                f"{d2['H_stack']:g} ≤ {a['container'][2]:g}" if d2 else "—"),
               ("每套报价", f"¥ {d1['price']['per_set']:.2f}" if (d1 and d1.get("price")) else "—",
                f"¥ {d2['price']['per_set']:.2f}" if (d2 and d2.get("price")) else "—")]
        self.cmp_table.set_matrix(cmp)
        self.cmp_table.setVisible(True)
        groups = []
        main = plans[1][1] or plans[2][1]
        if main:
            vtxt = "V1 长对长" if plans[1][1] else "V2 长对宽"
            groups.append((f"{vtxt} · 明细", main))
        errs = [plans[1][3], plans[2][3]]
        groups.append(("校验", [("开槽宽 ≥ 刀卡厚",
                                 f"{a['slot_w']:g} ≥ {t:g} {'✓' if ok_slot else '✗ 会干涉'}")] +
                                ([("错误", e) for e in errs if e] or [("状态", "OK")])))
        self.table.set_groups(groups)
        self.btn_gen.setEnabled(ok_slot)
        self.busy.info("；".join(x for x in errs if x) if any(errs) else
                       ("参数就绪" if ok_slot else "开槽宽不足"))

    def sig(self):
        a = self._args()
        return (a["container"], a["cell"], a["t"], a["slot_w"], a["sep_t"], a["pads"],
                self.f_ver.seg.value(), self._price(), self.f_scale.value(), self.full())

    def generate(self, outdir, prefix, worker=None):
        a = self._args()
        ver = self.f_ver.seg.value()
        vers = [1, 2] if ver == "12" else [int(ver)]
        files, rows = [], []
        for k, v in enumerate(vers):
            pre = f"{prefix}-V{v}" if len(vers) > 1 else prefix
            _tag = f"方案 {k + 1}/{len(vers)} · " if len(vers) > 1 else ""
            r = backend.run_grid(a["container"], a["cell"], a["t"], outdir, prefix=pre,
                                 slot_w=a["slot_w"], sep_t=a["sep_t"], pads=a["pads"],
                                 version=v, frame=self.frame(), scale=self.f_scale.value(),
                                 price=self._price(),
                                 progress=(lambda m, t=_tag: worker.say(t + m)) if worker else None,
                                 full=self.full())
            files += r.files
            rows = r.rows
        if not files:
            raise ValueError("未选择任何导出方案")
        return backend.Result(files, rows)


# ================================================================ 瓦楞纸箱
BOX_META = {
    "0201": dict(label="0201 开槽箱（RSC）", parts=[("body", "纸板楞型")]),
    "0310": dict(label="0310 围框+两盖", parts=[("sleeve", "围框楞型"), ("cap_top", "上盖楞型"),
                                              ("cap_bottom", "下盖楞型")]),
    "0312": dict(label="0312 底箱+天盖", parts=[("base", "底箱楞型"), ("lid", "天盖楞型")]),
}
PARAM_DEFS = [("glue_w", "接舌宽"), ("flap_gain", "外摇盖加放"), ("flap_reduce", "内摇盖折减"),
              ("slot_w", "开槽宽"), ("gap", "盖/围框间隙"), ("cover_depth", "天盖罩深")]
PART_LABEL = {"sleeve": "围框", "base": "底箱", "cap_top": "上盖", "cap_bottom": "下盖",
              "body": "箱体", "lid": "天盖"}


class BoxPage(BasePage):
    title = "瓦楞纸箱"
    subtitle = ("选箱型与楞型 → 填外尺寸或内尺寸；自动给内 / 制造 / 外三口径 + 展开尺寸 + 面积数量 + "
                "报价（飞书口径，单价来自隔板表），工艺参数限标准区间。")
    preview_name = "图纸-展开图+轴测图_A3"
    temp_key = "box"

    def build_form(self):
        c = self.card("箱型与尺寸")
        g = RowGrid(2)
        self.f_box = seg_field("箱型", [(k, v["label"]) for k, v in BOX_META.items()],
                               "0201", on_change=self.on_box_changed)
        self.f_mode = seg_field("尺寸口径", [("outer", "外尺寸"), ("inner", "内尺寸")],
                                "outer", on_change=self._touched)
        self.f_L = num_field("长 L（mm）", 400.0, 10, 20000, 10, 1, on_change=self._touched)
        self.f_W = num_field("宽 W（mm）", 300.0, 10, 20000, 10, 1, on_change=self._touched)
        self.f_H = num_field("高 H（mm）", 200.0, 10, 20000, 10, 1, on_change=self._touched)
        g.add(self.f_box, span=True)
        g.add(self.f_mode, span=True)
        g.add(self.f_L)
        g.add(self.f_W)
        g.add(self.f_H)
        # 0310：盖高口径（现场常用「固定 100」；也可取围框高一半）—— v1.0.15
        self.f_cap_mode = seg_field("盖高口径", [("fixed", "固定高度"), ("half", "整体一半")],
                                    "fixed", on_change=self.on_cap_mode)
        self.f_cap_h = num_field("盖高（每盖 mm）", 100.0, 10, 2000, 10, 1,
                                 hint="现场常用 100", on_change=self._touched)
        g.add(self.f_cap_mode, span=True)
        g.add(self.f_cap_h)
        g.next_row()
        c.add(g)

        c2 = self.card("楞型 / 材料（单选按钮；单价来自飞书「隔板」表）")
        g2 = RowGrid(1)
        self.flute_rows = {}
        all_parts = []
        for bx in BOX_META.values():
            for key, label in bx["parts"]:
                if key not in [k for k, _ in all_parts]:
                    all_parts.append((key, label))
        for key, label in all_parts:
            r = flute_field(label, flute_options(), "BC", on_change=self.on_flute_changed)
            self.flute_rows[key] = r
            g2.add(r)
        c2.add(g2)
        self.f_link = check_field("上下盖同款同楞", True, on_change=self.on_flute_changed)
        c2.add(self.f_link)

        c3 = self.card("工艺参数（标准区间内可改）")
        g3 = RowGrid(2)
        self.p_rows = {}
        for key, label in PARAM_DEFS:
            # hint=" " 让这行有提示位：标准区间/「按围框楞型」等提示才显示得出来（v1.0.15 修）
            r = num_field(label, 45.0, 0, 200, 1, 1, hint=" ", on_change=self._touched)
            self.p_rows[key] = r
            g3.add(r)
        c3.add(g3)

        c4 = self.card("报价（飞书口径：面积×单价+人工费）")
        g4 = RowGrid(2)
        self.f_allow_mode = seg_field("边料余量 A", [("auto", "按楞型默认"), ("manual", "手动")],
                                      "auto", on_change=self.on_flute_changed)
        self.f_allow = num_field("A 值（mm）", 20.0, 0, 100, 1, 1, on_change=self._touched)
        self.f_labor = num_field("人工费/套（元）", 0.0, 0, 9999, 0.1, 2,
                                 on_change=self._touched)
        self.f_qty = num_field("套数（套）", 1.0, 1, 100000, 1, 0, on_change=self._touched)
        g4.add(self.f_allow_mode)
        g4.add(self.f_allow)
        g4.add(self.f_labor)
        g4.add(self.f_qty)
        c4.add(g4)

        c5 = self.card("图纸比例")
        g5 = RowGrid(1)
        g5.add(self.scale_field())
        c5.add(g5)
        self.form.addStretch(1)
        self.on_box_changed()

    # ---------------- 联动 ----------------
    def _box(self):
        return self.f_box.seg.value()

    def on_box_changed(self, *_):
        box = self._box()
        parts = [k for k, _ in BOX_META[box]["parts"]]
        for key, r in self.flute_rows.items():
            r.setVisible(key in parts)
        self.f_link.setVisible(box == "0310")
        self.f_cap_mode.setVisible(box == "0310")
        self.f_cap_h.setVisible(box == "0310" and self.f_cap_mode.seg.value() == "fixed")
        for key, r in self.p_rows.items():
            if key == "gap":
                r.setVisible(box in ("0310", "0312"))
            elif key == "cover_depth":
                r.setVisible(box == "0312")
            elif key in ("flap_gain", "flap_reduce", "slot_w"):
                r.setVisible(box in ("0201", "0312"))
            else:
                r.setVisible(True)
        self._sync_params()
        self.refresh()
        self._sync_export_hint()

    def on_cap_mode(self, *_):
        """盖高口径切换（v1.0.15）：固定高度时才显示盖高输入框。"""
        box = self._box()
        self.f_cap_h.setVisible(box == "0310" and self.f_cap_mode.seg.value() == "fixed")
        self._sync_params()
        self.refresh()
        self._sync_export_hint()

    def on_flute_changed(self, *_):
        self._sync_params()
        self.refresh()
        self._sync_export_hint()

    def _flutes(self):
        box = self._box()
        out = {}
        for key, _ in BOX_META[box]["parts"]:
            out[key] = self.flute_rows[key].flute.value()
        if box == "0310" and self.f_link.widget.isChecked():
            out["cap_bottom"] = out["cap_top"]
        return out

    def _owner_code(self, box, key):
        """该工艺参数按**哪个部件**的楞型取区间（v1.0.16：接舌/摇盖归围框或底箱）。"""
        owner = backend.param_owner(box, key)
        if not owner:
            owner = "cap_top" if box == "0310" else ("lid" if box == "0312" else "body")
        return owner, self._flutes().get(owner, "BC")

    def _sync_params(self):
        box = self._box()
        for key, row in self.p_rows.items():
            if key == "cover_depth":
                row.widget.setRange(10.0, max(20.0, self.f_H.widget.value()))
                row.set_hint("罩深 = 天盖墙高；建议 ≈ 0.45×H，且 ≤ 底箱制造高")
                continue
            owner, kc = self._owner_code(box, key)
            d = backend.flute_defaults(kc, box)
            r = backend.ranges_of(kc, box)
            if key not in d:
                continue
            lo, hi = (r.get(key) if isinstance(r.get(key), tuple) else (0.0, 10000.0))
            if key == "gap":
                lo, hi = (r.get("gap" if box == "0310" else "box_gap") or (1.0, 3.0))
            cur = row.widget.value()
            row.widget.setRange(lo, hi)
            if not (lo - 1e-9 <= cur <= hi + 1e-9):
                row.widget.setValue(d[key])
            tail = (f"（按{PART_LABEL.get(owner, owner)}楞型）"
                    if (backend.param_owner(box, key) and box != "0201") else "")
            src_txt = (r.get("src") if key == "gap"
                       else backend.ranges_of(kc).get("src", "GB/T 6543 + 行业实践"))
            row.set_hint(f"标准区间 {lo:g}–{hi:g} mm（{src_txt}）{tail}")
        if box == "0310":
            self._sync_cap_h()
        if self.f_allow_mode.seg.value() == "auto":
            _prim = "cap_top" if box == "0310" else ("lid" if box == "0312" else "body")
            self.f_allow.widget.setValue(
                price_lib.allow_default(self._flutes().get(_prim, "BC")))
            self.f_allow.widget.setEnabled(False)
        else:
            self.f_allow.widget.setEnabled(True)
        if box == "0310" and self.f_link.widget.isChecked():
            cb = self.flute_rows["cap_bottom"].flute
            cb.set_value(self.flute_rows["cap_top"].flute.value())
            cb.setEnabled(False)
        elif box == "0310":
            self.flute_rows["cap_bottom"].flute.setEnabled(True)

    def _sync_cap_h(self):
        """0310 盖高联动（v1.0.15）：上限 = 围框高/2（两盖端对端不相撞），口径切换时开关输入框。"""
        fl = self._flutes()
        tc = backend.FLUTES[fl.get("cap_top", "BC")]["t"]
        tcb = backend.FLUTES[fl.get("cap_bottom", fl.get("cap_top", "BC"))]["t"]
        h_in = self.f_H.widget.value()
        h_out = h_in + 2 * max(tc, tcb) if self.f_mode.seg.value() == "inner" else h_in
        hi = max(10.0, (h_out - tc - tcb) / 2.0)
        cur = self.f_cap_h.widget.value()
        # 不静默改用户填的盖高：越界时给提示，并由核心给出可行动的报错（v1.0.15）
        self.f_cap_h.widget.setRange(10.0, 2000.0)
        if cur > hi + 1e-9:
            self.f_cap_h.set_hint(f"⚠ {cur:g} > 上限 {hi:g}（围框高/2）：两盖会相撞 —— 改小盖高、"
                                  f"或整体高 ≥ {2 * cur + tc + tcb:g}、或选「整体一半」")
        else:
            self.f_cap_h.set_hint(f"现场常用 100；当前上限 {hi:g} = 围框高/2，两盖端对端不打架")
        self.f_cap_h.widget.setEnabled(self.f_cap_mode.seg.value() == "fixed")

    # ---------------- 计算 ----------------
    def _params(self):
        out = {}
        for key, row in self.p_rows.items():
            if row.isVisible():
                out[key] = row.widget.value()
        if self._box() == "0310":
            out["cap_h_mode"] = self.f_cap_mode.seg.value()
            if out["cap_h_mode"] == "fixed":
                out["cap_h"] = self.f_cap_h.widget.value()
        return out

    def _price(self):
        allow = {}
        if self.f_allow_mode.seg.value() == "manual":
            v = self.f_allow.widget.value()
            for k in ("body", "sleeve", "cap_top", "cap_bottom", "base", "lid"):
                allow[k] = v
        return dict(allow=allow or None, labor=self.f_labor.widget.value(),
                    qty=self.f_qty.widget.value())

    def _plan(self):
        return backend.box_plan(self._box(),
                                (self.f_L.widget.value(), self.f_W.widget.value(),
                                 self.f_H.widget.value()),
                                mode=self.f_mode.seg.value(), flutes=self._flutes(),
                                params=self._params(), price=self._price())

    def refresh(self):
        if self._box() == "0310":
            self._sync_cap_h()          # H/楞型变了，盖高上限提示要跟着变（v1.0.15）
        try:
            plan = self._plan()
        except (Exception, SystemExit) as e:
            self.table.set_rows([("参数错误", str(e))])
            self.btn_gen.setEnabled(False)
            self.busy.err(str(e))
            return
        p = plan["p"]
        box = self._box()
        dims = [("口径", "外尺寸输入" if self.f_mode.seg.value() == "outer" else "内尺寸输入")]
        dims += backend.box_dim_rows(box, p)
        price_rows = [r for r in plan["rows"] if r[0].startswith("—") or "·" in r[0]]
        price_keys = {r[0] for r in price_rows}
        core_rows = [r for r in plan["rows"] if r[0] not in price_keys]
        self.table.set_groups([("尺寸链", dims),
                               ("展开与工艺", core_rows),
                               ("报价（飞书口径）", price_rows)])
        self.btn_gen.setEnabled(True)
        self.busy.info("参数就绪")

    def sig(self):
        return (self._box(),
                (self.f_L.widget.value(), self.f_W.widget.value(), self.f_H.widget.value()),
                self.f_mode.seg.value(), self._flutes(), self._params(), self._price(),
                self.f_scale.value(), self.full())

    def generate(self, outdir, prefix, worker=None):
        plan = self._plan()
        return backend.box_export(self._box(), plan, outdir, prefix=prefix,
                                  frame=self.frame(), scale=self.f_scale.value(),
                                  progress=self._pg(worker), full=self.full())


# ================================================================ 托盘（v1.0.17 新增）
class PalletPage(BasePage):
    """托盘页：5 类材料 × 4 种结构 × 双向/四向进叉；按外尺寸出图，带国标/OEM 校核。"""
    title = "托盘"
    subtitle = ("按外尺寸（长×宽×总高含面板）+ 材料族 + 结构型式 + 进叉形式 → A3 图纸 + 1:1 DXF "
                "+ STEP/STL + 参数表；逐向校核横截面净宽/间距/墩宽/进叉高度。货叉全路径扫掠与梁缺口不在当前模型内。")
    preview_name = "图纸-托盘三视图+轴测图_A3"
    temp_key = "pallet"

    def build_form(self):
        import pallet_lib as pl

        self._size_pick_in_progress = False
        c0 = self.card("常用平面尺寸（点一下自动填长宽）")
        g0 = RowGrid(1)
        size_options = [(k, v["name"]) for k, v in pl.SIZES.items()]
        size_options.append(("custom", "自定义"))
        self.f_size = seg_field("尺寸快捷项", size_options, "1200x800",
                                on_change=self._size_pick, compact=True)
        g0.add(self.f_size)
        c0.add(g0)
        c = self.card("外形与结构")
        g = RowGrid(2)
        self.f_L = num_field("外长 L（mm）", 1200.0, 100, 20000, 10, 1,
                             on_change=self._flat_size_edited)
        self.f_W = num_field("外宽 W（mm）", 800.0, 100, 20000, 10, 1,
                             on_change=self._flat_size_edited)
        self.f_H = num_field("总高 H（含面板，mm）", 126.0, 40, 2000, 1, 1,
                             on_change=self._touched, hint="面板上表面到地面")
        self.f_fam = seg_field("材料族", [(c_, n) for c_, n in pl.families()], "plywood",
                               on_change=self._touched, label_w=64, compact=True)
        self.f_struct = seg_field("结构型式", [(c_, s["name"]) for c_, s in pl.STRUCTS.items()],
                                  "chuanzi", on_change=self._touched, label_w=64, compact=True)
        self.f_entry = seg_field("进叉形式", [(c_, e["name"]) for c_, e in pl.ENTRY.items()],
                                 "four", on_change=self._touched, label_w=64, compact=True)
        for r in (self.f_L, self.f_W, self.f_H):
            g.add(r)
        g.next_row()
        for r in (self.f_fam, self.f_struct, self.f_entry):
            g.add(r, span=True)
        c.add(g)

        c2 = self.card("面板与构件")
        g2 = RowGrid(2)
        self.f_deck = seg_field("顶铺板", [("boards", "板条"), ("solid", "满铺")], "boards",
                                on_change=self._touched)
        self.f_b = num_field("板条宽（mm）", 120.0, 20, 2000, 5, 1, on_change=self._touched)
        self.f_g = num_field("板条间距（mm）", 30.0, 0, 1000, 5, 1, on_change=self._touched)
        self.f_ttop = num_field("顶铺板厚（mm）", 15.0, 3, 100, 1, 1, on_change=self._touched,
                                hint="塑料填名义面板厚")
        self.f_tbot = num_field("底铺板厚（mm）", 0.0, 0, 100, 1, 1, on_change=self._touched,
                                hint="0 = 单面；九脚顶层仍含横向铺板")
        self.f_bw = num_field("墩/纵梁宽（mm）", 80.0, 20, 200, 5, 1, on_change=self._touched,
                              hint="华为表6 ≤160")
        self.f_cw = num_field("横撑宽（mm）", 80.0, 20, 200, 5, 1, on_change=self._touched)
        for r in (self.f_deck, self.f_b, self.f_g, self.f_ttop, self.f_tbot, self.f_bw, self.f_cw):
            g2.add(r)
        c2.add(g2)

        c3 = self.card("载重与合规")
        g3 = RowGrid(2)
        self.f_dyn = num_field("动载（kg）", 1000.0, 0, 20000, 10, 0, on_change=self._touched)
        self.f_static = num_field("静载（kg）", 4000.0, 0, 40000, 50, 0, on_change=self._touched)
        self.f_rack = num_field("货架载（kg）", 0.0, 0, 20000, 50, 0, on_change=self._touched,
                                hint="0 = 未使用")
        self.f_oem = seg_field("校核基准",
                               [(k, v["name"].split(" ")[0]) for k, v in pl.OEM.items()]
                               + [("none", "仅国标")],
                               "huawei", on_change=self._touched, label_w=64, compact=True)
        self.f_treat = seg_field("处理方式（实木）",
                                 [("HT", "HT 热处理"), ("MB", "MB 熏蒸"),
                                  ("DH", "DH 介电"), ("SF", "SF 硫酰氟")],
                                 "HT", on_change=self._touched, label_w=84, compact=True)
        self.f_ipcc = text_field("IPPC 处理机构编号", "", placeholder="如 3100（CN-3100-HT）",
                                 on_change=self._touched)
        self.f_name = text_field("名称", "托盘", on_change=self._touched)
        for r in (self.f_dyn, self.f_static, self.f_rack):
            g3.add(r)
        g3.next_row()
        for r in (self.f_oem, self.f_treat, self.f_ipcc, self.f_name):
            g3.add(r, span=True)
        c3.add(g3)

        c4 = self.card("图纸比例")
        g4 = RowGrid(1)
        g4.add(self.scale_field())
        c4.add(g4)
        self.form.addStretch(1)

    def _flat_size_edited(self):
        if self._size_pick_in_progress:
            return
        self.f_size.seg.set_value("custom")
        self._touched()

    def _size_pick(self, *_):
        import pallet_lib as pl

        key = self.f_size.seg.value()
        if key == "custom":
            self._touched()
            return
        s = pl.SIZES.get(key)
        if s:
            self._size_pick_in_progress = True
            try:
                self.f_L.widget.setValue(s["L"])
                self.f_W.widget.setValue(s["W"])
            finally:
                self._size_pick_in_progress = False
        self._touched()

    def _args(self):
        return dict(dims=(self.f_L.widget.value(), self.f_W.widget.value(),
                          self.f_H.widget.value()),
                    family=self.f_fam.seg.value(), struct=self.f_struct.seg.value(),
                    entry=self.f_entry.seg.value(), deck=self.f_deck.seg.value(),
                    b=self.f_b.widget.value(), g=self.f_g.widget.value(),
                    t_top=self.f_ttop.widget.value(), t_bot=self.f_tbot.widget.value(),
                    bearer_w=self.f_bw.widget.value(), cross_w=self.f_cw.widget.value(),
                    dyn=self.f_dyn.widget.value(), static=self.f_static.widget.value(),
                    rack=self.f_rack.widget.value(), treat_code=self.f_treat.seg.value(),
                    ipcc_no=self.f_ipcc.widget.text().strip(), oem=self.f_oem.seg.value(),
                    name=self.f_name.widget.text().strip() or "托盘")

    @staticmethod
    def _g(v):
        return "—" if v is None else f"{v:g}"

    def refresh(self):
        a = self._args()
        plastic = a["family"] == "plastic"
        self.f_deck.seg.setEnabled(not plastic)
        self.f_b.widget.setEnabled(not plastic)
        self.f_g.widget.setEnabled(not plastic)
        try:
            _p, rows, d, errs = backend.pallet_plan(**a)
        except (Exception, SystemExit) as e:
            self.table.set_rows([("参数错误", str(e))])
            self.btn_gen.setEnabled(False)
            self.busy.err(str(e))
            return
        actual = {"four": "四向进叉", "two": "双向进叉", "none": "无可用方向"}.get(
            d["entry_actual"], d["entry_actual"])
        entry_rows = [
            ("横截面指标推导进叉形式", f"{actual}（按净宽/间距判据；未校核货叉全路径扫掠/开口缺口）"),
            ("短边进叉（货叉沿长向）",
             f"净宽 {d['open_x']:g} · 间距 {self._g(d['gap_x_min'])} · {d['state_x']}"),
            ("长边进叉（货叉沿宽向）",
             f"净宽 {d['open_y']:g} · 间距 {self._g(d['gap_y_min'])} · {d['state_y']}"),
        ]
        self.table.set_groups([("尺寸与结构", rows),
                               ("进叉校核（逐向）", entry_rows),
                               ("校核提示", d["checks"] or [("状态", "全部满足（按当前判据）")])])
        self.btn_gen.setEnabled(not errs)
        self.busy.info("；".join(errs) if errs else
                       ("；".join(t for t, _ in d["checks"]) if d["checks"] else "参数就绪"))

    def sig(self):
        a = self._args()
        return (a["dims"], a["family"], a["struct"], a["entry"], a["deck"], a["b"], a["g"],
                a["t_top"], a["t_bot"], a["bearer_w"], a["cross_w"], a["dyn"], a["static"],
                a["rack"], a["treat_code"], a["ipcc_no"], a["oem"], a["name"],
                self.f_scale.value(), self.full())

    def generate(self, outdir, prefix, worker=None):
        a = self._args()
        return backend.run_pallet(outdir=outdir, prefix=prefix, frame=self.frame(),
                                  scale=self.f_scale.value(), progress=self._pg(worker),
                                  full=self.full(), **a)
