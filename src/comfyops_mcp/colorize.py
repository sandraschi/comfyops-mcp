"""Colorize a black and white photograph without redrawing it.

An image-edit model is asked for a colour version. On its own that picture is a
re-render: it follows the photograph closely but changes small things (water,
foliage, faces). So only its colour is taken. The lightness of every pixel
stays the original's, at the original's size, which keeps every shape, face and
grain of the photograph exactly as it was.

Three files are written to ComfyUI's output folder under `colorized/`: the
result, a copy of the original (as PNG when the original is a TIFF or BMP), and the model's own picture for comparison.
The original file is never changed.
"""

from __future__ import annotations

import asyncio
import random
import shutil
from pathlib import Path

from PIL import Image, ImageFilter, ImageMath, ImageOps

from comfyops_mcp import config as _cfg
from comfyops_mcp import immich as _immich
from comfyops_mcp.comfyui_manager import (
    ensure_comfyui_running,
    get_object_info,
    queue_prompt,
    upload_image,
    wait_for_result,
)
from comfyops_mcp.tools.library import record_generation

TEMPLATE = "image_flux2_klein_image_edit_4b_distilled"
WORKFLOW_ID = "colorize"
BASE_PROMPT = (
    "Colorize this black and white photograph with natural, realistic colours. "
    "Keep the composition, every shape and every detail exactly as they are."
)
_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
_WEB_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def _fail(error: str, error_type: str, **extra) -> dict:
    return {"ok": False, "error": error, "error_type": error_type, **extra}


def merge_colour(original: Path, model_picture: Path, dest: Path) -> tuple[int, int]:
    """Write `dest`: the original's lightness with the model picture's colour. Returns its size."""
    with Image.open(original) as img:
        grey = ImageOps.exif_transpose(img).convert("L")
    with Image.open(model_picture) as img:
        colour = img.convert("RGB").resize(grey.size, Image.Resampling.LANCZOS).convert("YCbCr")
    # Colour is soft in every photograph; a blur that grows with the picture hides
    # edges the model moved by a pixel or two.
    radius = max(2.0, max(grey.size) / 500)
    _, cb, cr = (band.filter(ImageFilter.GaussianBlur(radius)) for band in colour.split())
    cb, cr = _fit_colour(grey, cb, cr)
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.merge("YCbCr", (grey, cb, cr)).convert("RGB").save(dest)
    return grey.size


def _fit_colour(grey: Image.Image, cb: Image.Image, cr: Image.Image) -> tuple[Image.Image, Image.Image]:
    """Weaken colour where lightness leaves no room for it.

    Near white and near black a strong colour cannot be shown at the given
    lightness; shown anyway, it is clipped and the lightness shifts. Each
    pixel's colour is scaled down just far enough to fit.
    """

    def scale(a):
        least, most, y = a["min"], a["max"], a["float"](a["y"])
        cb_, cr_ = a["float"](a["cb"]) - 128, a["float"](a["cr"]) - 128
        s = y * 0 + 1
        # How far each of red, green and blue moves away from grey.
        for d in (cr_ * 1.402, cb_ * -0.344136 - cr_ * 0.714136, cb_ * 1.772):
            s = least(s, least((y * -1 + 255) / most(d, 0.001), y / most(d * -1, 0.001)))
        return s

    s = ImageMath.lambda_eval(scale, y=grey, cb=cb, cr=cr)

    def fitted(band: Image.Image) -> Image.Image:
        out = ImageMath.lambda_eval(lambda a: (a["float"](a["c"]) - 128) * a["s"] + 128.5, c=band, s=s)
        return out.convert("L")

    return fitted(cb), fitted(cr)


def _free_stem(folder: Path, stem: str) -> str:
    """`stem`, or `stem_2`, `stem_3`... so that no earlier result is overwritten."""
    candidate, n = stem, 1
    while (folder / f"{candidate}_colorized.png").exists():
        n += 1
        candidate = f"{stem}_{n}"
    return candidate


def _output(path: Path) -> dict:
    root = Path(_cfg.COMFYUI_DIR) / "output"
    sub = path.parent.relative_to(root).as_posix()
    return {"filename": path.name, "type": "output", "subfolder": "" if sub == "." else sub, "path": str(path)}


def _working_copy(source: Path) -> Path:
    """`source` itself when a browser and ComfyUI can read it; else an 8-bit PNG of it in the data folder.

    Scans are often TIFF, some with 16 bits per channel. The PNG has the same
    size and the same picture; it only drops what a screen cannot show.
    """
    if source.suffix.lower() in _WEB_SUFFIXES:
        return source
    with Image.open(source) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode.startswith("I"):
            img = img.point(lambda v: v / 256).convert("L")
        elif img.mode not in ("L", "RGB"):
            img = img.convert("RGB")
        folder = Path(_cfg.DATA_DIR) / "colorize_in"
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"{source.stem}.png"
        img.save(dest)
    return dest


async def colorize(
    image: str, hint: str = "", seed: int | None = None, project_id: int | None = None, immich_filename: str = ""
) -> dict:
    """Colorize a photograph. `image` is a file path, or `immich:<asset id>` for one in Immich.

    `hint` adds what is known about the colours.
    """
    immich_asset_id = None
    if image.startswith(_immich.PREFIX):
        immich_asset_id = image[len(_immich.PREFIX) :].strip()
        fetched = await _immich.fetch_original(immich_asset_id, immich_filename)
        if not fetched["ok"]:
            return fetched
        image = fetched["path"]
    source = Path(image)
    if not source.is_file():
        return _fail(f"No file at '{image}'. Give the path of a photograph on this computer.", "validation")
    if source.suffix.lower() not in _SUFFIXES:
        return _fail(f"'{source.suffix}' is not a picture format this can read.", "validation")
    try:
        work = await asyncio.to_thread(_working_copy, source)
    except (OSError, ValueError) as exc:
        return _fail(f"{source.name} could not be read as a picture: {exc}", "validation")

    # Imported here: tools.generate offers this as an operation and imports this module.
    from comfyops_mcp.tools.generate import resolve_workflow, to_prompt

    boot = await ensure_comfyui_running()
    if not boot.get("ok"):
        return _fail(boot.get("error", "ComfyUI unavailable"), "connection")
    found = resolve_workflow(TEMPLATE, boot.get("comfyui_version"))
    if not found["ok"]:
        return {**found, "suggestions": [f"comfy_models(operation='download_template', template='{TEMPLATE}')"]}
    info = await get_object_info()
    if not info.get("ok"):
        return _fail(info.get("error", "ComfyUI did not list its nodes."), "connection")
    uploaded = await upload_image(str(work))
    if not uploaded["ok"]:
        return _fail(uploaded["error"], "image_input")

    seed_val = seed if seed is not None else random.randint(0, 2**32 - 1)
    prompt = f"{BASE_PROMPT} {hint.strip()}".strip()
    api_wf, _ = to_prompt(found["workflow"], True, info["object_info"], prompt, seed_val, None, None, uploaded["name"])
    queued = await queue_prompt(api_wf)
    if not queued.get("ok"):
        return _fail(queued.get("error", "ComfyUI refused the job."), "comfyui")
    job_id = queued["prompt_id"]
    generation = await wait_for_result(job_id, _cfg.GENERATION_TIMEOUT)
    if not generation.get("ok"):
        return _fail(generation.get("error", "The generation failed."), "generation", job_id=job_id)
    rendered = next(
        (Path(o["path"]) for o in generation.get("outputs", []) if o.get("type") == "output" and o.get("path")), None
    )
    if rendered is None or not rendered.is_file():
        return _fail("ComfyUI finished but wrote no picture.", "generation", job_id=job_id)

    folder = Path(_cfg.COMFYUI_DIR) / "output" / "colorized"
    folder.mkdir(parents=True, exist_ok=True)
    stem = _free_stem(folder, source.stem)
    result = folder / f"{stem}_colorized.png"
    original = folder / f"{stem}_original{work.suffix.lower()}"
    width, height = await asyncio.to_thread(merge_colour, work, rendered, result)
    await asyncio.to_thread(shutil.copyfile, work, original)

    outputs = [_output(result), _output(original), _output(rendered)]
    record_generation(
        prompt_id=job_id,
        workflow_id=WORKFLOW_ID,
        prompt_text=hint.strip() or "colorized photograph",
        seed=seed_val,
        model=TEMPLATE,
        outputs=outputs,
        project_id=project_id,
    )
    return {
        "ok": True,
        "job_id": job_id,
        "seed": seed_val,
        "colorized": outputs[0],
        "original": outputs[1],
        "model_picture": outputs[2],
        "outputs": outputs,
        "size": f"{width}x{height}",
        "immich_asset_id": immich_asset_id,
        "message": (
            f"Colorized {source.name} at {width}x{height}. Lightness is the original's; only colour was added. "
            "The colours are the model's guess, not a record of what was there."
        ),
    }
