"""Chinese lunar calendar (农历) for 1901-2099: conversion both ways, names and festivals.

INFO[y - 1900] describes lunar year y:
  bits 0-3   leap month (0 = none)
  bits 4-15  months 1..12, bit 15 = month 1: set = 30 days, clear = 29 days
  bit 16     the leap month has 30 days
Lunar 1901-01-01 is 1901-02-19. The table was generated from a standard Chinese lunisolar
calendar and checked against it for every day of 1901-2099 (tests spot-check festival dates).
"""

from __future__ import annotations

from datetime import date, timedelta

BASE = date(1901, 2, 19)
FIRST_YEAR, LAST_YEAR = 1901, 2099

INFO = [
    0x04ae0, 0x0a570, 0x054d5, 0x0d260, 0x0d950, 0x16554, 0x056a0, 0x09ad0, 0x055d2, 0x04ae0,
    0x0a5b6, 0x0a4d0, 0x0d250, 0x1d255, 0x0b540, 0x0d6a0, 0x0ada2, 0x095b0, 0x14977, 0x04970,
    0x0a4b0, 0x0b4b5, 0x06a50, 0x06d40, 0x1ab54, 0x02b60, 0x09570, 0x052f2, 0x04970, 0x06566,
    0x0d4a0, 0x0ea50, 0x16a95, 0x05ad0, 0x02b60, 0x186e3, 0x092e0, 0x1c8d7, 0x0c950, 0x0d4a0,
    0x1d8a6, 0x0b550, 0x056a0, 0x1a5b4, 0x025d0, 0x092d0, 0x0d2b2, 0x0a950, 0x0b557, 0x06ca0,
    0x0b550, 0x15355, 0x04da0, 0x0a5b0, 0x14573, 0x052b0, 0x0a9a8, 0x0e950, 0x06aa0, 0x0aea6,
    0x0ab50, 0x04b60, 0x0aae4, 0x0a570, 0x05260, 0x0f263, 0x0d950, 0x05b57, 0x056a0, 0x096d0,
    0x04dd5, 0x04ad0, 0x0a4d0, 0x0d4d4, 0x0d250, 0x0d558, 0x0b540, 0x0b6a0, 0x195a6, 0x095b0,
    0x049b0, 0x0a974, 0x0a4b0, 0x0b27a, 0x06a50, 0x06d40, 0x0af46, 0x0ab60, 0x09570, 0x04af5,
    0x04970, 0x064b0, 0x074a3, 0x0ea50, 0x06b58, 0x05ac0, 0x0ab60, 0x096d5, 0x092e0, 0x0c960,
    0x0d954, 0x0d4a0, 0x0da50, 0x07552, 0x056a0, 0x0abb7, 0x025d0, 0x092d0, 0x0cab5, 0x0a950,
    0x0b4a0, 0x0baa4, 0x0ad50, 0x055d9, 0x04ba0, 0x0a5b0, 0x15176, 0x052b0, 0x0a930, 0x07954,
    0x06aa0, 0x0ad50, 0x05b52, 0x04b60, 0x0a6e6, 0x0a4e0, 0x0d260, 0x0ea65, 0x0d530, 0x05aa0,
    0x076a3, 0x096d0, 0x04afb, 0x04ad0, 0x0a4d0, 0x1d0b6, 0x0d250, 0x0d520, 0x0dd45, 0x0b5a0,
    0x056d0, 0x055b2, 0x049b0, 0x0a577, 0x0a4b0, 0x0aa50, 0x1b255, 0x06d20, 0x0ada0, 0x14b63,
    0x09370, 0x049f8, 0x04970, 0x064b0, 0x168a6, 0x0ea50, 0x06b20, 0x1a6c4, 0x0aae0, 0x092e0,
    0x0d2e3, 0x0c960, 0x0d557, 0x0d4a0, 0x0da50, 0x05d55, 0x056a0, 0x0a6d0, 0x055d4, 0x052d0,
    0x0a9b8, 0x0a950, 0x0b4a0, 0x0b6a6, 0x0ad50, 0x055a0, 0x0aba4, 0x0a5b0, 0x052b0, 0x0b273,
    0x06930, 0x07337, 0x06aa0, 0x0ad50, 0x14b55, 0x04b60, 0x0a570, 0x054e4, 0x0d260, 0x0e968,
    0x0d520, 0x0daa0, 0x16aa6, 0x056d0, 0x04ae0, 0x0a9d4, 0x0a4d0, 0x0d150, 0x0f252,
]

MONTHS = ["正", "二", "三", "四", "五", "六", "七", "八", "九", "十", "冬", "腊"]
DAY_TENS = ["初", "十", "廿", "三"]
DIGITS = ["", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]
ZODIAC = "鼠牛虎兔龙蛇马羊猴鸡狗猪"
STEMS = "甲乙丙丁戊己庚辛壬癸"
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"

LUNAR_FESTIVALS = {(1, 1): "春节", (1, 15): "元宵节", (2, 2): "龙抬头", (5, 5): "端午节", (7, 7): "七夕",
                   (7, 15): "中元节", (8, 15): "中秋节", (9, 9): "重阳节", (12, 8): "腊八节", (12, 23): "北方小年"}
SOLAR_FESTIVALS = {(1, 1): "元旦", (2, 14): "情人节", (3, 8): "妇女节", (5, 1): "劳动节", (6, 1): "儿童节",
                   (10, 1): "国庆节", (12, 25): "圣诞节"}


def leap_month(y: int) -> int:
    return INFO[y - FIRST_YEAR] & 0xF


def month_days(y: int, m: int, leap: bool = False) -> int:
    info = INFO[y - FIRST_YEAR]
    if leap:
        return 30 if info & 0x10000 else 29
    return 30 if info & (0x10000 >> m) else 29


def year_days(y: int) -> int:
    total = sum(month_days(y, m) for m in range(1, 13))
    return total + (month_days(y, leap_month(y), True) if leap_month(y) else 0)


def _check(y: int) -> None:
    if not FIRST_YEAR <= y <= LAST_YEAR:
        raise ValueError(f"农历只支持 {FIRST_YEAR}-{LAST_YEAR} 年")


def to_lunar(d: date) -> tuple[int, int, int, bool]:
    """(lunar year, month, day, is leap month) of a solar date."""
    offset = (d - BASE).days
    if offset < 0:
        raise ValueError("农历只支持 1901-02-19 以后的日期")
    y = FIRST_YEAR
    while y <= LAST_YEAR and offset >= year_days(y):
        offset -= year_days(y)
        y += 1
    _check(y)
    lm = leap_month(y)
    for m in range(1, 13):
        n = month_days(y, m)
        if offset < n:
            return y, m, offset + 1, False
        offset -= n
        if m == lm:
            n = month_days(y, m, True)
            if offset < n:
                return y, m, offset + 1, True
            offset -= n
    raise ValueError("日期超出范围")


def to_solar(y: int, m: int, d: int, leap: bool = False) -> date:
    """Solar date of a lunar date. A day 30 that the month doesn't have becomes day 29;
    a leap month the year doesn't have becomes the ordinary month."""
    _check(y)
    if not 1 <= m <= 12 or not 1 <= d <= 30:
        raise ValueError("农历月份是 1-12，日是 1-30")
    if leap and leap_month(y) != m:
        leap = False
    offset = sum(year_days(yy) for yy in range(FIRST_YEAR, y))
    lm = leap_month(y)
    for mm in range(1, m):
        offset += month_days(y, mm)
        if mm == lm:
            offset += month_days(y, mm, True)
    if leap:
        offset += month_days(y, m)
    d = min(d, month_days(y, m, leap))
    return BASE + timedelta(days=offset + d - 1)


def day_name(d: int) -> str:
    if d == 10:
        return "初十"
    if d == 20:
        return "二十"
    if d == 30:
        return "三十"
    return DAY_TENS[d // 10] + DIGITS[d % 10]


def month_name(m: int, leap: bool = False) -> str:
    return ("闰" if leap else "") + MONTHS[m - 1] + "月"


def year_name(y: int) -> str:
    return f"{STEMS[(y - 4) % 10]}{BRANCHES[(y - 4) % 12]}年（{ZODIAC[(y - 4) % 12]}年）"


def festivals(d: date) -> list[str]:
    y, m, day, leap = to_lunar(d)
    out = []
    if not leap and (m, day) in LUNAR_FESTIVALS:
        out.append(LUNAR_FESTIVALS[(m, day)])
    if not leap and m == 12 and day == month_days(y, 12):
        out.append("除夕")
    if (d.month, d.day) in SOLAR_FESTIVALS:
        out.append(SOLAR_FESTIVALS[(d.month, d.day)])
    return out


def describe(d: date) -> str:
    """e.g. "农历冬月初五" (with festivals)."""
    y, m, day, leap = to_lunar(d)
    s = f"农历{month_name(m, leap)}{day_name(day)}"
    f = festivals(d)
    return s + (f"，{'、'.join(f)}" if f else "")
