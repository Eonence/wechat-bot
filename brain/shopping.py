"""Shopping questions: which sites to search in which country, plus weekly supermarket
catalogues where a site lists them as structured data.

Prices and deals are local, so the bot searches the shops and deal sites of the country the
person lives in (known from long-term memory; otherwise it asks). SITES goes into the system
prompt; the model adds site:<domain> to its searches.

Weekly catalogues: salefinder.com.au lists the official weekly catalogues of the big
supermarkets with region-correct prices (robots.txt allows everything; the region is the
`postcodeId` cookie the site's own location picker sets). Product pages of the shops
themselves are rendered in the browser and often block scripts, so catalogues are more
reliable than searching. More catalogue sources can be added next to it.
"""

from __future__ import annotations

import gzip
import html
import json
import re
import threading
import time
import urllib.error
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
import urllib.request

# Country / region -> shops, price comparison and deal sites. Keep it short: it is sent with
# every request.
SITES = {
    "中国大陆": "smzdm.com（什么值得买，优惠信息）、jd.com、tmall.com、taobao.com、pinduoduo.com、manmanbuy.com（历史价格）",
    "香港": "price.com.hk（比价）、wellcome.com.hk（惠康）、parknshop.com（百佳）",
    "台湾": "feebee.com.tw（比价）、24h.pchome.com.tw、momoshop.com.tw、pxmart.com.tw（全联）",
    "新加坡": "fairprice.com.sg、shopee.sg、lazada.sg",
    "日本": "kakaku.com（価格.com）、tokubai.co.jp（超市传单）、amazon.co.jp、rakuten.co.jp",
    "韩国": "danawa.com、enuri.com、coupang.com",
    "美国": "slickdeals.net、amazon.com、walmart.com、target.com、costco.com",
    "加拿大": "redflagdeals.com、flipp.com（超市传单）、walmart.ca、amazon.ca",
    "英国": "hotukdeals.com、pricespy.co.uk、trolley.co.uk（超市比价）、tesco.com",
    "德国": "mydealz.de、idealo.de、geizhals.de、kaufda.de（超市传单）",
    "法国": "dealabs.com、idealo.fr、ledenicheur.fr、bonial.fr（超市传单）",
    "澳大利亚": "ozbargain.com.au、salefinder.com.au（超市每周目录）、staticice.com.au",
    "新西兰": "pricespy.co.nz、priceme.co.nz、cheapies.nz",
}


# Everyday local information per country: returned by the local_sites tool when a question
# needs it, so the system prompt stays short.
GUIDE = {
    "中国大陆": {
        "购物比价": "smzdm.com（什么值得买，优惠爆料）、jd.com、tmall.com、taobao.com、pinduoduo.com、suning.com、vip.com（唯品会）",
        "历史价格": "manmanbuy.com（慢慢买）、gwdang.com（购物党）",
        "数码和汽车": "zol.com.cn（中关村在线）、autohome.com.cn（汽车之家）、dongchedi.com（懂车帝）",
        "外卖、餐厅、本地生活": "dianping.com（大众点评）、meituan.com（美团）",
        "天气": "weather.com.cn（中国天气网）、nmc.cn（中央气象台）",
        "油价": "国家发改委 ndrc.gov.cn 发布调价；搜“今日油价 城市名”",
        "出行": "12306.cn（火车票）、ctrip.com（携程）、qunar.com（去哪儿）、variflight.com（航班动态）、amap.com（高德地图）",
        "快递": "kuaidi100.com（快递查询）",
        "政务": "gov.cn（放假安排、政策）、si.12333.gov.cn（社保）、chinatax.gov.cn（个税）、nia.gov.cn（出入境、护照）",
        "看病": "haodf.com（好大夫在线）、dxy.cn（丁香医生）",
        "租房买房": "ke.com（贝壳）、lianjia.com、anjuke.com、ziroom.com（自如）",
        "二手": "goofish.com（闲鱼）、zhuanzhuan.com（转转）、58.com",
        "招聘": "zhipin.com（BOSS 直聘）、zhaopin.com、51job.com、liepin.com",
        "电影演出": "maoyan.com（猫眼）、damai.cn（大麦）",
        "汇率和理财": "boc.cn（中国银行外汇牌价）、eastmoney.com（东方财富）",
        "学历考试": "chsi.com.cn（学信网）",
        "经验和口碑": "xiaohongshu.com（小红书）、zhihu.com（知乎）、douban.com（豆瓣）",
        "提示": "这些网站很多是动态页面或要登录，web_fetch 常打不开：优先看搜索结果的摘要，或者什么值得买、知乎这类文章页；"
                "用中文关键词搜，带上城市名。放假安排以国务院办公厅的通知为准。",
    },
    "香港": {
        "购物比价": "price.com.hk、hktvmall.com、wellcome.com.hk、parknshop.com",
        "天气": "hko.gov.hk", "交通": "mtr.com.hk、td.gov.hk", "油价": "consumer.org.hk（油价比较）",
        "政府服务": "gov.hk", "租屋买楼": "28hse.com、squarefoot.com.hk", "二手": "carousell.com.hk",
        "招聘": "hk.jobsdb.com", "餐厅": "openrice.com",
    },
    "台湾": {
        "购物比价": "feebee.com.tw、24h.pchome.com.tw、momoshop.com.tw、pxmart.com.tw",
        "天气": "cwa.gov.tw", "交通": "railway.gov.tw、thsrc.com.tw", "油价": "cpc.com.tw",
        "政府服务": "gov.tw", "租屋": "591.com.tw", "二手": "tw.carousell.com", "招聘": "104.com.tw",
    },
    "新加坡": {
        "购物比价": "fairprice.com.sg、shopee.sg、lazada.sg", "天气": "weather.gov.sg", "交通": "lta.gov.sg",
        "油价": "motorist.sg", "政府服务": "gov.sg", "租房买房": "propertyguru.com.sg", "二手": "carousell.sg",
        "招聘": "mycareersfuture.gov.sg", "中文新闻": "zaobao.com.sg",
    },
    "日本": {
        "购物比价": "kakaku.com、tokubai.co.jp（超市传单）、amazon.co.jp、rakuten.co.jp",
        "天气": "jma.go.jp、tenki.jp", "交通": "jorudan.co.jp、navitime.co.jp", "油价": "gogo.gs",
        "租房": "suumo.jp", "二手": "jp.mercari.com", "餐厅": "tabelog.com",
    },
    "韩国": {
        "购物比价": "danawa.com、enuri.com、coupang.com", "天气": "weather.go.kr", "交通": "korail.com",
        "油价": "opinet.co.kr", "租房": "zigbang.com", "二手": "daangn.com", "招聘": "saramin.co.kr",
    },
    "美国": {
        "购物比价": "slickdeals.net、amazon.com、walmart.com、target.com、costco.com、flipp.com（超市传单）",
        "天气": "weather.gov", "油价": "gasbuddy.com", "政府服务": "usa.gov", "租房买房": "zillow.com、apartments.com",
        "二手": "craigslist.org、offerup.com", "招聘": "indeed.com", "餐厅": "yelp.com",
    },
    "加拿大": {
        "购物比价": "redflagdeals.com、flipp.com（超市传单）、walmart.ca、amazon.ca、costco.ca",
        "天气": "weather.gc.ca", "油价": "gasbuddy.com", "政府服务": "canada.ca", "租房": "rentals.ca",
        "二手": "kijiji.ca", "招聘": "jobbank.gc.ca",
    },
    "英国": {
        "购物比价": "hotukdeals.com、pricespy.co.uk、trolley.co.uk（超市比价）、tesco.com",
        "天气": "metoffice.gov.uk", "油价": "petrolprices.com", "交通": "nationalrail.co.uk、tfl.gov.uk",
        "政府服务": "gov.uk", "租房买房": "rightmove.co.uk、zoopla.co.uk", "二手": "gumtree.com、ebay.co.uk",
        "招聘": "indeed.co.uk", "电费燃气": "uswitch.com",
    },
    "德国": {
        "购物比价": "mydealz.de、idealo.de、geizhals.de、kaufda.de（超市传单）", "天气": "dwd.de",
        "油价": "clever-tanken.de", "交通": "bahn.de", "租房": "immobilienscout24.de", "二手": "kleinanzeigen.de",
        "招聘": "stepstone.de",
    },
    "法国": {
        "购物比价": "dealabs.com、idealo.fr、ledenicheur.fr、bonial.fr（超市传单）", "天气": "meteofrance.com",
        "油价": "prix-carburants.gouv.fr", "交通": "sncf-connect.com", "政府服务": "service-public.fr",
        "租房、二手": "leboncoin.fr、seloger.com", "招聘": "francetravail.fr",
    },
    "澳大利亚": {
        "超市": "用 shop_catalogues 查 Coles、Woolworths、IGA 的每周特价目录；aldi.com.au（Special Buys）",
        "百货、电器": "kmart.com.au、bigw.com.au、target.com.au、jbhifi.com.au、thegoodguys.com.au、harveynorman.com.au、"
                     "officeworks.com.au（这些里有目录的也能用 shop_catalogues 查）",
        "五金家居": "bunnings.com.au、ikea.com/au", "药房": "chemistwarehouse.com.au、priceline.com.au",
        "酒": "danmurphys.com.au、bws.com.au", "优惠和比价": "ozbargain.com.au、staticice.com.au（电子产品比价）、getprice.com.au",
        "油价": "petrolspy.com.au，各州政府的油价网站（如 fuelcheck.nsw.gov.au、fuelwatch.wa.gov.au）",
        "天气": "bom.gov.au、willyweather.com.au", "电费燃气比较": "energymadeeasy.gov.au",
        "公共交通": "transportnsw.info、ptv.vic.gov.au、translink.com.au、transperth.wa.gov.au、adelaidemetro.com.au、"
                   "metrotas.com.au、transport.act.gov.au",
        "政府服务": "servicesaustralia.gov.au（Centrelink、Medicare）、my.gov.au、ato.gov.au（税务）、immi.homeaffairs.gov.au（签证）",
        "租房买房": "realestate.com.au、domain.com.au、flatmates.com.au", "二手": "gumtree.com.au、Facebook Marketplace",
        "招聘": "seek.com.au", "邮政、邮编": "auspost.com.au", "看病": "healthdirect.gov.au",
        "中文资讯": "sbs.com.au/language/chinese",
    },
    "新西兰": {
        "购物比价": "pricespy.co.nz、priceme.co.nz、cheapies.nz、woolworths.co.nz、paknsave.co.nz、newworld.co.nz",
        "天气": "metservice.com", "油价": "gaspy.nz", "政府服务": "govt.nz", "租房、二手": "trademe.co.nz",
        "招聘": "seek.co.nz",
    },
}
ALIASES = {
    "中国": "中国大陆", "大陆": "中国大陆", "china": "中国大陆", "hong kong": "香港", "hk": "香港",
    "taiwan": "台湾", "台灣": "台湾", "singapore": "新加坡", "japan": "日本", "korea": "韩国", "south korea": "韩国",
    "usa": "美国", "us": "美国", "united states": "美国", "america": "美国", "canada": "加拿大",
    "uk": "英国", "united kingdom": "英国", "britain": "英国", "england": "英国", "germany": "德国",
    "france": "法国", "australia": "澳大利亚", "澳洲": "澳大利亚", "au": "澳大利亚",
    "new zealand": "新西兰", "nz": "新西兰",
}


def local_sites(country: str) -> dict:
    key = (country or "").strip()
    key = ALIASES.get(key.lower(), key)
    if key not in GUIDE:
        return {"country": country, "note": "没有这个国家或地区的网站列表：直接搜索，把城市和国家写进搜索词。",
                "known": list(GUIDE)}
    return {"country": key, "sites": GUIDE[key],
            "how": "搜索时在搜索词里加 site:域名 只搜那个网站；和城市有关的把城市名也写进去。"}


def prompt_rules() -> str:
    sites = "\n".join(f"  {k}：{v}" for k, v in SITES.items())
    return ("- 问商品价格、打折、哪里买便宜时，按对方住的国家或地区，优先搜当地的网站（在搜索词里加 site:域名 就只搜那个网站）。"
            "对方住在哪里看长期记忆里记的地址；不知道又需要知道时，先问一句对方在哪个城市。价格用当地货币写清楚（比如 4.50 澳元、"
            "$4.50 USD），不要只写“元”“块”。\n"
            f"{sites}\n"
            "- 问油价、电费、公共交通、租房、二手、找工作、政府服务、当地中文资讯这类当地生活的事时，先用 local_sites "
            "拿到对方所在国家的常用网站，再去搜。\n"
            "- 有商家特价目录可查的地方，问超市或连锁店的特价、打折、半价时先用 shop_catalogues，比搜索准；"
            "目录里没有的再联网搜。\n"
            "- 网店和超市的商品页大多是动态页面，web_fetch 常常抓不到价格；查打折时优先找特价目录、比价网站和优惠信息网站。\n")


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
SALEFINDER = "https://salefinder.com.au"
CATALOGUE_TTL = 6 * 3600          # re-check which catalogue is current
PAGE_DELAY = 0.4                  # between page requests: be gentle
MAX_PAGES = 40
MAX_RESULTS = 30

# Our category ids -> Salefinder's category names (last part of the item's category path,
# e.g. food-and-beverage/groceries/fruit-and-vegetables).
CATEGORIES = {
    "fruit-veg": {"fruit-and-vegetables"},
    "meat-seafood": {"meat", "seafood"},
    "dairy": {"dairy"},
    "deli": {"deli-and-chilled"},
    "bakery": {"bakery"},
    "pantry": {"canned-and-packet-food", "baking", "cooking-seasoning-and-gravy", "condiments", "breakfast-foods",
               "jams-and-spreads", "health-foods"},
    "snacks": {"confectionery", "biscuits-and-snacks"},
    "drinks": {"drinks"},
    "frozen": {"frozen-food", "desserts"},
    "health-beauty": {"toiletries", "beauty", "health-and-wellbeing"},
    "household": {"household-cleaning", "papergoods-wraps-and-bags", "home-and-outdoor", "stationery-and-media",
                  "clothing"},
    "baby": {"baby"},
    "pet": {"pet-care"},
    "liquor": {"beer-wine-and-spirit"},
}

# Listed first when no category is asked for ("what's half price this week?" means food, mostly).
FOOD = set().union(*(CATEGORIES[c] for c in ("fruit-veg", "meat-seafood", "dairy", "deli", "bakery", "pantry",
                                              "snacks", "drinks", "frozen")))

_lock = threading.Lock()
_catalogues: dict[tuple, dict] = {}    # (store, location id) -> {"id", "valid", "items", "checked", "used"}
_locations: dict[str, tuple[str, str]] = {}   # what they said -> (location id, place name)


class ShoppingError(Exception):
    pass


def _get(url: str, cookie: str = "") -> str:
    headers = {"User-Agent": UA, "Accept-Encoding": "gzip", "Accept-Language": "en-AU,en;q=0.9"}
    if cookie:
        headers["Cookie"] = cookie
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=25) as r:
            body = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return body.decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as e:
        raise ShoppingError(f"{url.split('/')[2]} 打不开：{getattr(e, 'code', '') or e}") from e


def _text(s: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def _money(s: str) -> float | None:
    m = re.search(r"\$\s*(\d+(?:\.\d+)?)", s or "")
    return float(m.group(1)) if m else None


STATES = r"\b(NSW|VIC|QLD|SA|WA|TAS|NT|ACT|Australia)\b"


def resolve_location(text: str) -> tuple[str, str]:
    """Salefinder location id and display name for a suburb or postcode (e.g. "Newtown 2042")."""
    q = re.sub(STATES, " ", text or "", flags=re.I)
    q = " ".join(re.sub(r"[,，]", " ", q).split())
    if not q:
        raise ShoppingError("需要对方所在的郊区（英文）或邮编，长期记忆里没有的话先问对方")
    with _lock:
        if q.lower() in _locations:
            return _locations[q.lower()]
    postcode = re.search(r"\b\d{4}\b", q)
    name = re.sub(r"\b\d{4}\b", " ", q).strip()
    raw = _get(f"{SALEFINDER}/ajax/locationsearch?query={urllib.parse.quote(postcode.group(0) if postcode else name)}")
    try:
        data = json.loads(raw.strip().strip("()"))
    except ValueError as e:
        raise ShoppingError("查不到这个地区") from e
    sugg = data.get("suggestions") or []
    pick = None
    if name:   # prefer the exact suburb name (with that postcode, when given)
        pick = next((s for s in sugg if s.get("value", "").upper().startswith(name.upper() + ",")), None)
    pick = pick or (sugg[0] if sugg else None)
    if not pick:
        raise ShoppingError(f"查不到「{text}」这个地区，换个郊区名或邮编试试")
    result = (str(pick["data"]), pick["value"].title())
    with _lock:
        _locations[q.lower()] = result
    return result

# ---------------------------------------------------------------- Salefinder catalogues

# What people call a store -> Salefinder's name for it (its pages are /<name>-catalogue).
RETAILERS = {
    "coles": "Coles", "woolworths": "Woolworths", "woolies": "Woolworths", "iga": "IGA",
    "kmart": "Kmart", "big w": "Big-W", "bigw": "Big-W", "target": "Target",
    "bunnings": "Bunnings-Warehouse", "bunnings warehouse": "Bunnings-Warehouse",
    "officeworks": "Officeworks", "officemax": "OfficeMax",
    "dan murphys": "Dan-Murphys", "dans": "Dan-Murphys", "bws": "BWS",
    "priceline": "Priceline", "amcal": "Amcal", "good price pharmacy": "Good-Price-Pharmacy-Warehouse",
    "discount drug stores": "Discount-Drug-Stores", "pharmacy 4 less": "Pharmacy4Less",
    "pharmacy4less": "Pharmacy4Less", "your discount chemist": "Your-Discount-Chemist",
    "myer": "Myer", "david jones": "David-Jones", "best and less": "Best-and-Less",
    "bed bath n table": "Bed-Bath-N-Table", "pillow talk": "Pillow-Talk", "kitchen warehouse": "Kitchen-Warehouse",
    "amart": "Amart-Furniture", "amart furniture": "Amart-Furniture", "fantastic furniture": "Fantastic-Furniture",
    "spotlight": "Spotlight-Australia", "the reject shop": "The-Reject-Shop", "reject shop": "The-Reject-Shop",
    "cheap as chips": "Cheap-as-Chips", "toymate": "Toymate", "baby bunting": "BabyBunting",
    "supercheap auto": "Supercheap-Auto", "supercheap": "Supercheap-Auto", "autobarn": "Autobarn",
    "bcf": "BCF", "anaconda": "Anaconda", "betta": "Betta", "camera house": "Camera-House",
}
NAMES = {"Big-W": "Big W", "Bunnings-Warehouse": "Bunnings", "Dan-Murphys": "Dan Murphy's",
         "Good-Price-Pharmacy-Warehouse": "Good Price Pharmacy", "Spotlight-Australia": "Spotlight",
         "BabyBunting": "Baby Bunting", "Amart-Furniture": "Amart", "Best-and-Less": "Best & Less"}
GROCERS = {"Coles", "Woolworths", "IGA"}     # weekly main catalogue; "what's on special" = half price
MAX_STORES = 4
FRESH_DAYS = 45                              # older catalogues are year-round price lists, not specials
DATE = r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+\d{1,2}\s+[A-Z][a-z]{2}\s+\d{4}"


def resolve_store(name: str) -> str:
    key = " ".join(re.sub(r"['’.]", "", (name or "").lower()).replace("&", "and").replace("-", " ").split())
    if key in RETAILERS:
        return RETAILERS[key]
    if not key:
        raise ShoppingError("要说是哪家店")
    return "-".join(w.capitalize() if not w.isupper() else w for w in (name or "").replace("&", "and").split())


def store_name(slug: str) -> str:
    return NAMES.get(slug, slug.replace("-", " "))


def _date(s: str):
    from datetime import datetime
    try:
        return datetime.strptime(" ".join(s.split()), "%a %d %b %Y").date()
    except ValueError:
        return None


def _current_catalogues(page: str, slug: str, today) -> list[tuple[str, str]]:
    """(list url, "Tue 8 Dec – Tue 22 Dec") of the catalogues to read, newest first."""
    seen, cats = set(), []
    for m in re.finditer(rf'href="(/{re.escape(slug)}-catalogue/([^"/]+)/(\d+)/)', page, re.I):
        path, name, cid = m.groups()
        if cid in seen:
            continue
        seen.add(cid)
        dates = re.findall(DATE, _text(page[m.end():m.end() + 900]))
        start, end = (_date(dates[0]), _date(dates[1])) if len(dates) >= 2 else (None, None)
        cats.append({"url": f"{SALEFINDER}{path}list", "name": name.lower(), "start": start, "end": end,
                     "valid": f"{dates[0].rsplit(' ', 1)[0]} – {dates[1].rsplit(' ', 1)[0]}" if start and end else ""})
    live = [c for c in cats if not c["start"] or (c["start"] <= today and (not c["end"] or c["end"] >= today))]
    if slug in GROCERS:
        # The weekly one ("weekly-catalogue-nsw", "coles-catalogue-nsw-metro"), not liquor or one-offs.
        main = [c for c in live if "liquor" not in c["name"]
                and ("weekly" in c["name"] or f"{slug.lower()}-catalogue" in c["name"])]
        live = main[:1] or live[:1]
    else:
        fresh = [c for c in live if c["start"] and (today - c["start"]).days <= FRESH_DAYS]
        live = sorted(fresh, key=lambda c: c["start"], reverse=True)[:3]
    return [(c["url"], c["valid"]) for c in live]


def _parse_catalogue_page(page: str, store: str) -> list[dict]:
    items = []
    for block in page.split('<div class="item-landscape">')[1:]:
        name = re.search(r'class="item-name">\s*(.*?)\s*</a>', block, re.S)
        if not name:
            continue
        link = re.search(r'href="(/\d+/[^"]+)"', block)
        details = block[block.find("item-details"):]
        details = details[:details.find("more-info-button")] if "more-info-button" in details else details[:2000]
        price = re.search(r'<span class="price">\s*([^<]*?)\s*</span>', details)
        text = _text(details)
        nm = _text(name.group(1))
        deal = re.findall(r"(1/2 Price[^$]*?(?:Save \$\d+(?:\.\d+)?)?|Half Price|Save \$\d+(?:\.\d+)?|"
                          r"(?:Range )?was \$\d+(?:\.\d+)?|\d+ for \$\d+(?:\.\d+)?|Buy \d+[^.]{0,30}|\d+% off)", text)
        price_s = price.group(1).strip() if price else ""
        save = re.search(r"Save \$(\d+(?:\.\d+)?)", text)
        was = re.search(r"was \$(\d+(?:\.\d+)?)", text)
        now_v = _money(price_s)
        saving = float(save.group(1)) if save else (float(was.group(1)) - now_v if was and now_v else 0)
        items.append({
            "store": store, "name": nm, "price": price_s, "saving": round(max(saving, 0), 2),
            "deal": "；".join(dict.fromkeys(d.strip(" ,") for d in deal))[:80],
            "half": bool(re.search(r"1/2 Price|Half Price|50% off", text, re.I)),
            "category": "/".join(link.group(1).strip("/").split("/")[1:-2]) if link else "",
            "url": f"{SALEFINDER}{link.group(1)}" if link else "",
            "note": text.replace(nm, "", 1).strip()[:100],
        })
    return items


def _catalogue(slug: str, loc: str) -> dict:
    from datetime import date
    now = time.time()
    key = (slug.lower(), loc)
    with _lock:
        cur = _catalogues.get(key)
        if cur and now - cur["checked"] < CATALOGUE_TTL:
            cur["used"] = now
            return cur
    page = _get(f"{SALEFINDER}/{slug}-catalogue", f"postcodeId={loc}")
    cats = _current_catalogues(page, slug, date.today())
    if not cats:
        raise ShoppingError(f"{store_name(slug)} 现在没有特价目录（或者这个地区没有）")
    ident = tuple(u for u, _ in cats)
    if cur and cur["id"] == ident:
        cur["checked"] = cur["used"] = now
        return cur
    items, seen, pages = [], set(), 0
    for url, _ in cats:
        for n in range(1, MAX_PAGES + 1):
            if pages >= MAX_PAGES:
                break
            page = _get(url if n == 1 else f"{url}?qs={n},,,,", f"postcodeId={loc}")
            pages += 1
            new = [it for it in _parse_catalogue_page(page, store_name(slug)) if (it["name"], it["price"]) not in seen]
            if not new:
                break
            seen.update((it["name"], it["price"]) for it in new)
            items.extend(new)
            time.sleep(PAGE_DELAY)
    data = {"id": ident, "slug": slug, "valid": "；".join(v for _, v in cats if v), "items": items,
            "checked": now, "used": now}
    with _lock:
        _catalogues[key] = data
    return data


# ---------------------------------------------------------------- the tool

def _match(it: dict, words: list[str], category: str | None, half: bool) -> bool:
    if half and not it["half"]:
        return False
    hay = f"{it['name']} {it.get('note', '')}".lower()
    # Whole words from their start ("apple" finds "Apples", "cola" does not find "Chocolate").
    if words and not any(re.search(rf"(?<![a-z]){re.escape(w)}", hay) for w in words):
        return False
    if category and (it["category"] or "").rsplit("/", 1)[-1] not in CATEGORIES[category]:
        return False
    return True


def search(location: str, stores=None, keyword: str = "", category: str = "any",
           half_price_only: bool = False) -> dict:
    """Catalogue specials near `location` (suburb or postcode) at `stores` (names; default the
    two big supermarkets) matching the filters. keyword: English words, any of them may match."""
    if isinstance(stores, str):
        stores = [] if stores.lower() in ("", "both") else re.split(r"[,，、/]+", stores)
    slugs = list(dict.fromkeys(resolve_store(s) for s in (stores or []) if s.strip())) or ["Coles", "Woolworths"]
    if len(slugs) > MAX_STORES:
        raise ShoppingError(f"一次最多查 {MAX_STORES} 家店")
    loc_id, place = resolve_location(location)
    cat = None if category in ("any", "", None) else category
    if cat and cat not in CATEGORIES:
        raise ShoppingError(f"category 只能是 any 或 {', '.join(CATEGORIES)}")
    words = [w.lower() for w in re.split(r"[\s,，、/]+", keyword or "") if w]
    grocers = all(s in GROCERS for s in slugs)
    if grocers and not words and not cat and not half_price_only:
        half_price_only = True  # "what's on special" at a supermarket: the half-price ones

    found: list[dict] = []
    valid, errors, catalogue_pages = {}, [], {}
    # Read the catalogues at once when they aren't cached yet.
    with ThreadPoolExecutor(max_workers=len(slugs)) as pool:
        loaded = {s: pool.submit(_catalogue, s, loc_id) for s in slugs}
    for s in slugs:
        try:
            cat_data = loaded[s].result()
            valid[store_name(s)] = cat_data["valid"]
            if cat_data["id"]:
                catalogue_pages[store_name(s)] = cat_data["id"][0]
            seen = set()
            for it in cat_data["items"]:
                if _match(it, words, cat, half_price_only) and (it["name"], it["price"]) not in seen:
                    seen.add((it["name"], it["price"]))
                    found.append(it)
        except ShoppingError as e:
            errors.append(str(e))
    food_first = cat is None and grocers
    found.sort(key=lambda it: (not it["half"],
                               food_first and it["category"].rsplit("/", 1)[-1] not in FOOD,
                               -(it.get("saving") or 0)))
    out = {
        "region": place,
        "valid": valid,
        "matched": len(found),
        "source": "商家的特价目录（salefinder.com.au）",
        "items": [{k: v for k, v in it.items() if k in ("store", "name", "price", "deal", "half", "url") and v != ""}
                  for it in found[:MAX_RESULTS]],
        "catalogues": catalogue_pages,
    }
    if len(found) > MAX_RESULTS:
        out["more"] = f"还有 {len(found) - MAX_RESULTS} 件没列出，可以按分类或关键词缩小范围"
    if errors:
        out["errors"] = errors
    if not found:
        out["note"] = "目录里没找到。目录只有主推的特价，店里其他特价可能没收录，需要时再联网搜。"
    return out


def worker(log) -> None:
    """Refresh the catalogues people asked about in the last two weeks, so the next
    question is answered at once (the first one for a new area takes a minute)."""
    time.sleep(90)
    while True:
        with _lock:
            for k in [k for k, v in _catalogues.items() if time.time() - v.get("used", 0) > 14 * 86400]:
                del _catalogues[k]
            todo = [(v["slug"], k[1]) for k, v in _catalogues.items()]
            for v in _catalogues.values():
                v["checked"] = 0                                   # force a re-check
        for slug, loc in todo:
            try:
                _catalogue(slug, loc)
            except Exception as e:  # noqa: BLE001 - try again next round
                log(f"shopping: {store_name(slug)} catalogue for {loc} failed: {e}")
        time.sleep(CATALOGUE_TTL)
