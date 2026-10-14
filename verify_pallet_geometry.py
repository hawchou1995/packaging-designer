# -*- coding: utf-8 -*-
"""跨托盘结构/材料/铺板形式的几何与输出一致性回归。"""
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "core")
for _path in (HERE, CORE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import ezdxf
import pallet_core as pc
import pallet_draw as pd
import pallet_model as pm
import dxf_check as dc

OK, BAD = [], []


def check(name, condition, detail=""):
    (OK if condition else BAD).append(name)
    print(f"[{'PASS' if condition else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def _bounds(item):
    dx, dy, dz = item["size"]
    cx, cy, cz = item["center"]
    return (cx - dx / 2, cx + dx / 2,
            cy - dy / 2, cy + dy / 2,
            cz - dz / 2, cz + dz / 2)


def _overlap_volume(a, b):
    return (min(a[1], b[1]) - max(a[0], b[0]),
            min(a[3], b[3]) - max(a[2], b[2]),
            min(a[5], b[5]) - max(a[4], b[4]))


def _touches_xy(a, b):
    return min(a[1], b[1]) - max(a[0], b[0]) > 1e-7 and \
        min(a[3], b[3]) - max(a[2], b[2]) > 1e-7


def _component_count(items):
    """按实体边界面接触建图；仅面接触（两轴有正重叠）视为装配连接。"""
    bounds = [_bounds(item) for item in items]
    graph = [[] for _ in bounds]
    for i, a in enumerate(bounds):
        for j in range(i + 1, len(bounds)):
            b = bounds[j]
            overlap = (min(a[1], b[1]) - max(a[0], b[0]),
                       min(a[3], b[3]) - max(a[2], b[2]),
                       min(a[5], b[5]) - max(a[4], b[4]))
            if all(v >= -1e-7 for v in overlap) and sum(v > 1e-7 for v in overlap) >= 2:
                graph[i].append(j)
                graph[j].append(i)
    unseen = set(range(len(bounds)))
    count = 0
    while unseen:
        count += 1
        stack = [unseen.pop()]
        while stack:
            for other in graph[stack.pop()]:
                if other in unseen:
                    unseen.remove(other)
                    stack.append(other)
    return count


def _poly_size(entity):
    pts = list(entity.get_points("xy"))
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return round(max(xs) - min(xs), 5), round(max(ys) - min(ys), 5)


def _solid_bbox(shape):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    pmin, pmax = box.CornerMin(), box.CornerMax()
    return (pmin.X(), pmin.Y(), pmin.Z(), pmax.X(), pmax.Y(), pmax.Z())
# Isolated box-face probe: the visible x-side must use x-min, not x-max.
_face_fig = pd.plt.figure(figsize=(2, 2))
_face_ax = _face_fig.add_axes([0, 0, 1, 1])
pd._iso_box(_face_ax, 10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 1.0, 0.0, 0.0)
_side_vertices = [tuple(v) for v in _face_ax.patches[2].get_xy()[:-1]]
_expected_side = [pd._iso(10.0, 20.0, 30.0), pd._iso(10.0, 70.0, 30.0),
                  pd._iso(10.0, 70.0, 90.0), pd._iso(10.0, 20.0, 90.0)]
check("AXO face probe: side face is the visible x-min quadrilateral",
      len(_side_vertices) == 4 and all(
          math.dist(a, b) < 1e-9 for a, b in zip(_side_vertices, _expected_side)))
pd.plt.close(_face_fig)


# Full parameter matrix: every supported family, structure, deck style and bottom-deck state.
FAMILIES = ("plywood", "solidwood", "plastic", "honeycomb", "papercorner")
STRUCTS = ("chuanzi", "jiujiao", "tianzi", "rizi")
MATRIX_TOTAL = 0
for family in FAMILIES:
    for struct in STRUCTS:
        for deck in ("boards", "solid"):
            for t_bot in (0.0, 15.0):
                p = pc.Params(L=1200, W=800, H=150, family=family,
                              struct=struct, entry="four", deck=deck,
                              t_bot=t_bot, ipcc_no="3100")
                errs, _rows, d = pc.design(p)
                items = pm.items(p, d)
                MATRIX_TOTAL += 1
                case = f"{family}/{struct}/{deck}/bottom={t_bot:g}"
                check(f"MATRIX {case}: 几何设计通过", not errs, str(errs[:1]))

                top = [it for it in items if it["group"] == "top"]
                bot = [it for it in items if it["group"] == "bot"]
                supports = [it for it in items if it["group"] == "static"]
                components = _component_count(items)
                check(f"MATRIX {case}: 实体接触连通分量",
                      components == 1, f"actual={components} expected=1")
                all_bounds = [_bounds(it) for it in items]
                bad_overlap = []
                for i, a in enumerate(all_bounds):
                    for j in range(i + 1, len(all_bounds)):
                        ov = _overlap_volume(a, all_bounds[j])
                        if min(ov) > 1e-7:
                            bad_overlap.append((items[i]["name"], items[j]["name"], ov))
                check(f"MATRIX {case}: 实体无正体积穿透", not bad_overlap,
                      str(bad_overlap[:1]))

                def outer(which):
                    return (min(b[0] for b in which), min(b[2] for b in which),
                            min(b[4] for b in which), max(b[1] for b in which),
                            max(b[3] for b in which), max(b[5] for b in which))

                bounds = outer(all_bounds)
                check(f"MATRIX {case}: 总外廓 L×W×H",
                      all(abs(a - b) < 1e-7 for a, b in zip(bounds, (0, 0, 0, 1200, 800, 150))),
                      str(tuple(round(v, 4) for v in bounds)))
                expected_top = len(d["deck_top_rects"])
                check(f"MATRIX {case}: 顶板件数与平面矩形一致",
                      len(top) == expected_top == d["deck_n_top"])
                if family != "plastic" and struct == "jiujiao" and deck == "boards":
                    rails = [it for it in items if it["name"].startswith("top_runner_")]
                    rail_size = (round(p.L, 5), round(p.b, 5), round(d["top_support_t"], 5))
                    check(f"MATRIX {case}: 三条纵承载条与矩形清单一致",
                          len(rails) == d["top_support_n"] == 3
                          and all(tuple(round(v, 5) for v in it["size"]) == rail_size for it in rails))
                    check(f"MATRIX {case}: 承载条底/顶与脚块/顶板贴合",
                          all(abs(_bounds(rail)[4] - d["top_support_z"]) < 1e-7
                              and abs(_bounds(rail)[5] - d["deck_top_base_z"]) < 1e-7
                              for rail in rails)
                          and all(abs(_bounds(top_item)[4] - d["deck_top_base_z"]) < 1e-7
                                  for top_item in top))
                check(f"MATRIX {case}: 顶板上表面等于总高 H",
                      bool(top) and all(abs(_bounds(it)[5] - d["H"]) < 1e-7 for it in top))
                check(f"MATRIX {case}: 顶板逐件接触支撑",
                      bool(supports) and all(any(abs(_bounds(s)[5] - _bounds(t)[4]) < 1e-7
                          and _touches_xy(_bounds(t), _bounds(s)) for s in supports) for t in top))
                if t_bot > 0:
                    check(f"MATRIX {case}: 底板从 z=0 至 t_bot",
                          len(bot) == len(d["deck_bottom_rects"])
                          and all(abs(_bounds(it)[4]) < 1e-7 and
                                  abs(_bounds(it)[5] - t_bot) < 1e-7 for it in bot))
                    check(f"MATRIX {case}: 底板逐件接触支撑",
                          all(any(abs(_bounds(b)[5] - _bounds(s)[4]) < 1e-7
                                  and _touches_xy(_bounds(b), _bounds(s)) for s in supports) for b in bot))
                    check(f"MATRIX {case}: 顶底铺板间支撑净高为 h_leg",
                          all(abs(_bounds(t)[4] - (_bounds(bot[0])[5] + d["h_leg"] + d["top_support_t"])) < 1e-7
                              for t in top))
                else:
                    check(f"MATRIX {case}: 单面结构无底板实体", not bot)

                if family == "plastic":
                    check(f"MATRIX {case}: 塑料 BOM 仅列一体件",
                          len(d["bom"]) == 1 and d["bom"][0][1] == 1
                          and "一次成型" in d["bom"][0][0] and d["nails_ref"] == 0)
                else:
                    top_bom = next((row for row in d["bom"] if "顶铺板" in row[0]), None)
                    check(f"MATRIX {case}: 顶板 BOM 数量与实体一致",
                          top_bom is not None and int(top_bom[1]) == len(top))
                    if t_bot > 0:
                        bot_bom = next((row for row in d["bom"] if "底铺板" in row[0]), None)
                        check(f"MATRIX {case}: 底板 BOM 数量与实体一致",
                              bot_bom is not None and int(bot_bom[1]) == len(bot))
                if family == "papercorner":
                    aux = next((row for row in d["bom"] if "纸护角条" in row[0]), None)
                    check(f"MATRIX {case}: 纸护角辅料计入 BOM/面积",
                          aux is not None and aux[1] == 4 and d["area_papercorner"] > 0)

check("MATRIX 全量分支数", MATRIX_TOTAL == 80, f"{MATRIX_TOTAL} 组")

# Longitudinal bearing stations must align with the pallet's outer ends.
for struct in ("chuanzi", "jiujiao", "tianzi", "rizi"):
    p = pc.Params(L=1200, W=1000, H=150, family="solidwood", struct=struct,
                  entry="four", deck="boards", bearer_w=80, cross_w=80)
    errs, _rows, d = pc.design(p)
    check(f"{struct}: 设计通过", not errs, str(errs[:1]))
    tol = 1e-7
    cross_count = len(d["x_crosses"])
    leg_xs = sorted({x for x, _y in d["legs"]})
    check(f"{struct}: 长向支承站位不重叠",
          cross_count * p.cross_w <= p.L + tol and
          len(leg_xs) * p.bearer_w <= p.L + tol)
    if cross_count == 1:
        check(f"{struct}: 单个中横撑居中", abs(d["x_crosses"][0] - p.L / 2) < tol)
    elif cross_count >= 2:
        check(f"{struct}: 横撑外端齐平",
              abs(d["x_crosses"][0] - p.cross_w / 2) < tol and
              abs(d["x_crosses"][-1] + p.cross_w / 2 - p.L) < tol)
    items = pm.items(p, d)
    for y_center in d["y_runners"]:
        row = [it for it in items if it["name"].startswith("runner_") and
               abs(it["center"][1] - y_center) < tol]
        starts = [it["center"][0] - it["size"][0] / 2 for it in row]
        ends = [it["center"][0] + it["size"][0] / 2 for it in row]
        check(f"{struct}: 纵梁贯通长向两端",
              bool(row) and abs(min(starts)) < tol and abs(max(ends) - p.L) < tol)
    if d["legs"]:
        check(f"{struct}: 九脚外列齐端且中列居中",
              len(d["legs"]) == 9 and len(leg_xs) == 3 and
              abs(leg_xs[0] - p.bearer_w / 2) < tol and
              abs(leg_xs[1] - p.L / 2) < tol and
              abs(leg_xs[2] + p.bearer_w / 2 - p.L) < tol)

# Equal or overlapping end stations are invalid even when one member is narrower than L.
p_deg = pc.Params(L=200, W=1000, H=150, family="solidwood", struct="tianzi",
                  entry="four", deck="boards", bearer_w=80, cross_w=150)
degenerate_errs, _rows, _d = pc.design(p_deg)
check("tianzi: 横撑站位总宽超长向外长时阻断",
      any("横撑沿长向占宽合计" in err for err in degenerate_errs),
      str(degenerate_errs[:1]))

NINEFOOT_CASES = (
    ("single_boards", "boards", 0.0),
    ("double_boards", "boards", 15.0),
    ("single_solid", "solid", 0.0),
)
for name, deck, t_bot in NINEFOOT_CASES:
    p = pc.Params(L=1200, W=1000, H=150, family="solidwood",
                  struct="jiujiao", entry="four", deck=deck, t_bot=t_bot,
                  ipcc_no="3100")
    errs, _rows, d = pc.design(p)
    items = pm.items(p, d)
    check(f"NINEFOOT {name}: 几何设计通过", not errs, str(errs[:1]))
    components = _component_count(items)
    check(f"NINEFOOT {name}: 实体接触连通分量", components == 1,
          f"actual={components} expected=1")
    check(f"NINEFOOT {name}: 总高尺寸链守恒",
          abs(t_bot + d["h_leg"] + d["top_support_t"] + d["t_top"] - p.H) < 1e-7,
          f"H={p.H:g} net={d['h_leg']:g} support={d['top_support_t']:g}")
    if deck == "boards":
        rails = [it for it in items if it["name"].startswith("top_runner_")]
        top = [it for it in items if it["group"] == "top"]
        rail_size = (p.L, p.b, p.t_top)
        deck_size = (p.b, p.W, p.t_top)
        check(f"NINEFOOT {name}: 三条纵承载条尺寸一致",
              len(rails) == d["top_support_n"] == 3
              and all(tuple(round(v, 5) for v in it["size"]) == rail_size for it in rails))
        check(f"NINEFOOT {name}: 横向顶铺板数量/尺寸一致",
              len(top) == d["deck_n_top"] == 8
              and all(tuple(round(v, 5) for v in it["size"]) == deck_size for it in top),
              f"boards={len(top)} gap={d['deck_gap_actual']:.5f}")
        feet = [it for it in items if it["name"].startswith("leg_")]
        check(f"NINEFOOT {name}: 每条承载条接触同排3个脚块",
              all(sum(abs(_bounds(foot)[5] - _bounds(rail)[4]) < 1e-7
                      and _touches_xy(_bounds(foot), _bounds(rail)) for foot in feet) == 3
                  for rail in rails))
        check(f"NINEFOOT {name}: 每块横铺顶板接触承载条",
              all(any(abs(_bounds(rail)[5] - _bounds(board)[4]) < 1e-7
                      and _touches_xy(_bounds(rail), _bounds(board)) for rail in rails)
                  for board in top))
        check(f"NINEFOOT {name}: 无固定标准板数时明确标注近似口径",
              "近似排布" in d["deck_layout_basis"] and "实际净距" in d["deck_layout_basis"])
        rail_bom = next((row for row in d["bom"] if row[0].startswith("上部纵向承载条")), None)
        top_bom = next((row for row in d["bom"] if row[0].startswith("横向顶铺板")), None)
        check(f"NINEFOOT {name}: 两层顶件BOM数量/尺寸吻合",
              rail_bom is not None and int(rail_bom[1]) == 3
              and rail_bom[2] == f"{p.L:g} × {p.b:g} × {p.t_top:g}"
              and top_bom is not None and int(top_bom[1]) == 8
              and top_bom[2] == f"{p.W:g} × {p.b:g} × {p.t_top:g}")
        if name == "double_boards":
            tie = next((row for row in d["bom"] if row[0] == "底铺板横向拉结板"), None)
            check("NINEFOOT double_boards: 底部拉结BOM数量/尺寸一致",
                  tie is not None and int(tie[1]) == len(d["deck_bottom_rects"]) == 3
                  and tie[2] == f"{p.W:g} × {p.b:g} × {p.t_bot:g}", str(tie))

# Representative exports: all requested structural families plus plastic, paper and double-deck.
EXPORT_CASES = [
    ("chuanzi_double", dict(family="plywood", struct="chuanzi", deck="boards", t_bot=15.0)),
    ("jiujiao_double", dict(family="solidwood", struct="jiujiao", deck="boards", t_bot=15.0)),
    ("jiujiao_1000_double", dict(family="solidwood", struct="jiujiao", deck="boards",
                                  t_bot=15.0, dims=(1200, 1000, 150))),
    ("tianzi_boards", dict(family="plywood", struct="tianzi", deck="boards", t_bot=0.0)),
    ("rizi_solid", dict(family="plywood", struct="rizi", deck="solid", t_bot=0.0)),
    ("plastic_molded", dict(family="plastic", struct="chuanzi", deck="boards", t_bot=15.0)),
    ("paper_aux", dict(family="papercorner", struct="jiujiao", deck="boards", t_bot=15.0)),
    ("honeycomb_double", dict(family="honeycomb", struct="chuanzi", deck="boards", t_bot=15.0)),
    ("custom_dims", dict(family="plywood", struct="chuanzi", deck="boards",
                          t_bot=15.0, dims=(1234.5, 987.5, 143.5))),
]
SCRATCH = os.environ.get("PI_SCRATCH_DIR", tempfile.gettempdir())
OUT = tempfile.mkdtemp(prefix="pallet_geometry_", dir=SCRATCH)
for name, kw in EXPORT_CASES:
    case_args = dict(kw)
    dims = case_args.pop("dims", (1200, 800, 150))
    p = pc.Params(L=dims[0], W=dims[1], H=dims[2], entry="four", ipcc_no="3100", **case_args)
    errs, _rows, d = pc.design(p)
    its = pm.items(p, d)
    dxf = os.path.join(OUT, name + "托盘.dxf")
    stp = os.path.join(OUT, name + ".step")
    stl = os.path.join(OUT, name + ".stl")

    pm.write_dxf(p, d, dxf)
    doc = ezdxf.readfile(dxf)
    msp = doc.modelspace()
    entities = list(msp)
    cut = [e for e in entities if e.dxftype() == "LWPOLYLINE" and e.dxf.layer == "CUT"]
    assy = [e for e in entities if e.dxf.layer == "ASSY"]
    mark = [e for e in entities if e.dxf.layer == "MARK"]
    problems, stats = dc.check_file(dxf)
    is_plastic = p.family == "plastic"
    check(f"EXPORT {name}: DXF 编码/尺寸/ASSY 门禁", not problems, str(problems[:2]))
    check(f"EXPORT {name}: CUT/MARK 材料语义",
          (len(cut) == 0 and bool(mark)) if is_plastic else bool(cut),
          f"CUT={len(cut)} MARK={len(mark)}")
    check(f"EXPORT {name}: ASSY 层非空", bool(assy), f"ASSY={len(assy)}")
    if name == "jiujiao_1000_double":
        hidden_lines = [e for e in assy if e.dxftype() == "LINE"
                        and e.dxf.linetype.upper() == "HIDDEN"]
        hidden_horizontal = [e for e in hidden_lines
                             if abs(e.dxf.start.y - e.dxf.end.y) < 1e-7]
        hidden_vertical = [e for e in hidden_lines
                           if abs(e.dxf.start.x - e.dxf.end.x) < 1e-7]
        check("EXPORT jiujiao_1000_double: 承载条遮挡段虚线方向/数量",
              len(hidden_horizontal) == 32,
              f"horizontal={len(hidden_horizontal)} expected=32")
        check("EXPORT jiujiao_1000_double: 底拉结遮挡段虚线方向/数量",
              len(hidden_vertical) == 8,
              f"vertical={len(hidden_vertical)} expected=8")
    dxf_texts = [e.dxf.text if e.dxftype() == "TEXT" else e.text
                 for e in entities if e.dxftype() in ("TEXT", "MTEXT")]
    check(f"EXPORT {name}: DXF 明示进叉路径校核边界",
          any("货叉全路径扫掠" in text for text in dxf_texts))
    check(f"EXPORT {name}: 参数合规行明示进叉路径校核边界",
          any("货叉全路径扫掠" in text for text in pc.compliance_lines(p, d)))

    # Each assembly top-board rectangle must be on ASSY, never mislabeled as a cut profile.
    board_sizes = [(round(r[2], 5), round(r[3], 5)) for r in d["deck_top_rects"]]
    assy_sizes = [_poly_size(e) for e in assy if e.dxftype() == "LWPOLYLINE"]
    check(f"EXPORT {name}: DXF ASSY 外廓匹配输入 L/W",
          any(abs(size[0] - p.L) < 1e-5 and abs(size[1] - p.W) < 1e-5
              for size in assy_sizes),
          f"wanted=({p.L:g},{p.W:g}) actual={assy_sizes[:3]}")
    if is_plastic or d["deck_top_solid"]:
        assy_ok = any(a == (p.L, p.W) for a in assy_sizes)
    else:
        remaining = list(assy_sizes)
        assy_ok = True
        for size in board_sizes:
            if size not in remaining and size[::-1] not in remaining:
                assy_ok = False
                break
            remaining.remove(size if size in remaining else size[::-1])
    check(f"EXPORT {name}: ASSY 顶板矩形逐件匹配设计", assy_ok,
          f"wanted={board_sizes[:3]} actual={assy_sizes[:5]}")

    if not is_plastic:
        cut_sizes = [_poly_size(e) for e in cut]
        top_size = [(round(r[2], 5), round(r[3], 5)) for r in d["deck_top_rects"]]
        support_size = [(round(r[2], 5), round(r[3], 5)) for r in d["top_support_rects"]]
        bottom_size = [(round(r[2], 5), round(r[3], 5)) for r in d["deck_bottom_rects"]]
        need = top_size + support_size + bottom_size
        remaining = list(cut_sizes)
        parts_match = True
        for size in need:
            candidates = (size, size[::-1])
            hit = next((candidate for candidate in candidates if candidate in remaining), None)
            if hit is None:
                parts_match = False
                break
            remaining.remove(hit)
        check(f"EXPORT {name}: DXF 顶板/承载条/底板下料尺寸匹配实体", parts_match,
              f"expected={len(need)} parts")
        if name == "jiujiao_1000_double":
            rail_footprint = (round(p.L, 5), round(p.b, 5))
            cross_footprint = (round(p.b, 5), round(p.W, 5))
            check("EXPORT jiujiao_1000_double: CUT 纵承载条方向/数量",
                  cut_sizes.count(rail_footprint) == len(d["top_support_rects"]) == 3,
                  f"footprint={rail_footprint} count={cut_sizes.count(rail_footprint)}")
            check("EXPORT jiujiao_1000_double: CUT 横向顶板+底拉结数量",
                  cut_sizes.count(cross_footprint)
                  == len(d["deck_top_rects"]) + len(d["deck_bottom_rects"]) == 11,
                  f"footprint={cross_footprint} count={cut_sizes.count(cross_footprint)}")

    bb = pm.export_step(stp, its)
    reader = None
    step_valid = False
    imported_bounds = None
    try:
        from OCP.STEPControl import STEPControl_Reader
        from OCP.BRepCheck import BRepCheck_Analyzer
        reader = STEPControl_Reader()
        from OCP.IFSelect import IFSelect_RetDone
        step_valid = reader.ReadFile(stp) == IFSelect_RetDone and reader.TransferRoots() > 0
        if step_valid:
            shape = reader.OneShape()
            step_valid = not shape.IsNull() and BRepCheck_Analyzer(shape).IsValid()
            imported_bounds = _solid_bbox(shape)
    except Exception as err:
        step_valid = False
        imported_bounds = repr(err)
    expected = (0.0, 0.0, 0.0, p.L, p.W, p.H)
    check(f"EXPORT {name}: STEP 可回读且 BRep 有效", step_valid, str(imported_bounds))
    check(f"EXPORT {name}: STEP 返回包围盒等于设计外廓",
          all(abs(a - b) < 1e-4 for a, b in zip(bb, expected)), str(tuple(round(x, 4) for x in bb)))
    check(f"EXPORT {name}: STEP 回读包围盒等于设计外廓",
          isinstance(imported_bounds, tuple) and
          all(abs(a - b) < 2e-4 for a, b in zip(imported_bounds, expected)), str(imported_bounds))

    facets = pm.write_stl(stl, its)
    stl_facets, stl_box = pm.stl_check(stl)
    stl_expected = expected
    with open(stl, "rb") as fh:
        file_size = len(fh.read())
    check(f"EXPORT {name}: STL 三角片数/二进制长度一致",
          facets == stl_facets == 12 * len(its) and file_size == 84 + 50 * facets,
          f"items={len(its)} facets={facets} bytes={file_size}")
    check(f"EXPORT {name}: STL 包围盒等于设计外廓",
          all(abs(a - b) < 1e-3 for a, b in zip(stl_box, stl_expected)), str(stl_box))

    # Check projection bounds and layering against exactly the same model items.
    fig = pd.plt.figure(figsize=(8, 6))
    ax = fig.add_axes([0, 0, 1, 1])
    box = (10.0, 16.0, 180.0, 118.0)
    ax.set_xlim(0.0, 200.0)
    ax.set_ylim(0.0, 150.0)
    ax.axis("off")
    sc = pd._draw_iso(ax, p, d, box, want_title=False)
    patches = list(ax.patches)
    expected_items = pm.items(p, d)
    check(f"AXO {name}: 实体面数与 STEP/STL 清单一致",
          len(patches) == 3 * len(expected_items),
          f"patches={len(patches)} items={len(expected_items)}")
    x0, y0, bw, bh = box
    ox, oy = x0 + 9.0 + 0.8660254 * p.W * sc, y0 + 8.0
    projected = []
    for it in expected_items:
        xlo, xhi, ylo, yhi, zlo, zhi = _bounds(it)
        projected += [(ox + u * sc, oy + v * sc)
                      for u, v in (pd._iso(x, y, z)
                                   for x in (xlo, xhi)
                                   for y in (ylo, yhi)
                                   for z in (zlo, zhi))]
    vertices = [xy for patch in patches for xy in patch.get_xy()]
    patch_bounds = (min(x for x, _ in vertices), min(y for _, y in vertices),
                    max(x for x, _ in vertices), max(y for _, y in vertices))
    projected_bounds = (min(x for x, _ in projected), min(y for _, y in projected),
                        max(x for x, _ in projected), max(y for _, y in projected))
    check(f"AXO {name}: 绘制投影包围盒与实体投影相同",
          all(abs(a - b) < 1e-6 for a, b in zip(patch_bounds, projected_bounds)),
          str(tuple(round(v, 4) for v in patch_bounds)))
    n_bot = sum(it["group"] == "bot" for it in expected_items)
    n_static = sum(it["group"] == "static" for it in expected_items)
    n_top = sum(it["group"] == "top" for it in expected_items)
    deck_shades = ((0.90, 0.90, 0.90), (0.78, 0.78, 0.78), (0.66, 0.66, 0.66))
    support_shades = ((0.80, 0.80, 0.80), (0.70, 0.70, 0.70), (0.60, 0.60, 0.60))
    def shade_sequence(sequence, shades):
        return all(all(abs(a - b) < 1e-6 for a, b in zip(patch.get_facecolor()[:3], shades[i % 3]))
                   for i, patch in enumerate(sequence))
    bottom_patches = patches[:3 * n_bot]
    support_patches = patches[3 * n_bot:3 * (n_bot + n_static)]
    top_patches = patches[-3 * n_top:]
    order_ok = (shade_sequence(bottom_patches, deck_shades)
                and shade_sequence(support_patches, support_shades)
                and shade_sequence(top_patches, deck_shades))
    check(f"AXO {name}: 底板先绘、支撑居中、顶板最后覆盖", order_ok)
    pd.plt.close(fig)

    axo_paths = pd.render_axo(p, d, os.path.join(OUT, name + "轴测"), dpi=80)
    check(f"AXO {name}: PNG/SVG 已生成", len(axo_paths) == 2 and all(
        os.path.isfile(path) and os.path.getsize(path) > 0 for path in axo_paths), str(axo_paths))

# The drawing sheet, BOM and physical limits also pass through the normal design API.
for name, kw in EXPORT_CASES:
    case_args = dict(kw)
    dims = case_args.pop("dims", (1200, 800, 150))
    p = pc.Params(L=dims[0], W=dims[1], H=dims[2], entry="four", ipcc_no="3100", **case_args)
    errs, _rows, d = pc.design(p)
    fig = pd.build_sheet(p, d)
    fig.canvas.draw()
    dims_text = f"{p.L:g}×{p.W:g}×{p.H:g}"
    check(f"SHEET {name}: 三视图+轴测生成且总外廓已标注",
          not errs and any(dims_text in text.get_text()
                           for axis in fig.axes for text in axis.texts), str(errs[:1]))
    if not pc.PL.FAMILIES[p.family]["ispm15_exempt"]:
        sheet_ax = max(fig.axes, key=lambda axis: sum(
            isinstance(patch, pd.Polygon) and patch.get_zorder() == 21
            for patch in axis.patches))
        iso_polys = [patch for patch in sheet_ax.patches
                     if isinstance(patch, pd.Polygon) and patch.get_zorder() == 21]
        plaques = [patch for patch in sheet_ax.patches
                   if isinstance(patch, pd.Rectangle)
                   and abs(patch.get_width() - 106.0) < 1e-6
                   and abs(patch.get_height() - 28.0) < 1e-6]
        iso_y_min = min(v[1] for patch in iso_polys for v in patch.get_xy()) if iso_polys else float("inf")
        plaque_y_max = max((patch.get_bbox().ymax for patch in plaques), default=-float("inf"))
        check(f"SHEET {name}: IPPC标识牌与轴测面片分离",
              len(plaques) == 1 and iso_y_min >= plaque_y_max + 4.0,
              f"iso_min_y={iso_y_min:.2f} plaque_max_y={plaque_y_max:.2f}")
    pd.plt.close(fig)

print(f"\nPALLET_GEOMETRY_RESULT: {'PASS' if not BAD else 'FAIL'} {len(OK)}/{len(OK)+len(BAD)}")
if BAD:
    print("Failed checks:")
    for name in BAD:
        print(" -", name)
sys.exit(1 if BAD else 0)
