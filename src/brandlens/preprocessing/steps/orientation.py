"""EXIF orientation correction."""

from PIL import Image, ImageOps


def correct_orientation(image: Image.Image) -> Image.Image:
    """Return an oriented copy without modifying the caller's image."""
    # Apply EXIF orientation to the pixel grid used by later measurements.
    return ImageOps.exif_transpose(image.copy())