#!/usr/bin/env python3
"""Метки для рекламы: у каких цветов осталось мало размеров.

Читает товарный фид, считает размеры в наличии у каждого цвета модели
и пишет labels.csv: штрихкод + метка (malo / ok) одна на весь цвет.
Только чтение фида, на сайте и в рекламе скрипт ничего не меняет.

  FEED_URL=https://... python3 labels.py      обычный запуск
  python3 labels.py --feed файл.xml --list    проверка на файле со списком
"""
import argparse
import csv
import os
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict

# ---------- Настройки ----------
MIN_SIZES = 3            # меньше стольких размеров в наличии -> исключить
LABEL_LOW = "malo"       # исключить из рекламы
LABEL_OK = "ok"          # оставить
COL_ID = "g:id"                    # названия колонок = названия элементов в Mergado
COL_LABEL = "internal_label"       # не custom_label: те Meta отправляет на проверку правил

# Защита от сбоя фида: при срабатывании остаётся прошлый labels.csv
MIN_KEEP = 0.3           # товаров стало меньше 30% от прошлого раза
MAX_LOW = 0.5            # метку malo получило бы больше половины цветов обуви
# -------------------------------


class FeedError(Exception):
    pass


def download(url, tries=3):
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "feed-labels/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as e:  # адрес фида в сообщение не пишем: журнал публичный
            err = type(e).__name__
            if n + 1 < tries:
                time.sleep(15 * (n + 1))
    raise FeedError("фид не скачался (%s)" % err)


def parse(data):
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise FeedError("фид повреждён или скачался не полностью")
    items, seen = [], set()
    for node in root.iter("item"):
        d = {}
        for c in node:
            d.setdefault(c.tag.split("}")[-1], " ".join((c.text or "").split()))
        for f in ("id", "item_group_id", "title", "availability"):
            if not d.get(f):
                raise FeedError("у товара %s нет поля %s" % (d.get("id") or "без id", f))
        if d["id"] in seen:
            raise FeedError("штрихкод %s встречается дважды" % d["id"])
        seen.add(d["id"])
        items.append(d)
    if not items:
        raise FeedError("в фиде нет товаров")
    return items


def by_colour(items):
    """Цвет модели = группа + название + цвет."""
    g = defaultdict(list)
    for d in items:
        g[(d["item_group_id"], d["title"].casefold(), d.get("color", "").casefold())].append(d)
    return g


def sizes_in_stock(colour):
    return sorted({d["size"] for d in colour
                   if d.get("size") and d["availability"].lower().replace("_", " ") == "in stock"})


def has_sizes(colour):
    return any(d.get("size") for d in colour)


def decide(colour):
    # Сумки, кремы и другое без размера всегда остаются
    if not has_sizes(colour):
        return LABEL_OK
    # Женская, мужская и детская обувь — одно правило
    return LABEL_LOW if len(sizes_in_stock(colour)) < MIN_SIZES else LABEL_OK


def read_old(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        # по порядку колонок: название поля метки могло смениться
        return {r[0]: r[1] for r in list(csv.reader(f))[1:] if len(r) == 2}


def check(items, colours, old):
    if old and len(items) < len(old) * MIN_KEEP:
        raise FeedError("товаров стало %d вместо %d" % (len(items), len(old)))
    shoes = [c for c in colours.values() if has_sizes(c)]
    low = sum(decide(c) == LABEL_LOW for c in shoes)
    if not shoes or low > len(shoes) * MAX_LOW:
        raise FeedError("метку %s получили бы %d из %d цветов обуви" % (LABEL_LOW, low, len(shoes)))


def write(path, labels):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow([COL_ID, COL_LABEL])
        w.writerows(sorted(labels.items()))
    os.replace(tmp, path)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--feed", help="файл фида вместо FEED_URL")
    p.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "labels.csv"))
    p.add_argument("--list", action="store_true", help="показать исключённые цвета")
    p.add_argument("--force", action="store_true", help="не проверять резкие изменения")
    a = p.parse_args(argv)
    try:
        if a.feed:
            with open(a.feed, "rb") as f:
                data = f.read()
        elif os.environ.get("FEED_URL"):
            data = download(os.environ["FEED_URL"])
        else:
            raise FeedError("не задан FEED_URL")
        items = parse(data)
        colours = by_colour(items)
        old = read_old(a.out)
        if not a.force:
            check(items, colours, old)
    except FeedError as e:
        print("ОСТАНОВЛЕНО: %s. Прошлый labels.csv не изменён." % e, file=sys.stderr)
        return 1

    labels = {d["id"]: decide(c) for c in colours.values() for d in c}
    write(a.out, labels)

    low = [c for c in colours.values() if decide(c) == LABEL_LOW]
    selling = [c for c in low if sizes_in_stock(c)]
    print("Товаров: %d, цветов: %d" % (len(items), len(colours)))
    print("Исключить: %d цветов с 1-%d размерами и %d без наличия" % (
        len(selling), MIN_SIZES - 1, len(low) - len(selling)))
    print("Метка изменилась у %d штрихкодов" % sum(
        1 for k, v in labels.items() if k in old and old[k] != v))
    if a.list:
        for c in sorted(selling, key=lambda c: (c[0].get("gender", ""), c[0]["title"])):
            print("%s\t%s\t%s\t%s" % (c[0].get("gender", ""), c[0]["title"],
                                      ", ".join(sizes_in_stock(c)), c[0]["item_group_id"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
