from typing import Literal

from pydantic import BaseModel

Series = Literal["dynasty", "ocean", "other"]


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
        aliases=("Atto 3", "Atto 3 EVO"), body_type="suv", powertrains=("BEV",),
    ),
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
