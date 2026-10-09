# -*- coding: utf-8 -*-
"""dxfutil —— 全部 1:1 DXF 出口的唯一基建（v1.0.17 新增）。

为什么要有这个文件
------------------
v1.0.16 及以前的七个 DXF 出口各写各的，全都犯同一组错（现场 2026-10 反馈「DXF 标注乱码」）：

  ① `ezdxf.new("R2010")` → 实测落盘 `$DWGCODEPAGE = ANSI_1252`，正文却是 UTF-8；
  ② 全表只有 `Standard / txt.shx` 一个文字样式，**没有任何中文大字体的样式** →
     中文在 AutoCAD 系里是问号/乱码，在认 codepage 的查看器里整段糊；
  ③ 全文 0 个 `DIMENSION` 实体，尺寸全靠散落 TEXT，既不可编辑也不可量取。

本文件把「编码 + 字体 + 图层 + 尺寸标注」四件事收成一处：

  VERSION = "R2000"（AC1015）—— 能按 GBK 落盘，兼容面最大：
       AutoCAD / 中望 / 浩辰 / CAXA / 在线查看器 / 雕刻·下料软件都认。
  ENCODING = "gbk" + CODEPAGE = "ANSI_936" —— 中文按双字节落盘，不是「UTF-8 塞进 1252」。
  FONT_MODE —— "ttf"（宋体 simsun.ttc，默认）或 "shx"（txt.shx + 大字体 gbcbig.shx）。
       个别老 CAD 不认 TTF 时，把 FONT_MODE 改成 "shx" 即可，几何一行不动。
  LAYERS —— CUT / FOLD / CREASE / NOTES / DIM / ASSY / MARK，语义固定。
  dim_lin() —— 真 DIMENSION（可编辑、可量取），不是画出来的假尺寸线。

铁律：本文件的改动只影响「表达」，任何几何坐标、图层归属语义都不在这里决定。
"""
import os

import ezdxf

# ---------------------------------------------------------------- 常量
VERSION = "R2000"                 # AC1015
ENCODING = "gbk"
CODEPAGE = "ANSI_936"
INSUNITS_MM = 4
MEASUREMENT_METRIC = 1

FONT_MODE = "ttf"                 # "ttf" | "shx"

STYLE_CN = "HZ"                   # 中文文字样式名
DIMSTYLE_CN = "HZ-DIM"            # 中文尺寸样式名

# TTF 候选（按优先级取第一个存在的），最后兜底用字体名不写扩展名
TTF_CANDIDATES = ("simsun.ttc", "msyh.ttc", "simhei.ttf", "simfang.ttf")
SHX_TXT = "txt.shx"
SHX_BIG = "gbcbig.shx"            # 汉字大字体

# 图层表：名字 → 属性。语义固定，各模块不得自行另立同义层。
LAYERS = {
    "CUT":    dict(color=7),                        # 裁切线（下料轮廓）
    "FOLD":   dict(color=1, linetype="DASHDOT"),    # 折弯线（点划线）
    "CREASE": dict(color=5, linetype="DASHED"),     # 压线 / 折痕
    "NOTES":  dict(color=8),                        # 文字说明
    "DIM":    dict(color=4),                        # 尺寸标注
    "ASSY":   dict(color=3),                        # 装配示意（非下料件）
    "MARK":   dict(color=2),                        # 标识牌 / 印记
}

# 常用图层别名 → 规范名（兼容历史写法，避免改造时漏改一处就丢层）
LAYER_ALIAS = {"CREASE_": "CREASE"}


def resolve_font_ttf():
    """返回 (font 值, 说明)。按候选找存在的字体文件，找不到就用 simsun.ttc 名字兜底。"""
    roots = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")]
    for cand in TTF_CANDIDATES:
        for r in roots:
            if r and os.path.exists(os.path.join(r, cand)):
                return cand, f"TTF {cand}"
    return TTF_CANDIDATES[0], f"TTF {TTF_CANDIDATES[0]}（本机未找到字体文件，仍按名写入，由 CAD 解析）"


def font_spec():
    """当前 FONT_MODE 下的 (font, bigfont, 说明)。"""
    if FONT_MODE == "shx":
        return SHX_TXT, SHX_BIG, f"SHX {SHX_TXT} + 大字体 {SHX_BIG}"
    f, desc = resolve_font_ttf()
    return f, None, desc


# ---------------------------------------------------------------- 建文档
def new_doc(layers=None, linetypes=True):
    """新建 R2000 文档：GBK 落盘 + 毫米单位 + 中文样式 + 中文尺寸样式 + 标准图层。

    layers：可选覆盖，如 dict(CUT=dict(color=1, lineweight=35))（箱型模块用红色粗线）。
    """
    doc = ezdxf.new(VERSION)
    doc.encoding = ENCODING
    doc.header["$DWGCODEPAGE"] = CODEPAGE
    doc.header["$INSUNITS"] = INSUNITS_MM
    doc.header["$LUNITS"] = 2
    doc.header["$MEASUREMENT"] = MEASUREMENT_METRIC
    if linetypes:
        try:
            from ezdxf.tools.standards import setup_linetypes
            setup_linetypes(doc)
        except Exception:
            pass
    ensure_style(doc)
    ensure_dimstyle(doc)
    ensure_layers(doc, overrides=layers)
    return doc


def ensure_layers(doc, overrides=None):
    """建标准图层；已存在则更新属性（不新增重复层）。overrides 可改颜色/线宽/线型。"""
    overrides = {k.upper(): v for k, v in (overrides or {}).items()}
    spec = {k: dict(v) for k, v in LAYERS.items()}
    for k, v in overrides.items():
        spec.setdefault(k, {}).update(v)
    for name, attrs in spec.items():
        attrs = dict(attrs)
        lt = attrs.pop("linetype", None)
        if name in doc.layers:
            lay = doc.layers.get(name)
            for k, v in attrs.items():
                lay.dxf.set(k, v)
            if lt:
                lay.dxf.linetype = lt
        else:
            if lt:
                attrs["linetype"] = lt
            doc.layers.add(name, **attrs)
    return doc


def ensure_style(doc):
    """建中文文字样式（幂等）。"""
    font, bigfont, _desc = font_spec()
    if STYLE_CN in doc.styles:
        st = doc.styles.get(STYLE_CN)
    else:
        st = doc.styles.add(STYLE_CN, font=font)
    st.dxf.font = font
    if bigfont:
        st.dxf.bigfont = bigfont
    return st


def ensure_dimstyle(doc, txt_h=3.5):
    """建中文尺寸样式（幂等）：文字走 HZ 样式，箭头/间隙按 GB/T 4458.4 常用值。"""
    if DIMSTYLE_CN in doc.dimstyles:
        ds = doc.dimstyles.get(DIMSTYLE_CN)
    else:
        ds = doc.dimstyles.add(DIMSTYLE_CN)
    ds.dxf.dimtxsty = STYLE_CN
    ds.dxf.dimtxt = float(txt_h)
    ds.dxf.dimasz = 2.5
    ds.dxf.dimexe = 1.25
    ds.dxf.dimexo = 0.625
    ds.dxf.dimgap = 0.625
    ds.dxf.dimdec = 0
    ds.dxf.dimclrt = 256          # ByLayer
    return ds


# ---------------------------------------------------------------- 文字对齐
def _align_map():
    """把字符串对齐名映到 ezdxf 的 TextEntityAlignment 枚举（版本间命名稳定，仍做存在性判断）。"""
    from ezdxf.enums import TextEntityAlignment
    m = {}
    for n in ("LEFT", "CENTER", "RIGHT", "ALIGNED", "MIDDLE", "FIT",
              "BOTTOM_LEFT", "BOTTOM_CENTER", "BOTTOM_RIGHT",
              "MIDDLE_LEFT", "MIDDLE_CENTER", "MIDDLE_RIGHT",
              "TOP_LEFT", "TOP_CENTER", "TOP_RIGHT"):
        if hasattr(TextEntityAlignment, n):
            m[n.lower()] = getattr(TextEntityAlignment, n)
    return m


ALIGN = None


# ---------------------------------------------------------------- 写入原语
def note(msp, txt, xy, h=10.0, layer="NOTES", style=None, align="left", rotation=0.0):
    """写一行说明文字（默认走中文样式）。xy = 插入点；align = left/center/right/... 。"""
    global ALIGN
    if ALIGN is None:
        ALIGN = _align_map()
    attribs = {"layer": layer, "style": style or STYLE_CN}
    if rotation:
        attribs["rotation"] = float(rotation)
    t = msp.add_text(str(txt), height=float(h), dxfattribs=attribs)
    a = ALIGN.get(str(align).lower(), ALIGN.get("left"))
    try:
        t.set_placement((float(xy[0]), float(xy[1])), align=a)
    except Exception:
        t.dxf.insert = (float(xy[0]), float(xy[1]))
    return t


def note_block(msp, lines, xy, h=6.0, dy=9.0, layer="NOTES"):
    """整块说明文字：从 xy 起逐行向下排（dy 为数据 mm 行距，调用方自行保证不与几何打架）。"""
    out = []
    for i, s in enumerate(lines):
        out.append(note(msp, s, (xy[0], xy[1] - i * dy), h=h, layer=layer))
    return out


def poly(msp, pts, layer="CUT", close=False, lineweight=None):
    attribs = {"layer": layer}
    if lineweight is not None:
        attribs["lineweight"] = lineweight
    return msp.add_lwpolyline(list(pts), close=bool(close), dxfattribs=attribs)


def seg(msp, a, b, layer="CUT"):
    return msp.add_line((float(a[0]), float(a[1])), (float(b[0]), float(b[1])),
                        dxfattribs={"layer": layer})


def dim_lin(msp, p1, p2, base, text=None, angle=0.0, layer="DIM",
            dimstyle=None, txt_h=None):
    """真线性尺寸标注（DIMENSION 实体，可编辑/可量取）。

    p1, p2 —— 被测量的两点；base —— 尺寸线经过的点；
    angle  —— 0=水平测量，90=竖直测量；
    text   —— None 用测量值，给字符串则覆盖（如 "展开 450"）。
    """
    if txt_h is not None:
        # 需要不同字高时，就地克隆一个尺寸样式，避免污染默认样式
        ensure_dimstyle(msp.doc, txt_h=txt_h)
    ov = msp.add_linear_dim(base=(float(base[0]), float(base[1])),
                            p1=(float(p1[0]), float(p1[1])),
                            p2=(float(p2[0]), float(p2[1])),
                            angle=float(angle),
                            dimstyle=dimstyle or DIMSTYLE_CN,
                            text=("<>" if text is None else str(text)),
                            dxfattribs={"layer": layer})
    ov.render()
    return ov.dimension


def dim_aligned(msp, p1, p2, offset, text=None, layer="DIM", dimstyle=None):
    """对齐标注：沿 p1→p2 方向测量，尺寸线沿法向偏移 offset。"""
    ov = msp.add_aligned_dim(p1=(float(p1[0]), float(p1[1])),
                             p2=(float(p2[0]), float(p2[1])),
                             distance=float(offset),
                             dimstyle=dimstyle or DIMSTYLE_CN,
                             text=("<>" if text is None else str(text)),
                             dxfattribs={"layer": layer})
    ov.render()
    return ov.dimension


def save(doc, path):
    doc.saveas(path)
    return path


# ---------------------------------------------------------------- 自检辅助
def probe_encoding(path):
    """读回文件头的编码线索 + 正文是否可按 GBK 解码。dxf_check.py 用。"""
    raw = open(path, "rb").read()
    info = {"size": len(raw)}
    try:
        txt = raw.decode(ENCODING)
        info["gbk_ok"] = True
        info["text"] = txt
    except UnicodeDecodeError as e:
        info["gbk_ok"] = False
        info["error"] = str(e)
        info["text"] = ""
    # DXF 组码形式：  "  9\n$DWGCODEPAGE\n  3\nANSI_936" —— 必须按行取，不能按字符偏移切
    import re as _re
    m = _re.search(r"\$DWGCODEPAGE\s*\r?\n\s*3\s*\r?\n\s*([^\s]+)", info["text"])
    info["dwgcodepage"] = m.group(1) if m else None
    return info
