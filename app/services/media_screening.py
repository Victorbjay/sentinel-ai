import asyncio
import base64
import hashlib
import io
import logging
import warnings
from typing import Any, Dict, List, Optional
import httpx
from PIL import Image, ImageChops, ExifTags
from app.core.config import settings
from app.services.explainer import build_azure_chat_url
from app.services.provenance import create_provenance_manifest

logger = logging.getLogger(__name__)

# Hard pixel cap to mitigate PNG/JPEG decompression bomb DoS inside 1 Gi container
MAX_IMAGE_PIXELS = 25_000_000
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

_RESAMPLE_LANCZOS = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)

_FORMAT_TO_MIME = {
    "JPEG": "image/jpeg",
    "JPG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "GIF": "image/gif",
    "BMP": "image/bmp",
    "TIFF": "image/tiff",
}

_PNG_MARKER_KEYS = (
    "parameters",
    "Software",
    "Comment",
    "XML:com.adobe.xmp",
    "workflow",
    "prompt",
    "Description",
    "Creator",
)

_BYTE_MARKERS = (
    (b"trainedalgorithmicmedia", "trainedAlgorithmicMedia"),
    (b"c2pa", "c2pa"),
    (b"jumbf", "jumbf"),
    (b"midjourney", "Midjourney"),
    (b"dall-e", "DALL-E"),
    (b"stable diffusion", "Stable Diffusion"),
    (b"adobe firefly", "Adobe Firefly"),
    (b"comfyui", "ComfyUI"),
    (b"canva", "Canva"),
    (b"photoshop", "Photoshop"),
    (b"gimp", "GIMP"),
)


def _compute_dhash(img: Image.Image) -> str:
    """Computes a 64-bit difference hash (dHash) for recycled flyer correlation."""
    gray = img.convert("L").resize((9, 8), _RESAMPLE_LANCZOS)
    get_pixels = getattr(gray, "get_flattened_data", None) or gray.getdata
    pixels = list(get_pixels())
    bits = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
    return f"{bits:016x}"


def _extract_ai_markers(img: Image.Image, image_bytes: bytes) -> List[str]:
    """Scans PNG text chunks and raw XMP/C2PA/editing byte signatures without making verdicts."""
    markers: List[str] = []
    seen = set()

    def _add_marker(label: str) -> None:
        if label not in seen:
            seen.add(label)
            markers.append(label)

    info_dict = getattr(img, "info", {}) or {}
    text_dict = getattr(img, "text", {}) or {}
    combined_chunks = {**info_dict, **text_dict}

    for key in _PNG_MARKER_KEYS:
        val = combined_chunks.get(key)
        if isinstance(val, str) and val.strip():
            snippet = val.strip()[:60].replace("\n", " ")
            _add_marker(f"chunk:{key}={snippet}")
            lower_val = val.lower()
            for needle, label in _BYTE_MARKERS:
                if needle.decode("ascii") in lower_val:
                    _add_marker(label)

    lower_bytes = image_bytes.lower()
    for needle, label in _BYTE_MARKERS:
        if needle in lower_bytes:
            _add_marker(label)

    return markers[:15]


def _compute_ela_summary(img: Image.Image) -> Optional[Dict[str, float]]:
    """
    Computes an advisory Error Level Analysis (ELA) summary on a downsampled
    (max 1024x1024) RGB working copy re-compressed at JPEG Q=90.
    Never an automated real/fake verdict.
    """
    try:
        ela_img = img.convert("RGB")
        ela_img.thumbnail((1024, 1024), _RESAMPLE_LANCZOS)
        buf = io.BytesIO()
        ela_img.save(buf, format="JPEG", quality=90)
        buf.seek(0)
        with Image.open(buf) as resaved:
            diff = ImageChops.difference(ela_img, resaved)
        hist = diff.histogram()
        if len(hist) != 768:
            return None
        combined = [hist[i] + hist[256 + i] + hist[512 + i] for i in range(256)]
        total = sum(combined)
        if total == 0:
            return None
        mean_diff = sum(val * count for val, count in enumerate(combined)) / total
        p95_target = total * 0.95
        cum = 0
        p95_diff = 0.0
        for val, count in enumerate(combined):
            cum += count
            if cum >= p95_target:
                p95_diff = float(val)
                break
        return {
            "ela_mean_diff": round(mean_diff, 3),
            "ela_p95_diff": round(p95_diff, 2),
        }
    except Exception:
        return None


def inspect_image_metadata(image_bytes: bytes, filename: str) -> Dict[str, Any]:
    """
    Safely inspects and validates image metadata (dimensions, format, canonical MIME,
    EXIF/GPS presence, perceptual dhash, XMP/PNG AI markers, and downsampled ELA summary)
    without making any automated fake/real verdict (Track 1D).
    Raises ValueError if image_bytes is not a valid image file or exceeds pixel limits.
    """
    if not image_bytes:
        raise ValueError("Uploaded file is empty.")

    sha256_full = hashlib.sha256(image_bytes).hexdigest()
    info: Dict[str, Any] = {
        "filename": filename,
        "size_bytes": len(image_bytes),
        "sha256": sha256_full,
        "sha256_prefix": sha256_full[:16],
        "format": "unknown",
        "mime_type": "application/octet-stream",
        "dimensions": None,
        "has_exif": False,
        "has_gps_metadata": False,
        "software_tag": None,
        "exif_summary": [],
        "perceptual_hash": "",
        "ai_markers": [],
        "ela_summary": None,
    }

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(image_bytes)) as img:
                if img.width * img.height > MAX_IMAGE_PIXELS:
                    raise ValueError(f"Image dimensions exceed {MAX_IMAGE_PIXELS} pixel limit.")
                img.verify()
            with Image.open(io.BytesIO(image_bytes)) as img:
                if img.width * img.height > MAX_IMAGE_PIXELS:
                    raise ValueError(f"Image dimensions exceed {MAX_IMAGE_PIXELS} pixel limit.")
                fmt = (img.format or "unknown").upper()
                info["format"] = fmt if fmt != "UNKNOWN" else "unknown"
                info["mime_type"] = _FORMAT_TO_MIME.get(fmt, "image/jpeg")
                info["dimensions"] = f"{img.width}x{img.height}"
                info["perceptual_hash"] = _compute_dhash(img)
                info["ai_markers"] = _extract_ai_markers(img, image_bytes)

                exif_data = img.getexif()
                if exif_data and len(exif_data) > 0:
                    info["has_exif"] = True
                    for tag_id, value in exif_data.items():
                        tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                        if tag_id == 34853 or tag_name == "GPSInfo":
                            info["has_gps_metadata"] = True
                            continue
                        if tag_name in ("Software", "Make", "Model", "DateTime", "DateTimeOriginal"):
                            val_str = str(value)[:80]
                            info["exif_summary"].append(f"{tag_name}: {val_str}")
                            if tag_name == "Software":
                                info["software_tag"] = val_str

                if fmt in ("JPEG", "JPG", "PNG", "WEBP", "BMP", "TIFF") or img.mode in ("RGB", "RGBA"):
                    info["ela_summary"] = _compute_ela_summary(img)
    except ValueError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError(f"Image exceeds safe decompression limits: {exc}") from exc
    except Exception as exc:
        raise ValueError(f"Uploaded file is not a valid supported image: {exc}") from exc

    return info


_VISION_SCREEN_PROMPT = (
    "You are an impartial electoral verification assistant (Track 1D). "
    "Do NOT declare the image real or fake and do NOT declare election outcomes. "
    "In 3 concise bullet points: (1) transcribe any visible electoral claim or figures, "
    "(2) note any visible formatting/provenance cues a human should verify, and "
    "(3) suggest what official INEC record (e.g., Form EC8A on IReV) to compare against."
)


async def _try_azure_openai_vision_screen(image_bytes: bytes, mime_type: str) -> Optional[str]:
    """Primary Azure OpenAI (gpt-4o-mini) Vision extraction of visible electoral claims."""
    url = build_azure_chat_url()
    if not url:
        return None

    b64 = base64.b64encode(image_bytes).decode("utf-8")
    data_uri = f"data:{mime_type};base64,{b64}"
    payload = {
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": _VISION_SCREEN_PROMPT},
                    {"type": "image_url", "image_url": {"url": data_uri, "detail": "auto"}},
                ],
            }
        ],
        "max_tokens": 300,
        "temperature": 0.2,
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                url,
                headers={"api-key": settings.AZURE_OPENAI_API_KEY, "Content-Type": "application/json"},
                json=payload,
            )
            if resp.status_code == 200:
                data = resp.json()
                choices = data.get("choices", [])
                if choices:
                    content = choices[0].get("message", {}).get("content")
                    if content:
                        return content.strip()
            else:
                logger.warning(f"Azure OpenAI Vision screening returned HTTP {resp.status_code}")
    except Exception as e:
        logger.warning(f"Azure OpenAI Vision screening failed: {e}")
    return None


async def _try_gemini_vision_screen(image_bytes: bytes, mime_type: str) -> Optional[str]:
    """Optional Gemini 2.0 Flash Vision extraction of visible electoral claims."""
    if not settings.GEMINI_API_KEY:
        return None

    b64 = base64.b64encode(image_bytes).decode("utf-8")
    prompt = _VISION_SCREEN_PROMPT
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-2.0-flash:generateContent"
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime_type, "data": b64}},
                ]
            }
        ]
    }
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                url,
                headers={
                    "x-goog-api-key": settings.GEMINI_API_KEY,
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if parts and parts[0].get("text"):
                        return parts[0]["text"].strip()
    except Exception as e:
        logger.warning(f"Gemini Vision screening failed: {e}")
    return None


async def screen_media_artifact(
    image_bytes: bytes,
    filename: str,
    mime_type: str = "image/jpeg",
) -> Dict[str, Any]:
    """
    Track 1D & 1C Synthetic Media Screening + Provenance Assistant:
    Validates image integrity, inspects EXIF metadata, generates a C2PA-style
    screening manifest, and guides human verification steps.
    """
    metadata = await asyncio.to_thread(inspect_image_metadata, image_bytes, filename)
    canonical_mime = metadata.get("mime_type") or mime_type or "image/jpeg"

    vision_notes = await _try_azure_openai_vision_screen(image_bytes, canonical_mime)
    if not vision_notes:
        vision_notes = await _try_gemini_vision_screen(image_bytes, canonical_mime)

    provenance_manifest = create_provenance_manifest(
        content=image_bytes,
        publisher="Sently AI Observer Screening Intake",
        asset_type=canonical_mime,
        title=filename,
        extra_assertions=[
            {
                "label": "sently.media_metadata",
                "data": {
                    "format": metadata["format"],
                    "mime_type": canonical_mime,
                    "dimensions": metadata["dimensions"],
                    "has_exif": metadata["has_exif"],
                    "has_gps_metadata": metadata["has_gps_metadata"],
                    "software_tag": metadata["software_tag"],
                    "perceptual_hash": metadata["perceptual_hash"],
                    "ai_markers": metadata["ai_markers"],
                },
            }
        ],
    )

    cues = []
    if not metadata["has_exif"]:
        cues.append("No EXIF camera metadata found (common on WhatsApp/social re-uploads; not proof of manipulation).")
    if metadata["has_gps_metadata"]:
        cues.append("GPS location metadata detected in EXIF; strip location metadata before public sharing (coordinates withheld).")
    if metadata["software_tag"]:
        cues.append(f"Editing software tag detected in header: '{metadata['software_tag']}'. Inspect closely.")
    if metadata["ai_markers"]:
        cues.append(
            f"Embedded provenance/software markers found ({', '.join(metadata['ai_markers'][:5])}); review origin manually."
        )
    if metadata.get("ela_summary") and metadata["ela_summary"].get("ela_p95_diff", 0.0) >= 12.0:
        cues.append(
            f"Advisory ELA compression variance noted (p95={metadata['ela_summary']['ela_p95_diff']}); not proof of tampering—verify against original source."
        )

    checklist = [
        "1. Reverse Image Search: Check if this photo/flyer appeared in an earlier election cycle or different state.",
        "2. Official INEC Cross-Check: If this shows a polling unit result (Form EC8A), compare the PU code and signatures on official INEC IReV.",
        "3. Source Provenance: Confirm whether the image came from an official INEC channel or an anonymous forward.",
        "4. Human Verdict Only: Sently AI never auto-labels media as fake or real without accredited human review.",
    ]

    return {
        "metadata": metadata,
        "provenance": provenance_manifest,
        "automated_cues": cues,
        "vision_summary": vision_notes or (
            "Image metadata and cryptographic digest verified. Use the checklist below to confirm this image against official INEC records."
        ),
        "verification_checklist": checklist,
        "guardrail_notice": "Advisory screening only — requires human fact-checker verification.",
    }
