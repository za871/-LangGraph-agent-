# -*- coding: utf-8 -*-
"""绘制「单 Agent 旅游规划」流程图（PNG）。

版式沿用项目早期参考图：浅灰节点、红色菱形判断、右侧状态面板、
灰色虚线写状态、红色虚线走修改回路。

运行：py -3.12 diagram/render_single.py
"""

import math

from PIL import Image, ImageDraw, ImageFont

S = 2  # 2x 超采样，保证缩放后文字清晰
W, H = 1400 * S, 1000 * S
BG = "#ffffff"
INK = "#2b2b2b"
RED = "#cc3333"
GATE_INK = "#b3261e"
GRAY = "#8a8a8a"

FONT_REG = "C:/Windows/Fonts/msyh.ttc"
FONT_BOLD = "C:/Windows/Fonts/msyhbd.ttc"

img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)

_fonts = {}


def font(size, bold=False):
    key = (size, bold)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(FONT_BOLD if bold else FONT_REG, int(size * S))
    return _fonts[key]


def text(x, y, s, size=13.5, anchor="ms", color="#1d1d1d", bold=False):
    d.text((x * S, y * S), s, font=font(size, bold), fill=color, anchor=anchor)


def rect(x1, y1, x2, y2, fill="#f7f7f7", outline=INK, width=1.8):
    d.rectangle(
        [x1 * S, y1 * S, x2 * S, y2 * S], fill=fill, outline=outline, width=int(width * S)
    )


def rounded(x1, y1, x2, y2, fill="#efefef", outline=INK, width=1.8, radius=16):
    d.rounded_rectangle(
        [x1 * S, y1 * S, x2 * S, y2 * S],
        radius=radius * S,
        fill=fill,
        outline=outline,
        width=int(width * S),
    )


def diamond(cx, cy, rx, ry, fill="#f6d5d2", outline=GATE_INK, width=1.8):
    pts = [(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)]
    d.polygon(
        [(px * S, py * S) for px, py in pts], fill=fill, outline=outline, width=int(width * S)
    )


HEAD, HEADW = 11, 4.2


def polyline(pts, color=INK, width=1.8, dash=None, arrow=True):
    """折线 + 箭头；dash 非空时画虚线。"""
    pts = [(x * S, y * S) for x, y in pts]
    head_poly = None
    if arrow:
        (x1, y1), (x2, y2) = pts[-2], pts[-1]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1
        ux, uy = dx / length, dy / length
        tip = (x2, y2)
        base = (x2 - ux * HEAD * S, y2 - uy * HEAD * S)
        pts[-1] = base
        head_poly = [
            tip,
            (base[0] - uy * HEADW * S, base[1] + ux * HEADW * S),
            (base[0] + uy * HEADW * S, base[1] - ux * HEADW * S),
        ]
    if dash:
        for i in range(len(pts) - 1):
            (ax, ay), (bx, by) = pts[i], pts[i + 1]
            seg = math.hypot(bx - ax, by - ay)
            if seg <= 0:
                continue
            ux, uy = (bx - ax) / seg, (by - ay) / seg
            t = 0.0
            while t < seg:
                end = min(t + dash * S, seg)
                d.line(
                    [(ax + ux * t, ay + uy * t), (ax + ux * end, ay + uy * end)],
                    fill=color,
                    width=int(width * S),
                )
                t += (dash + 5) * S
    else:
        d.line(pts, fill=color, width=int(width * S), joint="curve")
    if head_poly:
        d.polygon(head_poly, fill=color)


# ---------- 标题 ----------
text(60, 58, "基于 LangGraph 的单 Agent 旅游规划流程", 23, "ls", bold=True)

# ---------- 状态面板（先画，避免虚线压在节点上） ----------
rect(880, 150, 1340, 900, fill="#ffffff")
text(910, 186, "TravelState", 21, "ls", bold=True)
text(910, 210, "整张图唯一的共享状态，节点只返回自己改动的字段", 12.5, "ls", color=GRAY)

state_rows = [
    (250, "requirements", "目的地 · 日期 · 人数 · 预算 · 偏好"),
    (470, "itinerary / budget", "按天行程 + 费用明细（合计由代码计算）"),
    (650, "status · plan_version", "collecting → planning → confirming → delivered"),
    (790, "final_plan", "最终方案 · 假设 · 待核实项"),
]
for y, name, desc in state_rows:
    text(910, y, name, 16.5, "ls", bold=True)
    text(910, y + 26, desc, 12.5, "ls", color="#5f5f5f")

text(910, 862, "追问次数超过上限时写入 aborted，图直接结束", 12, "ls", color=GRAY)

# ---------- 写入状态（灰虚线） ----------
polyline([(570, 200), (880, 250)], GRAY, 1.5, dash=6, arrow=False)
polyline([(560, 500), (880, 470)], GRAY, 1.5, dash=6, arrow=False)
polyline([(532, 665), (880, 650)], GRAY, 1.5, dash=6, arrow=False)
polyline([(560, 800), (880, 790)], GRAY, 1.5, dash=6, arrow=False)

# ---------- 修改回路（红虚线，从「接受方案?」回到 agent） ----------
polyline([(310, 665), (45, 665), (45, 175), (266, 175)], RED, 1.8, dash=8)
text(170, 650, "否：提出修改意见", 13.5, "ms", RED)

# ---------- 主链路 ----------
polyline([(420, 143), (420, 158)])
polyline([(420, 290), (420, 318)])
polyline([(420, 430), (420, 456)])
polyline([(420, 580), (420, 606)])
polyline([(420, 720), (420, 746)])

# ---------- 追问分支 ----------
polyline([(305, 375), (236, 375)])
polyline([(145, 320), (145, 250), (266, 250)])
text(268, 358, "否", 14, "ms")
text(152, 300, "补充信息", 13.5, "ls")

# ---------- 放弃分支（追问次数到上限） ----------
polyline([(145, 410), (145, 466)])
text(162, 442, "超过 5 轮", 12.5, "ls")

# ---------- 节点 ----------
rounded(350, 95, 490, 143)
text(420, 119, "用户输入", 15)

rect(270, 160, 570, 290)
text(420, 196, "agent（单 Agent）", 19, bold=True)
text(420, 226, "1. 抽取并合并需求，判断信息是否齐全", 13.5)
text(420, 250, "2. 按天生成本日行程", 13.5)
text(420, 274, "3. 给出预算明细草案（金额交给代码合计）", 13.5)

rect(60, 320, 230, 410)
text(145, 352, "追问用户", 17, bold=True)
text(145, 378, "ask · interrupt", 12.5, color="#5f5f5f")
text(145, 398, "缺项 / 冲突一并问全", 12.5)

rect(60, 470, 230, 545)
text(145, 498, "abort", 16.5, bold=True)
text(145, 522, "结束并说明缺少什么", 12.5)

rect(280, 460, 560, 580)
text(420, 492, "confirm · interrupt", 17, bold=True)
text(420, 520, "展示按天行程与预算合计", 13.5)
text(420, 544, "接收确认或修改意见", 13.5)
text(420, 566, "checkpointer 保存现场，可中断后恢复", 12, color="#5f5f5f")

rect(280, 750, 560, 850)
text(420, 784, "final_plan", 18, bold=True)
text(420, 812, "输出最终方案并结束", 13.5)
text(420, 834, "版本号 · 假设 · 待核实项", 12.5, color="#5f5f5f")

diamond(420, 375, 115, 55)
text(420, 375, "必要信息齐全?", 15.5)

diamond(420, 665, 110, 55)
text(420, 665, "接受方案?", 15.5)

# ---------- 边标签 ----------
text(438, 446, "是", 14, "ls")
text(438, 736, "是", 14, "ls")
text(438, 594, "用户回复", 13.5, "ls")

# ---------- 图注 ----------
text(60, 918, "灰色虚线＝节点写入共享状态；红色虚线＝用户修改后回到 agent 重排", 13, "ls", GRAY)
text(
    60,
    962,
    "图：基于 LangGraph 的单 Agent 旅游规划流程（方案审核与多 Agent 调度为后续扩展，不在本图内）",
    12.5,
    "ls",
    GRAY,
)

img.save(r"D:\multi-system\diagram\travel_workflow_single.png", "PNG", optimize=True)
print("saved", img.size)
