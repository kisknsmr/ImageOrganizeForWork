"""AI 自動カテゴリー: 自動発見で使う概念（カテゴリー）の定義と、標準の概念リスト。"""
from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConceptSpec:
    name: str
    prompts: tuple[str, ...]
    source: str = "builtin"  # "builtin" | "custom"


# 日常の写真ライブラリで自動的に発掘したい標準テーマ辞書。
# CLIP は英語プロンプトの精度が高いため、各日本語フォルダ名に複数英語プロンプトを紐づける。
DEFAULT_CONCEPT_CATALOG: tuple[ConceptSpec, ...] = (
    ConceptSpec(
        "ゴルフ",
        (
            "a photo of playing golf on a green golf course",
            "a golfer swinging a golf club on grass fairway",
            "a golf driving range or golf cart or putting green",
            "a golf ball and golf clubs on green grass",
        ),
    ),
    ConceptSpec(
        "食事・料理",
        (
            "a photo of delicious food and dishes served on a dining table",
            "a restaurant meal plate of food lunch or dinner",
            "japanese food izakaya dinner dishes on a table",
            "home cooked meal bento or sushi plate",
        ),
    ),
    ConceptSpec(
        "カフェ・スイーツ",
        (
            "a photo of a coffee cup latte and cake dessert at a cafe",
            "sweet pastry pancakes parfait or ice cream dessert",
        ),
    ),
    ConceptSpec(
        "ラーメン・麺類",
        (
            "a bowl of japanese ramen noodles in broth soup",
            "a bowl of udon soba or pasta noodles",
        ),
    ),
    ConceptSpec(
        "お酒・飲み会",
        (
            "glasses of beer wine sake or cocktails on a bar table",
            "people drinking and toasting glasses at a pub or dinner party",
        ),
    ),
    ConceptSpec(
        "旅行・観光",
        (
            "a travel sightseeing photo of a famous landmark or tourist spot",
            "japanese shrine temple historic castle or scenic resort",
            "vacation sightseeing outdoors with scenic architecture",
        ),
    ),
    ConceptSpec(
        "海・ビーチ",
        (
            "a scenic photo of the ocean sea beach and waves",
            "sandy beach shoreline blue water and coastal view",
        ),
    ),
    ConceptSpec(
        "山・自然",
        (
            "a landscape photo of mountains forest hiking trail and nature",
            "green mountain valley river lake or waterfall scenery",
        ),
    ),
    ConceptSpec(
        "花・植物",
        (
            "a close-up photo of blooming flowers cherry blossoms or plants",
            "colorful garden flowers trees and autumn foliage",
        ),
    ),
    ConceptSpec(
        "夜景・街並み",
        (
            "a photo of city streets buildings and urban skyline",
            "night city lights neon streetscape and illuminated buildings",
        ),
    ),
    ConceptSpec(
        "空・夕焼け",
        (
            "a scenic photo of blue sky clouds sunset or sunrise",
            "dramatic golden hour sunset sky horizon",
        ),
    ),
    ConceptSpec(
        "ペット・動物",
        (
            "a photo of a cute pet dog or puppy",
            "a photo of a cute pet cat or kitten",
            "animals birds fish at a zoo or aquarium",
        ),
    ),
    ConceptSpec(
        "人物・ポートレート",
        (
            "a portrait photo of a person smiling at the camera",
            "a selfie or close-up photo of a person",
        ),
    ),
    ConceptSpec(
        "集合写真・イベント",
        (
            "a group photo of friends family or colleagues posing together",
            "people celebrating at a party wedding banquet or concert event",
        ),
    ),
    ConceptSpec(
        "車・バイク",
        (
            "a photo of a car automobile parked or driving on a road",
            "a motorcycle motorbike or sports car",
        ),
    ),
    ConceptSpec(
        "電車・飛行機",
        (
            "a photo of a train shinkansen or railway station",
            "an airplane aircraft at an airport or view from airplane window",
        ),
    ),
    ConceptSpec(
        "スポーツ・運動",
        (
            "people playing sports basketball baseball soccer or tennis",
            "gym workout fitness running or outdoor athletic sports",
        ),
    ),
    ConceptSpec(
        "スクリーンショット",
        (
            "a mobile smartphone screenshot of an app screen or chat messages",
            "a computer desktop screenshot of a website software window or social media",
        ),
    ),
    ConceptSpec(
        "書類・メモ",
        (
            "a photo of a printed paper document form textbook or notebook",
            "a whiteboard presentation slide chart or handwritten notes",
            "a paper receipt invoice ticket or business card",
        ),
    ),
    ConceptSpec(
        "商品・ガジェット",
        (
            "a product photo of an electronics gadget smartphone charger or camera",
            "a packaged consumer item box or product on a desk or store shelf",
        ),
    ),
    ConceptSpec(
        "インテリア・部屋",
        (
            "an indoor photo of a living room bedroom office desk or hotel room",
            "home interior furniture and room layout",
        ),
    ),
)
