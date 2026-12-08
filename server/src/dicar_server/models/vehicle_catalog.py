from typing import Literal

from pydantic import BaseModel

Series = Literal["dynasty", "ocean", "other"]


class VehiclePaint(BaseModel):
    id: str
    name: str
    hex: str
    image: str | None = None


class VehicleModel(BaseModel):
    id: str
    brand: str
    series: Series
    name: str
    name_zh: str | None = None
    aliases: tuple[str, ...] = ()
    body_type: str | None = None
    powertrains: tuple[str, ...] = ()
    generation: str | None = None
    model_year: int | None = None
    dilink_version: str | None = None
    compatibility: str = "unknown"
    paints: tuple[VehiclePaint, ...] = ()

    def paint(self, paint_id: str) -> VehiclePaint | None:
        return next((paint for paint in self.paints if paint.id == paint_id), None)


# The palette approximates the factory paints shown in the supplied regional catalog.
PALETTE = {
    "white": "#f3f3ef", "silver": "#bcc2c7", "light_grey": "#969da3", "dark_grey": "#50565c",
    "black": "#191b1e", "champagne": "#c9b89e", "ice_blue": "#a9c6d9", "blue": "#477eac",
    "dark_blue": "#253b58", "teal": "#457f82", "sage_green": "#a1b3a1", "dark_green": "#384d43",
    "lime_green": "#c4db42", "red": "#b32632", "burgundy": "#702d3d", "pink": "#e4bac5",
    "purple": "#a49abf", "orange": "#d98642", "yellow": "#e6c449", "brown": "#806855",
    "beige": "#dbd2be",
}

_SKIING_WHITE = ("skiing_white", "white")
_POLAR_WHITE = ("polar_white", "white")
_OBSIDIAN_BLACK = ("obsidian_black", "black")
_TIME_GREY = ("time_grey", "dark_grey")
_RUBY_RED = ("ruby_red", "red")
_ATLANTIS_GREY = ("atlantis_grey", "dark_grey")
_INDIGO_GREY = ("indigo_grey", "light_grey")
_BAMBOO_GREEN = ("bamboo_green", "sage_green")
_GLAZED_SILVER = ("glazed_silver", "silver")
_ARMOUR_BLACK = ("armour_black", "black")

_PICTURED_PAINTS = {
    "atto_3_evo": (
        ("iris_blue", "blue"), ("atlantis_blue", "dark_blue"), _RUBY_RED,
        _SKIING_WHITE, _TIME_GREY, _OBSIDIAN_BLACK,
    ),
    "dolphin": (_SKIING_WHITE, _TIME_GREY, _OBSIDIAN_BLACK),
    "dolphin_g_dmi": (
        _SKIING_WHITE, ("oxford_white", "white"), _TIME_GREY, _OBSIDIAN_BLACK,
        ("ocean_blue", "blue"), ("orange_sunset", "orange"),
    ),
    "seagull": (
        ("lime_green", "lime_green"), ("polar_night_black", "black"),
        ("ice_blue", "ice_blue"), _SKIING_WHITE,
    ),
    "seal": (
        _POLAR_WHITE, _ATLANTIS_GREY, _INDIGO_GREY, ("lavender_grey", "purple"),
        _OBSIDIAN_BLACK, _RUBY_RED,
    ),
    "seal_06_touring": (
        ("atlantis_blue", "blue"), ("sandstone", "beige"), _POLAR_WHITE, _OBSIDIAN_BLACK,
    ),
    "sealion_07_ev": (_POLAR_WHITE, _ATLANTIS_GREY, _INDIGO_GREY, _OBSIDIAN_BLACK),
    "song_plus": (("snow_white", "white"), ("boundless_cloud", "beige"), _TIME_GREY, _OBSIDIAN_BLACK),
    "tang": (("mountain_grey", "dark_grey"), ("silver_sand_black", "black")),
    "yuan_plus": (_SKIING_WHITE, ("surfing_blue", "teal"), _TIME_GREY, _OBSIDIAN_BLACK),
    "yuan_up": (_SKIING_WHITE, ("hiking_green", "sage_green"), _TIME_GREY, _OBSIDIAN_BLACK),
}

_OTHER_PAINTS = {
    "han": (
        ("silver_glaze_white", "white"), ("xuankong_black", "black"),
        _TIME_GREY, ("weiyang_grey", "light_grey"),
    ),
    "han_l": (_BAMBOO_GREEN, _GLAZED_SILVER, _ARMOUR_BLACK, ("blade_grey", "dark_grey")),
    "tang_l": (
        _BAMBOO_GREEN, ("star_grey", "dark_grey"), _ARMOUR_BLACK,
        ("fluorite_white", "white"), _GLAZED_SILVER,
    ),
    "da_tang": (
        _OBSIDIAN_BLACK, ("golden_beige", "champagne"), ("mountain_green", "dark_green"),
        ("imperial_red", "red"), ("mountain_grey", "dark_grey"),
    ),
    "song_ultra": (
        ("snow_mountain_white", "white"), ("mist_purple", "purple"), ("volcanic_grey", "dark_grey"),
        ("galaxy_beige", "beige"), _OBSIDIAN_BLACK, ("palm_green", "dark_green"),
    ),
    "seal_06_gt": (
        ("portia_rose", "pink"), ("mirror_sea_silver", "silver"), ("aurora_purple", "purple"),
        ("aegean_blue", "blue"), ("tumbleweed_green", "sage_green"), _OBSIDIAN_BLACK,
    ),
    "sealion_06": (
        ("smoky_grey", "dark_grey"), ("cloud_grey", "light_grey"), ("snow_white", "white"),
        ("warm_white", "white"), ("ocean_green", "teal"), _GLAZED_SILVER,
    ),
}


def model_paints(key: str) -> tuple[VehiclePaint, ...]:
    pictured = key in _PICTURED_PAINTS
    paints = _PICTURED_PAINTS.get(key, _OTHER_PAINTS.get(key, ()))
    result = []
    for paint_id, hue in paints:
        name = paint_id.replace("_", " ").title()
        image = f"/app-assets/vehicles/byd/{key}/{paint_id}.webp" if pictured else None
        result.append(VehiclePaint(id=paint_id, name=name, hex=PALETTE[hue], image=image))
    return tuple(result)


def byd(
    series: Series,
    key: str,
    name: str,
    name_zh: str | None = None,
    *,
    aliases: tuple[str, ...] = (),
    body_type: str | None = None,
    powertrains: tuple[str, ...] = (),
) -> VehicleModel:
    return VehicleModel(
        id=f"byd_{key}",
        brand="BYD",
        series=series,
        name=name,
        name_zh=name_zh,
        aliases=aliases,
        body_type=body_type,
        powertrains=powertrains,
        paints=model_paints(key),
    )


VEHICLE_MODELS = (
    byd("dynasty", "qin", "Qin", "秦"),
    byd("dynasty", "qin_plus", "Qin Plus", "秦 PLUS"),
    byd("dynasty", "qin_l", "Qin L", "秦 L"),
    byd("dynasty", "qin_max", "Qin Max", "秦 MAX"),
    byd("dynasty", "han", "Han", "汉"),
    byd("dynasty", "han_l", "Han L", "汉 L"),
    byd("dynasty", "da_han", "Da Han", "大汉"),
    byd("dynasty", "tang", "Tang", "唐"),
    byd("dynasty", "tang_l", "Tang L", "唐 L"),
    byd("dynasty", "da_tang", "Da Tang", "大唐"),
    byd("dynasty", "song", "Song", "宋"),
    byd("dynasty", "song_pro", "Song Pro", "宋 Pro", aliases=("Sealion 5 DM-i",)),
    byd("dynasty", "song_plus", "Song Plus", "宋 PLUS", aliases=("Seal U", "Sealion 6")),
    byd("dynasty", "song_max", "Song Max", "宋 MAX"),
    byd("dynasty", "song_l_ev", "Song L EV", "宋 L EV", powertrains=("BEV",)),
    byd("dynasty", "song_l_dmi", "Song L DM-i", "宋 L DM-i"),
    byd("dynasty", "song_ultra", "Song Ultra", "宋 Ultra"),
    byd("dynasty", "yuan", "Yuan", "元"),
    byd("dynasty", "yuan_pro", "Yuan Pro", "元 Pro"),
    byd(
        "dynasty", "yuan_plus", "Yuan Plus", "元 PLUS",
        aliases=("Atto 3",), body_type="suv", powertrains=("BEV",),
    ),
    byd("dynasty", "atto_3_evo", "Atto 3 EVO", body_type="suv", powertrains=("BEV",)),
    byd("dynasty", "yuan_up", "Yuan Up", "元 UP", aliases=("Atto 2",), powertrains=("BEV",)),
    byd("dynasty", "xia", "Xia", "夏"),
    byd(
        "ocean", "seagull", "Seagull", "海鸥",
        aliases=("Dolphin Mini", "Dolphin Surf", "Atto 1"), powertrains=("BEV",),
    ),
    byd("ocean", "dolphin", "Dolphin", "海豚", powertrains=("BEV",)),
    byd("ocean", "dolphin_g_dmi", "Dolphin G DM-i"),
    byd("ocean", "seal", "Seal", "海豹", powertrains=("BEV",)),
    byd("ocean", "seal_05", "Seal 05", "海豹 05", aliases=("Seal 5 DM-i",)),
    byd("ocean", "seal_06", "Seal 06", "海豹 06", aliases=("Seal 6 DM-i",)),
    byd("ocean", "seal_06_gt", "Seal 06 GT", "海豹 06 GT"),
    byd(
        "ocean", "seal_06_touring", "Seal 06 Touring", "海豹 06 旅行版",
        aliases=("Seal 6 DM-i Touring",),
    ),
    byd("ocean", "seal_07", "Seal 07", "海豹 07"),
    byd("ocean", "seal_08", "Seal 08", "海豹 08"),
    byd("ocean", "sealion_05", "Sealion 05", "海狮 05"),
    byd("ocean", "sealion_06", "Sealion 06", "海狮 06"),
    byd(
        "ocean", "sealion_07_ev", "Sealion 07 EV", "海狮 07 EV",
        aliases=("Sealion 7",), powertrains=("BEV",),
    ),
    byd("ocean", "sealion_07_dmi", "Sealion 07 DM-i", "海狮 07 DM-i"),
    byd("ocean", "sealion_08", "Sealion 08", "海狮 08"),
    byd("ocean", "destroyer_05", "Destroyer 05", "驱逐舰 05"),
    byd("ocean", "frigate_07", "Frigate 07", "护卫舰 07"),
    byd("other", "e1", "e1", body_type="hatchback", powertrains=("BEV",)),
    byd("other", "e2", "e2", body_type="hatchback"),
    byd("other", "e3", "e3", body_type="sedan"),
    byd("other", "e5", "e5", body_type="sedan"),
    byd("other", "e6", "e6", body_type="mpv", powertrains=("BEV",)),
    byd("other", "e7", "e7", body_type="sedan"),
    byd("other", "d1", "D1", body_type="mpv"),
    byd("other", "m3", "M3", body_type="mpv"),
    byd("other", "m6", "M6", body_type="mpv", powertrains=("BEV",)),
    byd("other", "m9", "M9", body_type="mpv"),
    byd("other", "shark", "Shark", aliases=("Shark 6",), body_type="pickup"),
)
MODELS_BY_ID = {model.id: model for model in VEHICLE_MODELS}
