# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import io

from PIL import Image, ImageOps

from odoo import fields
from odoo.exceptions import UserError
from odoo.tools.mimetypes import guess_mimetype


def check_complete(image, data):
    """An upload that stopped halfway. Odoo lets Pillow draw the rest of it grey."""
    if image.format == "PNG":
        image.verify()
    elif image.format == "JPEG" and data.rfind(b"\xff\xd9") < data.rfind(b"\xff\xda"):
        raise OSError("The end of the picture is missing")


def printable(value):
    """What wkhtmltopdf does not draw, a WebP for one, as a JPEG. A JPEG or PNG stays as
    it is. OSError or ValueError on what is no picture, or half of one: Odoo keeps an SVG
    and everything else that starts with the same letter."""
    if not value:
        return value
    data = base64.b64decode(value)
    if guess_mimetype(data, "") == "image/webp":
        # Odoo loads the formats it wants itself, and keeps a WebP as it is.
        from PIL import WebPImagePlugin  # noqa: F401, PLC0415
    image = Image.open(io.BytesIO(data))
    check_complete(image, data)
    if image.format in ("JPEG", "PNG"):
        return value
    image = ImageOps.exif_transpose(image).convert("RGBA")
    paper = Image.new("RGB", image.size, "white")
    paper.paste(image, mask=image.getchannel("A"))
    result = io.BytesIO()
    paper.save(result, "JPEG", quality=90)
    return base64.b64encode(result.getvalue())


def is_picture(value):
    """Whether this is a whole JPEG or PNG, in base64."""
    try:
        return printable(value) == value
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return False


class PrintableImage(fields.Image):
    """A picture that goes on a report. Converted here and not in ``write``, so that a
    photo sent twice is still seen as the same one."""

    def _image_process(self, value, env):
        try:
            value = printable(value)
        except (
            OSError,
            ValueError,
            SyntaxError,
            Image.DecompressionBombError,
        ) as error:
            raise UserError(
                env._("This photo cannot be used. Send it as JPEG or PNG.")
            ) from error
        return super()._image_process(value, env)
