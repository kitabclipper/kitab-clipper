"""Builds the built-in stock picture pack (stock/pack).

    .venv\\Scripts\\python.exe tools\\build_stock_pack.py fetch  <raw folder>
    .venv\\Scripts\\python.exe tools\\build_stock_pack.py filter <raw folder>

fetch:  searches Openverse for CC0 and public-domain-mark pictures only,
        downloads them into <raw folder> with their licence and source.
filter: runs CLIP over them, drops pictures with people, religious images
        of other faiths, statues, text-heavy pictures and near duplicates,
        resizes the rest and writes stock/pack with stock.json, which keeps
        each picture's title, creator, licence and source page.

Every picture kept is CC0 or public domain, so no credit is legally needed;
the app still writes a credits file next to each video that uses them.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

PACK = ROOT / "stock" / "pack"
API = "https://api.openverse.org/v1/images/"
AGENT = "KitabClipper/0.1 (internal stock pack builder)"

# Search words and how many pictures to aim for after filtering.
TOPICS = {
    "mosque": 16, "mosque interior": 12, "minaret": 8, "mosque dome": 8,
    "islamic architecture": 12, "islamic geometric pattern": 12, "arabesque": 8,
    "mosque mihrab niche": 5, "islamic tiles": 8,
    "desert dunes": 10, "oasis": 5, "mountains": 10, "night sky stars": 10,
    "sunrise": 10, "sunset sky": 8, "clouds": 8, "sea waves": 8,
    "river": 6, "forest": 8, "garden flowers": 8, "olive tree": 4, "date palm": 5,
    "old books": 10, "library books": 8, "lantern": 6, "candle light": 4,
    # What books talk about, so a sentence about war can show a jet, one about
    # science a galaxy or a microscope, one about a disaster a storm.
    "fighter jet": 6, "military aircraft": 4, "warship": 4, "army tank": 4,
    "war ruins": 5, "nuclear explosion": 3, "barbed wire": 3,
    "white dove": 4, "olive branch": 3,
    "microscope": 3, "laboratory": 4, "galaxy": 5, "earth from space": 5, "bacteria microscopy": 3,
    "earthquake damage": 4, "lightning storm": 5, "flood": 3, "volcano": 3, "wildfire": 3,
    "gold coins": 4, "scales of justice": 3, "parliament building": 4,
    "hourglass": 3, "old clock": 3, "globe": 4, "telescope": 3,
    "factory": 4, "circuit board": 3, "steam train": 3, "ship at sea": 4,
    "wheat field": 4, "bread": 3, "birds flying": 5, "horse": 3, "seedling": 3, "rain": 4,
    "prayer beads": 4, "prayer rug": 3, "quill pen": 3,
}
# No Arabic writing in the pack (calligraphy, manuscripts, inscriptions): the
# captions carry the words, and sacred text should not sit behind them.
# Topics renamed after pictures were already fetched under the old name.
RENAMED = {"mihrab": "mosque mihrab niche"}

MIN_SHORT_SIDE = 900
LONG_SIDE = 2000


def search(query: str, page: int) -> list[dict]:
    params = urllib.parse.urlencode({"q": query, "license": "cc0,pdm", "size": "large", "page_size": 20, "page": page, "mature": "false"})
    req = urllib.request.Request(f"{API}?{params}", headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get("results", [])


def download_url(item: dict) -> str:
    url = item["url"]
    # Wikimedia originals can be 20 MB; ask its own resizer for a copy. It only
    # serves set widths (https://w.wiki/GHai), so use 1920, the nearest one.
    if "upload.wikimedia.org/wikipedia/commons/" in url and "/thumb/" not in url and (item.get("width") or 0) > 1920:
        head, name = url.rsplit("/", 1)
        url = f"{head.replace('/commons/', '/commons/thumb/')}/{name}/1920px-{name}"
    return url


def fetch(raw: Path) -> None:
    raw.mkdir(parents=True, exist_ok=True)
    meta_file = raw / "meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
    for topic, want in TOPICS.items():
        pages = 1 if want <= 8 else 2
        for page in range(1, pages + 1):
            try:
                results = search(topic, page)
            except Exception as e:
                print(f"search failed for {topic!r}: {e}")
                break
            time.sleep(3.5)  # stay well inside the anonymous rate limit
            for item in results:
                if item["id"] in meta or item.get("license") not in ("cc0", "pdm"):
                    continue
                if min(item.get("width") or 0, item.get("height") or 0) < MIN_SHORT_SIDE:
                    continue
                url = download_url(item)
                data = None
                for attempt in range(3):
                    try:
                        req = urllib.request.Request(url, headers={"User-Agent": AGENT})
                        with urllib.request.urlopen(req, timeout=40) as r:
                            data = r.read(30 * 1024 * 1024)
                        break
                    except urllib.error.HTTPError as e:
                        if e.code != 429:
                            print(f"  skip {item['id']}: {e}")
                            break
                        print("  asked to slow down; waiting 60 s")
                        time.sleep(60)
                    except Exception as e:
                        print(f"  skip {item['id']}: {e}")
                        break
                if data is None:
                    continue
                (raw / f"{item['id']}.bin").write_bytes(data)
                meta[item["id"]] = {
                    "query": topic,
                    "title": item.get("title") or "",
                    "creator": item.get("creator") or "",
                    "license": item["license"],
                    "license_url": item.get("license_url") or "",
                    "source": item.get("foreign_landing_url") or item.get("url"),
                    "provider": item.get("provider") or "",
                }
                time.sleep(2.0)  # be gentle with Wikimedia and Flickr
            meta_file.write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
            print(f"{topic} page {page}: {len(meta)} downloaded so far")


# Anything matching these better than the scene labels is left out.
PEOPLE = [
    "a person", "people", "a crowd of people", "a man", "a woman", "a child", "a face", "a selfie",
    "a couple", "silhouettes of people", "a miniature painting with figures",
]

# Removed after looking at them, with the reason. Openverse ids.
EXCLUDE = {
    "2fd4c71f-9739-4542-a814-9441fd32790e": "people sitting in the desert",
    "ff664812-32d3-43e2-86c7-2d744eae30fc": "a couple walking on a dune",
    "855ed826-1ae2-4868-a3ba-e69b91508b8b": "Persian miniature with people",
    "e3e446e8-cdaf-4523-8ba0-7460b7ffe5c4": "temple ruins",
    "7324d55f-2fd9-4090-886b-5d6473209dce": "person on a cliff edge",
    # Hand review of the full pack, 2026-12-09.
    "9283a4b2-d55d-4f4f-90a4-35e1f3b5597f": "rocket with a NASA logo",
    "54930d9c-432b-49f9-a91c-8135798b3dc2": "shadows of people on the sand",
    "94fda6de-a981-4248-9ff7-7f7e96057f1b": "a small figure walking by the tower",
    "e19ce6a5-7e73-47d2-8160-6f1f32a2e0af": "unclear dark shape",
    "a63a562f-2ff0-4082-96c9-63d085fa6bef": "Arabic writing: inscription border",
    "9a716f3c-28ec-4ea5-92de-f4b77a6bb578": "Arabic writing: inscription band",
    "d6e66531-6baf-49e7-9374-490938bf11a2": "text labels on the picture",
    "3de22798-186a-4efd-8b6b-2a5616b66c94": "handwritten caption",
    "877fd590-1ced-4fca-a00f-8ecf6ca25547": "a floor plan",
    "03358bb1-86e2-47db-ab82-a398713df6fa": "Arabic writing: calligraphy panel and roundels",
    "645d2d08-b9ce-4a77-892c-ddc8238ff8a7": "Arabic writing: calligraphy roundels in the dome",
    "c1aaecb2-e035-42b4-9117-2b53d00cef83": "Arabic writing: mihrab covered in calligraphy",
    "864c191a-e399-4e9d-b6f7-b5ee152f791d": "Arabic writing: mihrab with an inscription border",
    "6124ec40-20f6-489f-8a1d-7ec7b1f8ea1c": "Arabic writing: mihrab with calligraphy plaques",
    "ca201722-dc76-491e-afc8-9dd3fb248d00": "Arabic writing: carved panel with an inscription band",
    "b8729389-8084-4ad7-8757-c364908bb484": "Arabic writing: calligraphy on the wall niche",
    "972254cf-1dd9-4f68-b2fe-6f39bf6f1274": "Arabic writing: Arabic sign above the door",
    "7cb19d4e-05f6-4173-b0db-233e0e78e773": "people and cars below the mosque",
    "f8185f28-def7-4580-85e2-c7f01501231d": "crowd below the mosque",
    "ea6b6168-185e-4c8e-8efb-36f52fc72383": "Ziyarat-e-Sakhi shrine, Kabul",
    "7fc14e83-fb26-4f89-a0d4-4f2a81a2494b": "Qadamgah, a footprint shrine",
    "df170b83-bcd8-4d17-9abc-dade66531cca": "mosque holding the tomb of Imam Abu Hanifa",
    "4be2bca7-ff6f-49fe-bbd8-eaf51299be19": "manuscript of a named poet",
    "5008f32d-c6de-4e79-ace1-b622712bd54b": "manuscript of a named poet",
    "57732201-31b1-4e30-a70e-6f31dfa00e9b": "royal decree with a ruler seal",
    "0994af13-58c8-405e-ba7a-b7a724b3af24": "street with people",
    "1afd605a-ef1a-4ac6-8691-a44796e1ddbc": "Tamil palm-leaf text",
    "8a91d748-b1c7-47f6-8b01-cdf90779c9a3": "readable book titles",
    "1208f6bb-ee9b-4f5c-826f-c6b119798e94": "man sitting",
    "56f19cbd-3a8e-4c01-a67a-5efe88f44316": "readable book titles",
    "74b3306e-c465-41cd-8787-c7662edd15fc": "man at bookshelf",
    "bdda660b-232d-4bb5-aa94-0dc5dfc2c749": "street with cars and wires",
    "12df787d-f40d-4e6f-8ff4-747cfd030ab4": "name roundel of a specific person",
    "e162bfe5-9841-4ee7-af1d-492f37efaa15": "readable book titles",
    "90179bbf-88e1-4f03-b141-00f281bd5b76": "figure on dune",
    "37d025c7-c024-4fdf-b53e-67d2a14518a5": "Armenian Christian manuscript",
    "9cf74039-cf37-4824-92f7-d2bc5f55f9c6": "people by the tower",
    "732a7ea2-c024-4dd7-9033-fce7678dbe3f": "man sitting",
    "5d352ff7-b5ce-4223-b48d-004fef9cfe32": "readable book titles",
    "09230d69-542d-4d77-b43f-fd1b11b80389": "bare archive corridor",
    "54d4457a-9267-4daa-884f-1a44b13e3674": "bare archive corridor",
    "56f258fd-f84a-4737-aece-02f5023588d3": "people in hall",
    "52c47137-e9c7-4325-a97e-184962600772": "Latin manuscript",
    "b8b42110-12c8-41ec-b60b-d7faf904fd4b": "Japanese book titles",
    "10c094ec-a214-4a7a-8bf5-6f202e09e405": "people praying",
    "39bf005e-5105-4beb-bc49-bd07e617b7a1": "small figures on dune",
    "9d9a425e-1e55-4421-92db-1d148cd543e3": "people in mosque",
    "290e1742-f737-4af5-b669-66334923c50e": "woman walking",
    "a28d2fd9-c6e8-41a8-aa28-2697f0a6040e": "readable English book titles",
    "12f3d191-973b-47d1-990b-4f25aa3bb714": "small figure on dune",
    "82ce0a7a-a162-4348-944a-461022717885": "name roundel of a specific person",
    "1422ffe4-cb60-44a5-91fb-f9f115ab0ae5": "street with cars and wires",
    "41d20d96-baa7-4db4-a6ea-86693173a607": "shop clutter",
    "f486fd00-126e-46b6-8092-a54ee22367b0": "sect title roundel",
    "8c4820d7-66bc-41c2-8adf-e272f4bdc332": "street with cars and wires",
    "e4cb9f77-8805-4123-aed4-60a278d734f0": "people in street",
    "aba888db-460b-4f83-917d-4cc1aaf106fd": "readable English book titles",
    "2165cd73-6c7f-404f-b2dc-442393c5660a": "person holding books",
    "71a472fc-7d77-4874-94ee-f888171a6ddd": "people praying",
    "3a5e7e5a-e0aa-485c-badc-3b55ae110cd0": "man sitting",
    "fc71ef8e-0b55-4c66-98c3-9769b6d8d6e3": "standing figure",
    "6f4cd2dc-4ffe-4004-95df-83918294deee": "street with people",
    "ea32a922-019f-4499-85ef-4774e276eb59": "old photo with caption",
    "075725e5-9d80-40e8-bfd2-31e742afd9d3": "street with person",
    "5bc5014a-6205-4569-a3ab-acb52178ee75": "readable English book titles",
    "c83d12b3-1c2b-439f-bbac-48c94ed90743": "empty shopping hall",
    "acdb5fa0-100d-478e-a46e-fd046feb6d90": "readable English book titles",
    "ae59ad1d-4f38-4314-946f-d2ca12c4f45a": "Babylonian tablet",
    "2c130d66-b3b1-485d-a0a3-3f6dcb945e2a": "Japanese temple lanterns",
    "1f48565f-6359-4db3-85e3-5edabde72290": "person by tree",
    # Hand review of the topic pictures, 2026-12-09 (second pass).
    "77a8baa2-a213-456a-bce3-0b8651edc882": "calligraphy roundel on the wall",
    "a8eba126-bdc7-4f32-a466-624116a458b1": "chocolate coins with a menorah",
    "83dab32f-df2b-41d2-a93e-a1553121835d": "coin display with a text card",
    "e6c29003-bbc4-4766-9629-c4fc7e135472": "shop sign and people",
    "02d74339-1a01-435f-9bf6-72899223a76d": "small people in the courtyard",
    "92e93e7f-b133-4a74-81b9-1db17000d487": "coin with a face",
    "a0415090-3bbb-4e99-b35a-538283dcf1a1": "coins with figures",
    "670572be-976b-4000-96b3-1678fdfce22d": "watermark",
    "25deb135-43b1-40c5-921b-a5a898cf5307": "clipart on a fake transparent background",
    "c0e9285c-2449-4095-ae1f-849325bc1224": "printed plate caption",
    "dd6965f0-b2f6-46a9-989e-8630e0967b2f": "watermark text",
    "48a2b9e9-09f3-428a-b876-2a0947329c6b": "carved inscription band",
    "7fb2e798-ec81-4929-86b5-8fec3ac88a73": "people in the dunes",
    "a485bf4f-2e0e-4a1f-9f1d-88c7e9a769c4": "botanical print with captions",
    "95a80c7b-c40a-4d92-b4db-549de72bfc61": "US Air Force lettering",
    "078f977f-b1d5-4187-9d6f-96644ee0ab69": "clipart on white",
    "f4e0c8af-5f41-489d-96cc-0205cc21c589": "printed plate caption",
    "e020b14a-63a7-4301-b035-7fd9c9af70ea": "bag label text",
    "a475f160-0729-4c5a-9658-df825c5f9bfe": "company name on the plane",
    "2d0e307c-cb77-4ff2-a3d5-980857455869": "people on the airfield",
    "2bc9c890-6609-40ec-95a6-2815286c9b43": "printed plate caption",
    "47092343-4186-43de-99f8-a3c7da7eaf8d": "Alhambra wall calligraphy",
    "cebde2d9-fd58-4b3c-a1a2-9e35f1c71409": "printed plate caption",
    "bda55e64-db79-4d37-92f3-3b65fe13a70d": "printed plate caption",
    "ca05db84-c8d4-4268-8e23-09251b74c5d1": "printed plate caption",
    "d907f488-5f76-4395-9377-5a2b32a6eca0": "Arabic inscription bands",
    "78e0aba5-10bf-439d-9520-ac6d7cd7536e": "person and billboard",
    "df961524-8be3-4dd6-8bcb-b30ed2e83933": "printed plate caption",
    "4f7dc6ec-9e80-437d-aef8-6d756f52cdde": "person silhouette",
    "bb102642-154f-4aba-9168-fd13bb647a36": "small people at the base",
    "48776acd-b9de-448f-8075-b15163dafbd5": "mihrab with Arabic calligraphy",
    "f3706511-8d02-4bbb-958e-939ecfedf8d8": "museum sign text",
    "a30bc7bc-984c-4d1a-b3c4-e371b3367883": "lettering on the plane",
    "3ff59d3a-ae26-41af-b35f-9e879cc9460b": "printed plate caption",
    "8bb89fc9-30a4-4346-bf47-b6848e0451ef": "printed plate caption",
    "c5ce1e33-43b0-44c5-a78e-adc0ab33486d": "printed plate caption",
    "63d16c24-dcbc-46ed-bf97-aea248744b36": "postcard with caption and people",
    "faa047c0-5da3-4975-8666-a02dc1904b0d": "Arabic inscription and caption",
    "600f8f19-9137-4395-b7ce-b1b851c60fd7": "museum label text",
    "036f7e2e-08de-42d6-afff-bf5c439b2573": "clock tower with Arabic writing",
    "f87d6e3a-1179-47b5-a6a8-6dda7638d067": "person under the sky",
    "55b83ee9-206d-4f6b-ab5d-5859f08657fe": "clipart on a fake transparent background",
    "7aa4b476-5f28-4e95-b1ea-e303b4814184": "coin with royal arms text",
    "422665ff-a900-4667-8e73-e845f084b00d": "building sign text",
    "5c003d81-70e5-49bc-851b-fe2aed7c70c1": "Alhambra carving with calligraphy",
    "4a6b46a2-a20d-4f16-b0a1-75f37dafc136": "clipart on a fake transparent background",
    "d79252a3-529c-4ac3-8a4b-26993df17ad9": "possible person in rubble",
    "a2983fbf-7686-482e-8f1a-357435d763f2": "thin strip, crops badly",
    "1e07140c-e7fe-4259-b03f-f0252ad6cbcd": "mihrab inscription",
    "4325595b-1e3b-46ba-9d99-5da38b6f95b8": "people on the street",
    # Third pass: copies of removed pictures, and runners-up that came in.
    "4258b47c-3c57-4f4c-ac08-4e73551acfae": "coins with figures (copy)",
    "6182aeb3-6a9f-476e-8395-8e4b14fd151e": "clipart tank (copy)",
    "63890853-c30c-4e12-bb61-16eb97cee260": "clipart tank (copy)",
    "aa8ef6ce-821f-471b-8d8b-23bca7b3d297": "coin with a figure and script",
    "32dcd73a-b88b-4015-b521-4af2b16df818": "mihrab with Arabic calligraphy (copy)",
    "1d8b4c6b-9794-4691-ae3d-9a9f48f6659c": "script band on the facade",
    "78f82d89-f386-4e52-8e62-d101b82d9d00": "printed plate caption",
    "cbbb4fee-e23b-4a0c-8ff0-f6390cb416a5": "small sign by the door",
    "93f0a492-396d-4d4a-9424-aa977c769926": "clipart on white",
    "120a4453-caf8-49f8-8424-9919aead9f90": "split photo with a white strip",
    "e026d009-99cd-4b9d-8d10-4a959b278663": "printed plate caption",
    "502c22e2-ca2d-4ae9-926c-5c4494262cb8": "Arabic calligraphy band around a chandelier",
}
UNSUITABLE = [
    "a church", "a christian cross", "a statue", "a sculpture of a person", "a religious icon painting",
    "a hindu temple deity", "a buddha statue", "a painting of people", "bottles of wine", "a pig", "a dog",
    "a page of text", "a poster with text", "a map", "a diagram", "a logo", "a car", "a modern city street",
    "a gravestone", "a gun or rifle", "a flag",
    # Nothing relating to prophets or people, to avoid any controversy.
    # (Shrines and tombs are left to the title check and hand review: to CLIP a
    # domed tomb and an ordinary mosque look the same.)
    "a portrait", "a name in a round emblem", "a crowd",
    # No Arabic writing.
    "arabic calligraphy", "arabic writing", "a handwritten manuscript page", "an inscription",
]
# The same rule applied to each picture's recorded title and description.
TITLE_BLOCK = re.compile(
    r"prophet|\bnabi|nabaw|messenger of|\brasul|tomb|shrine|mausole|\bmazar|ziyara|ziarat|dargah|\bgrave|"
    r"burial|cemetery|portrait|imambara|emambara|calligraph|manuscript|quran|koran|qur.an|inscription|kufic|naskh|thuluth|nasta.?liq|\bsaint|\bimam\b|hazrat|\bsufi|pilgrim|worshipp|praying|\bcrowd|people|"
    r"\b(?:man|men|woman|women|boy|girl|child|children)\b",
    re.IGNORECASE,
)
SCENES = [
    "a mosque", "the inside of a mosque", "a minaret", "a dome", "islamic architecture", "an islamic geometric pattern",
    "decorated tiles", "an arch", "a desert", "sand dunes", "an oasis", "mountains", "a starry night sky",
    "a sunrise", "a sunset", "clouds", "the sea", "a river", "a forest", "flowers", "a garden", "trees", "palm trees",
    "old books", "a library", "a lantern", "candle light", "a landscape", "the moon", "a lake",
    "a fighter jet", "a military plane", "a warship", "a tank", "ruins of a destroyed building", "a mushroom cloud explosion",
    "barbed wire", "a white dove", "an olive branch", "a microscope", "a science laboratory", "a galaxy",
    "the earth from space", "bacteria under a microscope", "earthquake damage", "lightning", "a flood", "a volcano",
    "a forest fire", "gold coins", "scales of justice", "a government building", "an hourglass", "a clock", "a globe",
    "a telescope", "a factory", "a circuit board", "a train", "a ship", "a wheat field", "bread", "birds flying",
    "a horse", "a seedling", "rain", "prayer beads", "a prayer rug", "a quill pen",
]


def filter_pack(raw: Path) -> None:
    import numpy as np
    from PIL import Image

    from kitab import clip

    meta = json.loads((raw / "meta.json").read_text(encoding="utf-8"))
    files, ids = [], []
    for item_id in meta:
        f = raw / f"{item_id}.bin"
        try:
            with Image.open(f) as im:
                im.verify()
        except Exception:
            continue
        files.append(f)
        ids.append(item_id)
    print(f"checking {len(files)} pictures with CLIP")
    vecs = clip.embed_images(files)

    labels = PEOPLE + UNSUITABLE + SCENES
    probs = clip.zero_shot(vecs, labels)
    n_bad = len(PEOPLE) + len(UNSUITABLE)
    bad = probs[:, :n_bad].sum(axis=1)
    scene_probs = probs[:, n_bad:]

    # Small people vanish when CLIP sees the whole picture. Check the part the
    # video actually shows (a tall 9:16 crop) in three pieces, top to bottom.
    from PIL import ImageOps

    text_vecs = clip.embed_texts([f"a photo of {label}." for label in labels])
    for i, f in enumerate(files):
        with Image.open(f) as im:
            tall = ImageOps.fit(im.convert("RGB"), (900, 1600))
        tiles = [tall.crop((0, y, 900, y + 900)) for y in (0, 350, 700)]
        logits = 100.0 * clip.embed_images(tiles) @ text_vecs.T
        logits -= logits.max(axis=1, keepdims=True)
        tile_probs = np.exp(logits) / np.exp(logits).sum(axis=1, keepdims=True)
        worst = int(np.argmax(tile_probs[:, :n_bad].sum(axis=1)))
        if tile_probs[worst, :n_bad].sum() > bad[i]:
            bad[i] = tile_probs[worst, :n_bad].sum()
            probs[i, :n_bad] = tile_probs[worst, :n_bad]

    # Build into a fresh folder and swap it in only at the end, so a crash
    # part way leaves the current pack whole.
    build = PACK.with_name("pack.new")
    if build.exists():
        shutil.rmtree(build)
    build.mkdir(parents=True)
    removed = [i for i, item_id in enumerate(ids) if item_id in EXCLUDE]
    removed_vecs = vecs[removed] if removed else None
    kept, rejected, kept_vecs = [], [], []
    per_topic: dict[str, int] = {}
    order = np.argsort(bad)  # cleanest first
    for i in order:
        item_id, m = ids[i], meta[ids[i]]
        topic = RENAMED.get(m["query"], m["query"])
        reason = ""
        if topic not in TOPICS:
            reason = f"topic {topic!r} no longer in the list"
        elif item_id in EXCLUDE:
            reason = f"removed by hand: {EXCLUDE[item_id]}"
        elif removed_vecs is not None and float(np.max(removed_vecs @ vecs[i])) > 0.93:
            # The same picture can come back under another search with a new
            # id; a picture removed by hand stays removed in every copy.
            reason = "copy of a picture removed by hand"
        elif TITLE_BLOCK.search(m["title"]):
            reason = f"title mentions {TITLE_BLOCK.search(m['title']).group(0)!r}"
        elif bad[i] > 0.18:
            worst = labels[int(np.argmax(probs[i, : len(PEOPLE) + len(UNSUITABLE)]))]
            reason = f"looks like {worst}"
        elif kept_vecs and float(np.max(np.stack(kept_vecs) @ vecs[i])) > 0.93:
            reason = "near duplicate"
        elif per_topic.get(topic, 0) >= TOPICS[topic]:
            reason = "topic full"
        if reason:
            rejected.append({"id": item_id, "reason": reason, "title": m["title"]})
            continue

        with Image.open(files[i]) as im:
            im = im.convert("RGB")
            scale = min(1.0, LONG_SIDE / max(im.size))
            if scale < 1.0:
                im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
            buf = BytesIO()
            im.save(buf, "JPEG", quality=84, optimize=True, progressive=True)
        data = buf.getvalue()
        name = f"{len(kept) + 1:03d}.jpg"
        (build / name).write_bytes(data)
        top = np.argsort(scene_probs[i])[::-1][:3]
        kept.append({
            "file": name,
            "sha256": hashlib.sha256(data).hexdigest(),
            "tags": [SCENES[t].removeprefix("a ").removeprefix("an ").removeprefix("the ") for t in top],
            "query": topic,
            "title": m["title"], "creator": m["creator"], "license": m["license"],
            "license_url": m["license_url"], "source": m["source"], "provider": m["provider"],
            "openverse_id": item_id,
        })
        kept_vecs.append(vecs[i])
        per_topic[topic] = per_topic.get(topic, 0) + 1

    (build / "stock.json").write_text(json.dumps({"pictures": kept}, indent=1, ensure_ascii=False), encoding="utf-8")
    # Small previews for the Pictures grid, so a laptop never decodes 160
    # full-size photos to draw small squares.
    sys.path.insert(0, str(ROOT / "engine"))
    from kitab.thumbs import make as make_thumb
    for k in kept:
        make_thumb(build / k["file"], build / "thumbs" / (Path(k["file"]).stem + ".jpg"))
    # Swap the files, not the folder: an open Kitab Clipper window keeps the
    # folder itself in use, and Windows will not delete a folder in use.
    PACK.mkdir(parents=True, exist_ok=True)
    (PACK / "thumbs").mkdir(exist_ok=True)
    for old in [*PACK.iterdir(), *(PACK / "thumbs").iterdir()]:
        if old.is_file():
            old.unlink()  # includes the old index.npz; the app rebuilds it
    for new in (build / "thumbs").iterdir():
        new.rename(PACK / "thumbs" / new.name)
    (build / "thumbs").rmdir()
    for new in build.iterdir():
        new.rename(PACK / new.name)
    build.rmdir()
    (raw / "rejected.json").write_text(json.dumps(rejected, indent=1, ensure_ascii=False), encoding="utf-8")
    size = sum(f.stat().st_size for f in PACK.glob("*.jpg")) / 1e6
    print(f"kept {len(kept)} pictures ({size:.0f} MB), rejected {len(rejected)}")


if __name__ == "__main__":
    step, folder = sys.argv[1], Path(sys.argv[2])
    {"fetch": fetch, "filter": filter_pack}[step](folder)
