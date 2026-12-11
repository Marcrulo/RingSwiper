"""Danish jewellery webshops to download rings from.

Most shops here run on Shopify (catalogue at /products.json); a few run on
WooCommerce (catalogue at /wp-json/wc/store/v1/products). Both are detected
automatically. To add a shop, add its web address below. Shops that block automated
downloads, or have no rings, are skipped with a message, so it is safe to try.
"""

STORES = [
    # Jewellers and engagement-ring specialists
    "www.vibholm.dk",
    "www.caratdiamanter.dk",
    "guldcenter.dk",
    "guldsmedlind.dk",
    "houseofdiamonds.dk",
    "sisicph.dk",
    "smykkecenter.dk",
    "ure-smykker.dk",
    "aveny.dk",
    "hartmanns.com",
    "henrikorsnes.dk",
    "guldbech.dk",
    "duernesguld.dk",
    "gemmarii.dk",
    "guldsmedpade-shop.dk",
    "anotherslegacy.dk",
    "plaza.dk",
    "nordahlandersen.dk",
    "abelstedt.dk",
    "roughdiamondsjewellery.com",
    "handcraftedcph.com",
    "clearcarats.dk",
    "gindeberg.dk",
    "juvelgruppen.dk",
    "surel.dk",
    "christoffersenguld.dk",
    "www.chanti.dk",
    "guldsmykket.dk",
    "guldsmedegaarden.dk",
    "labdiamond.dk",
    "www.thiele.dk",
    # Danish jewellery brands
    "www.sophiebillebrahe.com",
    "dulongfinejewelry.com",
    "sorellejewellery.com",
    "carrarofinejewelry.com",
    "kinraden.com",
    "carolinelykken.dk",
    "sifjakobs.dk",
    "www.trinetuxen.com",
    "bybiehl.com",
    "jewlscph.com",
    "maanesten.com",
    "hannebloch.com",
    "storyjewellery.com",
    "seolgold.com",
    "shamballajewels.com",
    "www.ixstudios.dk",
    "enamel.dk",
    "www.pilgrim.net",
    "lulucopenhagen.com",
    "nunicopenhagen.com",
    "carre.dk",
    "spinningjewelry.com",
    "smykkeboxen.dk",
    "lineandjo.com",
]

# Collection names shops commonly use for their ring category, tried in order.
# If none exists, the whole catalogue is searched for rings instead.
RING_COLLECTIONS = [
    "rings",
    "all-rings",
    "ring",
    "fine-rings",
    "shop-rings",
    "jewelry-rings",
    "jewellery-rings",
    "bagues",
    "anillos",
    "ringe",
]


# Shops without a product feed: we read these category pages instead, page by page.
# Each entry: (what the category is, its address with {page} where the page number goes).
LISTING_PAGES = {
    "www.chanti.dk": [
        ("Forlovelsesringe", "https://www.chanti.dk/forlovelsesringe?p={page}"),
        ("Solitaireringe", "https://www.chanti.dk/p-ringe-solitaireringe?p={page}"),
        ("Allianceringe", "https://www.chanti.dk/p-ringe-allianceringe?p={page}"),
        ("Ringe med diamanter", "https://www.chanti.dk/p-ringe-med_diamanter?p={page}"),
    ],
    "guldsmykket.dk": [
        ("Forlovelsesringe", "https://guldsmykket.dk/shop/forlovelsesringe-3030c{page}.html"),
        ("Solitaire ringe", "https://guldsmykket.dk/shop/solitaire-fingerring-1647c{page}.html"),
        ("Alliance ringe", "https://guldsmykket.dk/shop/alliance-guld-ringe-1256c{page}.html"),
        ("Diamant ringe", "https://guldsmykket.dk/shop/diamant-guld-ringe-1255c{page}.html"),
        ("Lab grown diamant ringe", "https://guldsmykket.dk/shop/laboratorie-diamant-ringe-2540c{page}.html"),
    ],
}
