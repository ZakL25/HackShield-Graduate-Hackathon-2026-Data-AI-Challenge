"""Decode only the declared raster format, with bounded dimensions."""

from io import BytesIO

MAX_PIXELS = 12_000_000


def decode_raster(content: bytes, mime_type: str):
    from PIL import Image, ImageOps, JpegImagePlugin, PngImagePlugin

    available = {
        "image/png": PngImagePlugin.PngImageFile,
        "image/jpeg": JpegImagePlugin.JpegImageFile,
    }
    decoder = available.get(mime_type)
    if decoder is None:
        raise ValueError("Unsupported raster format")
    try:
        # Use the format decoder directly. Inference libraries may replace Image.open.
        with decoder(BytesIO(content)) as image:
            if (
                min(image.size) <= 0
                or image.width * image.height > MAX_PIXELS
                or getattr(image, "n_frames", 1) != 1
            ):
                raise ValueError("Invalid raster dimensions or frame count")
            return ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, EOFError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("Unreadable raster") from error
