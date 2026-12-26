import datetime
import hashlib
import html
import json
import os
import re
import ssl
import urllib.parse
import urllib.request

JST = datetime.timezone(datetime.timedelta(hours=9))
EVENTS_FILE = "events.json"

PATROL_TARGETS = [
    # 宮城・仙台
    {"area": "miyagi", "source": "せんだい旅日和", "url": "https://www.sentabi.jp/events/", "defaultCat": "祭り・伝統"},
    {"area": "miyagi", "source": "ウォーカープラス宮城", "url": "https://www.walkerplus.com/event_list/ar0204/", "defaultCat": "祭り・伝統"},
    {"area": "miyagi", "source": "宮城まるごと探訪", "url": "https://www.miyagi-kankou.or.jp/calendar/", "defaultCat": "祭り・伝統"},
    {"area": "miyagi", "source": "夢メッセみやぎ公式", "url": "https://www.yumemesse.or.jp/event/", "defaultCat": "車・バイク・レース"},
    {"area": "miyagi", "source": "スポーツランドSUGO公式", "url": "https://www.sportsland-sugo.co.jp/race/", "defaultCat": "車・バイク・レース"},
    {"area": "miyagi", "source": "Car Event NAVI宮城", "url": "https://careventnavi.jp/tag/%E5%AE%AE%E5%9F%8E%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "miyagi", "source": "仙台空港公式", "url": "https://www.sendai-airport.co.jp/news/", "defaultCat": "航空・空港"},
    {"area": "miyagi", "source": "仙台市天文台公式", "url": "https://www.sendai-astro.jp/event/", "defaultCat": "天文・季節"},
    # 近隣県・首都圏
    {"area": "kanto", "source": "幕張メッセ公式", "url": "https://www.m-messe.co.jp/event/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "東京ビッグサイト公式", "url": "https://www.bigsight.jp/visitor/event/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "モビリティリゾートもてぎ公式", "url": "https://www.mr-motegi.jp/event/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "富士スピードウェイ公式", "url": "https://www.fsw.tv/freeinfo/", "defaultCat": "車・バイク・レース"},
]


def now_jst():
    return datetime.datetime.now(JST)


def clean_text(s):
    if not s:
        return ""
    s = html.unescape(str(s))
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", s).strip()


def extract_ymd(val):
    if not val:
        return ""
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", str(val))
    if not m:
        return ""
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def extract_time(start_val, end_val):
    ms = re.search(r"T(\d{2}:\d{2})", str(start_val or ""))
    me = re.search(r"T(\d{2}:\d{2})", str(end_val or ""))
    if ms and me:
        return f"{ms.group(1)}〜{me.group(1)}"
    if ms:
        return f"{ms.group(1)}〜"
    return "時間は公式参照"


def fetch_html(url, max_bytes=None):
    ctx = ssl.create_default_context()
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
            "Accept-Language": "ja,en-US;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=12, context=ctx) as res:
        raw = res.read(max_bytes) if max_bytes else res.read()
        charset = res.headers.get_content_charset() or "utf-8"
        try:
            return raw.decode(charset, errors="ignore")
        except LookupError:
            return raw.decode("utf-8", errors="ignore")


def fetch_events_from_page(target):
    results = []
    page_html = fetch_html(target["url"])
    pattern = re.compile(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        re.IGNORECASE | re.DOTALL,
    )
    for m in pattern.finditer(page_html):
        raw_json = m.group(1).strip()
        try:
            parsed = json.loads(raw_json)
        except Exception:
            continue

        if isinstance(parsed, list):
            nodes = parsed
        elif isinstance(parsed, dict) and isinstance(parsed.get("@graph"), list):
            nodes = parsed["@graph"]
        else:
            nodes = [parsed]

        for node in nodes:
            if not isinstance(node, dict):
                continue
            t = node.get("@type", "")
            t_str = ",".join(t) if isinstance(t, list) else str(t)
            if "Event" not in t_str:
                continue

            title = clean_text(node.get("name", ""))
            start = extract_ymd(node.get("startDate"))
            end = extract_ymd(node.get("endDate")) or start
            if not title or not start:
                continue

            img = ""
            img_node = node.get("image")
            if isinstance(img_node, str):
                img = img_node
            elif isinstance(img_node, list) and img_node:
                first = img_node[0]
                img = first if isinstance(first, str) else (first.get("url", "") if isinstance(first, dict) else "")
            elif isinstance(img_node, dict):
                img = img_node.get("url", "")

            loc = node.get("location")
            venue = ""
            if isinstance(loc, dict):
                addr = loc.get("address")
                locality = addr.get("addressLocality", "") if isinstance(addr, dict) else ""
                venue = clean_text(loc.get("name") or locality)
            elif isinstance(loc, list) and loc and isinstance(loc[0], dict):
                venue = clean_text(loc[0].get("name", ""))

            ev_url = urllib.parse.urljoin(target["url"], str(node.get("url") or target["url"]))
            img_url = urllib.parse.urljoin(target["url"], img) if img else ""

            results.append({
                "area": target["area"],
                "title": title,
                "url": ev_url,
                "source": target["source"],
                "category": target["defaultCat"],
                "startDate": start,
                "endDate": end,
                "time": extract_time(node.get("startDate"), node.get("endDate")),
                "deadline": "",
                "venue": venue or "会場は公式ページ参照",
                "desc": clean_text(node.get("description", ""))[:95],
                "img": img_url,
            })

    return results[:30]


def fetch_og_image(page_url):
    try:
        head = fetch_html(page_url, max_bytes=45000)
    except Exception:
        return ""

    patterns = [
        r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
        r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']twitter:image["\']',
    ]
    for pat in patterns:
        m = re.search(pat, head, re.IGNORECASE)
        if m:
            candidate = html.unescape(m.group(1).strip())
            if candidate and not candidate.startswith("data:"):
                return urllib.parse.urljoin(page_url, candidate)
    return ""


def normalize_and_classify(raw):
    title = clean_text(raw.get("title", ""))
    start = raw.get("startDate", "")
    if not title or not start:
        return None

    combined = f"{title} {raw.get('desc', '')}"
    if re.search(r"(商談会|業者向け|関係者限定|BtoB|会員限定練習|中古車フェア|大商談会)", combined, re.IGNORECASE):
        return None

    text = f"{title} {raw.get('desc', '')} {raw.get('venue', '')}".lower()

    cat = raw.get("category") or "祭り・伝統"
    if re.search(r"(ドローン|uav|drone)", text):
        cat = "ドローン"
    elif re.search(r"(super gt|スーパーフォーミュラ|オートサロン|モーターショー|カスタムカー|バイク|二輪|ロードレース|モトクロス|sugo|もてぎ|富士スピードウェイ|honda|日産|トヨタ|ミーティング|サーキット|旧車|スーパーカー)", text):
        cat = "車・バイク・レース"
    elif re.search(r"(航空祭|ブルーインパルス|空港|基地|駐屯地|飛行機|ヘリ|航空機)", text):
        cat = "航空・空港"
    elif re.search(r"(cp\+|カメラ|写真|レンズ|撮影|イルミネーション|ページェント|ガジェット|ceatec)", text):
        cat = "撮影・写真"
    elif re.search(r"(建築|見学会|一般公開|バックヤード|メディアテーク|ダム|橋梁)", text):
        cat = "建築・見学会"
    elif re.search(r"(天文|星空|観望会|桜|紅葉|花火)", text):
        cat = "天文・季節"
    elif re.search(r"(祭|まつり|初詣|除夜の鐘|どんと祭|初日の出|七夕)", text):
        cat = "祭り・伝統"

    is_illum_only = bool(re.search(r"(イルミネーション|ライトアップ|ページェント)", text)) and not bool(
        re.search(r"(ドローン|航空|レース|モーター|初詣)", text)
    )

    is_rec = False
    rec_reason = raw.get("recReason", "")

    if not is_illum_only:
        axis = 0
        if re.search(r"(車|カスタム|モーター|レース|サーキット|gt|honda)", text):
            axis += 1
        if re.search(r"(バイク|二輪|モトクロス|ロードレース)", text):
            axis += 1
        if re.search(r"(ドローン|drone)", text):
            axis += 1
        if re.search(r"(カメラ|写真|cp\+|ガジェット)", text):
            axis += 1

        if axis >= 2:
            is_rec = True
            rec_reason = rec_reason or "趣味の軸が複数同時に集まる高マッチ催事"
        elif re.search(r"(ドローンショー|drone show)", text):
            is_rec = True
            rec_reason = rec_reason or "注目のドローンショー開催機会"
        elif re.search(r"(航空祭|ブルーインパルス|基地.*公開|駐屯地.*公開|仙台空港.*初日の出|仙台空港祭)", text):
            is_rec = True
            rec_reason = rec_reason or "航空機・基地公開の重要撮影チャンス"
        elif re.search(r"(super gt|スーパーフォーミュラ|全日本ロードレース|東京オートサロン|モーターショー|東北カスタムカー|enjoy honda|honda thanks)", text):
            is_rec = True
            rec_reason = rec_reason or "外せない主要モータースポーツ・車イベント"
        elif re.search(r"(cp\+|ceatec|dig shibuya)", text):
            is_rec = True
            rec_reason = rec_reason or "カメラ・最新ガジェットの実機体験イベント"
        elif re.search(r"(除夜の鐘|初詣|どんと祭|初日の出)", text) and raw.get("area") == "miyagi":
            is_rec = True
            rec_reason = rec_reason or "年末年始の大切な節目・伝統行事"

    ev_id = raw.get("id") or ("ev_" + hashlib.md5(f"{title}{start}".encode("utf-8")).hexdigest()[:10])

    return {
        "id": ev_id,
        "area": raw.get("area") or "miyagi",
        "title": title,
        "url": raw.get("url") or "",
        "source": raw.get("source") or "公式サイト",
        "category": cat,
        "startDate": start,
        "endDate": raw.get("endDate") or start,
        "time": raw.get("time") or "時間は公式参照",
        "deadline": raw.get("deadline") or "",
        "venue": raw.get("venue") or "宮城県内",
        "desc": raw.get("desc") or "",
        "img": raw.get("img") or "",
        "isRec": is_rec,
        "recReason": rec_reason,
        "isIllumOnly": is_illum_only,
    }


def is_kanto_match(ev):
    text = f"{ev['title']} {ev['desc']} {ev['category']}".lower()
    return bool(re.search(r"(車|バイク|レース|モーター|オートサロン|ドローン|カメラ|cp\+|ガジェット|ceatec|航空|ブルーインパルス|もてぎ|富士スピードウェイ|honda|日産|建築)", text))


def get_core_official_events():
    return [
        {
            "area": "miyagi",
            "title": "SENDAI光のページェント 2026（定禅寺通）",
            "url": "https://sendaihikape.jp/",
            "source": "せんだい旅日和",
            "category": "撮影・写真",
            "startDate": "2026-12-04",
            "endDate": "2026-12-27",
            "time": "19:00〜22:00（土日18:00〜）",
            "deadline": "",
            "venue": "定禅寺通（仙台市青葉区）※周辺コインP利用",
            "desc": "ケヤキ並木の撮影機会。イルミネーション単独のため控えめ表示（撮影のついでにどうぞ）。",
            "img": "",
        },
        {
            "area": "miyagi",
            "title": "大崎八幡宮 除夜の鐘・初詣・松焚祭（どんと祭）",
            "url": "https://www.oosaki-hachiman.or.jp/",
            "source": "大崎八幡宮公式",
            "category": "祭り・伝統",
            "startDate": "2026-12-31",
            "endDate": "2027-01-03",
            "time": "23:30〜終日",
            "deadline": "",
            "venue": "大崎八幡宮（仙台市青葉区）※臨時Pあり",
            "desc": "国宝社殿での年末年始の節目。1/14は松焚祭（どんと祭）。",
            "img": "",
        },
        {
            "area": "miyagi",
            "title": "仙台空港 展望デッキ元旦早朝開放・初日の出",
            "url": "https://www.sendai-airport.co.jp/",
            "source": "仙台空港公式",
            "category": "航空・空港",
            "startDate": "2027-01-01",
            "endDate": "2027-01-01",
            "time": "06:00〜（詳細は公式確認）",
            "deadline": "",
            "venue": "仙台空港 展望デッキ（名取市）※空港P完備",
            "desc": "元旦の朝焼けと離発着機の撮影チャンス。車移動でアクセス良好。",
            "img": "",
        },
        {
            "area": "miyagi",
            "title": "仙台市天文台 冬の星空観望会",
            "url": "https://www.sendai-astro.jp/",
            "source": "仙台市天文台公式",
            "category": "天文・季節",
            "startDate": "2027-01-23",
            "endDate": "2027-01-23",
            "time": "19:00〜21:00",
            "deadline": "",
            "venue": "仙台市天文台（仙台市青葉区錦ケ丘）※無料P125台",
            "desc": "ひとみ望遠鏡での夜間観望会。駐車場から入口が近く歩行負担少なめ。",
            "img": "",
        },
        {
            "area": "miyagi",
            "title": "せんだいメディアテーク 建築見学・展示案内",
            "url": "https://www.smt.jp/",
            "source": "せんだいメディアテーク公式",
            "category": "建築・見学会",
            "startDate": "2027-02-14",
            "endDate": "2027-02-14",
            "time": "13:30〜15:30（未確認・公式参照）",
            "deadline": "事前申込制の場合あり",
            "venue": "せんだいメディアテーク（仙台市青葉区）※地下Pあり",
            "desc": "伊東豊雄設計のチューブ構造建築。見学会・一般公開の最新スケジュール確認用。",
            "img": "",
        },
        {
            "area": "miyagi",
            "title": "東北カスタムカーショー 2027 in 仙台（日程未確認・例年4月）",
            "url": "https://www.yumemesse.or.jp/",
            "source": "夢メッセみやぎ公式",
            "category": "車・バイク・レース",
            "startDate": "2027-04-17",
            "endDate": "2027-04-18",
            "time": "10:00〜17:00",
            "deadline": "",
            "venue": "夢メッセみやぎ（仙台市宮城野区）※大型無料Pあり",
            "desc": "東北最大級のカスタムカー展示会。屋内展示で天候に左右されず見学しやすい。",
            "img": "",
        },
        {
            "area": "miyagi",
            "title": "航空自衛隊 松島基地 航空祭 2027（例年8月末・詳細未確認）",
            "url": "https://www.mod.go.jp/asdf/matsushima/",
            "source": "松島基地公式",
            "category": "航空・空港",
            "startDate": "2027-08-29",
            "endDate": "2027-08-29",
            "time": "09:00〜15:00（予定）",
            "deadline": "駐車場抽選の有無は公式確認",
            "venue": "航空自衛隊 松島基地（東松島市）",
            "desc": "ブルーインパルスの地元展示飛行。超望遠での航空機撮影の最大イベント。",
            "img": "",
        },
        {
            "area": "miyagi",
            "title": "SUPER GT SUGOラウンド（日程詳細はSUGO公式確認）",
            "url": "https://www.sportsland-sugo.co.jp/",
            "source": "スポーツランドSUGO公式",
            "category": "車・バイク・レース",
            "startDate": "2027-09-18",
            "endDate": "2027-09-19",
            "time": "08:00〜16:30",
            "deadline": "場内駐車券の発売日要注意",
            "venue": "スポーツランドSUGO（村田町）※場内駐車場",
            "desc": "地元SUGOの看板レース。その他バイクレース・オーナーズミーティングも随時自動巡回。",
            "img": "",
        },
        {
            "area": "kanto",
            "title": "TOKYO AUTO SALON 2027（東京オートサロン）",
            "url": "https://www.tokyoautosalon.jp/",
            "source": "東京オートサロン公式",
            "category": "車・バイク・レース",
            "startDate": "2027-01-15",
            "endDate": "2027-01-17",
            "time": "09:00〜19:00（最終日18:00）",
            "deadline": "前売券販売中",
            "venue": "幕張メッセ 国際展示場（千葉市美浜区）",
            "desc": "国内最大級のカスタムカー・モーターショー。メーカー出展＆デモラン多数。",
            "img": "",
        },
        {
            "area": "kanto",
            "title": "CP+ 2027（カメラと写真映像のワールドプレミアショー）",
            "url": "https://www.cpplus.jp/",
            "source": "CP+公式",
            "category": "撮影・写真",
            "startDate": "2027-02-25",
            "endDate": "2027-02-28",
            "time": "10:00〜18:00",
            "deadline": "事前来場登録（無料）",
            "venue": "パシフィコ横浜（横浜市西区）",
            "desc": "SONY・シグマほか最新カメラ・レンズ・ドローン関連機材の実機体験イベント。",
            "img": "",
        },
        {
            "area": "kanto",
            "title": "モビリティリゾートもてぎ 主要レース・バイク＆イベント",
            "url": "https://www.mr-motegi.jp/",
            "source": "モビリティリゾートもてぎ公式",
            "category": "車・バイク・レース",
            "startDate": "2027-05-03",
            "endDate": "2027-05-04",
            "time": "09:30〜17:00",
            "deadline": "",
            "venue": "モビリティリゾートもてぎ（栃木県茂木町）※場内P充実",
            "desc": "車・バイクのレースやホンダ系イベント、コレクションホール見学をまとめて楽しめる拠点。",
            "img": "",
        },
    ]


def make_key(ev):
    t = re.sub(r"\s+", "", ev.get("title", ""))[:30]
    return f"{ev.get('area', '')}|{t}|{ev.get('startDate', '')}"


def main():
    prev_events = []
    if os.path.exists(EVENTS_FILE):
        try:
            with open(EVENTS_FILE, "r", encoding="utf-8") as f:
                old_data = json.load(f)
                prev_events = old_data.get("events", [])
        except Exception:
            prev_events = []

    prev_by_key = {make_key(ev): ev for ev in prev_events}
    collected = []

    for target in PATROL_TARGETS:
        try:
            items = fetch_events_from_page(target)
            print(f"[OK] {target['source']}: {len(items)}件")
            collected.extend(items)
        except Exception as err:
            print(f"[SKIP] {target['source']}: {err}")

    collected.extend(get_core_official_events())

    today_dt = now_jst().date()
    cutoff = (today_dt - datetime.timedelta(days=45)).isoformat()
    merged = {}

    for ev in prev_events:
        if ev.get("endDate", "") >= cutoff:
            merged[make_key(ev)] = ev

    for raw in collected:
        ev = normalize_and_classify(raw)
        if not ev:
            continue
        if ev["area"] == "kanto" and not is_kanto_match(ev):
            continue
        k = make_key(ev)
        old = merged.get(k) or prev_by_key.get(k)
        if old and not ev["img"] and old.get("img"):
            ev["img"] = old["img"]
        merged[k] = ev

    final_list = list(merged.values())

    og_count = 0
    for ev in final_list:
        if not ev["img"] and ev["url"] and og_count < 30:
            img_url = fetch_og_image(ev["url"])
            if img_url:
                ev["img"] = img_url
            og_count += 1

    final_list.sort(key=lambda x: x.get("startDate", ""))

    output = {
        "lastUpdated": now_jst().strftime("%Y/%m/%d %H:%M"),
        "count": len(final_list),
        "events": final_list,
    }
    with open(EVENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"保存完了: {len(final_list)}件")


if __name__ == "__main__":
    main()
# === ここまで貼り付いていればOK ===
