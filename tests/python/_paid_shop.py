"""Turn the paid pack store back on inside one test process.

ThinkOS ships it switched off: no cloud host, no shop, an empty catalog (packs_fetch.CLOUD_HOST and the constants
below). The code is kept for a shop of its own, so its tests set the addresses it was written against and check it as
before. No network: each test puts its own stand-in for the cloud. test_no_upstream_contact.py pins the shipped state.
"""
import locked_slots
import packs_fetch
import packs_store
import paid_packs

CLOUD_HOST = "api.javisos.com"
SHOP_HOST = "my.javisos.com"


def turn_on():
    packs_fetch.CLOUD_HOST = CLOUD_HOST
    packs_store.PAID_BUY_HOST = SHOP_HOST
    paid_packs.API_ORIGIN = "https://" + CLOUD_HOST
    paid_packs.BUY_URL = f"https://{SHOP_HOST}/buy"
    paid_packs.CATALOG = {
        "javis.business": {
            "product": "javis.business",
            "name": {"vi": "Javis Business", "en": "Javis Business"},
            "icon": "/static/logos/javis-business.svg",
            "description": {
                "vi": "Cho nhiều người dùng chung một máy Javis: mỗi người một tài khoản, một Sub Brain riêng và đúng "
                      "quyền chủ máy cấp.",
                "en": "Lets several people share one Javis: each person gets an account, an own Sub Brain and exactly "
                      "the rights the owner gives.",
            },
            "buy_url": paid_packs.BUY_URL,
            "api_origin": paid_packs.API_ORIGIN,
        },
    }
    locked_slots.UPGRADE_HOST = "javisos.com"
    locked_slots.DEFAULT_UPGRADE_URL = "https://javisos.com/business"


# A stand-in for a default store: the shipped default is no store at all.
STORE_URL = "https://store.example.com/raw/index.json"


def store_on(url=STORE_URL):
    packs_store.STORE_MAC_DINH = url
