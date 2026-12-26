"""
写真の位置から地名を引くための一覧（src/data/area_names.npz）を作り直す道具。

アプリはこの一覧だけを見て地名を調べるので、写真の位置を外へ送らない。普段は動かさなくてよい。
もとの資料は GeoNames（https://www.geonames.org/ 、CC BY 4.0）。次の 5 つを 1 つのフォルダに置いて使う。
  cities500.zip / alternateNamesV2.zip / admin1CodesASCII.txt / admin2Codes.txt / countryInfo.txt

使い方: python -I tools/build_area_names.py <資料のフォルダ> src/data/area_names.npz
"""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import numpy as np

#: 市区町村で分けるより、国の名前のほうが通じる小さな国・地域
_WHOLE_COUNTRY = {"SG", "HK", "MO", "MC", "VA"}
#: 中の区の名前より、街全体の名前のほうが通じる都市（バンコク・クアラルンプール・マニラ首都圏）
_WHOLE_REGION = {"TH.40", "MY.14", "PH.NCR"}
#: その市区町村の中心の町
_SEATS = {"PPLC", "PPLA", "PPLA2"}
#: 名前に使う言葉の優先順。どれも無ければ現地のつづりを使う
_LANGUAGES = ("ja", "zh-Hans", "zh-CN", "zh")


def _table(path: Path) -> list[list[str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.split("\t") for line in lines if line and not line.startswith("#")]


def _translated(source: Path, wanted: set[str]) -> tuple[dict[str, str], dict[str, str]]:
    """地名の番号ごとの名前。日本語のものと、日本語が無いときに使う漢字のもの。"""
    best: dict[str, tuple[int, int, str]] = {}
    with zipfile.ZipFile(source / "alternateNamesV2.zip") as archive:
        with archive.open("alternateNamesV2.txt") as raw:
            for line in io.TextIOWrapper(raw, encoding="utf-8"):
                cols = line.rstrip("\n").split("\t")
                if cols[2] not in _LANGUAGES or cols[1] not in wanted:
                    continue
                if cols[6] == "1" or cols[7] == "1":  # 通称と、昔の名前は使わない
                    continue
                rank = (_LANGUAGES.index(cols[2]), 0 if cols[4] == "1" else 1, cols[3])
                if cols[1] not in best or rank[:2] < best[cols[1]][:2]:
                    best[cols[1]] = rank
    japanese = {number: name for number, (language, _, name) in best.items() if language == 0}
    others = {number: name for number, (language, _, name) in best.items() if language > 0}
    return japanese, others


def main(source: Path, output: Path) -> None:
    countries = {row[0]: (row[4], row[16]) for row in _table(source / "countryInfo.txt")}
    regions = {row[0]: (row[1], row[3]) for row in _table(source / "admin1CodesASCII.txt")}
    districts = {row[0]: (row[1], row[3]) for row in _table(source / "admin2Codes.txt")}
    with zipfile.ZipFile(source / "cities500.zip") as archive:
        towns = [line.split("\t") for line in archive.read("cities500.txt").decode("utf-8").splitlines()]

    # 町ごとに、どの市区町村（無ければ都道府県・州、国）に入るかを決める
    areas = []
    seats: dict[str, str] = {}
    for town in towns:
        country, region = town[8], f"{town[8]}.{town[10]}"
        if country in _WHOLE_COUNTRY:
            areas.append(countries[country])
        elif region in _WHOLE_REGION:
            areas.append(regions[region])
        else:
            areas.append(districts.get(f"{region}.{town[11]}") or regions.get(region) or (town[1], town[0]))
        if town[7] in _SEATS:
            seats.setdefault(areas[-1][1], town[0])

    # 市区町村に日本語の名前が無ければ、中心の町の日本語の名前を使う（例: Amphoe Si Racha → シーラーチャー）
    japanese, others = _translated(source, {number for _name, number in areas} | set(seats.values()))
    labels = [
        japanese.get(number) or japanese.get(seats.get(number, "")) or others.get(number) or name
        for name, number in areas
    ]
    unique = sorted(set(labels))
    index = {label: i for i, label in enumerate(unique)}
    output.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        output,
        lat=np.array([round(float(town[4]) * 1000) for town in towns], dtype=np.int32),
        lon=np.array([round(float(town[5]) * 1000) for town in towns], dtype=np.int32),
        area=np.array([index[label] for label in labels], dtype=np.int32),
        names=np.frombuffer("\n".join(unique).encode("utf-8"), dtype=np.uint8),
    )
    print(f"{len(towns):,} か所、{len(unique):,} 個の地名を {output} に書きました")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
