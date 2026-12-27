from __future__ import annotations

import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from hinge_auto import profile_photo
from hinge_auto.ui import Node


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(chunk_type: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + chunk_type
        + data
        + struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
    )


def _filtered_row(
    row: bytes, previous: bytes, bpp: int, filter_type: int
) -> bytes:
    stride = len(row)
    out = bytearray(stride)
    if filter_type == 0:
        return row
    if filter_type == 1:
        for index in range(stride):
            left = row[index - bpp] if index >= bpp else 0
            out[index] = (row[index] - left) & 0xFF
        return bytes(out)
    if filter_type == 2:
        for index in range(stride):
            out[index] = (row[index] - previous[index]) & 0xFF
        return bytes(out)
    if filter_type == 3:
        for index in range(stride):
            left = row[index - bpp] if index >= bpp else 0
            out[index] = (row[index] - ((left + previous[index]) >> 1)) & 0xFF
        return bytes(out)
    if filter_type == 4:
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
            out[index] = (row[index] - predictor) & 0xFF
        return bytes(out)
    raise ValueError(filter_type)


def make_png(
    pixels: list[list[tuple[int, ...]]],
    *,
    color_type: int = 6,
    filter_types: tuple[int, ...] = (0,),
) -> bytes:
    height = len(pixels)
    width = len(pixels[0])
    bpp = 4 if color_type == 6 else 3
    raw = bytearray()
    previous = bytes(width * bpp)
    for y, row_pixels in enumerate(pixels):
        row = bytes(channel for pixel in row_pixels for channel in pixel)
        filter_type = filter_types[y % len(filter_types)]
        raw.append(filter_type)
        raw.extend(_filtered_row(row, previous, bpp, filter_type))
        previous = row
    header = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    return (
        PNG_SIGNATURE
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + _chunk(b"IEND", b"")
    )


def make_minimal_png(
    *,
    width: int = 1,
    height: int = 1,
    bit_depth: int = 8,
    color_type: int = 6,
    interlace: int = 0,
    raw: bytes | None = None,
) -> bytes:
    header = struct.pack(
        ">IIBBBBB", width, height, bit_depth, color_type, 0, 0, interlace
    )
    if raw is None:
        raw = b"\x00" + b"\x00\x00\x00\xff" * width * height
    return (
        PNG_SIGNATURE
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(raw))
        + _chunk(b"IEND", b"")
    )


def decode_rgba_png(data: bytes) -> tuple[int, int, list[list[tuple[int, int, int, int]]]]:
    assert data.startswith(PNG_SIGNATURE)
    offset = len(PNG_SIGNATURE)
    width = height = 0
    idat = bytearray()
    while offset < len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        chunk_type = data[offset + 4 : offset + 8]
        chunk_data = data[offset + 8 : offset + 8 + length]
        offset += 12 + length
        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = (
                struct.unpack(">IIBBBBB", chunk_data)
            )
            assert (bit_depth, color_type, interlace) == (8, 6, 0)
        elif chunk_type == b"IDAT":
            idat.extend(chunk_data)
        elif chunk_type == b"IEND":
            break
    raw = zlib.decompress(bytes(idat))
    stride = width * 4
    rows: list[list[tuple[int, int, int, int]]] = []
    for y in range(height):
        start = y * (stride + 1)
        assert raw[start] == 0
        row = raw[start + 1 : start + 1 + stride]
        rows.append(
            [
                tuple(row[x * 4 : x * 4 + 4])  # type: ignore[misc]
                for x in range(width)
            ]
        )
    return width, height, rows


def photo_node(
    desc: str = "Sofia's photo",
    *,
    bounds: tuple[int, int, int, int] = (60, 500, 1020, 1460),
    text: str = "",
) -> Node:
    x1, y1, x2, y2 = bounds
    return Node(
        text=text,
        desc=desc,
        bounds=bounds,
        center=((x1 + x2) // 2, (y1 + y2) // 2),
    )


class FindTopPhotoCardTests(unittest.TestCase):
    def test_top_photo_card_is_selected(self):
        card = profile_photo.find_top_photo_card([photo_node()])
        self.assertIsNotNone(card)
        self.assertEqual(card.name, "Sofia")
        self.assertEqual(card.bounds, (60, 500, 1020, 1460))

    def test_text_label_is_supported(self):
        node = photo_node(desc="", text="Mariana's photo")
        card = profile_photo.find_top_photo_card([node])
        self.assertIsNotNone(card)
        self.assertEqual(card.name, "Mariana")

    def test_video_card_is_ignored(self):
        video = photo_node(bounds=(60, 200, 1020, 1160))
        video = Node(
            desc="Sofia's video",
            bounds=video.bounds,
            center=video.center,
        )
        photo = photo_node(bounds=(60, 600, 1020, 1560))
        card = profile_photo.find_top_photo_card([video, photo])
        self.assertIsNotNone(card)
        self.assertEqual(card.bounds, photo.bounds)

    def test_photo_prompt_image_is_selected(self):
        heading = Node(
            desc="Photo prompt: I thought I'd deleted this one",
            bounds=(132, 555, 765, 614),
            center=(448, 584),
        )
        photo = photo_node(
            desc="Lisa's photo", bounds=(60, 662, 1020, 1622)
        )
        card = profile_photo.find_top_photo_card([heading, photo])
        self.assertIsNotNone(card)
        self.assertEqual(card.name, "Lisa")
        self.assertEqual(card.bounds, (60, 662, 1020, 1622))

    def test_absent_or_only_video_returns_none(self):
        self.assertIsNone(profile_photo.find_top_photo_card([]))
        video = Node(
            desc="Sofia's video",
            bounds=(60, 200, 1020, 1160),
            center=(540, 680),
        )
        self.assertIsNone(profile_photo.find_top_photo_card([video]))

    def test_invalid_bounds_are_skipped(self):
        invalid = photo_node(
            desc="Bad's photo", bounds=(100, 100, 100, 500)
        )
        valid = photo_node(
            desc="Good's photo", bounds=(60, 500, 1020, 1460)
        )
        card = profile_photo.find_top_photo_card([invalid, valid])
        self.assertIsNotNone(card)
        self.assertEqual(card.name, "Good")
        self.assertIsNone(
            profile_photo.find_top_photo_card(
                [photo_node(desc="Bad's photo", bounds=(0, 0, 0, 0))]
            )
        )

    def test_top_down_order_wins(self):
        lower = photo_node(
            desc="Sofia's photo", bounds=(60, 1200, 1020, 2160)
        )
        upper = photo_node(
            desc="Sofia's photo", bounds=(60, 400, 1020, 1360)
        )
        card = profile_photo.find_top_photo_card([lower, upper])
        self.assertIsNotNone(card)
        self.assertEqual(card.bounds, upper.bounds)


class BuildThumbnailPngTests(unittest.TestCase):
    def test_rgb_filters_roundtrip(self):
        pixels = [
            [(x * 20, y * 10, x + y * 4) for x in range(4)]
            for y in range(4)
        ]
        png = make_png(pixels, color_type=2, filter_types=(0, 1, 2, 3))
        thumbnail = profile_photo.build_thumbnail_png(
            png, (0, 0, 4, 4), size=4
        )
        width, height, rows = decode_rgba_png(thumbnail)
        self.assertEqual((width, height), (4, 4))
        for y in range(4):
            for x in range(4):
                r, g, b = pixels[y][x]
                self.assertEqual(rows[y][x], (r, g, b, 255))

    def test_rgba_filters_roundtrip(self):
        pixels = [
            [(10 + x, 20 + y, 30, 200 + x) for x in range(5)]
            for y in range(5)
        ]
        png = make_png(pixels, color_type=6, filter_types=(4, 3, 2, 1, 4))
        thumbnail = profile_photo.build_thumbnail_png(
            png, (0, 0, 5, 5), size=5
        )
        width, height, rows = decode_rgba_png(thumbnail)
        self.assertEqual((width, height), (5, 5))
        for y in range(5):
            for x in range(5):
                self.assertEqual(rows[y][x], pixels[y][x])

    def test_full_card_bounds_include_bottom_right_overlay_marker(self):
        pixels = [
            [(0, 0, 0, 255) for _ in range(8)] for _ in range(8)
        ]
        pixels[6][6] = (255, 10, 20, 255)
        pixels[7][7] = (5, 6, 188, 255)
        png = make_png(pixels)
        thumbnail = profile_photo.build_thumbnail_png(
            png, (0, 0, 8, 8), size=8
        )
        _, _, rows = decode_rgba_png(thumbnail)
        self.assertEqual(rows[6][6], (255, 10, 20, 255))
        self.assertEqual(rows[7][7], (5, 6, 188, 255))

    def test_crop_clamps_to_image_bounds(self):
        pixels = [
            [(x, y, 100, 255) for x in range(6)] for y in range(6)
        ]
        png = make_png(pixels)
        thumbnail = profile_photo.build_thumbnail_png(
            png, (-2, -1, 4, 3), size=4
        )
        width, height, rows = decode_rgba_png(thumbnail)
        self.assertEqual((width, height), (4, 4))
        # Clamped crop is 4x3; fits to 4x3 and is padded on the bottom.
        self.assertEqual(rows[0][0], (0, 0, 100, 255))
        self.assertEqual(rows[2][3], (3, 2, 100, 255))
        self.assertEqual(rows[3][0], (0, 0, 0, 0))

    def test_crop_clamps_right_and_bottom_edges(self):
        pixels = [
            [(x * 10 + y, 0, 0, 255) for x in range(8)] for y in range(8)
        ]
        png = make_png(pixels)
        thumbnail = profile_photo.build_thumbnail_png(
            png, (6, 6, 20, 20), size=4
        )
        _, _, rows = decode_rgba_png(thumbnail)
        # 2x2 clamped crop scales 2x to fill the 4x4 output.
        self.assertEqual(rows[0][0], (66, 0, 0, 255))
        self.assertEqual(rows[0][2], (76, 0, 0, 255))
        self.assertEqual(rows[2][0], (67, 0, 0, 255))
        self.assertEqual(rows[3][3], (77, 0, 0, 255))

    def test_downscale_averages_box(self):
        red = (255, 0, 0, 255)
        blue = (0, 0, 255, 255)
        pixels = [
            [red if x < 2 and y < 2 else blue for x in range(4)]
            for y in range(4)
        ]
        png = make_png(pixels)
        thumbnail = profile_photo.build_thumbnail_png(
            png, (0, 0, 4, 4), size=2
        )
        width, height, rows = decode_rgba_png(thumbnail)
        self.assertEqual((width, height), (2, 2))
        self.assertEqual(rows[0][0], red)
        self.assertEqual(rows[0][1], blue)
        self.assertEqual(rows[1][0], blue)
        self.assertEqual(rows[1][1], blue)

    def test_non_square_card_is_padded_to_square(self):
        pixels = [[(200, 100, 50, 255) for _ in range(4)] for _ in range(2)]
        png = make_png(pixels)
        thumbnail = profile_photo.build_thumbnail_png(
            png, (0, 0, 4, 2), size=4
        )
        width, height, rows = decode_rgba_png(thumbnail)
        self.assertEqual((width, height), (4, 4))
        self.assertEqual(rows[0][0][3], 0)
        self.assertEqual(rows[1][0], (200, 100, 50, 255))
        self.assertEqual(rows[2][3], (200, 100, 50, 255))
        self.assertEqual(rows[3][0][3], 0)

    def test_size_is_capped_at_256(self):
        pixels = [[(10, 20, 30, 255)]]
        png = make_png(pixels)
        thumbnail = profile_photo.build_thumbnail_png(
            png, (0, 0, 1, 1), size=512
        )
        width, height, rows = decode_rgba_png(thumbnail)
        self.assertEqual((width, height), (256, 256))
        self.assertEqual(rows[0][0], (10, 20, 30, 255))

    def test_unsupported_or_corrupt_inputs_raise(self):
        with self.assertRaises(profile_photo.PhotoThumbnailError):
            profile_photo.build_thumbnail_png(b"not a png", (0, 0, 1, 1))
        with self.assertRaises(profile_photo.PhotoThumbnailError):
            profile_photo.build_thumbnail_png(b"", (0, 0, 1, 1))
        valid = make_minimal_png()
        with self.assertRaises(profile_photo.PhotoThumbnailError):
            profile_photo.build_thumbnail_png(valid, (0, 0, 0, 1))
        with self.assertRaises(profile_photo.PhotoThumbnailError):
            profile_photo.build_thumbnail_png(valid, (5, 5, 6, 6))
        with self.assertRaises(profile_photo.PhotoThumbnailError):
            profile_photo.build_thumbnail_png(valid, (0, 0, 2, 2), size=0)
        with self.assertRaises(profile_photo.PhotoThumbnailError):
            profile_photo.build_thumbnail_png(
                make_minimal_png(color_type=0), (0, 0, 1, 1)
            )
        with self.assertRaises(profile_photo.PhotoThumbnailError):
            profile_photo.build_thumbnail_png(
                make_minimal_png(interlace=1), (0, 0, 1, 1)
            )
        with self.assertRaises(profile_photo.PhotoThumbnailError):
            profile_photo.build_thumbnail_png(
                make_minimal_png(bit_depth=16), (0, 0, 1, 1)
            )
        with self.assertRaises(profile_photo.PhotoThumbnailError):
            profile_photo.build_thumbnail_png(valid[:-4], (0, 0, 1, 1))
        bad_zlib = (
            PNG_SIGNATURE
            + _chunk(
                b"IHDR",
                struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0),
            )
            + _chunk(b"IDAT", b"notzlib")
            + _chunk(b"IEND", b"")
        )
        with self.assertRaises(profile_photo.PhotoThumbnailError):
            profile_photo.build_thumbnail_png(bad_zlib, (0, 0, 1, 1))
        bad_filter = make_minimal_png(raw=b"\x05\x00\x00\x00\xff")
        with self.assertRaises(profile_photo.PhotoThumbnailError):
            profile_photo.build_thumbnail_png(bad_filter, (0, 0, 1, 1))


class SaveThumbnailTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.artifacts = self.root / "artifacts"
        self.png = b"\x89PNG-test-bytes"

    def test_saves_atomic_relative_path_and_bytes(self):
        warnings: list[str] = []
        result = profile_photo.save_thumbnail(
            self.artifacts,
            "run-20261224-120000-000000",
            2,
            self.png,
            warn=warnings.append,
        )
        self.assertEqual(
            result, "profile-photos/run-20261224-120000-000000/2.png"
        )
        self.assertEqual(warnings, [])
        saved = (
            self.artifacts
            / "profile-photos"
            / "run-20261224-120000-000000"
            / "2.png"
        )
        self.assertEqual(saved.read_bytes(), self.png)
        self.assertEqual(saved.stat().st_mode & 0o777, 0o644)
        self.assertEqual(
            [path.name for path in saved.parent.iterdir()], ["2.png"]
        )

    def test_overwrite_existing_file(self):
        profile_photo.save_thumbnail(
            self.artifacts, "run-1", 1, b"old"
        )
        result = profile_photo.save_thumbnail(
            self.artifacts, "run-1", 1, b"new"
        )
        self.assertEqual(result, "profile-photos/run-1/1.png")
        self.assertEqual(
            (self.artifacts / "profile-photos" / "run-1" / "1.png").read_bytes(),
            b"new",
        )

    def test_rejects_unsafe_run_ids_and_bad_sequences(self):
        for run_id in ("../escape", "/abs", "a/b", "", "..", ".", "run\\x"):
            with self.subTest(run_id=run_id):
                warnings: list[str] = []
                result = profile_photo.save_thumbnail(
                    self.artifacts, run_id, 1, self.png, warn=warnings.append
                )
                self.assertIsNone(result)
                self.assertEqual(len(warnings), 1)
        for sequence in (0, -1, True, "2"):
            with self.subTest(sequence=sequence):
                warnings = []
                result = profile_photo.save_thumbnail(
                    self.artifacts, "run-1", sequence, self.png, warn=warnings.append  # type: ignore[arg-type]
                )
                self.assertIsNone(result)
                self.assertEqual(len(warnings), 1)
        self.assertFalse((self.artifacts / "profile-photos").exists())
        self.assertFalse((self.root / "escape").exists())

    def test_filesystem_failure_is_swallowed_with_one_warning(self):
        profile_dir = self.artifacts / "profile-photos"
        profile_dir.mkdir(parents=True)
        (profile_dir / "run-1").write_bytes(b"file blocks directory")
        warnings: list[str] = []
        result = profile_photo.save_thumbnail(
            self.artifacts, "run-1", 1, self.png, warn=warnings.append
        )
        self.assertIsNone(result)
        self.assertEqual(len(warnings), 1)

    def test_atomic_replace_failure_cleans_temp_file(self):
        warnings: list[str] = []
        with mock.patch(
            "hinge_auto.profile_photo.os.replace",
            side_effect=OSError("disk full"),
        ):
            result = profile_photo.save_thumbnail(
                self.artifacts, "run-1", 1, self.png, warn=warnings.append
            )
        self.assertIsNone(result)
        self.assertEqual(len(warnings), 1)
        directory = self.artifacts / "profile-photos" / "run-1"
        self.assertEqual(list(directory.iterdir()), [])

    def test_empty_image_fails_with_one_warning(self):
        warnings: list[str] = []
        result = profile_photo.save_thumbnail(
            self.artifacts, "run-1", 1, b"", warn=warnings.append
        )
        self.assertIsNone(result)
        self.assertEqual(len(warnings), 1)


if __name__ == "__main__":
    unittest.main()
