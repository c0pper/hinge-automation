"""Stdlib-only profile thumbnail selection, PNG crop/downscale, and storage."""

from __future__ import annotations

import os
import re
import struct
import sys
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from hinge_auto import profile as profile_mod
from hinge_auto.ui import Node

MAX_THUMBNAIL_SIZE = 256
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {2: 3, 6: 4}
_RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class PhotoThumbnailError(ValueError):
    """Raised when a screenshot or crop rectangle cannot make a thumbnail."""


@dataclass(frozen=True)
class PhotoCard:
    """One selected profile photo card from the UI dump."""

    name: str
    bounds: tuple[int, int, int, int]


@dataclass(frozen=True)
class _DecodedPng:
    width: int
    height: int
    channels: int
    rows: tuple[bytes, ...]


def find_top_photo_card(nodes: Sequence[Node]) -> PhotoCard | None:
    """Return the first top-down `"<Name>'s photo"` card with valid bounds.

    Video cards are ignored and labels are matched with the profile extraction
    photo-card pattern. Bounds with non-positive width or height are skipped.
    """
    candidates: list[tuple[int, int, int, PhotoCard]] = []
    for index, node in enumerate(nodes):
        labels = [label.strip() for label in node.labels() if label.strip()]
        if any(
            profile_mod.VIDEO_CARD_PATTERN.match(label) for label in labels
        ):
            continue
        match_name = ""
        for label in labels:
            match = profile_mod.PHOTO_CARD_PATTERN.match(label)
            if match:
                match_name = match.group("name").strip()
                break
        if not match_name:
            continue
        x1, y1, x2, y2 = node.bounds
        if x2 <= x1 or y2 <= y1:
            continue
        candidates.append(
            (y1, x1, index, PhotoCard(match_name, (x1, y1, x2, y2)))
        )
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    return candidates[0][3]


def _read_chunk(data: bytes, offset: int) -> tuple[bytes, bytes, int]:
    if offset + 8 > len(data):
        raise PhotoThumbnailError("truncated PNG chunk")
    length = struct.unpack(">I", data[offset : offset + 4])[0]
    chunk_type = data[offset + 4 : offset + 8]
    start = offset + 8
    end = start + length
    if end + 4 > len(data) or end < start:
        raise PhotoThumbnailError("truncated PNG chunk data")
    chunk_data = data[start:end]
    expected_crc = struct.unpack(">I", data[end : end + 4])[0]
    actual_crc = zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF
    if actual_crc != expected_crc:
        raise PhotoThumbnailError("invalid PNG chunk CRC")
    return chunk_type, chunk_data, end + 4


def _unfilter_rows(
    raw: bytes, width: int, height: int, channels: int
) -> tuple[bytes, ...]:
    bpp = channels
    stride = width * channels
    expected = (stride + 1) * height
    if len(raw) != expected:
        raise PhotoThumbnailError("invalid PNG scanline data length")
    rows: list[bytes] = []
    previous = bytearray(stride)
    offset = 0
    for _ in range(height):
        filter_type = raw[offset]
        offset += 1
        row = bytearray(raw[offset : offset + stride])
        offset += stride
        if filter_type == 0:
            pass
        elif filter_type == 1:
            for index in range(bpp, stride):
                row[index] = (row[index] + row[index - bpp]) & 0xFF
        elif filter_type == 2:
            for index in range(stride):
                row[index] = (row[index] + previous[index]) & 0xFF
        elif filter_type == 3:
            for index in range(stride):
                left = row[index - bpp] if index >= bpp else 0
                row[index] = (
                    row[index] + ((left + previous[index]) >> 1)
                ) & 0xFF
        elif filter_type == 4:
            for index in range(stride):
                left = row[index - bpp] if index >= bpp else 0
                up = previous[index]
                upper_left = previous[index - bpp] if index >= bpp else 0
                estimate = left + up - upper_left
                p_left = abs(estimate - left)
                p_up = abs(estimate - up)
                p_upper_left = abs(estimate - upper_left)
                if p_left <= p_up and p_left <= p_upper_left:
                    predictor = left
                elif p_up <= p_upper_left:
                    predictor = up
                else:
                    predictor = upper_left
                row[index] = (row[index] + predictor) & 0xFF
        else:
            raise PhotoThumbnailError(f"unsupported PNG filter {filter_type}")
        rows.append(bytes(row))
        previous = row
    return tuple(rows)


def _decode_png(image_bytes: bytes) -> _DecodedPng:
    if not isinstance(image_bytes, (bytes, bytearray)) or not image_bytes:
        raise PhotoThumbnailError("empty screenshot image")
    data = bytes(image_bytes)
    if not data.startswith(PNG_SIGNATURE):
        raise PhotoThumbnailError("not a PNG image")
    offset = len(PNG_SIGNATURE)
    width = height = 0
    channels = 0
    saw_header = False
    saw_end = False
    idat_parts: list[bytes] = []
    while offset < len(data):
        chunk_type, chunk_data, offset = _read_chunk(data, offset)
        if chunk_type == b"IHDR":
            if saw_header or len(chunk_data) != 13:
                raise PhotoThumbnailError("invalid PNG header")
            (
                width,
                height,
                bit_depth,
                color_type,
                compression,
                filter_method,
                interlace,
            ) = struct.unpack(">IIBBBBB", chunk_data)
            if width <= 0 or height <= 0:
                raise PhotoThumbnailError("invalid PNG dimensions")
            if bit_depth != 8:
                raise PhotoThumbnailError(
                    f"unsupported PNG bit depth {bit_depth}"
                )
            if color_type not in _CHANNELS:
                raise PhotoThumbnailError(
                    f"unsupported PNG color type {color_type}"
                )
            if compression != 0 or filter_method != 0:
                raise PhotoThumbnailError("unsupported PNG compression/filter")
            if interlace != 0:
                raise PhotoThumbnailError("interlaced PNG is not supported")
            channels = _CHANNELS[color_type]
            saw_header = True
        elif chunk_type == b"IDAT":
            idat_parts.append(chunk_data)
        elif chunk_type == b"IEND":
            saw_end = True
            break
    if not saw_header or not idat_parts or not saw_end:
        raise PhotoThumbnailError("incomplete PNG image")
    try:
        raw = zlib.decompress(b"".join(idat_parts))
    except zlib.error as exc:
        raise PhotoThumbnailError(f"invalid PNG image data: {exc}") from exc
    rows = _unfilter_rows(raw, width, height, channels)
    return _DecodedPng(width, height, channels, rows)


def _scaled_dimensions(
    crop_width: int, crop_height: int, size: int
) -> tuple[int, int]:
    scale = min(size / crop_width, size / crop_height)
    out_width = max(1, min(size, int(round(crop_width * scale))))
    out_height = max(1, min(size, int(round(crop_height * scale))))
    return out_width, out_height


def _downscale_rgba(
    decoded: _DecodedPng,
    bounds: tuple[int, int, int, int],
    size: int,
) -> list[bytes]:
    if len(bounds) != 4:
        raise PhotoThumbnailError("invalid crop bounds")
    try:
        x1, y1, x2, y2 = (int(value) for value in bounds)
    except (TypeError, ValueError) as exc:
        raise PhotoThumbnailError("invalid crop bounds") from exc
    if x2 <= x1 or y2 <= y1:
        raise PhotoThumbnailError("crop bounds have non-positive size")
    left = max(0, x1)
    top = max(0, y1)
    right = min(decoded.width, x2)
    bottom = min(decoded.height, y2)
    if right <= left or bottom <= top:
        raise PhotoThumbnailError("crop bounds are outside the image")
    crop_width = right - left
    crop_height = bottom - top
    out_width, out_height = _scaled_dimensions(
        crop_width, crop_height, size
    )
    pad_x = (size - out_width) // 2
    pad_y = (size - out_height) // 2
    x_ranges: list[tuple[int, int]] = []
    for out_x in range(out_width):
        start = (out_x * crop_width) // out_width
        end = ((out_x + 1) * crop_width) // out_width
        if end <= start:
            end = min(crop_width, start + 1)
        x_ranges.append((start, end))
    y_ranges: list[tuple[int, int]] = []
    for out_y in range(out_height):
        start = (out_y * crop_height) // out_height
        end = ((out_y + 1) * crop_height) // out_height
        if end <= start:
            end = min(crop_height, start + 1)
        y_ranges.append((start, end))

    channels = decoded.channels
    result: list[bytes] = []
    blank_row = bytes(size * 4)
    for _ in range(pad_y):
        result.append(blank_row)
    for start_y, end_y in y_ranges:
        row_buffer = bytearray(size * 4)
        for out_x, (start_x, end_x) in enumerate(x_ranges):
            total_r = total_g = total_b = total_a = 0
            count = 0
            for source_y in range(top + start_y, top + end_y):
                source_row = decoded.rows[source_y]
                for source_x in range(left + start_x, left + end_x):
                    base = source_x * channels
                    total_r += source_row[base]
                    total_g += source_row[base + 1]
                    total_b += source_row[base + 2]
                    total_a += (
                        source_row[base + 3] if channels == 4 else 255
                    )
                    count += 1
            output_base = (pad_x + out_x) * 4
            row_buffer[output_base] = total_r // count
            row_buffer[output_base + 1] = total_g // count
            row_buffer[output_base + 2] = total_b // count
            row_buffer[output_base + 3] = total_a // count
        result.append(bytes(row_buffer))
    for _ in range(size - out_height - pad_y):
        result.append(blank_row)
    return result


def _png_chunk(chunk_type: bytes, chunk_data: bytes) -> bytes:
    return (
        struct.pack(">I", len(chunk_data))
        + chunk_type
        + chunk_data
        + struct.pack(">I", zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF)
    )


def _encode_rgba_png(
    width: int, height: int, rows: Sequence[bytes]
) -> bytes:
    raw = b"".join(b"\x00" + row for row in rows)
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        PNG_SIGNATURE
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(raw, 6))
        + _png_chunk(b"IEND", b"")
    )


def build_thumbnail_png(
    image_bytes: bytes,
    bounds: tuple[int, int, int, int],
    *,
    size: int = MAX_THUMBNAIL_SIZE,
) -> bytes:
    """Crop the full card bounds and return a square PNG thumbnail."""
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise PhotoThumbnailError("thumbnail size must be a positive integer")
    target = min(size, MAX_THUMBNAIL_SIZE)
    decoded = _decode_png(image_bytes)
    rows = _downscale_rgba(decoded, bounds, target)
    return _encode_rgba_png(target, target, rows)


def _warn_once(warn: Callable[[str], None] | None, message: str) -> None:
    if warn is not None:
        warn(message)
    else:
        print(message, file=sys.stderr)


def save_thumbnail(
    artifacts_dir: str | os.PathLike[str],
    run_id: str,
    sequence: int,
    png_bytes: bytes,
    *,
    warn: Callable[[str], None] | None = None,
) -> str | None:
    """Atomically store a thumbnail and return its artifacts-relative path."""
    temp_path: Path | None = None
    try:
        if (
            not isinstance(run_id, str)
            or not _RUN_ID_PATTERN.match(run_id)
            or run_id in (".", "..")
        ):
            raise ValueError("invalid run id")
        if (
            isinstance(sequence, bool)
            or not isinstance(sequence, int)
            or sequence <= 0
        ):
            raise ValueError("invalid profile sequence")
        if not isinstance(png_bytes, (bytes, bytearray)) or not png_bytes:
            raise ValueError("empty thumbnail image")
        if not isinstance(artifacts_dir, (str, os.PathLike)):
            raise ValueError("invalid artifacts directory")
        root = Path(artifacts_dir)
        directory = root / "profile-photos" / run_id
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{sequence}.png"
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=directory,
            prefix=f".{sequence}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(bytes(png_bytes))
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_path, 0o644)
        os.replace(temp_path, target)
        temp_path = None
        return f"profile-photos/{run_id}/{sequence}.png"
    except Exception as exc:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
        _warn_once(
            warn,
            f"warning: profile photo not saved ({type(exc).__name__}: {exc})",
        )
        return None
