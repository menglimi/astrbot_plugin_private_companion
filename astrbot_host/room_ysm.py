"""Build an articulated cottage resident from a front / profile / back sheet."""

import base64
import io
import json
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from .native_extensions.image_native.types import NativeImageError, inspect_image
from .ysm_engine.analyze_ref import analyze_reference, foreground_mask, split_views
from .ysm_engine.builder import YSMModel
from .ysm_engine.package import package_all


HEIGHT = 32
SCALE = 12
ROWS = HEIGHT * SCALE
SIDES = (("Right", -1), ("Left", 1))


class SheetError(ValueError):
    """A problem with the supplied reference, suitable for the workshop UI."""


def _sheet(data_url, *, preserve_alpha=False):
    from .image_material_api import ImageMaterialsWebAPI

    raw, media_type = ImageMaterialsWebAPI._decode_upload(data_url)
    try:
        info = inspect_image(raw)
        if info["frame_count"] != 1 or info["media_type"] != media_type:
            raise SheetError("请上传静态 PNG、JPEG 或 WebP 三视图。")
        with Image.open(io.BytesIO(raw)) as source:
            source.thumbnail((4096, 3072))
            image = ImageOps.exif_transpose(source).convert("RGBA")
            if preserve_alpha:
                sheet = image
            else:
                sheet = Image.new("RGB", image.size, "white")
                sheet.paste(image, mask=image.getchannel("A"))
    except (NativeImageError, OSError, Image.DecompressionBombError) as exc:
        raise SheetError("图片无法读取，请使用完整的 PNG、JPEG 或 WebP 静态图。") from exc

    if min(sheet.size) < 64:
        raise SheetError("请上传清晰完整的三视图。")
    return sheet


def _views(sheet, face_right):
    # Share the adaptive four-corner/edge segmentation used by reference analysis
    # so white outfits on light-gray or transparent backdrops stay intact.
    rgba = np.asarray(sheet.convert("RGBA"))
    foreground = foreground_mask(rgba)
    if sheet.mode == "RGBA":
        sheet_rgb = Image.new("RGB", sheet.size, "white")
        sheet_rgb.paste(sheet, mask=sheet.getchannel("A"))
    else:
        sheet_rgb = sheet.convert("RGB")
    mask = Image.fromarray(foreground.astype(np.uint8) * 255).filter(ImageFilter.MedianFilter(3))
    silhouette = Image.new("RGBA", sheet_rgb.size, "black")
    silhouette.putalpha(mask)
    boxes = split_views(np.asarray(silhouette))
    if len(boxes) != 3:
        raise SheetError("未分出三个完整视图。请按正面、侧面、背面横排，使用纯色背景并留出空隙。")
    views = []
    for index, (left, top, right, bottom) in enumerate(boxes):
        height = bottom - top
        width = round((right - left) * ROWS / height)
        if height < 64 or not 24 <= width <= ROWS:
            raise SheetError("请让每栏只包含一位从头到脚的站立角色，去掉标题和道具。")
        box = (left, top, right, bottom)
        color = sheet_rgb.crop(box).resize((width, ROWS), Image.Resampling.LANCZOS)
        alpha = mask.crop(box).resize((width, ROWS), Image.Resampling.NEAREST)
        if index == 1 and face_right:
            color, alpha = ImageOps.mirror(color), ImageOps.mirror(alpha)
        views.append(_View(color, alpha))
    return views


class _View:
    """Coordinates are measured from the top of each aligned view, in model units."""

    def __init__(self, color, mask):
        occupied = np.asarray(mask) > 0
        rows = np.flatnonzero(occupied.any(axis=1))
        if len(rows) < ROWS * .75:
            raise SheetError("三视图中有缺失的身体部分，请检查背景、遮挡和分栏。")
        self.left = np.interp(np.arange(ROWS), rows, occupied[rows].argmax(axis=1))
        self.right = np.interp(np.arange(ROWS), rows, color.width - occupied[rows, ::-1].argmax(axis=1))
        self.center = np.median((self.left + self.right) * .5)
        # Extend the edge colors into the corners of each block instead of
        # painting the backdrop on the shoulders, sides of the face and shoes.
        indices = np.clip(np.arange(color.width), self.left[:, None], self.right[:, None] - 1)
        # Fill the narrow gaps between the arms and the body from the
        # closest foreground pixel. Each cube face must remain opaque.
        cols = np.arange(color.width)
        previous = np.maximum.accumulate(np.where(occupied, cols, -color.width), axis=1)
        following = np.minimum.accumulate(np.where(occupied, cols, 2 * color.width)[:, ::-1], axis=1)[:, ::-1]
        nearest = np.where(cols - previous < following - cols, previous, following)
        samples = np.where(occupied.any(axis=1)[:, None], nearest, indices).astype(int)
        self.texture = Image.fromarray(np.asarray(color)[np.arange(ROWS)[:, None], samples])

    def span(self, top, bottom):
        band = slice(round(top * SCALE), round(bottom * SCALE))
        left = (np.percentile(self.left[band], 20) - self.center) / SCALE
        right = (np.percentile(self.right[band], 80) - self.center) / SCALE
        return float(left), float(right)

    def patch(self, left, right, top, bottom, width, height):
        start = max(0, min(self.texture.width - 1, self.center + left * SCALE))
        end = max(start + 1, min(self.texture.width, self.center + right * SCALE))
        box = (start, top * SCALE, end, bottom * SCALE)
        return self.texture.transform((width, height), Image.Transform.EXTENT, box, Image.Resampling.BILINEAR)


def _neck(front, side):
    # Look for the narrowing between the jaw and shoulders. A manual guide
    # takes precedence for scarves, long hair or unusual proportions.
    widths = front.right - front.left + side.right - side.left
    smooth = np.convolve(widths, np.ones(9) / 9, mode="same")
    start, end = round(ROWS * .18), round(ROWS * .43)
    row = start + np.argmin(smooth[start:end] + np.abs(np.arange(start, end) - ROWS * .30) * .32)
    return round(row * 100 / ROWS)


def _build_model(views, head_percent):
    front, side, back = views
    neck = HEIGHT * head_percent / 100
    body = HEIGHT - neck
    shoulder = neck + body * .06
    hip = neck + body * .44
    wrist = neck + body * .47
    hem = neck + body * .55
    thigh = neck + body * .64
    knee = neck + body * .73
    shoe = neck + body * .91
    left, right = front.span(shoulder, hip)
    half = min(5.4, max(2, (right - left) * .29))
    model = YSMModel(texture_width=1024, texture_height=1024, texels_per_unit=5)
    model.add_bone("All")
    model.add_bone("Waist", "All", (0, HEIGHT - hip, 0))
    model.add_bone("Body", "Waist", (0, HEIGHT - hip, 0))
    model.add_bone("AllHead", "Body", (0, body, 0))
    model.add_bone("Head", "AllHead", (0, body, 0))
    model.add_bone("ViewLocator", "Head", (0, body + neck * .4, -neck * .4))
    for name in ("ElytraLocator", "BackpackLocator"):
        model.add_bone(name, "Body", (0, HEIGHT - shoulder, half * .6))
    for label, sign in SIDES:
        arm_x = sign * half * 1.25
        model.add_bone(label + "ShoulderLocator", "Body", (arm_x, HEIGHT - shoulder, 0))
        model.add_bone(label + "Arm", "Body", (arm_x, HEIGHT - shoulder, 0))
        model.add_bone(label + "Hand", label + "Arm", (arm_x, HEIGHT - wrist, 0))
        model.add_bone(label + "HandLocator", label + "Hand", (arm_x, HEIGHT - hem, 0))
        model.add_bone(label + "Leg", "Waist", (sign * half * .55, HEIGHT - hip, 0))
        model.add_bone(label + "Shin", label + "Leg", (sign * half * .55, HEIGHT - knee, 0))

    def block(bone, top, bottom, x0, x1, z0, z1):
        def paint(face, w, h):
            if face == "north":
                patch = front.patch(x0, x1, top, bottom, w, h)
            elif face == "south":
                patch = back.patch(-x1, -x0, top, bottom, w, h)
            elif face in ("west", "east"):
                patch = side.patch(z0, z1, top, bottom, w, h)
                if face == "east":
                    patch = ImageOps.mirror(patch)
            else:
                edge = top if face == "up" else bottom - .2
                patch = front.patch(x0, x1, edge, edge + .2, w, h)
            return np.asarray(patch.convert("RGBA"))

        model.add_cube(bone, (x0, HEIGHT - bottom, z0), (x1 - x0, bottom - top, z1 - z0),
                       face_painter=paint, face_uv_scale={"north": 8, "south": 6})

    # Keep the whole face on a single plane. Smaller crown and jaw blocks
    # follow the silhouette without introducing seams through the eyes.
    for start, end in ((0, .09), (.09, .21), (.21, .86), (.86, 1)):
        top, bottom = neck * start, neck * end
        block("Head", top, bottom, *front.span(top, bottom), *side.span(top, bottom))

    for top, bottom, width in ((neck, shoulder, .84), (shoulder, neck + body * .30, 1),
                               (neck + body * .30, hip, .95)):
        block("Body", top, bottom, -half * width, half * width, *side.span(top, bottom))
    for label, sign in SIDES:
        for bone, top, bottom in (("Arm", shoulder, neck + body * .29),
                                  ("Arm", neck + body * .29, wrist), ("Hand", wrist, hem)):
            lo, hi = front.span(top, bottom)
            outer = max(half * 1.34, hi if sign > 0 else -lo)
            inner = half if top == shoulder else max(half, outer - half * .83)
            z0, z1 = side.span(top, bottom)
            depth = min(half * .85, z1 - z0)
            middle = (z0 + z1) * .5
            block(label + bone, top, bottom, *sorted((sign * inner, sign * outer)),
                  middle - depth / 2, middle + depth / 2)
        for bone, top, bottom in (("Leg", hip, hem), ("Leg", hem, thigh), ("Leg", thigh, knee),
                                  ("Shin", knee, shoe), ("Shin", shoe, HEIGHT)):
            lo, hi = front.span(top, bottom)
            outer = max(half * .65, hi if sign > 0 else -lo)
            if top < thigh:
                outer = min(half, outer)
            inner = max(.04, outer - half * 1.04)
            block(label + bone, top, bottom, *sorted((sign * inner, sign * outer)),
                  *side.span(top, bottom))
    return model


def _animations():
    # Numeric keyframes work in the upstream viewer and editable Blockbench file.
    def swing(angle, period):
        return {"rotation": {"0": [angle, 0, 0], str(period / 2): [-angle, 0, 0],
                             str(period): [angle, 0, 0]}}

    def gait(angle, period):
        return {"loop": True, "animation_length": period, "bones": {
            "RightArm": swing(angle, period), "LeftArm": swing(-angle, period),
            "LeftLeg": swing(angle, period), "RightLeg": swing(-angle, period),
        }}

    idle = {"loop": True, "animation_length": 3, "bones": {"Body": swing(1.1, 3)}}
    sit = {"loop": True, "bones": {side + "Leg": {"rotation": [-85, 0, 0]} for side, _ in SIDES}}
    sneak = {"loop": True, "bones": {"Body": {"rotation": [24, 0, 0]}}}
    flat = {"loop": True, "bones": {"Waist": {"rotation": [87, 0, 0]}}}
    walk, run = gait(27, .9), gait(42, .56)
    actions = {"empty": {"bones": {}}, "gui": idle, "idle": idle, "walk": walk, "run": run,
               "sneaking": sneak, "sneak": sneak, "jump": gait(22, .65), "swim": flat,
               "swim_stand": idle, "fly": flat, "elytra_fly": flat, "sit": sit,
               "boat": sit, "ride": sit, "ride_pig": sit, "sleep": flat, "climb": walk,
               "climbing": walk, "ladder_up": walk, "ladder_stillness": idle, "ladder_down": walk,
               "attacked": {"animation_length": .4, "bones": {"Body": swing(9, .4)}},
               "death": {"bones": {"All": {"rotation": [0, 0, 90]}}}, "parallel0": {"bones": {}}}
    arm = {}
    for hand, label in (("mainhand", "Right"), ("offhand", "Left")):
        key = "swing_hand" if hand == "mainhand" else "swing_offhand"
        arm[key] = {"animation_length": .38, "bones": {label + "Arm": swing(35, .38)}}
        arm["use_" + hand] = {"loop": True, "bones": {label + "Arm": {"rotation": [-70, 0, 0]}}}
    return {**actions, **arm}, arm


def _package(model, directory):
    pack = directory / "cottage"
    model.export_main_json(pack / "models/main.json")
    model.export_arm_json(pack / "models/arm.json")
    texture = model.export_texture(pack / "textures/default.png")
    manifest = {"spec": 2, "metadata": {"name": "小屋住客", "license": {"type": "All Rights Reserved"}},
                "properties": {"preview_animation": "gui"},
                "files": {"player": {
                    "model": {"main": "models/main.json", "arm": "models/arm.json"},
                    "texture": ["textures/default.png"],
                    "animation": {"main": "animations/main.animation.json", "arm": "animations/arm.animation.json"},
                }}}
    (pack / "ysm.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    (pack / "animations").mkdir()
    for kind, clips in zip(("main", "arm"), _animations()):
        path = pack / "animations" / (kind + ".animation.json")
        path.write_text(json.dumps({"format_version": "1.8.0", "animations": clips}), encoding="utf-8")
    try:
        archive, project = package_all(pack, quiet=True)
    except SystemExit as exc:
        raise SheetError("粗模校验失败，请调整头部比例或导出任务包交给 Agent。") from exc

    def encoded(path):
        return base64.b64encode(path.read_bytes()).decode("ascii")

    return {"module": {"format": "cottage.ysm.v1", "name": manifest["metadata"]["name"],
                       "geometry": model.build_geo_dict()["minecraft:geometry"][0],
                       "atlas": "data:image/png;base64," + encoded(texture)},
            "zip": encoded(archive), "bbmodel": encoded(project)}


def build_resident(data_url, *, head_percent=None, face_right=False):
    if head_percent is not None and (type(head_percent) is not int or not 15 <= head_percent <= 50):
        raise SheetError("头部比例应为 15% 至 50%。")
    if type(face_right) is not bool:
        raise SheetError("请选择侧面的朝向。")
    sheet = _sheet(data_url, preserve_alpha=True)
    sheet.thumbnail((2048, 1536))
    views = _views(sheet, face_right)
    percent = head_percent or _neck(*views[:2])
    try:
        model = _build_model(views, percent)
    except RuntimeError as exc:
        raise SheetError("无法分配粗模贴图，请检查角色轮廓或导出任务包。") from exc
    with TemporaryDirectory(prefix="companion-ysm-") as directory:
        result = _package(model, Path(directory))
    return {**result, "head_percent": percent}


def agent_handoff(data_url, *, face_right=False):
    """Share only the selected sheet and measurements, never the account or role configuration."""
    if type(face_right) is not bool:
        raise SheetError("请选择侧面朝向。")
    sheet = _sheet(data_url, preserve_alpha=True)
    task = Path(__file__).with_name("ysm_task.md").read_text(encoding="utf-8")
    task = task.replace("{direction}", "右" if face_right else "左")
    with TemporaryDirectory(prefix="companion-ysm-task-") as directory:
        reference = Path(directory) / "reference"
        reference.mkdir()
        sheet.save(reference / "three-view.png")
        sheet.thumbnail((1536, 1024))
        analysis = reference / "measurement.png"
        sheet.save(analysis)
        metadata = analyze_reference(analysis, reference, target_height_u=HEIGHT, expected_views=3)
        if len(metadata["views"]) != 3 or not metadata["dominant_palette"]:
            raise SheetError("未识别到完整角色，请先生成或选择一张三视图。")
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("TASK.md", task)
            for path in sorted(reference.rglob("*")):
                if path.is_file():
                    archive.write(path, "reference/" + path.relative_to(reference).as_posix())
    return output.getvalue()
