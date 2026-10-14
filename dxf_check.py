# -*- coding: utf-8 -*-
"""dxf_check.py — 1:1 DXF 客观体检（v1.0.17 新增，发布前必跑）。

为什么要有它
------------
现场 2026-10 反馈「DXF 标注乱码」，而当时的门禁（check_gui / layout_check / reg_check）
**只看图纸与几何**，DXF 里的编码与字体一个字都没验 —— 于是乱码从 v1.0.0 一路活到 v1.0.16。
本体检把「DXF 到底能不能被中文 CAD 正常读」变成可执行断言。

逐文件断言（任一不满足即计入问题、最终 exit 1）：
  1. 头部 $DWGCODEPAGE == ANSI_936（GBK 双字节落盘，不是「UTF-8 塞进 ANSI_1252」）
  2. 正文可按 GBK 解码
  3. 文字样式含 HZ，且带中文字体（TTF 字体名，或 SHX 模式下的 txt.shx + 大字体 gbcbig.shx）
  4. **不存在**还在用 Standard 样式的文字（漏改一处 add_text 就会在这里露出来）
  5. 含中文的文字：其 GBK 字节必须原样出现在文件里（真正的「汉字往返一致」）
  6. DIMENSION 实体数 > 0，且每个尺寸的匿名几何块真实存在（不是空壳）
  7. 指定文件（刀卡 / 托盘）的 ASSY 装配示意层必须非空

用法：
    python dxf_check.py                 # 自己生成全套样件（临时目录）后体检
    python dxf_check.py <目录>          # 体检目录里已有的 *.dxf
    python dxf_check.py --list <目录>   # 只列出文件与统计
"""
import glob
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "core"))

import ezdxf                                            # noqa: E402

import dxfutil as du                                    # noqa: E402

 # 这些文件名（关键字）必须带装配示意层
NEED_ASSY = ("刀卡", "托盘")
# 明确为可裁切下料件的 DXF，CUT 层必须有实体。
NEED_CUT = ("片材", "仿形", "刀卡", "展开图")


def _cjk(s):
    return any(ord(ch) > 0x2E80 for ch in str(s))


def check_file(path):
    """返回 (问题列表, 统计字典)。"""
    problems = []
    st = dict(file=os.path.basename(path), size=0, texts=0, dims=0,
              assy=0, cut=0, mark=0, cjk=0, plastic_reference=False)

    raw = open(path, "rb").read()
    st["size"] = len(raw)
    try:
        txt = raw.decode(du.ENCODING)
        gbk_ok = True
    except UnicodeDecodeError as e:
        gbk_ok = False
        txt = ""
        problems.append(f"正文不能按 {du.ENCODING} 解码：{e}")
    if gbk_ok:
        m = re.search(r"\$DWGCODEPAGE\s*\r?\n\s*3\s*\r?\n\s*([^\s]+)", txt)
        st["codepage"] = m.group(1) if m else None
        if st["codepage"] != du.CODEPAGE:
            problems.append(f"$DWGCODEPAGE = {st['codepage']}（应为 {du.CODEPAGE}）")

    try:
        doc = ezdxf.readfile(path)
    except Exception as e:
        problems.append(f"ezdxf 读不开：{type(e).__name__} {e}")
        return problems, st

    # ---- 3/4 文字样式 ----
    names = {s.dxf.name for s in doc.styles}
    if du.STYLE_CN not in names:
        problems.append(f"缺中文字样式 {du.STYLE_CN}")
    else:
        s = doc.styles.get(du.STYLE_CN)
        font = s.dxf.get("font", "") or ""
        big = s.dxf.get("bigfont", "") or ""
        if not (font or big):
            problems.append(f"样式 {du.STYLE_CN} 未指定字体")
        elif big:
            st["font"] = f"{font} + 大字体 {big}"
        else:
            st["font"] = font

    msp = doc.modelspace()
    from collections import Counter
    cnt = Counter(e.dxftype() for e in msp)
    layers = Counter()
    for e in msp:
        if e.dxf.hasattr("layer"):
            layers[e.dxf.layer] += 1
    st["dims"] = cnt.get("DIMENSION", 0)
    st["cut"] = layers.get("CUT", 0)
    st["assy"] = layers.get("ASSY", 0)
    st["mark"] = layers.get("MARK", 0)

    # ---- 5 汉字往返 + Standard 样式漏网 ----
    for e in msp:
        if e.dxftype() not in ("TEXT", "MTEXT"):
            continue
        st["texts"] += 1
        s_txt = e.dxf.text if e.dxftype() == "TEXT" else e.text
        sty = e.dxf.get("style", "") or ""
        if e.dxftype() == "TEXT" and sty != du.STYLE_CN:
            problems.append(f"文字未走 {du.STYLE_CN} 样式（style={sty!r}）：{str(s_txt)[:24]}")
        if "塑料托盘一次成型外廓参考" in str(s_txt):
            st["plastic_reference"] = True
        if _cjk(s_txt):
            st["cjk"] += 1
            try:
                b = str(s_txt).encode(du.ENCODING)
            except UnicodeEncodeError as err:
                problems.append(f"含中文的文本无法按 {du.ENCODING} 编码：{err}")
                continue
            if b not in raw:
                problems.append(f"汉字往返失败（字节不在文件里）：{str(s_txt)[:24]}")

    # ---- 6 尺寸 ----
    if st["dims"] == 0:
        problems.append("没有任何 DIMENSION 实体（尺寸不可编辑/不可量取）")
    for e in msp:
        if e.dxftype() != "DIMENSION":
            continue
        g = e.dxf.get("geometry", None)
        if not g or g not in doc.blocks:
            problems.append(f"DIMENSION 缺几何块（geometry={g!r}）")
            break

    # ---- 7 指定文件的 ASSY / CUT ----
    if any(k in st["file"] for k in NEED_ASSY) and st["assy"] == 0:
        problems.append("装配示意层 ASSY 为空")
    if (any(k in st["file"] for k in NEED_CUT) and st["cut"] == 0
            and not ("托盘" in st["file"] and st["plastic_reference"] and st["mark"] > 0)):
        problems.append("裁切层 CUT 为空")
    if ("托盘" in st["file"] and st["cut"] == 0
            and not (st["plastic_reference"] and st["mark"] > 0)):
        problems.append("可下料托盘的裁切层 CUT 为空（塑料一次成型外廓参考除外）")
    return problems, st
def dump_text(path):
    """把文件里的文字与尺寸文字解出来（供现场在**不开 CAD** 的情况下核对内容是否正确）。

    用途：本机 DGS 透明加密会让非授权工具读到密文（头 17 DA 5F A0），
    用 python（授权进程）读出真实内容，就能把「是文件错了」与「是加密/查看器错了」分开。
    """
    doc = ezdxf.readfile(path)
    rows = []
    for e in doc.modelspace():
        if e.dxftype() == "TEXT":
            rows.append(("图层 " + e.dxf.layer, e.dxf.text))
        elif e.dxftype() == "MTEXT":
            rows.append(("图层 " + e.dxf.layer, e.text))
        elif e.dxftype() == "DIMENSION":
            rows.append(("尺寸标注", e.dxf.get("text", "<>") or "<>"))
    return rows




def _generate(dirpath):
    """自己出一套样件（与 app.py --selftest 同口径）。"""
    sys.path.insert(0, HERE)
    import backend
    os.makedirs(dirpath, exist_ok=True)
    backend.run_sheet(400, 300, 15, os.path.join(dirpath, "sheet"), prefix="DX")
    backend.run_block(1000, 100, 100, 50, 70, 50, 40, os.path.join(dirpath, "block"), prefix="DX")
    backend.run_grid((580, 380, 380), (65, 38, 85), 5.0, os.path.join(dirpath, "grid"),
                     prefix="DX", slot_w=7.0, version=2)
    backend.run_box("0201", (400, 300, 200), os.path.join(dirpath, "0201"), prefix="DX",
                    flutes=dict(body="BC"))
    backend.run_box("0312", (400, 300, 200), os.path.join(dirpath, "0312"), prefix="DX",
                    flutes=dict(base="BC", lid="BC"))
    return dirpath


def main(argv):
    dump = "--dump" in argv
    list_only = "--list" in argv
    args = [a for a in argv if not a.startswith("--")]
    target = args[0] if args else os.path.join(tempfile.mkdtemp(prefix="dxfchk_"),
                                               "gen")
    tmp = None
    if not os.path.isdir(target):
        tmp = target
        _generate(target)

    files = sorted(glob.glob(os.path.join(target, "**", "*.dxf"), recursive=True))
    if not files:
        print(f"没有找到任何 DXF：{target}")
        return 1

    print(f"DXF 体检目录：{target}")
    print(f"{'文件':<44}{'KB':>7}{'文字':>5}{'中文':>5}{'尺寸':>5}{'ASSY':>5}{'CUT':>5}  字体")
    bad = []
    for f in files:
        problems, st = check_file(f)
        print(f"{st['file']:<44}{st['size']/1024:>7.1f}{st['texts']:>5}{st['cjk']:>5}"
              f"{st['dims']:>5}{st['assy']:>5}{st['cut']:>5}  {st.get('font', '—')}")
        for p in problems:
            print(f"    ✗ {p}")
            bad.append((st["file"], p))
        if dump:
            for lay, s in dump_text(f):
                print(f"      [{lay}] {s}")

    # 覆盖度：五类出口都要有（否则「没测到 = 等于没检」）。
    # ① 判据取**相对路径**：三种箱型的展开图 DXF 文件名都一样（…展开图_dieline_1-1.dxf），
    #    只有目录名（0201 / 0310 / 0312）能区分 —— 只看 basename 会假报覆盖不足。
    # ② 只在「自己生成全套样件」时判覆盖：用户指定某个目录时，就是逐文件体检，不该因缺类而红。
    rels = [os.path.relpath(f, target).replace("\\", "/") for f in files]
    missing = [k for k in ("片材", "仿形", "刀卡", "0201", "0312")
               if not any(k in r for r in rels)]
    if missing and not list_only and tmp is not None:
        print(f"\n✗ 覆盖不足：缺少这些出口的 DXF → {missing}")
        bad.append(("(覆盖)", str(missing)))

    if list_only:
        return 0
    if bad:
        print(f"\nDXF 体检：{len(bad)} 处问题（共 {len(files)} 个文件）")
        return 1
    print(f"\nDXF 体检：{len(files)} 个文件全部通过"
          f"（GBK/{du.CODEPAGE} · 样式 {du.STYLE_CN} · 中文往返一致 · 尺寸可编辑 · 装配层在位）")
    if tmp and os.path.isdir(tmp) and os.environ.get("KEEP_DXF_CHK") != "1":
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
