"""Small synthetic float rasters for offline DEM transport tests."""

from io import BytesIO

from PIL import Image


def tiff_bytes(side=8, elevation=10):
    buffer = BytesIO()
    Image.new("F", (side, side), elevation).save(buffer, format="TIFF")
    return buffer.getvalue()
