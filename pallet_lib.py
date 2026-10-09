# -*- coding: utf-8 -*-
"""pallet_lib —— 托盘数据/规范库（v1.0.17 新增）。

数据来源分三类，**每条都必须带 source**：
  ① 已核验的现行标准（见 `docs/standards/pallet-standards.md` 的引用与 hcno）
  ② 主机厂受控文件（带文件路径与段落/页码锚点）
  ③ 待核实（只做提示，**不得**进入图纸技术要求与默认值）

本文件不做任何几何计算 —— 几何在 `core/pallet_core.py`，出图在 `core/pallet_draw.py`。

术语（GB/T 3716-2023《托盘术语》，等同 ISO 445:2013）：
  双向进叉（D1/S1）：四个方向里只有两个方向可进叉
  四向进叉（D2/S2）：四个方向均可进叉
"""
import json
import os

# ---------------------------------------------------------------- 标准引用（唯一出处）
STD = {
    "size": dict(no="GB/T 2934-2007", name="联运通用平托盘 主要尺寸及公差",
                 status="现行", src="openstd.samr.gov.cn（标准状态：现行）",
                 note="修订计划（拟增 1200×800）尚未批准发布，不得按新规格判定"),
    "perf": dict(no="GB/T 4995-2025", name="平托盘 性能要求和试验选择",
                 status="现行（2025-08-01 发布，2026-02-01 实施）", replaced="GB/T 4995-2014",
                 src="openstd.samr.gov.cn hcno=8C9F450B319F24CBEDA79E725370CD12",
                 note="试验载荷数值须查本文件正文表 1；本程序不臆造数值"),
    "test": dict(no="GB/T 4996-2025", name="平托盘 试验方法",
                 status="现行（2025-08-01 发布，2026-02-01 实施）", replaced="GB/T 4996-2014",
                 src="openstd.samr.gov.cn hcno=1B138AAC86970304DD554954F3D1822E"),
    "wood": dict(no="GB/T 31148-2022", name="木质平托盘 通用技术要求",
                 status="现行", replaced="GB/T 31148-2014（已废止）",
                 src="openstd.samr.gov.cn hcno=3DDE2EC8A42ADC55F137881FDF8FBAE4"),
    "panel": dict(no="GB/T 23898-2009", name="木质平托盘用人造板", status="现行",
                  src="openstd.samr.gov.cn hcno=9E8D3F1A086C42B7B57B2100294D83DE"),
    "plastic": dict(no="GB/T 15234-2025", name="塑料平托盘",
                    status="现行（2025-08-01 发布）", replaced="GB/T 15234-1994（已废止）",
                    src="openstd.samr.gov.cn hcno=35A53984359C90C69C21CF9DA5B97A50",
                    note="主机厂文件仍可能引 GB/T 15234-94（旧版）"),
    "pool": dict(no="GB/T 35781-2017", name="托盘共用系统 塑料平托盘", status="现行",
                 src="openstd.samr.gov.cn hcno=C864089545F883BA69D19C092152F0E4"),
    "vocab": dict(no="GB/T 3716-2023", name="托盘术语（等同采用 ISO 445:2013）",
                  status="现行", replaced="GB/T 3716-2000",
                  src="openstd.samr.gov.cn hcno=D5B7DD0130F48C293CFA888E8D65D8A6"),
    "iso_size": dict(no="ISO 6780:2003", name="联运通用平托盘 主要尺寸及公差",
                     status="现行", src="iso.org"),
    "iso_8611_1": dict(no="ISO 8611-1:2025", name="Pallets — Flat pallets — Part 1: Test methods",
                       status="现行", replaced="ISO 8611-1:2021（已 Withdrawn）",
                       src="iso.org ICS 55.180.20"),
    "iso_8611_2": dict(no="ISO 8611-2", name="Pallets — Flat pallets — Part 2: Performance requirements",
                       status="现行（同系列）", src="iso.org"),
    "ispm15": dict(no="ISPM 15", name="国际贸易中木质包装材料管理准则", status="现行",
                   src="IPPC / FAO",
                   note="适用厚度 >6mm 实木；人工板（胶合板/刨花板/纤维板）豁免"),
    "corner": dict(no="BB/T 0023-2004", name="纸护角", status="现行（包装行业标准，非国标）",
                   src="行业标准（纸护角）",
                   note="检测项目：纵向抗压、抗弯；厚度 3mm 或边宽 30mm 以下不作物理机械性能要求"),
    "honeycomb_panel": dict(no="BB/T 0016-1999", name="蜂窝纸板", status="现行（包装行业标准）",
                            src="行业标准（蜂窝纸板）"),
    "honeycomb_box": dict(no="GB/T 31269-2023", name="蜂窝纸板箱", status="现行",
                          replaced="GB/T 31269-2014", src="国家标准（蜂窝纸板箱）"),
    "marks": dict(no="GB/T 191-2025", name="包装储运图形符号标志",
                  status="现行（2026-03-01 实施）", replaced="GB/T 191-2008",
                  src="标准登记表 §A（2026-08-14 核）"),
}

# ---------------------------------------------------------------- 主机厂规范（带锚点）
OEM_ROOT = r"D:\Documents\项目\06 包装规范"

OEM = {
    "huawei": dict(
        name="华为 DKBA 14512-2022.10 车规结构件来料标识及包装规范",
        file=OEM_ROOT + r"\华为\华为 DKBA 14512-2022.10 车规结构件来料标识及包装规范.docx",
        # 逐条锚点：docx 段号 / 表号行号
        default_size=(1200.0, 800.0),                 # 段335 / 表9
        default_size_note="段335：结构件集合包装采用物流通用平托盘标准规格 1200×800"
                          "（编码 30020313 / 图号 DKBA41710276）；他规格须 PCN 评审",
        table6="表9（表6 物流通用平托盘关键特性参数）：1200×800×126，胶合板，四向进叉，"
               "动载 ≤1000 kg，静载 ≤4000 kg，叉内墩最大宽度 L1/W1＝160 mm，"
               "进叉最小宽度 L2/W2＝590 mm，进叉高度 90≤H1/H2≤156 mm，「川」字型叉脚",
        leg_max_w=160.0,        # 表9：叉内墩最大宽度
        entry_min_w_pref=620.0,  # 段271：优选（电动+手动液压）
        entry_min_w_manual=530.0,  # 段271：仅适配手动液压叉车
        deck_gap_min=190.0,     # 段270：正交底铺板间距 ≥190（液压叉车滚轮长约 170）
        h_min=90.0, h_max=156.0,  # 表9：进叉高度区间
        dyn_max=1000.0, static_max=4000.0,          # 表9
        box_edge=(10.0, 30.0),  # 段396：与纸包装件单侧平均边距 10~30，最大偏移 ≤60
        box_edge_max=60.0,
        stack_h=(1250.0, 1450.0),  # 段328：堆码（含栈板）层高 1.25~1.45 m
        simple_max_h=1400.0, simple_max_w=300.0,   # 表21 行7：单栈板 ≤1.4 m / ≤300 kg（含栈板）
        struct_rule="段343/345：胶箱匹配塑料托盘＝川字底四面进叉；围板箱匹配＝九脚底四面进叉；"
                    "材料 HDPE 或 PP 纯新料；推荐 RAL5005 深蓝",
        plastic_clause="段342：塑料托盘性能参数遵照 GB/T 15234-94 与 GB/T 4995"
                       "（原文引旧版；现行 GB/T 15234-2025）",
    ),
    "geely": dict(
        name="吉利 QJL J188004-2024 吉利零部件包装技术要求",
        file=OEM_ROOT + r"\吉利\QJL+J188004-2024+吉利零部件包装技术要求.pdf",
        struct_rule="第20页：托盘选用川字底，满足四面进叉，满足堆码、货架及平地使用；"
                    "带挂钩应同时具备防滑垫与翻边，翻边高度 4~6 mm；优选内嵌镀锌钢管托盘；"
                    "材料 PP 或 HDPE；使用温度 −35 ℃~+60 ℃；托盘统一蓝色 RAL5005，"
                    "托盘盖蓝 RAL5005 / 黑 RAL9017",
        ban="第48页：托盘要求可四面进叉，不接受全边缘托盘、压合木和纤维托盘",
        flange=(4.0, 6.0),      # 翻边高度
        temp_range=(-35.0, 60.0),
        color="RAL5005（蓝）；托盘盖 RAL5005 / RAL9017",
    ),
    "tesla": dict(
        name="特斯拉 循环包装尺寸标准 / 塑料箱及托盘打包操作规范",
        file=OEM_ROOT + r"\特斯拉\附件3：特斯拉循环包装尺寸标准.xlsx",
        wood_pallets=[("TM1210012", 1200.0, 1000.0, 120.0),
                      ("TM1111012", 1100.0, 1100.0, 120.0)],          # 附件3 行59/60
        plastic_pallets=[("TS1210015", 1200.0, 1000.0, 150.0, 14.45, 1000.0),
                         ("TS1208015", 1200.0, 800.0, 150.0, 15.7, 1000.0)],  # 附件3 行61/65
        rule="附件2 第2页：料箱禁止露出托盘边缘；重件在下轻件在上、重量均布；"
             "缠绕膜法或「II」/「井」字打包带法捆扎",
        unit_h="附件2 第3页：40' 普柜单套托盘单元高度 ≤1120 mm",
    ),
}

# ---------------------------------------------------------------- 材料族
# cls：人工板（ISPM15 豁免）/ 实木（须处理）/ 塑料 / 纸基
FAMILIES = {
    "plywood": dict(
        code="plywood", name="胶合板托盘（免熏蒸）", cls="人工板",
        materials="胶合板（多层板）；面板与墩/梁可同为胶合板叠层",
        t_top=(12.0, 15.0, 18.0, 20.0), t_top_def=15.0,
        ispm15_exempt=True,
        treat="免熏蒸（人工板豁免 ISPM 15）；出口无需 IPPC 标识",
        process="钉接（气钉/螺旋钉）或螺栓连接", finish="含水率控制、边缘倒棱",
        grade="承重档按墩/梁截面与钉距设计",
        source="GB/T 23898-2009（木质平托盘用人造板，现行）；ISPM 15（人工板豁免）",
        note="华为通用托盘 1200×800 即胶合板「川」字型叉脚（华为表6）",
    ),
    "solidwood": dict(
        code="solidwood", name="熏蒸实木托盘", cls="实木",
        materials="硬木/松木实木；墩（块）与纵梁/横撑",
        t_top=(15.0, 20.0, 25.0), t_top_def=20.0,
        ispm15_exempt=False,
        treat="HT 热处理（芯温 ≥56 ℃ 且 ≥30 min）或 MB 溴甲烷熏蒸；"
              "亦认可 DH 介电加热 / SF 硫酰氟",
        process="钉接（螺旋钉/普通钉）+ 必要时螺栓", finish="含水率控制、去毛刺",
        grade="按木材等级与截面设计",
        source="GB/T 31148-2022（木质平托盘通用技术要求，现行）；ISPM 15 + IPPC 标识",
        note="IPPC 标识须含 IPPC 符号 + 国家代码 CN + 处理机构编号 + 处理代码；不得自行印制",
    ),
    "plastic": dict(
        code="plastic", name="塑料托盘（一次成型）", cls="塑料",
        materials="HDPE 或 PP 纯新料（可内嵌镀锌钢管加强）",
        t_top=(20.0, 25.0, 30.0), t_top_def=20.0,   # 一次成型整体：面板厚度为**名义值**（仅用于出图）
        ispm15_exempt=True,
        treat="免熏蒸（非木质）；出口无需 IPPC 标识",
        process="注塑一次成型（本程序只出外形与载重档，不做注塑工艺）",
        finish="防滑垫 + 翻边 4~6 mm（吉利第20页）；统一颜色 RAL5005",
        grade="额定载荷分档（数值须查 GB/T 15234-2025 正文）",
        source="GB/T 15234-2025（塑料平托盘，现行，代替 1994 版）；吉利 QJL J188004-2024 第20页",
        note="使用温度 −35 ℃~+60 ℃（吉利第20页）；华为/吉利均要求川字底四面进叉",
    ),
    "honeycomb": dict(
        code="honeycomb", name="蜂窝纸托盘（纸基）", cls="纸基",
        materials="蜂窝纸板面板（面纸 + 蜂窝芯）+ 纸护角/纸管墩脚",
        t_top=(15.0, 20.0, 25.0, 30.0), t_top_def=20.0,
        ispm15_exempt=True,
        treat="免熏蒸（纸基）；出口无需 IPPC 标识",
        process="粘接（蜂窝板与护角/纸管复合）", finish="防潮处理（必要时）",
        grade="轻载；建议按客户实测静载确认",
        source="BB/T 0016-1999（蜂窝纸板，行业标准）；GB/T 31269-2023（蜂窝纸板箱，现行）"
               "——**蜂窝纸托盘无专门国标**，按结构类比 + 客户要求",
        note="常见规格 1200×1000×130 / 1200×800×130 / 1100×1100×130（行业口径，待核实）",
    ),
    "papercorner": dict(
        code="papercorner", name="纸护角托盘（纸基）", cls="纸基",
        materials="高强度纸护角（L 型）+ 蜂窝/瓦楞面板",
        t_top=(15.0, 20.0, 25.0), t_top_def=20.0,
        ispm15_exempt=True,
        treat="免熏蒸（纸基）；出口无需 IPPC 标识",
        process="纸护角包边 + 粘接/钉接复合",
        finish="护角包边、四角加强",
        grade="轻载；护角按纵向抗压/抗弯选用",
        source="BB/T 0023-2004（纸护角，行业标准）：检测 纵向抗压、抗弯；"
               "厚度 3mm 或边宽 30mm 以下不作物理机械性能要求",
        note="常与蜂窝纸托盘复合使用（护角作墩脚或包边）",
    ),
}

# ---------------------------------------------------------------- 结构型式
# runners_l：沿 L（长向）连续、位于 W 向若干位置的「纵梁/墩列」
# cross_l：  沿 W（宽向）连续、位于 L 向若干位置的「横撑」
# legs：     3×3 垫块（九脚），无连续构件
# open_x：   货叉沿 L 行进（自「短边」插入）—— 被 cross_l 阻挡/分割
# open_y：   货叉沿 W 行进（自「长边」插入）—— 被 runners_l 阻挡/分割
STRUCTS = {
    "chuanzi": dict(
        code="chuanzi", name="川字底", desc="三条纵梁（川字型叉脚）",
        runners_l=3, cross_l=0, legs=None,
        note="华为表6「川字型叉脚」；吉利第20页要求川字底四面进叉",
        source="华为 DKBA 14512-2022.10 表6/段343；吉利 QJL J188004-2024 第20页",
    ),
    "jiujiao": dict(
        code="jiujiao", name="九脚底", desc="3×3 九个垫块，无连续构件",
        runners_l=0, cross_l=0, legs=(3, 3),
        note="华为段345：围板箱匹配塑料托盘用「九角（九脚）字」结构、四面进叉",
        source="华为 DKBA 14512-2022.10 段345",
    ),
    "tianzi": dict(
        code="tianzi", name="田字底", desc="两纵梁 + 两横撑（田字）",
        runners_l=2, cross_l=2, legs=None,
        note="按客户要求选用；纵横构件都会分割叉孔，须逐向校核",
        source="行业通行结构（本程序口径，见 docs/adr/ADR-002-pallet-architecture.md）",
    ),
    "rizi": dict(
        code="rizi", name="日字底", desc="三条纵梁 + 一条中横撑（日字）",
        runners_l=3, cross_l=1, legs=None,
        note="按客户要求选用；中横撑会分割长边进叉的叉孔",
        source="行业通行结构（本程序口径，见 docs/adr/ADR-002-pallet-architecture.md）",
    ),
}

# ---------------------------------------------------------------- 进叉形式（GB/T 3716-2023 术语）
ENTRY = {
    "two": dict(code="two", name="双向进叉", term="D1/S1（GB/T 3716-2023）",
                note="四个方向里只有两个方向可进叉；通常只从短边（沿纵梁方向）进叉"),
    "four": dict(code="four", name="四向进叉", term="D2/S2（GB/T 3716-2023）",
                 note="四个方向均可进叉；须逐向校核叉孔宽度与正交构件间距"),
}

# ---------------------------------------------------------------- 试验项目（GB/T 4996-2025）
TESTS = [
    ("抗弯试验", "整板抗弯（顶部承载）", "GB/T 4996-2025"),
    ("叉举试验", "货叉顶升（叉孔区承载）", "GB/T 4996-2025"),
    ("堆码试验", "长期堆码承载", "GB/T 4996-2025"),
    ("翼托盘抗弯试验", "带翼托盘专用", "GB/T 4996-2025"),
    ("气囊抗弯试验", "气囊加载等效抗弯", "GB/T 4996-2025"),
    ("静态剪切试验", "面板与墩/梁连接剪切", "GB/T 4996-2025"),
    ("角跌落试验", "角部坠落冲击", "GB/T 4996-2025"),
    ("剪切冲击试验", "面/墩连接冲击剪切", "GB/T 4996-2025"),
]
TESTS_NOTE = ("试验载荷、静态刚度持续时间、动态冲击次数按 GB/T 4995-2025 表 1 取值"
              "（本程序不臆造数值）；出口对应 ISO 8611-1:2025 / ISO 8611-2。")

# ---------------------------------------------------------------- 载荷档（★待核实，仅提示★）
LOAD_HINT = dict(
    verified=None,
    note="额定/动/静/货架载荷分档数值须查 GB/T 4995-2025 与 GB/T 15234-2025 正文；"
         "本程序只做「输入值 vs 客户文件给定值」的对照，不自行判定合格。",
    huawei_ref="华为表6：1200×800 胶合板四向进叉托盘 动载 ≤1000 kg、静载 ≤4000 kg（已核验）",
    tesla_ref="特斯拉附件3（已核验）：TS1210015 塑料托盘 1200×1000×150、载重 1000 kg；"
              "TS1208015 1200×800×150、载重 1000 kg",
)

# ---------------------------------------------------------------- 常用平面尺寸
# 依据：GB/T 2934-2007 现行 + 各家 OEM 实际在用（带锚点）
SIZES = {
    "1200x800": dict(L=1200.0, W=800.0, name="1200×800", src="华为段335（通用托盘规格）"),
    "1200x1000": dict(L=1200.0, W=1000.0, name="1200×1000", src="GB/T 2934-2007；特斯拉 TS1210015"),
    "1100x1100": dict(L=1100.0, W=1100.0, name="1100×1100", src="GB/T 2934-2007；特斯拉 TM1111012"),
    "1000x800": dict(L=1000.0, W=800.0, name="1000×800", src="行业在用（待核实）"),
    "1140x1140": dict(L=1140.0, W=1140.0, name="1140×1140", src="自定义（模数适配）"),
}


# ---------------------------------------------------------------- 查询接口
def family(code):
    return FAMILIES[code]


def struct(code):
    return STRUCTS[code]


def entry(code):
    return ENTRY[code]


def families():
    """[(code, 显示名)] 供界面按钮。"""
    return [(c, f["name"]) for c, f in FAMILIES.items()]


def structs():
    return [(c, f"{s['name']}（{s['desc']}）") for c, s in STRUCTS.items()]


def entries():
    return [(c, e["name"]) for c, e in ENTRY.items()]


def sizes():
    return [(c, f"{s['name']} mm") for c, s in SIZES.items()]


def treat_text(code, treat_code="HT", ipcc_no=""):
    """处理方式文字 + IPPC 标识串（实木用）。"""
    fam = FAMILIES[code]
    if fam["ispm15_exempt"]:
        return fam["treat"] + "；不适用 IPPC 标识"
    tmap = {"HT": "HT 热处理（芯温 ≥56 ℃ 且 ≥30 min）",
            "MB": "MB 溴甲烷熏蒸", "DH": "DH 介电加热", "SF": "SF 硫酰氟"}
    t = tmap.get(treat_code, treat_code)
    mark = f"IPPC 标识：CN-{ipcc_no or '（处理机构编号待填）'}-{treat_code}"
    return f"{t}；{mark}"


def dump_json(path=None):
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "pallet_lib.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(dict(std=STD, oem=OEM, families=FAMILIES, structs=STRUCTS,
                       entry=ENTRY, tests=TESTS, sizes=SIZES, load_hint=LOAD_HINT),
                  fh, ensure_ascii=False, indent=2)
    return path


if __name__ == "__main__":
    print("standard:", dump_json())
    for c, f in FAMILIES.items():
        print(f"{c:11s} {f['name']:22s} 免熏蒸={f['ispm15_exempt']} 面板厚档={f['t_top']}")
    for c, s in STRUCTS.items():
        print(f"{c:9s} {s['name']:6s} 纵梁={s['runners_l']} 横撑={s['cross_l']} 垫块={s['legs']}")
