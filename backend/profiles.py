"""A learner's name and profile photo (columns on `users`).

Photos are re-encoded to a small square JPEG before they are stored. That keeps the
database small, drops metadata such as the GPS position phones add, and means only
real images are ever sent back to a browser.
"""

import base64
import io
import sqlite3

from PIL import Image, ImageOps

MAX_NAME_LENGTH = 50
MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_PHOTO_PIXELS = 50_000_000  # a small file can still unpack into a huge image
PHOTO_SIZE = 256
PHOTO_FORMATS = ("JPEG", "PNG", "WEBP")


class ProfileError(ValueError):
    """The message is safe to show to the learner."""


def init_profile_columns(conn: sqlite3.Connection, ensure_column) -> None:
    # Accounts made before names existed keep NULL; the app then uses their email.
    ensure_column(conn, "users", "first_name", "TEXT")
    ensure_column(conn, "users", "last_name", "TEXT")
    ensure_column(conn, "users", "photo", "BLOB")
    # Only make_admin.py sets this; no request can.
    ensure_column(conn, "users", "is_admin", "BOOLEAN NOT NULL DEFAULT 0")
    conn.commit()


def clean_name(value, label: str):
    """The name with tidy spacing, or None when blank."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ProfileError(f"{label} must be text.")
    name = " ".join(value.split())
    if len(name) > MAX_NAME_LENGTH:
        raise ProfileError(f"{label} must be {MAX_NAME_LENGTH} characters or fewer.")
    return name or None


def public_user(conn: sqlite3.Connection, user_id: int) -> dict:
    """The user as the browser sees it. The photo is a data URL, so it needs no public link."""
    row = conn.execute(
        "SELECT id, email, created_at, first_name, last_name, photo, is_admin FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    photo = row[5]
    return {
        "id": row[0],
        "email": row[1],
        "created_at": row[2],
        "first_name": row[3],
        "last_name": row[4],
        "photo": f"data:image/jpeg;base64,{base64.b64encode(photo).decode('ascii')}" if photo else None,
        "is_admin": bool(row[6]),
    }


def update_names(conn: sqlite3.Connection, user_id: int, first_name: str, last_name) -> None:
    conn.execute(
        "UPDATE users SET first_name = ?, last_name = ? WHERE id = ?", (first_name, last_name, user_id)
    )
    conn.commit()


def set_photo(conn: sqlite3.Connection, user_id: int, photo) -> None:
    """`photo` is what prepare_photo returned, or None to remove it."""
    conn.execute("UPDATE users SET photo = ? WHERE id = ?", (photo, user_id))
    conn.commit()


def prepare_photo(data: bytes) -> bytes:
    if len(data) > MAX_PHOTO_BYTES:
        raise ProfileError("That photo is larger than 5 MB. Please choose a smaller one.")
    try:
        image = Image.open(io.BytesIO(data), formats=PHOTO_FORMATS)
        if image.width * image.height > MAX_PHOTO_PIXELS:
            raise ProfileError("That photo's dimensions are too large. Please choose a smaller one.")
        image = ImageOps.exif_transpose(image)  # phones store rotation as metadata
        image = ImageOps.fit(image.convert("RGBA"), (PHOTO_SIZE, PHOTO_SIZE), Image.Resampling.LANCZOS)
    except ProfileError:
        raise
    except Exception as error:  # Pillow raises many types for damaged files
        raise ProfileError("That file isn't a photo we can read. Please use a JPG, PNG or WebP image.") from error
    # JPEG has no transparency, so see-through areas become white rather than black.
    flat = Image.new("RGB", image.size, "white")
    flat.paste(image, mask=image.getchannel("A"))
    output = io.BytesIO()
    flat.save(output, "JPEG", quality=85)
    return output.getvalue()
