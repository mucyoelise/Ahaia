import shutil
import subprocess
import tempfile
from pathlib import Path

from . import docx_extractor, pptx_extractor
from .errors import ExtractionError

SOFFICE_NAMES = ("soffice", "libreoffice")
CONVERT_TIMEOUT_SECONDS = 60


def _find_soffice() -> str | None:
    for name in SOFFICE_NAMES:
        path = shutil.which(name)
        if path:
            return path
    return None


def convert_and_extract(data: bytes, filename: str, extension: str) -> dict:
    soffice = _find_soffice()
    if not soffice:
        target = "pptx" if extension == "ppt" else "docx"
        raise ExtractionError(
            "legacy_format_unsupported",
            f"We can't read the older .{extension} format yet. Please re-save this file as .{target} "
            "in PowerPoint/Word (or Google Slides/Docs) and upload it again.",
        )

    target_format = "pptx" if extension == "ppt" else "docx"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_dir = Path(tmpdir)
        input_path = tmp_dir / f"upload.{extension}"
        input_path.write_bytes(data)

        try:
            subprocess.run(
                [
                    soffice,
                    "--headless",
                    "--convert-to",
                    target_format,
                    "--outdir",
                    str(tmp_dir),
                    str(input_path),
                ],
                check=True,
                capture_output=True,
                timeout=CONVERT_TIMEOUT_SECONDS,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise ExtractionError(
                "legacy_conversion_failed",
                f"We couldn't convert this .{extension} file. Please re-save it as .{target_format} and try again.",
            ) from exc

        converted_path = input_path.with_suffix(f".{target_format}")
        if not converted_path.exists():
            raise ExtractionError(
                "legacy_conversion_failed",
                f"We couldn't convert this .{extension} file. Please re-save it as .{target_format} and try again.",
            )

        converted_bytes = converted_path.read_bytes()
        # tmp_dir (and everything in it, including converted_bytes' source file) is
        # removed automatically on exit from this `with` block, even on error.

    new_filename = f"{filename}.{target_format}"
    if target_format == "pptx":
        return pptx_extractor.extract(converted_bytes, new_filename)
    return docx_extractor.extract(converted_bytes, new_filename)
