# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import binascii
import io

from PIL import Image, ImageOps, UnidentifiedImageError

from odoo import fields
from odoo.exceptions import UserError
from odoo.tools.mimetypes import guess_mimetype


def printable(value):
    """What wkhtmltopdf does not draw, a WebP for one, as a JPEG. A JPEG or PNG stays as
    it is, and so does what is no picture: Odoo refuses that. OSError when it is broken."""
    try:
        data = base64.b64decode(value or b"")
    except (binascii.Error, ValueError):
        return value
    is_webp = guess_mimetype(data, "") == "image/webp"
    if is_webp:
        # Odoo loads the formats it wants itself, and keeps a WebP as it is.
        from PIL import WebPImagePlugin  # noqa: F401, PLC0415
    try:
        image = Image.open(io.BytesIO(data))
    except UnidentifiedImageError:
        if is_webp:
            raise
        return value
    if image.format in ("JPEG", "PNG"):
        return value
    image = ImageOps.exif_transpose(image).convert("RGBA")
    paper = Image.new("RGB", image.size, "white")
    paper.paste(image, mask=image.getchannel("A"))
    result = io.BytesIO()
    paper.save(result, "JPEG", quality=90)
    return base64.b64encode(result.getvalue())


class PrintableImage(fields.Image):
    """A picture that goes on a report. Converted here and not in ``write``, so that a
    photo sent twice is still seen as the same one."""

    def _image_process(self, value, env):
        try:
            value = printable(value)
        except (OSError, SyntaxError, Image.DecompressionBombError) as error:
            raise UserError(
                env._("This photo cannot be used. Send it as JPEG or PNG.")
            ) from error
        return super()._image_process(value, env)
