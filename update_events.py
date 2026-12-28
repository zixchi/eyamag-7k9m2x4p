from collections import Counter, defaultdict
import datetime
import hashlib
import html
import json
import os
import re
import ssl
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

JST = datetime.timezone(datetime.timedelta(hours=9))
EVENTS_FILE = "events.json"
IMG_CACHE_VER = 8  # 一覧カード画像を捨てない版（imgVer無し=新規収集は保持）
NEW_DAYS = 7  # firstSeenからこの日数未満（発見日含め7日間）を「新着」とする
FIRST_SEEN_SEED_DAYS_AGO = 8  # 初回導入時、既存イベントはこの日数前の日付でシードし新着にしない

PATROL_TARGETS = [
    # --- 宮城・仙台 ---
    {"area": "miyagi", "source": "ウォーカープラス宮城", "url": "https://www.walkerplus.com/event_list/ar0204/", "defaultCat": ""},
    {"area": "miyagi", "source": "せんだい旅日和", "url": "https://www.sentabi.jp/events", "defaultCat": ""},
    {"area": "miyagi", "source": "せんだい旅日和（展示会等）", "url": "https://www.sentabi.jp/events/exhibition", "defaultCat": ""},
    {"area": "miyagi", "source": "宮城まるごと探訪", "url": "https://www.miyagi-kankou.or.jp/calendar/", "defaultCat": ""},
    {"area": "miyagi", "source": "仙台つーしん", "url": "https://sendai-tushin.jp/category/event/", "defaultCat": ""},
    {"area": "miyagi", "source": "宮城県公式イベント情報", "url": "https://www.pref.miyagi.jp/event/", "defaultCat": ""},
    {"area": "miyagi", "source": "夢メッセみやぎ公式", "url": "https://www.yumemesse.or.jp/event/", "defaultCat": ""},
    {"area": "miyagi", "source": "仙台空港公式", "url": "https://www.sendai-airport.co.jp/news/", "defaultCat": "航空・空港"},
    {"area": "miyagi", "source": "Car Event NAVI宮城", "url": "https://careventnavi.jp/tag/%E5%AE%AE%E5%9F%8E%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "miyagi", "source": "CARJAM宮城", "url": "https://carjam.jp/event/miyagi/", "defaultCat": "車・バイク・レース"},
    {"area": "miyagi", "source": "スポーツランドSUGO公式", "url": "https://www.sportsland-sugo.co.jp/information/schedule/", "defaultCat": "車・バイク・レース"},
    {"area": "miyagi", "source": "仙台市天文台公式", "url": "https://www.sendai-astro.jp/event/", "defaultCat": "天文・季節"},
    {"area": "miyagi", "source": "陸上自衛隊東北方面隊公式", "url": "https://www.mod.go.jp/gsdf/neae/", "defaultCat": "航空・空港"},
    # --- 全国・広域から東北・関東を自動抽出（ドローン・航空） ---
    {"area": "auto", "source": "日本ドローンショー協会", "url": "https://droneshow.jp/events", "defaultCat": "ドローン"},
    {"area": "auto", "source": "航空自衛隊ブルーインパルス公式", "url": "https://www.mod.go.jp/asdf/event/cat-blue/", "defaultCat": "航空・空港"},
    {"area": "auto", "source": "航空自衛隊イベント一覧", "url": "https://www.mod.go.jp/asdf/event/list.html", "defaultCat": "航空・空港"},
    {"area": "auto", "source": "FlyTeam航空イベント", "url": "https://flyteam.jp/events/calendar", "defaultCat": "航空・空港"},
    # --- 近隣県（福島・山形・岩手・栃木等）＆首都圏 ---
    {"area": "kanto", "source": "東京ビッグサイト公式", "url": "https://www.bigsight.jp/visitor/event/", "defaultCat": ""},
    {"area": "kanto", "source": "幕張メッセ公式", "url": "https://www.m-messe.co.jp/event/", "defaultCat": ""},
    {"area": "kanto", "source": "モビリティリゾートもてぎ公式", "url": "https://www.mr-motegi.jp/event/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "富士スピードウェイ公式", "url": "https://www.fsw.tv/freeinfo/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "ウォーカープラス福島", "url": "https://www.walkerplus.com/event_list/ar0207/", "defaultCat": ""},
    {"area": "kanto", "source": "ウォーカープラス山形", "url": "https://www.walkerplus.com/event_list/ar0206/", "defaultCat": ""},
    {"area": "kanto", "source": "ウォーカープラス岩手", "url": "https://www.walkerplus.com/event_list/ar0203/", "defaultCat": ""},
    {"area": "kanto", "source": "Car Event NAVI福島", "url": "https://careventnavi.jp/tag/%E7%A6%8F%E5%B3%B6%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "Car Event NAVI山形", "url": "https://careventnavi.jp/tag/%E5%B1%B1%E5%BD%A2%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "Car Event NAVI岩手", "url": "https://careventnavi.jp/tag/%E5%B2%A9%E6%89%8B%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "CARJAM福島", "url": "https://carjam.jp/event/fukushima/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "CARJAM山形", "url": "https://carjam.jp/event/yamagata/", "defaultCat": "車・バイク・レース"},
    # --- 拡張: 近隣・首都圏の車イベント（趣味マッチ枠。後段で出典ごとに上限） ---
    {"area": "kanto", "source": "Car Event NAVI栃木", "url": "https://careventnavi.jp/tag/%E6%A0%83%E6%9C%A8%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "Car Event NAVI東京", "url": "https://careventnavi.jp/tag/%E6%9D%B1%E4%BA%AC%E9%83%BD/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "Car Event NAVI千葉", "url": "https://careventnavi.jp/tag/%E5%8D%83%E8%91%89%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "Car Event NAVI神奈川", "url": "https://careventnavi.jp/tag/%E7%A5%9E%E5%A5%88%E5%B7%9D%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "Car Event NAVI埼玉", "url": "https://careventnavi.jp/tag/%E5%9F%BC%E7%8E%89%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "Car Event NAVI茨城", "url": "https://careventnavi.jp/tag/%E8%8C%A8%E5%9F%8E%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "Car Event NAVI群馬", "url": "https://careventnavi.jp/tag/%E7%BE%A4%E9%A6%AC%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "Car Event NAVI青森", "url": "https://careventnavi.jp/tag/%E9%9D%92%E6%A3%AE%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "kanto", "source": "Car Event NAVI秋田", "url": "https://careventnavi.jp/tag/%E7%A7%8B%E7%94%B0%E7%9C%8C/", "defaultCat": "車・バイク・レース"},
    {"area": "miyagi", "source": "せんだい旅日和（スポーツ）", "url": "https://www.sentabi.jp/events/sports", "defaultCat": ""},
    {"area": "kanto", "source": "パシフィコ横浜公式", "url": "https://www.pacifico.co.jp/visitor/event", "defaultCat": ""},
    {"area": "kanto", "source": "東京ビッグサイト公式2", "url": "https://www.bigsight.jp/visitor/event/search.php?page=2", "defaultCat": ""},
    {"area": "kanto", "source": "東京ビッグサイト公式3", "url": "https://www.bigsight.jp/visitor/event/search.php?page=3", "defaultCat": ""},
]

def build_near_term_targets(today=None):
    """直近2か月の月別ページを自動生成（重要イベントの取りこぼし防止）。"""
    today = today or datetime.datetime.now(JST).date()
    months=[]
    y,m=today.year,today.month
    for i in range(4):
        months.append((y,m)); m+=1
        if m>12: y+=1; m=1
    targets=[]
    for (yy,mm) in months:
        targets += [
            {"area":"miyagi","source":f"ウォーカープラス仙台{mm}月","url":f"https://www.walkerplus.com/event_list/{mm:02d}/ar0204100/sendai/eg0000/","defaultCat":""},
            {"area":"miyagi","source":f"ウォーカープラス宮城{mm}月","url":f"https://www.walkerplus.com/event_list/{mm:02d}/ar0204/eg0000/","defaultCat":""},
            {"area":"miyagi","source":f"今日どこ宮城{mm}月","url":f"https://kyodoco.com/events/%E5%AE%AE%E5%9F%8E%E7%9C%8C/{mm}%E6%9C%88/","defaultCat":""},
            {"area":"kanto","source":f"今日どこ福島{mm}月","url":f"https://kyodoco.com/events/%E7%A6%8F%E5%B3%B6%E7%9C%8C/{mm}%E6%9C%88/","defaultCat":""},
            {"area":"kanto","source":f"今日どこ山形{mm}月","url":f"https://kyodoco.com/events/%E5%B1%B1%E5%BD%A2%E7%9C%8C/{mm}%E6%9C%88/","defaultCat":""},
            {"area":"kanto","source":f"今日どこ岩手{mm}月","url":f"https://kyodoco.com/events/%E5%B2%A9%E6%89%8B%E7%9C%8C/{mm}%E6%9C%88/","defaultCat":""},
            {"area":"kanto","source":f"今日どこ青森{mm}月","url":f"https://kyodoco.com/events/%E9%9D%92%E6%A3%AE%E7%9C%8C/{mm}%E6%9C%88/","defaultCat":""},
            {"area":"kanto","source":f"今日どこ秋田{mm}月","url":f"https://kyodoco.com/events/%E7%A7%8B%E7%94%B0%E7%9C%8C/{mm}%E6%9C%88/","defaultCat":""},
            {"area":"kanto","source":f"今日どこ栃木{mm}月","url":f"https://kyodoco.com/events/%E6%A0%83%E6%9C%A8%E7%9C%8C/{mm}%E6%9C%88/","defaultCat":""},
            {"area":"kanto","source":f"今日どこ東京{mm}月","url":f"https://kyodoco.com/events/%E6%9D%B1%E4%BA%AC%E9%83%BD/{mm}%E6%9C%88/","defaultCat":""},
            {"area":"kanto","source":f"今日どこ千葉{mm}月","url":f"https://kyodoco.com/events/%E5%8D%83%E8%91%89%E7%9C%8C/{mm}%E6%9C%88/","defaultCat":""},
            {"area":"kanto","source":f"今日どこ神奈川{mm}月","url":f"https://kyodoco.com/events/%E7%A5%9E%E5%A5%88%E5%B7%9D%E7%9C%8C/{mm}%E6%9C%88/","defaultCat":""},
            {"area":"miyagi","source":f"ウォーカープラス宮城{mm}月2","url":f"https://www.walkerplus.com/event_list/{mm:02d}/ar0204/eg0000/2.html","defaultCat":""},
            {"area":"kanto","source":f"ウォーカープラス福島{mm}月","url":f"https://www.walkerplus.com/event_list/{mm:02d}/ar0207/eg0000/","defaultCat":""},
            {"area":"kanto","source":f"ウォーカープラス山形{mm}月","url":f"https://www.walkerplus.com/event_list/{mm:02d}/ar0206/eg0000/","defaultCat":""},
            {"area":"kanto","source":f"ウォーカープラス岩手{mm}月","url":f"https://www.walkerplus.com/event_list/{mm:02d}/ar0203/eg0000/","defaultCat":""},
            {"area":"kanto","source":f"ウォーカープラス秋田{mm}月","url":f"https://www.walkerplus.com/event_list/{mm:02d}/ar0205/eg0000/","defaultCat":""},
            {"area":"kanto","source":f"ウォーカープラス青森{mm}月","url":f"https://www.walkerplus.com/event_list/{mm:02d}/ar0202/eg0000/","defaultCat":""},
            {"area":"kanto","source":f"ウォーカープラス東京{mm}月","url":f"https://www.walkerplus.com/event_list/{mm:02d}/ar0313/eg0000/","defaultCat":""},
            {"area":"kanto","source":f"ウォーカープラス千葉{mm}月","url":f"https://www.walkerplus.com/event_list/{mm:02d}/ar0312/eg0000/","defaultCat":""},
            {"area":"kanto","source":f"ウォーカープラス神奈川{mm}月","url":f"https://www.walkerplus.com/event_list/{mm:02d}/ar0314/eg0000/","defaultCat":""},
            {"area":"miyagi","source":f"夢メッセみやぎ公式{yy}-{mm:02d}","url":f"https://www.yumemesse.or.jp/event?target-date={yy}-{mm:02d}","defaultCat":""},
            {"area":"miyagi","source":f"宮城まるごと探訪{yy}{mm:02d}","url":f"https://www.miyagi-kankou.or.jp/calendar/?ymd={yy}{mm:02d}00&d=2","defaultCat":""},
        ]
    targets += [
        {"area":"miyagi","source":"鹽竈神社公式","url":"https://shiogamajinja.jp/","defaultCat":"祭り・伝統"},
        {"area":"miyagi","source":"竹駒神社公式","url":"https://takekomajinja.jp/","defaultCat":"祭り・伝統"},
        {"area":"miyagi","source":"大崎八幡宮公式","url":"https://www.oosaki-hachiman.or.jp/","defaultCat":"祭り・伝統"},
        {"area":"miyagi","source":"仙台空港公式（初日の出）","url":"https://www.sendai-airport.co.jp/service/smile-terrace.html","defaultCat":"航空・空港"},
        {"area":"kanto","source":"レッドクリフ公式","url":"https://redcliff-inc.co.jp/news/","defaultCat":"ドローン"},
        {"area":"kanto","source":"東京ビッグサイト公式（直近）","url":"https://www.bigsight.jp/visitor/event/","defaultCat":""},
        {"area":"kanto","source":"幕張メッセ公式（直近）","url":"https://www.m-messe.co.jp/event/","defaultCat":""},
    ]
    return targets

# === 趣味プロファイルから検索巡回を自動生成（手動ドメイン許可リストなし） ===
# 軸: 車・バイク / ドローン / カメラ撮影 / 航空 / 建築見学 / 祭り / 天文
# エリア: 宮城・仙台（本枠）/ 近隣県 / 首都圏（趣味マッチ枠）
TASTE_AREAS = [
    ("miyagi", "宮城", "宮城 OR 仙台"),
    ("kanto", "近隣県", "福島 OR 山形 OR 岩手 OR 青森"),
    ("kanto", "首都圏", "東京 OR 横浜 OR 幕張 OR 千葉 OR お台場"),
]
TASTE_CATEGORIES = [
    # (カテゴリ, 検索語, 対象エリア名。None=全エリア)
    ("車・バイク・レース", "モーターショー OR カスタムカー OR 車 イベント OR バイク イベント OR クラシックカー", None),
    ("ドローン", "ドローンショー OR ドローン イベント OR ドローン体験", None),
    ("撮影・写真", "カメラ イベント OR 写真展 OR 撮影会 OR フォトウォーク", None),
    ("航空・空港", "航空祭 OR ブルーインパルス OR 空港 イベント OR 飛行展示", None),
    ("建築・見学会", "建築 見学会 OR 建物 一般公開 OR 建造物 見学 OR 構造物 見学 OR オープンハウス OR 施設公開", None),
    ("祭り・伝統", "祭り 開催 OR 花火大会 OR どんと祭", ("宮城", "近隣県")),
    ("天文・季節", "星空 観望会 OR 天文台 イベント OR 桜まつり OR 紅葉まつり", ("宮城",)),
]


def build_rss_targets():
    targets = []
    for area, area_label, area_query in TASTE_AREAS:
        for cat, cat_query, only_areas in TASTE_CATEGORIES:
            if only_areas and area_label not in only_areas:
                continue
            targets.append({
                "area": area,
                "source": f"{cat}検索パトロール（{area_label}）",
                "query": f"({cat_query}) ({area_query}) 開催",
                "defaultCat": cat,
            })
    # 直近月を明示したクエリ（重要イベントは直近で拾う）
    today = datetime.datetime.now(JST).date(); y,m = today.year, today.month; month_labels=[]
    for i in range(3):
        month_labels.append(f"{y}年{m}月"); m+=1
        if m>12: y+=1; m=1
    near_terms = [
        ("miyagi","祭り・伝統","仙台初売り OR どんと祭 OR 松焚祭 OR 初詣 OR 除夜の鐘 OR 初日の出 OR SENDAI Bright-Nights"),
        ("miyagi","祭り・伝統","初日の出 宮城"),
        ("miyagi","祭り・伝統","初詣 宮城 神社"),
        ("miyagi","祭り・伝統","どんと祭 宮城"),
        ("miyagi","祭り・伝統","宮城 祭り OR 仙台 祭り OR 冬まつり OR 雪まつり"),
        ("miyagi","車・バイク・レース","夢メッセ イベント OR 仙台 モーターショー OR カスタムカー 宮城"),
        ("miyagi","撮影・写真","仙台 写真展 OR カメラ イベント 宮城 OR イルミネーション 仙台"),
        ("miyagi","建築・見学会","仙台 建築 見学会 OR 夢メッセ 建築 OR 建造物 見学 宮城 OR インフラ 見学 宮城"),
        ("kanto","ドローン","ドローンショー 東京 OR ドローンショー 横浜 OR ドローンショー お台場 OR レッドクリフ"),
        ("kanto","車・バイク・レース","東京オートサロン OR モーターショー 東京 OR カスタムカー 幕張"),
        ("kanto","撮影・写真","カメラ イベント 東京 OR 写真展 東京 OR CP+"),
        ("kanto","建築・見学会","建築 見学会 東京 OR 建物 一般公開 東京 OR 建造物 見学 東京 OR オープンハウス 東京"),
        ("kanto","航空・空港","航空祭 OR ブルーインパルス OR 空港 イベント 羽田 OR 成田"),
        ("kanto","祭り・伝統","どんと祭 福島 OR どんと祭 山形 OR 雪まつり 東北 OR 冬まつり 東北"),
    ]
    for area,cat,terms in near_terms:
        for label in month_labels:
            targets.append({"area":area,"source":f"直近検索（{label}）","query":f"({terms}) {label} 開催","defaultCat":cat})
    return targets


RSS_TARGETS = build_rss_targets()

SYNONYM_MAP = [
    (r"tokyo\s*auto\s*salon", "東京オートサロン"),
    (r"japan\s*drone", "ジャパンドローン"),
    (r"super\s*gt", "スーパーgt"),
    (r"super\s*formula", "スーパーフォーミュラ"),
    (r"enjoy\s*honda", "エンジョイホンダ"),
    (r"honda\s*racing\s*thanks\s*day", "ホンダサンクスデー"),
    (r"cp\s*\+|cpplus|シーピープラス", "cp+"),
    (r"sendai\s*光のページェント|仙台光のページェント", "sendai光のページェント"),
    (r"drone\s*show", "ドローンショー"),
    (r"motogp|モトgp", "motogp"),
]

KEY_TOPICS = [
    "東京オートサロン", "ドローンショー", "ジャパンドローン", "cp+", "ceatec",
    "松島基地", "三沢基地", "入間基地", "霞目駐屯地", "仙台空港祭", "仙台七夕",
    "青葉まつり", "どんと祭", "松焚祭", "光のページェント", "東北カスタムカー",
    "スーパーgt", "スーパーフォーミュラ", "ロボテスフェスタ", "エンジョイホンダ",
    "東京モーターサイクルショー", "高畠クラシックカー", "東北絆まつり",
]
PLACE_TOKENS = [
    "お台場", "幕張", "横浜", "仙台", "松島", "名取", "村田", "sugo",
    "もてぎ", "富士", "木更津", "ドイツ村", "ビッグサイト", "夢メッセ",
    "南相馬", "高畠", "二本松", "エビス", "三沢", "入間", "大崎八幡宮", "塩竈",
]

VENUE_PLACEHOLDERS = {"", "会場は公式ページ参照", "会場は出典記事参照", "宮城県内"}

SOURCE_DEFAULT_VENUES = {
    "夢メッセみやぎ公式": "夢メッセみやぎ（仙台市宮城野区）",
    "スポーツランドSUGO公式": "スポーツランドSUGO（宮城県村田町）",
    "仙台空港公式": "仙台空港（宮城県名取市）",
    "仙台市天文台公式": "仙台市天文台（仙台市青葉区錦ケ丘）",
    "幕張メッセ公式": "幕張メッセ（千葉市美浜区）",
    "東京ビッグサイト公式": "東京ビッグサイト（東京都江東区）",
    "モビリティリゾートもてぎ公式": "モビリティリゾートもてぎ（栃木県茂木町）",
    "富士スピードウェイ公式": "富士スピードウェイ（静岡県小山町）",
}

KNOWN_VENUES = [
    (r"幕張メッセ", "幕張メッセ（千葉市美浜区）"),
    (r"東京ビッグサイト|ビッグサイト", "東京ビッグサイト（東京都江東区）"),
    (r"パシフィコ横浜", "パシフィコ横浜（横浜市西区）"),
    (r"お台場海浜公園|お台場", "お台場海浜公園周辺（東京都港区）"),
    (r"みなとみらい|横浜臨港パーク", "横浜みなとみらい周辺（横浜市西区）"),
    (r"東京ドイツ村", "東京ドイツ村（千葉県袖ケ浦市）"),
    (r"夢メッセみやぎ|夢メッセ", "夢メッセみやぎ（仙台市宮城野区）"),
    (r"スポーツランド\s*SUGO|SUGO", "スポーツランドSUGO（宮城県村田町）"),
    (r"モビリティリゾートもてぎ|ツインリンクもてぎ|もてぎ", "モビリティリゾートもてぎ（栃木県茂木町）"),
    (r"富士スピードウェイ", "富士スピードウェイ（静岡県小山町）"),
    (r"エビスサーキット", "エビスサーキット（福島県二本松市）"),
    (r"福島ロボットテストフィールド|ロボテス", "福島ロボットテストフィールド（福島県南相馬市）"),
    (r"仙台空港", "仙台空港（宮城県名取市）"),
    (r"松島基地", "航空自衛隊 松島基地（宮城県東松島市）"),
    (r"霞目駐屯地", "陸上自衛隊 霞目駐屯地（仙台市若林区）"),
    (r"三沢基地", "航空自衛隊 三沢基地（青森県三沢市）"),
    (r"入間基地", "航空自衛隊 入間基地（埼玉県狭山市）"),
    (r"百里基地", "航空自衛隊 百里基地（茨城県小美玉市）"),
    (r"厚木基地|厚木航空施設", "厚木航空施設（神奈川県綾瀬市）"),
    (r"定禅寺通|光のページェント", "定禅寺通（仙台市青葉区）"),
    (r"勾当台公園|市民広場", "勾当台公園・市民広場（仙台市青葉区）"),
    (r"大崎八幡宮", "大崎八幡宮（仙台市青葉区）"),
    (r"せんだいメディアテーク|メディアテーク", "せんだいメディアテーク（仙台市青葉区）"),
    (r"仙台市天文台", "仙台市天文台（仙台市青葉区錦ケ丘）"),
    (r"仙台国際センター", "仙台国際センター（仙台市青葉区）"),
    (r"ゼビオアリーナ仙台", "ゼビオアリーナ仙台（仙台市太白区）"),
    (r"七北田公園", "七北田公園（仙台市泉区）"),
    (r"塩竈港|マリンゲート塩釜|塩竈みなと祭", "塩竈港周辺・マリンゲート塩釜（宮城県塩竈市）"),
    (r"松島海岸|松島ハーバーライト|瑞巌寺", "松島海岸周辺（宮城県松島町）"),
    (r"高畠町|高畠クラシックカー", "山形県高畠町（昭和縁結び通り周辺）"),
    (r"仙台駅|アエル|AER", "仙台駅周辺（仙台市青葉区）"),
    (r"秋保", "秋保温泉周辺（仙台市太白区）"),
]

FOREIGN_DOMAIN_RE = re.compile(
    r"(japan-guide\.com|gaijinpot|tokyocheapo|japantravel\.com|visitjapan|matcha-jp\.com/en|/en/|/english/)",
    re.IGNORECASE,
)

EXCLUDE_EVENT_RE = re.compile(
    r"(商談会|業者向け|関係者限定|BtoB|会員限定練習|中古車|大商談会|"
    r"合同説明会|就活|就職|看護セミナー|ポケモン|脱出ゲーム|謎解き|かき小屋|牡蠣小屋|"
    r"アザラシ|ペンギン|水族館.*企画|スイーツ|物産展|婚活|フリーマーケット|フリマ|"
    r"事故|脱線|運転再開|運行再開|駐車場案内|案内図|特別販売会|日常試乗|試乗会|試乗車|福祉まつり|障害者記念|交流イベント|展示即売会|セミナー|イベント\\d+選|おすすめイベント\\d+選|決算セール|音楽フェス|アイドル|ライブハウス|"
    r"ミュージカル|落語|フィギュア展|アニメ展|コスプレ|マルシェ|骨董市|いちご狩り|"
    r"化粧品|コスメ|cosme|美容展|ビューティーワールド|ファッションワールド)",
    re.IGNORECASE,
)

# --- 住まい・住宅系イベントの除外（2026-12-29 本人指示） ---
# 「住まい絡みはいらない。興味あるのは住宅じゃなくて構造物とかビルとか建造物」
# 住宅販売・リフォーム博・注文住宅/ハウスメーカー相談等は落とし、
# 建築・建造物・構造物の見学/一般公開（文化財建築、建築祭、タワー・
# スタジアム・インフラ見学等）は、タイトルに住宅/マンションの語があっても残す。
# 判定はタイトル中心。会場名（マイホームプラザ等の住宅展示場）で開かれる
# 車・祭り等のイベントを巻き込まないため、会場・説明文だけでは落とさない。
HOUSING_SALES_RE = re.compile(
    r"(リフォーム|注文住宅|ハウスメーカー|モデルルーム|モデルハウス|"
    r"住宅展示場|ハウジングプラザ|住宅販売|マンション販売|分譲マンション|"
    r"分譲住宅|建売|不動産販売|不動産相談|不動産フェア|家づくり|"
    r"住まい博|住まいの[^、。]{0,12}博|住宅フェア|住まいフェア|住まいのフェア|"
    r"新築[^、。]{0,8}(フェア|相談|販売|見学)|住宅ローン|間取り相談|"
    r"住宅相談|住まい相談|住まいの相談|マイホーム(フェア|相談|購入)|"
    r"工務店[^、。]{0,8}(相談|フェア)|リノベーション(相談|フェア)|"
    r"外壁塗装(相談|フェア)|賃貸(フェア|相談)|空き家(相談|フェア)|"
    r"housing[-_ ]?(fair|expo)|home[-_ ]?renovation)",
    re.IGNORECASE,
)
HOUSING_GENERIC_RE = re.compile(
    r"(住まい|住宅|マンション|一戸建て|戸建て|新築|不動産|賃貸|空き家|リノベーション)"
)
# 構造物・建築としての見学であることがタイトルから明らかなもの
STRUCTURE_VIEWING_RE = re.compile(
    r"(建築祭|建築ツアー|建築見学|建築ガイド|建物(公開|見学|ツアー|一般公開)|"
    r"建造物|構造物|構造見学|構造ツアー|文化財|歴史的建造物|名建築|"
    r"一般公開|特別公開|インフラ(ツアー|見学)|ダム(見学|ツアー|公開)|"
    r"橋梁|スタジアム(ツアー|見学)|タワー(見学|ツアー|展望)|工場見学|"
    r"旧[^、。]{0,16}(住宅|邸|家)[^、。]{0,8}(公開|見学)|"
    r"(建築|建物|設計)[^、。]{0,12}オープンハウス|"
    r"オープンハウス[^、。]{0,12}(建築|建物|設計))"
)
# 住宅展示場等の会場名だけが住まい系で、主題が別趣味のものは残す
OTHER_TOPIC_RE = re.compile(
    r"(クルマ|車|バイク|ドローン|航空|飛行機|祭り|まつり|花火|写真|カメラ|"
    r"はたらく|働く|消防|レース|モーター|クラシックカー)"
)


def is_housing_event(ev):
    """住宅販売・リフォーム等の住まい系イベントなら True。
    建築・建造物・構造物の見学/公開は、住宅/マンションの語があっても False。"""
    title = str(ev.get("title", "") or "")
    desc = str(ev.get("desc", "") or "")
    if not title:
        return False
    viewing = bool(STRUCTURE_VIEWING_RE.search(title))
    # 販売・リフォーム系の強い語はタイトルにあれば見学会形式でも落とす
    # （モデルハウス見学会・注文住宅見学会・新築住宅見学会等）。
    # ただし会場名（住宅展示場等）だけで主題が車・祭り等なら残す。
    if HOUSING_SALES_RE.search(title):
        venue_only = not re.search(
            r"(リフォーム|注文住宅|ハウスメーカー|モデルルーム|モデルハウス|"
            r"住宅販売|マンション販売|分譲|建売|家づくり|住まい博|住宅フェア|"
            r"住まいフェア|住宅相談|住まい相談)", title)
        if venue_only and OTHER_TOPIC_RE.search(title):
            return False
        return True
    # 住宅/マンション等の一般語は、構造物・建築見学の文脈でなければ落とす
    if HOUSING_GENERIC_RE.search(title) and not viewing:
        return True
    # 説明文に販売・リフォーム系の強い語があり、タイトルがフェア/博/相談会
    # 形式のもの（タイトルだけでは住まい系と分からない博覧会等）も落とす。
    # 建築見学の説明に住宅の語が出るだけのものは巻き込まない。
    if not viewing and HOUSING_SALES_RE.search(desc) and re.search(
            r"(フェア|博覧会|大博|相談会|展示会|見学会)", title):
        if OTHER_TOPIC_RE.search(title):
            return False
        return True
    return False


MIYAGI_RE = re.compile(
    r"(宮城|仙台|名取|東松島|松島|村田|多賀城|石巻|塩竈|塩釜|利府|気仙沼|大崎|栗原|白石|角田|登米|"
    r"SUGO|夢メッセ|霞目|仙台空港)",
    re.IGNORECASE,
)
NEIGHBOR_KANTO_RE = re.compile(
    r"(福島|南相馬|いわき|郡山|二本松|エビス|山形|高畠|天童|岩手|盛岡|青森|三沢|秋田|"
    r"東京|千葉|幕張|木更津|成田|羽田|神奈川|横浜|川崎|厚木|横須賀|お台場|埼玉|入間|"
    r"茨城|百里|栃木|もてぎ|茂木|宇都宮|群馬|静岡|富士|御殿場|新潟|関東|北関東|東北)",
    re.IGNORECASE,
)
BAD_IMG_RE = re.compile(
    r"(logo|ロゴ|%e3%83%ad%e3%82%b4|icon|favicon|sprite|spacer|blank|no[_-]?image|noimg|dummy|arrow|"
    r"btn_|button|loading|1x1|pixel|facebook\.com/tr|doubleclick|banner|sponsor|"
    r"/ad/|/ads/|ad_|pr_|cosme|beauty|fashion|omiyage|gourmet|food|goods|souvenir|recommend[-_]?image|shop[-_]?image|"
    r"\.svg(\?|$)|\.ico(\?|$)|googleusercontent\.com/proxy)",
    re.IGNORECASE,
)
COMMON_IMG_RE = re.compile(
    r"(cocoon|wp-content/themes/|default[-_]?img|no[-_]?image|noimg|"
    r"ogp[-_]?default|site[-_]?ogp|share[-_]?img|site[-_]?img|avatar|author|"
    r"placeholder|screenshot|stock[-_]?photo)",
    re.IGNORECASE,
)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ja,en-US;q=0.8",
}


def now_jst():
    return datetime.datetime.now(JST)


def clean_text(s):
    if not s:
        return ""
    s = html.unescape(str(s))
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", s).strip()


def truncate_ja(text, max_len=82):
    t = clean_text(text)
    if len(t) <= max_len:
        return t
    cut = t[:max_len]
    for sep in ("。", "！", "!", "？", "?"):
        idx = cut.rfind(sep)
        if idx >= int(max_len * 0.45):
            return cut[: idx + 1]
    for sep in ("、", "・", " ", "／"):
        idx = cut.rfind(sep)
        if idx >= int(max_len * 0.55):
            return cut[:idx].rstrip("、・ ／") + "…"
    return cut.rstrip("、・ ／") + "…"


def norm_title_for_dedup(title):
    s = unicodedata.normalize("NFKC", clean_text(title)).lower()
    s = re.sub(r"[\(（【\[].*?[\)）】\]]", "", s)
    for pat, rep in SYNONYM_MAP:
        s = re.sub(pat, rep, s, flags=re.I)
    s = re.sub(r"20[2-3]\d年?", "", s)
    s = re.sub(r"令和\d+年?", "", s)
    s = re.sub(r"[\s\-_‐―〜~・,，.。!！?？:：/／]+", "", s)
    return s


def extract_signature_tokens(ev):
    raw = unicodedata.normalize(
        "NFKC", f"{ev.get('title', '')} {ev.get('venue', '')} {ev.get('desc', '')}"
    ).lower()
    for pat, rep in SYNONYM_MAP:
        raw = re.sub(pat, rep, raw, flags=re.I)
    topics = {t for t in KEY_TOPICS if t in raw}
    places = {p for p in PLACE_TOKENS if p in raw}
    return topics, places


def is_listing_url(url):
    if not url:
        return True
    u = url.split("?")[0].split("#")[0].rstrip("/")
    if re.search(r"/(event|events|calendar|schedule|event_list|freeinfo|news|exhibition)$", u, re.I):
        return True
    if re.search(r"/(tag|category|author|page)/", u + "/", re.I):
        return True
    return False


def is_calendar_url(url):
    """Googleカレンダー追加リンクか。タイトルのリンク先にしてはいけない。"""
    return bool(url) and "calendar.google.com" in str(url)


def detail_url_from_calendar(url):
    """カレンダー追加リンクの details 内「詳しくは：」「公式の案内：」から詳細URLを取り出す。"""
    try:
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(str(url)).query)
        details = (qs.get("details") or [""])[0]
    except Exception:
        return ""
    for label in ("詳しくは", "公式の案内", "公式案内", "詳細"):
        m = re.search(label + r"[：:]\s*(https?://\S+)", details)
        if m:
            return m.group(1).rstrip("）)。、")
    m = re.search(r"https?://[^\s]+", details)
    return m.group(0).rstrip("）)。、") if m else ""


def fix_event_url(url):
    """カレンダー追加リンクが入っていたらイベント詳細URLへ差し替える。"""
    url = str(url or "")
    if is_calendar_url(url):
        return detail_url_from_calendar(url)
    return url


def canonical_img_key(url):
    """クエリ文字列・フラグメント・スキームを除去して重複判定用のキーを作る"""
    if not url:
        return ""
    u = html.unescape(str(url)).strip().split("#")[0].split("?")[0].rstrip("/").lower()
    u = re.sub(r"^https?://", "", u)
    # WordPressのサイズ違い（-1024x682 / -300x200 / -scaled）は同一画像として扱う
    u = re.sub(r"-(\d+x\d+|scaled)(\.[a-z0-9]+)$", r"\2", u)
    return u




def is_common_or_bad_image(url, alt_text=""):
    if not url:
        return True
    u = str(url).strip()
    if not re.match(r"^https?://", u, re.IGNORECASE):
        return True
    if BAD_IMG_RE.search(u) or COMMON_IMG_RE.search(u):
        return True
    if alt_text and re.search(r"(広告|スポンサー|バナー|コスメ|化粧|美容|ファッション|ロゴ|logo)", alt_text, re.I):
        return True
    return False


def infer_venue(title, desc, current_venue, source, area):
    cur = clean_text(current_venue)
    if cur and cur not in VENUE_PLACEHOLDERS:
        return cur
    blob = f"{clean_text(title)} {clean_text(desc)}"
    m = re.search(r"(?:開催会場|開催場所|会場|場所)[：:\s]+([^\n。・]{3,38})", blob)
    if m:
        cand = re.sub(r"(?:にて開催|で開催|ほか|など).*$", "", m.group(1)).strip("  「」【】()")
        if len(cand) >= 2 and cand not in VENUE_PLACEHOLDERS:
            return cand
    for pat, label in KNOWN_VENUES:
        if re.search(pat, blob, re.IGNORECASE):
            return label
    if source in SOURCE_DEFAULT_VENUES:
        return SOURCE_DEFAULT_VENUES[source]
    m_pref = re.search(
        r"(宮城県|仙台市|名取市|東松島市|松島町|塩竈市|村田町|福島県|山形県|岩手県|青森県|栃木県|茨城県|千葉県|東京都|神奈川県|埼玉県|静岡県)[^\s、。・]{0,8}",
        blob,
    )
    if m_pref:
        loc = re.sub(r"(?:にて開催|で開催|に開催|での|で).*$", "", m_pref.group(0)).strip()
        if loc:
            return f"{loc}（詳細会場は公式確認）"
    return "宮城県内（詳細会場は公式確認）" if area == "miyagi" else "会場は公式ページ参照"


def decode_bytes(raw, header_charset=None):
    candidates = []
    if header_charset:
        candidates.append(header_charset)
    head_ascii = raw[:2048].decode("ascii", errors="ignore")
    m = re.search(r'charset=["\']?([a-zA-Z0-9_-]+)', head_ascii, re.IGNORECASE)
    if m:
        candidates.append(m.group(1))
    candidates.extend(["utf-8", "cp932", "euc-jp"])
    for enc in candidates:
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")


def fetch_html(url, max_bytes=None, timeout=8):
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as res:
        try:
            raw = res.read(max_bytes) if max_bytes else res.read()
        except Exception as e:
            raw = getattr(e, "partial", b"") or b""
            if not raw:
                raise
        return decode_bytes(raw, res.headers.get_content_charset())


def normalize_image_url(url):
    if not url:
        return ""
    u = html.unescape(str(url).strip())
    if not u.startswith("http://"):
        return u
    https_u = "https://" + u[7:]
    try:
        ctx = ssl.create_default_context()
        req = urllib.request.Request(https_u, method="HEAD", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=3, context=ctx) as res:
            if res.status < 400:
                return https_u
    except Exception:
        pass
    return u


def pick_img_src(img_tag, base_url):
    if not img_tag:
        return ""
    alt_text = clean_text(img_tag.get("alt", ""))
    for attr in ("width", "height"):
        val = img_tag.get(attr)
        if val and str(val).isdigit() and int(val) < 60:
            return ""
    for attr in ("data-src", "data-lazy-src", "data-original", "data-srcset", "srcset", "src"):
        val = img_tag.get(attr)
        if not val:
            continue
        raw_url = str(val).strip()
        if attr.endswith("srcset"):
            cands = []
            for part in raw_url.split(","):
                bits = part.strip().split()
                if not bits:
                    continue
                w = 0
                if len(bits) > 1 and bits[1].endswith("w") and bits[1][:-1].isdigit():
                    w = int(bits[1][:-1])
                cands.append((w, bits[0]))
            raw_url = max(cands)[1] if cands else ""
        if not raw_url or raw_url.startswith("data:"):
            continue
        full = urllib.parse.urljoin(base_url, raw_url)
        if not is_common_or_bad_image(full, alt_text):
            return full
    return ""


def extract_venue_from_soup(soup):
    if soup is None:
        return ""
    for tr in soup.find_all("tr"):
        th = tr.find("th")
        td = tr.find("td")
        if th and td:
            k = clean_text(th.get_text(" ", strip=True))
            if re.match(r"^(会場|開催会場|開催場所|場所|開催地)$", k):
                v = clean_text(td.get_text(" ", strip=True))
                if 2 <= len(v) <= 55:
                    return v
    for dt in soup.find_all("dt"):
        k = clean_text(dt.get_text(" ", strip=True))
        if re.match(r"^(会場|開催会場|開催場所|場所|開催地)$", k):
            dd = dt.find_next_sibling("dd")
            if dd:
                v = clean_text(dd.get_text(" ", strip=True))
                if 2 <= len(v) <= 55:
                    return v
    return ""


def fetch_detail_info(page_url, need_img=True, need_venue=False):
    result = {"img": "", "venue": ""}
    if not page_url or FOREIGN_DOMAIN_RE.search(page_url) or is_listing_url(page_url):
        return result
    try:
        page_html = fetch_html(page_url, max_bytes=300000, timeout=10)
    except Exception:
        return result

    if BeautifulSoup is None:
        if need_img:
            m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', page_html, re.I)
            if m:
                full = urllib.parse.urljoin(page_url, html.unescape(m.group(1).strip()))
                if not is_common_or_bad_image(full):
                    result["img"] = normalize_image_url(full)
        return result

    soup = BeautifulSoup(page_html, "html.parser")

    if need_venue:
        v = extract_venue_from_soup(soup)
        if v:
            result["venue"] = v

    if need_img:
        is_root = urllib.parse.urlparse(page_url).path in ("", "/")
        if not is_root:
            for box in soup.select("article, .event-detail, .entry-content, .post-content, .mv, .hero, main"):
                for img in box.find_all("img"):
                    if img.find_parent(["header", "footer", "nav", "aside"]):
                        continue
                    src = pick_img_src(img, page_url)
                    if src and not is_common_or_bad_image(src, img.get("alt", "")):
                        result["img"] = normalize_image_url(src)
                        return result
        meta_cands = []
        for prop in ("og:image", "og:image:secure_url"):
            tag = soup.find("meta", attrs={"property": re.compile(f"^{prop}$", re.I)})
            if tag and tag.get("content"):
                meta_cands.append(tag["content"])
        tag = soup.find("meta", attrs={"name": re.compile(r"^twitter:image(:src)?$", re.I)})
        if tag and tag.get("content"):
            meta_cands.append(tag["content"])
        tag = soup.find("link", attrs={"rel": re.compile(r"image_src", re.I)})
        if tag and tag.get("href"):
            meta_cands.append(tag["href"])
        for cand in meta_cands:
            full = urllib.parse.urljoin(page_url, html.unescape(str(cand).strip()))
            if not is_common_or_bad_image(full):
                result["img"] = normalize_image_url(full)
                return result
        if is_root:
            # og:imageが無い公式トップはメインビジュアル系の最初の大きめ画像を使う
            for box in soup.select(".mv, .hero, .main-visual, .mainvisual, .keyvisual, .slider, .swiper, main"):
                for img in box.find_all("img"):
                    if img.find_parent(["header", "footer", "nav", "aside"]):
                        continue
                    src = pick_img_src(img, page_url)
                    if src and not is_common_or_bad_image(src, img.get("alt", "")):
                        result["img"] = normalize_image_url(src)
                        return result

    return result


def extract_ymd(val):
    if not val:
        return ""
    m = re.search(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})", str(val))
    if not m:
        return ""
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return ""


def explicit_plain_years(text):
    """タイトル等の明示年（2026年 / Championship 2026 等）を返す。
    2026-27シーズン・2026年度・2026〜2027 のような年度/シーズン/期間表記は除く
    （翌年開催でも正しいため）。"""
    years = []
    for m in re.finditer(r"(20\d\d)(?!\d)", str(text or "")):
        tail = str(text)[m.end():m.end()+8]
        if re.match(r"\s*(?:[-〜~～]\s*(?:20)?\d{2}\b|年度|シーズン|年シーズン)", tail):
            continue
        years.append(int(m.group(1)))
    return years


def parse_date_range_from_text(text, today_dt, ref_dt=None):
    if not text:
        return "", ""
    s = clean_text(text)

    def make_date(y, m, d):
        try:
            return datetime.date(y, m, d)
        except ValueError:
            return None

    def infer_year(m, d):
        # ニュース記事（ref_dt=公開日）では公開日を基準に年を決める。
        # 過去記事の「7/26」を翌年開催と誤認しないため。
        anchor = ref_dt or today_dt
        dt = make_date(anchor.year, m, d)
        if not dt:
            return None
        if ref_dt:
            if (anchor - dt).days > 45:
                dt = make_date(anchor.year + 1, m, d)
            return dt
        if (today_dt - dt).days > 60:
            dt = make_date(today_dt.year + 1, m, d)
        return dt

    m = re.search(
        r"(\d{4})\s*[年/\-.]\s*(\d{1,2})\s*[月/\-.]\s*(\d{1,2})日?(?:[^0-9]{0,12}[〜~～\-]\s*(?:(\d{4})\s*[年/\-.]\s*)?(?:(\d{1,2})\s*[月/\-.]\s*)?(\d{1,2})日?)?",
        s,
    )
    if m:
        sy, sm, sd = int(m.group(1)), int(m.group(2)), int(m.group(3))
        start_dt = make_date(sy, sm, sd)
        if start_dt:
            end_dt = start_dt
            if m.group(6):
                ey = int(m.group(4)) if m.group(4) else sy
                em = int(m.group(5)) if m.group(5) else sm
                ed = int(m.group(6))
                cand = make_date(ey, em, ed)
                if cand:
                    if not m.group(4) and cand < start_dt:
                        cand = make_date(ey + 1, em, ed) or cand
                    end_dt = cand
            return start_dt.isoformat(), end_dt.isoformat()

    m2 = re.search(
        r"(?<!\d)(\d{1,2})\s*(?:月|/)\s*(\d{1,2})日?(?:[^0-9]{0,12}[〜~～\-]\s*(?:(\d{1,2})\s*(?:月|/))?\s*(\d{1,2})日?)?",
        s,
    )
    if m2:
        sm, sd = int(m2.group(1)), int(m2.group(2))
        start_dt = infer_year(sm, sd)
        # 明示年があるのに年なし日付を翌年へ繰り上げた場合は明示年を優先する。
        # 例:「2026年…選手権 … 8月9日」を2027-08-09にしない（過去なら後段で除外）。
        # 1〜2月は年度/シーズン跨ぎの正当な翌年開催があり得るため対象外。
        plain_years = explicit_plain_years(s)
        if start_dt and plain_years and sm >= 3 and max(plain_years) < start_dt.year:
            anchored = make_date(max(plain_years), sm, sd)
            if anchored:
                start_dt = anchored
        if start_dt:
            end_dt = start_dt
            if m2.group(4):
                em = int(m2.group(3)) if m2.group(3) else sm
                ed = int(m2.group(4))
                cand = make_date(start_dt.year, em, ed)
                if cand and cand < start_dt:
                    cand = make_date(start_dt.year + 1, em, ed) or cand
                if cand:
                    end_dt = cand
            return start_dt.isoformat(), end_dt.isoformat()

    return "", ""


def extract_time(start_val, end_val):
    ms = re.search(r"T(\d{2}:\d{2})", str(start_val or ""))
    me = re.search(r"T(\d{2}:\d{2})", str(end_val or ""))
    if ms and me:
        return f"{ms.group(1)}〜{me.group(1)}"
    if ms:
        return f"{ms.group(1)}〜"
    return "時間は公式参照"


def parse_json_ld_blocks(raw_blocks, target):
    results = []
    for raw_json in raw_blocks:
        raw_json = raw_json.strip()
        if not raw_json:
            continue
        try:
            parsed = json.loads(raw_json)
        except Exception:
            continue

        nodes = parsed if isinstance(parsed, list) else (parsed.get("@graph", [parsed]) if isinstance(parsed, dict) else [])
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
            if is_common_or_bad_image(img_url):
                img_url = ""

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
                "venue": venue,
                "desc": truncate_ja(node.get("description", ""), 82),
                "img": img_url,
                "isTentative": False,
                "isOfficial": "公式" in target["source"],
            })
    return results


def extract_html_events(soup, target, today_dt):
    results = []
    seen = set()
    min_dt = (today_dt - datetime.timedelta(days=30)).isoformat()
    max_dt = (today_dt + datetime.timedelta(days=400)).isoformat()

    blocks = soup.select("table tr, article, li, .event-item, .event_item, .card, .archivePostList__item, .eventInr, .lyt-event-01, .m-mainlist__item")
    for block in blocks:
        if block.find_parent(["header", "footer", "nav"]):
            continue
        text = clean_text(block.get_text(" ", strip=True))
        if len(text) < 10 or len(text) > 900:
            continue

        start, end = parse_date_range_from_text(text, today_dt)
        if block.get("data-day"):
            start = block["data-day"]
            try:
                span = int(block.get("data-span") or 1)
            except Exception:
                span = 1
            end = (datetime.date.fromisoformat(start) + datetime.timedelta(days=max(span-1,0))).isoformat()
        if not start or start < min_dt or start > max_dt:
            continue
        # 終了済みニュース（過去開催）は載せない。開催中（開始が過去・終了が未来）は残す
        if (end or start) < (today_dt - datetime.timedelta(days=1)).isoformat():
            continue

        link = None
        # カード全体を包む親<a>（Cocoon entry-card-wrap等）が個別ページURL
        wrap_a = block.find_parent("a", href=True)
        if wrap_a:
            wrap_url = urllib.parse.urljoin(target["url"], wrap_a["href"])
            if not is_listing_url(wrap_url) and not is_calendar_url(wrap_url) and wrap_url.rstrip("/") != target["url"].rstrip("/"):
                link = wrap_a
        heading = block.find(["h2", "h3", "h4"])
        if heading and link is None:
            ha = heading.find("a", href=True)
            if ha and not is_listing_url(urllib.parse.urljoin(target["url"], ha["href"])) and not is_calendar_url(urllib.parse.urljoin(target["url"], ha["href"])):
                link = ha
        if link is None:
            cands = []
            for a in block.find_all("a", href=True):
                a_txt = clean_text(a.get_text(" ", strip=True))
                a_url = urllib.parse.urljoin(target["url"], a["href"])
                if len(a_txt) < 5 or re.match(r"^(詳細|詳しく|こちら|もっと見る|一覧|PDF)", a_txt):
                    continue
                if "カレンダーに追加" in a_txt or is_calendar_url(a_url):
                    continue
                if is_listing_url(a_url) or a_url.rstrip("/") == target["url"].rstrip("/"):
                    continue
                cands.append((len(a_txt), a))
            if cands:
                link = max(cands, key=lambda x: x[0])[1]

        title = ""
        ev_url = target["url"]
        if link:
            # 見出しがあればタイトルは見出し優先（リンク全体だと日付・会場込みで長すぎるサイト対策）
            h_in = block.find(["h2", "h3", "h4"])
            title = clean_text(h_in.get_text(" ", strip=True)) if h_in else clean_text(link.get_text(" ", strip=True))
            ev_url = urllib.parse.urljoin(target["url"], link["href"])
        else:
            tds = block.find_all("td")
            if len(tds) >= 2:
                title = clean_text(tds[1].get_text(" ", strip=True))
                a_in_td = tds[1].find("a", href=True)
                if a_in_td:
                    ev_url = urllib.parse.urljoin(target["url"], a_in_td["href"])
            else:
                h = block.find(["h2", "h3", "h4", "dt"])
                if h:
                    title = clean_text(h.get_text(" ", strip=True))

        title = re.sub(r"^\d{4}[年/\-.]\d{1,2}[月/\-.]\d{1,2}日?\s*", "", title).strip()
        # 会場カレンダー型「イベント 2027.01.15(金) 〜 … 題名 対象 一般」から題名だけ残す
        title = re.sub(r"^(?:イベント|音楽イベント|即売会|展示会|その他)\s+\d{4}[./-]\d{1,2}[./-]\d{1,2}(?:\([月火水木金土日]\))?(?:\s*[〜~～-]\s*\d{4}[./-]\d{1,2}[./-]\d{1,2}(?:\([月火水木金土日]\))?)?\s*", "", title)
        title = re.sub(r"\s*対象\s*(?:一般|関係者|その他|関係者、その他)\s*$", "", title).strip()
        title = re.sub(r"^開催日\s*\d{4}[./-]\d{1,2}[./-]\d{1,2}(?:[〜~～-]\d{4}[./-]\d{1,2}[./-]\d{1,2})?\s*", "", title).strip()
        if len(title) < 5 or len(title) > 110:
            continue
        if re.search(r"(プライバシーポリシー|サイトマップ|お問い合わせ|採用情報|休館日|営業時間変更|駐車料金)", title):
            continue

        dedup_key = f"{norm_title_for_dedup(title)[:24]}|{start}"
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        card_img = ""
        if True:
            for img in block.find_all("img"):
                cand = pick_img_src(img, target["url"])
                if cand:
                    card_img = cand
                    break

        venue = clean_text(block.get("data-city") or "")
        tds = block.find_all("td")
        if len(tds) >= 3:
            v_cand = clean_text(tds[2].get_text(" ", strip=True))
            if 2 <= len(v_cand) <= 50 and not re.match(r"^(詳細|公式|無料|有料|開催|未定)$", v_cand):
                venue = v_cand

        raw_desc = text.replace(title, "").strip()
        desc = truncate_ja(raw_desc, 82) if len(raw_desc) >= 8 else ""

        results.append({
            "area": target["area"],
            "title": title,
            "url": ev_url,
            "source": target["source"],
            "category": target["defaultCat"],
            "startDate": start,
            "endDate": end or start,
            "time": "時間は公式参照",
            "deadline": "",
            "venue": venue,
            "desc": desc,
            "img": card_img,
            "isTentative": False,
            "isOfficial": "公式" in target["source"],
        })

    return results[:80]


def fetch_events_from_page(target, today_dt):
    page_html = ""
    for attempt in range(3):
        try:
            page_html = fetch_html(target["url"], timeout=15)
            if len(page_html) > 5000:
                break
        except Exception:
            if attempt == 2:
                raise
    if BeautifulSoup is None:
        raw_blocks = re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            page_html,
            re.IGNORECASE | re.DOTALL,
        )
        return parse_json_ld_blocks(raw_blocks, target)[:35]

    soup = BeautifulSoup(page_html, "html.parser")
    raw_blocks = [(sc.string or sc.get_text() or "") for sc in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)})]
    items = parse_json_ld_blocks(raw_blocks, target)
    items.extend(extract_html_events(soup, target, today_dt))
    return items[:60]


def fetch_events_from_rss(rss_target, today_dt):
    results = []
    q = urllib.parse.quote(rss_target["query"])
    url = f"https://news.google.com/rss/search?q={q}&hl=ja&gl=JP&ceid=JP:ja"
    xml_text = fetch_html(url, timeout=8)
    root = ET.fromstring(xml_text)
    min_dt = (today_dt - datetime.timedelta(days=60)).isoformat()
    max_dt = (today_dt + datetime.timedelta(days=365)).isoformat()

    for item in root.findall(".//item")[:20]:
        title = clean_text(item.findtext("title", ""))
        link = clean_text(item.findtext("link", ""))
        desc = clean_text(item.findtext("description", ""))
        if not title or not link:
            continue
        parts = title.rsplit(" - ", 1)
        ev_title = parts[0].strip()
        media = parts[1].strip() if len(parts) == 2 else rss_target["source"]
        pub_dt = None
        pub_raw = clean_text(item.findtext("pubDate", ""))
        if pub_raw:
            try:
                import email.utils
                parsed = email.utils.parsedate_to_datetime(pub_raw)
                if parsed:
                    pub_dt = parsed.astimezone(JST).date()
            except Exception:
                pub_dt = None
        start, end = parse_date_range_from_text(f"{ev_title} {desc}", today_dt, ref_dt=pub_dt)
        wm = re.search(r"(\d{1,2})/(\d{1,2})\s*[（(]([月火水木金土日])[）)]", ev_title)
        if wm and start:
            try:
                sd = datetime.date.fromisoformat(start)
            except Exception:
                sd = None
            if sd and (int(wm.group(1)), int(wm.group(2))) == (sd.month, sd.day):
                if "月火水木金土日"[sd.weekday()] != wm.group(3):
                    continue
        if not start or start < min_dt or start > max_dt:
            continue
        # 終了済みニュース（過去開催）は載せない。開催中（開始が過去・終了が未来）は残す
        if (end or start) < (today_dt - datetime.timedelta(days=1)).isoformat():
            continue
        results.append({
            "area": rss_target["area"],
            "title": ev_title,
            "url": link,
            "source": media,
            "category": rss_target["defaultCat"],
            "startDate": start,
            "endDate": end or start,
            "time": "時間は公式参照",
            "deadline": "",
            "venue": "",
            "desc": truncate_ja(desc, 82),
            "img": "",
            "isTentative": False,
            "isOfficial": False,
            "fromSearch": True,
            "pubDate": pub_dt.isoformat() if pub_dt else "",
        })
    return results


def classify_category(title, desc, venue, default_cat=""):
    t_low = clean_text(title).lower()
    full_low = f"{t_low} {clean_text(desc).lower()} {clean_text(venue).lower()}"

    if re.search(r"(cp\+|カメラ|写真|フォト|レンズ|撮影会|カメラショー|ceatec|digiconx|ガジェット|bright-nights|ブライトナイツ)", t_low):
        return "撮影・写真"
    if re.search(r"(ドローン|uav|drone|ロボテス|ロボットテスト)", t_low):
        return "ドローン"
    if re.search(r"(航空祭|ブルーインパルス|空港|基地|駐屯地|飛行機|ヘリ|航空機|エアフェスタ|エアショー|飛行展示)", t_low):
        return "航空・空港"
    if re.search(
        r"(super gt|スーパーgt|スーパーフォーミュラ|スーパー耐久|motogp|ロードレース|モトクロス|トライアル|"
        r"オートサロン|モーターショー|モーターサイクル|カスタムカー|クラシックカー|旧車|スーパーカー|トラックショー|"
        r"enjoy honda|honda.*thanks|ファンミーティング|オーナーズミーティング|バイク|二輪|サーキット|ドリフト|sugo|もてぎ|富士スピードウェイ|自動車|カーショー|カーイベント|車イベント|オートフェス|モーターフェス|ライダー|新型車|実車展示|デモカー|キャンピングカー|はたらくクルマ|働く車|消防車|パトカー|白バイ|走行会|オフ会|ミーティング|ツーリング|ジムカーナ|耐久レース|車両展示|クルマ)",
        t_low,
    ):
        return "車・バイク・レース"
    if re.search(r"(建築|建造物|構造物|見学会|一般公開|バックヤード|メディアテーク|ダム|橋梁|艦艇|オープンハウス|建物公開|施設公開|工場見学|タワー|スタジアム|インフラ|文化財|博物館|美術館|企画展|特別展)", t_low):
        return "建築・見学会"
    if re.search(r"(天文|星空|観望会|桜まつり|紅葉|花火大会)", t_low):
        return "天文・季節"
    if re.search(r"(除夜の鐘|初詣|どんと祭|松焚祭|初日の出|仙台初売り|七夕まつり|青葉まつり|みなと祭|絆まつり|伝統|神社|例大祭|まつり|祭り|花火|雪まつり|冬まつり|フェスティバル|フェスタ|スタンプラリー|まちあるき|獅子舞|かまくら|ぼんでん|新春|正月|謹賀新年)", t_low):
        return "祭り・伝統"
    if re.search(r"(イルミネーション|光のページェント|ライトアップ|ハーバーライト)", t_low):
        return "撮影・写真"

    if re.search(r"(ドローンショー|ドローン体験|ドローンレース|drone show)", full_low):
        return "ドローン"
    if re.search(r"(航空祭|ブルーインパルス|駐屯地.*一般公開|基地.*一般公開)", full_low):
        return "航空・空港"
    if re.search(r"(カスタムカー|モータースポーツ|バイクレース|サーキット走行|オーナーズミーティング|クラシックカー)", full_low):
        return "車・バイク・レース"
    if re.search(r"(写真展|カメラ体験|撮影会)", full_low):
        return "撮影・写真"
    if re.search(r"(望遠鏡|星空観望)", full_low):
        return "天文・季節"

    if default_cat in ("車・バイク・レース", "ドローン", "航空・空港", "天文・季節", "建築・見学会", "祭り・伝統", "撮影・写真"):
        return default_cat
    return ""


def resolve_area(raw):
    if raw.get("area") in ("miyagi", "kanto"):
        return raw["area"]
    blob = f"{raw.get('title', '')} {raw.get('venue', '')} {raw.get('desc', '')}"
    if MIYAGI_RE.search(blob):
        return "miyagi"
    if NEIGHBOR_KANTO_RE.search(blob):
        return "kanto"
    return ""


def is_kanto_hobby_match(ev):
    if ev["isIllumOnly"]:
        return False
    if ev["category"] in ("車・バイク・レース", "ドローン", "航空・空港", "建築・見学会"):
        return True
    text = f"{ev['title']} {ev['desc']}".lower()
    return bool(re.search(r"(cp\+|カメラ|レンズ|ceatec|digiconx|ガジェット|モビリティ|ロボテス|ドローンショー|花火|どんと祭|雪まつり|冬まつり|文化財|建築|博物館|美術館|祭り|まつり|フェスティバル)", text))



def is_removed_seed(title):
    nt = norm_title_for_dedup(title)
    return any(nt.startswith(norm_title_for_dedup(t)[:18]) for t in REMOVED_SEED_TITLES)

def valid_ymd(s):
    """YYYY-MM-DDとして妥当ならその文字列、そうでなければ空文字。"""
    s = str(s or "").strip()
    try:
        return datetime.date.fromisoformat(s).isoformat()
    except Exception:
        return ""


def normalize_event(raw):
    title = clean_text(raw.get("title", ""))
    if is_removed_seed(title):
        return None
    start = raw.get("startDate", "")
    url = fix_event_url(raw.get("url", ""))
    if not title or not start:
        return None
    if FOREIGN_DOMAIN_RE.search(url):
        return None
    if not re.search(r"[ぁ-んァ-ヶ一-龥]", title) and not re.search(
        r"(TOKYO AUTO SALON|SUPER GT|CP\+|CEATEC|Japan Drone|MotoGP|SENDAI)", title, re.I
    ):
        return None

    combined = f"{title} {raw.get('desc', '')}"
    if "出初式" in title and "仙台市" not in title:
        return None
    # 住まい・住宅販売・リフォーム系は除外（建築・建造物の見学は残す）
    if is_housing_event(raw):
        return None
    if EXCLUDE_EVENT_RE.search(combined):
        return None
    if re.search(r"(ウィッグ|振袖|ギフト・ショー|北海道フェア|熊本・長崎フェア|物産フェア|食品フェア)", title):
        return None
    # 神社公式の事務連絡（更新日を開催日と誤認するもの）はイベントではない
    if re.search(r"(のお願い|のご案内|改定のお知らせ|取扱について|行事予定.*更新)", title):
        return None

    area = resolve_area(raw)
    if not area:
        return None
    if raw.get("fromSearch"):
        blob = f"{title} {raw.get('desc','')} {raw.get('venue','')}"
        if area == "miyagi" and not MIYAGI_RE.search(blob):
            return None
        if area == "kanto" and not NEIGHBOR_KANTO_RE.search(blob):
            return None

    # タイトルの明示年より開催年が後なら、過去年版を翌年へ繰り上げた誤りとして除外。
    # 例: 2026年選手権が2027-08-09。シーズン/年度表記は explicit_plain_years で除外済み。
    plain_years = explicit_plain_years(title)
    try:
        start_year = int(str(start)[:4]); start_month = int(str(start)[5:7])
    except Exception:
        start_year = start_month = 0
    if plain_years and start_year and start_month >= 3 and max(plain_years) < start_year:
        return None

    source = clean_text(raw.get("source") or "公式サイト")
    desc = truncate_ja(re.sub(r"\s*カレンダー\s*Googleカレンダーに追加.*$", "", str(raw.get("desc", ""))), 82)
    # 説明文が次行の日付断片（例:「29日 土 SUGO…」）で始まる場合は隣の行の混入なので捨てる
    if re.match(r"^\d{1,2}日\s*[月火水木金土日](?:曜|\s|$)", desc):
        desc = ""
    venue = infer_venue(title, desc, raw.get("venue", ""), source, area)

    cat = classify_category(title, desc, venue, "" if raw.get("fromSearch") else raw.get("category", ""))
    if not cat:
        return None

    text_low = f"{title} {desc} {venue}".lower()
    is_illum_only = bool(re.search(r"(イルミネーション|光のページェント|ライトアップ|ハーバーライト)", text_low)) and not bool(
        re.search(r"(ドローン|航空|レース|モーター|初詣|花火)", text_low)
    )

    is_tentative = bool(raw.get("isTentative")) or bool(re.search(r"(未確定|未確認|想定|予定)", title))
    norm_t = norm_title_for_dedup(title)
    ev_id = raw.get("id") or ("ev_" + hashlib.md5(f"{area}|{norm_t[:24]}|{start[:7]}".encode("utf-8")).hexdigest()[:10])

    raw_img = raw.get("img") or ""
    # imgVerキーがある旧データだけ版チェックで捨てる。新規収集（キー無し）の一覧カード画像は保持する
    if ("imgVer" in raw and raw.get("imgVer", 0) < IMG_CACHE_VER) or is_common_or_bad_image(raw_img):
        raw_img = ""

    ev = {
        "id": ev_id,
        "area": area,
        "title": title,
        "url": url,
        "source": source,
        "category": cat,
        "startDate": start,
        "endDate": raw.get("endDate") or start,
        "time": clean_text(raw.get("time") or "時間は公式参照"),
        "deadline": clean_text(raw.get("deadline") or ""),
        "venue": venue,
        "desc": desc,
        "img": raw_img,
        "imgVer": IMG_CACHE_VER if raw_img else raw.get("imgVer", 0),
        "isRec": False,
        "recReason": clean_text(raw.get("recReason") or ""),
        "isIllumOnly": is_illum_only,
        "isTentative": is_tentative,
        "isOfficial": bool(raw.get("isOfficial")) or ("公式" in source),
        "pubDate": clean_text(raw.get("pubDate") or ""),
        "firstSeen": valid_ymd(raw.get("firstSeen")),
    }
    if area == "kanto" and not is_kanto_hobby_match(ev):
        return None
    return ev


def calc_rec_score(ev):
    if ev["isIllumOnly"]:
        return 0, ""
    text = f"{ev['title']} {ev['desc']} {ev['venue']}".lower()
    score = 0
    reason = ev.get("recReason", "")

    axis = 0
    if re.search(r"(車|カスタム|モーター|レース|サーキット|gt|honda|日産|トラック|旧車)", text):
        axis += 1
    if re.search(r"(バイク|二輪|モトクロス|ロードレース|motogp|モーターサイクル)", text):
        axis += 1
    if re.search(r"(ドローン|drone|ロボテス)", text):
        axis += 1
    if re.search(r"(カメラ|写真|cp\+|ガジェット|ceatec)", text):
        axis += 1

    if re.search(r"(ドローンショー|drone show)", text):
        score = max(score, 89)
        reason = reason or "注目のドローンショー開催機会"
    if re.search(r"(松島基地.*航空祭|三沢基地.*航空祭|ブルーインパルス)", text):
        score = max(score, 91)
        reason = reason or "ブルーインパルス・航空機撮影の最大チャンス"
    if re.search(r"(東京オートサロン|tokyo auto salon|super gt|スーパーgt|東北カスタムカー|enjoy honda|honda.*thanks|japan drone|ロボテスフェスタ)", text):
        score = max(score, 88)
        reason = reason or "趣味の軸にど真ん中の主要イベント"
    if re.search(r"(cp\+)", text):
        score = max(score, 87)
        reason = reason or "SONY・シグマ等最新カメラ＆レンズの実機体験"
    if re.search(r"(仙台空港.*初日の出|大崎八幡宮.*除夜の鐘|松焚祭|どんと祭|仙台空港祭)", text) and ev["area"] == "miyagi":
        score = max(score, 85)
        reason = reason or "年末年始・地元の外せない節目イベント"

    if axis >= 2 and score > 0:
        score += 4
        if not reason:
            reason = "複数の趣味軸が同時に集まる高マッチ催事"

    if score > 0 and not ev.get("isTentative"):
        score += 8

    return score, reason


def parse_ymd_safe(s):
    try:
        return datetime.date.fromisoformat(s)
    except Exception:
        return None


def is_same_event(a, b):
    if a["area"] != b["area"]:
        return False
    da, db = parse_ymd_safe(a["startDate"]), parse_ymd_safe(b["startDate"])
    if not da or not db:
        return a["startDate"] == b["startDate"] and norm_title_for_dedup(a["title"]) == norm_title_for_dedup(b["title"])

    day_diff = abs((da - db).days)
    na = norm_title_for_dedup(a["title"])
    nb = norm_title_for_dedup(b["title"])

    title_match = bool(na and nb and ((na == nb) or (len(na) >= 5 and na in nb) or (len(nb) >= 5 and nb in na)))
    if title_match:
        limit = 35 if (a.get("isTentative") != b.get("isTentative")) else 4
        if day_diff <= limit:
            return True

    ta, pa = extract_signature_tokens(a)
    tb, pb = extract_signature_tokens(b)
    shared_topics = ta & tb
    shared_places = pa & pb
    if shared_topics:
        unique_topics = shared_topics - {"ドローンショー", "スーパーgt", "スーパーフォーミュラ"}
        if unique_topics:
            limit = 35 if (a.get("isTentative") != b.get("isTentative")) else 5
            if day_diff <= limit:
                return True
        if shared_places:
            limit = 35 if (a.get("isTentative") != b.get("isTentative")) else 3
            if day_diff <= limit:
                return True
        if "ドローンショー" in shared_topics and day_diff <= 1:
            return True

    if day_diff <= 1 and a.get("category") == b.get("category") and len(na) >= 6 and len(nb) >= 6:
        ba = {na[i:i + 2] for i in range(len(na) - 1)}
        bb = {nb[i:i + 2] for i in range(len(nb) - 1)}
        jacc = len(ba & bb) / max(1, len(ba | bb))
        if jacc >= 0.45:
            return True

    return False


def venue_quality(v):
    if not v or v in VENUE_PLACEHOLDERS:
        return 0
    if "詳細会場は公式確認" in v or "未確定" in v:
        return 1
    return 2


def merge_two_events(existing, incoming):
    ex_rank = (0 if existing.get("isTentative") else 2) + (1 if existing.get("isOfficial") else 0) + (0 if is_listing_url(existing.get("url")) else 1)
    in_rank = (0 if incoming.get("isTentative") else 2) + (1 if incoming.get("isOfficial") else 0) + (0 if is_listing_url(incoming.get("url")) else 1)
    primary, secondary = (incoming, existing) if in_rank > ex_rank else (existing, incoming)

    merged = dict(primary)
    if is_listing_url(merged.get("url")) and not is_listing_url(secondary.get("url")):
        merged["url"] = secondary["url"]
    if is_common_or_bad_image(merged.get("img")) and not is_common_or_bad_image(secondary.get("img")):
        merged["img"] = secondary["img"]
        merged["imgVer"] = secondary.get("imgVer", 0)
    if (not merged.get("desc") or len(merged["desc"]) < 15) and secondary.get("desc"):
        merged["desc"] = secondary["desc"]
    if merged.get("time") == "時間は公式参照" and secondary.get("time") and secondary["time"] != "時間は公式参照":
        merged["time"] = secondary["time"]
    if not merged.get("deadline") and secondary.get("deadline"):
        merged["deadline"] = secondary["deadline"]
    if venue_quality(secondary.get("venue")) > venue_quality(merged.get("venue")):
        merged["venue"] = secondary["venue"]
    # 新着判定用: どちらか古い方のfirstSeenを引き継ぐ（再収集で新着に戻さない）
    seen_dates = [d for d in (valid_ymd(existing.get("firstSeen")), valid_ymd(incoming.get("firstSeen"))) if d]
    merged["firstSeen"] = min(seen_dates) if seen_dates else ""
    return merged


# 過去に載っていた例年想定・未確定の種イベント（前回データからも除去する）
REMOVED_SEED_TITLES = [
    "仙台市天文台 冬の星空観望会",
    "せんだいメディアテーク 建築ガイドツアー・写真展",
    "宮城ドローン体験・操縦講習＆空撮安全セミナー",
    "スポーツランドSUGO 2027シーズン開幕・走行＆ファンイベント",
    "仙台市天文台 春の星空観望会・望遠鏡公開",
    "SUGO ロードレース選手権・二輪レース",
    "東北カスタムカーショー 2027 in 仙台",
    "陸上自衛隊 霞目駐屯地 創立記念行事・飛行展示",
    "仙台・青葉まつり 2027",
    "全日本モトクロス選手権・SUGOバイクイベント",
    "宮城クラシックカー＆オーナーズミーティング",
    "仙台・宮城 ドローン空撮体験＆デモフライト会",
    "塩竈みなと祭・前夜祭花火大会",
    "スポーツランドSUGO スーパーフォーミュラ／大型4輪レース",
    "仙台七夕まつり 2027",
    "航空自衛隊 松島基地 航空祭 2027",
    "SUPER GT SUGOラウンド 2027",
    "仙台空港祭 2027",
    "Enjoy Honda 2027 夢メッセみやぎ",
    "SUGO 秋のモータースポーツ＆バイクファン感謝デー",
    "宮城・仙台 ドローン＆テクノロジー展示体験イベント",
    "仙台・宮城 写真展＆カメラ機材体験イベント",
    "仙台・東北 冬のドローンショー＆ナイトイベント",
    "東京モーターサイクルショー 2027",
    "モビリティリゾートもてぎ 春のモータースポーツ＆コレクションホール",
    "富士スピードウェイ SUPER GT／24時間レース",
    "高畠クラシックカーレビュー／山形カーミーティング",
    "Japan Drone 2027（ジャパンドローン）",
    "福島エビスサーキット ドリフト＆車イベント",
    "横浜・お台場 夏の大型ドローンショー",
    "航空自衛隊 三沢基地 航空祭 2027",
    "ロボテスフェスタ 2027（福島ロボットテストフィールド）",
    "CEATEC 2027（最新デジタル・ガジェット総合展）",
    "航空自衛隊 入間基地 航空祭 2027",
    "モビリティリゾートもてぎ SUPER GT最終戦／Honda Racing THANKS DAY",
    "千葉・東京ドイツ村等 関東大型ドローンショー",
]


def get_core_official_events():
    # 公式URLで日程が確認できる確定イベントだけ残す。例年想定・未確定の種イベントは載せない
    return [e for e in [
        {
            "area": "miyagi", "title": "SENDAI光のページェント 2026（定禅寺通）",
            "url": "https://sendaihikape.jp/", "source": "SENDAI光のページェント公式",
            "category": "撮影・写真", "startDate": "2026-12-04", "endDate": "2026-12-27",
            "time": "19:00〜22:00（土日18:00〜）", "deadline": "",
            "venue": "定禅寺通（仙台市青葉区）※周辺コインパーキング利用",
            "desc": "ケヤキ並木のライトアップ撮影機会。イルミネーション単独のため控えめ表示。",
            "isTentative": False, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "大崎八幡宮 除夜の鐘・初詣",
            "url": "https://www.oosaki-hachiman.or.jp/", "source": "大崎八幡宮公式",
            "category": "祭り・伝統", "startDate": "2026-12-31", "endDate": "2027-01-03",
            "time": "23:30〜終日", "deadline": "",
            "venue": "大崎八幡宮（仙台市青葉区）※臨時駐車場あり",
            "desc": "国宝社殿での年末年始の節目行事。三が日は混雑時間帯を避けての参拝がおすすめ。",
            "isTentative": False, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "仙台空港 展望デッキ元旦早朝開放・初日の出",
            "url": "https://www.sendai-airport.co.jp/", "source": "仙台空港公式",
            "category": "航空・空港", "startDate": "2027-01-01", "endDate": "2027-01-01",
            "time": "06:00〜（詳細時間は公式確認）", "deadline": "",
            "venue": "仙台空港 展望デッキ（名取市）※空港駐車場完備",
            "desc": "元旦の朝焼けと離発着機を同時に狙える撮影チャンス。車移動でアクセス良好。",
            "isTentative": False, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "大崎八幡宮 松焚祭（どんと祭）",
            "url": "https://www.oosaki-hachiman.or.jp/", "source": "大崎八幡宮公式",
            "category": "祭り・伝統", "startDate": "2027-01-14", "endDate": "2027-01-14",
            "time": "16:00〜21:00頃", "deadline": "",
            "venue": "大崎八幡宮（仙台市青葉区）※周辺交通規制あり",
            "desc": "正月飾りを焚き上げる仙台を代表する伝統行事。裸参りの撮影機会としても人気。",
            "isTentative": False, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "仙台市天文台 冬の星空観望会",
            "url": "https://www.sendai-astro.jp/event/", "source": "仙台市天文台公式",
            "category": "天文・季節", "startDate": "2027-01-23", "endDate": "2027-01-23",
            "time": "19:00〜21:00", "deadline": "",
            "venue": "仙台市天文台（仙台市青葉区錦ケ丘）※無料駐車場125台",
            "desc": "ひとみ望遠鏡での夜間観望会。駐車場から入口が近く冬でも観覧しやすい。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "せんだいメディアテーク 建築ガイドツアー・写真展",
            "url": "https://www.smt.jp/", "source": "せんだいメディアテーク公式",
            "category": "建築・見学会", "startDate": "2027-02-14", "endDate": "2027-02-14",
            "time": "13:30〜15:30（未確認）", "deadline": "事前申込制の場合あり",
            "venue": "せんだいメディアテーク（仙台市青葉区）※地下駐車場あり",
            "desc": "伊東豊雄設計のチューブ構造建築。館内見学会や市民ギャラリー写真展の開催確認用。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "宮城ドローン体験・操縦講習＆空撮安全セミナー",
            "url": "https://www.sentabi.jp/events", "source": "宮城ドローン関連イベント",
            "category": "ドローン", "startDate": "2027-02-21", "endDate": "2027-02-21",
            "time": "10:00〜16:00（未確認）", "deadline": "要事前予約（公式確認）",
            "venue": "仙台市内屋内施設（詳細会場は未確定）",
            "desc": "小型機の安全運用や法規・飛行申請のポイントを学べる体験会候補。",
            "isTentative": True, "isOfficial": False, "img": "",
        },
        {
            "area": "miyagi", "title": "スポーツランドSUGO 2027シーズン開幕・走行＆ファンイベント",
            "url": "https://www.sportsland-sugo.co.jp/information/schedule/", "source": "スポーツランドSUGO公式",
            "category": "車・バイク・レース", "startDate": "2027-03-20", "endDate": "2027-03-21",
            "time": "08:30〜16:30（未確認）", "deadline": "",
            "venue": "スポーツランドSUGO（宮城県村田町）※場内駐車場あり",
            "desc": "春のサーキットシーズン幕開け。4輪・2輪の走行観戦や流し撮り練習の好機。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "仙台市天文台 春の星空観望会・望遠鏡公開",
            "url": "https://www.sendai-astro.jp/event/", "source": "仙台市天文台公式",
            "category": "天文・季節", "startDate": "2027-03-27", "endDate": "2027-03-27",
            "time": "19:00〜21:00（未確認）", "deadline": "",
            "venue": "仙台市天文台（仙台市青葉区錦ケ丘）※無料駐車場125台",
            "desc": "春の星座と大型望遠鏡の観望イベント。星景写真撮影のヒント探しにも。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "SUGO ロードレース選手権・二輪レース",
            "url": "https://www.sportsland-sugo.co.jp/information/schedule/", "source": "スポーツランドSUGO公式",
            "category": "車・バイク・レース", "startDate": "2027-04-11", "endDate": "2027-04-11",
            "time": "08:00〜16:30（未確認）", "deadline": "",
            "venue": "スポーツランドSUGO インターナショナルレーシングコース（村田町）",
            "desc": "二輪ロードレースの迫力あるバンク角を間近で撮影できる地元サーキット戦。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "東北カスタムカーショー 2027 in 仙台",
            "url": "https://www.yumemesse.or.jp/event/", "source": "夢メッセみやぎ公式",
            "category": "車・バイク・レース", "startDate": "2027-04-17", "endDate": "2027-04-18",
            "time": "10:00〜17:00（未確認）", "deadline": "前売券発売日は公式確認",
            "venue": "夢メッセみやぎ（仙台市宮城野区）※大型無料駐車場あり",
            "desc": "東北最大級のカスタムカー展示会。屋内展示で天候を気にせず撮影・見学できる。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "陸上自衛隊 霞目駐屯地 創立記念行事・飛行展示",
            "url": "https://www.mod.go.jp/gsdf/neae/", "source": "陸上自衛隊東北方面隊公式",
            "category": "航空・空港", "startDate": "2027-04-25", "endDate": "2027-04-25",
            "time": "09:00〜15:00（未確認）", "deadline": "",
            "venue": "陸上自衛隊 霞目駐屯地（仙台市若林区）",
            "desc": "仙台市内でヘリコプターの編隊飛行・地上展示を間近に撮影できる貴重な一般公開。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "仙台・青葉まつり 2027",
            "url": "https://www.aoba-matsuri.com/", "source": "仙台・青葉まつり公式",
            "category": "祭り・伝統", "startDate": "2027-05-15", "endDate": "2027-05-16",
            "time": "10:00〜20:00（未確認）", "deadline": "",
            "venue": "定禅寺通・勾当台公園・市民広場（仙台市青葉区）",
            "desc": "すずめ踊りと山鉾巡行が新緑の定禅寺通を彩る仙台の春の伝統大祭。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "全日本モトクロス選手権・SUGOバイクイベント",
            "url": "https://www.sportsland-sugo.co.jp/information/schedule/", "source": "スポーツランドSUGO公式",
            "category": "車・バイク・レース", "startDate": "2027-05-22", "endDate": "2027-05-23",
            "time": "08:30〜16:30（未確認）", "deadline": "",
            "venue": "スポーツランドSUGO インターナショナルモトクロスコース（村田町）",
            "desc": "土煙と大ジャンプの迫力を望遠レンズで狙えるバイクオフロードレース。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "宮城クラシックカー＆オーナーズミーティング",
            "url": "https://careventnavi.jp/tag/%E5%AE%AE%E5%9F%8E%E7%9C%8C/", "source": "Car Event NAVI宮城",
            "category": "車・バイク・レース", "startDate": "2027-06-06", "endDate": "2027-06-06",
            "time": "09:30〜15:00（未確認）", "deadline": "",
            "venue": "宮城県内特設会場・SUGO等（詳細会場は未確定）",
            "desc": "旧車・スポーツカー・バイクが集うオーナー交流ミーティング。",
            "isTentative": True, "isOfficial": False, "img": "",
        },
        {
            "area": "miyagi", "title": "仙台・宮城 ドローン空撮体験＆デモフライト会",
            "url": "https://droneshow.jp/events", "source": "日本ドローンショー協会",
            "category": "ドローン", "startDate": "2027-06-20", "endDate": "2027-06-20",
            "time": "10:00〜16:00（未確認）", "deadline": "公式告知要確認",
            "venue": "仙台市近郊・夢メッセみやぎ周辺（詳細会場は未確定）",
            "desc": "最新ドローン機体の実機デモや空撮ルール・操縦体験が楽しめるイベント候補。",
            "isTentative": True, "isOfficial": False, "img": "",
        },
        {
            "area": "miyagi", "title": "塩竈みなと祭・前夜祭花火大会",
            "url": "https://www.city.shiogama.miyagi.jp/", "source": "塩竈市公式",
            "category": "祭り・伝統", "startDate": "2027-07-18", "endDate": "2027-07-19",
            "time": "前夜祭花火20:00〜 / 本祭10:00〜（未確認）", "deadline": "",
            "venue": "塩竈港周辺・マリンゲート塩釜（塩竈市）",
            "desc": "日本三大船祭りのひとつ。御座船の海上渡御と前夜祭の港湾花火が見どころ。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "スポーツランドSUGO スーパーフォーミュラ／大型4輪レース",
            "url": "https://www.sportsland-sugo.co.jp/information/schedule/", "source": "スポーツランドSUGO公式",
            "category": "車・バイク・レース", "startDate": "2027-07-24", "endDate": "2027-07-25",
            "time": "08:00〜16:30（未確認）", "deadline": "場内駐車券の発売日要注意",
            "venue": "スポーツランドSUGO（宮城県村田町）※場内駐車場あり",
            "desc": "国内トップフォーミュラの高速コーナリングを間近に体感できる夏の決戦。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "仙台七夕まつり 2027",
            "url": "https://www.sendaitanabata.com/", "source": "仙台七夕まつり公式",
            "category": "祭り・伝統", "startDate": "2027-08-06", "endDate": "2027-08-08",
            "time": "10:00〜22:00頃（前夜祭花火8/5）", "deadline": "",
            "venue": "仙台市中心部アーケード商店街（仙台市青葉区）",
            "desc": "東北三大祭りのひとつ。豪華絢爛な笹飾りと8月5日の前夜祭花火大会。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "航空自衛隊 松島基地 航空祭 2027",
            "url": "https://www.mod.go.jp/asdf/matsushima/", "source": "松島基地公式",
            "category": "航空・空港", "startDate": "2027-08-29", "endDate": "2027-08-29",
            "time": "09:00〜15:00（未確認）", "deadline": "駐車場抽選の有無は公式確認",
            "venue": "航空自衛隊 松島基地（宮城県東松島市）",
            "desc": "ブルーインパルスのホームベース展示飛行。超望遠での航空機撮影の最大イベント。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "SUPER GT SUGOラウンド 2027",
            "url": "https://www.sportsland-sugo.co.jp/information/schedule/", "source": "スポーツランドSUGO公式",
            "category": "車・バイク・レース", "startDate": "2027-09-18", "endDate": "2027-09-19",
            "time": "08:00〜16:30（未確認）", "deadline": "場内駐車券の発売日要注意",
            "venue": "スポーツランドSUGO（宮城県村田町）※場内駐車場あり",
            "desc": "地元SUGOの看板GTレース。GT500・GT300の迫力あるバトルとピットウォーク。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "仙台空港祭 2027",
            "url": "https://www.sendai-airport.co.jp/news/", "source": "仙台空港公式",
            "category": "航空・空港", "startDate": "2027-09-26", "endDate": "2027-09-26",
            "time": "10:00〜16:00（未確認）", "deadline": "バックヤード見学は事前抽選あり",
            "venue": "仙台空港 ターミナルビル・特設会場（名取市）",
            "desc": "空港の普段見られないエリア公開や航空会社ブースが並ぶ航空ファン向け恒例祭。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "Enjoy Honda 2027 夢メッセみやぎ",
            "url": "https://www.honda.co.jp/enjoyhonda/", "source": "Honda公式",
            "category": "車・バイク・レース", "startDate": "2027-10-02", "endDate": "2027-10-03",
            "time": "09:00〜17:00（未確認）", "deadline": "前売券発売日は公式確認",
            "venue": "夢メッセみやぎ（仙台市宮城野区）※無料駐車場あり",
            "desc": "ホンダの4輪・2輪・レーシングマシン展示やトライアルバイクショーが集結。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "SUGO 秋のモータースポーツ＆バイクファン感謝デー",
            "url": "https://www.sportsland-sugo.co.jp/information/schedule/", "source": "スポーツランドSUGO公式",
            "category": "車・バイク・レース", "startDate": "2027-10-24", "endDate": "2027-10-24",
            "time": "09:00〜16:00（未確認）", "deadline": "",
            "venue": "スポーツランドSUGO（宮城県村田町）",
            "desc": "秋のサーキットを舞台にしたファンミーティング＆オーナーズ走行イベント。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "宮城・仙台 ドローン＆テクノロジー展示体験イベント",
            "url": "https://www.yumemesse.or.jp/event/", "source": "夢メッセみやぎ公式",
            "category": "ドローン", "startDate": "2027-11-13", "endDate": "2027-11-14",
            "time": "10:00〜17:00（未確認）", "deadline": "",
            "venue": "夢メッセみやぎ（仙台市宮城野区）※無料駐車場あり",
            "desc": "次世代モビリティ・ドローン・カメラ関連技術の実機展示イベント候補。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "仙台・宮城 写真展＆カメラ機材体験イベント",
            "url": "https://www.smt.jp/", "source": "せんだいメディアテーク公式",
            "category": "撮影・写真", "startDate": "2027-11-21", "endDate": "2027-11-23",
            "time": "10:00〜18:00（未確認）", "deadline": "",
            "venue": "せんだいメディアテーク ギャラリー（仙台市青葉区）",
            "desc": "東北の風景・航空・鉄道などの大型プリント作品展示とカメラ関連企画。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "miyagi", "title": "仙台・東北 冬のドローンショー＆ナイトイベント",
            "url": "https://droneshow.jp/events", "source": "日本ドローンショー協会",
            "category": "ドローン", "startDate": "2027-12-18", "endDate": "2027-12-19",
            "time": "18:00〜20:00（未確認）", "deadline": "",
            "venue": "宮城県内特設会場（詳細会場は未確定）",
            "desc": "冬空を彩る編隊ドローンショーの開催チェック枠。公式発表が出次第確定表示へ切替。",
            "isTentative": True, "isOfficial": False, "img": "",
        },
        {
            "area": "miyagi", "title": "大崎八幡宮 除夜の鐘・年末詣 2027",
            "url": "https://www.oosaki-hachiman.or.jp/", "source": "大崎八幡宮公式",
            "category": "祭り・伝統", "startDate": "2027-12-31", "endDate": "2027-12-31",
            "time": "23:30〜", "deadline": "",
            "venue": "大崎八幡宮（仙台市青葉区）",
            "desc": "一年の締めくくりとなる国宝社殿での除夜の鐘。",
            "isTentative": False, "isOfficial": True, "img": "",
        },
        # === 近隣県＆首都圏 ===
        {
            "area": "kanto", "title": "TOKYO AUTO SALON 2027（東京オートサロン）",
            "url": "https://www.tokyoautosalon.jp/", "source": "東京オートサロン公式",
            "category": "車・バイク・レース", "startDate": "2027-01-15", "endDate": "2027-01-17",
            "time": "09:00〜19:00（最終日18:00）", "deadline": "前売券販売中",
            "venue": "幕張メッセ 国際展示場（千葉市美浜区）",
            "desc": "国内最大級のカスタムカー・モーターショー。メーカー出展＆屋外デモラン多数。",
            "isTentative": False, "isOfficial": True, "img": "",
        },
        {
            "area": "kanto", "title": "CP+ 2027（カメラと写真映像のワールドプレミアショー）",
            "url": "https://www.cpplus.jp/", "source": "CP+公式",
            "category": "撮影・写真", "startDate": "2027-02-25", "endDate": "2027-02-28",
            "time": "10:00〜18:00", "deadline": "事前来場登録（無料）",
            "venue": "パシフィコ横浜（神奈川県横浜市西区）",
            "desc": "SONY・シグマほか最新カメラボディ・望遠レンズの実機ハンズオン体験イベント。",
            "isTentative": False, "isOfficial": True, "img": "",
        },
        {
            "area": "kanto", "title": "東京モーターサイクルショー 2027",
            "url": "https://www.motorcycleshow.org/", "source": "東京モーターサイクルショー公式",
            "category": "車・バイク・レース", "startDate": "2027-03-26", "endDate": "2027-03-28",
            "time": "10:00〜18:00（未確認）", "deadline": "前売券発売日は公式確認",
            "venue": "東京ビッグサイト（東京都江東区）",
            "desc": "国内最大級の二輪イベント。ホンダはじめ各社ニューモデルとカスタムバイクが集結。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "kanto", "title": "モビリティリゾートもてぎ 春のモータースポーツ＆コレクションホール",
            "url": "https://www.mr-motegi.jp/event/", "source": "モビリティリゾートもてぎ公式",
            "category": "車・バイク・レース", "startDate": "2027-04-18", "endDate": "2027-04-19",
            "time": "09:30〜17:00（未確認）", "deadline": "",
            "venue": "モビリティリゾートもてぎ（栃木県茂木町）※場内駐車場充実",
            "desc": "仙台から車遠征しやすい北関東拠点。レース観戦とホンダ歴史車両の見学を両立。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "kanto", "title": "富士スピードウェイ SUPER GT／24時間レース",
            "url": "https://www.fsw.tv/freeinfo/", "source": "富士スピードウェイ公式",
            "category": "車・バイク・レース", "startDate": "2027-05-03", "endDate": "2027-05-04",
            "time": "08:00〜17:00（未確認）", "deadline": "駐車券は早期完売注意",
            "venue": "富士スピードウェイ（静岡県小山町）",
            "desc": "富士山バックの圧巻ロケーションで撮れる大型耐久＆GTレース。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "kanto", "title": "高畠クラシックカーレビュー／山形カーミーティング",
            "url": "https://careventnavi.jp/tag/%E5%B1%B1%E5%BD%A2%E7%9C%8C/", "source": "Car Event NAVI山形",
            "category": "車・バイク・レース", "startDate": "2027-05-16", "endDate": "2027-05-16",
            "time": "09:30〜15:30（未確認）", "deadline": "",
            "venue": "山形県高畠町・昭和縁結び通り周辺（近隣県・山形）",
            "desc": "仙台から日帰りドライブで行ける山形の名物クラシックカー＆バイク展示イベント。",
            "isTentative": True, "isOfficial": False, "img": "",
        },
        {
            "area": "kanto", "title": "Japan Drone 2027（ジャパンドローン）",
            "url": "https://ssl.japan-drone.com/", "source": "Japan Drone公式",
            "category": "ドローン", "startDate": "2027-06-03", "endDate": "2027-06-05",
            "time": "10:00〜17:00（未確認）", "deadline": "事前来場登録で無料の場合あり",
            "venue": "幕張メッセ（千葉市美浜区）",
            "desc": "国内最大級のドローン専門展示会。最新機体・デモフライト・法規制動向を一挙確認。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "kanto", "title": "福島エビスサーキット ドリフト＆車イベント",
            "url": "https://careventnavi.jp/tag/%E7%A6%8F%E5%B3%B6%E7%9C%8C/", "source": "Car Event NAVI福島",
            "category": "車・バイク・レース", "startDate": "2027-07-11", "endDate": "2027-07-11",
            "time": "09:00〜16:30（未確認）", "deadline": "",
            "venue": "エビスサーキット（福島県二本松市・近隣県）",
            "desc": "仙台から高速で約1時間半。迫力の白煙ドリフトとカスタムカーを間近で撮影可能。",
            "isTentative": True, "isOfficial": False, "img": "",
        },
        {
            "area": "kanto", "title": "横浜・お台場 夏の大型ドローンショー",
            "url": "https://droneshow.jp/events", "source": "日本ドローンショー協会",
            "category": "ドローン", "startDate": "2027-08-14", "endDate": "2027-08-15",
            "time": "19:30〜20:30（未確認）", "deadline": "",
            "venue": "横浜みなとみらい・お台場海浜公園エリア（首都圏）",
            "desc": "海上の夜景を背景に数百〜数千機が舞う首都圏の夏期ドローンショー確認枠。",
            "isTentative": True, "isOfficial": False, "img": "",
        },
        {
            "area": "kanto", "title": "航空自衛隊 三沢基地 航空祭 2027",
            "url": "https://www.mod.go.jp/asdf/misawa/", "source": "三沢基地公式",
            "category": "航空・空港", "startDate": "2027-09-12", "endDate": "2027-09-12",
            "time": "09:00〜15:00（未確認）", "deadline": "",
            "venue": "航空自衛隊 三沢基地（青森県三沢市・東北遠征）",
            "desc": "日米の戦闘機とブルーインパルスが競演する東北屈指の航空祭。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "kanto", "title": "ロボテスフェスタ 2027（福島ロボットテストフィールド）",
            "url": "https://www.fipo.or.jp/robot/", "source": "福島ロボットテストフィールド公式",
            "category": "ドローン", "startDate": "2027-10-03", "endDate": "2027-10-03",
            "time": "10:00〜16:00（未確認）", "deadline": "バスツアー等は事前申込制",
            "venue": "福島ロボットテストフィールド（福島県南相馬市・近隣県）",
            "desc": "仙台から日帰り圏内のドローン＆ロボット大型公開イベント。実機飛行デモが充実。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "kanto", "title": "CEATEC 2027（最新デジタル・ガジェット総合展）",
            "url": "https://www.ceatec.com/", "source": "CEATEC公式",
            "category": "撮影・写真", "startDate": "2027-10-19", "endDate": "2027-10-22",
            "time": "10:00〜17:00（未確認）", "deadline": "事前来場登録（無料）",
            "venue": "幕張メッセ（千葉市美浜区）",
            "desc": "最新スマートホーム・AI・モビリティ・電子機器の実機展示が集うテックの祭典。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "kanto", "title": "航空自衛隊 入間基地 航空祭 2027",
            "url": "https://www.mod.go.jp/asdf/iruma/", "source": "入間基地公式",
            "category": "航空・空港", "startDate": "2027-11-03", "endDate": "2027-11-03",
            "time": "09:00〜15:00（未確認）", "deadline": "",
            "venue": "航空自衛隊 入間基地（埼玉県狭山市）",
            "desc": "関東最大級の航空祭。輸送機・練習機とブルーインパルスの展示飛行。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "kanto", "title": "モビリティリゾートもてぎ SUPER GT最終戦／Honda Racing THANKS DAY",
            "url": "https://www.mr-motegi.jp/event/", "source": "モビリティリゾートもてぎ公式",
            "category": "車・バイク・レース", "startDate": "2027-11-06", "endDate": "2027-11-07",
            "time": "08:30〜16:30（未確認）", "deadline": "場内駐車券の発売日要注意",
            "venue": "モビリティリゾートもてぎ（栃木県茂木町・北関東）",
            "desc": "GT最終決戦および4輪・2輪のワークスマシンが集結するファン感謝イベント。",
            "isTentative": True, "isOfficial": True, "img": "",
        },
        {
            "area": "kanto", "title": "千葉・東京ドイツ村等 関東大型ドローンショー",
            "url": "https://droneshow.jp/events", "source": "日本ドローンショー協会",
            "category": "ドローン", "startDate": "2027-12-11", "endDate": "2027-12-12",
            "time": "18:00〜20:00（未確認）", "deadline": "観覧チケットは公式確認",
            "venue": "千葉県木更津市・東京ドイツ村ほか関東会場（詳細未確定）",
            "desc": "数千機規模の大型ドローンショー開催チェック枠。動画・写真撮影の絶好機会。",
            "isTentative": True, "isOfficial": False, "img": "",
        },
    ] if not e.get("isTentative")]



# === 出典の自動発見 ===
# 収集済みイベントのURLドメインから、まだ巡回していない公式・主催者サイトを見つけ、
# 一覧ページ候補（/event/ 等）を自動で試し、イベントが取れたら次回から巡回先に追加する。
# 発見済み出典と試行済みドメインは events.json 内に保存して引き継ぐ（手動許可リスト不要）。
DISCOVERY_PROBE_PATHS = ["/event/", "/events/", "/calendar/", "/schedule/", "/event.html"]
DISCOVERY_MAX_NEW_PER_RUN = 8
DISCOVERY_MAX_SOURCES = 30
DISCOVERY_RETRY_DAYS = 30
PLATFORM_DOMAINS = (
    "google.com", "google.co.jp", "youtube.com", "instagram.com", "facebook.com",
    "x.com", "twitter.com", "line.me", "tiktok.com", "wikipedia.org",
)


def _domain_of(url):
    try:
        return urllib.parse.urlparse(url or "").netloc.lower().split(":")[0].removeprefix("www.")
    except Exception:
        return ""


def discover_new_sources(collected, known_targets, prev_state, today_dt):
    """新しい出典を試し、(追加イベント, 発見済み出典リスト, 試行済みdict) を返す。"""
    discovered = list(prev_state.get("discoveredSources") or [])
    tried = dict(prev_state.get("triedDomains") or {})
    known_domains = {_domain_of(t.get("url")) for t in known_targets}
    known_domains |= {_domain_of(t.get("url")) for t in discovered}

    counts = Counter()
    cat_by_domain = defaultdict(Counter)
    for ev in collected:
        dom = _domain_of(ev.get("url"))
        if not dom or dom in known_domains:
            continue
        if any(dom == p or dom.endswith("." + p) for p in PLATFORM_DOMAINS):
            continue
        if FOREIGN_DOMAIN_RE.search(ev.get("url", "")):
            continue
        counts[dom] += 1
        if ev.get("category"):
            cat_by_domain[dom][ev["category"]] += 1

    new_items = []
    probed = 0
    for dom, _cnt in counts.most_common():
        if probed >= DISCOVERY_MAX_NEW_PER_RUN or len(discovered) >= DISCOVERY_MAX_SOURCES:
            break
        last_tried = tried.get(dom, "")
        if last_tried:
            try:
                if (today_dt - datetime.date.fromisoformat(last_tried)).days < DISCOVERY_RETRY_DAYS:
                    continue
            except Exception:
                pass
        probed += 1
        tried[dom] = today_dt.isoformat()
        default_cat = cat_by_domain[dom].most_common(1)[0][0] if cat_by_domain[dom] else ""
        # トップページ内の「イベント/お知らせ/カレンダー」系リンクを候補にし、
        # 無ければ定番パスを試す（ドメインごとの手動設定は不要）
        candidate_urls = []
        try:
            home_html = fetch_html(f"https://{dom}/", timeout=8)
            if BeautifulSoup is not None:
                soup = BeautifulSoup(home_html, "html.parser")
                scored = []
                for a in soup.find_all("a", href=True):
                    href = urllib.parse.urljoin(f"https://{dom}/", a["href"])
                    if _domain_of(href) != dom:
                        continue
                    label = clean_text(a.get_text(" ", strip=True))
                    score = 0
                    if re.search(r"(event|calendar|schedule)", href, re.I):
                        score += 3
                    if re.search(r"(news|info|topics)", href, re.I):
                        score += 1
                    if re.search(r"(イベント|行事|カレンダー|スケジュール|開催情報)", label):
                        score += 3
                    if re.search(r"(お知らせ|ニュース|新着)", label):
                        score += 1
                    # ニュース一覧は記事日付をイベント日と誤認しやすいので、
                    # イベント系リンク（hrefとラベル両方一致）だけ候補にする
                    if score >= 6 and "#" not in href:
                        scored.append((-score, href))
                for _sc, href in sorted(set(scored)):
                    if href not in candidate_urls:
                        candidate_urls.append(href)
        except Exception:
            pass
        candidate_urls = candidate_urls[:4] + [f"https://{dom}{path}" for path in DISCOVERY_PROBE_PATHS]
        best = None
        seen_urls = set()
        for cand_url in candidate_urls:
            if cand_url in seen_urls:
                continue
            seen_urls.add(cand_url)
            target = {
                "area": "auto",
                "source": f"{dom}（自動発見）",
                "url": cand_url,
                "defaultCat": default_cat,
            }
            try:
                items = fetch_events_from_page(target, today_dt)
            except Exception:
                continue
            # 趣味・エリア判定を通るものが1件以上ある出典だけ採用する
            dated = [i for i in items if i.get("startDate") and normalize_event(i)]
            if dated and (best is None or len(dated) > len(best[1])):
                best = (target, dated)
            if best and len(best[1]) >= 3:
                break
        if best:
            target, items = best
            discovered.append(target)
            new_items.extend(items)
            print(f"[DISCOVER] {dom}: {target['url']} から{len(items)}件 → 巡回先に追加")
    return new_items, discovered[:DISCOVERY_MAX_SOURCES], tried


# --- 販売店（ディーラー）主催の小規模イベント除外 ---
# メーカー主催・大規模会場（夢メッセ貸切の新車発表会等）は残し、
# 販売店の店舗でやる展示会・試乗会・フェアだけを落とす。
LARGE_VENUE_WORDS = [
    "夢メッセ", "幕張メッセ", "東京ビッグサイト", "ビッグパレット", "ビッグウイング",
    "パシフィコ横浜", "イオンモール", "アリオ", "サーキット", "スタジアム",
    "モーターショー", "オートサロン", "キャンピングカーショー", "オートリミックス",
    "MAZDA TRANS", "麻布台ヒルズ", "ウェルカムプラザ", "グローバル本社ギャラリー",
    "メーカー主催", "新車発表会", "国際展示場", "コンベンション",
]
DEALER_COMPANY_RE = re.compile(
    r"ホンダカーズ|ネッツトヨタ|トヨタカローラ|カローラ[一-龥]{2,}|日産プリンス|日産サティオ|"
    r"マツダオートザム|スズキアリーナ|ポルシェセンター|レクサス[一-龥]{2,}|スバル東北|"
    r"[一-龥]{2,4}(?:マツダ|スバル|三菱|ダイハツ|スズキ|トヨタ|日産|ホンダ)(?![一-龥])|"
    r"アルパインスタイル|スーパーオートバックス|オートバックス|イエローハット|"
    r"アップガレージ|2りんかん|ナップス")
CAR_BRAND_RE = re.compile(
    r"トヨタ|ホンダ|日産|マツダ|スバル|三菱|ダイハツ|スズキ|レクサス|BYD|BMW|ポルシェ|"
    r"メルセデス|アウディ|ボルボ|ジープ|プジョー|シトロエン|ルノー|フォルクスワーゲン|"
    r"デリカ|クロストレック|ロードスター|CX-5")
STORE_VENUE_RE = re.compile(
    r"[一-龥A-Za-z0-9・]{2,}店(?:[で｜\s]|$)|ショールーム|販売店|ディーラー|BESTSHOP")


def is_small_dealer_event(ev):
    """販売店主催の小規模な展示会・試乗会・フェアなら True。
    大規模会場・メーカー直営拠点・メーカー主催は例外として残す。"""
    text = f"{ev.get('title','')} {ev.get('venue','')} {ev.get('desc','')}"
    if any(w in text for w in LARGE_VENUE_WORDS):
        return False
    dealer = bool(DEALER_COMPANY_RE.search(text))
    store = bool(STORE_VENUE_RE.search(text))
    brand = bool(CAR_BRAND_RE.search(text))
    if dealer:
        return True
    if store and brand:
        return True
    # 店舗名が出なくても、ブランドの試乗フェアは販売店イベントとみなす
    if "試乗" in text and brand and ("フェア" in text or store):
        return True
    return False


def event_identity_keys(ev):
    """firstSeen引き継ぎ用の安定キー群（正規化タイトル+開始日 / URL+開始日 / id）。"""
    keys = []
    nt = norm_title_for_dedup(ev.get("title", ""))
    sd = str(ev.get("startDate", ""))
    if nt and sd:
        keys.append(f"t|{ev.get('area','')}|{nt}|{sd}")
    url = str(ev.get("url", "")).split("?")[0].rstrip("/")
    if url and sd:
        keys.append(f"u|{url}|{sd}")
    if ev.get("id"):
        keys.append(f"i|{ev['id']}")
    return keys


def assign_first_seen(final_list, prev_events, today_dt):
    """各イベントに firstSeen（初回掲載日 YYYY-MM-DD）を付ける。

    - 前回events.jsonに同じイベント（安定キー一致、または is_same_event の
      あいまい一致）があれば、その firstSeen を引き継ぐ。
    - 前回データに firstSeen がまだ無い初回導入時は、既存イベントを
      FIRST_SEEN_SEED_DAYS_AGO 日前でシードして全件新着にしない。
      前回に無かったものだけ当日＝新着になる。
    - 以降、前回に無いものは当日＝新着。
    戻り値: (新着件数, 引き継ぎ件数, シード件数)
    """
    today_str = today_dt.isoformat()
    seed_str = (today_dt - datetime.timedelta(days=FIRST_SEEN_SEED_DAYS_AGO)).isoformat()
    prev_has_first_seen = any(valid_ymd(e.get("firstSeen")) for e in prev_events)

    prev_by_key = {}
    prev_norm = []
    for raw in prev_events:
        ev = normalize_event(raw)
        if not ev:
            continue
        ev["firstSeen"] = valid_ymd(raw.get("firstSeen"))
        prev_norm.append(ev)
        for k in event_identity_keys(ev):
            prev_by_key.setdefault(k, ev)
        # 生データ側のキー（タイトル表記が正規化で変わる場合の保険）
        for k in event_identity_keys(raw):
            prev_by_key.setdefault(k, ev)

    carried = seeded = 0
    for ev in final_list:
        if valid_ymd(ev.get("firstSeen")):
            carried += 1
            continue
        match = None
        for k in event_identity_keys(ev):
            if k in prev_by_key:
                match = prev_by_key[k]
                break
        if match is None:
            for prev in prev_norm:
                if is_same_event(prev, ev):
                    match = prev
                    break
        if match is not None:
            if valid_ymd(match.get("firstSeen")):
                ev["firstSeen"] = match["firstSeen"]
                carried += 1
            elif not prev_has_first_seen:
                ev["firstSeen"] = seed_str
                seeded += 1
            else:
                # 前回に居たのにfirstSeen欠落（途中導入等）は既存扱いでシード
                ev["firstSeen"] = seed_str
                seeded += 1
        else:
            ev["firstSeen"] = today_str
    new_count = sum(
        1 for e in final_list
        if 0 <= (today_dt - datetime.date.fromisoformat(e["firstSeen"])).days < NEW_DAYS
    )
    return new_count, carried, seeded


def validate_events(events, today_dt):
    """出力前の自動検証。過去記事を未来日程に混ぜないための最終関門。
    戻り値: (残すイベント, レポートdict)。疑わしいものは理由付きで落とすか修復し、
    会場プレースホルダ等は件数だけ数える。"""
    kept, dropped, repaired = [], [], []
    seen_keys = set()
    venue_placeholder = 0
    for ev in events:
        title = ev.get("title", "")
        try:
            sd = datetime.date.fromisoformat(str(ev.get("startDate", "")))
            ed = datetime.date.fromisoformat(str(ev.get("endDate") or ev.get("startDate", "")))
        except Exception:
            dropped.append((title, "日付不正")); continue
        if ed < sd:
            dropped.append((title, "終了日<開始日")); continue
        if ed < today_dt - datetime.timedelta(days=45):
            dropped.append((title, "45日以上過去")); continue
        if sd > today_dt + datetime.timedelta(days=400):
            dropped.append((title, "400日超未来")); continue
        # 住まい・住宅販売・リフォーム系は除外（建築・建造物の見学は残す）
        if is_housing_event(ev):
            dropped.append((title, "住まい・住宅系イベント")); continue
        # 販売店主催の小規模イベント（店舗の展示会・試乗会）は除外
        if is_small_dealer_event(ev):
            dropped.append((title, "販売店主催の小規模イベント")); continue
        # 記事そのもの（お知らせ・公開日が説明文）でイベント日程でないもの
        if re.match(r"^お知らせ[\s　]", title):
            dropped.append((title, "お知らせ記事")); continue
        # 明示年 < 開催年（過去年版の翌年繰り上げ）※シーズン/年度は除外済み
        plain = explicit_plain_years(title)
        if plain and sd.month >= 3 and max(plain) < sd.year:
            dropped.append((title, f"明示年{max(plain)}<開催年{sd.year}")); continue
        # 明示年 > 開催年でタイトルに月日がある場合は記事公開日を拾った誤り→修復
        if plain and min(plain) > sd.year:
            md = re.search(r"(\d{1,2})月(\d{1,2})日(?:[・〜~～-](\d{1,2})日)?", title)
            if md:
                try:
                    nsd = datetime.date(min(plain), int(md.group(1)), int(md.group(2)))
                    ned = datetime.date(min(plain), int(md.group(1)), int(md.group(3))) if md.group(3) else nsd
                    repaired.append((title, f"{sd}→{nsd}"))
                    ev["startDate"], ev["endDate"] = nsd.isoformat(), ned.isoformat()
                    sd, ed = nsd, ned
                except ValueError:
                    dropped.append((title, "明示年>開催年・修復不可")); continue
            else:
                dropped.append((title, f"明示年{min(plain)}>開催年{sd.year}")); continue
        # 曜日不一致（タイトル/説明の M/D(曜)・M月D日(曜) が開始日と合わない）
        wm = re.search(r"(\d{1,2})[/月](\d{1,2})日?\s*[（(]([月火水木金土日])[）)]", f"{title} {ev.get('desc','')}")
        if wm and (int(wm.group(1)), int(wm.group(2))) == (sd.month, sd.day) \
                and "月火水木金土日"[sd.weekday()] != wm.group(3):
            dropped.append((title, "曜日不一致")); continue
        # 過去記事: 公開日より45日以上前に始まる検索由来は過去開催
        pub = ev.get("pubDate") or ""
        if pub:
            try:
                if sd < datetime.date.fromisoformat(pub) - datetime.timedelta(days=45):
                    dropped.append((title, "公開日より過去開催")); continue
            except Exception:
                pass
        # タイトルリンクがカレンダー追加になっていたら詳細URLへ修復
        if is_calendar_url(ev.get("url")):
            fixed = detail_url_from_calendar(ev.get("url"))
            if fixed:
                ev["url"] = fixed; repaired.append((title, "カレンダー追加リンク→詳細URL"))
        if "Googleカレンダーに追加" in str(ev.get("desc", "")):
            ev["desc"] = re.sub(r"\s*カレンダー\s*Googleカレンダーに追加.*$", "", str(ev["desc"])).strip()
        # 説明文が次行の日付断片なら混入として空に
        if re.match(r"^\d{1,2}日\s*[月火水木金土日](?:曜|\s|$)", ev.get("desc", "")):
            ev["desc"] = ""; repaired.append((title, "説明文混入を除去"))
        # 重複（正規化タイトル+開始日）
        key = f"{norm_title_for_dedup(title)}|{ev['startDate']}"
        if key in seen_keys:
            dropped.append((title, "重複")); continue
        seen_keys.add(key)
        if ev.get("venue") in VENUE_PLACEHOLDERS or "詳細会場は公式確認" in str(ev.get("venue", "")) \
                or "公式ページ参照" in str(ev.get("venue", "")):
            venue_placeholder += 1
        kept.append(ev)
    report = {
        "checked": len(events), "kept": len(kept),
        "dropped": [{"title": t, "reason": r} for t, r in dropped],
        "repaired": [{"title": t, "detail": d} for t, d in repaired],
        "venuePlaceholder": venue_placeholder,
        "pastKept": sum(1 for e in kept if e["endDate"] < today_dt.isoformat()),
        "futureKept": sum(1 for e in kept if e["endDate"] >= today_dt.isoformat()),
    }
    for t, r in dropped:
        print(f"[VALIDATE-DROP] {r}: {t}")
    for t, d in repaired:
        print(f"[VALIDATE-FIX] {d}: {t}")
    print(f"[VALIDATE] 確認{report['checked']}件 残{report['kept']}件 "
          f"除外{len(dropped)}件 修復{len(repaired)}件 会場未確定{venue_placeholder}件 "
          f"過去{report['pastKept']}件 未来{report['futureKept']}件")
    return kept, report


def main():
    prev_events = []
    prev_state = {}
    if os.path.exists(EVENTS_FILE):
        try:
            with open(EVENTS_FILE, "r", encoding="utf-8") as f:
                prev_state = json.load(f)
                prev_events = prev_state.get("events", [])
        except Exception:
            prev_events = []
            prev_state = {}

    today_dt = now_jst().date()
    today_str = today_dt.isoformat()
    cutoff = (today_dt - datetime.timedelta(days=45)).isoformat()
    collected = []

    discovered_sources = list(prev_state.get("discoveredSources") or [])
    for target in PATROL_TARGETS + build_near_term_targets(today_dt) + discovered_sources:
        try:
            items = fetch_events_from_page(target, today_dt)
            print(f"[OK] {target['source']}: {len(items)}件")
            collected.extend(items)
        except Exception as err:
            print(f"[SKIP] {target['source']}: {err}")

    for rss in RSS_TARGETS:
        time.sleep(1.5)
        try:
            items = fetch_events_from_rss(rss, today_dt)
            print(f"[RSS] {rss['source']}: {len(items)}件")
            collected.extend(items)
        except Exception as err:
            print(f"[RSS-SKIP] {rss['source']}: {err}")

    collected.extend(get_core_official_events())

    # 趣味に合う新しい出典を自動発見して、その場で収集にも加える
    try:
        disc_items, discovered_sources, tried_domains = discover_new_sources(
            collected, PATROL_TARGETS + build_near_term_targets(today_dt) + discovered_sources, prev_state, today_dt
        )
        collected.extend(disc_items)
        print(f"[DISCOVER] 巡回先 自動発見分: {len(discovered_sources)}件 / 検索巡回: {len(RSS_TARGETS)}クエリ")
    except Exception as err:
        tried_domains = dict(prev_state.get("triedDomains") or {})
        print(f"[DISCOVER-SKIP] {err}")

    merged_list = []

    def upsert(ev):
        for i, existing in enumerate(merged_list):
            if is_same_event(existing, ev):
                merged_list[i] = merge_two_events(existing, ev)
                return
        merged_list.append(ev)

    for raw_prev in prev_events:
        # ニュース由来は毎回再収集で確認できたものだけ残す（過去記事の年取り違え防止）
        if "news.google.com" in str(raw_prev.get("url", "")):
            continue
        wm = re.search(r"(\d{1,2})/(\d{1,2})\s*[（(]([月火水木金土日])[）)]", str(raw_prev.get("title", "")))
        if wm:
            try:
                sd = datetime.date.fromisoformat(str(raw_prev.get("startDate", "")))
            except Exception:
                sd = None
            if sd and (int(wm.group(1)), int(wm.group(2))) == (sd.month, sd.day) and "月火水木金土日"[sd.weekday()] != wm.group(3):
                continue
        if raw_prev.get("endDate", "") >= cutoff:
            ev = normalize_event(raw_prev)
            if ev:
                upsert(ev)

    # 首都圏Car Event NAVIは件数が多いので、出典ごとに直近8件まで（宮城枠を圧迫しない）
    _src_counts = Counter()
    for raw in sorted(collected, key=lambda r: str(r.get("startDate", ""))):
        ev = normalize_event(raw)
        if not ev:
            continue
        if ev["area"] == "kanto" and ev["source"].startswith("Car Event NAVI"):
            if _src_counts[ev["source"]] >= 8:
                continue
            _src_counts[ev["source"]] += 1
        upsert(ev)

    final_list = []
    illum_count = {"miyagi": 0, "kanto": 0}
    merged_list.sort(key=lambda x: (0 if x.get("isOfficial") else 1, x.get("startDate", "")))
    for ev in merged_list:
        if ev["isIllumOnly"]:
            if illum_count.get(ev["area"], 0) >= 2:
                continue
            illum_count[ev["area"]] = illum_count.get(ev["area"], 0) + 1
        final_list.append(ev)

    for area in ("miyagi", "kanto"):
        for must_cat in ("車・バイク・レース", "ドローン", "撮影・写真"):
            has_any = any(e["area"] == area and e["category"] == must_cat and e["endDate"] >= today_str for e in final_list)
            if not has_any:
                for old in prev_events:
                    if old.get("area") == area and old.get("category") == must_cat and old.get("endDate", "") >= today_str:
                        ev = normalize_event(old)
                        if ev:
                            final_list.append(ev)
                            break

    for ev in final_list:
        ev["isRec"] = False
        sc, reason = calc_rec_score(ev)
        ev["_recScore"] = sc
        if reason:
            ev["recReason"] = reason

    for area in ("miyagi", "kanto"):
        future_evs = [e for e in final_list if e["area"] == area and e["endDate"] >= today_str]
        cap = max(2, min(len(future_evs), int(len(future_evs) * 0.18 + 0.5)))
        cands = sorted(
            [e for e in future_evs if e["_recScore"] >= 85 and not e["isIllumOnly"]],
            key=lambda x: (-x["_recScore"], x["startDate"]),
        )
        for e in cands[:cap]:
            e["isRec"] = True

    detail_fetch = 0
    venue_filled = 0
    final_list.sort(key=lambda x: (x.get("startDate", ""), x.get("title", "")))
    for ev in final_list:
        ev.pop("_recScore", None)
        has_valid_real_img = (
            not is_common_or_bad_image(ev.get("img"))
            and ev.get("imgVer", 0) >= IMG_CACHE_VER
        )
        need_img = not has_valid_real_img
        need_venue = venue_quality(ev.get("venue")) < 2

        if (need_img or need_venue) and ev.get("url") and not is_listing_url(ev["url"]) and detail_fetch < 100:
            info = fetch_detail_info(ev["url"], need_img=need_img, need_venue=need_venue)
            if need_img:
                ev["img"] = "" if is_common_or_bad_image(info["img"]) else info["img"]
                ev["imgVer"] = IMG_CACHE_VER
            if need_venue and info["venue"]:
                ev["venue"] = info["venue"]
                venue_filled += 1
            detail_fetch += 1
        elif not has_valid_real_img:
            ev["img"] = ""
            ev["imgVer"] = IMG_CACHE_VER

        if is_common_or_bad_image(ev.get("img")):
            ev["img"] = ""
        else:
            ev["img"] = normalize_image_url(ev["img"])
        ev["imgVer"] = IMG_CACHE_VER

    # 1) クエリ除去正規化したURLで全体カウントし、2件以上に出現する画像はすべて空にする
    global_img_counts = Counter(canonical_img_key(ev["img"]) for ev in final_list if canonical_img_key(ev["img"]))
    shared_global_keys = {k for k, cnt in global_img_counts.items() if cnt >= 2}

    # 2) 同一出典（source）内で同じ画像が2件以上使われている場合も共通OGPとみなして全件空にする
    by_source_counts = defaultdict(Counter)
    for ev in final_list:
        k = canonical_img_key(ev["img"])
        if k:
            by_source_counts[ev["source"]][k] += 1
    shared_source_pairs = {
        (src, k)
        for src, cnts in by_source_counts.items()
        for k, cnt in cnts.items()
        if cnt >= 2
    }

    for ev in final_list:
        k = canonical_img_key(ev["img"])
        if not k or k in shared_global_keys or (ev["source"], k) in shared_source_pairs:
            ev["img"] = ""

    final_list.sort(key=lambda x: (x.get("startDate", ""), x.get("title", "")))

    # 自己検証：直近30日以内のカードで同じ正規化画像が2件以上並んでいないか確認
    next30_limit = (today_dt + datetime.timedelta(days=30)).isoformat()
    next30_imgs = [
        canonical_img_key(e["img"])
        for e in final_list
        if e.get("endDate", "") >= today_str and e.get("startDate", "") <= next30_limit and canonical_img_key(e.get("img"))
    ]
    dup_next30 = {k: c for k, c in Counter(next30_imgs).items() if c >= 2}
    if dup_next30:
        for e in final_list:
            if canonical_img_key(e.get("img")) in dup_next30:
                e["img"] = ""
        dup_next30 = {}

    final_list, validation_report = validate_events(final_list, today_dt)
    new_count, fs_carried, fs_seeded = assign_first_seen(final_list, prev_events, today_dt)
    print(f"[NEW] 新着{new_count}件 / firstSeen引き継ぎ{fs_carried}件 / 既存シード{fs_seeded}件")
    final_list.sort(key=lambda x: (x.get("startDate", ""), x.get("title", "")))
    rec_total = sum(1 for e in final_list if e["isRec"])
    real_img_ok = sum(1 for e in final_list if e.get("img"))
    icon_fallback_cnt = len(final_list) - real_img_ok
    ref_only_venues = sum(1 for e in final_list if e.get("venue") in VENUE_PLACEHOLDERS)
    output = {
        "lastUpdated": now_jst().strftime("%Y/%m/%d %H:%M"),
        "count": len(final_list),
        "newCount": new_count,
        "events": final_list,
        "validation": validation_report,
        "discoveredSources": discovered_sources,
        "triedDomains": tried_domains,
    }
    with open(EVENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(
        f"保存完了: 全{len(final_list)}件 / 新着:{new_count}件 / 超おすすめ:{rec_total}件 "
        f"/ 個別実写:{real_img_ok}件 / ジャンルアイコン:{icon_fallback_cnt}件 "
        f"/ 全体重複除外:{len(shared_global_keys)}種 / 出典内重複除外:{len(shared_source_pairs)}種 "
        f"/ 直近30日重複:{len(dup_next30)}件 / 会場補完:{venue_filled}件 / 未補完:{ref_only_venues}件"
    )


if __name__ == "__main__":
    main()
# === ここまで貼り付いていればOK ===
