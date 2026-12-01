from __future__ import annotations

from dataclasses import dataclass
import logging
import math
from pathlib import Path
import time

import numpy as np
from PIL import Image

from tomography_session_browser.domain.models import MrcMetadata
from tomography_session_browser.parsers.mrc_metadata_parser import MrcFrameMetadata, ParsedMrcMetadata, mrc_numpy_dtype, parse_mrc_metadata
from tomography_session_browser.parsers.volume_header import CLOUD_ONLY_FILE_WARNING, cloud_only
from tomography_session_browser.diagnostics.profiling import record_aggregate_phase


LOGGER = logging.getLogger(__name__)

MRC_HEADER_BYTES = 1024
#: Files that the image viewer reads as MRC frames. Which files a folder offers is each intake's own rule.
MRC_STACK_SUFFIXES = (".mrc", ".st", ".mrcs")
DEFAULT_MAX_PREVIEW_DIMENSION = 2048
NORMALISATION = "area_downsample_percentile_0.5_99.5_fill_aware"

# Above this share of pixels at the frame's minimum, the minimum is treated as
# fill (masked or unacquired area) rather than image content.
_FILL_DOMINANT_FRACTION = 0.5
# A window whose top is below this share of the content's own top has
# collapsed into the fill and its stray counts. Sparse counting images and
# grid atlases with a zero surround stay well above it.
_COLLAPSED_WINDOW_FRACTION = 0.1

# Even 64 * 65535 is below float32's exact-integer limit (2**24), so every
# intermediate sum is exact. This also bounds the number of strided passes.
_INTEGER_PREVIEW_MAX_SHRINK = 8


def is_mrc_stack_path(path: Path) -> bool:
    return path.suffix.casefold() in MRC_STACK_SUFFIXES


@dataclass(frozen=True, slots=True)
class MrcInspection:
    path: Path
    size_bytes: int
    nx: int
    ny: int
    nz: int
    mode: int
    dtype: np.dtype
    endian: str
    extended_header_bytes: int
    data_kind: str
    frame_count: int
    mapc: int | None = None
    mapr: int | None = None
    maps: int | None = None
    pixel_size: float | None = None
    extended_header_type: str | None = None
    tilt_angles: tuple[float, ...] = ()
    tilt_angle_source: str | None = None
    parsed_metadata: ParsedMrcMetadata | None = None
    warnings: tuple[str, ...] = ()

    @property
    def shape(self) -> tuple[int, int, int]:
        return (self.nz, self.ny, self.nx)

    @property
    def data_offset(self) -> int:
        return MRC_HEADER_BYTES + self.extended_header_bytes

    @property
    def frame_bytes(self) -> int:
        return max(1, self.nx) * max(1, self.ny) * self.dtype.itemsize

    @property
    def available_frames(self) -> int:
        """Whole frames on disk: an incomplete data block keeps the frames it holds."""

        return min(self.frame_count, max(0, self.size_bytes - self.data_offset) // self.frame_bytes)


@dataclass(slots=True)
class MrcSlicePreview:
    path: Path
    image: Image.Image | None
    slice_index: int
    slice_count: int
    warnings: list[str]
    original_shape: tuple[int, int, int] | None = None
    raw_frame_shape: tuple[int, int] | None = None
    preview_shape: tuple[int, int] | None = None
    preview_dtype: str = "uint8"
    used_mmap: bool = False
    estimated_bytes: int = 0
    data_kind: str = "unknown"
    downsample_factor: int = 1
    from_cache: bool = False
    load_seconds: float = 0.0
    normalise_seconds: float = 0.0
    total_seconds: float = 0.0
    #: The 8-bit pixels ``image`` wraps, for a caller that needs no PIL copy of them.
    pixels: np.ndarray | None = None


class MrcPreviewSource:
    def __init__(self, path: Path, inspection: MrcInspection | None = None) -> None:
        self.path = path
        self.inspection = inspection or inspect_mrc(path)

    def frame_count(self) -> int:
        return self.inspection.frame_count

    def get_frame_preview(self, index: int = 0, max_size: int = DEFAULT_MAX_PREVIEW_DIMENSION) -> MrcSlicePreview:
        start = time.perf_counter()
        self._check_index(index)
        load_start = time.perf_counter()
        frame = self._read_frame(index)
        load_seconds = time.perf_counter() - load_start

        normalise_start = time.perf_counter()
        preview, downsample_factor = _frame_to_preview(frame, max_size)
        normalise_seconds = time.perf_counter() - normalise_start

        contiguous = np.ascontiguousarray(preview, dtype=np.uint8)
        image = Image.fromarray(contiguous, mode="L")
        total_seconds = time.perf_counter() - start
        # MRC slice loads land in the perf report so we can see how long
        # the user waits when they click into the viewer or scrub a tilt.
        record_aggregate_phase("load_mrc_slice", total_seconds)
        result = MrcSlicePreview(
            path=self.path,
            image=image,
            slice_index=index,
            slice_count=self.frame_count(),
            warnings=list(self.inspection.warnings),
            original_shape=self.inspection.shape,
            raw_frame_shape=tuple(frame.shape),
            preview_shape=tuple(contiguous.shape),
            preview_dtype=str(contiguous.dtype),
            used_mmap=True,
            estimated_bytes=int(contiguous.nbytes),
            data_kind=self.inspection.data_kind,
            downsample_factor=downsample_factor,
            load_seconds=load_seconds,
            normalise_seconds=normalise_seconds,
            total_seconds=total_seconds,
            pixels=contiguous,
        )
        LOGGER.debug(
            "MRC preview path=%s kind=%s dims=%s mapc/mapr/maps=%s/%s/%s frame=%s raw_frame_shape=%s "
            "downsample=%s preview_shape=%s dtype=%s cache=%s load=%.4fs norm=%.4fs total=%.4fs",
            self.path,
            self.inspection.data_kind,
            self.inspection.shape,
            self.inspection.mapc,
            self.inspection.mapr,
            self.inspection.maps,
            index,
            result.raw_frame_shape,
            downsample_factor,
            result.preview_shape,
            result.preview_dtype,
            result.from_cache,
            load_seconds,
            normalise_seconds,
            total_seconds,
        )
        return result

    def _read_frame(self, index: int) -> np.ndarray:
        """Map only frame ``index``, so a truncated stack still shows the frames it holds."""

        inspection = self.inspection
        self._check_index(index)
        # A map past the end of the file faults on access (SIGBUS on Linux):
        # check the file still holds this frame (owner decision 9).
        end = inspection.data_offset + (index + 1) * inspection.frame_bytes
        if self.path.stat().st_size < end:
            raise IndexError(f"MRC frame {index + 1} is no longer on disk: the file is shorter than when it was "
                             "read. Reload the folder.")
        return np.memmap(
            self.path,
            dtype=inspection.dtype,
            mode="r",
            offset=inspection.data_offset + index * inspection.frame_bytes,
            shape=(inspection.ny, inspection.nx),
            order="C",
        )

    def _check_index(self, index: int) -> None:
        if index < 0 or index >= self.frame_count():
            raise IndexError(f"MRC frame index out of range: {index}")
        available = self.inspection.available_frames
        if index >= available:
            raise IndexError(
                f"MRC frame {index + 1} is not on disk: the file holds {available} of "
                f"{self.frame_count()} frames (incomplete data block)."
            )


_INSPECT_CACHE: dict[tuple[str, int, int], "MrcInspection"] = {}
_INSPECT_CACHE_MAX = 1024


def _inspect_cache_key(path: Path) -> tuple[str, int, int] | None:
    """Return the cache key ``(path, mtime_ns, size)`` if ``path`` is a real
    file, else ``None`` to bypass caching (caller decides).

    Stat is cheap; doing it on every call is the cost of correctness here.
    Files mutated on disk between two reads will get fresh keys and the
    stale entry stays cached but unreachable until the LRU bound trims it.
    """

    try:
        stat = path.stat()
    except OSError:
        return None
    return (str(path), stat.st_mtime_ns, stat.st_size)


def _inspect_cache_evict_if_needed() -> None:
    if len(_INSPECT_CACHE) <= _INSPECT_CACHE_MAX:
        return
    # Dicts are insertion-ordered: drop the oldest 25% to amortise eviction.
    drop = max(1, _INSPECT_CACHE_MAX // 4)
    for key in list(_INSPECT_CACHE)[:drop]:
        _INSPECT_CACHE.pop(key, None)


def clear_inspect_mrc_cache() -> None:
    """Clear the :func:`inspect_mrc` cache, and the display-window cache
    keyed the same way. Useful in tests; both are keyed by
    ``(path, mtime_ns, size)`` and are correctness-safe for production paths.
    """

    _INSPECT_CACHE.clear()
    _DISPLAY_WINDOW_CACHE.clear()


# Optional hook for the loading profiler. Modules that want cache-hit
# telemetry can set these callables; the parser stays decoupled from the
# profiler module to keep import cost minimal.
inspect_cache_hit_hook = None  # type: ignore[assignment]
inspect_cache_miss_hook = None  # type: ignore[assignment]


def _record_inspect_cache_hit() -> None:
    hook = inspect_cache_hit_hook
    if hook is not None:
        try:
            hook()
        except Exception:  # pragma: no cover - defensive
            LOGGER.debug("inspect_cache_hit_hook raised; ignored", exc_info=True)


def _record_inspect_cache_miss() -> None:
    hook = inspect_cache_miss_hook
    if hook is not None:
        try:
            hook()
        except Exception:  # pragma: no cover - defensive
            LOGGER.debug("inspect_cache_miss_hook raised; ignored", exc_info=True)


def inspect_mrc(path: Path) -> MrcInspection:
    cache_key = _inspect_cache_key(path)
    if cache_key is not None:
        cached = _INSPECT_CACHE.get(cache_key)
        if cached is not None:
            _record_inspect_cache_hit()
            return cached
        _record_inspect_cache_miss()

    parsed = parse_mrc_metadata(path)
    main = parsed.main_header
    warnings = list(parsed.warnings)
    nx, ny, nz, mode = main.nx, main.ny, main.nz, main.mode
    endian = main.endian
    # The header parse already read the IMOD unsigned-byte flag into its dtype.
    dtype = mrc_numpy_dtype(mode, endian, unsigned_bytes=main.dtype == "uint8")
    if dtype is None:
        raise ValueError(f"MRC mode {mode} is not supported for preview.")
    tilt_angles = [frame.tilt_angle for frame in parsed.frame_metadata if frame.tilt_angle is not None]
    size_bytes = path.stat().st_size
    data_offset = MRC_HEADER_BYTES + main.nsymbt
    expected_data_bytes = max(1, nx) * max(1, ny) * max(1, nz) * dtype.itemsize
    if size_bytes < data_offset + expected_data_bytes:
        warnings.append(
            "MRC data block is incomplete "
            f"({size_bytes:,} bytes on disk; expected at least {data_offset + expected_data_bytes:,})."
        )

    inspection = MrcInspection(
        path=path,
        size_bytes=size_bytes,
        nx=nx,
        ny=ny,
        nz=nz,
        mode=mode,
        dtype=dtype,
        endian=endian,
        extended_header_bytes=main.nsymbt,
        data_kind=_data_kind(nz),
        frame_count=max(1, nz),
        mapc=main.mapc,
        mapr=main.mapr,
        maps=main.maps,
        pixel_size=main.voxel_size[0],
        extended_header_type=main.exttyp,
        tilt_angles=tuple(tilt_angles),
        tilt_angle_source="MRC extended header" if tilt_angles else None,
        parsed_metadata=parsed,
        warnings=tuple(warnings),
    )
    LOGGER.debug(
        "MRC inspect path=%s kind=%s dims=%s dtype=%s mode=%s ext_bytes=%s ext_type=%s "
        "mapc/mapr/maps=%s/%s/%s pixel_size=%s tilt_angles_found=%s angle_count=%s first_angles=%s warnings=%s",
        path,
        inspection.data_kind,
        inspection.shape,
        inspection.dtype,
        mode,
        main.nsymbt,
        main.exttyp,
        main.mapc,
        main.mapr,
        main.maps,
        inspection.pixel_size,
        bool(tilt_angles),
        len(tilt_angles),
        tilt_angles[:5],
        warnings,
    )
    if cache_key is not None:
        _INSPECT_CACHE[cache_key] = inspection
        _inspect_cache_evict_if_needed()
    return inspection


def read_mrc_metadata(path: Path) -> MrcMetadata:
    if cloud_only(path):
        # Opening a placeholder makes the provider download it; a session load
        # must not do that. The stack is not unreadable, only not here yet.
        return MrcMetadata(path=path, size_bytes=path.stat().st_size, warnings=[f"{path.name}: {CLOUD_ONLY_FILE_WARNING}"])
    try:
        inspection = inspect_mrc(path)
    except (OSError, ValueError) as exc:
        try:
            size_bytes = path.stat().st_size
        except OSError:
            size_bytes = 0
        return MrcMetadata(path=path, size_bytes=size_bytes, warnings=[str(exc)], data_complete=False)
    available_frames = min(inspection.nz, inspection.available_frames)
    return MrcMetadata(
        path=path,
        size_bytes=inspection.size_bytes,
        nx=inspection.nx,
        ny=inspection.ny,
        nz=inspection.nz,
        mode=inspection.mode,
        is_stack=inspection.frame_count > 1,
        extended_header_bytes=inspection.extended_header_bytes,
        extended_header_type=inspection.extended_header_type,
        tilt_angles=list(inspection.tilt_angles),
        tilt_angle_source=inspection.tilt_angle_source,
        voxel_size=inspection.parsed_metadata.main_header.voxel_size if inspection.parsed_metadata is not None else (inspection.pixel_size, None, None),
        frame_metadata=[_frame_metadata_dict(frame) for frame in inspection.parsed_metadata.frame_metadata] if inspection.parsed_metadata is not None else [],
        parser_name=inspection.parsed_metadata.parser_name if inspection.parsed_metadata is not None else None,
        parser_version=inspection.parsed_metadata.parser_version if inspection.parsed_metadata is not None else None,
        warnings=list(inspection.warnings),
        available_frames=available_frames,
        data_complete=available_frames == inspection.nz,
    )


def _frame_metadata_dict(frame: MrcFrameMetadata) -> dict[str, object]:
    return {
        "raw_index": frame.raw_index,
        "tilt_angle": frame.tilt_angle,
        "stage_x": frame.stage_x,
        "stage_y": frame.stage_y,
        "stage_z": frame.stage_z,
        "stage_alpha": frame.stage_alpha,
        "stage_beta": frame.stage_beta,
        "image_shift_x": frame.image_shift_x,
        "image_shift_y": frame.image_shift_y,
        "beam_shift_x": frame.beam_shift_x,
        "beam_shift_y": frame.beam_shift_y,
        "pixel_size": frame.pixel_size,
        "magnification": frame.magnification,
        "defocus": frame.defocus,
        "exposure_time": frame.exposure_time,
        "dose": frame.dose,
        "timestamp": frame.timestamp,
        "metadata_source": frame.metadata_source,
        "raw_fields": dict(frame.raw_fields),
        "warnings": list(frame.warnings),
    }


def _frame_to_preview(frame: np.ndarray, max_size: int) -> tuple[np.ndarray, int]:
    if frame.ndim != 2:
        raise ValueError(f"MRC frame must be 2D for display, got shape {frame.shape}")
    shrink = _shrink_factor(frame.shape, max_size)
    sampled = _downsample_for_preview(frame, shrink)
    display = _normalise_to_uint8(sampled)
    return display, shrink


def _shrink_factor(shape: tuple[int, int], max_size: int) -> int:
    height, width = shape
    return max(1, math.ceil(max(width / max_size, height / max_size)))


def _downsample_for_preview(frame: np.ndarray, shrink: int) -> np.ndarray:
    if shrink <= 1:
        return np.asarray(frame)
    height, width = frame.shape
    reduced_height = height // shrink
    reduced_width = width // shrink
    if reduced_height <= 0 or reduced_width <= 0:
        return np.asarray(frame)
    trimmed = frame[: reduced_height * shrink, : reduced_width * shrink]
    if frame.dtype.kind in "iu" and frame.dtype.itemsize <= 2 and shrink <= _INTEGER_PREVIEW_MAX_SHRINK:
        # Accumulate into the reduced image only; never copy the full memmap.
        total = np.zeros((reduced_height, reduced_width), dtype=np.int32)
        for dy in range(shrink):
            for dx in range(shrink):
                total += trimmed[dy::shrink, dx::shrink]
        return total.astype(np.float32) / np.float32(shrink * shrink)
    blocks = trimmed.reshape(reduced_height, shrink, reduced_width, shrink)
    return blocks.mean(axis=(1, 3), dtype=np.float32)


def _normalise_to_uint8(frame: np.ndarray) -> np.ndarray:
    window = _display_window(frame)
    if window is None:
        return np.zeros(np.asarray(frame).shape, dtype=np.uint8)
    return _apply_display_window(frame, *window)


def _display_window(frame: np.ndarray) -> tuple[float, float] | None:
    """The 0.5 and 99.5 percentiles the preview stretches to 0..255.

    A frame that is mostly one minimum value (a lamella atlas: zero fill with a
    few acquired lamellae) can have its upper percentile land in the fill or
    in sparse stray counts, so it renders black or speckled. When that window
    has collapsed, the fill stays black and the top comes from the pixels
    above it.
    """

    finite = _finite_values(np.asarray(frame))
    if finite.size == 0:
        return None
    if finite.size > 1_000_000:
        step = math.ceil(finite.size / 1_000_000)
        finite = finite[::step]
    finite = finite.astype(np.float32, copy=False)
    low, high = np.percentile(finite, [0.5, 99.5])
    fill = finite.min()
    if np.count_nonzero(finite == fill) > finite.size * _FILL_DOMINANT_FRACTION:
        content = finite[finite > fill]
        if content.size:
            content_high = np.percentile(content, 99.5)
            # Only a window that collapsed into the fill is replaced; a grid
            # atlas with a large zero surround keeps its usual window.
            if high - fill < (content_high - fill) * _COLLAPSED_WINDOW_FRACTION:
                low, high = fill, content_high
    if not np.isfinite(low) or not np.isfinite(high) or high <= low:
        return None
    return float(low), float(high)


def _finite_values(numeric: np.ndarray) -> np.ndarray:
    """A frame's finite values in row order, read only and copied only if some are not."""

    if numeric.dtype.kind in "iu":
        return numeric.ravel()
    mask = np.isfinite(numeric)
    return numeric.ravel() if mask.all() else numeric[mask]


def _apply_display_window(frame: np.ndarray, low: float, high: float) -> np.ndarray:
    # In place from the subtraction on: each further array is a full image of new memory.
    scaled = np.asarray(frame).astype(np.float32, copy=False) - low
    scaled *= 255.0 / (high - low)
    np.clip(scaled, 0, 255, out=scaled)
    return np.ascontiguousarray(scaled.astype(np.uint8))


_DISPLAY_WINDOW_CACHE: dict[tuple, tuple[float, float] | None] = {}
_DISPLAY_WINDOW_CACHE_MAX = 64


def _cached_display_window(path: Path, slice_index: int, frame: np.ndarray) -> tuple[float, float] | None:
    """The viewer preview's contrast window for a frame, cached per file version."""

    key = (_inspect_cache_key(path), slice_index)
    if key[0] is not None and key in _DISPLAY_WINDOW_CACHE:
        return _DISPLAY_WINDOW_CACHE[key]
    preview = _downsample_for_preview(frame, _shrink_factor(frame.shape, DEFAULT_MAX_PREVIEW_DIMENSION))
    window = _display_window(preview)
    if key[0] is not None:
        if len(_DISPLAY_WINDOW_CACHE) >= _DISPLAY_WINDOW_CACHE_MAX:
            _DISPLAY_WINDOW_CACHE.pop(next(iter(_DISPLAY_WINDOW_CACHE)))
        _DISPLAY_WINDOW_CACHE[key] = window
    return window


@dataclass(frozen=True, slots=True)
class MrcDisplayRegion:
    """An 8-bit rendering of part of an MRC frame, with the pixels it covers."""

    image: Image.Image
    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in frame pixels (row 0 at the top)
    frame_size: tuple[int, int]  # nx, ny
    downsample_factor: int


def read_mrc_display_region(
    path: Path,
    box: tuple[int, int, int, int] | None = None,
    *,
    max_size: int = DEFAULT_MAX_PREVIEW_DIMENSION,
    slice_index: int = 0,
) -> MrcDisplayRegion | None:
    """Render ``box`` of a frame at up to ``max_size`` px, as the viewer would show it.

    The contrast is the window of the viewer's whole-frame preview (the
    0.5-99.5 percentiles after its area downsampling), so a crop matches
    the whole view; the crop itself comes from full-resolution pixels,
    area-averaged only as far as ``max_size`` needs. The file is
    memory-mapped read-only. Returns ``None`` if the frame cannot be read.
    """

    try:
        source = MrcPreviewSource(path)
        frame = source._read_frame(slice_index) if source.frame_count() > slice_index else None
        if frame is None or frame.ndim != 2:
            return None
        ny, nx = frame.shape
        window = _cached_display_window(path, slice_index, frame)
        if window is None:
            return None
        x0, y0, x1, y1 = box if box is not None else (0, 0, nx, ny)
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(nx, int(x1)), min(ny, int(y1))
        if x1 <= x0 or y1 <= y0:
            return None
        crop = frame[y0:y1, x0:x1]
        # Average whole blocks down to no smaller than ``max_size``, then
        # resample the rest of the way, so the result is close to the size
        # asked for rather than up to half of it.
        shrink = max(1, int(max(crop.shape) // max(max_size, 1)))
        sampled = _downsample_for_preview(crop, shrink)
        # Area downsampling drops the last partial block; report the pixels used.
        used_h, used_w = (sampled.shape[0] * shrink, sampled.shape[1] * shrink) if shrink > 1 else crop.shape
        image = Image.fromarray(_apply_display_window(sampled, *window), mode="L")
        if max(image.size) > max_size:
            ratio = max_size / max(image.size)
            image = image.resize(
                (max(1, round(image.width * ratio)), max(1, round(image.height * ratio))),
                Image.Resampling.LANCZOS,
            )
        return MrcDisplayRegion(image, (x0, y0, x0 + used_w, y0 + used_h), (nx, ny), shrink)
    except (OSError, ValueError, IndexError) as exc:
        LOGGER.debug("Could not render MRC region from %s: %s", path, exc)
        return None


def _data_kind(nz: int) -> str:
    if nz <= 1:
        return "2D"
    return "2D stack"
