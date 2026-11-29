"""Local OCR for the Fortnite item-received dialog. All coordinates are client-relative."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

Box = tuple[int, int, int, int]

_HEADERS = (
    "item acquired", "items acquired", "item received", "items received",
    "thanks for playing fortnite", "rewards received", "rewards claimed",
    "получены награды", "награды получены", "получена награда", "вы получили награды",
    "получен предмет", "получены предметы", "предмет получен", "предметы получены",
    "получен новый предмет", "получены новые предметы", "полученные предметы",
    "полученный предмет", "вы получили предмет", "вы получили награду",
    "награда получена", "награды получены", "спасибо за игру в fortnite",
    "спасибо что играете в fortnite",
)
_CLAIM = {"claim", "claim all", "collect", "collect all", "забрать", "забрать все",
          "получить", "получить все", "забрать награду", "забрать награды",
          "получить награду", "забрать предметы"}
_NEXT = {"next", "далее", "дальше", "следующий"}


def _words(text: str) -> str:
    return " ".join(re.findall(r"[a-zа-я0-9]+", text.casefold().replace("ё", "е")))


@dataclass(frozen=True)
class RewardAction:
    label: str
    box: Box

    def agrees(self, other: RewardAction | None) -> bool:
        if other is None or other.label != self.label:
            return False
        x, y, w, h = self.box
        a, b, c, d = other.box
        return (abs(x - a) <= max(3, w * 0.07) and abs(y - b) <= max(3, h * 0.15)
                and abs(w - c) <= max(4, w * 0.12) and abs(h - d) <= max(3, h * 0.16))


def button_boxes(gray: np.ndarray) -> list[Box]:
    """Locate outlined or filled action buttons without OCR or a full-screen template scan."""
    h, w = gray.shape[:2]
    if h < 300 or w < 480:
        return []
    x0, y0, x1 = int(w * .12), int(h * .72), int(w * .89)
    scale = min(1., 1100. / w)
    strip = gray[y0:, x0:x1]
    if scale != 1:
        strip = cv2.resize(strip, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    edges = cv2.Canny(strip, 35, 100)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]
    boxes: list[Box] = []
    for contour in contours:
        sx, sy, sw, sh = cv2.boundingRect(contour)
        if sw * sh == 0 or cv2.contourArea(contour) < .70 * sw * sh:
            continue
        x, y, bw, bh = (round(n / scale) for n in (sx, sy, sw, sh))
        if not (.052*w <= bw <= .38*w and .023*h <= bh <= .105*h and 2.45 <= bw/bh <= 14):
            continue
        box = x+x0, y+y0, bw, bh
        if not any(abs(old[0]-box[0]) < .012*w and abs(old[1]-box[1]) < .01*h
                   and abs(old[2]-bw) < .02*w for old in boxes):
            boxes.append(box)
    # Bottom-most controls take priority over item thumbnails and other decorations.
    return sorted(boxes, key=lambda b: (-b[1], b[0]))[:8]


class RewardReader:
    def __init__(self, data_dir: Path):
        import tesserocr

        self.data_dir = data_dir
        self.button_apis = {}
        self.tess = tesserocr
        self.api = tesserocr.PyTessBaseAPI(path=str(data_dir), lang="eng+rus")
        self.api.SetVariable("classify_enable_learning", "0")

    def _read(self, image: np.ndarray, mode: int, api=None) -> str:
        api = self.api if api is None else api
        api.SetPageSegMode(mode)
        image = np.ascontiguousarray(image)
        h, w = image.shape
        api.SetImageBytes(image.tobytes(), w, h, 1, w)
        return _words(api.GetUTF8Text())

    def _header_language(self, gray: np.ndarray) -> str | None:
        h, w = gray.shape
        for right, top, bottom, threshold in ((.34, .18, .51, 216), (.53, .045, .56, 184), (.98, .02, .50, 184)):
            region = gray[int(h*top):int(h*bottom), int(w*.012):int(w*right)]
            region = cv2.resize(region, None, fx=1080/h, fy=1080/h, interpolation=cv2.INTER_LINEAR)
            text = self._read(255 - cv2.inRange(region, threshold, 255), self.tess.PSM.SPARSE_TEXT)
            for marker in _HEADERS:
                if f" {marker} " in f" {text} ":
                    return "ru" if "а" <= marker[0] <= "я" else "en"
        return None

    def footer_action(self, gray: np.ndarray, language: str) -> RewardAction | None:
        """Read borderless buttons only after the reward header is confirmed."""
        h, w = gray.shape
        top = int(h * .70)
        factor = 1080 / h
        region = cv2.resize(gray[top:, :], None, fx=factor, fy=factor,
                            interpolation=cv2.INTER_LINEAR)
        api = self.button_apis[language]
        candidate = None
        for image in (region, 255 - cv2.inRange(region, 185, 255)):
            if not self._read(image, self.tess.PSM.SPARSE_TEXT, api):
                continue
            iterator = api.GetIterator()
            if iterator is None:
                continue
            while True:
                text = _words(iterator.GetUTF8Text(self.tess.RIL.TEXTLINE) or "")
                box = iterator.BoundingBox(self.tess.RIL.TEXTLINE)
                parts = text.split()
                # An isolated keyboard/controller prompt may precede the button label.
                if len(parts) > 1 and len(parts[0]) == 1:
                    text = " ".join(parts[1:])
                if box and text in _CLAIM | _NEXT:
                    x0, y0, x1, y1 = box
                    action = RewardAction(text, (
                        round(x0 / factor), top + round(y0 / factor),
                        max(1, round((x1-x0) / factor)), max(1, round((y1-y0) / factor))))
                    if text in _CLAIM:
                        return action
                    candidate = action
                if not iterator.Next(self.tess.RIL.TEXTLINE):
                    break
        return candidate

    def read_dialog(self, gray: np.ndarray, boxes: list[Box]) -> tuple[bool, RewardAction | None]:
        language = self._header_language(gray)
        if language is None:
            return False, None
        # Mixed alphabets easily confuse uppercase button labels such as ЗАБРАТЬ.
        if language not in self.button_apis:
            model = "rus" if language == "ru" else "eng"
            api = self.tess.PyTessBaseAPI(path=str(self.data_dir), lang=model)
            api.SetVariable("classify_enable_learning", "0")
            self.button_apis[language] = api
        button_api = self.button_apis[language]
        next_page = None
        for x, y, w, h in boxes:
            region = gray[y+int(h*.17):y+int(h*.83), x+int(w*.08):x+int(w*.97)]
            region = cv2.resize(region, None, fx=58/region.shape[0], fy=58/region.shape[0],
                                interpolation=cv2.INTER_CUBIC)
            _, mask = cv2.threshold(region, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
            if mask.mean() < 127:
                mask = 255 - mask
            # Remove a separate, square controller glyph at the far left of the button.
            ink = mask < 128
            columns = np.flatnonzero(ink.any(axis=0))
            if columns.size:
                gaps = np.where(np.diff(columns) > mask.shape[0] * .65)[0]
                if gaps.size:
                    last = columns[gaps[0]]
                    rows = np.flatnonzero(ink[:, :last+1].any(axis=1))
                    icon_width = last - columns[0] + 1
                    icon_height = rows[-1] - rows[0] + 1
                    if last < mask.shape[1] * .26 and .60 < icon_width / icon_height < 1.5:
                        mask[:, :last+1] = 255
            mask = cv2.copyMakeBorder(mask, 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)
            label = self._read(mask, self.tess.PSM.SINGLE_LINE, button_api)
            # Controller/key prompts can be read as a single glyph to the left of the verb.
            parts = label.split()
            if len(parts) > 1 and len(parts[0]) == 1:
                label = " ".join(parts[1:])
            if label in _CLAIM:
                return True, RewardAction(label, (x, y, w, h))
            if label in _NEXT:
                next_page = RewardAction(label, (x, y, w, h))
        fallback = self.footer_action(gray, language)
        return True, fallback or next_page

    def close(self) -> None:
        self.api.End()
        for api in self.button_apis.values():
            api.End()
