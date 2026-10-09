# -*- coding: utf-8 -*-
"""backend.py — 四类设计管线统一后端（GUI / CLI 共用）。

片材：    run_sheet(L, W, H, outdir, ...)
仿形垫块：run_block(L, W, H, sl, sw, sh, gap, outdir, ...)
网格刀卡：run_grid(container, cell, t, outdir, ..., version=1|2)
瓦楞纸箱：box_plan(box, dims, mode, flutes, params)   → 即时计算（界面用，不落盘）
          box_export(box, plan, outdir, prefix, frame) → 出图（线程里跑）
          run_box(...)                                  → = plan + export
辅助：    flute_choices() / flute_defaults(code, box) / ranges_of(code, box) / box_dim_rows()
导出命名：全部文件 =「用户前缀_属性后缀」，落在用户选定目录。
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

_HERE = os.path.dirname(os.path.abspath(__file__))
_CORE = os.path.join(_HERE, "core")
for _p in (_HERE, _CORE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from flute_lib import FLUTES, ranges_for          # noqa: E402

try:
    from box0210_2d import _today
except Exception:                                     # pragma: no cover
    def _today():
        import datetime
        return datetime.date.today().strftime("%Y-%m-%d")


class Result:
    def __init__(self, files, rows, d=None):
        self.files = list(files)
        self.rows = list(rows)
        self.d = d or {}

    def __repr__(self):
        return f"Result({len(self.files)} files)"


def _pre(prefix):
    prefix = (prefix or "").strip()
    return (prefix + "_") if prefix else ""


def _save_pdf_png_svg(fig, outdir, name):
    out = []
    pdf = os.path.join(outdir, name + ".pdf")
    try:
        with PdfPages(pdf) as pp:
            pp.savefig(fig)
    except PermissionError:            # 目标 PDF 被占用 → 落 _新.pdf
        pdf = os.path.join(outdir, name + "_新.pdf")
        with PdfPages(pdf) as pp:
            pp.savefig(fig)
    out.append(pdf)
    for ext in ("png", "svg"):
        fp = os.path.join(outdir, f"{name}.{ext}")
        fig.savefig(fp, dpi=200)
        out.append(fp)
    plt.close(fig)
    return out


def _say(progress, msg):
    if progress:
        try:
            progress(msg)
        except Exception:
            pass


def _scale_row(fig):
    sc = getattr(fig, "_scale_used", None)
    if sc is None:
        return []
    from drawutil import scale_str
    auto = bool(getattr(fig, "_scale_auto", True))
    return [("比例", f"{scale_str(sc)}（{'自动' if auto else '手动'}）")]


def _md(outdir, name, lines):
    fp = os.path.join(outdir, name)
    with open(fp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return fp


def frame_meta(frame=None):
    """图框公共字段：单位名称 + 设计/制图/审核/批准（界面「设置」里维护，图框内锁定）。"""
    f = dict(frame or {})
    return dict(company=f.get("company") or "上海银轮热交换系统有限公司",
                author=f.get("author") or "包装周哥",
                designed=f.get("designed", ""), drawn=f.get("drawn", ""),
                proofed=f.get("proofed", ""), checked=f.get("checked", ""),
                process=f.get("process", ""), standard=f.get("standard", ""),
                approved=f.get("approved", ""), date=f.get("date", ""),
                dwg_name=f.get("dwg_name", ""), dwg_no=f.get("dwg_no", ""),
                dwg_version=f.get("dwg_version", ""), dwg_material=f.get("dwg_material", ""))


def _fmt3(v):
    return " × ".join(f"{x:g}" for x in v)


# ================================================================ 楞型
def flute_choices():
    """[(code, 显示名)] 供界面下拉。"""
    return [(c, f"{f['name']}（t={f['t']:g}）") for c, f in FLUTES.items()]


def ranges_of(code, box=None):
    return ranges_for(FLUTES[code]["t"], box)


def flute_defaults(code, box=None):
    """按楞型给可编辑参数默认值（区间下限/中值；与已交付样箱一致）。"""
    r = ranges_of(code, box)

    def lo(k, dflt):
        v = r.get(k)
        return v[0] if isinstance(v, tuple) else dflt

    def mid(k, dflt):
        v = r.get(k)
        return (v[0] + v[1]) / 2.0 if isinstance(v, tuple) else dflt

    out = dict(glue_w=lo("glue_w", 45.0), flap_gain=lo("flap_gain", 3.0),
               flap_reduce=lo("flap_reduce", 3.0), slot_w=mid("slot_w", 10.0))
    if box in ("0310", "0312"):
        out["gap"] = 2.0            # 盖内/围框外单边间隙（样箱口径 2.0；区间 1–3）
    return out


# ================================================================ 片材
def run_sheet(L, W, H, outdir, prefix="", name="片材", material="", frame=None, scale=None,
              progress=None, full=True):
    from sheet_core import Params, report
    from sheet_draw import build_sheet
    from sheet_make import write_dxf, export_step, write_stl, render_axo
    from box0210_3d import stl_check
    p = Params(L=L, W=W, H=H, name=name, material=material)
    errs, rows = report(p)
    if errs:
        raise ValueError("；".join(errs))
    os.makedirs(outdir, exist_ok=True)
    pre = _pre(prefix)
    files = [write_dxf(p, os.path.join(outdir, pre + "片材轮廓_1-1.dxf"))]
    _say(progress, "正在出图纸（三视图 + 轴测）…")
    fig = build_sheet(p, meta=frame_meta(frame), scale=scale)
    rows += _scale_row(fig)
    files += _save_pdf_png_svg(fig, outdir, pre + "图纸-三视图+轴测图_A3")
    if full:
        _say(progress, "正在出独立轴测图…")
        files += render_axo(p, os.path.join(outdir, pre + "轴测图"))
    if not full:
        return Result(files + [_md(outdir, pre + "参数表.md", [
            f"# {name} 参数表（只出图纸）", "",
            f"- 外形 {L:g} × {W:g} × {H:g} mm；单面面积 {p.area:.4f} m²；材料：{material or '—'}"])], rows)
    _say(progress, "正在建三维模型（STEP / STL）…")
    stp = os.path.join(outdir, pre + "三维模型.step")
    bb = export_step(p, stp)
    assert abs((bb[3] - bb[0]) - L) < 0.01 and abs((bb[4] - bb[1]) - W) < 0.01
    files.append(stp)
    stl = os.path.join(outdir, pre + "三维模型.stl")
    write_stl(p, stl)
    n, _bx = stl_check(stl)
    assert n == 12
    files.append(stl)
    files.append(_md(outdir, pre + "参数表.md", [
        f"# {name} 参数表", "",
        f"- 外形 {L:g} × {W:g} × {H:g} mm",
        f"- 单面面积 {p.area:.4f} m²；体积 {p.volume:.5f} L；对角线 {p.diag:.1f} mm",
        f"- 材料：{material or '—'}",
    ]))
    return Result(files, rows)


# ================================================================ 仿形垫块
def run_block(L, W, H, sl, sw, sh, gap, outdir, prefix="", margin_left=None,
              open_side="front", name="仿形块", material="", frame=None, scale=None,
              progress=None, full=True):
    from block_core import Params, report
    from block_model import items, write_dxf, export_step, write_stl, stl_check
    from block_draw import build_sheet, render_axo
    p = Params(L=L, W=W, H=H, sl=sl, sw=sw, sh=sh, gap=gap,
               margin_left=margin_left, open_side=open_side,
               name=name, material=material)
    errs, rows, d = report(p)
    if errs:
        raise ValueError("；".join(errs))
    os.makedirs(outdir, exist_ok=True)
    pre = _pre(prefix)
    files = [write_dxf(p, d, os.path.join(outdir, pre + "仿形块俯视_1-1.dxf"))]
    _say(progress, "正在出图纸（三视图 + 轴测）…")
    fig = build_sheet(p, d, meta=frame_meta(frame), scale=scale)
    rows += _scale_row(fig)
    files += _save_pdf_png_svg(fig, outdir, pre + "图纸-三视图+轴测图_A3")
    if full:
        _say(progress, "正在出独立轴测图…")
        files += render_axo(p, d, os.path.join(outdir, pre + "轴测图"))
    if not full:
        return Result(files + [_md(outdir, pre + "参数表.md", [
            f"# {name} 参数表（只出图纸）", "",
            f"- 垫块 {L:g} × {W:g} × {H:g}；开槽 {sl:g}×{sw:g}×{sh:g} × {d['n']}；间距 {gap:g}"])], rows, d)
    _say(progress, "正在建三维模型（STEP / STL）…")
    it = items(p, d)
    stp = os.path.join(outdir, pre + "三维模型.step")
    bb = export_step(stp, it)
    assert abs((bb[3] - bb[0]) - L) < 0.01 and abs((bb[5] - bb[2]) - H) < 0.01
    files.append(stp)
    stl = os.path.join(outdir, pre + "三维模型.stl")
    write_stl(stl, it)
    stl_check(stl)
    files.append(stl)
    slot_txt = ("全贯穿（槽宽 = 块宽）" if d["through"]
                else f"单边贯穿（{'前' if open_side != 'back' else '后'}侧开口，对侧墙厚 {d['side_wall']:g}）")
    files.append(_md(outdir, pre + "参数表.md", [
        f"# {name} 参数表", "",
        f"- 垫块 {L:g} × {W:g} × {H:g} mm",
        f"- 开槽 {sl:g} × {sw:g} × {sh:g} mm × {d['n']} 个；间距 {gap:g} mm",
        f"- 槽型：{slot_txt}",
        f"- 边距（{d['margin_mode']}）：左 {d['margin_l']:g} / 右 {d['margin_r']:g}（总量 {d['margin_total']:g}）",
        f"- 净体积 {d['v_net']:.1f} cm³（块体 {d['v_block']:.1f} cm³）",
        f"- 材料：{material or '—'}",
    ]))
    return Result(files, rows, d)


# ================================================================ 网格刀卡
def grid_plan(container, cell, t, slot_w=None, sep_t=None, pads="both",
              version=1, name="瓦楞刀卡网格", price=None,
              fold_on=True, fold_thr=20.0, fold_len=30.0):
    """即时计算：→ (Params, rows, d)。"""
    from grid_core import Params, report
    L, W, H = container
    pl, pw, ph = cell
    if slot_w is not None and slot_w < t - 1e-9:
        raise ValueError(f"开槽宽 {slot_w:g} mm < 刀卡厚 {t:g} mm：会装配干涉")
    slot_clear = max(0.0, (slot_w - t)) if slot_w else 0.0
    p = Params(L=L, W=W, H=H, pl=pl, pw=pw, ph=ph, t=t, version=version,
               input_mode="inner", pads=pads, slot_clear=slot_clear,
               sep_t=(sep_t or 0.0), fold_on=bool(fold_on),
               fold_thr=float(fold_thr), fold_len=float(fold_len), name=name)
    errs, rows, d = report(p)
    if errs:
        raise ValueError("；".join(errs))
    d["price"] = None
    if price:
        import price_lib
        prows, ptot = price_lib.quote_grid(dict(p=p, d=d), price.get("code", "BC"),
                                           price.get("code_seps"), price.get("allow", 15.0),
                                           price.get("labor", 0.0), price.get("qty", 1.0))
        d["price"] = ptot
        rows = rows + [("— 报价（飞书口径）", "")] + prows
    return p, rows, d


def run_grid(container, cell, t, outdir, prefix="", slot_w=None, sep_t=None,
             pads="both", version=1, name="瓦楞刀卡网格", frame=None, scale=None,
             price=None, progress=None, full=True,
             fold_on=True, fold_thr=20.0, fold_len=30.0):
    """container=(L,W,H) 容器内尺寸（= 内衬外尺寸）；cell=(l,w,h) 每格；t=刀卡厚。"""
    from grid_model import items, write_dxf, export_step, write_stl, stl_check
    from grid_draw import build_sheet, render_axo
    p, rows, d = grid_plan(container, cell, t, slot_w, sep_t, pads, version, name, price,
                           fold_on=fold_on, fold_thr=fold_thr, fold_len=fold_len)
    L, W, H = container
    t_used = p.t
    slot_w_eff = slot_w if slot_w else (t_used + p.slot_clear)
    os.makedirs(outdir, exist_ok=True)
    pre = _pre(prefix)
    files = [write_dxf(p, d, os.path.join(outdir, pre + "刀卡展开图_1-1.dxf"))]
    _say(progress, "正在出图纸（网格俯视 + 刀卡侧视）…")
    fig = build_sheet(p, d, meta=frame_meta(frame), scale=scale)
    rows += _scale_row(fig)
    files += _save_pdf_png_svg(fig, outdir, pre + "图纸-网格俯视+刀卡侧视+轴测图_A3")
    if full:
        _say(progress, "正在出独立轴测图…")
        files += render_axo(p, d, os.path.join(outdir, pre + "轴测图"))
    if not full:
        return Result(files + [_md(outdir, pre + "参数表.md", [
            f"# {name}（{'V1 长对长' if d['version'] == 1 else 'V2 长对宽'}）参数表（只出图纸）", "",
            f"- 容器内 {L:g}×{W:g}×{H:g}；格数 {d['n_l']}×{d['n_w']}；层数 {d['layers']}；收容 {d['capacity']}",
            f"- 长卡 {d['cards_long_total']} 张 / 短卡 {d['cards_short_total']} 张 / 隔板 {d['seps_total']} 张"])], rows, d)
    _say(progress, "正在建三维模型（STEP / STL）…")
    it = items(p, d)
    stp = os.path.join(outdir, pre + "三维模型-刀卡网格.step")
    bb = export_step(stp, it)
    assert abs((bb[3] - bb[0]) - L) < 0.02
    files.append(stp)
    stl = os.path.join(outdir, pre + "三维模型-刀卡网格.stl")
    write_stl(stl, it)
    stl_check(stl)
    files.append(stl)
    vtxt = "V1 长对长" if d["version"] == 1 else "V2 长对宽"
    files.append(_md(outdir, pre + "参数表.md", [
        f"# {name}（{vtxt}）参数表", "",
        f"- 容器内尺寸 {L:g} × {W:g} × {H:g} mm；每格 {d['cell_l']:g} × {d['cell_w']:g} × {d['cell_h']:g} mm",
        f"- 格数 长边 {d['n_l']} × 短边 {d['n_w']}；边距 {d['margin_l']:g} / {d['margin_w']:g}（≥6）",
        f"- 层数 {d['layers']}（每层一格格架）；收容数 {d['capacity']}",
        f"- 长刀卡 每层 {d['cards_long']} 张 × {d['layers']} 层 = {d['cards_long_total']} 张（{d['Lc']:g} × {d['cell_h']:g}）",
        f"- 短刀卡 每层 {d['cards_short']} 张 × {d['layers']} 层 = {d['cards_short_total']} 张（{d['Wc']:g} × {d['cell_h']:g}）",
        f"- 隔板 中间 {d['seps_mid']} + 底/顶 {d['seps_tb']} = {d['seps_total']} 张 {L:g} × {W:g} × {d['st']:g}",
        f"- 刀卡厚 {t_used:g}；开槽宽 {slot_w_eff:g}；堆叠高 {d['H_stack']:g} ≤ {H:g}（余量 {d['H_slack']:g}）",
        f"- 用纸（几何）：刀卡 {d['area_cards']:.4f} m² + 隔板 {d['area_seps']:.4f} m²",
    ] + (["", "## 报价（飞书口径：面积×单价+人工费）"] +
         [f"- {k}：{v}" for k, v in price_lib_rows(d)] if d.get("price") else [])))
    return Result(files, rows, d)


# ================================================================ 瓦楞纸箱
def _box_resolve(box, flutes):
    f = dict(flutes or {})
    if box == "0201":
        f.setdefault("body", "BC")
    elif box == "0310":
        ct = f.get("cap_top", "BC")
        f.setdefault("cap_top", ct)
        f.setdefault("cap_bottom", f.get("cap_bottom", ct))
        f.setdefault("sleeve", "BC")
    elif box == "0312":
        f.setdefault("base", "BC")
        f.setdefault("lid", "BC")
    else:
        raise ValueError(f"未知箱型 {box}")
    return f


def box_inner_size(box, dims, flutes, params):
    """外尺寸 → 内腔尺寸。"""
    L, W, H = dims
    gap = params.get("gap", 2.0)
    if box == "0201":
        t = FLUTES[flutes["body"]]["t"]
        return (L - 2 * t, W - 2 * t, H - 2 * t)
    if box == "0310":
        ts = FLUTES[flutes["sleeve"]]["t"]
        tc = max(FLUTES[flutes["cap"]]["t"], FLUTES[flutes.get("cap_bot", flutes["cap"])]["t"])
        return (L - 2 * tc - 2 * gap - 2 * ts, W - 2 * tc - 2 * gap - 2 * ts, H - 2 * tc)
    if box == "0312":
        tb = FLUTES[flutes["base"]]["t"]
        tl = FLUTES[flutes["lid"]]["t"]
        return (L - 2 * tl - 2 * gap - 2 * tb, W - 2 * tl - 2 * gap - 2 * tb, H - 2 * tb)
    raise ValueError(box)


def box_outer_size(box, inner, flutes, params):
    """内腔尺寸 → 外尺寸（组装外形）。"""
    Li, Wi, Hi = inner
    gap = params.get("gap", 2.0)
    if box == "0201":
        t = FLUTES[flutes["body"]]["t"]
        return (Li + 2 * t, Wi + 2 * t, Hi + 2 * t)
    if box == "0310":
        ts = FLUTES[flutes["sleeve"]]["t"]
        tc = max(FLUTES[flutes["cap"]]["t"], FLUTES[flutes.get("cap_bot", flutes["cap"])]["t"])
        return (Li + 2 * ts + 2 * gap + 2 * tc, Wi + 2 * ts + 2 * gap + 2 * tc, Hi + 2 * tc)
    if box == "0312":
        tb = FLUTES[flutes["base"]]["t"]
        tl = FLUTES[flutes["lid"]]["t"]
        return (Li + 2 * tb + 2 * gap + 2 * tl, Wi + 2 * tb + 2 * gap + 2 * tl, Hi + 2 * tb)
    raise ValueError(box)


def box_dim_rows(box, p):
    """内 / 制造 / 外 三口径（界面与参数表展示）。"""
    if box == "0201":
        outer, mfr = (p.L, p.W, p.H), (p.Lm, p.Wm, p.Hm)
        inner = (p.Li, p.Wi, p.Hi)
    elif box == "0310":
        outer, mfr = (p.L, p.W, p.H), (p.sleeve_Lm, p.sleeve_Wm, p.sleeve_H)
        inner = (p.sleeve_Lm - p.ts, p.sleeve_Wm - p.ts, p.sleeve_H)
    else:
        outer, mfr = (p.L, p.W, p.H), (p.base_Lm, p.base_Wm, p.base_Hm)
        inner = (p.base_Lm - p.tb, p.base_Wm - p.tb, p.H - 2 * p.tb)
    return [("外尺寸（组装）", _fmt3(outer)), ("制造尺寸", _fmt3(mfr)), ("内尺寸（内腔）", _fmt3(inner))]


# 核心模块 report() 的英文键 → 中文（摘要可读性）
KEY_ZH = {
    "outer L*W*H": "外尺寸 L×W×H",
    "inner": "内尺寸",
    "manufacturer": "制造尺寸",
    "board t": "纸板厚度 t",
    "outer flap depth": "外摇盖深",
    "inner flap depth": "内摇盖深",
    "slot width": "开槽宽",
    "glue lap": "接舌宽",
    "blank size": "展开尺寸",
    "blank area": "展开面积（几何）",
    "assembled outer": "组装外尺寸",
    "board t (sleeve/top/bot)": "板厚 围框/上盖/下盖",
    "cap outer / inner": "盖 外/内",
    "sleeve outer": "围框外尺寸",
    "sleeve mfr": "围框制造尺寸",
    "cover depth d": "罩深 d（每盖）",
    "wall blank (BLD)": "墙板宽 BLD",
    "cap centre panel": "盖顶板尺寸",
    "sleeve blank": "围框展开",
    "cap blank (x2)": "盖展开（×2）",
    "total area": "用纸合计",
    "lid outer / inner": "天盖 外/内",
    "base outer": "底箱外尺寸",
    "base mfr": "底箱制造尺寸",
    "cover depth": "罩深",
    "lid wall blank": "天盖墙板宽",
    "base flaps": "底摇盖 外/内",
    "base blank": "底箱展开",
    "lid blank": "天盖展开",
}
_CORE_DUP = {"outer L*W*H", "inner", "manufacturer", "assembled outer", "sleeve outer",
             "base outer", "lid outer / inner", "cap outer / inner"}


def _nums_of(v):
    import re
    return set(re.findall(r"\d+(?:\.\d+)?", str(v)))


def _zh_rows(rows, dim_rows=None, drop_dup=True):
    """核心 report 行 → 中文键，并去掉与「尺寸链」重复的行。

    根因：核心 report 的键已中文化后，旧的英文黑名单（_CORE_DUP）失效 → 内外/制造尺寸重复出现。
    改为**按语义+数值**判定：名字含 外/内/制造 且数值全都在尺寸链里出现过的行才丢弃。
    """
    dim_digits = set()
    if dim_rows:
        for _k, v in dim_rows:
            dim_digits |= _nums_of(v)
    out = []
    for k, v in rows:
        kk = KEY_ZH.get(k, k)
        if k in _CORE_DUP:
            continue
        if drop_dup and dim_digits and any(t in kk for t in ("外", "内", "制造")):
            d = _nums_of(v)
            if d and d <= dim_digits:
                continue
        out.append((kk, v))
    return out


def _flute_desc(box, flutes):
    """长描述（技术说明用）。"""
    if box == "0201":
        c = flutes["body"]
        return f"{FLUTES[c]['name']} t={FLUTES[c]['t']:g}"
    if box == "0310":
        cs = FLUTES[flutes["sleeve"]]
        ct = FLUTES[flutes.get("cap_top", "BC")]
        cb = FLUTES[flutes.get("cap_bottom", flutes.get("cap_top", "BC"))]
        if flutes.get("cap_bottom", ct) == flutes.get("cap_top", ct):
            return f"围框 {cs['name']} t={cs['t']:g}；盖（×2） {ct['name']} t={ct['t']:g}"
        return (f"围框 {cs['name']} t={cs['t']:g}；上盖 {ct['name']} t={ct['t']:g}；"
                f"下盖 {cb['name']} t={cb['t']:g}")
    cb_ = FLUTES[flutes["base"]]
    cl = FLUTES[flutes["lid"]]
    return f"底箱 {cb_['name']} t={cb_['t']:g}；天盖 {cl['name']} t={cl['t']:g}"


def _flute_short(box, flutes):
    """短描述（图框「材料」栏，≤32mm 宽；超长时图框自动折两行）。"""
    if box == "0201":
        c = flutes["body"]
        return f"{c} t={FLUTES[c]['t']:g}"
    if box == "0310":
        cs, ct = flutes["sleeve"], flutes.get("cap_top", "BC")
        cb = flutes.get("cap_bottom", ct)
        if cb == ct:
            return f"围框 {cs} t={FLUTES[cs]['t']:g} / 盖×2 {ct} t={FLUTES[ct]['t']:g}"
        return (f"围框 {cs} t={FLUTES[cs]['t']:g} / 上盖 {ct} t={FLUTES[ct]['t']:g} / "
                f"下盖 {cb} t={FLUTES[cb]['t']:g}")
    cb_, cl = flutes["base"], flutes["lid"]
    return f"底箱 {cb_} t={FLUTES[cb_]['t']:g} / 天盖 {cl} t={FLUTES[cl]['t']:g}"


# 工艺参数归属（v1.0.16）：每个参数只长在**某一个部件**上，默认值 / 标准区间 / 校验
# 一律按那个部件的楞型取 —— 混搭楞型时同一个值不可能同时落进两档区间。
#   接舌（粘舌）在围框（0310）或底箱（0312）上；摇盖加放/折减/开槽也都在底箱摇盖上；
#   两盖（0310）与天盖（0312）是角片 / 包角粘合结构，不参与这些区间 —— 所以
#   「底箱 BC + 天盖 C」这类混搭以前必然报错（拿两档区间同时卡一个值）。
PARAM_OWNER = {
    "0201": {"glue_w": "body", "flap_gain": "body", "flap_reduce": "body", "slot_w": "body"},
    "0310": {"glue_w": "sleeve"},
    "0312": {"glue_w": "base", "flap_gain": "base", "flap_reduce": "base", "slot_w": "base"},
}


def param_owner(box, key):
    """该工艺参数由哪个部件的楞型决定（无归属 → None）。"""
    return PARAM_OWNER.get(box, {}).get(key)


def _validate(box, flutes, params):
    for k, v in params.items():
        if v is None:
            continue
        owner = param_owner(box, k)
        if owner is None:
            continue
        code = flutes.get(owner)
        r = ranges_of(code, box)
        if not isinstance(r.get(k), tuple):
            continue
        lo, hi = r[k]
        if not (lo - 1e-9 <= float(v) <= hi + 1e-9):
            raise ValueError(f"{k} = {float(v):g} 超出标准区间 {lo:g}–{hi:g}"
                             f"（{FLUTES[code]['name']}）")
    key = "gap" if box == "0310" else ("box_gap" if box == "0312" else None)
    v = params.get("gap")
    if key and v is not None:
        r = ranges_of(flutes.get("sleeve" if box == "0310" else "base"), box)
        lo, hi = r.get(key, (1.0, 3.0))
        if not (lo - 1e-9 <= float(v) <= hi + 1e-9):
            raise ValueError(f"间隙 {float(v):g} mm 超出区间 {lo:g}–{hi:g}")


def box_plan(box, dims, mode="outer", flutes=None, params=None, name=None, price=None):
    """即时计算（界面每次改参数都调）：→ dict(p=, rows=, meta=, desc=, short=, L/W/H)。"""
    flutes = _box_resolve(box, flutes)
    params = dict(params or {})
    _validate(box, flutes, params)

    fl = dict(flutes)
    if box == "0310":
        fl["cap"] = flutes["cap_top"]
        fl["cap_bot"] = flutes["cap_bottom"]
    inner_in = tuple(dims) if mode == "inner" else None
    outer = box_outer_size(box, dims, fl, params) if mode == "inner" else tuple(float(v) for v in dims)
    L, W, H = (float(v) for v in outer)
    if min(L, W, H) <= 0:
        raise ValueError("尺寸须为正数")
    inner = box_inner_size(box, (L, W, H), fl, params)

    if box == "0201":
        from box0201_core import Params, report
        code = flutes["body"]
        t = FLUTES[code]["t"]
        d = flute_defaults(code, box)
        p = Params(L=L, W=W, H=H, t=t, glue_w=params.get("glue_w", d["glue_w"]),
                   flap_gain=params.get("flap_gain", d["flap_gain"]),
                   flap_reduce=params.get("flap_reduce", d["flap_reduce"]),
                   slot_w=params.get("slot_w", d["slot_w"]))
    elif box == "0310":
        from box0310_core import Params, report
        cs, ct, cb = flutes["sleeve"], flutes["cap_top"], flutes["cap_bottom"]
        d = flute_defaults(cs, box)          # 接舌/间隙按围框楞型（接舌只在围框上）
        p = Params(L=L, W=W, H=H, t=FLUTES[ct]["t"], t_sleeve=FLUTES[cs]["t"],
                   t_cap_bot=FLUTES[cb]["t"],
                   glue_w=params.get("glue_w", d["glue_w"]),
                   gap=params.get("gap", d["gap"]),
                   cap_h_mode=params.get("cap_h_mode", "half"),
                   cap_h=params.get("cap_h", 100.0),
                   cover_extra=params.get("cover_extra", 0.0))
    else:
        from box0312_core import Params, report
        cb_, cl = flutes["base"], flutes["lid"]
        d = flute_defaults(cb_, box)          # 接舌/摇盖长在底箱上 → 默认值按**底箱**楞型
        d_lid = flute_defaults(cl, box)       # 天盖粘舌（3D 包角表达）按其自身楞型
        cover_default = max(30.0, round(H * 0.45))
        p = Params(L=L, W=W, H=H, t=FLUTES[cl]["t"], t_base=FLUTES[cb_]["t"],
                   glue_w=params.get("glue_w", d["glue_w"]),
                   lid_glue_w=d_lid["glue_w"],
                   gap=params.get("gap", d["gap"]),
                   cover_depth=params.get("cover_depth", cover_default),
                   flap_gain=params.get("flap_gain", d["flap_gain"]),
                   flap_reduce=params.get("flap_reduce", d["flap_reduce"]),
                   slot_w=params.get("slot_w", d["slot_w"]))
        if not (10.0 <= p.cover_depth <= p.base_Hm + 1e-9):
            raise ValueError(f"罩深 {p.cover_depth:g} mm 须在 10 – {p.base_Hm:g} mm（底箱制造高）之间")

    errs, rows = report(p)
    if errs:
        raise ValueError("；".join(errs))
    quote = None
    if price:
        import price_lib
        plan_seed = dict(p=p, flutes=flutes)
        qrows, qtot = price_lib.quote_box(box, plan_seed, price.get("allow"),
                                          price.get("labor", 0.0), price.get("qty", 1.0))
        rows = rows + [("— 报价（飞书口径）", "")] + qrows
        quote = qtot
    rows = _zh_rows(rows, box_dim_rows(box, p))
    nm = name or {"0201": f"FEFCO 0201 开槽箱 {L:g}×{W:g}×{H:g}",
                  "0310": f"FEFCO 0310 围框+两盖 {L:g}×{W:g}×{H:g}",
                  "0312": f"FEFCO 0312 有底无盖+平顶罩盖 {L:g}×{W:g}×{H:g}"}[box]
    desc = _flute_desc(box, flutes)
    short = _flute_short(box, flutes)
    if box == "0201":
        extra = dict(mat=FLUTES[flutes["body"]]["name"],
                     dwgno=f"0201-{flutes['body']}-{L:g}x{W:g}x{H:g}")
    elif box == "0310":
        extra = dict(mat_sleeve=FLUTES[flutes["sleeve"]]["name"],
                     mat_cap=FLUTES[flutes["cap_top"]]["name"],
                     mat_cap_bot=FLUTES[flutes["cap_bottom"]]["name"],
                     dwgno=f"0310-{flutes['sleeve']}+{flutes['cap_top']}"
                           + ("" if flutes["cap_bottom"] == flutes["cap_top"]
                              else "/" + flutes["cap_bottom"]) + f"-{L:g}x{W:g}x{H:g}")
    else:
        extra = dict(mat_base=FLUTES[flutes["base"]]["name"],
                     mat_lid=FLUTES[flutes["lid"]]["name"],
                     dwgno=f"0312-{flutes['base']}+{flutes['lid']}-{L:g}x{W:g}x{H:g}")
    meta = dict(extra, name=nm, material=f"{short}（可折叠）",
                caption=f"{short} · 组装外尺寸 {L:g}×{W:g}×{H:g} · 单位 mm · {_today()} · 生成：ZCode 参数化管线")
    return dict(p=p, rows=rows, meta=meta, desc=desc, short=short, flutes=flutes,
                params=params, L=L, W=W, H=H, inner=inner, mode=mode, quote=quote,
                inner_in=inner_in, name=nm)


def box_export(box, plan, outdir, prefix="", frame=None, scale=None,
               progress=None, full=True):
    """出图（耗时；界面放到后台线程里跑）。"""
    from box0210_3d import build_items_from, render_view, export_solids, write_stl_file, stl_check
    p, rows = plan["p"], plan["rows"]
    meta = dict(plan["meta"], **frame_meta(frame))
    L, W, H = plan["L"], plan["W"], plan["H"]
    os.makedirs(outdir, exist_ok=True)
    pre = _pre(prefix)
    files = []
    _say(progress, "正在出图纸（展开图 + 轴测）…")
    if box == "0201":
        from box0201_core import panels, open_items
        from box0201_sheets import write_dxf, build_sheet
        ic = build_items_from(panels(p), False)
        io_ = open_items(build_items_from(panels(p), True), p)
        files.append(write_dxf(p, os.path.join(outdir, pre + "展开图_dieline_1-1.dxf")))
        fig = build_sheet(p, items_closed=ic, items_open=io_, meta=meta, scale=scale)
        rows += _scale_row(fig)
        files += _save_pdf_png_svg(fig, outdir, pre + "图纸-展开图+轴测图_A3")
        if not full:
            return Result(files + [_md(outdir, pre + "参数表.md（只出图纸）"
                                       if False else pre + "参数表.md",
                                       [f"# FEFCO 0201 参数表（只出图纸）", ""] +
                                       [f"- {k}：{v}" for k, v in box_dim_rows(box, p)])], rows)
        _say(progress, "正在建三维模型（STEP / STL）…")
        stp = os.path.join(outdir, pre + "三维模型-闭合.step")
        bb = export_solids(p, False, stp, items=ic)
        d3 = tuple(round(bb[i + 3] - bb[i], 3) for i in range(3))
        assert abs(d3[0] - L) < 0.02 and abs(d3[1] - W) < 0.02 and abs(d3[2] - H) < 0.02, f"bbox {d3}"
        files.append(stp)
        for fn, it_, lab in ((pre + "三维模型-闭合.stl", ic, "闭合"),
                             (pre + "三维模型-开盖.stl", io_, "开盖")):
            fp = os.path.join(outdir, fn)
            write_stl_file(p, False, fp, items=it_)
            stl_check(fp)
            files.append(fp)
            files += render_view(p, lab == "开盖", os.path.join(outdir, pre + f"轴测图-{lab}"),
                                 items=it_, title=f"{plan['name']} · {plan['desc']} · {lab}")
        files.append(_md(outdir, pre + "参数表.md", [
            "# FEFCO 0201 开槽箱 参数表", ""] +
            [f"- {k}：{v}" for k, v in box_dim_rows(box, p)] +
            [f"- 纸板：{plan['desc']}",
             f"- 展开（几何）：接舌 {p.glue_w:g} + 2×({p.Lm:g} + {p.Wm:g})；摇盖 外 {p.fo:g} / 内 {p.fi:g}；开槽宽 {p.slot_w:g}",
             f"- 报价（飞书口径）：面积 {plan['quote']['area']:.4f} m²；每套 ¥{plan['quote']['per_set']:.2f}"] if plan.get("quote") else
            [f"- 纸板：{plan['desc']}",
             f"- 展开：接舌 {p.glue_w:g} + 2×({p.Lm:g} + {p.Wm:g})；摇盖 外 {p.fo:g} / 内 {p.fi:g}；开槽宽 {p.slot_w:g}"]))
        return Result(files, rows)

    if box == "0310":
        from box0310_core import panels, explode_items
        from box0310_sheets import write_dxf, build_sheet
        ic = build_items_from(panels(p), False)
        io_ = explode_items(ic, p)          # 爆炸图：位移按尺寸链算（v1.0.16）
        files.append(write_dxf(p, os.path.join(outdir, pre + "展开图_dieline_1-1.dxf")))
        fig = build_sheet(p, items_closed=ic, items_open=io_, meta=meta, scale=scale)
        rows += _scale_row(fig)
        files += _save_pdf_png_svg(fig, outdir, pre + "图纸-展开图+轴测图_A3")
        if not full:
            return Result(files + [_md(outdir, pre + "参数表.md",
                                       [f"# FEFCO 0310 参数表（只出图纸）", ""] +
                                       [f"- {k}：{v}" for k, v in box_dim_rows(box, p)])], rows)
        _say(progress, "正在建三维模型（STEP / STL）…")
        stp = os.path.join(outdir, pre + "三维模型-组装.step")
        bb = export_solids(p, False, stp, items=ic)
        d3 = tuple(round(bb[i + 3] - bb[i], 3) for i in range(3))
        assert abs(d3[0] - L) < 0.05 and abs(d3[1] - W) < 0.05 and abs(d3[2] - H) < 0.05, f"bbox {d3}"
        files.append(stp)
        for fn, it_, lab in ((pre + "三维模型-组装.stl", ic, "组装"),
                             (pre + "三维模型-分解.stl", io_, "分解")):
            fp = os.path.join(outdir, fn)
            write_stl_file(p, False, fp, items=it_)
            stl_check(fp)
            files.append(fp)
            files += render_view(p, lab == "分解", os.path.join(outdir, pre + f"轴测图-{lab}"),
                                 items=it_,
                                 title=f"{plan['name']} · {plan['desc']} · "
                                       + ("组装状态" if lab == "组装"
                                          else "爆炸图（上盖 / 围框 / 下盖分离）"))
        files.append(_md(outdir, pre + "参数表.md", [
            "# FEFCO 0310 围框+两盖 参数表", ""] +
            [f"- {k}：{v}" for k, v in box_dim_rows(box, p)] +
            [f"- 材料：{plan['desc']}",
             f"- 围框制造 {p.sleeve_Lm:g}×{p.sleeve_Wm:g}，高 {p.sleeve_H:g}（= 外高 − t上盖 − t下盖）",
             f"- 上盖中心 {p.cap_Lm:g}×{p.cap_Wm:g}，墙深 {p.wall_blank:g}；下盖中心 {p.cap_Lm_bot:g}×{p.cap_Wm_bot:g}，墙深 {p.wall_blank_bot:g}；罩深 {p.d_cover:g}",
             f"- 盖内腔 {p.L-2*p.tcmax:g}×{p.W-2*p.tcmax:g}（按较厚盖板）；围框外 = 盖内 − 2×{p.gap:g}；两盖腰线对接"]
            + ([f"- 报价（飞书口径）：面积 {plan['quote']['area']:.4f} m²；每套 ¥{plan['quote']['per_set']:.2f}"]
               if plan.get("quote") else [])))
        return Result(files, rows)

    from box0312_core import panels, explode_items
    from box0312_sheets import write_dxf, build_sheet
    ic = build_items_from(panels(p), False)
    io_ = explode_items(ic, p)             # 爆炸图：位移按尺寸链算（v1.0.16）
    files.append(write_dxf(p, os.path.join(outdir, pre + "展开图_dieline_1-1.dxf")))
    fig = build_sheet(p, items_closed=ic, items_open=io_, meta=meta, scale=scale)
    rows += _scale_row(fig)
    files += _save_pdf_png_svg(fig, outdir, pre + "图纸-展开图+轴测图_A3")
    if not full:
        return Result(files + [_md(outdir, pre + "参数表.md",
                                   [f"# FEFCO 0312 参数表（只出图纸）", ""] +
                                   [f"- {k}：{v}" for k, v in box_dim_rows(box, p)])], rows)
    _say(progress, "正在建三维模型（STEP / STL）…")
    stp = os.path.join(outdir, pre + "三维模型-组装.step")
    bb = export_solids(p, False, stp, items=ic)
    d3 = tuple(round(bb[i + 3] - bb[i], 3) for i in range(3))
    assert abs(d3[0] - L) < 0.05 and abs(d3[1] - W) < 0.05 and abs(d3[2] - H) < 0.05, f"bbox {d3}"
    files.append(stp)
    for fn, it_, lab in ((pre + "三维模型-组装.stl", ic, "组装"),
                         (pre + "三维模型-开盖.stl", io_, "开盖")):
        fp = os.path.join(outdir, fn)
        write_stl_file(p, False, fp, items=it_)
        stl_check(fp)
        files.append(fp)
        files += render_view(p, lab == "开盖", os.path.join(outdir, pre + f"轴测图-{lab}"),
                             items=it_,
                             title=f"{plan['name']} · {plan['desc']} · "
                                   + ("组装状态" if lab == "组装" else "爆炸图（天盖提起）"))
    files.append(_md(outdir, pre + "参数表.md", [
        "# FEFCO 0312 有底无盖+平顶罩盖 参数表", ""] +
        [f"- {k}：{v}" for k, v in box_dim_rows(box, p)] +
        [f"- 材料：{plan['desc']}",
         f"- 底箱制造 {p.base_Lm:g}×{p.base_Wm:g}×{p.base_Hm:g}；摇盖 外 {p.base_fo:g}/内 {p.base_fi:g}；开槽 {p.slot_w:g}",
         f"- 天盖内腔 {p.L-2*p.tl:g}×{p.W-2*p.tl:g}；罩深 {p.cover_depth:g}；盖墙深 {p.lid_wall_blank:g}"]
        + ([f"- 报价（飞书口径）：面积 {plan['quote']['area']:.4f} m²；每套 ¥{plan['quote']['per_set']:.2f}"]
           if plan.get("quote") else [])))
    return Result(files, rows)


def run_box(box, dims, outdir, mode="outer", flutes=None, params=None,
            prefix="", name=None, frame=None, scale=None, price=None,
            progress=None, full=True):
    """box: '0201' | '0310' | '0312'；dims=(L,W,H) 外尺寸(mode='outer')或内腔(mode='inner')。"""
    plan = box_plan(box, dims, mode=mode, flutes=flutes, params=params, name=name, price=price)
    return box_export(box, plan, outdir, prefix=prefix, frame=frame, scale=scale,
                      progress=progress, full=full)


def price_lib_rows(d):
    """网格报价行 → 参数表行。"""
    q = d.get("price")
    if not q:
        return []
    return [("面积", f"{q['area']:.4f} m²"), ("纸材合计", f"¥ {q['paper']:.2f}"),
            ("人工费", f"¥ {q['labor']:.2f}"), ("每套", f"¥ {q['per_set']:.2f}")]


# ================================================================ CLI 冒烟
if __name__ == "__main__":
    import time
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "_smoke")   # 相对本文件：换目录不再失效
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    r = run_sheet(400, 300, 15, os.path.join(out, "sheet"), prefix="SMOKE", name="片材", material="EPE")
    print("sheet ", len(r.files), f"{time.time()-t0:.1f}s")
    t0 = time.time()
    r = run_block(1000, 100, 100, 50, 70, 50, 40, os.path.join(out, "block"), prefix="SMOKE")
    print("block ", len(r.files), f"{time.time()-t0:.1f}s")
    t0 = time.time()
    r = run_grid((580, 380, 380), (65, 38, 85), 5.0, os.path.join(out, "grid_v1"),
                 prefix="SMOKE", slot_w=7.0, version=1)
    print("grid1 ", len(r.files), f"{time.time()-t0:.1f}s", r.rows[4])
    r = run_grid((580, 380, 380), (65, 38, 85), 5.0, os.path.join(out, "grid_v2"),
                 prefix="SMOKE", slot_w=7.0, version=2)
    print("grid2 ", len(r.files), r.rows[4])
    for bx, fl in (("0201", dict(body="BC")),
                   ("0310", dict(sleeve="ABC", cap_top="BC-HS", cap_bottom="BC")),
                   ("0312", dict(base="BC", lid="BC"))):
        t0 = time.time()
        r = run_box(bx, (400, 300, 200), os.path.join(out, bx), prefix="SMOKE", flutes=fl)
        print(bx, len(r.files), f"{time.time()-t0:.1f}s", r.rows[1][1] if len(r.rows) > 1 else "")
    # 即时计算接口（界面用）
    pl = box_plan("0310", (400, 300, 200), mode="outer",
                  flutes=dict(sleeve="ABC", cap_top="ABC", cap_bottom="BC-HS"))
    print("plan 0310 rows:", pl["rows"][1])
    print("plan 0310 dims:", box_dim_rows("0310", pl["p"]))


# ================================================================ 托盘（v1.0.17）
def pallet_choices():
    """界面用下拉选项（材料族 / 结构 / 进叉 / 常用尺寸 / 处理方式 / 校核基准）。"""
    import pallet_lib as pl
    return dict(families=pl.families(), structs=pl.structs(), entries=pl.entries(),
                sizes=pl.sizes(),
                treats=[("HT", "HT 热处理（芯温 ≥56 ℃ 且 ≥30 min）"),
                        ("MB", "MB 溴甲烷熏蒸"), ("DH", "DH 介电加热"),
                        ("SF", "SF 硫酰氟")],
                oems=[(k, v["name"]) for k, v in pl.OEM.items()] + [("none", "不指定（只按国标）")])


def pallet_plan(dims, family="plywood", struct="chuanzi", entry="four", deck="boards",
                b=120.0, g=30.0, t_top=15.0, t_bot=0.0, bearer_w=80.0, cross_w=80.0,
                dyn=1000.0, static=4000.0, rack=0.0, treat_code="HT", ipcc_no="",
                oem="huawei", name="托盘", limits=None):
    """即时计算（界面用，不落盘）。dims=(L, W, H 总高含面板)。"""
    from pallet_core import Params, report
    lim = dict(limits or {})
    kw = {}
    for k in ("lim_h", "lim_leg_w", "lim_entry_pref", "lim_entry_manual", "lim_gap"):
        if lim.get(k) is not None:
            kw[k] = lim[k]
    p = Params(family=family, struct=struct, entry=entry, L=float(dims[0]), W=float(dims[1]),
               H=float(dims[2]), deck=deck, b=float(b), g=float(g), t_top=float(t_top),
               t_bot=float(t_bot), bearer_w=float(bearer_w), cross_w=float(cross_w),
               dyn=float(dyn), static=float(static), rack=float(rack),
               treat_code=treat_code, ipcc_no=ipcc_no, oem=oem, name=name, **kw)
    errs, rows, d = report(p)
    return p, rows, d, errs


def run_pallet(dims, outdir, prefix="", family="plywood", struct="chuanzi", entry="four",
               deck="boards", b=120.0, g=30.0, t_top=15.0, t_bot=0.0, bearer_w=80.0,
               cross_w=80.0, dyn=1000.0, static=4000.0, rack=0.0, treat_code="HT",
               ipcc_no="", oem="huawei", name="托盘", limits=None, frame=None,
               scale=None, progress=None, full=True):
    """托盘一键出图：A3 图纸 + 1:1 DXF + STEP/STL + 参数表（不出报价，按用户口径）。"""
    from pallet_core import test_plan, compliance_lines
    import pallet_lib as PL
    from pallet_draw import build_sheet, render_axo
    from pallet_model import items, write_dxf, export_step, write_stl, stl_check

    p, rows, d, errs = pallet_plan(dims, family, struct, entry, deck, b, g, t_top, t_bot,
                                   bearer_w, cross_w, dyn, static, rack, treat_code,
                                   ipcc_no, oem, name, limits)
    if errs:
        raise ValueError("；".join(errs))
    L, W, H = p.L, p.W, p.H
    os.makedirs(outdir, exist_ok=True)
    pre = _pre(prefix)
    files = [write_dxf(p, d, os.path.join(outdir, pre + "托盘展开图_1-1.dxf"))]
    _say(progress, "正在出图纸（俯视 + 主视 + 侧视 + 轴测）…")
    fig = build_sheet(p, d, meta=frame_meta(frame), scale=scale)
    rows += _scale_row(fig)
    files += _save_pdf_png_svg(fig, outdir, pre + "图纸-托盘三视图+轴测图_A3")
    if full:
        _say(progress, "正在出独立轴测图…")
        files += render_axo(p, d, os.path.join(outdir, pre + "轴测图"))
    head = [f"# {name}（{PL.STRUCTS[struct]['name']} · {PL.ENTRY[entry]['name']}）参数表", ""]
    body = [f"- {k}：{v}" if v != "" else "" for k, v in rows]
    body += ["", "## BOM", ""]
    body += [f"- {nm}：{n:g} {unit}（{spec}）" for nm, n, spec, unit in d["bom"]]
    body += ["", "## 试验选择（GB/T 4995-2025 · 方法按 GB/T 4996-2025）", ""]
    body += [f"- {t}：{w}（{s}）" for t, w, s in test_plan(p, d)]
    body += ["", f"- 注：{PL.TESTS_NOTE}"]
    body += ["", "## 合规声明（图纸技术要求原文）", ""]
    body += [f"- {s}" for s in compliance_lines(p, d)]
    if d["checks"]:
        body += ["", "## 校核提示（须处理）", ""]
        body += [f"- {t}（依据 {s}）" for t, s in d["checks"]]
    if not full:
        files.append(_md(outdir, pre + "参数表.md", head + body))
        return Result(files, rows, d)
    _say(progress, "正在建三维模型（STEP / STL）…")
    it = items(p, d)
    stp = os.path.join(outdir, pre + "三维模型-托盘.step")
    bb = export_step(stp, it)
    assert abs((bb[3] - bb[0]) - L) < 0.05 and abs((bb[4] - bb[1]) - W) < 0.05, \
        f"STEP 包围盒与外廓不符：{(bb[3]-bb[0], bb[4]-bb[1])} vs {(L, W)}"
    assert abs((bb[5] - bb[2]) - H) < 0.05, f"STEP 高度不符：{bb[5]-bb[2]} vs {H}"
    files.append(stp)
    stl = os.path.join(outdir, pre + "三维模型-托盘.stl")
    write_stl(stl, it)
    stl_check(stl)
    files.append(stl)
    files.append(_md(outdir, pre + "参数表.md", head + body))
    return Result(files, rows, d)


def run_pallet_selftest(out):
    """冻结包自检用的托盘用例（覆盖 5 类材料 × 4 种结构 × 进出叉）。"""
    cases = [
        ("ply_chuanzi", dict(family="plywood", struct="chuanzi", entry="four",
                             dims=(1200, 800, 126))),
        ("wood_jiujiao", dict(family="solidwood", struct="jiujiao", entry="four",
                              dims=(1200, 1000, 150), ipcc_no="CN-3100")),
        ("wood_tianzi", dict(family="solidwood", struct="tianzi", entry="two",
                             dims=(1140, 1140, 150), t_top=20.0)),
        ("plastic_rizi", dict(family="plastic", struct="rizi", entry="two",
                              dims=(1200, 1000, 150), t_top=25.0)),
        ("honeycomb_chuanzi", dict(family="honeycomb", struct="chuanzi", entry="four",
                                   dims=(1200, 1000, 120), t_top=20.0)),
        ("corner_jiujiao", dict(family="papercorner", struct="jiujiao", entry="four",
                                dims=(1000, 800, 130), t_top=20.0)),
    ]
    res = []
    for tag, kw in cases:
        r = run_pallet(outdir=os.path.join(out, "pallet_" + tag), prefix="ST", **kw)
        res.append((tag, len(r.files), r.d["entry_actual"]))
    return res
