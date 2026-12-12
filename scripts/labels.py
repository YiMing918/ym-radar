#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
雷达站标签口径——collect.py 与 validate.py 共用这一套，不许各写一份。

两层标签，互相衔接、不互相替代：
  1) 「收费情况」（FIX21，六类：音源/影视源/书源/直播源/节点订阅/
     好用APP）：免费 / 需自备会员 / 部分收费 / 收费 / 未确认。
     判定函数仍在 collect.py（按各栏性质分开），值域以这里为准。
  2) 「免费档位」（2026-12-12 借鉴免费 API 三档分类法，全栏目）：
       永久免费   —— 长期免费档 / 开源免费 / 源文件本身免费，无到期
       可再生额度 —— 主要价值是周期回满的额度（每日/签到/每周/每月
                     额度、免费续期），用完等下一周期
       一次性试用 —— 注册送 / 赠金 / 限时免费 / 试用期，用完或到期即止
       未知（待核）—— 现有字段判不出来，如实标未知，绝不硬编
       不适用（收费）—— 本身收费或需自备会员，没有免费档一说
     判定只认条目已有字段里的硬信号（分区、收费情况、额度字段、
     免费时长等），判不出一律「未知（待核）」。

墓地（已结束免费档）：条目被管线移除且移除前档位是三档之一时，
collect.py 把它记进 data.json 顶层 graveyard（名称/栏目/原档位/
移除日期/移除原因），上限 500 条、按地址去重。移除原因如实写
（连续验活不通/过期等），不冒充「已确认免费档结束」——真结束与
站点失效机械判定分不开，墓地里标明待核。

外部清单（如 RitOnchain/awesome-free-ai-apis）只当线索：其三档
划分可对照，但数据未经本站逐条核实，绝不整表转入。
"""
import re

# FIX21「收费情况」值域（与 collect.py 的 _FEE_STATUS_FUNCS 对应栏目）
FEE_VALUES = {
    "music": ("免费", "需自备会员", "未确认", "收费"),
    "video": ("免费", "需自备会员", "未确认", "收费"),
    "book": ("免费", "未确认", "收费"),
    "live": ("免费", "未确认", "收费"),
    "node": ("免费", "未确认", "收费"),
    "app": ("免费", "部分收费", "未确认", "收费"),
}

FREE_TIER_LABEL = "免费档位"
FREE_TIER_VALUES = ("永久免费", "可再生额度", "一次性试用",
                    "未知（待核）", "不适用（收费）")
# 进墓地只认这三档（真有过免费档的）
GRAVEYARD_TIERS = ("永久免费", "可再生额度", "一次性试用")
GRAVEYARD_MAX = 500

_EMPTY = ("未公布", "未确认", "无", "没有", "暂无", "未知", "-", "—")


def _details(item):
    out = {}
    for dd in item.get("details") or []:
        if isinstance(dd, dict) and dd.get("label"):
            out[dd["label"]] = str(dd.get("value") or "")
    return out


def _meaningful(v):
    """额度字段有真内容（不是未公布/无这类占位）。"""
    v = (v or "").strip()
    return bool(v) and not v.startswith(_EMPTY)


def classify_free_tier(slug, item):
    """机械判定一条的免费档位，只认硬信号，判不出回未知。"""
    d = _details(item)
    section = item.get("section") or ""
    fee = d.get("收费情况", "")
    text = " ".join([item.get("name") or "", item.get("summary") or "",
                     item.get("description") or ""])

    # 1) 本身收费 / 需自备会员 → 没有免费档
    if fee in ("收费", "需自备会员"):
        return "不适用（收费）"
    if slug == "apple" and section == "discounts":
        return "不适用（收费）"  # 降价仍是付费
    if slug == "apple" and d.get("收费", "").startswith("收费"):
        return "不适用（收费）"

    # 2) 长期免费档分区 / 明说长期永久免费 → 永久免费
    #    （这类即使带每日额度，档位本身长期存在，不算可再生）
    if section in ("permanent", "long_term"):
        return "永久免费"
    dur = d.get("免费时长", "") + d.get("免费期限", "") + \
        d.get("额度有效期", "")
    if re.search(r"长期免费|永久免费|长期/永久|无到期|不过期", dur):
        return "永久免费"

    # 3) 周期回满的额度 → 可再生额度
    for lb in ("每天额度", "签到额度", "每周额度", "每月额度"):
        if _meaningful(d.get(lb)):
            return "可再生额度"
    if re.search(r"(每日|每天|每月|每周|签到).{0,12}(重置|回满|刷新|额度)"
                 r"|额度.{0,8}(每日|每月|每周).{0,4}重置", dur + text):
        return "可再生额度"
    # 免费域名能免费续期 = 周期续命，按可再生算
    if slug == "domain" and ("免费续" in d.get("能否续费", "")
                             or d.get("续费价格", "") == "免费"
                             or "免费续" in text):
        return "可再生额度"

    # 4) 注册送 / 赠金 / 限时 / 试用 → 一次性试用
    if section in ("deals", "limited_free"):
        return "一次性试用"
    if "限时免费" in d.get("免费性质", ""):
        return "一次性试用"
    if _meaningful(d.get("首次注册送")):
        return "一次性试用"
    if re.search(r"注册送|赠金|体验金|免费试用|试用期|限时免费", text):
        return "一次性试用"

    # 5) 源文件/开源应用本身免费 → 永久免费
    if fee == "免费" and slug in ("music", "video", "book", "live",
                                  "node", "app"):
        return "永久免费"
    if section in ("android-free", "pc-free"):
        return "永久免费"
    if slug == "app" and fee == "部分收费":
        return "永久免费"  # 本体免费长期可用，高级功能收费另见收费情况
    if re.search(r"开源免费|免费开源|永久免费|长期免费", text):
        return "永久免费"
    if slug == "apple" and d.get("现价", "") == "免费" \
            and section == "testflight":
        return "未知（待核）"  # TF 名额制，免费性质判不准，不硬编

    # 6) 判不出 → 未知（待核）
    return "未知（待核）"
