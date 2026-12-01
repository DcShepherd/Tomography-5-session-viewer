"""Source-owned reconstruction records; identity and byte validity are separate."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from tomography_session_browser.domain.alignment import AlignmentOffer, RecordedAlignment
from tomography_session_browser.domain.denoising import DenoisingInput
from tomography_session_browser.domain.folder_type import TypeFoundBy, WarpDenoised
from tomography_session_browser.domain.models import MrcMetadata
from tomography_session_browser.domain.project_stack import ProjectStack
from tomography_session_browser.domain.recorded_metrics import ProcessingEvidence
from tomography_session_browser.domain.acquisition import AcquisitionEvidence

#: The pipeline of a folder read by Warp's file names alone (rule 4, owner D7 b).
WARP_OUTPUT = "Warp output"
#: The pipeline of a folder whose volumes load as tomograms by the user's selection (rule 5).
SELECTED_VOLUMES = "Selected volumes"
#: What the window and reports call a pipeline, where that differs from its name (owner D16 a).
#: The empty label means no pipeline is shown: the Context line says how the type was found.
_PIPELINE_LABELS = {WARP_OUTPUT: "Warp", SELECTED_VOLUMES: ""}


def pipeline_label(pipeline: str) -> str:
    """The display name of ``pipeline``. Display only: the pipelines stay separate."""
    return _PIPELINE_LABELS.get(pipeline, pipeline)


UNRESOLVED_SPACING_WARNING = "Voxel spacing is unresolved. Voxel navigation is available; no physical scale bar is shown."
SUSPICIOUS_SPACING_WARNING = "Header spacing includes 1 Å. Confirm calibration in Image settings before using a scale bar."
#: What a header without a usable spacing asks for. A value the user states answers both.
CALIBRATION_WARNINGS = frozenset((UNRESOLVED_SPACING_WARNING, SUSPICIOUS_SPACING_WARNING))


@dataclass(frozen=True, slots=True)
class VolumeFingerprint:
    path: Path
    size: int
    mtime_ns: int


@dataclass(frozen=True, slots=True)
class VolumeGrid:
    shape_zyx: tuple[int, int, int]
    axes_crs: tuple[int, int, int]
    spacing_xyz: tuple[float | None, float | None, float | None]
    origin_xyz: tuple[float, float, float]
    starts_crs: tuple[int, int, int]

    @property
    def shape_xyz(self) -> tuple[int, int, int]:
        storage = tuple(reversed(self.shape_zyx))
        by_axis = dict(zip(self.axes_crs, storage, strict=True))
        return (by_axis[1], by_axis[2], by_axis[3])


@dataclass(frozen=True, slots=True)
class Volume:
    id: str
    path: Path
    version: str
    fingerprint: VolumeFingerprint
    grid: VolumeGrid | None
    mrc_metadata: MrcMetadata
    dtype: str = ""
    data_offset: int = 1024
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Tomogram:
    id: str
    name: str
    source_id: str
    volumes: tuple[Volume, ...]
    acquisition: AcquisitionEvidence = AcquisitionEvidence()
    warnings: tuple[str, ...] = ()
    processing: ProcessingEvidence = ProcessingEvidence()
    #: The angles and transforms a Scipion reconstruction job recorded beside
    #: this volume; None when the folder is not such a job (never offered a link).
    own_alignment: RecordedAlignment | None = None
    #: The half sets a cryoCARE prediction job recorded as this volume's input; None otherwise.
    denoised_from: DenoisingInput | None = None


@dataclass(frozen=True, slots=True)
class ProcessingSource:
    id: str
    name: str
    path: Path
    tomograms: tuple[Tomogram, ...]
    pipeline: str = "Warp"
    warnings: tuple[str, ...] = ()
    versions_complete: bool = False
    #: The recognised Scipion job folder that encloses ``path`` (its ``extra`` folder), set once at intake.
    job_root: Path | None = None
    #: What an alignment job (``pipeline="Alignment"``, no tomograms) offers, one per series folder.
    alignments: tuple[AlignmentOffer, ...] = ()
    #: The tilt stacks that the project holds. They are never session entities or tomogram evidence.
    stacks: tuple[ProjectStack, ...] = ()
    #: How the app found that the folder holds tomograms, when no record says it.
    found_by: TypeFoundBy | None = None
    #: The denoised folder the user selected, when two folders of a Warp project hold
    #: denoised tomograms (Warp format review D3); None otherwise. Context shows it.
    denoised_folder: WarpDenoised | None = None

    @property
    def display_pipeline(self) -> str:
        """The pipeline as the window and reports show it (owner D16 a); empty shows none."""
        return pipeline_label(self.pipeline)

    @property
    def protected_roots(self) -> tuple[Path, ...]:
        """Every folder that is source material: the content root and, for a Scipion job, the whole job."""
        return (self.path,) if self.job_root is None else (self.path, self.job_root)
