# -*- coding: utf-8 -*-
"""按参考图版式绘制「多 Agent 旅游规划工作链」流程图为 PNG。"""
import math
from PIL import Image, ImageDraw, ImageFont

S = 2                     # 2x 超采样
W, H = 1500 * S, 1250 * S
BG = "#ffffff"
INK = "#2b2b2b"
RED = "#cc3333"
GATE_INK = "#b3261e"
GRAY = "#8a8a8a"

FONT_REG = "C:/Windows/Fonts/msyh.ttc"
FONT_BOLD = "C:/Windows/Fonts/msyhbd.ttc"

img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)

_font_cache = {}
def font(size, bold=False):
    key = (size, bold)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(FONT_BOLD if bold else FONT_REG, int(size * S))
    return _font_cache[key]

def text(x, y, s, size=13.5, anchor="ms", color="#1d1d1d", bold=False):
    d.text((x * S, y * S), s, font=font(size, bold), fill=color, anchor=anchor)

def rect(x, y, w, h, fill="#f7f7f7", outline=INK, width=1.8):
    d.rectangle([x * S, y * S, (x + w) * S, (y + h) * S],
                fill=fill, outline=outline, width=int(width * S))

def diamond(cx, cy, rx, ry, fill="#f6d5d2", outline=GATE_INK, width=1.8):
    pts = [(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)]
    d.polygon([(px * S, py * S) for px, py in pts], fill=fill,
              outline=outline, width=int(width * S))

HEAD, HEADW = 11, 4.2

def polyline(pts, color=INK, width=1.8, dash=None, arrow=True):
    pts = [(x * S, y * S) for x, y in pts]
    head_poly = None
    if arrow:
        (x1, y1), (x2, y2) = pts[-2], pts[-1]
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy) or 1
        ux, uy = dx / L, dy / L
        tip = (x2, y2)
        base = (x2 - ux * HEAD * S, y2 - uy * HEAD * S)
        pts[-1] = base
        head_poly = [tip,
                     (base[0] - uy * HEADW * S, base[1] + ux * HEADW * S),
                     (base[0] + uy * HEADW * S, base[1] - ux * HEADW * S)]
    if dash:
        for i in range(len(pts) - 1):
            (ax, ay), (bx, by) = pts[i], pts[i + 1]
            seg = math.hypot(bx - ax, by - ay)
            if seg <= 0:
                continue
            ux, uy = (bx - ax) / seg, (by - ay) / seg
            t = 0.0
            while t < seg:
                e = min(t + dash * S, seg)
                d.line([(ax + ux * t, ay + uy * t), (ax + ux * e, ay + uy * e)],
                       fill=color, width=int(width * S))
                t += (dash + 5) * S
    else:
        d.line(pts, fill=color, width=int(width * S), joint="curve")
    if head_poly:
        d.polygon(head_poly, fill=color)

# ---------- 状态写入（灰虚线，各节点直连 state 面板） ----------
for y in (208, 460, 599, 738, 984, 1118):
    polyline([(750, y), (990, y)], GRAY, 1.5, dash=6)

# ---------- 返工回路（红虚线） ----------
polyline([(525, 852), (150, 852), (150, 460), (490, 460)], RED, 1.8, dash=8)
polyline([(490, 984), (60, 984), (60, 176), (490, 176)], RED, 1.8, dash=8)

# ---------- 主链路 ----------
polyline([(620, 98), (620, 160)])
polyline([(620, 256), (620, 275)])
polyline([(620, 371), (620, 410)])
polyline([(525, 323), (450, 323)])
polyline([(375, 288), (375, 208), (490, 208)])
polyline([(620, 510), (620, 555)])
polyline([(620, 643), (620, 690)])
polyline([(620, 786), (620, 802)])
polyline([(620, 902), (620, 940)])
polyline([(620, 1028), (620, 1075)])

# ---------- 状态面板 ----------
rect(990, 145, 345, 1045, fill="#ffffff")
text(1018, 178, "state", 21, anchor="ls", bold=True)
fields = [
    (208,  "trip_requirements", "目的地 / 日期 / 人数 / 预算 / 偏好"),
    (460,  "itinerary",         "按天的地点、时段与交通衔接"),
    (599,  "budget",            "费用明细 / 合计 / 估算口径"),
    (738,  "review_issues",     "问题清单与修订建议"),
    (984,  "user_feedback",     "确认或修改意见"),
    (1118, "final_plan",        "完整方案 + 待核实项"),
]
for y, name, desc in fields:
    text(1018, y + 6, name, 16, anchor="ls")
    text(1018, y + 30, desc, 12.5, anchor="ls", color="#666")

# ---------- 节点 ----------
rect(520, 30, 200, 68)
rect(490, 160, 260, 96)
rect(300, 288, 150, 70)
rect(490, 410, 260, 100)
rect(490, 555, 260, 88)
rect(490, 690, 260, 96)
rect(490, 940, 260, 88)
rect(490, 1075, 260, 86)

diamond(620, 323, 95, 48)
diamond(620, 852, 95, 50)

# ---------- 节点文字 ----------
text(620, 62, "coordinator", 18, "ms", bold=True)
text(620, 84, "接收请求 · 调度流程", 13.5)

text(620, 192, "requirements_agent", 18, "ms", bold=True)
text(620, 216, "抽取 / 合并条件", 13.5)
text(620, 236, "识别缺项与冲突", 13.5)

text(375, 318, "追问用户", 18, "ms", bold=True)
text(375, 340, "缺项 / 冲突 → 补齐", 13.5)

text(620, 440, "planner", 18, "ms", bold=True)
text(620, 464, "1. 按天生成每日行程", 13.5)
text(620, 486, "2. 按审核意见修订", 13.5)

text(620, 585, "budget_agent", 18, "ms", bold=True)
text(620, 609, "1. 费用明细（LLM）", 13.5)
text(620, 631, "2. 合计（代码计算）", 13.5)

text(620, 720, "review_agent", 18, "ms", bold=True)
text(620, 744, "规则校验 + 语义评审", 13.5)
text(620, 766, "输出 review_issues", 13.5)

text(620, 970, "confirm", 18, "ms", bold=True)
text(620, 994, "展示方案", 13.5)
text(620, 1016, "接收确认 / 修改", 13.5)

text(620, 1105, "final_plan", 18, "ms", bold=True)
text(620, 1129, "输出最终方案并结束", 13.5)

text(620, 329, "信息齐全?", 17, "ms")
text(620, 858, "审核通过?", 17, "ms")

# ---------- 边标签 ----------
text(632, 134, "用户需求", 13.5, "ls")
text(632, 394, "是", 13.5, "ls")
text(487, 306, "否", 13.5, "ms")
text(400, 200, "补充信息", 13.5, "ms")
text(632, 537, "行程", 13.5, "ls")
text(632, 670, "预算", 13.5, "ls")
text(632, 924, "通过", 13.5, "ls")
text(632, 1056, "确认", 13.5, "ls")

text(350, 844, "不通过：按问题修订", 13.5, "ms", RED)
text(250, 974, "修改：条件变更", 13.5, "ms", RED)

text(40, 1225, "图：基于 LangGraph 的多 Agent 旅游规划工作链（灰色虚线＝写入状态，红色虚线＝返工回路）",
     13, "ls", GRAY)

img.save(r"D:\multi-system\diagram\travel_workflow_multi_design.png", "PNG", optimize=True)
print("saved", img.size)
